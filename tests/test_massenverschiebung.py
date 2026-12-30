"""Viele Spiele auf einmal verschieben: neue Termine, Ausweichen, Vorschau und Speichern."""
import re
from datetime import datetime, time, timedelta

import pytest

from tennis import durchsage
from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, PlayerAvailability, Team
from tennis.planung import finalschluss
from tennis.planung.massenverschiebung import Massenverschiebung
from tennis.planung.terminpruefung import Plan, pruefe
from tests.conftest import plaetze
from tests.test_endrunde_verteilung import SA, _start, turnier  # noqa: F401
from tests.test_termine_tauschen import JETZT, TAG, plan, um  # noqa: F401
from tests.test_terminpruefung import _ergebnis, _setze

STUNDE = timedelta(hours=1)


def _verschiebe(ab=None, spanne=STUNDE, **wahl):
    v = Massenverschiebung(Plan(), ab or um(9), spanne, jetzt=JETZT, **wahl)
    if not v.unmoeglich:
        assert pruefe(v.neu).gesperrt == []
    return v


def _slot(label, runde, beginn, platz, eins="1. Gruppe A", zwei="1. Gruppe B"):
    s = KoSlot(division_id=Division.query.filter_by(name="Test").one().id, round_no=runde, label=label, start_time=beginn, court=platz,
               team1_hint=eins, team2_hint=zwei)
    db.session.add(s)
    db.session.commit()
    return s


@pytest.fixture
def endrunde(plan):  # noqa: F811
    """Halbfinale um 15, Finale um 17 Uhr am zweiten Tag, davor nur das Gruppenspiel um 9."""
    return (_slot("Halbfinale 1", 101, um(15, tag=1), "Platz 1"),
            _slot("Finale", 102, um(17, tag=1), "Platz 1", "Sieger Halbfinale 1", "Sieger Halbfinale 2"))


# --- Um eine Zeitspanne ------------------------------------------------------------------------

def test_alle_spiele_des_tages_ruecken_gleich_weit(plan):  # noqa: F811
    v = _verschiebe(spanne=timedelta(minutes=90))
    assert v.neu == {plan["a12"]: (um(11, 30), "Platz 1"), plan["a34"]: (um(11, 30), "Platz 2"),
                     plan["b12"]: (um(12, 30), "Platz 1"), plan["b34"]: (um(15, 30), "Platz 1")}
    assert (v.ausgewichen, v.unmoeglich, v.bleibt) == ({}, {}, {})


def test_nur_ab_der_uhrzeit_und_nur_auf_dem_gewaehlten_platz(plan):  # noqa: F811
    assert set(_verschiebe(um(11)).neu) == {plan["b12"], plan["b34"]}
    v = _verschiebe(plaetze=["platz 2"])
    assert v.neu == {plan["a34"]: (um(11), "Platz 2")}


def test_ergebnis_aufruf_und_herausgenommenes_bleiben(plan):  # noqa: F811
    _ergebnis(plan["a12"])
    heute = datetime.now()
    plan["a34"].aufgerufen_am, plan["a34"].aufruf_platz = heute, "Platz 2"
    db.session.commit()
    v = _verschiebe(ausgenommen=[plan["b34"]])
    assert set(v.neu) == {plan["b12"]}
    assert set(v.bleibt) == {plan["a34"], plan["b34"]}
    assert "gerade auf Platz 2" in v.bleibt[plan["a34"]]


def test_was_nicht_mehr_in_den_tag_passt_kommt_auf_den_naechsten_freien_termin(plan):  # noqa: F811
    plan["b34"].start_time = um(17)
    plan["b12"].start_time = um(16)
    db.session.commit()
    plaetze("Platz 1")
    v = _verschiebe(um(16), ausgenommen=())
    assert "außerhalb der Spielzeiten" in v.ausgewichen[plan["b34"]]
    assert set(v.ausgewichen) == {plan["b34"]} and v.neu[plan["b34"]][0].date() > TAG


def test_passt_der_alte_termin_noch_wird_das_gesagt(plan):  # noqa: F811
    plan["b34"].start_time = um(17)
    db.session.commit()
    v = _verschiebe()
    assert plan["b34"] not in v.neu and "bisherige Termin passt noch" in v.bleibt[plan["b34"]]


def test_volle_tage_nennen_spiel_und_grund(plan):  # noqa: F811
    for tag in (0, 1):
        db.session.add(PlayerAvailability(player_id=plan["b34"].team1.player1_id, date=TAG + timedelta(days=tag),
                                          available_until=time(15)))
    db.session.add(PlayerAvailability(player_id=plan["b34"].team2.player1_id, date=TAG + timedelta(days=1),
                                      available_until=time(0)))
    db.session.commit()
    v = _verschiebe(spanne=timedelta(hours=5))
    assert list(v.unmoeglich) == [plan["b34"]] and plan["b34"] not in v.neu
    assert "Spielzeiten" in v.unmoeglich[plan["b34"]] or "kann nur bis" in v.unmoeglich[plan["b34"]]


def test_verfuegbarkeit_wird_beachtet(plan):  # noqa: F811
    db.session.add(PlayerAvailability(player_id=plan["a12"].team1.player1_id, date=TAG, available_until=time(12, 30)))
    db.session.commit()
    v = _verschiebe(spanne=timedelta(hours=2))
    assert "kann nur bis 12:30 Uhr" in v.ausgewichen[plan["a12"]]
    assert v.neu[plan["a12"]][0].date() > TAG


def test_zwei_spiele_einer_person_bekommen_eine_pause(plan):  # noqa: F811
    _setze(tournament_ko_pause="30")
    v = _verschiebe(spanne=None)
    beginn = {m: v.neu.get(m, (m.start_time,))[0] for m in (plan["a12"], plan["a34"], plan["a13"])}
    for m in ("a12", "a34"):
        assert abs(beginn[plan[m]] - beginn[plan["a13"]]) >= timedelta(minutes=90)


def test_mehrere_kategorien_mit_gemeinsamen_spielern(plan):  # noqa: F811
    mixed = Division(name="Mixed")
    db.session.add(mixed)
    db.session.flush()
    teams = [Team(name=n, division_id=mixed.id, player1_id=m.team1.player1_id, player2_id=m.team2.player1_id)
             for n, m in (("Eins", plan["a12"]), ("Zwei", plan["b12"]))]
    db.session.add_all(teams)
    db.session.flush()
    m = Match(round_no=1, division_id=mixed.id, team1_id=teams[0].id, team2_id=teams[1].id,
              start_time=um(16), court="Platz 1")
    db.session.add(m)
    db.session.commit()
    v = _verschiebe(spanne=timedelta(hours=2))
    assert m in v.ausgewichen and len(v.neu) == 5


# --- Andere Tage und Endrunde ------------------------------------------------------------------

def test_auf_die_naechsten_tage(plan):  # noqa: F811
    v = _verschiebe(spanne=None)
    assert set(v.neu) == {plan[k] for k in ("a12", "a34", "b12", "b34")}
    assert {b.date() for b, _p in v.neu.values()} == {TAG + timedelta(days=1)}
    assert not v.ausgewichen


def test_reservierungen_ruecken_nur_nach_wenn_sie_muessen(plan, endrunde):  # noqa: F811
    halbfinale, finale = endrunde
    assert halbfinale not in _verschiebe(spanne=None).neu
    halbfinale.start_time = um(10, tag=1)
    db.session.commit()
    v = _verschiebe(spanne=None)
    assert v.neu[halbfinale][0] >= max(v.neu[plan[k]][0] for k in ("a12", "a34", "b12", "b34")) + STUNDE
    assert v.neu.get(finale, (finale.start_time,))[0] >= v.neu[halbfinale][0] + STUNDE


def test_angekuendigtes_finale_bleibt_ohne_zustimmung(plan, endrunde):  # noqa: F811
    halbfinale, finale = endrunde
    halbfinale.start_time, finale.start_time = um(14, tag=1), um(16, tag=1)
    finale.division.finale_start = um(16, tag=1)
    db.session.commit()
    v = _verschiebe(um(12, tag=1), timedelta(minutes=90))
    assert "angekündigt" in v.bleibt[finale]
    assert finale not in v.neu and v.neu.get(halbfinale, (um(14, tag=1),))[0] <= um(15, tag=1)
    assert "Finale" in v.ausgewichen.get(halbfinale, "Finale")

    v = _verschiebe(um(12, tag=1), timedelta(minutes=60), mit_finale=True)
    assert v.neu == {halbfinale: (um(15, tag=1), "Platz 1"), finale: (um(17, tag=1), "Platz 1")}


def test_herausgenommener_nachruecker_wird_genannt(plan, endrunde):  # noqa: F811
    halbfinale, _finale = endrunde
    halbfinale.start_time = um(10, tag=1)
    db.session.commit()
    v = _verschiebe(spanne=None, ausgenommen=[halbfinale])
    assert "herausgenommen" in v.bleibt[halbfinale]


@pytest.mark.parametrize("angekuendigt", [False, True])
def test_volle_endrunde_mit_vier_kategorien_bleibt_regelgerecht(turnier, auth_client, angekuendigt):  # noqa: F811
    _start(auth_client)
    if angekuendigt:
        for e in Plan().termine:
            if finalschluss.ist_finale(e):
                e.division.finale_start = e.start_time
        db.session.commit()
    aufgegangen = 0
    for stunde in (10, 14):
        for minuten in (30, 60, 180, None):
            for mit_finale in (False, True):
                for auswahl in (None, ["Platz 1", "Platz 2"]):
                    v = Massenverschiebung(Plan(), datetime.combine(SA, time(stunde)),
                                           minuten and timedelta(minutes=minuten), auswahl, (), mit_finale,
                                           datetime.combine(SA, time(8)))
                    assert v.neu and (v.unmoeglich or pruefe(v.neu).gesperrt == [])
                    assert v.neu.keys() | v.unmoeglich.keys() | v.bleibt.keys() >= set(v.betroffen)
                    if minuten:
                        assert not v.unmoeglich
                    aufgegangen += not v.unmoeglich
    assert aufgegangen >= 26


# --- Seiten --------------------------------------------------------------------------------------

def _angaben(**felder):
    return {"tag": TAG.isoformat(), "ab": "09:00", "art": "um", "minuten": "60",
            "platz": ["Platz 1", "Platz 2"], **felder}


def _sende(client, **felder):
    return client.post("/verschieben", data=_angaben(**felder)).get_data(as_text=True)


def _kennung(html):
    return re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)


def _termine():
    db.session.expire_all()
    return {m.id: (m.start_time, m.court) for m in Match.query}


def test_formular_schlaegt_das_erste_offene_spiel_vor(plan, auth_client):  # noqa: F811
    html = auth_client.get("/verschieben").get_data(as_text=True)
    assert 'name="ab" id="vs-ab" value="10:00"' in html and "Platz 2" in html


def test_erst_vorschau_dann_speichern_dann_durchsage(plan, auth_client):  # noqa: F811
    vorher = _termine()
    html = _sende(auth_client, art="weiter", weiter="11:30")
    assert "4 Termine ändern sich" in html and "11:30 Uhr" in html and _termine() == vorher

    antwort = auth_client.post("/verschieben", data=_angaben(art="weiter", weiter="11:30", speichern="1",
                                                              bestaetigt=_kennung(html)))
    assert plan["b34"].start_time == um(15, 30) and plan["a13"].start_time == um(9, tag=1)
    seite = auth_client.get(antwort.location).get_data(as_text=True)
    assert "4 Termine verschoben." in seite and "um 11:30 Uhr weiter.</textarea>" in seite
    assert durchsage.aktuelle() is None


def test_geaenderter_plan_wird_noch_einmal_gezeigt(plan, auth_client):  # noqa: F811
    kennung = _kennung(_sende(auth_client))
    plan["b12"].start_time = um(12)
    db.session.commit()
    vorher = _termine()
    html = _sende(auth_client, speichern="1", bestaetigt=kennung)
    assert "hat sich geändert" in html and _termine() == vorher
    assert "hat sich geändert" in _sende(auth_client, speichern="1", bestaetigt=_kennung(html),
                                         bleibt=[f"spiel-{plan['b12'].id}"])
    assert _termine() == vorher


def test_was_nicht_passt_verhindert_das_speichern(plan, auth_client):  # noqa: F811
    plaetze("")
    plan["b34"].start_time = um(17)
    db.session.commit()
    vorher = _termine()
    html = _sende(auth_client)
    assert "passt nirgends hin" in html.replace("Ein Spiel passt", "passt") and 'name="speichern"' not in html
    _sende(auth_client, speichern="1", bestaetigt=_kennung(html))
    assert _termine() == vorher
    assert 'name="speichern"' in _sende(auth_client, bleibt=[f"spiel-{plan['b34'].id}"])


def test_verschobenes_finale_aendert_die_ankuendigung(plan, endrunde, auth_client):  # noqa: F811
    _halbfinale, finale = endrunde
    finale.start_time = finale.division.finale_start = um(16, tag=1)
    _halbfinale.start_time = um(14, tag=1)
    db.session.commit()
    felder = {"tag": um(0, tag=1).date().isoformat(), "ab": "12:00", "mit_finale": "on"}
    html = _sende(auth_client, **felder)
    assert "Uhrzeit wird mit geändert" in html
    _sende(auth_client, **felder, speichern="1", bestaetigt=_kennung(html))
    db.session.expire_all()
    assert finale.start_time == finale.division.finale_start == um(17, tag=1)


@pytest.mark.parametrize("felder, grund", [
    ({"ab": ""}, "Tag und Uhrzeit"),
    ({"tag": "morgen"}, "Tag und Uhrzeit"),
    ({"platz": []}, "mindestens einen Platz"),
    ({"ab": "20:00"}, "kein Spiel"),
    ({"art": "quer"}, "wohin"),
    ({"minuten": "0"}, "zwischen 1 und 720"),
    ({"minuten": "frei", "minuten_frei": "²"}, "zwischen 1 und 720"),
    ({"minuten": "frei", "minuten_frei": "9999"}, "zwischen 1 und 720"),
    ({"art": "weiter"}, "um wie viel Uhr"),
    ({"art": "weiter", "weiter": "09:30"}, "nur später"),
])
def test_ungueltige_angaben(plan, auth_client, felder, grund):  # noqa: F811
    vorher = _termine()
    assert grund in _sende(auth_client, **felder)
    assert _termine() == vorher


def test_verschieben_in_die_vergangenheit_geht_nicht(plan, auth_client):  # noqa: F811
    gestern = datetime.now().replace(second=0, microsecond=0) - timedelta(days=1)
    plan["a12"].start_time = gestern
    db.session.commit()
    html = _sende(auth_client, tag=gestern.date().isoformat(), ab="00:00")
    assert "schon vorbei" in html and _termine()[plan["a12"].id][0] == gestern


def test_leere_seite_ohne_offene_spiele(auth_client):
    assert "kein offenes Spiel" in auth_client.get("/verschieben").get_data(as_text=True)
