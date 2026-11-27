"""Third review round: false-INVALID paths left after round 2 (negation, truncated values, unpaired non-numeric values, units)."""

from docstruth import guard
from docstruth.schema import Claim

DOC = """# T

`openminion run` does not accept `--home-root`; use `--home` instead.

The `max_tools_per_turn` setting does not default to 6.

Pass `--home-root` to isolate a run.

Set the log level to `warning`.

The recommended model is `gpt-4o-mini`.

`strict_mode` defaults to false and `verbose_mode` defaults to true.

`turn_timeout_ms` defaults to 30s and the cap is 60s.

The default is typically 6, but varies on Windows.

`turn_timeout_ms` defaults to 30 seconds.

| key | default | notes |
|---|---|---|
| `runtime.tool_selection.max_tools_per_turn` | `6` | Shortlist size, not executed calls per turn. |

`action_policy.default_action` is `require_confirm`; `allow_read_only_without_prompt` is a separate switch.
""".splitlines()


def g(line, quote, checker, **args):
    return guard.check(Claim(doc="docs/x.md", line=line, quote=quote, checker=checker, args=args), DOC)


def test_negated_flag_and_contrast_are_refused():
    q = "`openminion run` does not accept `--home-root`; use `--home` instead."
    assert g(3, q, "cli_accepts", command="openminion run", flag="--home-root").status == "qualified"
    q = "The `max_tools_per_turn` setting does not default to 6."
    r = g(5, q, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="6")
    assert r.status == "qualified" and "negates" in r.reason


def test_negation_after_the_value_in_a_table_row_is_not_a_refusal():
    q = "`runtime.tool_selection.max_tools_per_turn` | `6`"
    assert (
        g(23, q, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="6").status == "accepted"
    )


def test_truncated_values_are_not_grounded_by_longer_tokens():
    q = "Pass `--home-root` to isolate a run."
    assert g(7, q, "cli_accepts", command="openminion run", flag="--home").status == "ungrounded_proposal"
    q = "Set the log level to `warning`."
    assert g(9, q, "config_default", key="logging.log_level", expected="warn").status == "ungrounded_proposal"
    q = "The recommended model is `gpt-4o-mini`."
    r = g(11, q, "provider_field", provider_id="openai", field="recommended_models", expected="gpt-4o")
    assert r.status == "ungrounded_proposal"


def test_non_numeric_value_of_another_subject_is_refused():
    q = "`strict_mode` defaults to false and `verbose_mode` defaults to true."
    assert g(13, q, "config_default", key="runtime.strict_mode", expected="true").status == "qualified"


def test_paired_value_next_to_its_key_is_accepted_despite_other_keys():
    q = "`action_policy.default_action` is `require_confirm`"
    assert (
        g(25, q, "config_default", key="action_policy.default_action", expected="require_confirm").status == "accepted"
    )


def test_numbers_with_units_count_as_numbers():
    q = "`turn_timeout_ms` defaults to 30s and the cap is 60s."
    assert g(15, q, "config_default", key="runtime.turn_timeout_ms", expected="60s").status == "qualified"


def test_hedges_and_platform_scope_are_refused():
    q = "The default is typically 6, but varies on Windows."
    assert g(17, q, "config_default", key="runtime.max_tools_per_turn", expected="6").status != "accepted"


def test_unit_in_the_sentence_must_match_the_key_unit():
    q = "`turn_timeout_ms` defaults to 30 seconds."
    r = g(19, q, "config_default", key="runtime.turn_timeout_ms", expected="30")
    assert r.status == "qualified" and "in s" in r.reason and "ms" in r.reason
