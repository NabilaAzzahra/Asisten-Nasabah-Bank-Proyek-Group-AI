# 01: Give every new signup the three starter Products

**What to build:** A person who signs up on the demo lands on `/chat` with the three starter **Products** already held — Tabungan Nusantara, Kartu Kredit Nusantara Gold, and Deposito Berjangka Nusantara 6 Bulan — so the sidebar and the starter questions match what the signup copy promises. Today signup creates the auth user but never creates holdings, so the profile says **Produk Anda (0)**. Provisioning must happen on the server, since the browser only holds the anon key and `user_products` has no RLS policy for inserts.

**Blocked by:** None (can start immediately)

**Status:** done (287aba6)

- [x] After signup, `/api/me` returns exactly the three starter Products and the sidebar shows `Produk Anda (3)`.
- [x] Each held Product is shown with its real name and category, not a placeholder, and each has a distinct masked account number (`•••• NNNN`).
- [x] Held Products keep the starter order, so Tabungan Nusantara is first.
- [x] Starter questions render for the held Products, so a new user can ask something without typing.
- [x] Provisioning is idempotent: signing in again, refreshing, or re-running the provisioning path never duplicates a holding or fails on the existing `(user, slug)` pair.
- [x] A failure to provision is surfaced to the signup request instead of silently landing the user on an empty profile.
- [x] Existing accounts are untouched: no backfill, and a user who already has holdings keeps exactly those.
- [x] `./scripts/frontend-smoke.sh` asserts the three Products after signup, so the regression is caught next run.
- [x] A CI assertion covers provisioning on a fresh user, the legacy flag, and the Analyst skip, so the behaviour cannot regress unnoticed.

## Notes

Supabase exposes no `after_user_created` auth hook, so `after insert on auth.users` is the supported path: the trigger runs inside the signup transaction and a failed insert fails the signup. Starter slugs are hardcoded in the migration and mirror `STARTER_SLUGS` in `backend/app/catalog.py`; only Products that exist and are `active` are inserted. `migrate_users.py` marks its users `legacy: "true"` so a cutover re-run does not add starters to accounts that already have holdings.

Existing accounts created before this fix stay empty; that is deliberate so the change cannot rewrite anyone's profile. If those accounts matter, file a separate backfill ticket.

## Verification

- `cd backend && .venv/bin/python -m unittest discover -s tests`
- `cd frontend && pnpm exec tsc --noEmit && pnpm run build`
- `psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/ci/assertions.sql`
- Manual: sign up on the local stack, then check `/api/me` returns the three slugs; `./scripts/frontend-smoke.sh` asserts the sidebar and masked numbers.
