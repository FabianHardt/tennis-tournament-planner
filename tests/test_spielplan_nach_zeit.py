"""Reiter „Nach Zeit“ und „Nach Gruppe“ des Spielplans."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tennis.anzeige import uebersicht

JETZT = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)


def _spiel(nr, zeit=None, platz="Platz 1", fertig=False):
    return SimpleNamespace(id=nr, start_time=zeit, court=platz, is_completed=fertig)


def test_spiele_stehen_nach_tag_uhrzeit_und_platz():
    morgen = JETZT + timedelta(days=1)
    tage = uebersicht.spielplan_nach_tagen([
        _spiel(1, morgen), _spiel(2, JETZT, "Platz 10"), _spiel(3, JETZT, "Platz 2", fertig=True),
        _spiel(4, JETZT - timedelta(hours=1)), _spiel(5)], jetzt=JETZT)

    assert [(t["name"] == "Heute", t["gespielt"], t["gesamt"]) for t in tage] == [(True, 1, 3), (False, 0, 1)]
    assert [(uhr, [m.id for m in spiele]) for uhr, spiele in tage[0]["zeiten"]] == [
        ("11:00", [4]), ("12:00", [3, 2])]


@pytest.mark.parametrize("abstaende, offen", [((-1, 0, 1), 0), ((-1, 2, 3), 2), ((-3, -2), -2)])
def test_offen_steht_heute_sonst_der_naechste_sonst_der_letzte_tag(abstaende, offen):
    tage = uebersicht.spielplan_nach_tagen(
        [_spiel(i, JETZT + timedelta(days=d)) for i, d in enumerate(abstaende)], jetzt=JETZT)
    assert [t["datum"] for t in tage if t["aktiv"]] == [(JETZT + timedelta(days=offen)).date()]


def test_besucher_sehen_keine_bearbeitung(client, tournament):
    client.post("/logout")
    for pfad in ("/schedule", "/schedule/board"):
        html = client.get(pfad).get_data(as_text=True)
        assert "Nach Zeit" in html and "Nach Gruppe" in html
        assert "tafel-knopf" not in html and "termin-form" not in html
