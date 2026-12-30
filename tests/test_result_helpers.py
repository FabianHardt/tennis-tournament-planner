"""
Unit-Tests für die zentralisierten Ergebnis-Helfer in wertung/ergebnisse.py:
apply_match_result() (Parsen/Validieren/Clearing) und match_winner_loser()
(Sieger-Ermittlung fürs KO-Bracket-Advancement). Diese ersetzen vormals
mehrfach unabhängig duplizierte Logik in routes/schedule.py und
routes/ko.py (siehe refactor/unify-ko-round-robin-scoring).
"""
import pytest

from tennis.extensions import db as _db
from tennis.models import Division, Player, Team, Match
from tennis.wertung.ergebnisse import apply_match_result, match_winner_loser


def _make_match(division_id=None):
    p1 = Player(first_name="A", last_name="A")
    p2 = Player(first_name="B", last_name="B")
    p3 = Player(first_name="C", last_name="C")
    p4 = Player(first_name="D", last_name="D")
    _db.session.add_all([p1, p2, p3, p4])
    _db.session.flush()
    t1 = Team(name="T1", player1_id=p1.id, player2_id=p2.id, division_id=division_id)
    t2 = Team(name="T2", player1_id=p3.id, player2_id=p4.id, division_id=division_id)
    _db.session.add_all([t1, t2])
    _db.session.flush()
    m = Match(round_no=1, team1_id=t1.id, team2_id=t2.id, division_id=division_id)
    _db.session.add(m)
    _db.session.flush()
    return m


class DummyMatch:
    """Leichtgewichtiges Objekt mit denselben Feldern wie Match/SwissMatch/
    FreizeitMatch, um apply_match_result() ohne DB-Overhead zu testen."""
    def __init__(self):
        self.result_type = "normal"
        self.satz1score1 = self.satz1score2 = None
        self.satz2score1 = self.satz2score2 = None
        self.satz3score1 = self.satz3score2 = None


def test_apply_match_result_saves_normal_result():
    m = DummyMatch()
    error = apply_match_result(m, "normal", "6", "3", "4", "6", "10", "8")
    assert error is None
    assert (m.satz1score1, m.satz1score2) == (6, 3)
    assert (m.satz2score1, m.satz2score2) == (4, 6)
    assert (m.satz3score1, m.satz3score2) == (10, 8)
    assert m.result_type == "normal"


def test_apply_match_result_rejects_negative_numbers():
    m = DummyMatch()
    error = apply_match_result(m, "normal", "-1", "3")
    assert error is not None
    assert m.satz1score1 is None, "Bei ungültiger Eingabe darf nichts gespeichert werden"


def test_apply_match_result_rejects_non_numeric():
    m = DummyMatch()
    error = apply_match_result(m, "normal", "abc", "3")
    assert error is not None


def test_apply_match_result_walkover_clears_scores():
    m = DummyMatch()
    apply_match_result(m, "normal", "6", "3")
    error = apply_match_result(m, "walkover_team1", None, None)
    assert error is None
    assert m.result_type == "walkover_team1"
    assert m.satz1score1 is None and m.satz1score2 is None


def test_apply_match_result_empty_clears_result():
    m = DummyMatch()
    apply_match_result(m, "normal", "6", "3")
    error = apply_match_result(m, "normal", "", "")
    assert error is None
    assert m.result_type == "normal"
    assert m.satz1score1 is None and m.satz1score2 is None


@pytest.mark.parametrize("saetze, hinweis", [
    (("6", ""), "Satz 1 beide Zahlen"),
    (("", "3"), "Satz 1 beide Zahlen"),
    (("6", "3", "4", ""), "Satz 2 beide Zahlen"),
    (("6", "3", "4", "6", "", "8"), "Satz 3 beide Zahlen"),
    (("", "", "6", "3"), "Satz 1 fehlt"),
    (("6", "3", "", "", "10", "8"), "Satz 2 fehlt"),
])
def test_unvollstaendiges_ergebnis_laesst_das_alte_stehen(saetze, hinweis):
    m = DummyMatch()
    apply_match_result(m, "normal", "6", "4", "7", "5")
    meldung = apply_match_result(m, "normal", *saetze)
    assert meldung.startswith("Ergebnis unvollständig") and hinweis in meldung
    assert (m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2) == (6, 4, 7, 5)


def test_apply_match_result_unknown_result_type_falls_back_to_normal():
    m = DummyMatch()
    error = apply_match_result(m, "not_a_real_type", "6", "3")
    assert error is None
    assert m.result_type == "normal"
    assert (m.satz1score1, m.satz1score2) == (6, 3)


def test_match_winner_loser_team1_wins(app):
    with app.app_context():
        m = _make_match()
        m.satz1score1, m.satz1score2 = 6, 3
        m.satz2score1, m.satz2score2 = 6, 4
        _db.session.commit()
        winner, loser = match_winner_loser(m, "best_of_3")
        assert winner.id == m.team1_id
        assert loser.id == m.team2_id


def test_match_winner_loser_team2_wins(app):
    with app.app_context():
        m = _make_match()
        m.satz1score1, m.satz1score2 = 3, 6
        m.satz2score1, m.satz2score2 = 4, 6
        _db.session.commit()
        winner, loser = match_winner_loser(m, "best_of_3")
        assert winner.id == m.team2_id
        assert loser.id == m.team1_id


def test_match_winner_loser_draw_returns_none(app):
    with app.app_context():
        m = _make_match()
        # 1:1 Sätze, kein dritter Satz eingetragen -> unentschieden
        m.satz1score1, m.satz1score2 = 6, 3
        m.satz2score1, m.satz2score2 = 3, 6
        _db.session.commit()
        assert match_winner_loser(m, "best_of_3") is None


def test_match_winner_loser_not_played_returns_none(app):
    with app.app_context():
        m = _make_match()
        assert match_winner_loser(m, "best_of_3") is None


def test_match_winner_loser_walkover(app):
    with app.app_context():
        m = _make_match()
        # "walkover_team2" bedeutet: Walkover WIRD Team 2 zugesprochen (Team 2 gewinnt)
        m.result_type = "walkover_team2"
        _db.session.commit()
        winner, loser = match_winner_loser(m, "best_of_3")
        assert winner.id == m.team2_id
        assert loser.id == m.team1_id


def test_compute_standings_with_team_ids_and_matches_wertet_alle_saetze(app):
    """compute_standings(team_ids=, matches=) wertet nach gewonnenen Sätzen –
    unabhängig davon, welches Format die Division eingestellt hat."""
    with app.app_context():
        from tennis.wertung.tabellen import compute_standings
        div = Division(name="OneSetPlacement", scoring_format="one_set")
        _db.session.add(div)
        _db.session.flush()
        m = _make_match(division_id=div.id)
        # Team2 gewinnt Satz 1, Team1 die Saetze 2 und 3 -> Team1 gewinnt 2:1.
        m.satz1score1, m.satz1score2 = 3, 6
        m.satz2score1, m.satz2score2 = 6, 0
        m.satz3score1, m.satz3score2 = 6, 4
        _db.session.commit()

        table = compute_standings(division_id=div.id, team_ids=[m.team1_id, m.team2_id], matches=[m])
        by_id = {row.team_id: row for row in table}
        # Trotz "one_set" zaehlen alle drei eingetragenen Saetze.
        assert by_id[m.team1_id].points == 2
        assert by_id[m.team2_id].points == 0
