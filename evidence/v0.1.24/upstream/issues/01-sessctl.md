# Docs vs release: `sessctl`

Drafted by docstruth; a human reviews and files it. Stamp: proposer=file · claims-file

**Affected version + environment:** openminion 0.1.24 (PyPI, base install, no extras), docs at v0.1.24.

**Reproduction steps:**
```sh
sessctl --help
```

**Expected** (the doc names this command at `docs/runtime-surfaces.md:152 at v0.1.24`; the check is that `--help` exits 0): exit 0

**Actual:** exit 1: ModuleNotFoundError: No module named 'web3'

**Impact:** the doc sentence does not hold on the shipped release; readers following it hit the actual behaviour above.

**Logs (secrets removed):**
```
$ sessctl --help  # exit 1
Traceback (most recent call last):
  File "$VENV/bin/sessctl", line 4, in <module>
    from openminion.modules.session.cli import main
  File "$VENV/lib/python3.12/site-packages/openminion/modules/session/cli.py", line 32, in <module>
    from openminion.tools.blockchain.preparations import purge_blockchain_session_records
  File "$VENV/lib/python3.12/site-packages/openminion/tools/blockchain/__init__.py", line 1, in <module>
    from .registrar import REGISTRAR
  File "$VENV/lib/python3.12/site-packages/openminion/tools/blockchain/registrar.py", line 27, in <module>
    from .plugin import (
  File "$VENV/lib/python3.12/site-packages/openminion/tools/blockchain/plugin.py", line 17, in <module>
    from .resolution import resolve_contract
  File "$VENV/lib/python3.12/site-packages/openminion/tools/blockchain/resolution.py", line 10, in <module>
    from web3 import Web3
ModuleNotFoundError: No module named 'web3'

```

Claim alignment:

| Public claim | Current shipped surface | Proof location | Status |
|---|---|---|---|
| `sessctl` | exit 1: ModuleNotFoundError: No module named 'web3' (openminion 0.1.24) | docs/runtime-surfaces.md:152 at v0.1.24 | INVALID (surface) |
