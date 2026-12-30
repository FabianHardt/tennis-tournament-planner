"""Jahreswechsel und Archiv im Browser, samt Lesbarkeit der neuen Seiten."""
import os
from datetime import date

import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Player
from tests.browser.conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit

pytestmark = pytest.mark.browser


def _anlegen(app):
    _turnier_anlegen(app)
    with app.app_context():
        setze_einstellung("tournament_name", "Herbst-Cup 2026")
        db.session.add(Player(first_name="Alt", last_name="Eingesessen", club_name="TC Muster",
                              zuletzt_dabei=date(2020, 1, 1)))
        db.session.commit()


@pytest.fixture
def browser_context_args():
    with befuellter_server(_anlegen) as (url, _):
        yield {"base_url": url}


def _bild(page, name):
    if os.environ.get("BILDER"):
        page.screenshot(path=f"{os.environ['BILDER']}/{name}.png", full_page=True)


@pytest.mark.parametrize("schirm", SCHIRME)
def test_jahreswechsel_ansehen_oeffnen_loeschen(page, schirm):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))

    page.goto("/turniere")
    page.get_by_role("button", name="Neues Turnier beginnen").click()
    expect(page.get_by_text("Es sind noch 2 Spiele ohne Ergebnis.")).to_be_visible()
    _pruefe_lesbarkeit(page)
    _bild(page, f"neu-{schirm}")
    page.fill("#name", "Herbst-Cup 2027")
    page.fill("#beginn", "2027-09-09")
    page.fill("#ende", "2027-09-12")
    page.get_by_role("button", name="Herbst-Cup 2026 archivieren und neu beginnen").click()
    expect(page.get_by_text("„Herbst-Cup 2027“ ist jetzt das aktuelle Turnier.")).to_be_visible()
    page.reload()  # die Meldung blendet erst ein
    page.locator(".container details summary").click()
    _pruefe_lesbarkeit(page)
    _bild(page, f"liste-{schirm}")

    page.get_by_role("button", name="Ansehen").click()
    leiste = page.locator(".archiv-leiste")
    expect(leiste).to_contain_text("Archiv: Herbst-Cup 2026")
    for knopf, ziel in (("Siegerehrung", "/export/siegerehrung"), ("Tabellen", "/schedule/board"),
                        ("Endrunde", "/ko"), ("Spiele", "/schedule")):
        page.goto("/turniere")
        page.locator(".kasten").get_by_role("button", name=knopf).click()
        page.wait_for_url(f"**{ziel}")
        expect(leiste).to_be_visible()
    page.goto("/teams")
    expect(page.locator("body")).to_contain_text("Lothar Bachmann")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    _bild(page, f"archiv-{schirm}")
    page.goto("/divisions")
    page.fill("#category-name", "Nachtrag")
    page.get_by_role("button", name="Anlegen").click()
    expect(page.get_by_text("Nichts geändert")).to_be_visible()

    page.get_by_role("button", name="Für Korrekturen öffnen").click()
    expect(leiste).to_contain_text("Für Korrekturen geöffnet")
    leiste.get_by_role("button", name="Wieder sperren").click()
    expect(leiste).to_contain_text("schreibgeschützt")
    leiste.get_by_role("button", name="Zum aktuellen Turnier").click()
    expect(leiste).to_have_count(0)

    page.goto("/turniere")
    page.locator(".container details summary").click()
    page.get_by_label("Zur Bestätigung").fill("Herbst-Cup 2026")
    page.get_by_role("button", name="Endgültig löschen").click()
    expect(page.get_by_text("„Herbst-Cup 2026“ wurde endgültig gelöscht.")).to_be_visible()


@pytest.mark.parametrize("schirm", SCHIRME)
def test_loeschfrist_bestaetigen(page, schirm, browser_context_args):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))
    page.goto("/turniere")
    page.get_by_role("link", name="Ansehen und löschen").click()
    expect(page.get_by_text("Alt Eingesessen")).to_be_visible()
    _pruefe_lesbarkeit(page)
    _bild(page, f"frist-{schirm}")
    page.get_by_role("button", name="Jetzt löschen").click()
    expect(page.get_by_text("Persönliche Daten gelöscht: 1 Spieler.")).to_be_visible()
    expect(page.get_by_text("Löschfrist abgelaufen")).to_have_count(0)
