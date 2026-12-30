"""Doppelte Spieler am Handy und am Rechner: warnen, vergleichen, zusammenführen."""
import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Participation, Player

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser


def _daten(app):
    division_id = _turnier_anlegen(app)
    with app.app_context():
        for jahr, handy in ((1960, "0170 1234567"), (1961, None)):
            p = Player(first_name="Doris", last_name="Doppelt", birth_year=jahr, mobile_phone=handy, club_name="TC Test")
            db.session.add(p)
            db.session.flush()
            db.session.add(Participation(player_id=p.id, division_id=division_id))
        db.session.commit()


@pytest.mark.parametrize("breite", (375, 1280))
def test_warnung_vergleichen_zusammenfuehren(page, breite):
    with befuellter_server(_daten) as (url, _):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/")
        page.get_by_role("link", name="Ansehen und zusammenführen").click()
        expect(page.locator(".duplikat")).to_have_count(1)
        assert page.evaluate(MESSEN) == []
        page.locator(".duplikat a[role=button]").click()
        # Die Auswahl liegt unsichtbar über einem großen Feld.
        assert [m for m in page.evaluate(MESSEN) if "geburtsjahr" not in m] == []
        page.locator(".an-wahl", has_text="1961").click()
        page.get_by_role("button", name="Zusammenführen", exact=True).click()
        expect(page.locator(".alert")).to_contain_text("Doris Doppelt ist jetzt nur noch einmal gespeichert")
        expect(page.locator(".duplikat")).to_have_count(0)
