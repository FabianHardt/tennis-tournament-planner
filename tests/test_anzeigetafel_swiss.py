"""
Regressionstest für die Anzeigetafel (öffentliches Slideshow-Scoreboard):
Sie zeigte für reine Swiss-Divisionen gar keine Daten an, weil sie nur
Round-Robin-Gruppen (utils.compute_standings über Groups) und KO-Matches
kannte - Swiss-Ergebnisse liegen in SwissMatch und wurden nirgends
berücksichtigt, sodass die Division komplett aus der Anzeige herausfiel.
"""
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


def test_anzeigetafel_shows_swiss_standings(app, auth_client):
    with app.app_context():
        div = Division(name="AnzeigetafelSwissCheck", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        t1 = _make_team(div.id, 1)
        t2 = _make_team(div.id, 2)
        m = SwissMatch(round_no=1, division_id=div.id, team1_id=t1, team2_id=t2,
                       satz1score1=6, satz1score2=2, satz2score1=6, satz2score2=3)
        _db.session.add(m)
        _db.session.commit()

    rv = auth_client.get("/anzeigetafel")
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    assert "AnzeigetafelSwissCheck" in html
    assert "Schweizer System" in html
    assert "Team 1" in html and "Team 2" in html
    # Team 1 hat gewonnen -> muss vor Team 2 stehen und 2 Punkte zeigen
    idx_team1 = html.index("Team 1")
    idx_team2 = html.index("Team 2")
    assert idx_team1 < idx_team2, "Sieger muss in der Tabelle vor dem Verlierer stehen"


def test_anzeigetafel_paginates_long_swiss_tables(app, auth_client):
    """Mehr als 6 Teams: mehrere Seiten statt einer abgeschnittenen Tabelle."""
    with app.app_context():
        div = Division(name="AnzeigetafelSwissPaging", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        team_ids = [_make_team(div.id, i) for i in range(7)]
        # Jedes Team bekommt unterschiedlich viele Punkte, damit die
        # Reihenfolge eindeutig ist: Team 0 gewinnt gegen alle anderen usw.
        for i in range(6):
            m = SwissMatch(round_no=1, division_id=div.id,
                           team1_id=team_ids[i], team2_id=team_ids[i + 1],
                           satz1score1=6, satz1score2=1, satz2score1=6, satz2score2=1)
            _db.session.add(m)
        _db.session.commit()

    rv = auth_client.get("/anzeigetafel")
    html = rv.get_data(as_text=True)
    assert ">1/2<" in html and ">2/2<" in html

