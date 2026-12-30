from tennis.extensions import db as _db
from tennis.models import Team


def test_rename_team_blocked_for_non_admin(client, app, tournament):
    from tennis.models import User

    with app.app_context():
        user = User(username="player", rolle="anmeldung")
        user.set_password("pw")
        _db.session.add(user)
        _db.session.commit()

    client.post("/login", data={"username": "player", "password": "pw"})
    with client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]

    team_id = tournament["teams"]["A1"]
    rv = client.post(f"/teams/rename/{team_id}", data={"team_name": "Hacked"}, follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        team = db_get(Team, team_id)
        assert team.name == "Alpha"


def test_rename_team_works_before_schedule(auth_client, app, tournament):
    team_id = tournament["teams"]["A1"]
    rv = auth_client.post(
        f"/teams/rename/{team_id}", data={"team_name": "Neuer Name"}, follow_redirects=True
    )
    assert rv.status_code == 200

    with app.app_context():
        team = db_get(Team, team_id)
        assert team.name == "Neuer Name"
        assert team.player1_id is not None
        assert team.player2_id is not None


def test_rename_team_works_after_schedule_generated(auth_client, app, tournament):
    rv = auth_client.post("/schedule/generate", follow_redirects=True)
    assert rv.status_code == 200

    team_id = tournament["teams"]["A1"]
    with app.app_context():
        team = db_get(Team, team_id)
        original_p1, original_p2 = team.player1_id, team.player2_id

    rv = auth_client.post(
        f"/teams/rename/{team_id}", data={"team_name": "Umbenanntes Team"}, follow_redirects=True
    )
    assert rv.status_code == 200

    with app.app_context():
        team = db_get(Team, team_id)
        assert team.name == "Umbenanntes Team"
        # Spieler/Teamkonstellation bleibt unangetastet
        assert team.player1_id == original_p1
        assert team.player2_id == original_p2

    # Team-Erstellung/-Löschung bleibt weiterhin gesperrt
    rv = auth_client.post("/teams/reset", follow_redirects=True)
    with app.app_context():
        assert db_get(Team, team_id) is not None


def test_rename_team_rejects_empty_name(auth_client, app, tournament):
    team_id = tournament["teams"]["A1"]
    auth_client.post(f"/teams/rename/{team_id}", data={"team_name": "   "}, follow_redirects=True)

    with app.app_context():
        team = db_get(Team, team_id)
        assert team.name == "Alpha"


def db_get(model, pk):
    return model.query.get(pk)
