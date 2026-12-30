"""Spielerseiten kommen ohne interne Kürzel aus."""
import re

import pytest

from tennis.extensions import db as _db
from tennis.models import Match, Team


def _sichtbar(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@pytest.fixture()
def endrunde(tournament):
    for runde, label, a, b in ((106, "Platz5-HF1", "A1", "B1"), (107, "Platz5-HF2", "A2", "B2"),
                               (108, "Verlierer-VF 1", "A3", "B3"), (112, "Platz9-HF1", "A4", "B4"),
                               (101, "Halbfinale 1", "A1", "B2")):
        _db.session.add(Match(round_no=runde, round_label=label, is_ko=True,
                              division_id=tournament["division_id"],
                              team1_id=tournament["teams"][a], team2_id=tournament["teams"][b]))
    _db.session.commit()
    return _db.session.get(Team, tournament["teams"]["A1"]).player1_id


@pytest.mark.parametrize("pfad", ["/ko", "/mein-spielplan?player_id={}", "/schedule/board"])
def test_keine_kuerzel(auth_client, tournament, endrunde, pfad):
    auth_client.post("/logout")
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    text = _sichtbar(auth_client.get(pfad.format(endrunde)).get_data(as_text=True))
    gefunden = re.findall(r"\bHF\d?\b|\bVF\b|\bAF\b|\bTBD\b|\bDiff\b|\bPl\.|Visualisiert", text)
    assert not gefunden, gefunden


def test_kategorie_steht_nur_einmal_im_kopf(auth_client, tournament):
    html = auth_client.get("/schedule").get_data(as_text=True)
    kopf = _sichtbar(html[html.index('class="sticky-kopf"'):html.index('class="buehne"')])
    assert kopf.count("Test") == 1, kopf
    assert "Menü" in kopf
