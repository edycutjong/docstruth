# Demo: re-run every published number

All figures below were measured on 2026-11-27 with `openminion==0.1.24` (the version pinned in `uv.lock`) and come from
`evidence/reproduce-0.1.24/`. Needs `uv` and `git`; the first run clones OpenMinion's docs into `~/.cache/docstruth/` and builds a
no-extras sandbox venv of the pinned release.

## 1. One command

```bash
git clone <this repo> && cd docstruth
export OPENROUTER_API_KEY=...        # optional: a free key from openrouter.ai/keys; without it the agent does not run
./reproduce.sh
```

With a key the script first runs the agent live on two canonical doc sections (provider and model from `evidence/g2.json`:
OpenRouter, `particle-ai/particle-1:free`, at most 12 LLM calls), then replays the 69 AI-assisted-labelled claims (`proposer=file`) through the
real guard and checkers, then re-checks the packaged baseline with no model. Without a key it prints
`NO MODEL KEY — the agent did not run`, does the replay and the recheck, and exits 0. `./reproduce.sh --replay` skips the live run.

## 2. Expected output (measured run, one free model)

| Step | What you should see | Source |
|---|---|---|
| live run | `sections 1/2 · 5 claims · VALID 4 · INVALID (model-proposed) 0`, 12 model calls | `live-summary.json` |
| replay | `69 claims · VALID 16 · INVALID … from the claims file: 1 · 45 claims it refused to judge` (`sessctl`, `no_checker`) | `replay-summary.json` |
| census | `docs name 22 companion CLIs; 21 start on a base install` | `replay-summary.json` |
| recheck | `no verdict changed`, `release_delta: 0` | `evidence/recheck-baseline-0.1.24.txt` |
| summary | `live-green: True · harness-green: True`, wall clock 247 s | `reproduce-summary.json` |

A live free model is not bit-for-bit reproducible: the live counts (sections read, claims) move between runs, and a run can read fewer than half of
its sections, in which case the script says so in a banner and the replay that follows is labelled as not a model result. The replay and the
recheck are exact.

## 3. Without a model

```bash
uv run docstruth recheck                       # re-check the packaged baseline against openminion 0.1.24
uv run docstruth recheck --openminion 0.1.21   # what an older release makes of the same sentences (release_delta)
```

## 4. The finding to open

`sessctl --help` exits 1 with `ModuleNotFoundError: No module named 'web3'` on a base install, while the docs list `sessctl` as a companion CLI
(`docs/runtime-surfaces.md:152` at v0.1.24). Both observations ran in fresh home roots. The report slip: `evidence/v0.1.24/report.html`; the
issue draft: `upstream/issues/01-sessctl-base-install.md`.
