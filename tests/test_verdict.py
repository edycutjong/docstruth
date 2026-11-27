"""Two-observation rule with a scripted checker (no subprocess)."""

from typing import ClassVar

import pytest
from pydantic import BaseModel

from docstruth import verdict
from docstruth.checkers import REGISTRY
from docstruth.checkers.base import Checker, grounded
from docstruth.schema import Claim, Observation

DOC = ["# T", "", "The answer is `42`."]


class _Args(BaseModel):
    expected: str = grounded()


class Scripted(Checker):
    name = "scripted"
    kind = "other"
    observes = "a list of canned values"
    Args = _Args
    values: ClassVar[list] = []

    def expected(self, args):
        return args.expected

    @staticmethod
    def ground(args, quote):
        return [("expected", args.expected)]

    def observe(self, sb, args):
        v = self.values.pop(0)
        if v == "BLOCK":
            return Observation(status="blocked", blocked_reason="timeout", expected=args.expected)
        return Observation(status="ran", observed=v, expected=args.expected)


@pytest.fixture
def scripted():
    REGISTRY["scripted"] = Scripted()
    yield Scripted
    REGISTRY.pop("scripted")


def _judge(values, scripted):
    scripted.values = list(values)
    c = Claim(doc="docs/t.md", line=3, quote="The answer is `42`.", checker="scripted", args={"expected": "42"})
    return verdict.judge(c, "model", DOC, sb=object())[0]


def test_match_is_valid_after_one_observation(scripted):
    v = _judge(["42"], scripted)
    assert (v.verdict, v.reason, len(v.observations)) == ("VALID", "match", 1)


def test_reproduced_mismatch_is_invalid(scripted):
    v = _judge(["41", "41"], scripted)
    assert (v.verdict, v.reason, len(v.observations)) == ("INVALID", "mismatch_reproduced", 2)
    assert v.audit == "pending"


def test_disagreeing_observations_are_not_run_flaky(scripted):
    assert _judge(["41", "42"], scripted).reason == "flaky"
    assert _judge(["41", "40"], scripted).reason == "flaky"
    assert _judge(["41", "BLOCK"], scripted).verdict == "NOT_RUN"


def test_blocked_first_observation_is_not_run(scripted):
    v = _judge(["BLOCK"], scripted)
    assert (v.verdict, v.reason) == ("NOT_RUN", "flaky")


def test_no_sandbox_is_needs_network():
    c = Claim(
        doc="docs/t.md",
        line=3,
        quote="`answer` | `42`",
        checker="config_default",
        args={"key": "answer", "expected": "42"},
    )
    lines = ["# T", "", "| `answer` | `42` |"]
    v = verdict.judge(c, "model", lines, sb=None)[0]
    assert (v.verdict, v.reason) == ("NOT_RUN", "needs_network")
