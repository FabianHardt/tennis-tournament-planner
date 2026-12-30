"""Das Schweizer System paart möglichst punktgleiche Teams."""
from collections import namedtuple

from tennis.extensions import db
from tennis.models import Setting, SwissMatch, Team
from tennis.routes.swiss import _beste_paarung

T = namedtuple("T", "id")


def _paare(punkte, *gespielt):
    teams = [T(i) for i in range(len(punkte))]
    paarung = _beste_paarung(teams, punkte, {frozenset(p) for p in gespielt})
    return paarung and sorted(paarung)


def test_sucht_weiter_wenn_die_erste_erlaubte_paarung_punktgruppen_mischt():
    # 2–3 ist erlaubt, ließe 4 und 5 aber nur Gegner mit 0 Punkten: Sie haben schon gespielt.
    assert _paare([4, 4, 2, 2, 2, 2, 0, 0], (4, 5)) == [(0, 1), (2, 4), (3, 5), (6, 7)]


def test_punktgleiche_spielen_nach_rang():
    assert _paare([2, 2, 2, 2]) == [(0, 1), (2, 3)]


def test_zwei_kleine_abstaende_vor_einem_grossen():
    assert _paare([6, 4, 2, 0], (0, 1)) == [(0, 2), (1, 3)]


def test_ohne_wiederholungsfreie_paarung_kein_ergebnis():
    assert _paare([2, 0], (0, 1)) is None


def test_grosses_feld_bekommt_auch_bei_sperren_eine_paarung():
    punkte = [6] * 2 + [4] * 30 + [2] * 30 + [0] * 2
    paarung = _paare(punkte, (0, 1), (62, 63), *((i, i + 1) for i in range(2, 62)))
    assert sorted(i for paar in paarung for i in paar) == list(range(64))


def test_weniger_gespielte_partien_aendern_die_reihenfolge_nicht(auth_client, tournament):
    """Nach einem Freilos hat ein Team ein Spiel weniger; vorn einsortiert wird es deshalb nicht."""
    teams = {k: db.session.get(Team, tid) for k, tid in tournament["teams"].items()}
    for nr in range(1, 5):
        db.session.add(SwissMatch(round_no=1, division_id=tournament["division_id"],
                                  team1_id=teams[f"A{nr}"].id, team2_id=teams[f"B{nr}"].id,
                                  satz1score1=6, satz1score2=nr))
    teams["A1"].games_played = teams["B4"].games_played = 5
    db.session.add(Setting(key="swiss_enabled", value="true"))
    db.session.commit()

    auth_client.post("/swiss/generate", data={"round": 2})
    name = {t.id: k for k, t in teams.items()}
    paare = {frozenset((name[m.team1_id], name[m.team2_id]))
             for m in SwissMatch.query.filter_by(round_no=2)}
    assert paare == {frozenset(p) for p in (("A1", "A2"), ("A3", "A4"), ("B4", "B3"), ("B2", "B1"))}
