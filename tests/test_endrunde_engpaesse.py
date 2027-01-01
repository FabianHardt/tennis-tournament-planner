"""Endrunde planen, wenn Plätze oder Zeit nicht reichen: passende Meldung, und nichts geht verloren."""
from datetime import date, datetime, time, timedelta

import pytest
from flask import g

from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, Team
from tennis.planung import endrunde, finalschluss
from tests.conftest import plaetze
from tests.test_ko_finaltermin import _doppelbelegungen, _kategorie, _spielfenster

TAG = date.today() + timedelta(days=30)
DAUER, PAUSE = 60, 15


def um(stunde, minute=0):
    return datetime.combine(TAG, time(stunde, minute))


@pytest.fixture(autouse=True)
def spieltag(app):
    """Ein einziger Turniertag, gespielt wird von 10 bis 18 Uhr."""
    _spielfenster(TAG.isoformat(), "10:00", "18:00")


def _neue_kategorie(name, gruppen=2, finale=None):
    d = db.session.get(Division, _kategorie(name, n_gruppen=gruppen, finale_start=finale))
    db.session.commit()
    return d


def _belege(division, *termine):
    """Gruppenspiele von `division` als (beginn, platz)."""
    eins, zwei = Team.query.filter_by(division_id=division.id).order_by(Team.id).limit(2)
    spiele = [Match(round_no=1, division_id=division.id, team1_id=eins.id, team2_id=zwei.id,
                    start_time=beginn, court=platz) for beginn, platz in termine]
    db.session.add_all(spiele)
    db.session.commit()
    return spiele


def _slot(division, round_no, beginn, platz="Platz 1", label=None):
    s = KoSlot(division_id=division.id, round_no=round_no, label=label or ("Finale" if round_no == 102 else "Spiel"),
               start_time=beginn, court=platz)
    db.session.add(s)
    db.session.commit()
    return s


def _reserviere(client, division=None, start="10:00"):
    g.pop("active_division", None)  # die conftest hält einen App-Context offen
    if division:
        with client.session_transaction() as s:
            s["division_id"] = division.id
    html = client.post("/ko/slots/reserve" if division else "/ko/slots/reserve-all", follow_redirects=True, data={
        "start_date": TAG.isoformat(), "start_time": start, "duration": DAUER, "pause": PAUSE}).get_data(as_text=True)
    db.session.expire_all()
    return html


def _stand():
    return sorted((s.id, s.division_id, s.label, s.start_time, s.court) for s in KoSlot.query)


# --- Reservieren: Meldung kommt, bisherige Reservierungen bleiben --------------------------------

def _ein_platz_fuer_zwei_halbfinals(d, _andere):
    plaetze("Platz 1")
    d.finale_start = um(16)


def _finalplatz_belegt(d, andere):
    d.finale_start = um(16)
    _belege(andere, (um(16), "Platz 1"), (um(16), "Platz 2"))


def _halbfinalplatz_belegt(d, andere):
    d.finale_start = um(16)
    _belege(andere, (um(14, 45), "Platz 1"))


def _finale_zu_frueh(d, _andere):
    d.finale_start = um(12, 30)


def _vorrunden_verdraengt(d, andere):
    d.finale_start = um(14)
    _belege(andere, *((um(stunde), f"Platz {n}") for stunde in (10, 11) for n in (1, 2)))


def _finale_nach_feierabend(d, _andere):
    d.finale_start = um(17, 30)


def _tag_ist_voll(_d, andere):
    _belege(andere, *((um(stunde), f"Platz {n}") for stunde in range(12, 18) for n in (1, 2)))


@pytest.mark.parametrize("gruppen, engpass, meldung", [
    (2, _ein_platz_fuer_zwei_halbfinals, "kein Slot mit genug freien Plätzen für die Halbfinals"),
    (2, _finalplatz_belegt, "Für „Finale“ ist um 16:00 kein Platz frei"),
    (2, _halbfinalplatz_belegt, "Für „Halbfinale 2“ ist um 14:45 kein Platz frei"),
    (4, _finale_zu_frueh, "Die KO-Vorrunden passen nicht mehr vor das Halbfinale"),
    (4, _vorrunden_verdraengt, "auf den Plätzen liegen bis dahin schon andere Spiele"),
    (2, _finale_nach_feierabend, "außerhalb der Spielzeit"),
    (4, _tag_ist_voll, "passt nicht mehr in den Turnierzeitraum"),
])
@pytest.mark.parametrize("alle", [False, True])
def test_engpass_wird_gemeldet_und_alles_bleibt(auth_client, gruppen, engpass, meldung, alle):
    plaetze("Platz 1, Platz 2")
    d = _neue_kategorie("Herren", gruppen)
    andere = _neue_kategorie("Damen", 1)
    assert "KO-Termine reserviert" in _reserviere(auth_client, d)
    vorher = _stand()
    engpass(d, andere)
    db.session.commit()
    html = _reserviere(auth_client, None if alle else d)
    assert meldung in html
    assert _stand() == vorher


def test_kategorien_ohne_tableau_werden_genannt(auth_client):
    plaetze()
    d, ohne = _neue_kategorie("Herren"), _neue_kategorie("Damen", 1)
    alt = _slot(ohne, 102, um(12))
    html = _reserviere(auth_client)
    assert "Ohne ableitbares Tableau übersprungen: Damen." in html
    assert KoSlot.query.filter_by(division_id=d.id).count() == 4
    assert (alt.start_time, alt.court) == (um(12), "Platz 1")


def test_ohne_ein_einziges_tableau_bleibt_alles(auth_client):
    plaetze()
    for name in ("Herren", "Damen"):
        _slot(_neue_kategorie(name, 1), 102, um(12), f"Platz {len(name) % 4 + 1}")
    vorher = _stand()
    assert "Für keine Kategorie lässt sich ein KO-Tableau ableiten" in _reserviere(auth_client)
    assert _stand() == vorher


# --- Nach dem letzten Finale beginnt nichts ------------------------------------------------------

@pytest.fixture
def zwei_finals(app):
    """Zwei Finals um 15 Uhr auf drei Plätzen: Ein Spiel um Platz 3 passt nicht mehr daneben."""
    plaetze("Platz 1, Platz 2, Platz 3")
    return [_neue_kategorie(name, finale=um(15)) for name in ("Herren", "Damen")]


def _platz3():
    return sorted(s.start_time for s in KoSlot.query.filter_by(label="Spiel um Platz 3"))


def test_spiel_nach_dem_letzten_finale_rueckt_davor(auth_client, zwei_finals):
    assert "über alle Kategorien reserviert" in _reserviere(auth_client)
    assert {s.start_time for s in KoSlot.query.filter_by(label="Finale")} == {um(15)}
    assert _platz3() == [um(13, 45), um(15)]
    assert not _doppelbelegungen() and not finalschluss.spiele_danach()


def test_ohne_luecke_vor_dem_finale_wird_nichts_reserviert(auth_client, zwei_finals):
    _reserviere(auth_client)
    vorher = _stand()
    _belege(_neue_kategorie("Mixed", 1), (um(13, 45), "Platz 3"))
    html = _reserviere(auth_client)
    assert "Spiel um Platz 3 (Damen) passt nicht mehr vor das letzte Finale um" in html
    assert _stand() == vorher


@pytest.mark.parametrize("belegt", [False, True])
def test_schluss_verschiebt_oder_nennt_was_keine_zeit_hat(app, belegt):
    d, andere = _neue_kategorie("Herren", finale=um(12)), _neue_kategorie("Damen", 1)
    _slot(d, 102, um(12))
    spaet, fremd = _slot(d, 103, um(14)), _belege(andere, (um(15), "Platz 1"))[0]
    if belegt:
        _belege(andere, (um(10), "Platz 1"), (um(11), "Platz 1"))
    ohne_zeit = endrunde.halte_schluss_ein([d.id], DAUER, PAUSE, ["Platz 1"])
    assert ohne_zeit == ([spaet] if belegt else [])
    assert spaet.start_time == (um(14) if belegt else um(10, 45))
    assert fremd.start_time == um(15), "andere Kategorien bleiben unberührt"


# --- Finals ans Ende legen -----------------------------------------------------------------------

def test_ohne_spaeteren_termin_bleiben_alle_finals(app):
    finals = [_slot(_neue_kategorie(name), 102, um(14), platz)
              for name, platz in (("Herren", "Platz 1"), ("Damen", "Platz 2"))]
    _belege(_neue_kategorie("Mixed", 1), (um(17), "Platz 1"), (um(17), "Platz 2"))
    endrunde.setze_finals_ans_ende([f.division_id for f in finals], DAUER, PAUSE, ["Platz 1", "Platz 2"])
    assert [(f.start_time, f.court) for f in finals] == [(um(14), "Platz 1"), (um(14), "Platz 2")]


def test_finals_spielen_neben_den_letzten_spielen_wenn_der_tag_endet(app):
    d = _neue_kategorie("Herren")
    finale = _slot(d, 102, um(14))
    _belege(_neue_kategorie("Mixed", 1), (um(17), "Platz 1"))
    endrunde.setze_finals_ans_ende([d.id], DAUER, PAUSE, ["Platz 1", "Platz 2"])
    assert (finale.start_time, finale.court) == (um(17), "Platz 2")


# --- Grenzen für einzelne Termine ----------------------------------------------------------------

def test_nur_das_letzte_finale_ist_an_die_anderen_spiele_gebunden(app):
    d, andere = _neue_kategorie("Herren"), _neue_kategorie("Damen")
    frueh, spaet = _slot(d, 102, um(15)), _slot(andere, 102, um(16), "Platz 2")
    assert finalschluss.grenzen(spaet) == (None, None), "ohne andere Spiele gibt es keine Grenze"
    spiel = _belege(d, (um(13), "Platz 1"))[0]
    assert finalschluss.grenzen(frueh) == (None, None)
    assert finalschluss.grenzen(spiel) == (None, um(16))
    spiel.start_time = um(15, 30)
    db.session.commit()
    assert finalschluss.grenzen(spaet) == (um(15, 30), None)
    assert finalschluss.grenzen(frueh) == (None, None), "das spätere Finale bleibt das letzte"
