.PHONY: help release deploy sicherungen sicherung wiederherstellen stack-up stack-down stack-logs test test-sqlite test-postgres test-mobil test-alle test-abdeckung docs docs-serve docs-serve-spieler

help:
	@echo "make release VERSION=v1.2.0 — Release starten, GitHub baut Image und SBOM (PROBE=1 prüft nur)"
	@echo "make deploy VERSION=v1.2.0 — Veröffentlichtes Release auf Portainer bringen"
	@echo "make deploy      — Aktuellen Stand lokal bauen und auf Portainer bringen"
	@echo "make sicherung   — Produktivdatenbank sofort sichern"
	@echo "make sicherungen — Vorhandene Sicherungen zeigen"
	@echo "make wiederherstellen NAME=tennis-….dump — Sicherung einspielen (fragt nach)"
	@echo "make stack-up    — Stack lokal starten (deploy/docker-compose.yml, baut das Image)"
	@echo "make stack-down  — Lokalen Stack stoppen"
	@echo "make stack-logs  — Logs des lokalen Stacks folgen"
	@echo "make docs        — Beide Handbücher bauen (nötig, damit /handbuch lokal funktioniert)"
	@echo "make docs-serve  — Handbuch der Turnierleitung mit Live-Reload unter http://127.0.0.1:8000"
	@echo "make docs-serve-spieler — dasselbe für das Handbuch für Spieler"
	@echo "make test        — Testsuite mit SQLite und Postgres (ohne Browsertests, braucht Docker)"
	@echo "make test-sqlite — Testsuite nur mit SQLite"
	@echo "make test-postgres — Migrationen und Testsuite nur mit Postgres"
	@echo "make test-mobil  — Layouttests im Browser bei 390x844 (Chromium)"
	@echo "make test-alle   — beides nacheinander"
	@echo "make test-abdeckung — Testabdeckung mit SQLite messen"

# ── Handbücher (Zensical) ───────────────────────────────────────────────────
# docs/ (Turnierleitung, mit Login) und docs_spieler/ (ohne Login) nach handbuch_build/.
docs:
	./venv/bin/zensical build --strict
	./venv/bin/zensical build --strict -f mkdocs-spieler.yml

docs-serve:
	./venv/bin/zensical serve

docs-serve-spieler:
	./venv/bin/zensical serve -f mkdocs-spieler.yml

# ── Release ─────────────────────────────────────────────────────────────────
release:
	./scripts/release.sh "$(VERSION)"

# ── Deploy auf Portainer ────────────────────────────────────────────────────
deploy:
	@if [ ! -f deploy/.env.deploy ]; then \
		echo "✗ deploy/.env.deploy fehlt."; \
		echo "  cp deploy/.env.deploy.example deploy/.env.deploy"; \
		echo "  und Werte ausfüllen, dann erneut 'make deploy'."; \
		exit 1; \
	fi
	./scripts/deploy.sh "$(VERSION)"

# ── Sicherungen der Produktivdatenbank ──────────────────────────────────────
sicherung:
	./scripts/sicherung.sh jetzt

sicherungen:
	./scripts/sicherung.sh liste

wiederherstellen:
	./scripts/sicherung.sh wiederherstellen "$(NAME)"

# ── Lokaler Stack (Postgres + App) zum Testen des Prod-Images ───────────────
# Erwartet POSTGRES_PASSWORD und SECRET_KEY in der Umgebung oder in deploy/.env.
stack-up:
	cd deploy && docker compose up -d --build

stack-down:
	cd deploy && docker compose down

stack-logs:
	cd deploy && docker compose logs -f

# ── Tests ───────────────────────────────────────────────────────────────────
test: test-sqlite test-postgres

test-sqlite:
	./venv/bin/pytest -q -n 4 --dist loadgroup --disable-warnings

test-postgres:
	./scripts/test_postgres.sh

# Layout- und Mobiltests im echten Browser (Chromium, Viewport 390x844).
# Einmalig nötig: ./venv/bin/playwright install chromium
test-mobil:
	./venv/bin/pytest tests/browser -m browser -q

test-alle: test test-mobil

test-abdeckung:
	./venv/bin/pytest -q -n 4 --dist loadgroup --disable-warnings --cov --cov-report=term-missing:skip-covered
