# Code-fix draft for 01-sessctl (two options; the maintainers choose at acknowledgement)

1. Lazy import: move `import web3` into the code path that needs it and raise a clear error there, e.g. `RuntimeError("this command needs: pip install 'openminion[blockchain]'")`, so `--help` starts on a base install.
2. Docs: name the extra next to the command in `docs/runtime-surfaces.md`, e.g. "requires `pip install 'openminion[blockchain]'`".
