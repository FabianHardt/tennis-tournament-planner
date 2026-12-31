# Kategorien

Eine **Kategorie** (im System „Division") ist die oberste Organisationseinheit des
Turniers – z. B. „Herren Doppel Ü40" oder „Damen Einzel". Alle Spieler, Teams, Gruppen,
Spielpläne und Ergebnisse gehören immer zu genau einer Kategorie. Über die farbige
**Tab-Leiste** direkt unter dem Menü schaltest du zwischen den Kategorien um; die gerade
gewählte ist die **aktive Kategorie**.

!!! warning "Nur für die Turnierleitung"
    Das Anlegen und Verwalten von Kategorien ist der Turnierleitung vorbehalten. Alle anderen
    Zugänge werden auf die Startseite umgeleitet.

## Neue Kategorie anlegen

1. Öffne im Menü **Verwaltung → Kategorien** die Verwaltungsseite.
2. Im Kasten **Neue Kategorie** unter **Kategoriename** einen Namen eingeben
   (z. B. „Damen 40").
3. Bei **Farbe** eine Farbe wählen – sie erscheint später als farbiger Punkt in der
   Tab-Leiste, damit sich Kategorien optisch unterscheiden.
4. Auf **Anlegen** klicken. Die neue Kategorie erscheint sofort in der Liste darunter.

## Kategorie bearbeiten

![Einstellungen einer Kategorie](assets/bilder/kategorien.png)

Jede Kategorie hat einen eigenen Abschnitt mit direkt editierbaren Feldern. **Alle Änderungen
werden sofort gespeichert**, sobald du das Feld verlässt – es gibt keinen Speichern-Button.

| Feld | Bedeutung |
|---|---|
| **Farbe** | Farbfeld anklicken und Farbe wählen |
| **Mindestalter Team** | Mindest-**Alterssumme** der zwei jüngsten Teamspieler (in Jahren); `0` = keine Grenze |
| **Weiter je Gruppe** | Anzahl der Teams pro Gruppe, die ins KO-Bracket aufsteigen. Möglich sind 2, 3 und 4, je nach Zahl der Gruppen, siehe [Setzen & Weiterkommen](spielmodi/ko.md#setzen-weiterkommen). Passt der Wert nicht zu den Gruppen, sagt die App das gleich |
| **Finaltermin** | Datum und Uhrzeit, zu der das Finale dieser Kategorie stattfinden soll – die Zeit, die du ankündigen kannst. Leer lassen (oder ✕) heißt: kein fester Termin, die KO-Phase läuft durch. Siehe [Zeitplan](zeitplan.md#feste-finaltermine-showtime) |
| **Spielformat Gruppe / Endrunde** | Zwei Auswahlfelder: **Spielformat Gruppe** legt das Format der Gruppenphase (und der Platzierungs-Round-Robins) fest, **Spielformat Endrunde** optional ein abweichendes Format nur für die KO-Bracket-Spiele. *Best of 3*, *Langer Satz bis 9*, *1 Satz*, *Match-Tiebreak* oder *Kurzsets bis 4* (siehe [Ergebnisse eintragen](ergebnisse.md#scoring-formate)). Die Auswahl **„wie Gruppe"** übernimmt das Gruppenformat. So lässt sich z. B. Gruppenphase *Langer Satz bis 9* mit KO *Best of 3* kombinieren |
| **Disziplin** | *–*, *Herren Einzel*, *Herren Doppel*, *Damen Einzel*, *Damen Doppel*, *Mixed Doppel*. Steuert die Geschlechts- und Team-Regeln |
| **Altersklasse** | freies Textfeld (max. 30 Zeichen), z. B. „Ü35" |

Neben dem Namen steht „gerade ausgewählt", wenn die Kategorie die aktive ist.

!!! note "Disziplin nachträglich ändern"
    Passt das Geschlecht bereits zugeordneter Spieler nicht mehr zur neuen Disziplin,
    werden diese auf der [Spieler-Seite](spieler.md) als Fehlzuordnung markiert.

## Aktive Kategorie wählen (Tab-Leiste)

Direkt unter der Navigationsleiste liegt die farbige **Kategorie-Tab-Leiste**. Jeder
Reiter zeigt Disziplin und Altersklasse (bzw. den Namen, wenn beides fehlt). Ein Klick
macht diese Kategorie zur aktiven Kategorie; du bleibst dabei auf der gleichen Seite.

## Kategorie löschen

Unter jeder Kategorie gibt es zwei Buttons:

- **Löschen** – löscht die Kategorie nur, wenn sie **keine Daten** mehr enthält (keine
  Spieler, Anmeldungen, Teams, Gruppen, Spiele oder reservierten KO-Termine). Sonst: „Kategorie enthält noch Daten und kann
  nicht gelöscht werden."
- **Mit allen Daten löschen** (rote Schrift) – löscht die Kategorie **inklusive aller**
  Spieler-Zuordnungen, Teams, Gruppen, Spiele und Ergebnisse. Vorher fragt die App nach.

!!! danger "Unwiderruflich"
    „Mit allen Daten löschen" kann nicht rückgängig gemacht werden.

## Stolperfallen

- Kategorienamen müssen **eindeutig** sein.
- Feld-Änderungen speichern **automatisch** – kein Speichern-Knopf.
- Löschst du die gerade aktive Kategorie, wird die Auswahl zurückgesetzt.
