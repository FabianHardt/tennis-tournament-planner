"""
Regressionstest für den Freizeitmodus-Refactor auf die zentrale
Ergebnis-/Punktelogik (utils.apply_match_result / utils.determine_winner).

Vorher wertete die Punktetabelle nur Satz 1 aus, obwohl das Formular alle
3 Sätze speichert - ein Match mit 4:6, 6:2, 6:2 (Team 1 gewinnt 2:1 Sätze)
wurde fälschlich als Sieg für Team 2 gezählt. Dieser Test sichert das
korrigierte Verhalten ab.
"""
from flask import template_rendered

from tennis.extensions import db as _db
from tennis.models import Division, Player, FreizeitMatch, Setting


def _setup_players(app, auth_client, n_players):
    with app.app_context():
        div = Division(name="FreizeitScoringCheck", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        player_ids = []
        for i in range(n_players):
            p = Player(first_name=f"P{i}", last_name="Test", division_id=div.id)
            _db.session.add(p)
            _db.session.flush()
            player_ids.append(p.id)
        _db.session.commit()
        division_id = div.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id
    return division_id, player_ids


def _capture_stats(app, client, round_no):
    captured = {}

    def _record(sender, template, context, **extra):
        if template.name == "freizeit.html":
            captured["stats"] = context.get("stats")

    with template_rendered.connected_to(_record, app):
        client.get(f"/freizeit?round={round_no}")
    return captured["stats"]


def test_multi_set_result_scored_correctly_not_just_satz1(app, auth_client):
    """Team 1 verliert Satz 1, gewinnt das Match insgesamt 2:1 Sätze ->
    muss auch als Sieg für Team 1 gezählt werden (nicht wie vor dem Fix
    fälschlich anhand von Satz 1 allein als Sieg für Team 2)."""
    division_id, player_ids = _setup_players(app, auth_client, 4)
    p1, p2, p3, p4 = player_ids

    with app.app_context():
        m = FreizeitMatch(
            round_no=1, division_id=division_id,
            team1_player1_id=p1, team1_player2_id=p2,
            team2_player1_id=p3, team2_player2_id=p4,
        )
        _db.session.add(m)
        _db.session.commit()
        mid = m.id

    rv = auth_client.post("/freizeit?round=1", data={
        "save_results": "1",
        f"result_type_{mid}": "normal",
        f"satz1score1_{mid}": "4", f"satz1score2_{mid}": "6",
        f"satz2score1_{mid}": "6", f"satz2score2_{mid}": "2",
        f"satz3score1_{mid}": "6", f"satz3score2_{mid}": "2",
    })
    assert rv.status_code in (200, 302)

    stats = _capture_stats(app, auth_client, 1)
    stats_by_pid = {s["player"].id: s for s in stats}
    assert stats_by_pid[p1]["wins"] == 1, "Team 1 hat 2:1 Sätze gewonnen und muss als Sieger zählen"
    assert stats_by_pid[p2]["wins"] == 1
    assert stats_by_pid[p3]["wins"] == 0
    assert stats_by_pid[p1]["points"] == 2
    assert stats_by_pid[p3]["points"] == 0


def test_negative_score_rejected(app, auth_client):
    division_id, player_ids = _setup_players(app, auth_client, 4)
    p1, p2, p3, p4 = player_ids
    with app.app_context():
        m = FreizeitMatch(
            round_no=1, division_id=division_id,
            team1_player1_id=p1, team1_player2_id=p2,
            team2_player1_id=p3, team2_player2_id=p4,
        )
        _db.session.add(m)
        _db.session.commit()
        mid = m.id

    rv = auth_client.post("/freizeit?round=1", data={
        "save_results": "1",
        f"result_type_{mid}": "normal",
        f"satz1score1_{mid}": "-1", f"satz1score2_{mid}": "6",
    }, follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        m2 = _db.session.get(FreizeitMatch, mid)
        assert m2.satz1score1 is None, "Ungültiges (negatives) Ergebnis darf nicht gespeichert werden"


def test_games_played_increments_only_for_normal_result(app, auth_client):
    division_id, player_ids = _setup_players(app, auth_client, 4)
    p1, p2, p3, p4 = player_ids
    with app.app_context():
        m1 = FreizeitMatch(round_no=1, division_id=division_id,
                            team1_player1_id=p1, team1_player2_id=p2,
                            team2_player1_id=p3, team2_player2_id=p4)
        _db.session.add(m1)
        _db.session.commit()
        m1_id = m1.id

    auth_client.post("/freizeit?round=1", data={
        "save_results": "1",
        f"result_type_{m1_id}": "normal",
        f"satz1score1_{m1_id}": "6", f"satz1score2_{m1_id}": "3",
    })
    with app.app_context():
        assert _db.session.get(Player, p1).games_played == 1
        assert _db.session.get(Player, p3).games_played == 1

    # Walkover darf games_played NICHT erhöhen
    with app.app_context():
        m2 = FreizeitMatch(round_no=2, division_id=division_id,
                            team1_player1_id=p1, team1_player2_id=p2,
                            team2_player1_id=p3, team2_player2_id=p4)
        _db.session.add(m2)
        _db.session.commit()
        m2_id = m2.id

    # save_results verarbeitet ALLE Spiele der Division auf einmal - Runde 1
    # muss daher erneut mitgeschickt werden, sonst würde ihr Ergebnis gelöscht.
    auth_client.post("/freizeit?round=2", data={
        "save_results": "1",
        f"result_type_{m1_id}": "normal",
        f"satz1score1_{m1_id}": "6", f"satz1score2_{m1_id}": "3",
        f"result_type_{m2_id}": "walkover_team1",
    })
    with app.app_context():
        assert _db.session.get(Player, p1).games_played == 1, "Walkover darf games_played nicht erhöhen"
