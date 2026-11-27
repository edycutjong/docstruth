"""The checkers + verdict layer see a planted falsehood (model-free; real CLI in the sandbox venv)."""

import importlib.util
import json
from pathlib import Path

from docstruth import OPENMINION_PIN, pipeline

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("make_tripwire", ROOT / "scripts" / "make_tripwire.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_tripwire_mutations_are_invalid_and_controls_valid(sb, tmp_path):
    mt = _load()
    pipeline.ensure_checkout(mt.CACHE / "openminion", f"v{OPENMINION_PIN}")
    expected = mt.build(tmp_path)
    rep, s = pipeline.run_claims(
        tmp_path / "claims.jsonl", tmp_path / "repo", tag=f"v{OPENMINION_PIN}", out=tmp_path / "out", with_census=False
    )
    got = {v.claim_id: v.verdict for v in rep.verdicts}
    assert got == expected, json.dumps({k: (got.get(k), expected[k]) for k in expected if got.get(k) != expected[k]})
    assert s["invalid_reported_file"] == sum(v == "INVALID" for v in expected.values())
    assert s["guard_rejections_file"] == 0


def test_tripwire_is_deterministic(tmp_path):
    mt = _load()
    pipeline.ensure_checkout(mt.CACHE / "openminion", f"v{OPENMINION_PIN}")
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    mt.build(a)
    mt.build(b)
    assert (a / "claims.jsonl").read_text() == (b / "claims.jsonl").read_text()
    assert (a / "repo" / "docs" / "turn-budgets.md").read_text() == (
        b / "repo" / "docs" / "turn-budgets.md"
    ).read_text()
