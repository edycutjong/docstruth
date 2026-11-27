# Security policy

docstruth is a read-only checker: it reads documentation, runs deterministic checks against an installed `openminion`
release, and writes verdict files. It holds no secrets and needs no key for the replay path (`./reproduce.sh --replay`).

## Reporting a vulnerability

Open a private security advisory on this repository (Security tab, "Report a vulnerability"). Please do not file public
issues for anything that exposes a credential or lets a crafted document run code.

## Scope notes

- Provider keys are read from the environment at run time and are never written to `out/` or `evidence/`.
- `gitleaks` and `pip-audit` run in CI (see `.github/workflows/ci.yml`); Dependabot watches pip and Actions weekly.
- Known, accepted: `pip-audit` reports open CVEs in `pillow 12.3.0` (fixed in 13.0.0). It is a transitive dependency of
  `openminion==0.1.24`, which pins `pillow<13`, so we cannot upgrade it. docstruth never opens or decodes images. CI
  audits every other pinned package and excludes pillow explicitly rather than hiding it. Re-check when openminion lifts the cap.
