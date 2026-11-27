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
    assert _USAGE.search("openminion: error: argument cmd: invalid choice: 'init'")
    assert _IMPORT.search("ModuleNotFoundError: No module named 'web3'")
    assert not _IMPORT.search("PermissionError: [Errno 13] Permission denied: '/var/run/x.sock'")
