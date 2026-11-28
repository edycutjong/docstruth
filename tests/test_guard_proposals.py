"""Proposal paths that let a model pick what a checker tests. cli_accepts: a command the doc never WROTE, or a
shorter prefix of the written command, must be refused before it can become a false INVALID."""

from docstruth import guard
from docstruth.schema import Claim

DOC = """# T

Use openminion to init your config.

Export it with `openminion config export --output cfg.yaml`.

Run `openminion graph view --html-out viewer.html` for a page.

Inspect one agent with `openminion agent inspect --agent-id ops --json`.

```bash
openminion setup --provider openrouter \\
  --model qwen3.7-plus
```

`sessctl` manages sessions.

Run openminion config init to create the file.
""".splitlines()


def kind(line, quote, **args):
    c = Claim(doc="docs/x.md", line=line, quote=quote, checker="cli_accepts", args=args)
    return guard.check(c, DOC).status


def test_prose_words_are_not_a_command():
    assert kind(3, "Use openminion to init your config.", command="openminion init") == "ungrounded_proposal"


def test_a_shorter_prefix_of_the_written_command_is_refused():
    q = "Export it with `openminion config export --output cfg.yaml`."
    assert kind(5, q, command="openminion config", flag="--output") == "ungrounded_proposal"
    assert kind(5, q, command="openminion config") == "ungrounded_proposal"
    assert kind(5, q, command="openminion config export", flag="--output") == "accepted"


def test_dropping_a_middle_word_is_refused():
    q = "Run `openminion graph view --html-out viewer.html` for a page."
    assert kind(7, q, command="openminion view", flag="--html-out") == "ungrounded_proposal"
    assert kind(7, q, command="openminion graph view", flag="--html-out") == "accepted"


def test_option_values_between_command_and_flag_are_allowed():
    q = "Inspect one agent with `openminion agent inspect --agent-id ops --json`."
    assert kind(9, q, command="openminion agent inspect", flag="--json") == "accepted"


def test_continued_shell_command_in_a_code_block():
    assert kind(13, "--model qwen3.7-plus", command="openminion setup", flag="--model") == "accepted"


def test_console_script_in_a_code_span_and_command_spelled_out_in_prose():
    assert kind(16, "`sessctl` manages sessions.", command="sessctl") == "accepted"
    assert kind(18, "Run openminion config init to create the file.", command="openminion config init") == "accepted"


def test_proposer_free_text_never_reaches_the_report():
    from docstruth import verdict

    c = Claim(
        doc="docs/x.md", line=16, quote="`sessctl` manages sessions.", unmappable_reason="FALSE: the CLI rejects it"
    )
    v, _ = verdict.judge(c, "model", DOC, None)
    assert v.verdict == "UNCHECKABLE" and v.reason == "no_checker" and "FALSE" not in v.reason_text


def test_an_empty_expected_value_is_never_grounded():
    row = ["| `runtime.tool_selection.max_tools_per_turn` | `6` |"]
    key = "runtime.tool_selection.max_tools_per_turn"
    c = Claim(line=1, quote=row[0], checker="config_default", args={"key": key, "expected": ""})
    assert guard.check(c, row).status == "ungrounded_proposal"
    c = Claim(line=1, quote=row[0], checker="config_default", args={"key": key, "expected": "6"})
    assert guard.check(c, row).status == "accepted"


def test_prose_commands_obey_the_whole_command_rule():
    doc = ["Run openminion config export to write a file.", "Run openminion config init."]
    c = Claim(doc="docs/x.md", line=1, quote=doc[0], checker="cli_accepts", args={"command": "openminion config"})
    assert guard.check(c, doc).status == "ungrounded_proposal"
    c = Claim(
        doc="docs/x.md", line=1, quote=doc[0], checker="cli_accepts", args={"command": "openminion config export"}
    )
    assert guard.check(c, doc).status == "accepted"
    c = Claim(doc="docs/x.md", line=2, quote=doc[1], checker="cli_accepts", args={"command": "openminion config init"})
    assert guard.check(c, doc).status == "accepted"


def test_one_written_instance_that_continues_refuses():
    doc = ["Use `openminion config` to view it, or `openminion config export` to save it."]
    c = Claim(doc="docs/x.md", line=1, quote=doc[0], checker="cli_accepts", args={"command": "openminion config"})
    assert guard.check(c, doc).status == "ungrounded_proposal"


def _cli(quote, **args):
    return guard.check(Claim(doc="docs/x.md", line=1, quote=quote, checker="cli_accepts", args=args), [quote]).status


def test_a_flag_inside_another_written_command_is_refused():
    q = "Run `openminion init` to create the file; `openminion run --force` skips prompts."
    assert _cli(q, command="openminion init", flag="--force") == "ungrounded_proposal"
    assert _cli(q, command="openminion run", flag="--force") == "accepted"
    assert _cli("`openminion config export` and then `--out` writes a file.", command="openminion config export",
                flag="--out") == "accepted"  # fmt: skip
    # a standalone option span in ANOTHER clause is not the command's flag (real CLI: config export has no --force)
    q = "`openminion config export` writes the file; `--force` is only for import."
    assert _cli(q, command="openminion config export", flag="--force") == "ungrounded_proposal"
    for q in ("`openminion config export` writes the file (`--force` is for import).",
              "`openminion config export` writes the file — `--force` belongs to `openminion config import`."):  # fmt: skip
        assert _cli(q, command="openminion config export", flag="--force") == "ungrounded_proposal", q
    assert _cli("Use `openminion graph view` with `--html-out PATH`.", command="openminion graph view",
                flag="--html-out") == "accepted"  # fmt: skip
    # a comma inside a code span does not split the clause
    q = "Use `openminion graph view` with `-o, --html-out`."
    assert _cli(q, command="openminion graph view", flag="--html-out") == "accepted"


def test_placeholders_and_prose_verbs_do_not_extend_a_command():
    assert _cli("Send one with `openminion chat MESSAGE --model x`.", command="openminion chat", flag="--model") == (
        "accepted"
    )
    assert _cli("openminion config init creates the file.", command="openminion config init") == "accepted"


def test_requires_credential_phrase_must_be_in_the_providers_own_clause():
    q = "Ollama needs no credential, but OpenAI requires an API key."
    a = {"provider_id": "openai", "field": "requires_credential", "expected": "false"}
    assert guard.check(Claim(line=1, quote=q, checker="provider_field", args=a), [q]).status == "ungrounded_proposal"
    a = {"provider_id": "ollama", "field": "requires_credential", "expected": "false"}
    assert guard.check(Claim(line=1, quote=q, checker="provider_field", args=a), [q]).status == "accepted"


def test_requires_credential_two_providers_in_one_sentence_never_cross():
    def st(q, pid, exp):
        a = {"provider_id": pid, "field": "requires_credential", "expected": exp}
        return guard.check(Claim(line=1, quote=q, checker="provider_field", args=a), [q]).status

    for q in ("OpenAI requires a key, Ollama needs no credential.",
              "Ollama needs no credential, unlike OpenAI which requires a key",
              "Unlike OpenAI, Ollama needs no credential.",
              "Ollama needs no credential (OpenAI requires a key)."):  # fmt: skip
        assert st(q, "openai", "false") == "ungrounded_proposal", q
    assert st("OpenAI requires a key, Ollama needs no credential.", "ollama", "false") == "accepted"
    assert st("OpenAI requires a key, Ollama needs no credential.", "openai", "true") == "accepted"
