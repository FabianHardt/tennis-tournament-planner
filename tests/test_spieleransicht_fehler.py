"""Fehler, die Spieler auf ihren Seiten gesehen haben."""
import re
from datetime import datetime, timedelta

import pytest

from tennis.anzeige import texte
from tennis.extensions import db as _db
from tennis.models import KoSlot, Match, Setting, Team
from tennis.routes.schedule import naechstes_spiel

COURT = "Center Court 42"


def _spiel(tournament, t1, t2, **felder):
    felder.setdefault("round_no", 1)
    m = Match(division_id=tournament["division_id"], team1_id=tournament["teams"][t1],
              team2_id=tournament["teams"][t2], **felder)
    _db.session.add(m)
    _db.session.commit()
    return m


def _anonym(client, tournament):
    client.post("/logout")
    with client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    return client


# --- Kampflos und Aufgabe ---

@pytest.mark.parametrize("art,text", [("walkover_team1", "kampflos"),
                                      ("retirement_team2", "Aufgabe")])
@pytest.mark.parametrize("pfad", ["/schedule", "/schedule/board"])
def test_sieg_ohne_saetze_steht_im_klartext(auth_client, tournament, pfad, art, text):
    _spiel(tournament, "A1", "A2", result_type=art)
    html = auth_client.get(pfad).get_data(as_text=True).replace("&shy;", "")
    assert not re.search(r"None\s*:\s*None", html)
    vorn, hinten = ("Alpha", "Bravo") if art.endswith("team1") else ("Bravo", "Alpha")
    if pfad == "/schedule":
        zeile = html[html.index('class="tafel-zeile sieger"'):].split("</div>")[0]
        assert vorn in zeile and "(Sieger)" in zeile and text in zeile
    else:
        zeilen = html[html.index('<table class="kreuz">'):].split("<tr>")
        je_team = {name: next(z for z in zeilen if f"</span>{name}</th>" in z) for name in (vorn, hinten)}
        assert "Sieg</span>" in je_team[vorn] and text in je_team[vorn]
        assert "Sieg</span>" not in je_team[hinten] and text in je_team[hinten]


def test_kampflos_steht_auch_in_der_endrunde(auth_client, tournament):
    _spiel(tournament, "A1", "B1", round_no=102, is_ko=True, round_label="Finale",
           result_type="walkover_team1")
    html = _anonym(auth_client, tournament).get("/ko").get_data(as_text=True)
    assert "kampflos" in html


# --- Wochentag ---

@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan"])
def test_wochentag_ist_deutsch(auth_client, tournament, pfad):
    beginn = datetime.now() + timedelta(days=3)
    m = _spiel(tournament, "A1", "A2", start_time=beginn)
    auth_client.get(f"/mein-spielplan?player_id={m.team1.player1_id}")
    html = auth_client.get(pfad).get_data(as_text=True)
    assert f"{texte.WOCHENTAGE[beginn.weekday()]}, {beginn:%d.%m.}" in html
    assert f"{beginn:%A}, {beginn:%d.%m.}" not in html


# --- Verspätete Spiele ---

def _partie(start, fertig=False):
    return {"start_time": start, "is_completed": fertig}


def test_verspaetetes_spiel_bleibt_stehen():
    jetzt = datetime.now()
    dran = _partie(jetzt - timedelta(minutes=20))
    n = naechstes_spiel([dran, _partie(jetzt + timedelta(hours=4))], jetzt)
    assert n["start_time"] == dran["start_time"]
    assert n["jetzt_dran"]


def test_nach_drei_stunden_ohne_ergebnis_kommt_das_naechste():
    jetzt = datetime.now()
    spaeter = _partie(jetzt + timedelta(hours=1))
    n = naechstes_spiel([_partie(jetzt - timedelta(hours=3, minutes=1)), spaeter], jetzt)
    assert n["start_time"] == spaeter["start_time"]
    assert not n["jetzt_dran"]


def test_beginnt_das_naechste_spiel_loest_es_das_alte_ab():
    jetzt = datetime.now()
    neu = _partie(jetzt - timedelta(minutes=1))
    n = naechstes_spiel([_partie(jetzt - timedelta(hours=2)), neu], jetzt)
    assert n["start_time"] == neu["start_time"]


def test_karte_sagt_jetzt_dran(auth_client, tournament):
    beginn = datetime.now() - timedelta(minutes=10)
    m = _spiel(tournament, "A1", "A2", start_time=beginn)
    html = auth_client.get(
        f"/mein-spielplan?player_id={m.team1.player1_id}").get_data(as_text=True)
    assert "Jetzt dran" in html and f"seit {beginn:%H:%M} Uhr" in html


# --- Ruhetag ---

def test_ruhetag_ist_nicht_das_turnierende(auth_client, tournament):
    mittag = datetime.now().replace(hour=12, minute=0)
    _spiel(tournament, "A1", "A2", start_time=mittag - timedelta(days=1))
    _spiel(tournament, "A3", "A4", start_time=mittag + timedelta(days=3))
    html = auth_client.get("/").get_data(as_text=True)
    assert "Das Turnier ist gespielt" not in html
    assert texte.tag_label((mittag + timedelta(days=3)).date()) in html


@pytest.mark.parametrize("tage", [0, 2])
def test_reservierte_endrunde_ist_nicht_das_turnierende(auth_client, tournament, tage):
    """Die Paarung steht noch nicht fest, der Termin schon."""
    mittag = datetime.now().replace(hour=12, minute=0)
    _spiel(tournament, "A1", "A2", start_time=mittag - timedelta(days=1),
           satz1score1=6, satz1score2=1)
    _db.session.add(KoSlot(division_id=tournament["division_id"], round_no=102,
                           label="Finale", start_time=mittag + timedelta(days=tage)))
    _db.session.commit()
    html = auth_client.get("/").get_data(as_text=True)
    assert "Das Turnier ist gespielt" not in html
    if tage:
        assert texte.tag_label((mittag + timedelta(days=tage)).date()) in html
    else:
        assert "Heute wird nicht gespielt" not in html


def test_nach_dem_letzten_spieltag_ist_das_turnier_gespielt(auth_client, tournament):
    _spiel(tournament, "A1", "A2", start_time=datetime.now() - timedelta(days=2))
    assert "Das Turnier ist gespielt" in auth_client.get("/").get_data(as_text=True)


# --- Ausgeblendete Plätze ---

@pytest.mark.parametrize("sichtbar", [True, False])
def test_platz_in_endrunde_und_kalender_folgt_dem_schalter(auth_client, tournament, sichtbar):
    _db.session.add(Setting(key="court_visibility", value="immer" if sichtbar else "nie"))
    m = _spiel(tournament, "A1", "B1", round_no=102, is_ko=True, round_label="Finale",
               court=COURT, start_time=datetime.now() + timedelta(days=1))
    pid = _db.session.get(Team, m.team1_id).player1_id
    client = _anonym(auth_client, tournament)
    for pfad in ("/ko", f"/mein-spielplan.ics?player_id={pid}"):
        assert (COURT in client.get(pfad).get_data(as_text=True)) is sichtbar, pfad


def test_endrundenbaum_hebt_den_sieger_hervor(auth_client, tournament):
    _spiel(tournament, "A1", "B1", round_no=102, is_ko=True, round_label="Finale",
           satz1score1=2, satz1score2=6)
    html = auth_client.get("/ko").get_data(as_text=True)
    baum = html[html.index('data-round="finale"'):]
    zeilen = re.findall(r'<div class="tafel-zeile([^"]*)">\s*<span class="tafel-team">([^<]+)', baum)[:2]
    assert zeilen == [("", "Alpha"), (" sieger", "Echo")]
