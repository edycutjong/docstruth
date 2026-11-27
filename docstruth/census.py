"""Companion-CLI census: every console script of the installed openminion that the docs name, started with `--help` in
the no-extras sandbox. Deterministic, no model; sits outside the claim and INVALID counts.
"""

from __future__ import annotations

import re

from .sandbox import Sandbox
from .schema import CensusRow


def named_scripts(docs: dict[str, list[str]], scripts: list[str]) -> dict[str, str]:
    """script -> first 'doc:line' that names it as a whole word (docs scanned in the given order)."""
    found: dict[str, str] = {}
    pats = {s: re.compile(rf"(?<![\w./-]){re.escape(s)}(?![\w-])") for s in scripts if s != "openminion"}
    for doc, lines in docs.items():
        for n, line in enumerate(lines, 1):
            for s, rx in pats.items():
                if s not in found and rx.search(line):
                    found[s] = f"{doc}:{n}"
    return found


def run(sb: Sandbox, docs: dict[str, list[str]]) -> list[CensusRow]:
    rows = []
    for script, where in sorted(named_scripts(docs, sb.console_scripts()).items()):
        with sb.home() as h:
            r = h.script(script, "--help")
        err = r.stderr if r.step.exit_code else ""
        rows.append(
            CensusRow(
                script=script,
                named_at=where,
                command=[script, "--help"],
                exit_code=r.step.exit_code,
                stderr_excerpt=(err.strip().splitlines() or [""])[-1][:2048],
                verdict="timeout" if r.timed_out else ("starts" if r.step.exit_code == 0 else "fails"),
            )
        )
    return rows
