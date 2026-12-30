"""Plätze vergeben am Handy: vom Vorschlag bis zum freien Platz."""
import os
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis.extensions import db as _db
from tennis.models import Match, Setting
from tests.browser.conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit

pytestmark = pytest.mark.browser


def _offene_spiele(app):
    _turnier_anlegen(app)
    with app.app_context():
        jetzt = datetime.now()
        for nr, m in enumerate(Match.query.order_by(Match.id)):
            m.satz1score1 = m.satz1score2 = m.satz2score1 = m.satz2score2 = m.result_entered_at = None
            # Das letzte bleibt ohne Termin, alle anderen sind für heute geplant.
            m.start_time = None if nr == 11 else jetzt.replace(second=0) - timedelta(seconds=nr)
        _db.session.add(Setting(key="tournament_courts", value="Platz 1, Platz 2, Platz 3"))
        _db.session.commit()


@pytest.fixture()
def seite(page):
    with befuellter_server(_offene_spiele) as (url, _):
        page.goto(f"{url}/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(.schrift-schalter)")
        page.goto(f"{url}/plaetze")
        yield page


def _bild(page, name):
    if os.environ.get("BILDER"):
        page.screenshot(path=os.path.join(os.environ["BILDER"], f"{name}.png"), full_page=True)


@pytest.mark.parametrize("schirm", SCHIRME)
def test_vom_vorschlag_bis_zum_freien_platz(seite, schirm):
    seite.set_viewport_size(SCHIRME[schirm])
    platz = seite.locator("[data-platz='Platz 1']")
    platz.get_by_role("button", name="Aufrufen").click()
    expect(seite.locator(".alert")).to_contain_text("Aufgerufen auf Platz 1")
    expect(platz).to_contain_text("aufgerufen um")
    # Die Meldung blendet sich ein, vorher ist sie noch blass.
    seite.evaluate("Promise.all(document.getAnimations().map(a => a.finished))")
    _bild(seite, f"plaetze-{schirm}")
    _pruefe_lesbarkeit(seite)
    assert seite.evaluate("document.documentElement.scrollWidth <= innerWidth")

    platz.get_by_role("button", name="Spiel hat begonnen").click()
    expect(platz).to_contain_text("läuft seit")
    platz.get_by_role("button", name="Ergebnis eintragen").click()
    seite.fill("[name=satz1score1]", "6")
    seite.fill("[name=satz1score2]", "3")
    seite.fill("[name=satz2score1]", "6")
    seite.fill("[name=satz2score2]", "4")
    seite.get_by_role("button", name="Speichern", exact=True).click()
    expect(seite).to_have_url(seite.url.split("/plaetze")[0] + "/plaetze")
    expect(platz).to_contain_text("frei")


@pytest.mark.parametrize("schirm", SCHIRME)
def test_anderes_spiel_waehlen(seite, schirm):
    seite.set_viewport_size(SCHIRME[schirm])
    seite.locator("[data-platz='Platz 1']").get_by_role("button", name="Aufrufen").click()
    seite.locator("[data-platz='Platz 2']").get_by_role("button", name="Anderes Spiel").click()
    expect(seite.locator(".pv-gesperrt").first).to_contain_text("noch auf Platz 1")
    seite.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    _bild(seite, f"auswahl-{schirm}")
    _pruefe_lesbarkeit(seite)
    assert seite.evaluate("document.documentElement.scrollWidth <= innerWidth")
    seite.locator(".termin-vorschlag").last.click()
    expect(seite.locator("[data-platz='Platz 2']")).to_contain_text("aufgerufen um")
