# docstruth

Goal: an OpenMinion agent that reads OpenMinion's own docs and marks each checkable sentence VALID, INVALID, NOT_RUN or
UNCHECKABLE against the installed release. The model proposes which sentences are claims and which checker applies;
deterministic checkers decide the verdict.

Work in progress, pinned to `openminion==0.1.24`. Built: the guard, four checkers (`provider_field`, `config_default`,
`roundtrip`, `cli_accepts`) run in a no-extras sandbox venv, the two-observation verdict engine, `report.json` /
`summary.json` / `report.html`, `recheck` and `score`. Not built yet: the `doctor_field`, `importable`, `snippet_runs`,
`graph status` and `agent inspect` checkers, and the doc-patch generator (issue drafts are written; patches wait for a
value INVALID). The one live run on a free model read 3 of 24 sections (`evidence/run-0.1.24-live.json`). The full README
comes later.

```bash
uv sync
uv run pytest -q                     # 94 tests
uv run python scripts/sdk_probe.py   # every SDK call on OpenMinion's built-in echo provider, no key needed
uv run docstruth recheck --docs <openminion git checkout>   # re-check the packaged baseline: no model, no key
```

- `evidence/gold/`: AI-assisted labels (not maintainer-labelled, see `evidence/gold/SCHEMA.md`) and their relocation to v0.1.24.
- `evidence/sdk-calls.md`: each SDK call the extraction harness and the probe use, run on the echo provider, with its output.
- `evidence/g2.json`: the extraction experiment over four doc sections (day 2, one free OpenRouter model: best arm 1 of 4, bar 3 of 4 not met).
- `evidence/v0.1.24/` (hand-labelled claims, `proposer=file`) and `evidence/v0.1.24-live/` (model-proposed claims): reports, scores, `report.html`;
  headline numbers in `evidence/run-0.1.24.json` and `evidence/run-0.1.24-live.json`.
- `findings/building-blocks.jsonl`: OpenMinion behaviours measured on 0.1.24.
- `upstream/issues/`: bug report drafts for OpenMinion (not filed yet).
