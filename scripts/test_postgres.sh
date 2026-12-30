#!/usr/bin/env bash
# Prüft Migrationen und Tests gegen ein eigenes, danach wieder gelöschtes Postgres.
#   scripts/test_postgres.sh               Migrationen und Testsuite
#   scripts/test_postgres.sh migrationen   nur die Migrationen
#   TEIL=1/2 scripts/test_postgres.sh      Migrationen und jede zweite Testdatei, der Größe nach verteilt
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d venv/bin ] && PATH="$PWD/venv/bin:$PATH"

prozesse="${PROZESSE:-4}"
teil="${TEIL:-1/1}"
dateien=()
while read -r datei; do dateien+=("$datei"); done < <(
  find tests -name 'test_*.py' -not -path 'tests/browser/*' -exec wc -c {} \; | sort -k1,1nr -k2 |
    awk -v t="${teil%/*}" -v n="${teil#*/}" 'NR % n == t % n { print $2 }')
[ "${#dateien[@]}" -gt 0 ] || { echo "Keine Tests für TEIL=$teil." >&2; exit 1; }
image="$(sed -n 's/^ *image: \(postgres:.*\)$/\1/p' deploy/docker-compose.prod.yml)"

container="$(docker run -d --rm -e POSTGRES_PASSWORD=test --tmpfs /var/lib/postgresql/data \
  -p 127.0.0.1::5432 "$image" -c fsync=off -c synchronous_commit=off -c full_page_writes=off)"
trap 'docker rm -f "$container" >/dev/null' EXIT

bereit=0
for _ in $(seq 60); do
  if docker exec "$container" pg_isready -h 127.0.0.1 -q; then bereit=1; break; fi
  sleep 1
done
[ "$bereit" = 1 ] || { echo "Postgres ist nicht gestartet." >&2; exit 1; }
server="postgresql+psycopg://postgres:test@$(docker port "$container" 5432/tcp | head -1)"

docker exec "$container" createdb -U postgres migration
DATABASE_URL="$server/migration" flask --app app db upgrade
DATABASE_URL="$server/migration" flask --app app db check
[ "${1:-}" = migrationen ] && exit 0

for ((i = 0; i < prozesse; i++)); do
  docker exec "$container" createdb -U postgres "test_gw$i"
done
TEST_DATABASE_URL="$server/test" pytest -q -n "$prozesse" --dist loadgroup --disable-warnings "${dateien[@]}"
