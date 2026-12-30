# Teilnehmerliste & Gebühren

Die **Teilnehmerliste** (im Menü unter **Verwaltung → Export**, nur für die Turnierleitung) zeigt kategorieübergreifend
alle Teams und Spieler und dient vor allem der Verwaltung der Teilnahmebeträge (Startgeld). Sie
ist druckfreundlich und kann als PDF exportiert werden.

Die Seite liegt unter `…/export/teilnehmerliste`, das PDF unter
`…/export/teilnehmerliste/pdf`. Ältere Lesezeichen auf `…/participants_list` werden
automatisch weitergeleitet.

## Aufbau

Pro Kategorie eine Überschrift mit Farbpunkt und darunter eine Tabelle. Innerhalb der
Kategorie sind die Spieler nach Teams gruppiert; Spieler
ohne Team stehen unter **Ohne Team**. Spalten: Auswahl-Checkbox, **#** (ID), **Name**,
**Team**, **Betrag (€)**.

## Beträge verwalten

1. **Teambeträge zuweisen:** Im Feld **Teambetrag (€)** einen Betrag (Standard 60) eingeben
   und **Teambeträge zuweisen** klicken. Der Betrag wird pro Team gleichmäßig auf die
   Mitglieder aufgeteilt (ein Live-Hinweis zeigt z. B. „2er-Team: 30,00 €/P. · 3er-Team:
   20,00 €/P.").
2. **Einzelbeträge:** Den Wert in der Spalte **Betrag (€)** je Spieler direkt ändern und
   unten mit **Beträge speichern** übernehmen.
3. **PDF Export:** Öffnet eine druckbare Teilnehmerliste (`teilnehmerliste.pdf`) inklusive
   Ankreuz-Spalte **Bezahlt** – ideal als Kassenliste am Anmeldetisch.

!!! tip
    Die Team-Checkbox links wählt komfortabel alle Spieler eines Teams gemeinsam aus.

## Stolperfallen

- Beträge werden erst durch **Beträge speichern** bzw. **Teambeträge zuweisen** wirksam.
- **Gebühren werden ausschließlich hier gepflegt** – nicht in der
  [Konfiguration](konfiguration.md) und nicht beim [Zeitplan](zeitplan.md).
