"""Collect the headline numbers of one evidence run into evidence/run-<version>.json (every figure the README or a video
may quote comes from here, tagged with the openminion version it was measured on).

    python scripts/summarize.py evidence/v0.1.24
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(run_dir: str) -> int:
    d = Path(run_dir)
    s = json.loads((d / "summary.json").read_text())
    sc = json.loads((d / "score.json").read_text()) if (d / "score.json").exists() else {}
    rep = json.loads((d / "report.json").read_text())
    hr = sc.get("harness_regression", {})
    pm = sc.get("proposer_model", {})
    out = {
        "openminion_version": s["version"],
        "docs_ref": s["docs_ref"],
        "docs_commit": rep["docs_commit"],
        "mode": s["mode"],
        "measured_at": rep["started_at"],
        "run_dir": str(d.resolve().relative_to(ROOT)) if d.resolve().is_relative_to(ROOT) else d.name,
        "sections_ok_of_total": (
            f"{s['sections_ok']}/{s['sections_total']}" if s.get("sections_total") else "n/a (no model ran)"
        ),
        "claims": s["claims"],
        "claims_proposer_model": s["claims_proposer_model"],
        "claims_proposer_file": s["claims_proposer_file"],
        "valid": s["valid"],
        "invalid_reported_model": s["invalid_reported_model"],
        "invalid_reported_file": s["invalid_reported_file"],
        "refused_k": s["refused_k"],
        "refused_k_by_reason": s["refused_k_by_reason"],
        "not_claims": s["not_claims"],
        "guard_rejections_model": s["guard_rejections"],
        "guard_rejections_file": s.get("guard_rejections_file", 0),
        "census": f"docs name {s['census_named']} companion CLIs; {s['census_start']} start on a base install",
        "census_fails": [c["script"] for c in rep.get("census", []) if c["verdict"] == "fails"],
        "census_timeout": s.get("census_timeout", 0),  # a timed-out check is neither "starts" nor "fails"
        "precision_gold_model": pm.get("precision_gold"),
        "recall_gold_model": pm.get("recall_gold_n_of_m"),
        "harness_regression_file": hr.get("k_of_n"),
        "sandbox_extras_installed": s["sandbox"]["extras_installed"],
        "model_calls": s.get("model_calls", 0),
        "wall_clock_s": rep["wall_clock_s"],
    }
    if s["mode"] != "proposer=file":
        conf = pm.get("confusion_gold_x_verdict", {})
        out.update(
            provider_id=rep.get("provider_id"),
            model_id=rep.get("model_id"),
            section_errors_by_type=s.get("section_errors_by_type", {}),
            gold_matched=pm.get("matched"),
            gold_total=(pm.get("matched") or 0) + (pm.get("missed") or 0),
            extra_not_in_gold=pm.get("extra"),
            confusion_gold_x_verdict=conf,
            # a labelled VALID or UNCHECKABLE sentence that came out INVALID: the error a truth tool must not make
            false_invalid_vs_gold=sum(conf.get(g, {}).get("INVALID", 0) for g in ("VALID", "UNCHECKABLE", "NOT_RUN")),
        )
    suffix = "" if s["mode"] == "proposer=file" else f"-{s['mode']}"
    path = ROOT / "evidence" / f"run-{s['version']}{suffix}.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {path.relative_to(ROOT)}")
    for k in (
        "mode",
        "sections_ok_of_total",
        "claims",
        "valid",
        "invalid_reported_model",
        "invalid_reported_file",
        "refused_k",
        "census",
        "harness_regression_file",
    ):
        print(f"  {k}: {out[k]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "evidence/v0.1.24"))
