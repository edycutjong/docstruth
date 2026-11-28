"""Extraction experiment: one arm per invocation over the 4 canonical sections, capped at one quota unit of requests.

Arms: baseline (bare Agent, output_type=ClaimList, no tools) · typed (discriminated union of per-checker argument models)
· fanout / fanout_forced (one subagent per section with a read-only @tool, without / with forced_tools) · chunks.
Usage: python -I scripts/g2_arms.py --provider gemini --arm baseline --model gemini-4-hydrogen --keys 0 --out DIR
Env:   DS_CHECKOUT = local OpenMinion git checkout with tags (required); OPENMINION_HOME / OPENMINION_DATA_ROOT = a
       configured throwaway home. The provider key is read from ~/.config/<provider>/credentials.json and never printed.
Every provider HTTP request is counted at the transport (httpx + urllib); request cap+1 is refused before it is sent.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, Field

CHECKOUT = Path(os.environ.get("DS_CHECKOUT", "openminion"))
TAG = "v0.1.24"
# The 4 canonical sections at v0.1.24 (resolved deterministically, see sections.json).
SECTIONS = [
    {"id": 1, "doc": "turn-budgets.md", "start": 8, "end": 30, "label": "defaults table"},
    {"id": 2, "doc": "getting-started.md", "start": 301, "end": 324, "label": "config export/import"},
    {"id": 3, "doc": "runtime-surfaces.md", "start": 139, "end": 169, "label": "companion operator CLIs"},
    {
        "id": 4,
        "doc": "turn-budgets.md",
        "start": 51,
        "end": 112,
        "label": "automatic fact extraction (largest changed hunk)",
    },
]


def doc_lines(doc: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(CHECKOUT), "show", f"{TAG}:docs/{doc}"], capture_output=True, text=True)
    return out.stdout.splitlines()


def numbered(sec: dict) -> str:
    ls = doc_lines(sec["doc"])
    return "\n".join(f"{n:03d}|{ls[n - 1]}" for n in range(sec["start"], sec["end"] + 1))


# ------------------------------------------------------------------ request counter (transport level)
class CapReached(RuntimeError):
    pass


COUNTER = {"n": 0, "cap": 20, "log": []}
_orig_send = httpx.Client.send
_orig_urlopen = urllib.request.urlopen


_LLM_HOSTS = {"generativelanguage.googleapis.com", "openrouter.ai", "api.groq.com"}


def _is_llm(url: str) -> bool:
    return urllib.parse.urlsplit(str(url)).hostname in _LLM_HOSTS


def _count(url: str):
    if not _is_llm(url):
        return
    if COUNTER["n"] >= COUNTER["cap"]:
        raise CapReached(f"quota unit cap {COUNTER['cap']} reached")
    COUNTER["n"] += 1


def _send(self, request, *a, **k):
    url = str(request.url)
    _count(url)
    t = time.time()
    resp = _orig_send(self, request, *a, **k)
    if _is_llm(url):
        entry = {"n": COUNTER["n"], "status": resp.status_code, "t": round(time.time() - t, 2)}
        if resp.status_code >= 400:
            try:
                resp.read()
                entry["body"] = re.sub(r"key=[^&\s\"]+", "key=REDACTED", resp.text[:1500])
            except Exception as e:  # noqa: BLE001
                entry["body"] = f"<unreadable: {e}>"
        hdr = {h: resp.headers[h] for h in resp.headers if "ratelimit" in h.lower() or h.lower() == "retry-after"}
        if hdr:
            entry["headers"] = hdr
        COUNTER["log"].append(entry)
    return resp


def _urlopen(req, *a, **k):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    _count(url)
    try:
        r = _orig_urlopen(req, *a, **k)
        if _is_llm(url):
            COUNTER["log"].append({"n": COUNTER["n"], "status": getattr(r, "status", None), "via": "urllib"})
        return r
    except urllib.error.HTTPError as e:
        if _is_llm(url):
            body = ""
            try:
                body = e.read().decode()[:1500]
            except Exception:  # noqa: BLE001
                pass
            COUNTER["log"].append({"n": COUNTER["n"], "status": e.code, "via": "urllib", "body": body})
        raise


httpx.Client.send = _send
urllib.request.urlopen = _urlopen

from openminion import (  # noqa: E402
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
    tool,
)


# ------------------------------------------------------------------ output types
class Claim(BaseModel):
    quote: str
    line: int
    checker: str
    subject: str
    field: str
    expected: str


class ClaimList(BaseModel):
    claims: list[Claim]


class _P(BaseModel):
    quote: str
    line: int


class ProviderField(_P):
    checker: Literal["provider_field"]
    provider: str
    field: Literal["credential_env", "requires_credential", "base_url", "recommended_models", "label"]
    value: str


class ConfigDefault(_P):
    checker: Literal["config_default"]
    key: str
    value: str


class Roundtrip(_P):
    checker: Literal["roundtrip"]
    property: Literal["merge_preserves_unrelated", "force_replaces", "credentials_excluded"]


class Importable(_P):
    checker: Literal["importable"]
    module: str
    symbol: str


class Entrypoint(_P):
    checker: Literal["entrypoint"]
    script: str


class CliAccepts(_P):
    checker: Literal["cli_accepts"]
    command: str
    flag: str


class JsonField(_P):
    checker: Literal["json_field"]
    command: Literal["graph status", "agent inspect"]
    path: str
    value: str


Proposal = Annotated[
    ProviderField | ConfigDefault | Roundtrip | Importable | Entrypoint | CliAccepts | JsonField,
    Field(discriminator="checker"),
]


class ProposalList(BaseModel):
    proposals: list[Proposal]


def to_claim(p) -> dict:
    """Flatten a typed proposal to the common claim shape for the guard and the gold match."""
    d = p.model_dump()
    m = {
        "provider_field": (d.get("provider"), d.get("field"), d.get("value")),
        "config_default": (d.get("key"), "", d.get("value")),
        "roundtrip": (d.get("property"), "", "true"),
        "importable": (d.get("module"), d.get("symbol"), "true"),
        "entrypoint": (d.get("script"), "", "true"),
        "cli_accepts": (d.get("command"), d.get("flag"), "true"),
        "json_field": (d.get("command"), d.get("path"), d.get("value")),
    }[d["checker"]]
    return {
        "quote": d["quote"],
        "line": d["line"],
        "checker": d["checker"],
        "subject": m[0] or "",
        "field": m[1] or "",
        "expected": m[2] or "",
    }


# ------------------------------------------------------------------ prompts (baseline = the spike prompt, verbatim)
PROMPT = """You extract CHECKABLE factual claims from a product doc (OpenMinion CLI/SDK). You do NOT judge truth.
Lines are prefixed 'NNN|'. Propose a claim ONLY if one of these checkers can test it. Quote must be copied verbatim from ONE doc line
(no 'NNN|' prefix, no line breaks); line is its number. expected must appear inside the quote.
checkers (checker / subject / field / expected):
- provider_field / provider id (e.g. openai) / one of credential_env|requires_credential|base_url|recommended_models|label / value   [from `openminion setup --list-providers --json`]
- config_default / dotted config key (e.g. runtime.tool_selection.max_tools_per_turn) / '' / default value   [fresh `config init --provider echo` + `config export`]
- roundtrip / one of merge_preserves_unrelated|force_replaces|credentials_excluded / '' / 'true'   [config export->import->export]
- importable / python module (e.g. openminion.api) / symbol (e.g. APIRuntime) / 'true'
- entrypoint / console-script name (e.g. memctl) / '' / 'true'   [script runs `--help`]
- cli_accepts / full command (e.g. 'openminion graph view') / flag or '' / 'true'   [`<command> --help` exits 0 and shows the flag]
- json_field / 'graph status' or 'agent inspect' / dotted path in the --json output / value
Skip opinions, guidance, history, roadmap, anything needing a live model/network/TTY. Up to 14 claims per section; if none, return an empty list.
Reply with ONLY one JSON object, no prose, no code fence, no prefix: {"claims": [{"quote": "...", "line": 12, "checker": "...", "subject": "...", "field": "...", "expected": "..."}]}"""  # noqa: E501

PROMPT_TYPED = """You extract CHECKABLE factual claims from a product doc (OpenMinion CLI/SDK). You do NOT judge truth.
Lines are prefixed 'NNN|'. Propose a claim ONLY if one of the checkers below can test it. "quote" is copied verbatim from ONE doc
line (no 'NNN|' prefix, no line breaks); "line" is its number. Every value you give must appear inside the quote.
One object per claim; the "checker" field selects the shape:
{"checker":"provider_field","quote":"...","line":N,"provider":"<provider id, e.g. openai>","field":"credential_env|requires_credential|base_url|recommended_models|label","value":"..."}
{"checker":"config_default","quote":"...","line":N,"key":"<dotted config key, e.g. runtime.tool_selection.max_tools_per_turn>","value":"<default>"}
{"checker":"roundtrip","quote":"...","line":N,"property":"merge_preserves_unrelated|force_replaces|credentials_excluded"}
{"checker":"importable","quote":"...","line":N,"module":"openminion.api","symbol":"APIRuntime"}
{"checker":"entrypoint","quote":"...","line":N,"script":"<console script, e.g. memctl>"}
{"checker":"cli_accepts","quote":"...","line":N,"command":"<full command, e.g. openminion config import>","flag":"<flag or empty>"}
{"checker":"json_field","quote":"...","line":N,"command":"graph status|agent inspect","path":"<dotted path in --json output>","value":"..."}
Skip opinions, guidance, history, roadmap, anything needing a live model/network/TTY. Up to 14 claims; none -> empty list.
Reply with ONLY one JSON object, no prose, no code fence, no prefix: {"proposals": [ ... ]}"""

PROMPT_FANOUT = PROMPT.replace(
    "You extract CHECKABLE", "Call list_checkers once if you need the checker list. You extract CHECKABLE", 1
)

CHECKERS = ["provider_field", "config_default", "roundtrip", "importable", "entrypoint", "cli_accepts", "json_field"]


@tool(min_scope="READ_ONLY", idempotent=True)
def list_checkers() -> str:
    """List the deterministic checker families docstruth can run (read-only)."""
    return json.dumps(CHECKERS)


# ------------------------------------------------------------------ salvage + scratch guard + gold match
def salvage(text: str, model):
    dec = json.JSONDecoder()
    for m in re.finditer(r"[{\[]", text or ""):
        try:
            obj, _ = dec.raw_decode(text[m.start() :])
        except ValueError:
            continue
        if isinstance(obj, list):
            obj = {list(model.model_fields)[0]: obj}
        try:
            return model.model_validate(obj)
        except Exception:  # noqa: BLE001
            continue
    return None


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`*|]", " ", s or "")).strip()


def scratch_guard(c: dict, sec: dict) -> str | None:
    """Minimal experiment guard: verbatim quote within ±2 lines inside the section + grounded args. Returns a refusal or None."""
    ls = doc_lines(sec["doc"])
    line = int(c.get("line") or 0)
    if not (sec["start"] <= line <= sec["end"]):
        return "line_outside_section"
    win = norm(" ".join(ls[max(0, line - 3) : line + 2]))
    q = norm(c.get("quote", ""))
    if not q or q not in win:
        return "quote_not_verbatim"
    nq = re.sub(r"[\s`*]+", "", c.get("quote", "")).lower()
    exp = re.sub(r"[\s`*]+", "", str(c.get("expected", ""))).lower()
    if exp not in ("", "true") and exp not in nq:
        return "expected_not_in_quote"
    subj = str(c.get("subject", ""))
    if c.get("checker") in ("provider_field", "config_default", "entrypoint", "cli_accepts", "json_field"):
        tail = subj.split()[-1] if c["checker"] == "cli_accepts" and subj.split() else subj
        t = re.sub(r"[\s`*]+", "", tail.split(".")[-1]).lower()
        if t and t not in nq and re.sub(r"[\s`*]+", "", tail).lower() not in nq:
            return "subject_not_in_quote"
    return None


def gold_for(sec: dict) -> list[dict]:
    """Relocated frozen labels (sections 1-3) or labels-v0.1.24 (section 4), inside the section."""
    build = Path(os.environ.get("DS_BUILD", Path(__file__).resolve().parent.parent))
    if sec["id"] == 4:
        rows = [json.loads(x) for x in (build / "evidence/gold/labels-v0.1.24.jsonl").read_text().splitlines()]
        rows = [{**r, "line_at_tag": r["line"]} for r in rows]
    else:
        rows = json.loads((build / "evidence/gold/claims-v0.1.24.json").read_text())["claims"]
    return [r for r in rows if r["doc"] == sec["doc"] and sec["start"] <= (r["line_at_tag"] or -1) <= sec["end"]]


def jaccard(a: str, b: str) -> float:
    ta, tb = set(norm(a).lower().split()), set(norm(b).lower().split())
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def match_gold(c: dict, gold: list[dict], contained: bool = True) -> str | None:
    """|line delta| <= 2 and (token Jaccard >= 0.6, or, amended 2026-11-27 before any controlled arm ran: the labelled
    quote is verbatim inside the proposed quote, e.g. a whole table row). contained=False = the pre-registered rule."""
    for g in gold:
        if abs(int(c["line"]) - g["line_at_tag"]) > 2:
            continue
        if jaccard(c["quote"], g["quote"]) >= 0.6 or (
            contained and norm(g["quote"]).lower() in norm(c["quote"]).lower()
        ):
            return g["id"]
    return None


# ------------------------------------------------------------------ arms
def keys_env(idx: list[int], provider: str = "gemini"):
    ks = json.loads((Path.home() / f".config/{provider}/credentials.json").read_text())["keys"]
    return [ks[i]["key"] for i in idx]


def run_section(arm: str, sec: dict, model: str, timeout: int, parent=None) -> dict:
    body = numbered(sec)
    msg = f"File: {sec['doc']} (lines {sec['start']}-{sec['end']})\n\n{body}"
    otype = ProposalList if arm == "typed" else ClaimList
    n0 = COUNTER["n"]
    t0 = time.time()
    res = {"section": sec["id"], "doc": sec["doc"], "start": sec["start"], "end": sec["end"]}
    try:
        if arm in ("baseline", "typed", "chunks"):
            with Agent(
                model=model, instructions=PROMPT_TYPED if arm == "typed" else PROMPT, output_type=otype, tools=[]
            ) as a:
                r = a.run(msg, timeout_seconds=timeout)
        else:
            child = subagent(
                parent,
                name=f"section-{sec['id']}",
                instructions=PROMPT_FANOUT,
                model=model,
                tools=[list_checkers],
                output_type=ClaimList,
                timeout_seconds=timeout,
            )
            if arm == "fanout_forced":
                child.forced_tools = ["list_checkers"]
            res["payload_forced_tools"] = child._build_payload("x").get("forced_tools")  # noqa: SLF001
            r = child.run(msg)
        res.update(ok_parse=True, native=True, stats=r.stats, raw_prefix=(r.text or "")[:80])
        items = r.output.proposals if arm == "typed" else r.output.claims
        res["claims"] = [to_claim(p) if arm == "typed" else p.model_dump() for p in items]
    except AgentOutputValidationError as e:
        raw = getattr(e, "raw_text", "") or ""
        res.update(error="AgentOutputValidationError", raw_text=raw[:4000])
        sal = salvage(raw, otype)
        if sal is not None:
            items = sal.proposals if arm == "typed" else sal.claims
            res.update(
                ok_parse=True,
                native=False,
                salvaged=True,
                claims=[to_claim(p) if arm == "typed" else p.model_dump() for p in items],
            )
        else:
            res.update(ok_parse=False, claims=[])
    except CapReached as e:
        res.update(error="CapReached", capped=True, detail=str(e), claims=[])
    except ProviderError as e:
        cause = e.__cause__ or e.__context__
        res.update(
            error="ProviderError",
            detail=f"{getattr(e, 'code', '')}: {str(e)[:300]}",
            claims=[],
            capped=isinstance(cause, CapReached) or "quota unit cap" in str(e),
        )
    except TurnTimeoutError as e:
        res.update(error="TurnTimeoutError", detail=str(e)[:300], timeout_budget_s=timeout, claims=[])
    except Exception as e:  # noqa: BLE001
        res.update(error=type(e).__name__, detail=str(e)[:300], claims=[], capped="quota unit cap" in str(e))
    res["requests"] = COUNTER["n"] - n0
    res["seconds"] = round(time.time() - t0, 1)
    gold = gold_for(sec)
    acc = []
    for c in res.get("claims", []):
        why = scratch_guard(c, sec)
        g = None if why else match_gold(c, gold)
        acc.append({**c, "guard": why or "accepted", "gold": g})
    res["claims"] = acc
    res["guard_accepted"] = sum(c["guard"] == "accepted" for c in acc)
    res["gold_matched"] = sum(bool(c["gold"]) for c in acc)
    res["gold_matched_jaccard_only"] = sum(
        bool(c["guard"] == "accepted" and match_gold(c, gold, contained=False)) for c in acc
    )
    res["counted"] = res["gold_matched"] > 0
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True, choices=["baseline", "typed", "fanout", "fanout_forced", "chunks"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--keys", default="1")
    ap.add_argument("--provider", default="gemini", choices=["gemini", "openrouter", "groq"])
    ap.add_argument("--cap", type=int, default=20)
    ap.add_argument("--sections", default="1,2,3,4")
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    COUNTER["cap"] = a.cap
    key_idx = [int(x) for x in a.keys.split(",")]
    var = {"gemini": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY", "groq": "GROQ_API_KEY"}[a.provider]
    os.environ[var] = keys_env(key_idx, a.provider)[0]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    secs = [s for s in SECTIONS if str(s["id"]) in a.sections.split(",")]
    results = []
    parent = Agent(model=a.model, name="docstruth-parent") if a.arm.startswith("fanout") else None
    try:
        for sec in secs:
            if COUNTER["n"] >= COUNTER["cap"]:
                results.append({"section": sec["id"], "not_reached": True})
                continue
            r = run_section(a.arm, sec, a.model, a.timeout, parent)
            results.append(r)
            print(
                json.dumps(
                    {
                        k: r.get(k)
                        for k in (
                            "section",
                            "error",
                            "requests",
                            "guard_accepted",
                            "gold_matched",
                            "gold_matched_jaccard_only",
                            "salvaged",
                            "seconds",
                        )
                    }
                ),
                flush=True,
            )
            if r.get("error") == "ProviderError" and (
                "429" in str(r.get("detail")) or "RATE_LIMITED" in str(r.get("detail"))
            ):
                for s in secs[secs.index(sec) + 1 :]:
                    results.append({"section": s["id"], "not_reached": True, "why": "quota (429)"})
                break
    finally:
        if parent is not None:
            parent.close()
    capped = any(r.get("capped") for r in results) or any(r.get("not_reached") for r in results)
    summary = {
        "arm": a.arm,
        "provider_id": a.provider,
        "model_id": a.model,
        "key_slots": key_idx,
        "tag": TAG,
        "openminion": __import__("importlib.metadata").metadata.version("openminion"),
        "requests_total": COUNTER["n"],
        "cap": a.cap,
        "capped": capped,
        "counted": sum(bool(r.get("counted")) for r in results),
        "native": sum(bool(r.get("counted")) and bool(r.get("native")) for r in results),
        "salvaged": sum(bool(r.get("counted")) and bool(r.get("salvaged")) for r in results),
        "not_reached_or_capped": [r["section"] for r in results if r.get("not_reached") or r.get("capped")],
        "sections": results,
        "http_log": COUNTER["log"],
    }
    (out / f"{a.arm}.json").write_text(json.dumps(summary, indent=1, default=str))
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "arm",
                    "model_id",
                    "requests_total",
                    "counted",
                    "native",
                    "salvaged",
                    "not_reached_or_capped",
                    "capped",
                )
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
