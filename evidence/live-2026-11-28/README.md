# Live runs after the re-prompt fix (2026-11-28)

openminion 0.1.24, OpenRouter `particle-ai/particle-1:free` (the model `evidence/g2.json` names), measured 2026-11-28 after
`fix(extract)` made the re-prompt quote the SDK's `validation_error` and salvage a reply row by row. Each directory holds the
run's `report.json`, `summary.json` and console log; `canonical-1` also has the `reproduce-summary.json` of that full
`./reproduce.sh` run. A live free model is not bit-for-bit reproducible.

| Runs | Sections | What happened |
|---|---|---|
| `canonical-1`, `canonical-2`, `canonical-3` | the two canonical sections (`sections-canonical.json`), `--max-calls 12` | 8 LLM calls each. In all 3 runs both sections' first replies failed validation (`AgentOutputValidationError`) and the re-prompt returned a `ClaimList` (6 of 6 sections). Claims proposed: 6, 9, 8. VALID: 4 in each run (section 1). INVALID: 0. Every section-2 claim was refused by the guard (`ungrounded_proposal`): the model wrote the roundtrip behaviour in its own words instead of one of the documented names. `sections_ok` stays 1 of 2. |
| `census-flagged-1`, `census-flagged-2`, `census-flagged-3` | `docs/runtime-surfaces.md:139-169` (`sections-census-flagged.json`), the companion-CLI list that names `sessctl`; chosen because the census flagged it | 4 LLM calls each. In all 3 runs the first reply failed validation and the re-prompt returned an empty `ClaimList`: the model proposed no claim from the list. |

Reproduce one canonical run (needs `OPENROUTER_API_KEY`):

```bash
uv run docstruth run --model openrouter:particle-ai/particle-1:free --sections evidence/live-2026-11-28/sections-canonical.json --max-calls 12 --no-census --out out/live
```
