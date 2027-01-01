# Turniere & Archiv

Unter **Verwaltung → Turniere** (nur für Admins) beginnt das nächste Turnier, und hier stehen alle früheren.

## Neues Turnier beginnen

1. **Verwaltung → Turniere → Neues Turnier beginnen** öffnen. Die Seite zeigt, was ins Archiv kommt, und warnt,
   wenn noch Spiele ohne Ergebnis sind.
2. Name, Beginn und Ende eintragen. Der Name muss sich von allen bisherigen unterscheiden, am
   besten mit Jahr.
3. Mit dem Knopf bestätigen. Das bisherige Turnier ist danach archiviert, das neue leer und aktuell.

| Wird übernommen | Muss neu eingetragen werden |
|---|---|
| Kategorien mit Farbe, Disziplin, Spielformat und Altersgrenzen | Finaltermine der Kategorien |
| Plätze, Spieldauer, tägliche Spielzeiten | abweichende Zeiten einzelner Tage, Ende der Gruppenphase |
| Willkommenstext, Spielmodi, Schalter | Anmeldefrist, Termine auf der Startseite |

Teams, Gruppen, Spiele, Anmeldungen, Verfügbarkeiten und Startgelder beginnen leer. Das Protokoll unter
[Änderungen](aenderungen.md) wird gelöscht.

!!! warning "Den Wechsel kann man nicht zurücknehmen"
    Das alte Turnier lässt sich ansehen und korrigieren, aber nicht wieder zum aktuellen machen.

## Spieler vom letzten Mal

Spieler bleiben gespeichert und lassen sich beim [Aufnehmen einer Anmeldung](anmeldungen.md) wieder
auswählen. Auf der Seite [Spieler](spieler.md) stehen sie bis dahin eingeklappt unter **Aus anderen
Turnieren**.

## Wann Daten gelöscht werden

Zwei Jahre nach der letzten Teilnahme sind die persönlichen Daten zu löschen. Admins sehen dann auf
allen Seiten einen Hinweis. **Ansehen und löschen** zeigt, um wen es geht, und **Jetzt löschen**
bestätigt es. Ohne diese Bestätigung löscht die App nichts, der Hinweis bleibt aber stehen.

Gelöscht werden Vorname, Verein, Handynummer, Geburtsjahr, Geschlecht, Leistungsklasse, ID-Nummer bei nuLiga,
Startgeld, Verfügbarkeiten und Bemerkungen. In den
alten Ergebnissen bleibt nur der **Nachname**, auch im Teamnamen. Als letzte Teilnahme zählt das
Ende des letzten Turniers, zu dem jemand gemeldet war.

Möchte jemand nicht so lange gespeichert bleiben, bekommt er in der Anmeldung oder unter **Spieler → Ändern** den
Haken **Daten nach dem Turnier löschen**. Der Hinweis erscheint dann schon zwei Wochen nach dem Turnierende oder
sobald das nächste Turnier beginnt. Auch hier löscht erst **Jetzt löschen**.

Soll es sofort sein, geht das unter **Spieler → Aus anderen Turnieren → Daten
entfernen**. In den Ergebnissen steht dann „Spieler entfernt“. Wer beim aktuellen Turnier dabei
ist, muss dort zuerst abgemeldet und gelöscht werden.

!!! note "Sicherungen"
    In den automatischen Sicherungen der Datenbank stehen die Daten noch bis zu 30 Tage, danach sind
    sie auch dort gelöscht. Kopien an anderen Orten müssen dort gelöscht werden.

## Sicherung der Datenbank

Die Datenbank wird täglich gesichert, an Turniertagen stündlich. Klappt das nicht, sehen Admins auf
allen Seiten einen Hinweis: wenn die letzte Sicherung älter als 26 Stunden ist, an Turniertagen schon
nach 2 Stunden. Die App läuft trotzdem weiter. Einen früheren Stand kann nur einspielen, wer den
Server betreut.

## Früheres Turnier ansehen

**Ansehen** schaltet die ganze App auf das alte Turnier um, mit Tabellen, Endrunde, Spielen und
Exporten. **Siegerehrung**, **Tabellen**, **Endrunde** und **Spiele** führen direkt dorthin. Die rote Leiste **Archiv** oben erinnert daran, und **Zum aktuellen Turnier** führt zurück.
Umgeschaltet wird nur die eigene Ansicht. Besucher und andere Admins sehen weiter das aktuelle Turnier.

Ein Archiv ist schreibgeschützt. **Für Korrekturen öffnen** hebt das auf, bis jemand **Wieder sperren**
drückt.

## Ruhmeshalle

Die Ruhmeshalle ist zunächst aus. Ein Admin schaltet sie in der
[Konfiguration](konfiguration.md#aktive-turniermodi-ansichten-feature-schalter) mit **Ruhmeshalle zeigen**
ein. Klärt vorher im Verein, ob das für alle in Ordnung ist: Am Beamer lesen auch Zuschauer die
Nachnamen. Die Datenschutzerklärung nennt die Ruhmeshalle, solange sie eingeschaltet ist.

**Verwaltung → Ruhmeshalle** zeigt die ersten drei Plätze je Kategorie aus allen archivierten Turnieren,
das neueste zuerst. Die Seite sehen nur Admins und Turnierleitung. Auf der
[Anzeigetafel](anzeige.md) erscheint daraus ab und zu eine Folie.

- Es stehen dort nur Nachnamen. Wer auf Wunsch entfernt wurde, erscheint als „Spieler entfernt“.
- Das laufende Turnier kommt dazu, sobald ein neues beginnt.
- Gezeigt werden nur Plätze, die in Endrunde oder Trostrunde entschieden wurden. Wer ein Ergebnis im
  Archiv berichtigt oder ein Turnier endgültig löscht, ändert damit auch die Ruhmeshalle.

## Früheres Turnier löschen

**Endgültig löschen** entfernt Teams, Spiele, Ergebnisse und Anmeldungen des alten Turniers. Zur
Sicherheit muss sein Name eingetippt werden. Die Spieler bleiben bis zum Ende der Löschfrist gespeichert.
