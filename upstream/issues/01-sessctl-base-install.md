# `sessctl --help` crashes on a base install: `ModuleNotFoundError: No module named 'web3'`

> Draft. Not filed yet. A maintainer acknowledgement comes before any fix PR.

The base install puts `sessctl` on `PATH` (it is a console-script entry point of the `openminion` distribution), but importing it needs
`web3`, which `openminion` declares only under extras (`blockchain`, `dev`). It fails the same way on 0.1.21 (`evidence/recheck-0.1.21.txt`
in the docstruth repo, where the line is `docs/runtime-surfaces.md:137`).

## Affected version and environment

- `openminion==0.1.24` from PyPI (tag `v0.1.24`, commit `a520884`), installed with no extras:
  `uv venv -p 3.12 venv && VIRTUAL_ENV=venv uv pip install openminion==0.1.24`
- Python 3.12.13, macOS (Darwin arm64)
- `web3` is not installed. It only comes with the `blockchain` extra (`pyproject.toml`: `blockchain = ["web3>=7,<8"]`).

## Reproduction

```bash
uv venv -p 3.12 /tmp/om && VIRTUAL_ENV=/tmp/om uv pip install openminion==0.1.24
/tmp/om/bin/sessctl --help; echo "exit=$?"
```

## Expected behavior

`sessctl --help` prints usage and exits 0, like the other 19 items (21 binaries) listed in
`docs/runtime-surfaces.md` §4 "Companion operator CLIs". `sessctl` is item 10 on that list, and the doc names no extra for it.

## Actual behavior

Exit code 1, before argparse runs:

```
Traceback (most recent call last):
  File ".../bin/sessctl", line 4, in <module>
    from openminion.modules.session.cli import main
  File ".../openminion/modules/session/cli.py", line 32, in <module>
    from openminion.tools.blockchain.preparations import purge_blockchain_session_records
  File ".../openminion/tools/blockchain/__init__.py", line 1, in <module>
    from .registrar import REGISTRAR
  File ".../openminion/tools/blockchain/registrar.py", line 27, in <module>
    from .plugin import (
  File ".../openminion/tools/blockchain/plugin.py", line 17, in <module>
    from .resolution import resolve_contract
  File ".../openminion/tools/blockchain/resolution.py", line 10, in <module>
    from web3 import Web3
ModuleNotFoundError: No module named 'web3'
```

On the same base install, `--help` exits 0 for `telemetryctl`, `opsctl`, `openminiond`, `openminion-tool`, `identityctl`,
`openminion-controlplane`, `runtimectl`, `brainctl`, `memctl`, `contextctl`, `ctxctl`, `agentregctl`, `artifactctl`,
`openminion-controlplane-telegram`, `openminion-controlplane-slack`, `skill`, `skillctl`, `a2actl`, `rlmctl`, `retrievectl`
and `policyctl`.

## Cause

`src/openminion/modules/session/cli.py:32` imports `purge_blockchain_session_records` at module level. The function is
used only in `_handle_retention_command` (`cli.py:764`). The function itself does not need `web3`
(`tools/blockchain/preparations.py:60-69` only removes a directory), but importing it runs `tools/blockchain/__init__.py`,
which imports the registrar and `web3`.

Only this one import blocks the CLI. With that module stubbed in `sys.modules`, `main(["--help"])` prints usage and exits 0
on the same base install:

```python
import sys, types

m = types.ModuleType("openminion.tools.blockchain.preparations")
m.purge_blockchain_session_records = lambda *a, **k: None
sys.modules["openminion.tools.blockchain.preparations"] = m
from openminion.modules.session.cli import main

main(["--help"])  # SystemExit(0), usage printed
```

## Impact

Every `sessctl` subcommand fails on a default `pip install openminion`, not only the retention commands that use the
blockchain purge hook. An operator following `docs/runtime-surfaces.md` gets a traceback instead of the session tool.

## Proposed fixes (for the maintainers to choose after acknowledgement)

1. **Lazy import.** Move the import into `_handle_retention_command` and turn a missing `web3` into a clear error only on
   the commands that need it, e.g. `retention-* requires the blockchain extra: pip install "openminion[blockchain]"`.
   All other subcommands then work on a base install. (Because the package `__init__` imports `web3`, the retention
   commands keep needing the extra unless option 3 is also taken.)
2. **Doc line.** If `sessctl` is meant to need the extra, say so in `docs/runtime-surfaces.md` §4 next to item 10 and in
   the install docs.
3. **Move the purge helper.** `purge_blockchain_session_records` uses no `web3`; moving it (or a re-export) to a module
   outside `openminion.tools.blockchain` lets the retention commands run on a base install too.

A regression test could run `sessctl --help` in an environment without `web3` and assert exit 0.

## Logs

Full output above. No secrets involved.
