"""Plant known falsehoods in a throwaway copy of two OpenMinion docs, to prove the checkers can see them (tests only).

    python scripts/make_tripwire.py OUT_DIR [--checkout ~/.cache/docstruth/openminion] [--tag v0.1.24]

Writes OUT_DIR/repo (a tiny git repo whose tag `<tag>` holds docs/turn-budgets.md and docs/getting-started.md with fixed value
mutations), OUT_DIR/claims.jsonl (the committed AI-assisted-labelled claims, rewritten to match the mutated sentences, plus untouched
controls) and OUT_DIR/expected.json (claim id -> expected verdict). Deterministic and seedless. It is ground truth for the test
suite (tests/test_tripwire.py); it is not a demo and never appears in the video.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLD_CLAIMS = ROOT / "evidence" / "gold" / "claims-file-v0.1.24.jsonl"
CACHE = Path.home() / ".cache" / "docstruth"

# (claim id, text in the doc to replace, replacement): the sentence and the claim are both rewritten.
MUTATIONS = [
    ("g01", "`6`", "`8`"),  # a default changed: runtime.tool_selection.max_tools_per_turn
    ("g02", "`600`", "`700`"),  # a default changed: runtime.tool_selection.tool_prompt_token_budget
    ("g19", "OPENAI_API_KEY", "OPENAI_APIKEY"),  # an env var renamed: the openai credential_env
]
CONTROLS = ["g03", "g04", "g26"]  # untouched, checkable: must still come out VALID


def _git(repo: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check).stdout


def build(out: Path, checkout: Path = CACHE / "openminion", tag: str = "v0.1.24") -> dict[str, str]:
    gold = {}
    for line in GOLD_CLAIMS.read_text().splitlines():
        if line.strip():
            d = json.loads(line)
            gold[d["claim_id"]] = d
    wanted = {m[0] for m in MUTATIONS} | set(CONTROLS)
    docs: dict[str, list[str]] = {}
    for cid in wanted:
        doc = gold[cid]["claim"]["doc"]
        if doc not in docs:
            text = _git(checkout, "show", f"{tag}:{doc}")
            docs[doc] = text.splitlines()
    claims, expected = [], {}
    for cid, old, new in MUTATIONS:
        c = json.loads(json.dumps(gold[cid]))
        cl = c["claim"]
        lines = docs[cl["doc"]]
        done = False
        for i in range(cl["line"] - 1, min(cl["line"] + 5, len(lines))):
            if old in lines[i]:
                lines[i] = lines[i].replace(old, new, 1)
                done = True
                break
        if not done:
            raise SystemExit(f"tripwire: {cid}: {old!r} not found near {cl['doc']}:{cl['line']} at {tag}")
        cl["quote"] = cl["quote"].replace(old, new, 1)
        for k, v in cl["args"].items():
            if isinstance(v, str) and v == old.strip("`"):
                cl["args"][k] = new.strip("`")
        c["claim_id"] = f"tw-{cid}"
        claims.append(c)
        expected[c["claim_id"]] = "INVALID"
    for cid in CONTROLS:
        c = json.loads(json.dumps(gold[cid]))
        c["claim_id"] = f"tw-{cid}"
        claims.append(c)
        expected[c["claim_id"]] = "VALID"
    repo = out / "repo"
    (repo / "docs").mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for doc, lines in docs.items():
        (repo / doc).write_text("\n".join(lines) + "\n")
    _git(repo, "add", "-A")
    _git(
        repo,
        "-c",
        "user.name=tripwire",
        "-c",
        "user.email=tripwire@example.invalid",
        "commit",
        "-q",
        "-m",
        "tripwire fixture",
        "--allow-empty",
    )
    _git(repo, "tag", "-f", tag)
    (out / "claims.jsonl").write_text("\n".join(json.dumps(c, sort_keys=True) for c in claims) + "\n")
    (out / "expected.json").write_text(json.dumps(expected, indent=1, sort_keys=True) + "\n")
    return expected


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--checkout", default=str(CACHE / "openminion"))
    ap.add_argument("--tag", default="v0.1.24")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    exp = build(out, Path(a.checkout), a.tag)
    print(
        f"tripwire: {sum(v == 'INVALID' for v in exp.values())} planted, {sum(v == 'VALID' for v in exp.values())} controls -> {out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
