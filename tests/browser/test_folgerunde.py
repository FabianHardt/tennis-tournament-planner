"""Falschen Sieger im Halbfinale am Handy berichtigen, das Finale zieht nach."""
import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Division, Match, Team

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


def _trage_ein(page, nr, links, rechts):
    page.goto(f"/match/{nr}?next=/schedule/board")
    for satz in (1, 2):
        page.locator(f"[name=satz{satz}score1]").fill(links)
        page.locator(f"[name=satz{satz}score2]").fill(rechts)
    page.get_by_role("button", name="Speichern", exact=True).click()
    page.wait_for_load_state()


def test_halbfinale_am_handy_berichtigen(page, _server):
    with _server[1].app_context():
        division = next(d for d in Division.query if Team.query.filter_by(division_id=d.id).count() >= 4)
        Match.query.filter_by(division_id=division.id, is_ko=True).delete()
        teams = Team.query.filter_by(division_id=division.id).order_by(Team.id).limit(4).all()
        spiele = [Match(round_no=101, is_ko=True, round_label=f"Halbfinale {i + 1}", division_id=division.id,
                        team1_id=teams[2 * i].id, team2_id=teams[2 * i + 1].id) for i in range(2)]
        db.session.add_all(spiele)
        db.session.commit()
        nummern, richtig = [m.id for m in spiele], teams[3].id
    page.set_viewport_size(HANDY)
    pages.login(page, "spielbetrieb", "sommer-2027")
    for nr in nummern:
        _trage_ein(page, nr, "6", "1")
    _trage_ein(page, nummern[1], "1", "6")
    expect(page.get_by_role("heading", name="Nächste Runde anpassen?")).to_be_visible()
    assert not _laeuft_ueber(page)
    _pruefe_lesbarkeit(page)
    page.get_by_role("button", name="Ergebnis speichern und anpassen").click()
    expect(page.get_by_text("Die nächste Runde ist angepasst.")).to_be_visible()
    assert page.url.endswith("/schedule/board")
    with _server[1].app_context():
        assert Match.query.filter_by(round_no=102).one().team2_id == richtig
