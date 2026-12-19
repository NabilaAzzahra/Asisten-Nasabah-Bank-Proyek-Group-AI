# Authentication

Credentials live in Supabase Auth (GoTrue). The Next app never stores or reads
them itself; it uses `@supabase/ssr` with a server client bound to the request.

## Flow

1. `/auth/signup` and `/auth/login` are Next route handlers. They call
   `supabase.auth.signUp` / `signInWithPassword` and return only `{ ok: true }`.
2. The session is written to cookies by `@supabase/ssr`. `src/lib/supabase.ts`
   forces `httpOnly: true` on every cookie, so client JavaScript cannot read the
   access or refresh token. `document.cookie` contains no token.
3. `middleware.ts` calls `supabase.auth.getUser()` on each request, refreshing an
   expired access token and rotating the cookies before the page renders.
4. `/api/[...path]` reads the session server-side and forwards
   `Authorization: Bearer <access token>` to the FastAPI backend. Any
   client-supplied `Authorization` header is dropped, and browser cookies are
   not forwarded. Refreshed cookies are copied onto the proxied response.
5. `/auth/logout` calls `supabase.auth.signOut()` and clears the cookies.

The backend verifies the Bearer token against Supabase JWKS: keys are cached by
`kid` and refetched when an unknown `kid` appears. It checks the signature, `exp`
and `aud`, then reads `sub` and `email` from the token. Analyst access is decided
from configuration, not from auth metadata: `ANALYST_EMAILS` is loaded at
startup and `require_analyst` compares the verified email against it on every
admin request, and `/api/me` returns the same computed role to the frontend. `iss` is not checked because the
same project is reachable at several hosts. The legacy `/api/auth/*` endpoints,
sessions table and password hashing are deleted.

At startup the backend mirrors `ANALYST_EMAILS` into the
`reserved_analyst_emails` table. A Before User Created hook rejects public
sign-up for those addresses, so nobody can claim a configured Analyst email
before an administrator creates the account through the admin API.

## Email confirmation

Email confirmation is disabled, so sign-up returns a session immediately. This
is set in `supabase/config.toml`:

```toml
[auth.email]
enable_confirmations = false
```

For a hosted project, set the same option in the Supabase dashboard under
Authentication → Providers → Email (disable "Confirm email"). Password reset and
other email flows are out of scope (see the data-pipeline spec).

## Configuration

The frontend reads these at request time:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Supabase API URL. Local default: `http://127.0.0.1:54321`. |
| `SUPABASE_ANON_KEY` | Browser-safe anon key. Required; the server client throws without it. |
| `SUPABASE_URL_INTERNAL` | Compose-only URL the frontend container uses to reach Supabase. Defaults to `http://host.docker.internal:54321`. |

The backend reads:

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Supabase API URL. |
| `SUPABASE_SERVICE_KEY` | Server-only key for Postgres tables and the admin API. |
| `SUPABASE_JWKS_URL` | JWKS endpoint; defaults to `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`. |
| `ANALYST_EMAILS` | Comma-separated emails treated as Analysts. Checked against the verified token email on every admin request and mirrored into `reserved_analyst_emails` for the sign-up hook. |

For local development, run `npx supabase start` and copy `anon key` from its
output (or `npx supabase status`) into the environment. In Docker Compose the
frontend reaches the host stack through `SUPABASE_URL_INTERNAL`, which defaults
to `http://host.docker.internal:54321`.

## Analyst role

Access is computed from the verified token email on every request; the backend
never writes a role into `app_metadata`. `/api/me` returns `role: "analyst"` for
a listed address, and `src/app/admin/page.tsx` checks that value before loading
the admin screens.

To add an Analyst:

1. Add the address to `ANALYST_EMAILS` and reload the backend with the new
   environment (recreate the container, not `docker restart` — the value is read
   at startup and mirrored into `reserved_analyst_emails`).
2. Create the account through Authentication → Users → Add user (auto-confirm)
   in the dashboard, or the admin API. Public `/signup` is rejected for listed
   addresses, and the backend logs `ANALYST_EMAILS lists <email> but no account
   exists` until the account is created.
3. Sign in. Every login lands on `/chat`; analysts open `/admin` explicitly.

Removing an address from `ANALYST_EMAILS` and reloading the backend revokes
access on the next request. An `app_metadata.role` left over from older
deployments is ignored; clear it in Supabase Auth only to keep the metadata tidy.
