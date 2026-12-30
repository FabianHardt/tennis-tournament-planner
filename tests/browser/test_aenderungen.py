"""Falsches Ergebnis am Handy finden und zurücknehmen."""
import pytest
from playwright.sync_api import expect

from tennis.models import Match

from . import pages
from .conftest import befuellter_server
from .test_lesbarkeit import _pruefe_lesbarkeit
from .test_spielbetrieb import HANDY, konten_und_turnier
from .test_verschieben import _laeuft_ueber

pytestmark = pytest.mark.browser


@pytest.fixture()
def _server():
    with befuellter_server(konten_und_turnier) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0]}


def test_ergebnis_am_handy_zuruecknehmen(page, _server):
    with _server[1].app_context():
        nr = next(m.id for m in Match.query.order_by(Match.id) if not m.is_completed and not m.is_ko)
    page.set_viewport_size(HANDY)
    pages.login(page, "turnierleitung", "sommer-2027")
    page.goto(f"/match/{nr}")
    for feld, wert in (("satz1score1", "6"), ("satz1score2", "3"), ("satz2score1", "6"), ("satz2score2", "4")):
        page.locator(f"[name={feld}]").fill(wert)
    page.get_by_role("button", name="Speichern", exact=True).click()
    page.wait_for_load_state()

    page.goto("/aenderungen")
    expect(page.get_by_role("heading", name="Ergebnis eingetragen")).to_be_visible()
    expect(page.get_by_text("Uhr · turnierleitung")).to_be_visible()
    assert not _laeuft_ueber(page)
    _pruefe_lesbarkeit(page)
    page.get_by_role("button", name="Rückgängig machen").or_(page.get_by_role("link", name="Rückgängig machen")).first.click()
    expect(page.get_by_text("Noch ist nichts gespeichert")).to_be_visible()
    assert not _laeuft_ueber(page)
    _pruefe_lesbarkeit(page)
    page.get_by_role("button", name="Zurücknehmen", exact=True).click()
    expect(page.get_by_text("Wurde zurückgenommen.")).to_be_visible()
    with _server[1].app_context():
        assert not Match.query.filter_by(id=nr).one().is_completed
