"""Guard rules (no subprocess, no network)."""

from docstruth import guard
from docstruth.schema import Claim, ClaimList

DOC = """# Title

| Setting | Default | Meaning |
| --- | --- | --- |
| `runtime.tool_selection.max_tools_per_turn` | `6` | Maximum entries in the shortlist. |
| `runtime.tool_schema_shortlisting_enabled` | Unset; brain default `false` | Controls the call. |

The local `ollama` preset needs no credential, and **OpenAI** setup reads
`OPENAI_API_KEY` from the [environment](env.md). Credentials are not included
in a normal export.

Add `--force` only when the imported file should replace, rather than merge,
the existing config.

The timeout is 30 seconds when a proxy is configured.

`sessctl`
""".splitlines()


def claim(line, quote, checker, **args):
    return Claim(doc="docs/x.md", line=line, quote=quote, checker=checker, args=args)


def test_normalize_keeps_identifier_underscores_and_strips_markup():
    assert (
        guard.normalize("`max_tools_per_turn` **bold** _word_ [text](u.md) | a")
        == "max_tools_per_turn bold word text a"
    )


def test_table_row_value_claim_is_accepted():
    c = claim(
        5,
        "`runtime.tool_selection.max_tools_per_turn` | `6`",
        "config_default",
        key="runtime.tool_selection.max_tools_per_turn",
        expected="6",
    )
    assert guard.check(c, DOC).status == "accepted"


def test_expected_value_not_in_sentence_is_refused():
    c = claim(
        5,
        "`runtime.tool_selection.max_tools_per_turn` | `6`",
        "config_default",
        key="runtime.tool_selection.max_tools_per_turn",
        expected="7",
    )
    r = guard.check(c, DOC)
    assert r.status == "ungrounded_proposal" and "'7'" in r.reason


def test_quote_wrapped_over_lines_and_link_matches_the_paragraph():
    c = claim(
        9,
        "OpenAI setup reads `OPENAI_API_KEY` from the environment",
        "provider_field",
        provider_id="openai",
        field="credential_env",
        expected="OPENAI_API_KEY",
    )
    assert guard.check(c, DOC).status == "accepted"


def test_quote_far_from_claimed_line_is_refused():
    c = claim(
        20,
        "The local `ollama` preset needs no credential",
        "provider_field",
        provider_id="ollama",
        field="requires_credential",
        expected="false",
    )
    assert guard.check(c, DOC).status == "ungrounded_proposal"


def test_requires_credential_grounded_by_phrase():
    c = claim(
        8,
        "The local `ollama` preset needs no credential",
        "provider_field",
        provider_id="ollama",
        field="requires_credential",
        expected="false",
    )
    assert guard.check(c, DOC).status == "accepted"
    c2 = claim(
        8,
        "The local `ollama` preset needs no credential",
        "provider_field",
        provider_id="ollama",
        field="requires_credential",
        expected="true",
    )
    assert guard.check(c2, DOC).status == "ungrounded_proposal"


def test_unset_qualifier_is_refused_as_qualified():
    c = claim(
        6,
        "`runtime.tool_schema_shortlisting_enabled` | Unset; brain default `false`",
        "config_default",
        key="runtime.tool_schema_shortlisting_enabled",
        expected="false",
    )
    assert guard.check(c, DOC).status == "qualified"


def test_when_is_qualified_for_config_default_but_modelled_by_roundtrip():
    c = claim(16, "The timeout is 30 seconds", "config_default", key="timeout", expected="30")
    assert guard.check(c, DOC).status == "qualified"
    r = claim(
        13,
        "Add `--force` only when the imported file should replace, rather than merge",
        "roundtrip",
        behaviour="force_replaces",
    )
    assert guard.check(r, DOC).status == "accepted"


def test_g44_sessctl_passes_the_guard():
    c = claim(len(DOC), "`sessctl`", "cli_accepts", command="sessctl")
    assert guard.check(c, DOC).status == "accepted"


def test_unknown_checker_and_bad_args_are_refused():
    assert guard.check(claim(len(DOC), "`sessctl`", "doctor_field", path="x"), DOC).status == "ungrounded_proposal"
    assert (
        guard.check(claim(len(DOC), "`sessctl`", "cli_accepts", command="sessctl --rm"), DOC).status
        == "ungrounded_proposal"
    )
    assert (
        guard.check(claim(len(DOC), "`sessctl`", "roundtrip", behaviour="delete_all"), DOC).status
        == "ungrounded_proposal"
    )


def test_unmapped_claim_keeps_its_reason():
    c = Claim(doc="docs/x.md", line=16, quote="The timeout is 30 seconds", checker=None, unmappable_reason="roadmap")
    r = guard.check(c, DOC)
    assert (r.status, r.reason) == ("unmapped", "roadmap")


def test_model_output_cannot_carry_a_verdict():
    raw = {
        "section": "s",
        "claims": [
            {
                "doc": "docs/x.md",
                "line": 19,
                "quote": "`sessctl`",
                "checker": "cli_accepts",
                "args": {"command": "sessctl"},
                "verdict": "VALID",
                "proposer": "file",
            }
        ],
    }
    cl = ClaimList.model_validate(raw)
    dumped = cl.claims[0].model_dump()
    assert "verdict" not in dumped and "proposer" not in dumped


# ---- regressions from the first review round -----------------------------------------------------------------------------------
def test_quote_straddling_two_table_rows_is_refused():
    c = claim(
        5,
        "`runtime.tool_selection.max_tools_per_turn` | `6` | Maximum entries in the shortlist. | "
        "`runtime.tool_schema_shortlisting_enabled`",
        "config_default",
        key="runtime.tool_selection.max_tools_per_turn",
        expected="6",
    )
    assert guard.check(c, DOC).status == "ungrounded_proposal"


def test_numeric_expected_needs_a_digit_boundary():
    lines = ["# T", "", "| `max_items` | `60` |"]
    c = Claim(
        doc="docs/x.md",
        line=3,
        quote="`max_items` | `60`",
        checker="config_default",
        args={"key": "max_items", "expected": "6"},
    )
    assert guard.check(c, lines).status == "ungrounded_proposal"
    c2 = c.model_copy(update={"args": {"key": "max_items", "expected": "60"}})
    assert guard.check(c2, lines).status == "accepted"


def test_negated_credential_sentence_cannot_ground_true():
    lines = ["# T", "", "The `ollama` preset does not require a credential."]
    c = Claim(
        doc="docs/x.md",
        line=3,
        quote="The `ollama` preset does not require a credential.",
        checker="provider_field",
        args={"provider_id": "ollama", "field": "requires_credential", "expected": "true"},
    )
    assert guard.check(c, lines).status == "ungrounded_proposal"


def test_unmapped_claim_with_invented_quote_is_ungrounded():
    c = Claim(doc="docs/x.md", line=8, quote="Totally invented sentence", checker=None, unmappable_reason="roadmap")
    assert guard.check(c, DOC).status == "ungrounded_proposal"


def test_qualifier_after_an_abbreviation_is_still_seen():
    lines = ["# T", "", "The limit is `6`, e.g. when the agent is idle it is `600`."]
    c = Claim(
        doc="docs/x.md",
        line=3,
        quote="The limit is `6`",
        checker="config_default",
        args={"key": "limit", "expected": "6"},
    )
    assert guard.check(c, lines).status == "qualified"


def test_roundtrip_behaviour_needs_a_keyword_in_the_sentence():
    lines = ["# T", "", "Banana pudding is best served cold."]
    c = Claim(
        doc="docs/x.md",
        line=3,
        quote="Banana pudding is best served cold.",
        checker="roundtrip",
        args={"behaviour": "force_replaces"},
    )
    assert guard.check(c, lines).status == "ungrounded_proposal"
