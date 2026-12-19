#!/usr/bin/env bash
# Bring the local stack up with the schema applied: migrations first, then the
# compose services, then wait until the app answers on APP_PORT.
# Scope and standard: AGENTS.md ("Local stack") and docs/agents/testing.md
set -euo pipefail

cd "$(dirname "$0")/.."

./scripts/migrations.sh --apply

docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build --wait

port=$(sed -n 's/^APP_PORT=//p' .env 2>/dev/null | tail -1)
url="http://localhost:${port:-3001}"
# --wait covers the container healthchecks; this proves the published port
# answers from the host, which is what the user actually opens.
curl -fsS "$url/api/health" >/dev/null ||
    {
        printf 'stack-up: %s/api/health did not answer; check: docker compose logs frontend\n' "$url" >&2
        exit 1
    }
printf 'stack-up: app on %s\n' "$url"
