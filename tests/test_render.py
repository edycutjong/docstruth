from docstruth import render
from docstruth.schema import Claim, Report, SandboxInfo, Verdict


def _rep(vs):
    return Report(
        docstruth_version="t",
        openminion_version="0.1.24",
        docs_repo="r",
        docs_ref="v0.1.24",
        docs_commit="c" * 40,
        mode="mixed",
        started_at="2026-11-27T00:00:00Z",
        sandbox=SandboxInfo(openminion_version="0.1.24", python="3.12", venv_path_hash="x"),
        verdicts=vs,
    )


def _summary(**kw):
    s = dict(
        claims=2,
        invalid_reported_model=1,
        invalid_reported_file=0,
        refused_k=0,
        refused_k_by_reason={},
        guard_rejections=0,
        not_claims=0,
        section_failures=0,
        sections_total=None,
        precision_gold="n/a",
    )
    s.update(kw)
    return s


def test_red_strike_only_on_a_model_proposed_invalid_and_quotes_are_escaped(tmp_path):
    c = Claim(doc="docs/a.md", line=3, quote="<b>x</b> is 6")
    vs = [
        Verdict(claim=c, proposer="model", verdict="INVALID", reason="mismatch_reproduced"),
        Verdict(
            claim=c.model_copy(update={"line": 4}), proposer="file", verdict="INVALID", reason="mismatch_reproduced"
        ),
    ]
    html = render.render(_rep(vs), _summary(), None, tmp_path)
    assert html.count('class="struck"') == 1
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
    assert "1 INVALID (model-proposed, re-checked twice)" in html
    assert "from the claims file, re-checked twice: 0" in html and "<script>" in html


def test_filter_result_is_announced_and_empty_docs_hide_with_their_heading(tmp_path):
    vs = [
        Verdict(claim=Claim(doc="docs/a.md", line=3, quote="a"), proposer="model", verdict="VALID", reason="match"),
        Verdict(
            claim=Claim(doc="docs/b.md", line=5, quote="b"), proposer="file", verdict="NOT_RUN", reason="needs_network"
        ),
    ]
    html = render.render(_rep(vs), _summary(claims=2, invalid_reported_model=0), None, tmp_path)
    assert 'id="filter-status"' in html and 'aria-live="polite"' in html
    assert html.count('<section class="doc"><h2>') == 2  # one wrapper per doc page, so JS can hide heading + galley
    assert "section.doc" in html and "d.hidden=" in html
