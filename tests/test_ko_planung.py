"""Tests für die Terminierung der KO-Phase: reservieren, planen, übernehmen."""
from datetime import datetime, timedelta

import pytest

from tennis.planung import endrunde
from tennis.extensions import db as _db
from tennis.models import Group, KoSlot, Match
from tests.conftest import plaetze


@pytest.fixture()
def ko_tournament(app, tournament):
    """Das Standard-Turnier (2 Gruppen à 4 Teams) mit der ersten KO-Runde ohne Termin.

    Bei zwei Gruppen und ko_per_group=2 ist die erste Runde das Halbfinale — genau die
    Labels, die ko_bracket_plan für diese Konstellation vorhersagt.
    """
    with app.app_context():
        gruppen = Group.query.filter_by(division_id=tournament["division_id"]).all()
        assert len(gruppen) == 2
        paare = [("A1", "B2"), ("B1", "A2")]
        for i, (t1, t2) in enumerate(paare, start=1):
            _db.session.add(Match(
                round_no=101, division_id=tournament["division_id"], is_ko=True,
                round_label=f"Halbfinale {i}",
                team1_id=tournament["teams"][t1], team2_id=tournament["teams"][t2],
            ))
        _db.session.commit()
    return tournament


def test_reserve_creates_a_slot_per_bracket_match(app, tournament):
    with app.app_context():
        slots = endrunde.reserve_ko_slots(
            tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60,
            ["Platz 1", "Platz 2"], pause_min=15,
        )
        _db.session.commit()

        # 2 Gruppen → Halbfinale 1/2, Finale, Spiel um Platz 3
        assert [s.label for s in slots] == ["Halbfinale 1", "Halbfinale 2", "Finale",
                                            "Spiel um Platz 3"]
        assert KoSlot.query.count() == 4


def test_reserve_puts_a_round_in_parallel_and_the_next_one_after_the_pause(app, tournament):
    with app.app_context():
        endrunde.reserve_ko_slots(
            tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60,
            ["Platz 1", "Platz 2"], pause_min=30,
        )
        _db.session.commit()

        hf = KoSlot.query.filter(KoSlot.label.like("Halbfinale%")).order_by(KoSlot.id).all()
        finale = KoSlot.query.filter_by(label="Finale").one()
        platz3 = KoSlot.query.filter_by(label="Spiel um Platz 3").one()

        assert {s.start_time for s in hf} == {datetime(2026, 8, 15, 10, 0)}
        assert {s.court for s in hf} == {"Platz 1", "Platz 2"}
        # Halbfinale endet 11:00, plus 30 Minuten Pause
        assert platz3.start_time == datetime(2026, 8, 15, 11, 30)
        # Das Finale kommt zuletzt.
        assert finale.start_time == datetime(2026, 8, 15, 13, 0)


def test_reserve_avoids_courts_already_taken_by_another_category(app, tournament):
    with app.app_context():
        start = datetime(2026, 8, 15, 10, 0)
        _db.session.add(Match(
            round_no=1, division_id=tournament["division_id"],
            team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"],
            start_time=start, court="Platz 1",
        ))
        _db.session.commit()

        endrunde.reserve_ko_slots(tournament["division_id"], start, 60, ["Platz 1", "Platz 2"])
        _db.session.commit()

        erster = KoSlot.query.filter_by(label="Halbfinale 1").one()
        assert (erster.start_time, erster.court) != (start, "Platz 1")


def test_reserve_replaces_previous_reservations(app, tournament):
    with app.app_context():
        endrunde.reserve_ko_slots(tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60,
                               ["Platz 1"])
        _db.session.commit()
        vorher = KoSlot.query.count()

        endrunde.reserve_ko_slots(tournament["division_id"], datetime(2026, 8, 16, 10, 0), 60,
                               ["Platz 1"])
        _db.session.commit()

        assert KoSlot.query.count() == vorher
        assert all(s.start_time.day == 16 for s in KoSlot.query.all())


def test_adopt_hands_reserved_slot_to_the_match_with_the_same_label(app, ko_tournament):
    with app.app_context():
        endrunde.reserve_ko_slots(ko_tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60,
                               ["Platz 1", "Platz 2"])
        _db.session.commit()
        reserviert = {s.label: (s.start_time, s.court) for s in KoSlot.query.all()}

        uebernommen = endrunde.adopt_ko_slots(ko_tournament["division_id"])
        _db.session.commit()

        assert uebernommen == 2  # nur die beiden Halbfinals existieren als Spiel
        for match in Match.query.filter_by(is_ko=True).all():
            if match.round_label in ("Halbfinale 1", "Halbfinale 2"):
                assert (match.start_time, match.court) == reserviert[match.round_label]
        # Übernommene Slots sind weg, Finale und Platz 3 bleiben reserviert
        assert sorted(s.label for s in KoSlot.query.all()) == ["Finale", "Spiel um Platz 3"]


def test_adopt_leaves_matches_that_already_have_a_time(app, ko_tournament):
    with app.app_context():
        fest = datetime(2026, 8, 14, 9, 0)
        match = Match.query.filter_by(round_label="Halbfinale 1").one()
        match.start_time = fest
        match.court = "Platz 9"
        _db.session.commit()

        endrunde.reserve_ko_slots(ko_tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60,
                               ["Platz 1", "Platz 2"])
        _db.session.commit()
        endrunde.adopt_ko_slots(ko_tournament["division_id"])
        _db.session.commit()

        match = Match.query.filter_by(round_label="Halbfinale 1").one()
        assert (match.start_time, match.court) == (fest, "Platz 9")


def test_planner_only_touches_ko_matches_without_a_time(app, ko_tournament):
    with app.app_context():
        gesetzt = datetime(2026, 8, 14, 9, 0)
        fest = Match.query.filter_by(round_label="Halbfinale 1").one()
        fest.start_time = gesetzt
        fest.court = "Platz 9"
        _db.session.commit()

        planned, unscheduled = endrunde.plan_ko_matches_with_constraints(
            ko_tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60, ["Platz 1", "Platz 2"]
        )
        assert not unscheduled
        assert [m.round_label for m, _t, _c in planned] == ["Halbfinale 2"]


def test_planner_does_not_collide_with_scheduled_group_matches(app, ko_tournament):
    with app.app_context():
        start = datetime(2026, 8, 15, 10, 0)
        _db.session.add(Match(
            round_no=1, division_id=ko_tournament["division_id"],
            team1_id=ko_tournament["teams"]["A1"], team2_id=ko_tournament["teams"]["A2"],
            start_time=start, court="Platz 1",
        ))
        _db.session.commit()

        planned, _ = endrunde.plan_ko_matches_with_constraints(
            ko_tournament["division_id"], start, 60, ["Platz 1"]
        )
        for _m, t, court in planned:
            assert (t, court) != (start, "Platz 1")


def test_reserve_without_courts_is_rejected(app, tournament):
    with app.app_context():
        with pytest.raises(ValueError):
            endrunde.reserve_ko_slots(tournament["division_id"], datetime(2026, 8, 15, 10, 0), 60, [])


def test_reserve_route_and_clear_route(auth_client, app, tournament):
    plaetze("Platz 1, Platz 2")
    rv = auth_client.post("/ko/slots/reserve", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
        "pause": "15",
    }, follow_redirects=True)
    assert rv.status_code == 200
    with app.app_context():
        assert KoSlot.query.count() == 4

    rv = auth_client.post("/ko/slots/clear", follow_redirects=True)
    assert rv.status_code == 200
    with app.app_context():
        assert KoSlot.query.count() == 0


def test_plan_route_needs_ko_matches(auth_client, app, tournament):
    plaetze("Platz 1")
    rv = auth_client.post("/ko/plan", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
    }, follow_redirects=True)
    assert "noch keine KO-Spiele" in rv.get_data(as_text=True)


def test_plan_route_schedules_and_adopts(auth_client, app, ko_tournament):
    plaetze("Platz 1, Platz 2")
    auth_client.post("/ko/slots/reserve", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
        "pause": "0",
    }, follow_redirects=True)
    rv = auth_client.post("/ko/plan", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
    }, follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        for match in Match.query.filter_by(is_ko=True).all():
            assert match.start_time is not None
            assert match.court


def test_ko_match_time_can_be_corrected_and_returns_to_the_ko_page(auth_client, app, ko_tournament):
    with app.app_context():
        mid = Match.query.filter_by(round_label="Halbfinale 1").one().id

    rv = auth_client.post(f"/match/{mid}/edit_time", data={
        "start_date": "2026-08-16", "start_time": "14:30", "court": "Platz 7", "next": "/ko",
    })
    assert rv.status_code == 302
    assert rv.headers["Location"].endswith("/ko")

    with app.app_context():
        match = _db.session.get(Match, mid)
        assert match.start_time == datetime(2026, 8, 16, 14, 30)
        assert match.court == "Platz 7"


def test_slot_edit_and_delete_routes(auth_client, app, tournament):
    plaetze("Platz 1")
    auth_client.post("/ko/slots/reserve", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": "60",
        "pause": "0",
    }, follow_redirects=True)
    with app.app_context():
        slot_id = KoSlot.query.filter_by(label="Finale").one().id

    auth_client.post(f"/ko/slot/{slot_id}/edit", data={
        "start_date": "2026-08-16", "start_time": "16:00", "court": "Center Court",
    }, follow_redirects=True)
    with app.app_context():
        slot = _db.session.get(KoSlot, slot_id)
        assert slot.start_time == datetime(2026, 8, 16, 16, 0)
        assert slot.court == "Center Court"

    auth_client.post(f"/ko/slot/{slot_id}/delete", follow_redirects=True)
    with app.app_context():
        assert _db.session.get(KoSlot, slot_id) is None
