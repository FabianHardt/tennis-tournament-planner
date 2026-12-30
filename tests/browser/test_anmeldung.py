"""Eine Anmeldung am Telefon: am Handy Schritt für Schritt, am PC nur mit der Tastatur."""
from datetime import date, timedelta

import pytest
from playwright.sync_api import expect

from tennis import turniere
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Anmeldung, Division, Player, Team, User
from tests.browser.conftest import befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit

pytestmark = pytest.mark.browser


def _anlegen(app):
    with app.app_context():
        _daten()
    return {"app": app}


def _daten():
    beginn = date.today() + timedelta(days=60)
    setze_einstellung("tournament_start_date", beginn.isoformat())
    setze_einstellung("tournament_end_date", (beginn + timedelta(days=2)).isoformat())
    user = User(username="vorstand", rolle="anmeldung")
    user.set_password("geheim")
    db.session.add_all([user, Division(name="Herren", discipline="Herren Doppel"),
                        Division(name="Mixed", discipline="Mixed"),
                        Player(first_name="Anton", last_name="Alt", club_name="TC Muster",
                               birth_year=1950, mobile_phone="0170 1", gender="Mann")])
    db.session.commit()


@pytest.fixture
def server():
    with befuellter_server(_anlegen) as (url, daten):
        yield {"url": url, **daten}


@pytest.fixture
def browser_context_args(server):
    return {"base_url": server["url"]}


@pytest.fixture
def seite(page):
    page.goto("/login")
    page.fill("#username", "vorstand")
    page.fill("#password", "geheim")
    page.click("form.schmal button")
    expect(page.locator("h1")).to_have_text("Anmeldungen")
    return page


def _weiter(page):
    page.click("#weiter")


@pytest.mark.parametrize("schirm", SCHIRME)
def test_ablauf_mit_bekanntem_spieler_und_lesbarkeit(seite, server, schirm):
    seite.set_viewport_size(SCHIRME[schirm])
    _pruefe_lesbarkeit(seite)
    seite.click("text=Neue Anmeldung")
    _pruefe_lesbarkeit(seite)
    _weiter(seite)
    expect(seite.locator(".an-fehlt:visible")).to_have_text("Bitte eine Konkurrenz antippen.")
    seite.locator(".an-wahl", has_text="Herren").click()
    if seite.locator("[data-schritt='1']").is_visible():
        _weiter(seite)

    expect(seite.locator("h2:visible")).to_have_text("Wer spielt?")
    seite.locator("#p1_nachname").press_sequentially("Al")
    seite.locator(".an-vorschlaege button").first.wait_for()
    _pruefe_lesbarkeit(seite)
    seite.click(".an-vorschlaege button")
    expect(seite.locator("#p1_verein")).to_have_value("TC Muster")
    _weiter(seite)
    seite.fill("#p2_vorname", "Bernd")
    seite.fill("#p2_nachname", "Bald")
    _pruefe_lesbarkeit(seite)
    _weiter(seite)
    seite.locator("[data-tage='2'] .an-wahl").first.click()
    _pruefe_lesbarkeit(seite)
    _weiter(seite)
    zusammen = seite.locator("#zusammenfassung")
    for text in ("Herren", "Anton Alt", "Jahrgang 1950", "Bernd Bald", "Kann nicht am"):
        expect(zusammen).to_contain_text(text)
    _pruefe_lesbarkeit(seite)
    assert seite.evaluate("document.documentElement.scrollWidth <= innerWidth")
    seite.click("text=Anmeldung speichern")
    expect(seite.locator(".an-fertig-namen")).to_have_text("Anton Alt und Bernd Bald")
    _pruefe_lesbarkeit(seite)
    assert seite.evaluate("Object.keys(localStorage).filter(k => k.startsWith('anmeldung'))") == []
    seite.click("text=Zur Liste der Anmeldungen")
    _pruefe_lesbarkeit(seite)
    seite.click(".an-eintrag a")
    seite.click("text=Vom Turnier abmelden")
    _pruefe_lesbarkeit(seite)
    seite.click("text=Ja, abmelden")
    seite.click("text=Doch wieder anmelden")
    expect(seite.locator("h1")).to_have_text("Gespeichert")
    with server["app"].app_context():
        assert Team.query.count() == 1 and Player.query.count() == 2


def test_angefangene_eingabe_uebersteht_das_schliessen(seite):
    seite.goto("/anmeldungen/neu")
    seite.locator("[name=konkurrenz]").first.focus()
    seite.keyboard.press("Space")
    _weiter(seite)
    seite.fill("#p1_vorname", "Carl")
    seite.fill("#p1_nachname", "Clever")
    _weiter(seite)
    seite.go_back()
    expect(seite.locator("h2:visible")).to_have_text("Wer spielt?")
    _weiter(seite)
    expect(seite.locator("h2:visible")).to_have_text("Mit wem?")
    seite.goto("/anmeldungen")
    seite.goto("/anmeldungen/neu")
    expect(seite.locator("#entwurf-hinweis")).to_be_visible()
    expect(seite.locator("h2:visible")).to_have_text("Mit wem?")
    expect(seite.locator("#p1_nachname")).to_have_value("Clever")
    seite.click("#entwurf-weg")
    expect(seite.locator("h2:visible")).to_have_text("Welche Konkurrenz?")
    expect(seite.locator("#p1_nachname")).to_have_value("")


def test_nur_mit_der_tastatur_und_rueckfrage_bei_gleichem_namen(seite, server):
    seite.set_viewport_size(SCHIRME["desktop"])
    seite.goto("/anmeldungen/neu")
    seite.locator("[name=konkurrenz][data-name=Herren]").focus()
    seite.keyboard.press("Space")
    seite.keyboard.press("Enter")
    expect(seite.locator("#p1_vorname")).to_be_focused()
    seite.keyboard.type("Anton")
    seite.keyboard.press("Tab")
    seite.keyboard.type("Alt")
    seite.keyboard.press("Enter")
    expect(seite.locator("h2:visible")).to_have_text("Mit wem?")
    seite.locator("#sucht-partner").focus()
    seite.keyboard.press("Enter")
    expect(seite.locator("h2:visible")).to_have_text("Kann jemand an einem Tag nicht?")
    seite.locator("#weiter").focus()
    seite.keyboard.press("Enter")
    expect(seite.locator("h2:visible")).to_have_text("Stimmt alles?")
    seite.locator("text=Anmeldung speichern").focus()
    seite.keyboard.press("Enter")
    expect(seite.locator(".hinweis[role=alert]")).to_contain_text("Es gibt schon Anton Alt aus TC Muster")
    expect(seite.locator("h2:visible")).to_have_text("Wer spielt?")
    seite.locator("[name=p1_wahl]").first.focus()
    seite.keyboard.press("Space")
    for schritt in ("Mit wem?", "Kann jemand an einem Tag nicht?", "Stimmt alles?"):
        if schritt == "Kann jemand an einem Tag nicht?":
            seite.click("#sucht-partner")
        else:
            _weiter(seite)
        expect(seite.locator("h2:visible")).to_have_text(schritt)
    seite.click("text=Anmeldung speichern")
    expect(seite.locator(".an-fertig-namen")).to_have_text("Anton Alt")
    with server["app"].app_context():
        assert Player.query.count() == 1 and Anmeldung.query.count() == 1


@pytest.mark.parametrize("schirm", SCHIRME)
def test_wieder_mit_dem_partner_vom_letzten_mal(seite, server, schirm):
    with server["app"].app_context():
        anton = Player.query.one()
        bernd = Player(first_name="Bernd", last_name="Bald", gender="Mann")
        db.session.add(bernd)
        db.session.flush()
        herren = Division.query.filter_by(name="Herren").one().id
        db.session.add(Team(name="A & B", division_id=herren, player1_id=anton.id, player2_id=bernd.id))
        db.session.commit()
        beginn = date.today() + timedelta(days=60)
        turniere.beginne_neues(turniere.aktuelles_turnier().id, "Neu", beginn, beginn)
    seite.set_viewport_size(SCHIRME[schirm])
    seite.goto("/anmeldungen/neu")
    seite.locator(".an-wahl", has_text="Herren").click()
    if seite.locator("[data-schritt='1']").is_visible():
        _weiter(seite)
    expect(seite.locator("h2:visible")).to_have_text("Wer spielt?")
    seite.locator("#p1_nachname").press_sequentially("Al")
    vorschlag = seite.locator(".an-vorschlaege button:visible")
    expect(vorschlag).to_contain_text("zuletzt ")
    vorschlag.click()
    expect(seite.locator(".an-handy-frage:visible")).to_have_text("Stimmt die Handynummer noch?")
    _pruefe_lesbarkeit(seite)
    _weiter(seite)
    wieder = seite.get_by_role("button", name="Wieder mit Bernd Bald? (Herren)")
    _pruefe_lesbarkeit(seite)
    wieder.click()
    expect(wieder).to_be_hidden()
    expect(seite.locator("#p2_nachname")).to_have_value("Bald")
    expect(seite.locator(".an-handy-frage:visible")).to_contain_text("keine Handynummer gespeichert")
    seite.locator("[name=p2_loeschen]").check()
    _weiter(seite)
    _weiter(seite)
    expect(seite.locator("#zusammenfassung")).to_contain_text("Daten werden nach dem Turnier gelöscht")
    _pruefe_lesbarkeit(seite)
    seite.click("text=Anmeldung speichern")
    expect(seite.locator(".an-fertig-namen")).to_have_text("Anton Alt und Bernd Bald")
    with server["app"].app_context():
        assert {p.last_name: p.loeschwunsch for p in Player.query} == {"Alt": False, "Bald": True}
