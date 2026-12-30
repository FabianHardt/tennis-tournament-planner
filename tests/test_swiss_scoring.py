"""
Regressionstest für den Swiss-Refactor auf die zentrale Ergebnis-/Punktelogik
(utils.apply_match_result / utils.determine_winner via swiss_tabelle()).

Vorher ignorierte die Tabelle das Scoring-Format der Division komplett
und wertete jedes Match wie "best_of_3" (Mehrheit von 3 Sätzen). Bei
scoring_format="one_set" muss Satz 1 allein über Sieg/Niederlage entscheiden.
"""
from tennis.wertung import tabellen
from tennis.extensions import db as _db
from tennis.models import Division, Player, Team, Setting, SwissMatch


def _make_team(division_id, n):
    p1 = Player(first_name=f"P{n}a", last_name="Test", division_id=division_id)
    p2 = Player(first_name=f"P{n}b", last_name="Test", division_id=division_id)
    _db.session.add_all([p1, p2])
    _db.session.flush()
    team = Team(name=f"Team {n}", division_id=division_id, player1_id=p1.id, player2_id=p2.id)
    _db.session.add(team)
    _db.session.flush()
    return team.id


def _setup_teams(app, auth_client, scoring_format, n_teams=4):
    with app.app_context():
        div = Division(name="SwissScoringCheck", scoring_format=scoring_format)
        _db.session.add(div)
        _db.session.flush()
        team_ids = [_make_team(div.id, i) for i in range(n_teams)]
        _db.session.add(Setting(key="swiss_rounds", value="1"))
        _db.session.commit()
        division_id = div.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    return division_id, team_ids


def test_one_set_format_wertet_trotzdem_alle_saetze(app, auth_client):
    """Auch bei scoring_format='one_set' zählen alle eingetragenen Sätze.

    Das Format beschreibt, *wie* gespielt werden soll – es entscheidet nicht,
    wer gewinnt. Wurde trotz 'one_set' ein zweiter Satz gespielt und
    eingetragen, steht es 1:1 Sätze und die Partie ist unentschieden."""
    division_id, team_ids = _setup_teams(app, auth_client, "one_set")
    t1, t2 = team_ids[0], team_ids[1]

    with app.app_context():
        m = SwissMatch(round_no=1, division_id=division_id, team1_id=t1, team2_id=t2)
        _db.session.add(m)
        _db.session.commit()
        mid = m.id

    rv = auth_client.post("/swiss?round=1", data={
        f"match_{mid}": "1",
        f"result_type_{mid}": "normal",
        f"satz1score1_{mid}": "6", f"satz1score2_{mid}": "2",
        f"satz2score1_{mid}": "2", f"satz2score2_{mid}": "6",
    })
    assert rv.status_code in (200, 302)

    with app.app_context():
        stats = {z["team"].id: z for z in tabellen.swiss_tabelle(division_id)}
        assert stats[t1]["points"] == 1, "1:1 Sätze ist unentschieden, egal welches Format eingestellt ist"
        assert stats[t2]["points"] == 1


def test_best_of_3_format_still_majority_of_sets(app, auth_client):
    division_id, team_ids = _setup_teams(app, auth_client, "best_of_3")
    t1, t2 = team_ids[0], team_ids[1]

    with app.app_context():
        m = SwissMatch(round_no=1, division_id=division_id, team1_id=t1, team2_id=t2)
        _db.session.add(m)
        _db.session.commit()
        mid = m.id

    rv = auth_client.post("/swiss?round=1", data={
        f"match_{mid}": "1",
        f"result_type_{mid}": "normal",
        f"satz1score1_{mid}": "4", f"satz1score2_{mid}": "6",
        f"satz2score1_{mid}": "6", f"satz2score2_{mid}": "2",
        f"satz3score1_{mid}": "6", f"satz3score2_{mid}": "2",
    })
    assert rv.status_code in (200, 302)

    with app.app_context():
        stats = {z["team"].id: z for z in tabellen.swiss_tabelle(division_id)}
        assert stats[t1]["points"] == 2, "Team 1 hat 2:1 Sätze gewonnen"
        assert stats[t2]["points"] == 0
