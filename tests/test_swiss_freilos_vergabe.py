"""Wer im Schweizer System das Freilos bekommt."""
import pytest

from tennis.extensions import db
from tennis.models import Setting, SwissMatch, Team


@pytest.fixture
def freilos(auth_client, tournament):
    """Legt Vorrunden an und liefert, wer in der nächsten Runde das Freilos bekommt."""
    def vergib(teams, *vorrunden):
        ids = {k: tid for k, tid in tournament["teams"].items() if k in teams}
        for k, tid in tournament["teams"].items():
            if k not in teams:
                db.session.delete(db.session.get(Team, tid))
        for nr, spiele in enumerate(vorrunden, 1):
            for eins, zwei, art in spiele:
                gespielt = art[0].isdigit()
                saetze = dict(zip(("satz1score1", "satz1score2"), map(int, art.split(":")))) if gespielt else {}
                db.session.add(SwissMatch(round_no=nr, division_id=tournament["division_id"],
                                          team1_id=ids[eins], team2_id=ids.get(zwei),
                                          result_type="normal" if gespielt else art, **saetze))
        db.session.add(Setting(key="swiss_enabled", value="true"))
        db.session.commit()
        runde = len(vorrunden) + 1
        auth_client.post("/swiss/generate", data={"round": runde})
        frei = SwissMatch.query.filter_by(round_no=runde, result_type="bye").one()
        return next(k for k, tid in ids.items() if tid == frei.team1_id)
    return vergib


def test_kampfloser_sieg_schliesst_vom_freilos_aus(freilos):
    # Nur A3 und A4 hatten noch kein Freilos. A3 steht schlechter, hat aber kampflos gewonnen.
    assert freilos(("A1", "A2", "A3", "A4", "B1"),
                   [("A3", "B1", "walkover_team1"), ("A4", "A2", "6:3"), ("A1", None, "bye")],
                   [("A4", "A3", "6:3"), ("A1", "B1", "6:3"), ("A2", None, "bye")],
                   [("A4", "A1", "6:3"), ("A2", "A3", "6:3"), ("B1", None, "bye")]) == "A4"


def test_bei_punktgleichheit_bekommt_es_wer_mehr_gespielt_hat(freilos):
    # A1 und A2 haben je 2 Punkte. A1 hat zweimal gespielt und die bessere Spieldifferenz,
    # A2 nur einmal, weil die zweite Partie kampflos verloren ging.
    assert freilos(("A1", "A2", "A3", "A4", "B1"),
                   [("A1", "A3", "6:0"), ("A2", "A4", "retirement_team1"), ("B1", None, "bye")],
                   [("A4", "A1", "6:3"), ("B1", "A2", "walkover_team1"), ("A3", None, "bye")]) == "A1"


def test_wenigste_punkte_vor_meisten_partien(freilos):
    # A3 hat 0 Punkte ohne Spiel, A2 2 Punkte mit einem Spiel.
    assert freilos(("A2", "A3", "A4"),
                   [("A4", "A3", "walkover_team1"), ("A2", None, "bye")]) == "A3"


def test_ohne_andere_wahl_trifft_es_den_kampflosen_sieger_vor_einem_zweiten_freilos(freilos):
    assert freilos(("A1", "A2", "A3"),
                   [("A1", "A2", "walkover_team1"), ("A3", None, "bye")],
                   [("A1", "A3", "6:3"), ("A2", None, "bye")]) == "A1"
