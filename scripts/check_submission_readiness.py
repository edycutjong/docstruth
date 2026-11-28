"""Fail on anything a judge could catch before they run a command: placeholders, missing evidence, README numbers that do not grep, a
missing video link, and kitchen vocabulary in judge-facing copy.

    python scripts/check_submission_readiness.py [--phase p1c|final] [--extra FILE ...] [--pytest-count]

Checked, in judge-facing copy (README.md, DEMO.md, BUILDING_BLOCKS_TESTED.md, WHAT_WE_LEARNED.md, ARCHITECTURE.md, plus --extra files;
text inside <!-- ... --> comments is draft notes and is skipped):
  1. placeholders: TODO, TBD, FIXME, XXX, lorem, <ALL_CAPS>, [VIDEO ...], YOUR_...
  2. kitchen vocabulary: `Gate G2`, `QA r<n>`, `a2a`, phase ids (P0a..P7), and a bare claim id `g<n>` outside backticks and link targets
     (a path such as `evidence/g2.json` is allowed; a sentence that says "g44" is not)
  3. numbers: every figure of 2+ digits or with a decimal, outside code spans, URLs and version strings (0.1.24), must appear as a token in
     evidence/ or findings/ text, or be the pytest test count (--pytest-count)
  4. required files exist; the video link (youtube / youtu.be / vimeo / loom) is in README.md
The vocabulary list and the number check are NOT exhaustive: a number passes if the same digits appear anywhere in evidence/ or findings/ (a wrong claim built from a real number is not caught), so evidence-reviewer stays the fact check.
--phase p1c lists the P2 files and the video link as PENDING instead of FAIL. Exit 1 on any FAIL.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COPY = ["README.md", "DEMO.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md", "ARCHITECTURE.md"]
PENDING_P1C = ["DEMO.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md"]
PLACEHOLDER = re.compile(
    r"\b(TODO|TBD|FIXME|XXX)\b|lorem ipsum|(?-i:<[A-Z][A-Z0-9_ ]{2,}>)|\[VIDEO[^\]]*\]|\bYOUR_[A-Z_]+", re.I
)
KITCHEN = [
    (
        re.compile(
            r"Gate G2|\bQA r\d|\ba2a\b|autopilot|HUMAN-TODO|hand-found|hand-labelled|decision\.md|specs?/(spec|progress)\.md|"
            r"progress\.md|\bCI is green|\bgreen CI|\bCI (?:passes|passing)|review round",
            re.I,
        ),
        "kitchen vocabulary",
    ),
    (re.compile(r"\bG[12]\b"), "kitchen gate id"),
    (re.compile(r"\bP[0-7][a-g]?\b(?![-/\w]|\.\w)"), "phase id"),
]
CLAIM_ID = re.compile(r"\bg\d+\b")
NUMBER = re.compile(r"(?<![\w./:#-])\d[\d,]*(?:\.\d+)?(?![\w/-])")
VIDEO = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be|vimeo\.com|loom\.com)/\S+")
FENCE = re.compile(r"^\s*(```|~~~)")


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def prose_lines(text: str):
    """(line number, line) outside fenced code blocks."""
    fenced = False
    for n, line in enumerate(strip_comments(text).splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            yield n, line


def evidence_tokens() -> set[str]:
    toks: set[str] = set()
    for base in ("evidence", "findings"):
        for p in (ROOT / base).rglob("*"):
            if p.is_file() and p.suffix in {".json", ".jsonl", ".txt"} and p.stat().st_size < 5_000_000:
                toks.update(re.findall(r"\d[\d,]*(?:\.\d+)?", p.read_text(errors="ignore")))
    return {t.strip(",") for t in toks}


def pytest_count() -> str | None:
    p = subprocess.run(
        ["uv", "run", "--frozen", "--quiet", "pytest", "--collect-only", "-q"], capture_output=True, text=True, cwd=ROOT
    )
    m = re.search(r"(\d+) tests? collected", p.stdout)
    return m.group(1) if m else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--phase", choices=["p1c", "final"], default="final")
    ap.add_argument("--extra", nargs="*", default=[], help="more judge-facing files (relative to build/ or absolute)")
    ap.add_argument(
        "--pytest-count", action="store_true", help="also accept the live pytest test count as a known number"
    )
    a = ap.parse_args(argv)
    fails: list[str] = []
    pending: list[str] = []
    notes: list[str] = []

    files = [ROOT / c for c in COPY] + [Path(x) if Path(x).is_absolute() else ROOT / x for x in a.extra]
    present = [f for f in files if f.exists()]
    for name in [
        "README.md",
        "LICENSE",
        "reproduce.sh",
        "findings/building-blocks.jsonl",
        "evidence/g2.json",
        "evidence/gold/labels.jsonl",
    ]:
        if not (ROOT / name).exists():
            fails.append(f"missing required file: {name}")
    runs = sorted((ROOT / "evidence").glob("run-*.json"))
    if not runs:
        fails.append("missing evidence/run-<version>.json")
    for d in sorted((ROOT / "evidence").glob("v*/")):
        if d.name.endswith("live") or re.fullmatch(r"v\d+\.\d+\.\d+", d.name):
            for f in ("report.json", "summary.json", "report.html"):
                if not (d / f).exists():
                    fails.append(f"missing evidence/{d.name}/{f}")
    for name in PENDING_P1C:
        if not (ROOT / name).exists():
            (pending if a.phase == "p1c" else fails).append(f"missing judge-facing file: {name}")

    known = evidence_tokens()
    if a.pytest_count:
        c = pytest_count()
        if c:
            known.add(c)
            notes.append(f"pytest test count {c} accepted as a known number")
    for f in present:
        rel = f.relative_to(ROOT) if f.is_relative_to(ROOT) else f
        text = f.read_text()
        if a.pytest_count and notes and (m := re.search(r"\b(\d+) (?:tests|passing tests)\b", text)):
            live = next((x.split()[3] for x in notes if x.startswith("pytest test count")), None)
            if live and m.group(1) != live:
                fails.append(f"{rel}: states {m.group(1)} tests, pytest collects {live}")
        for n, line in enumerate(strip_comments(text).splitlines(), 1):  # placeholders count inside fenced blocks too
            if m := PLACEHOLDER.search(line):
                fails.append(f"{rel}:{n}: placeholder: {m.group(0)!r}")
        for n, line in prose_lines(text):
            for rx, why in KITCHEN:
                m = rx.search(line)
                if m:
                    fails.append(f"{rel}:{n}: {why}: {m.group(0)!r}")
            bare = re.sub(r"`[^`]*`|\]\([^)]*\)|https?://\S+", " ", line)
            m = CLAIM_ID.search(bare)
            if m:
                fails.append(f"{rel}:{n}: bare claim id {m.group(0)!r} outside backticks")
            scrub = re.sub(r"`[^`]*`|\]\([^)]*\)|https?://\S+|\b\d+\.\d+\.\d+\b|\b20\d\d-\d\d-\d\d\b", " ", line)
            for m1 in re.finditer(
                r"(?<![\w./:#-])(\d)\s+(?:INVALIDs?|VALIDs?|new bugs?|bugs?|claims?|sections?|tests?)\b", scrub
            ):
                if m1.group(1) not in known:
                    fails.append(
                        f"{rel}:{n}: number {m1.group(1)!r} next to a result word is not in evidence/ or findings/"
                    )
            for num in NUMBER.findall(scrub):
                bare_num = num.strip(",")
                if (len(bare_num.replace(",", "").replace(".", "")) >= 2 or "." in bare_num) and bare_num not in known:
                    fails.append(f"{rel}:{n}: number {num!r} is not in evidence/ or findings/")
    # kitchen vocabulary anywhere in tracked text (code comments, tests, evidence notes): judges read the repo, not only the README
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout.split()
    skip = {"scripts/check_submission_readiness.py", "tests/test_readiness_script.py", "uv.lock"}
    for rel_path in tracked:
        fp = ROOT / rel_path
        if rel_path in skip or fp.suffix in {".png", ".svg", ".html", ".patch", ".lock"} or not fp.is_file():
            continue
        try:
            body = fp.read_text()
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(body.splitlines(), 1):
            for rx, why in KITCHEN:
                m = rx.search(line)
                if m:
                    fails.append(f"{rel_path}:{n}: {why} in tracked text: {m.group(0)!r}")
    readme = ROOT / "README.md"
    if readme.exists() and not VIDEO.search(strip_comments(readme.read_text())):
        (pending if a.phase == "p1c" else fails).append(
            "README.md: no demo video link (youtube / youtu.be / vimeo / loom)"
        )

    for n in notes:
        print(f"NOTE  {n}")
    for p in pending:
        print(f"PENDING  {p}")
    for f in fails:
        print(f"FAIL  {f}")
    print(f"readiness ({a.phase}): {len(fails)} fail · {len(pending)} pending · {len(present)} judge-facing files read")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
