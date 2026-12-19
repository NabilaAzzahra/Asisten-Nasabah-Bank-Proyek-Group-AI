# BNS Nusa — Asisten RAG Layanan Nasabah (Demo)

> **Demo — seluruh produk dan data bersifat fiktif.** Tidak ada produk, suku
> bunga, biaya, atau entitas di repo ini yang merupakan penawaran nyata dari bank
> mana pun.

Asisten tanya-jawab untuk 15 produk fiktif Bank Nusantara Mandiri (BNS).
Jawaban diambil dari korpus produk (bukan dari pengetahuan umum model), memakai
retrieval hybrid (pgvector + BM25), aturan penolakan untuk pertanyaan di luar
cakupan, dan sitasi ke chunk sumber.

Demo: <https://bns-nusa.benji.ai.id/>

## Fitur

- Chat streaming (SSE) dengan sitasi sumber.
- Katalog produk yang dibaca dari database, bukan dari file markdown.
- Panel `/admin` untuk Analyst: unggah PDF, susun draf lima section, preview,
  publish, dan rollback.
- Publish gate: kontrak konten + eval retrieval harus lulus sebelum versi baru
  disajikan.
- Penolakan deterministik untuk pertanyaan tentang data akun, transaksi, nasihat,
  keluhan, status pengajuan, dan topik di luar korpus.
- Auth Supabase dengan cookie `HttpOnly`; browser tidak pernah memegang token.

## Arsitektur

```text
Browser
  │ HTTPS (Cloudflare Tunnel di VPS)
  ▼
Next.js (port 3000) ── /api/* ──► FastAPI (port 8000)
  │                                  │
  │ Supabase Auth                    ├─ Supabase Postgres + pgvector
  ▼                                  │  (produk, versi, chunk, embedding, eval)
Supabase Auth                        ├─ Supabase Storage (bucket privat `documents`)
                                     └─ OmniRoute (OpenAI-compatible) → LLM
```

- Browser hanya berbicara ke Next.js. Route handler `/api/[...path]` membaca sesi
  Supabase di server, lalu meneruskan request ke FastAPI dengan Bearer token.
- `SUPABASE_SERVICE_KEY` hanya dipakai backend. Jangan pernah memasukkannya ke
  variabel `NEXT_PUBLIC_*` atau mengirimkannya ke browser.
- Korpus yang disajikan adalah tabel `products`/`product_versions`. File di
  `content/` hanya input seed dan contoh kontrak.

## Struktur repo

| Path | Isi |
|---|---|
| `backend/` | FastAPI, retrieval, publish gate, skrip seed/eval |
| `frontend/` | Next.js 14 (App Router), panel chat dan admin |
| `content/` | 15 produk markdown + `catalog.yaml` sebagai seed |
| `supabase/` | Migrasi SQL, konfigurasi lokal, bucket `documents` |
| `eval/` | 42 kasus evaluasi retrieval/refusal |
| `docs/` | Auth, domain, ADR, runbook cutover |
| `docker-compose.yml` | Backend + frontend untuk lokal dan VPS |
| `docker-compose.local.yml` | Override build lokal; Portainer tidak memakainya |

## Prasyarat

- Docker Engine/Desktop + Docker Compose v2.
- Node.js 22 + pnpm `12.23.0` (hanya untuk pengembangan frontend native).
- Python 3.11+ (hanya untuk pengembangan backend native).
- Git.
- Untuk deploy: akun Supabase Cloud, gateway OmniRoute + API key, Portainer, dan
  Cloudflare Tunnel.

## Menjalankan di lokal

### Opsi A — Docker Compose (disarankan)

Semua service berjalan di Docker; Supabase tetap stack lokal dari CLI.

1. Salin environment dan isi nilai yang kosong:

   ```bash
   cp .env.example .env
   ```

2. Nyalakan Supabase lokal (butuh Docker; first run mengunduh image):

   ```bash
   npx supabase start
   npx supabase status
   ```

   Salin `API URL`, `anon key`, dan `service_role key` dari output ke `.env`:

   ```dotenv
   SUPABASE_URL=http://127.0.0.1:54321
   SUPABASE_URL_INTERNAL=http://host.docker.internal:54321
   SUPABASE_ANON_KEY=<anon key>
   SUPABASE_SERVICE_KEY=<service_role key>
   ANALYST_EMAILS=analis@example.com
   OMNIROUTE_URL=http://host.docker.internal:20128/v1
   OMNIROUTE_KEY=<key OmniRoute>
   ```

3. Terapkan migrasi. Pada stack baru, `db reset` membuat database dari nol
   (perintah ini menghapus data lokal):

   ```bash
   npx supabase db reset
   ```

   Pada stack yang sudah berjalan, jangan reset: terapkan hanya migrasi yang
   tertunda.

   ```bash
   ./scripts/migrations.sh           # daftar migrasi yang belum diterapkan
   ./scripts/migrations.sh --apply   # terapkan
   ```

4. Jalankan aplikasi. Perintah ini menerapkan migrasi tertunda, lalu build,
   start, dan menunggu kedua service sehat:

   ```bash
   ./scripts/stack-up.sh
   ```

   Untuk build saja tanpa menyentuh database, pakai `docker compose -f
   docker-compose.yml -f docker-compose.local.yml up -d --build`. Perintah itu
   tidak mengubah skema: kontainer dibangun ulang,
   database tetap yang lama, jadi jalankan `./scripts/migrations.sh` lebih dulu
   setelah pull.

   Build pertama mengunduh PyTorch CPU dan model embedding
   `intfloat/multilingual-e5-base`, jadi butuh waktu dan disk beberapa GB.
   Backend juga meng-seed 15 produk saat start pertama; tunggu sampai sehat:

   ```bash
   docker compose logs -f backend
   curl -s localhost:3001/api/health | jq
   ```

   Harapan: HTTP 200, `"datastore": "ok"`, `"published_products": 15`.

5. Buka <http://localhost:3001>, atau `http://localhost:<APP_PORT>` bila
   `APP_PORT` di `.env` diubah dari default. Sign-up biasa membuat akun
   non-Analyst.

Port yang dipakai: app `3001`, API `8000` (internal), Supabase API `54321`,
Postgres `54322`, Studio `54323`, Inbucket `54324`.

### Opsi B — native (tanpa Docker untuk app)

Terminal 1 — backend:

```bash
cp .env.example .env          # isi Supabase + OmniRoute
npx supabase start
npx supabase db reset

cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py                # http://127.0.0.1:8000
```

Terminal 2 — frontend:

```bash
cd frontend
npm install -g pnpm@12.23.0   # atau: corepack enable
pnpm install
set -a; . ../.env; set +a
unset SUPABASE_SERVICE_KEY     # frontend tidak boleh menerima service key
BACKEND_URL=http://127.0.0.1:8000 pnpm dev -- -p 3000
```

Frontend membaca environment saat request (server-side), bukan dari root `.env`
secara otomatis. Karena itu variabel di-export dulu seperti di atas. Buka
<http://localhost:3000>.

### Akun Analyst di lokal

Email Analyst tidak boleh sign-up sendiri; hook `before_user_created` menolak
pendaftaran untuk alamat di `ANALYST_EMAILS`. Buat akunnya lewat Studio:

1. Buka <http://127.0.0.1:54323> → **Authentication** → **Users** → **Add user**.
2. Isi email yang ada di `ANALYST_EMAILS`, password, dan aktifkan auto-confirm.
3. Login di aplikasi, lalu buka `/admin`.

Kalau `ANALYST_EMAILS` diubah, restart backend agar konfigurasi baru terbaca.
Akses Analyst dihitung dari email pada setiap request; tidak ada role yang
disimpan di metadata (lihat `docs/adr/0004-analyst-access-from-configuration.md`).

### Perintah penting

Jalankan dari `backend/` dengan virtualenv aktif (kecuali disebut lain):

| Perintah | Fungsi |
|---|---|
| `python -m unittest discover -s tests -v` | Unit test; tidak butuh model/Supabase |
| `python scripts/seed_products.py` | Seed/repair 15 produk baked (butuh service key) |
| `python scripts/run_eval.py` | Eval retrieval + refusal (42 kasus) |
| `python scripts/run_gen_eval.py` | Eval generasi/sitasi (butuh OmniRoute) |
| `python scripts/measure_gate.py` | Ukur gate tiap produk, tulis `eval/results/` |
| `python scripts/search.py "berapa biaya administrasi Tabungan Nusantara"` | Debug retrieval |
| `python scripts/ask.py "apa bedanya Tabungan Nusantara dan Prima"` | End-to-end tanya jawab |
| `docker compose logs -f backend` (root repo) | Log backend |
| `docker compose down` (root repo) | Hentikan app |

`npx supabase db reset` menghapus data lokal. Setelah reset, produk akan di-seed
ulang saat backend start, atau jalankan `seed_products.py` secara manual.

## Setup Supabase Cloud

Dipakai untuk VPS. Lakukan sekali per project.

1. **Buat project** di <https://supabase.com/dashboard> (region Singapore agar
   dekat ke Indonesia). Simpan database password.

2. **Ambil kredensial** di **Project Settings → API**:
   - Project URL → `SUPABASE_URL` / `SUPABASE_URL_INTERNAL`
   - `anon` / publishable key → `SUPABASE_ANON_KEY`
   - `service_role` key → `SUPABASE_SERVICE_KEY` (rahasia, server-side saja)

3. **Terapkan migrasi** dari repo. Ambil connection string di **Connect**
   (Direct atau Session pooler, port 5432), simpan sekali di `.env.cloud`
   (gitignored), lalu jalankan:

   ```bash
   echo 'SUPABASE_DB_URL=postgresql://postgres.<ref>:<password>@<host>:5432/postgres' > .env.cloud
   ./scripts/migrations-cloud.sh
   ```

   Rilis berikutnya cukup `./scripts/migrations-cloud.sh`; perintah itu
   menerapkan migrasi yang belum ada, dan `--check` hanya melaporkan yang
   tertunda. Job `deploy` juga menjalankannya otomatis untuk `main`, jadi
   perintah manual hanya perlu untuk migrasi yang berisiko (lihat
   [Deploy otomatis](#deploy-otomatis-ghcr--portainer-webhook)). Semua file di
   `supabase/migrations/` ikut dijalankan, termasuk
   pembuatan bucket privat `documents` dan fungsi `public.before_user_created`.
   `supabase/seed.sql` sengaja kosong; produk di-seed oleh backend/script.

4. **Atur Auth** di dashboard:
   - **Authentication → URL Configuration**
     - Site URL: `https://bns-nusa.benji.ai.id`
     - Redirect URLs: tambahkan `https://bns-nusa.benji.ai.id`
   - **Authentication → Providers → Email**
     - Nonaktifkan **Confirm email** (aplikasi mengharapkan session langsung
       setelah sign-up).
   - **Authentication → Hooks → Before User Created**
     - Aktifkan dan pilih Postgres function `public.before_user_created`.
     - Tanpa hook ini, alamat Analyst bisa didaftarkan orang lain sebelum
       operator membuat akunnya.
   - Opsional: nonaktifkan anonymous sign-in.

5. **Buat akun Analyst** lewat **Authentication → Users → Add user**
   (auto-confirm). Jangan lewat halaman sign-up; email Analyst diblokir hook.
   Daftar email yang dianggap Analyst diatur oleh `ANALYST_EMAILS` di environment
   backend, bukan di database.

6. **Seed produk** (opsional, bisa juga dibiarkan backend melakukannya saat
   start). Dari mesin lokal, arahkan `.env` ke cloud lalu:

   ```bash
   cd backend
   python scripts/seed_products.py
   ```

   Butuh `SUPABASE_URL=https://<project-ref>.supabase.co` dan
   `SUPABASE_SERVICE_KEY`. Model embedding akan diunduh bila belum ada.

7. **Verifikasi** setelah app jalan:

   ```bash
   curl -s https://bns-nusa.benji.ai.id/api/health | jq
   ```

   Harapan: `"datastore": "ok"` dan `"published_products": 15`.

## Deploy ke VPS (Portainer + Cloudflare Tunnel)

Deploy selalu dari branch `main` (stable). Perubahan fitur masuk lewat PR ke
`develop`, lalu dirilis dengan PR `develop` → `main`. Lihat
[`docs/agents/branching.md`](docs/agents/branching.md).

### 1. Rilis ke `main`

- Pastikan CI PR rilis hijau.
- Merge PR `develop` → `main`.
- Deploy hanya dari `main`, bukan `develop`.

### 2. Stack Portainer

Di Portainer: **Stacks → Add stack → Repository**.

| Field | Nilai |
|---|---|
| Repository URL | `https://github.com/syaifulhuseinnn/chatbot-llm-rag-layanan-nasabah` |
| Repository reference | `refs/heads/main` |
| Compose path | `docker-compose.yml` |
| Git credentials | token GitHub read-only (repo private) |

Image-nya diambil dari GHCR, jadi tambahkan dulu registry `ghcr.io` (lihat
[Deploy otomatis](#deploy-otomatis-ghcr--portainer-webhook)) sebelum stack
pertama kali di-deploy.

Isi **Environment variables** stack (jangan mengandalkan file `.env`; file itu
tidak ikut ter-clone karena di-gitignore):

```dotenv
APP_PORT=3000
OMNIROUTE_URL=http://host.docker.internal:20128/v1
OMNIROUTE_KEY=<key OmniRoute>
CHAT_MODEL=auto/smart

SUPABASE_URL_INTERNAL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_KEY=<service_role key>
SUPABASE_ANON_KEY=<anon key>
ANALYST_EMAILS=analis@domain-anda

ALLOWED_ORIGINS=https://bns-nusa.benji.ai.id
```

Penting:

- Compose membaca **`SUPABASE_URL_INTERNAL`**, bukan `SUPABASE_URL`. Isi yang
  internal dengan URL project cloud.
- `APP_PORT` harus sama dengan port yang dituju Cloudflare Tunnel. Stack lama
  mungkin memakai `3000`; sesuaikan.
- Jangan menambahkan `NEXT_PUBLIC_*` untuk service key. Frontend hanya butuh
  `SUPABASE_ANON_KEY`.
- Jika OmniRoute berjalan sebagai container lain, arahkan `OMNIROUTE_URL` ke nama
  service/jaringan container tersebut. Jika berjalan di host VPS, gunakan
  `http://host.docker.internal:20128/v1` (compose sudah menambahkan
  `host.docker.internal:host-gateway`).

Deploy stack. Pull pertama berat (PyTorch CPU + model embedding). Pantau log
container backend sampai health check hijau; start pertama juga meng-seed produk.

### 3. Cloudflare Tunnel

Karena tunnel sudah ada, cukup pastikan hostname publik mengarah ke port yang
sama dengan `APP_PORT`:

- **Zero Trust → Networks → Tunnels → tunnel Anda → Public Hostname**
- Hostname: `bns-nusa.benji.ai.id`
- Service: `http://localhost:<APP_PORT>` jika `cloudflared` jalan di host, atau
  `http://host.docker.internal:<APP_PORT>` jika `cloudflared` berupa container di
  host yang sama.

Tidak perlu membuka port 80/443 masuk. Sebaiknya tutup juga `APP_PORT` dari
internet; hanya `cloudflared` yang perlu mengaksesnya.

### 4. Verifikasi

```bash
curl -s https://bns-nusa.benji.ai.id/api/health | jq
```

Lalu buka situs, login, dan coba `/admin` dengan akun Analyst.

### Data lama

Kalau VPS masih menjalankan stack/aplikasi lama, hentikan dan hapus stack lama
agar port tidak bentrok. Data pengguna lama boleh dibuang; tidak perlu cutover
SQLite untuk deploy baru. Kalau suatu saat perlu memindahkan akun lama, ikuti
[`docs/cutover-runbook.md`](docs/cutover-runbook.md) — tetapi itu bukan langkah
deploy normal.

## Update, rollback, dan log

- **Update**: merge rilis ke `main`; job `deploy` membangun image di GitHub
  Actions, push ke GHCR, memanggil webhook stack Portainer, lalu Portainer menarik
  image baru dan redeploy. Untuk memicu ulang tanpa commit baru:
  Actions → **CI** → **Run workflow** pada branch `main`.
- **Rollback**: buka PR revert ke `develop`, rilis ke `main`; image dibangun ulang
  dari kode lama dan deploy otomatis mengikuti. Image hanya diberi tag `:main`,
  jadi tidak ada tag per rilis untuk dipilih manual.
- **Log**: Portainer → container → **Logs**, atau dari VPS:
  `docker logs -f <container>`.
- **Restart backend** setelah mengubah environment (`ANALYST_EMAILS`,
  `OMNIROUTE_*`, `SUPABASE_*`): Portainer → stack → **Update the stack** /
  redeploy.

### Deploy otomatis (GHCR + Portainer webhook)

Kalau stack Portainer memuat `build:`, webhook hanya memakai image lama dari
cache. Karena itu `docker-compose.yml` sengaja tanpa `build:`: image dibangun di
GitHub Actions dan di-push ke GitHub Container Registry (GHCR), lalu Portainer
menarik ulang `:main` (`pull_policy: always`) dan redeploy. Build lokal ada di
`docker-compose.local.yml` yang tidak dibaca Portainer.

Job `deploy` di [`.github/workflows/ci.yml`](.github/workflows/ci.yml) berjalan
setiap `main` berubah — setelah `backend`, `migrations`, dan `frontend` hijau di
commit itu — lalu berurutan:

1. build dan push `ghcr.io/<repo>-backend:main` dan `-frontend:main`;
2. memanggil webhook stack Portainer;
3. menunggu `https://bns-nusa.benji.ai.id/api/health` melaporkan `build` = commit
   SHA yang baru di-push.

Sekali saja:

1. Portainer → **Registries** → **Add registry** → **Custom**: URL `ghcr.io`,
   username GitHub, password personal access token dengan scope `read:packages`.
2. Portainer → stack → **Edit Git settings** → **GitOps updates** → salin URL
   webhook.
3. GitHub → **Settings → Secrets and variables → Actions** → dua secret:
   - `PORTAINER_WEBHOOK` = URL webhook tadi.
   - `SUPABASE_DB_URL` = connection string **Session pooler** (port 5432) dari
     Dashboard → **Connect**. Job `deploy` memakainya untuk menerapkan migrasi,
     dan `keepalive.yml` memakainya untuk `select 1` harian. Jangan pakai host
     Direct (`db.<ref>.supabase.co`): host itu IPv6-only dan runner Actions tidak
     punya IPv6.

   `GITHUB_TOKEN` dipakai untuk push image, jadi tidak ada secret lain yang perlu
   dibuat.

**Webhook harus menjawab 2xx, bukan redirect.** Hostname Portainer di balik
Cloudflare Access membalas 302 tanpa meneruskan request, dan `curl` tanpa `-f`
tetap dianggap sukses. Di sini URL webhook memakai
`http://<IP-VPS>:9000` langsung, dan job deploy gagal kalau status bukan 2xx.

Yang perlu diketahui:

- **Migrasi dijalankan otomatis di `main`.** Job `deploy` menerapkan migrasi
  yang tertunda lewat `./scripts/migrations-cloud.sh` setelah image di-push dan
  sebelum webhook dipanggil. Kalau migrasi gagal, deploy berhenti dan build lama
  tetap melayani. Tapi DDL tidak bisa di-rollback, jadi **jangan** taruh migrasi
  destruktif (`drop`/`rename` kolom, backfill data besar, index di tabel besar)
  di rilis yang sama dengan kode baru: jalankan `./scripts/migrations-cloud.sh`
  sendiri lebih dulu, pastikan hasilnya, baru merge. Kode baru sebaiknya tetap
  kompatibel dengan skema lama (tambah kolom dulu, hapus satu rilis kemudian).
- Deploy berurutan (`concurrency: deploy`): dua merge beruntun menunggu, bukan
  build bersamaan.
- VPS tidak lagi membangun image, hanya menarik. Pull pertama backend beberapa GB
  (PyTorch + model embedding), jadi rilis pertama paling lama.
- Image dibangun untuk `linux/amd64`. Kalau VPS-mu arm64, ubah `platforms` di
  job `deploy`.
- Package GHCR awalnya privat dan memakai kuota storage/transfer GitHub
  Packages. Kalau kuota itu mengganggu, ubah visibility package menjadi public —
  image tidak memuat secret, environment masuk saat container jalan.
- Job merah berarti situs tidak menyajikan commit itu dalam 20 menit; cari
  penyebab di log pull/redeploy Portainer, bukan di log Actions.
- Deploy dari `main` saja. Push ke `develop` menjalankan CI, tidak deploy.
- Lokal tetap build dari source: `docker-compose.local.yml` menambah `build:`,
  jadi `./scripts/stack-up.sh` tidak menarik image GHCR.

## Operasi dan keamanan

- **Jangan commit `.env`.** Semua secret masuk lewat environment Portainer atau
  secret manager.
- **Service role key hanya di backend.** Jangan pernah memakai prefix
  `NEXT_PUBLIC_` untuk key ini.
- **Bucket `documents` privat.** Hanya backend dengan service key yang menulis;
  browser tidak menerima signed URL.
- **Akun Analyst dibuat operator**, bukan sign-up publik.
- **Cloudflare Tunnel** tidak memerlukan inbound port; jangan buka `APP_PORT` ke
  publik.
- **Supabase free tier** pause setelah 7 hari tanpa aktivitas. Workflow
  `.github/workflows/keepalive.yml` menjalankan `select 1` harian; isi secret
  `SUPABASE_DB_URL` dengan connection string dari **Dashboard → Connect**
  (gunakan Session pooler yang kompatibel IPv4 untuk GitHub Actions).
- **Backup**: free tier tidak menyediakan point-in-time recovery. Karena data
  demo boleh hilang, produk bisa di-seed ulang kapan saja. Jangan menyimpan data
  nyata di project demo ini.
- **CI**: PR harus hijau dan menarget `develop`; job `branch-policy` menolak base
  selain `develop` (kecuali rilis `develop` → `main`).

## Troubleshooting

| Gejala | Penyebab / solusi |
|---|---|
| `/api/health` 503 `unconfigured` | `SUPABASE_SERVICE_KEY` kosong atau salah. Isi lalu restart backend. |
| `/api/health` 503 `unreachable` | URL Supabase salah, project pause, atau migrasi belum jalan. Cek konektivitas dan status project. |
| Backend gagal start | Service key kosong, atau sinkronisasi `ANALYST_EMAILS` ke database gagal. Cek log. |
| Sign-up ditolak "hanya bisa didaftarkan oleh operator" | Email ada di `ANALYST_EMAILS`. Buat akun lewat dashboard/admin API. |
| Login berhasil tapi `/admin` tidak bisa diakses | Email tidak ada di `ANALYST_EMAILS`, atau backend belum di-restart setelah env diubah. |
| Chat error / tidak ada jawaban | `OMNIROUTE_URL`, `OMNIROUTE_KEY`, atau `CHAT_MODEL` salah. Uji gateway dari container backend. |
| Health 503 beberapa menit setelah start | Seed 15 produk + embedding masih berjalan. Tunggu dan cek log. |
| Port sudah dipakai | Hentikan stack lama atau ubah `APP_PORT`. Cek `lsof -nP -iTCP:<port> -sTCP:LISTEN`. |
| Build Docker kehabisan disk | Build mengunduh PyTorch + model. Sediakan disk kosong beberapa GB dan jalankan `docker system prune`. |
| `./scripts/migrations-cloud.sh` gagal | `SUPABASE_DB_URL` salah atau belum diisi, password salah, atau memakai port 6543 (pakai 5432). |
| Job `deploy` gagal di "Apply pending migrations" | Secret `SUPABASE_DB_URL` belum diisi, memakai host Direct yang IPv6-only (pakai Session pooler), atau ada SQL yang gagal. Build lama tetap melayani; perbaiki di PR baru, jangan re-run. |
| `host.docker.internal` tidak resolve | Compose sudah memakai `host-gateway`; pastikan Docker v20.10+ di Linux. |
| SSE tersendat | Cloudflare Tunnel meneruskan streaming. Kalau nanti memakai Nginx, matikan `proxy_buffering` dan naikkan `proxy_read_timeout`. |

## Dokumen lain

- [`backend/README.md`](backend/README.md) — setup retrieval, skrip, migration user lama.
- [`content/README.md`](content/README.md) — kontrak konten dan cara menambah produk seed.
- [`eval/README.md`](eval/README.md) — skema kasus dan metrik evaluasi.
- [`docs/auth.md`](docs/auth.md) — alur auth Supabase; untuk keputusan role Analyst, lihat
  [`docs/adr/0004-analyst-access-from-configuration.md`](docs/adr/0004-analyst-access-from-configuration.md).
- [`docs/cutover-runbook.md`](docs/cutover-runbook.md) — migrasi satu kali dari SQLite (tidak dipakai untuk deploy baru).
- [`docs/agents/branching.md`](docs/agents/branching.md) — aturan branch dan PR.
- [`GLOSSARY.md`](GLOSSARY.md) — istilah domain (Product, Product Version, Chunk, Publication, Analyst, dst).
