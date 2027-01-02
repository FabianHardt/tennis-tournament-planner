# KO-Phase (Knockout)

Die KO-Phase baut auf den Gruppenergebnissen auf: Die besten Teams jeder Gruppe ziehen ins
Ausscheidungsturnier ein, das als grafischer Turnierbaum dargestellt wird. Spätere Runden
(Halbfinale, Finale, Platzierungsspiele) entstehen automatisch, sobald die vorherige Runde
vollständig eingetragen ist.

## Ablauf

1. Zuerst die [Gruppenphase](jeder-gegen-jeden.md) vollständig spielen und Ergebnisse
   eintragen, damit die Gruppentabellen feststehen.
2. Menü **Endrunde** öffnen.
3. Unter **Zeitplan der Endrunde** auf **KO-Phase starten** klicken. Es werden die Erstrundenspiele
   angelegt und terminiert, parallel die Platzierungsspiele (Trostrunden) für die nicht qualifizierten Teams.
4. Ergebnisse unter **Ergebnisse eingeben** in die Satz-Felder eintragen und mit
   **Ergebnisse speichern** sichern.
5. Sobald eine Runde komplett ist, erzeugt die App beim Speichern automatisch die nächste
   Runde. Turnierbaum und **Platzierungen** aktualisieren sich entsprechend. Bei
   jedem Platz steht, durch welches Spiel er entschieden wurde. Plätze einer noch laufenden
   Trostrunde sind als „vorläufig" markiert.

!!! warning "Nur für die Turnierleitung"
    Erzeugen kann nur die Turnierleitung, Ergebnisse trägt auch der Spielbetrieb ein. Gäste sehen nur Baum und
    Platzierungen.

## Setzen & Weiterkommen

- Wie viele Teams je Gruppe weiterkommen, steuert die Einstellung **Weiter je Gruppe**
  (`ko_per_group`) der [Kategorie](../kategorien.md) (Standard 2).
- Die Erstrunde wird per **Überkreuz-Paarung** gebildet: Platz 1 einer Gruppe trifft auf
  Platz 2 der Nachbargruppe usw.
- Geht die Zahl der Teams nicht auf, haben die besten in der ersten Runde ein **Freilos**, siehe
  [Drei Gruppen](#drei-gruppen) und [Sechs oder zwölf Teams](#sechs-oder-zwolf-teams).
- Der Rundenname der ersten Runde ergibt sich aus der Anzahl der Erstrundenspiele:
  2 → Halbfinale, 4 → Viertelfinale, 8 → Achtelfinale.

| Gruppen | 2 weiter | 3 weiter | 4 weiter |
|---|---|---|---|
| **2** | Halbfinale (4 Teams) | Viertelfinale mit 2 Freilosen (6) | Viertelfinale (8) |
| **3** | Viertelfinale mit 2 Freilosen (6) | – | Achtelfinale mit 4 Freilosen (12) |
| **4** | Viertelfinale (8) | Achtelfinale mit 4 Freilosen (12) | Achtelfinale (16) |
| **8** | Achtelfinale (16) | – | – |

Passt die Einstellung nicht zu den Gruppen oder hat eine Gruppe zu wenige Teams, sagt die App das gleich bei der
Kategorie und noch einmal beim Start der KO-Phase. Reserviert wird dann nichts.

### Drei Gruppen

Kommen je zwei weiter, sind sechs Teams in der Endrunde. Die **zwei besten Gruppensieger haben im Viertelfinale ein
Freilos** und steigen im Halbfinale ein:

| Runde | Spiele |
|---|---|
| **Viertelfinale** | 1: die Zweiten aus den Gruppen des zweitbesten und des drittbesten Siegers · 2: drittbester Gruppensieger gegen den Zweiten aus der Gruppe des besten |
| **Halbfinale** | 1: bester Gruppensieger gegen Sieger Viertelfinale 1 · 2: zweitbester Gruppensieger gegen Sieger Viertelfinale 2 |
| **Um die Plätze** | Finale, Spiel um Platz 3 und Spiel um Platz 5 (Verlierer der Viertelfinals) |

Im Turnierbaum stehen die beiden in der Spalte **Viertelfinale** mit dem Vermerk **Freilos**, am Handy unter den
Spielen dieser Runde.

Welcher Gruppensieger der bessere ist, entscheiden Punkte, dann Satz- und Spieldifferenz, jeweils **je Spiel**.
So zählen auch verschieden große Gruppen gerecht. Kampflose Siege zählen bei den Differenzen nicht mit.

Die Gruppendritten spielen jeder gegen jeden um Platz 7–9, die Vierten um 10–12 und so weiter. Jedes Team hat nach
der Gruppenphase mindestens zwei Spiele, und Teams aus derselben Gruppe sehen sich frühestens in ihrem letzten Spiel
wieder. Bei verschieden großen Gruppen kann beides in der Trostrunde anders sein.

### Sechs oder zwölf Teams

- **Zwei Gruppen, je drei weiter:** Beide Gruppensieger haben im Viertelfinale ein Freilos. Die Zweiten spielen gegen
  den Dritten der anderen Gruppe.
- **Vier Gruppen, je drei weiter:** Die vier Gruppensieger haben im Achtelfinale ein Freilos. Die Zweiten spielen
  gegen einen Dritten aus einer anderen Gruppe. Ein Gruppensieger trifft frühestens im Finale auf ein Team seiner
  Gruppe.
- **Drei Gruppen, je vier weiter:** Freilos im Achtelfinale haben die drei Gruppensieger und der beste
  Gruppenzweite. Im Achtelfinale trifft niemand auf ein Team der eigenen Gruppe.

Bei zwölf Teams spielen die Verlierer des Achtelfinales in zwei Runden um Platz 9–12.

### Nächste Runden

**Automatisches Weiterkommen** (jeweils nach vollständigem Eintragen einer Runde):

- Achtelfinale → Viertelfinale (Sieger) + Verlierer-Viertelfinale (Verlierer), über Kreuz:
  Achtelfinale 1 gegen 5, 2 gegen 6, 3 gegen 7 und 4 gegen 8
- Viertelfinale → Halbfinale (Sieger) + Verlierer-Halbfinale für Plätze 5–8 (Verlierer)
- Halbfinale → Finale (Sieger) und Spiel um Platz 3 (Verlierer)
- Finale + Platz 3 fertig → Spiel um Platz 5 und Platz 7
- Bei 16 Teams zusätzlich eine komplette Verliererschiene für die Plätze 9–16, so hat jedes Team der Endrunde
  gleich viele Spiele

!!! note "Warum über Kreuz?"
    Wer schon in der Gruppe gegeneinander gespielt hat, soll sich möglichst spät
    wiedersehen: bei 8 Gruppen frühestens im Finale, bei 4 Gruppen mit je 4 Aufsteigern
    frühestens im Halbfinale.

!!! tip "Zu zweit Ergebnisse eintragen"
    Gespeichert werden nur Spiele, die auf der eigenen Seite geändert wurden. Ergebnisse,
    die inzwischen jemand anderes eingetragen hat, bleiben erhalten.

!!! note "Unentschieden blockiert das Weiterkommen"
    Der Sieger wird nach dem [Spielformat der Kategorie](../ergebnisse.md#scoring-formate)
    ermittelt. Ein Satzgleichstand (Unentschieden) verhindert das Weiterkommen – die App
    warnt: „Unentschieden bei … Spiel(en) … bitte eindeutigen Sieger eintragen". Ist
    Unentschieden in der [Konfiguration](../konfiguration.md) ausgeschaltet, wird es gar
    nicht erst gespeichert.

## Platzierungsspiele (Trostrunde)

Für nicht qualifizierte Teams werden automatisch Platzierungsspiele erzeugt:

- **Überkreuz-KO** (analog Hauptrunde), Langer Satz bis 9, bei 8:8 Tie-Break.
  Mit vier Spielen in der ersten Runde treffen danach die Sieger von Spiel 1 und 3 sowie 2 und 4 aufeinander. Der Dritte
  und der Vierte einer Gruppe sehen sich so frühestens im letzten Spiel der Trostrunde wieder.
  Die Verlierer spielen genauso weiter, um die hinteren Plätze. So hat jedes Team in der Trostrunde gleich viele
  Spiele, und jeder Platz wird ausgespielt: bei acht Teams drei Runden mit je vier Spielen.
  Ab vier Gruppen mit je sechs Teams spielen die Fünften und Sechsten auf dieselbe Art um die Plätze dahinter.
- **Jeder gegen Jeden** bei 3er-Gruppen, verschieden großen Gruppen und immer bei drei Gruppen: Die Dritten spielen
  unter sich, die Vierten unter sich und so weiter, mit eigener Tabelle und eigenen Plätzen. Wer dabei allein
  übrig bliebe, spielt mit denen davor: Bei Gruppen mit 5 und 4 Teams spielen die beiden Vierten und der Fünfte um
  Platz 7–9, die Dritten um Platz 5.

Die Überschrift **Trostrunde** nennt die Plätze, um die es geht: bei 8 Teams in der
Endrunde und 4 in der Trostrunde „Plätze 9–12". Bleiben danach noch Teams übrig, etwa die
Fünften bei 5er-Gruppen, spielen sie jeder gegen jeden unter **Weitere Plätze**.

Eingabe über **Ergebnisse Trostrunde eingeben** → **Ergebnisse
speichern**.

## Ansichten

![Turnierbaum der Endrunde](../assets/bilder/endrunde.png)

- **Turnierbaum** (Desktop) mit Verbindungslinien; noch offene Paarungen erscheinen als
  gestrichelte Platzhalter (z. B. „Sieger Halbfinale 1").
- **Mobile Tab-Ansicht** mit Reitern (Achtelfinale, Viertelfinale, Halbfinale, Finale,
  Platz 5–8, Platz 9–12, Platz 13–16). An
  jedem Spiel stehen Wochentag, Uhrzeit und – sofern freigegeben – der Platz.
- Kasten **Endgültige Platzierungen**; ein Platz erscheint erst,
  wenn er feststeht.
- Tabelle **Alle Spiele der Endrunde** mit Ergebnis oder „offen" (nur am großen
  Bildschirm; am Handy steckt dasselbe in den Reitern).

## Termine der KO-Phase

Die KO-Paarungen stehen erst nach der Gruppenphase fest — die Termine lassen sich aber
schon vorher festlegen. Dafür gibt es auf der KO-Seite den Block **Zeitplan der
Endrunde** (nur für die Turnierleitung). Die Einzelschritte 1 und 2 stehen dort unter **Erweitert**.

**Der normale Weg** ist **KO-Phase starten**: Paarungen und alle Termine in einem Zug. **Vorschau** zeigt vorher,
wie viele Plätze zu jeder Uhrzeit belegt sind, und speichert nichts.

Mit **Gleichmäßig verteilen** (voreingestellt) ist auf der Anlage durchgehend etwas los:

- **Finals** am Ende des letzten Turniertags, erst die Damen, dann die Herren, damit alle zusehen können. Endet der
  Tag um 18 Uhr, sind das bei 60 Minuten Spieldauer 15 und 16 Uhr. Ein bei der [Kategorie](../kategorien.md)
  eingetragener Finaltermin geht vor. Neben den Finals wird nur gespielt, wenn die Zeit sonst nicht reicht.
- **Halbfinals** am Tag davor, je Kategorie gleichzeitig und möglichst am Nachmittag.
- **Alle anderen Spiele** füllen die Zeit so, dass zu jeder Uhrzeit ähnlich viele Plätze belegt sind.
- **Zeit-Einschränkungen** der schon feststehenden Teams werden dabei beachtet.

Am besten zusammen mit **Für alle Kategorien** starten. Bei einer einzelnen Kategorie weichen ihre Spiele den schon
geplanten Terminen der anderen aus. Ohne Häkchen folgt Runde auf Runde, so früh wie möglich, und die Finals kommen
am Schluss.

!!! info "Nach dem letzten Finale beginnt kein Spiel mehr"
    Das gilt immer, auch ohne Häkchen und bei späteren Runden der Trostrunde. Passt ein Spiel nicht mehr davor, bleibt
    es ohne Termin, und die App nennt es. Von Hand lässt sich ebenfalls kein Spiel dahinter legen. Soll doch später
    gespielt werden, zuerst das letzte Finale verschieben. Die Regel greift, sobald jede Kategorie mit Endrunde einen
    Finaltermin hat.

**1. Termine reservieren** (vor dem Turnier): Startzeitpunkt, Spieldauer, Pause zwischen den
Runden angeben; die Plätze kommen aus der [Konfiguration](../konfiguration.md). Daraus wird der komplette Baum vorausberechnet und pro Spiel ein
Termin reserviert — mit der strukturellen Bezeichnung statt Namen, also „1. Gruppe A" gegen
„2. Gruppe B" in der ersten Runde und „Sieger Viertelfinale 1" in den späteren. Die Runden
liegen hintereinander, innerhalb einer Runde wird parallel auf die Plätze verteilt; Plätze,
die schon durch Spiele anderer Kategorien belegt sind, werden ausgelassen. Platzierungsspiele
(alle Spiele um die Plätze 5 bis 16) kommen per Häkchen dazu: eins bei drei Gruppen, vier, wenn die Endrunde mit dem
Viertelfinale beginnt, sechzehn beim Achtelfinale.

Damit ist der [Ablaufplan](../spielleiterplan.md) schon vor dem ersten Ballwechsel
vollständig: reservierte Termine erscheinen dort als Platzhalter, und Teilnehmer können
erfahren, wann ihr Spiel wäre, falls sie sich qualifizieren.

**2. KO-Spiele planen** (sobald das Tableau steht): verplant alle KO-Spiele ohne Termin.
Existiert für ein Spiel eine Reservierung mit derselben Runden-Bezeichnung, übernimmt es
genau diesen Termin — der Platzhalter wird dabei zum echten Spiel. Der Rest wird automatisch
auf die konfigurierten Plätze verteilt.

**Zeit-Einschränkungen:** Reservierungen kennen noch keine Teams. Sobald ein Spiel seinen Termin
übernimmt und jemand dann nicht kann, tauscht es mit einem Spiel derselben Runde oder weicht auf
einen freien Platz vor der nächsten Runde aus. Geht beides nicht, nennt die Meldung Spiel und Grund.
Beim Ändern von Hand gelten die Regeln unter
[Einzelne Uhrzeit nachträglich ändern](../zeitplan.md#einzelne-uhrzeit-nachtraglich-andern).

**Trostrunde:** **KO-Phase starten** gibt auch ihr Termine, auf den konfigurierten Plätzen und mit der
Spieldauer und Pause aus dem Formular. Sie beginnt frühestens nach dem letzten Gruppenspiel
der Kategorie und weicht den Terminen der Endrunde aus. Wird sie im K.-o.-System gespielt,
bekommt die nächste Runde ihren Termin, sobald die Ergebnisse der vorigen gespeichert sind.
Trostspiele, für die es keinen Termin gibt, nennt die Meldung mit Namen. Gruppenspiele ohne Termin
bleiben ohne Termin.

Beides lässt sich nachträglich korrigieren: in den Tabellen **Reservierte Termine** und
**Termine der KO-Spiele** sind Datum, Uhrzeit und Platz je Zeile editierbar, Reservierungen
einzeln oder komplett löschbar.

!!! note
    Der Gesamt-Planungslauf im Spielplan („alle Kategorien planen") betrifft weiterhin nur
    die Gruppenphase. KO-Termine werden bewusst hier gepflegt, weil sie erst später und in
    kleineren Schritten entstehen.

## Paarungen von Hand ändern

- **Gegner tauschen:** über **Ändern / Tauschen** an jedem offenen Spiel, auch in späteren Runden und in der
  Trostrunde. Die App schlägt passende Tausche vor, siehe [Gegner tauschen](../zeitplan.md#gegner-tauschen).
- **Andere Teams einsetzen:** unter **Manuelle Anpassung (1. Runde)**, solange in der Endrunde noch kein
  Ergebnis steht. Setzt du dabei ein Team mit Freilos ein, geht das Freilos an das Team, das es ersetzt.

## Stolperfallen

- Fehlen noch Gruppenergebnisse, warnt die Seite vor und nach dem Start. Die Paarungen
  entstehen dann aus einer unvollständigen Tabelle; ein nachgetragenes Ergebnis ändert sie
  nicht mehr von selbst.
- Ändert ein spät eingetragenes oder berichtigtes Gruppenergebnis die Tabelle so, dass andere
  Paarungen herauskämen, sieht die Turnierleitung auf allen Seiten eine **rote Warnung**. **Paarungen prüfen**
  zeigt je Spiel „Bisher“ und „Laut Tabelle“. **Paarungen anpassen** tauscht die Teams aus und
  behält die Termine. Kann jemand aus einem neuen Team zu der Zeit nicht, tauschen zwei betroffene
  Spiele derselben Runde ihren Termin. Hilft das nicht, nennt die Seite das Spiel und den Grund, und
  der Termin wird danach im Spielplan geändert. Anpassen geht, solange in den betroffenen Spielen
  noch kein Ergebnis steht. **Paarungen so lassen** blendet die Warnung aus, bis sich die Tabelle
  erneut ändert.
- Reservierungen sind an die Runden-Bezeichnung gebunden. Wird das KO-Tableau neu erzeugt,
  passen sie weiter — ändert sich aber die Gruppenanzahl (und damit die erste Runde), sollte
  man neu reservieren.
- Erneutes **KO-Phase starten** oder **KO-Spiele erzeugen** löscht die bestehende KO-Phase und legt sie anhand der
  aktuellen Gruppentabellen neu an. Stehen dort schon Ergebnisse oder läuft ein Spiel, nennt die App vorher, was
  verloren geht, und löscht erst nach der Bestätigung. Zurücknehmen lässt sich das nicht. Mit **Für alle Kategorien**
  bleiben solche Kategorien unverändert, und die Meldung nennt sie.
- Nächste Runden erscheinen erst, wenn **alle** Spiele der Vorrunde ein eindeutiges (nicht
  unentschiedenes) Ergebnis haben. Ändert sich danach ein Sieger, passt die App sie an, siehe
  [Sieger nachträglich ändern](../ergebnisse.md#sieger-nachtraglich-andern).
- Eine Endrunde gibt es nur mit zwei, drei, vier oder acht Gruppen. Sonst nennt die Meldung die Kategorie und den
  Grund unter „ohne Tableau übersprungen“.
- Hat bei acht Gruppen genau eine ein Team mehr als die anderen, bleibt es nach der Gruppenphase ohne Spiel und ohne
  Platz.
