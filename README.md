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
uv run pytest -q                     # 99 tests
uv run python scripts/sdk_probe.py   # every SDK call on OpenMinion's built-in echo provider, no key needed
uv run docstruth recheck --docs <openminion git checkout>   # re-check the packaged baseline: no model, no key
./reproduce.sh                       # live run on 2 canonical sections if OPENROUTER_API_KEY is set, then the model-free replay + recheck
./reproduce.sh --replay              # replay + recheck only (no key; labelled proposer=file, exit 0)
```

`reproduce.sh` run on 2026-11-27 (openminion 0.1.24, `particle-ai/particle-1:free` on OpenRouter, 12 LLM calls): 1 of 2 sections read,
5 model-proposed claims, 4 VALID, 0 INVALID; replay of the 69 hand-labelled claims: 16 VALID, 1 INVALID found by hand (`sessctl`), 45 refused
(`no_checker`). Wall clock 247 s (`evidence/reproduce-0.1.24/`). A live free model is not bit-for-bit reproducible, so the live counts move
between runs; the replay and `recheck` are exact.

- `evidence/gold/`: AI-assisted labels (not maintainer-labelled, see `evidence/gold/SCHEMA.md`) and their relocation to v0.1.24.
- `evidence/sdk-calls.md`: each SDK call the extraction harness and the probe use, run on the echo provider, with its output.
- `evidence/g2.json`: the extraction experiment over four doc sections (day 2, one free OpenRouter model: best arm 1 of 4, bar 3 of 4 not met).
- `evidence/v0.1.24/` (hand-labelled claims, `proposer=file`) and `evidence/v0.1.24-live/` (model-proposed claims): reports, scores, `report.html`;
  headline numbers in `evidence/run-0.1.24.json` and `evidence/run-0.1.24-live.json`.
- `findings/building-blocks.jsonl`: OpenMinion behaviours measured on 0.1.24.
- `upstream/issues/`: bug report drafts for OpenMinion (not filed yet).
- `scripts/`: `bench.py` (latency, calls, claims/min of a saved run), `tracker_lookup.py` (OpenMinion issue search for each INVALID, query and date
  recorded: `evidence/v0.1.24/tracker.json`), `make_tripwire.py` (planted falsehoods in a throwaway doc copy, used by the tests only),
  `check_submission_readiness.py`.
