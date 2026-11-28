"""config_default(key, expected): the value of a dotted key in `config show` (JSON) right after
`config init --provider echo` in a fresh home. A sentence about a runtime/brain default the config file does not carry is
NOT observed here: a key missing from `config show` declines (UNCHECKABLE · no_checker), it never becomes INVALID.
"""

from __future__ import annotations

import json
import time

from ..sandbox import Sandbox
from ..schema import Observation
from .base import Checker, StrictArgs, grounded, incomparable, norm_scalar

_MISSING = object()


class Args(StrictArgs):
    key: str = grounded("dotted config key; its last component must be in the sentence", pattern=r"^[\w.<>-]+$")
    expected: str = grounded("the documented default, or 'unset'")


def leaf_paths(cfg: object, prefix: str = "") -> list[str]:
    """Every dotted path to a scalar or list in the config, e.g. runtime.tool_selection.max_tools_per_turn."""
    if not isinstance(cfg, dict):
        return [prefix] if prefix else []
    out: list[str] = []
    for k, v in cfg.items():
        out += leaf_paths(v, f"{prefix}.{k}" if prefix else str(k))
    return out


def lookup(cfg: object, dotted: str) -> object:
    cur = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return _MISSING
        cur = cur[part]
    return cur


class ConfigDefault(Checker):
    name = "config_default"
    kind = "default_value"
    observes = "`openminion config show` (JSON) after `openminion config init --provider echo`, fresh home"
    Args = Args

    def expected(self, args: Args) -> str:
        return args.expected

    @staticmethod
    def ground(args: Args, quote: str) -> list[tuple[str, str]]:
        # the full dotted key in the sentence, or a compound leaf (max_tools_per_turn) that observe() checks is unique;
        # a bare generic leaf (port, host, mode, name) could be any key, so it is refused
        flat = quote.replace("`", "")
        leaf = args.key.split(".")[-1]
        if args.key in flat:
            key = args.key
        elif "_" in leaf:
            key = leaf
        else:
            key = f"<the full key {args.key}>"  # never in the quote -> refused
        return [("key", key), ("expected", args.expected)]

    def observe(self, sb: Sandbox, args: Args) -> Observation:
        t0 = time.monotonic()
        with sb.home() as h:
            r1 = h.om("config", "init", "--provider", "echo")
            r2 = h.om("config", "show")
            runs = [r1, r2]
            if r1.step.exit_code != 0 or r2.step.exit_code != 0:
                return self._fail(
                    runs, f"config init/show exited {r1.step.exit_code}/{r2.step.exit_code}", args.expected, h, t0
                )
            try:
                cfg = json.loads(r2.stdout)
            except ValueError:
                return self._fail(runs, "unparseable config show output", args.expected, h, t0)
            if args.key.startswith("agents."):
                return self._obs(
                    runs,
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text="agents.* values depend on the provider of this echo-provider init",
                )
            v = lookup(cfg, args.key)
            if v is _MISSING:
                return self._obs(
                    runs,
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"'{args.key}' is not a field of `config show` on this release",
                )
            if isinstance(v, (dict, list)):
                return self._obs(
                    runs,
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"'{args.key}' is a section, not a value",
                )
            leaf = args.key.split(".")[-1]
            same_leaf = [p for p in leaf_paths(cfg) if p.split(".")[-1] == leaf]
            if len(same_leaf) > 1:
                # the guard grounds only the last key component in the sentence; with several keys sharing it, the
                # parent path is the model's guess, and a wrong guess must never become INVALID
                return self._obs(
                    runs,
                    None,
                    args.expected,
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"'{leaf}' names {len(same_leaf)} config keys; the sentence cannot pick one",
                )
            observed = norm_scalar(v)
            why = None if self.matches(observed, args.expected) else incomparable(observed, args.expected)
            if why:  # '6 tools' or 'six' against 6: the proposal's spelling, never a reproduced mismatch
                return self._obs(runs, None, args.expected, h, t0, decline="no_checker", decline_text=why)
            return self._obs(runs, observed, args.expected, h, t0)
