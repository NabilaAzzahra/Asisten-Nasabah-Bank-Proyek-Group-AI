# Cutover runbook: SQLite to Supabase

Use this for the one-time move from the legacy SQLite `data/app.db` to the
Supabase stack. The legacy database is the only copy of existing passwords and
holdings; keep it until the end of this runbook.

## Before you start

- Freeze writes to the legacy app (stop it or put it in maintenance mode).
- Copy the legacy database somewhere safe. If `app.db-wal` or `app.db-shm`
  exist, copy them next to it too, because the WAL file can hold committed
  changes that are not in `app.db` yet. Run the proof against a copy, never the
  original.
- Have `SUPABASE_SERVICE_KEY` and `SUPABASE_ANON_KEY` for the target project.
  The proof needs the anon key so it signs in the same way a user does.
- Set `ANALYST_EMAILS` before the backend starts. It is a comma-separated list;
  startup syncs the signup blocklist and fails closed if it cannot.
- Disable email confirmation:
  - Local: `supabase/config.toml` has `[auth.email] enable_confirmations = false`.
  - Hosted: Authentication → Providers → Email → disable "Confirm email".
- Pre-create Analyst accounts with the admin API before those people sign in.
  The signup hook blocks self-signup for emails in `ANALYST_EMAILS`.

## Prove the Argon2 import first

Run this before the downtime window, against the local (or a staging) stack and
a copy of the legacy DB. It is a rehearsal: it never imports real accounts and
never touches the database you will cut over from.

```bash
cd backend
python scripts/verify_argon2_import.py --db /secure/app.db
```

It creates a synthetic user with a known password and the legacy Argon2
parameters, migrates it through the real `migrate_users` path, signs in through
GoTrue with the anon key, checks the imported holding, and removes the synthetic
user. A non-zero exit blocks cutover.

This proves the import path in isolation. The real cutover is still verified
from the migration counts and the real sign-in in the downtime steps below.

## Downtime order

1. Stop the legacy app so no new accounts or holdings appear.
2. Back up `data/app.db` and keep the copy until step 8.
3. Migrate schema: `npx supabase db push` (linked project) or
   `npx supabase migration up` (local).
4. Seed products: `cd backend && python scripts/seed_products.py`.
   Startup also repairs missing or incomplete baked seeds, but seeding here
   avoids doing the embedding work during the first request.
5. Migrate users and holdings:

   ```bash
   cd backend
   python scripts/migrate_users.py --db /secure/app.db
   ```

   Safe to re-run: accounts match by email and holdings by `(user_id, slug)`.
   On the first run `auth_skipped` must be 0. A skipped account already existed
   in Supabase, so the old password was never imported and that sign-in is not
   proven. Resolve each conflict (delete the pre-created account and re-run, or
   set its password through the admin API) before continuing. A non-zero exit
   means at least one account failed. **Stop.** Fix the cause and re-run; do not
   delete the legacy database.
6. Start the services (backend and frontend) with `ANALYST_EMAILS` set.
7. Verify:
   - `GET /api/health` reports the datastore reachable and the expected
     published product count.
   - The migration printed `failed=0`, `auth_skipped=0`, and a `users` count
     that matches the legacy database.
   - One real user signs in with their old password and `/api/me` returns their
     starter products (additional check, not the only proof).
8. Only after every import succeeded and verification passed, delete
   `data/app.db` and its WAL/SHM files.

## If something fails

- A failed import blocks cutover. Keep the legacy database and re-run
  `migrate_users.py`; it is idempotent.
- The proof script reports the failure and exits non-zero. Do not open the new
  services to users until it passes.
- Password hashes never appear in logs. Do not print or paste them while
  debugging.
