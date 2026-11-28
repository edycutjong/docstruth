"""Live extraction through the OpenMinion SDK: the model PROPOSES claims (which sentence, which checker, which args);
it never sets a verdict. Claims then go through the same guard -> checker -> verdict path as `run --claims`.

Paths:
- `baseline` (default; evidence/g2.json ranks the paths): one bare `Agent(output_type=ClaimList, tools=[])` turn per
  heading section, the section inlined with line numbers.
- `fanout`: one `subagent(parent, name="page-k", timeout_seconds=n_sections * 90)` per doc page, read-only `@tool`s
  (`read_lines`, `list_checkers`, `checker_signature`) and `forced_tools=["list_checkers"]` set on the child Agent
  (`subagent()` has no such parameter; the SDK reads the attribute per request).

Typed errors are handled per section: `AgentOutputValidationError` -> the recovery ladder (1) scan `raw_text` for a JSON
object or bare array with a `claims` list and keep the rows that validate as `Claim` (dropped rows are counted), (2) one
re-prompt that quotes the SDK's validation errors, (3) one split of the section, (4) a visible failure row;
`TurnTimeoutError` -> failure row with the budget logged beside it (so our budget is never reported as an SDK defect);
`ProviderError` -> failure row, and a 429 stops the run (remaining sections are "not reached").
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import pipeline
from .checkers import REGISTRY, signature
from .docs import Section, doc_path, heading_sections, read_doc
from .schema import Claim, ClaimList, SdkCall, SectionFailure, SectionResult

SECTION_BUDGET_S = 90
MAX_SECTION_LINES = 160

PROMPT = """You find CHECKABLE factual claims in a product doc (OpenMinion CLI/SDK) and say which checker could test each.
You do NOT judge truth; deterministic checkers do that later. Lines are prefixed 'NNN|'.
Propose a claim ONLY when one of these checkers applies (checker: args, all values are strings):
- provider_field: {"provider_id": catalog id e.g. "openai", "field": one of id|label|base_url|credential_env|requires_credential|recommended_models, "expected": the documented value}
- config_default: {"key": dotted config key e.g. "runtime.tool_selection.max_tools_per_turn", "expected": the documented default}
- roundtrip: {"behaviour": one of merge_preserves_unrelated|force_replaces|credentials_excluded|key_survives:<dotted.key>}
- cli_accepts: {"command": e.g. "openminion graph view" or a companion script e.g. "memctl", "flag": an option e.g. "--html-out" (optional)}
Rules: "quote" is copied verbatim from the doc (no 'NNN|' prefix, at most 300 characters); "line" is the line where it
starts; every expected value, provider id, config key's last part and flag must appear inside the quote.
Skip opinions, guidance, history, roadmap and anything needing a live model, network or a terminal.
Reply with ONLY one JSON object, no prose, no code fence, no prefix:
{"section": "<doc>:<start>-<end>", "claims": [{"doc": "<doc>", "line": 12, "quote": "...", "kind": "default_value", "checker": "config_default", "args": {"key": "...", "expected": "..."}}]}"""  # noqa: E501

REPROMPT = "Your last reply was not the JSON object. Reply again with ONLY the JSON object described, nothing else."
# keys free models wrote instead of "quote" in every live AgentOutputValidationError recorded on 0.1.24
# ('claims.0.quote Field required' with 'claim', 'text' or 'statement'); salvage maps them, the guard still checks the text
QUOTE_ALIASES = ("claim", "text", "statement", "sentence")


def reprompt(err: Exception) -> str:
    """Ladder step 2: say what failed (the SDK's validation errors), not just that it failed."""
    ve = getattr(err, "validation_error", None)
    errs = []
    if ve is not None:
        for e in ve.errors()[:3]:
            errs.append(f"{'.'.join(map(str, e.get('loc', ()))) or 'reply'}: {e.get('msg')}")
    if not errs:
        return REPROMPT
    return (
        "Your last reply did not validate (" + "; ".join(errs) + "). Each claim needs the keys line, quote (the doc "
        "text copied verbatim), checker and args. Reply again with ONLY the JSON object described, nothing else."
    )


@dataclass
class Live:
    provider_id: str
    model_id: str
    home: Path


def model_claim_id(c: Claim) -> str:
    """Deterministic id for a model-proposed claim, so audit.jsonl rows can be joined to it."""
    return "m-" + hashlib.sha1(f"{c.doc}:{c.line}:{c.quote}".encode()).hexdigest()[:10]


def unique_ids(claims: list[Claim]) -> list[str]:
    """model_claim_id per claim; a second proposal on the same doc:line:quote gets -2, -3 (ids stay stable otherwise)."""
    seen: dict[str, int] = {}
    out = []
    for c in claims:
        cid = model_claim_id(c)
        seen[cid] = seen.get(cid, 0) + 1
        out.append(cid if seen[cid] == 1 else f"{cid}-{seen[cid]}")
    return out


def parse_model(spec: str) -> tuple[str, str]:
    """'gemini:gemini-4-hydrogen' or 'gemini/gemini-4-hydrogen' -> ('gemini', 'gemini-4-hydrogen')."""
    m = re.match(r"^([\w-]+)[:/](.+)$", spec)
    if not m:
        raise ValueError("--model must be PROVIDER:MODEL, e.g. gemini:gemini-4-hydrogen")
    return m.group(1), m.group(2)


def prepare_home(provider: str, model: str, home: Path) -> Live:
    """A project-local OpenMinion home configured for `provider`/`model` (setup runs once; the key stays in env)."""
    # one home per provider+model: a setup cached for another provider must never answer for this one
    home = home / re.sub(r"[^\w.-]+", "_", f"{provider}-{model}")
    home.mkdir(parents=True, exist_ok=True)
    if not (home / ".openminion" / "agents.json").exists():
        exe = Path(sys.executable).with_name("openminion")
        argv = [
            str(exe) if exe.exists() else "openminion",
            "--home-root",
            str(home),
            "--no-interactive",
            "--no-update-check",
        ]
        if provider == "echo":
            argv += ["config", "init", "--provider", "echo"]
        else:
            argv += ["setup", "--provider", provider, "--model", model, "--no-focus"]
        p = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError(f"openminion setup failed: {(p.stderr or p.stdout)[-400:]}")
    os.environ["OPENMINION_HOME"] = str(home)
    return Live(provider, model, home)


def numbered(lines: list[str], start: int, end: int) -> str:
    return "\n".join(f"{n:03d}|{lines[n - 1]}" for n in range(start, end + 1))


def split_sections(doc: str, lines: list[str]) -> list[Section]:
    """Level-2 heading sections; a section longer than MAX_SECTION_LINES is split at its level-3 headings."""
    secs = heading_sections(doc, lines)
    top = [s for s in secs if s.heading.startswith("## ")] or [Section(doc, 1, len(lines), doc)]
    out: list[Section] = []
    for s in top:
        if s.end - s.start + 1 <= MAX_SECTION_LINES:
            out.append(s)
            continue
        kids = [k for k in secs if k.heading.startswith("### ") and s.start < k.start <= s.end]
        if not kids:
            out.append(s)
            continue
        out.append(Section(doc, s.start, kids[0].start - 1, s.heading))
        out.extend(kids)
    return out


def _quote_alias(row: object) -> object:
    if isinstance(row, dict) and "quote" not in row:
        alias = next((k for k in QUOTE_ALIASES if isinstance(row.get(k), str)), None)
        if alias:
            return {**row, "quote": row[alias]}
    return row


def salvage_rows(text: str) -> tuple[ClaimList, int] | None:
    """Ladder step 1: the first JSON object (or bare array) in `text` with a `claims` list, kept row by row.

    A row that does not validate as a Claim is dropped and counted, so one bad row no longer costs the section; a row
    that names the quote 'claim' / 'text' / 'statement' / 'sentence' is read as the quote. Nothing here can make a claim
    pass: the guard still requires the quote verbatim in the doc and the args to validate. Returns (claims, dropped)."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"[{\[]", text or ""):
        try:
            obj, _ = dec.raw_decode(text[m.start() :])
        except ValueError:
            continue
        if isinstance(obj, list):
            obj = {"claims": obj}
        if not isinstance(obj, dict) or not isinstance(obj.get("claims"), list):
            continue  # an envelope such as {"action": "respond"} is not an empty claim list
        keep = []
        for row in obj["claims"]:
            try:
                keep.append(Claim.model_validate(_quote_alias(row)))
            except Exception:  # noqa: BLE001 - a non-validating row is dropped and counted
                continue
        if keep or not obj["claims"]:
            return ClaimList(section=str(obj.get("section") or ""), claims=keep), len(obj["claims"]) - len(keep)
    return None


def salvage(text: str) -> ClaimList | None:
    got = salvage_rows(text)
    return got[0] if got else None


def make_tools(checkout: Path, tag: str):
    from openminion import tool

    cache: dict[str, list[str]] = {}

    @tool(
        min_scope="READ_ONLY",
        idempotent=True,
        name="read_lines",
        description="Read doc lines (1-based, inclusive) at the pinned tag, prefixed NNN|.",
    )
    def read_lines(doc: str, start: int, end: int) -> str:
        d = doc_path(doc)
        lines = cache.setdefault(d, read_doc(checkout, tag, d))
        start, end = max(1, int(start)), min(len(lines), int(end))
        return numbered(lines, start, end)

    @tool(
        min_scope="READ_ONLY",
        idempotent=True,
        name="list_checkers",
        description="List the deterministic checker families docstruth implements.",
    )
    def list_checkers() -> str:
        return json.dumps(sorted(REGISTRY))

    @tool(
        min_scope="READ_ONLY",
        idempotent=True,
        name="checker_signature",
        description="Arguments of one checker, each tagged grounded or derived.",
    )
    def checker_signature(name: str) -> str:
        return json.dumps(signature(name)) if name in REGISTRY else json.dumps({"error": f"unknown checker {name}"})

    # min_scope="READ_ONLY": without it the action policy classes a @tool as a local write with unknown reversibility
    # and asks for confirmation, which a headless subagent can only return as text (first extraction-experiment run, 2026-11-27)
    return [read_lines, list_checkers, checker_signature]


class Extractor:
    def __init__(
        self,
        live: Live,
        checkout: Path,
        tag: str,
        path: str = "baseline",
        max_calls: int | None = None,
        rate_wait: int = 0,
        rate_retries: int = 6,
    ):
        self.live, self.checkout, self.tag, self.path, self.max_calls = live, checkout, tag, path, max_calls
        self.rate_wait, self.rate_retries = rate_wait, rate_retries  # 0 = stop at the first 429 (default)
        self.calls = 0
        self.sdk_calls: list[SdkCall] = []
        self.failures: list[SectionFailure] = []
        self.stop_reason: str | None = None
        self.out_of_section: dict[str, int] = {}  # section label -> claims dropped for a line outside the section
        self.salvage_dropped: dict[str, int] = {}  # section label -> rows of a salvaged reply that did not validate

    # -- one SDK turn ------------------------------------------------------------------------------------------------
    def _turn(self, agent, message: str, block: str, call: str, timeout: float):
        t0 = time.monotonic()
        rec = SdkCall(block=block, call=call, provider_id=self.live.provider_id, model_id=self.live.model_id)
        try:
            r = agent.run(message, timeout_seconds=timeout) if call == "Agent.run" else agent.run(message)
            st = r.stats or {}
            rec.session_id = r.session_id
            rec.llm_calls = max(1, int(st.get("llm_calls") or 0))  # a returned turn made at least one call
            rec.input_tokens = int(st.get("input_tokens") or 0)
            rec.output_tokens = int(st.get("output_tokens") or 0)
            return r, None
        except Exception as e:  # noqa: BLE001 - typed handling below
            rec.error_type = type(e).__name__
            if rec.error_type == "TurnTimeoutError":
                rec.error_type = f"TurnTimeoutError (budget {timeout:.0f} s)"
            rec.llm_calls = 1  # the SDK reports no stats on a raised turn; counted as one call (documented floor)
            return None, e
        finally:
            rec.duration_ms = int((time.monotonic() - t0) * 1000)
            self.calls += rec.llm_calls
            self.sdk_calls.append(rec)

    def _agent(self):
        from openminion import Agent

        return Agent(model=self._model(), instructions=PROMPT, output_type=ClaimList, tools=[])

    def _model(self) -> str | None:
        return None if self.live.provider_id == "echo" else self.live.model_id  # echo refuses model overrides

    def section(self, sec: Section, lines: list[str], agent=None, depth: int = 0) -> tuple[list[Claim], dict]:
        """Run one section through the ladder. Returns (claims, info).

        Only an AgentOutputValidationError walks the ladder; a ProviderError or TurnTimeoutError (first try or re-prompt)
        goes straight to the failure row, and nothing new starts once a 429 stopped the run or --max-calls is reached.
        """
        from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

        typed = (AgentOutputValidationError, ProviderError, TurnTimeoutError)
        label = f"{sec.doc}:{sec.start}-{sec.end}"
        msg = f"File: {sec.doc} (lines {sec.start}-{sec.end})\n\n{numbered(lines, sec.start, sec.end)}"
        own = agent is None
        a = agent or self._agent()
        call = "Agent.run" if own else "subagent.run"
        budget = getattr(a, "_docstruth_budget", SECTION_BUDGET_S)
        info: dict = {"salvaged": False, "error_type": None}
        n0 = len(self.sdk_calls)
        partial = None
        try:
            r, err = self._turn(a, msg, "extract", call, budget)
            if err is not None and not isinstance(err, typed):
                raise err  # a setup error (config, import), not a section outcome
            if err is None:
                return self._own(r.output, sec), info
            if isinstance(err, AgentOutputValidationError):
                got = self._salvage(err, label)  # (1) scan raw_text
                if got is not None:
                    info["salvaged"] = True
                    return self._own(got, sec), info
                if not self.stop_reason and not self._over():
                    r2, err2 = self._turn(a, reprompt(err) + "\n\n" + msg, "extract-reprompt", call, budget)  # (2)
                    if err2 is not None and not isinstance(err2, typed):
                        raise err2
                    if err2 is None:
                        return self._own(r2.output, sec), info
                    err = err2
                    if isinstance(err2, AgentOutputValidationError):
                        got = self._salvage(err2, label)
                        if got is not None:
                            info["salvaged"] = True
                            return self._own(got, sec), info
                        big = sec.end - sec.start >= 8
                        if depth == 0 and big and not self._over() and not self.stop_reason:  # (3) one split
                            mid = (sec.start + sec.end) // 2
                            out: list[Claim] = []
                            failed: list[str] = []
                            for half in (
                                Section(sec.doc, sec.start, mid, sec.heading),
                                Section(sec.doc, mid + 1, sec.end, ""),
                            ):
                                if self.stop_reason or self._over():  # a 429 or --max-calls hit in the first half
                                    failed.append("not reached (" + (self.stop_reason or "--max-calls") + ")")
                                    break
                                c, i = self.section(half, lines, agent, depth + 1)
                                out += c
                                info["salvaged"] |= i["salvaged"]
                                if i["error_type"]:
                                    failed.append(i["error_type"])
                            if out and not failed:
                                return out, info
                            if out:
                                partial = out  # one half read, the other failed: keep the claims AND a failure row
            # (4) visible failure row
            et = (
                "TurnTimeoutError"
                if isinstance(err, TurnTimeoutError)
                else "ProviderError"
                if isinstance(err, ProviderError)
                else "AgentOutputValidationError"
            )
            info["error_type"] = f"partial ({et})" if partial else et
            detail = str(err)[:300]
            if et == "TurnTimeoutError":
                detail += f" [docstruth budget: {budget} s for this {'page' if not own else 'section'}]"
            if et == "ProviderError" and re.search(r"429|RATE_LIMIT|quota", str(err), re.I):
                self.stop_reason = "quota (429)"
            if partial:
                detail = "one half of the split section failed; claims from the other half are kept. " + detail
            if depth == 0:
                self.failures.append(
                    SectionFailure(
                        doc=sec.doc,
                        section=label,
                        error_type=et,
                        attempts=len(self.sdk_calls) - n0,
                        detail=detail,
                        repro=f"docstruth run --model {self.live.provider_id}:{self.live.model_id} --pages {sec.doc}",
                    )
                )
            return (partial or []), info
        finally:
            if own and hasattr(a, "close"):
                a.close()

    def _salvage(self, err: Exception, label: str) -> ClaimList | None:
        got = salvage_rows(getattr(err, "raw_text", "") or "")
        if got is None:
            return None
        if got[1]:
            self.salvage_dropped[label] = self.salvage_dropped.get(label, 0) + got[1]
        return got[0]

    def _own(self, cl: ClaimList, sec: Section) -> list[Claim]:
        """Docstruth sets the doc (the model may not) and keeps only claims inside the section."""
        out = []
        for c in cl.claims:
            c.doc = sec.doc
            if sec.start - 2 <= c.line <= sec.end + 2:
                out.append(c)
        if len(out) < len(cl.claims):  # counted on the section row, not dropped silently
            label = f"{sec.doc}:{sec.start}-{sec.end}"
            self.out_of_section[label] = self.out_of_section.get(label, 0) + len(cl.claims) - len(out)
        return out

    def _dropped(self, sec: Section) -> int:
        """Claims the model placed outside `sec` (the section itself or its split halves)."""
        return sum(n for lab, n in self.out_of_section.items() if self._in(lab, sec))

    @staticmethod
    def _in(label: str, sec: Section) -> bool:
        doc, span = label.rsplit(":", 1)
        return doc == sec.doc and sec.start <= int(span.split("-")[0]) <= sec.end

    def _over(self) -> bool:
        return self.max_calls is not None and self.calls >= self.max_calls

    def run(self, sections: list[Section]) -> tuple[list[Claim], list[SectionResult], dict[int, list[Claim]]]:
        lines_by: dict[str, list[str]] = {}
        results: list[SectionResult] = []
        claims: list[Claim] = []
        per: dict[int, list[Claim]] = {}
        parents: dict[str, object] = {}
        for k, sec in enumerate(sections):
            lines = lines_by.setdefault(sec.doc, read_doc(self.checkout, self.tag, sec.doc))
            label = f"{sec.doc}:{sec.start}-{sec.end}"
            if self.stop_reason or self._over():
                results.append(
                    SectionResult(
                        doc=sec.doc,
                        section=label,
                        start=sec.start,
                        end=sec.end,
                        ok=False,
                        not_reached=True,
                        error_type=self.stop_reason or "max-calls reached",
                    )
                )
                continue
            child = None
            if self.path == "fanout":
                child = self._child(sec.doc, sections, parents)
            got, info = self.section(sec, lines, child)
            while (
                self.stop_reason == "quota (429)"
                and self.rate_wait
                and self.rate_retries > 0
                and not got
                and not self._over()
            ):
                # --rate-limit-wait: a per-minute limit, not a daily one; wait, drop this section's failure row, retry
                self.rate_retries -= 1
                print(f"  {label:<34} 429: waiting {self.rate_wait}s, then retrying ({self.rate_retries} retries left)")
                time.sleep(self.rate_wait)
                self.stop_reason = None
                if self.failures and self.failures[-1].section == label:
                    self.failures.pop()
                for counts in (self.out_of_section, self.salvage_dropped):
                    for lab in [lab for lab in counts if self._in(lab, sec)]:
                        del counts[lab]  # the retry recounts its own drops
                got, info = self.section(sec, lines, child)
            per[k] = got
            claims += got
            results.append(
                SectionResult(
                    doc=sec.doc,
                    section=label,
                    start=sec.start,
                    end=sec.end,
                    ok=False,
                    claims=len(got),
                    salvaged=info["salvaged"],
                    error_type=info["error_type"],
                    out_of_section=self._dropped(sec),
                    salvage_dropped=sum(n for lab, n in self.salvage_dropped.items() if self._in(lab, sec)),
                )
            )
            print(
                f"  {label:<34} claims {len(got):>2}{' (salvaged)' if info['salvaged'] else ''}"
                f"{'  ' + info['error_type'] if info['error_type'] else ''}   calls so far {self.calls}",
                flush=True,
            )
        for p in parents.values():
            if hasattr(p, "close"):
                p.close()
        return claims, results, per

    def _child(self, doc: str, sections: list[Section], parents: dict):
        from openminion import Agent, subagent

        if "parent" not in parents:
            parents["parent"] = Agent(model=self._model(), name="docstruth-parent")
        n = sum(s.doc == doc for s in sections)
        key = f"page:{doc}"
        if key not in parents:
            child = subagent(
                parents["parent"],
                name=f"page-{len([k for k in parents if k.startswith('page:')]) + 1}",
                instructions=PROMPT,
                model=self._model(),
                tools=make_tools(self.checkout, self.tag),
                output_type=ClaimList,
                timeout_seconds=n * SECTION_BUDGET_S,
            )
            child.forced_tools = ["list_checkers"]
            child._docstruth_budget = n * SECTION_BUDGET_S  # logged beside a TurnTimeoutError on this page
            parents[key] = child
        return parents[key]


def load_sections(path: Path | None, pages: list[str] | None, checkout: Path, tag: str) -> list[Section]:
    if path:
        data = json.loads(Path(path).read_text())
        rows = data.get("sections", data) if isinstance(data, dict) else data
        return [Section(doc_path(r["doc"]), int(r["start"]), int(r["end"]), r.get("heading", "")) for r in rows]
    out: list[Section] = []
    for p in pages or list(pipeline.DOCS):
        d = doc_path(p)
        out += split_sections(d, read_doc(checkout, tag, d))
    return out


def since_sections(secs: list[Section], checkout: Path, since: str, tag: str) -> list[Section]:
    """Only the sections holding a line added or changed between `since` and `tag` (git diff -U0)."""
    from .docs import changed_hunks

    hunks: dict[str, list[tuple[int, int]]] = {}
    keep = []
    for s in secs:
        hs = hunks.setdefault(s.doc, changed_hunks(checkout, since, tag, s.doc))
        if any(start <= s.end and start + max(count, 1) - 1 >= s.start for start, count in hs):
            keep.append(s)
    return keep


def merge_into(saved_path: Path, rep, secs: list[Section], checkout: Path, version: str, out: Path):
    """Fold a --since run into a saved report: saved claims are re-checked at this version (no model; changed sentences
    -> release_delta), except those inside a section the new run read successfully, which its verdicts replace."""
    from .recheck import recheck
    from .schema import Report

    saved = Report.model_validate_json(Path(saved_path).read_text())
    rc, _ = recheck(saved, checkout, version, out / "merge-recheck")
    inside = {(s.doc, n) for s in secs for n in range(s.start, s.end + 1)}
    kept = [v for v in rc.verdicts if (v.claim.doc, v.claim.line) not in inside]
    rep.verdicts = kept + rep.verdicts
    rep.release_delta = rc.release_delta
    rep.guard_rejections = rc.guard_rejections + rep.guard_rejections
    if any(v.proposer == "file" for v in rep.verdicts):
        rep.mode = "mixed"  # a live run folded into saved file-proposed verdicts
    return rep


def run_live(
    model: str,
    checkout: Path,
    version: str,
    tag: str | None,
    out: Path,
    pages=None,
    sections=None,
    max_calls: int | None = None,
    rate_wait: int = 0,
    with_census: bool = True,
    path: str = "baseline",
    home: Path | None = None,
    since: str | None = None,
    merge: str | None = None,
):
    tag = tag or f"v{version}"
    pipeline.ensure_checkout(checkout, tag)
    provider, model_id = parse_model(model)
    live = prepare_home(provider, model_id, home or out / ".home")
    secs = load_sections(Path(sections) if sections else None, pages, checkout, tag)
    if since:
        pipeline.ensure_checkout(checkout, since)
        secs = since_sections(secs, checkout, since, tag)
        print(f"--since {since}: {len(secs)} sections hold lines changed up to {tag}")
    t0 = time.monotonic()
    print(
        f"live run · {provider}:{model_id} · path {path} · {len(secs)} sections"
        + (f" · --max-calls {max_calls} (checked between sections; a started turn finishes)" if max_calls else "")
    )
    ex = Extractor(live, checkout, tag, path=path, max_calls=max_calls, rate_wait=rate_wait)
    claims, results, per = ex.run(secs)
    items = [pipeline.Item(c, "model", cid) for c, cid in zip(claims, unique_ids(claims), strict=True)]
    verdicts, rejections, info, sb = pipeline.judge_all(items, checkout, tag, version, out)
    accepted = {
        id(v.claim) for v in verdicts if v.claim.checker and v.reason not in ("ungrounded_proposal", "qualified")
    }
    for k, r in enumerate(results):
        r.guard_accepted = sum(id(c) in accepted for c in per.get(k, []))
        r.ok = r.claims > 0 and r.guard_accepted > 0
    rep = pipeline.new_report(
        "live",
        version,
        checkout,
        tag,
        info,
        verdicts=verdicts,
        guard_rejections=rejections,
        provider_id=provider,
        model_id=model_id,
        model_calls=ex.calls,
        sdk_calls=ex.sdk_calls,
        section_failures=ex.failures,
        sections=results,
    )
    if with_census and sb is not None:
        from . import census

        rep.census = census.run(sb, {d: read_doc(checkout, tag, d) for d in pipeline.DOCS})
    if merge:
        read_ok = [sec for sec, r in zip(secs, results, strict=True) if r.ok]  # failed sections keep saved claims
        rep = merge_into(Path(merge), rep, read_ok, checkout, version, out)
    rep.wall_clock_s = round(time.monotonic() - t0, 1)
    s = pipeline.write(rep, out)
    print(pipeline.totals_line(s))
    if ex.stop_reason:
        print(f"! stopped early: {ex.stop_reason}; unreached sections are listed as not reached")
    return rep, s
