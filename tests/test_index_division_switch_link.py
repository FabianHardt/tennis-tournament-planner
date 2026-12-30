import re

from tennis.extensions import db as _db
from tennis.models import SwissMatch


def _switch_target_for_division(html, division_id, button="Spielplan"):
    """Das 'next'-Ziel einer Kategorie-Karte auf der Startseite.

    Die Karten haben zwei Aktionen ('Spielplan' und 'Tabelle'); gefragt ist hier die
    erste, deren Ziel vom tatsächlich genutzten Modus der Kategorie abhängt. Der
    Buttontext trennt sie zugleich von der Tab-Leiste, die ebenfalls auf
    division/select postet.
    """
    for form in re.findall(r"<form[^>]*division/select[^>]*>.*?</form>", html, re.DOTALL):
        if button not in form:
            continue
        next_match = re.search(r'name="next" value="([^"]*)"', form)
        button_match = re.search(r'name="division_id" value="(\d+)"', form)
        if button_match and int(button_match.group(1)) == division_id:
            return next_match.group(1) if next_match else None
    return None


def test_switch_link_targets_schedule_when_round_robin_used(auth_client, app, tournament):
    auth_client.post("/schedule/generate", follow_redirects=True)
    rv = auth_client.get("/")
    html = rv.get_data(as_text=True)
    assert _switch_target_for_division(html, tournament["division_id"]) == "/schedule/board"


def test_switch_link_targets_swiss_when_swiss_matches_exist(auth_client, app, tournament):
    with app.app_context():
        _db.session.add(SwissMatch(
            round_no=1,
            division_id=tournament["division_id"],
            team1_id=tournament["teams"]["A1"],
            team2_id=tournament["teams"]["A2"],
        ))
        _db.session.commit()

    rv = auth_client.get("/")
    html = rv.get_data(as_text=True)
    assert _switch_target_for_division(html, tournament["division_id"]) == "/swiss"


def test_switch_link_falls_back_to_enabled_mode_when_no_matches_exist(auth_client, app, tournament):
    # Ohne Matches (weder Round-Robin noch Swiss) und mit Standard-Config
    # (roundrobin_enabled=True) sollte der Link auf /schedule zeigen.
    rv = auth_client.get("/")
    html = rv.get_data(as_text=True)
    assert _switch_target_for_division(html, tournament["division_id"]) == "/schedule/board"


def test_switch_link_falls_back_to_swiss_when_only_swiss_enabled(auth_client, app, tournament):
    rv = auth_client.post(
        "/config",
        data={"roundrobin_enabled": "off", "swiss_enabled": "on"},
        follow_redirects=True,
    )
    assert rv.status_code == 200

    rv = auth_client.get("/")
    html = rv.get_data(as_text=True)
    assert _switch_target_for_division(html, tournament["division_id"]) == "/swiss"
