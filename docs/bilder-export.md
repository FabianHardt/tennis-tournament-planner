# Gruppenphase teilen (Bild & WhatsApp-Text)

Nicht alle Teilnehmer kommen mit der Webseite zurecht. Die Seite **Bilder und Texte** (im Menü unter
**Verwaltung → Export → Gruppenphase teilen**, nur für die Turnierleitung) bereitet die Gruppenphase deshalb so auf, dass sie sich direkt
in eine WhatsApp-Gruppe schicken lässt – als **Bild zum Zoomen** oder als **fertigen Text
zum Einfügen**.

Die fertigen Bild- und Text-Links selbst brauchen **keinen Login** – weitergegebene Links
funktionieren bei den Empfängern also weiterhin.

Beides enthält je Kategorie alle Gruppen mit **Tabellenstand** und **Spielplan inklusive
Datum und Uhrzeit**. **Platznummern sind bewusst nicht enthalten**, weil sie sich kurzfristig
ändern und ein einmal verschicktes Bild sonst schnell falsch wäre.

## Bild verschicken

1. Im Menü **Verwaltung → Export** öffnen und bei **Gruppenphase teilen** auf **Zum Bilder-Export** klicken.
2. Bei der gewünschten Kategorie auf **Bild öffnen** klicken (oder direkt auf die Vorschau).
3. Auf dem Handy lange auf das Bild drücken → **Bild speichern**.
4. In WhatsApp als Foto senden.

!!! tip "Bei sehr hohen Bildern"
    WhatsApp verkleinert Fotos beim Versenden. Ist das Bild sehr hoch, lieber als
    **Dokument** statt als Foto senden – dann bleibt die volle Auflösung erhalten.

Der Link zum Bild ist **öffentlich und stabil**: Man kann ihn auch direkt in die Gruppe
posten, dann sieht jeder immer den aktuellen Stand. Die Adresse hat die Form
`…/export/division/<Nummer>.png`; mit **Bild-Link kopieren** landet sie in der Zwischenablage.
Vor dem Turnier zeigt der Link noch kein Bild, er funktioniert von [einem Tag vor Turnierbeginn bis zwei Wochen nach Turnierende](konfiguration.md#wann-besucher-namen-sehen).
Das heruntergeladene Bild lässt sich jederzeit verschicken.

Bei mehreren Gruppen verteilt der Export die Gruppen automatisch auf zwei Spalten, damit das
Bild nicht zu lang wird. Über den Parameter `?cols=1` bzw. `?cols=2` an der Bild-Adresse
lässt sich das erzwingen.

## WhatsApp-Text verschicken

Wer lieber Text als Bild schickt (kein Zoomen nötig, auch mit Screenreader lesbar):

1. Bei der Kategorie auf **WhatsApp-Text kopieren** klicken.
2. In den Chat einfügen und senden.

Der Text nutzt die WhatsApp-Formatierung: Überschriften **fett**, Tabellen in
Monospace-Blöcken, damit die Spalten ausgerichtet bleiben. Alle Zeilen sind kurz genug, dass
sie auf dem Handy nicht umbrechen. Über **WhatsApp-Text anzeigen** lässt sich der Text vorher
ansehen. Direkt abrufbar ist er unter `…/export/division/<Nummer>.txt`.

## KO-Phase teilen

Sobald es KO-Spiele gibt, erscheint bei der Kategorie zusätzlich der Bereich **Endrunde**
mit denselben drei Möglichkeiten: **KO-Bild öffnen**, **KO-Bild-Link kopieren** und
**KO-Text kopieren**. Gezeigt werden die KO-Runden von der ersten Runde bis zum Finale, je
Spiel mit Termin und – falls schon vorhanden – Ergebnis. Eine Tabelle gibt es hier nicht, im
KO gibt es keine.

Die Auswahl steckt im Parameter `teil`:

| Aufruf | Inhalt |
|---|---|
| `…/export/division/<Nummer>.png` | Gruppenphase (unverändert, auch für schon verschickte Links) |
| `…/export/division/<Nummer>.png?teil=ko` | nur die KO-Phase |
| `…/export/division/<Nummer>.png?teil=alles` | Gruppenphase und KO-Phase zusammen |

Dasselbe gilt für `.txt`. Ein unbekannter Wert fällt auf die Gruppenphase zurück.

!!! note
    Reservierte KO-Termine (Platzhalter wie „Sieger Viertelfinale 1", siehe
    [KO-Phase](spielmodi/ko.md#termine-der-ko-phase)) sind hier **nicht** enthalten – dieser
    Export geht an Teilnehmer und soll keine Paarungen suggerieren, die noch nicht feststehen.
    Für die Turnierleitung zeigt der [Ablaufplan](spielleiterplan.md) sie mit an.

## Stolperfallen

- Ohne `teil`-Parameter zeigt der Export **nur die Gruppenphase**; Schweizer System und
  Freizeitspiele sind gar nicht enthalten.
- Bilder und Texte werden bei jedem Aufruf neu erzeugt und sind damit immer aktuell. Ein
  bereits verschicktes Bild aktualisiert sich dagegen natürlich nicht mehr – nach neuen
  Ergebnissen also erneut verschicken.
- Sehr lange Teamnamen werden in der Tabelle mit „…" gekürzt.
