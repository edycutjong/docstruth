"""The live extraction path on OpenMinion's built-in echo provider (no key, no network).

`echo` replies with the message it was sent, so a section whose text holds a ClaimList JSON line makes the SDK return
that object through `output_type=ClaimList`; a plain section makes it raise AgentOutputValidationError and walks the
recovery ladder to a visible failure row. This proves the SDK plumbing and the ladder, not model quality.
"""

import json

import pytest

from docstruth import extract
from docstruth.docs import Section
from docstruth.schema import ClaimList


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    return extract.prepare_home("echo", "echo", tmp_path / "home")


def test_parse_model():
    assert extract.parse_model("gemini:gemini-4-hydrogen") == ("gemini", "gemini-4-hydrogen")
    assert extract.parse_model("openrouter/x/y:free") == ("openrouter", "x/y:free")
    with pytest.raises(ValueError):
        extract.parse_model("nomodel")


def test_salvage_finds_a_validating_object_behind_a_prefix():
    raw = 'openminion: task_update(x) {"action": "respond"} then {"claims": [{"doc": "d", "line": 3, "quote": "q"}]}'
    got = extract.salvage(raw)
    assert isinstance(got, ClaimList) and got.claims[0].line == 3
    assert extract.salvage('openminion: [{"doc": "d", "line": 1, "quote": "q"}]').claims[0].quote == "q"
    assert extract.salvage("openminion: no claims here") is None


def test_echo_turn_returns_typed_claims_and_records_the_sdk_call(live, tmp_path):
    claim = {
        "doc": "docs/x.md",
        "line": 3,
        "quote": "sessctl",
        "checker": "cli_accepts",
        "args": {"command": "sessctl"},
        "verdict": "VALID",
    }
    lines = ["# T", "", json.dumps({"section": "s", "claims": [claim]})]
    ex = extract.Extractor(live, tmp_path, "v0", path="baseline")
    claims, info = ex.section(Section("docs/x.md", 1, 3, "# T"), lines)
    assert [c.quote for c in claims] == ["sessctl"] and claims[0].doc == "docs/x.md"
    assert "verdict" not in claims[0].model_dump()
    rec = ex.sdk_calls[0]
    assert rec.call == "Agent.run" and rec.provider_id == "echo" and rec.llm_calls >= 1 and rec.error_type is None
    assert rec.session_id


def test_echo_plain_section_walks_the_ladder_to_a_failure_row(live, tmp_path):
    lines = ["# T", ""] + [f"Plain prose line {i} with no JSON." for i in range(12)]
    ex = extract.Extractor(live, tmp_path, "v0", path="baseline")
    claims, info = ex.section(Section("docs/x.md", 1, len(lines), "# T"), lines)
    assert claims == [] and info["error_type"] == "AgentOutputValidationError"
    errors = [c.error_type for c in ex.sdk_calls]
    # first try + re-prompt, then one split into two halves (each: try + re-prompt) = 6 turns, all failed
    assert len(errors) == 6 and set(errors) == {"AgentOutputValidationError"}
    assert len(ex.failures) == 1 and ex.failures[0].error_type == "AgentOutputValidationError"


def test_max_calls_marks_unreached_sections(live, tmp_path, monkeypatch):
    ex = extract.Extractor(live, tmp_path, "v0", path="baseline", max_calls=0)
    monkeypatch.setattr(extract, "read_doc", lambda *a: ["# T", "x"])
    claims, results, _ = ex.run([Section("docs/x.md", 1, 2, "# T")])
    assert results[0].not_reached and results[0].error_type == "max-calls reached" and not results[0].ok


def test_split_sections_uses_level_two_headings():
    lines = ["# Doc", "intro", "## A", "a", "## B", "b", "### B1", "b1"]
    secs = extract.split_sections("docs/x.md", lines)
    assert [(s.start, s.end) for s in secs] == [(3, 4), (5, 8)]


def test_fanout_child_carries_tools_forced_tools_and_page_budget(live, tmp_path, monkeypatch):
    claim = {
        "doc": "docs/x.md",
        "line": 3,
        "quote": "sessctl",
        "checker": "cli_accepts",
        "args": {"command": "sessctl"},
    }
    lines = ["# T", "", json.dumps({"section": "s", "claims": [claim]})]
    monkeypatch.setattr(extract, "read_doc", lambda *a: lines)
    secs = [Section("docs/x.md", 1, 3, "# T"), Section("docs/x.md", 1, 3, "# T")]
    ex = extract.Extractor(live, tmp_path, "v0", path="fanout")
    parents: dict = {}
    child = ex._child("docs/x.md", secs, parents)
    payload = child._build_payload("x")
    assert payload.get("forced_tools") == ["list_checkers"]
    assert payload.get("timeout_seconds") == 2 * extract.SECTION_BUDGET_S
    assert set(payload.get("allowed_tools") or []) >= {"read_lines", "list_checkers", "checker_signature"}
    claims, results, _ = ex.run(secs)
    assert len(claims) == 2 and all(r.claims == 1 for r in results)
    assert {c.call for c in ex.sdk_calls} == {"subagent.run"}
