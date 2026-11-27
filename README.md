# docstruth

Goal: an OpenMinion agent that reads OpenMinion's own docs and marks each checkable sentence VALID, INVALID, NOT_RUN or
UNCHECKABLE against the installed release. The model proposes which sentences are claims and which checker applies;
deterministic checkers decide the verdict.

Work in progress, pinned to `openminion==0.1.24`. Today the repo holds the SDK evidence, the gold labels, a quote
relocator and the extraction-experiment harness; the checkers and the verdict output are not built yet.

```bash
uv sync
uv run pytest -q
uv run python scripts/sdk_probe.py   # every SDK call on OpenMinion's built-in echo provider, no key needed
```

- `evidence/gold/`: AI-assisted labels (not maintainer-labelled, see `evidence/gold/SCHEMA.md`) and their relocation to v0.1.24.
- `evidence/sdk-calls.md`: each SDK call the extraction harness and the probe use, run on the echo provider, with its output.
- `evidence/g2.json`: the extraction experiment over four doc sections (day 1: no free provider produced a validated extraction).
- `findings/building-blocks.jsonl`: OpenMinion behaviours measured on 0.1.24.
- `upstream/issues/`: bug report drafts for OpenMinion (not filed yet).
