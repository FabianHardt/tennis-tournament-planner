"""KO-Start: Termine für die Trostrunde und Warnung bei offenen Gruppenspielen."""
from datetime import datetime, timedelta

import pytest

from tennis.planung import spieltermine
from tennis.extensions import db as _db
from tennis.models import Group, Match, Team
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen

FORMULAR = {"start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
            "pause": "15"}


def _gruppenphase(div, offen=0):
    spiele = []
    for gruppe in Group.query.filter_by(division_id=div.id).order_by(Group.id):
        ids = [t.id for t in Team.query.filter_by(group_id=gruppe.id).order_by(Team.id)]
        for nr, runde in enumerate(spieltermine.round_robin_pairs(ids), 1):
            for a, b in runde:
                sieg = (6, 0) if a < b else (0, 6)
                spiele.append(Match(round_no=nr, division_id=div.id, team1_id=a, team2_id=b,
                                    satz1score1=sieg[0], satz1score2=sieg[1],
                                    round_label=f"{gruppe.name}, Runde {nr}"))
    for m in spiele[:offen]:
        m.satz1score1 = m.satz1score2 = None
    _db.session.add_all(spiele)
    _db.session.commit()
    return spiele


def _aktiv(client, div):
    with client.session_transaction() as sess:
        sess["division_id"] = div.id


def _start(client, **extra):
    plaetze()
    return client.post("/ko/start", data={**FORMULAR, **extra},
                       follow_redirects=True).get_data(as_text=True)


def _trost():
    return Match.query.filter(Match.round_no.between(200, 299)).order_by(Match.id).all()


def _spielen(client, spiele):
    daten = {}
    for m in spiele:
        daten |= {f"p34_s1_{m.id}_1": "9", f"p34_s1_{m.id}_2": "4",
                  f"result_type_{m.id}": "normal"}
    return client.post("/ko/plate34/edit", data=daten,
                       follow_redirects=True).get_data(as_text=True)


@pytest.mark.parametrize("gruppen,teams", [(4, 3), (2, 4)])
def test_trostrunde_bekommt_termine_auf_den_turnierplaetzen(app, auth_client, gruppen, teams):
    div = _division_mit_gruppen(gruppen, teams)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    html = _start(auth_client)
    trost = _trost()
    assert trost and "Spiel(e) ohne Termin" not in html
    assert all(m.start_time >= datetime(2026, 8, 15, 10) for m in trost)
    assert {m.court for m in trost} <= {f"Platz {i}" for i in range(1, 5)}
    belegt = [(m.start_time, m.court) for m in Match.query.filter(Match.start_time.isnot(None))]
    assert len(belegt) == len(set(belegt))


def test_pause_gilt_auch_zwischen_den_spielen_der_trostgruppe(app, auth_client):
    div = _division_mit_gruppen(4, 3)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    _start(auth_client)
    je_team = {}
    for m in _trost():
        for t in (m.team1_id, m.team2_id):
            je_team.setdefault(t, []).append(m.start_time)
    for zeiten in je_team.values():
        zeiten.sort()
        assert all(b - a >= timedelta(minutes=75) for a, b in zip(zeiten, zeiten[1:]))


def test_trostrunde_beginnt_erst_nach_dem_letzten_gruppenspiel(app, auth_client):
    div = _division_mit_gruppen(4, 3)
    _gruppenphase(div)[-1].start_time = datetime(2026, 8, 15, 11)
    _db.session.commit()
    _aktiv(auth_client, div)
    _start(auth_client)
    assert min(m.start_time for m in _trost()) >= datetime(2026, 8, 15, 12, 15)


def test_folgerunde_bekommt_einen_termin_nach_der_vorrunde(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    _start(auth_client)
    erste = _trost()
    _spielen(auth_client, erste)
    zweite = [m for m in _trost() if m.round_no == 202]
    assert len(zweite) == 2
    ende = max(m.start_time for m in erste) + timedelta(minutes=75)
    assert all(m.start_time and m.start_time >= ende and m.court for m in zweite)


def test_folgerunde_ohne_uhrzeiten_bleibt_ohne_uhrzeit(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    auth_client.post("/ko/generate")
    plaetze("Platz 1")
    _spielen(auth_client, _trost())
    assert [m.start_time for m in _trost() if m.round_no == 202] == [None, None]


def test_warnung_vor_und_nach_dem_start(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    _gruppenphase(div, offen=2)
    _aktiv(auth_client, div)
    vorher = auth_client.get("/ko").get_data(as_text=True)
    assert "sind noch 2 Gruppenspiele ohne Ergebnis" in " ".join(vorher.split())
    assert "Hier fehlen noch 2 Gruppenergebnisse" in vorher
    html = _start(auth_client)
    assert "noch offene Gruppenspiele: Kat2 (2)" in html
    assert "unvollständigen Tabelle" in html
    assert Match.query.filter(Match.is_ko.is_(True)).count() == 2


def test_nur_paarungen_erzeugen_warnt_auch(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    _gruppenphase(div, offen=1)
    _aktiv(auth_client, div)
    html = auth_client.post("/ko/generate", follow_redirects=True).get_data(as_text=True)
    assert "noch offene Gruppenspiele: Kat2 (1)" in html
    assert "ist noch 1 Gruppenspiel ohne Ergebnis" in " ".join(html.split())


def test_keine_warnung_wenn_alles_gespielt_ist(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    _gruppenphase(div)
    andere = _division_mit_gruppen(4, 3)
    _gruppenphase(andere, offen=1)
    _aktiv(auth_client, div)
    assert "Gruppenspiel ohne Ergebnis" not in " ".join(
        auth_client.get("/ko").get_data(as_text=True).split())
    assert "noch offene Gruppenspiele" not in _start(auth_client)
    assert "noch offene Gruppenspiele: Kat4 (1)" in _start(auth_client, alle_kategorien="on")


def test_kategoriename_bricht_die_rueckfrage_nicht(app, auth_client):
    div = _division_mit_gruppen(2, 4)
    div.name = "Mixed's <b>\"A\"</b>"
    _gruppenphase(div, offen=1)
    _aktiv(auth_client, div)
    html = auth_client.get("/ko").get_data(as_text=True)
    zeile = next(z for z in html.splitlines() if "alle_kategorien.checked" in z)
    assert zeile.count("'") == 2 and "<b>" not in zeile
