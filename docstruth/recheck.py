"""Re-check a saved report with no model: the maintainer's per-release workflow.

`docstruth recheck [REPORT] [--openminion VERSION] [--allow-known FILE] [--fail-on-invalid]`
- installs VERSION (default: the report's version) in the no-extras sandbox venv and reads the docs at `vVERSION`;
- for each saved claim: if its quote is still verbatim (after the guard's normalization) in the doc at the new tag, the
  claim is relocated and judged again there; if the sentence changed or vanished it gets reason `doc_changed` and goes
  to the separate `release_delta` list — never INVALID;
- prints the verdict changes against the saved report; with `--fail-on-invalid` exits 1 only for an INVALID not listed in
  the `--allow-known` file (one `doc:line` claim id, gold id or quote substring per line).
REPORT defaults to the baseline packaged in docstruth/data/.
"""

from __future__ import annotations

import re
import subprocess
import time
from importlib import resources
from pathlib import Path

from . import pipeline
from .docs import read_doc
from .guard import normalize
from .schema import Report, Verdict

LOCATE_SPAN = 6


def baseline_path() -> Path:
    def version(p) -> tuple[int, ...]:  # baseline-v0.1.24.json; numeric, so 0.1.24 sorts after 0.1.9
        return tuple(int(x) for x in re.findall(r"\d+", p.name))

    files = sorted((p for p in resources.files("docstruth.data").iterdir() if p.name.endswith(".json")), key=version)
    if not files:
        raise FileNotFoundError("no baseline report packaged in docstruth/data/")
    return Path(str(files[-1]))


def relocate(lines: list[str], quote: str, hint: int) -> int | None:
    """Start line of `quote` (guard-normalized) in `lines`, the occurrence nearest `hint`; None if absent."""
    q = normalize(quote)
    if not q:
        return None
    hits = []
    for i in range(len(lines)):
        win = lines[i : i + LOCATE_SPAN]
        if q in normalize(" ".join(win)) and q not in normalize(" ".join(win[1:])):
            hits.append(i + 1)
    return min(hits, key=lambda n: abs(n - hint)) if hits else None


def allowed(v: Verdict, allow: list[str]) -> bool:
    """Exact match only: a claim id, `doc:line`, or the whole normalized quote (never a substring)."""
    keys = {k for k in (v.claim_id, f"{v.claim.doc}:{v.claim.line}", normalize(v.claim.quote)) if k}
    return any((a.strip() and a in keys) or (normalize(a) and normalize(a) in keys) for a in allow)


def recheck(report: Report, checkout: Path, version: str | None, out: Path) -> tuple[Report, list[tuple]]:
    version = version or report.openminion_version
    tag = f"v{version}"
    pipeline.ensure_checkout(checkout, tag)
    t0 = time.monotonic()
    items: list[pipeline.Item] = []
    delta: list[Verdict] = []
    lines_by: dict[str, list[str]] = {}
    origin: dict[int, Verdict] = {}
    for v in report.verdicts:
        if v.claim.doc not in lines_by:
            try:
                lines_by[v.claim.doc] = read_doc(checkout, tag, v.claim.doc)
            except subprocess.CalledProcessError:
                lines_by[v.claim.doc] = []  # the doc is gone at this tag: all its claims are doc_changed
        lines = lines_by[v.claim.doc]
        new_line = relocate(lines, v.claim.quote, v.claim.line)
        if new_line is None:
            delta.append(
                Verdict(
                    claim=v.claim,
                    claim_id=v.claim_id,
                    proposer=v.proposer,
                    verdict="UNCHECKABLE",
                    reason="doc_changed",
                    reason_text=f"the sentence is no longer verbatim in {v.claim.doc} at {tag} (was {report.docs_ref})",
                )
            )
            continue
        c = v.claim.model_copy(update={"line": new_line})
        it = pipeline.Item(c, v.proposer, v.claim_id)
        origin[id(c)] = v
        items.append(it)
    verdicts, rejections, info, _ = pipeline.judge_all(items, checkout, tag, version, out)
    changes = []
    for nv in verdicts:
        old = origin.get(id(nv.claim))
        if old and (old.verdict, old.reason) != (nv.verdict, nv.reason):
            changes.append((nv.claim_id or f"{nv.claim.doc}:{nv.claim.line}", old.verdict, nv.verdict, nv.reason))
    modes = {v.proposer for v in verdicts + delta}
    mode = "mixed" if len(modes) > 1 else ("live" if modes == {"model"} else "proposer=file")
    rep = pipeline.new_report(
        mode,
        version,
        checkout,
        tag,
        info,
        verdicts=verdicts,
        release_delta=delta,
        guard_rejections=rejections,
        provider_id=report.provider_id,
        model_id=report.model_id,
        census=report.census if version == report.openminion_version else [],
    )
    rep.wall_clock_s = round(time.monotonic() - t0, 1)
    rep.replayed_from = (
        f"{report.mode} run started {report.started_at.isoformat()} on openminion {report.openminion_version}"
        + (f" ({report.provider_id}/{report.model_id})" if report.provider_id else "")
    )
    if version == report.openminion_version and report.sections:
        # same release: keep the extraction record (it is what produced the claims) and recount per-section acceptance
        # with the current guard; recheck itself makes no model call
        acc = [v for v in verdicts if v.proposer == "model" and v.reason not in ("ungrounded_proposal", "qualified")]
        acc = [v for v in acc if v.claim.checker]
        sections = []
        for sr in report.sections:
            n = sum(v.claim.doc == sr.doc and sr.start - 2 <= v.claim.line <= sr.end + 2 for v in acc)
            sections.append(sr.model_copy(update={"guard_accepted": n, "ok": n > 0 and sr.claims > 0}))
        rep.sections, rep.section_failures, rep.sdk_calls = sections, report.section_failures, report.sdk_calls
        rep.model_calls, rep.started_at = report.model_calls, report.started_at
        rep.wall_clock_s = report.wall_clock_s  # the extraction run's wall clock, not the seconds-long re-check
    return rep, changes


def run(
    report_path: Path | None,
    checkout: Path,
    version: str | None,
    out: Path,
    allow_file: Path | None,
    fail_on_invalid: bool,
) -> int:
    path = report_path or baseline_path()
    saved = Report.model_validate_json(path.read_text())
    print(
        f"recheck {path.name}: saved at openminion {saved.openminion_version} ({saved.mode}); "
        f"checking at {version or saved.openminion_version}, no model"
    )
    rep, changes = recheck(saved, checkout, version, out)
    s = pipeline.write(rep, out)
    print(pipeline.totals_line(s))
    print(f"release_delta: {len(rep.release_delta)} saved claims whose sentence changed or vanished (doc_changed)")
    for cid, old, new, reason in changes:
        print(f"  changed: {cid}  {old} -> {new} ({reason})")
    if not changes:
        print("  no verdict changed")
    if fail_on_invalid:
        allow = [x.strip() for x in allow_file.read_text().splitlines()] if allow_file else []
        allow = [a for a in allow if a and not a.startswith("#")]
        bad = [v for v in rep.verdicts if v.verdict == "INVALID" and not allowed(v, allow)]
        for v in bad:
            print(f"  INVALID not in --allow-known: {v.claim_id or ''} {v.claim.doc}:{v.claim.line} {v.reason_text}")
        return 1 if bad else 0
    return 0
