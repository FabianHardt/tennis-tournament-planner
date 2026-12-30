# Ergebnisse eintragen

Ergebnisse werden in allen Spielmodi nach demselben Prinzip erfasst: pro Satz zwei
Zahlenfelder (Spiele Team 1 : Spiele Team 2). Über die Auswahl **Ergebnistyp** lässt sich
statt eines normalen Ergebnisses ein Walkover oder eine Aufgabe festhalten. Die
Detailseite **Ergebnis bearbeiten** (aus dem [Spielplan](spielmodi/jeder-gegen-jeden.md))
bietet zusätzlich Live-Plausibilitätshinweise.

!!! warning "Nur für Turnierleitung und Spielbetrieb"
    Ergebniseingabe und -bearbeitung sind überall der Turnierleitung und dem Spielbetrieb vorbehalten. Nicht angemeldete
    Nutzer sehen „Sie müssen angemeldet sein, um Ergebnisse zu bearbeiten."

## Ergebnis eintragen (Detailseite)

1. **Ergebnistyp** wählen: **Normal**, den Sieg eines Teams
   durch Nichtantreten oder Aufgabe des Gegners.
2. Bei „Normal" die Sätze eintragen: **Satz 1** (Pflicht), je nach Format **Satz 2** und
   **Satz 3** bzw. **Match-Tiebreak**.
3. Auf **Speichern** klicken. **Ergebnis entfernen** löscht das Ergebnis komplett,
   **Zurück** führt ohne Speichern zurück.

## Am Handy

- In [Endrunde](spielmodi/ko.md), Schweizer System und Freizeit steht jedes Spiel wie auf einer
  Anzeigetafel: die beiden Teams untereinander, daneben je Satz eine Spalte. Beim Antippen
  öffnet sich die Zifferntastatur.
- **Ergebnisse speichern** bleibt am unteren Bildschirmrand stehen.
- Schon gespielte Spiele sind ausgeblendet. **Gespielte Spiele anzeigen** holt sie für eine
  Korrektur zurück.
- Im Spielplan steht unter **Nach Zeit** das nächste offene Spiel oben. **Ergebnis eintragen**
  führt zur Detailseite, danach geht es zurück an den Anfang der Liste. Den Termin änderst du
  über den Stift ✎ (auch am Desktop).

## Ergebnistypen

| Typ | Bedeutung | Auswirkung |
|---|---|---|
| **Normal** | Regulär ausgespieltes Ergebnis | Sätze werden gewertet, Sieger nach Satzanzahl |
| **Walkover (W.O.) — Team X** | Team X gewinnt kampflos (Gegner nicht angetreten) | Team X ist Sieger; keine Sätze/Games in der Statistik |
| **Aufgabe — Team X** | Team X gewinnt durch Aufgabe des Gegners | Wie Walkover: Team X Sieger, ohne Games/Sätze |

!!! note "Wer im Auswahltext steht, gewinnt"
    „Walkover — Müller & Meier" bedeutet: **dieses Team gewinnt**. Bei Walkover/Aufgabe
    werden die Satzfelder automatisch deaktiviert und geleert.

## Scoring-Formate

Das Zählformat wird je [Kategorie](kategorien.md) festgelegt und bestimmt, welche
Satzfelder erscheinen und wie der Sieger ermittelt wird:

| Auswahl im UI | Bedeutung | Sieger-Ermittlung |
|---|---|---|
| **Best of 3** | Zwei Gewinnsätze, dritter Satz bei 1:1 | Mehr gewonnene Sätze |
| **Langer Satz bis 9** | Ein langer Satz bis 9 | Höherer Spielstand im Satz |
| **1 Satz** | Nur ein Satz | Nur Satz 1 wird gewertet |
| **Match-Tiebreak** | Satz 1 + 2 normal, bei 1:1 entscheidet der Match-Tiebreak (drittes Feld) | Bei Satzgleichstand entscheidet der Tiebreak |
| **Kurzsets bis 4** | Kurze Sätze bis 4 (Logik wie Best of 3) | Mehr gewonnene Sätze |

Bei „1 Satz" und „Langer Satz bis 9" zeigt die Detailseite zunächst nur Satz 1. Wurde doch
länger gespielt, öffnet **Weitere Sätze eintragen** die übrigen Felder. Bei „Match-Tiebreak" heißt das
dritte Feld **Match-Tiebreak** statt „Satz 3".

## Plausibilitätshinweise (nur Detailseite)

Beim Tippen zeigt die Seite gelbe Warnhinweise (blockiert das Speichern **nicht**), z. B.:

- Gleichstand in einem Satz (kein Gewinner bestimmbar) – blockiert das Speichern, wenn in der
  Konfiguration kein Unentschieden erlaubt ist,
- ungewöhnliche Sätze (mehr als 7 Spiele; bei 7 nur 7:5/7:6; ein langer Satz, der nicht bis 9 geht),
- ein dritter Satz/Match-Tiebreak, obwohl bereits 2:0 in Sätzen führt.

## Sieger nachträglich ändern

Gewinnt in der Endrunde oder Trostrunde nach einer Korrektur das andere Team, passt die schon angelegte nächste
Runde nicht mehr. Die App fragt dann vor dem Speichern nach und zeigt, was sich ändert.

- **Anderer Sieger:** Mit **Ergebnis speichern und anpassen** setzt sie in der nächsten Runde die richtigen Teams
  ein. Uhrzeit und Platz bleiben. Kann jemand dann nicht, steht das dabei, und du änderst danach den Termin.
- **Ergebnis entfernt:** Die Spiele der nächsten Runde entfallen, ihre Termine bleiben reserviert. Stehen alle
  Sieger fest, legt die App sie neu an.

Hat ein betroffenes Spiel schon ein Ergebnis oder ist es auf einen Platz gerufen, speichert die App nichts. Entferne
dann zuerst dieses Ergebnis oder nimm den Aufruf zurück, und trage das richtige Ergebnis danach noch einmal ein.

## Stolperfallen

- **Immer beide Zahlen eintragen:** Fehlt in einem Satz eine Zahl oder ein Satz davor,
  erscheint „Ergebnis unvollständig" und das gespeicherte Ergebnis bleibt unverändert.
- **Unentschieden:** Ist es in der [Konfiguration](konfiguration.md) ausgeschaltet, lassen
  sich 6:6 in einem Satz oder 1:1 nach Sätzen nicht speichern. Trage das Ergebnis dann erst
  ein, wenn der Sieger feststeht, oder wähle bei einem Abbruch den Typ „Aufgabe".
- **Alle Felder leer** löscht bei Typ „Normal" das Ergebnis (Meldung „Ergebnis entfernt").
- **Falsch eingetragen?** Unter [Änderungen](aenderungen.md) nimmt die Turnierleitung es zurück.
- **Falscher Sieger in der Endrunde:** Trag einfach das richtige Ergebnis ein, siehe
  [Sieger nachträglich ändern](#sieger-nachtraglich-andern).
- Nur **ganze Zahlen von 0 bis 99** sind erlaubt, sonst: „Bitte nur ganze Zahlen von 0 bis
  99 eingeben."
- In der KO- und Freizeit-Tabelleneingabe stehen die Satzfelder direkt in der Zeile. Die
  Detailseite mit den Live-Hinweisen erreichst du aus dem Spielplan über **Ergebnis
  eintragen**.
