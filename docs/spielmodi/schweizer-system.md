# Schweizer System – Regelwerk & Umsetzung

Eine Übersicht für den Turnierleiter: wie das Schweizer System grundsätzlich funktioniert und wie es konkret in dieser App umgesetzt ist.

## 1. Grundprinzip

Anders als beim Jeder-gegen-Jeden spielt beim Schweizer System niemand gegen alle anderen. Stattdessen gibt es eine feste Anzahl an Runden (bei euch konfigurierbar, z. B. 5 oder 6), und in jeder Runde werden Teams mit **ähnlichem bisherigen Erfolg** gegeneinander gelost. Wer bisher gut abschneidet, bekommt zunehmend stärkere Gegner; wer schwächer steht, spielt gegen ähnlich stehende Teams. Kein Team spielt zweimal gegen dasselbe Team (außer es lässt sich nicht vermeiden, siehe unten).

Das Ziel: Mit deutlich weniger Runden als bei Jeder-gegen-Jeden trotzdem eine aussagekräftige Rangliste ermitteln.

## 2. Konfiguration

- **Anzahl Runden**: in der Konfiguration einstellbar (`swiss_rounds`, Standard 5).
- Runden werden **nacheinander** freigeschaltet: Runde 2 lässt sich erst erzeugen, wenn alle Ergebnisse aus Runde 1 eingetragen sind (Ausnahme: Walkover/Aufgabe/Freilos zählen automatisch als „eingetragen").
- Die Paarungen einer Runde entstehen erst auf Klick: Die Turnierleitung findet auf der Rundenseite den Knopf **Paarungen für Runde N erzeugen**. Ein bloßer Seitenaufruf legt nichts an — sonst könnte schon ein Besuch der Adresse in einer Kategorie eine Swiss-Runde anlegen, die dort niemand spielt.
- Ist **Schweizer System aktivieren** in der [Konfiguration](../konfiguration.md) ausgeschaltet, ist die Seite auch über ihre Adresse nicht erreichbar.

## 3. Wie die Paarungen pro Runde entstehen

1. Alle Teams werden sortiert nach:
   1. **Punkte** (absteigend)
   2. **Satzdifferenz** (gewonnene minus verlorene Sätze, absteigend)
   3. **Spieldifferenz** (gewonnene minus verlorene Spiele/Games, absteigend)
   4. Zufall als letztes Tie-Break (relevant v. a. in Runde 1, wenn noch alle bei 0 Punkten stehen)
2. Daraus sucht das System die Paarungen mit den **kleinsten Punktabständen**: Punktgleiche Teams spielen gegeneinander, solange das ohne Wiederholung aufgeht. Bei gleichem Punktabstand entscheidet die Nähe in der Rangliste.
3. **Keine Wiederholungen**: Ein Team, das schon einmal gegen ein bestimmtes anderes Team gespielt hat (Ergebnis bereits eingetragen, oder Walkover/Aufgabe), bekommt diesen Gegner in einer späteren Runde nicht noch einmal zugelost.
4. Das System garantiert, dass **immer eine gültige Paarung ohne Wiederholung gefunden wird**, wenn eine existiert (es "probiert" notfalls verschiedene Kombinationen durch, statt bei der erstbesten Sackgasse ein Team ohne Gegner zu lassen). Nur falls wirklich keine wiederholungsfreie Paarung mehr möglich ist (extrem seltener Grenzfall bei sehr vielen Runden und wenigen Teams), wird ausnahmsweise eine Wiederholung zugelassen, damit trotzdem alle spielen.

Passt eine Paarung trotzdem nicht, tauscht die Turnierleitung über den Stift **✎** die Gegner zweier offener Spiele der Runde, siehe [Gegner tauschen](../zeitplan.md#gegner-tauschen). Wer spielfrei hat, bleibt spielfrei.

## 4. Punktevergabe

| Ergebnis | Punkte |
|---|---|
| Sieg (mehr Sätze gewonnen) | 2 Punkte |
| Unentschieden (gleiche Satzzahl) | je 1 Punkt |
| Niederlage | 0 Punkte |
| Walkover (Gegner nicht angetreten) | 2 Punkte für das antretende Team, keine Satz-/Spielstatistik |
| Aufgabe (Spiel abgebrochen) | 2 Punkte für das nicht aufgebende Team, keine Satz-/Spielstatistik |
| **Freilos** (siehe unten) | 2 Punkte automatisch, keine Satz-/Spielstatistik |

Satz- und Spieldifferenz dienen nur als **Tiebreaker** in der Rangliste, nicht als eigenständige Wertung.

## 5. Freilos bei ungerader Teamanzahl

Bei einer **ungeraden** Anzahl Teams kann in jeder Runde ein Team keinen Gegner bekommen. Dafür gilt:

- Das Freilos geht an ein Team, das **noch kein Freilos** und noch **keinen kampflosen Sieg (W.O.)** hatte. So setzt möglichst niemand zweimal aus.
- Unter diesen Teams bekommt es das mit den **wenigsten Punkten**, bei Punktgleichheit das mit den **meisten gespielten Partien**. Danach entscheiden Satz- und Spieldifferenz, zuletzt das Los.
- Sind nur noch Teams übrig, die schon einmal ohne Spiel gewonnen haben, ist zuerst dran, wer noch kein Freilos hatte.
- Das Team mit Freilos bekommt automatisch **2 Punkte** gutgeschrieben (wie ein gewonnenes Match) — kein Nachteil in der Wertung.
- **Kein Team bekommt zweimal ein Freilos**, solange noch ein anderes Team übrig ist, das noch keins hatte. Bei z. B. 13 Teams und 6 Runden bedeutet das: 6 verschiedene Teams bekommen je einmal ein Freilos, 7 Teams spielen alle 6 Runden.
- Oben auf der Seite steht, womit jedes Team rechnen kann, zum Beispiel: „13 Teams, 6 Runden: 6 Teams haben je ein Freilos und spielen 5-mal, 7 Teams spielen 6-mal."
- Freilos-Zeilen erscheinen in der Rundenübersicht deutlich markiert („Freilos — 2 Punkte automatisch vergeben") und benötigen keinen Termin/Platz.

## 6. Rangliste / Tabelle

Die Tabelle sortiert nach genau denselben Kriterien wie die Paarungslogik:

1. Punkte
2. Satzdifferenz
3. Spieldifferenz
4. Teamname (alphabetisch, als letzter Tiebreaker)

Die Tabelle aktualisiert sich automatisch, sobald Ergebnisse eingetragen werden — auch während eine Runde noch läuft.

## 7. Ergebnistypen im Detail

Beim Eintragen eines Ergebnisses kann der Typ eines Matches umgestellt werden:

- **Normal**: reguläres Ergebnis, Satz-für-Satz eintragen.
- **W.O. (Walkover)**: ein Team ist gar nicht angetreten — 2 Punkte für den Gegner, keine Sätze nötig.
- **Aufgabe**: Spiel wurde während des Spiels abgebrochen — 2 Punkte für das nicht aufgebende Team.

Freilos ist **kein** manuell wählbarer Typ — es wird automatisch beim Erstellen der Runde vergeben, falls nötig.

## 8. Zeitplan-Erstellung

Für jede Runde kann automatisch ein Zeitplan (Startzeit, Platz) erzeugt werden:

- Berücksichtigt das konfigurierte tägliche Zeitfenster (weicht bei Bedarf automatisch auf den nächsten Turniertag aus, statt Spiele außerhalb der erlaubten Zeiten zu planen).
- Berücksichtigt individuelle **Zeit-Einschränkungen einzelner Spieler** (siehe „Verfügbarkeiten"): Spiele betroffener Teams werden automatisch in einen späteren freien Slot verschoben.
- Freilos-„Spiele" werden dabei automatisch übersprungen (kein Termin/Platz nötig).
- Kann ein Spiel trotz Verschiebung innerhalb von 30 Tagen nicht konfliktfrei eingeplant werden, wird das der Turnierleitung gemeldet und muss manuell nachgetragen werden.

## 9. Praktisches Beispiel

**13 Teams, 6 Runden konfiguriert:**

- Jede Runde: 6 reguläre Paarungen + 1 Freilos.
- Über alle 6 Runden: 6 verschiedene Teams bekommen je ein Freilos (2 Punkte geschenkt), 7 Teams spielen alle 6 Runden regulär durch.
- Kein Team trifft im Turnierverlauf zweimal auf denselben Gegner (außer im theoretischen Grenzfall, dass keine wiederholungsfreie Paarung mehr möglich wäre).
- Endstand nach Runde 6: Rangliste nach Punkten → Satzdifferenz → Spieldifferenz → Teamname.
