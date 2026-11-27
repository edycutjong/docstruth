"""docstruth — the model proposes which sentences are claims and which checker applies; deterministic checkers decide.

docstruth run --claims FILE            model-free: committed claims through guard -> checker -> verdict (proposer=file)
docstruth run --model M [--sections …] live: an OpenMinion Agent extracts claims per heading section (proposer=model)
docstruth score REPORT --gold FILE …   precision/recall over proposer=model verdicts; harness regression for proposer=file
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
from pathlib import Path

from . import OPENMINION_PIN, __version__
from .sandbox import CACHE


def _installed_openminion() -> str:
    try:
        return importlib.metadata.version("openminion")
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def _cmd_run(a: argparse.Namespace) -> int:
    from . import pipeline

    out = Path(a.out)
    if a.claims:
        _, s = pipeline.run_claims(
            Path(a.claims), Path(a.docs), version=a.openminion, tag=a.docs_ref, out=out, with_census=not a.no_census
        )
    else:
        if not a.model:
            print("run: give --claims FILE (model-free) or --model PROVIDER/MODEL (live)", file=sys.stderr)
            return 2
        from . import extract

        _, s = extract.run_live(
            model=a.model,
            checkout=Path(a.docs),
            version=a.openminion,
            tag=a.docs_ref,
            out=out,
            pages=a.pages,
            sections=a.sections,
            max_calls=a.max_calls,
            rate_wait=a.rate_limit_wait,
            with_census=not a.no_census,
            path=a.path,
            home=Path(a.home) if a.home else None,
            since=a.since,
            merge=a.merge,
        )
    if a.fail_on_invalid and (s["invalid_reported_model"] + s["invalid_reported_file"]) > 0:
        return 1
    return 0


def _cmd_score(a: argparse.Namespace) -> int:
    from .schema import Report
    from .score import load_gold, score

    rep = Report.model_validate_json(Path(a.report).read_text())
    gold = load_gold([Path(g) for g in a.gold], Path(a.relocation) if a.relocation else None)
    audit = None
    if a.audit and Path(a.audit).exists():
        audit = [json.loads(x) for x in Path(a.audit).read_text().splitlines() if x.strip()]
    res = score(rep, gold, audit)
    out = Path(a.out) if a.out else Path(a.report).with_name("score.json")
    out.write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    pm, hr = res["proposer_model"], res["harness_regression"]
    summ = Path(a.report).with_name("summary.json")
    if summ.exists():  # architecture: summary.json carries the scored headline fields too
        sj = json.loads(summ.read_text())
        sj.update(
            precision_audit=pm["precision_audit"],
            precision_gold=pm["precision_gold"],
            recall_gold_n_of_m=pm["recall_gold_n_of_m"],
            harness_regression_k_of_n=hr["k_of_n"],
        )
        summ.write_text(json.dumps(sj, indent=1, sort_keys=True) + "\n")
    print(
        f"proposer=model: {pm['verdicts']} verdicts · precision_gold {pm['precision_gold']} · recall_gold "
        f"{pm['recall_gold_n_of_m']} · matched {pm['matched']} / missed {pm['missed']} / extra {pm['extra']}"
    )
    print(f"harness regression (proposer=file): {hr['k_of_n']} verdicts reproduce the labels")
    print(f"wrote {out}")
    if summ.exists() and out.parent == summ.parent:
        from .render import write_html

        print(f"wrote {write_html(summ.parent)}")
    return 0


def _cmd_render(a: argparse.Namespace) -> int:
    from .render import write_html

    print(f"wrote {write_html(Path(a.run_dir))}")
    return 0


def _cmd_recheck(a: argparse.Namespace) -> int:
    from . import recheck

    return recheck.run(
        Path(a.report) if a.report else None,
        Path(a.docs),
        a.openminion,
        Path(a.out),
        Path(a.allow_known) if a.allow_known else None,
        a.fail_on_invalid,
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="docstruth", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument(
        "--version",
        action="version",
        version=f"docstruth {__version__} (openminion pin {OPENMINION_PIN}, installed {_installed_openminion()})",
    )
    sub = p.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="extract (or load) claims and check them against the release")
    r.add_argument("--claims", help="JSONL of {claim_id, claim}: model-free path, proposer=file")
    r.add_argument("--model", help="live path: OpenMinion model id, e.g. gemini/gemini-4-hydrogen")
    r.add_argument("--docs", default=str(CACHE / "openminion"), help="local OpenMinion git checkout (cloned if absent)")
    r.add_argument("--docs-ref", default=None, help="docs tag (default v<openminion version>)")
    r.add_argument("--openminion", default=OPENMINION_PIN, help="version under test, installed in the sandbox venv")
    r.add_argument("--pages", nargs="*", default=None, help="docs to read (default: the 3 MVP docs)")
    r.add_argument("--sections", default=None, help="evidence/g2.json-style JSON file of {doc,start,end} sections")
    r.add_argument("--max-calls", type=int, default=None, help="stop starting new sections after N LLM calls")
    r.add_argument(
        "--rate-limit-wait",
        type=int,
        default=0,
        help="on a 429, wait N seconds and retry the section (at most 6 times per run); 0 = stop at the first 429",
    )
    r.add_argument("--since", default=None, help="live only: extract just the sections changed since this git ref")
    r.add_argument("--merge", default=None, help="with --since: fold the run into this saved report.json")
    r.add_argument("--path", choices=["baseline", "fanout"], default="baseline", help="extraction path (live only)")
    r.add_argument("--home", default=None, help="OpenMinion home root for the live agent (default <out>/.home)")
    r.add_argument("--out", default="out", help="output directory")
    r.add_argument("--no-census", action="store_true", help="skip the companion-CLI census")
    r.add_argument("--fail-on-invalid", action="store_true", help="exit 1 if any INVALID")
    r.set_defaults(func=_cmd_run)

    rc = sub.add_parser("recheck", help="re-check a saved report with no model (optionally on another release)")
    rc.add_argument("report", nargs="?", default=None, help="report.json (default: the packaged baseline)")
    rc.add_argument("--openminion", default=None, help="version to check against (default: the report's)")
    rc.add_argument("--docs", default=str(CACHE / "openminion"), help="local OpenMinion git checkout")
    rc.add_argument("--allow-known", default=None, help="file of INVALIDs already filed upstream")
    rc.add_argument("--fail-on-invalid", action="store_true")
    rc.add_argument("--out", default="out-recheck")
    rc.set_defaults(func=_cmd_recheck)

    s = sub.add_parser("score", help="score a report against gold labels")
    s.add_argument("report")
    s.add_argument("--gold", nargs="+", required=True)
    s.add_argument("--relocation", default=None, help="claims-v<pin>.json (relocated lines)")
    s.add_argument("--audit", default=None, help="audit.jsonl")
    s.add_argument("--out", default=None)
    s.set_defaults(func=_cmd_score)

    h = sub.add_parser("render", help="write report.html next to a saved report.json (static, works offline)")
    h.add_argument("run_dir", help="directory holding report.json + summary.json (+ score.json)")
    h.set_defaults(func=_cmd_render)

    a = p.parse_args(argv)
    if not getattr(a, "func", None):
        p.print_help()
        return 0
    if a.cmd == "run":
        if a.claims and (a.since or a.merge or a.model):
            p.error("--claims is the model-free path; --model/--since/--merge belong to a live run")
        if a.merge and not a.since:
            p.error("--merge needs --since")
    from subprocess import CalledProcessError

    from .sandbox import SandboxUnavailable

    try:
        return a.func(a)
    except (CalledProcessError, RuntimeError, SandboxUnavailable, FileNotFoundError, ValueError) as e:
        print(f"docstruth: setup error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
