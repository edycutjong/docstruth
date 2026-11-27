"""report.json -> report.html: one static, self-contained file (no network, works from file://).

Masthead (the first-screen figure) · one galley per doc page (doc:line, the quoted sentence, the verdict mark) · the errata
slip under each INVALID · refusal ledger (K by reason; guard-refused model proposals in their own block, never summed
with K) · gold score / harness regression · SDK ledger · companion-CLI census. Red (--after) marks only a model-proposed
INVALID; a claims-file INVALID gets the same slip without the strike. JavaScript only adds the filter chips and the copy
buttons; without it everything is visible.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from .schema import Report, Verdict
from .score import verdicts_digest

MARK = {
    "VALID": ("✓", "stet"),
    "INVALID": ("✗", "struck"),
    "NOT_RUN": ("○", "not run"),
    "UNCHECKABLE": ("–", "refused"),
}

CSS = """
:root{--bg:#F4EFE3;--slip:#EAE3D2;--ink:#1F1C17;--muted:#6B6456;--before:#3F6A93;--after:#B42318;--stet:#2F5E4E;
--rule:#CFC6B2;--font-display:"IM Fell English","Iowan Old Style","Palatino Linotype",Georgia,serif;
--font-body:"Spectral","Iowan Old Style",Georgia,serif;--font-data:"Courier Prime","Courier New",ui-monospace,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 var(--font-body)}
main{max-width:1080px;margin:0 auto;padding:40px 24px 80px}
h1{font:400 64px/1 var(--font-display);margin:0 0 12px}h2{font:400 30px/1.2 var(--font-display);margin:48px 0 8px}
h3{font:400 22px/1.2 var(--font-display);margin:28px 0 6px}
.data,code,pre,.margin{font-family:var(--font-data);font-size:14px}
.headline{font-size:20px;max-width:60ch}.prov{color:var(--muted);font:13px/1.5 var(--font-data)}
.own{margin:4px 0;font-size:16px}
.chips{margin:24px 0 8px;display:flex;gap:8px;flex-wrap:wrap}
.chips button{font:14px var(--font-data);background:transparent;border:1px solid var(--rule);color:var(--ink);padding:6px 12px;
cursor:pointer;border-radius:2px;transition:background .15s,border-color .15s}
.chips button:hover{border-color:var(--ink)}.chips button[aria-pressed=true]{background:var(--slip);border-color:var(--ink)}
button:focus-visible,summary:focus-visible{outline:2px solid var(--before);outline-offset:2px}
.galley{border-top:2px solid var(--ink)}
.line{display:grid;grid-template-columns:200px 1fr 110px;gap:16px;padding:10px 0;border-bottom:1px solid var(--rule)}
.line[hidden]{display:none}.margin{color:var(--muted);padding-top:3px;font-size:13px;overflow-wrap:anywhere}.mark{font-family:var(--font-data);font-size:14px;text-align:right;padding-top:3px}
.v-VALID .mark{color:var(--stet)}.v-INVALID.model .mark{color:var(--after)}.v-INVALID.file .mark{color:var(--ink)}
.v-NOT_RUN .mark,.v-UNCHECKABLE .mark,.v-GUARD .mark{color:var(--muted)}
.why{display:block;color:var(--muted);font:13px/1.45 var(--font-data);margin-top:4px}
.struck{text-decoration:line-through;text-decoration-color:var(--after);text-decoration-thickness:2px}
.v-INVALID.model .margin::before{content:"‸ ";color:var(--after)}
.slip{grid-column:1/-1;background:var(--slip);padding:14px 18px;margin:6px 0 4px}
.slip pre{white-space:pre-wrap;word-break:break-word;margin:8px 0;background:var(--bg);padding:10px;
border-left:2px solid var(--rule)}
.stamp{font:13px var(--font-data);color:var(--muted)}
details{margin:8px 0}summary{cursor:pointer;font-family:var(--font-data);font-size:14px}summary:hover{text-decoration:underline}
table{border-collapse:collapse;width:100%;font:14px/1.4 var(--font-data);margin:8px 0}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--rule);vertical-align:top}
th{font-weight:400;color:var(--muted)}
.copy{font:13px var(--font-data);background:transparent;border:1px solid var(--rule);padding:3px 10px;cursor:pointer}
.copy:hover{border-color:var(--ink)}
@media (max-width:959px){.line{grid-template-columns:130px 1fr}.mark{grid-column:2;text-align:left}}
"""

JS = """
document.querySelectorAll('.chips button').forEach(b=>b.addEventListener('click',()=>{
 const on=b.getAttribute('aria-pressed')!=='true';
 document.querySelectorAll('.chips button').forEach(x=>x.setAttribute('aria-pressed','false'));
 b.setAttribute('aria-pressed',on?'true':'false');const v=on?b.dataset.v:null;
 const ls=document.querySelectorAll('.line');ls.forEach(l=>{l.hidden=!!v&&!l.classList.contains('v-'+v)});
 document.querySelectorAll('section.doc').forEach(d=>{d.hidden=!d.querySelector('.line:not([hidden])')});
 const shown=[...ls].filter(l=>!l.hidden).length;
 document.getElementById('filter-status').textContent=v?`showing ${shown} of ${ls.length} lines (${b.textContent.trim()})`:
  `showing all ${ls.length} lines`;}));
document.querySelectorAll('.copy').forEach(b=>b.addEventListener('click',()=>{
 navigator.clipboard.writeText(document.getElementById(b.dataset.for).textContent).then(()=>{b.textContent='copied';
 setTimeout(()=>b.textContent='copy',1200)})}));
"""


def _e(x: object) -> str:
    return escape(str(x if x is not None else ""))


def headline(s: dict) -> str:
    parts = []
    if s.get("sections_total"):
        parts.append(f"{s['sections_ok']} of {s['sections_total']} sections read live")
    parts += [
        f"{s['claims']} claims judged",
        f"{s['invalid_reported_model']} INVALID (model-proposed, re-checked twice)",
        f"{s['refused_k']} refused to judge",
    ]
    p = s.get("precision_gold", "n/a")
    parts.append(f"precision {p}")
    return " · ".join(parts)


def _inside(run_dir: Path, rel: str) -> Path | None:
    """A draft path from report.json, only if it stays under the run directory (report.json is data, not trusted)."""
    if not rel:
        return None
    p = (run_dir / rel).resolve()
    return p if p.is_relative_to(run_dir.resolve()) and p.is_file() else None


def _slip(v: Verdict, run_dir: Path, n: int) -> str:
    e = v.errata
    out = ['<div class="slip">']
    if e and e.for_read:
        out.append(f'<div class="data">{_e(v.claim.doc)}:{v.claim.line} — {_e(e.for_read)}</div>')
    for st in v.observations[0].steps if v.observations else []:  # observation 2 ran the same steps
        out.append(f"<pre>$ {_e(' '.join(st.command))}\nexit {_e(st.exit_code)}\n{_e(st.stdout_excerpt[-1200:])}</pre>")
    if len(v.observations) >= 2:
        same = v.observations[0].observed == v.observations[1].observed
        out.append(
            f'<div class="data">observation 1 {"=" if same else "≠"} observation 2 (two fresh home roots) · observed '
            f"{_e(v.observations[0].observed)} · documented {_e(v.observations[0].expected)}</div>"
        )
    if e:
        if e.stamp:
            out.append(f'<div class="stamp">{_e(e.stamp)}</div>')
        out.append(f'<div class="data">alignment: {_e(e.alignment_row)}</div>')
        issue = _inside(run_dir, e.issue_md_path)
        if issue:
            out.append(
                f"<details><summary>issue draft ({_e(e.issue_md_path)})</summary>"
                f'<button class="copy" data-for="issue-{n}">copy</button><pre id="issue-{n}">{_e(issue.read_text())}</pre>'
                "</details>"
            )
        fix = _inside(run_dir, e.patch_path or e.code_fix_path or "")
        if (e.patch_path or e.code_fix_path) and fix:
            label = "doc patch" if e.patch_path else "code-fix draft"
            out.append(
                f"<details><summary>{label} · patch-check: {_e(e.patch_check)}</summary><pre>{_e(fix.read_text())}</pre>"
                "</details>"
            )
    out.append("</div>")
    return "".join(out)


def _line(v: Verdict, run_dir: Path, n: int) -> str:
    glyph, word = MARK[v.verdict]
    if v.reason == "ungrounded_proposal":  # not in K: the guard overruled the model's proposal
        glyph, word = "⊘", "guard"
    elif (
        v.verdict == "INVALID" and v.proposer == "file"
    ):  # claims-file INVALID: same slip, no strike, no red (ui.md S3)
        word = "INVALID"
    model_inv = v.verdict == "INVALID" and v.proposer == "model"
    quote = f'<span class="{"struck" if model_inv else ""}">{_e(v.claim.quote)}</span>'
    why = v.reason + (f" — {v.reason_text}" if v.reason_text and v.reason_text != v.reason else "")
    checker = f"{v.claim.checker or 'no checker'} · proposer={v.proposer}"
    cls = "GUARD" if v.reason == "ungrounded_proposal" else v.verdict
    html = (
        f'<div class="line v-{cls} {v.proposer}"><div class="margin">{_e(Path(v.claim.doc).name)}:{v.claim.line}</div>'
        f'<div>{quote}<span class="why">{_e(checker)} · {_e(why)}</span></div>'
        f'<div class="mark">{glyph} {word}</div>'
    )
    if v.verdict == "INVALID":
        html += _slip(v, run_dir, n)
    return html + "</div>"


def render(r: Report, s: dict, score: dict | None, run_dir: Path) -> str:
    by_doc: dict[str, list[Verdict]] = defaultdict(list)
    for v in r.verdicts:
        by_doc[v.claim.doc].append(v)
    counts = Counter(v.verdict for v in r.verdicts)
    h = [
        "<!doctype html><html lang=en><head><meta charset=utf-8>",
        '<meta name=viewport content="width=device-width,initial-scale=1">',
        f"<title>Errata · openminion {_e(r.openminion_version)}</title><style>{CSS}</style></head><body><main>",
        "<h1>Errata</h1>",
        f'<p class="headline">{_e(headline(s))}</p>',
        *(
            ['<p class="own">The model proposed no sentence found false in the sections read.</p>']
            if s.get("sections_total") and s["invalid_reported_model"] == 0 and s["sections_ok"] < s["sections_total"]
            else []
        ),
        f'<p class="own">from the claims file, re-checked twice: {s["invalid_reported_file"]}</p>',
        f'<p class="own">model proposals the guard refused: {s["guard_rejections"]}</p>',
        f'<p class="prov">mode {_e(r.mode)} · openminion {_e(r.openminion_version)} '
        f"(extras: {_e(', '.join(r.sandbox.extras_installed) or 'none')}) · cost ${r.cost_usd:.2f} · "
        f"docs {_e(r.docs_ref)} @ {_e(r.docs_commit[:12])}"
        + (f" · {_e(r.provider_id)}:{_e(r.model_id)} · {r.model_calls} model calls" if r.model_id else "")
        + f" · {_e(r.started_at.strftime('%Y-%m-%d %H:%M UTC'))}</p>",
        '<div class="chips" role="group" aria-label="filter by verdict">',
    ]
    counts["UNCHECKABLE"] -= sum(v.reason == "ungrounded_proposal" for v in r.verdicts)
    counts["GUARD"] = sum(v.reason == "ungrounded_proposal" for v in r.verdicts)
    for v, (glyph, label) in {**{k: (g, k) for k, (g, _) in MARK.items()}, "GUARD": ("⊘", "guard-refused")}.items():
        h.append(f'<button type="button" data-v="{v}" aria-pressed="false">{glyph} {label} · {counts[v]}</button>')
    h.append("</div>")
    # the chips announce the filter result; a doc whose lines are all filtered out hides with its heading
    h.append('<p id="filter-status" class="prov" role="status" aria-live="polite"></p>')
    n = 0
    for doc, vs in by_doc.items():
        h.append(f'<section class="doc"><h2>{_e(doc)}</h2><div class="galley">')
        for v in sorted(vs, key=lambda x: x.claim.line):
            n += 1
            h.append(_line(v, run_dir, n))
        h.append("</div></section>")
    # S4 refusal ledger
    k = s.get("refused_k_by_reason", {})
    h.append(f"<h2>{s['refused_k']} claims it refused to judge</h2><table><tr><th>reason</th><th>claims</th></tr>")
    h += [f"<tr><td>{_e(reason)}</td><td>{c}</td></tr>" for reason, c in sorted(k.items())]
    h.append("</table>")
    refused = [v for v in r.verdicts if v.reason in k]
    if refused:
        h.append(f"<details><summary>the {len(refused)} sentences and why</summary><table>")
        h.append("<tr><th>doc:line</th><th>sentence</th><th>reason</th></tr>")
        h += [
            f"<tr><td>{_e(Path(v.claim.doc).name)}:{v.claim.line}</td><td>{_e(v.claim.quote[:200])}</td>"
            f"<td>{_e(v.reason)}{' — ' + _e(v.reason_text) if v.reason_text and v.reason_text != v.reason else ''}</td></tr>"
            for v in refused
        ]
        h.append("</table></details>")
    rej = [g for g in r.guard_rejections if g.kind == "ungrounded_proposal"]
    n_model = sum(g.proposer == "model" for g in rej)
    h.append(
        f"<h3>{n_model} model proposals the guard refused (not counted in the {s['refused_k']})"
        + (f" · {len(rej) - n_model} from the claims file" if len(rej) > n_model else "")
        + "</h3>"
    )
    if rej:
        h.append("<table><tr><th>doc:line</th><th>proposer</th><th>guard rule</th><th>what was proposed</th></tr>")
        h += [
            f"<tr><td>{_e(Path(g.doc).name)}:{g.line}</td><td>{_e(g.proposer)}</td><td>{_e(g.reason)}</td>"
            f"<td>{_e(g.proposal_excerpt[:240])}</td></tr>"
            for g in rej
        ]
        h.append("</table>")
    h.append(
        f'<p class="own">not claims: {s["not_claims"]} · sections the extractor could not read: {s["section_failures"]}</p>'
    )
    if r.section_failures:
        h.append("<table><tr><th>section</th><th>error</th><th>detail</th></tr>")
        h += [
            f"<tr><td>{_e(f.section)}</td><td>{_e(f.error_type)}</td><td>{_e((f.detail or '')[:200])}</td></tr>"
            for f in r.section_failures
        ]
        h.append("</table>")
    # S5 score + SDK ledger
    h.append("<h2>Score</h2>")
    if score:
        pm, hr = score.get("proposer_model", {}), score.get("harness_regression", {})
        if pm.get("verdicts"):
            h.append(
                f'<p class="data">proposer=model vs gold: matched {pm["matched"]} · missed {pm["missed"]} · extra '
                f"{pm['extra']} · precision_audit {_e(pm['precision_audit'])} · precision_gold {_e(pm['precision_gold'])} · "
                f"recall_gold {_e(pm['recall_gold_n_of_m'])}</p>"
            )
        if hr.get("n"):
            h.append(
                f'<p class="data">harness regression (proposer=file): {_e(hr["k_of_n"])} verdicts reproduce the labels; '
                f"outside n: {_e(', '.join(sorted(hr.get('outside', {}))))}</p>"
            )
    else:
        h.append('<p class="data">not scored (run `docstruth score`)</p>')
    if r.sdk_calls:
        h.append("<h3>SDK ledger</h3><table><tr><th>block</th><th>call</th><th>model</th><th>LLM calls</th>")
        h.append("<th>tokens in/out</th><th>ms</th><th>error</th></tr>")
        h += [
            f"<tr><td>{_e(c.block)}</td><td>{_e(c.call)}</td><td>{_e(c.provider_id)}:{_e(c.model_id)}</td>"
            f"<td>{c.llm_calls}</td><td>{c.input_tokens}/{c.output_tokens}</td><td>{c.duration_ms}</td>"
            f"<td>{_e(c.error_type or '')}</td></tr>"
            for c in r.sdk_calls
        ]
        h.append("</table>")
    if r.census:
        h.append(
            f"<h2>Companion CLIs</h2><p class='own'>the docs name {s['census_named']}; {s['census_start']} start on a "
            f"base install{'; ' + str(s.get('census_timeout')) + ' timed out' if s.get('census_timeout') else ''}</p>"
            "<table><tr><th>script</th><th>named at</th><th>exit</th><th>result</th><th>stderr</th></tr>"
        )
        h += [
            f"<tr><td>{_e(c.script)}</td><td>{_e(c.named_at)}</td><td>{_e(c.exit_code)}</td><td>{_e(c.verdict)}</td>"
            f"<td>{_e(c.stderr_excerpt[:160])}</td></tr>"
            for c in r.census
        ]
        h.append("</table>")
    h.append(f"</main><script>{JS}</script></body></html>\n")
    return "".join(h)


def write_html(run_dir: Path) -> Path:
    r = Report.model_validate_json((run_dir / "report.json").read_text())
    s = json.loads((run_dir / "summary.json").read_text())
    sc = json.loads((run_dir / "score.json").read_text()) if (run_dir / "score.json").exists() else None
    if sc and sc.get("verdicts_digest") != verdicts_digest(r):
        sc = None  # a score of other verdicts (same dir re-run) is never shown as current
    out = run_dir / "report.html"
    out.write_text(render(r, s, sc, run_dir))
    return out
