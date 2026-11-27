"""Verdict engine. The only code that sets VALID / INVALID, and only from checker observations.

Two-observation rule: a first observation that matches -> VALID. A mismatch is re-observed in a second, fresh home root;
INVALID only when both observations ran and agree on the same mismatching value (`mismatch_reproduced`); if they
disagree, or the second is blocked, the claim is NOT_RUN · flaky. A model's output never reaches this decision: `Claim`
has no verdict field and the guard runs first.
"""

from __future__ import annotations

from . import guard
from .checkers import REGISTRY
from .sandbox import Sandbox
from .schema import Claim, GuardRejection, Observation, Verdict

BLOCKED_REASON = {
    "credential": "needs_credential",
    "quota": "needs_quota",
    "portal": "needs_portal",
    "network": "needs_network",
    "timeout": "flaky",
    "harness": "harness_error",  # a deterministic non-zero exit or unparseable output: reproducible, not flaky
}
# fixed text per guard reason: the proposer's own unmappable_reason string is never copied into the report
UNMAPPED_TEXT = {
    "guidance_or_opinion": "proposer: guidance or opinion, not a checkable fact",
    "roadmap": "proposer: a roadmap statement, not a fact about this release",
    "no_checker": "no checker family applies",
}


def _blocked(o: Observation) -> tuple[str, str]:
    reason = BLOCKED_REASON.get(o.blocked_reason or "", "flaky")
    text = f"checker blocked: {o.blocked_reason}" + (" (step timed out)" if o.blocked_reason == "timeout" else "")
    if o.decline_text:
        text += f": {o.decline_text}"
    return reason, text


def judge(
    claim: Claim, proposer: str, lines: list[str], sb: Sandbox | None, claim_id: str | None = None
) -> tuple[Verdict, GuardRejection | None]:
    """Guard -> checker (x1, x2 on mismatch) -> verdict. `sb=None` means the sandbox venv could not be built."""
    g = guard.check(claim, lines)
    base = {"claim": claim, "proposer": proposer, "claim_id": claim_id}
    if g.status == "unmapped":
        return Verdict(
            **base,
            verdict="UNCHECKABLE",
            reason=g.reason,
            reason_text=UNMAPPED_TEXT.get(g.reason, UNMAPPED_TEXT["no_checker"]),
        ), None
    if g.status in ("ungrounded_proposal", "qualified"):
        rej = GuardRejection(
            kind=g.status,
            proposer=proposer,
            doc=claim.doc,
            line=claim.line,
            quote=claim.quote[:300],
            reason=g.reason,
            proposal_excerpt=f"{claim.checker} {claim.args}"[:300],
        )
        return Verdict(**base, verdict="UNCHECKABLE", reason=g.status, reason_text=g.reason), rej
    if sb is None:
        return Verdict(
            **base,
            verdict="NOT_RUN",
            reason="needs_network",
            reason_text="the sandbox venv for the version under test could not be built",
        ), None

    checker = REGISTRY[claim.checker]  # type: ignore[index]
    expected = checker.expected(g.args)
    o1 = checker.observe(sb, g.args)
    if o1.decline:
        return Verdict(
            **base, verdict="UNCHECKABLE", reason="no_checker", reason_text=o1.decline_text, observations=[o1]
        ), None
    if o1.status == "blocked":
        reason, text = _blocked(o1)
        return Verdict(**base, verdict="NOT_RUN", reason=reason, reason_text=text, observations=[o1]), None
    if checker.matches(o1.observed, expected):
        return Verdict(
            **base, verdict="VALID", reason="match", reason_text=f"observed {o1.observed!r}", observations=[o1]
        ), None
    o2 = checker.observe(sb, g.args)
    if o2.status == "blocked" or o2.decline:
        return Verdict(
            **base,
            verdict="NOT_RUN",
            reason="flaky",
            reason_text="first observation mismatched; the re-check could not run",
            observations=[o1, o2],
        ), None
    if checker.matches(o2.observed, expected) or o2.observed != o1.observed:
        return Verdict(
            **base,
            verdict="NOT_RUN",
            reason="flaky",
            reason_text=f"observations disagree: {o1.observed!r} then {o2.observed!r}",
            observations=[o1, o2],
        ), None
    return Verdict(
        **base,
        verdict="INVALID",
        reason="mismatch_reproduced",
        reason_text=f"expected {expected!r}, observed {o1.observed!r} in two fresh home roots of the sandbox venv",
        observations=[o1, o2],
        audit="pending",
    ), None
