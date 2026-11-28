"""Guard paths found by code review, set 2: paths that let a model pick what a checker tests (false-INVALID risks)."""

from docstruth import guard
from docstruth.checkers.cli_accepts import option_present
from docstruth.schema import Claim

DOC = """# T

The dashboard listens on port 8080 by default.

The `max_tools_per_turn` default is 6, and the hard cap is 20 tools.

Use `--html-out` with `openminion memory export` to write a page.

Credentials are included in a normal export.

A normal export omits credential values.

Example override:

```json
{"timeout_seconds": 30}
```

The default policy looks like this:

```json
{"default_action": "require_confirm"}
```
""".splitlines()


def kind(line, quote, checker, **args):
    return guard.check(Claim(doc="docs/x.md", line=line, quote=quote, checker=checker, args=args), DOC).status


def test_generic_leaf_is_refused_full_key_needed():
    q = "The dashboard listens on port 8080 by default."
    assert kind(3, q, "config_default", key="gateway.port", expected="8080") == "ungrounded_proposal"


def test_two_numbers_in_one_sentence_decline():
    q = "The `max_tools_per_turn` default is 6, and the hard cap is 20 tools."
    assert kind(5, q, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="20") == "qualified"


def test_cli_command_must_be_named_in_the_sentence():
    q = "Use `--html-out` with `openminion memory export` to write a page."
    assert kind(7, q, "cli_accepts", command="openminion graph view", flag="--html-out") == "ungrounded_proposal"
    assert kind(7, q, "cli_accepts", command="openminion memory export", flag="--html-out") == "accepted"


def test_roundtrip_needs_the_tested_direction():
    assert kind(9, "Credentials are included in a normal export.", "roundtrip", behaviour="credentials_excluded") == (
        "ungrounded_proposal"
    )
    assert kind(11, "A normal export omits credential values.", "roundtrip", behaviour="credentials_excluded") == (
        "accepted"
    )
    # a keyword and a direction are not enough: the sentence must be about config export/import (on 0.1.24 this
    # sentence was stamped VALID by the canary experiment it never described)
    for q in (
        "The API key is never printed to the terminal.",
        "Import the client and set your API key; it is never written to disk.",  # a Python import
        "Export your API key in the shell; docstruth never stores it.",
    ):  # fmt: skip  (a shell variable)
        c = Claim(doc="docs/x.md", line=1, quote=q, checker="roundtrip", args={"behaviour": "credentials_excluded"})
        assert guard.check(c, [q]).status == "ungrounded_proposal", q


def test_code_example_values_are_not_defaults_unless_introduced_as_defaults():
    assert kind(16, '{"timeout_seconds": 30}', "config_default", key="a.timeout_seconds", expected="30") == "qualified"
    q = '{"default_action": "require_confirm"}'
    assert kind(22, q, "config_default", key="action_policy.default_action", expected="require_confirm") == "accepted"


def test_option_present_reads_rich_boxed_help():
    rich = "Usage: memctl [OPTIONS]\n╭─ Options ─╮\n│ --home-root  PATH  Home │\n╰───────────╯"
    assert option_present(rich, "--home-root") and not option_present(rich, "--html-out")


def test_continued_shell_command_grounds_the_program_on_an_earlier_line():
    lines = ["```bash", "openminion setup \\", "  --provider qwen-dashscope \\", "  --model qwen3.7-plus", "```"]
    c = Claim(
        doc="docs/x.md",
        line=4,
        quote="--model qwen3.7-plus",
        checker="cli_accepts",
        args={"command": "openminion setup", "flag": "--model"},
    )
    assert guard.check(c, lines).status == "accepted"
