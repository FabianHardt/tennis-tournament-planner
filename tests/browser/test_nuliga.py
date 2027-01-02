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
        spieler = [Player(first_name=n, last_name="Muster", birth_year=1970, club_name="TC Dorf", lk=13.1) for n in ("Anton", "Bernd")]
        db.session.add_all([d, *spieler])
        db.session.flush()
        db.session.add_all(Participation(player_id=p.id, division_id=d.id) for p in spieler)
        db.session.commit()


@pytest.mark.parametrize("breite", (375, 1280))
def test_in_der_spielerliste_nachschlagen_und_uebernehmen(page, monkeypatch, breite):
    gesucht, ausfall = [], [True]

    def suche(_verband, vorname="", nachname="", **_nummer):
        gesucht.append(vorname)
        if vorname == "Bernd" and ausfall:
            ausfall.pop()
            raise nuliga.NichtErreichbar
        return [nuliga.Treffer(f"{vorname} {nachname}", 1970, f"9990000{n}", verein, 12.3)
                for n, verein in enumerate(("TC Dorf", "TC Stadt")[:1 if vorname == "Anton" else 2])]
    monkeypatch.setattr(nuliga, "suche", suche)

    def maengel():
        """Mit der Maus dürfen die Knöpfe in der Tabelle niedriger als 48px sein."""
        return [m for m in page.evaluate(MESSEN) if breite < 769 or "px hoch" not in m]

    with befuellter_server(_daten) as (url, _):
        page.set_viewport_size({"width": breite, "height": 800})
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/players")
        anton, bernd = (page.locator("tr[data-player-id]", has_text=f"{n} Muster") for n in ("Anton", "Bernd"))
        offen, stand = page.locator("#nuligaOffen"), page.locator("#nuligaStand")

        alle = page.get_by_role("button", name="Alle bei nuLiga nachschlagen")
        alle.click()
        expect(anton).to_contain_text("LK 12,3 übernommen, bisher 13,1")
        expect(anton).to_contain_text("geprüft")
        expect(stand).to_contain_text("Abgebrochen bei 2 von 2. nuLiga antwortet gerade nicht", timeout=10_000)
        alle.click()
        expect(bernd).to_contain_text("2 Treffer ansehen")
        expect(stand).to_contain_text("Fertig. Übernommen: 0.")
        expect(offen).to_have_text("1 Spieler ist noch nicht geprüft.")
        assert gesucht == ["Anton", "Bernd", "Bernd"]
        assert maengel() == []

        bernd.get_by_role("button", name="Treffer für Bernd Muster ansehen").click()
        dialog = page.locator("#editPlayerDialog")
        assert maengel() == []
        stadt = dialog.locator(".nuliga-treffer", has_text="Anderer Verein")
        stadt.get_by_label("Verein TC Stadt übernehmen").check()
        stadt.get_by_role("button", name="Übernehmen").click()
        expect(dialog).to_contain_text("Bitte noch speichern")
        expect(dialog.get_by_label("Heute bei nuLiga geprüft")).to_be_checked()
        dialog.get_by_role("button", name="Speichern").click()
        expect(dialog).to_be_hidden()
        for text in ("TC Stadt", "12,3", "geprüft"):
            expect(bernd).to_contain_text(text)

        expect(anton).to_contain_text("LK 12,3 übernommen")
        expect(offen).to_have_text("Alle Spieler sind geprüft.")
        expect(alle).to_be_hidden()
        assert maengel() == []
        anton.get_by_role("button", name="Ändern").click()
        expect(dialog.get_by_label("Leistungsklasse (LK)")).to_have_value("12,3")
        expect(dialog.get_by_label("Vorname")).to_have_value("Anton")
        expect(dialog.get_by_label("Nachname")).to_have_value("Muster")
        expect(dialog.locator("#nuligaErgebnis")).to_be_empty()


def test_im_dialog_wird_die_neue_lk_sofort_gespeichert(page, monkeypatch):
    monkeypatch.setattr(nuliga, "suche", lambda _verband, vorname="", nachname="", **_nummer: [
        nuliga.Treffer(f"{vorname} {nachname}", 1970, "99900001", "TC Dorf", 12.3)])
    with befuellter_server(_daten) as (url, _):
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/players")
        anton = page.locator("tr", has_text="Anton Muster")
        anton.get_by_role("button", name="Ändern").click()
        dialog = page.locator("#editPlayerDialog")
        dialog.get_by_label("Handynummer").fill("0170 5550123")
        dialog.get_by_role("button", name="Bei nuLiga nachschlagen").click()
        expect(dialog).to_contain_text("LK 12,3 übernommen, bisher 13,1. Das ist schon gespeichert.")
        expect(dialog.get_by_label("Leistungsklasse (LK)")).to_have_value("12,3")
        dialog.get_by_role("button", name="Speichern").click()
        expect(dialog).to_be_hidden()
        page.goto(url + "/players")
        for text in ("12,3", "geprüft", "0170 5550123"):
            expect(anton).to_contain_text(text)


def test_aehnlicher_name_mit_schreibweise(page, monkeypatch):
    monkeypatch.setattr(nuliga, "finde", lambda player: nuliga.Fund([
        nuliga.Treffer("Antonius von Muster", 1970, "99900001", "TC Dorf", 12.3, nachname="von Muster")], True))
    with befuellter_server(_daten) as (url, _):
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/players")
        page.locator("tr", has_text="Anton Muster").get_by_role("button", name="Ändern").click()
        dialog = page.locator("#editPlayerDialog")
        dialog.get_by_role("button", name="Bei nuLiga nachschlagen").click()
        expect(dialog).to_contain_text("aber ein ähnlicher Name")
        expect(dialog.get_by_label("Vorname")).to_have_value("Anton")
        dialog.get_by_label("Schreibweise Antonius von Muster übernehmen").check()
        dialog.get_by_role("button", name="Übernehmen").click()
        expect(dialog.get_by_label("Vorname")).to_have_value("Antonius")
        expect(dialog.get_by_label("Nachname")).to_have_value("von Muster")
        dialog.get_by_role("button", name="Speichern").click()
        expect(dialog).to_be_hidden()
        zeile = page.locator("tr", has_text="Antonius von Muster")
        for text in ("12,3", "geprüft"):
            expect(zeile).to_contain_text(text)


def test_fehler_beim_speichern_bleibt_im_dialog(page, monkeypatch):
    monkeypatch.setattr(nuliga, "finde", lambda player: nuliga.Fund([], True))
    with befuellter_server(_daten) as (url, _):
        page.goto(url + "/login")
        page.fill("[name=username]", ADMIN_USER)
        page.fill("[name=password]", ADMIN_PASS)
        page.click(".container button[type=submit]:not(#schrift-schalter)")
        page.goto(url + "/players")
        page.locator("tr", has_text="Anton Muster").get_by_role("button", name="Ändern").click()
        dialog = page.locator("#editPlayerDialog")
        dialog.get_by_role("button", name="Bei nuLiga nachschlagen").click()
        expect(dialog).to_contain_text("„Anton Muster“ nicht gefunden")
        dialog.get_by_label("Leistungsklasse (LK)").fill("99")
        dialog.get_by_role("button", name="Speichern").click()
        expect(dialog.locator("#nuligaErgebnis")).to_contain_text("Ungültige LK")
        dialog.get_by_role("button", name="Abbrechen").click()
        expect(page.locator("tr", has_text="Anton Muster")).to_contain_text("Nicht gefunden")
