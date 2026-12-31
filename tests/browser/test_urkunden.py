"""Auswahl der Urkunden am Handy und am Rechner."""
import os
import pathlib

import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Match, Team
from tests.browser.conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit

pytestmark = pytest.mark.browser

LOGO = pathlib.Path(__file__).resolve().parents[2] / "tennis" / "static" / "logo.png"


def _anlegen(app):
    division_id = _turnier_anlegen(app)
    with app.app_context():
        t = [team.id for team in Team.query.order_by(Team.id)]
        for runde, label, a, b in ((102, "Finale", t[0], t[4]), (104, "Spiel um Platz 5", t[1], t[5])):
            db.session.add(Match(round_no=runde, round_label=label, is_ko=True, division_id=division_id,
                                 team1_id=a, team2_id=b, satz1score1=6, satz1score2=2,
                                 satz2score1=6, satz2score2=3))
        db.session.commit()


@pytest.fixture
def browser_context_args():
    with befuellter_server(_anlegen) as (url, _):
        yield {"base_url": url}


@pytest.mark.parametrize("schirm", SCHIRME)
def test_auswaehlen_und_herunterladen(page, schirm):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))

    page.goto("/config")
    page.set_input_files("input[name=logo]", LOGO)
    page.get_by_role("button", name="Speichern", exact=True).click()
    bild = page.get_by_alt_text("Hinterlegtes Vereinslogo")
    expect(bild).to_be_visible()
    assert bild.evaluate("bild => bild.naturalWidth") > 0
    assert page.get_by_label("Logo entfernen").bounding_box()["width"] < 30
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if os.environ.get("BILDER"):
        page.screenshot(path=f"{os.environ['BILDER']}/config-{schirm}.png")

    page.goto("/export/urkunden")
    page.locator(".section-box details summary").click()
    _pruefe_lesbarkeit(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if os.environ.get("BILDER"):
        page.screenshot(path=f"{os.environ['BILDER']}/urkunden-{schirm}.png", full_page=True)

    with page.expect_download() as download:
        page.get_by_role("button", name="Ausgewählte Urkunden als PDF herunterladen").click()
    assert download.value.suggested_filename == "urkunden.pdf"
    if os.environ.get("BILDER"):
        download.value.save_as(f"{os.environ['BILDER']}/urkunden.pdf")
