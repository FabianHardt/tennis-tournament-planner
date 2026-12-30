"""Gruppenzuordnung über das Formular.

Formularwerte sind Strings. `id`, `group_id` und `division_id` sind
INTEGER-Spalten — PostgreSQL vergleicht einen VARCHAR-Parameter nicht mit
einer Integer-Spalte und wirft UndefinedFunction, während SQLite dank
loser Typisierung stillschweigend durchläuft. Diese Tests laufen deshalb
gegen beide Backends (TEST_DATABASE_URL für PostgreSQL).
"""
from tennis.extensions import db as _db
from tennis.models import Group, Team


def _erstes_team_und_gruppe(app, division_id):
    with app.app_context():
        team = Team.query.filter_by(division_id=division_id).order_by(Team.id).first()
        gruppe = Group.query.filter_by(division_id=division_id).order_by(Group.id).first()
        return team.id, gruppe.id


def test_team_einer_gruppe_zuordnen(auth_client, app, tournament):
    division_id = tournament["division_id"]
    team_id, gruppen_id = _erstes_team_und_gruppe(app, division_id)

    with app.app_context():
        Team.query.get(team_id).group_id = None
        _db.session.commit()

    rv = auth_client.post("/teams/assign-group",
                          data={"team_id": str(team_id), "group_id": str(gruppen_id)},
                          follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        assert Team.query.get(team_id).group_id == gruppen_id


def test_zuordnung_aufheben(auth_client, app, tournament):
    """"– keine –" schickt ein leeres group_id und muss die Zuordnung lösen."""
    division_id = tournament["division_id"]
    team_id, gruppen_id = _erstes_team_und_gruppe(app, division_id)

    with app.app_context():
        Team.query.get(team_id).group_id = gruppen_id
        _db.session.commit()

    rv = auth_client.post("/teams/assign-group",
                          data={"team_id": str(team_id), "group_id": ""},
                          follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        assert Team.query.get(team_id).group_id is None, (
            "Ein leeres group_id muss die Zuordnung aufheben, nicht als Fehler gelten"
        )


def test_fremde_division_wird_nicht_zugeordnet(auth_client, app, tournament):
    """Eine Gruppe aus einer anderen Kategorie darf nicht zugewiesen werden."""
    from tests.test_schedule_cross_division import _zweite_division

    division_id = tournament["division_id"]
    zweite = _zweite_division(app)
    team_id, _ = _erstes_team_und_gruppe(app, division_id)

    with app.app_context():
        fremde_gruppe = Group.query.filter_by(division_id=zweite).first().id
        vorher = Team.query.get(team_id).group_id

    rv = auth_client.post("/teams/assign-group",
                          data={"team_id": str(team_id), "group_id": str(fremde_gruppe)},
                          follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        assert Team.query.get(team_id).group_id == vorher


def test_unbekanntes_team_wird_abgewiesen(auth_client, app, tournament):
    rv = auth_client.post("/teams/assign-group",
                          data={"team_id": "999999", "group_id": ""},
                          follow_redirects=True)
    assert rv.status_code == 200
    assert "nicht gefunden" in rv.get_data(as_text=True)
