"""Der Hinweis, mit wie vielen Spielen und Freilosen ein Team rechnen kann."""
from collections import Counter

import pytest

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db
from tennis.models import SwissMatch, Team
from tennis.routes.swiss import freilos_hinweis


@pytest.mark.parametrize("teams, runden, text", [
    (8, 5, "8 Teams, 5 Runden: Jedes Team spielt 5-mal, Freilose gibt es nicht."),
    (13, 6, "13 Teams, 6 Runden: 6 Teams haben je ein Freilos und spielen 5-mal, 7 Teams spielen 6-mal."),
    (3, 1, "3 Teams, 1 Runde: Ein Team hat ein Freilos und spielt 0-mal, 2 Teams spielen 1-mal."),
    (5, 4, "5 Teams, 4 Runden: 4 Teams haben je ein Freilos und spielen 3-mal, ein Team spielt 4-mal."),
    (5, 5, "5 Teams, 5 Runden: Jedes Team hat ein Freilos und spielt 4-mal."),
])
def test_wortlaut(teams, runden, text):
    assert freilos_hinweis(teams, runden) == text


def test_grenzfaelle():
    assert "mindestens ein Freilos" in freilos_hinweis(5, 7)
    assert freilos_hinweis(1, 5) is None
    assert freilos_hinweis(8, 0) is None


def test_hinweis_stimmt_mit_den_ausgelosten_runden_ueberein(auth_client, tournament):
    division_id = tournament["division_id"]
    vorlage = _db.session.get(Team, tournament["teams"]["A1"])
    if Team.query.filter_by(division_id=division_id).count() % 2 == 0:
        _db.session.add(Team(name="Golf", division_id=division_id,
                             player1_id=vorlage.player1_id, player2_id=vorlage.player2_id))
    setze_einstellung("swiss_enabled", "true")
    setze_einstellung("swiss_rounds", "3")
    _db.session.commit()
    anzahl = Team.query.filter_by(division_id=division_id).count()
    assert anzahl % 2 == 1

    for runde in (1, 2, 3):
        auth_client.post("/swiss/generate", data={"round": runde})
        for m in SwissMatch.query.filter_by(round_no=runde, division_id=division_id):
            if m.team2_id:
                m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2 = 6, 2, 6, 3
        _db.session.commit()

    freilose = Counter(m.team1_id for m in SwissMatch.query.filter_by(result_type="bye"))
    assert sorted(freilose.values()) == [1, 1, 1]
    html = auth_client.get("/swiss?round=1").get_data(as_text=True)
    assert f"3 Teams haben je ein Freilos und spielen 2-mal, {anzahl - 3} Teams spielen 3-mal." in html
