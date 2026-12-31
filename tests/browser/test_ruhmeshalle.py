"""Ruhmeshalle am Handy und am Rechner, auch mit langen Namen."""
import os

import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tests.browser.conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit
from tests.test_ruhmeshalle import _archiv

pytestmark = pytest.mark.browser


def _anlegen(app):
    _turnier_anlegen(app)
    with app.app_context():
        setze_einstellung("ruhmeshalle_enabled", "true")
        _archiv("Herbst-Cup", 2024)
        _archiv("Muster-Cup 2025", 2025,
                namen=("Oberhuber-Musterhausen-Beispielstein", "Biber", "Dachs", "Elster"),
                runden=((102, "Finale", 0, 1), (103, "Spiel um Platz 3", 2, 3)))


@pytest.fixture
def browser_context_args():
    with befuellter_server(_anlegen) as (url, _):
        yield {"base_url": url}


@pytest.mark.parametrize("schirm", SCHIRME)
def test_ruhmeshalle(page, schirm):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))
    page.goto("/ruhmeshalle")
    expect(page.locator(".kasten h2")).to_have_text(["Muster-Cup 2025", "Herbst-Cup (2024)"])
    _pruefe_lesbarkeit(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if os.environ.get("BILDER"):
        page.screenshot(path=f"{os.environ['BILDER']}/ruhmeshalle-{schirm}.png", full_page=True)
