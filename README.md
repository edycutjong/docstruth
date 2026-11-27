<div align="center">

# docstruth

**An OpenMinion agent that reads OpenMinion's own docs and checks them against the installed release.**

Every checkable sentence gets one of four verdicts: `VALID`, `INVALID`, `NOT_RUN` or `UNCHECKABLE`. The model proposes which sentences are claims. Deterministic checkers decide the verdict. A model never sets one.

Pinned to `openminion==0.1.24` · Python (see pyproject.toml) · MIT

Built for Cortensor Hackathon #5 (DoraHacks) on the OpenMinion Python SDK. Cortensor Portal was not tested.

</div>

## 🚀 Run it

```bash
git clone https://github.com/edycutjong/docstruth && cd docstruth
./reproduce.sh --replay     # no key, no model: replay + re-check on openminion 0.1.24
```

Needs `uv` and `git`. The first run clones OpenMinion's docs into `~/.cache/docstruth/` and builds a no-extras sandbox venv of the pinned release.
With `OPENROUTER_API_KEY` set, `./reproduce.sh` first runs the agent live on two doc sections, then does the same replay and re-check.
Step-by-step output to expect: [DEMO.md](DEMO.md).

## 📋 What it found (openminion 0.1.24, measured 2026-11-27)

| Headline | Number | Evidence |
|---|---|---|
| INVALID after two fresh observations | **1**: `sessctl --help` exits 1 (`ModuleNotFoundError: web3`) on a base install, while `docs/runtime-surfaces.md:152` lists it as a companion CLI | `evidence/v0.1.24/report.json` |
| Companion CLIs the docs name / start on a base install | 22 / 21 | `evidence/run-0.1.24.json` |
| Claims replayed through the guard and checkers | 69: 16 VALID, 1 INVALID, 45 refused for cause (`no_checker`), 5 not claims, 2 guard-rejected | `evidence/v0.1.24/summary.json` |
| Verdicts that changed on a re-check of the same release | 0 | `evidence/recheck-baseline-0.1.24.txt` |
| Planted-error control (3 planted value errors, 3 controls) | 3 flagged INVALID, 0 false INVALID on the controls | `evidence/reproduce-0.1.24/replay-planted-summary.json` |
| Live model run, 2 sections (`particle-ai/particle-1:free`, 12 calls, 247 s for the whole script) | 1 of 2 sections read, 5 model-proposed claims, 4 VALID, 0 INVALID | `evidence/reproduce-0.1.24/` |
| A second live run of the same 2 sections, recorded for the demo video (2 min 16 s) | 1 of 2 sections read (the same one), 4 model-proposed claims, 4 VALID, 0 INVALID; section 2 ended in `AgentOutputValidationError` | `evidence/demo-recording-0.1.24/` |

Read these honestly. The 69 claims come from AI-assisted labels kept in `evidence/gold/` (proposer `file`), not from the model: the one free-tier model we ran read few sections (3 of 24 on the three-doc live run, `evidence/run-0.1.24-live.json`). The one INVALID is therefore a deterministic finding on a labelled claim, not something the live agent discovered. The live agent found 0 INVALID. The original bar for the extractor (a pre-registered bar of at least 5 INVALID surviving re-check, recorded in our planning notes, not published here) was not met; the published extraction bar (3 of 4 sections, `evidence/g2.json`) was not met either; see [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## 🧱 Building blocks tested

| Building block | Result | Evidence |
|---|---|---|
| `Agent(output_type=ClaimList)` | works on echo; on one free model 2 of 4 sections validated natively (one returned an empty list); 1 of 4 produced a gold-matched claim (baseline arm) | `evidence/sdk-probe-0.1.24.json`, `evidence/g2.json` |
| `subagent(...)` per-page fan-out | runs; on the one free model tried, 0 of 4 sections counted in an experiment variant (one subagent per section; the per-page fan-out ran on echo only; the 3 reached all ended in `AgentOutputValidationError`; the 20-request cap hit before section 4) | `evidence/g2.json` |
| `forced_tools` | sent in the request payload (4 of 4 sections); enforcement not measured | `findings/building-blocks.jsonl` bb-04 |
| `@tool` + action policy | bare `@tool` needs confirmation, which a headless subagent cannot give: `min_scope="READ_ONLY"` removed the confirmation reply (0 of 6; one other rejection remained) | bb-11 |
| `ProviderError` / `AgentOutputValidationError` / `TurnTimeoutError` | all three raised and handled | `evidence/sdk-calls.md` |
| `openminion config` / CLI surfaces | `config export/import` round-trip, `setup --list-providers --json`, `--help` census checked; `agent list` fails on a fresh config (bb-10) | `findings/building-blocks.jsonl` |

Full table with what did not work: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md). Product feedback: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## 🔁 How it works

```mermaid
flowchart LR
  D[OpenMinion docs at the release tag] --> A[Agent turn per section<br/>output_type=ClaimList]
  A -->|proposed claims| G[Guard<br/>quote must be verbatim in the doc]
  G --> C[Checkers in a no-extras sandbox venv<br/>provider_field · config_default · roundtrip · cli_accepts]
  C -->|two fresh observations| V[Verdict engine]
  V --> R[report.json · summary.json · report.html]
  G -.refuses.-> U[UNCHECKABLE with reason]
```

1. The agent reads one heading section per `Agent` turn (an optional `subagent` fan-out path reads one doc page per call) and returns a typed `ClaimList`.
2. The guard drops any claim whose quote is not in the doc, and refuses negated, contrasted or ungrounded sentences.
3. A checker runs the real CLI in a sandbox with a fresh home root and a scrubbed environment; a mismatch is re-run in a second fresh home root.
4. Only a mismatch seen twice becomes `INVALID`. A harness failure is `NOT_RUN`, never a mismatch.

## 🔬 What each checker can and cannot falsify

| Checker | Can falsify | Cannot (declines as UNCHECKABLE) |
|---|---|---|
| `provider_field` | a provider's catalog field (for example its credential variable) against `setup --list-providers --json` | an unknown provider id, a field another provider owns, two providers in one clause |
| `config_default` | a default read back from `config show` | a key whose last component names more than one config key |
| `roundtrip` | that `config export` then `import` keeps a value | `key_survives` when the value may be validated away; a probe that is not an integer or boolean |
| `cli_accepts` | that a documented command or flag is accepted | prose-assembled commands, foreign flags, non-usage `--help` exits |

Not built: `doctor_field`, `importable`, `snippet_runs`, `graph status`, `agent inspect`, and the doc-patch generator. Not run: the historical corpus, for lack of time.

## 🧪 Tests

`uv run pytest -q` runs 130 tests (checkers against the real CLI, guard, verdict engine, report honesty). `uv run python scripts/sdk_probe.py` exercises every SDK call on OpenMinion's built-in echo provider and needs no key. GitHub Actions has never run on this repo (account billing), so no CI claim is made.

## 📁 Layout

- `docstruth/`: extractor, guard, checkers, sandbox, verdict engine, renderer. `reproduce.sh`: the one command.
- `evidence/`: every number above (`gold/` labels, `v0.1.24/` reports, `g2.json` extraction experiment, `reproduce-0.1.24/` measured run).
- `findings/building-blocks.jsonl`: OpenMinion behaviours measured on 0.1.24, the source of the two notes.
- `upstream/issues/`: bug report drafts for OpenMinion, not filed yet (`sessctl`; `agent list` on a fresh config).
- `scripts/`: `sdk_probe.py`, `summarize.py`, `bench.py`, `tracker_lookup.py`, `make_tripwire.py`, `g2_arms.py`.

A live free model is not bit-for-bit reproducible, so live counts move between runs; the replay and `recheck` are exact.
