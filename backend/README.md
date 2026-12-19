# Backend — retrieval

Corpus chunking, embeddings, pgvector, BM25, hybrid fusion.

## From a fresh clone

Run from the repository root:

```bash
cp .env.example .env          # fill OMNIROUTE_KEY, SUPABASE_SERVICE_KEY, SUPABASE_ANON_KEY
npx supabase start            # local Postgres + GoTrue; prints URLs and keys
npx supabase db reset         # apply supabase/migrations
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build  # backend + frontend on APP_PORT (default 3001)
curl localhost:3001/api/health
```

The first backend start downloads the embedding model and seeds the products.
Set `ANALYST_EMAILS` before starting; `../docs/auth.md` covers the grant
lifecycle.
`/api/health` returns 503 until the datastore is reachable and names the state
(`ok`, `unconfigured`, `unreachable`) plus the published product count.

## Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The default embedding model is `intfloat/multilingual-e5-base` (~280 MB, CPU-friendly,
768 dimensions). It is downloaded on first use and cached by Hugging Face.

## Supabase

Copy `.env.example` to `.env` and fill the Supabase values:

| Variable | What it is |
|---|---|
| `SUPABASE_URL` | `http://127.0.0.1:54321` for the local stack; the project URL in production. |
| `SUPABASE_SERVICE_KEY` | `service_role` key. **Server-side only** — never expose it to the browser or a `NEXT_PUBLIC_*` variable. |
| `SUPABASE_JWKS_URL` | Optional. Empty derives `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`. |
| `SUPABASE_ANON_KEY` | Publishable/anon key used by the Next app. |
| `ANALYST_EMAILS` | Comma-separated emails treated as Analysts, checked on every admin request. Mirrored into `reserved_analyst_emails` so public sign-up cannot claim them. See `../docs/auth.md`. |

Start the stack and apply the migrations in `supabase/migrations/`:

```bash
npx supabase start
npx supabase db reset       # local: applies migrations, then seed.sql (wipes data)
npx supabase db push        # linked cloud project: applies new migrations
npx supabase status         # URLs and keys for .env
```

`db reset` wipes local data. Re-seed the products afterwards with
`(cd backend && python scripts/seed_products.py)` (the API also seeds missing
baked Products and rebuilds incomplete ones at startup).

Email confirmation is disabled in `supabase/config.toml`
(`[auth.email] enable_confirmations = false`), so sign-up works without SMTP.

## Local dev without Docker

```bash
cp .env.example .env          # fill OMNIROUTE_KEY and the Supabase values
npx supabase start
npx supabase db reset         # local only; wipes data
```

```bash
# Terminal 1 — API (loads the root .env itself)
cd backend
.venv/bin/python main.py

# Terminal 2 — Next reads frontend/.env* or the exported vars, never the root .env
cd frontend
set -a; . ../.env; set +a
unset SUPABASE_SERVICE_KEY
BACKEND_URL=http://127.0.0.1:8000 npm run dev -- -p 3000
```

Ports: app `:3000`, API `:8000`, Supabase `:54321`, Studio `:54323`. Docker
Compose maps the app to `APP_PORT` (default `3001`); this section uses `3000`.
If a port is taken, find and stop the listener before starting:

```bash
lsof -nP -iTCP:3000 -iTCP:8000 -sTCP:LISTEN
kill <PID>
```

Check the stack with `curl localhost:3000/api/health`; it should return 200 with
`"datastore":"ok"`.

## Seed the database

Start the local Supabase stack, set `SUPABASE_SERVICE_KEY`, then:

```bash
python scripts/seed_products.py
```

Chunks and embeddings live in Postgres (pgvector). The BM25 index is rebuilt
in-process from `chunks` at startup. The served catalog comes from the
`products` table; `content/catalog.yaml` is seed input only. The seed is
idempotent: it skips slugs that already exist, so reset the database before
re-seeding changed content.

## Migrate users

The old SQLite `data/app.db` (tiny SQLite file, not part of the image) holds
pre-Supabase accounts. Once the stack is up and `SUPABASE_SERVICE_KEY` is set:

```bash
python scripts/migrate_users.py            # defaults to ../data/app.db
python scripts/migrate_users.py --db path/to/app.db
```

It creates each auth user with the old Argon2 `password_hash` and
`email_confirm: true`, then inserts that user's `user_products` keyed by the new
auth id. Safe to re-run: accounts are matched by email and holdings by
`(user_id, slug)`. Password hashes are never printed. `data/` is in
`.dockerignore` and the backend image copies only `backend/` and `content/`, so
the SQLite file never ships. GoTrue keeps the old Argon2 hash unchanged, so the
first sign-in after the import uses the old password.

Any failed import makes the command exit non-zero: do not cut over. Before
cutover, prove an old password still signs in through local GoTrue (simulation
on a copy, synthetic user removed afterwards). This also needs
`SUPABASE_ANON_KEY`, because it signs in like a user:

```bash
python scripts/verify_argon2_import.py --db path/to/app.db
```

Keep `data/app.db` until every account is verified. Follow
`docs/cutover-runbook.md` for the downtime order and cleanup.

## Query

```bash
python scripts/search.py "berapa biaya administrasi Tabungan Nusantara Prima"
python scripts/search.py "apa bedanya Tabungan Nusantara dan Prima" --category tabungan
python scripts/search.py "apakah Tabungan Klasik masih bisa dibuka" --json
python scripts/search.py "syarat KPR" --product kpr-nusantara-bunga-tetap
```

The output shows the retrieval gate (`PASS`/`FAIL`), the best dense similarity, and
each chunk's dense, BM25, and fused (RRF) contributions.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover the content contract only and need no model download.

## Eval

```bash
python scripts/run_eval.py          # exits 1 if below the bars
python scripts/run_eval.py --no-fail
```

Runs the 42-case set in `eval/cases.yaml`: scope rules, retrieval recall@5, and
refusal accuracy. Citation correctness and faithfulness are deferred to the
generation step. See `eval/README.md`.

To record the gate result for every baked Product's stored eval cases at the
configured `MIN_DENSE_SIM`, run:

```bash
python scripts/measure_gate.py   # exits 1 on any failure, missing Product, or no cases
```

It writes `eval/results/gate-<stamp>.json`. Baked content has no page
citations, so this measures retrieval only; a full republish also needs the
content contract to pass.

## How retrieval works

1. **Metadata pre-filter** — `slug`, `category`, `status`, `code`, `product`.
2. **Dense** — top 20 by cosine similarity.
3. **BM25** — top 20 by lexical score over `product + section + body`.
4. **Fusion** — reciprocal rank fusion (`k=60`), union of both lists.
5. **Product boost** — chunks of a product whose full name appears in the query get
   an RRF bonus. Longest name wins, so "Tabungan Nusantara Prima" does not also
   count as "Tabungan Nusantara".
6. **Comparison mode** — when two or more full product names appear, each product's
   top chunks are interleaved at the head. Section preference is keyword-driven
   (fee words → Biaya, requirement words → Syarat & Ketentuan, otherwise
   Fitur + Biaya).
7. **Gate** — pass if the best dense similarity ≥ `MIN_DENSE_SIM`.

## Environment

| Variable | Default |
|---|---|
| `CONTENT_DIR` | `content/` |
| `EMBEDDING_MODEL` | `intfloat/multilingual-e5-base` |
| `EMBEDDING_DEVICE` | `cpu` (MPS crashes on this macOS/torch build; CPU is deterministic) |
| `RETRIEVAL_TOP_K` | `8` |
| `DENSE_CANDIDATES` | `20` |
| `BM25_CANDIDATES` | `20` |
| `RRF_K` | `60` |
| `MIN_DENSE_SIM` | `0.80` (coarse gate; account-specific intent needs a rule layer) |
| `PRODUCT_BOOST` | `0.35` (RRF boost for chunks of a product named in the query) |
| `COMPARISON_PER_PRODUCT` | `2` (when ≥2 products are named, each contributes this many chunks to the head) |

`MIN_DENSE_SIM` is a coarse filter, not the whole defence. A probe of 8 in-scope and
8 out-of-scope questions showed in-scope similarities from 0.875 to 0.933, while
account-specific out-of-scope questions reached 0.865 ("berapa limit kartu kredit
saya"). No threshold separates those cleanly, so account/transaction/advice intent
needs a deterministic rule layer before retrieval. The 0.80 default only rejects
clearly unrelated queries.
