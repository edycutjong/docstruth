"""roundtrip(behaviour): the config round-trip fold, `config export` -> `config import [--force]` -> `config export`, diffed.

Behaviours (all observed in a fresh echo-provider home):
- merge_preserves_unrelated: customise one unrelated key (the control), then import a one-key partial file WITHOUT --force;
  observed `preserved` when no other key changed (the customised one included).
- force_replaces: the same control, then the partial file WITH --force; observed `replaced` when keys outside it changed.
- credentials_excluded: import a canary api_key, then a default export and an `--include-secrets` export (the control);
  observed `excluded` when only the control carries the canary.
- key_survives:<dotted.key>: import <key>=<probe value>; observed `survives` when the next export carries that value.
`observed` is the normalized diff summary that the two-observation rule compares; the steps are the pasteable script.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import yaml
from pydantic import field_validator

from ..sandbox import HomeRoot, Run, Sandbox
from ..schema import Observation
from .base import Checker, StrictArgs, derived

BEHAVIOURS = ("merge_preserves_unrelated", "force_replaces", "credentials_excluded")
EXPECTED = {"merge_preserves_unrelated": "preserved", "force_replaces": "replaced", "credentials_excluded": "excluded"}
PROBE_KEY = "runtime.tool_selection.max_tools_per_turn"
SEED_KEY = "runtime.tool_selection.tool_prompt_token_budget"  # the unrelated key the merge/force control customises
CANARY = "docstruth-canary-0000"


class Args(StrictArgs):
    behaviour: str = derived(
        "merge_preserves_unrelated | force_replaces | credentials_excluded | key_survives:<dotted.key>"
    )
    value: str | None = derived("key_survives only: JSON probe value to import (default: a mutated copy)", default=None)

    @field_validator("behaviour")
    @classmethod
    def _known(cls, v: str) -> str:
        if v in BEHAVIOURS or (v.startswith("key_survives:") and len(v) > len("key_survives:")):
            return v
        raise ValueError(f"unknown behaviour {v!r}")


def flatten(d: object, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    if isinstance(d, dict) and d:
        for k, v in d.items():
            out.update(flatten(v, f"{prefix}{k}."))
    else:
        out[prefix[:-1]] = d
    return out


def nest(dotted: str, value: object) -> dict:
    out: dict = {}
    cur = out
    parts = dotted.split(".")
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value
    return out


def mutate(v: object) -> object:
    if isinstance(v, bool):
        return not v
    if isinstance(v, int):
        return v + 1
    return None  # strings/enums are never probed: an arbitrary string may be validated away (no false INVALID)


def _bool_int_leaves(v: object) -> bool:
    if isinstance(v, dict):
        return bool(v) and all(_bool_int_leaves(x) for x in v.values())
    return isinstance(v, (bool, int))


# a behaviour is grounded only when the sentence talks about it (no behaviour on an unrelated sentence)
KEYWORDS = {
    "merge_preserves_unrelated": re.compile(r"merge|preserv|keeps?\b|unrelated", re.I),
    "force_replaces": re.compile(r"--force|\bforce\b|replac|overwrit", re.I),
    "credentials_excluded": re.compile(r"credential|secret|api[_ ]?key|token", re.I),
}
# polarity: the sentence must also say the direction the checker tests, and must not narrow it with "only"
POLARITY = {
    "merge_preserves_unrelated": re.compile(r"merge|preserv|keeps?\b|untouched|unchanged", re.I),
    "force_replaces": re.compile(r"replac|overwrit", re.I),
    "credentials_excluded": re.compile(
        r"omit|exclud|strip|leaves? out|without|not (?:include|export|contain|write)|never", re.I
    ),
}
_ONLY = re.compile(r"\bonly\b(?! when)", re.I)
# the three fixed experiments run `config export` / `config import`: the sentence must be about that round trip, or a
# keyword match would stamp VALID on a sentence the run never tested ("The API key is never printed to the terminal.",
# "Import the client and set your API key; it is never written to disk.", "Export your API key in the shell; ...").
# Signs of the config round trip: 'config', a round trip, an export as a thing ('a normal export'), an imported file,
# or an export and an import in the same sentence. A bare 'import' (Python) or 'export' (a shell variable) is not one.
_EXP, _IMP = r"\bexport(?:s|ed)?\b", r"\bimport(?:s|ed)?\b"
SURFACE = re.compile(
    rf"\bconfig\b|\bround[- ]?trip\b|\b(?:a|an|the|normal|default|full|plain)\s+export\b"
    rf"|\bimported\s+(?:file|config|settings|values)\b|{_EXP}.*{_IMP}|{_IMP}.*{_EXP}",
    re.I | re.S,
)


class Roundtrip(Checker):
    name = "roundtrip"
    kind = "roundtrip_behaviour"
    observes = "`config export` -> `config import [--force]` -> `config export` in a fresh echo-provider home"
    Args = Args
    # e.g. "Add --force only when the file should replace"; negation: POLARITY reads "not included" as the direction
    modelled_qualifiers = frozenset({"when", "if", "negation"})

    def expected(self, args: Args) -> str:
        return "survives" if args.behaviour.startswith("key_survives:") else EXPECTED[args.behaviour]

    @staticmethod
    def ground(args: Args, quote: str) -> list[tuple[str, str]]:
        if args.behaviour.startswith("key_survives:"):
            return [("key", args.behaviour.split(":", 1)[1].split(".")[-1])]
        if not KEYWORDS[args.behaviour].search(quote):
            return [("behaviour keyword", f"<a word about {args.behaviour}>")]  # never in the quote -> refused
        if not SURFACE.search(quote):
            return [
                ("roundtrip surface", "<a sentence about config export or import>")
            ]  # never in the quote -> refused
        if not POLARITY[args.behaviour].search(quote) or _ONLY.search(quote):
            return [("behaviour direction", f"<the direction {args.behaviour} tests, without 'only'>")]
        return []

    def _export(self, h: HomeRoot, name: str, *extra: str) -> tuple[Run, dict | None]:
        """The exported config, or None when the export failed (non-zero exit, no file, or not a non-empty mapping). A
        failed export is a harness failure: read as an empty config it would look like every key changed (a false
        mismatch) or like the canary was excluded (a false match)."""
        path = h.home / name
        r = h.om("config", "export", "--out", str(path), *extra)
        r.step.command = [c if c != str(path) else name for c in r.step.command]
        if r.step.exit_code != 0 or not path.exists():
            return r, None
        data = yaml.safe_load(path.read_text())
        # an empty or non-mapping export (exit 0) is a harness failure too, never an empty config
        return r, (data if isinstance(data, dict) and data else None)

    def _export_failed(self, runs: list[Run], name: str, args: Args, h: HomeRoot, t0: float) -> Observation:
        code = runs[-1].step.exit_code
        return self._fail(runs, f"config export ({name}) exited {code} or wrote no file", self.expected(args), h, t0)

    def _import(self, h: HomeRoot, name: str, payload: dict, force: bool) -> Run:
        path = h.home / name
        path.write_text(yaml.safe_dump(payload, sort_keys=True))
        r = h.om("config", "import", *(["--force"] if force else []), str(path))
        r.step.command = [c if c != str(path) else name for c in r.step.command]
        return r

    def observe(self, sb: Sandbox, args: Args) -> Observation:
        t0 = time.monotonic()
        b = args.behaviour
        with sb.home() as h:
            init = h.om("config", "init", "--provider", "echo")
            if init.step.exit_code != 0:
                return self._fail([init], f"config init exited {init.step.exit_code}", self.expected(args), h, t0)
            if b == "credentials_excluded":
                r1 = self._import(h, "canary.yaml", nest("providers.openai.api_key", CANARY), force=False)
                r2, plain = self._export(h, "plain.yaml")
                if plain is None:  # a failed default export must never read as "the canary was excluded"
                    return self._export_failed([r1, r2], "plain.yaml", args, h, t0)
                r3, full = self._export(h, "full.yaml", "--include-secrets")
                runs = [r1, r2, r3]
                if full is None:
                    return self._export_failed(runs, "full.yaml", args, h, t0)
                in_plain = CANARY in json.dumps(plain)
                in_full = CANARY in json.dumps(full)
                if not in_full:
                    return self._obs(
                        runs,
                        None,
                        "excluded",
                        h,
                        t0,
                        decline="no_checker",
                        decline_text="the canary key was not stored, so exclusion cannot be observed",
                    )
                return self._obs(runs, "included" if in_plain else "excluded", "excluded", h, t0)

            seed_runs: list[Run] = []
            if b in ("merge_preserves_unrelated", "force_replaces"):
                # positive control: customise one UNRELATED key first, so "preserved" and "replaced" are told apart by a
                # value a merge must keep and a replace may drop (a fresh config alone has nothing to lose)
                r0, base = self._export(h, "base.yaml")
                if base is None:
                    return self._export_failed([init, r0], "base.yaml", args, h, t0)
                seed = mutate(flatten(base).get(SEED_KEY))
                rs = self._import(h, "seed.yaml", nest(SEED_KEY, seed), force=False) if seed is not None else None
                seed_runs = [r0] + ([rs] if rs else [])
            r1, before = self._export(h, "before.yaml")
            if before is None:
                return self._export_failed([init, *seed_runs, r1], "before.yaml", args, h, t0)
            flat_before = flatten(before)
            if seed_runs and (len(seed_runs) < 2 or flat_before.get(SEED_KEY) != seed):
                return self._obs(
                    [init, *seed_runs, r1],
                    None,
                    self.expected(args),
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"the control key {SEED_KEY} could not be customised, so merge and replace look alike",
                )
            if b in ("merge_preserves_unrelated", "force_replaces"):
                key, val = PROBE_KEY, mutate(flat_before.get(PROBE_KEY, 6))
            else:
                key = b.split(":", 1)[1]
                if args.value is not None:
                    try:
                        val = json.loads(args.value)
                    except ValueError:
                        val = None
                    if not _bool_int_leaves(val):
                        return self._obs(
                            [init, r1],
                            None,
                            "survives",
                            h,
                            t0,
                            decline="no_checker",
                            decline_text="probe values must be booleans or integers (JSON)",
                        )
                else:
                    val = mutate(flat_before.get(key))
                    if val is None:
                        return self._obs(
                            [init, r1],
                            None,
                            "survives",
                            h,
                            t0,
                            decline="no_checker",
                            decline_text=f"no probe value for '{key}' (absent from the export)",
                        )
            if val is None:  # a string/enum probe key: never imported as null
                return self._obs(
                    [init, *seed_runs, r1],
                    None,
                    self.expected(args),
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"no integer or boolean probe value for '{key}'",
                )
            partial = nest(key, val)
            r2 = self._import(h, "partial.yaml", partial, force=(b == "force_replaces"))
            r3, after = self._export(h, "after.yaml")
            runs = [*seed_runs, r1, r2, r3]
            if r2.step.exit_code != 0:
                return self._fail(runs, f"config import exited {r2.step.exit_code}", self.expected(args), h, t0)
            if after is None:  # read as {} it would show every key "changed": a false mismatch, then a false INVALID
                return self._export_failed(runs, "after.yaml", args, h, t0)
            flat_after = flatten(after)
            touched = set(flatten(partial))
            changed = sorted(
                k
                for k in set(flat_before) | set(flat_after)
                if k not in touched
                and not any(k.startswith(t + ".") for t in touched)
                and _clean(flat_before.get(k), h) != _clean(flat_after.get(k), h)
            )
            if b == "merge_preserves_unrelated":
                observed = (
                    "preserved" if not changed else f"changed {len(changed)} unrelated keys: {', '.join(changed[:5])}"
                )
            elif b == "force_replaces":
                observed = "replaced" if changed else "merged (no unrelated key changed)"
            else:
                got = {k: v for k, v in flat_after.items() if k in touched}
                if got != flatten(partial):
                    return self._obs(
                        runs,
                        None,
                        "survives",
                        h,
                        t0,
                        decline="no_checker",
                        decline_text=f"probe value not kept ({json.dumps(got)[:150]}); it may be validated away",
                    )
                observed = "survives"
            return self._obs(runs, observed, self.expected(args), h, t0)


def _clean(v: object, h: HomeRoot) -> object:
    return v.replace(str(h.dir), "$TMP").replace(str(Path(h.dir).resolve()), "$TMP") if isinstance(v, str) else v
