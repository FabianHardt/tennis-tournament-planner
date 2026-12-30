"""Ein Seitenaufruf von /swiss darf keine Spiele anlegen.

Im Turnier 2026 tauchten in der Kategorie „Herren" vier SwissMatches auf, obwohl dort gar
kein Schweizer System gespielt wird: die Ansicht erzeugte die Paarungen der Runde beiläufig
beim Rendern. Ein GET – auch von einem Crawler oder einer Link-Vorschau – genügte also. Auf
der Anzeigetafel verdrängte das anschließend die Gruppentabellen durch eine leere
Swiss-Tabelle, weil die Kategorie als „Swiss-aktiv" galt.
"""
import pytest

from tennis.extensions import db as _db
from tennis.models import Setting, SwissMatch, User


@pytest.fixture()
def swiss_an(app):
    with app.app_context():
        s = Setting.query.filter_by(key="swiss_enabled").first()
        if s:
            s.value = "true"
        else:
            _db.session.add(Setting(key="swiss_enabled", value="true"))
        _db.session.commit()


@pytest.fixture()
def anon_client(auth_client, tournament):
    auth_client.post("/logout", follow_redirects=True)
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    return auth_client


def test_get_creates_no_matches_for_visitors(anon_client, app, tournament, swiss_an):
    rv = anon_client.get("/swiss?round=1")
    assert rv.status_code == 200
    with app.app_context():
        assert SwissMatch.query.count() == 0


def test_get_creates_no_matches_for_admins_either(auth_client, app, tournament, swiss_an):
    rv = auth_client.get("/swiss?round=1")
    assert rv.status_code == 200
    with app.app_context():
        assert SwissMatch.query.count() == 0
    # stattdessen wird der Knopf angeboten
    assert "/swiss/generate" in rv.get_data(as_text=True)


def test_admin_can_generate_explicitly(auth_client, app, tournament, swiss_an):
    rv = auth_client.post("/swiss/generate", data={"round": 1}, follow_redirects=True)
    assert rv.status_code == 200
    with app.app_context():
        assert SwissMatch.query.count() > 0


def test_generating_twice_does_not_duplicate(auth_client, app, tournament, swiss_an):
    auth_client.post("/swiss/generate", data={"round": 1}, follow_redirects=True)
    with app.app_context():
        vorher = SwissMatch.query.count()
    auth_client.post("/swiss/generate", data={"round": 1}, follow_redirects=True)
    with app.app_context():
        assert SwissMatch.query.count() == vorher


def test_visitor_cannot_generate(anon_client, app, tournament, swiss_an):
    rv = anon_client.post("/swiss/generate", data={"round": 1})
    assert rv.status_code == 302
    assert "/login" in rv.headers["Location"]
    with app.app_context():
        assert SwissMatch.query.count() == 0


def test_non_admin_cannot_generate(app, auth_client, tournament, swiss_an):
    with app.app_context():
        helfer = User(username="helfer", rolle="anmeldung")
        helfer.set_password("helfer")
        _db.session.add(helfer)
        _db.session.commit()
    auth_client.post("/logout", follow_redirects=True)
    auth_client.post("/login", data={"username": "helfer", "password": "helfer"})
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]

    auth_client.post("/swiss/generate", data={"round": 1}, follow_redirects=True)
    with app.app_context():
        assert SwissMatch.query.count() == 0


def test_disabled_mode_blocks_page_and_generation(auth_client, app, tournament):
    with app.app_context():
        s = Setting.query.filter_by(key="swiss_enabled").first()
        if s:
            s.value = "false"
        else:
            _db.session.add(Setting(key="swiss_enabled", value="false"))
        _db.session.commit()

    assert auth_client.get("/swiss").status_code == 302
    auth_client.post("/swiss/generate", data={"round": 1}, follow_redirects=True)
    with app.app_context():
        assert SwissMatch.query.count() == 0
