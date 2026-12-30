from datetime import date, time

from tennis.extensions import db as _db
from tennis.models import SwissMatch, Team
from tests.conftest import plaetze


def test_swiss_schedule_respects_tournament_window(auth_client, app, tournament):
    plaetze("Platz 1, Platz 2, Platz 3, Platz 4")
    from tennis.models import Setting

    with app.app_context():
        _db.session.add(Setting(key="tournament_day_times", value=(
            '[{"date": "2026-07-24", "start": "16:30", "end": "18:00"}]'
        )))
        _db.session.commit()

    # Runde 1 generieren
    auth_client.post("/swiss/generate", data={"round": 1})

    rv = auth_client.post(
        "/swiss?round=1",
        data={
            "set_swiss_schedule": "1",
            "plan_start_date": "2026-07-24",
            "plan_start_time": "16:00",
            "plan_duration": "60",
        },
        follow_redirects=True,
    )
    assert rv.status_code == 200

    with app.app_context():
        matches = SwissMatch.query.filter_by(
            division_id=tournament["division_id"], round_no=1
        ).all()
        assert matches, "Paarungen sollten für Runde 1 existieren"
        for m in matches:
            assert m.start_time is not None
            # Alle Spiele müssen innerhalb des konfigurierten Fensters liegen,
            # nicht mehr fest um 16:00 (vor Fensterstart 16:30).
            assert m.start_time.time() >= time(16, 30)


def test_swiss_schedule_reschedules_around_player_constraint(auth_client, app, tournament):
    plaetze("Platz 1, Platz 2, Platz 3, Platz 4")
    from tennis.models import PlayerAvailability

    with app.app_context():
        team_a1 = _db.session.get(Team, tournament["teams"]["A1"])
        constrained_player_id = team_a1.player1_id
        _db.session.add(PlayerAvailability(
            player_id=constrained_player_id,
            date=date(2026, 7, 24),
            available_from=time(19, 0),
        ))
        _db.session.commit()

    auth_client.post("/swiss/generate", data={"round": 1})
    rv = auth_client.post(
        "/swiss?round=1",
        data={
            "set_swiss_schedule": "1",
            "plan_start_date": "2026-07-24",
            "plan_start_time": "16:00",
            "plan_duration": "60",
        },
        follow_redirects=True,
    )
    assert rv.status_code == 200

    with app.app_context():
        matches = SwissMatch.query.filter_by(
            division_id=tournament["division_id"], round_no=1
        ).all()
        assert all(m.start_time is not None for m in matches)
        for m in matches:
            teams = [_db.session.get(Team, tid) for tid in (m.team1_id, m.team2_id)]
            involves_constrained = any(
                constrained_player_id in (t.player1_id, t.player2_id, t.player3_id)
                for t in teams
            )
            if involves_constrained:
                assert m.start_time.time() >= time(19, 0)
