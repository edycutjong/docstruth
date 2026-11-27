"""Resolve the 4 canonical sections of the extraction experiment at a tag, deterministically.

1. turn-budgets.md: the heading section holding the defaults table (anchor: the `max_tools_per_turn` row).
2. getting-started.md: the config export/import passage, from "To move an existing setup" to the end of its paragraph
   block (it has no heading of its own; its enclosing heading section is ~260 lines and mostly unrelated).
3. runtime-surfaces.md: the heading section listing the companion operator CLIs (anchor: the `sessctl` item).
4. computed, not chosen: `git diff -U0 BASE TAG -- docs/turn-budgets.md`, hunks outside section 1 ranked by added lines
   (ties: the first), and the enclosing heading section of the winning hunk.

Usage: python scripts/g2_sections.py --checkout PATH [--tag v0.1.24] [--base v0.1.21]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docstruth.docs import changed_hunks, enclosing_section, read_doc  # noqa: E402


def _find(lines: list[str], needle: str) -> int:
    for n, line in enumerate(lines, 1):
        if needle in line:
            return n
    raise LookupError(f"anchor not found: {needle!r}")


def resolve(checkout: Path, tag: str, base: str) -> list[dict]:
    tb = read_doc(checkout, tag, "turn-budgets.md")
    gs = read_doc(checkout, tag, "getting-started.md")
    rs = read_doc(checkout, tag, "runtime-surfaces.md")

    s1 = enclosing_section("turn-budgets.md", tb, _find(tb, "`runtime.tool_selection.max_tools_per_turn`"))

    start2 = _find(gs, "To move an existing setup")
    end2 = _find(gs[start2 - 1 :], "address an early stop") + start2 - 1  # the passage spans two code blocks
    s3 = enclosing_section("runtime-surfaces.md", rs, _find(rs, "`sessctl`"))

    hunks = [(start, count) for start, count in changed_hunks(checkout, base, tag, "turn-budgets.md") if count > 0]
    outside = [(start, count) for start, count in hunks if not (s1.start <= start <= s1.end)]
    if not outside:
        raise LookupError("no changed hunk outside section 1")
    best = max(outside, key=lambda h: h[1])  # max() keeps the first on ties
    s4 = enclosing_section("turn-budgets.md", tb, best[0])

    return [
        {"id": 1, **s1.as_dict(), "rule": "heading section holding the defaults table"},
        {
            "id": 2,
            "doc": "getting-started.md",
            "start": start2,
            "end": end2,
            "heading": "(config export/import passage)",
            "rule": "from 'To move an existing setup' to 'address an early stop'",
        },
        {"id": 3, **s3.as_dict(), "rule": "heading section holding the `sessctl` item"},
        {
            "id": 4,
            **s4.as_dict(),
            "rule": f"largest added hunk outside section 1 in git diff -U0 {base} {tag}",
            "hunk": {"start": best[0], "added_lines": best[1]},
        },
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--checkout", required=True, type=Path)
    ap.add_argument("--tag", default="v0.1.24")
    ap.add_argument("--base", default="v0.1.21")
    a = ap.parse_args(argv)
    print(json.dumps(resolve(a.checkout, a.tag, a.base), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
