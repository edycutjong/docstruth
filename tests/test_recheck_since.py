"""recheck --openminion (release_delta, --allow-known) and run --since, against the real checkout and CLI."""

import json
from pathlib import Path

import pytest
from conftest import offline_skip

from docstruth import extract, pipeline, recheck
from docstruth.docs import read_doc
from docstruth.sandbox import CACHE
from docstruth.schema import Report

ROOT = Path(__file__).resolve().parent.parent
CLAIMS = ROOT / "evidence/gold/claims-file-v0.1.24.jsonl"


@pytest.fixture(scope="module")
def checkout():
    try:
        co = pipeline.ensure_checkout(CACHE / "openminion", "v0.1.24")
        pipeline.ensure_checkout(co, "v0.1.21")
        return co
    except Exception as e:  # pragma: no cover - offline
        offline_skip(f"no OpenMinion checkout: {e}")
        raise  # not reached: offline_skip always raises (skip or fail)


@pytest.fixture(scope="module")
def small_report(checkout, tmp_path_factory):
    out = tmp_path_factory.mktemp("rep")
    rows = [json.loads(x) for x in CLAIMS.read_text().splitlines() if x.strip()]
    f = out / "claims.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows if r["claim_id"] in {"g01", "g44", "t4-03"}))
    pipeline.run_claims(f, checkout, out=out, with_census=False)
    return out / "report.json"


def test_relocate_and_allowed(checkout):
    lines = read_doc(checkout, "v0.1.24", "docs/runtime-surfaces.md")
    assert recheck.relocate(lines, "`sessctl`", 150) == 152
    assert recheck.relocate(lines, "a sentence that is not in the doc", 1) is None


def test_recheck_at_an_older_release_moves_changed_sentences_to_release_delta(small_report, checkout, tmp_path):
    saved = Report.model_validate_json(small_report.read_text())
    rep, changes = recheck.recheck(saved, checkout, "0.1.21", tmp_path)
    assert [v.claim_id for v in rep.release_delta] == ["t4-03"]  # the section-4 sentence was added after v0.1.21
    assert all(v.reason == "doc_changed" and v.verdict == "UNCHECKABLE" for v in rep.release_delta)
    by = {v.claim_id: v for v in rep.verdicts}
    assert by["g01"].verdict == "VALID" and by["g44"].verdict == "INVALID"
    assert rep.openminion_version == "0.1.21" and rep.docs_ref == "v0.1.21" and changes == []


def test_fail_on_invalid_respects_allow_known(small_report, checkout, tmp_path):
    allow = tmp_path / "allow.txt"
    allow.write_text("# filed upstream\ng44\n")
    assert recheck.run(small_report, checkout, None, tmp_path / "a", allow, True) == 0
    assert recheck.run(small_report, checkout, None, tmp_path / "b", None, True) == 1


def test_since_selects_only_changed_sections(checkout):
    lines = read_doc(checkout, "v0.1.24", "docs/turn-budgets.md")
    secs = extract.split_sections("docs/turn-budgets.md", lines)
    got = extract.since_sections(secs, checkout, "v0.1.21", "v0.1.24")
    assert [(s.start, s.end) for s in got] == [(51, 112)]


def test_merge_into_replaces_verdicts_inside_a_read_section_and_keeps_the_rest(small_report, checkout, tmp_path):
    """`run --since REF --merge REPORT`: a section the new run read replaces the saved verdicts inside it; saved verdicts
    outside it are re-checked at this version and kept; the mixed report is labelled."""
    saved = Report.model_validate_json(small_report.read_text())
    g01 = next(v for v in saved.verdicts if v.claim_id == "g01")  # turn-budgets.md:12
    new_v = g01.model_copy(update={"claim_id": "m-new", "proposer": "model"})
    live = Report.model_validate_json(small_report.read_text()).model_copy(
        update={"verdicts": [new_v], "mode": "live", "release_delta": []}
    )
    sec = extract.Section("docs/turn-budgets.md", 8, 30, "## What the defaults control")
    merged = extract.merge_into(small_report, live, [sec], checkout, "0.1.24", tmp_path)
    ids = sorted(v.claim_id for v in merged.verdicts)
    assert ids == ["g44", "m-new", "t4-03"]  # g01 (inside 8-30) replaced by the new verdict; g44 and t4-03 kept
    assert merged.mode == "mixed"
    assert {v.proposer for v in merged.verdicts} == {"file", "model"}
