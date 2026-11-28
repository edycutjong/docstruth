"""Checker contract.

Each checker declares:
- `Args`: a pydantic model; every field is tagged `grounded` (must appear in the quoted sentence: an expected value or
  the subject) or `derived` (a checker constant the sentence never states) via `json_schema_extra={"ground": ...}`;
- `observes`: exactly which surface it reads;
- `normalize()`: how observed and expected values are coerced before comparison;
- `modelled_qualifiers`: qualifiers the checker can represent (the guard refuses the rest as `qualified`);
- `observe(sandbox, args) -> Observation`: runs in a FRESH home root each call (the two-observation rule calls it twice).
"""

from __future__ import annotations

import re
import time
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..sandbox import HomeRoot, Run, Sandbox
from ..schema import Observation, Step


def grounded(desc: str = "", **kw):
    return Field(description=desc, json_schema_extra={"ground": "grounded"}, **kw)


def derived(desc: str = "", **kw):
    return Field(description=desc, json_schema_extra={"ground": "derived"}, **kw)


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


# a whole number written as one word ('six', 'twelve') means that number: 'six' against 6 matches, 'twelve' mismatches
_NUMBER_WORDS = {
    w: n
    for n, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split()
    )
} | {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100}


def norm_scalar(value: object) -> str:
    """Coerce a scalar for comparison: bools -> true/false, None -> unset, numbers without thousands separators, a
    whole number written as one word -> its digits."""
    if value is None:
        return "unset"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    s = str(value).strip().strip("`'\"").strip()
    low = s.lower()
    if low in _NUMBER_WORDS:
        return str(_NUMBER_WORDS[low])
    if low in ("true", "enabled", "on", "yes"):
        return "true"
    if low in ("false", "disabled", "off", "no"):
        return "false"
    m = re.fullmatch(r"(-?[\d,]+(?:\.\d+)?)\s*(?:seconds?|secs?|s|ms|tokens?|bytes?)", s, re.I)
    if m:
        s = m.group(1)
    if low in ("unset", "none", "null", ""):
        return "unset"
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    if re.fullmatch(r"-?\d+\.0+", s):
        s = s.split(".")[0]
    return s


_SCALAR = re.compile(r"-?\d+(?:\.\d+)?|true|false|unset")
_IDENT = re.compile(r"[a-z0-9]+(?:[_.-][a-z0-9]+)+")  # snake_case, kebab-case or dotted: a code identifier, not a label


def incomparable(observed: str | None, expected: str) -> str | None:
    """Why a mismatch between a release value and a proposed `expected` cannot mean the doc is wrong, or None.

    The model copies the documented value as it reads it ('6 tools', 'six', 'no credential', 'require confirmation').
    Against a release value of another kind (a number, a boolean, a code identifier) the mismatch is the proposal's
    spelling, not the doc's error, so the checker declines instead of reaching the two-observation rule."""
    if observed is None:
        return None
    o, e = norm_scalar(observed).casefold(), norm_scalar(expected).casefold()
    if _SCALAR.fullmatch(o) and not _SCALAR.fullmatch(e):
        return f"the release value {o!r} is a number or boolean and the proposed value {expected!r} is not one"
    if _IDENT.fullmatch(o) and " " in e:
        return f"the release value {o!r} is an identifier and the proposed value {expected!r} is a phrase"
    return None


class Checker:
    name: ClassVar[str]
    kind: ClassVar[str]
    observes: ClassVar[str]
    Args: ClassVar[type[BaseModel]]
    modelled_qualifiers: ClassVar[frozenset[str]] = frozenset()
    errata_kind: ClassVar[Literal["value", "surface"]] = "value"

    def observe(self, sb: Sandbox, args: BaseModel) -> Observation:  # pragma: no cover - interface
        raise NotImplementedError

    def expected(self, args: BaseModel) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def matches(self, observed: str | None, expected: str) -> bool:
        return observed is not None and norm_scalar(observed).casefold() == norm_scalar(expected).casefold()

    # helpers ---------------------------------------------------------------------------------------------------------
    @staticmethod
    def _obs(runs: list[Run], observed: str | None, expected: str, home: HomeRoot, t0: float, **kw) -> Observation:
        blocked = next((r for r in runs if r.timed_out), None)
        return Observation(
            status="blocked" if blocked else "ran",
            blocked_reason="timeout" if blocked else None,
            steps=[r.step for r in runs],
            observed=None if blocked else observed,
            expected=expected,
            duration_ms=int((time.monotonic() - t0) * 1000),
            sandbox_id=home.id,
            **kw,
        )

    @staticmethod
    def _fail(runs: list[Run], why: str, expected: str, home: HomeRoot, t0: float) -> Observation:
        """The checker could not observe its subject (non-zero exit, unparseable output): NOT_RUN, never a value."""
        return Observation(
            status="blocked",
            blocked_reason="harness",
            steps=[r.step for r in runs],
            observed=None,
            expected=expected,
            duration_ms=int((time.monotonic() - t0) * 1000),
            sandbox_id=home.id,
            decline_text=why,
        )

    @staticmethod
    def _step_only(cmd: list[str], code: int | None, text: str) -> Step:
        return Step(command=cmd, exit_code=code, stdout_excerpt=text)
