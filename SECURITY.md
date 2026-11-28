# Security policy

docstruth is a read-only checker: it reads documentation, runs deterministic checks against an installed `openminion`
release, and writes verdict files. It holds no secrets and needs no key for the replay path (`./reproduce.sh --replay`).

## Reporting a vulnerability

Open a private security advisory on this repository (Security tab, "Report a vulnerability", or
https://github.com/edycutjong/docstruth/security/advisories/new), or email edy.cu@live.com. Please do not file public
issues for anything that exposes a credential or lets a crafted document run code. Expect an acknowledgement within
48 hours.

## Supported versions

| Version | Supported |
|---|---|
| latest release and `main` | yes |
| older tags | no: fixes land on `main` and ship in the next release |

## Scope notes

- Provider keys are read from the environment at run time and are never written to `out/` or `evidence/`.
- Automated checks (`.github/workflows/`): `security.yml` runs gitleaks over every commit, pip-audit over the locked
  dependency set and dependency review on pull requests, on every push and weekly; `codeql.yml` runs CodeQL on the Python
  code and on the workflows themselves. Dependabot proposes grouped weekly updates for Python packages and Actions;
  `openminion` is excluded from version updates because the pinned release is the thing being measured.
- Workflows run with read-only tokens by default; only `release.yml` may write (tags and releases).
- Known, accepted: `pip-audit` reports open CVEs in `pillow 12.3.0` (fixed in 13.0.0). It is a transitive dependency of
  `openminion==0.1.24`, which pins `pillow<13`, so we cannot upgrade it. docstruth never opens or decodes images. CI
  audits every other pinned package and excludes pillow explicitly rather than hiding it. Re-check when openminion lifts the cap.
