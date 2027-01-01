"""Gruppentabellen und Tabelle des Schweizer Systems."""
from dataclasses import dataclass

from tennis.anzeige.texte import team_display_name
from tennis.division_utils import get_active_division_id
from tennis.extensions import db
from tennis.models import Division, Match, SwissMatch, Team
from tennis.wertung.ergebnisse import determine_winner, spielformat, VALID_SCORING_FORMATS
from tennis.wertung.phasen import gruppenphase_filter


@dataclass
class StandingRow:
    team_id: int
    team_name: str
    played: int
    wins: int
    losses: int
    points: int
    sets_for: int       # Summe der Spielpunkte (Games) gewonnen
    sets_against: int   # Summe der Spielpunkte (Games) verloren
    set_diff: int       # sets_for - sets_against
    set_wins: int = 0   # Anzahl gewonnener Sätze (für Tiebreaker)
    set_losses: int = 0 # Anzahl verlorener Sätze
    zurueckgezogen: bool = False
    ohne_endrunde: bool = False

    @property
    def anzeigename(self):
        return mit_rueckzug(self.team_name, self.zurueckgezogen)


def mit_rueckzug(name, zurueckgezogen):
    return f"{name} (zurückgezogen)" if zurueckgezogen else name


def _h2h_stats(tied_ids, matches, scoring_format):
    """Head-to-Head Statistik nur zwischen den tied_ids Teams."""
    id_set = set(tied_ids)
    h2h = {tid: {"points": 0, "set_diff": 0, "games_diff": 0} for tid in tied_ids}
    for m in matches:
        if m.team1_id not in id_set or m.team2_id not in id_set:
            continue
        result = determine_winner(m, scoring_format)
        if result["winner"] is None:
            continue
        sw1, sw2 = result["team1_set_wins"], result["team2_set_wins"]
        g1, g2 = result["team1_games"], result["team2_games"]
        w = result["winner"]
        if w == "team1":
            h2h[m.team1_id]["points"] += 2
        elif w == "team2":
            h2h[m.team2_id]["points"] += 2
        else:
            h2h[m.team1_id]["points"] += 1
            h2h[m.team2_id]["points"] += 1
        h2h[m.team1_id]["set_diff"] += sw1 - sw2
        h2h[m.team2_id]["set_diff"] += sw2 - sw1
        if not result["is_walkover"]:
            h2h[m.team1_id]["games_diff"] += g1 - g2
            h2h[m.team2_id]["games_diff"] += g2 - g1
    return h2h


def rangkriterien(zeile, h2h):
    """Reihenfolge punktgleicher Teams, kleiner ist besser: Punkte im direkten Vergleich,
    Sätze und Spiele im direkten Vergleich, Sätze und Spiele insgesamt.
    """
    direkt = h2h[zeile.team_id]
    return ((-direkt["points"],),
            (-direkt["set_diff"], -direkt["games_diff"]),
            (-(zeile.set_wins - zeile.set_losses), -zeile.set_diff))


def swiss_tabelle(division_id, bis_runde=None):
    """Rangliste im Schweizer System: Punkte, Satz-, Spieldifferenz, Name.

    `bis_runde` rechnet den Stand nach dieser Runde zurück.
    """
    division = db.session.get(Division, division_id)
    scoring_format = spielformat(None, division)
    stand = {
        t.id: {"team": t, "name": team_display_name(t, division),
               "anzeigename": mit_rueckzug(team_display_name(t, division), t.zurueckgezogen_am), "played": 0, "points": 0,
               "set_wins": 0, "set_losses": 0, "game_wins": 0, "game_losses": 0}
        for t in Team.query.filter_by(division_id=division_id)
    }
    spiele = SwissMatch.query.filter_by(division_id=division_id)
    if bis_runde is not None:
        spiele = spiele.filter(SwissMatch.round_no <= bis_runde)
    for m in spiele:
        ergebnis = determine_winner(m, scoring_format)
        if ergebnis["winner"] is None:
            continue
        for ich, gegner in (("team1", "team2"), ("team2", "team1")):
            zeile = stand.get(getattr(m, f"{ich}_id"))
            if zeile is None:
                continue
            zeile["played"] += not ergebnis["is_walkover"]
            zeile["points"] += {ich: 2, "draw": 1}.get(ergebnis["winner"], 0)
            zeile["set_wins"] += ergebnis[f"{ich}_set_wins"]
            zeile["set_losses"] += ergebnis[f"{gegner}_set_wins"]
            zeile["game_wins"] += ergebnis[f"{ich}_games"]
            zeile["game_losses"] += ergebnis[f"{gegner}_games"]
    for zeile in stand.values():
        zeile["set_diff"] = zeile["set_wins"] - zeile["set_losses"]
        zeile["game_diff"] = zeile["game_wins"] - zeile["game_losses"]
    tabelle = sorted(stand.values(), key=lambda z: (
        -z["points"], -z["set_diff"], -z["game_diff"], z["name"].lower()))
    for rang, zeile in enumerate(tabelle, 1):
        zeile["rank"] = rang
    return tabelle


def compute_standings(division_id=None, team_ids=None, matches=None):
    """Berechnet die Tabelle für eine Division.

    `team_ids` schränkt die betrachteten Teams ein (statt aller Teams der
    Division) - z.B. für eine Platzierungsrunde, die nur einen Teil der
    Teams betrifft. `matches` übergibt die zu wertende Match-Liste direkt
    (statt sie per is_ko=False-Query neu zu holen) - z.B. für KO-
    Platzierungsspiele (Platz 3/4, Platz 9-13), die eigene Match-Teilmengen
    sind. `division_id` bleibt in jedem Fall Pflicht (für
    Division.scoring_format). Ohne die beiden neuen Parameter identisches
    Verhalten wie zuvor.
    """
    if division_id is None:
        division_id = get_active_division_id()

    from tennis.models import Division
    division = db.session.get(Division, division_id)
    scoring_format = spielformat(None, division)
    if scoring_format not in VALID_SCORING_FORMATS:
        scoring_format = "best_of_3"

    if team_ids is not None:
        teams = Team.query.filter(Team.id.in_(team_ids)).all()
    else:
        teams = Team.query.filter(Team.division_id == division_id).all()
    acc = {
        t.id: {"team_name": team_display_name(t, division),
               "zurueckgezogen": bool(t.zurueckgezogen_am), "ohne_endrunde": bool(t.ohne_endrunde),
               "played": 0, "wins": 0, "losses": 0,
               "points": 0, "sets_for": 0, "sets_against": 0,
               "set_wins": 0, "set_losses": 0}
        for t in teams
    }
    if matches is None:
        # Nur echte Gruppenspiele: KO und Trostgruppen bleiben draußen, sonst würden
        # Nebenrunden-Ergebnisse die Gruppentabelle verändern – und damit nachträglich
        # das daraus abgeleitete KO-Tableau.
        matches = Match.query.filter(
            Match.division_id == division_id, gruppenphase_filter()).all()

    for m in matches:
        if m.team1_id not in acc or m.team2_id not in acc:
            continue
        result = determine_winner(m, scoring_format)
        if result["winner"] is None:
            continue

        w = result["winner"]
        if not result["is_walkover"]:
            acc[m.team1_id]["played"] += 1
            acc[m.team2_id]["played"] += 1
            acc[m.team1_id]["sets_for"] += result["team1_games"]
            acc[m.team1_id]["sets_against"] += result["team2_games"]
            acc[m.team2_id]["sets_for"] += result["team2_games"]
            acc[m.team2_id]["sets_against"] += result["team1_games"]
            acc[m.team1_id]["set_wins"] += result["team1_set_wins"]
            acc[m.team1_id]["set_losses"] += result["team2_set_wins"]
            acc[m.team2_id]["set_wins"] += result["team2_set_wins"]
            acc[m.team2_id]["set_losses"] += result["team1_set_wins"]

        if w == "team1":
            acc[m.team1_id]["wins"] += 1
            acc[m.team1_id]["points"] += 2
            acc[m.team2_id]["losses"] += 1
        elif w == "team2":
            acc[m.team2_id]["wins"] += 1
            acc[m.team2_id]["points"] += 2
            acc[m.team1_id]["losses"] += 1
        else:
            acc[m.team1_id]["points"] += 1
            acc[m.team2_id]["points"] += 1

    table = [
        StandingRow(
            team_id=tid, team_name=row["team_name"],
            played=row["played"], wins=row["wins"], losses=row["losses"],
            points=row["points"], sets_for=row["sets_for"],
            sets_against=row["sets_against"],
            set_diff=row["sets_for"] - row["sets_against"],
            set_wins=row["set_wins"], set_losses=row["set_losses"],
            zurueckgezogen=row["zurueckgezogen"], ohne_endrunde=row["ohne_endrunde"],
        )
        for tid, row in acc.items()
    ]

    # Sortierung mit Head-to-Head Tiebreaker
    table.sort(key=lambda x: -x.points)
    hinten = [zeile for zeile in table if zeile.ohne_endrunde]
    table = [zeile for zeile in table if not zeile.ohne_endrunde]
    final_table = []
    i = 0
    while i < len(table):
        j = i
        while j < len(table) and table[j].points == table[i].points:
            j += 1
        group = table[i:j]
        if len(group) > 1:
            tied_ids = [r.team_id for r in group]
            h2h = _h2h_stats(tied_ids, matches, scoring_format)
            group.sort(key=lambda r: (rangkriterien(r, h2h), r.team_name.lower()))
        final_table.extend(group)
        i = j
    return final_table + hinten
