# Spieler & Registrierung

Unter **Teilnehmer → Spieler** verwaltest du alle Personen des
Turniers – unabhängig von Kategorie und Team. Ein Spieler wird zunächst zentral angelegt
und danach einer oder mehreren Kategorien zugeordnet („Bewerbe"). Die Seite zeigt Spieler
gruppiert nach Team, nach Einzel-Disziplin und ein **Sammelbecken** für noch nicht
zugeordnete Personen.

!!! warning "Nur für die Turnierleitung"
    Nur die Turnierleitung kann Spieler anlegen, bearbeiten, löschen und Kategorien zuordnen.
    Paarungen, die sich telefonisch melden, gehen schneller über [Anmeldungen](anmeldungen.md).

## Spieler anlegen

1. Öffne **Teilnehmer → Spieler** im Menü.
2. Im Kasten **Neuer Spieler** ausfüllen:
   **Vorname** (Pflicht), **Nachname** (Pflicht), **Geburtsjahr**
   (vierstellig, wichtig für Altersklassen/Mindestalter), **Verein**, **Handynummer**,
   **Geschlecht** (*nicht angegeben*, *Mann* oder *Frau*).
3. Auf **Hinzufügen** klicken.

!!! tip "Verein"
    Beim Tippen schlägt die App bekannte Vereine vor, auch nach dem Ort. Tippe den passenden an, dann
    ist er überall gleich geschrieben. Fehlt er, trag den Namen einfach ein und
    prüfe ihn später unter [Vereine](vereine.md).

Der neue Spieler landet zunächst ohne Kategorie und ohne Team im **Sammelbecken**.

## Spieler einer Kategorie zuordnen (Bewerbe)

Ein Spieler kann in **mehreren** Kategorien mitspielen, wenn die Konfiguration das erlaubt. Die Zuordnung heißt im UI
„Bewerbe":

- **Einzeln (Sammelbecken):** In der Spielerzeile bei **Aktion** eine Kategorie im
  Dropdown „– Kategorie –" wählen und auf **Zuordnen** klicken.
- **Mehrere gleichzeitig:** Im Sammelbecken die Häkchen setzen. Oben erscheint eine
  Leiste; dort im Dropdown **– Kategorie wählen –** eine Kategorie wählen und
  **Allen zuordnen** klicken. **Auswahl aufheben** verwirft die Auswahl.
- **Über den Dialog:** Der Button **Kategorien** zeigt, wo jemand gemeldet ist; dort
  über **Hinzufügen** weitere Kategorien zuweisen.
- **Bewerb entfernen:** In der Spalte **Bewerbe** die Kategorie mit **✕**
  anklicken.
- **Team zieht mit:** Wechseln alle Spieler eines Teams in dieselbe neue Kategorie, kommt das Team mit. Das geht
  nur, solange es in beiden Kategorien keinen Spielplan gibt und das Team zu den Regeln der neuen passt.

### Nur eine Kategorie je Person

Ist in der [Konfiguration](konfiguration.md) **Spieler dürfen in mehreren Kategorien antreten** ausgeschaltet,
lehnt die App eine zweite Kategorie ab und nennt die vorhandene. Das gilt unter **Spieler**, **Teams** und
[Anmeldungen](anmeldungen.md). Beim automatischen Losen bleiben solche Personen außen vor und werden genannt.

- **Kategorie wechseln:** zuerst aus der bisherigen Kategorie und ihrem Team herausnehmen, dann neu zuordnen.
  Unter **Anmeldungen** genügt es, in der Anmeldung eine andere Konkurrenz zu wählen.
- **Schon mehrfach gemeldet:** Niemand wird automatisch entfernt. Beim Speichern der Konfiguration nennt die App
  alle Betroffenen mit ihren Kategorien.
- **Zweimal angelegt:** Geprüft wird je Eintrag. Doppelte Einträge deshalb zuerst
  [zusammenführen](#doppelte-spieler-zusammenfuhren).

## Spieler bearbeiten oder löschen

- **Bearbeiten:** Der Button **Ändern** öffnet „Spieler ändern" (Vorname, Nachname, Verein,
  Handynummer, Geburtsjahr, Geschlecht, Leistungsklasse, ID-Nummer bei nuLiga). Mit **Speichern** übernehmen.
- **Löschen:** Der Button **Löschen**, nach Bestätigung. Verbleiben in einem Team dadurch
  weniger als zwei Spieler, wird das ganze Team (samt Spielen) mitgelöscht.

## Leistungsklasse und Verein prüfen

Die Leistungsklasse (LK) sieht nur die Turnierleitung. Sie steht in der Spielerliste in der Spalte **LK**.

1. In der Zeile des Spielers auf **Ändern** klicken.
2. **LK und Verein bei nuLiga nachsehen** öffnet die LK-Rangliste des Tennisverbands Mittelrhein in einem neuen
   Tab. Dort nach dem Namen suchen. Bei gleichen Namen hilft der Jahrgang in Klammern.
3. **Leistungsklasse**, **ID-Nummer** und bei Bedarf den **Verein** eintragen.
4. **Heute bei nuLiga geprüft** anhaken und speichern. Beim nächsten Öffnen steht dort, wann zuletzt geprüft wurde.

- **Nicht gefunden?** Das ist kein Fehler. Viele Hobbyspieler haben keine LK, andere spielen in einem anderen
  Verband. Das Feld bleibt dann leer, den Haken kannst du trotzdem setzen.
- **Später geändert:** Ändern sich LK, ID-Nummer oder Verein ohne neuen Haken, gilt der Spieler wieder als nicht geprüft.
- **Nach einem halben Jahr:** Die Prüfung läuft ab, denn die LK ändert sich laufend. In der Spalte **LK** steht dann
  **Prüfung abgelaufen**. LK und ID-Nummer bleiben gespeichert, bis du neu prüfst.

### Automatisch nachschlagen

Ist in der [Konfiguration](konfiguration.md) **LK und Verein bei nuLiga nachschlagen** eingeschaltet, sucht die App selbst.

**Einen Spieler:**

1. In der Zeile des Spielers auf **Ändern** klicken, dann auf **Bei nuLiga nachschlagen**.
2. Gibt es genau einen Treffer und passen Jahrgang, Verein und eine schon gespeicherte ID-Nummer, speichert die App LK
   und ID-Nummer sofort. Eine andere LK wird dabei ersetzt, denn nuLiga ist aktueller. Sonst zeigt sie die Treffer und
   nennt darunter, was nicht passt.
3. **Übernehmen** trägt LK und ID-Nummer ein und setzt den Haken **Heute bei nuLiga geprüft**. Den Verein trägt die App
   nur ein, wenn sein Haken gesetzt ist.
4. **Speichern** klicken. Vorher ist nichts gespeichert.

**Alle nacheinander:** **Alle bei nuLiga nachschlagen** über den Listen sucht alle, die nicht geprüft sind oder deren
Prüfung abgelaufen ist. Das dauert ein paar Sekunden je Spieler. Das Ergebnis steht beim Spieler in der Spalte **LK**:

- **LK übernommen:** Es gibt genau einen Treffer und alles andere passt. Die LK ist schon gespeichert, dahinter steht die
  bisherige, falls sie anders war.
- **Treffer ansehen:** Es gibt mehrere Treffer oder etwas weicht ab. Der Button öffnet „Spieler ändern“ mit den Treffern.
- **Ähnliche Namen ansehen:** Den genauen Namen gibt es nicht, aber einen ähnlichen mit gleichem Jahrgang oder Verein.
  Prüfe, ob es dieselbe Person ist. Mit dem Haken bei **Schreibweise** übernimmst du auch den Namen.
- **Nicht gefunden:** Steht dort ein Rufname, versuch es mit dem vollen Vornamen. Sonst hat der Spieler vermutlich keine
  LK. **Als geprüft merken** hält das fest.

Lass die Seite offen, bis du fertig bist. Nach dem Neuladen sind Treffer weg, die du noch nicht übernommen hast.

- **Mehrere Treffer:** Vergleiche Jahrgang und Verein und übernimm den richtigen. Die App entscheidet das nie selbst.
- **ID-Nummer gespeichert:** Die App sucht dann zuerst damit. Rufnamen und andere Schreibweisen stören nicht mehr.
- **Mehrere Vereine:** Es genügt, wenn einer davon bei euch eingetragen ist.
- **Andere Verbände:** Gesucht wird beim Verband des Vereins, wenn es der TVM, der WTV (Westfalen) oder der BTV (Bayern)
  ist, danach beim TVM. Alle anderen musst du selbst nachsehen. Den Verband trägst du unter
  [Vereine](vereine.md#bekannte-vereine-andern) ein.
- **nuLiga antwortet nicht:** Versuch es später noch einmal. Ein neuer Klick macht dort weiter, wo die App abgebrochen hat.

## Doppelte Spieler zusammenführen

Steht jemand vermutlich zweimal in der Spielerliste, zum Beispiel nach zwei Selbstanmeldungen, sieht die Turnierleitung
auf jeder Seite einen Hinweis. Die App vergleicht alle gespeicherten Spieler, auch die aus früheren Turnieren.
Sie meldet:

- **gleiche Namen**, auch mit vertauschtem Vor- und Nachnamen oder „Müller“ statt „Mueller“,
- **ähnliche Namen**, wenn auch die Handynummer oder Jahrgang und Verein übereinstimmen.

**Ansehen und zusammenführen** zeigt jedes Paar nebeneinander:

- **Zusammenführen …** fragt bei unterschiedlichen Angaben, welche stimmt. Kategorien, Teams, Spiele, Anmeldungen
  und Verfügbarkeiten beider Einträge bleiben erhalten, auch in früheren Turnieren. Beim Startgeld gilt der höhere
  Betrag. Das lässt sich **nicht rückgängig machen**.
- **Verschiedene Personen** beendet die Warnung für dieses Paar, zum Beispiel bei Vater und Sohn.

Nicht möglich ist das Zusammenführen, wenn beide zusammen in einem Team stehen oder in derselben Kategorie zweimal
gemeldet sind. Dann nennt die App, was zuerst zu tun ist. Entstehen dabei Spiele zur gleichen Zeit, weist sie vorher
darauf hin.

## Selbstregistrierung (öffentliches Formular)

Teams können sich über **Team anmelden** auf der Startseite selbst anmelden, sofern die Funktion in der
[Konfiguration](konfiguration.md) aktiviert ist und eine dort eingetragene Anmeldefrist noch
läuft.

Was die Spieler dabei ausfüllen, steht im [Handbuch für Spieler](/handbuch/team-anmelden/).

!!! note "Nach der Registrierung"
    Das Team landet zunächst **ohne Kategorie** und steht unter
    [Anmeldungen](anmeldungen.md) bei **Noch zu klären**. Dort die Konkurrenz auswählen. Selbst registrierte Spieler erhalten **keine** Login-Zugangsdaten.

## Verfügbarkeiten / Zeitliche Einschränkungen

Über **Teilnehmer → Verfügbarkeiten** legst du fest, dass ein Spieler an einem Turniertag nur in
bestimmten Zeitfenstern antreten kann (z. B. „Freitag erst ab 19:00"). Der
[Zeitplan](zeitplan.md) berücksichtigt das automatisch.

1. Im Kasten **Neue Einschränkung**: **Spieler** wählen, **Datum** setzen.
2. **Verfügbar ab** und/oder **Verfügbar bis** eintragen – mindestens eines ist Pflicht.
3. Auf **Speichern** klicken. Löschen über den **Löschen**-Button in der Tabelle.

Nur „ab" gesetzt = ab dieser Uhrzeit den restlichen Tag verfügbar. Nur „bis" gesetzt =
bis zu dieser Uhrzeit verfügbar. „Ab" muss vor „bis" liegen.

Steht der Zeitplan schon, ändert eine neue Einschränkung keine Termine. Passt ein geplantes Spiel
nicht mehr, nennt die Seite es oben mit Grund. Du kannst es dann verlegen oder kampflos werten. Bei
einer geänderten [Anmeldung](anmeldungen.md) erscheint derselbe Hinweis nach dem Speichern.

## Stolperfallen

- **Alter:** Es zählt überall Turnierjahr minus Geburtsjahr. Wer im Turnierjahr erst nach dem
  Turnier Geburtstag hat, gilt schon als ein Jahr älter.
- **Mindestalter (global):** Ist in der Konfiguration ein Mindestalter gesetzt, werden zu
  junge Spieler beim Anlegen/Bearbeiten und bei der Selbstregistrierung abgelehnt.
- **Spielplan-Sperre:** Wer schon in einem Spielplan steht, kann **nicht mehr gelöscht**
  werden, egal in welcher Kategorie – die Meldung nennt sie. Zum Löschen dort zuerst den
  Spielplan zurücksetzen. Wer noch keine Spiele hat, lässt sich jederzeit löschen.
  **Bearbeiten und Anlegen bleiben erlaubt** — ein
  Schreibfehler im Namen lässt sich also auch nach der Auslosung noch korrigieren, und
  neue Spieler landen zunächst im Sammelbecken. Heißt ein Team noch so, wie es beim
  Anlegen automatisch benannt wurde (`Vorname Name & Vorname Name`), wird der Teamname
  bei einer Namenskorrektur automatisch mitgeführt; manuell vergebene Teamnamen bleiben
  unverändert.
- **Fehlzuordnung:** Passt das Geschlecht nicht zur Disziplin der Kategorie (z. B.
  eine Frau in „Herren Doppel"), wird der Spieler rot markiert und ins Sammelbecken
  verschoben.
