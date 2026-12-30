# Testdaten

`scripts/create_test_data.py` füllt die Datenbank mit einem Beispielturnier.

!!! danger "Löscht vorher alles"
    Das Skript leert die eingestellte Datenbank (`DATABASE_URL`, sonst
    `instance/tournament.db`) und legt sie neu an.

## Mit erfundenen Namen

```bash
./venv/bin/python scripts/create_test_data.py --tn
```

Legt aus `tests/fixtures/TN-beispiel.csv` drei Kategorien mit Spielern, Teams, Gruppen und
gespielten Gruppenspielen an. Danach anmelden mit `admin` / `admin`.

Eine eigene Liste geht auch:

```bash
./venv/bin/python scripts/create_test_data.py --tn daten/TN.csv
```

## Aus der Turnierdatei 2025

Braucht `daten/TCW-2025.xlsm`:

| Aufruf | Stand |
|---|---|
| `--registered` | Spieler und Teams |
| `--scheduled` | dazu Gruppen und Spielplan |
| `--prelim` | dazu Ergebnisse der Gruppenspiele |
| `--ko` (Vorgabe) | dazu die Endrunde |

## Echte Daten

Echte Teilnehmerlisten gehören nach `daten/`. Der Ordner ist in `.gitignore` und
`.dockerignore` eingetragen und landet weder im Repository noch im Docker-Image. In Tests,
Doku und Beispielen nur erfundene Namen verwenden.

## Aufbau der CSV

Eine Zeile je Team, getrennt mit `;`, ohne Kopfzeile:

```
Damen/Herren;Kategorie;Telefon;Nachname1;Vorname1;Geburtsjahr1;Verein1;Nachname2;Vorname2;Geburtsjahr2;Verein2;Nachname3;Vorname3;Geburtsjahr3;Verein3;LfdNr
```

Der dritte Spieler darf leer bleiben.
