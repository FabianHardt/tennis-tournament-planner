"""Namen, Teams und Spiele sehen Besucher nur vom Tag vor dem Turnier bis zwei Wochen danach."""
from datetime import date, datetime, timedelta

import pytest

from tennis import zugriff
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Match, Participation, Player, Team

pytestmark = pytest.mark.vor_dem_turnier

TELEFON = "0170 5550123"
IM_TEAM, NUR_GESPEICHERT, TEAMNAME = "Imteamer", "Nurgespeichert", "Geheimpaarung"


def _beginn(tage, schluessel="tournament_start_date"):
    setze_einstellung(schluessel, (date.today() + timedelta(days=tage)).isoformat())
    db.session.commit()


def _ende(tage):
    _beginn(tage, "tournament_end_date")


@pytest.fixture
def besucher(app, auth_client, tournament):
    """Abgemeldeter Browser; ein Team mit Spiel und Ergebnis, dazu ein Spieler ohne Team."""
    for modus in ("ko_enabled", "roundrobin_enabled", "swiss_enabled", "freizeit_enabled"):
        setze_einstellung(modus, "true")
    spieler = [Player(first_name="Xaver", last_name=name, mobile_phone=TELEFON,
                      birth_year=1951, club_name="Geheimclub")
               for name in (IM_TEAM, "Partnerin", NUR_GESPEICHERT)]
    db.session.add_all(spieler)
    db.session.flush()
    for p in spieler:
        db.session.add(Participation(player_id=p.id, division_id=tournament["division_id"]))
    team = Team(name=TEAMNAME, division_id=tournament["division_id"],
                player1_id=spieler[0].id, player2_id=spieler[1].id)
    db.session.add(team)
    db.session.flush()
    db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=team.id,
                         team2_id=tournament["teams"]["A1"], satz1score1=6, satz1score2=3))
    db.session.commit()
    auth_client.post("/logout")
    auth_client.ids = [p.id for p in spieler]
    return auth_client


def _alle_seiten(app, client):
    """Jede GET-Route einmal, Routen mit Nummern für alle passenden Einträge."""
    for regel in app.url_map.iter_rules():
        if "GET" not in regel.methods or regel.endpoint == "static" or regel.endpoint.startswith("handbuch."):
            continue
        for nr in range(1, 5) if regel.arguments else (1,):
            pfad = regel.build({a: nr for a in regel.arguments})[1]
            for anhang in ("", *(f"?player_id={i}" for i in client.ids), "?team_id=9"):
                client.delete_cookie("mein_spieler")
                antwort = client.get(pfad + anhang)
                if not antwort.mimetype.startswith("image/"):
                    yield pfad + anhang, antwort.get_data(as_text=True)


@pytest.mark.parametrize("tage, verborgen", [(30, True), (2, True), (1, False), (0, False), (-3, False)])
def test_sichtbar_ab_dem_tag_vor_turnierbeginn(app, tage, verborgen):
    _beginn(tage)
    assert zugriff.namen_verborgen() is verborgen


@pytest.mark.parametrize("tage, verborgen", [(3, True), (1, False)])
def test_ohne_turnierbeginn_zaehlt_das_frueheste_spiel(besucher, tage, verborgen):
    assert zugriff.namen_verborgen()
    Match.query.first().start_time = datetime.now() + timedelta(days=tage)
    db.session.commit()
    assert zugriff.namen_verborgen() is verborgen


@pytest.mark.parametrize("tage, verborgen", [(3, False), (-14, False), (-15, True), (-200, True)])
def test_zwei_wochen_nach_turnierende_wieder_verborgen(app, tage, verborgen):
    _beginn(tage - 5 if tage < 0 else -1)
    _ende(tage)
    assert zugriff.namen_verborgen() is verborgen
    assert zugriff.namen_wieder_verborgen() is verborgen


@pytest.mark.parametrize("tage, verborgen", [(-14, False), (-15, True)])
def test_ohne_turnierende_zaehlt_das_letzte_spiel(besucher, tage, verborgen):
    _beginn(-30)
    Match.query.first().start_time = datetime.now() + timedelta(days=tage)
    db.session.commit()
    assert zugriff.namen_verborgen() is verborgen


def test_turnierende_vom_vorjahr_verbirgt_das_neue_turnier_nicht(app):
    _beginn(0)
    _ende(-360)
    assert not zugriff.namen_verborgen()


@pytest.mark.parametrize("beginn, ende", [(2, 5), (-20, -15)])
def test_vorher_und_nachher_steht_auf_keiner_seite_ein_name(app, besucher, beginn, ende):
    _beginn(beginn)
    _ende(ende)
    for pfad, text in _alle_seiten(app, besucher):
        for geheim in (IM_TEAM, NUR_GESPEICHERT, TEAMNAME, "Alpha", "Geheimclub", TELEFON):
            assert geheim not in text, f"{geheim} steht auf {pfad}"


def test_waehrend_des_turniers_bleiben_kontaktdaten_und_uebrige_spieler_verborgen(app, besucher):
    _beginn(0)
    seiten = dict(_alle_seiten(app, besucher))
    assert IM_TEAM in seiten["/mein-spielplan"] and TEAMNAME in seiten["/schedule"]
    for pfad, text in seiten.items():
        for geheim in (NUR_GESPEICHERT, TELEFON, "1951"):
            assert geheim not in text, f"{geheim} steht auf {pfad}"


def test_gemerkte_nummer_verraet_keinen_spieler_ohne_team(besucher):
    _beginn(0)
    besucher.set_cookie("mein_spieler", str(besucher.ids[2]))
    assert NUR_GESPEICHERT not in besucher.get("/mein-spielplan").get_data(as_text=True)


def test_besucher_erfahren_ab_wann_etwas_zu_sehen_ist(besucher):
    _beginn(5)
    tag = f"{date.today() + timedelta(days=4):%d.%m.%Y}"
    start = besucher.get("/")
    assert start.status_code == 200 and tag in start.get_data(as_text=True)
    plan = besucher.get("/schedule")
    assert plan.status_code == 403 and tag in plan.get_data(as_text=True)
    assert besucher.get("/export/division/2.png").status_code == 403
    assert 'href="/schedule"' not in start.get_data(as_text=True)


def test_angemeldete_sehen_alles_und_den_hinweis(besucher):
    besucher.post("/login", data={"username": "admin", "password": "admin"})
    assert "Turnierbeginn in der Konfiguration" in besucher.get("/").get_data(as_text=True)
    _beginn(5)
    assert "für Besucher erst ab" in besucher.get("/").get_data(as_text=True)
    assert TEAMNAME in besucher.get("/schedule").get_data(as_text=True)


def test_nach_dem_turnier_erfahren_alle_dass_es_vorbei_ist(besucher):
    _beginn(-20)
    _ende(-15)
    for pfad, status in (("/", 200), ("/schedule", 403)):
        antwort = besucher.get(pfad)
        assert antwort.status_code == status
        assert "Das Turnier ist vorbei" in antwort.get_data(as_text=True)
    besucher.post("/login", data={"username": "admin", "password": "admin"})
    assert "Das Turnier ist vorbei" in besucher.get("/").get_data(as_text=True)
    assert TEAMNAME in besucher.get("/schedule").get_data(as_text=True)


def test_suchmaschinen_sind_ausgeschlossen(client):
    assert "noindex" in client.get("/impressum").headers["X-Robots-Tag"]
