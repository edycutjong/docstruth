"""Relocate the frozen gold labels to a newer OpenMinion tag.

The frozen set (`evidence/gold/labels.jsonl`, written against v0.1.21) is never edited. This script finds where each
quote sits at TAG and writes `evidence/gold/claims-<TAG>.json`: the frozen fields plus `line_at_tag`, `moved`
and `status`.

Normalization: backticks, '*' and '|' become spaces, whitespace collapses. A quote is located at the first line i such
that the normalized text of lines i..i+5 contains it and lines i+1..i+5 do not (see docstruth/docs.py).

Usage:  python scripts/relocate.py --checkout PATH [--tag v0.1.24] [--labels evidence/gold/labels.jsonl] [--out FILE]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from docstruth.docs import doc_path, locate, read_doc  # noqa: E402


def relocate(labels: list[dict], read) -> list[dict]:
    """`read(doc) -> list[str]` returns the doc's lines at the target tag."""
    rows = []
    for label in labels:
        at = locate(read(doc_path(label["doc"])), label["quote"])
        if at is None:
            status = "not_verbatim"
        elif abs(at - label["line"]) > 2:
            status = "moved"
        else:
            status = "within_2"
        rows.append({**label, "line_at_tag": at, "moved": None if at is None else at - label["line"], "status": status})
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--checkout", required=True, type=Path, help="local OpenMinion git checkout with tags fetched")
    p.add_argument("--tag", default="v0.1.24")
    p.add_argument("--labels", default=ROOT / "evidence/gold/labels.jsonl", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)

    raw = a.labels.read_bytes()
    labels = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    cache: dict[str, list[str]] = {}

    def read(doc: str) -> list[str]:
        if doc not in cache:
            cache[doc] = read_doc(a.checkout, a.tag, doc)
        return cache[doc]

    rows = relocate(labels, read)
    counts = {s: sum(r["status"] == s for r in rows) for s in ("within_2", "moved", "not_verbatim")}
    out = a.out or ROOT / f"evidence/gold/claims-{a.tag}.json"
    out.write_text(
        json.dumps(
            {
                "tag": a.tag,
                "labels_file": str(a.labels.relative_to(ROOT)) if a.labels.is_relative_to(ROOT) else str(a.labels),
                "labels_sha256": hashlib.sha256(raw).hexdigest(),
                "rule": "normalize: [`*|] -> space, collapse whitespace; start line = first i where lines i..i+5 "
                "contain the quote and i+1..i+5 do not",
                "generated_by": "scripts/relocate.py",
                "counts": {"labels": len(rows), **counts},
                "claims": rows,
            },
            indent=1,
        )
        + "\n"
    )
    moved = " ".join(f"{r['id']} {r['line']}->{r['line_at_tag']}" for r in rows if r["status"] == "moved")
    print(
        f"tag {a.tag}: {len(rows)} labels · verbatim within ±2 lines: {counts['within_2']} · "
        f"verbatim, moved > 2 lines: {counts['moved']} · not verbatim: {counts['not_verbatim']}"
    )
    print("moved:", moved)
    return 0 if counts["not_verbatim"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
