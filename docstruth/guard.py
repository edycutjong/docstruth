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
    """Token rule: a numeric value must not touch other digits ('6' is not grounded by '60'); any other value must not
    touch a word character or hyphen on either side, nor continue as a dotted key, so a truncated value is not grounded
    by a longer one ('--home' by '--home-root', 'warn' by 'warning', 'gpt-4o' by 'gpt-4o-mini')."""
    v = normalize(value).lower()
    if not v:
        return False
    if _NUMERIC.match(v):
        return re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d]|[.,]\d)", quote_lower) is not None
    return re.search(rf"(?<![\w-]){re.escape(v)}(?![\w-]|\.\w)", quote_lower) is not None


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
    # hedges and scope limits a checker observing one fresh install cannot represent
    "hedge": re.compile(
        r"\b(typically|usually|generally|often|normally|depending|depends on|varies|vary|except|otherwise|"
        r"at most|at least|up to|approximately|about|around|roughly)\b",
        re.I,
    ),
    "platform": re.compile(r"\bon (windows|macos|mac os|linux|wsl)\b", re.I),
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
        where = ql
        if name == "command":  # a shell command continued with '\' names its program on an earlier line
            where = normalize(_shell_command(lines, claim.line)).lower() + " " + ql
        if not _grounded_in(value, where):
            return GuardResult("ungrounded_proposal", f"{name} '{value}' is not in the quoted sentence")
    if checker.name == "cli_accepts":
        why = _command_form(args, claim.quote, lines, claim.line)
        if why:
            return GuardResult("ungrounded_proposal", why)
    sent = sentence_of(span, q)
    for qual, rx in QUALIFIERS.items():
        if qual in checker.modelled_qualifiers:
            continue
        if rx.search(sent):
            return GuardResult(
                "qualified", f"sentence carries the qualifier '{qual}', which {checker.name} does not model", args, sent
            )
    why = None
    if "negation" not in checker.modelled_qualifiers and not (
        checker.name == "provider_field" and args.field == "requires_credential"  # its phrase rules read negation
    ):
        why = _negated([v for _, v in grounded_values(checker, args, claim.quote)], sent)
    why = why or _pairing(checker.name, args, sent)
    if not why and checker.name in ("config_default", "provider_field"):  # values only; a command in a block is real
        why = _in_example(lines, claim.line)
    if why:
        return GuardResult("qualified", why, args, sent)
    return GuardResult("accepted", "", args, sent)


_UNIT = r"(?:ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?|h|hours?|bytes?|kb|mb|gb|k|tokens?|%)"
# a number, with an optional unit glued or spaced ("30s", "30 s", "8,000 tokens"), counted once per value
_NUM = re.compile(rf"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s?{_UNIT})?(?![\w])", re.I)
_NUMERIC_UNIT = re.compile(rf"^-?([\d,]+(?:\.\d+)?)\s?{_UNIT}?$", re.I)
_BOOLISH = re.compile(r"\b(true|false|enabled|disabled|on|off|yes|no|null|none|unset)\b", re.I)
_KEYLIKE = re.compile(r"(?<![\w./-])[a-z][a-z0-9]*(?:[._][a-z0-9]+)+(?![\w/-])", re.I)
_UNIT_NAMES = {
    "ms": "ms", "millisecond": "ms", "milliseconds": "ms",
    "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "m": "min", "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "h": "h", "hour": "h", "hours": "h",
    "byte": "bytes", "bytes": "bytes", "kb": "kb", "mb": "mb", "gb": "gb",
}  # fmt: skip
_KEY_UNIT = re.compile(r"_(ms|s|secs?|seconds|minutes|mins?|hours|bytes|kb|mb|gb)$", re.I)


def _pairing(name: str, args, sent: str) -> str | None:
    """The model picks which grounded value to test; refuse when the sentence lets it pick a value of another subject."""
    exp = normalize(str(getattr(args, "expected", "") or "")).lower()
    sl = normalize(sent).lower()
    if _NUMERIC_UNIT.match(exp):
        nums = {n.replace(",", "") for n in _NUM.findall(sl)}
        if len(nums) > 1:
            return f"the sentence states {len(nums)} numbers; which one is the subject's value is not decidable"
        if name == "config_default":
            why = _unit_mismatch(str(args.key), exp, sl)
            if why:
                return why
    elif name == "config_default" and exp and not _adjacent(str(args.key).lower().split(".")[-1], exp, sl):
        # non-numeric default not written right after its key: refuse when another subject could own it
        if _BOOLISH.fullmatch(exp) and len({b.lower() for b in _BOOLISH.findall(sl)}) > 1:
            return "the sentence states more than one boolean-like value; which one is the key's is not decidable"
        key, leaf = str(args.key).lower(), str(args.key).lower().split(".")[-1]
        others = {k.lower() for k in _KEYLIKE.findall(sl)} - {key, leaf, exp}
        others = {k for k in others if k not in key.split(".") and not key.startswith(k + ".") and k not in exp}
        if others:
            return f"the sentence names another config key ({sorted(others)[0]}); the value may belong to it"
    if name == "provider_field" and exp and exp not in ("true", "false"):
        pid, i = str(args.provider_id).lower(), sl.find(exp)
        j = sl.find(pid)
        if i >= 0 and j >= 0 and abs(i - j) > 80:
            return "the provider id and the value are more than 80 characters apart in the sentence"
    return None


_NEG = re.compile(r"\b(not|never|cannot|no longer)\b|n't\b", re.I)
_CONTRAST = re.compile(r"\b(instead|deprecated|removed|replaced by|rather than|alias(?:es)? (?:of|for))\b", re.I)


def _negated(values: list[str], sent: str) -> str | None:
    """'does not accept --x; use --y instead' or 'does not default to 6': the checker would test the opposite.
    A negation counts within 40 characters before a tested value; a contrast word anywhere in the sentence."""
    sl = normalize(sent).lower()
    m = _CONTRAST.search(sl)
    if m:
        return f"the sentence contrasts ('{m.group(1)}'); which side the checker tests is not decidable"
    for v in values:
        for hit in re.finditer(re.escape(normalize(v).lower()), sl):
            n = _NEG.search(sl[max(0, hit.start() - 40) : hit.start()])
            if n:
                return f"the sentence negates '{v}' ('{n.group(0)}'); the checker tests the positive statement"
    return None


def _adjacent(leaf: str, exp: str, sl: str) -> bool:
    """The value follows the key within three words ('default_action: require_confirm', 'x defaults to 6')."""
    rx = rf"(?<![\w-]){re.escape(leaf)}(?![\w-])\W{{0,6}}(?:[\w-]+\W+){{0,3}}?{re.escape(exp)}(?![\w-])"
    return re.search(rx, sl) is not None


def _unit_mismatch(key: str, exp: str, sl: str) -> str | None:
    """'30 seconds' against a key read in ms (or no unit in the key) cannot be compared by digits alone."""
    m = _NUMERIC_UNIT.match(exp)
    digits = m.group(1) if m else exp
    said = re.search(rf"(?<![\d.,]){re.escape(digits)}\s?({_UNIT})(?![\w])", sl, re.I)
    if not said:
        return None
    unit = _UNIT_NAMES.get(said.group(1).lower())
    if unit is None:  # tokens, %, k: not a unit a key suffix encodes
        return None
    km = _KEY_UNIT.search(key.split(".")[-1])
    key_unit = _UNIT_NAMES.get(km.group(1).lower()) if km else None
    if key_unit != unit:
        return f"the sentence gives the value in {unit}, the key {'is read in ' + key_unit if key_unit else 'names no unit'}"
    return None


def _shell_command(lines: list[str], line_no: int) -> str:
    """The whole shell command a line belongs to when the lines above end with a backslash continuation."""
    start = line_no
    while start > 1 and lines[start - 2].rstrip().endswith("\\"):
        start -= 1
    return " ".join(ln.rstrip().rstrip("\\") for ln in lines[start - 1 : line_no])


def _fence_opened_at(lines: list[str], line_no: int) -> int:
    """The line of the code fence line_no sits inside, or 0 when it is not inside one."""
    inside, opened = False, 0
    for n, ln in enumerate(lines[: line_no - 1], 1):
        if _FENCE.match(ln):
            inside, opened = not inside, n
    return opened if inside else 0


_CODE_SPAN = re.compile(r"`([^`]+)`")
_BARE_WORD = re.compile(r"[a-z][a-z0-9_-]*")


def _command_form(args, raw_quote: str, lines: list[str], line_no: int) -> str | None:
    """cli_accepts: the model assembles `command` from words of the sentence, so (1) the sentence must WRITE the command
    (a code span, a code block, or 'openminion <sub>' spelled out), not just use its words in prose ('init your config'
    is not `openminion init`), and the words must start that written command; (2) the command must be the WHOLE written
    command, so a shorter one whose help lacks the flag ('config' for `config export --out`) is refused instead of
    becoming 'flag absent'. Options and option values ('--agent-id x') may follow; any other bare word refuses."""
    words = args.command.lower().split()
    sub = " ".join(words[1:] if words[0] == "openminion" and len(words) > 1 else words)
    spans = [normalize(t) for t in _CODE_SPAN.findall(raw_quote)]
    cands = [(t, False) for t in spans]  # original case: an all-caps word is a placeholder (NAME), not a subcommand
    if _fence_opened_at(lines, line_no):
        cands.append((normalize(_shell_command(lines, line_no)), False))
    ql = normalize(_CODE_SPAN.sub(" | ", raw_quote))  # prose only: a code span is judged as written above
    if _grounded_in(" ".join(words), ql.lower()) and words[0] == "openminion":
        cands.append((ql, True))  # spelled out in prose: where the command ends is unknown unless the flag follows
    starts = []  # (text, end of the command words, prose?) where the words START the written command
    for t, prose in cands:
        for m in re.finditer(rf"(?<![\w-]){re.escape(sub)}(?![\w-])", t, re.I):
            before = [tok for tok in t[: m.start()].lower().split() if not tok.startswith("-")]
            if not before or before[-1] in ("openminion", "$") or words[0] != "openminion":
                starts.append((t, m.end(), prose))
    if not starts:
        return (
            f"'{args.command}' is not written as a command in the sentence (code span, code block or 'openminion ...')"
        )
    flag = (args.flag or "").lower()
    ok = flag_here = False
    for t, end, prose in starts:
        rest = t[end:]
        k = re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", rest, re.I) if flag else None
        toks = (rest[: k.start()] if k else rest).split()
        if prose and k is None:
            toks = toks[:1]  # in prose the command ends at the first word that cannot extend it ('... init to create')
        prev, stray = "", False
        for tok in toks:
            word = tok.rstrip(".,;:!?)")
            placeholder = word.isupper() or word[:1] in "<[{$"
            low = word.lower()
            if (
                _BARE_WORD.fullmatch(low)
                and not placeholder
                and not prev.startswith("-")
                and not (prose and low in _PROSE_WORDS)
            ):
                stray = True
                break
            prev = tok
        if stray:  # one written instance that continues past the command refuses, whatever the others show
            return (
                f"the written command continues past '{sub}'; testing the shorter command would test another help page"
            )
        ok, flag_here = True, flag_here or k is not None
    if ok and flag and not flag_here:
        # the flag is not written after this command: accept it only as a standalone option span ('use `--x` with
        # `openminion y`'), never when it sits inside another written command ('`openminion run --force`')
        with_flag = [s for s in spans if re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", s, re.I)]
        if not with_flag or any(not s.lstrip().startswith("-") for s in with_flag):
            return f"{args.flag} is not written with '{sub}'; it may belong to another command"
        if not _flag_bound(sub, flag, raw_quote):  # '`config export` writes the file; `--force` is only for import'
            return (
                f"{args.flag} is written in another clause than '{sub}'; which command it belongs to is not decidable"
            )
    return None if ok else f"the written command continues past '{sub}'"


# a standalone option span belongs to the command only inside one clause: split on , ; ( ), a dash, a sentence end, and
# before but / whereas / while / only / unlike (never inside a code span)
_FLAG_CLAUSE = re.compile(r"[;,()—–]|\s--?\s|\.\s|\b(?:but|whereas|while|only|unlike)\b", re.I)


def _clauses(raw_quote: str) -> list[str]:
    out, cur = [], ""
    for k, part in enumerate(re.split(r"(`[^`]+`)", raw_quote)):
        if k % 2:  # a code span stays whole
            cur += part
            continue
        first, *rest = _FLAG_CLAUSE.split(part)
        cur += first
        for piece in rest:
            out.append(cur)
            cur = piece
    return [*out, cur]


def _flag_bound(sub: str, flag: str, raw_quote: str) -> bool:
    """The standalone option span shares a clause with the written command."""
    cmd = re.compile(rf"(?<![\w-]){re.escape(sub)}(?![\w-])", re.I)
    tok = re.compile(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", re.I)
    for clause in _clauses(raw_quote):
        spans = [normalize(t) for t in _CODE_SPAN.findall(clause)]
        if cmd.search(normalize(clause)) and any(tok.search(t) and t.lstrip().startswith("-") for t in spans):
            return True
    return False


# words that end a command spelled out in prose ('run openminion config init to create the file')
_PROSE_WORDS = frozenset(
    "to and or with for the a an then in on at from first again once before after when if is are was will can should "
    "must may it this that which as by of so but until while without into now here there command creates writes prints "
    "shows starts runs opens lists returns exits reads saves accepts takes needs requires prompts uses generates "
    "launches stops installs checks".split()
)


def _in_example(lines: list[str], line_no: int) -> str | None:
    """A value inside a fenced code block is an example unless the lines just above the fence call it a default."""
    opened = _fence_opened_at(lines, line_no)
    if not opened:
        return None
    intro = " ".join(lines[max(0, opened - 4) : opened - 1]).lower()
    return None if "default" in intro else "the sentence is inside a code example, not a statement of a default"
