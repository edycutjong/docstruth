"""cli_accepts(command, flag?): `<command> --help` exits 0 and, when a flag is given, the flag appears as an exact option
token on a usage or option line of the help (not a prose match). `command` is an `openminion ...` subcommand path or a
console script the installed openminion distribution declares (e.g. `sessctl`), run in the no-extras sandbox venv.

A non-zero exit (e.g. `ModuleNotFoundError: No module named 'web3'` on a base install) is a SURFACE erratum: the CLI the
doc names cannot start; it is not a wrong value. An import error counts only when the missing module is a distribution the
installed openminion declares ONLY under an extra (read from its Requires-Dist metadata in the sandbox, e.g. `web3` under
`blockchain`): the doc names a CLI that needs an extra it does not mention. A missing base dependency, or a module no
extra declares, is the environment or the packaging speaking: NOT_RUN, never INVALID.
"""

from __future__ import annotations

import re
import shlex
import time

from pydantic import field_validator

from ..sandbox import Sandbox, dist_key
from ..schema import Observation
from .base import Checker, StrictArgs, grounded

_OPT_LINE = re.compile(r"^\s*(usage:|-)", re.I)
_MODNOTFOUND = re.compile(r"ModuleNotFoundError: No module named '([\w.]+)'")
# the only non-zero `--help` exits that say something about the documented surface: the CLI rejected a word of the
# command under test (Click/Typer/argparse usage error naming it) or raised an import error. Anything else (a
# credential, a socket, a lock, a permission) is the environment speaking: NOT_RUN, never INVALID.
# a usage error counts only when it NAMES a word of the command under test ('invalid choice: 'init'')
_USAGE = re.compile(r"(?:invalid choice|no such command|unrecognized arguments)[:\s]+['\"‘“]?([\w.-]+)", re.I)
_IMPORT = re.compile(r"^(?:ModuleNotFoundError|ImportError): ", re.M)  # the raised exception line, not a logged word
# import name -> distribution for the extra-only distributions of openminion 0.1.24 whose names differ (read from their
# wheels); every other extra-only distribution imports under its own normalized name
_MODULE_DIST = {
    "acp": "agent_client_protocol",
    "winrm": "pywinrm",
    "unicode_animations": "unicode_animatio",
    "opentelemetry": "opentelemetry_api",
}


class Args(StrictArgs):
    command: str = grounded("'openminion <sub> ...' or a companion console script; its words must be in the sentence")
    flag: str | None = grounded("the option token, e.g. --html-out", default=None, pattern=r"^--?[\w][\w-]*$")

    @field_validator("command")
    @classmethod
    def _cmd(cls, v: str) -> str:
        parts = shlex.split(v)
        if not parts or not re.fullmatch(r"[\w][\w.-]*", parts[0]) or any(p.startswith("-") for p in parts[1:]):
            raise ValueError("command must be a program name plus subcommand words (no options)")
        return " ".join(parts)


_BOX = " \t│┃║|╭╮╰╯─━"  # Rich/Typer help draws options inside a box: '│ --home-root  PATH ... │'


def option_lines(help_text: str) -> list[str]:
    return [ln.strip(_BOX) for ln in help_text.splitlines() if _OPT_LINE.match(ln.lstrip(_BOX))]


def option_present(help_text: str, flag: str) -> bool:
    """The flag is declared: on a usage line, or in the option column of an option line (before the 2+ space gap that
    starts its description), so '--x  Overrides --force' does not declare --force."""
    tok = re.compile(rf"(?<![\w-]){re.escape(flag)}(?![\w-])")
    declared = [ln if ln.lower().startswith("usage:") else re.split(r"\s{2,}", ln.strip(), maxsplit=1)[0]
                for ln in option_lines(help_text)]  # fmt: skip
    return any(tok.search(d) for d in declared)


class CliAccepts(Checker):
    name = "cli_accepts"
    kind = "cli_flag"
    observes = "`<command> --help` exit code and its usage/option lines, in the no-extras sandbox venv"
    Args = Args
    errata_kind = "surface"

    def expected(self, args: Args) -> str:
        return "exit 0, flag present" if args.flag else "exit 0"

    @staticmethod
    def ground(args: Args, quote: str) -> list[tuple[str, str]]:
        # every command word must be in the sentence ('openminion' may be left out), so a model cannot test a command the
        # sentence never named; the flag too when given
        words = args.command.split()
        phrase = " ".join(words[1:] if words[0] == "openminion" and len(words) > 1 else words)
        return [("command", phrase)] + ([("flag", args.flag)] if args.flag else [])

    def matches(self, observed: str | None, expected: str) -> bool:
        return observed == expected

    def observe(self, sb: Sandbox, args: Args) -> Observation:
        t0 = time.monotonic()
        prog, *sub = args.command.split()
        with sb.home() as h:
            if prog == "openminion":
                r = h.om(*sub, "--help")
            elif sb.has_script(prog) and prog in sb.console_scripts():
                r = h.script(prog, *sub, "--help")
            else:
                return self._obs(
                    [],
                    None,
                    self.expected(args),
                    h,
                    t0,
                    decline="no_checker",
                    decline_text=f"'{prog}' is not a console script of the installed openminion",
                )
            if r.step.exit_code != 0:
                text = r.stderr + r.stdout
                named = [m.group(1).lower() for m in _USAGE.finditer(text)]
                usage = r.step.exit_code == 2 and any(w in args.command.lower().split() for w in named)
                if not (_IMPORT.search(text) or usage):
                    why = f"--help exited {r.step.exit_code} with neither a usage error nor an import error"
                    return self._fail([r], why, self.expected(args), h, t0)
                m = _MODNOTFOUND.search(text)
                if not usage:  # an import error: an erratum only for a module openminion declares under an extra only
                    mod = m.group(1).split(".")[0] if m else ""
                    extras = sb.extra_only().get(_MODULE_DIST.get(dist_key(mod), dist_key(mod))) if mod else None
                    if not extras:
                        why = (
                            f"--help raised an import error for {mod or 'an unnamed module'!r}, which openminion does not "
                            "declare under an extra only: an environment or packaging problem, not the documented surface"
                        )
                        return self._fail([r], why, self.expected(args), h, t0)
                tail = f": ModuleNotFoundError: No module named '{m.group(1)}'" if m else ""
                return self._obs([r], f"exit {r.step.exit_code}{tail}", self.expected(args), h, t0)
            if args.flag:
                if not option_lines(r.stdout):
                    return self._obs(
                        [r],
                        None,
                        self.expected(args),
                        h,
                        t0,
                        decline="no_checker",
                        decline_text="the --help output has no usage or option line this checker can read",
                    )
                present = option_present(r.stdout, args.flag)
                return self._obs(
                    [r], "exit 0, flag present" if present else "exit 0, flag absent", self.expected(args), h, t0
                )
            return self._obs([r], "exit 0", self.expected(args), h, t0)
