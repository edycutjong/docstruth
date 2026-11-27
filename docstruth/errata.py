"""Errata for every INVALID, in one of two kinds.

- value: a documented value or behaviour the release contradicts -> for/read line + issue draft + alignment row. (The
  one-line doc patch generator and `patch-check` are built only once a value INVALID exists; until then patch_path is
  None and patch_check is "n/a".)
- surface: a CLI that cannot start, a missing extra -> issue draft + alignment row + a code-fix draft offering both fixes
  for the maintainers to choose at acknowledgement.
Drafts are written under <out>/upstream/; a human files them.
"""

from __future__ import annotations

import re
from pathlib import Path

from .checkers import REGISTRY
from .schema import Errata, Verdict

EXTRA_FOR_MODULE = {"web3": "blockchain"}  # module -> openminion extra that provides it (pyproject optional deps)


def _slug(v: Verdict) -> str:
    base = v.claim.args.get("command") or v.claim.args.get("key") or v.claim.args.get("provider_id") or v.claim.checker
    return re.sub(r"[^a-z0-9]+", "-", f"{base}".lower()).strip("-")[:40] or "claim"


def build(v: Verdict, n: int, out: Path, version: str, docs_ref: str) -> Errata:
    checker = REGISTRY[v.claim.checker]  # type: ignore[index]
    o = v.observations[0]
    crash = re.search(r"No module named '([\w.]+)'", o.observed or "")
    kind = checker.errata_kind if crash else "value"  # surface only when the crash names a missing module
    if checker.name == "cli_accepts":  # a --help that fails is a surface erratum; only a missing flag is a value
        kind = "value" if o.observed == "exit 0, flag absent" else "surface"
    slug = f"{n:02d}-{_slug(v)}"
    issues = out / "upstream" / "issues"
    issues.mkdir(parents=True, exist_ok=True)
    where = f"{v.claim.doc}:{v.claim.line} at {docs_ref}"
    script = "\n".join(" ".join(s.command) for s in o.steps)
    actual = "\n".join(f"$ {' '.join(s.command)}  # exit {s.exit_code}\n{s.stdout_excerpt}" for s in o.steps)
    exp_note = (
        f"the doc names this command at `{where}`; the check is that `--help` exits 0"
        if v.claim.checker == "cli_accepts"
        else f"per `{where}`"
    )
    stamp = "proposer=file · claims-file" if v.proposer == "file" else None
    cell = v.claim.quote.strip()[:120].replace("|", "\\|")  # a table-row quote must not break the alignment table
    row = f"| {cell} | {o.observed} (openminion {version}) | {where} | INVALID ({kind}) |"
    issue = issues / f"{slug}.md"
    issue.write_text(
        f"# Docs vs release: {v.claim.quote.strip()[:80]}\n\n"
        f"Drafted by docstruth; a human reviews and files it. {('Stamp: ' + stamp) if stamp else ''}\n\n"
        f"**Affected version + environment:** openminion {version} (PyPI, base install, no extras), docs at {docs_ref}.\n\n"
        f"**Reproduction steps:**\n```sh\n{script}\n```\n\n"
        f"**Expected** ({exp_note}): {o.expected}\n\n**Actual:** {o.observed}\n\n"
        f"**Impact:** the doc sentence does not hold on the shipped release; readers following it hit the actual "
        f"behaviour above.\n\n**Logs (secrets removed):**\n```\n{actual}\n```\n\n"
        f"Claim alignment:\n\n| Public claim | Current shipped surface | Proof location | Status |\n|---|---|---|---|\n{row}\n"
    )
    code_fix = None
    for_read = None
    if kind == "surface":
        m = re.search(r"No module named '([\w.]+)'", o.observed or "")
        mod = m.group(1) if m else None
        extra = EXTRA_FOR_MODULE.get(mod or "", "<extra>")
    if kind == "surface" and m:  # a code-fix draft only when the crash names the missing module
        fixes = out / "upstream" / "fixes"
        fixes.mkdir(parents=True, exist_ok=True)
        code_fix = str((fixes / f"{slug}.md").relative_to(out))
        (fixes / f"{slug}.md").write_text(
            f"# Code-fix draft for {slug} (two options; the maintainers choose at acknowledgement)\n\n"
            f"1. Lazy import: move `import {mod}` into the code path that needs it and raise a clear error there, e.g. "
            f"`RuntimeError(\"this command needs: pip install 'openminion[{extra}]'\")`, so `--help` starts on a base install.\n"
            f"2. Docs: name the extra next to the command in `{v.claim.doc}`, e.g. "
            f"\"requires `pip install 'openminion[{extra}]'`\".\n"
        )
    elif kind == "value":  # never a doc patch that says 'read exit 2'
        for_read = f"for “{v.claim.quote.strip()[:120]}” read “{o.observed}” (openminion {version})"
    return Errata(
        kind=kind,
        issue_md_path=str(issue.relative_to(out)),
        alignment_row=row,
        for_read=for_read,
        patch_path=None,
        patch_check="n/a",
        code_fix_path=code_fix,
        stamp=stamp,
    )
