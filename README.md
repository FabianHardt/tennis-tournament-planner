# Tennis Tournament Planner

Ein webbasiertes Tool zur Planung und Verwaltung von Tennis-Turnieren.

> [!NOTE]
> **Privates Open-Source-Projekt, kein Angebot der HSH-WP.** Fabian Hardt, Inhaber der HSH-WP,
> entwickelt diese Anwendung ehrenamtlich für seinen Tennisverein. Sie ist kein Produkt und keine
> Dienstleistung der HSH-WP; das Repository liegt lediglich in deren
> GitHub-Organisation. Der Code darf unter der [MIT-Lizenz](LICENSE) frei genutzt werden, ohne
> Gewährleistung und ohne Anspruch auf Support, Wartung oder Weiterentwicklung.

## Features
- Verwaltung von Spielern und Teams
- Gruppen- und KO-Runden
- Spielplan und Ergebnisse
- Login-Funktion
- Übersichtliche Tabellen und Boards

## Technologie
Python 3.12, Flask, SQLAlchemy mit Alembic-Migrationen, SQLite (lokal) oder PostgreSQL
(Produktion), Docker.

## Installation & Start

### Lokal
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python scripts/create_test_data.py --tn   # Beispielturnier, leert die Datenbank!
./venv/bin/python app.py
```
Dann [http://localhost:5000](http://localhost:5000) öffnen und mit `admin` / `admin` anmelden.
Für den normalen Betrieb reicht `requirements.txt`.

Mit leerer Datenbank statt Beispielturnier:
```bash
./venv/bin/flask --app app db upgrade
./venv/bin/flask --app app create-admin
```

### Datenbank
Ohne Angabe nutzt die App `instance/tournament.db` (SQLite). Für PostgreSQL:
```bash
docker compose -f deploy/docker-compose.dev.yml up -d
export DATABASE_URL=postgresql+psycopg://tennis:tennis@localhost:5432/tennis
```
Beim Start bringt `python app.py` die Datenbank auf den neuesten Stand. Bricht er mit „table … already
exists“ oder „Can't locate revision“ ab, ist die lokale Datenbank zu alt: löschen und neu anlegen.

Weitere Variablen stehen in [`.env.example`](.env.example).

### Mit Docker
```bash
docker compose up --build
```
Startet App und PostgreSQL.

### Tests
```bash
make test         # SQLite und Postgres, ohne Browser (braucht Docker)
make test-alle    # mit Browser, einmalig vorher: ./venv/bin/playwright install chromium
```

### Produktiv-Deployment (Portainer)
Für den Produktivbetrieb gibt es einen fertigen Portainer-Stack (Postgres + App):
```bash
cp deploy/.env.deploy.example deploy/.env.deploy
# Werte eintragen (Registry, Portainer-API, Secrets)
make deploy
```
Details, auch zu Releases und SBOM, siehe [`deploy/README.md`](deploy/README.md).

## Projektstruktur
| Ort | Inhalt |
|---|---|
| `app.py` | Startdatei, mehr nicht |
| `tennis/` | die Anwendung; `__init__.py` erzeugt und konfiguriert sie |
| `tennis/models.py` | Datenmodell |
| `tennis/routes/` | Seiten, je Bereich ein Blueprint |
| `tennis/planung/` | Termine und Plätze |
| `tennis/wertung/` | Ergebnisse, Tabellen, Endplatzierungen |
| `tennis/anzeige/` | Texte und Übersichten für die Seiten |
| `tennis/export/` | PDF- und Bildausgabe |
| `tennis/templates/`, `tennis/static/` | HTML-Vorlagen, CSS und JavaScript |
| `migrations/` | Datenbank-Migrationen (Alembic) |
| `tests/` | Tests, Browsertests unter `tests/browser/` |
| `docs/` | Handbuch für die Turnierleitung (`/handbuch/turnierleitung/`, mit Login), `docs/entwicklung/` für Entwickler |
| `docs_spieler/` | Handbuch für Spieler (`/handbuch/`, ohne Login) |
| `scripts/` | Testdaten und Deployment |
| `deploy/` | Docker-Stack, Entrypoint und Deployment-Anleitung |
| `daten/` | echte Teilnehmerlisten, nur lokal und nie im Repo |

## Lizenz
Siehe LICENSE-Datei.

## Kontakt
Für Fragen oder Beiträge: [Projekt-Owner auf GitHub](https://github.com/HSH-WP/tennis-tournament-planner)
