# Freizeitmodus

Der Freizeitmodus ist für lockere Spiele ohne feste Gruppen gedacht: Pro Runde werden
Paarungen zufällig ausgelost, gespielt und die Ergebnisse in einer einfachen
Punktetabelle gesammelt. Gelost wird fair – Spieler mit den wenigsten bisherigen Spielen
werden bevorzugt eingeteilt.

!!! warning "Nur für die Turnierleitung"
    Auslosen und Termine setzen kann nur die Turnierleitung, Ergebnisse trägt auch der
    Spielbetrieb ein. Besucher sehen den Freizeitmodus nicht. Er muss zudem in der
    [Konfiguration](../konfiguration.md) aktiviert sein (Standard: aus).

## Ablauf

1. Menü **Freizeit** öffnen (zeigt „Freizeitmodus – Runde 1").
2. Anzahl gleichzeitig auszulosender Spiele bei **Anzahl paralleler Spiele** einstellen.
3. Auf **Teams für diese Runde auslosen** klicken. Die App bildet Doppel-Paarungen (bzw.
   Mixed-Paarungen bei einer Mixed-Kategorie) aus den verfügbaren Spielern.
4. Optional den [Zeitplan setzen](../zeitplan.md): Aufklapp-Bereich **Zeitplan für diese
   Runde erstellen** öffnen, Felder ausfüllen, **Zeitplan setzen**.
5. Satz-Ergebnisse eintragen und mit **Ergebnisse speichern** sichern.
6. Über **Nächste Runde** / **Vorherige Runde** zwischen den Runden wechseln (Anzahl über
   `freizeit_rounds` begrenzt, Standard 5).

## Auslosungs-Logik

| Modus | Auslosung |
|---|---|
| Doppel (Standard) | Alle verfügbaren Spieler werden nach „bereits gespielten Spielen" sortiert, die vordere Hälfte gemischt und in Vierergruppen (2 gegen 2) eingeteilt. Mindestens 4 Spieler nötig. |
| Mixed (bei Mixed-Kategorie) | Je Team eine Frau und ein Mann, die mit wenigen Spielen bevorzugt. Maßgeblich ist das **Geschlecht** der Person; wer keins eingetragen hat, wird nicht gelost. Mindestens 2 Frauen und 2 Männer nötig. |

- Spieler mit bereits vergebener Paarung in der laufenden Runde werden nicht doppelt
  eingeteilt.
- Die Zahl der erzeugten Paarungen wird durch **Anzahl paralleler Spiele** begrenzt.

- Über den Stift **✎** tauschen zwei offene Spiele einer Runde je ein Paar, siehe
  [Gegner tauschen](../zeitplan.md#gegner-tauschen). Als Wiedersehen zählt hier, wenn zwei Personen schon
  einmal gegeneinander gespielt haben.

## Punktetabelle

Gewertet werden alle eingetragenen Sätze (Sieg / Niederlage / Unentschieden).

| Ereignis | Punkte / Zählung |
|---|---|
| Sieg (mehr Sätze gewonnen) | +2 Punkte, +1 Sieg |
| Unentschieden (gleich viele Sätze) | je +1 Punkt |
| Walkover / Aufgabe zugunsten eines Teams | +2 Punkte, +1 Sieg, aber **kein** Spielzähler |
| Gespieltes (normales) Ergebnis | zählt als +1 „Spiel" pro Spieler |

Spalten der **Ergebnistabelle (Freizeitmodus)**: `Platz`, `Spieler`, `Spiele`, `Siege`,
`Punkte`; sortiert nach Punkten, dann Siegen, dann Name.

## Stolperfallen

- Der Spielzähler (Grundlage der fairen Auslosung) wird beim **ersten** Eintragen eines
  normalen Ergebnisses erhöht und beim Löschen wieder verringert; Walkover/Aufgabe zählen
  **nicht** als gespieltes Spiel.
- Der Zeitplan hält die konfigurierten Spielzeiten ein, überspringt Plätze, auf denen schon
  andere Spiele liegen, und beachtet die Verfügbarkeiten der Spieler. Was nicht mehr passt,
  rückt in den nächsten freien Zeitraum.
- Wird der Ergebnistyp auf Walkover/Aufgabe gestellt, werden die Satzfelder
  gesperrt/geleert.
