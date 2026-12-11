# `openminion agent list` exits 1 on a fresh config: `OperationalError: no such table: daemon_registry`

> Filed 2026-12-12 as https://github.com/openminion/openminion/issues/1103. A maintainer acknowledgement comes before any fix PR.

## Affected version and environment

- `openminion==0.1.26` from PyPI (also reproduced on `0.1.24`), installed with no extras into a fresh uv venv
- Python 3.12.13, macOS (Darwin arm64)
- A brand-new home root and data root; the only prior command is `config init --provider echo`
- Source reading below is against `main` at `737d4797`

## Reproduction

```sh
H=$(mktemp -d); D=$H/data
openminion --home-root "$H" --data-root "$D" --no-interactive --no-update-check config init --provider echo
openminion --home-root "$H" --data-root "$D" --no-interactive --no-update-check agent list; echo "exit=$?"
openminion --home-root "$H" --data-root "$D" --no-interactive --no-update-check agent inspect --agent-id openminion --json; echo "exit=$?"
```

## Expected

`agent list` prints an empty table (no daemon has registered yet) and exits 0; `agent inspect` reports the configured agent or a "not registered" error.

## Actual

```
openminion: internal error: OperationalError: no such table: daemon_registry (rerun with --verbosity verbose for a traceback)
exit=1
```

```
{"error":{"code":"INTERNAL_ERROR","hint":"rerun with --verbosity verbose for a traceback","message":"OperationalError: no such table: daemon_registry"},"ok":false}
exit=1
```

## Impact

A new user's first look at their agents fails with an internal error that names a database table instead of the missing step. `README.md:95` (v0.1.26) points readers at `openminion agent inspect --agent-id default --json`; on a fresh config that command hits the same error (and the configured agent id is `openminion`, not `default`).

## Root cause

`run_agent_operator` (`src/openminion/cli/commands/agent/control.py`) builds `AgentRegistryStore(storage_path)` and queries it directly. `AgentRegistryStore` never runs the storage migrations, and `daemon_registry` is only created by `migrate_database()` (`modules/storage/runtime/migrations.py`). The other CLI paths reach the database through the storage context, which migrates first, so the table exists only after some other command has opened storage that way.

Check: on the fresh config above, running `migrate_database("$D/state/openminion.db")` once makes `agent list` print the empty table and exit 0.

## Proposed fix (happy to open a PR once you confirm it's in scope)

Run the (idempotent, ledger-tracked) migrations when the store is opened, so every `agent` subcommand works on a fresh database:

```diff
--- a/src/openminion/modules/storage/runtime/registry_store.py
+++ b/src/openminion/modules/storage/runtime/registry_store.py
@@
 from openminion.base.time import utc_now_iso as _now_iso
+from .migrations import migrate_database
 from .sqlite import connect_database
@@
     def __init__(self, database_path: str) -> None:
         self._path = database_path
+        # `agent ls/status/spawn/stop` open the store directly, so a fresh config has no
+        # daemon_registry table yet; migrations are idempotent (ledger-tracked).
+        migrate_database(database_path)
```

With a regression test (`tests/test_agent_commands.py`: a fresh DB, `AgentRegistryStore(...).list_agents() == []`). That test fails on `main` and passes with the change, the existing tests that reference the registry (5 files, 44 passed / 38 skipped) still pass, ruff reports no new findings on the touched files, and the end-to-end commands above exit 0.

## Logs

The outputs above are the full logs (`--verbosity verbose` before the subcommand printed the same single line, no traceback). Tracker search on 2026-12-11: `daemon_registry` returns no issue; `agent list` returns #393, #495, #239, none about this error.
