"""Verwaltungsseiten: Felder speichern sich selbst, Dialoge zeigen die richtigen Daten."""
import pytest
from playwright.sync_api import expect

from . import pages

pytestmark = pytest.mark.browser


def test_kategorie_felder_speichern_sofort(page):
    pages.login(page)
    pages.create_division(page, "Feldprobe")
    pages.set_division_discipline(page, "Feldprobe", "Mixed")

    def feld(name):
        return page.locator("article.kategorie", has=page.locator("h2", has_text="Feldprobe")).locator(f"[name='{name}']:visible")

    for name, wert in (("age_class", "Ü35"), ("minimum_team_age", "70"), ("ko_per_group", "4")):
        with page.expect_navigation():
            feld(name).fill(wert)
            feld(name).press("Tab")
    for name, wert in (("scoring_format", "long_to_9"), ("ko_scoring_format", "best_of_3")):
        with page.expect_navigation():
            feld(name).select_option(wert)
    feld("finale_date").fill("2026-08-16")
    with page.expect_navigation():
        feld("finale_time").fill("17:00")
        feld("finale_time").press("Tab")

    page.goto("/divisions")
    for name, wert in (("discipline", "Mixed"), ("age_class", "Ü35"), ("minimum_team_age", "70"),
                       ("ko_per_group", "4"), ("scoring_format", "long_to_9"),
                       ("ko_scoring_format", "best_of_3"), ("finale_date", "2026-08-16"),
                       ("finale_time", "17:00")):
        expect(feld(name)).to_have_value(wert)


def test_dialog_nennt_die_kategorien_der_person(page):
    pages.login(page)
    pages.create_division(page, "Dialogprobe")
    pages.set_division_discipline(page, "Dialogprobe", "Herren Einzel")
    pages.create_and_assign_player(page, "Dieter", "Dialog", "Dialogprobe", "Mann")
    page.goto("/players")
    page.locator("tr", has_text="Dieter Dialog").get_by_role("button", name="Kategorien").click()
    expect(page.locator("#participationList")).to_contain_text("Dialogprobe")
