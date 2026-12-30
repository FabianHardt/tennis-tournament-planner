"""Plätze werden nur in der Konfiguration gepflegt, alle Zeitpläne lesen sie dort."""
import re
from datetime import datetime

import pytest

from tennis.planung import vorgaben
from tennis.extensions import db as _db
from tennis.models import FreizeitMatch, KoSlot, Match, Player, Setting, SwissMatch
from tests.conftest import plaetze

TERMIN = {"start_date": "2026-08-15", "start_time": "10:00", "duration": "60"}
PLAN = {"plan_start_date": "2026-08-15", "plan_start_time": "10:00", "plan_duration": "60"}


def _an():
    for name in ("swiss_enabled", "freizeit_enabled"):
        _db.session.merge(Setting(key=name, value="true"))
    _db.session.commit()


def _spiel(tournament, **felder):
    t = tournament["teams"]
    m = Match(division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["B1"],
              **{"round_no": 101, "is_ko": True, "round_label": "Halbfinale 1", **felder})
    _db.session.add(m)
    _db.session.commit()
    return m


def _freizeitspiel(tournament):
    ids = [p.id for p in Player.query.limit(4)]
    m = FreizeitMatch(round_no=1, division_id=tournament["division_id"], court=None,
                      team1_player1_id=ids[0], team1_player2_id=ids[1],
                      team2_player1_id=ids[2], team2_player2_id=ids[3])
    _db.session.add(m)
    _db.session.commit()
    return m


@pytest.mark.parametrize("text,erwartet", [
    ("Platz 1, Platz 2", ["Platz 1", "Platz 2"]),
    (" Platz  1 ,, platz 1,Halle", ["Platz 1", "Halle"]),
    ("", []), (None, [])])
def test_platzliste_ohne_leeres_und_doppeltes(text, erwartet):
    assert vorgaben.parse_courts(text) == erwartet


@pytest.mark.parametrize("pfad", ["/schedule", "/ko", "/swiss?round=1", "/freizeit?round=1"])
def test_formulare_zeigen_die_plaetze_nur_an(auth_client, tournament, pfad):
    _an()
    plaetze("Center Court, Halle 2")
    if "swiss" in pfad:
        auth_client.post("/swiss/generate", data={"round": 1})
    if "freizeit" in pfad:
        _freizeitspiel(tournament)
    html = auth_client.get(pfad).get_data(as_text=True)
    assert "2 Plätze:</strong> Center Court, Halle 2" in html
    assert "/config#plaetze" in html
    assert not re.search(r'name="(plan_)?(courts|court_count)"', html)


def test_mitgeschickte_plaetze_werden_ignoriert(auth_client, tournament):
    plaetze("Center Court")
    auth_client.post("/schedule/generate")
    auth_client.post("/schedule/plan", data={**TERMIN, "courts": "Platz 98, Platz 99"})
    assert {m.court for m in Match.query} == {"Center Court"}


@pytest.mark.parametrize("pfad,daten", [
    ("/schedule/plan", TERMIN), ("/schedule/plan-all", TERMIN), ("/ko/start", TERMIN),
    ("/ko/slots/reserve", TERMIN), ("/ko/slots/reserve-all", TERMIN),
    ("/ko/plan", TERMIN), ("/ko/plan-all", TERMIN),
    ("/swiss?round=1", {**PLAN, "set_swiss_schedule": "1"}),
    ("/freizeit?round=1", {**PLAN, "round": "1", "set_freizeit_schedule": "1"})])
def test_ohne_plaetze_verweist_die_planung_auf_die_konfiguration(
        auth_client, tournament, pfad, daten):
    _an()
    spiel_id = _spiel(tournament).id
    freizeit_id = _freizeitspiel(tournament).id
    auth_client.post("/swiss/generate", data={"round": 1})
    html = auth_client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
    assert "noch keine Plätze eingetragen" in html
    assert _db.session.get(Match, spiel_id).start_time is None
    assert _db.session.get(FreizeitMatch, freizeit_id).court is None
    assert SwissMatch.query.filter(SwissMatch.court.isnot(None)).count() == 0


def test_schweizer_system_und_freizeit_nutzen_die_turnierplaetze(auth_client, tournament):
    _an()
    plaetze("Halle 1, Halle 2")
    _freizeitspiel(tournament)
    auth_client.post("/swiss/generate", data={"round": 1})
    auth_client.post("/swiss?round=1", data={**PLAN, "set_swiss_schedule": "1"})
    auth_client.post("/freizeit?round=1",
                     data={**PLAN, "round": "1", "set_freizeit_schedule": "1"})
    assert {m.court for m in SwissMatch.query if m.team2_id} <= {"Halle 1", "Halle 2"}
    assert SwissMatch.query.filter(SwissMatch.court.isnot(None)).count()
    assert FreizeitMatch.query.one().court == "Halle 1"


def test_einzelner_termin_bietet_die_turnierplaetze_zur_auswahl(auth_client, tournament):
    plaetze("Platz 1, Platz 2")
    _spiel(tournament, court="Platz 2")
    _db.session.add(KoSlot(division_id=tournament["division_id"], round_no=102, label="Finale",
                           start_time=datetime(2026, 8, 16, 16), court="Alter Platz",
                           team1_hint="a", team2_hint="b"))
    _db.session.commit()
    html = auth_client.get("/ko").get_data(as_text=True)
    listen = re.findall(r'<select name="court".*?</select>', html, re.S)
    assert len(listen) == 2
    gewaehlt = {re.search(r'value="([^"]*)" selected', l)[1] for l in listen}
    assert gewaehlt == {"Platz 2", "Alter Platz"}
    assert all('value="Platz 1"' in l for l in listen)
    assert not re.search(r'<input[^>]*name="court"', html)


def test_konfiguration_speichert_bereinigt(auth_client):
    auth_client.post("/config", data={"tournament_courts": " Platz 1,,Platz 1 , Halle "})
    assert vorgaben.turnier_plaetze() == ["Platz 1", "Halle"]
    auth_client.post("/config", data={"tournament_courts": ""})
    assert vorgaben.turnier_plaetze() == []
