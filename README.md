<div align="center">
  <img src="docs/assets/icon-animated.svg" alt="docstruth icon: a doc sentence struck through in red" width="144">
  <h1>docstruth 🖋️</h1>
  <p><strong>An OpenMinion agent that reads OpenMinion's own docs and checks them against the installed release.</strong></p>
  <picture>
    <source media="(max-width: 520px)" srcset="docs/assets/readme-hero-mobile.svg">
    <img src="docs/assets/readme-hero-animated.svg" alt="docstruth — runs every companion CLI OpenMinion's docs name: docs/runtime-surfaces.md:152 lists sessctl, but sessctl --help exits 1 (No module named 'web3') on a base install, seen twice. Shown: that one doc line struck in ink, with the correction beneath it (for: listed as a companion CLI; read: --help exits 1), and the caption 0 model-proposed strikes on 0.1.24." width="100%">
  </picture>

  <br/>

  [![For judges](https://img.shields.io/badge/⚖️_For-Judges-10b981?style=for-the-badge)](https://docstruth.edycu.dev/judge/)
  [![Live site](https://img.shields.io/badge/🚀_Live-Site-06b6d4?style=for-the-badge)](https://docstruth.edycu.dev)
  [![Pitch Deck](https://img.shields.io/badge/📊_Pitch-Deck-f59e0b?style=for-the-badge)](https://docstruth.edycu.dev/pitch/)
  [![YouTube demo](https://img.shields.io/badge/▶_YouTube-Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/3I723yUCOQQ)
  [![X thread](https://img.shields.io/badge/𝕏_Thread-Post-000000?style=for-the-badge&logo=x&logoColor=white)](https://x.com/edycutjong/status/2131584795184599220)
  [![dev.to write-up](https://img.shields.io/badge/DEV-Write--up-0A0A0A?style=for-the-badge&logo=devdotto&logoColor=white)](https://dev.to/edycutjong/i-let-a-model-read-the-docs-but-never-decide-checking-openminions-docs-against-the-real-release-27kj)
  [![DoraHacks BUIDL](https://img.shields.io/badge/🏗️_DoraHacks-BUIDL_54238-ff6b00?style=for-the-badge)](https://dorahacks.io/build/54238)
  [![Built for Cortensor Hackathon #5](https://img.shields.io/badge/DoraHacks-Cortensor_Hackathon_%235-8b5cf6?style=for-the-badge)](https://dorahacks.io/hackathon/2418/detail)

  <br/>

  [![Python](https://img.shields.io/badge/Python-%E2%89%A53.11-3776AB?style=flat&logo=python&logoColor=white)](pyproject.toml)
  [![uv](https://img.shields.io/badge/uv-DE5FE9?style=flat&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
  [![OpenMinion](https://img.shields.io/badge/openminion-0.1.24-4b5563?style=flat)](pyproject.toml)
  [![License](https://img.shields.io/badge/License-MIT-yellow?style=flat)](LICENSE)
  [![Changelog](https://img.shields.io/badge/Changelog-CHANGELOG.md-lightgrey?style=flat)](CHANGELOG.md)
  [![ci](https://github.com/edycutjong/docstruth/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/edycutjong/docstruth/actions/workflows/ci.yml)
  [![reproduce](https://github.com/edycutjong/docstruth/actions/workflows/reproduce.yml/badge.svg?branch=main)](https://github.com/edycutjong/docstruth/actions/workflows/reproduce.yml)
  [![security](https://github.com/edycutjong/docstruth/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/edycutjong/docstruth/actions/workflows/security.yml)
  [![codeql](https://github.com/edycutjong/docstruth/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/edycutjong/docstruth/actions/workflows/codeql.yml)
  [![site](https://github.com/edycutjong/docstruth/actions/workflows/site.yml/badge.svg?branch=main)](https://github.com/edycutjong/docstruth/actions/workflows/site.yml)
  [![release](https://github.com/edycutjong/docstruth/actions/workflows/release.yml/badge.svg)](https://github.com/edycutjong/docstruth/actions/workflows/release.yml)
  [![latest release](https://img.shields.io/github/v/release/edycutjong/docstruth?sort=semver)](https://github.com/edycutjong/docstruth/releases/latest)

</div>

---

## 📸 See it in Action

<picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/broll-poster.png"><img src="docs/assets/broll.gif" alt="docstruth — docs name 22 companion CLIs; 21 start on a base install: sessctl --help exits 1 (No module named 'web3') in two fresh homes, so docs/runtime-surfaces.md:152 is struck in ink and stamped INVALID, seen twice, from a labelled claim, not from the model; 0 model-proposed strikes on 0.1.24." width="100%"></picture>

The terminal lines play in real time, cropped to the command, the error and the exit code, from `evidence/demo-recording-0.1.24/sessctl.cast`; the census and the verdict (claim `g44`) are in `evidence/v0.1.24/report.json`.

## 💡 The Problem & Solution

### The Problem

A builder following OpenMinion's docs cannot tell which sentences still hold on the release they installed. On 0.1.24 the docs name 22 companion CLIs and 21 start on a base install: `docs/runtime-surfaces.md:152` lists `sessctl`, but `sessctl --help` exits 1 (`No module named 'web3'`) on a base install, seen twice.

### The Solution

Every sentence proposed as a claim, by the agent or from a claims file, gets one of four verdicts: `VALID`, `INVALID`, `NOT_RUN` or `UNCHECKABLE`; a sentence nobody proposes gets none. The agent proposes which sentences are claims. Deterministic checkers decide the verdict. A model never sets one.

## 🏗️ Architecture & Tech Stack

<p align="center"><a href="docs/assets/architecture-full.png"><picture><source media="(max-width: 520px)" srcset="docs/assets/architecture-mobile.png"><img src="docs/assets/architecture.png" alt="OpenMinion agent proposes claims; deterministic guard, checkers that run the real CLI in a sandbox, and a verdict engine decide; INVALID only when the same mismatch is seen twice." width="100%"></picture></a></p>

Full architecture (the main modules and the sandbox commands): [architecture-full.png](docs/assets/architecture-full.png). Arrows show data flow; in code `verdict.judge` calls the guard, then the checkers.

<details><summary>Simplified flow (selectable text)</summary>

```mermaid
flowchart LR
  D[OpenMinion docs at the release tag] --> A[Agent turn per section<br/>output_type=ClaimList<br/>one re-prompt quoting validation_error on failure]
  A -->|proposed claims| G["Guard<br/>quote must appear in the doc (markdown-normalized)"]
  F[Claims file] --> G
  G --> C[Checkers run the real CLI in a no-extras sandbox venv<br/>provider_field · config_default · roundtrip · cli_accepts]
  C -->|observation, plus a fresh second on mismatch| V[Verdict engine]
  V --> R[report.json · summary.json · report.html]
  G -.refuses.-> U[UNCHECKABLE with reason]
```

</details>

1. The agent reads one heading section per `Agent` turn (an optional `subagent` fan-out path keeps one subagent per doc page, still one section per turn) and returns a typed `ClaimList`. A reply that fails validation gets one re-prompt that quotes the SDK's `validation_error`; in the 2026-11-28 live runs that turn returned every `ClaimList`.
2. The guard refuses any claim (UNCHECKABLE, counted in the report) whose quote is not in the doc, and refuses sentences with a qualifier the checker does not model (`when`, `if`, hedges, tense words), negated or contrasted sentences, and ungrounded arguments. `roundtrip` models `when`, `if` and negation, and `provider_field` reads negation for credential phrasing.
3. A checker runs the real CLI in a sandbox with a fresh home root and a scrubbed environment; a mismatch is re-run in a second fresh home root.
4. Only a mismatch seen twice becomes `INVALID`. A harness failure is `NOT_RUN`, never a mismatch.

| Layer | Choice | Where |
|---|---|---|
| Language | Python `>=3.11` | `pyproject.toml` |
| Environment and runner | `uv` (`uv sync --frozen`, `uv run`) | `reproduce.sh`, `uv.lock` |
| Agent SDK | `openminion==0.1.24`: `Agent(output_type=ClaimList)` | `pyproject.toml`, `docstruth/extract.py` |
| Typed claims | `pydantic>=2,<3` | `pyproject.toml`, `docstruth/schema.py` |
| Sandbox | a no-extras venv of the pinned release, its dependencies constrained to `uv.lock`, Python `3.12` by default | `docstruth/sandbox.py`, `docstruth/data/sandbox-constraints-v0.1.24.txt` |
| Tests and lint | `pytest`, `ruff` | `pyproject.toml`, `.github/workflows/ci.yml` |
| Site | GitHub Pages, served from `docs/` | `docs/CNAME`, `.github/workflows/site.yml` |

## 🏆 OpenMinion Integration

Built for Cortensor Hackathon #5 (DoraHacks) on the OpenMinion Python SDK.

### Building blocks tested

| Building block | Result | Evidence |
|---|---|---|
| `Agent(output_type=ClaimList)` | works on echo; on one free model 2 of 4 sections validated natively (one returned an empty list); 1 of 4 produced a gold-matched claim (baseline arm); after the re-prompt fix, 6 of 6 sections in three runs validated on one re-prompt | `evidence/sdk-probe-0.1.24.json`, `evidence/g2.json` |
| `subagent(...)` per-page fan-out | runs; on the one free model tried, 0 of 4 sections counted in an experiment variant (one subagent per section; the per-page fan-out ran on echo only; the 3 reached all ended in `AgentOutputValidationError`; the 20-request cap hit before section 4) | `evidence/g2.json` |
| `forced_tools` | sent in the request payload (4 of 4 sections); enforcement not measured | `findings/building-blocks.jsonl` bb-04 |
| `@tool` + action policy | bare `@tool` needs confirmation, which a headless subagent cannot give: `min_scope="READ_ONLY"` removed the confirmation reply (0 of 6; one other rejection remained) | bb-11 |
| `ProviderError` / `AgentOutputValidationError` / `TurnTimeoutError` | all three raised and handled | `evidence/sdk-calls.md` |
| `openminion config` / CLI surfaces | `config export/import` round-trip, `setup --list-providers --json`, `--help` census checked; `agent list` fails on a fresh config (bb-10) | `findings/building-blocks.jsonl` |

Full table with what did not work: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md). Product feedback: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## 📊 Engineering Rigor

### What it found (openminion 0.1.24, measured 2026-11-27 and 2026-11-28)

| Headline | Number | Evidence |
|---|---|---|
| INVALID after two fresh observations | **1**: `sessctl --help` exits 1 (`ModuleNotFoundError: web3`) on a base install, while `docs/runtime-surfaces.md:152` lists it as a companion CLI | `evidence/v0.1.24/report.json` |
| Companion CLIs the docs name / start on a base install | 22 / 21 | `evidence/run-0.1.24.json` |
| Claims replayed through the guard and checkers | 69: 16 VALID, 1 INVALID, 45 refused for cause (`no_checker`), 5 not claims, 2 guard-rejected | `evidence/v0.1.24/summary.json` |
| Verdicts that changed on a re-check of the same release | 0 | `evidence/recheck-baseline-0.1.24.txt` |
| The same saved sentences on an earlier release (`recheck --openminion 0.1.21`, no model) | 32 of 95 changed or vanished between v0.1.21 and v0.1.24 (`release_delta`); of the 63 still verbatim, no verdict changed, and `sessctl` fails on 0.1.21 too (`runtime-surfaces.md:137` there) | `evidence/recheck-0.1.21.txt` |
| The same saved sentences on the newest release as of 2026-12-11 (`recheck --openminion 0.1.26`, released 2026-12-10, no model) | 0 of 95 changed or vanished between v0.1.24 and v0.1.26 (`release_delta`); no verdict changed, and `sessctl` still fails on 0.1.26 (`runtime-surfaces.md:169` there; `agent list` still exits 1 with `no such table: daemon_registry`) | `evidence/recheck-0.1.26.txt`, `evidence/upstream-repro-0.1.26.txt` |
| Planted-error control (3 planted value errors, 3 controls) | 3 flagged INVALID, 0 false INVALID on the controls | `evidence/reproduce-0.1.24/replay-planted-summary.json` |
| Live model run, 2 sections (`particle-ai/particle-1:free`, 12 calls, 247 s for the whole script) | 1 of 2 sections read, 5 model-proposed claims, 4 VALID, 0 INVALID | `evidence/reproduce-0.1.24/` |
| A second live run of the same 2 sections, recorded for the demo video (2 min 16 s) | 1 of 2 sections read (the same one), 4 model-proposed claims, 4 VALID, 0 INVALID; section 2 ended in `AgentOutputValidationError` | `evidence/demo-recording-0.1.24/` |
| Three more live runs of the same 2 sections after the re-prompt fix (2026-11-28, 8 calls each) | every first reply failed validation and the re-prompt that quotes the SDK's validation errors returned a `ClaimList` (6 of 6 sections); 6, 9 and 8 model-proposed claims, 4 VALID in each run, 0 INVALID; still 1 of 2 sections read: every section-2 claim was refused by the guard (a roundtrip behaviour written in the model's own words) | `evidence/live-2026-11-28/` |
| The section the census flagged (`runtime-surfaces.md:139-169`, the companion-CLI list with `sessctl`), 3 runs, 4 calls each | 0 claims in 3 of 3 runs: after one re-prompt the model returned an empty `ClaimList` each time | `evidence/live-2026-11-28/` |

### What each checker can and cannot falsify

| Checker | Can falsify | Cannot (declines as UNCHECKABLE) |
|---|---|---|
| `provider_field` | a provider's catalog field (for example its credential variable) against `setup --list-providers --json` | an unknown provider id, a field another provider owns, two providers in one clause, a value written as a phrase against a boolean or an identifier (`no credential`) |
| `config_default` | a default read back from `config show` | a key whose last component names more than one config key, a value written as a phrase against a number, boolean or identifier (`6 tools`; `six` is read as 6) |
| `roundtrip` | that `config import` without `--force` changes no unrelated key (one is customised first) and with `--force` replaces them, and that a default `config export` leaves an imported API key out | `key_survives`: it can only confirm a kept value (a value that is not kept declines, since it may be validated away); a probe that is not an integer or boolean; a sentence with no sign of the config round trip (`config`, a round trip, a normal export, an imported file, or an export and an import together) |
| `cli_accepts` | that a documented command or flag is accepted | prose-assembled commands, foreign flags, a flag written in another clause, non-usage `--help` exits, an import error for a module that no extra declares exclusively |

### Attacks defeated

Each control is a named rejection test in `tests/`; run them with `uv run pytest -q`.

| Control | Why it is load-bearing | Test |
|---|---|---|
| A `verdict` or `proposer` field in model output is dropped when the `ClaimList` is parsed | a model never sets a verdict | `tests/test_guard.py:151` |
| A quote that is not in the doc is refused (`ungrounded_proposal`) | a model cannot invent the sentence it then "checks" | `tests/test_guard.py:210` |
| A real quote cited far from its claimed line is refused (`ungrounded_proposal`) | every verdict points at the paragraph or table row it judges (the claimed line ±2; a wrapped paragraph counts whole) | `tests/test_guard.py:72` |
| A sentence with an unmodelled qualifier is refused (`qualified`) | a checker never judges a condition it does not model | `tests/test_guard.py:105` |
| Negated and contrasted sentences are refused (`qualified`) | a negation is never read as the positive claim | `tests/test_guard_r3.py:38` |
| A proposer's free-text reason ("FALSE: the CLI rejects it") never reaches the verdict or its reason | the report carries checker reasons only | `tests/test_guard_proposals.py:64` |
| Two disagreeing observations, or a blocked second one, are `NOT_RUN`, not `INVALID` | only a mismatch seen twice becomes `INVALID` | `tests/test_verdict.py:65` |
| A blocked first observation is `NOT_RUN` | a harness failure is never a mismatch | `tests/test_verdict.py:71` |
| A harness failure is reported as `harness_error`, not as flaky | the report says why a claim was not run | `tests/test_report_honesty.py:23` |
| An unknown provider id declines (`no_checker`) on the real CLI, never `INVALID` | a checker declines what it cannot falsify | `tests/test_checkers_real_cli.py:44` |
| Only a model-proposed `INVALID` is struck in red; a claims-file `INVALID` is not, and quotes are HTML-escaped | the report never credits the model with a labelled-claim finding | `tests/test_render.py:36` |

### Honest limits (7)

1. The 69 claims come from AI-assisted labels kept in `evidence/gold/` (proposer `file`), not from the model: the one free-tier model we ran read few sections: on the three-doc live run 3 of 24 sections gave a claim the guard accepted (one of them for half the section), 16 returned an empty claim list, 3 ended in `AgentOutputValidationError` (4 failure rows, counting the half section) and 2 gave only refused claims; the guard refused 14 of the 26 claims the model proposed (`evidence/run-0.1.24-live.json`, `evidence/v0.1.24-live/report.json`; `./reproduce.sh --full`, more than one free-quota day).
2. The one INVALID is therefore a deterministic finding on a labelled claim, not something the live agent discovered. The live agent found 0 INVALID.
3. The original bar for the extractor (a bar set before the build: at least 5 INVALID surviving re-check, at 85% precision on labelled claims; recorded in our planning notes, which are not published, so take it as our statement) was not met; the published extraction bar (3 of 4 sections, `evidence/g2.json`) was not met either; see [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).
4. Not built: `doctor_field`, `importable`, `snippet_runs`, `graph status`, `agent inspect`, and the doc-patch generator. Not run: the historical corpus, for lack of time.
5. Cortensor Portal was not tested.
6. A live free model is not bit-for-bit reproducible, so live counts move between runs; the replay and `recheck` are exact.
7. Coverage: the checkers decided 17 of the 69 labelled claims (16 VALID, 1 INVALID); 45 state behaviour no implemented checker observes and are refused as `no_checker`. On the three-doc live run the model's 26 claims gave 5 checker verdicts, all VALID.

## 🚀 Getting Started

### Prerequisites

Needs `uv` and `git`, and network on the first run, which clones OpenMinion's docs into `~/.cache/docstruth/` and builds a no-extras sandbox venv of the pinned release. A cold run from a fresh clone took 255 s (`evidence/cold-run-2026-11-28.txt`).

### Installation

```bash
git clone https://github.com/edycutjong/docstruth && cd docstruth
./reproduce.sh --replay     # no key, no model: replay + re-check on openminion 0.1.24
```

With `OPENROUTER_API_KEY` set, `./reproduce.sh` first runs the agent live on two doc sections, then does the same replay and re-check. To run the agent on another doc or model: `uv run docstruth run --model PROVIDER:MODEL --pages docs/runtime-surfaces.md` (the provider's key in the environment).
Step-by-step output to expect: [DEMO.md](DEMO.md).

## 🧪 Testing & CI

`uv run pytest -q` runs 130 tests (checkers against the real CLI, guard, verdict engine, report honesty). `uv run python scripts/sdk_probe.py` exercises each SDK call docstruth makes on OpenMinion's built-in echo provider (echo never calls a tool, so the `@tool`s are only registered there) and needs no key. GitHub Actions runs `ruff`, the tests, `./reproduce.sh --replay`, gitleaks and pip-audit on every push ([runs](https://github.com/edycutjong/docstruth/actions/workflows/ci.yml)); the first runs on 2026-11-28 failed with 0 steps (account billing), and every run since has executed.

## 📁 Project Structure

- `docstruth/`: extractor, guard, checkers, sandbox, verdict engine, renderer. `reproduce.sh`: the one command.
- `evidence/`: every number above (`gold/` labels, `v0.1.24/` reports, `g2.json` extraction experiment, `reproduce-0.1.24/` measured run).
- `findings/building-blocks.jsonl`: OpenMinion behaviours measured on 0.1.24, the source of the two notes.
- `upstream/issues/`: bug report drafts for OpenMinion: the `sessctl` crash was reported upstream by another contributor as [openminion#966](https://github.com/openminion/openminion/issues/966) on 2026-12-03 (our draft dates from 2026-11-27); `agent list` on a fresh config is filed by us as [openminion#1103](https://github.com/openminion/openminion/issues/1103) (2026-12-11 UTC, with the root cause); fix PR [openminion#1115](https://github.com/openminion/openminion/pull/1115) (open against `dev`; reviewed 2026-12-12 by an OpenMinion org member, who confirmed the failure is real and requested a narrower fix scope; revised the same day to that scope, and #1103 is labeled `bug` and `status:contributor-in-progress`).
- `scripts/`: `sdk_probe.py`, `summarize.py`, `bench.py`, `tracker_lookup.py`, `make_tripwire.py`, `g2_arms.py`.

## 📽️ Demo Materials

- Demo video (2 min 48 s): [youtu.be/3I723yUCOQQ](https://youtu.be/3I723yUCOQQ)
- DoraHacks BUIDL: [dorahacks.io/build/54238](https://dorahacks.io/build/54238)
- Write-up on dev.to: [I let a model read the docs but never decide](https://dev.to/edycutjong/i-let-a-model-read-the-docs-but-never-decide-checking-openminions-docs-against-the-real-release-27kj)
- X thread: [x.com/edycutjong/status/2131584795184599220](https://x.com/edycutjong/status/2131584795184599220)
- Live site: [docstruth.edycu.dev](https://docstruth.edycu.dev)
- Pitch deck: [docstruth.edycu.dev/pitch/](https://docstruth.edycu.dev/pitch/)
- For judges, every replay number checked from a fresh clone, with the file that holds it: [docstruth.edycu.dev/judge/](https://docstruth.edycu.dev/judge/)
- The generated report (`evidence/v0.1.24/report.html`): [docstruth.edycu.dev/report/](https://docstruth.edycu.dev/report/)
- Terminal recordings of the replay, the live run and `sessctl --help`: [evidence/demo-recording-0.1.24/](evidence/demo-recording-0.1.24/)
- Step-by-step reproduction: [DEMO.md](DEMO.md)

## 📄 License

MIT, see [LICENSE](LICENSE).
