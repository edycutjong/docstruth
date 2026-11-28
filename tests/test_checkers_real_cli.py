"""Each MVP checker family against the REAL openminion CLI in the no-extras sandbox venv of the pin."""

from docstruth.checkers import REGISTRY
from docstruth.checkers.base import norm_scalar
from docstruth.checkers.cli_accepts import option_present


def observe(sb, name, **args):
    c = REGISTRY[name]
    a = c.Args.model_validate(args)
    o = c.observe(sb, a)
    return c, a, o


# ---- normalizers -----------------------------------------------------------------------------------------------------
def test_norm_scalar():
    assert norm_scalar(True) == "true"
    assert norm_scalar("`False`") == "false"
    assert norm_scalar("2,200") == "2200"
    assert norm_scalar(None) == norm_scalar("") == "unset"
    assert norm_scalar(6.0) == "6"
    assert norm_scalar("disabled") == norm_scalar(False) == "false"
    assert norm_scalar("480 seconds") == "480"
    assert norm_scalar("six") == "6" and norm_scalar("Twelve") == "12" and norm_scalar("six tools") == "six tools"


def test_option_present_needs_an_option_line_not_prose():
    text = "usage: x [-h] [--force]\n\nImport things. Mention --out in prose.\n  --force  Overwrite"
    assert option_present(text, "--force")
    assert not option_present(text, "--out")
    assert not option_present("  --forced  x", "--force")
    assert not option_present("  --include-secrets     Include secrets; overrides --force", "--force")
    assert option_present("  --out OUTPUT, --output OUTPUT\n", "--output")
    assert option_present("│ --home-root  PATH  The home root │", "--home-root")


# ---- provider_field ----------------------------------------------------------------------------------------------------
def test_provider_field_reads_the_catalog(sb):
    c, a, o = observe(sb, "provider_field", provider_id="openai", field="credential_env", expected="OPENAI_API_KEY")
    assert o.status == "ran" and c.matches(o.observed, c.expected(a))
    assert o.steps[0].command[-2:] == ["--list-providers", "--json"]


def test_provider_field_unknown_provider_declines_never_invalid(sb):
    c, a, o = observe(sb, "provider_field", provider_id="nosuchprovider", field="label", expected="x")
    assert o.decline == "no_checker" and o.observed is None and "no provider" in o.decline_text


def test_provider_field_bool_and_list(sb):
    c, a, o = observe(sb, "provider_field", provider_id="ollama", field="requires_credential", expected="false")
    assert c.matches(o.observed, "false")
    c, a, o = observe(sb, "provider_field", provider_id="ollama", field="recommended_models", expected="llama3.1")
    assert o.observed.startswith("list:") and c.matches(o.observed, "llama3.1")


def test_provider_field_mispaired_field_declines_never_invalid(sb):
    """`field` is derived (the model picks it): a true sentence whose value was paired with the wrong field must not
    become INVALID."""
    from docstruth import verdict
    from docstruth.schema import Claim

    lines = ["The `openai` provider reads `OPENAI_API_KEY`; its label is OpenAI."]
    for field, exp in [("label", "OPENAI_API_KEY"), ("credential_env", "OpenAI"), ("base_url", "OPENAI_API_KEY")]:
        args = {"provider_id": "openai", "field": field, "expected": exp}
        v, _ = verdict.judge(Claim(line=1, quote=lines[0], checker="provider_field", args=args), "model", lines, sb)
        assert v.verdict == "UNCHECKABLE" and "wrong field" in v.reason_text, (field, v.verdict, v.reason_text)
    # a value of the right shape that matches no field still reaches the two-observation rule
    c, a, o = observe(sb, "provider_field", provider_id="openai", field="credential_env", expected="OPENAI_KEY")
    assert o.status == "ran" and not o.decline and not c.matches(o.observed, "OPENAI_KEY")
    # the documented phrase copied as the value ('no credential') is not a boolean: it declines, it is never a mismatch
    lines = ["Ollama needs no credential."]
    args = {"provider_id": "ollama", "field": "requires_credential", "expected": "no credential"}
    v, _ = verdict.judge(Claim(line=1, quote=lines[0], checker="provider_field", args=args), "model", lines, sb)
    assert v.verdict == "UNCHECKABLE" and "not one" in v.reason_text, (v.verdict, v.reason_text)


# ---- config_default ----------------------------------------------------------------------------------------------------
def test_config_default_value(sb):
    c, a, o = observe(sb, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="6")
    assert o.observed == "6" and c.matches(o.observed, "6") and not c.matches(o.observed, "7")
    assert [s.command[-3:] for s in o.steps][0] == ["init", "--provider", "echo"]
    # a wrong number still reaches the two-observation rule, also written as a word ('twelve'); 'six' means 6; a value
    # written as a phrase ('6 tools') declines instead of mismatching
    for wrong in ("7", "twelve"):
        c, a, o = observe(sb, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected=wrong)
        assert o.observed == "6" and not o.decline and not c.matches(o.observed, wrong), wrong
    c, a, o = observe(sb, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="six")
    assert c.matches(o.observed, "six")
    c, a, o = observe(sb, "config_default", key="runtime.tool_selection.max_tools_per_turn", expected="6 tools")
    assert o.decline == "no_checker" and o.observed is None


def test_config_default_unknown_key_declines_never_invalid(sb):
    c, a, o = observe(sb, "config_default", key="brain.auto_fact_extraction.enabled", expected="true")
    assert o.decline == "no_checker" and o.observed is None


def test_config_default_section_declines(sb):
    c, a, o = observe(sb, "config_default", key="runtime.tool_selection", expected="6")
    assert o.decline == "no_checker"


# ---- roundtrip ---------------------------------------------------------------------------------------------------------
def test_roundtrip_merge_and_force(sb):
    c, a, o = observe(sb, "roundtrip", behaviour="merge_preserves_unrelated")
    # base export, control-key import, before export, partial import, after export
    assert o.observed == "preserved" and len(o.steps) == 5
    assert "seed.yaml" in o.steps[1].command and "--force" not in o.steps[3].command
    c, a, o = observe(sb, "roundtrip", behaviour="force_replaces")
    assert o.observed == "replaced"
    assert "--force" in o.steps[3].command and "--force" not in o.steps[1].command


def test_roundtrip_credentials_excluded(sb):
    c, a, o = observe(sb, "roundtrip", behaviour="credentials_excluded")
    assert o.observed == "excluded"
    assert "--include-secrets" in o.steps[2].command
    assert "docstruth-canary" not in "".join(s.stdout_excerpt for s in o.steps)


def test_roundtrip_key_survives(sb):
    c, a, o = observe(sb, "roundtrip", behaviour="key_survives:brain.auto_fact_extraction", value='{"enabled": false}')
    assert o.observed == "survives"
    c, a, o = observe(sb, "roundtrip", behaviour="key_survives:runtime.tool_selection.tool_prompt_token_budget")
    assert o.observed == "survives"


# ---- cli_accepts -------------------------------------------------------------------------------------------------------
def test_cli_accepts_flag_present_and_absent(sb):
    c, a, o = observe(sb, "cli_accepts", command="openminion config export", flag="--out")
    assert o.observed == "exit 0, flag present" and c.matches(o.observed, c.expected(a))
    c, a, o = observe(sb, "cli_accepts", command="openminion config export", flag="--no-such-flag")
    assert o.observed == "exit 0, flag absent"


def test_cli_accepts_g44_sessctl_fails_on_a_base_install(sb):
    assert sb.extras == []
    c, a, o = observe(sb, "cli_accepts", command="sessctl")
    assert o.observed == "exit 1: ModuleNotFoundError: No module named 'web3'"
    assert not c.matches(o.observed, c.expected(a))
    assert "blockchain" in sb.extra_only()["web3"]  # the premise, from openminion's own Requires-Dist metadata
    # and the sandbox is the locked closure: the packaged constraints are exactly what uv.lock exports
    import shutil
    import subprocess
    from pathlib import Path

    from docstruth.sandbox import constraints_for, pin_violations

    cons = constraints_for(sb.version)
    assert cons is not None and len(sb.deps_digest) == 12 and sb.constraints_applied is True
    # a reused venv is checked against the pins: a drifted version is a violation (build() rebuilds once on one)
    typer = next(
        ln.split("==")[1].split(";")[0].strip() for ln in cons.read_text().splitlines() if ln.startswith("typer==")
    )
    assert pin_violations({"typer": "0.0.1", "colorama": "0.4.6"}, cons) == [f"typer 0.0.1 (pinned {typer})"]
    root = Path(__file__).resolve().parents[1]
    if shutil.which("uv") and (root / "uv.lock").exists():
        flags = ["--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--no-header", "--no-annotate"]
        exported = subprocess.run(["uv", "export", *flags], cwd=root, capture_output=True, text=True, check=True).stdout
        packaged = [ln for ln in cons.read_text().splitlines() if ln and not ln.startswith("#")]
        assert packaged == [ln for ln in exported.splitlines() if ln and not ln.startswith("#")]


def test_cli_accepts_companion_script_starts(sb):
    c, a, o = observe(sb, "cli_accepts", command="telemetryctl")
    assert o.observed == "exit 0"


def test_cli_accepts_foreign_program_declines(sb):
    c, a, o = observe(sb, "cli_accepts", command="ls")
    assert o.decline == "no_checker"


def test_roundtrip_string_key_is_never_probed(sb):
    c, a, o = observe(sb, "roundtrip", behaviour="key_survives:action_policy.default_action")
    assert o.decline == "no_checker" and o.observed is None


def test_option_present_finds_every_declared_option_on_real_help_pages(sb):
    """Independent parse of the option column vs option_present, on real help at the fixed COLUMNS=80 (a full scan of
    48 pages found 0 misses on 0.1.24)."""
    import re

    for cmd in ([], ["config", "export"], ["config", "import"], ["graph", "view"]):
        with sb.home() as h:
            r = h.om(*cmd, "--help", timeout=60)
        assert r.step.exit_code == 0
        toks = [t for ln in r.stdout.splitlines() if (m := re.match(r"^\s{1,6}(-\S.*?)(\s{2,}|$)", ln))
                for t in re.findall(r"(?<![\w-])(--?[A-Za-z][\w-]*)", m.group(1))]  # fmt: skip
        assert toks and all(option_present(r.stdout, t) for t in toks), (
            cmd,
            [t for t in toks if not option_present(r.stdout, t)],
        )


def test_provider_field_value_of_another_provider_declines_never_invalid(sb):
    c, a, o = observe(sb, "provider_field", provider_id="groq", field="credential_env", expected="OPENAI_API_KEY")
    assert o.decline and "provider 'openai'" in o.decline_text, o.decline_text
