"""
Regressionstest für die Startseiten-Kachel: Sie zeigte für Swiss-Divisionen
immer 0 Punkte an, weil sie unconditional tabellen.compute_standings() (nur
Round-Robin-Match-Zeilen) aufrief, obwohl Swiss-Ergebnisse in SwissMatch
liegen. routes/main.py wählt jetzt je nach genutztem Modus die passende
Datenquelle für die Top-3-Anzeige.
"""
from flask import template_rendered

from tennis.extensions import db as _db
from tennis.models import Division, Player, Team, SwissMatch


def _make_team(division_id, n):
    p1 = Player(first_name=f"P{n}a", last_name="Test", division_id=division_id)
    p2 = Player(first_name=f"P{n}b", last_name="Test", division_id=division_id)
    _db.session.add_all([p1, p2])
    _db.session.flush()
    team = Team(name=f"Team {n}", division_id=division_id, player1_id=p1.id, player2_id=p2.id)
    _db.session.add(team)
    _db.session.flush()
    return team.id


def _capture_discipline_groups(app, client):
    captured = {}

    def _record(sender, template, context, **extra):
        if template.name == "index.html":
            captured["discipline_groups"] = context.get("discipline_groups")

    with template_rendered.connected_to(_record, app):
        client.get("/")
    return captured["discipline_groups"]


def test_dashboard_shows_real_points_for_swiss_division(app, auth_client):
    with app.app_context():
        div = Division(name="DashboardSwissCheck", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        t1 = _make_team(div.id, 1)
        t2 = _make_team(div.id, 2)
        m = SwissMatch(round_no=1, division_id=div.id, team1_id=t1, team2_id=t2,
                       satz1score1=6, satz1score2=2, satz2score1=6, satz2score2=3)
        _db.session.add(m)
        _db.session.commit()
        division_id = div.id

    groups = _capture_discipline_groups(app, auth_client)
    divs_by_id = {d["id"]: d for group in groups for d in group["divisions"]}
    top3 = divs_by_id[division_id]["top3"]
    assert top3, "Top-3-Liste darf für eine Swiss-Division mit Ergebnissen nicht leer sein"
    assert top3[0]["points"] == 2, "Team 1 hat gewonnen und muss 2 Punkte auf der Startseite zeigen"
    assert top3[1]["points"] == 0
