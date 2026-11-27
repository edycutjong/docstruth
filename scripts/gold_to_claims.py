"""Convert the gold labels into checker claims for the model-free path (`docstruth run --claims`, proposer=file).

The gold files carry a sentence, a checker family and an expected verdict, but no checker arguments. This script adds
the arguments from the explicit table below (one row per label that an implemented checker can decide) and takes the
line from the relocation file, so the claims sit at the pinned tag. Labels without a row become unmapped claims
(checker null) with the gold reason. The gold verdicts are not read here and never change.

    python scripts/gold_to_claims.py            # writes evidence/gold/claims-file-v0.1.24.jsonl
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG = "v0.1.24"

# label id -> (checker, args). Only rows an implemented checker (docstruth/checkers) can decide.
ARGS: dict[str, tuple[str, dict[str, str]]] = {
    "g01": ("config_default", {"key": "runtime.tool_selection.max_tools_per_turn", "expected": "6"}),
    "g02": ("config_default", {"key": "runtime.tool_selection.tool_prompt_token_budget", "expected": "600"}),
    "g03": ("config_default", {"key": "security.tool_policy.max_calls_per_run", "expected": "160"}),
    "g04": ("config_default", {"key": "runtime.session_context_token_budget", "expected": "0"}),
    "g06": ("config_default", {"key": "runtime.tool_schema_shortlisting_enabled", "expected": "unset"}),
    "g13": ("config_default", {"key": "action_policy.default_action", "expected": "require_confirm"}),
    "g15": ("cli_accepts", {"command": "openminion config init", "flag": "--provider"}),
    "g18": ("provider_field", {"provider_id": "minimax", "field": "credential_env", "expected": "MINIMAX_API_KEY"}),
    "g19": ("provider_field", {"provider_id": "openai", "field": "credential_env", "expected": "OPENAI_API_KEY"}),
    "g24": ("provider_field", {"provider_id": "ollama", "field": "requires_credential", "expected": "false"}),
    "g25": ("cli_accepts", {"command": "openminion config export", "flag": "--out"}),
    "g26": ("roundtrip", {"behaviour": "force_replaces"}),
    "g27": ("roundtrip", {"behaviour": "credentials_excluded"}),
    "g28": ("roundtrip", {"behaviour": "credentials_excluded"}),
    "g33": ("cli_accepts", {"command": "openminion setup", "flag": "--model"}),
    "g44": ("cli_accepts", {"command": "sessctl"}),
    "g45": ("cli_accepts", {"command": "telemetryctl"}),
    "g51": ("cli_accepts", {"command": "openminion graph view", "flag": "--html-out"}),
    "t4-03": ("roundtrip", {"behaviour": "key_survives:brain.auto_fact_extraction", "value": '{"enabled": false}'}),
}

# Labels whose gold checker family IS implemented but whose sentence needs a behaviour the MVP checkers do not observe
# (a file mode, a resolved path, a readiness value, a rejected legacy command, a source-only constant). They are NOT
# converted: feeding them as unmapped claims would count them as "refused for cause" (K) when the gap is ours.
NOT_CONVERTED = {
    "g11": "path of agents.json under --home-root (needs a path-observing checker)",
    "g12": "config path resolution in cwd (needs a path-observing checker)",
    "g16": "status readiness output value overall=demo (needs a readiness checker)",
    "g17": "structure of a fresh agents.json (needs a structure checker)",
    "g20": "file modes 0700/0600 after setup (needs a file-mode checker)",
    "g22": "cortensor-portal timeout 480 s is in source only, not in the catalog JSON",
    "g23": "legacy setup id resolution (needs a setup-run checker)",
    "g34": "setup pattern for several providers (needs a setup-run checker)",
    "g35": "no remote request by default (needs a network-observing checker)",
    "g40": "retired commands are rejected (needs an expected-failure checker)",
}

KIND = {
    "config_default": "default_value",
    "provider_field": "provider_fact",
    "roundtrip": "roundtrip_behaviour",
    "cli_accepts": "cli_flag",
}


def labels() -> list[dict]:
    reloc = json.loads((ROOT / f"evidence/gold/claims-{TAG}.json").read_text())["claims"]
    out = [{**c, "line": c["line_at_tag"]} for c in reloc]
    for line in (ROOT / f"evidence/gold/labels-{TAG}.jsonl").read_text().splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def convert(lab: dict) -> dict:
    row = ARGS.get(lab["id"])
    claim = {"doc": "docs/" + lab["doc"].split("docs/")[-1], "line": lab["line"], "quote": lab["quote"]}
    if row:
        claim.update(kind=KIND[row[0]], checker=row[0], args=row[1], unmappable_reason=None)
    else:
        reason = lab.get("reason") if lab.get("reason") in ("guidance_or_opinion", "roadmap") else "no_checker"
        claim.update(kind="other", checker=None, args={}, unmappable_reason=reason)
    return {"claim_id": lab["id"], "claim": claim}


def main() -> int:
    labs = labels()
    rows = [convert(lab) for lab in labs if lab["id"] not in NOT_CONVERTED]
    skipped = ROOT / f"evidence/gold/claims-file-{TAG}.not-converted.json"
    skipped.write_text(json.dumps(NOT_CONVERTED, indent=1, sort_keys=True) + "\n")
    path = ROOT / f"evidence/gold/claims-file-{TAG}.jsonl"
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    mapped = sum(r["claim"]["checker"] is not None for r in rows)
    print(
        f"{path.relative_to(ROOT)}: {len(rows)} claims, {mapped} with a checker, {len(rows) - mapped} unmapped; "
        f"{len(NOT_CONVERTED)} labels not converted (listed in {skipped.name})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
