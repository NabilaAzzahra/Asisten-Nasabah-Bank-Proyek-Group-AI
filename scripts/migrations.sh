#!/usr/bin/env bash
# Report migrations the database has not applied, and apply the gap on request.
# Scope and standard: docs/agents/testing.md
set -euo pipefail

cd "$(dirname "$0")/.."

USAGE='Usage: scripts/migrations.sh [--apply] [--db-url <url>]

  (no flags)      report migrations the database has not applied; exit 1 while any are pending
  --apply         apply the pending migrations
  --db-url <url>  target another database (default: the running local Supabase stack)

Exit codes: 0 current, 1 behind, 2 cannot read the database.
'

APPLY=0
DB_URL=""
while [ $# -gt 0 ]; do
    case "$1" in
        --apply) APPLY=1 ;;
        --db-url) DB_URL="${2:?--db-url needs a database URL}"; shift ;;
        -h | --help) printf '%s' "$USAGE"; exit 0 ;;
        *)
            printf 'migrations: unknown argument: %s\n%s' "$1" "$USAGE" >&2
            exit 2
            ;;
    esac
    shift
done

if command -v supabase >/dev/null 2>&1; then
    CLI=(supabase)
else
    # Not a dependency of this repo, so `--no-install` finds nothing. Pin the
    # same CLI major CI uses; npx caches it after the first run.
    CLI=(npx --yes supabase@3.6.0)
fi

# Read the applied versions straight from the database: the CLI's own listing
# mixes human notices into stdout, which is not safe to parse.
applied() {
    local sql='select version from supabase_migrations.schema_migrations order by version'
    if [ -n "$DB_URL" ]; then
        command -v psql >/dev/null 2>&1 || {
            printf 'migrations: --db-url needs the psql client on PATH\n' >&2
            return 2
        }
        # A brand-new database has no history table until the first migration:
        # that means nothing is applied yet, not that the database is unreadable.
        local found
        found=$(psql "$DB_URL" -Atq -c "select to_regclass('supabase_migrations.schema_migrations') is not null") || return 2
        [ "$found" = t ] || return 0
        psql "$DB_URL" -Atq -c "$sql"
    else
        local project
        project=$(sed -n 's/^project_id = "\(.*\)"$/\1/p' supabase/config.toml)
        docker exec "supabase_db_$project" psql -U postgres -d postgres -Atq -c "$sql"
    fi
}

# One 14-digit version per migration file, in filename order.
local_versions() {
    local file
    for file in supabase/migrations/*.sql; do
        basename "$file" | cut -d_ -f1
    done
}

drift() { # prints "<pending|missing> <version>" lines; fails when the database is unreadable
    local applied_versions pending missing version
    if ! applied_versions=$(applied 2>&1); then
        printf 'migrations: cannot read the migration history\n%s\n' "$applied_versions" >&2
        return 2
    fi
    applied_versions=$(printf '%s\n' "$applied_versions" | sed '/^$/d' | sort)
    pending=$(comm -23 <(local_versions | sort) <(printf '%s\n' "$applied_versions"))
    missing=$(comm -13 <(local_versions | sort) <(printf '%s\n' "$applied_versions"))
    for version in $pending; do printf 'pending %s\n' "$version"; done
    for version in $missing; do printf 'missing %s\n' "$version"; done
}

report() { # $1 = drift lines
    local kind version file
    while read -r kind version; do
        [ -n "${kind:-}" ] || continue
        if [ "$kind" = pending ]; then
            file=$(ls "supabase/migrations/$version"*.sql 2>/dev/null | head -1 || true)
            printf '  not applied  %s\n' "${file:-$version}"
        else
            printf '  file missing %s\n' "$version"
        fi
    done <<<"$1"
}

if ! drift_lines=$(drift); then
    if [ -z "$DB_URL" ]; then
        printf 'migrations: is the local stack running? Start it with: npx supabase start\n' >&2
    fi
    exit 2
fi

if [ -z "$drift_lines" ]; then
    printf 'migrations: current (%s applied)\n' "$(local_versions | wc -l | tr -d ' ')"
    exit 0
fi

if [ "$APPLY" = 0 ]; then
    printf 'migrations: the database is behind\n' >&2
    report "$drift_lines" >&2
    printf 'migrations: apply them with: scripts/migrations.sh --apply\n' >&2
    exit 1
fi

# A --db-url for a hosted project carries the password; never print it.
target="${DB_URL:-the local stack}"
[ -n "$DB_URL" ] && target=$(printf '%s' "$DB_URL" | sed -E 's#(://[^:/@]+:)[^@]*@#\1***@#')
printf 'migrations: applying to %s\n' "$target"
if [ -n "$DB_URL" ]; then
    apply=("${CLI[@]}" db push --remote="$DB_URL" --yes)
else
    apply=("${CLI[@]}" migration up)
fi
# The CLI reports errors on stdout, so capture both streams and replay them.
if ! out=$("${apply[@]}" 2>&1); then
    printf 'migrations: apply failed\n%s\n' "$out" >&2
    exit 1
fi
printf '%s\n' "$out" | grep '^Applying migration' || true

if ! drift_lines=$(drift); then
    exit 2
fi
if [ -n "$drift_lines" ]; then
    printf 'migrations: still out of sync after applying\n' >&2
    report "$drift_lines" >&2
    exit 1
fi
printf 'migrations: current\n'
