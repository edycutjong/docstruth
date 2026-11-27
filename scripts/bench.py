"""Latency, call counts and throughput of one saved run, from its report.json (nothing is re-run).

    python scripts/bench.py evidence/v0.1.24-live [--out evidence/v0.1.24-live/bench.json]

Per-section extraction latency (one row per model section call), per-checker latency (one row per observation, so a verdict has two),
model calls, wall clock and claims/minute. p50/p95 are printed only when n >= 10; below that the raw durations and n are shown, never a
percentile of a handful of points.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def stats(ms: list[int]) -> dict:
    d = {"n": len(ms), "raw_ms": sorted(ms)}
    if len(ms) >= 10:
        q = statistics.quantiles(ms, n=100, method="inclusive")
        d["p50_ms"], d["p95_ms"] = round(statistics.median(ms)), round(q[94])
    else:
        d["percentiles"] = "not reported: n < 10"
    return d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    d = Path(a.run_dir)
    rep = json.loads((d / "report.json").read_text())
    summ = json.loads((d / "summary.json").read_text())
    ext = [c["duration_ms"] for c in rep["sdk_calls"] if c.get("block") == "extract" and c.get("duration_ms")]
    by_checker: dict[str, list[int]] = defaultdict(list)
    for v in rep["verdicts"]:
        ck = v["claim"].get("checker")
        for o in v.get("observations", []):
            if o.get("status") == "ran" and ck:
                by_checker[ck].append(o.get("duration_ms", 0))
    wall = rep["wall_clock_s"]
    out = {
        "openminion_version": rep["openminion_version"],
        "mode": rep["mode"],
        "provider_id": rep.get("provider_id"),
        "model_id": rep.get("model_id"),
        "measured_at": rep["started_at"],
        "wall_clock_s": wall,
        "model_calls": rep["model_calls"],
        "claims": summ["claims"],
        "claims_per_min": round(summ["claims"] / (wall / 60), 1) if wall else None,
        "extraction_per_section_call": stats(ext),
        "checker_per_observation": {k: stats(v) for k, v in sorted(by_checker.items())},
    }
    dest = Path(a.out) if a.out else d / "bench.json"
    dest.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(
        f"{dest}: wall {wall} s · {summ['claims']} claims · {out['claims_per_min']} claims/min · "
        f"{rep['model_calls']} model calls · {len(ext)} extraction calls · checkers {', '.join(f'{k} n={len(v)}' for k, v in sorted(by_checker.items()))}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
