"""Das Menü der Admins: Gruppen auf- und zuklappen, am Rechner und am Handy."""
import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db

from . import pages
from .conftest import _turnier_anlegen, befuellter_server

pytestmark = pytest.mark.browser

RECHNER = {"width": 1280, "height": 900}
HANDY = {"width": 390, "height": 844}


def _schalten(app, wert):
    with app.app_context():
        for schalter in ("swiss_enabled", "freizeit_enabled"):
            setze_einstellung(schalter, wert)
        _db.session.commit()


def _volles_menue(app):
    _turnier_anlegen(app)
    _schalten(app, "true")
    with app.app_context():
        setze_einstellung("tournament_name", "Offene Vereinsmeisterschaften im Doppel und Mixed 2027")
        _db.session.commit()
    return app


@pytest.fixture(scope="module")
def _server():
    with befuellter_server(_volles_menue) as (url, app):
        yield url, app


@pytest.fixture()
def menue_server(_server):
    return _server[0]


@pytest.fixture()
def app_schalter(_server):
    """Schweizer System und Freizeit umschalten, danach wieder an."""
    yield lambda wert: _schalten(_server[1], wert)
    _schalten(_server[1], "true")


@pytest.fixture()
def browser_context_args(menue_server):
    return {"base_url": menue_server}


@pytest.fixture()
def admin(page):
    page.set_viewport_size(RECHNER)
    pages.login(page)
    page.goto("/")
    return page


def _gruppe(page, name):
    return page.locator(".nav-gruppe", has=page.locator("summary", has_text=name))


def _offen(page):
    return page.locator(".nav-gruppe[open] > summary").all_inner_texts()


def test_leiste_bleibt_einzeilig(admin):
    masse = admin.evaluate("""() => {
        const punkte = [...document.querySelectorAll('.nav-menu > li')].map(e => e.getBoundingClientRect());
        const marke = document.querySelector('.nav-brand img').getBoundingClientRect();
        return {anzahl: punkte.length, zeilen: new Set(punkte.map(r => Math.round(r.top + r.height / 2))).size,
                hoehe: document.querySelector('.navbar').offsetHeight,
                abstand: punkte[0].left - marke.right,
                ueberlauf: document.documentElement.scrollWidth - innerWidth};
    }""")
    assert masse["anzahl"] == 10
    assert masse["zeilen"] == 1 and masse["hoehe"] < 90, masse
    assert masse["abstand"] >= 0 and masse["ueberlauf"] <= 0, masse


def test_langer_turniername_steht_ohne_spielmodi_ganz_da(admin, app_schalter):
    app_schalter("false")
    admin.goto("/")
    name = admin.locator(".nav-brand-text")
    masse = name.evaluate("e => ({passt: e.scrollHeight <= e.clientHeight + 1 && e.scrollWidth <= e.clientWidth,"
                          " hoehe: e.offsetHeight, leiste: document.querySelector('.navbar').offsetHeight})")
    assert masse["passt"] and 30 < masse["hoehe"] <= 52 and masse["leiste"] < 90, masse


def test_jede_gruppe_klappt_sichtbar_auf_und_schliesst_die_vorige(admin):
    for name in ("Teilnehmer", "Verwaltung", "admin"):
        gruppe = _gruppe(admin, name)
        gruppe.locator("summary").click()
        assert len(_offen(admin)) == 1
        for eintrag in gruppe.locator("ul a, ul button").all():
            expect(eintrag).to_be_in_viewport(ratio=1)
            eintrag.click(trial=True)
    admin.mouse.click(400, 700)
    assert _offen(admin) == []


def test_gruppe_mit_der_tastatur_bedienen(admin):
    summary = _gruppe(admin, "Verwaltung").locator("summary")
    summary.focus()
    admin.keyboard.press("Enter")
    admin.keyboard.press("Tab")
    expect(admin.get_by_role("link", name="Kategorien", exact=True)).to_be_focused()
    admin.keyboard.press("Escape")
    assert _offen(admin) == []
    expect(summary).to_be_focused()

    admin.keyboard.press("Enter")
    admin.keyboard.press("Shift+Tab")
    assert _offen(admin) == [], "Beim Verlassen klappt die Gruppe zu"


def test_am_handy_ist_die_gruppe_der_aktuellen_seite_offen(admin):
    admin.set_viewport_size(HANDY)
    admin.goto("/teams")
    admin.click("#burger-btn")
    expect(admin.get_by_role("link", name="Teams", exact=True)).to_be_visible()
    assert len(_offen(admin)) == 1
    _gruppe(admin, "Verwaltung").locator("summary").click()
    expect(admin.get_by_role("link", name="Export", exact=True)).to_be_visible()
    expect(admin.get_by_role("link", name="Anzeigetafel", exact=True)).to_be_hidden()
    niedrig = admin.evaluate("""() => [...document.querySelectorAll('.nav-menu a, .nav-menu summary, .nav-menu button')]
        .filter(e => e.checkVisibility() && e.getBoundingClientRect().height < 48).map(e => e.textContent.trim())""")
    assert niedrig == []
    admin.get_by_role("link", name="Export", exact=True).click()
    admin.wait_for_url("**/export**")


def test_ohne_javascript_klappen_die_gruppen_auf(admin, browser, menue_server):
    kontext = browser.new_context(base_url=menue_server, java_script_enabled=False, viewport=RECHNER,
                                  storage_state=admin.context.storage_state())
    try:
        seite = kontext.new_page()
        seite.goto("/")
        seite.locator("summary", has_text="Teilnehmer").click()
        expect(seite.get_by_role("link", name="Verfügbarkeiten", exact=True)).to_be_visible()
    finally:
        kontext.close()
