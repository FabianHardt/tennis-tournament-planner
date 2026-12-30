# Erste Schritte

Diese Seite führt dich einmal durch den kompletten Aufbau eines Turniers. Details zu
jedem Schritt findest du auf den verlinkten Unterseiten.

## Anmelden

Turnierleiter melden sich über die **Login-Seite** mit Benutzername und Passwort an.

1. Über das Menü zur Login-Seite navigieren.
2. **Benutzername** und **Passwort** eingeben.
3. **Anmelden** klicken.

!!! info "Admin-Konten"
    Das erste Admin-Konto entsteht auf dem Server (`flask --app app create-admin`), alle weiteren
    legt ein Admin unter [Verwaltung → Konten](konten.md) an.
    Aus Sicherheitsgründen sind maximal 10 Anmeldeversuche pro Minute erlaubt.
    Ein neues Passwort meldet das Konto auf allen Geräten ab.

Spieler brauchen **keinen** Login: Sie nutzen nur die öffentlichen Ansichten,
beschrieben im [Handbuch für Spieler](/handbuch/). Ist die
Selbst-Registrierung aktiviert, können sie sich über die Login-Seite als Team anmelden
(siehe [Spieler & Registrierung](spieler.md)).

## Das Menü

- **Direkt sichtbar** ist, was am Turniertag zählt: **Start**, **Spielplan**, **Endrunde** und
  **Plätze**, dazu **Schweizer System** und **Freizeit**, falls eingeschaltet.
- **Teilnehmer:** Spieler, Teams, Gruppen und Verfügbarkeiten, nach der Anmeldephase auch
  [Anmeldungen](anmeldungen.md).
- **Verwaltung:** Kategorien, Konfiguration, Turniere, [Konten](konten.md), Export und Anzeigetafel.
  Konfiguration, Turniere und Konten sehen nur Admins.
- **Dein Benutzername:** Mein Spielplan, Handbuch und **Abmelden**.

Am Handy öffnet **Menü** dieselben Einträge. Die Gruppe der aktuellen Seite ist schon aufgeklappt.

Jedes Konto sieht nur, was seine [Rolle](konten.md#rollen) darf. Der Spielbetrieb hat deshalb ein kurzes
Menü ohne Gruppen und startet nach dem Login bei **Plätze**.

## Der rote Faden

```
Kategorie  →  Spieler  →  Teams  →  Gruppen  →  Spielplan  →  Zeitplan  →  Ergebnisse
```

| Schritt | Bereich | Kurz erklärt |
|---|---|---|
| 1 | [Kategorien](kategorien.md) | Disziplin, Altersklasse, Spielformat festlegen |
| 2 | [Spieler](spieler.md) | Teilnehmer anlegen / sammeln und der Kategorie zuordnen |
| 3 | [Teams](teams.md) | 2–3 Spieler zu Teams zusammenstellen oder auslosen |
| 4 | [Gruppen](gruppen.md) | Teams in Pools einteilen (Basis für Gruppenphase + KO) |
| 5 | [Spielmodus](spielmodi/index.md) | Jeder-gegen-Jeden, KO, Schweizer System oder Freizeit |
| 6 | [Zeitplan](zeitplan.md) | Startzeiten und Plätze automatisch vergeben |
| 7 | [Ergebnisse](ergebnisse.md) | Sätze eintragen – Tabellen aktualisieren sich automatisch |

## Nächste Schritte

- Richte deine erste **[Kategorie](kategorien.md)** ein.
- Verschaffe dir einen Überblick über die **[Spielmodi](spielmodi/index.md)**.
- Als Admin lohnt sich ein Blick in die **[Konfiguration](konfiguration.md)**: Dort
  schaltest du Turniermodi frei, legst Turniername und Zeitfenster fest.
