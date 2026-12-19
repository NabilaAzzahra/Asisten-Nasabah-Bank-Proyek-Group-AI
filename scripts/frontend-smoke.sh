#!/usr/bin/env bash
# Frontend smoke test driven by the installed playwright-cli.
# Standard and scope: docs/agents/testing.md
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:3000}"
BASE_URL="${BASE_URL%/}"
SESSION="${PW_SESSION:-frontend-smoke}"
ARTIFACTS=".playwright-cli"
EMAIL="smoke+$(date +%s)-$$@example.com"
PASSWORD="SmokeTest123"
OPENED=0

pw() { playwright-cli -s="$SESSION" "$@"; }

pass() { printf 'PASS  %s\n' "$1"; }

screenshot() {
  mkdir -p "$ARTIFACTS"
  local file="$ARTIFACTS/frontend-smoke-failure.png"
  if pw screenshot --filename="$file" >/dev/null 2>&1; then
    printf 'Screenshot: %s\n' "$file" >&2
  fi
}

fail() {
  printf 'FAIL  %s\n' "$1" >&2
  printf 'URL: %s\n' "$(pw --raw eval 'location.href' 2>/dev/null | tr -d '"' || true)" >&2
  screenshot
  exit 1
}

on_error() {
  printf 'FAIL  unhandled command failure at line %s\n' "$1" >&2
  screenshot
}

trap 'on_error $LINENO' ERR

finish() {
  if [ "${STATUS:-}" = "ok" ]; then
    pw close >/dev/null 2>&1 || true
    printf '\nOK    frontend smoke passed\n'
  elif [ "$OPENED" = "1" ]; then
    printf '\nBrowser session "%s" left open. Close it with: playwright-cli -s=%s close\n' "$SESSION" "$SESSION" >&2
  fi
}
trap finish EXIT

expect_path() { # path label
  local got
  got=$(pw --raw eval 'location.pathname' | tr -d '"')
  [ "$got" = "$1" ] || fail "$2 (path=$got, want=$1)"
  pass "$2"
}

wait_path() { # path label
  local got=""
  for _ in $(seq 1 40); do
    got=$(pw --raw eval 'location.pathname' 2>/dev/null | tr -d '"' || true)
    [ "$got" = "$1" ] && { pass "$2"; return; }
    sleep 0.25
  done
  fail "$2 (path=$got, want=$1)"
}

expect_js() { # expression label
  local got
  got=$(pw --raw eval "$1")
  [ "$got" = "true" ] || fail "$2 (got $got)"
  pass "$2"
}

wait_js() { # expression label
  local got=""
  for _ in $(seq 1 40); do
    got=$(pw --raw eval "$1" 2>/dev/null || true)
    [ "$got" = "true" ] && { pass "$2"; return; }
    sleep 0.25
  done
  fail "$2 (got $got)"
}

printf 'Frontend smoke: %s\n\n' "$BASE_URL"

# 0. A database that is behind its migrations looks healthy from the outside,
#    so check the schema before trusting anything the app reports.
./scripts/migrations.sh || fail "the database is behind its migrations"
pass "database schema is current"

# 1. The backend behind the same-origin proxy must be healthy first.
health=$(curl -fsS --max-time 5 "$BASE_URL/api/health") \
  || fail "backend health endpoint is unreachable"
grep -q '"status":"ok"' <<<"$health" || fail "backend health is not ok: $health"
pass "backend health ok"

# 2. Logged out, the root route redirects to /login.
pw close >/dev/null 2>&1 || true
pw open "$BASE_URL/" >/dev/null
OPENED=1
wait_path /login "root redirects logged-out visitor to /login"

# 3. Public page renders.
pw goto "$BASE_URL/tentang" >/dev/null
expect_js "document.body.innerText.includes('Tentang demo ini')" "/tentang renders its heading"

# 4. Wrong password shows the error alert and keeps the visitor on /login.
pw goto "$BASE_URL/login" >/dev/null
pw fill "getByLabel('Email')" "wrong@example.com" >/dev/null
pw fill "getByLabel('Kata sandi')" "wrongpass123" >/dev/null
pw click "getByRole('button', { name: 'Masuk' })" >/dev/null
wait_js "!!document.querySelector('[role=alert]')" "wrong password shows an alert"
expect_js "document.querySelector('[role=alert]').innerText.includes('Email atau kata sandi salah')" "alert explains the rejected credentials"
expect_path /login "wrong password stays on /login"

# 5. Signup creates a session and lands on the chat shell.
pw goto "$BASE_URL/signup" >/dev/null
expect_js "document.body.innerText.includes('Buat akun demo')" "/signup renders its heading"
pw fill "getByLabel('Nama lengkap')" "Smoke Test" >/dev/null
pw fill "getByLabel('Email')" "$EMAIL" >/dev/null
pw fill "getByLabel('Kata sandi')" "$PASSWORD" >/dev/null
pw click "getByRole('button', { name: 'Buat akun demo' })" >/dev/null
wait_path /chat "signup lands on /chat"
expect_js "fetch('/api/me').then((response) => response.ok)" "session cookie authenticates /api/me"
expect_js "document.body.innerText.includes('Asisten Produk BNS')" "chat shell renders its header"
expect_js "/produk anda \\(3\\)/i.test(document.body.innerText)" "signup lands with three starter Products"
expect_js "['Tabungan Nusantara', 'Kartu Kredit Nusantara Gold', 'Deposito Berjangka Nusantara 6 Bulan'].every((name) => document.body.innerText.includes(name))" "starter Products show their real names"
expect_js "/•••• \\d{4}/.test(document.body.innerText)" "starter Products show masked account numbers"

# 6. An out-of-scope question is refused without calling the LLM.
pw fill "getByLabel('Tulis pertanyaan')" "Berapa saldo rekening saya?" >/dev/null
pw click "getByRole('button', { name: 'Kirim pertanyaan' })" >/dev/null
wait_js "document.body.innerText.includes('Nusa tidak dapat menjawab pertanyaan ini')" "out-of-scope question is refused"

# 7. The mobile layout keeps the composer and the menu button.
pw resize 390 844 >/dev/null
expect_js "!!document.querySelector('textarea[aria-label=\"Tulis pertanyaan\"]')" "mobile keeps the composer"
expect_js "!!document.querySelector('[aria-label=\"Buka menu\"]')" "mobile keeps the menu button"
pw resize 1280 720 >/dev/null

# 8. Logout ends the session.
pw click "getByRole('button', { name: 'Keluar' })" >/dev/null
wait_path /login "logout returns to /login"

# 9. /admin is protected by middleware when logged out.
pw goto "$BASE_URL/admin" >/dev/null
wait_path /login "logged-out /admin redirects to /login"

STATUS=ok
