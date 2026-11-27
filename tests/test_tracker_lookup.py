"""tracker_lookup appends to tracker.json: earlier queries stay on record, a repeated query is replaced (gh is faked)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location("tl", ROOT / "scripts" / "tracker_lookup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _run_dir(tmp_path):
    inv = {
        "claim_id": "g44",
        "verdict": "INVALID",
        "claim": {"checker": "cli_accepts", "args": {"command": "sessctl"}},
    }
    (tmp_path / "report.json").write_text(json.dumps({"openminion_version": "0.1.24", "verdicts": [inv]}))
    (tmp_path / "summary.json").write_text(json.dumps({}))


def test_search_terms_append_and_record_query_and_date(tmp_path, monkeypatch):
    tl = _load()
    _run_dir(tmp_path)
    hits = {"sessctl": [{"number": 1, "title": "t", "state": "open", "url": "u"}], "daemon_registry": [], "retry": []}
    monkeypatch.setattr(tl, "search", lambda q: hits[q])
    assert tl.main([str(tmp_path), "--term", "daemon_registry"]) == 0
    assert tl.main([str(tmp_path), "--term", "retry"]) == 0
    t = json.loads((tmp_path / "tracker.json").read_text())
    assert [s["query"] for s in t["searches"]] == ["daemon_registry", "sessctl", "retry"]  # earlier terms kept
    empty = next(s for s in t["searches"] if s["query"] == "daemon_registry")
    assert empty["hits"] == [] and empty["note"].startswith("no matching issue found (query 'daemon_registry'")
    assert all(s["date"] for s in t["searches"])


def test_apply_sets_known_issue_only_for_named_claims(tmp_path, monkeypatch):
    tl = _load()
    _run_dir(tmp_path)
    monkeypatch.setattr(tl, "search", lambda q: [{"number": 826, "title": "other", "state": "open", "url": "u"}])
    assert tl.main([str(tmp_path), "--apply"]) == 0  # a keyword hit is not a duplicate
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["invalid_new"] == 1 and s["invalid_known"] == 0
    assert tl.main([str(tmp_path), "--apply", "--known", "g44=#900"]) == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["invalid_new"] == 0 and s["invalid_known"] == 1
