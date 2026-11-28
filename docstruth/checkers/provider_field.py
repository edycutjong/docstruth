"""provider_field(provider_id, field, expected): a field of one entry in `openminion setup --list-providers --json`."""

from __future__ import annotations

import json
import re
import time
from typing import Literal

from ..sandbox import Sandbox
from ..schema import Observation
from .base import Checker, StrictArgs, derived, grounded, incomparable, norm_scalar

FIELDS = ("id", "label", "base_url", "credential_env", "requires_credential", "recommended_models")
# requires_credential is stated in prose ("needs no credential"), so its expected value is grounded by phrase, not by
# the literal word true/false (the only field with such a rule).
NO_CRED = re.compile(
    r"\b(needs?|requires?) no (credential|api key|key)\b|\bwithout (a |an )?(credential|api key)\b", re.I
)
CRED = re.compile(r"\b(needs?|requires?) (a |an )?(credential|api key|key)\b", re.I)
NEGATION = re.compile(r"\b(not|no|never|without|doesn't|don't|does not|do not)\b(\W+\w+){0,3}\W*$", re.I)
# "gpt-4o, gpt-4o-mini, or o1" names three models; '/' only when spaced (OpenRouter ids contain it)
# clauses split on , ; ( ) and a sentence end, and before but/while/whereas/unlike: two providers joined in one sentence
# ("OpenAI requires a key, Ollama needs no credential") never share a clause
_CLAUSE = re.compile(r"[;,()]|\.\s|\b(?:but|while|whereas|unlike)\b", re.I)
_LIST_SEP = re.compile(r",|;|\||\s+(?:and|or)\s+|\s*&\s*|\s+/\s+")
# `field` is derived (the sentence never names it), so the model picks it. A value whose shape cannot belong to the picked
# field is a mis-paired proposal, not a doc error.
SHAPES = {
    "base_url": re.compile(r"://|^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?(/|$)", re.I),
    "credential_env": re.compile(r"^[A-Z][A-Z0-9_]*$"),
}


def _positive_cred(quote: str) -> bool:
    """CRED matched and no negation within 3 words before it ("does not require a credential" is NOT positive)."""
    m = CRED.search(quote)
    return bool(m) and not NEGATION.search(quote[: m.start()])


class Args(StrictArgs):
    provider_id: str = grounded("catalog id, e.g. openai")
    field: Literal[FIELDS] = derived("a catalog field name")  # type: ignore[valid-type]
    expected: str = grounded("the documented value")


class ProviderField(Checker):
    name = "provider_field"
    kind = "provider_fact"
    observes = "one provider entry of `openminion setup --list-providers --json` in a fresh home"
    Args = Args

    def expected(self, args: Args) -> str:
        return args.expected

    @staticmethod
    def ground(args: Args, quote: str) -> list[tuple[str, str]]:
        out = [("provider_id", args.provider_id)]
        if args.field == "requires_credential":
            # the phrase must sit in the provider's own clause ('Ollama needs no credential, but OpenAI requires a key')
            want, pid = norm_scalar(args.expected), args.provider_id.lower()
            mine = [c for c in _CLAUSE.split(quote) if re.search(rf"(?<![\w-]){re.escape(pid)}(?![\w-])", c, re.I)]
            ok = any((want == "false" and NO_CRED.search(c)) or (want == "true" and _positive_cred(c)) for c in mine)
            if not ok:
                # falls back to the literal substring rule: refused unless the phrase itself is quoted, and a quoted
                # phrase ('no credential') is not a boolean, so observe() declines it as incomparable
                out.append(("expected", args.expected))
        else:
            out.append(("expected", args.expected))
        return out

    def matches(self, observed: str | None, expected: str) -> bool:
        if observed is None:
            return False
        if observed.startswith("list:"):
            have = [x.strip().casefold() for x in observed.removeprefix("list:").split(",")]
            want = [w.strip().casefold() for w in _LIST_SEP.split(norm_scalar(expected)) if w.strip()]
            return bool(want) and all(w in have for w in want)
        o, e = norm_scalar(observed).lower(), norm_scalar(expected).lower()
        if "://" in o and "://" in e:  # 'https://x/v1' and 'https://x/v1/' name the same endpoint
            o, e = o.rstrip("/"), e.rstrip("/")
        return o == e

    def observe(self, sb: Sandbox, args: Args) -> Observation:
        t0 = time.monotonic()
        with sb.home() as h:
            r = h.om("setup", "--list-providers", "--json")
            if r.step.exit_code != 0:
                return self._fail([r], f"setup --list-providers exited {r.step.exit_code}", args.expected, h, t0)
            try:
                providers = {p["id"]: p for p in json.loads(r.stdout)["providers"]}
            except (ValueError, KeyError, TypeError):
                return self._fail([r], "unparseable --json output", args.expected, h, t0)
            p = providers.get(args.provider_id.lower())
            if p is None:
                return self._obs(
                    [r],
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"no provider id '{args.provider_id}' in the catalog (not observable here)",
                )
            if args.field == "id":
                return self._obs(
                    [r],
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text="'id' is the key the provider was looked up by; comparing it is a tautology",
                )
            if args.field not in p:
                return self._obs(
                    [r],
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"the catalog entry has no field '{args.field}'",
                )
            observed = _as_observed(p.get(args.field))
            if not self.matches(observed, args.expected):
                why = (
                    self.mispaired(p, args)
                    or self.other_provider(providers, args)
                    or incomparable(observed, args.expected)
                )
                if why:
                    return self._obs([r], None, args.expected, h, t0, decline="no_checker", decline_text=why)
            return self._obs([r], observed, args.expected, h, t0)

    def other_provider(self, providers: dict, args: Args) -> str | None:
        """The documented value is ANOTHER provider's value of the same field ('openai uses OPENAI_API_KEY; groq uses
        GROQ_API_KEY' proposed as groq=OPENAI_API_KEY): the proposal paired the value with the wrong provider. Booleans
        are bound by clause in ground() instead (every boolean value belongs to some provider)."""
        if args.field == "requires_credential":
            return None
        for pid, entry in providers.items():
            if pid != args.provider_id.lower() and args.field in entry:
                if self.matches(_as_observed(entry[args.field]), args.expected):
                    return f"the documented value is provider '{pid}''s {args.field}, not '{args.provider_id}''s"
        return None

    def mispaired(self, entry: dict, args: Args) -> str | None:
        """A mismatch the proposal caused: the documented value is another field's value, or cannot be this field's.
        Such a claim declines (UNCHECKABLE · no_checker); it never becomes INVALID."""
        for f in FIELDS:
            if f != args.field and f in entry and self.matches(_as_observed(entry[f]), args.expected):
                return (
                    f"the documented value is this provider's '{f}', not its '{args.field}': "
                    "the proposal paired it with the wrong field"
                )
        if args.field == "recommended_models" and any(" " in w.strip() for w in _LIST_SEP.split(args.expected)):
            return "the documented list is not a plain list of model ids; which ids it names is not decidable"
        shape = SHAPES.get(args.field)
        if shape and not shape.search(norm_scalar(args.expected)):
            return f"'{args.expected}' does not have the shape of a {args.field} value: the proposal picked the wrong field"
        return None


def _as_observed(v: object) -> str:
    return "list:" + ",".join(map(str, v)) if isinstance(v, list) else norm_scalar(v)
