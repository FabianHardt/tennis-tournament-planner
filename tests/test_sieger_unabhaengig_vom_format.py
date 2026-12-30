"""Wer gewinnt, hängt nicht am eingestellten Spielformat.

Im Turnierbetrieb wurde ein Damen-Halbfinale über drei Sätze gespielt (5:7, 6:0, 13:10),
die Kategorie stand aber auf "Langer Satz bis 9". Diese Wertung schaute ausschließlich
auf Satz 1 – die App erklärte damit die Verliererin zur Siegerin und schaltete sie ins
Finale weiter. Gewertet wird jetzt immer nach gewonnenen Sätzen; das Format beschreibt
nur noch, wie gespielt werden soll.
"""
import pytest

from tennis.wertung import ergebnisse


class Partie:
    """Genügt determine_winner: Satzstände und ein Ergebnistyp."""

    def __init__(self, *saetze, result_type="normal"):
        self.result_type = result_type
        werte = list(saetze) + [(None, None)] * (3 - len(saetze))
        (self.satz1score1, self.satz1score2) = werte[0]
        (self.satz2score1, self.satz2score2) = werte[1]
        (self.satz3score1, self.satz3score2) = werte[2]


ALLE_FORMATE = ["best_of_3", "long_to_9", "one_set", "match_tiebreak", "short_sets_4"]


@pytest.mark.parametrize("format_", ALLE_FORMATE)
def test_drei_saetze_werden_immer_nach_saetzen_gewertet(format_):
    """Der Fall aus dem Turnier: Satz 1 verloren, Sätze 2 und 3 gewonnen."""
    partie = Partie((5, 7), (6, 0), (13, 10))
    ergebnis = ergebnisse.determine_winner(partie, format_)
    assert ergebnis["winner"] == "team1", (
        f"Bei Format {format_} gilt der falsche Sieger: {ergebnis}")
    assert (ergebnis["team1_set_wins"], ergebnis["team2_set_wins"]) == (2, 1)


@pytest.mark.parametrize("format_", ALLE_FORMATE)
def test_ein_einzelner_satz_bleibt_eindeutig(format_):
    """Wird nur ein Satz gespielt, entscheidet er – in jedem Format gleich."""
    ergebnis = ergebnisse.determine_winner(Partie((9, 4)), format_)
    assert ergebnis["winner"] == "team1"
    assert (ergebnis["team1_set_wins"], ergebnis["team2_set_wins"]) == (1, 0)


@pytest.mark.parametrize("format_", ALLE_FORMATE)
def test_zwei_zu_null_ist_in_jedem_format_dasselbe(format_):
    ergebnis = ergebnisse.determine_winner(Partie((6, 4), (6, 2)), format_)
    assert ergebnis["winner"] == "team1"
    assert ergebnis["team1_games"] == 12 and ergebnis["team2_games"] == 6


def test_gleichstand_in_saetzen_bleibt_unentschieden():
    """Ein 1:1 ohne dritten Satz ist kein Sieg – die Runde darf nicht weiterlaufen."""
    ergebnis = ergebnisse.determine_winner(Partie((6, 4), (3, 6)), "best_of_3")
    assert ergebnis["winner"] == "draw"


def test_aufgabe_und_nichtantritt_bleiben_unberuehrt():
    assert ergebnisse.determine_winner(Partie((0, 0), result_type="walkover_team2"))["winner"] == "team2"
    assert ergebnisse.determine_winner(Partie((6, 1), result_type="retirement_team1"))["winner"] == "team1"


def test_format_hat_einen_lesbaren_namen():
    assert ergebnisse.scoring_format_name("long_to_9") == "Langer Satz bis 9"
    assert ergebnisse.scoring_format_name(None) == "Best of 3"
