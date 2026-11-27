"""Score a report against the gold labels.

- proposer=model verdicts only -> precision_gold (reported INVALIDs that match a gold INVALID ÷ reported INVALIDs; "n/a
  (0 reported)" when none), recall_gold (gold INVALIDs recovered, n of m), matched / missed / extra, 4x4 confusion matrix.
- proposer=file verdicts -> "harness regression: k of n verdicts reproduce the labels", n = labels whose gold checker is
  implemented; g36, g37 and the source_constant labels are listed outside the fraction.
Matching: same doc, |line Δ| <= 2 against the relocated line, token Jaccard of the quotes >= 0.6. Gold verdicts are read
as they are and never remapped.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from .checkers import REGISTRY
from .schema import Report

VERDICTS = ("VALID", "INVALID", "NOT_RUN", "UNCHECKABLE")
OUTSIDE = {"g36": "labelled cli_accepts; the MVP --help check cannot decide it", "g37": "no checker (read from source)"}


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_.<>-]+", s.lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def _flat(s: str) -> str:
    return " ".join(re.sub(r"[`*|]", " ", s or "").lower().split())


def contains(proposed: str, labelled: str) -> bool:
    lab = _flat(labelled)
    return bool(lab) and lab in _flat(proposed)


def load_gold(files: list[Path], relocation: Path | None) -> list[dict]:
    reloc = {}
    if relocation and relocation.exists():
        reloc = {c["id"]: c["line_at_tag"] for c in json.loads(relocation.read_text())["claims"]}
    gold = []
    for f in files:
        for line in f.read_text().splitlines():
            if line.strip():
                g = json.loads(line)
                g["doc"] = "docs/" + g["doc"].split("docs/")[-1]
                g["line_at_tag"] = reloc.get(g["id"], g["line"])
                gold.append(g)
    return gold


def match(claim, gold: list[dict]) -> dict | None:
    """Same doc, |line delta| <= 2, and token Jaccard >= 0.6, or (QA r2) the labelled quote verbatim inside the proposed
    one when both name the same checker. Ties go to the smaller line distance."""
    best, best_key = None, None
    for g in gold:
        d = abs(g["line_at_tag"] - claim.line)
        if g["doc"] != claim.doc or d > 2:
            continue
        j = jaccard(claim.quote, g["quote"])
        if j < 0.6 and claim.checker and claim.checker == g.get("checker") and contains(claim.quote, g["quote"]):
            j = 0.6  # e.g. a whole table row quoted around the labelled cell pair
        if j >= 0.6 and (best_key is None or (j, -d) > best_key):
            best, best_key = g, (j, -d)
    return best


def verdicts_digest(report: Report) -> str:
    """Identity of the judged verdicts, stored in score.json so a stale score is never attached to a re-run."""
    rows = [(v.claim.doc, v.claim.line, v.claim.quote, v.proposer, v.verdict, v.reason) for v in report.verdicts]
    return hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:16]


def score(report: Report, gold: list[dict], audit: list[dict] | None = None) -> dict:
    model = [v for v in report.verdicts if v.proposer == "model"]
    matched_ids: set[str] = set()
    recalled: set[str] = set()  # gold INVALIDs matched by a model verdict that is itself INVALID
    confusion = {g: dict.fromkeys(VERDICTS, 0) for g in VERDICTS}
    extra = 0
    reported_inv, true_inv = 0, 0
    for v in model:
        if v.reason == "ungrounded_proposal":
            continue  # the guard refused it, so it was never judged: no gold match, no matrix cell, not "extra" (QA r2)
        g = match(v.claim, gold)
        if v.verdict == "INVALID":
            reported_inv += 1
            true_inv += bool(g and g["expected"] == "INVALID")
        if g is None:
            extra += 1
            continue
        matched_ids.add(g["id"])
        if g["expected"] == "INVALID" and v.verdict == "INVALID":
            recalled.add(g["id"])
        confusion[g["expected"]][v.verdict] += 1
    gold_inv = [g for g in gold if g["expected"] == "INVALID"]
    confirmed = {a["claim_id"] for a in (audit or []) if a.get("audit") == "confirmed"}
    model_inv = [v for v in model if v.verdict == "INVALID"]
    out = {
        "verdicts_digest": verdicts_digest(report),
        "version": report.openminion_version,
        "mode": report.mode,
        "proposer_model": {
            "verdicts": len(model),
            "precision_gold": (
                round(true_inv / reported_inv, 3)
                if reported_inv
                else ("n/a (0 reported)" if model else "n/a (no model ran)")
            ),
            "recall_gold_n_of_m": (f"{len(recalled)} of {len(gold_inv)}" if model else "n/a (no model ran)"),
            "matched": len(matched_ids),
            "missed": len(gold) - len(matched_ids),
            "extra": extra,
            "confusion_gold_x_verdict": confusion,
            "precision_audit": (
                round(sum((v.claim_id or "") in confirmed for v in model_inv) / len(model_inv), 3)
                if model_inv
                else ("n/a (0 reported)" if model else "n/a (no model ran)")
            ),
        },
    }
    out["harness_regression"] = harness_regression(report, gold)
    return out


def harness_regression(report: Report, gold: list[dict]) -> dict:
    by_id = {v.claim_id: v for v in report.verdicts if v.proposer == "file" and v.claim_id}
    if not by_id:
        return {"k_of_n": "n/a (no proposer=file verdicts)"}
    inside, outside, rows = [], {}, []
    for g in gold:
        if g["id"] in OUTSIDE:
            outside[g["id"]] = OUTSIDE[g["id"]]
        elif g["checker"] == "source_constant":
            outside[g["id"]] = "source_constant (read from source)"
        elif g["checker"] in REGISTRY:
            inside.append(g)
    k = 0
    for g in inside:
        v = by_id.get(g["id"])
        ok = v is not None and v.verdict == g["expected"]
        k += ok
        rows.append(
            {
                "id": g["id"],
                "checker": g["checker"],
                "gold": g["expected"],
                "verdict": v.verdict if v else "absent",
                "reason": v.reason if v else "not converted to a claim (scripts/gold_to_claims.py NOT_CONVERTED)",
                "reproduces": ok,
            }
        )
    return {
        "k_of_n": f"{k} of {len(inside)}",
        "k": k,
        "n": len(inside),
        "n_definition": "labels whose gold checker is implemented, minus g36/g37 and source_constant labels",
        "outside": outside,
        "verdict_counts_all_file_claims": dict(Counter(v.verdict for v in by_id.values())),
        "rows": rows,
    }
