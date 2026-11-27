"""provider_field(provider_id, field, expected): a field of one entry in `openminion setup --list-providers --json`."""

from __future__ import annotations

import json
import re
import time
from typing import Literal

from ..sandbox import Sandbox
from ..schema import Observation
from .base import Checker, StrictArgs, derived, grounded, norm_scalar

FIELDS = ("id", "label", "base_url", "credential_env", "requires_credential", "recommended_models")
# requires_credential is stated in prose ("needs no credential"), so its expected value is grounded by phrase, not by
# the literal word true/false (the only field with such a rule).
NO_CRED = re.compile(
    r"\b(needs?|requires?) no (credential|api key|key)\b|\bwithout (a |an )?(credential|api key)\b", re.I
)
CRED = re.compile(r"\b(needs?|requires?) (a |an )?(credential|api key|key)\b", re.I)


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
            want = norm_scalar(args.expected)
            ok = (want == "false" and NO_CRED.search(quote)) or (want == "true" and CRED.search(quote))
            if not ok:
                out.append(("expected", args.expected))  # falls back to the literal substring rule (will refuse)
        else:
            out.append(("expected", args.expected))
        return out

    def matches(self, observed: str | None, expected: str) -> bool:
        if observed is None:
            return False
        if observed.startswith("list:"):
            return norm_scalar(expected) in observed.removeprefix("list:").split(",")
        return norm_scalar(observed).lower() == norm_scalar(expected).lower()

    def observe(self, sb: Sandbox, args: Args) -> Observation:
        t0 = time.monotonic()
        with sb.home() as h:
            r = h.om("setup", "--list-providers", "--json")
            observed = None
            if r.step.exit_code == 0:
                try:
                    providers = {p["id"]: p for p in json.loads(r.stdout)["providers"]}
                except (ValueError, KeyError, TypeError):
                    observed = "unparseable --json output"
                else:
                    p = providers.get(args.provider_id.lower())
                    if p is None:
                        observed = f"no provider '{args.provider_id}' in the catalog"
                    else:
                        v = p.get(args.field)
                        observed = "list:" + ",".join(map(str, v)) if isinstance(v, list) else norm_scalar(v)
            else:
                observed = f"exit {r.step.exit_code}"
            return self._obs([r], observed, args.expected, h, t0)
