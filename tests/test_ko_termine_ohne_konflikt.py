"""KO-Termine: keine doppelten Reservierungen, und Zeit-Einschränkungen gelten auch hier."""
from datetime import date, datetime, time

import pytest

from tennis.extensions import db
from tennis.models import KoSlot, Match, PlayerAvailability, Setting
from tennis.routes.ko import _konfliktmeldung
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import FORMULAR, _aktiv, _gruppenphase, _start

TAG = date(2026, 8, 15)


@pytest.fixture
def div(app, auth_client):
    div = _division_mit_gruppen(4, 3)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    plaetze()
    return div


def _viertelfinals():
    db.session.expire_all()
    return Match.query.filter_by(is_ko=True, round_no=100).order_by(Match.round_label).all()


def _doppelt():
    labels = {m.round_label for m in Match.query.filter(Match.round_no >= 100)}
    return [s.label for s in KoSlot.query if s.label in labels]


def _kann(match, **zeiten):
    db.session.add(PlayerAvailability(player_id=match.team1.player1_id, date=TAG, **zeiten))
    db.session.commit()


@pytest.mark.parametrize("vorher", ["/spielleiterplan/pdf", "/ko/slots/reserve", "/ko/start"])
def test_start_vergibt_alle_termine_neu(div, auth_client, vorher):
    if vorher.endswith("pdf"):
        auth_client.get(vorher)
    else:
        auth_client.post(vorher, data={**FORMULAR, "mit_platzierung": "on"})
    assert KoSlot.query.count()
    _start(auth_client, start_time="12:00", mit_platzierung="on")
    assert min(m.start_time for m in _viertelfinals()) == datetime(2026, 8, 15, 12)
    assert _doppelt() == []


def test_reservieren_nach_dem_start_legt_nichts_doppelt_an(div, auth_client):
    _start(auth_client)
    vorher = [(m.start_time, m.court) for m in _viertelfinals()]
    auth_client.post("/ko/slots/reserve", data={**FORMULAR, "start_time": "12:00"})
    assert [(m.start_time, m.court) for m in _viertelfinals()] == vorher and _doppelt() == []


def test_gescheiterte_terminierung_behaelt_die_reservierungen(div, auth_client):
    auth_client.post("/ko/slots/reserve", data=FORMULAR)
    reserviert = {s.label: s.start_time for s in KoSlot.query}
    # Nach dem letzten Turniertag ist kein Termin mehr möglich.
    db.session.add(Setting(key="tournament_end_date", value="2026-08-15"))
    db.session.commit()
    assert "Terminierung ist gescheitert" in _start(auth_client, start_date="2026-08-16")
    assert {m.round_label: m.start_time for m in _viertelfinals()}.items() <= reserviert.items()


@pytest.mark.parametrize("anzahl", [6, 2])
def test_start_beachtet_einschraenkungen(div, auth_client, anzahl):
    """Mit sechs Plätzen beginnen alle zugleich, dann hilft nur Ausweichen; mit zweien tauschen."""
    plaetze(", ".join(f"Platz {n + 1}" for n in range(anzahl)))
    div.finale_start = datetime(2026, 8, 15, 16) if anzahl == 6 else None
    db.session.commit()
    auth_client.post("/ko/generate")
    erstes = _viertelfinals()[0]
    _kann(erstes, available_from=time(11))
    text = auth_client.post("/ko/start", data=FORMULAR, follow_redirects=True).get_data(as_text=True)
    assert "passen nicht" not in text
    spiele = _viertelfinals()
    assert spiele[0].start_time >= datetime(2026, 8, 15, 11)
    halbfinale = min(s.start_time for s in KoSlot.query if s.label.startswith("Halbfinale"))
    assert max(m.start_time for m in spiele) < halbfinale
    belegt = [(m.start_time, m.court) for m in spiele]
    assert len(set(belegt)) == len(belegt)


def test_unloesbarer_konflikt_wird_gemeldet(div, auth_client):
    auth_client.post("/ko/generate")
    _kann(_viertelfinals()[0], available_until=PlayerAvailability.GANZTAGS)
    text = _start(auth_client)
    assert "Diese Termine passen nicht" in text and "kann an diesem Tag nicht" in text


def test_konfliktmeldung_nennt_die_kategorie_je_zeile(div, auth_client):
    """„Viertelfinale 1“ gibt es in jeder Kategorie."""
    div.name = "Erste"
    db.session.commit()
    _gruppenphase(_division_mit_gruppen(4, 3))
    _start(auth_client, alle_kategorien="on")
    for m in _viertelfinals():
        _kann(m, available_until=PlayerAvailability.GANZTAGS)
    text = _start(auth_client, alle_kategorien="on")
    meldung = text[text.index("Diese Termine passen nicht"):]
    zeilen = meldung[:meldung.index("</div>")].splitlines()[1:]
    assert len(zeilen) == 8
    for name in ("Erste", "Kat4"):
        assert sum(z.startswith(f"{name}, Viertelfinale ") for z in zeilen) == 4


def test_lange_konfliktmeldung_wird_gekuerzt(div, auth_client):
    _start(auth_client)
    meldung = _konfliktmeldung([(_viertelfinals()[0], ["X kann nicht"])] * 13)
    assert len(meldung.splitlines()) == 12 and meldung.endswith("… und 3 weitere")


def test_termin_von_hand_weist_auf_konflikt_hin(div, auth_client):
    _start(auth_client)
    # Die Gruppenspiele der Vorlage haben keinen Termin und wurden deshalb mit verplant.
    Match.query.filter(Match.round_no < 100).update({"start_time": None})
    spiel = _viertelfinals()[0]
    _kann(spiel, available_from=time(9, 30))

    def aendere(uhrzeit):
        return auth_client.post(f"/match/{spiel.id}/edit_time", follow_redirects=True, data={
            "start_date": "2026-08-15", "start_time": uhrzeit}).get_data(as_text=True)

    vorher = spiel.start_time
    assert "Trotzdem speichern" in (text := aendere("09:00")) and "kann erst ab 09:30 Uhr" in text
    db.session.refresh(spiel)
    assert spiel.start_time == vorher
    assert "Termin gespeichert." in aendere("09:30")
