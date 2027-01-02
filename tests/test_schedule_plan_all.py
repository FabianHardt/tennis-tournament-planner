"""Gesamtlauf: Spielplan + Zeitplan für alle Divisionen auf einmal."""
from collections import defaultdict

from tennis.extensions import db as _db
from tennis.models import Match, Team
from tests.conftest import plaetze
from tests.test_ergebnisverlust import _kennung
from tests.test_schedule_cross_division import _reset_division_cache, _zweite_division

FORM = {"start_date": "2026-07-24", "start_time": "10:00", "duration": 60}


def _plan_all(client, **extra):
    plaetze("Platz 1, Platz 2")
    _reset_division_cache()
    rv = client.post("/schedule/plan-all", data={**FORM, **extra}, follow_redirects=True)
    _reset_division_cache()
    assert rv.status_code == 200
    return rv


def test_plant_alle_divisionen_ohne_konflikte(auth_client, app, tournament):
    div1 = tournament["division_id"]
    div2 = _zweite_division(app)

    _plan_all(auth_client)

    with app.app_context():
        # Beide Divisionen haben Spiele bekommen …
        assert Match.query.filter_by(division_id=div1).count() == 12
        assert Match.query.filter_by(division_id=div2).count() == 6
        # … und alle einen Termin
        assert Match.query.filter(Match.start_time.is_(None)).count() == 0

        belegung = defaultdict(list)
        for m in Match.query.all():
            belegung[(m.start_time, m.court)].append(m)
        doppelt = {k: v for k, v in belegung.items() if len(v) > 1}
        assert not doppelt, f"Platz doppelt belegt: {list(doppelt)}"


def test_divisionen_werden_verschraenkt_geplant(auth_client, app, tournament):
    """Beide Kategorien sollen früh starten und etwa gleichzeitig fertig sein."""
    div1 = tournament["division_id"]
    div2 = _zweite_division(app)

    _plan_all(auth_client)

    with app.app_context():
        zeiten = {}
        for did in (div1, div2):
            ms = Match.query.filter_by(division_id=did).all()
            zeiten[did] = (min(m.start_time for m in ms), max(m.start_time for m in ms))

        # Keine Kategorie darf erst anfangen, wenn die andere praktisch durch ist
        assert zeiten[div1][0] == zeiten[div2][0], (
            f"Beide Kategorien sollten im selben Slot starten: {zeiten}"
        )
        abstand = abs((zeiten[div1][1] - zeiten[div2][1]).total_seconds())
        assert abstand <= 3600, f"Enden liegen zu weit auseinander: {zeiten}"


def test_bestehende_ergebnisse_werden_nicht_wortlos_geloescht(auth_client, app, tournament):
    _zweite_division(app)
    _plan_all(auth_client)

    with app.app_context():
        m = Match.query.order_by(Match.id).first()
        m.satz1score1, m.satz1score2 = 6, 3
        _db.session.commit()
        match_id, vorher = m.id, Match.query.count()

    rv = _plan_all(auth_client)
    seite = rv.get_data(as_text=True)
    assert "1 Ergebnis" in seite

    with app.app_context():
        # Ergebnis und Spielplan unverändert
        assert Match.query.count() == vorher
        assert Match.query.get(match_id).satz1score1 == 6

    # Mit ausdrücklicher Bestätigung wird neu ausgelost
    _plan_all(auth_client, bestaetigt=_kennung(seite))
    with app.app_context():
        assert Match.query.count() == vorher
        assert Match.query.filter(Match.satz1score1.isnot(None)).count() == 0


def test_gruppen_und_teams_bleiben_unangetastet(auth_client, app, tournament):
    div1 = tournament["division_id"]
    with app.app_context():
        vorher = {t.id: (t.name, t.group_id, t.player1_id, t.player2_id)
                  for t in Team.query.filter_by(division_id=div1).all()}

    _plan_all(auth_client)

    with app.app_context():
        nachher = {t.id: (t.name, t.group_id, t.player1_id, t.player2_id)
                   for t in Team.query.filter_by(division_id=div1).all()}
    assert vorher == nachher, "Der Gesamtlauf darf Teams und Gruppen nicht verändern"
