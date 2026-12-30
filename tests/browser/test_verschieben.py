"""Regenpause am Handy: auswählen, Vorschau prüfen, ein Spiel herausnehmen, speichern, durchsagen."""
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db
from tennis.models import Match

from . import pages
from .conftest import befuellter_server
from .test_lesbarkeit import _pruefe_lesbarkeit
from .test_spielbetrieb import HANDY, konten_und_turnier

pytestmark = pytest.mark.browser

MORGEN = (datetime.now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


def _zwei_spaete_spiele(app):
    konten_und_turnier(app)
    with app.app_context():
        setze_einstellung("tournament_courts", "Platz 1")
        setze_einstellung("tournament_daily_start_time", "09:00")
        setze_einstellung("tournament_daily_end_time", "18:00")
        setze_einstellung("tournament_start_date", datetime.now().date().isoformat())
        setze_einstellung("tournament_end_date", (MORGEN + timedelta(days=1)).date().isoformat())
        offen = [m for m in Match.query.order_by(Match.id) if not m.is_completed]
        for stunde, m in zip((16, 17), offen, strict=True):
            m.start_time, m.court = MORGEN + timedelta(hours=stunde), "Platz 1"
        _db.session.commit()
    return app


@pytest.fixture()
def _server():
    with befuellter_server(_zwei_spaete_spiele) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0]}


def _laeuft_ueber(page):
    return page.evaluate("document.documentElement.scrollWidth - innerWidth") > 0


def test_regenpause_am_handy(page, _server):
    page.set_viewport_size(HANDY)
    pages.login(page, "turnierleitung", "sommer-2027")
    page.goto("/plaetze")
    page.get_by_role("link", name="Viele Spiele verschieben").click()
    expect(page.get_by_label("Geplant ab")).to_have_value("16:00")
    expect(page.get_by_label("Weiter geht es um")).to_be_hidden()
    page.get_by_label("Neu ab einer Uhrzeit").check()
    page.get_by_label("Weiter geht es um").fill("17:00")
    assert not _laeuft_ueber(page)
    _pruefe_lesbarkeit(page)
    page.get_by_role("button", name="Vorschau ansehen").click()

    expect(page.get_by_text("2 Termine ändern sich")).to_be_visible()
    expect(page.locator(".vs-anders")).to_contain_text("außerhalb der Spielzeiten")
    assert not _laeuft_ueber(page)
    _pruefe_lesbarkeit(page)
    page.locator(".vs-anders").get_by_label("Nicht verschieben").check()
    page.get_by_role("button", name="Vorschau aktualisieren").click()
    # Das herausgenommene Spiel hält Platz 1 um 17 Uhr, das andere muss jetzt ausweichen.
    expect(page.get_by_text("Von dir herausgenommen.")).to_be_visible()
    page.get_by_label("Nicht verschieben").last.uncheck()
    page.get_by_role("button", name="Vorschau aktualisieren").click()
    page.get_by_role("button", name="2 Termine verschieben").click()

    expect(page.get_by_text("2 Termine verschoben.")).to_be_visible()
    expect(page.get_by_label("Text (höchstens 160 Zeichen)")).to_have_value(
        f"Die Spiele verschieben sich, es geht am {_wochentag()} um 17:00 Uhr weiter.")
    with _server[1].app_context():
        beginn = sorted(m.start_time for m in Match.query if not m.is_completed)
    assert beginn == [MORGEN + timedelta(hours=17), MORGEN + timedelta(days=1, hours=9)]


def _wochentag():
    from tennis.anzeige.texte import WOCHENTAGE
    return WOCHENTAGE[MORGEN.weekday()]
