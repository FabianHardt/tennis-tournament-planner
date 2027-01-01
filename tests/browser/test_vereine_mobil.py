"""Vereine am Handy und am Rechner prüfen, ändern und zusammenführen."""
import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Player, Verein

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser


def _daten(app):
    _turnier_anlegen(app)
    with app.app_context():
        db.session.add(Verein(name="TC Grün-Weiss Musterdorf", schluessel="tc grün-weiss musterdorf",
                              ort="Musterdorf", verband="TVM", nummer="1", geprueft=True))
        db.session.add(Verein(name="TC Vertippt", schluessel="tc vertippt"))
        db.session.add_all([Player(first_name="Eva", last_name="Neu", club_name="TC GW Musterdorf"),
                            Player(first_name="Uwe", last_name="Fern", club_name="SV Woanders")])
        db.session.commit()


@pytest.mark.parametrize("breite", (375, 1280))
def test_pruefen_aendern_zusammenfuehren(page, breite):
    with befuellter_server(_daten) as (url, _):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/vereine")
        page.locator("details.section-box summary").click()
        assert page.evaluate(MESSEN) == []

        gemeint = page.locator(".kasten", has_text="TC GW Musterdorf")
        expect(gemeint).to_contain_text("Vielleicht gemeint: TC Grün-Weiss Musterdorf")
        gemeint.get_by_role("button", name="Zusammenführen").click()
        expect(page.locator("#mit option:checked")).to_contain_text("TC Grün-Weiss Musterdorf")
        assert page.evaluate(MESSEN) == []
        page.get_by_role("button", name="Zusammenführen", exact=True).click()
        expect(page.locator(".alert")).to_contain_text("gehört jetzt zu „TC Grün-Weiss Musterdorf“")

        page.locator(".kasten", has_text="SV Woanders").get_by_role("button", name="Ändern").click()
        assert page.evaluate(MESSEN) == []
        page.fill("#verein-ort", "Fernstadt")
        page.locator("[name=geprueft]").check()
        page.get_by_role("button", name="Speichern").click()
        expect(page.locator(".alert")).to_contain_text("„SV Woanders“ gespeichert")

        leer = page.locator(".kasten", has_text="TC Vertippt")
        page.once("dialog", lambda d: d.dismiss())
        leer.get_by_role("button", name="Löschen").click()
        expect(leer).to_have_count(1)
        page.once("dialog", lambda d: d.accept())
        leer.get_by_role("button", name="Löschen").click()
        expect(page.locator(".alert")).to_contain_text("„TC Vertippt“ gelöscht")
        expect(leer).to_have_count(0)
