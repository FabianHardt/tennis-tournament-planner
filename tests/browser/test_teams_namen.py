"""Auf der Teamseite sind lange Namen ganz zu lesen."""
import os

import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Player

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser

ABGESCHNITTEN = """() => {
  const stift = document.createElement('canvas').getContext('2d');
  return [...document.querySelectorAll('.team-tabelle select')].filter(feld => {
    const stil = getComputedStyle(feld);
    stift.font = stil.font;
    const platz = feld.clientWidth - parseFloat(stil.paddingLeft) - parseFloat(stil.paddingRight);
    return stift.measureText(feld.selectedOptions[0].text).width > platz;
  }).map(feld => feld.selectedOptions[0].text);
}"""


def _daten(app):
    _turnier_anlegen(app)
    with app.app_context():
        for spieler in Player.query:
            spieler.birth_year = 1970
        db.session.commit()


@pytest.mark.parametrize("breite", (375, 800, 1024, 1280, 1728))
def test_namen_sind_ganz_zu_lesen(page, breite):
    with befuellter_server(_daten) as (url, _):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/teams")
        if ordner := os.environ.get("BILDER"):
            page.screenshot(path=f"{ordner}/namen-{breite}.png", full_page=True)

        name = page.locator(".team-name").first
        expect(name).to_have_text("Kerstin Bergfeld & Saskia Möller-Lindemann & Regina Dornbach")
        assert page.evaluate(ABGESCHNITTEN) == []
        # Am Tablet lässt sich die Tabelle seitlich schieben.
        if breite != 800:
            assert page.evaluate(MESSEN) == []

        page.get_by_text("Umbenennen").first.click()
        if breite != 800:
            assert page.evaluate(MESSEN) == []
        feld = page.locator(".team-tabelle [name=team_name]").first
        feld.fill("Die Netzroller")
        feld.press("Enter")
        expect(name).to_have_text("Die Netzroller")
