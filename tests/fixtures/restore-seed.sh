#!/usr/bin/env bash
# Lokale Test-DB aus dem Prod-Seed neu aufsetzen.
#
# Setzt die Docker-Postgres-DB (tennis-postgres-dev, Port 5432) exakt auf den
# Stand des abgelegten Prod-Dumps zurück — für reproduzierbare manuelle Tests.
# Die eigentlichen Dumps (tests/fixtures/*.sql) sind gitignored, weil sie echte
# personenbezogene Daten enthalten.
#
# Voraussetzung: die lokale App darf nicht laufen (hält offene Connections).
#   pkill -f "venv/bin/python app.py"
#
# Aufruf:
#   tests/fixtures/restore-seed.sh                       # nutzt prod-seed.sql
#   tests/fixtures/restore-seed.sh prod-seed-2026-08-11.sql
set -euo pipefail

CONTAINER="${PG_CONTAINER:-tennis-postgres-dev}"
DB_USER="${PG_USER:-tennis}"
DB_NAME="${PG_DB:-tennis}"
SEED_FILE="${1:-prod-seed.sql}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEED_PATH="$DIR/$SEED_FILE"

if [[ ! -f "$SEED_PATH" ]]; then
  echo "✗ Seed-Datei nicht gefunden: $SEED_PATH" >&2
  echo "  Verfügbar:" >&2
  ls -1 "$DIR"/*.sql 2>/dev/null | sed 's,^,    ,' >&2 || echo "    (keine)" >&2
  exit 1
fi

echo "→ DROP/CREATE $DB_NAME in Container $CONTAINER"
docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$DB_NAME' AND pid<>pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS $DB_NAME;" \
  -c "CREATE DATABASE $DB_NAME OWNER $DB_USER;" >/dev/null

echo "→ Seed einspielen: $SEED_FILE"
docker exec -i "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -q -v ON_ERROR_STOP=1 < "$SEED_PATH" >/dev/null

# Dumps vor Revision c3f9a17e5b28 lassen sich nicht mehr migrieren.
REPO_ROOT="$(cd "$DIR/../.." && pwd)"
DB_PORT="${PG_PORT:-5432}"
if [[ -x "$REPO_ROOT/venv/bin/flask" && "${SKIP_MIGRATE:-0}" != "1" ]]; then
  echo "→ flask db upgrade (Schema auf Code-Stand bringen)"
  ( cd "$REPO_ROOT" && \
    DATABASE_URL="postgresql+psycopg://${DB_USER}:${PG_PASSWORD:-tennis}@127.0.0.1:${DB_PORT}/${DB_NAME}" \
    ./venv/bin/flask --app app db upgrade )
else
  echo "⚠ venv/flask nicht gefunden oder SKIP_MIGRATE=1 → Migrationen übersprungen"
fi

# SOLL-Turnierkonfiguration anwenden (Gruppe bis 9, KO best_of_3, Damen kpg=4).
if [[ -x "$REPO_ROOT/venv/bin/python" && "${SKIP_SOLL:-0}" != "1" ]]; then
  echo "→ SOLL-Konfiguration anwenden"
  ( cd "$REPO_ROOT" && \
    DATABASE_URL="postgresql+psycopg://${DB_USER}:${PG_PASSWORD:-tennis}@127.0.0.1:${DB_PORT}/${DB_NAME}" \
    ./venv/bin/python tests/fixtures/apply_soll_config.py 2>/dev/null )
fi

echo "✓ Fertig. Zeilenzahlen:"
docker exec "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -tAF' ' -c \
  "SELECT 'players', count(*) FROM players UNION ALL SELECT 'teams', count(*) FROM teams UNION ALL SELECT 'matches', count(*) FROM matches ORDER BY 1"
