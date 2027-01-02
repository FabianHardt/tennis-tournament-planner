"""Anmeldung endet mit dem Passwort, ungültige Eingaben enden nie in einem Serverfehler."""
import pytest

from tennis.extensions import db as _db
from tennis.models import Match, Player, User

ZU_GROSS = "9" * 20


def _cookies(client):
    client.post("/login", data={"username": "admin", "password": "admin", "remember": "1"})
    return {name: client.get_cookie(name).value for name in ("session", "remember_token")}


def _angemeldet(app, name, wert):
    from flask import g
    g.pop("_login_user", None)  # die conftest hält einen App-Context offen
    fremd = app.test_client()
    fremd.set_cookie(name, wert)
    ergebnis = fremd.get("/config").status_code == 200
    g.pop("_login_user", None)
    return ergebnis


@pytest.mark.parametrize("cookie", ["session", "remember_token"])
def test_neues_passwort_beendet_alle_anmeldungen(app, auth_client, cookie):
    kopie = _cookies(auth_client)[cookie]
    assert _angemeldet(app, cookie, kopie)

    User.query.filter_by(username="admin").one().set_password("neu")
    _db.session.commit()

    assert not _angemeldet(app, cookie, kopie)


def test_anmeldung_ueberlebt_andere_aenderungen_am_konto(app, auth_client):
    kopie = _cookies(auth_client)["session"]
    User.query.filter_by(username="admin").one().rolle = "admin"
    _db.session.commit()
    assert _angemeldet(app, "session", kopie)


@pytest.mark.parametrize("kennung", ["1", "", ":", "abc:def", "1:falsch", "1:ü"])
def test_fremde_kennungen_melden_niemanden_an(app, auth_client, kennung):
    from tennis.extensions import login_manager
    assert login_manager._user_callback(kennung) is None


def test_merker_cookie_ist_geschuetzt_und_laeuft_nach_30_tagen_ab(app, client, monkeypatch):
    from tennis import create_app
    from tests.conftest import TEST_CONFIG
    monkeypatch.setenv("FLASK_DEBUG", "false")
    prod = create_app(TEST_CONFIG)
    assert prod.config["REMEMBER_COOKIE_SECURE"] is True
    assert prod.config["REMEMBER_COOKIE_SAMESITE"] == "Lax"
    assert prod.config["REMEMBER_COOKIE_DURATION"].days == 30


@pytest.mark.parametrize("ziel", [
    "http:fremde.example", "https:fremde.example", "http:/fremde.example", "https:///fremde.example",
    "//fremde.example", " //fremde.example", "/\\fremde.example", "https://localhost@fremde.example/",
    "https://fremde.example/", "javascript:alert(1)", "fremde.example"])
def test_weiterleitung_bleibt_auf_der_eigenen_seite(auth_client, tournament, ziel):
    for basis in ("http://localhost", "https://localhost"):
        rv = auth_client.post("/division/select", base_url=basis, data={
            "division_id": tournament["division_id"], "next": ziel})
        assert rv.headers["Location"] == "/"


@pytest.mark.parametrize("pfad", [
    f"/mein-spielplan?player_id={ZU_GROSS}", f"/mein-spielplan?team_id={ZU_GROSS}",
    f"/mein-spielplan.ics?player_id={ZU_GROSS}", f"/export/division/{ZU_GROSS}.png",
    f"/export/division/{ZU_GROSS}.txt"])
def test_zu_grosse_nummer_in_der_adresse_ist_kein_serverfehler(app, client, tournament, pfad):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    assert client.get(pfad).status_code in (302, 404)


def test_anmelden_ohne_passwort(client):
    rv = client.post("/login", data={"username": "admin"})
    assert rv.status_code == 302 and rv.headers["Location"].endswith("/login")


def _post(client, pfad, daten):
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    return client.post(pfad, data=daten, follow_redirects=True, headers={"Referer": "http://localhost/teams"})


@pytest.mark.parametrize("pfad, daten", [
    ("/division/select", {"division_id": ZU_GROSS}),
    ("/teams/assign-group", {"team_id": ZU_GROSS, "group_id": "1"}),
    ("/availability/add", {"player_id": ZU_GROSS, "date": "2026-01-01", "available_from": "10:00"})])
def test_zu_grosse_zahl_im_formular_wird_gemeldet(auth_client, tournament, pfad, daten):
    rv = _post(auth_client, pfad, daten)
    assert rv.status_code == 200
    assert "konnte nicht gespeichert werden" in rv.get_data(as_text=True)


@pytest.mark.parametrize("name", ["A" * 5000, "a\x00b"])
def test_ungueltiger_text_wird_gemeldet_und_nicht_gespeichert(auth_client, tournament, name):
    if _db.engine.dialect.name == "sqlite":
        pytest.skip("SQLite prüft weder Länge noch Nullzeichen")
    vorher = Player.query.count()
    rv = _post(auth_client, "/players", {"first_name": name, "last_name": "B"})
    assert rv.status_code == 200
    assert "konnte nicht gespeichert werden" in rv.get_data(as_text=True)
    assert Player.query.count() == vorher


def test_zu_hoher_satzwert_wird_abgelehnt(auth_client, tournament):
    t = tournament["teams"]
    m = Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["A2"])
    _db.session.add(m)
    _db.session.commit()
    rv = auth_client.post(f"/match/{m.id}", data={"satz1score1": ZU_GROSS, "satz1score2": "3"},
                          follow_redirects=True)
    assert "von 0 bis 99" in rv.get_data(as_text=True)
    assert m.satz1score1 is None


def test_ueberlange_spieldauer_wird_abgelehnt(auth_client, tournament):
    rv = auth_client.post("/schedule/plan", follow_redirects=True, data={
        "start_date": "2027-08-14", "start_time": "10:00", "duration": ZU_GROSS})
    assert "höchstens 1440 Minuten" in rv.get_data(as_text=True)


@pytest.mark.parametrize("jahr", ["abc", "65", "1899", "3000", "1965-05-01", "²⁰⁰⁰", ZU_GROSS])
def test_ungueltiges_geburtsjahr_wird_gemeldet(auth_client, tournament, jahr):
    vorher = Player.query.count()
    rv = auth_client.post("/players", follow_redirects=True, data={
        "first_name": "A", "last_name": "B", "birth_year": jahr})
    assert "Ungültiges Geburtsjahr" in rv.get_data(as_text=True)
    assert Player.query.count() == vorher
    spieler = Player.query.first()
    rv = auth_client.post(f"/players/edit/{spieler.id}", follow_redirects=True, data={
        "first_name": "Neu", "last_name": "Name", "birth_year": jahr})
    assert "Ungültiges Geburtsjahr" in rv.get_data(as_text=True)
    assert spieler.name != "Neu Name"
