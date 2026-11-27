"""Runs every SDK call docstruth uses against OpenMinion's built-in echo provider. No key, no network."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import sdk_probe  # noqa: E402


@pytest.fixture(scope="module")
def probe():
    return sdk_probe.run()["probes"]


def test_agent_run_returns_text_stats_and_typed_output(probe):
    run = probe["agent_run"]
    assert run["plain"]["stats"]["llm_calls"] >= 1
    assert run["plain"]["has_run_id"] and run["plain"]["has_session_id"]
    assert run["typed"]["output"] == {"ok": True, "value": 42}


def test_reply_text_carries_the_console_prefix(probe):
    # OpenMinion issue #567: the reply text starts with the agent label on the default console channel.
    assert probe["agent_run"]["plain"]["text"].startswith("openminion: ")


def test_typed_errors_are_raised(probe):
    assert probe["validation_error"]["raised"] == "AgentOutputValidationError"
    assert probe["validation_error"]["has_validation_error"]
    assert probe["turn_timeout"]["raised"] == "TurnTimeoutError"
    assert probe["provider_error"]["raised"] == "ProviderError"


def test_subagent_with_tool_output_type_and_forced_tools(probe):
    sub = probe["subagent_tool_forced"]
    for variant in ("without_forced_tools", "with_forced_tools"):
        assert sub[variant]["output"] == {"ok": True, "value": 7}
        assert sub[variant]["payload_allowed_tools"] == ["list_checkers"]
        assert sub[variant]["payload_timeout_seconds"] == 30
    assert sub["without_forced_tools"]["payload_forced_tools"] is None
    assert sub["with_forced_tools"]["payload_forced_tools"] == ["list_checkers"]


def test_auto_fact_extraction_adds_one_call_at_eight_chars(probe):
    on = probe["turn_calls_default"]
    off = probe["turn_calls_afe_off"]["calls"]
    assert on["abcdefgh"] == on["abcdefg"] + 1  # docs/turn-budgets.md: min_user_message_chars = 8
    assert on["   abcdefg   "] == on["abcdefg"]  # "after trimming"
    assert len(set(off.values())) == 1 and off["abcdefgh"] == on["abcdefg"]  # enabled: false removes the call
