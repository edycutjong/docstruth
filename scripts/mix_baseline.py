"""Package the recheck baseline as one mixed report: the proposer=file run (AI-assisted-labelled claims) plus the live
proposer=model run, both at the same openminion version and docs commit. Verdicts are copied, never recomputed.

    python scripts/mix_baseline.py evidence/v0.1.24/report.json evidence/v0.1.24-live/report.json \
        docstruth/data/baseline-v0.1.24.json
"""

from __future__ import annotations

import sys
from pathlib import Path

from docstruth.schema import Report


def main(file_report: str, live_report: str, out: str) -> int:
    f = Report.model_validate_json(Path(file_report).read_text())
    m = Report.model_validate_json(Path(live_report).read_text())
    if (f.openminion_version, f.docs_commit) != (m.openminion_version, m.docs_commit):
        raise SystemExit("the two reports measure different versions or docs commits")
    mixed = m.model_copy(
        update={
            "mode": "mixed",
            "verdicts": f.verdicts + m.verdicts,
            "guard_rejections": f.guard_rejections + m.guard_rejections,
            "release_delta": f.release_delta + m.release_delta,
            "census": m.census or f.census,
            "wall_clock_s": round(f.wall_clock_s + m.wall_clock_s, 1),
        }
    )
    Path(out).write_text(mixed.model_dump_json(indent=1) + "\n")
    print(
        f"{out}: mixed · {len(f.verdicts)} file + {len(m.verdicts)} model verdicts · openminion {m.openminion_version}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
