# Contributing

```bash
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run pytest -q            # no network, no key needed
./reproduce.sh --replay     # offline replay of the recorded evidence run
python3 scripts/check_site.py                                         # docs/ site: HTML, links, anchors
uv run python scripts/check_submission_readiness.py --pytest-count    # README numbers grep in evidence/
```

Each command above is one of the workflows in `.github/workflows/` (`ci`, `reproduce`, `site`), so a green local run
means a green pull request. `security` and `codeql` run there too.

- The model proposes claims; deterministic checkers decide verdicts. A change that lets a model set a verdict will not be accepted.
- Every number in the README must be reproducible from `evidence/` and tagged with the `openminion` version it was measured on.
- Keep commits small, with a message saying what changed and why.
- Commit subjects follow [Conventional Commits](https://www.conventionalcommits.org/); `release.yml` derives the version
  from them after `ci` passes on `main`:

  | Subject | Release |
  |---|---|
  | `fix:` `perf:` | patch |
  | `feat:` | minor |
  | `feat!:` or a `BREAKING CHANGE:` footer | major |
  | `docs:` `chore:` `test:` `refactor:` `style:` `ci:` | none |

- Be kind: this project follows the [Code of Conduct](.github/CODE_OF_CONDUCT.md).
