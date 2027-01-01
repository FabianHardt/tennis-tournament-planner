"""Ein Team am Handy und am Rechner zurückziehen und wieder mitspielen lassen."""
import os

import pytest
from playwright.sync_api import expect

from tennis.models import Match

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser


def _daten(app):
    _turnier_anlegen(app)
    with app.app_context():
        offen = next(m for m in Match.query.order_by(Match.id) if not m.is_completed)
        return offen.team1_id, offen.team1.player1_id


def _bild(page, name):
    if ordner := os.environ.get("BILDER"):
        page.screenshot(path=f"{ordner}/{name}.png", full_page=True)


@pytest.mark.parametrize("breite", (375, 1280))
def test_zurueckziehen_und_zuruecknehmen(page, breite):
    with befuellter_server(_daten) as (url, (tid, spieler)):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/teams")
        _bild(page, f"teams-{breite}")
        page.locator(f"a[href='/teams/{tid}/rueckzug']").click()

        expect(page.locator(".kasten")).to_contain_text("Sieg für")
        assert page.evaluate(MESSEN) == []
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        _bild(page, f"vorschau-{breite}")
        page.get_by_role("button", name="Team zurückziehen").click()
        expect(page.locator(".alert")).to_contain_text("ist zurückgezogen")
        _bild(page, f"danach-{breite}")

        for pfad, name in ((f"/mein-spielplan?player_id={spieler}", "mein"), ("/schedule/board", "tafel")):
            page.goto(url + pfad)
            expect(page.get_by_text("zurückgezogen").first).to_be_visible()
            assert page.evaluate(MESSEN) == []
            assert page.evaluate("""[...document.querySelectorAll('.kreuz')].every(t =>
                t.getBoundingClientRect().right <= t.parentElement.getBoundingClientRect().right + 1)""")
            _bild(page, f"{name}-{breite}")

        page.goto(url + "/teams")
        page.on("dialog", lambda d: d.accept())
        page.get_by_role("button", name="Rückzug zurücknehmen").click()
        expect(page.locator(".alert")).to_contain_text("spielt wieder mit")
