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

ablage="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$ablage"' EXIT
container="$(docker run -d --rm -v "$ablage:$ablage" -e POSTGRES_PASSWORD=test --tmpfs /var/lib/postgresql/data \
  -p 127.0.0.1::5432 "$image" -c fsync=off -c synchronous_commit=off -c full_page_writes=off)"
trap 'docker rm -f "$container" >/dev/null; rm -rf "$ablage"' EXIT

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
# pg_dump und pg_restore aus dem Container, damit sie zur Version des Servers passen.
mkdir "$ablage/bin"
for programm in pg_dump pg_restore; do
  cat > "$ablage/bin/$programm" <<EOF
#!/bin/sh
exec docker exec -u $(id -u):$(id -g) -e PGHOST=127.0.0.1 -e PGPORT=5432 -e PGUSER -e PGPASSWORD $container $programm "\$@"
EOF
  chmod +x "$ablage/bin/$programm"
done
PATH="$ablage/bin:$PATH" TEST_DATABASE_URL="$server/test" pytest --basetemp="$ablage/tests" -q -n "$prozesse" --dist loadgroup --disable-warnings "${dateien[@]}"
