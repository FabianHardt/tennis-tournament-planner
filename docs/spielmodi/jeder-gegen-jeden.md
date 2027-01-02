# Jeder gegen Jeden (Round Robin)

Im Modus „Jeder gegen Jeden" spielt innerhalb jeder Gruppe jedes Team einmal gegen jedes
andere. Aus den Ergebnissen entsteht automatisch eine Tabelle. Voraussetzung ist, dass die
Teams zuvor auf [Gruppen (Pools)](../gruppen.md) verteilt wurden – der Spielplan wird immer
pro Gruppe erzeugt.

## Ablauf

1. [Teams](../teams.md) anlegen und jedem Team eine **Gruppe** zuweisen. Pro Gruppe werden
   mindestens **2 Teams** benötigt.
2. Menü **Spielplan** öffnen.
3. Auf **Spielplan erzeugen (Jeder-gegen-Jeden)** klicken. Für jede Gruppe werden alle
   Rundenpaarungen angelegt (z. B. „Gruppe A, Runde 1").
4. Optional den [Zeitplan setzen](../zeitplan.md): unter **Zeitplan erstellen** die Felder
   ausfüllen und **Zeitplan setzen**.
5. [Ergebnisse eintragen](../ergebnisse.md): in der Spalte **Aktion** auf **Ergebnis
   eintragen** klicken (nur für Turnierleitung und Spielbetrieb sichtbar).
6. Der aktuelle Stand jeder Gruppe steht im **Spielplan** über der Kreuztabelle, am
   Handy im Reiter **Nach Gruppe**.

!!! warning "Nur für die Turnierleitung"
    Spielplan erzeugen und Zeitplan setzen kann nur die Turnierleitung, Ergebnisse trägt auch
    der Spielbetrieb ein.
    Öffentliche Besucher sehen Plan und Tabelle nur lesend.

## Punktevergabe

| Ergebnis | Punkte |
|---|---|
| Sieg | 2 |
| Unentschieden (Satzgleichstand, z. B. 1:1) | je 1 |
| Niederlage | 0 |

## Tabellensortierung

Die Tabelle wird in dieser Reihenfolge sortiert (steht kurz auch unter dem Spielplan):

1. **Punkte**
2. **Direktvergleich (Head-to-Head)** – nur unter punktgleichen Teams: erst H2H-Punkte,
   dann H2H-Satzdifferenz, dann H2H-Spieldifferenz
3. **Gesamt-Satzdifferenz** (gewonnene minus verlorene Sätze)
4. **Gesamt-Spielpunktdifferenz** (gewonnene minus verlorene Spiele/Games)
5. **Teamname** (alphabetisch)

Spalten: `Platz`, `Team`, `Spiele`, `Siege`, `Niederlagen`, `Punkte`, `Differenz`. Am Handy
entfallen `Spiele`, `Siege` und `Niederlagen`.

!!! note "Sätze vs. Spiele"
    „Differenz" meint gewonnene minus verlorene Spiele, also die Summe der einzelnen **Spielpunkte (Games)** über alle
    Sätze, **nicht** die Anzahl der Sätze. Ob ein Match Sieg oder Unentschieden ist, wird
    dagegen über die Anzahl **gewonnener Sätze** bestimmt.

## Sicher weiter?

Sobald es feststeht, steht in der Tabelle unter dem Teamnamen **sicher weiter** oder **nicht
mehr möglich**. Gemeint ist die [Endrunde](ko.md). Was den übrigen Teams noch fehlt, sagt ihnen
[Mein Spielplan](/handbuch/mein-spielplan/#weg-in-die-endrunde). Nach dem Auslosen richtet sich die Angabe
nach den Teams, die wirklich in der Endrunde stehen.

Die App spielt dafür alle Ausgänge der offenen Gruppenspiele durch. Unter „Mein Spielplan“ gilt:

- Der Satz erscheint erst, wenn in der Gruppe höchstens acht Spiele offen sind (fünf, wenn
  Unentschieden erlaubt ist).
- Er fehlt, wenn der Spielplan der Gruppe unvollständig ist oder aus den Gruppen keine Endrunde
  entstehen kann, etwa bei fünf Gruppen.
- Sind Termine der Endrunde [reserviert](ko.md#termine-der-ko-phase), folgt der voraussichtliche
  Weg ins Finale. Den Platz nennt er nicht, weil er sich noch ändern kann.

## Stolperfallen

- Ohne Gruppen-Zuordnung entsteht kein Spielplan – es erscheint die Warnung, dass
  mindestens 2 Teams pro Gruppe nötig sind.
- **Zurücksetzen** und **Spielplan erzeugen** löschen alle Spiele der aktiven Kategorie,
  auch die Endrunde, samt Ergebnissen und Zeiten. **Alle Kategorien auslosen & gemeinsam planen**
  löscht die Spiele aller Kategorien. Stehen schon Ergebnisse fest oder läuft ein Spiel, nennt die App
  vorher je Kategorie, was verloren geht, und löscht erst nach der Bestätigung. Zurücknehmen lässt
  sich das nicht.
- Bei ungerader Teamzahl in einer Gruppe entsteht pro Runde ein Freilos (das entsprechende
  Spiel fällt weg).

## Buttons / Beschriftungen

**Spielplan erzeugen (Jeder-gegen-Jeden)** · **Zurücksetzen** ·
**Zeitplan erstellen** → **Zeitplan setzen** / **Zeitplan entfernen** ·
**Grafische Ansicht** · Spalte „Aktion": **Ergebnis eintragen**
