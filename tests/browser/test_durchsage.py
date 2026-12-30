"""Durchsage am Handy machen; offene Seiten und die Anzeigetafel zeigen sie ohne Neuladen."""
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis import durchsage
from tennis.extensions import db as _db

from . import pages
from .test_lesbarkeit import _pruefe_lesbarkeit
from .test_spielbetrieb import HANDY, _server, browser_context_args  # noqa: F401

pytestmark = pytest.mark.browser

TEXT = "Regenpause, es geht um 15:30 Uhr weiter"


@pytest.fixture(autouse=True)
def ohne_durchsage(_server):
    yield
    with _server[1].app_context():
        durchsage.beende()
        _db.session.commit()


def _setze(server, text):
    with server[1].app_context():
        durchsage.setze(text, f"{datetime.now() + timedelta(hours=1):%Y-%m-%dT%H:%M}")
        _db.session.commit()


def test_am_handy_durchsagen_und_beenden(page):
    page.set_viewport_size(HANDY)
    pages.login(page, "turnierleitung", "sommer-2027")
    page.goto("/plaetze")
    page.get_by_role("link", name="Durchsage an alle machen").click()
    page.get_by_label("Text (höchstens 160 Zeichen)").fill(TEXT)
    page.get_by_role("button", name="Durchsage anzeigen").click()
    expect(page.locator(".durchsage")).to_contain_text(TEXT)
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    page.get_by_role("button", name="Jetzt beenden").click()
    expect(page.locator(".durchsage")).to_have_count(0)


@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan"])
def test_offene_seite_zeigt_neue_durchsage_von_selbst(page, _server, pfad):  # noqa: F811
    page.set_viewport_size(HANDY)
    page.clock.install()
    page.goto(pfad)
    expect(page.locator(".durchsage")).to_have_count(0)
    _setze(_server, TEXT)
    page.clock.run_for(61_000)
    expect(page.locator(".durchsage")).to_contain_text(TEXT)
    _pruefe_lesbarkeit(page)
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


@pytest.mark.parametrize("breite, hoehe", [(1920, 1080), (1280, 720)])
def test_anzeigetafel_zeigt_durchsage_ohne_etwas_abzuschneiden(page, _server, breite, hoehe):  # noqa: F811
    _setze(_server, f"{TEXT}. " + "Bitte wartet im Vereinsheim, dort gibt es Kaffee und Kuchen für alle Teams.")
    page.set_viewport_size({"width": breite, "height": hoehe})
    pages.login(page, "anzeige", "sommer-2027")
    page.evaluate("document.body.classList.add('atz-fullscreen')")
    expect(page.locator(".durchsage")).to_contain_text(TEXT)
    abgeschnitten = page.evaluate("""() => [...document.querySelectorAll('.atz-slide')]
        .filter(s => s.scrollHeight > s.clientHeight + 1).map(s => s.dataset.slideType)""")
    assert abgeschnitten == []
    expect(page.locator("#atz-qr")).to_be_in_viewport(ratio=1)
