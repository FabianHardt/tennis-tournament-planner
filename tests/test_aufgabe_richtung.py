"""Bei Aufgabe und W.O. muss die Richtung eindeutig sein.

Gespeichert wird, *wem der Sieg zugesprochen* wird: "retirement_team2" heißt, Team 2
gewinnt. Die Auswahl hieß aber nur "Aufgabe — <Team>" und las sich damit als "dieses
Team hat aufgegeben" – also genau andersherum. Im Turnier wurde deshalb bei
"Spiel um Platz 7" der aufgebenden Paarung der Sieg gutgeschrieben.
"""
import pathlib

import pytest

from tennis.wertung import ergebnisse


class Partie:
    def __init__(self, result_type):
        self.result_type = result_type
        self.satz1score1 = self.satz1score2 = None
        self.satz2score1 = self.satz2score2 = None
        self.satz3score1 = self.satz3score2 = None


@pytest.mark.parametrize("result_type, sieger", [
    ("walkover_team1", "team1"),
    ("walkover_team2", "team2"),
    ("retirement_team1", "team1"),
    ("retirement_team2", "team2"),
])
def test_der_wert_benennt_den_sieger_nicht_den_aufgebenden(result_type, sieger):
    ergebnis = ergebnisse.determine_winner(Partie(result_type))
    assert ergebnis["winner"] == sieger
    assert ergebnis["is_walkover"] is True


#: Jedes Formular, in dem eine Aufgabe erfasst werden kann.
ERGEBNIS_TEMPLATES = ["match_edit.html", "ko.html", "swiss.html", "freizeit.html"]


@pytest.mark.parametrize("template", ERGEBNIS_TEMPLATES)
def test_kein_formular_behaelt_die_missverstaendliche_beschriftung(template):
    """Gilt für alle vier Eingabemasken – gerendert wird je nach Lage nur ein Teil."""
    vorlagen = pathlib.Path(__file__).resolve().parents[1] / "tennis" / "templates"
    quelle = (vorlagen / template).read_text(encoding="utf-8")
    assert "{{ ergebnisart_optionen(" in quelle or "{{ typ_zelle(" in quelle, "Die Auswahl kommt nicht aus dem gemeinsamen Makro"
    assert '<option value="retirement_team1"' not in quelle

    makro = (vorlagen / "_ergebnis.html").read_text(encoding="utf-8")
    assert "'Sieg durch Aufgabe — '" in makro and "'Sieg durch W.O. — '" in makro, (
        "Ohne 'Sieg durch' liest sich die Auswahl als 'dieses Team hat aufgegeben'")


def test_ko_formular_benennt_den_sieger(app, auth_client, tournament):
    """Gegenprobe am gerenderten KO-Formular, nicht nur an der Vorlage."""
    from tennis.extensions import db as _db
    from tennis.models import Match

    with app.app_context():
        _db.session.add(Match(round_no=101, division_id=tournament["division_id"],
                              is_ko=True, round_label="Halbfinale 1",
                              team1_id=tournament["teams"]["A1"],
                              team2_id=tournament["teams"]["B1"]))
        _db.session.commit()

    html = auth_client.get("/ko").data.decode("utf-8")
    assert "retirement_team1" in html, "Das Ergebnisformular muss sichtbar sein"
    assert "Sieg durch Aufgabe" in html
    assert ">Aufgabe — " not in html


def test_match_edit_benennt_den_sieger(app, auth_client, tournament):
    from tennis.extensions import db as _db
    from tennis.models import Match

    with app.app_context():
        m = Match(round_no=1, division_id=tournament["division_id"],
                  team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"])
        _db.session.add(m)
        _db.session.commit()
        mid = m.id

    html = auth_client.get(f"/match/{mid}").data.decode("utf-8")
    assert "Sieg durch Aufgabe" in html
    assert "Sieg durch W.O." in html
    assert ">Aufgabe — " not in html
