"""Termine von Hand ändern: was gesperrt ist, was nur warnt und wie bestätigt wird."""
import re
from datetime import date, datetime, time

import pytest

from tennis.extensions import db
from tennis.models import (Division, FreizeitMatch, KoSlot, Match, PlayerAvailability, Setting,
                           SwissMatch, Team)
from tennis.planung.terminpruefung import pruefe
from tests.conftest import plaetze

TAG = date(2026, 8, 15)


def um(stunde, minute=0, tag=15):
    return datetime(2026, 8, tag, stunde, minute)


def _setze(**werte):
    for key, value in werte.items():
        Setting.query.filter_by(key=key).delete()
        db.session.add(Setting(key=key, value=value))
    db.session.commit()


@pytest.fixture
def plan(tournament):
    """Vier Gruppenspiele ohne gemeinsame Teams, dazu die Endrunde als Reservierung."""
    plaetze()
    did, t = tournament["division_id"], tournament["teams"]

    def spiel(a, b, beginn, platz, **felder):
        m = Match(round_no=felder.pop("round_no", 1), division_id=did, team1_id=t[a], team2_id=t[b],
                  start_time=beginn, court=platz, **felder)
        db.session.add(m)
        return m

    def slot(label, nr, h1, h2, beginn, platz):
        s = KoSlot(division_id=did, round_no=nr, label=label, team1_hint=h1, team2_hint=h2,
                   start_time=beginn, court=platz)
        db.session.add(s)
        return s

    eintraege = {
        "a12": spiel("A1", "A2", um(10), "Platz 1"),
        "a34": spiel("A3", "A4", um(10), "Platz 2"),
        "b12": spiel("B1", "B2", um(11), "Platz 1"),
        "a13": spiel("A1", "A3", um(12), "Platz 1"),
        "hf1": slot("Halbfinale 1", 101, "1. Gruppe A", "2. Gruppe B", um(15), "Platz 1"),
        "hf2": slot("Halbfinale 2", 101, "1. Gruppe B", "2. Gruppe A", um(15), "Platz 2"),
        "finale": slot("Finale", 102, "Sieger Halbfinale 1", "Sieger Halbfinale 2", um(17), "Platz 1"),
        "p3": slot("Spiel um Platz 3", 103, "Verlierer Halbfinale 1", "Verlierer Halbfinale 2",
                   um(17), "Platz 2"),
    }
    db.session.commit()
    return eintraege


def _ergebnis(m):
    m.satz1score1, m.satz1score2 = 6, 2
    db.session.commit()


def test_freier_termin_ist_erlaubt(plan):
    p = pruefe({plan["a12"]: (um(9), "Platz 3")})
    assert (p.gesperrt, p.warnungen) == ([], [])


@pytest.mark.parametrize("beginn, belegt", [
    (um(11), True), (um(11, 30), True), (um(10, 30), True), (um(12), False)])
def test_platz_zaehlt_ueber_die_ganze_spieldauer(plan, beginn, belegt):
    plan["a13"].start_time = um(9)
    db.session.commit()
    p = pruefe({plan["a34"]: (beginn, "platz 1 ")})
    assert bool(p.gesperrt) == belegt
    if belegt:
        assert "ist schon belegt" in p.gesperrt[0]


def test_reservierung_belegt_den_platz(plan):
    assert "Halbfinale 1" in pruefe({plan["a12"]: (um(15), "Platz 1")}).gesperrt[0]


def test_reservierung_zaehlt_nicht_wenn_es_das_spiel_schon_gibt(plan, tournament):
    t = tournament["teams"]
    db.session.add(Match(round_no=101, round_label="Halbfinale 1", is_ko=True, team1_id=t["A1"],
                         team2_id=t["B2"], division_id=tournament["division_id"]))
    plan["a13"].start_time = um(9)
    db.session.commit()
    assert not any("belegt" in s for s in pruefe({plan["a34"]: (um(15), "Platz 1")}).gesperrt)


def test_spieler_doppelt(plan):
    gesperrt = pruefe({plan["a13"]: (um(10, 30), "Platz 3")}).gesperrt
    assert len(gesperrt) == 2
    assert "Anna Alpha1 und Bob Alpha2 haben dann schon ein Spiel" in gesperrt[0]


@pytest.mark.parametrize("modus", ["swiss", "freizeit"])
def test_spieler_und_platz_in_anderer_kategorie(plan, tournament, modus):
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    a1, b1 = (db.session.get(Team, tournament["teams"][k]) for k in ("A1", "B1"))
    if modus == "swiss":
        db.session.add(SwissMatch(round_no=1, division_id=andere.id, team1_id=a1.id, team2_id=b1.id,
                                  start_time=um(9), court="Platz 4"))
    else:
        db.session.add(FreizeitMatch(round_no=1, division_id=andere.id, team1_player1_id=a1.player1_id,
                                     team2_player1_id=b1.player1_id, start_time=um(9), court="Platz 4"))
    db.session.commit()
    _setze(**{f"{modus}_enabled": "false"})
    assert pruefe({plan["a12"]: (um(9), "Platz 4")}).gesperrt == []
    _setze(**{f"{modus}_enabled": "true"})
    gesperrt = pruefe({plan["a12"]: (um(9), "Platz 4")}).gesperrt
    assert ["belegt" in gesperrt[0], "dann schon ein Spiel" in gesperrt[1]] == [True, True]
    assert "(Mixed)" in gesperrt[0]


def test_beendetes_spiel_gibt_platz_und_spieler_frei(plan):
    _ergebnis(plan["a12"])
    plan["b12"].start_time = um(9)
    plan["a34"].start_time = um(9)
    db.session.commit()
    assert pruefe({plan["a13"]: (um(10, 45), "Platz 1")}).gesperrt == []


def test_spiel_mit_ergebnis_bleibt(plan):
    _ergebnis(plan["a12"])
    assert "hat schon ein Ergebnis" in pruefe({plan["a12"]: (um(9), "Platz 3")}).gesperrt[0]
    assert "hat schon ein Ergebnis" in pruefe({plan["a12"]: (None, None)}).gesperrt[0]


@pytest.mark.parametrize("wer, beginn", [
    ("finale", um(14)), ("finale", um(15, 30)), ("p3", um(14)), ("hf1", um(16, 30)), ("hf1", um(12, 30)),
    ("a13", um(14, 30))])
def test_falsche_rundenfolge(plan, wer, beginn):
    gesperrt = pruefe({plan[wer]: (beginn, "Platz 4")}).gesperrt
    assert any("kann erst nach" in s for s in gesperrt)
    assert all("kann erst nach" in s or "Nach dem letzten Finale" in s for s in gesperrt)


def test_unabhaengige_runden_sind_frei(plan):
    """Das Finale wartet nicht auf das Spiel um Platz 3, aber danach darf keines mehr beginnen."""
    assert pruefe({plan["p3"]: (plan["finale"].start_time, "Platz 4")}).gesperrt == []
    assert "Nach dem letzten Finale" in pruefe({plan["p3"]: (um(18), "Platz 4")}).gesperrt[0]
    assert pruefe({plan["finale"]: (um(19), "Platz 4")}).gesperrt == []


def test_tausch_wird_gemeinsam_geprueft(plan):
    a12, b12 = plan["a12"], plan["b12"]
    tausch = {a12: (b12.start_time, b12.court), b12: (a12.start_time, a12.court)}
    assert pruefe(tausch).gesperrt == []
    assert pruefe({a12: tausch[a12]}).gesperrt


def test_neuer_platz_scheitert_nicht_an_altem_zeitproblem(plan):
    plan["finale"].start_time = um(14)
    db.session.add(PlayerAvailability(player_id=plan["a12"].team1.player1_id, date=TAG,
                                      available_from=time(11)))
    db.session.commit()
    assert pruefe({plan["finale"]: (um(14), "Platz 4")}).gesperrt == []
    assert pruefe({plan["a12"]: (um(10), "Platz 4")}).warnungen == []


def test_verfuegbarkeit_warnt(plan):
    db.session.add(PlayerAvailability(player_id=plan["a12"].team1.player1_id, date=TAG,
                                      available_from=time(10)))
    db.session.commit()
    p = pruefe({plan["a12"]: (um(9), "Platz 3")})
    assert p.gesperrt == [] and p.warnungen == ["Anna Alpha1 kann erst ab 10:00 Uhr."]


def test_zeitfenster_und_phasen_warnen(plan, tournament):
    _setze(tournament_daily_start_time="09:00", tournament_daily_end_time="19:00",
           tournament_end_date="2026-08-16", tournament_group_phase_end="2026-08-14")
    a12 = plan["a12"]

    def warnungen(eintrag, beginn):
        return pruefe({eintrag: (beginn, "Platz 4")}).warnungen

    assert "außerhalb der Spielzeiten" in warnungen(a12, um(8))[0]
    assert "18:30 bis 19:30" in warnungen(a12, um(18, 30, tag=14))[0]
    assert warnungen(a12, um(18, tag=14)) == []
    assert warnungen(a12, um(9)) == ["Die Gruppenphase endet am 14.08.2026."]
    assert warnungen(plan["finale"], um(12, tag=17)) == ["Das Turnier endet am 16.08.2026."]


def test_angekuendigte_finalzeit_warnt(plan, tournament):
    db.session.get(Division, tournament["division_id"]).finale_start = um(17)
    db.session.commit()
    assert "angekündigt" in pruefe({plan["finale"]: (um(18), "Platz 1")}).warnungen[0]
    assert pruefe({plan["p3"]: (um(18), "Platz 1")}).warnungen == []


# --- Formulare ---------------------------------------------------------------------------------

def _wege(plan, tournament):
    swiss = SwissMatch(round_no=1, division_id=tournament["division_id"], team1_id=tournament["teams"]["B3"],
                       team2_id=tournament["teams"]["B4"], start_time=um(9), court="Platz 4")
    db.session.add(swiss)
    db.session.commit()
    _setze(swiss_enabled="true")
    return {
        "spielplan": (plan["a12"], f"/match/{plan['a12'].id}/edit_time"),
        "slot": (plan["finale"], f"/ko/slot/{plan['finale'].id}/edit"),
        "swiss": (swiss, f"/termin/swiss/{swiss.id}"),
    }


@pytest.mark.parametrize("weg", ["spielplan", "slot", "swiss"])
def test_warnung_speichert_erst_nach_bestaetigung(plan, tournament, auth_client, weg):
    _setze(tournament_daily_start_time="09:00", tournament_daily_end_time="19:00")
    eintrag, pfad = _wege(plan, tournament)[weg]
    neu = um(20) if weg == "slot" else um(8)
    vorher = eintrag.start_time
    daten = {"start_date": "2026-08-15", "start_time": f"{neu:%H:%M}", "court": "Platz 3"}

    html = auth_client.post(pfad, data=daten).get_data(as_text=True)
    db.session.refresh(eintrag)
    assert "Trotzdem speichern" in html and eintrag.start_time == vorher

    felder = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"',
                             html[html.index("Noch ist nichts gespeichert"):]))
    ziel = re.search(r'<form method="post" action="([^"]*)" class="schlicht"', html).group(1)
    assert auth_client.post(ziel, data=felder).status_code == 302
    db.session.refresh(eintrag)
    assert eintrag.start_time == neu


def test_geaenderter_plan_fragt_erneut(plan, auth_client):
    _setze(tournament_daily_start_time="09:00", tournament_daily_end_time="19:00")
    a12 = plan["a12"]
    pfad, daten = f"/match/{a12.id}/edit_time", {"start_date": "2026-08-15", "start_time": "08:00"}
    kennung = pruefe({a12: (um(8), a12.court)}).kennung
    a12.start_time = um(9)
    db.session.commit()
    html = auth_client.post(pfad, data={**daten, "bestaetigt": kennung}).get_data(as_text=True)
    db.session.refresh(a12)
    assert "Trotzdem speichern" in html and a12.start_time == um(9)


def test_gesperrtes_laesst_sich_nicht_bestaetigen(plan, auth_client):
    a12 = plan["a12"]
    for extra in ({}, {"bestaetigt": pruefe({a12: (um(11), "Platz 1")}).kennung}):
        rv = auth_client.post(f"/match/{a12.id}/edit_time", follow_redirects=True, data={
            "start_date": "2026-08-15", "start_time": "11:00", "court": "Platz 1", **extra})
        html = rv.get_data(as_text=True)
        assert "Nicht gespeichert." in html and "Platz 1 ist schon belegt" in html
        db.session.refresh(a12)
        assert a12.start_time == um(10)


def test_termin_entfernen_geht_ohne_rueckfrage(plan, auth_client):
    rv = auth_client.post(f"/match/{plan['a12'].id}/edit_time", data={"start_date": "", "start_time": ""})
    db.session.refresh(plan["a12"])
    assert rv.status_code == 302 and plan["a12"].start_time is None

