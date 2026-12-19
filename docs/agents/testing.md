# Frontend testing

The frontend standard is a smoke test driven by the `playwright-cli` skill that
is already installed in this workspace. There is no `@playwright/test` suite:
the CLI can assert against the live app without adding a dependency or a test
runner.

Run it after any change to `frontend/`, auth routes, the chat stream, or the
`/admin` gate, and before opening a pull request.

## Prerequisites

- The local stack is up (`./scripts/stack-up.sh`) and Supabase local is running.
  See the root `README.md`.
- The database has every migration applied. `./scripts/migrations.sh` names the
  pending ones and exits non-zero; `--apply` applies them. Rebuilding the
  compose containers does not change the schema, so run the check after a pull.
  The smoke test runs it first.
- `playwright-cli` is on `PATH` (`playwright-cli --version`).
- Use only the local URL. The script creates a disposable account, so it must
  never target production.

## Run

```bash
./scripts/frontend-smoke.sh
```

Override the target with `BASE_URL` (default `http://localhost:3000`):

```bash
BASE_URL=http://localhost:3001 ./scripts/frontend-smoke.sh
```

The script prints one `PASS` line per check and exits non-zero on the first
failure. On failure it saves a screenshot to `.playwright-cli/` and leaves the
browser session `frontend-smoke` open for inspection:

```bash
playwright-cli -s=frontend-smoke snapshot
playwright-cli -s=frontend-smoke console
playwright-cli -s=frontend-smoke close
```

## What it covers

| Check | Why it matters |
|---|---|
| Every migration is applied | A database behind its migrations looks healthy from the outside |
| `GET /api/health` is `ok` | The frontend proxy and backend are alive |
| `/` redirects a logged-out visitor to `/login` | Session bootstrap works |
| `/tentang` renders | Public page is reachable |
| Wrong password shows the alert and stays on `/login` | Auth errors surface |
| Signup creates a session and lands on `/chat` | The main entry path works |
| `/api/me` is authenticated by the cookie | The HttpOnly session is wired |
| Chat header renders | The authenticated shell loads |
| Out-of-scope question is refused | SSE stream and scope guard work without the LLM |
| Mobile (390×844) keeps the composer and menu | Narrow layout still usable |
| Logout returns to `/login` | Session teardown works |
| Logged-out `/admin` redirects to `/login` | Middleware protects the route |

The out-of-scope case is deliberately deterministic: `engine.prepare` refuses
before calling OmniRoute, so this check does not need a model provider.

## Admin checklist (manual)

Upload, preview, and publish need an Analyst account and a PDF fixture, so they
stay a manual checklist. Run it only on local or a disposable environment.

1. Sign in with an email listed in `ANALYST_EMAILS`.
2. Open `/admin`; the product list loads and `Panel analis` is visible in the
   profile panel.
3. Upload a PDF under `Unggah versi baru`; a draft appears.
4. Run `Pratinjau`; the gate passes and lists the expected chunks.
5. `Publikasikan`; the version becomes published.
6. `GET /api/catalog` includes the product without a backend restart.
7. No new browser console errors.

Password and fixture are not committed. Do not run this checklist against
production.

## Selectors

Use semantic locators in committed scripts:

- `getByLabel('Email')`, `getByRole('button', { name: 'Masuk' })`,
  `getByLabel('Tulis pertanyaan')`.
- Never commit snapshot refs (`e12`); they change on every render.
- Add `data-testid` only when an element has no accessible name. The current UI
  does not need any.

## Evidence

- The `PASS`/`FAIL` output is enough for a pull request.
- Screenshots stay in `.playwright-cli/`, which is gitignored because it can
  contain session cookies.
- Attach a screenshot to the pull request only for a UI change or a bug report.

## CI

CI does not run this script yet. It needs Supabase local, a browser, and a
running stack. Keep it a manual pre-PR step until those are available in CI.
