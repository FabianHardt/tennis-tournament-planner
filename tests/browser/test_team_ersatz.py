"""Einen Spieler am Handy und am Rechner durch jemand Neuen ersetzen."""
from datetime import datetime, time

import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Match, Player, PlayerAvailability

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser


def _daten(app):
    _turnier_anlegen(app)
    with app.app_context():
        offen = next(m for m in Match.query.order_by(Match.id) if not m.is_completed)
        offen.start_time = datetime.combine(offen.start_time.date(), time(12))
        bekannt = Player(first_name="Eva", last_name="Bekannt", club_name="TC Musterdorf")
        db.session.add(bekannt)
        db.session.flush()
        db.session.add(PlayerAvailability(player_id=bekannt.id, date=offen.start_time.date(),
                                          available_until=PlayerAvailability.GANZTAGS))
        db.session.commit()
        return offen.team1_id


@pytest.mark.parametrize("breite", (375, 1280))
def test_ersetzen_mit_nachfrage_und_warnung(page, breite):
    with befuellter_server(_daten) as (url, tid):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/teams")
        page.locator(f"a[href='/teams/{tid}/ersatz']").click()

        expect(page.locator("#p1_vorname")).to_be_hidden()
        assert page.evaluate(MESSEN) == []
        page.select_option("#p1_wer", "neu")
        expect(page.locator("#p2_vorname")).to_be_hidden()
        page.fill("#p1_vorname", "Eva")
        page.fill("#p1_nachname", "Bekannt")
        assert page.evaluate(MESSEN) == []

        page.get_by_role("button", name="Ersetzen").click()
        page.get_by_label("Ja, dieselbe Person").check()
        # Das Auswahlfeld liegt unsichtbar über seinem Text.
        assert [m for m in page.evaluate(MESSEN) if "p1_wahl" not in m] == []
        page.get_by_role("button", name="Ersetzen").click()
        expect(page.locator(".hinweis")).to_contain_text("Eva Bekannt kann an diesem Tag nicht")
        assert page.evaluate(MESSEN) == []
        page.get_by_role("button", name="Trotzdem ersetzen").click()
        expect(page.locator(".alert")).to_contain_text("Ergebnisse und Termine sind geblieben")
