"""Zu wenig Zeit: Gruppenspiele bleiben in der Gruppenphase, und wer nicht kann, wird genannt."""
from datetime import date, datetime, time

import pytest

from tennis.extensions import db
from tennis.models import Match, Player, PlayerAvailability, Setting, Team
from tennis.planung import spieltermine
from tests.conftest import plaetze

DO, FR, SA = date(2026, 8, 13), date(2026, 8, 14), date(2026, 8, 15)
GANZTAGS = PlayerAvailability.GANZTAGS


@pytest.fixture
def engpass(tournament):
    """Alpha kann in der Gruppenphase an keinem Tag, am Samstag schon."""
    plaetze()
    for key, wert in {"tournament_end_date": "2026-08-16", "tournament_group_phase_end": "2026-08-14",
                      "tournament_daily_start_time": "10:00", "tournament_daily_end_time": "18:00"}.items():
        db.session.add(Setting(key=key, value=wert))
    _sperre(tournament["teams"]["A1"], DO, bis=GANZTAGS)
    _sperre(tournament["teams"]["A1"], FR, bis=GANZTAGS)
    return tournament["teams"]


def _sperre(team_id, tag, ab=None, bis=None):
    spieler_id = db.session.get(Team, team_id).player1_id
    db.session.add(PlayerAvailability(player_id=spieler_id, date=tag, available_from=ab, available_until=bis))
    db.session.commit()
    return spieler_id


def _plane_alle(client):
    return client.post("/schedule/plan-all", follow_redirects=True, data={
        "start_date": DO.isoformat(), "start_time": "10:00", "duration": "60"}).get_data(as_text=True)


def test_alle_kategorien_halten_das_ende_der_gruppenphase_ein(engpass, auth_client):
    text = _plane_alle(auth_client)
    offen = Match.query.filter(Match.start_time.is_(None)).all()
    assert len(offen) == 3 and all(engpass["A1"] in (m.team1_id, m.team2_id) for m in offen)
    assert all(m.start_time.date() <= FR for m in Match.query.filter(Match.start_time.isnot(None)))
    assert "3 davon konnten" in text and "Alpha vs. Bravo" in text or "Bravo vs. Alpha" in text
    assert "Das letzte Gruppenspiel ist am Donnerstag, 13.08.2026." in text


@pytest.mark.parametrize("gewertet", [False, True])
def test_ko_start_verplant_keine_gruppenspiele(engpass, auth_client, gewertet):
    _plane_alle(auth_client)
    for m in Match.query.all():
        if m.start_time:
            m.satz1score1, m.satz1score2 = 6, 2
        elif gewertet:
            m.result_type = "walkover_team2" if m.team1_id == engpass["A1"] else "walkover_team1"
    db.session.commit()
    auth_client.post("/ko/start", data={"start_date": SA.isoformat(), "start_time": "10:00", "duration": "60",
                                        "pause": "15", "mit_platzierung": "on"})
    gruppe = Match.query.filter(Match.round_no < 100)
    assert gruppe.filter(Match.start_time.is_(None)).count() == 3
    endrunde = Match.query.filter(Match.round_no >= 100).all()
    assert endrunde and all(m.start_time for m in endrunde)


def test_luecke_neben_dem_raster_wird_genutzt(engpass, app):
    """Von 11:30 bis 12:45 passt ein Spiel, aber keins, das im Stundentakt ab 10 Uhr beginnt."""
    db.session.query(PlayerAvailability).delete()
    _sperre(engpass["A1"], DO, ab=time(11, 30), bis=time(12, 45))
    m = Match(round_no=1, division_id=db.session.get(Team, engpass["A1"]).division_id,
              team1_id=engpass["A1"], team2_id=engpass["A2"])
    db.session.add(m)
    db.session.commit()
    geplant, offen = spieltermine._plan_matches_with_constraints(
        [m], datetime(2026, 8, 13, 10), 60, ["Platz 1"], bis_tag=DO)
    assert offen == [] and geplant == [(m, datetime(2026, 8, 13, 11, 30), "Platz 1")]


def test_nachplanung_belegt_nichts_doppelt(engpass, app):
    """Zwei Spiele passen nur in dieselbe Lücke auf dem einzigen Platz: Eines bleibt offen."""
    db.session.query(PlayerAvailability).delete()
    division_id = db.session.get(Team, engpass["A1"]).division_id
    spiele = [Match(round_no=1, division_id=division_id, team1_id=engpass[a], team2_id=engpass[b])
              for a, b in (("A1", "A2"), ("A3", "A4"))]
    db.session.add_all(spiele)
    for team in ("A1", "A3"):
        _sperre(engpass[team], DO, ab=time(11, 30), bis=time(12, 45))
    geplant, offen = spieltermine._plan_matches_with_constraints(
        spiele, datetime(2026, 8, 13, 10), 60, ["Platz 1"], bis_tag=DO)
    assert geplant == [(spiele[0], datetime(2026, 8, 13, 11, 30), "Platz 1")] and offen == [spiele[1]]


def test_neue_einschraenkung_nennt_geplante_spiele(engpass, auth_client):
    _plane_alle(auth_client)
    spiel = Match.query.filter(Match.team1_id == engpass["B1"], Match.start_time.isnot(None)).first()
    spieler = db.session.get(Player, spiel.team1.player1_id)
    seite = auth_client.get("/availability").get_data(as_text=True)
    assert "nicht zu den Einschränkungen" not in seite
    daten = {"player_id": spieler.id, "date": spiel.start_time.date().isoformat(), "available_until": "00:00"}
    seite = auth_client.post("/availability/add", data=daten, follow_redirects=True).get_data(as_text=True)
    assert "nicht zu den Einschränkungen" in seite and f"{spieler.name} kann an diesem Tag nicht" in seite
    for m in Match.query.filter(Match.start_time.isnot(None)):
        m.satz1score1, m.satz1score2 = 6, 2
    db.session.commit()
    assert spieltermine.unpassende_spiele() == []


def test_geaenderte_anmeldung_nennt_geplante_spiele(engpass, auth_client):
    from tennis.anmeldungen import verknuepfe
    _plane_alle(auth_client)
    spiel = Match.query.filter(Match.team1_id == engpass["B1"], Match.start_time.isnot(None)).first()
    verknuepfe(spiel.team1)
    db.session.commit()
    pfad = f"/anmeldungen/{spiel.team1.anmeldung_id}/fertig"
    assert "schon ein Spiel geplant" not in auth_client.get(pfad).get_data(as_text=True)
    _sperre(engpass["B1"], spiel.start_time.date(), bis=GANZTAGS)
    assert "schon ein Spiel geplant" in auth_client.get(pfad).get_data(as_text=True)
