"""Endplatzierungen einer Kategorie."""
from collections import namedtuple

from tennis.anzeige.texte import spieler, team_display_name, team_mit_verein
from tennis.extensions import db
from tennis.models import Match, Team
from tennis.wertung.ergebnisse import determine_winner
from tennis.wertung.phasen import (
    _erster_platzierungsrang,
    _spiel_um_platz,
    ist_trostgruppe,
    ko_anzeige_name,
    NACH_GRUPPENPHASE_AB,
    platzierungsbereiche,
    trostgruppe_nr,
    trostgruppen_bereiche,
    RESTPLAETZE_AB,
)
from tennis.wertung.tabellen import compute_standings

#: Ein Rang der Endplatzierung. `entschieden_durch` nennt die Partie, aus der er stammt –
#: damit bei der Siegerehrung nachvollziehbar ist, warum jemand dort steht. `vorlaeufig`
#: markiert Ränge, die noch kippen können, weil die zugehörige Runde nicht durch ist.
#: `spieler` sind die einzelnen Personen, für Urkunden und Ruhmeshalle.
Endplatzierung = namedtuple("Endplatzierung",
                            "platz team entschieden_durch ergebnis vorlaeufig spieler")


def endplatzierungen(division, mit_verein=True):
    """Die Endplatzierung einer Kategorie, für Siegerehrung und Bericht.

    Die Plätze stehen an drei Stellen im Datenmodell und werden hier zusammengeführt:

    * die Entscheidungsspiele des KO-Baums ("Finale" -> 1 und 2, "Spiel um Platz N"
      -> N und N+1),
    * das Finale der Platzierungsrunde ("Platzierung Finale"), dessen Rang sich erst
      aus der Größe des KO-Feldes ergibt (vier Teams im KO -> Platz 5),
    * die Trostgruppe, die als Jeder-gegen-Jeden gespielt wird und deren Reihenfolge
      deshalb aus der Tabelle kommt, angehängt hinter dem KO-Feld,
    * die übrigen Teams, ebenfalls Jeder-gegen-Jeden, hinter der Trostrunde.

    Noch nicht gespielte Entscheidungen werden übersprungen statt geraten – vor dem
    Finale steht also schlicht noch kein Platz 1 in der Liste.

    `mit_verein` steuert die Schreibweise der Teams: bei der Siegerehrung wird
    vorgelesen, da gehört der Verein dazu. Auf der öffentlichen Endrundenseite reicht
    der Teamname, wie ihn auch der Turnierbaum führt.
    """
    ab_rang = _erster_platzierungsrang(division.id)
    plaetze = {}
    _name = team_mit_verein if mit_verein else team_display_name

    def _eintragen(platz, team, partie, ergebnis, vorlaeufig=False):
        # Der erste Treffer gewinnt: die Reihenfolge unten geht von der klarsten
        # Entscheidung (Finale) zur unschärfsten (Tabelle der Trostgruppe).
        if platz is not None and team is not None and platz not in plaetze:
            plaetze[platz] = Endplatzierung(platz, _name(team, division),
                                            partie, ergebnis, vorlaeufig,
                                            spieler(team, division))

    entscheidungen = (
        Match.query
        .filter(Match.division_id == division.id,
                db.or_(Match.is_ko.is_(True), Match.round_no >= NACH_GRUPPENPHASE_AB))
        .order_by(Match.round_no, Match.id)
        .all()
    )

    for m in entscheidungen:
        label = (m.round_label or "").strip()
        if label == "Finale":
            erster = 1
            anzeige = "Finale"
        elif label.startswith("Platzierung Finale"):
            # Interne Bezeichnung – bei der Siegerehrung zählt, worum gespielt wurde.
            erster = ab_rang
            anzeige = f"Spiel um Platz {ab_rang}" if ab_rang else label
        else:
            erster = _spiel_um_platz(label)
            anzeige = ko_anzeige_name(m.round_no, label)
        if erster is None:
            continue

        ergebnis = determine_winner(m, division.scoring_format)
        if ergebnis["winner"] not in ("team1", "team2"):
            continue  # noch nicht entschieden
        sieger, verlierer = ((m.team1, m.team2) if ergebnis["winner"] == "team1"
                             else (m.team2, m.team1))
        # Jede Zeile zeigt das Ergebnis aus Sicht ihres eigenen Teams: wer Zweiter
        # wurde, hat nicht 6:0 gewonnen, sondern 0:6 verloren.
        sieger_seite = ergebnis["winner"]
        verlierer_seite = "team2" if sieger_seite == "team1" else "team1"
        _eintragen(erster, sieger, anzeige, _ergebnis_text(m, ergebnis, sieger_seite))
        _eintragen(erster + 1, verlierer, anzeige,
                   _ergebnis_text(m, ergebnis, verlierer_seite))

    # Trostgruppe und Restplätze sind eigene kleine Meisterschaften – ihre Tabelle liefert
    # die Reihenfolge, angehängt hinter dem Feld davor.
    bereiche = platzierungsbereiche(division.id)
    trostspiele = [m for m in entscheidungen if ist_trostgruppe(m)]
    runden = [(beginn, "Trostrunde", [m for m in trostspiele if trostgruppe_nr(m) == nr])
              for nr, (beginn, _letzter) in trostgruppen_bereiche(division.id).items()]
    if not runden and "trost" in bereiche:
        runden = [(bereiche["trost"][0], "Trostrunde", trostspiele)]
    if "rest" in bereiche:
        runden.append((bereiche["rest"][0], "Jeder gegen Jeden",
                       [m for m in entscheidungen if m.round_no >= RESTPLAETZE_AB]))
    for beginn, partie, spiele in runden:
        if not spiele:
            continue
        # Solange noch eine Partie aussteht, ist die Reihenfolge nur der Zwischenstand.
        entschieden = [determine_winner(m, division.scoring_format)["winner"] is not None
                       for m in spiele]
        if not any(entschieden):
            continue
        offen = not all(entschieden)
        team_ids = {t for m in spiele for t in (m.team1_id, m.team2_id) if t}
        tabelle = compute_standings(division_id=division.id,
                                    team_ids=list(team_ids), matches=spiele)
        for i, zeile in enumerate(tabelle):
            team = db.session.get(Team, zeile.team_id)
            _eintragen(beginn + i, team, partie,
                       f"{zeile.points} Pkt., {zeile.sets_for}:{zeile.sets_against} Spiele",
                       vorlaeufig=offen)

    return [plaetze[p] for p in sorted(plaetze)]


def _ergebnis_text(match, ergebnis, sicht="team1"):
    """Was in der Ergebnisspalte der Siegerehrung steht.

    `sicht` ist das Team, in dessen Zeile das Ergebnis steht ("team1"/"team2") – der
    Satzstand wird entsprechend gedreht. In einer Platzierungsliste steht jede Partie
    zweimal, einmal je Team; beide Zeilen mit dem Siegerergebnis zu füllen, hieße dem
    Verlierer einen Sieg zuzuschreiben.

    Bei Aufgabe und kampflosem Sieg gibt es meist gar keine Satzergebnisse – dann bliebe die
    Spalte leer und es sähe aus, als fehle etwas. Stattdessen steht dort der Grund.
    Wurde vor der Aufgabe schon gespielt, steht beides.
    """
    satzstand = _satzstand(match, gedreht=sicht == "team2")
    if not ergebnis["is_walkover"]:
        return satzstand

    grund = ("Aufgabe" if (getattr(match, "result_type", "") or "").startswith("retirement")
             else "kampflos")
    return f"{satzstand} ({grund})" if satzstand else grund


def _satzstand(match, gedreht=False):
    """Satzergebnis, z. B. "6:4 / 3:6 / 10:8" – mit `gedreht` aus Sicht von Team 2."""
    saetze = []
    for a, b in ((match.satz1score1, match.satz1score2),
                 (match.satz2score1, match.satz2score2),
                 (match.satz3score1, match.satz3score2)):
        if a is not None and b is not None:
            saetze.append(f"{b}:{a}" if gedreht else f"{a}:{b}")
    return " / ".join(saetze)
