# Anzeigetafel & Aushang

Die **Anzeigetafel** zeigt den laufenden Spieltag auf dem großen Bildschirm in der Halle. Der
**Aushang** führt Spieler per QR-Code zu ihrem eigenen Spielplan. Was sie dort sehen, steht im
[Handbuch für Spieler](/handbuch/mein-spielplan/).

## Anzeigetafel (Beamer und Fernseher)

Die **Anzeigetafel** ist eine Vollbild-Diashow, gedacht für Beamer oder Bildschirm in
der Halle.

!!! info "Nur für die Turnierleitung, nur am großen Schirm"
    Die Tafel liegt hinter dem Login und erscheint im Menü unter **Verwaltung**, nur an Rechnern und
    Tablets. Am Handy ist sie unbedienbar – wer sie dort aufruft, bekommt stattdessen
    Verweise auf Startseite, Spielplan und „Mein Spielplan". Oben rechts auf der Tafel
    steht ein **QR-Code**, über den Zuschauer direkt auf `/mein-spielplan` springen,
    ohne die Adresse abzutippen.

### Was angezeigt wird

Oben stehen immer Logo, Turniername, Uhrzeit und der Stand des Tages, zum Beispiel „14 von 24
gespielt“. Läuft eine [Durchsage](durchsage.md), steht sie dauerhaft darunter, während die Folien
weiterlaufen. Laufende Spiele sind dunkel hinterlegt, das Finale im Farbverlauf. Sieger erkennst du an
fetter Schrift und Häkchen.

![Anzeigetafel mit einer Gruppentabelle](assets/bilder/anzeigetafel.png)

- **Jetzt und gleich:** die laufenden und die nächsten Spiele aller Kategorien mit Uhrzeit und „läuft“,
  „aufgerufen“ oder „in 25 Min“. Diese Folie kommt nach jeweils drei anderen wieder. Rufst du Spiele
  unter [Plätze](plaetze.md) auf, zeigt sie, was wirklich läuft. Ob ein Platz dabeisteht, richtet sich
  nach **Plätze für Teilnehmer** in der [Konfiguration](konfiguration.md#wann-teilnehmer-platze-sehen).
- **Neue Ergebnisse:** die bis zu acht zuletzt eingetragenen Ergebnisse des Tages aus allen Kategorien.
- **Stand in der Gruppenphase:** je Gruppe die Tabelle mit Platz, Team, Spielen, Punkten und Sätzen.
- **Stand in der Endrunde:** die aktuelle und die nächste Runde. Offene Spiele zeigen ihre Uhrzeit, auch
  wenn die Teams noch nicht feststehen („Sieger Viertelfinale 1“). Steht ein Ergebnis schon unter „Neue
  Ergebnisse“, heißt es hier nur „gespielt“, der Sieger ist hervorgehoben.
- **Rund ums Turnier:** höchstens eine Folie je Durchlauf, beim nächsten Mal eine andere.
    - **Sieger:** die Plätze 1 bis 3 einer Kategorie, sobald Platz 1 feststeht. Am Tag eines Finales
      kommen nur noch Sieger, sobald es welche gibt.
    - **Termine:** die Spielzeit heute und die nächsten Termine aus der Konfiguration.
    - **Zahlen zum Turnier:** jeweils vier Kennzahlen, zum Beispiel Marathon-Match oder Tiebreaks.
    - **Ruhmeshalle:** die Plätze 1 bis 3 einer Kategorie aus einem früheren Turnier, nur mit Nachnamen.
      Sie erscheint nur, wenn sie eingeschaltet ist, siehe [Ruhmeshalle](turniere.md#ruhmeshalle).

Passt etwas nicht auf eine Folie, geht es auf der nächsten weiter, zum Beispiel „1/2“. Den ganzen Tag
zeigt die Tafel nicht, er steht im Spielplan am Handy.

### Bedienung (Knöpfe unter der Tafel)

| Element | Funktion | Taste |
|---|---|---|
| **Zurück** | vorherige Folie | ← |
| **Pause** / **Weiterlaufen** | Diashow anhalten/fortsetzen | Leertaste |
| **Weiter** | nächste Folie | → |
| **Langsam (15 s) / Normal (10 s) / Schnell (6 s)** | so lange steht jede Folie | – |
| **Vollbild** | Vollbildmodus | F |
| **Zum Spielplan** | zurück zum Spielplan | – |
| **Auslosung …** | zeigt die [Live-Auslosung](gruppen.md#live-am-beamer-zeigen) einer Kategorie, bis ihr Spielplan steht | – |

Im Vollbild sind die Knöpfe ausgeblendet. Bewege die Maus, dann erscheinen sie für drei Sekunden.
Außerhalb des Vollbilds hält die Tafel an, solange die Maus auf einer Folie liegt. Die gewählte
Standzeit merkt sich der Browser.

!!! tip "Dauerbetrieb"
    Seite einmal öffnen, **Vollbild** aktivieren, laufen lassen. Es gibt hier keine
    Kategorie-Umschaltung – alle Kategorien laufen nacheinander durch.

    Die Tafel **holt sich etwa jede Minute die aktuellen Daten**, damit frisch eingetragene
    Ergebnisse von allein erscheinen. Sie tauscht dabei nur die Folien aus und lädt die Seite
    **nicht** neu – deshalb bleibt der Vollbildmodus bestehen. Der Austausch passiert immer
    beim Folienwechsel, nie mitten im Bild, und die Stelle in der Rotation bleibt erhalten.
    Im Pausenmodus wird nicht aufgefrischt – wer gerade etwas liest, wird nicht unterbrochen.

!!! note "Große Bildschirme"
    Die Tafel wächst mit dem Bildschirm mit und ist für das übliche Breitbild (16:9) gemacht. Passen
    lange Teamnamen nicht auf eine Folie, wird die Schrift dort etwas kleiner.

## Aushang fürs Vereinsheim

Unter **Verwaltung → Export → Aushang „Wann spiele ich?“** gibt es ein A4-Blatt als PDF mit großem
QR-Code, der direkt zu „Mein Spielplan“ führt, dazu eine Anleitung in drei Schritten.

!!! warning "Auf der echten Turnierseite ausdrucken"
    Der Code führt zu der Adresse, unter der die Seite beim Ausdrucken geöffnet war. Vom
    eigenen Rechner (`localhost`) erzeugt, funktioniert er auf keinem anderen Gerät.
