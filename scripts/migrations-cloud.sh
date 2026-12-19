#!/usr/bin/env bash
# Apply pending migrations to Supabase Cloud with one command.
# The connection string is read once from .env.cloud (or the environment), so
# there is no login/link/db push dance on every release.
# Scope and standard: docs/agents/testing.md and the README "Setup Supabase Cloud".
set -euo pipefail

cd "$(dirname "$0")/.."

USAGE='Usage: scripts/migrations-cloud.sh [--check]

  (no flags)  apply every pending migration to SUPABASE_DB_URL
  --check     report pending migrations only; exit 1 while any are pending

Reads SUPABASE_DB_URL from the environment, else from .env.cloud (gitignored).
Use the project connection string on port 5432 (Direct or Session pooler), not
the Transaction pooler on 6543: schema changes do not work through it.
'

CHECK=0
while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK=1 ;;
        -h | --help) printf '%s' "$USAGE"; exit 0 ;;
        *)
            printf 'migrations-cloud: unknown argument: %s\n%s' "$1" "$USAGE" >&2
            exit 2
            ;;
    esac
    shift
done

if [ -z "${SUPABASE_DB_URL:-}" ] && [ -f .env.cloud ]; then
    # Read the value literally: a password with $ or quotes must not be expanded.
    SUPABASE_DB_URL=$(sed -n 's/^SUPABASE_DB_URL=//p' .env.cloud | tail -n 1)
    case "$SUPABASE_DB_URL" in
        \"*\" | \'*\') SUPABASE_DB_URL=${SUPABASE_DB_URL:1:${#SUPABASE_DB_URL}-2} ;;
    esac
    export SUPABASE_DB_URL
fi

if [ -z "${SUPABASE_DB_URL:-}" ]; then
    printf '%s\n' \
        'migrations-cloud: SUPABASE_DB_URL is not set.' \
        'Create .env.cloud (gitignored) with one line:' \
        '  SUPABASE_DB_URL=postgresql://postgres.<ref>:<password>@<host>:5432/postgres' \
        >&2
    exit 2
fi

if [ "$CHECK" = 1 ]; then
    exec ./scripts/migrations.sh --db-url "$SUPABASE_DB_URL"
fi
exec ./scripts/migrations.sh --apply --db-url "$SUPABASE_DB_URL"
