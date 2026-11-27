# Contributing

```bash
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run pytest -q            # no network, no key needed
./reproduce.sh --replay     # offline replay of the recorded evidence run
```

- The model proposes claims; deterministic checkers decide verdicts. A change that lets a model set a verdict will not be accepted.
- Every number in the README must be reproducible from `evidence/` and tagged with the `openminion` version it was measured on.
- Keep commits small, with a message saying what changed and why.
