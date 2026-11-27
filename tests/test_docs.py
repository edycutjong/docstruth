import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from relocate import relocate  # noqa: E402

from docstruth.docs import enclosing_section, heading_sections, locate, normalize  # noqa: E402

DOC = [
    "# Title",  # 1
    "",  # 2
    "## Defaults",  # 3
    "| Setting | Default |",  # 4
    "| `runtime.max` | `6` |",  # 5
    "```bash",  # 6
    "# not a heading",  # 7
    "```",  # 8
    "### Sub",  # 9
    "The value is",  # 10
    "split across lines.",  # 11
    "## Next",  # 12
    "end",  # 13
]


def test_normalize_strips_markup():
    assert normalize("`runtime.max` | `6`") == "runtime.max 6"
    assert normalize("a\n  *b*  ") == "a b"


def test_locate_table_row_and_multiline_quote():
    assert locate(DOC, "`runtime.max` | `6`") == 5
    assert locate(DOC, "The value is\nsplit across lines.") == 10
    assert locate(DOC, "missing sentence") is None
    assert locate(DOC, "") is None


def test_heading_sections_skip_fenced_code():
    secs = heading_sections("x.md", DOC)
    assert [(s.start, s.end) for s in secs] == [(1, 13), (3, 11), (9, 11), (12, 13)]
    assert enclosing_section("x.md", DOC, 10).start == 9
    assert enclosing_section("x.md", DOC, 5).heading == "## Defaults"


def test_relocate_statuses():
    labels = [
        {"id": "a", "doc": "x.md", "line": 5, "quote": "`runtime.max` | `6`"},
        {"id": "b", "doc": "x.md", "line": 2, "quote": "The value is split across lines."},
        {"id": "c", "doc": "x.md", "line": 1, "quote": "gone"},
    ]
    rows = {r["id"]: r for r in relocate(labels, lambda doc: DOC)}
    assert rows["a"]["status"] == "within_2" and rows["a"]["line_at_tag"] == 5
    assert rows["b"]["status"] == "moved" and rows["b"]["moved"] == 8
    assert rows["c"]["status"] == "not_verbatim" and rows["c"]["line_at_tag"] is None


def test_frozen_gold_set_is_intact():
    raw = (ROOT / "evidence/gold/labels.jsonl").read_bytes()
    import hashlib

    assert hashlib.sha256(raw).hexdigest().startswith("8ab2b0ab")
    labels = [json.loads(line) for line in raw.decode().splitlines()]
    assert len(labels) == 53
    verdicts = [label["expected"] for label in labels]
    assert (verdicts.count("VALID"), verdicts.count("UNCHECKABLE"), verdicts.count("INVALID")) == (42, 8, 3)


def test_relocation_file_matches_frozen_set():
    rel = json.loads((ROOT / "evidence/gold/claims-v0.1.24.json").read_text())
    assert rel["counts"] == {"labels": 53, "within_2": 38, "moved": 15, "not_verbatim": 0}
    assert rel["labels_sha256"].startswith("8ab2b0ab")
