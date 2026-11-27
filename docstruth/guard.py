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
_SENT_END = re.compile(r"[.?!]\s+(?=[A-Z`*\[(])")
_NUMERIC = re.compile(r"^-?[\d,]+(\.\d+)?$")


def _grounded_in(value: str, quote_lower: str) -> bool:
    """Substring rule; a numeric value must not touch other digits ('6' is not grounded by '60')."""
    v = normalize(value).lower()
    if _NUMERIC.match(v):
        return re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d]|[.,]\d)", quote_lower) is not None
    return v in quote_lower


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
    kinds: list[str] = []
    i = lo
    while i <= hi:
        line = lines[i - 1]
        if _is_table(line):
            spans.append((i, normalize(line)))
            kinds.append("row")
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
        kinds.append("prose")
        i = e + 1
    # a quote may run across two ADJACENT PROSE spans (a list item continuing after a break); never across table rows,
    # so a key from one row can never be paired with a value from the next
    for k in range(len(spans) - 1):
        if kinds[k] == kinds[k + 1] == "prose":
            spans.append((spans[k][0], spans[k][1] + " " + spans[k + 1][1]))
    return spans


def sentence_of(span: str, quote: str) -> str:
    """The sentence(s) of `span` that contain the normalized quote."""
    k = span.find(quote)
    if k < 0:
        return quote
    # a sentence ends at . ? ! followed by a space and a capital letter (so "e.g. when" does not end one)
    bounds = [m.end() for m in _SENT_END.finditer(span)]
    start = max([b for b in bounds if b <= k], default=0)
    end = min([b for b in bounds if b >= k + len(quote)], default=len(span))
    return span[start:end]


@dataclass
class GuardResult:
    status: Literal["accepted", "ungrounded_proposal", "qualified", "unmapped"]
    reason: str
    args: object | None = None  # the validated arg model when accepted
    sentence: str = ""


def _in_window(claim: Claim, lines: list[str]) -> str | None:
    q = normalize(claim.quote)
    if not q or not 1 <= claim.line <= len(lines):
        return None
    return next((t for _, t in window(lines, claim.line) if q in t), None)


def check(claim: Claim, lines: list[str]) -> GuardResult:
    if not claim.checker:
        # even a claim with no checker must quote the doc, or it could pad the refusal / not-claim counts
        if _in_window(claim, lines) is None:
            return GuardResult("ungrounded_proposal", f"quote not found in the sentence or row at line {claim.line} ±2")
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
        if not _grounded_in(value, ql):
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
