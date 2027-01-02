# Konfiguration

Die **Konfiguration** (im Menü unter **Verwaltung**) ist ausschließlich für Admins zugänglich und steuert das gesamte
Turnier: Turnierdaten, Zeitfenster, aktive Turniermodi, Altersgrenze sowie die Parameter
für Schweizer System und Freizeitmodus. Alle Änderungen werden mit **Speichern**
übernommen (Meldung „Konfiguration gespeichert.").

!!! warning "Nur für Admins"
    Nicht-Admins werden mit „Nur Admins können die Konfiguration ändern." abgewiesen.

## Turnier

| Feld | Bedeutung |
|---|---|
| **Turniername** | Name des Turniers (z. B. „Tennis Turnier 2026") |
| **Willkommenstext** | Freitext für die Startseite; einfache HTML-Tags (`<br>`, `<b>`, `<i>`, `<a href=…>`) sind erlaubt |
| **Termine auf der Startseite** | Eine Zeile je Termin im Format `TT.MM. HH:MM \| Text`, z. B. `16.08. 18:00 \| Siegerehrung & Grillen`. Die Uhrzeit darf fehlen. Erscheint auf Startseite und Anzeigetafel; die Finaltermine der Kategorien kommen automatisch dazu. Anders als der Willkommenstext **kein HTML** – der Text wird immer als Text ausgegeben. Eine Zeile, die nicht ins Format passt, erscheint als reiner Hinweis ohne Datum, statt verschluckt zu werden |
| **Vereinslogo für Urkunden** | Freiwillig: PNG oder JPG mit höchstens 5 MB, am besten mit durchsichtigem oder weißem Hintergrund. Erscheint auf den [Urkunden](siegerehrung.md#urkunden) und gilt auch für das nächste Turnier. **Logo entfernen** nimmt es wieder heraus |

## Turnierzeitraum & Spielzeiten

![Turnierzeitraum und Plätze](assets/bilder/konfiguration.png)

| Feld | Bedeutung |
|---|---|
| **Turnierbeginn** | Startdatum des Turniers |
| **Turnierende** | Enddatum des Turniers |
| **Standard Spielbeginn** | tägliche Anfangszeit (Standard 09:00) |
| **Standard Spielende** | tägliche Endzeit (Standard 18:00) |
| **Gruppenphase endet am** | letzter Tag der Gruppenphase (optional) |
| **Anzahl Plätze** | Anzahl und Namen der Plätze (siehe [Plätze](#platze)) |
| **Standard-Spieldauer** | Länge eines Zeitslots je Spiel in Minuten (Standard 60) |
| **Pause je KO-Runde** | Wartezeit zwischen zwei KO-Runden in Minuten (Standard 15) |

Ist **Gruppenphase endet am** gesetzt, plant die App Gruppenspiele nur bis zu diesem Tag.
Was nicht mehr hineinpasst, bleibt ohne Termin und wird gemeldet – statt auf die
Endrundentage zu rutschen. Trostrunden beginnen erst am Tag danach.

### Plätze

Anzahl und Namen der Plätze werden **nur hier** gepflegt. **Anzahl Plätze** eintragen, dann
erscheint für jeden Platz ein Namensfeld, vorbelegt mit „Platz 1", „Platz 2" usw. Die Namen
lassen sich frei ändern, zum Beispiel in „Center Court".

Alle Zeitpläne nutzen diese Plätze: Gruppenphase, Endrunde, Schweizer System und Freizeit.
Bei einem einzelnen Endrundenspiel wählt man den Platz aus dieser Liste. Bereits vergebene
Termine behalten ihren Platznamen, auch wenn er hier umbenannt oder entfernt wird.

### Spieldauer und Pause

Spieldauer und Pause belegen **alle** Zeitplan-Formulare vor – Gruppenphase wie KO-Phase –,
sodass sie nicht bei jedem Planungslauf neu eingetippt werden müssen. Sie sind außerdem die
Parameterquelle für Läufe ohne Formular: Der [Ablaufplan-Export](zeitplan.md) reserviert
damit die KO-Termine, falls dafür noch gar nichts feststeht.

Sind Beginn und Ende gesetzt, erscheint die Tabelle **Spielzeiten je Tag** (Datum,
Wochentag, **Beginn**, **Ende**). Hier lassen sich für einzelne Turniertage abweichende
Zeiten eintragen – diese haben Vorrang vor den Standardzeiten und steuern die automatische
[Zeitplanung](zeitplan.md).

## Aktive Turniermodi & Ansichten (Feature-Schalter)

| Kontrollkästchen | Wirkung |
|---|---|
| **KO-Modus aktivieren** (`ko_enabled`) | schaltet das [KO-System](spielmodi/ko.md) frei |
| **Jeder-gegen-Jeden-Modus aktivieren** (`roundrobin_enabled`) | schaltet [Gruppen-/Rundenturnier](spielmodi/jeder-gegen-jeden.md) frei |
| **Schweizer System aktivieren** (`swiss_enabled`) | schaltet das [Schweizer System](spielmodi/schweizer-system.md) frei |
| **Freizeitmodus aktivieren** (`freizeit_enabled`) | schaltet [Freizeit-Matches](spielmodi/freizeit.md) frei (Standard aus) |
| **Selbst-Registrierung für Spieler erlauben** (`self_registration_enabled`) | erlaubt die [Selbstanmeldung](spieler.md#selbstregistrierung-offentliches-formular) (Standard aus, höchstens 20 Anmeldungen je Stunde und Anschluss) |
| **Plätze für Teilnehmer** (`court_visibility`) | ab wann Besucher und die Anzeigetafel einen Platz nennen: **Immer**, **Erst beim Aufruf** (Standard) oder **Nie**, siehe [unten](#wann-teilnehmer-platze-sehen) |
| **Unentschieden erlauben** (`draws_allowed`) | Ergebnisse ohne Sieger lassen sich speichern (Standard an). Ausgeschaltet lehnt die App sie in allen Spielmodi mit einem Hinweis ab, siehe [Ergebnisse](ergebnisse.md#stolperfallen) |
| **Spieler dürfen in mehreren Kategorien antreten** (`multiple_categories_allowed`) | Standard an. Ausgeschaltet nimmt die App niemanden in eine zweite Kategorie auf, siehe [Nur eine Kategorie je Person](spieler.md#nur-eine-kategorie-je-person) |
| **Ruhmeshalle zeigen** (`ruhmeshalle_enabled`) | zeigt die Sieger früherer Turniere auf der Anzeigetafel und im Menü der Turnierleitung (Standard aus), siehe [Ruhmeshalle](turniere.md#ruhmeshalle) |
| **LK und Verein bei nuLiga nachschlagen** (`nuliga_enabled`) | die App sucht auf der Seite **Spieler** selbst bei nuLiga (Standard aus), siehe [Spieler](spieler.md#automatisch-nachschlagen) |

Die **Anmeldefrist** (`registration_deadline`) gilt für alle Anmeldewege: Nach diesem Zeitpunkt
verschwindet **Team anmelden**, und auch unter [Anmeldungen](anmeldungen.md) geht nichts mehr.
Bleibt das Feld leer, gilt keine Frist. Die Turnierleitung kann weiterhin ändern und nach einer Bestätigung
auch neue Teams anlegen.

### Wann Besucher Namen sehen

Namen, Teams, Gruppen und Spielplan sind für Besucher ohne Login nur **vom Tag vor dem
Turnierbeginn bis zwei Wochen nach dem Turnierende** sichtbar. Das passiert von allein, einen Schalter gibt es nicht. Vorher zeigt die
Startseite nur Turniername, Kategorien, Termine und den Tag, ab dem alles zu sehen ist.

- Maßgeblich ist der **Turnierbeginn**. Ist keiner eingetragen, zählt das früheste geplante Spiel.
  Fehlt beides, bleibt alles verborgen.
- Danach zählt das **Turnierende**. Ist keines eingetragen, zählt das letzte geplante Spiel. Die
  zwei Wochen lassen Zeit, Ergebnisse nachzusehen.
- Wer angemeldet ist, sieht immer alles. Die Startseite weist Angemeldete darauf hin, solange
  Besucher nichts sehen.
- Wird für das nächste Turnier ein neuer Turnierbeginn eingetragen, sind die Namen sofort wieder
  verborgen.

Handynummern und Geburtsjahre sind nie öffentlich, und Suchmaschinen sind für die ganze App
ausgeschlossen.

### Wann Teilnehmer Plätze sehen

Geplante Plätze ändern sich im laufenden Turnier oft. Unter **Plätze für Teilnehmer** legst du fest,
ab wann ein Platz zu sehen ist:

| Auswahl | Vor dem Aufruf | Nach dem Aufruf | Kalender |
|---|---|---|---|
| **Immer** | Uhrzeit und geplanter Platz | der Platz aus dem Aufruf | mit Platz |
| **Erst beim Aufruf** | „ca. 14:30 Uhr“, kein Platz | „Jetzt auf Platz 3“ | ohne Platz |
| **Nie** | „ca. 14:30 Uhr“, kein Platz | kein Platz | ohne Platz |

Aufgerufen wird unter [Plätze](plaetze.md). **Rufst du dort keine Spiele auf, wähle „Immer“**, sonst
erfahren Teilnehmer ihren Platz nicht aus der App.

Die Auswahl gilt für Startseite, [Spielplan](zeitplan.md), „Mein Spielplan“, Endrunde und
[Schweizer System](spielmodi/schweizer-system.md). Sie gilt auch für die
[Anzeigetafel](anzeige.md#anzeigetafel-beamer-und-fernseher), denn in der Halle lesen alle mit. Wer
angemeldet ist, sieht auf allen anderen Seiten immer alle Plätze und die genaue Uhrzeit.

!!! note
    Feature-Schalter beeinflussen nur Sichtbarkeit/Verfügbarkeit der Bereiche; vorhandene
    Daten bleiben erhalten.

## Altersbeschränkung

**Mindestalter für Spieler** (`minimum_age`): Jahre, `0` = keine Beschränkung. Es zählt
Turnierjahr minus Geburtsjahr. Wird bei allen Anmeldewegen geprüft.

## Schweizer Modell

- **Maximale Runden** (`swiss_rounds`, Standard 5): Kann auch im laufenden Turnier erhöht
  werden, ohne bereits eingetragene Ergebnisse zu verlieren.
- **Schweizer Modell zurücksetzen** (roter Button): Löscht **alle** Ergebnisse im
  Schweizer System und setzt die Spielzähler zurück – nicht umkehrbar.

## Freizeitmodus

- **Maximale Runden** (`freizeit_rounds`, Standard 5). Der Spielmodus (Doppel/Mixed) wird
  automatisch aus der Disziplin der aktiven Kategorie übernommen.
- **Freizeitmodus zurücksetzen** (roter Button): Löscht **alle** Freizeit-Ergebnisse und
  setzt die Spielzähler zurück.

## Stolperfallen

!!! danger "Getrennte Zuständigkeiten"
    - **Plätze** und **Zeitfenster** werden hier gepflegt, die **Slot-Dauer** lässt sich beim
      [Zeitplan-Setzen](zeitplan.md) je Lauf ändern.
    - **Gebühren/Beträge** werden ausschließlich in der
      [Teilnehmerliste](teilnehmerliste.md) gepflegt.
    - Die beiden roten „Zurücksetzen"-Buttons wirken sofort und kategorieübergreifend – vor
      dem Klick sichergehen.
