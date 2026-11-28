"""Report schema. Pydantic models, versioned with SCHEMA_VERSION.

`Claim` / `ClaimList` are what a model may propose (the `output_type`). Nothing a model returns carries a verdict or a
proposer: docstruth sets `Verdict.proposer` after extraction, and only a checker observation can make a verdict VALID or
INVALID (see verdict.py).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION = "1"

ClaimKind = Literal[
    "default_value", "provider_fact", "roundtrip_behaviour", "json_field", "symbol", "cli_flag", "snippet", "other"
]


class Claim(BaseModel):
    """One checkable sentence, as proposed. Carries no verdict and no proposer field."""

    # optional for the model: the extractor sets it from the section it asked about (a required field the model must
    # echo failed 5 of 7 live sections at 0.1.24); claims files always carry it
    doc: str = Field(default="", description="doc path; docstruth fills it in, you may omit it")
    line: int = Field(description="1-based line where the quote starts")
    quote: str = Field(description="verbatim text from the doc, at most 300 characters")
    kind: ClaimKind = "other"
    checker: str | None = Field(default=None, description="an implemented checker from list_checkers, or null")
    args: dict[str, str] = Field(default_factory=dict, description="the checker's arguments, all strings")
    unmappable_reason: str | None = Field(
        default=None, description="when checker is null: guidance_or_opinion | roadmap | no_checker"
    )

    @field_validator("kind", mode="before")
    @classmethod
    def _known_kind(cls, v):
        """A label nothing on the verdict path reads: an unknown value becomes 'other' instead of failing the whole
        ClaimList (every sibling claim of the section with it)."""
        return v if v in get_args(ClaimKind) else "other"

    @field_validator("args", mode="before")
    @classmethod
    def _scalars_as_strings(cls, v):
        """Models write 6 or true for '6' / 'true'; checkers compare normalized strings, so coerce scalars only."""
        if isinstance(v, dict):  # a null optional arg (e.g. "flag": null) is dropped, not a failed section
            return {
                k: ("true" if x else "false") if isinstance(x, bool) else str(x) if isinstance(x, (int, float)) else x
                for k, x in v.items()
                if x is not None
            }
        return v


class ClaimList(BaseModel):
    section: str = ""
    claims: list[Claim]  # required: an envelope such as {"action": "respond"} must not validate as an empty list


class Step(BaseModel):
    command: list[str]
    exit_code: int | None
    stdout_excerpt: str = ""


class Observation(BaseModel):
    status: Literal["ran", "blocked"]
    blocked_reason: Literal["credential", "quota", "portal", "network", "timeout", "harness"] | None = None
    steps: list[Step] = Field(default_factory=list)
    observed: str | None = None
    expected: str = ""
    duration_ms: int = 0
    sandbox_id: str = ""
    # a checker may decline after running (e.g. the key is not a field of this release): set and verdict.py honours it
    decline: Literal["no_checker"] | None = None
    decline_text: str = ""


Reason = Literal[
    "match",
    "mismatch_reproduced",
    "needs_credential",
    "needs_quota",
    "needs_portal",
    "needs_network",
    "provider_unavailable",
    "flaky",
    "harness_error",
    "no_checker",
    "qualified",
    "ungrounded_proposal",
    "guidance_or_opinion",
    "roadmap",
    "doc_changed",
]

K_REASONS = (
    "needs_credential",
    "needs_quota",
    "needs_portal",
    "needs_network",
    "provider_unavailable",
    "flaky",
    "harness_error",
    "no_checker",
    "qualified",
)
NOT_CLAIM_REASONS = ("guidance_or_opinion", "roadmap")


class Errata(BaseModel):
    kind: Literal["value", "surface"]
    issue_md_path: str
    alignment_row: str
    for_read: str | None = None
    patch_path: str | None = None
    patch_check: Literal["VALID", "INVALID", "n/a"] = "n/a"
    code_fix_path: str | None = None
    stamp: str | None = None


class Verdict(BaseModel):
    claim: Claim
    claim_id: str | None = None  # gold id for proposer=file claims; None for model proposals
    proposer: Literal["model", "file"]
    verdict: Literal["VALID", "INVALID", "NOT_RUN", "UNCHECKABLE"]
    reason: Reason
    reason_text: str = ""
    observations: list[Observation] = Field(default_factory=list)
    errata: Errata | None = None
    audit: Literal["confirmed", "false_positive", "pending"] | None = None
    known_issue: str | None = None


class SectionFailure(BaseModel):
    doc: str
    section: str
    error_type: Literal["AgentOutputValidationError", "TurnTimeoutError", "ProviderError"]
    attempts: int
    repro: str
    detail: str = ""


class GuardRejection(BaseModel):
    kind: Literal["ungrounded_proposal", "qualified"]
    proposer: Literal["model", "file"] = "model"
    doc: str
    line: int
    quote: str
    reason: str
    proposal_excerpt: str


class SdkCall(BaseModel):
    block: str
    call: str
    provider_id: str
    model_id: str
    session_id: str | None = None
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0
    error_type: str | None = None


class CensusRow(BaseModel):
    script: str
    named_at: str
    command: list[str]
    exit_code: int | None
    stderr_excerpt: str = ""
    verdict: Literal["starts", "fails", "timeout"]


class SandboxInfo(BaseModel):
    openminion_version: str
    python: str
    extras_installed: list[str] = Field(default_factory=list)
    venv_path_hash: str  # identifies the venv's location only; deps_digest identifies its contents
    deps_digest: str = ""  # sha256 of the venv's sorted name==version list (first 12); "" in reports made before it
    # True: installed with the locked closure; False: the lock was not installable here (fallback); None: no lock/older
    constraints_applied: bool | None = None


class SectionResult(BaseModel):
    """Per-section extraction outcome (live runs). ok = a non-empty ClaimList with >= 1 guard-accepted claim."""

    doc: str
    section: str
    start: int
    end: int
    ok: bool
    claims: int = 0
    guard_accepted: int = 0
    salvaged: bool = False
    error_type: str | None = None
    not_reached: bool = False
    out_of_section: int = 0  # claims the model placed outside the section (dropped, counted here)
    salvage_dropped: int = 0  # rows of a salvaged reply that did not validate as a Claim (dropped, counted here)


class Report(BaseModel):
    schema_version: str = SCHEMA_VERSION
    docstruth_version: str
    openminion_version: str
    docs_repo: str
    docs_ref: str
    docs_commit: str
    mode: Literal["live", "proposer=file", "mixed"]
    provider_id: str = ""
    model_id: str = ""
    model_calls: int = 0
    wall_clock_s: float = 0.0
    cost_usd: float = 0.0
    started_at: datetime
    verdicts: list[Verdict] = Field(default_factory=list)
    release_delta: list[Verdict] = Field(default_factory=list)
    census: list[CensusRow] = Field(default_factory=list)
    sandbox: SandboxInfo
    guard_rejections: list[GuardRejection] = Field(default_factory=list)
    sdk_calls: list[SdkCall] = Field(default_factory=list)
    section_failures: list[SectionFailure] = Field(default_factory=list)
    sections: list[SectionResult] = Field(default_factory=list)
    # set only by a tracker lookup; until then invalid_new / invalid_known are null (never "all new")
    tracker_checked: bool = False
    # set by `docstruth recheck`: the run whose claims were re-judged here with NO model call (its mode, model_calls,
    # wall clock and sdk_calls are that run's record, kept for provenance, not work done by the re-check)
    replayed_from: str | None = None
