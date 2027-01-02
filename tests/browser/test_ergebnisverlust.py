"""Vor dem Löschen von Ergebnissen: Knopf, Rückfrage und Bestätigung passen zusammen."""
import pytest
from playwright.sync_api import expect

from tennis.models import Match
from tests.conftest import plaetze

from . import pages
from .conftest import _turnier_anlegen, befuellter_server
from .test_lesbarkeit import _pruefe_lesbarkeit
from .test_spielbetrieb import HANDY
from .test_verschieben import _laeuft_ueber

pytestmark = pytest.mark.browser


def _befuellen(app):
    _turnier_anlegen(app)
    with app.app_context():
        plaetze()
    return app


@pytest.fixture()
def _server():
    with befuellter_server(_befuellen) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0]}


def _ergebnisse(app):
    with app.app_context():
        return sum(m.is_completed for m in Match.query)


@pytest.mark.parametrize("knopf,bestaetigen", [
    ("Spielplan erzeugen (Jeder-gegen-Jeden)", "Löschen und neu erzeugen"),
    ("Zurücksetzen", "Löschen und zurücksetzen"),
    ("Alle Kategorien auslosen & gemeinsam planen", "Löschen und neu auslosen")])
def test_loeschen_am_handy_abbrechen_und_bestaetigen(page, _server, knopf, bestaetigen):
    app = _server[1]
    page.set_viewport_size(HANDY)
    pages.login(page)
    for weiter in ("Abbrechen", bestaetigen):
        page.goto("/schedule")
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        page.locator("#start_date").fill("2026-08-15")
        page.locator("#start_time").fill("10:00")
        page.get_by_role("button", name=knopf, exact=True).click()
        expect(page.get_by_text("Herren Doppel: 10 Ergebnisse")).to_be_visible()
        assert _ergebnisse(app) == 10 and not _laeuft_ueber(page)
        _pruefe_lesbarkeit(page)
        page.get_by_role("button", name=weiter, exact=True).click()
        page.wait_for_url("**/schedule")
    assert _ergebnisse(app) == 0
