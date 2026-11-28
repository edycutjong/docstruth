"""Semantic-versioning helper for .github/workflows/release.yml (stdlib only; needs git).

    python scripts/release.py plan  --sha SHA [--github-output FILE]
    python scripts/release.py apply --version vX.Y.Z --since TAG --sha SHA --notes-file FILE

plan   Decides the next version from the conventional-commit subjects since the last v* tag and prints it.
       Writes skip=true|false, next=vX.Y.Z and last=TAG to --github-output when given.
apply  Writes the release notes for the commits since TAG to --notes-file, bumps `version` in pyproject.toml,
       `__version__` in docstruth/__init__.py and docstruth's own entry in uv.lock, and prepends the section to
       CHANGELOG.md under "Unreleased". It commits nothing: the workflow commits, tags and pushes.

Bump rules (they match CONTRIBUTING.md):
    feat!: / type(scope)!: / a BREAKING CHANGE: footer -> major      feat: -> minor      fix: perf: -> patch
    docs: chore: test: refactor: style: ci: and anything that is not a conventional commit -> no release
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/edycutjong/docstruth"
HEADING = {
    "feat": "Features",
    "fix": "Bug fixes",
    "perf": "Performance",
    "refactor": "Refactoring",
    "docs": "Documentation",
    "test": "Tests",
    "ci": "CI",
    "build": "Build",
    "style": "Style",
    "chore": "Chores",
}
SUBJECT = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]*)\))?(?P<bang>!)?: (?P<text>\S.*)$")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE:", re.M)
SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def last_tag(sha: str) -> str:
    try:
        return git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", sha).strip()
    except subprocess.CalledProcessError:
        return ""


def commits(since: str, sha: str) -> list[tuple[str, str]]:
    """(subject, body) of every non-merge commit in since..sha, oldest first, release commits left out."""
    out = git("log", "--reverse", "--no-merges", "--format=%s%x1f%b%x1e", f"{since}..{sha}")
    rows = []
    for rec in out.split("\x1e"):
        subject, _, body = rec.strip("\n").partition("\x1f")
        if subject and not subject.startswith("chore(release):"):
            rows.append((subject.strip(), body))
    return rows


def bump_for(rows: list[tuple[str, str]]) -> str:
    bump = "none"
    for subject, body in rows:
        m = SUBJECT.match(subject)
        if not m:
            continue
        if m["bang"] or BREAKING_FOOTER.search(body):
            return "major"
        if m["type"] == "feat":
            bump = "minor"
        elif m["type"] in ("fix", "perf") and bump == "none":
            bump = "patch"
    return bump


def bumped(last: str, bump: str) -> str:
    ma, mi, pa = (int(x) for x in SEMVER.match(last).groups())  # type: ignore[union-attr]
    if bump == "major":
        return f"v{ma + 1}.0.0"
    if bump == "minor":
        return f"v{ma}.{mi + 1}.0"
    return f"v{ma}.{mi}.{pa + 1}"


def pyproject_version() -> str:
    import tomllib

    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def notes(rows: list[tuple[str, str]]) -> str:
    groups: dict[str, list[str]] = {}
    for subject, body in rows:
        m = SUBJECT.match(subject)
        if not m:
            groups.setdefault("Other changes", []).append(subject)
            continue
        text = m["text"][0].upper() + m["text"][1:] if m["text"][0].islower() else m["text"]
        scope = f"**{m['scope']}:** " if m["scope"] else ""
        mark = "**BREAKING** " if m["bang"] or BREAKING_FOOTER.search(body) else ""
        groups.setdefault(HEADING.get(m["type"], "Other changes"), []).append(f"{mark}{scope}{text}")
    order = [*HEADING.values(), "Other changes"]
    parts = []
    for name in order:
        if name in groups:
            parts.append(f"### {name}\n\n" + "\n".join(f"- {t}" for t in reversed(groups[name])))
    return "\n\n".join(parts) + "\n"


def sub_once(path: Path, pattern: str, repl: str, flags: int = 0) -> None:
    text = path.read_text()
    new, n = re.subn(pattern, repl, text, count=1, flags=flags)
    if n != 1:
        sys.exit(f"release.py: no match for {pattern!r} in {path.name}")
    path.write_text(new)


def set_version(ver: str) -> None:
    sub_once(ROOT / "pyproject.toml", r'(?m)^(version = )"[^"]+"', rf'\1"{ver}"')
    init = ROOT / "docstruth" / "__init__.py"
    if "__version__" in init.read_text():
        sub_once(init, r'(?m)^(__version__ = )"[^"]+"', rf'\1"{ver}"')
    lock = ROOT / "uv.lock"
    if lock.exists():  # docstruth's own editable entry; keeps `uv sync --locked` green
        sub_once(lock, r'(?m)(^name = "docstruth"\nversion = )"[^"]+"', rf'\1"{ver}"')


def update_changelog(tag: str, last: str, body: str, date: str) -> None:
    path = ROOT / "CHANGELOG.md"
    text = path.read_text()
    ver = tag[1:]
    if f"## [{ver}]" in text:
        sys.exit(f"release.py: CHANGELOG.md already has {ver}")
    section = f"## [{ver}] - {date}\n\n{body}"
    marker = re.search(r"(?m)^## \[Unreleased\]\n+", text)
    if not marker:
        sys.exit("release.py: CHANGELOG.md has no '## [Unreleased]' heading")
    text = text[: marker.end()] + section + "\n" + text[marker.end() :]
    text = re.sub(r"(?m)^\[Unreleased\]: .*$", f"[Unreleased]: {REPO}/compare/{tag}...HEAD", text)
    link = f"[{ver}]: {REPO}/compare/{last}...{tag}"
    first = re.search(r"(?m)^\[\d+\.\d+\.\d+\]: ", text)
    text = (
        text[: first.start()] + link + "\n" + text[first.start() :] if first else text.rstrip("\n") + "\n" + link + "\n"
    )
    path.write_text(text)


def cmd_plan(a: argparse.Namespace) -> None:
    last = last_tag(a.sha)
    out = {"skip": "true", "next": "", "last": last}
    if not last:
        out |= {"skip": "false", "next": f"v{pyproject_version()}"}
        print(f"No release tag yet: first release is pyproject.toml's version {out['next']}.")
    elif not (rows := commits(last, a.sha)):
        print(f"{a.sha[:7]} is already released as {last} (only release commits since).")
    elif (bump := bump_for(rows)) == "none":
        print(
            f"No releasable commits since {last} ({len(rows)} docs/chore/test/ci/refactor/style or non-conventional)."
        )
    else:
        out |= {"skip": "false", "next": bumped(last, bump)}
        print(f"Bump: {bump}  {last} -> {out['next']}")
    if a.github_output:
        with open(a.github_output, "a") as fh:
            fh.write("".join(f"{k}={v}\n" for k, v in out.items()))


def cmd_apply(a: argparse.Namespace) -> None:
    rows = commits(a.since, a.sha)
    body = notes(rows)
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    Path(a.notes_file).write_text(body)
    set_version(a.version[1:])
    update_changelog(a.version, a.since, body, date)
    print(f"Prepared {a.version}: {len(rows)} commits, version files and CHANGELOG.md updated.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--sha", required=True)
    pl.add_argument("--github-output")
    pl.set_defaults(fn=cmd_plan)
    ap = sub.add_parser("apply")
    ap.add_argument("--version", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--notes-file", required=True)
    ap.set_defaults(fn=cmd_apply)
    a = p.parse_args()
    if a.cmd == "apply" and not SEMVER.match(a.version):
        sys.exit(f"release.py: bad version {a.version!r}")
    a.fn(a)


if __name__ == "__main__":
    main()
