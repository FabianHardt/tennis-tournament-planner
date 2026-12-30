"""Anzahl und Namen der Plätze in der Konfiguration, im echten Browser."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


@pytest.fixture()
def config(page, live_server):
    page.goto(live_server + "/login")
    page.fill("#username", "admin")
    page.fill("#password", "admin")
    page.click("button:has-text('Anmelden')")
    page.goto(live_server + "/config")
    return page


def _namen(page):
    return [e.input_value() for e in page.locator("#t_courts_namen input").all()]


def _speichern(page):
    page.locator("#configForm button[type=submit]").last.click()


def test_anzahl_und_namen_landen_in_den_formularen(config, live_server):
    config.fill("#t_courts_anzahl", "3")
    assert _namen(config) == ["Platz 1", "Platz 2", "Platz 3"]
    config.locator("#t_courts_namen input").nth(1).fill("Halle, links")
    _speichern(config)
    expect(config.get_by_text("Konfiguration gespeichert")).to_be_visible()
    assert _namen(config) == ["Platz 1", "Halle links", "Platz 3"]
    config.goto(live_server + "/schedule")
    expect(config.locator(".plaetze-info")).to_contain_text("3 Plätze: Platz 1, Halle links, Platz 3")


def test_kleinere_anzahl_entfernt_die_letzten(config):
    config.fill("#t_courts_anzahl", "4")
    config.locator("#t_courts_namen input").nth(0).fill("Platz 5")
    config.fill("#t_courts_anzahl", "2")
    config.fill("#t_courts_anzahl", "5")
    assert _namen(config) == ["Platz 5", "Platz 2", "Platz 3", "Platz 4", "Platz 6"]


@pytest.mark.parametrize("name", ["", "platz 1"])
def test_leerer_oder_doppelter_name_wird_nicht_gespeichert(config, name):
    config.fill("#t_courts_anzahl", "2")
    config.locator("#t_courts_namen input").nth(1).fill(name)
    _speichern(config)
    assert config.locator("#t_courts_namen input:invalid").count() == 1
    config.reload()
    assert _namen(config) == []


def test_platzfelder_passen_aufs_handy(config):
    config.set_viewport_size({"width": 360, "height": 780})
    config.fill("#t_courts_anzahl", "6")
    rechts = config.locator("#t_courts_namen input").evaluate_all(
        "els => els.map(e => e.getBoundingClientRect().right)")
    assert len(rechts) == 6 and max(rechts) <= 360
