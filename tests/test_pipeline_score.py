"""End to end through the model-free path on real gold claims, and the scoring rules."""

import json
from pathlib import Path

import pytest
from conftest import offline_skip

from docstruth import pipeline
from docstruth.schema import Claim, Report, SandboxInfo, Verdict
from docstruth.score import harness_regression, load_gold, score

ROOT = Path(__file__).resolve().parent.parent
CLAIMS = ROOT / "evidence/gold/claims-file-v0.1.24.jsonl"
GOLD = [ROOT / "evidence/gold/labels.jsonl", ROOT / "evidence/gold/labels-v0.1.24.jsonl"]
RELOC = ROOT / "evidence/gold/claims-v0.1.24.json"


def _subset(tmp_path, ids):
    rows = [json.loads(x) for x in CLAIMS.read_text().splitlines() if x.strip()]
    f = tmp_path / "claims.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows if r["claim_id"] in ids))
    return f


@pytest.fixture(scope="module")
def checkout():
    from docstruth.sandbox import CACHE

    try:
        return pipeline.ensure_checkout(CACHE / "openminion", "v0.1.24")
    except Exception as e:  # pragma: no cover - offline
        offline_skip(f"no OpenMinion checkout: {e}")
        raise  # not reached: offline_skip always raises (skip or fail)


def test_run_claims_g01_g36_g37_g44(tmp_path, checkout, sb):
    rep, s = pipeline.run_claims(
        _subset(tmp_path, {"g01", "g36", "g37", "g44"}), checkout, out=tmp_path, with_census=False
    )
    by = {v.claim_id: v for v in rep.verdicts}
    assert by["g01"].verdict == "VALID"
    assert by["g44"].verdict == "INVALID" and by["g44"].proposer == "file"
    # g36 and g37 are gold INVALID but must not come out INVALID from the MVP checkers
    assert by["g36"].verdict != "INVALID" and by["g37"].verdict != "INVALID"
    e = by["g44"].errata
    assert e.kind == "surface" and e.stamp == "proposer=file · claims-file" and e.patch_check == "n/a"
    assert (tmp_path / e.issue_md_path).exists() and (tmp_path / e.code_fix_path).exists()
    assert s["mode"] == "proposer=file" and s["invalid_reported_model"] == 0 and s["invalid_reported_file"] == 1
    assert json.loads((tmp_path / "summary.json").read_text())["claims"] == 4
    Report.model_validate_json((tmp_path / "report.json").read_text())


def _fake_report(verdicts):
    return Report(
        docstruth_version="t",
        openminion_version="0.1.24",
        docs_repo="r",
        docs_ref="v0.1.24",
        docs_commit="c",
        mode="mixed",
        started_at="2026-11-27T00:00:00Z",
        sandbox=SandboxInfo(openminion_version="0.1.24", python="3.12", venv_path_hash="x"),
        verdicts=verdicts,
    )


def test_score_excludes_proposer_file():
    gold = load_gold(GOLD, RELOC)
    g44 = next(g for g in gold if g["id"] == "g44")
    c = Claim(
        doc=g44["doc"], line=g44["line_at_tag"], quote=g44["quote"], checker="cli_accepts", args={"command": "sessctl"}
    )
    file_v = Verdict(claim=c, proposer="file", claim_id="g44", verdict="INVALID", reason="mismatch_reproduced")
    res = score(_fake_report([file_v]), gold)
    assert res["proposer_model"]["verdicts"] == 0
    assert res["proposer_model"]["precision_gold"] == "n/a (no model ran)"
    model_v = file_v.model_copy(update={"proposer": "model", "claim_id": None})
    res = score(_fake_report([model_v]), gold)
    assert res["proposer_model"]["precision_gold"] == 1.0
    assert res["proposer_model"]["recall_gold_n_of_m"] == "1 of 3"


def test_harness_regression_lists_g36_g37_and_source_constants_outside():
    gold = load_gold(GOLD, RELOC)
    c = Claim(doc="docs/x.md", line=1, quote="q")
    hr = harness_regression(
        _fake_report([Verdict(claim=c, proposer="file", claim_id="g01", verdict="VALID", reason="match")]), gold
    )
    assert {"g36", "g37", "g05"} <= set(hr["outside"])
    assert all(r["id"] not in hr["outside"] for r in hr["rows"])


def test_recall_needs_the_matched_verdict_to_be_invalid():
    gold = load_gold(GOLD, RELOC)
    g44 = next(g for g in gold if g["id"] == "g44")
    c = Claim(
        doc=g44["doc"], line=g44["line_at_tag"], quote=g44["quote"], checker="cli_accepts", args={"command": "sessctl"}
    )
    v = Verdict(claim=c, proposer="model", verdict="VALID", reason="match")
    assert score(_fake_report([v]), gold)["proposer_model"]["recall_gold_n_of_m"] == "0 of 3"
    assert score(_fake_report([]), gold)["proposer_model"]["recall_gold_n_of_m"] == "n/a (no model ran)"


def test_summary_invalid_new_is_null_until_a_tracker_lookup_and_score_fields_default():
    c = Claim(doc="docs/x.md", line=1, quote="q")
    v = Verdict(claim=c, proposer="file", claim_id="g44", verdict="INVALID", reason="mismatch_reproduced")
    s = pipeline.summarize(_fake_report([v]))
    assert s["invalid_new"] is None and s["invalid_known"] is None
    assert all(s[k] == "n/a (not scored)" for k in pipeline.SCORE_FIELDS)
    rep = _fake_report([v.model_copy(update={"known_issue": "#1"})])
    rep.tracker_checked = True
    s = pipeline.summarize(rep)
    assert (s["invalid_new"], s["invalid_known"]) == (0, 1)


def test_confusion_matrix_is_4x4():
    conf = score(_fake_report([]), load_gold(GOLD, RELOC))["proposer_model"]["confusion_gold_x_verdict"]
    assert len(conf) == 4 and all(len(row) == 4 for row in conf.values())


def test_write_keeps_score_fields_for_the_same_verdicts(tmp_path):
    c = Claim(doc="docs/x.md", line=1, quote="q")
    rep = _fake_report([Verdict(claim=c, proposer="file", claim_id="g01", verdict="VALID", reason="match")])
    pipeline.write(rep, tmp_path)
    sj = json.loads((tmp_path / "summary.json").read_text())
    sj["harness_regression_k_of_n"] = "1 of 1"
    (tmp_path / "summary.json").write_text(json.dumps(sj))
    from docstruth.score import verdicts_digest

    (tmp_path / "score.json").write_text(json.dumps({"verdicts_digest": "stale"}))
    written = pipeline.write(rep, tmp_path)  # outside the assert, so python -O still writes
    assert written["harness_regression_k_of_n"] == "n/a (not scored)"  # other verdicts: dropped
    sj["harness_regression_k_of_n"] = "1 of 1"
    (tmp_path / "summary.json").write_text(json.dumps(sj))
    (tmp_path / "score.json").write_text(json.dumps({"verdicts_digest": verdicts_digest(rep)}))
    written = pipeline.write(rep, tmp_path)
    assert written["harness_regression_k_of_n"] == "1 of 1"


def test_match_accepts_a_labelled_quote_inside_a_whole_row():
    gold = load_gold(GOLD, RELOC)
    g01 = next(g for g in gold if g["id"] == "g01")
    row = "| `runtime.tool_selection.max_tools_per_turn` | `6` | Maximum entries in the selection service's shortlist |"
    from docstruth.score import match

    ck = "config_default"
    assert match(Claim(doc=g01["doc"], line=g01["line_at_tag"], quote=row, checker=ck), gold)["id"] == "g01"
    assert match(Claim(doc=g01["doc"], line=g01["line_at_tag"] + 5, quote=row, checker=ck), gold) is None
    # containment needs the same checker: a cli_accepts claim around the row does not match the config_default label
    assert match(Claim(doc=g01["doc"], line=g01["line_at_tag"], quote=row, checker="cli_accepts"), gold) is None


def test_claims_file_row_without_doc_is_an_error(tmp_path):
    f = tmp_path / "c.jsonl"
    f.write_text(json.dumps({"claim_id": "x", "claim": {"line": 1, "quote": "q"}}) + "\n")
    with pytest.raises(ValueError, match="no doc path"):
        pipeline.load_claims_file(f)
