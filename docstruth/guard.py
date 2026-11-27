"""Deterministic proposal guard. Runs on every claim (model- or file-proposed) before any checker.

Rules (spec Core Feature 2):
- quote, doc lines and args are normalized the same way: backticks and emphasis stripped (`*`, `**`, and `_` only where it
  wraps a word, never inside an identifier such as `max_tools_per_turn`), Markdown links `[text](url)` -> `text`, table
  pipes -> spaces, whitespace collapsed (line wraps included);
- the normalized quote must be a substring of the window: the paragraph or table row touching the claimed line +-2;
- the checker must be implemented and the args must validate against its pydantic model;
- every `grounded` arg must be a substring of the normalized quote (case-insensitive); `derived` args are checker
  constants and are validated by the model only;
- a sentence carrying a qualifier the checker does not model -> UNCHECKABLE · qualified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from .checkers import REGISTRY, grounded_values
from .schema import Claim

_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_EMPH = re.compile(r"\*{1,3}")
_UNDERSCORE_WRAP = re.compile(r"(?<![\w])_{1,2}([^_\s][^_]*?[^_\s]|[^_\s])_{1,2}(?![\w])")
_BACKTICK = re.compile(r"`+")
_PIPE = re.compile(r"\|")
_SPACE = re.compile(r"\s+")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^#{1,6}\s")

# qualifiers a checker may not model -> UNCHECKABLE · qualified
QUALIFIERS: dict[str, re.Pattern[str]] = {
    "when": re.compile(r"\bwhen\b", re.I),
    "if": re.compile(r"\bif\b", re.I),
    "unless": re.compile(r"\bunless\b", re.I),
    "per-provider": re.compile(r"\bper[- ]provider\b", re.I),
    "unset": re.compile(r"\bunset\s*;", re.I),
    "range": re.compile(r"\b\d[\d,]*\s*(?:–|—|\bto\b)\s*\d|\b\d+\s+-\s+\d+\b"),
    "future": re.compile(r"\bwill\b", re.I),
    "previously": re.compile(r"\bpreviously\b", re.I),
    "now": re.compile(r"\bnow\b", re.I),
    "was": re.compile(r"\bwas\b", re.I),
    "no longer": re.compile(r"\bno longer\b", re.I),
    "changed from": re.compile(r"\bchanged from\b", re.I),
}


def normalize(text: str) -> str:
    text = _LINK.sub(r"\1", text or "")
    text = _BACKTICK.sub("", text)
    text = _EMPH.sub("", text)
    text = _UNDERSCORE_WRAP.sub(r"\1", text)
    text = _PIPE.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def _is_table(line: str) -> bool:
    return line.lstrip().startswith("|")


def _is_break(line: str) -> bool:
    return not line.strip() or bool(_FENCE.match(line)) or bool(_HEADING.match(line)) or _is_table(line)


def window(lines: list[str], line_no: int, spread: int = 2, grow: int = 8) -> list[tuple[int, str]]:
    """Paragraph-or-row spans touching line_no +- spread. Each span is (start line, normalized text).

    A table row is its own span; a prose paragraph (a sentence wrapped over several lines) counts whole, up to `grow`
    lines beyond the +-spread band.
    """
    n = len(lines)
    lo, hi = max(1, line_no - spread), min(n, line_no + spread)
    spans: list[tuple[int, str]] = []
    i = lo
    while i <= hi:
        line = lines[i - 1]
        if _is_table(line):
            spans.append((i, normalize(line)))
            i += 1
            continue
        if _is_break(line):
            i += 1
            continue
        s = i
        while s > 1 and s > lo - grow and not _is_break(lines[s - 2]):
            s -= 1
        e = i
        while e < n and e < hi + grow and not _is_break(lines[e]):
            e += 1
        spans.append((s, normalize(" ".join(lines[s - 1 : e]))))
        i = e + 1
    # a quote may also run across two adjacent spans (a list item continuing after a break): keep a joined span too
    if len(spans) > 1:
        spans.append((spans[0][0], " ".join(t for _, t in spans)))
    return spans


def sentence_of(span: str, quote: str) -> str:
    """The sentence(s) of `span` that contain the normalized quote."""
    k = span.find(quote)
    if k < 0:
        return quote
    start = max(span.rfind(". ", 0, k), span.rfind("? ", 0, k), span.rfind("! ", 0, k))
    start = 0 if start < 0 else start + 2
    ends = [x for x in (span.find(". ", k + len(quote)), span.find("? ", k + len(quote))) if x >= 0]
    end = min(ends) + 1 if ends else len(span)
    return span[start:end]


@dataclass
class GuardResult:
    status: Literal["accepted", "ungrounded_proposal", "qualified", "unmapped"]
    reason: str
    args: object | None = None  # the validated arg model when accepted
    sentence: str = ""


def check(claim: Claim, lines: list[str]) -> GuardResult:
    if not claim.checker:
        why = claim.unmappable_reason or "no_checker"
        return GuardResult("unmapped", why if why in ("guidance_or_opinion", "roadmap") else "no_checker")
    checker = REGISTRY.get(claim.checker)
    if checker is None:
        return GuardResult("ungrounded_proposal", f"checker '{claim.checker}' is not implemented")
    try:
        args = checker.Args.model_validate(claim.args)
    except ValidationError as e:
        first = e.errors()[0]
        return GuardResult("ungrounded_proposal", f"args do not validate: {first.get('loc')} {first.get('msg')}")
    q = normalize(claim.quote)
    if not q:
        return GuardResult("ungrounded_proposal", "empty quote")
    if not 1 <= claim.line <= len(lines):
        return GuardResult("ungrounded_proposal", f"line {claim.line} is outside the doc (1-{len(lines)})")
    span = next((t for _, t in window(lines, claim.line) if q in t), None)
    if span is None:
        return GuardResult("ungrounded_proposal", f"quote not found in the sentence or row at line {claim.line} ±2")
    ql = q.lower()
    for name, value in grounded_values(checker, args, claim.quote):
        if normalize(value).lower() not in ql:
            return GuardResult("ungrounded_proposal", f"{name} '{value}' is not in the quoted sentence")
    sent = sentence_of(span, q)
    for qual, rx in QUALIFIERS.items():
        if qual in checker.modelled_qualifiers:
            continue
        if rx.search(sent):
            return GuardResult(
                "qualified", f"sentence carries the qualifier '{qual}', which {checker.name} does not model", args, sent
            )
    return GuardResult("accepted", "", args, sent)
