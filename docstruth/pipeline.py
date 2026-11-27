"""guard -> checker -> verdict -> errata over a list of claims, plus the census; writes report.json + summary.json and
prints the ticker. Used by `run --claims` (proposer=file) and by the live extraction path (proposer=model).
"""

from __future__ import annotations

import json
import subprocess
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import OPENMINION_PIN, __version__, census, errata, sandbox, verdict
from .docs import doc_path, read_doc
from .schema import (
    K_REASONS,
    NOT_CLAIM_REASONS,
    Claim,
    GuardRejection,
    Report,
    SandboxInfo,
    SdkCall,
    SectionFailure,
    SectionResult,
    Verdict,
)
from .score import verdicts_digest

UPSTREAM = "https://github.com/OpenMinion/openminion.git"
DOCS = ("docs/getting-started.md", "docs/turn-budgets.md", "docs/runtime-surfaces.md")


@dataclass
class Item:
    claim: Claim
    proposer: str  # "model" | "file"
    claim_id: str | None = None


def ensure_checkout(path: Path, tag: str) -> Path:
    """A local OpenMinion clone that has `tag` (cloned on first use; tags fetched if missing)."""
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", UPSTREAM, str(path)], check=True)
    has = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "-q", "--verify", f"{tag}^{{commit}}"], capture_output=True, text=True
    )
    if has.returncode != 0:
        subprocess.run(["git", "-C", str(path), "fetch", "--quiet", "--tags", "origin"], check=True)
    return path


def commit_of(checkout: Path, ref: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", f"{ref}^{{commit}}"], capture_output=True, text=True, check=True
    ).stdout.strip()


def load_claims_file(path: Path) -> list[Item]:
    items = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if line.strip():
            d = json.loads(line)
            c = Claim.model_validate(d["claim"])
            if not c.doc.strip():  # only the live extractor fills doc in; a claims file must name it
                raise ValueError(f"{path.name}:{n}: claim has no doc path")
            items.append(Item(c, "file", d.get("claim_id")))
    return items


def judge_all(
    items: list[Item], checkout: Path, tag: str, version: str, out: Path, ticker: bool = True
) -> tuple[list[Verdict], list[GuardRejection], SandboxInfo, object]:
    try:
        sb = sandbox.build(version)
        info = sb.info()
    except sandbox.SandboxUnavailable as e:
        sb, info = None, SandboxInfo(openminion_version=version, python="", extras_installed=[], venv_path_hash="")
        print(f"! sandbox venv for openminion {version} could not be built: {e}")
    mixed = len({i.proposer for i in items}) > 1  # one verdict per proposer: the ticker counts verdicts, not claims
    lines_by_doc: dict[str, list[str]] = {}
    verdicts: list[Verdict] = []
    rejections: list[GuardRejection] = []
    by_doc: dict[str, list[Item]] = {}
    for it in items:
        it.claim.doc = doc_path(it.claim.doc)
        by_doc.setdefault(it.claim.doc, []).append(it)
    n_invalid = 0
    for doc, its in by_doc.items():
        lines = lines_by_doc.setdefault(doc, read_doc(checkout, tag, doc))
        t0 = time.monotonic()
        for it in sorted(its, key=lambda i: i.claim.line):
            try:
                v, rej = verdict.judge(it.claim, it.proposer, lines, sb, it.claim_id)
            except Exception as e:  # noqa: BLE001 - a checker crash is NOT_RUN for that claim, never a lost run
                v, rej = (
                    Verdict(
                        claim=it.claim,
                        proposer=it.proposer,
                        claim_id=it.claim_id,
                        verdict="NOT_RUN",
                        reason="harness_error",
                        reason_text=f"checker raised {type(e).__name__}: {str(e)[:200]}",
                    ),
                    None,
                )
            if v.verdict == "INVALID":
                n_invalid += 1
                v.errata = errata.build(v, n_invalid, out, version, tag)
            verdicts.append(v)
            if rej:
                rejections.append(rej)
        if ticker:
            c = Counter(v.verdict for v in verdicts if v.claim.doc == doc)
            print(
                f"{doc:<28} {len(its):>3} {'verdicts' if mixed else 'claims'} · VALID {c['VALID']:>2} · INVALID {c['INVALID']} · "
                f"NOT_RUN {c['NOT_RUN']} · UNCHECKABLE {c['UNCHECKABLE']:>2}   ({time.monotonic() - t0:.0f}s)",
                flush=True,  # stream one line per doc even when stdout is a pipe (reproduce.sh tees it)
            )
    return verdicts, rejections, info, sb


SCORE_FIELDS = ("precision_audit", "precision_gold", "recall_gold_n_of_m", "harness_regression_k_of_n")


def summarize(r: Report) -> dict:
    vs = r.verdicts
    reasons = Counter(v.reason for v in vs)
    inv = [v for v in vs if v.verdict == "INVALID"]
    sec_ok = sum(s.ok for s in r.sections)
    return {
        "mode": r.mode,
        "replayed_from": r.replayed_from,
        "version": r.openminion_version,
        "docs_ref": r.docs_ref,
        "sections_ok": sec_ok if r.sections else None,
        "sections_total": len(r.sections) if r.sections else None,
        "section_errors_by_type": dict(Counter(f.error_type for f in r.section_failures)),
        "claims": len(vs),
        # a mixed report holds one verdict per proposer, so a sentence both read is counted twice in "claims"
        "distinct_sentences": len({(v.claim.doc, v.claim.line, v.claim.quote) for v in vs}),
        "claims_proposer_model": sum(v.proposer == "model" for v in vs),
        "claims_proposer_file": sum(v.proposer == "file" for v in vs),
        "valid": sum(v.verdict == "VALID" for v in vs),
        "invalid_reported_model": sum(v.proposer == "model" for v in inv),
        "invalid_reported_file": sum(v.proposer == "file" for v in inv),
        # null until an audit pass sets Verdict.audit (never a silent 0)
        "invalid_confirmed": (
            sum(v.audit == "confirmed" for v in inv) if any(v.audit not in (None, "pending") for v in vs) else None
        ),
        "invalid_new": sum(v.known_issue is None for v in inv) if r.tracker_checked else None,
        "invalid_known": sum(v.known_issue is not None for v in inv) if r.tracker_checked else None,
        "refused_k": sum(reasons[k] for k in K_REASONS),
        "refused_k_by_reason": {k: reasons[k] for k in K_REASONS if reasons[k]},
        "not_claims": sum(reasons[k] for k in NOT_CLAIM_REASONS),
        "section_failures": len(r.section_failures),
        "doc_changed": len(r.release_delta),
        "guard_rejections": sum(g.kind == "ungrounded_proposal" and g.proposer == "model" for g in r.guard_rejections),
        "guard_rejections_file": sum(
            g.kind == "ungrounded_proposal" and g.proposer == "file" for g in r.guard_rejections
        ),
        "census_named": len(r.census),
        "census_start": sum(c.verdict == "starts" for c in r.census),
        "census_timeout": sum(c.verdict == "timeout" for c in r.census),
        # filled by `docstruth score` (needs the gold labels); "n/a (not scored)" until then
        "precision_audit": "n/a (not scored)",
        "precision_gold": "n/a (not scored)",
        "recall_gold_n_of_m": "n/a (not scored)",
        "harness_regression_k_of_n": "n/a (not scored)",
        "sandbox": r.sandbox.model_dump(),
        "model_calls": r.model_calls,
    }


def totals_line(s: dict) -> str:
    claims = f"{s['claims']} claims"
    if s["mode"] == "mixed":
        claims = f"{s['claims']} verdicts ({s['distinct_sentences']} distinct sentences; one verdict per proposer)"
    parts = [
        claims,
        f"VALID {s['valid']}",
        f"INVALID (model-proposed) {s['invalid_reported_model']}",
        f"from the claims file, re-checked twice: {s['invalid_reported_file']}",
        f"{s['refused_k']} claims it refused to judge",
        f"{s['guard_rejections']} model proposals the guard refused",
        f"file claims the guard refused {s['guard_rejections_file']}",
        f"not claims {s['not_claims']}",
    ]
    if s["sections_total"]:
        parts.insert(0, f"sections {s['sections_ok']}/{s['sections_total']}")
        parts.append(f"sections the extractor could not read {s['section_failures']}")
    replay = " · re-judged with no model call" if s.get("replayed_from") else ""
    return f"[{s['mode']} · openminion {s['version']}{replay}] " + " · ".join(parts)


def write(r: Report, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(r.model_dump_json(indent=1) + "\n")
    s = summarize(r)
    old = out / "summary.json"
    if old.exists():  # keep the score fields of an earlier `docstruth score` on the same verdicts
        prev = json.loads(old.read_text())
        sc = out / "score.json"
        digest = json.loads(sc.read_text()).get("verdicts_digest") if sc.exists() else None
        if digest is not None and digest == verdicts_digest(r):
            for k in SCORE_FIELDS:
                if k in prev:
                    s[k] = prev[k]
    (out / "summary.json").write_text(json.dumps(s, indent=1, sort_keys=True) + "\n")
    from .render import write_html  # report.html beside report.json on every write

    write_html(out)
    return s


def new_report(mode: str, version: str, checkout: Path, tag: str, info: SandboxInfo, **kw) -> Report:
    return Report(
        docstruth_version=__version__,
        openminion_version=version,
        docs_repo=UPSTREAM,
        docs_ref=tag,
        docs_commit=commit_of(checkout, tag),
        mode=mode,
        started_at=datetime.now(UTC),
        sandbox=info,
        **kw,
    )


def run_claims(
    path: Path,
    checkout: Path,
    version: str = OPENMINION_PIN,
    tag: str | None = None,
    out: Path = Path("out"),
    with_census: bool = True,
) -> tuple[Report, dict]:
    tag = tag or f"v{version}"
    ensure_checkout(checkout, tag)
    t0 = time.monotonic()
    verdicts, rejections, info, sb = judge_all(load_claims_file(path), checkout, tag, version, out)
    rep = new_report("proposer=file", version, checkout, tag, info, verdicts=verdicts, guard_rejections=rejections)
    if with_census and sb is not None:
        rep.census = census.run(sb, {d: read_doc(checkout, tag, d) for d in DOCS})
    rep.wall_clock_s = round(time.monotonic() - t0, 1)
    s = write(rep, out)
    print(totals_line(s))
    if rep.census:
        print(f"census: docs name {s['census_named']} companion CLIs; {s['census_start']} start on a base install")
    return rep, s


__all__ = ["Item", "SdkCall", "SectionFailure", "SectionResult", "judge_all", "run_claims", "write", "summarize"]
