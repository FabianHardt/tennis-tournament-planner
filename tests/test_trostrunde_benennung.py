"""Die Trostrunde heißt in der Oberfläche überall verständlich.

In der Datenbank stehen interne Bezeichnungen ("Platzierung R1 – 1", "Platzierung
Finale"); über sie ordnet `adopt_ko_slots` die reservierten Termine zu, sie müssen
also bleiben. In der Oberfläche sind sie irreführend: "Platzierung Finale" liest sich
wie *das* Finale, gemeint ist das Spiel um Platz 5 der Trostrunde.
"""
from datetime import datetime

import pytest

from tennis.anzeige import uebersicht
from tennis.wertung import phasen
from tennis.extensions import db as _db
from tennis.models import Match


class Partie:
    def __init__(self, round_label, round_no=201):
        self.round_label = round_label
        self.round_no = round_no


@pytest.mark.parametrize("label, ab_rang, erwartet", [
    ("Platzierung R1 – 1", 5, "Trostrunde, Runde 1 – Spiel 1 (um Platz 5–8)"),
    ("Platzierung R1 – 2", 5, "Trostrunde, Runde 1 – Spiel 2 (um Platz 5–8)"),
    ("Platzierung R2 – 1", 9, "Trostrunde, Runde 2 – Spiel 1 (um Platz 9–12)"),
    ("Platzierung Finale", 5, "Trostrunde – Spiel um Platz 5"),
    ("Spiel um Platz 7", 5, "Trostrunde – Spiel um Platz 7"),
    # Schon lesbare Bezeichnungen bleiben, wie sie sind.
    ("Trostgruppe 1, Runde 2", 9, "Trostgruppe 1, Runde 2"),
])
def test_interne_bezeichnungen_werden_uebersetzt(label, ab_rang, erwartet):
    assert phasen.trostrunde_anzeige_name(Partie(label), ab_rang) == erwartet


def test_ohne_bekanntes_ko_feld_bleibt_der_name_ohne_platzangabe():
    """Steht die Größe des KO-Feldes nicht fest, wird kein Platz erfunden."""
    assert phasen.trostrunde_anzeige_name(Partie("Platzierung R1 – 1"), None) == \
        "Trostrunde, Runde 1 – Spiel 1"
    assert phasen.trostrunde_anzeige_name(Partie("Platzierung Finale"), None) == \
        "Trostrunde – Endspiel"


def test_die_beiden_spiele_einer_runde_heissen_unterschiedlich():
    """Sonst stünden im Ablaufplan zwei Zeilen mit identischem Namen."""
    a = phasen.trostrunde_anzeige_name(Partie("Platzierung R1 – 1"), 5)
    b = phasen.trostrunde_anzeige_name(Partie("Platzierung R1 – 2"), 5)
    assert a != b


def _trostrunde_anlegen(div_id, teams):
    """Ein Trostrunden-Tableau wie bei Damen/Herren: zwei Spiele, dann Finale."""
    _db.session.add_all([
        # Vier Teams im KO -> die Trostrunde macht die Plätze 5 bis 8 aus.
        Match(round_no=101, division_id=div_id, is_ko=True, round_label="Halbfinale 1",
              team1_id=teams["A1"], team2_id=teams["A2"],
              satz1score1=6, satz1score2=3),
        Match(round_no=101, division_id=div_id, is_ko=True, round_label="Halbfinale 2",
              team1_id=teams["B1"], team2_id=teams["B2"],
              satz1score1=6, satz1score2=3),
        Match(round_no=201, division_id=div_id, round_label="Platzierung R1 – 1",
              team1_id=teams["A3"], team2_id=teams["B3"],
              start_time=datetime(2026, 9, 13, 10, 0), court="1"),
        Match(round_no=202, division_id=div_id, round_label="Platzierung Finale",
              team1_id=teams["A4"], team2_id=teams["B4"],
              start_time=datetime(2026, 9, 13, 12, 0), court="1"),
    ])
    _db.session.commit()


def test_ko_seite_zeigt_keine_internen_bezeichnungen(app, auth_client, tournament):
    with app.app_context():
        _trostrunde_anlegen(tournament["division_id"], tournament["teams"])

    html = auth_client.get("/ko").data.decode("utf-8")
    assert "Platzierung Finale" not in html, "Interne Bezeichnung darf nicht durchrutschen"
    assert "Platzierung R1" not in html
    assert "Trostrunde – Spiel um Platz 5" in html


def test_ablaufplan_zeigt_keine_internen_bezeichnungen(app, auth_client, tournament):
    """Der Spielleiter-Ablaufplan nutzt dieselbe Benennung wie die KO-Seite."""
    with app.app_context():
        _trostrunde_anlegen(tournament["division_id"], tournament["teams"])
        geplant, _ = uebersicht.collect_schedule_entries()

    labels = [e["label"] for e in geplant if e["kind"] == "Platzierung"]
    assert labels, "Die Trostrunden-Spiele müssen im Ablaufplan auftauchen"
    assert not any(l.startswith("Platzierung") for l in labels), labels
    assert "Trostrunde – Spiel um Platz 5" in labels
    assert "Trostrunde, Runde 1 – Spiel 1 (um Platz 5–8)" in labels
