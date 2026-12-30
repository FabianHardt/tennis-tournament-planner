"""Ein Helfer am Turniertag mit dem eigenen Handy: Spiel aufrufen, Ergebnis eintragen."""
import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db
from tennis.models import Match, User

from . import pages
from .conftest import _turnier_anlegen, befuellter_server

pytestmark = pytest.mark.browser

HANDY = {"width": 390, "height": 844}


def konten_und_turnier(app):
    _turnier_anlegen(app)
    with app.app_context():
        setze_einstellung("tournament_courts", "Platz 1, Platz 2, Platz 3")
        for rolle in ("turnierleitung", "spielbetrieb", "anzeige"):
            konto = User(username=rolle, rolle=rolle)
            konto.set_password("sommer-2027")
            _db.session.add(konto)
        _db.session.commit()
    return app


@pytest.fixture(scope="module")
def _server():
    with befuellter_server(konten_und_turnier) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0]}


def test_spielbetrieb_am_handy(page, _server):
    page.set_viewport_size(HANDY)
    pages.login(page, "spielbetrieb", "sommer-2027")
    assert page.url.endswith("/plaetze")

    page.get_by_role("button", name="Anderes Spiel").or_(page.get_by_role("button", name="Spiel auswählen")).first.click()
    page.locator("button.termin-vorschlag").first.click()
    karte = page.locator(".pv-karte.belegt").first
    karte.get_by_role("button", name="Spiel hat begonnen").click()
    karte.get_by_role("button", name="Ergebnis eintragen").click()
    for feld, wert in (("satz1score1", "6"), ("satz1score2", "3"), ("satz2score1", "6"), ("satz2score2", "4")):
        page.locator(f"[name={feld}]").fill(wert)
    page.get_by_role("button", name="Speichern", exact=True).click()
    page.wait_for_url("**/plaetze")
    with _server[1].app_context():
        assert Match.query.filter_by(satz1score1=6, satz1score2=3, satz2score1=6, satz2score2=4).count() == 1

    for pfad in ("/plaetze", "/schedule", "/schedule/board", "/ko"):
        page.goto(pfad)
        assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, pfad
        expect(page.get_by_text("Ändern / Tauschen")).to_have_count(0)
    page.click("#burger-btn")
    assert page.locator(".nav-menu a").all_inner_texts() == [
        "Start", "Plätze", "Mein Spielplan", "Spielplan", "Endrunde", "Schweizer System"]
    expect(page.get_by_role("button", name="Abmelden")).to_be_visible()


@pytest.mark.parametrize("rolle", ["turnierleitung", "spielbetrieb", "anzeige"])
def test_menue_bleibt_am_rechner_einzeilig(page, rolle):
    page.set_viewport_size({"width": 1280, "height": 900})
    pages.login(page, rolle, "sommer-2027")
    page.goto("/")
    assert page.evaluate("document.querySelector('.navbar').offsetHeight") < 90
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


def test_anzeige_startet_mit_der_tafel(page):
    page.set_viewport_size({"width": 1920, "height": 1080})
    pages.login(page, "anzeige", "sommer-2027")
    expect(page.locator("#anzeigetafel-wrap")).to_be_visible()
