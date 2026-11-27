# Gold labels

Doc sentences with expected verdicts, used to score the extractor. AI-assisted labels, not maintainer-labelled: an
automated audit pass ran the commands in a temporary OpenMinion home, outside the extractor. Its log is not published; each
label's `evidence` field names the command or source it was decided from, and `docstruth run --claims` re-runs the checkable ones.

| File | What | Edited? |
|---|---|---|
| `labels.jsonl` | 53 claims from `getting-started.md`, `turn-budgets.md`, `runtime-surfaces.md` at openminion v0.1.21 (never edited; sha256 prefix `8ab2b0ab`): 42 VALID / 8 UNCHECKABLE / 3 INVALID | never |
| `claims-v<tag>.json` | the frozen set relocated to a newer tag by `scripts/relocate.py` (`line_at_tag`, `moved`, `status`) | regenerated |
| `labels-v<tag>.jsonl` | claims in the v0.1.21 → v0.1.24 changed lines: `turn-budgets.md:51-112` (14, labelled first), `runtime-surfaces.md:92-106` (7) and `getting-started.md:347-354` (5) (labelled afterwards, still before any extractor run read those hunks) | a verdict changes only with a `note` saying why (t4-02 was set back to UNCHECKABLE in 7d95671 after evidence review) |

Keys per label: `id, doc, line, quote, checker, expected, reason, evidence, note` (`labels-v<tag>.jsonl` adds `section`).

- `expected`: `VALID` · `INVALID` · `UNCHECKABLE`. No gold label is `NOT_RUN`: that verdict belongs to a run, not to a sentence.
- `reason` (UNCHECKABLE only): `no_checker` · `guidance_or_opinion` · `interactive` · `roadmap`.
- `checker`: the checker family that would decide the claim (rs-07 is `source_constant`: decided by printing a docstring). `turn_calls` counts LLM calls per turn on the built-in echo provider (`scripts/sdk_probe.py`). `source_constant`: the value is only visible in source;
  `none`: no checker applies (interactive, roadmap, opinion, or needs a model run). Such labels are UNCHECKABLE, except
  g14 (VALID) and g37 (INVALID), decided by reading source, and rs-07 (VALID), decided by printing a docstring. The loader maps vocabulary names only and never changes a verdict.

Matching rule for scoring: same doc, |line Δ| ≤ 2 against the relocated line, token-Jaccard of the quotes ≥ 0.6.

OpenMinion is Apache-2.0 (`LICENSE`, `NOTICE` in the upstream repo). The quotes here are short excerpts of its docs,
kept with attribution for testing; the docs themselves are read from a pinned upstream tag at run time, not copied.
