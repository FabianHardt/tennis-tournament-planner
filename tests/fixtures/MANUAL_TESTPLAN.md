# Manueller Testplan — Turnierverlauf gegen den Prod-Seed

Wiederholbarer Durchlauf am echten UI (http://127.0.0.1:5000) gegen den
Prod-Snapshot, um den Turnierverlauf zu üben und gegen den **SOLL-Zustand** zu
prüfen. Für die automatisierte Absicherung siehe `tests/test_soll_tournament.py`.

## SOLL-Zustand (das prüfen wir)

| Kategorie | Teams | Gruppen | KO-Feld | Platzierungsrunde | Gruppe | KO |
|---|---|---|---|---|---|---|
| **Herren jung** | 12 | 4 × 3 | **8** (Viertelfinale) | 4 Teams → Jeder-gegen-Jeden **9–12** | langer Satz bis 9 | 2 Sätze |
| **Damen jung** | 12 | 4 × 3 | **8** (Viertelfinale) | 4 Teams → Jeder-gegen-Jeden **9–12** | langer Satz bis 9 | 2 Sätze |
| **Damen** | 8 | 2 × 4 | **8** (Viertelfinale) | — (alle rücken vor) | langer Satz bis 9 | 2 Sätze |
| **Herren** | 7 | 4 + 3 | **4** (Halbfinale) | 3 Teams → Jeder-gegen-Jeden **5–7** | langer Satz bis 9 | 2 Sätze |

Gruppenphase = **langer Satz bis 9** (`long_to_9`), KO = **zwei Sätze**
(`best_of_3`). Für die 8er-Division (Damen) rücken alle 8 vor → `ko_per_group = 4`.

## Vor jedem Durchlauf: zurücksetzen

Setzt die lokale Docker-DB exakt auf den Prod-Seed zurück, bringt das Schema auf
Code-Stand (`flask db upgrade`) und wendet die SOLL-Konfiguration an. Die laufende
App vorher stoppen (hält offene DB-Connections):

```bash
pkill -f "venv/bin/python app.py"     # App stoppen
tests/fixtures/restore-seed.sh         # Reset + Migration + SOLL-Config
```

App wieder starten:

```bash
DATABASE_URL="postgresql+psycopg://tennis:tennis@127.0.0.1:5432/tennis" \
  FLASK_DEBUG=false SECRET_KEY="$(openssl rand -hex 32)" ./venv/bin/python app.py
```

**Login:** Benutzer `admin` mit dem Passwort aus dem Prod-Seed. Für ein bekanntes
lokales Passwort optional zurücksetzen:

```bash
DATABASE_URL="postgresql+psycopg://tennis:tennis@127.0.0.1:5432/tennis" \
  ./venv/bin/python -c "from app import app; from tennis.extensions import db; from tennis.models import User; \
  app.app_context().push(); u=User.query.filter_by(username='admin').first(); \
  u.set_password('admin'); db.session.commit(); print('Passwort = admin')"
```

Ausgangslage nach dem Reset: Teams und Gruppen sind zugeordnet, die
Gruppen-Spielpläne existieren, **noch ohne Ergebnisse**, **kein KO**.

---

## Durchlauf je Kategorie

Oben rechts die **Kategorie** wählen und die Schritte durchgehen. Erst eine
Kategorie komplett, dann die nächste — die Phasen sind pro Kategorie getrennt.

### Schritt 1 — Gruppenphase (langer Satz bis 9)

1. **Kategorie** oben auswählen.
2. Menü **Spielplan** öffnen. Die Gruppenspiele sind schon da. (Bei Bedarf neu
   erzeugen: Button **Spielplan erstellen** — setzt evtl. eingetragene Ergebnisse
   zurück.)
3. Ergebnisse eintragen (✏️ am Spiel). Prüfen: die Eingabemaske bietet **einen
   Satz** an (langer Satz bis 9) — **nicht** zwei/drei Sätze.
4. Menü **Tabelle** öffnen: pro Gruppe steht eine vollständige Rangliste.

**Checks:** Anzahl Gruppenspiele = **Herren 9**, **Damen 12**, **Herren jung 12**,
**Damen jung 12**. Eingabe zeigt genau ein Satz-Feldpaar.

### Schritt 2 — KO erzeugen

1. Menü **KO** öffnen, **KO-Spiele erzeugen**.
2. Erste KO-Runde prüfen:

| Kategorie | Erste KO-Runde | Anzahl Spiele | Teams im KO |
|---|---|---|---|
| Herren jung | Viertelfinale | 4 | 8 |
| Damen jung | Viertelfinale | 4 | 8 |
| Damen | Viertelfinale | 4 | 8 |
| Herren | Halbfinale | 2 | 4 |

3. Die Platzierungsrunde ist gleich mit angelegt:
   - **Herren jung / Damen jung:** die 4 Gruppendritten stehen in einer
     Jeder-gegen-Jeden-Runde um **Platz 9–12** (6 Spiele).
   - **Herren:** die 3 Nicht-Qualifizierten (Gruppe A Platz 3+4, Gruppe B Platz 3)
     spielen um **Platz 5–7** (3 Spiele).
   - **Damen:** **keine** Platzierungsrunde (alle 8 sind im KO).

### Schritt 3 — KO-Spiele (zwei Sätze)

1. KO-Ergebnisse eintragen. Prüfen: die Eingabemaske bietet jetzt **zwei Sätze**
   (best_of_3) — der Unterschied zur Gruppenphase ist der Kern des Tests.
2. Ein **1:1 nach Sätzen** darf die nächste Runde **nicht** freigeben (Warnung
   „Unentschieden"); mit einem entscheidenden zweiten/dritten Satz schon.
3. Nach dem Viertel-/Halbfinale werden Folgerunden automatisch erzeugt
   (Halbfinale → Finale + Spiel um Platz 3; bei 8er-Feld zusätzlich die
   Platz-5–8-Spiele aus den Viertelfinal-Verlierern).

### Schritt 4 — Platzierungsrunde ausspielen

1. Die Jeder-gegen-Jeden-Spiele um 9–12 bzw. 5–7 eintragen — hier wieder
   **langer Satz bis 9** (Platzierungs-Round-Robins laufen im Gruppenformat).
2. Prüfen: am Ende gibt es eine lückenlose Platzierung:
   - Herren jung / Damen jung: **Plätze 1–12**
   - Damen: **Plätze 1–8**
   - Herren: **Plätze 1–7**

---

## Konstellationen zum Durchprobieren

Denselben Reset nutzen und gezielt Sonderfälle testen:

- **Walkover / Aufgabe** in einem KO-Spiel (Ergebnistyp statt Satzergebnis).
- **Gleichstand in der Gruppe** (gleiche Siege) → Head-to-Head-Entscheidung in
  der Tabelle prüfen.
- **KO-Tableau anpassen** (Teams der ersten Runde tauschen), solange noch kein
  KO-Ergebnis eingetragen ist.
- **Aufstellung ändern** nach der Auslosung (Spieler 1:1 tauschen / 2er-Team auf
  3 erweitern) — Spielplan bleibt bestehen.
- **KO-Format umstellen** (Kategorien → Spielformat KO) und erneut ein KO-Spiel
  eintragen: die angebotene Satzanzahl muss sich ändern.

Nach jeder Konstellation neu zurücksetzen, um sauber von vorn zu starten.
