# Zeitplan & Plätze

Auf der Seite **Spielplan** weist du den Gruppenspielen (Jeder-gegen-Jeden) automatisch
Startzeiten und Plätze zu.

!!! note "Zwei Ansichten"
    Der Menüpunkt **Spielplan** öffnet die Ansicht **Nach Zeit**: oben die Spieltage,
    darunter die Uhrzeiten mit allen Spielen. Dort werden Uhrzeiten und Plätze gesetzt und
    Ergebnisse eingetragen.
    **Nach Gruppe** zeigt je Gruppe den aktuellen Stand und eine Kreuztabelle („wer gegen
    wen, wie ausgegangen“). Die Zahlen über den Spalten sind die Nummern vor den Teams.

Individuelle [Spieler-Verfügbarkeiten](spieler.md#verfugbarkeiten-zeitliche-einschrankungen)
und das konfigurierte tägliche Zeitfenster werden dabei automatisch berücksichtigt.

!!! warning "Nur für die Turnierleitung"
    Zeitplan setzen, entfernen und einzelne Uhrzeiten ändern sind der Turnierleitung vorbehalten.

!!! tip "Am Handy"
    Dort hat der Spielplan zwei Reiter. **Nach Zeit** zeigt die offenen Spiele aller Gruppen
    in der Reihenfolge, in der sie anstehen, gespielte stehen eingeklappt darunter.
    **Nach Gruppe** zeigt je Gruppe den aktuellen Stand und ihre Spiele. Turnierleitung und
    Spielbetrieb tragen in beiden Reitern Ergebnisse ein, den Termin ändert die Turnierleitung unter **Nach Zeit** über **Ändern / Tauschen**.

!!! tip "Am Turniertag"
    Wird ein Platz früher oder später frei als geplant, hilft [Plätze](plaetze.md) beim Vergeben.
    Der Zeitplan bleibt dabei unverändert.

## Zeitplan automatisch setzen

![Spielplan nach Zeit](assets/bilder/spielplan.png)

Im Kasten **Zeitplan erstellen** die Felder ausfüllen:

| Feld | Bedeutung |
|---|---|
| **Startdatum** | Erster Turniertag (vorbelegt mit dem konfigurierten Turnierbeginn) |
| **Startzeit** | Uhrzeit des ersten Slots (vorbelegt mit dem Standard-Spielbeginn) |
| **Dauer (Min.)** | Länge eines Zeit-Slots je Spiel, Standard 60 Min. |

Verplant wird auf den **Plätzen aus der [Konfiguration](konfiguration.md#platze)**. Das Formular
zeigt sie an und verlinkt dorthin. Ist dort nichts eingetragen, weist die App darauf hin und
plant nicht.

Mit **Zeitplan setzen** verteilt das System alle Gruppenspiele slotweise auf die Plätze.
Der Algorithmus stellt sicher:

- Kein Team spielt zwei Partien gleichzeitig.
- Ein Platz ist pro Slot nur einmal belegt.
- Ein Spiel wird in einen späteren Slot (notfalls auf den nächsten Turniertag) verschoben,
  wenn ein beteiligter Spieler laut hinterlegter Verfügbarkeit zu dieser Zeit nicht kann.
- Reicht ein Tag nicht, wird beim nächsten laut Konfiguration gültigen Zeitfenster am
  Folgetag weitergemacht.

Mit **Zeitplan entfernen** werden nur die Zeiten und Plätze geleert – die Paarungen
bleiben erhalten.

## Zeitfenster (Konfiguration)

Das Zeitfenster stammt aus der [Konfiguration](konfiguration.md): Standard-Spielbeginn und
-ende gelten als Fallback für jeden Tag; alternativ können pro Turniertag individuelle
Zeiten hinterlegt sein, die Vorrang haben. Neben der Überschrift **Zeitplan erstellen**
zeigt ein **i**-Symbol beim Überfahren mit der Maus oder Antippen die **Eingestellten
Spielzeiten**.

## Einzelne Uhrzeit nachträglich ändern

An jedem offenen Spiel steht für die Turnierleitung der Knopf **Ändern / Tauschen**, in der Ansicht **Nach Zeit**
und in der Endrunde auch an reservierten Terminen. Im Schweizer System und im Freizeitmodus ist es der
Stift **✎** neben der Uhrzeit. Die Seite bietet für den Termin diese Wege:

- **Termin mit einem anderen Spiel tauschen:** Beide Spiele tauschen Uhrzeit und Platz, auch über Kategorien hinweg.
- **Auf einen freien Termin legen:** freie Uhrzeiten und Plätze im Turnierzeitraum.
- **Mit den folgenden Runden verschieben:** nur in der Endrunde. Spiele, die auf das Ergebnis warten, rücken
  mit nach hinten, zum Beispiel Halbfinale und Finale nach einem späteren Viertelfinale.
- **Termin selbst eintragen:** Datum, Uhrzeit und Platz frei wählen. Ohne Datum und Uhrzeit wird der Termin entfernt.

Die App schlägt höchstens fünf Spiele und fünf freie Termine vor, die nächstgelegenen zuerst. Vorgeschlagen
wird nur, was alle Regeln unten ohne Warnung erfüllt; wer zu der Zeit nicht kann, taucht nicht auf. Gibt es
keinen Vorschlag, steht der Grund dabei. Beim Verschieben mit den folgenden Runden sind es höchstens drei
Vorschläge. Folgespiele behalten ihren Termin, wenn die Pause davor reicht, sonst bekommen sie den nächsten
freien, notfalls am nächsten Tag. Wer dort spielt, steht noch nicht fest: Kann später jemand nicht, meldet
die App das wie gewohnt. Ein angekündigtes Finale verschiebt sie nicht. Vor dem Speichern zeigt die App für alle betroffenen Spiele den
bisherigen und den neuen Termin. Hat sich der Plan inzwischen geändert, wird nichts gespeichert und die App
fragt noch einmal nach.

Vor dem Speichern prüft die App den neuen Termin gegen den Plan aller Kategorien. Das gilt genauso für
reservierte Termine und Spiele der [Endrunde](spielmodi/ko.md) und für das
[Schweizer System](spielmodi/schweizer-system.md).

| Das wird geprüft | Folge |
|---|---|
| Platz oder Spieler ist schon in einem anderen Spiel | wird nicht gespeichert |
| Falsche Reihenfolge in der Endrunde, z. B. ein Halbfinale vor seinem Viertelfinale | wird nicht gespeichert |
| Beginn nach dem letzten Finale des Turniers | wird nicht gespeichert |
| Das Spiel hat schon ein Ergebnis | der Termin lässt sich nicht mehr ändern |
| Ein Spieler kann zu der Zeit nicht | Warnung |
| Außerhalb der Spielzeiten des Tages oder nach dem Turnierende | Warnung |
| Gruppenspiel nach dem Ende der Gruppenphase | Warnung |
| Finale nicht zur angekündigten Zeit | Warnung |

Bei einer Warnung zeigt die App den bisherigen und den neuen Termin und speichert erst nach
**Trotzdem speichern**. Als Spieldauer gilt die Angabe aus der Konfiguration. Spiele mit Ergebnis belegen
ihren Platz nicht mehr.

!!! tip "Mehrere Spiele betroffen?"
    Nach einer Regenpause hilft [Viele Spiele verschieben](verschieben.md).

## Gegner tauschen

Auf derselben Seite lassen sich unter **Gegner tauschen** die Paarungen zweier offener Spiele einer Runde
ändern: Je ein Team wechselt in das andere Spiel, Uhrzeit und Platz bleiben beim Spiel. Das geht in der
[Endrunde](spielmodi/ko.md), in der Trostrunde im K.-o.-System, im
[Schweizer System](spielmodi/schweizer-system.md) und im [Freizeitmodus](spielmodi/freizeit.md). Dort
wechseln ganze Paare.

Die App schlägt höchstens fünf Tausche vor: zuerst solche ohne Wiedersehen, dann die mit der kleinsten
Verschiebung. Darunter wählst du selbst, welches Team mit welchem tauscht. Auch hier zeigt die App vor dem
Speichern beide Spiele mit bisheriger und neuer Paarung.

| Das wird geprüft | Folge |
|---|---|
| Ein Spieler hätte zur selben Zeit zwei Spiele, auch in einer anderen Kategorie | wird nicht gespeichert |
| Eines der Spiele hat schon ein Ergebnis oder die nächste Runde ist schon ausgelost | Gegner bleiben |
| Ein neu eingesetzter Spieler kann zu der Zeit nicht | Warnung |
| Die beiden treffen in dieser Kategorie mehr als einmal aufeinander | Warnung |

Bei Gruppenspielen und anderen Runden, in denen jeder gegen jeden spielt, lässt sich nur der Termin tauschen.
Sonst gäbe es Spiele doppelt oder gar nicht. Auch im Finale und in Spielen um einen Platz bleiben die Gegner.

## KO-Phase über alle Kategorien planen

Im [KO-Bereich](spielmodi/ko.md) gibt es zu beiden Zeitplan-Formularen einen Gesamtlauf:

| Button | Wirkung |
|---|---|
| **Reservieren** | Termine der aktiven Kategorie, bevor die Paarungen feststehen |
| **Alle Kategorien reservieren** | dasselbe für alle Kategorien in einem gemeinsamen Lauf |
| **Planen** | bereits erzeugte KO-Spiele der aktiven Kategorie |
| **Alle Kategorien planen** | dasselbe für alle Kategorien gemeinsam |

Die Gesamtläufe **synchronisieren die Runden über alle Kategorien**: erst alle
Viertelfinals, dann alle Halbfinals, dann die Finals. Innerhalb einer Runde werden die
Kategorien über die Plätze verschränkt, sodass zu jeder Uhrzeit unterschiedliche Kategorien
gleichzeitig spielen – statt dass eine Kategorie ganze Zeitblöcke allein belegt.

Kategorien mit kleinerem Tableau steigen entsprechend später ein: Wer nur Halbfinale und
Finale hat, wartet, bis die Viertelfinals der größeren Kategorien gespielt sind.

!!! tip "Vorgaben einmal hinterlegen"
    Die Plätze kommen immer aus der [Konfiguration](konfiguration.md). Spieldauer und Pause
    je Runde sind von dort in den Formularen vorbelegt und lassen sich je Lauf ändern.

Auch die Reservierung hält sich an die konfigurierten Zeitfenster: Passt eine Runde nicht
mehr in den Turniertag, rückt sie auf den nächsten Tag statt in die Nacht.

!!! warning "Der Turnierzeitraum ist die Obergrenze"
    Geplant wird nur bis zum **Turnierende** aus der [Konfiguration](konfiguration.md).
    Was nicht mehr hineinpasst, bleibt ohne Termin und wird gemeldet – statt still auf
    Tage nach dem Turnier zu rutschen. Bei der KO-Reservierung bricht der Lauf mit einem
    Hinweis ab. Abhilfe: früher beginnen, mehr Plätze, kürzere Spieldauer oder das
    Turnierende verlängern.

### Feste Finaltermine (Showtime)

Halbfinale und Finale sind die Spiele, bei denen alle zuschauen sollen. Damit sich ihre
Uhrzeit ankündigen lässt, kann jede Kategorie unter [Kategorien](kategorien.md) einen
**Finaltermin** bekommen. Ist einer gesetzt, plant die KO-Reservierung darauf hin:

- Das **Finale** liegt exakt auf dem eingetragenen Termin.
- Die **Halbfinals** werden automatisch davor gelegt – so spät wie möglich, aber immer
  vollständig vor dem eigenen Finale.
- Alle **übrigen KO-Spiele** sind bis dahin abgeschlossen und werden **gleichmäßig** über
  die Zeit davor verteilt, damit keine langen Pausen entstehen, in denen nichts läuft.

Reichen die Plätze nicht für alle Halbfinals gleichzeitig, rückt eine **ganze Kategorie**
einen Slot nach vorn – nie nur eines ihrer beiden Halbfinals, damit beide Finalisten
dieselbe Pause vor dem Finale haben. Die Kategorien werden dabei gleichmäßig auf die
nötigen Slots verteilt, sodass in jedem Slot noch Plätze für Platzierungsspiele frei
bleiben.

Ein Beispiel mit vier Kategorien, sechs Plätzen, 60 Minuten Spieldauer, 15 Minuten Pause
und Finale um 17:00 Uhr:

| Uhrzeit | Was läuft |
|---|---|
| 09:00 / 10:50 / 12:40 | Viertelfinals aller Kategorien, gleichmäßig verteilt |
| 14:30 | Halbfinals der Kategorien 3 und 4 |
| 15:45 | Halbfinals der Kategorien 1 und 2 |
| **17:00** | **alle vier Finals** (plus Spiele um Platz 3, soweit Plätze frei sind) |

!!! note "Spiel um Platz 3"
    Das Spiel um Platz 3 wird von den Halbfinal-Verlierern bestritten und kann deshalb
    nicht vor dem Halbfinale liegen. Es wandert in den Finalblock. Sind dort nicht genug
    Plätze frei, rutscht es hinter die Finals – die angekündigte Finalzeit hat Vorrang.

!!! warning "Passt es nicht davor, bricht der Lauf ab"
    Wenn die Vorrunden nicht mehr vor das früheste Halbfinale passen, wird **nichts**
    reserviert und die App nennt die Uhrzeit, ab der es klemmt. Abhilfe: früher beginnen,
    mehr Plätze in der Konfiguration eintragen oder den Finaltermin später legen.

Ohne Finaltermin bleibt alles wie gehabt: Die Runden laufen direkt hintereinander durch.

### Trostgruppen

Beim Erzeugen des KO-Tableaus entstehen zusätzlich die **Trostgruppen** für die Teams,
die es nicht ins KO geschafft haben. Das sind keine KO-Spiele, sie werden aber direkt
mitterminiert. Bleiben Spiele ohne Termin, meldet die App, wie viele es sind.

## Ablaufplan-Export

Der **Ablaufplan** (PDF, Menü im KO-Bereich) listet alle Kategorien chronologisch zum
Abhaken. Steht für die KO-Phase noch gar kein Termin fest – weder Reservierungen noch
terminierte KO-Spiele –, reserviert der Export sie beim Abruf einmalig über alle Kategorien,
damit der Plan nicht ausgerechnet für das Turnierende leer bleibt. Parameter dafür sind die
Vorgaben aus der Konfiguration; ohne konfigurierte Plätze passiert nichts.

Sobald Termine existieren, rührt der Export sie nicht mehr an – von Hand angepasste Zeiten
bleiben also erhalten, egal wie oft das PDF abgerufen wird. Zwischen Gruppen- und KO-Phase
beginnt eine neue Seite, damit die Gruppen-Seiten am Spielleitertisch abgelegt werden können.

## Stolperfallen

- **Automatische Zeitplanung der Gruppenphase:** Der Kasten **Zeitplan erstellen** gilt
  nur für Gruppenspiele. Die KO-Phase wird im [KO-Bereich](spielmodi/ko.md) terminiert
  (siehe oben).
- **Nicht einplanbare Spiele:** Können wegen widersprüchlicher Verfügbarkeiten nicht alle
  Spiele platziert werden, meldet die App dies namentlich – diese Partien müssen manuell
  über „Uhrzeit bearbeiten" nachgetragen oder kampflos gewertet werden. Auf die Endrundentage
  legt die App sie nicht, wenn **Gruppenphase endet am** in der [Konfiguration](konfiguration.md)
  gesetzt ist.
- **Neu setzen überschreibt:** „Zeitplan setzen" setzt vorher alle bestehenden Zeiten/Plätze
  der Kategorie zurück und plant komplett neu.
