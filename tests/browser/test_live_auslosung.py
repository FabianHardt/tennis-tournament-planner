"""Die Live-Auslosung am Beamer: Ablauf, Stand nach dem Neuladen und nichts abgeschnitten."""
import pytest
from playwright.sync_api import expect

from tennis.extensions import db as _db
from tennis.models import Division, Group, Player, Team

from . import pages
from .conftest import befuellter_server
from .test_anzeigetafel import LANG
from .test_spielbetrieb import konten_und_turnier

pytestmark = pytest.mark.browser


def _ausgelost(app):
    konten_und_turnier(app)
    with app.app_context():
        for name, n_gruppen, n_teams in (("Klein", 2, 4), ("Mittel", 4, 14), ("Gross", 8, 32)):
            kategorie = Division(name=name)
            _db.session.add(kategorie)
            _db.session.flush()
            gruppen = [Group(name=f"Gruppe {chr(65 + g)}", division_id=kategorie.id) for g in range(n_gruppen)]
            _db.session.add_all(gruppen)
            _db.session.flush()
            for i in range(n_teams):
                paar = [Player(first_name=f"{n}{i}", last_name=name, division_id=kategorie.id) for n in "ab"]
                _db.session.add_all(paar)
                _db.session.flush()
                teamname = {"Klein": f"Team {i}", "Gross": f"{LANG} {i}",
                            "Mittel": f"Maximilian1 Mustermann-Beispiel{i} & Maximilian2 Mustermann-Beispiel{i}"}[name]
                _db.session.add(Team(name=teamname,
                                     division_id=kategorie.id, group_id=gruppen[i % n_gruppen].id,
                                     setzplatz=1 if i == 3 else None, player1_id=paar[0].id, player2_id=paar[1].id))
        _db.session.commit()
        app.config["KATEGORIEN"] = {d.name: d.id for d in Division.query}
    return app


@pytest.fixture(scope="module")
def _server():
    with befuellter_server(_ausgelost) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0], "viewport": {"width": 1280, "height": 900}}


@pytest.fixture()
def adresse(_server):
    return lambda name: f"/groups/auslosung/{_server[1].config['KATEGORIEN'][name]}"


def test_ziehen_neu_laden_und_zurueck(page, adresse):
    pages.login(page)
    page.goto(adresse("Klein"))
    sichtbar = page.locator(".los-team span:visible")
    expect(sichtbar).to_have_count(0)
    page.get_by_role("button", name="Nächstes Team").click()
    expect(page.locator("#los-team")).to_have_text("Team 3")
    expect(page.locator("#los-gruppe")).to_have_text("kommt in …")
    expect(sichtbar).to_have_count(0)
    expect(page.locator("#los-gruppe")).to_have_text("Gruppe B")
    expect(sichtbar).to_have_text(["Team 3"])
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(sichtbar).to_have_count(2)
    page.reload()
    expect(page.locator("#atz-counter")).to_have_text("2 von 4 gezogen")
    expect(sichtbar).to_have_count(2)
    page.get_by_role("button", name="Zurück", exact=True).click()
    expect(sichtbar).to_have_text(["Team 3"])
    page.get_by_role("button", name="Von vorn").click()
    expect(sichtbar).to_have_count(0)


def test_von_selbst_bis_zum_letzten_team(page, adresse):
    page.clock.install()
    pages.login(page)
    page.goto(adresse("Klein"))
    page.locator("#los-tempo").select_option("3000")
    page.locator("#los-automatik").click()
    page.clock.run_for(15000)
    expect(page.locator(".los-team span:visible")).to_have_count(4)
    expect(page.locator("#los-automatik")).to_have_text("Von selbst ziehen")
    expect(page.get_by_role("button", name="Nächstes Team")).to_be_disabled()


@pytest.mark.parametrize("breite, hoehe", [(1280, 720), (1920, 1080), (1024, 768)])
def test_acht_gruppen_mit_langen_namen_passen(page, adresse, breite, hoehe):
    page.set_viewport_size({"width": breite, "height": hoehe})
    pages.login(page)
    page.goto(adresse("Gross") + "#32")
    page.evaluate("document.body.classList.add('atz-fullscreen')")
    page.wait_for_function("""() => ['los-gruppen', 'los-team'].map(id => document.getElementById(id))
        .every(e => e.scrollHeight <= e.clientHeight + 1 && e.scrollWidth <= e.clientWidth + 1)""", timeout=5000)
    expect(page.locator(".los-team span:visible")).to_have_count(32)


def test_ein_frisch_gezogenes_team_verschiebt_nichts(page, adresse):
    """Regression: Fett gesetzt brauchte es eine Zeile mehr und schob die Gruppe aus dem Bild."""
    pages.login(page)
    page.goto(adresse("Mittel"))
    page.evaluate("document.fonts.ready.then(() => null)")
    hoehen = "() => [...document.querySelectorAll('.los-team')].map(e => e.offsetHeight)"
    vorher = page.evaluate(hoehen)
    for _ in range(16):
        page.keyboard.press("ArrowRight")
        assert page.evaluate(hoehen) == vorher
