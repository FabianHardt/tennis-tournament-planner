"""
Rang-Pfeile im Schweizer System: nach Auslosung einer Runde wird verglichen,
wie sich der Rang eines Teams gegenüber dem Stand vor dieser Runde
verändert hat. Vor Runde 2 gibt es noch keine sinnvolle Vergleichsbasis
(die "vorherige" Rangfolge wäre rein alphabetisch), daher werden Pfeile
erst ab der zweiten Runde berechnet.
"""
from flask import template_rendered

from tennis.extensions import db as _db
from tennis.models import Division, Player, Team, Setting, SwissMatch


def _make_team(division_id, n):
    p1 = Player(first_name=f"P{n}a", last_name="Test", division_id=division_id)
    p2 = Player(first_name=f"P{n}b", last_name="Test", division_id=division_id)
    _db.session.add_all([p1, p2])
    _db.session.flush()
    team = Team(name=f"Team {n}", division_id=division_id, player1_id=p1.id, player2_id=p2.id)
    _db.session.add(team)
    _db.session.flush()
    return team.id


def _setup_teams(app, auth_client, n_teams, rounds=5):
    with app.app_context():
        div = Division(name=f"RankChange{n_teams}", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        team_ids = [_make_team(div.id, i) for i in range(n_teams)]
        _db.session.add(Setting(key="swiss_rounds", value=str(rounds)))
        _db.session.commit()
        division_id = div.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    return division_id, team_ids


def _generate_and_score(auth_client, app, round_no):
    """Löst eine Runde aus (implizit per GET) und trägt für alle echten
    Matches ein 6:3 in Team1:Team2-Reihenfolge ein."""
    auth_client.get(f"/swiss?round={round_no}")

    with app.app_context():
        matches = SwissMatch.query.filter_by(round_no=round_no).all()
        form = {}
        for m in matches:
            if m.team2_id is None:
                continue
            form[f"satz1score1_{m.id}"] = "6"
            form[f"satz1score2_{m.id}"] = "3"
            form[f"match_{m.id}"] = "1"
    auth_client.post(f"/swiss?round={round_no}", data=form)


def _capture_rank_change(app, auth_client, round_no):
    captured = {}

    def _record(sender, template, context, **extra):
        if template.name == "swiss.html":
            captured["rank_change"] = context.get("rank_change")

    with template_rendered.connected_to(_record, app):
        auth_client.get(f"/swiss?round={round_no}")
    return captured["rank_change"]


def test_no_rank_change_after_only_first_round(app, auth_client):
    division_id, team_ids = _setup_teams(app, auth_client, 4)
    _generate_and_score(auth_client, app, 1)

    rank_change = _capture_rank_change(app, auth_client, 1)
    assert rank_change == {}


def test_rank_change_reflects_movement_after_second_round(app, auth_client):
    # Runde 1 wird bewusst NICHT über die (zufällige) Auslosung erzeugt,
    # sondern direkt mit eindeutig unterschiedlichen Ergebnissen angelegt,
    # damit nach Runde 1 kein Team mit einem anderen punktgleich ist - so
    # ist die Rangfolge eindeutig und der Test nicht vom alphabetischen
    # Tiebreak-Zufall der zufälligen Erst-Runden-Paarung abhängig.
    division_id, team_ids = _setup_teams(app, auth_client, 4, rounds=5)

    with app.app_context():
        teams = Team.query.filter_by(division_id=division_id).order_by(Team.id).all()
        t0, t1, t2, t3 = [t.id for t in teams]
        # t0 gewinnt deutlich, t2 gewinnt knapp -> nach Runde 1 haben alle
        # vier Teams unterschiedliche Punkte-/Satz-/Spielstände.
        _db.session.add(SwissMatch(round_no=1, division_id=division_id, team1_id=t0, team2_id=t1,
                                    satz1score1=6, satz1score2=0, satz2score1=6, satz2score2=0))
        _db.session.add(SwissMatch(round_no=1, division_id=division_id, team1_id=t2, team2_id=t3,
                                    satz1score1=6, satz1score2=4, satz2score1=3, satz2score2=6, satz3score1=6, satz3score2=4))
        _db.session.commit()
        loser_r1 = t3  # t3 hat beide Runde-1-Sätze mehrheitlich verloren (schlechtester Stand)

    # Runde 2 auslosen (jetzt mit eindeutiger Rangfolge, keine Ties mehr)
    auth_client.post("/swiss/generate", data={"round": 2})
    with app.app_context():
        r2_matches = SwissMatch.query.filter_by(round_no=2).all()
        loser_r1_match = next(
            m for m in r2_matches if m.team2_id is not None and loser_r1 in (m.team1_id, m.team2_id)
        )
        form = {}
        for m in r2_matches:
            if m.team2_id is None:
                continue
            if m.id == loser_r1_match.id:
                # loser_r1 gewinnt deutlich, egal auf welcher Seite es steht
                if m.team1_id == loser_r1:
                    form[f"satz1score1_{m.id}"] = "6"
                    form[f"satz1score2_{m.id}"] = "0"
                    form[f"satz2score1_{m.id}"] = "6"
                    form[f"satz2score2_{m.id}"] = "0"
                else:
                    form[f"satz1score1_{m.id}"] = "0"
                    form[f"satz1score2_{m.id}"] = "6"
                    form[f"satz2score1_{m.id}"] = "0"
                    form[f"satz2score2_{m.id}"] = "6"
            else:
                form[f"satz1score1_{m.id}"] = "6"
                form[f"satz1score2_{m.id}"] = "3"
            form[f"match_{m.id}"] = "1"
    auth_client.post("/swiss?round=2", data=form)

    rank_change = _capture_rank_change(app, auth_client, 2)
    assert rank_change != {}
    # t3 war nach Runde 1 eindeutig Letzter und hat Runde 2 deutlich gewonnen
    # -> muss aufgestiegen sein (positiver Wert).
    assert rank_change[loser_r1] > 0

    # Regressionstest: Runden werden hier implizit beim Ansehen erzeugt
    # (kein Entwurf/Veröffentlichen-Konzept). Allein das Aufrufen der
    # nächsten, noch komplett leeren Runde darf die Pfeile NICHT
    # verfälschen/verschwinden lassen - die Vergleichsbasis muss weiterhin
    # "vor/nach Runde 2" bleiben, nicht "vor/nach Runde 3".
    rank_change_after_peeking_at_round3 = _capture_rank_change(app, auth_client, 3)
    assert rank_change_after_peeking_at_round3 == rank_change
