# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Run the app locally
./venv/bin/python app.py
# or
source venv/bin/activate && python app.py

# Install dependencies (always use venv)
./venv/bin/pip install -r requirements-dev.txt

# Create admin user interactively
flask --app app create-admin

# Zugang anlegen, der nur Anmeldungen aufnehmen darf
flask --app app create-anmeldezugang

# --- Alembic / Flask-Migrate commands ---

# After changing a model, generate a new migration delta:
flask --app app db migrate -m "describe the change"

# Apply pending migrations to the database:
flask --app app db upgrade

# Roll back the last applied migration:
flask --app app db downgrade

# Show the current migration revision the DB is at:
flask --app app db current

# Show the full migration history:
flask --app app db history

# Generate test data (creates admin/admin user; WIPES the configured database)
./venv/bin/python scripts/create_test_data.py --tn        # invented names
./venv/bin/python scripts/create_test_data.py --prelim    # from daten/TCW-2025.xlsm (local only)

# Docker (PostgreSQL + app)
docker-compose up --build

# --- Handbücher (Zensical) ---

# Beide Handbücher nach handbuch_build/ bauen (nötig, damit /handbuch lokal geht)
make docs

# Handbuch mit Live-Reload bearbeiten (http://127.0.0.1:8000)
make docs-serve            # Turnierleitung
make docs-serve-spieler    # Spieler
```

## Handbücher

Zwei getrennte Handbücher in Markdown, gebaut mit **Zensical** (Nachfolger von MkDocs Material)
nach `handbuch_build/` (gitignored) und ausgeliefert von `tennis/routes/handbuch.py`:

| Quelle | Konfiguration | Adresse | Leser |
|---|---|---|---|
| `docs_spieler/` | `mkdocs-spieler.yml` | `/handbuch/` | Spieler, ohne Login |
| `docs/` | `mkdocs.yml` | `/handbuch/turnierleitung/` | jeder angemeldete Zugang |

- Getrennt gebaut, weil `search.json` die Texte aller Seiten enthält. Spielerthemen stehen nur in
  `docs_spieler/`, in einfacher Sprache und ohne Verweis auf das geschützte Handbuch.
- `docs/` verlinkt das Spielerhandbuch mit absoluten Adressen (`/handbuch/mein-spielplan/`). Zensical
  prüft sie nicht, das macht `tests/test_handbuch.py`.
- `mkdocs-spieler.yml` erbt von `mkdocs.yml`, dabei ersetzen Listen die geerbten ganz. Stylesheets
  und Logo für beide liegen in `overrides/`.
- `theme.font: false` muss bleiben, sonst lädt die Seite Google-Fonts und verletzt die CSP.

## Tests

```bash
./venv/bin/python -m pytest tests/ -q      # gesamte Suite
./venv/bin/python -m pytest tests/test_startseite.py -q
```

Die Suite liegt unter `tests/` und läuft standardmäßig gegen ein SQLite im Speicher;
`TEST_DATABASE_URL` schaltet auf eine echte Datenbank um. Fixtures in `tests/conftest.py`
(`app`, `client`, `auth_client`, `tournament`).

`tests/browser/test_lesbarkeit.py` misst auf allen Spielerseiten Schrift (mind. 16 px),
Kontrast (4,5:1) und Trefferflächen (mind. 48 px). Neue Spielerseiten dort in `SEITEN`
eintragen; Textlinks bekommen `class="ziel"`.

**Vor jedem Push `make test` ausführen**: SQLite und Postgres (braucht Docker).

**CI**: Bei jedem Pull Request laufen die Tests mit SQLite, im Browser (`.github/workflows/tests.yml`)
und mit Postgres (`postgres.yml`), bei Änderungen am Handbuch dessen Bau (`handbuch.yml`). Auf `main`
laufen SQLite und Browser noch einmal. Der Postgres-Lauf ist auf zwei Jobs verteilt (`TEIL` in `scripts/test_postgres.sh`) und baut zuerst eine leere Datenbank mit
`flask db upgrade` auf und meldet mit `flask db check`, wenn zu einem Modell eine Migration fehlt.

**Testabdeckung**: Der Check „Testabdeckung“ wird rot, wenn die Abdeckung eines PRs unter der von `main`
liegt (`scripts/abdeckung_vergleichen.py`); welche Dateien schlechter wurden, steht als
Kommentar am PR, mit Link zum HTML-Report. Lokal messen: `make test-abdeckung`. Browsertests zählen nicht mit.

Zwei Fallen, die regelmäßig Zeit kosten:

- **`auth_client` *ist* `client`** – dasselbe Objekt, bereits angemeldet. Für einen
  anonymen Besucher reicht kein neuer `test_client()`: die conftest hält einen
  App-Context offen, aus dem Flask-Login seinen gecachten User zieht. Nur ein echtes
  `client.post("/logout")` setzt ihn auf anonym zurück (siehe
  `tests/test_public_courts.py`).
- **Feste Uhrzeiten in Tests kippen je nach Tageszeit.** Routen rechnen mit
  `datetime.now()`; Testdaten deshalb relativ zur echten Uhr aufbauen, nicht auf eine
  feste Stunde setzen.

## Architecture

**Flask app** im Paket `tennis/` (`create_app()` in `tennis/__init__.py`; `app.py` im Root ist nur die Startdatei für `app:app`) with SQLAlchemy + Flask-Login + Flask-Migrate (Alembic), supporting SQLite (default dev) or PostgreSQL (via `DATABASE_URL` env var). Das Schema entsteht nur über Alembic (`migrations/versions/`), auch bei einer leeren Datenbank: `db upgrade` legt alles samt erstem Turnier an. `db.create_all()` ist nur für Tests.

Pfade in diesem Abschnitt gelten ab `tennis/`, Importe immer absolut (`from tennis.wertung import tabellen`).

**Blueprints** in `routes/`:
- `auth` — login/logout, player self-registration with age validation
- `anmeldungen` — telefonische Anmeldungen aufnehmen, ändern, abmelden (Logik in `anmeldungen.py`)
- `players` — CRUD for players; manages `Participation` records (player ↔ division links)
- `nuliga` — LK, ID-Nummer und Verein bei nuLiga nachschlagen und Treffer übernehmen, Oberfläche in `players.html` und `static/nuliga.js` (Logik in `nuliga.py`, standardmäßig aus)
- `vereine` — Vereine prüfen, ändern, zusammenführen und löschen (Logik in `vereine.py`)
- `teams` — create/delete teams (2–3 players), auto-draw (random pairing), reset; „Spieler ersetzen“ auch bei stehendem Spielplan (`anmeldungen.ersetze()`, das Team bleibt dasselbe)
- `groups` — assign teams to groups/pools within a division
- `schedule` — round-robin schedule generation, time/court assignment, fee tracking
- `ko` — knockout bracket management
- `swiss` — Swiss-system rounds
- `termine` — „Ändern / Tauschen“ für jedes offene Spiel und reservierte Termine; prüft über `planung/terminpruefung.py` (Termine) und `planung/paarungstausch.py` (Gegner)
- `verschieben` — viele Spiele eines Tages auf einmal verschieben, mit Vorschau (Logik in `planung/massenverschiebung.py`)
- `aenderungen` — Änderungsprotokoll ansehen und Vorgänge zurücknehmen (siehe „Änderungsprotokoll“)
- `platzvergabe` — „Plätze“ am Turniertag: Spiele aufrufen, starten, zurücknehmen (Regeln in `planung/platzvergabe.py`)
- `freizeit` — casual/free-play matches (individual or doubles)
- `divisions` — manage tournament divisions/categories (colors, min age)
- `durchsage` — kurze Nachricht an alle mit Ablaufzeit (Logik in `durchsage.py`, gespeichert in den Einstellungen)
- `konten` — Konten anlegen, Rolle, Passwort, Sperre (Logik in `konten.py`; der letzte aktive Admin bleibt)
- `config` — admin settings: feature toggles, tournament name, age limits
- `main` — dashboard with per-division statistics

**Multi-division support**: All data is scoped to a `Division`. Active division is stored in session (`session['division_id']`). `division_utils.get_active_division_id()` is used throughout. Feature flags (`ko_enabled`, `roundrobin_enabled`, etc.) are stored in `models.Setting` and injected into all templates via context processors in `app.py`.

**Turniere**: Jede Kategorie, Einstellung, Anmeldung und Verfügbarkeit gehört zu einem `Turnier`; genau eines ist nicht archiviert, das aktuelle. `turniere.py` begrenzt in der Session jede ORM-Abfrage darauf, auch `update()`, `delete()` und Beziehungen. Einzelne Abfragen filtern deshalb nicht selbst. Neue Modelle mit Turnierdaten dort eintragen (ein Test prüft das). Sieht ein Admin ein Archiv an (`g.archiv`, gewählt über `session['archiv_id']`), gilt der Filter für dieses, und die Session lehnt jedes Schreiben mit `Schreibgeschuetzt` ab, solange es nicht geöffnet ist. `text()`-SQL und `Modell.__table__` umgehen den Filter; bewusst über alle Turniere geht es mit `execution_options(**ALLE_TURNIERE)`. Spieler gelten turnierübergreifend, Startgeld und Spielzähler stehen je Turnier in `Turnierteilnahme` (`player.fee`, `player.games_played`).

**Löschfrist**: Zwei Jahre nach `Player.zuletzt_dabei` erinnert ein Hinweis im Layout Admins ans Löschen; mit `Player.loeschwunsch` schon nach dem Turnier; `datenpflege.py` löscht erst nach Bestätigung unter `/turniere/loeschfrist`, nie von selbst. In Ergebnissen bleibt nur der Nachname, auch im Teamnamen. Bereinigte Spieler haben einen leeren Vornamen (`player.nur_nachname`). Neue Felder mit persönlichen Daten dort mit löschen; Frist und Text in `datenschutz.html` müssen zusammenpassen.

**Doppelte Spieler**: `duplikate.py` findet und führt zusammen, nur nach Bestätigung. Verweise auf `players.id` ziehen über die Metadaten von selbst mit. Darf es eine Zeile je Spieler nur einmal geben (Unique-Bedingung), gehört sie in `_loese_ueberschneidungen()`. Als verschieden markierte Paare stehen in der Einstellung `verschiedene_spieler`.

**Vereine**: Spieler verweisen mit `verein_id` auf `Verein`. `player.club_name` liest den Namen; wird er gesetzt, sucht oder legt `Verein.mit_namen()` den Verein an, ohne Treffer ungeprüft. Eingabefelder bekommen `data-verein` und binden `_vereinssuche.html` ein; öffentliche Seiten schlagen nur geprüfte vor (`vereine.vorschlaege()`). Der Startbestand steht in der Migration `d1a6c94b7e20`.

**nuLiga**: `nuliga.finde()` sucht erst mit der ID-Nummer, dann mit dem Namen auf der öffentlichen LK-Rangliste (`rankingListLKSearch`) beim Verband des Vereins und beim TVM, denn eine Schnittstelle gibt es nicht. Ohne Treffer fragt es tvm-tennis.de nach ähnlichen Namen; die speichert die App nie von selbst. `lies()` parst die Trefferseite mit `HTMLParser`. **Keinen eigenen `User-Agent` setzen.** Ohne echte Tabelle und ohne „keine Treffer“ im Text meldet `lies()` `NichtErreichbar` (eine Wartungsseite wird nicht zu „kein Treffer“). Die Routen sind per `nuliga_enabled` abschaltbar (Standard aus) und antworten sonst mit 404; im Archiv sucht die App nicht. Einen einzigen Treffer ohne `abweichungen()` speichert `nuliga.js` sofort; eine andere LK zählt dabei nicht als Abweichung. Nach dem Speichern tauscht `nuliga.js` nur die Zeilen des Spielers aus (`tr[data-player-id]`), damit die übrigen Treffer stehen bleiben. Tests fragen nuLiga nie wirklich ab (`conftest.py` sperrt `nuliga.urlopen`). `Player.lk_geprueft_am` erlischt, wenn sich LK, ID-Nummer oder Verein ohne neue Prüfung ändern, und zählt ein halbes Jahr (`player.lk_pruefung_gilt`).

**Änderungsprotokoll**: `protokoll.py` schreibt in der Session mit, was sich in einer Anfrage an Ergebnissen, Terminen, Paarungen und Aufstellungen ändert; Routen rufen nichts auf. Alles aus einer Anfrage ist ein Vorgang. `Modell.query.delete()` wird erfasst, `Modell.query.update()` und `Modell.__table__` nicht: Protokollierte Felder deshalb am Objekt setzen. Neue Felder an Spielen in `GRUPPEN` eintragen (ein Test prüft das). Es speichert nur Nummern, nie Namen; `anzeige/aenderungen.py` setzt sie ein, `planung/ruecknahme.py` prüft und nimmt zurück. Mit dem Archivieren wird es gelöscht.

**Sicherung**: `sicherung.py` läuft als eigener Dienst (`deploy/README.md`), die App liest daraus nur die Statusdatei. `SICHERUNG_STATUS` ist nur im Stack gesetzt, ohne gibt es keinen Hinweis.

**Auslosung und Tabelle**: `Division.ko_grundlage` merkt, welche Paarungen sich beim Auslosen aus der Tabelle ergaben. Weicht die Tabelle später ab (spätes oder berichtigtes Gruppenergebnis), warnt das Layout Admins (`ko.tabellenabweichung`). Wer Paarungen neu anlegt oder von Hand ändert, ruft `_merke_grundlage()` auf.

**Nächste Runde**: Wer ein Ergebnis der Endrunde oder Trostrunde speichert, ruft vor dem Eintragen `folgerunde.merke_sieger()`, vor dem Commit `ko.pruefe_folgerunde()` und danach `lege_endrunde_fort()` bzw. `lege_trostrunde_fort()` auf. Ändert sich ein Sieger, fragt die App nach und passt die schon angelegte Runde an (`planung/folgerunde.py`).

**Rückzug**: `Team.zurueckgezogen_am` setzt nur `planung/rueckzug.py`. Wer Spiele anlegt oder ihnen neue Teams gibt, ruft danach `rueckzug.werte_kampflos()` auf. `Team.ohne_endrunde` heißt: vor dem Auslosen ausgefallen, steht in der Gruppentabelle hinten.

**Aufruf und Planung**: `start_time` und `court` sind immer die Planung. Wo und seit wann wirklich gespielt wird, steht in `aufruf_platz`, `aufgerufen_am` und `begonnen_am`. Ob jemand einen Platz sieht, entscheidet nur `anzeige/plaetze.py` (`platzsicht.platz(geplant, wirklich)`, dazu `ca` vor geplanten Uhrzeiten), `match.platz` ist für Ansichten der Turnierleitung; ein Aufruf ohne Ergebnis verfällt am nächsten Tag. Ohne einen Aufruf am selben Tag gilt „läuft“ weiter nach der Uhrzeit (`uebersicht.plaetze_vergeben()`).

**Key utilities**:
- `planung/` — Termine und Plätze: `vorgaben.py` (Konfiguration, Zeitfenster, `zeitplan_formular()`), `spieltermine.py` (Gruppenphase, Swiss, Freizeit, `setze_termine()`), `endrunde.py` (KO-Termine und Reservierungen), `verteilung.py` (Endrunde gleichmäßig verteilen, Vorschau beim KO-Start), `finalschluss.py` (nach dem letzten Finale beginnt kein Spiel mehr; neue Planungen müssen `letzter_beginn()` einhalten), `terminpruefung.py` (Sperren und Warnungen, wenn ein Termin von Hand geändert wird; Routen speichern über `routes/termine.py`), `tauschvorschlaege.py` (Tauschpartner und freie Termine), `gruppenauslosung.py` (Teams mit Setzliste und Vereinstrennung auf Gruppen losen)
- `wertung/` — `ergebnisse.py` (`speichere_ergebnisse()`, `determine_winner()`), `tabellen.py` (`compute_standings()`, `swiss_tabelle()`), `phasen.py` (Gruppenphase/KO/Trostrunde abgrenzen und benennen), `endstand.py` (Endplatzierungen), `weiterkommen.py` („sicher weiter“ und der Satz in „Mein Spielplan“; nutzt `tabellen.rangkriterien()`, neue Kriterien der Tabelle dort ergänzen)
- `anzeige/` — `texte.py` (Namen, Zeiten, Ergebnisse als Text), `uebersicht.py` (Spielliste, „Heute“), `plaetze.py` (wer welchen Platz sieht), `tafel.py` (Folien der Anzeigetafel und ihre Reihenfolge), `gestaltung.py` (QR-Code)
- `export/` — PDF- und Bildausgabe (`aushang_pdf.py`, `siegerehrung_pdf.py`, `urkunden_pdf.py`, `export_render.py`, gemeinsame Hilfen in `pdf_utils.py`)
- `utils.py` — nur Übriges wie `eigenes_ziel()`; Neues in das passende Paket legen. Aufrufe über das Modul (`from tennis.wertung import tabellen`), Importkreise vermeiden: `planung` → `wertung` → `anzeige.texte`
- `einstellungen.py` — einziger Zugriff auf die Einstellungen aus `/config` (`einstellung()`, `modus_aktiv()`, `spielzeiten()`); lädt je Anfrage alle auf einmal und merkt sie in `request.environ`. Schreiben über `Setting.__table__` sieht der Merker nicht
- `zugriff.py` — Rollen und Rechte (`@braucht`, `@oeffentlich`, `darf()`), siehe „Berechtigungen“; Zeitraum, in dem Besucher Namen sehen
- `anmeldungen.py` — `Anmeldung` und Team abgleichen; wer Teams anlegt oder umbesetzt, ruft `verknuepfe(team)` auf
- `division_utils.py` — division resolution from session, `ensure_default_division()`

**Menü**: `templates/_menue.html` listet alle Einträge mit ihrer Sichtbarkeit; neue Seiten dort eintragen, Seltenes in eine Gruppe.

**Match types**: Three separate models — `Match` (regular/round-robin + KO via `is_ko` flag), `SwissMatch`, `FreizeitMatch`. Each stores set scores (`satz1score1`, `satz1score2`, etc.).

## Git Workflow

- `main` ist geschützt: Änderungen nur per Pull Request, die Checks „SQLite“ und „Browser“ sind Pflicht (Ruleset „main schützen“). Neue Namen dieser Jobs auch dort eintragen.
- Always work on a feature branch and merge into `main` via a GitHub pull request (`gh pr create` / `gh pr merge`), even for small changes.
- Nur mergen, wenn alle Checks grün sind (`gh pr checks`), auch „Postgres“, „Testabdeckung“ und „Handbuch“, die GitHub nicht erzwingt.
- Das Repo ist öffentlich: Commits mit Sign-off (`git commit -s`).

## Release und Deploy

`make release VERSION=v1.2.0` pusht nur den Tag. `.github/workflows/release.yml` testet, baut das arm64-Image
nach GHCR und legt einen Release-Entwurf mit SBOM (Syft) und Lückenbericht (Grype) an. `make deploy
VERSION=v1.2.0` bringt das veröffentlichte Release auf Portainer. Ablauf und Zurückrollen: `deploy/README.md`.

- Release, Veröffentlichen und Deploy nur auf ausdrückliche Aufforderung.
- `release.yml` hat Schreibrechte: fremde Actions dort nur mit Commit-SHA einbinden.
- `tests.yml` und `postgres.yml` werden auch von dort aufgerufen. `github.workflow` ist dann „Release“,
  deshalb haben ihre `concurrency`-Gruppen feste Namen.

## Development Notes

- Always use `./venv/bin/python` — never global Python
- New features must be implemented as Flask Blueprints in `tennis/routes/`; im Root kommen keine neuen `.py`-Dateien dazu
- Never import libraries not in `requirements.txt` (tests and scripts: `requirements-dev.txt`)
- Real participant data belongs in `daten/` (ignored by Git and Docker); use invented names in tests, docs and examples
- `SECRET_KEY` hat nur im Debug-Modus einen Standardwert. Mit `FLASK_DEBUG=false` startet die App mit einem Beispielwert aus dem Repo nicht (`OEFFENTLICHE_SCHLUESSEL`); neue Beispielwerte dort eintragen.
- Name und Anschrift für Impressum und Datenschutzerklärung kommen aus `BETREIBER_*` (Umgebung), nie in den Quelltext.
- Das Repo ist öffentlich: keine echten Namen, Zugangsdaten, internen Adressen oder Rechnerpfade in Code, Tests, Commit-Texten, Issues, PRs und Screenshots.
- The app runs in debug mode by default (`app.run(debug=True)`)

## Berechtigungen

- `zugriff.py` legt Rollen (`ROLLEN`) und Rechte (`RECHTE`) fest, samt Startseite und Anmeldedauer je Rolle. Am Konto steht nur `User.rolle`; es gibt `admin`, `turnierleitung`, `spielbetrieb`, `anmeldung` und `anzeige`.
- Jede Route bekommt direkt unter `.route()` entweder `@braucht("recht", meldung, ziel)` oder `@oeffentlich`, sonst antwortet sie mit 403. Öffentliche Seiten, die auch speichern, prüfen das mit `darf("recht")`.
- Routen, Menü und Knöpfe fragen dasselbe Recht ab, in Vorlagen ebenfalls mit `darf()`. Nie nach der Rolle fragen und nie danach, ob jemand angemeldet ist.
- Neue Routen in `tests/test_nur_admins.py` eintragen, öffentliche und die für Spielbetrieb, Anmeldung und Anzeige in `tests/test_rollen.py`; ein Test meldet fehlende.
- Meldungen und Links nur auf Seiten, die das Konto auch öffnen darf (`darf("konfiguration")` vor Links zu `/config`).
- Der Anmeldezugang darf nur `routes/anmeldungen.py`, nach der Meldefrist dort nur noch lesen.
