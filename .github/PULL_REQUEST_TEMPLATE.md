## Summary

<!-- What changes and why. -->

## Checklist

- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `uv run pytest -q` passes (no key, no network beyond the pinned docs clone)
- [ ] `./reproduce.sh --replay` exits 0 and leaves `evidence/` untouched
- [ ] A model never sets a verdict: verdicts still come from deterministic checkers
- [ ] Every number added to README.md or docs/ is in `evidence/` and tagged with the openminion version it was measured on
- [ ] `python3 scripts/check_site.py` passes if docs/ or a root Markdown file changed
- [ ] The commit subject is conventional (`feat:`, `fix:`, `docs:`, `ci:`, `chore:`, ...), since releases are cut from it

## Related issues

<!-- Closes # -->
