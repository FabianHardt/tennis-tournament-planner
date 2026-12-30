# Ablaufplan für die Turnierleitung

Der **Ablaufplan** ist der Zettel für die Turnierleitung: alle Spiele **aller Kategorien**
in einer chronologischen Liste, als PDF zum Ausdrucken. Er beantwortet die häufigste Frage am
Turniertag – „wann und auf welchem Platz spiele ich?" – ohne dass man zwischen den Kategorien
hin- und herwechseln muss.

Zu finden unter **Verwaltung → Export → Ablaufplan** (nur für die Turnierleitung).

## Aufbau

Pro Turniertag eine Überschrift, darunter je Anspielzeit ein Block mit allen Spielen, die zu
dieser Uhrzeit starten – über alle Kategorien hinweg, sortiert nach Platznummer.

Jedes Spiel steht als kleiner Block:

```
▌ Platz 1 · Damen · Gruppe A, Runde 1                            ☐ auf Platz
▌   Petra Horn & Susanne Rosenbaumer
▌   Juliana Wieland & Kerstin Seidel
▌   Ergebnis:  ____ : ____    ____ : ____    ____ : ____
```

- Der farbige Balken links zeigt die **Kategorie** (dieselbe Farbe wie in den Kategorie-Tabs).
- Das Kästchen **auf Platz** ist zum Abhaken, sobald die Paarung tatsächlich spielt.
- Die drei Ergebnisfelder sind für Satz 1 bis 3 gedacht, wenn gerade kein Rechner in der Nähe
  ist. Ein bereits eingetragenes Ergebnis wird stattdessen ausgedruckt – so sieht man sofort,
  was schon erfasst ist.
- Reicht eine Seite nicht, werden Tages- und Uhrzeit-Überschrift auf der nächsten Seite mit
  dem Zusatz **(Fortsetzung)** wiederholt. Unten steht „Seite X von Y".

Spiele ohne Datum/Uhrzeit stehen am Ende unter **Noch ohne Termin**, KO-Spiele dort nach
Runde geordnet (Achtelfinale vor Finale).

## Reservierte KO-Termine

Solange die KO-Paarungen noch nicht feststehen, erscheinen dafür **Platzhalter** — sofern auf
der [KO-Seite](spielmodi/ko.md#termine-der-ko-phase) Termine reserviert wurden. Sie stehen
chronologisch an ihrer Stelle, mit „(Platzhalter)" in der Kopfzeile und der strukturellen
Bezeichnung in Grau:

```
▌ Platz 1 · Herren · Viertelfinale 1 (Platzhalter)                ☐ auf Platz
▌   1. Gruppe A
▌   2. Gruppe B
▌   Ergebnis:  ____ : ____    ____ : ____    ____ : ____
```

Sobald das echte Spiel den Termin übernimmt, ersetzt die feststehende Paarung den Platzhalter
automatisch.

## Drucken

Das PDF öffnet sich im Browser und ist auf **A4 hoch** ausgelegt; einfach über den
Druckdialog ausgeben. Es enthält den Stand-Zeitstempel im Kopf – nach Änderungen am Zeitplan
also besser neu erzeugen als eine alte Ausgabe weiterzuverwenden.

!!! tip
    Die Platzzuordnung steht im Ablaufplan immer, auch wenn in der
    [Konfiguration](konfiguration.md) **Plätze für Teilnehmer** auf „Nie“ steht – der
    Plan ist ein Dokument für die Turnierleitung, keine öffentliche Ansicht.
