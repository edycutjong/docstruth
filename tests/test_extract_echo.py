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
    # every live validation failure recorded on 0.1.24 named the quote 'claim', 'text' or 'statement': salvage reads
    # those rows (the guard still checks the text), keeps good rows, drops and counts a bad one, and coerces an unknown kind
    raw = json.dumps({"claims": [{"line": 12, "claim": "a", "checker": "config_default", "kind": "cli"},
                                 {"line": 13, "statement": "b"}, {"quote": "no line"}]})  # fmt: skip
    cl, dropped = extract.salvage_rows(raw)
    assert [(c.line, c.quote, c.kind) for c in cl.claims] == [(12, "a", "other"), (13, "b", "other")] and dropped == 1
    assert extract.salvage('{"action": "respond"}') is None
    # the re-prompt names what failed instead of saying the reply was not JSON
    try:
        ClaimList.model_validate({"claims": [{"line": 1, "claim": "x"}]})
    except Exception as e:  # noqa: BLE001
        err = type("E", (Exception,), {"validation_error": e})()
    assert "claims.0.quote: Field required" in extract.reprompt(err)
    assert extract.reprompt(ValueError("no detail")) == extract.REPROMPT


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


def test_out_of_section_claims_are_counted_not_silently_dropped(tmp_path):
    ex = extract.Extractor(extract.Live("echo", "echo", tmp_path), tmp_path, "v0")
    sec = Section("docs/a.md", 10, 20, "## A")
    cl = ClaimList.model_validate({"claims": [{"line": 12, "quote": "in"}, {"line": 90, "quote": "far away"}]})
    kept = ex._own(cl, sec)
    assert [c.quote for c in kept] == ["in"] and kept[0].doc == "docs/a.md"
    assert ex._dropped(sec) == 1
    assert ex._dropped(Section("docs/a.md", 30, 40, "")) == 0  # another section's row stays at 0
    ex._own(cl, Section("docs/a.md", 16, 20, ""))  # a split half: lines 12 and 90 both fall outside 16-20
    assert ex._dropped(sec) == 3  # the half rolls up into its parent section row


def test_split_second_half_not_started_after_a_quota_stop(tmp_path, monkeypatch):
    ex = extract.Extractor(extract.Live("echo", "echo", tmp_path), tmp_path, "v0")
    from openminion import AgentOutputValidationError

    calls = []

    def turn(agent, message, block, call, timeout):
        calls.append(block)
        return None, AgentOutputValidationError("not json", raw_text="no claims")

    real = ex.section

    def half(sec, lines, agent=None, depth=0):
        if depth == 1:
            calls.append(f"half {sec.start}")
            ex.stop_reason = "quota (429)"  # the first half hit a 429
            return [], {"salvaged": False, "error_type": "ProviderError"}
        return real(sec, lines, agent, depth)

    monkeypatch.setattr(ex, "_turn", turn)
    monkeypatch.setattr(ex, "section", half)
    got, info = ex.section(Section("docs/a.md", 1, 20, "## A"), ["x"] * 20, agent=object())
    assert got == [] and info["error_type"] == "AgentOutputValidationError"
    assert calls == ["extract", "extract-reprompt", "half 1"]  # the second half (11-20) never ran


def test_duplicate_model_claim_ids_get_a_suffix():
    from docstruth.schema import Claim

    a = Claim(doc="d.md", line=3, quote="q", checker="cli_accepts", args={"command": "x"})
    b = Claim(doc="d.md", line=3, quote="q", checker="config_default", args={"key": "k"})
    assert extract.model_claim_id(a) == extract.model_claim_id(b)  # stable id for existing evidence
    assert extract.unique_ids([a, b, a]) == [
        extract.model_claim_id(a),
        extract.model_claim_id(a) + "-2",
        extract.model_claim_id(a) + "-3",
    ]
