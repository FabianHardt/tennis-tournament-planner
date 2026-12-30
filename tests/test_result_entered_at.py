"""apply_match_result pflegt den Erfassungszeitpunkt mit.

Er ist die Grundlage für den Folie „Neue Ergebnisse“ der Anzeigetafel und muss deshalb
zuverlässig gesetzt *und* wieder geräumt werden. Ohne DB getestet, wie test_result_helpers.py.
"""
from datetime import datetime, timedelta

from tennis.wertung.ergebnisse import apply_match_result


class _Match:
    """Minimales Match-Double mit allen Feldern, die apply_match_result anfasst."""

    def __init__(self):
        self.result_type = "normal"
        self.result_entered_at = None
        for satz in (1, 2, 3):
            setattr(self, f"satz{satz}score1", None)
            setattr(self, f"satz{satz}score2", None)


def test_normal_result_stamps_the_time():
    m = _Match()
    vorher = datetime.now()
    assert apply_match_result(m, "normal", "6", "3") is None
    assert vorher <= m.result_entered_at <= datetime.now()


def test_walkover_also_stamps_the_time():
    m = _Match()
    assert apply_match_result(m, "walkover_team1", None, None) is None
    assert m.result_entered_at is not None


def test_clearing_the_result_clears_the_time():
    m = _Match()
    apply_match_result(m, "normal", "6", "3")
    assert m.result_entered_at is not None

    apply_match_result(m, "normal", "", "")
    assert m.result_entered_at is None


def test_invalid_input_leaves_the_time_untouched():
    m = _Match()
    apply_match_result(m, "normal", "6", "3")
    alt = m.result_entered_at

    assert apply_match_result(m, "normal", "abc", "3") is not None  # Fehlermeldung
    assert m.result_entered_at == alt


def test_correcting_a_result_moves_the_time_forward():
    m = _Match()
    apply_match_result(m, "normal", "6", "3")
    m.result_entered_at = datetime.now() - timedelta(hours=2)

    apply_match_result(m, "normal", "6", "4")
    assert datetime.now() - m.result_entered_at < timedelta(seconds=5)
