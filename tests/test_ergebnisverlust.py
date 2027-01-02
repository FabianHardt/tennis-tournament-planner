"""Wer Spielplan oder Endrunde neu anlegt, verliert Ergebnisse nur nach ausdrücklicher Bestätigung."""
import re
from datetime import datetime, timedelta

import pytest

from tennis.extensions import db
from tennis.models import Division, Match, Team
from tennis.planung import rueckzug
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import FORMULAR, _aktiv, _gruppenphase

SPIELPLAN = ["/schedule/generate", "/schedule/reset", "/schedule/plan-all"]
ENDRUNDE = ["/ko/generate", "/ko/start"]


@pytest.fixture
def endrunde(auth_client):
    div = _division_mit_gruppen(4, 3)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    plaetze()
    auth_client.post("/ko/generate")
    return div.id


def _poste(client, pfad, **extra):
    return client.post(pfad, data={**FORMULAR, **extra}, follow_redirects=True).get_data(as_text=True)


def _kennung(seite):
    return re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]


def bestaetige(client, pfad, **daten):
    """Abschicken und die Rückfrage vor dem Löschen bestätigen."""
    seite = client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
    return client.post(pfad, data={**daten, "bestaetigt": _kennung(seite)}, follow_redirects=True)


def _spiele(division_id):
    db.session.expire_all()
    return {(m.id, m.satz1score1, m.start_time) for m in Match.query.filter_by(division_id=division_id)}


def _endrundenspiel(division_id, runde=100):
    return Match.query.filter_by(division_id=division_id, round_no=runde).order_by(Match.id).first()


def _werte(spiel):
    spiel.satz1score1, spiel.satz1score2, spiel.satz2score1, spiel.satz2score2 = 6, 1, 6, 1
    db.session.commit()


@pytest.mark.parametrize("pfad", SPIELPLAN + ENDRUNDE)
def test_ergebnisse_gehen_nur_mit_bestaetigung_verloren(auth_client, endrunde, pfad):
    _werte(_endrundenspiel(endrunde))
    vorher = _spiele(endrunde)
    anzahl = 1 if pfad in ENDRUNDE else 13

    seite = _poste(auth_client, pfad)
    assert f"{anzahl} Ergebnis" in seite and "Noch ist nichts gelöscht" in seite
    assert 'name="start_date" value="2026-08-15"' in seite
    assert _spiele(endrunde) == vorher

    assert "Noch ist nichts gelöscht" not in _poste(auth_client, pfad, bestaetigt=_kennung(seite))
    db.session.expire_all()
    uebrig = Match.query.filter_by(division_id=endrunde).all()
    assert all(not m.is_completed for m in uebrig if m.round_no >= 100)
    assert sum(m.is_completed for m in uebrig) == (12 if pfad in ENDRUNDE else 0)
    assert len(uebrig) == {"/schedule/reset": 0}.get(pfad, len(vorher) if pfad in ENDRUNDE else 12)


@pytest.mark.parametrize("pfad", ENDRUNDE)
@pytest.mark.parametrize("runde", [200, 100])
def test_auch_trostrunde_und_laufende_spiele_sind_geschuetzt(auth_client, endrunde, pfad, runde):
    spiel = (_endrundenspiel(endrunde) if runde == 100 else
             Match.query.filter(Match.round_no.between(200, 299)).order_by(Match.id).first())
    if runde == 100:
        spiel.aufgerufen_am, spiel.aufruf_platz = datetime.now(), "Platz 1"
    else:
        spiel.satz1score1, spiel.satz1score2 = 9, 2
    db.session.commit()
    vorher = _spiele(endrunde)
    assert ("1 Spiel auf dem Platz" if runde == 100 else "1 Ergebnis") in _poste(auth_client, pfad)
    assert _spiele(endrunde) == vorher


@pytest.mark.parametrize("pfad", SPIELPLAN + ENDRUNDE)
def test_neues_ergebnis_macht_die_bestaetigung_ungueltig(auth_client, endrunde, pfad):
    erstes, zweites = Match.query.filter_by(division_id=endrunde, round_no=100).order_by(Match.id).limit(2)
    _werte(erstes)
    kennung = _kennung(_poste(auth_client, pfad))
    _werte(zweites)
    vorher = _spiele(endrunde)
    assert "Inzwischen hat sich etwas geändert" in _poste(auth_client, pfad, bestaetigt=kennung)
    assert _spiele(endrunde) == vorher


@pytest.mark.parametrize("pfad", ENDRUNDE)
def test_ohne_endrundenergebnis_keine_rueckfrage(auth_client, endrunde, pfad):
    assert "Noch ist nichts gelöscht" not in _poste(auth_client, pfad)
    assert Match.query.filter_by(is_ko=True).count() == 4


def test_vorschau_nennt_den_verlust_und_speichert_nichts(auth_client, endrunde):
    _werte(_endrundenspiel(endrunde))
    vorher = _spiele(endrunde)
    seite = _poste(auth_client, "/ko/start", vorschau="1")
    assert "Beim Starten gehen verloren" in seite and "(1 Ergebnis)" in seite
    assert _spiele(endrunde) == vorher


@pytest.mark.parametrize("extra", [{}, {"gleichmaessig": "on"}])
def test_alle_kategorien_laesst_laufende_endrunden_aus(auth_client, endrunde, extra):
    andere = _division_mit_gruppen(2, 2)
    _gruppenphase(andere)
    andere_id = andere.id
    _poste(auth_client, "/ko/start")
    _werte(_endrundenspiel(endrunde))
    vorher = _spiele(endrunde)

    seite = _poste(auth_client, "/ko/start", alle_kategorien="on", **extra)
    assert "ausgelassen, weil die Endrunde dort schon läuft" in seite
    assert _spiele(endrunde) == vorher
    assert Match.query.filter_by(division_id=andere_id, is_ko=True).count() == 2


def test_alle_kategorien_ohne_freie_endrunde_aendert_nichts(auth_client, endrunde):
    for d in Division.query.filter(Division.id != endrunde):
        db.session.delete(d)
    _werte(_endrundenspiel(endrunde))
    vorher = _spiele(endrunde)
    assert "Nichts geändert" in _poste(auth_client, "/ko/start", alle_kategorien="on")
    assert _spiele(endrunde) == vorher


def test_kampflos_durch_rueckzug_ist_kein_verlust(auth_client, endrunde):
    spiel = _endrundenspiel(endrunde)
    rueckzug.ziehe_zurueck(db.session.get(Team, spiel.team1_id))
    db.session.commit()
    assert spiel.is_completed
    assert "Noch ist nichts gelöscht" not in _poste(auth_client, "/ko/generate")


def test_von_hand_kampflos_gewertet_zaehlt_als_ergebnis(auth_client, endrunde):
    spiel = _endrundenspiel(endrunde)
    spiel.result_type, spiel.result_entered_at = "walkover_team2", datetime.now() - timedelta(hours=1)
    db.session.commit()
    assert "1 Ergebnis" in _poste(auth_client, "/ko/generate")
