"""Nachschlagen im Browser: alle nacheinander, Ausfall mittendrin, Treffer übernehmen."""
import pytest
from playwright.sync_api import expect

from tennis import nuliga
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Division, Participation, Player

from .conftest import ADMIN_PASS, ADMIN_USER, befuellter_server
from .test_ergebniseingabe_mobil import MESSEN

pytestmark = pytest.mark.browser


def _daten(app):
    with app.app_context():
        setze_einstellung("nuliga_enabled", "true")
        d = Division(name="Herren")
        spieler = [Player(first_name=n, last_name="Muster", birth_year=1970, club_name="TC Dorf") for n in ("Anton", "Bernd")]
        db.session.add_all([d, *spieler])
        db.session.flush()
        db.session.add_all(Participation(player_id=p.id, division_id=d.id) for p in spieler)
        db.session.commit()


@pytest.mark.parametrize("breite", (375, 1280))
def test_alle_nachschlagen_und_uebernehmen(page, monkeypatch, breite):
    gesucht, ausfall = [], [True]

    def suche(vorname, nachname):
        gesucht.append(vorname)
        if vorname == "Bernd" and ausfall:
            ausfall.pop()
            raise nuliga.NichtErreichbar
        return [nuliga.Treffer(f"{vorname} {nachname}", 1970, f"9990000{n}", verein, 12.3)
                for n, verein in enumerate(("TC Dorf", "TC Stadt")[:1 if vorname == "Anton" else 2])]
    monkeypatch.setattr(nuliga, "suche", suche)

    with befuellter_server(_daten) as (url, _):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/nuliga")
        anton, bernd = (page.locator("[data-spieler]", has_text=f"{n} Muster") for n in ("Anton", "Bernd"))

        alle = page.get_by_role("button", name="Alle 2 ungeprüften nachschlagen")
        alle.click()
        expect(anton).to_contain_text("Stimmt überein")
        expect(bernd).to_contain_text("antwortet gerade nicht", timeout=10_000)
        expect(page.locator("#alle-stand")).to_contain_text("Abgebrochen bei 2 von 2")
        alle.click()
        expect(bernd).to_contain_text("2 Treffer")
        expect(page.locator("#alle-stand")).to_contain_text("Fertig")
        assert gesucht == ["Anton", "Bernd", "Bernd"]
        assert page.evaluate(MESSEN) == []

        stadt = bernd.locator("form[data-uebernehmen]", has_text="TC Stadt")
        stadt.get_by_label("Verein TC Stadt übernehmen").check()
        stadt.get_by_role("button", name="Übernehmen").click()
        expect(bernd).to_contain_text("Gespeichert. TC Stadt, LK 12,3")
        page.reload()
        expect(page.locator("#ungeprueft [data-spieler]")).to_have_count(1)
