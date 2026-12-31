"""Schalter „Große Schrift" und Namenssuche im echten Browser."""
import pytest

from tests.browser.test_lesbarkeit import SCHIRME, SEITEN, spieler_server  # noqa: F401

pytestmark = pytest.mark.browser


@pytest.fixture()
def browser_context_args(spieler_server):  # noqa: F811
    return {"base_url": spieler_server["url"], "viewport": SCHIRME["handy"]}


def _gross(page):
    return page.evaluate("document.documentElement.classList.contains('gross')")


def test_schalter_vergroessert_und_bleibt_gemerkt(page):
    page.goto("/")
    schalter = page.locator("#schrift-schalter")
    vorher = page.locator("h1").bounding_box()["height"]
    schalter.click()
    assert page.locator("h1").bounding_box()["height"] > vorher * 1.15
    page.goto("/schedule")
    assert _gross(page)
    assert schalter.inner_text() == "Normale Schrift"
    schalter.click()
    page.reload()
    assert not _gross(page)


@pytest.mark.parametrize("schirm", SCHIRME)
@pytest.mark.parametrize("seite", SEITEN)
def test_grosse_schrift_laeuft_nicht_ueber(page, spieler_server, seite, schirm):  # noqa: F811
    pfad, mit_name, kategorie = SEITEN[seite]
    breite = SCHIRME[schirm]["width"]
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/schedule")
    page.locator("#schrift-schalter").click()
    page.locator(".division-tab", has_text=spieler_server[kategorie]).click()
    if mit_name:
        page.goto(f"/mein-spielplan?player_id={spieler_server['spieler']}")
    page.goto(pfad)
    assert _gross(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= breite + 1


def test_endrundenlinien_treffen_auch_in_grosser_schrift(page, spieler_server):  # noqa: F811
    page.set_viewport_size({"width": 1900, "height": 1400})
    page.goto("/schedule")
    page.locator(".division-tab", has_text=spieler_server["sechzehn"]).click()
    page.goto("/ko")
    page.locator("#schrift-schalter").click()
    page.wait_for_timeout(300)
    abstaende = page.evaluate("""() => [...document.querySelectorAll('#koConnectors polyline')].map(l => {
        const zeile = id => {
          const box = document.querySelector(`[data-match-id="${id}"]`);
          return box.querySelectorAll('.tafel-zeile')[box.dataset.teams.split(' ').indexOf(l.dataset.team)]
              .getBoundingClientRect();
        };
        const punkt = i => l.points[i].matrixTransform(l.getScreenCTM());
        const a = zeile(l.dataset.von), z = zeile(l.dataset.nach), start = punkt(0), ende = punkt(3);
        return [Math.abs(start.x - a.right) + Math.abs(start.y - (a.top + a.height / 2)),
                Math.abs(ende.x - z.left), Math.abs(ende.y - (z.top + z.height / 2))]; })""")
    assert abstaende
    assert all(start < 3 and links < 3 and hoehe < 10 for start, links, hoehe in abstaende), abstaende


@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan"])
def test_name_eintippen_statt_scrollen(page, pfad):
    page.goto(pfad)
    feld = page.get_by_label("Wie heißt du?")
    treffer = page.locator(".namen-treffer a")
    feld.fill("bruckensch")
    assert treffer.count() == 1, "Umlaute müssen nicht getippt werden"
    feld.fill("brueckensch")
    assert treffer.count() == 1
    feld.fill("gibtesnicht")
    assert treffer.count() == 0
    assert "Keinen Namen gefunden" in page.locator(".namen-hinweis").inner_text()
    feld.fill("Brückenschmied G")
    assert treffer.first.bounding_box()["height"] >= 48
    treffer.first.click()
    assert "Gerd Brückenschmied" in page.locator(".buehne-unter").inner_text()


def test_auswahl_bleibt_erreichbar(page):
    page.goto("/mein-spielplan")
    page.get_by_text("Name aus der Liste wählen").click()
    page.locator("select[name=player_id]").select_option(index=1)
    page.get_by_role("button", name="Meine Spiele zeigen").click()
    assert page.get_by_text("Ich bin jemand anderes").is_visible()
