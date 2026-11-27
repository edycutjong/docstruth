# docstruth

An OpenMinion agent that reads OpenMinion's own docs and marks each checkable sentence VALID, INVALID, NOT_RUN or
UNCHECKABLE against the installed release. The model proposes which sentences are claims and which checker applies;
deterministic checkers decide the verdict.

Work in progress. Pinned to `openminion==0.1.24`.

```bash
uv sync
uv run pytest -q
```

- `evidence/gold/`: hand-labelled claims (AI-assisted, see `evidence/gold/SCHEMA.md`) and their relocation to v0.1.24.
- `evidence/sdk-calls.md`: each OpenMinion SDK call this project uses, run for real, with its output.
- `upstream/issues/`: bug report drafts for OpenMinion (not filed yet).
