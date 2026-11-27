# `openminion agent list` exits 1 on a fresh config: `OperationalError: no such table: daemon_registry`

> Draft. Not filed yet. A maintainer acknowledgement comes before any fix PR.

## Affected version and environment

- `openminion==0.1.24` from PyPI (tag `v0.1.24`), installed with no extras in a fresh uv venv
- Python 3.12.13, macOS (Darwin arm64)
- A brand-new home root and data root; the only prior command is `config init --provider echo`

## Reproduction

```sh
H=$(mktemp -d); D=$(mktemp -d)
openminion --home-root "$H" --data-root "$D" --no-interactive --no-update-check config init --provider echo
openminion --home-root "$H" --data-root "$D" --no-interactive --no-update-check agent list; echo "exit=$?"
```

Running `status readiness` first (exit 0) does not change the result.

## Expected

`agent list` prints the configured agent (`openminion`) and exits 0, or explains that the daemon has not been started yet.

## Actual

```
openminion: internal error: OperationalError: no such table: daemon_registry (rerun with --verbosity verbose for a traceback)
exit=1
```

`--verbosity verbose` before the subcommand printed the same single line (no traceback) in our run.
`agent inspect --agent-id openminion --json` on the same home also exits 1 and prints:

```
{"error":{"code":"INTERNAL_ERROR","hint":"rerun with --verbosity verbose for a traceback","message":"OperationalError: no such table: daemon_registry"},"ok":false}
```

## Impact

A new user's first look at their agents fails with an internal error that names a database table, not the missing step.
`README.md:95` at v0.1.24 points readers at `openminion agent inspect --agent-id default --json`. On a fresh config the
agent id is `openminion`; `default` is not a configured agent id on a fresh config (only `openminion` is configured).

## Logs (secrets removed)

The `agent list` output and the `agent inspect` JSON above are the full logs. Tracker search on 2026-11-27: `daemon_registry` found no issue;
`agent list` found #393, #495, #239, none about this error.
