from datetime import datetime, date, time, timedelta

from tennis.extensions import db as _db
from tennis.models import Match, PlayerAvailability, Team
from tests.conftest import plaetze


# ---------------------------------------------------------------------------
# CRUD / permissions
# ---------------------------------------------------------------------------

def test_add_availability_requires_admin(client, app, tournament):
    from tennis.models import User

    with app.app_context():
        user = User(username="player", rolle="anmeldung")
        user.set_password("pw")
        _db.session.add(user)
        _db.session.commit()
        player_id = _db.session.get(Team, tournament["teams"]["A1"]).player1_id

    client.post("/login", data={"username": "player", "password": "pw"})
    client.post(
        "/availability/add",
        data={"player_id": player_id, "date": "2026-08-07", "available_from": "19:00"},
        follow_redirects=True,
    )

    with app.app_context():
        assert PlayerAvailability.query.count() == 0


def test_add_and_delete_availability_as_admin(auth_client, app, tournament):
    with app.app_context():
        player_id = _db.session.get(Team, tournament["teams"]["A1"]).player1_id

    rv = auth_client.post(
        "/availability/add",
        data={"player_id": player_id, "date": "2026-08-07", "available_from": "19:00"},
        follow_redirects=True,
    )
    assert rv.status_code == 200

    with app.app_context():
        entries = PlayerAvailability.query.all()
        assert len(entries) == 1
        assert entries[0].player_id == player_id
        assert entries[0].available_from == time(19, 0)
        assert entries[0].available_until is None
        aid = entries[0].id

    auth_client.post(f"/availability/{aid}/delete", follow_redirects=True)
    with app.app_context():
        assert PlayerAvailability.query.count() == 0


def test_add_availability_rejects_empty_window(auth_client, app, tournament):
    with app.app_context():
        player_id = _db.session.get(Team, tournament["teams"]["A1"]).player1_id

    auth_client.post(
        "/availability/add",
        data={"player_id": player_id, "date": "2026-08-07"},
        follow_redirects=True,
    )
    with app.app_context():
        assert PlayerAvailability.query.count() == 0


# ---------------------------------------------------------------------------
# Scheduling integration: constraints are respected via automatic rescheduling
# ---------------------------------------------------------------------------

def test_schedule_plan_reschedules_match_around_player_constraint(auth_client, app, tournament):
    plaetze("Platz 1, Platz 2, Platz 3, Platz 4")
    with app.app_context():
        team_a1 = _db.session.get(Team, tournament["teams"]["A1"])
        constrained_player_id = team_a1.player1_id
        # Anna (player1 of team A1) kann am 07.08.2026 erst ab 11:00 spielen
        _db.session.add(PlayerAvailability(
            player_id=constrained_player_id,
            date=date(2026, 8, 7),
            available_from=time(11, 0),
        ))
        _db.session.commit()

    auth_client.post("/schedule/generate", follow_redirects=True)

    rv = auth_client.post(
        "/schedule/plan",
        data={
            "start_date": "2026-08-07",
            "start_time": "09:00",
            "duration": "60",
        },
        follow_redirects=True,
    )
    assert rv.status_code == 200

    with app.app_context():
        matches = Match.query.filter_by(division_id=tournament["division_id"], is_ko=False).all()
        assert all(m.start_time is not None for m in matches), "alle Spiele sollten einplanbar sein"

        # Jedes Match, an dem der eingeschränkte Spieler beteiligt ist, muss ab 11:00 liegen
        for m in matches:
            team_ids = {m.team1_id, m.team2_id}
            involves_constrained_player = any(
                constrained_player_id in (t.player1_id, t.player2_id, t.player3_id)
                for t in [_db.session.get(Team, tid) for tid in team_ids]
            )
            if involves_constrained_player:
                assert m.start_time.time() >= time(11, 0), (
                    f"Match {m.id} um {m.start_time} verletzt die Einschränkung"
                )

        # Keine zwei Matches teilen sich Platz+Zeit
        seen = set()
        for m in matches:
            key = (m.start_time, m.court)
            assert key not in seen, f"Doppelbelegung: {key}"
            seen.add(key)

        # Kein Team spielt zwei Matches zur gleichen Zeit
        team_slot_seen = set()
        for m in matches:
            for tid in (m.team1_id, m.team2_id):
                key = (tid, m.start_time)
                assert key not in team_slot_seen, f"Team {tid} doppelt zur gleichen Zeit eingeplant"
                team_slot_seen.add(key)


def test_schedule_plan_without_constraints_behaves_as_before(auth_client, app, tournament):
    plaetze("Platz 1, Platz 2, Platz 3, Platz 4")
    auth_client.post("/schedule/generate", follow_redirects=True)
    rv = auth_client.post(
        "/schedule/plan",
        data={
            "start_date": "2026-08-07",
            "start_time": "09:00",
            "duration": "60",
        },
        follow_redirects=True,
    )
    assert rv.status_code == 200
    with app.app_context():
        matches = Match.query.filter_by(division_id=tournament["division_id"], is_ko=False).all()
        assert all(m.start_time is not None for m in matches)
        assert all(m.court is not None for m in matches)


# ---------------------------------------------------------------------------
# Unit tests for the scheduling helper itself
# ---------------------------------------------------------------------------

def test_plan_schedule_with_constraints_reports_unscheduled_when_deadline_too_tight(auth_client, app, tournament):
    from tennis.planung import spieltermine

    auth_client.post("/schedule/generate", follow_redirects=True)
    with app.app_context():
        planned, unscheduled = spieltermine.plan_schedule_with_constraints(
            tournament["division_id"],
            datetime(2026, 8, 7, 9, 0),
            60,
            ["Platz 1"],
            max_days=0,
        )
        assert planned == []
        assert len(unscheduled) > 0


def test_plan_schedule_with_constraints_respects_available_until(auth_client, app, tournament):
    from tennis.planung import spieltermine

    auth_client.post("/schedule/generate", follow_redirects=True)
    with app.app_context():
        team_a1 = _db.session.get(Team, tournament["teams"]["A1"])
        constrained_player_id = team_a1.player1_id
        _db.session.add(PlayerAvailability(
            player_id=constrained_player_id,
            date=date(2026, 8, 7),
            available_until=time(10, 0),
        ))
        _db.session.commit()

        planned, unscheduled = spieltermine.plan_schedule_with_constraints(
            tournament["division_id"],
            datetime(2026, 8, 7, 9, 0),
            60,
            ["Platz 1", "Platz 2", "Platz 3", "Platz 4"],
        )
        assert unscheduled == []
        for m, t, _court in planned:
            team_ids = {m.team1_id, m.team2_id}
            teams = [_db.session.get(Team, tid) for tid in team_ids]
            involves_constrained = any(
                constrained_player_id in (tm.player1_id, tm.player2_id, tm.player3_id)
                for tm in teams
            )
            if involves_constrained and t.date() == date(2026, 8, 7):
                match_end = t + timedelta(minutes=60)
                assert match_end.time() <= time(10, 0)
