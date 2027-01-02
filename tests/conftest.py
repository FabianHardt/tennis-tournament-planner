"""
pytest fixtures for the tennis tournament planner.

By default tests use an in-memory SQLite database.
Set TEST_DATABASE_URL to run against a real database (e.g. PostgreSQL):

    TEST_DATABASE_URL=postgresql://user:pw@localhost/test_tennis pytest tests/

Laufen die Tests mit `-n` parallel, braucht jeder Prozess eine eigene Datenbank:
test_tennis_gw0, test_tennis_gw1 usw.
"""
import os
from datetime import datetime
from functools import partial

import pytest
from tennis.anzeige import uebersicht
from tennis import create_app, models, nuliga, zugriff
from tennis.extensions import db as _db
from tennis.models import User, Division, Player, Team, Group, Match, Setting
from tennis.routes import main

# Das sichere Hashing ist absichtlich langsam und kostete ein Viertel der Laufzeit.
models.generate_password_hash = partial(models.generate_password_hash, method="pbkdf2:sha256:1")


def _datenbank():
    url = os.environ.get("TEST_DATABASE_URL")
    prozess = os.environ.get("PYTEST_XDIST_WORKER")
    if not url:
        return "sqlite:///:memory:"
    return f"{url}_{prozess}" if prozess else url


TEST_CONFIG = {
    "TESTING": True,
    "SQLALCHEMY_DATABASE_URI": _datenbank(),
    "WTF_CSRF_ENABLED": False,
    "SECRET_KEY": "test-secret",
    "SERVER_NAME": None,
    "RATELIMIT_ENABLED": False,
}


def plaetze(namen="Platz 1, Platz 2, Platz 3, Platz 4"):
    """Plätze in der Konfiguration hinterlegen – dort und nur dort liest die Planung sie."""
    eintrag = Setting.query.filter_by(key="tournament_courts").first()
    if eintrag is None:
        eintrag = Setting(key="tournament_courts")
        _db.session.add(eintrag)
    eintrag.value = namen
    _db.session.commit()


def plaetze_fuer_teilnehmer(stufe):
    """„immer“, „aufruf“ (Vorgabe) oder „nie“, siehe `anzeige/plaetze.py`."""
    Setting.query.filter_by(key="court_visibility").delete()
    _db.session.add(Setting(key="court_visibility", value=stufe))
    _db.session.commit()


@pytest.fixture()
def plaetze_immer(app):
    plaetze_fuer_teilnehmer("immer")


@pytest.fixture()
def mittag(monkeypatch):
    """Die Tagesübersicht (Startseite, Anzeigetafel) glaubt, es sei heute 12 Uhr.

    Für Spiele, die Stunden auseinander, aber am selben Tag liegen müssen.
    """
    zeit = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return zeit

    monkeypatch.setattr(uebersicht, "datetime", Uhr)
    monkeypatch.setattr(main, "datetime", Uhr)
    return zeit


@pytest.fixture(autouse=True)
def nuliga_nie_wirklich_abfragen(monkeypatch):
    """Kein Test fragt nuLiga wirklich ab; wer es doch tut, fällt auf."""
    def gesperrt(*_args, **_kwargs):
        raise AssertionError("Tests fragen nuLiga nicht ab.")
    monkeypatch.setattr(nuliga, "urlopen", gesperrt)


@pytest.fixture(autouse=True)
def namen_oeffentlich(request, monkeypatch):
    """Tests sehen die App wie während des Turniers, außer mit `@pytest.mark.vor_dem_turnier`."""
    if not request.node.get_closest_marker("vor_dem_turnier"):
        monkeypatch.setattr(zugriff, "namen_verborgen", lambda: False)


@pytest.fixture()
def app():
    """Create application with in-memory SQLite for each test."""
    application = create_app(TEST_CONFIG)
    with application.app_context():
        _db.create_all()
        yield application
        _db.session.remove()
        _db.drop_all()
        _db.engine.dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_client(app, client):
    """Test client that is logged in as admin."""
    with app.app_context():
        user = User(username="admin", rolle="admin")
        user.set_password("admin")
        _db.session.add(user)
        _db.session.commit()

    rv = client.post("/login", data={"username": "admin", "password": "admin"})
    assert rv.status_code in (200, 302), f"Login failed: {rv.status_code}"
    return client


@pytest.fixture()
def tournament(app, auth_client):
    """
    Creates a minimal 8-team tournament:
      - Division "Test"
      - 16 players (2 per team)
      - 8 teams split into 2 groups of 4
      - Active division set in session

    Returns a dict with team objects keyed A1–A4, B1–B4.
    """
    with app.app_context():
        div = Division(name="Test", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()

        team_defs = [
            # (key, team_name, p1_first, p1_last, p2_first, p2_last)
            ("A1", "Alpha",   "Anna",   "Alpha1",  "Bob",   "Alpha2"),
            ("A2", "Bravo",   "Carol",  "Bravo1",  "Dave",  "Bravo2"),
            ("A3", "Charlie", "Eve",    "Charlie1","Frank", "Charlie2"),
            ("A4", "Delta",   "Grace",  "Delta1",  "Hank",  "Delta2"),
            ("B1", "Echo",    "Iris",   "Echo1",   "Jack",  "Echo2"),
            ("B2", "Foxtrot", "Kate",   "Foxtrot1","Leo",   "Foxtrot2"),
            ("B3", "Golf",    "Mary",   "Golf1",   "Nick",  "Golf2"),
            ("B4", "Hotel",   "Olivia", "Hotel1",  "Pete",  "Hotel2"),
        ]

        teams = {}
        for key, tname, p1f, p1l, p2f, p2l in team_defs:
            p1 = Player(first_name=p1f, last_name=p1l, division_id=div.id)
            p2 = Player(first_name=p2f, last_name=p2l, division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            team = Team(
                name=tname,
                division_id=div.id,
                player1_id=p1.id,
                player2_id=p2.id,
            )
            _db.session.add(team)
            _db.session.flush()
            teams[key] = team.id  # store IDs, not ORM objects (avoid detached-instance issues)

        grp_a = Group(name="Gruppe A", division_id=div.id)
        grp_b = Group(name="Gruppe B", division_id=div.id)
        _db.session.add_all([grp_a, grp_b])
        _db.session.flush()

        for key in ("A1", "A2", "A3", "A4"):
            Team.query.get(teams[key]).group_id = grp_a.id
        for key in ("B1", "B2", "B3", "B4"):
            Team.query.get(teams[key]).group_id = grp_b.id

        _db.session.commit()
        division_id = div.id

    # Set the active division in the session
    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    return {"division_id": division_id, "teams": teams}


@pytest.fixture()
def vier_gruppen_division(app):
    """Kategorie mit 4 Gruppen à 2 Teams und erzeugtem Viertelfinale.

    Kleinste Konstellation, in der sich das Kreuz im Tableau zeigt: Gruppe A/B speisen
    Viertelfinale 1 und 2, Gruppe C/D die Viertelfinale 3 und 4.
    """
    def _bauen():
        div = Division(name="Kreuz", scoring_format="best_of_3", ko_per_group=2)
        _db.session.add(div)
        _db.session.flush()
        gruppen = []
        for g in range(4):
            gruppe = Group(name=f"Gruppe {chr(65 + g)}", division_id=div.id)
            _db.session.add(gruppe)
            _db.session.flush()
            gruppen.append(gruppe)
            for t in range(2):
                p1 = Player(first_name=f"K{g}{t}a", last_name="X", division_id=div.id)
                p2 = Player(first_name=f"K{g}{t}b", last_name="X", division_id=div.id)
                _db.session.add_all([p1, p2])
                _db.session.flush()
                _db.session.add(Team(name=f"K-{chr(65+g)}-{t+1}", division_id=div.id,
                                     group_id=gruppe.id, player1_id=p1.id, player2_id=p2.id))
        _db.session.flush()
        # Viertelfinale wie generate_ko_matches: Kreuz innerhalb der Gruppenpaare.
        teams = {g.name: Team.query.filter_by(group_id=g.id).order_by(Team.id).all()
                 for g in gruppen}
        paare = [("Gruppe A", "Gruppe B"), ("Gruppe C", "Gruppe D")]
        nr = 0
        for ga, gb in paare:
            for t1, t2 in ((teams[ga][0], teams[gb][1]), (teams[gb][0], teams[ga][1])):
                nr += 1
                _db.session.add(Match(round_no=100, division_id=div.id, is_ko=True,
                                      team1_id=t1.id, team2_id=t2.id,
                                      round_label=f"Viertelfinale {nr}"))
        _db.session.commit()
        return div
    return _bauen


def achtelfinale_anlegen():
    """Kategorie mit 8 Gruppen à 2 Teams und erzeugtem Achtelfinale; Teams heißen A1 … H2."""
    from tennis.routes.ko import ko_bracket_plan
    div = Division(name="Sechzehn", scoring_format="best_of_3", ko_per_group=2)
    _db.session.add(div)
    _db.session.flush()
    teams = {}
    for g in "ABCDEFGH":
        gruppe = Group(name=f"Gruppe {g}", division_id=div.id)
        _db.session.add(gruppe)
        _db.session.flush()
        for platz in (1, 2):
            paar = [Player(first_name=f"{g}{platz}{n}", last_name="X", division_id=div.id)
                    for n in "ab"]
            _db.session.add_all(paar)
            _db.session.flush()
            team = Team(name=f"{g}{platz}", division_id=div.id, group_id=gruppe.id,
                        player1_id=paar[0].id, player2_id=paar[1].id)
            _db.session.add(team)
            teams[f"{platz}. Gruppe {g}"] = team
    _db.session.flush()
    for e in ko_bracket_plan(div):
        if e["round_no"] == 99:
            _db.session.add(Match(round_no=99, is_ko=True, division_id=div.id,
                                  round_label=e["label"], team1_id=teams[e["team1_hint"]].id,
                                  team2_id=teams[e["team2_hint"]].id))
            _db.session.flush()
    _db.session.commit()
    return div.id


@pytest.fixture()
def achtelfinale(app):
    return achtelfinale_anlegen()
