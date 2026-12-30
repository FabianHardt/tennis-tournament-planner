"""Die Zeitplanung läuft pro Division, die Plätze sind aber dieselben.

Ohne Berücksichtigung der bereits verplanten Spiele anderer Divisionen würde
jede Division für sich bei "erster Platz, erster Slot" anfangen und damit
Plätze doppelt belegen.
"""
from collections import defaultdict

from flask import g

from tennis.extensions import db as _db
from tennis.models import Division, Group, Match, Player, Team
from tests.conftest import plaetze


def _reset_division_cache():
    """`get_active_division()` merkt sich die Division auf `flask.g`.

    Die `app`-Fixture hält einen App-Kontext über den gesamten Test, den sich
    alle Requests des Testclients teilen. Ohne dieses Zurücksetzen bliebe die
    beim ersten Request ermittelte Division für den ganzen Test stehen und ein
    Divisionswechsel mitten im Test würde wirkungslos verpuffen.
    """
    g.pop("active_division", None)


def _zweite_division(app):
    """Legt eine zweite Division mit 4 Teams in einer Gruppe an."""
    with app.app_context():
        div = Division(name="Zweite", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()

        grp = Group(name="Gruppe A", division_id=div.id)
        _db.session.add(grp)
        _db.session.flush()

        for i in range(1, 5):
            p1 = Player(first_name=f"Zwei{i}a", last_name="Spieler", division_id=div.id)
            p2 = Player(first_name=f"Zwei{i}b", last_name="Spieler", division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            _db.session.add(Team(name=f"Zweite {i}", division_id=div.id, group_id=grp.id,
                                 player1_id=p1.id, player2_id=p2.id))
        _db.session.commit()
        return div.id


def _waehle(client, division_id):
    _reset_division_cache()
    client.post("/division/select", data={"division_id": division_id})
    _reset_division_cache()


def _plane(client, division_id, courts, start="2026-07-24", zeit="10:00", dauer=60,
           generieren=True):
    plaetze(courts)
    _waehle(client, division_id)
    if generieren:
        rv = client.post("/schedule/generate", follow_redirects=True)
        assert rv.status_code == 200
        _reset_division_cache()
    rv = client.post("/schedule/plan", data={
        "start_date": start, "start_time": zeit, "duration": dauer,
    }, follow_redirects=True)
    assert rv.status_code == 200
    _reset_division_cache()


def test_zweite_division_belegt_keine_fremden_plaetze(auth_client, app, tournament):
    """Zwei Divisionen auf demselben Platzpool dürfen sich nicht überlagern."""
    div1 = tournament["division_id"]
    div2 = _zweite_division(app)
    courts = "Platz 1,Platz 2"

    _plane(auth_client, div1, courts)
    _plane(auth_client, div2, courts)

    with app.app_context():
        belegung = defaultdict(list)
        for m in Match.query.filter(Match.start_time.isnot(None)).all():
            belegung[(m.start_time, m.court)].append(m)

        doppelt = {k: v for k, v in belegung.items() if len(v) > 1}
        assert not doppelt, (
            "Platz doppelt belegt: "
            + "; ".join(f"{t:%d.%m %H:%M} {c} ({len(ms)} Spiele)" for (t, c), ms in doppelt.items())
        )

        # Beide Divisionen müssen trotzdem vollständig verplant sein
        for did in (div1, div2):
            offen = Match.query.filter(Match.division_id == did, Match.start_time.is_(None)).count()
            assert offen == 0, f"Division {did} hat {offen} Spiele ohne Termin"


def test_neuplanung_blockiert_sich_nicht_selbst(auth_client, app, tournament):
    """Die eigenen alten Zeiten dürfen die Neuplanung nicht blockieren."""
    div1 = tournament["division_id"]
    courts = "Platz 1,Platz 2"

    _plane(auth_client, div1, courts)
    with app.app_context():
        vorher = {m.id: (m.start_time, m.court)
                  for m in Match.query.filter(Match.division_id == div1).all()}
        assert all(v[0] is not None for v in vorher.values())

    # Zweiter Lauf mit identischer Eingabe: gleiches Ergebnis, nichts verschoben
    _plane(auth_client, div1, courts, generieren=False)

    with app.app_context():
        nachher = {m.id: (m.start_time, m.court)
                   for m in Match.query.filter(Match.division_id == div1).all()}
        assert all(v[0] is not None for v in nachher.values()), \
            "Nach der Neuplanung darf kein Spiel ohne Termin dastehen"
        assert vorher == nachher, "Identische Eingabe muss denselben Plan ergeben"


def test_spieler_in_zwei_divisionen_spielt_nicht_gleichzeitig(auth_client, app, tournament):
    """Ein Spieler, der in beiden Divisionen antritt, darf nicht doppelt gebucht werden."""
    div1 = tournament["division_id"]
    div2 = _zweite_division(app)

    # Einen Spieler aus Division 2 durch einen aus Division 1 ersetzen
    with app.app_context():
        t1 = Team.query.filter_by(division_id=div1).order_by(Team.id).first()
        t2 = Team.query.filter_by(division_id=div2).order_by(Team.id).first()
        geteilt = t1.player1_id
        t2.player1_id = geteilt
        _db.session.commit()

    courts = "Platz 1,Platz 2"
    _plane(auth_client, div1, courts)
    _plane(auth_client, div2, courts)

    with app.app_context():
        slots = defaultdict(list)
        for m in Match.query.filter(Match.start_time.isnot(None)).all():
            for t in (m.team1, m.team2):
                if t and geteilt in (t.player1_id, t.player2_id, t.player3_id):
                    slots[m.start_time].append(m)
        kollisionen = {t: ms for t, ms in slots.items() if len(ms) > 1}
        assert not kollisionen, (
            "Spieler zeitgleich in zwei Spielen: "
            + "; ".join(f"{t:%d.%m %H:%M}" for t in kollisionen)
        )
