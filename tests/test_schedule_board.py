"""Sortierung der grafischen Spielplan-Ansicht (/schedule/board)."""
from datetime import datetime

from flask import template_rendered

from tennis.extensions import db as _db
from tennis.models import Group, Match, Team


def _board_context(app, client):
    erfasst = {}

    def _merken(sender, template, context, **extra):
        if template.name == "schedule_board.html":
            erfasst["boards"] = context.get("boards")

    with template_rendered.connected_to(_merken, app):
        rv = client.get("/schedule/board")
        assert rv.status_code == 200
    return erfasst["boards"]


def test_gruppen_und_teams_sind_stabil_sortiert(app, auth_client, tournament):
    """Die Reihenfolge hing an den Anstoßzeiten und sprang bei jedem neuen Zeitplan."""
    div_id = tournament["division_id"]
    teams = tournament["teams"]

    with app.app_context():
        # Erstes Spiel der ZWEITEN Gruppe früher ansetzen als das der ersten.
        _db.session.add(Match(round_no=1, division_id=div_id, team1_id=teams["B1"],
                              team2_id=teams["B2"], start_time=datetime(2026, 8, 13, 9, 0)))
        _db.session.add(Match(round_no=1, division_id=div_id, team1_id=teams["A1"],
                              team2_id=teams["A2"], start_time=datetime(2026, 8, 13, 12, 0)))
        _db.session.commit()

    boards = _board_context(app, auth_client)
    assert [b["name"] for b in boards] == ["Gruppe A", "Gruppe B"], (
        "Gruppen müssen nach Namen sortiert sein, nicht nach der frühesten Anstoßzeit"
    )
    for b in boards:
        namen = [t.name for t in b["teams"]]
        assert namen == sorted(namen), f"Team-Achse unsortiert in {b['name']}: {namen}"
        assert len(b["teams"]) == 4, "Alle Teams der Gruppe gehören auf die Achse"


def test_gruppe_ohne_spiele_zeigt_trotzdem_ihre_teams(app, auth_client, tournament):
    """Vorher entstand eine Gruppe nur, wenn sie mindestens ein Spiel hatte."""
    boards = _board_context(app, auth_client)
    assert [b["name"] for b in boards] == ["Gruppe A", "Gruppe B"]
    assert all(len(b["teams"]) == 4 for b in boards)
    assert all(b["matches"] == [] for b in boards)


def test_gruppe_mit_zu_wenig_teams_wird_uebersprungen(app, auth_client, tournament):
    with app.app_context():
        leer = Group(name="Gruppe Z", division_id=tournament["division_id"])
        _db.session.add(leer)
        _db.session.commit()

    boards = _board_context(app, auth_client)
    assert "Gruppe Z" not in [b["name"] for b in boards]
