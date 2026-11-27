# Gold labels

Hand-labelled doc sentences used to score the extractor. AI-assisted: labelled by an automated audit pass that ran each
command itself in a temporary OpenMinion home, one claim at a time and outside the extractor. Not maintainer-labelled.

| File | What | Edited? |
|---|---|---|
| `labels.jsonl` | 53 claims from `getting-started.md`, `turn-budgets.md`, `runtime-surfaces.md` at openminion v0.1.21 (frozen 2026-11-13, sha256 prefix `8ab2b0ab`): 42 VALID / 8 UNCHECKABLE / 3 INVALID | never |
| `claims-v<tag>.json` | the frozen set relocated to a newer tag by `scripts/relocate.py` (`line_at_tag`, `moved`, `status`) | regenerated |
| `labels-v<tag>.jsonl` | claims in lines that changed between v0.1.21 and the tag, same method | a verdict changes only on new checker evidence, in its own commit, with a `note` |

Keys per label: `id, doc, line, quote, checker, expected, reason, evidence, note` (`labels-v<tag>.jsonl` adds `section`).

- `expected`: `VALID` · `INVALID` · `UNCHECKABLE`. No gold label is `NOT_RUN`: that verdict belongs to a run, not to a sentence.
- `reason` (UNCHECKABLE only): `no_checker` · `guidance_or_opinion` · `interactive` · `roadmap`.
- `checker`: the checker family that would decide the claim. `turn_calls` counts LLM calls per turn on the built-in echo provider (`scripts/sdk_probe.py`). `source_constant` and `none` mean no shipped CLI or import
  surface exposes the value; such labels are UNCHECKABLE. The loader maps vocabulary names only and never changes a verdict.

Matching rule for scoring: same doc, |line Δ| ≤ 2 against the relocated line, token-Jaccard of the quotes ≥ 0.6.

OpenMinion is Apache-2.0 (`LICENSE`, `NOTICE` in the upstream repo). The quotes here are short excerpts of its docs,
kept with attribution for testing; the docs themselves are read from a pinned upstream tag at run time, not copied.
