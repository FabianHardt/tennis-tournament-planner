# Deployment (Portainer)

Deploy des Tennis Tournament Planners als Portainer-Stack — Aufbau analog zur
`hochzeit-fotoapp`, aber schlanker: die App ist ein Flask-Monolith, der Stack
besteht nur aus **Postgres + App** (kein separates Frontend/Worker/Redis).

## Dateien

| Datei | Zweck |
|-------|-------|
| `docker-compose.prod.yml` | Der Portainer-Stack. Image kommt aus der Registry (`build:`-frei). |
| `docker-compose.yml` | Gleicher Stack, aber mit `build:` — zum Bauen des Images und für lokale Tests. |
| `.env.example` | Env-Variablen, die im Portainer-Stack gesetzt werden. |
| `.env.deploy.example` | Konfiguration für `scripts/deploy.sh` (Registry, Portainer-API, Secrets). |

## Voraussetzungen

**Lokal:** `docker`, `skopeo`, `jq`, `curl`, `gh` (`brew install skopeo jq gh`).

**Portainer-Host:** Der Docker-Daemon muss die lokale Registry als
*insecure registry* kennen (sie läuft über HTTP). In `/etc/docker/daemon.json`:

```json
{ "insecure-registries": ["registry.example:5000"] }
```

danach `systemctl restart docker`.

## Erstes Deployment

```bash
cp deploy/.env.deploy.example deploy/.env.deploy
# REGISTRY, PORTAINER_URL, PORTAINER_API_KEY, POSTGRES_PASSWORD, SECRET_KEY,
# ADMIN_PASSWORD und die Angaben zum Betreiber (BETREIBER_…) ausfüllen
make deploy
```

Das Skript baut das Image, pusht es (Version = `git rev-parse --short HEAD`
sowie `latest`) in die Registry und legt den Portainer-Stack an. Weitere
`make deploy`-Läufe aktualisieren den bestehenden Stack (mit `PullImage=true`).

`SECRET_KEY` muss ein eigener, geheimer Wert sein, zum Beispiel aus `openssl rand -hex 32`. Mit den
Beispielwerten aus diesem Repository startet die App nicht.

Ein Portainer-API-Token gibt es unter **User-Profil → Access tokens**.

## Release

Produktiv läuft ein Release: ein auf GitHub getestetes und gebautes Image mit Versionsnummer.

```bash
git switch main && git pull
make release VERSION=v1.2.0 PROBE=1   # prüft nur
make release VERSION=v1.2.0           # fragt nach, dann pusht es den Tag
```

GitHub testet mit SQLite, Postgres und im Browser, baut das Image und legt einen **Entwurf** unter
„Releases“ an. Das dauert geschätzt 15 bis 20 Minuten. Dort die Notizen überarbeiten, den Lückenbericht
ansehen und veröffentlichen. Danach:

```bash
make deploy VERSION=v1.2.0
```

Das kopiert genau dieses Image in die Registry im LAN und nimmt auch die Compose-Datei aus dem Release.
Fertig ist es erst, wenn die App im Stack gesund ist. Startet sie nicht, zeigt es deren letzte Meldungen.
Entwürfe lehnt es ab. `make deploy` ohne Version baut weiter den lokalen Stand. Welche Version läuft,
sehen Admins in der Fußzeile.

| Nummer | Wann |
|---|---|
| `v1.2.1` | nur Fehler behoben |
| `v1.3.0` | neue Funktionen |
| `v2.0.0` | großer Umbruch |
| `v1.3.0-rc.1` | Kandidat zum Ausprobieren, auf GitHub als Vorab-Release markiert |

**Eiliger Fix:** derselbe Weg über Pull Request und `main`, dann die letzte Stelle erhöhen.

**Scheitert der Lauf**, entsteht kein Release. Lag es an GitHub, dort neu starten. Sonst den Fehler
beheben und die nächste Nummer nehmen, ein gepushter Tag wird nicht verschoben.

**Voraussetzung:** `gh` ist mit dem Konto `FabianHardt` angemeldet (anderes Konto: `GH_KONTO=…`) und hat
den Scope `read:packages`: `gh auth refresh -s read:packages`.

### SBOM und Sicherheitslücken

An jedem Release hängen zwei Dateien:

- `….cdx.json`: die SBOM (CycloneDX), also alle Python- und Systempakete im Image mit Version.
- `…-luecken.json`: bekannte Lücken am Tag des Baus. Die Kurzfassung steht in den Notizen. Funde halten
  das Release nicht auf.

Später erneut prüfen, ob für ein altes Release neue Lücken bekannt sind:

```bash
gh release download v1.2.0 -p '*.cdx.json'
docker run --rm -v "$PWD:/sbom" anchore/grype sbom:/sbom/tennis-tournament-planner-v1.2.0.cdx.json --only-fixed
```

Funde, die das Image nachweislich nicht betreffen, stehen mit Begründung in `.grype.yaml` und fehlen im
Bericht.

Nicht enthalten sind das Postgres-Image des Stacks und das einzeln ins Image kopierte `pg_dump`.

### Zurückrollen

Ohne Datenbank-Migration zwischen den Versionen genügt `make deploy VERSION=v1.1.0`.

Mit Migration startet die alte Version nicht, weil sie den neueren Aufbau der Datenbank nicht kennt.
Dann braucht es zusätzlich den Stand von vor dem Update, **spätere Eingaben gehen verloren**:

```bash
make sicherungen                                 # die Sicherung direkt vor dem Update heraussuchen
make deploy VERSION=v1.1.0                       # meldet, dass die App nicht startet
make wiederherstellen NAME=tennis-….dump         # danach läuft sie
```

Die Reihenfolge ist wichtig: Umgekehrt würde die neue Version die alten Daten sofort wieder migrieren.

## Alte Images

Jeder Deploy legt lokal ein weiteres Image von rund 800 MB an. `scripts/deploy.sh`
räumt deshalb nach dem Push die alten Tags dieses Projekts weg — das Image liegt ja in
der Registry und lässt sich jederzeit wieder ziehen.

Vorgabe ist `KEEP_IMAGES=3`: Die drei neuesten bleiben. Releases liegen zusätzlich in GHCR, dort bleiben
die zehn neuesten.

```bash
KEEP_IMAGES=5 make deploy   # mehr behalten
KEEP_IMAGES=0 make deploy   # gar nicht aufräumen
```

Aufgeräumt wird ausschließlich `tennis-tournament-planner`.
Ein Tag, den noch ein Container benutzt, bleibt stehen.

Dasselbe passiert in der Registry, mit derselben Vorgabe. Anschließend läuft die
Garbage Collection im Registry-Container, denn erst sie gibt den Plattenplatz frei —
das Löschen eines Manifests entfernt nur die Referenz.

```bash
REGISTRY_KEEP=5 make deploy   # mehr behalten
REGISTRY_KEEP=0 make deploy   # Registry nicht anfassen
REGISTRY_GC=0 make deploy     # löschen, aber keine Garbage Collection
```

Zuletzt sind die Images auf dem Portainer-Host dran, aber erst, wenn die neue Version läuft
(`HOST_KEEP=5` behält mehr, `HOST_KEEP=0` lässt sie liegen).

Ohne eigenen Wert folgt `REGISTRY_KEEP` dem von `KEEP_IMAGES`.

`latest` zeigt auf denselben Digest wie der frisch gepushte Tag. Weil die Registry nur
nach Digest löscht, würde ein Löschen dieses Digests `latest` mitnehmen — der Fall wird
ausgespart.

Die Garbage Collection läuft, während die Registry erreichbar bleibt. Bei einem
gleichzeitigen Push kann sie theoretisch frisch hochgeladene Blobs verwerfen. Für eine
Registry mit einem einzigen Nutzer ist das vertretbar; wer sichergehen will, setzt
`REGISTRY_GC=0` und ruft sie später von Hand auf.

**Nicht abgedeckt:** die Images auf dem Portainer-Host. Dort sammeln sich die gezogenen
Images aller Projekte an und brauchen gelegentlich ein `docker image prune -a` von
Hand — das trifft dann auch die anderen Projekte auf der Maschine.

## Reverse Proxy

Der Stack exponiert die App auf `${HOST_PORT}` (Default `8080`) → Container-Port
`5000`. Den externen Reverse Proxy (proxy-manager) auf diesen Port zeigen lassen;
er terminiert TLS und routet die Domain auf den `app`-Container.

`TRUSTED_PROXIES` ist die Anzahl der Proxys vor der App (hier `1`). Damit liest sie die IP
des Besuchers aus `X-Forwarded-For`, sonst träfe die Login-Bremse alle gemeinsam.
Ohne Proxy davor weglassen.

## Admin-Account

Der Entrypoint legt beim Start einen Admin aus `ADMIN_USERNAME` / `ADMIN_PASSWORD`
an. Weitere Konten, Passwörter und Sperren verwalten Admins in der App unter **Verwaltung → Konten**.

Kommt kein Admin mehr hinein: `ADMIN_PASSWORD` setzen, `ADMIN_FORCE=1`, neu deployen. Das macht das Konto
zum Admin, entsperrt es und setzt das Passwort. Danach `ADMIN_FORCE` wieder auf `0`, sonst überschreibt
jeder Neustart die Änderungen aus der App. Alternativ im Container `flask --app app create-admin` ausführen.

## Datenbank

Beim Start des Containers legt `flask db upgrade` das Schema an oder bringt es auf den neuesten Stand. Daten liegen im benannten Volume `pg_data` und überleben Updates.

## Sicherung

Der Dienst `sicherung` sichert die Datenbank täglich um 3 Uhr, an Turniertagen (laut Konfiguration der
App) stündlich, auf die NAS. Jede Sicherung wird ganz durchgelesen und zählt erst danach.

| | |
|---|---|
| **Aufräumen** | Sieben Tage bleibt alles, danach bis Tag 30 die letzte Sicherung jedes Tages. Gelöscht wird nur nach einer erfolgreichen neuen Sicherung. |
| **Ausfall** | Die App läuft weiter. Admins sehen einen Hinweis, wenn die letzte Sicherung älter als 26 Stunden ist, an Turniertagen 2 Stunden. |
| **Deploy** | `make deploy` sichert vorher und bricht ab, wenn das scheitert. |

**Einrichten:** Ordner in einer NFS-Freigabe der NAS anlegen, die nur der Portainer-Host einbinden darf, und
`SICHERUNG_NFS_SERVER` und `SICHERUNG_NFS_PATH` in `deploy/.env.deploy` eintragen. Der Ordner sollte nur
root gehören (`chmod 700`): Die Dateien sind nicht verschlüsselt und enthalten Handynummern.
Beim ersten Deploy mit diesem Dienst gibt es noch nichts, was vorher sichern könnte, deshalb einmalig
`SICHERUNG_UEBERSPRINGEN=1 make deploy`.

**Hinweis in der App?** Logs des Containers `sicherung` ansehen, Fehler beginnen mit `FEHLER`. Läuft er
nicht, war die NAS beim Start nicht erreichbar: in Portainer starten.

### Wiederherstellen

```bash
make sicherungen                                          # Liste, neueste unten
make wiederherstellen NAME=tennis-20260815-140000.dump    # fragt nach
```

Das ersetzt **alle** Daten durch den gewählten Stand, danach startet die App neu. Vorher wird der jetzige
Stand gesichert, ein Fehlgriff lässt sich also zurücknehmen. Eingespielt wird in eine neue Datenbank, die
erst am Ende an die Stelle der alten tritt. Scheitert etwas davor, bleibt alles, wie es war.

Alte Sicherungen können Personendaten enthalten, die inzwischen gelöscht wurden. Danach die Löschfrist
unter **Turniere** und Löschwünsche der letzten Zeit noch einmal prüfen.

Ist der Server ganz ausgefallen: Stack neu deployen (`SICHERUNG_UEBERSPRINGEN=1 make deploy`), dann wie oben.

Die Version von `pg_dump` im `Dockerfile` muss zum Postgres-Image in den Compose-Dateien passen, ein
Test prüft das.

## Lokal testen (Prod-Image ohne Registry)

```bash
cp deploy/.env.example deploy/.env   # POSTGRES_PASSWORD, SECRET_KEY und BETREIBER_… setzen
make stack-up      # baut Image + startet Postgres + App auf HOST_PORT
make stack-logs
make stack-down
```
