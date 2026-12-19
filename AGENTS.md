## Agent skills

### Issue tracker

Issues and specs live as markdown files under `.scratch/<feature>/` in this repo. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Branching

Start every change by creating a branch from the latest `develop` (`git fetch origin && git switch -c feat/<slug> origin/develop`). Open every pull request against `develop`; only a release pull request (`develop` → `main`) targets `main`. See `docs/agents/branching.md`.

### Local stack

`./scripts/stack-up.sh` applies pending migrations, then builds and starts the compose services. Rebuilding containers leaves the schema untouched, so run `./scripts/migrations.sh` after a pull. See `README.md`.

### Frontend smoke

After frontend, auth, or chat changes, run `./scripts/frontend-smoke.sh` against the local stack. It uses the installed `playwright-cli` skill. See `docs/agents/testing.md`.
