"""Report fields must not claim more than ran: pending audits, harness failures, allow-list keys, baseline order."""

from docstruth import pipeline, recheck, verdict
from docstruth.checkers.cli_accepts import _IMPORT, _USAGE
from docstruth.schema import Claim, Observation, Verdict


def _v(audit=None, claim_id=None, quote="x"):
    c = Claim(doc="docs/x.md", line=3, quote=quote)
    return Verdict(claim=c, proposer="model", claim_id=claim_id, verdict="INVALID", reason="mismatch_reproduced",
                   reason_text="", audit=audit)  # fmt: skip


def test_a_pending_audit_is_not_an_audit():
    """Every judge-time INVALID carries audit='pending'; invalid_confirmed stays null until an audit sets a result."""
    base = recheck.Report.model_validate_json(recheck.baseline_path().read_text())
    r = base.model_copy(update={"verdicts": [_v("pending")]})
    assert pipeline.summarize(r)["invalid_confirmed"] is None
    r = base.model_copy(update={"verdicts": [_v("pending"), _v("confirmed")]})
    assert pipeline.summarize(r)["invalid_confirmed"] == 1


def test_a_harness_failure_is_not_reported_as_flaky():
    o = Observation(status="blocked", blocked_reason="harness", steps=[], observed=None, expected="x", duration_ms=0,
                    sandbox_id="s", decline_text="unparseable --json output")  # fmt: skip
    assert verdict._blocked(o)[0] == "harness_error"


def test_an_empty_allow_line_never_matches_every_model_claim():
    v = _v(claim_id=None, quote="`sessctl` exits 1")
    assert not recheck.allowed(v, ["``", "**", ""])
    assert recheck.allowed(v, ["docs/x.md:3"])


def test_baseline_pick_is_numeric():
    assert recheck.baseline_path().name == "baseline-v0.1.24.json"


def test_only_usage_and_import_errors_can_be_errata():
    named = [
        m.group(1) for m in _USAGE.finditer("openminion: error: argument cmd: invalid choice: 'init' (choose from")
    ]
    assert named == ["init"]
    assert not list(_USAGE.finditer("Error: OPENAI_API_KEY is not set\nusage: sessctl [-h]"))  # no subject: not usage
    assert _IMPORT.search("Traceback (most recent call last):\nModuleNotFoundError: No module named 'web3'")
    assert not _IMPORT.search("WARNING optional plugin skipped (ImportError: x)\nfatal: lock held")
    assert not _IMPORT.search("PermissionError: [Errno 13] Permission denied: '/var/run/x.sock'")


def test_list_wording_the_checker_cannot_split_declines():
    from docstruth.checkers.provider_field import Args, ProviderField

    c = ProviderField()
    assert c.matches("list:gpt-4o,gpt-4o-mini,o1", "gpt-4o, gpt-4o-mini, or o1")
    assert c.matches("list:gpt-4o,gpt-4o-mini", "gpt-4o / gpt-4o-mini")
    assert c.matches("list:openai/gpt-4o,x", "openai/gpt-4o")  # an unspaced '/' is part of an OpenRouter id
    a = Args(provider_id="openai", field="recommended_models", expected="gpt-4o or the newest model")
    assert "not a plain list" in (c.mispaired({"recommended_models": ["gpt-4o"]}, a) or "")


def test_a_failing_help_is_a_surface_erratum_never_read_exit(tmp_path):
    from docstruth import errata
    from docstruth.schema import Step

    c = Claim(doc="docs/x.md", line=3, quote="`openminion graph view`", checker="cli_accepts",
              args={"command": "openminion graph view"})  # fmt: skip
    step = Step(command=["openminion", "graph", "view", "--help"], exit_code=2, stdout_excerpt="invalid choice: 'view'")
    o = Observation(status="ran", steps=[step], observed="exit 2", expected="exit 0", duration_ms=0, sandbox_id="s")
    v = Verdict(claim=c, proposer="model", verdict="INVALID", reason="mismatch_reproduced", reason_text="",
                observations=[o, o])  # fmt: skip
    e = errata.build(v, 1, tmp_path, "0.1.24", "v0.1.24")
    assert e.kind == "surface" and e.for_read is None and e.code_fix_path is None
