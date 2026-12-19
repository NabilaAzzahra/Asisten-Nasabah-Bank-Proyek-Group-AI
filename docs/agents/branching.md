# Branching

`main` is the stable version. `develop` is the integration branch for work that
still needs testing.

- Start every change from the latest `develop`:
  `git fetch origin && git switch -c feat/<slug> origin/develop`. Name the
  branch for its kind: `feat/<slug>`, `fix/<slug>`, `docs/<slug>`.
- Open every pull request against `develop`. Keep work that would have been
  stacked on one branch, or wait for the lower pull request to merge first.
- The only pull request allowed to target `main` is a release:
  `develop` → `main`.
- `main` only receives release merges from `develop`.
- Do not push directly to `main` or `develop`; both move through pull requests.
- CI fails a pull request whose base is not `develop` (or a release from
  `develop`). CI must be green before a pull request merges.
