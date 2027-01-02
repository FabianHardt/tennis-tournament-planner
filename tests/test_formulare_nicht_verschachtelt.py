"""Ein Formular im Formular verwirft der Browser; dessen Knöpfe schicken dann das äußere ab.

Der Test-Client sendet direkt an den Server und merkt davon nichts.
"""
import re
from datetime import datetime

import pytest

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db
from tennis.models import FreizeitMatch, Match, Player, SwissMatch

SEITEN = ["/", "/players", "/teams", "/groups", "/divisions", "/availability", "/config", "/schedule", "/schedule/board",
          "/standings", "/ko", "/swiss", "/swiss?round=2", "/freizeit", "/export/", "/export/bilder",
          "/export/siegerehrung", "/export/urkunden", "/ruhmeshalle", "/nuliga", "/export/teilnehmerliste", "/mein-spielplan"]


@pytest.fixture()
def spiele(tournament):
    division_id, teams = tournament["division_id"], tournament["teams"]
    for modus in ("swiss_enabled", "freizeit_enabled", "ruhmeshalle_enabled", "nuliga_enabled"):
        setze_einstellung(modus, "true")
    p = [s.id for s in Player.query.limit(4)]
    paar = {"division_id": division_id, "team1_id": teams["A1"], "team2_id": teams["A2"],
            "start_time": datetime(2026, 9, 12, 9, 0)}
    match = Match(round_no=1, **paar)
    _db.session.add_all([
        match, Match(round_no=102, is_ko=True, round_label="Finale", **paar), SwissMatch(round_no=1, **paar),
        FreizeitMatch(round_no=1, division_id=division_id, team1_player1_id=p[0], team1_player2_id=p[1],
                      team2_player1_id=p[2], team2_player2_id=p[3])])
    _db.session.commit()
    return match.id


def test_kein_formular_steht_in_einem_anderen(auth_client, spiele):
    for seite in [*SEITEN, f"/match/{spiele}"]:
        antwort = auth_client.get(seite, follow_redirects=True)
        assert antwort.status_code == 200, seite
        html = re.sub(r"<script.*?</script>|<!--.*?-->", "", antwort.get_data(as_text=True), flags=re.S)
        offen = 0
        for tag in re.findall(r"<(/?)form\b", html):
            offen += -1 if tag else 1
            assert offen in (0, 1), f"{seite}: Formular verschachtelt oder doppelt geschlossen"
        assert offen == 0, f"{seite}: Formular nicht geschlossen"


def test_leere_runde_gilt_nicht_als_gespielt(auth_client, spiele):
    leer = auth_client.get("/swiss?round=2").get_data(as_text=True)
    assert "Paarungen für Runde 2 erzeugen" in leer and "Nächste Runde" not in leer
    letzte = auth_client.get("/swiss?round=5").get_data(as_text=True)
    assert "Finaler Punktestand" not in letzte
