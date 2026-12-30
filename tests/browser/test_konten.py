"""Kontenverwaltung am Handy: anlegen, sperren und nichts läuft über."""
import pytest
from playwright.sync_api import expect

from . import pages

pytestmark = pytest.mark.browser


def test_konto_am_handy_anlegen_und_sperren(page):
    page.set_viewport_size({"width": 390, "height": 844})
    pages.login(page)
    page.goto("/konten")
    page.get_by_label("Benutzername").fill("ein.sehr.langer.benutzername.ohne.leerzeichen@tennisverein.example")
    page.locator("#neu-rolle").select_option(label="Anmeldung")
    passwort = page.locator("#neu-passwort")
    expect(passwort).to_have_attribute("type", "password")
    passwort.fill("sommer-2027")
    page.get_by_role("button", name="Passwort anzeigen").click()
    expect(passwort).to_have_attribute("type", "text")
    page.get_by_role("button", name="Passwort verbergen").click()
    expect(passwort).to_have_attribute("type", "password")
    page.get_by_role("button", name="Konto anlegen").click()
    karte = page.locator(".kasten", has=page.locator("h3", has_text="ein.sehr.langer"))
    karte.locator("summary").click()
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    niedrig = page.evaluate("""() => [...document.querySelectorAll('.container :is(button, input, select, summary)')]
        .filter(e => e.checkVisibility() && e.type !== 'hidden' && e.getBoundingClientRect().height < 44)
        .map(e => e.outerHTML)""")
    assert niedrig == []
    karte.get_by_role("button", name="Sperren", exact=True).click()
    expect(karte.locator(".badge")).to_contain_text("Gesperrt seit")
