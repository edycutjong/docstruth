"""Doc access at a pinned upstream tag: read a doc, locate a quote, split heading sections.

Everything here is deterministic. A doc is read with `git show <tag>:<path>` from a local OpenMinion checkout, so
results are tied to an exact release, never to a moving branch.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_STRIP = re.compile(r"[`*|]")
_SPACE = re.compile(r"\s+")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+\S")
LOCATE_WINDOW = 6  # a quote may span up to 6 source lines


def normalize(text: str) -> str:
    """Backticks, '*' and '|' become spaces; whitespace collapses. Same rule as the frozen-label relocation."""
    return _SPACE.sub(" ", _STRIP.sub(" ", text)).strip()


def locate(lines: list[str], quote: str) -> int | None:
    """1-based line where `quote` starts, or None.

    Line i is the start when the normalized text of lines i..i+5 contains the quote and lines i+1..i+5 do not.
    """
    q = normalize(quote)
    if not q:
        return None
    for i in range(len(lines)):
        window = lines[i : i + LOCATE_WINDOW]
        if q in normalize(" ".join(window)) and q not in normalize(" ".join(window[1:])):
            return i + 1
    return None


def doc_path(doc: str) -> str:
    """'turn-budgets.md' or 'docs/turn-budgets.md' -> 'docs/turn-budgets.md'."""
    return "docs/" + doc.split("docs/")[-1]


def read_doc(checkout: Path, tag: str, doc: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(checkout), "show", f"{tag}:{doc_path(doc)}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out.splitlines()


@dataclass(frozen=True)
class Section:
    doc: str
    start: int  # 1-based, the heading line
    end: int  # 1-based, inclusive
    heading: str

    def as_dict(self) -> dict:
        return {"doc": self.doc, "start": self.start, "end": self.end, "heading": self.heading}


def heading_sections(doc: str, lines: list[str]) -> list[Section]:
    """Split a Markdown doc into heading sections. '#' lines inside fenced code blocks are not headings."""
    starts: list[tuple[int, int, str]] = []
    in_fence = False
    for n, line in enumerate(lines, 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            m = _HEADING.match(line)
            if m:
                starts.append((n, len(m.group(1)), line.strip()))
    sections = []
    for k, (n, level, text) in enumerate(starts):
        end = len(lines)
        for n2, level2, _ in starts[k + 1 :]:
            if level2 <= level:
                end = n2 - 1
                break
        sections.append(Section(doc, n, end, text))
    return sections


def enclosing_section(doc: str, lines: list[str], line_no: int) -> Section | None:
    """The innermost heading section that contains `line_no`."""
    best = None
    for s in heading_sections(doc, lines):
        if s.start <= line_no <= s.end and (best is None or s.start >= best.start):
            best = s
    return best


def changed_hunks(checkout: Path, old: str, new: str, doc: str) -> list[tuple[int, int]]:
    """(start, count) of added-line ranges in `new` from `git diff -U0 old new -- doc`."""
    out = subprocess.run(
        ["git", "-C", str(checkout), "diff", "-U0", old, new, "--", doc_path(doc)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    hunks = []
    for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", out, re.M):
        start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
        hunks.append((start, count))
    return hunks
