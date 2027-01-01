"""Beim Tippen werden bekannte Vereine vorgeschlagen, andere Namen bleiben erlaubt."""
import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Verein
from tests.browser.conftest import befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit

pytestmark = pytest.mark.browser


def _anlegen(app):
    with app.app_context():
        setze_einstellung("self_registration_enabled", "true")
        for name, ort in (("TC Grün-Weiss Musterdorf", "Musterdorf"), ("TC Seeblick", "Übersee")):
            db.session.add(Verein(name=name, schluessel=name.casefold(), ort=ort, geprueft=True))
        db.session.commit()
    return {}


@pytest.fixture
def browser_context_args():
    with befuellter_server(_anlegen) as (url, _daten):
        yield {"base_url": url}


@pytest.mark.parametrize("schirm", SCHIRME)
def test_vorschlag_antippen_oder_eigenen_namen_behalten(page, schirm):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/register")
    feld, treffer = page.locator("#player1_club"), page.locator(".verein-treffer button")
    feld.press_sequentially("TC 77 Musterdorf")
    expect(treffer).to_have_text(["TC Grün-Weiss Musterdorf"])
    _pruefe_lesbarkeit(page)
    treffer.click()
    expect(feld).to_have_value("TC Grün-Weiss Musterdorf")
    expect(treffer).to_have_count(0)

    feld.fill("ueber")
    expect(treffer).to_have_text(["TC Seeblick (Übersee)"])
    feld.fill("SV Woanders")
    expect(treffer).to_have_count(0)
    feld.fill("seebl")
    expect(treffer).to_have_count(1)
    page.locator("#player1_mobile").click()
    expect(treffer).to_have_count(0)
    expect(feld).to_have_value("seebl")
