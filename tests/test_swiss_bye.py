"""
Schweizer System mit ungerader Teamanzahl: Freilos-Verhalten.

13 Teams, 6 Runden -> pro Runde genau 1 Freilos (6 Freilose gesamt),
kein Team bekommt ein zweites Freilos, solange noch ein Team ohne
Freilos übrig ist, und ein Freilos zählt automatisch als 2-Punkte-Sieg.
"""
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


def _setup_13_teams(app, auth_client):
    with app.app_context():
        div = Division(name="Swiss13", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        team_ids = [_make_team(div.id, i) for i in range(13)]
        _db.session.add(Setting(key="swiss_rounds", value="6"))
        _db.session.commit()
        division_id = div.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    return division_id, team_ids


def test_odd_team_count_gets_exactly_one_bye_per_round(app, auth_client):
    division_id, team_ids = _setup_13_teams(app, auth_client)

    for round_no in range(1, 7):
        rv = auth_client.post("/swiss/generate", data={"round": round_no},
                              follow_redirects=True)
        assert rv.status_code == 200

        with app.app_context():
            round_matches = SwissMatch.query.filter_by(
                division_id=division_id, round_no=round_no
            ).all()
            bye_rows = [m for m in round_matches if m.team2_id is None]
            real_matches = [m for m in round_matches if m.team2_id is not None]

            assert len(bye_rows) == 1, f"Runde {round_no}: erwarte genau 1 Freilos, habe {len(bye_rows)}"
            assert bye_rows[0].result_type == "bye"
            # 12 restliche Teams -> 6 echte Paarungen
            assert len(real_matches) == 6

            # Jedes Team taucht in dieser Runde maximal einmal auf
            appearing = []
            for m in round_matches:
                appearing.append(m.team1_id)
                if m.team2_id:
                    appearing.append(m.team2_id)
            assert len(appearing) == len(set(appearing)) == 13

            # Ergebnisse für die echten Matches eintragen, damit die nächste
            # Runde generiert werden kann (all_results_entered).
            form = {"csrf_token": "x"}
            for m in real_matches:
                form[f"satz1score1_{m.id}"] = "6"
                form[f"satz1score2_{m.id}"] = "3"
                form[f"match_{m.id}"] = "1"
            auth_client.post(f"/swiss?round={round_no}", data=form)

    with app.app_context():
        all_byes = SwissMatch.query.filter_by(division_id=division_id, result_type="bye").all()
        assert len(all_byes) == 6, "6 Runden -> 6 Freilose insgesamt"
        bye_team_ids = [m.team1_id for m in all_byes]
        assert len(bye_team_ids) == len(set(bye_team_ids)), "kein Team sollte zweimal ein Freilos bekommen (13 Teams, nur 6 Freilose nötig)"


def test_bye_awards_two_points_automatically(app, auth_client):
    from flask import template_rendered

    division_id, team_ids = _setup_13_teams(app, auth_client)

    captured = {}

    def _record(sender, template, context, **extra):
        if template.name == "swiss.html":
            captured["points"] = {z["team"].id: z["points"] for z in context["tabelle"]}

    auth_client.post("/swiss/generate", data={"round": 1})
    with template_rendered.connected_to(_record, app):
        auth_client.get("/swiss?round=1")

    with app.app_context():
        bye_match = SwissMatch.query.filter_by(division_id=division_id, round_no=1, result_type="bye").first()
        assert bye_match is not None
        bye_team_id = bye_match.team1_id

    assert captured["points"][bye_team_id] == 2
