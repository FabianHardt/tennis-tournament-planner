"""LK und Verein bei nuLiga nachschlagen: Seite lesen, vergleichen, übernehmen. Alle Namen sind erfunden."""
import io
import re
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from tennis import nuliga, vereine
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Participation, Player, Turnier, Verein

KEINE = "<h2>Suchergebnis</h2><p>F&uuml;r Ihre Suchanfrage wurden keine Treffer gefunden!</p>"


def seite(*zeilen, kopf=("Name, Vorname", "ID-Nummer", "Verein", "DR", "LK", "Bemerkung")):
    """Aufbau wie die echte Trefferseite, mit &nbsp; und Umbrüchen in den Zellen."""
    html = "".join(f'<tr><td nowrap="nowrap"><b>\n {nach}, \n {vor}\n</b>&nbsp;({jahr})&nbsp;</td><td>{nr}&nbsp;</td>'
                   f'<td>{verein}&nbsp;</td><td>&nbsp;</td><td align="right">{lk}</td><td>&nbsp;</td></tr>'
                   for nach, vor, jahr, nr, verein, lk in zeilen)
    return ('<table><tr><td>Menü</td></tr></table><h2>Suchergebnis</h2><table class="result-set"><tr>'
            + "".join(f"<th>{k}</th>" for k in kopf) + f"</tr>{html}</table><table><tr><td>Fuß</td></tr></table>")


MAX = ("Muster", "Max", 1970, "99900001", "TC Grün-Weiß Musterdorf", "12,3")


@pytest.fixture
def antwort(monkeypatch):
    """Was nuLiga antwortet; `anfragen` sammelt, was gesendet wurde."""
    stand = SimpleNamespace(html=KEINE, fehler=None, anfragen=[])

    def urlopen(anfrage, timeout):
        assert timeout == nuliga.ZEITLIMIT
        stand.anfragen.append(parse_qs(anfrage.data.decode(), keep_blank_values=True))
        if stand.fehler:
            raise stand.fehler
        return io.BytesIO(stand.html.encode())
    monkeypatch.setattr(nuliga, "urlopen", urlopen)
    return stand


@pytest.fixture
def chef(auth_client, tournament):
    setze_einstellung("nuliga_enabled", "true")
    db.session.commit()
    auth_client.kategorie = tournament["division_id"]
    return auth_client


def _max(chef, **mehr):
    p = Player(**{"first_name": "Max", "last_name": "Muster", "birth_year": 1970, "mobile_phone": "0170 5550123",
                  "club_name": "TC Grün-Weiss Musterdorf", **mehr})
    db.session.add(p)
    db.session.flush()
    db.session.add(Participation(player_id=p.id, division_id=chef.kategorie))
    db.session.commit()
    return p


def _suche(chef, p, teil="treffer"):
    return chef.post(f"/nuliga/{p.id}").get_json()[teil]


# --- Trefferseite lesen ------------------------------------------------------------------------

def test_treffer_werden_gelesen():
    html = seite(MAX, ("Übel", "Eva Maria", 1985, "99900002", "TC A &amp; B", "-"))
    assert nuliga.lies(html) == [
        nuliga.Treffer("Max Muster", 1970, "99900001", "TC Grün-Weiß Musterdorf", 12.3),
        nuliga.Treffer("Eva Maria Übel", 1985, "99900002", "TC A & B", None)]
    assert nuliga.lies(KEINE) == []


@pytest.mark.parametrize("html", ["", "<h1>Wartung</h1>", seite(MAX, kopf=("Name", "Nr.", "Club", "x", "y", "z")),
                                  '<table class="result-set"><tr><th>Name, Vorname</th><th>ID-Nummer</th><th>Verein</th>'
                                  "<th>LK</th></tr><tr><td>nur eine</td></tr></table>"])
def test_unbekannte_seite_ist_ein_fehler_und_nicht_kein_treffer(html):
    with pytest.raises(nuliga.NichtErreichbar):
        nuliga.lies(html)


# --- Nachschlagen ------------------------------------------------------------------------------

def test_gesendet_wird_nur_der_name(chef, antwort):
    _suche(chef, _max(chef, nuliga_id="99900001"))
    gefuellt = {k: v for k, v in antwort.anfragen[0].items() if k.startswith("searchFor") and v != [""]}
    assert gefuellt == {"searchForLastname": ["Muster"], "searchForFirstname": ["Max"]}
    assert not {"1970", "0170 5550123"} & {w for werte in antwort.anfragen[0].values() for w in werte}


def test_kein_eigener_user_agent(chef, monkeypatch):
    erfasst = {}

    def urlopen(anfrage, timeout):
        erfasst["ua"] = anfrage.get_header("User-agent")
        return io.BytesIO(KEINE.encode())
    monkeypatch.setattr(nuliga, "urlopen", urlopen)
    _suche(chef, _max(chef))
    assert erfasst["ua"] is None


def test_stimmt_ueberein_auch_bei_anderer_schreibweise_des_vereins(chef, antwort):
    antwort.html = seite(MAX)
    p = _max(chef)
    html, zeile = _suche(chef, p), _suche(chef, p, "zeile")
    assert "Stimmt überein." in html and "LK 12,3" in html and "data-nuliga-verein" not in html
    assert "Gefunden: LK 12,3" in zeile and "data-nuliga-uebernehmen" in zeile
    db.session.refresh(p)
    assert (p.lk, p.lk_geprueft_am) == (None, None), "Nachschlagen speichert nichts"


@pytest.mark.parametrize("bei_uns, satz", [
    ({"birth_year": 1971}, "Anderer Jahrgang, bei uns steht 1971"), ({"birth_year": None}, "fehlt der Jahrgang"),
    ({"club_name": "SV Woanders"}, "Anderer Verein, bei uns steht SV Woanders"), ({"club_name": None}, "fehlt der Verein"),
    ({"nuliga_id": "99900009"}, "Andere ID-Nummer, bei uns steht 99900009")])
def test_abweichungen_werden_genannt(chef, antwort, bei_uns, satz):
    antwort.html = seite(MAX)
    p = _max(chef, **bei_uns)
    html, zeile = _suche(chef, p), _suche(chef, p, "zeile")
    assert satz in html and "nicht alles stimmt überein" in html
    assert "data-nuliga-ansehen" in zeile and "data-nuliga-uebernehmen" not in zeile


def test_treffer_ohne_jahrgang_passt_nur_mit_bekannter_id_nummer():
    treffer = nuliga.Treffer("Max Muster", None, "99900001", "", 12.3)
    p = Player(first_name="Max", last_name="Muster", birth_year=1970)
    assert nuliga.abweichungen(p, treffer) == ["nuLiga nennt keinen Jahrgang. Bitte prüfen, ob es dieselbe Person ist."]
    p.nuliga_id = "99900001"
    assert nuliga.abweichungen(p, treffer) == []


@pytest.mark.parametrize("bei_uns, meldung", [
    ({}, "LK 12,3 übernommen"), ({"lk": 12.3}, "LK 12,3 übernommen"),
    ({"lk": 13.1}, "LK 12,3 übernommen, bisher 13,1"), ({"lk": 13.1, "nuliga_id": "99900001"}, "LK 12,3 übernommen, bisher 13,1")])
def test_andere_lk_wird_sofort_uebernommen(chef, antwort, bei_uns, meldung):
    antwort.html = seite(MAX)
    assert f'data-nuliga-sofort="{meldung}"' in _suche(chef, _max(chef, **bei_uns), "zeile")


@pytest.mark.parametrize("bei_uns, lk, andere", [
    ({"lk": 13.1, "birth_year": 1971}, "12,3", ()), ({"lk": 13.1, "club_name": "SV Woanders"}, "12,3", ()),
    ({"lk": 13.1}, "-", ()), ({"lk": 13.1}, "12,3", (("Muster", "Max", 1970, "99900002", MAX[4], "20,1"),))])
def test_nichts_wird_sofort_uebernommen_wenn_etwas_unklar_ist(chef, antwort, bei_uns, lk, andere):
    antwort.html = seite(MAX[:5] + (lk,), *andere)
    zeile = _suche(chef, _max(chef, **bei_uns), "zeile")
    assert "data-nuliga-sofort" not in zeile and "data-nuliga-ansehen" in zeile


def test_mehrere_treffer_waehlt_ein_mensch_ausser_die_id_ist_bekannt(chef, antwort):
    antwort.html = seite(MAX, ("Muster", "Max", 1999, "99900002", "TC Anders", "20,1"))
    p = _max(chef)
    html, zeile = _suche(chef, p), _suche(chef, p, "zeile")
    assert "2 Treffer" in html and html.count("data-nuliga-eintragen") == 2
    assert "2 Treffer ansehen" in zeile and "data-nuliga-uebernehmen" not in zeile
    p.nuliga_id = "99900001"
    db.session.commit()
    html = _suche(chef, p)
    assert html.count("data-nuliga-eintragen") == 1 and "TC Anders" not in html


def test_nicht_gefunden_laesst_sich_merken_und_behaelt_die_lk(chef, antwort):
    p = _max(chef, lk=15)
    assert "nicht gefunden" in _suche(chef, p) and "Als geprüft merken" in _suche(chef, p, "zeile")
    assert chef.post(f"/nuliga/{p.id}/uebernehmen").location == "/players"
    db.session.refresh(p)
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (15, None, date.today())


@pytest.mark.parametrize("fehler", [TimeoutError("zu langsam"), OSError("kein Netz"), None])
def test_ausfall_wird_gemeldet_und_aendert_nichts(chef, antwort, fehler):
    antwort.fehler, antwort.html = fehler, "<h1>Wartung</h1>"
    p = _max(chef)
    r = chef.post(f"/nuliga/{p.id}")
    assert r.status_code == 502 and "antwortet gerade nicht" in r.get_data(as_text=True)
    assert chef.get("/players").status_code == 200
    db.session.refresh(p)
    assert p.lk_geprueft_am is None


# --- Übernehmen --------------------------------------------------------------------------------

def test_uebernehmen_speichert_und_laesst_den_verein(chef):
    p = _max(chef)
    chef.post(f"/nuliga/{p.id}/uebernehmen", data={"nuliga_id": "99900001", "lk": "12,3", "verein": "TC Fremd"})
    db.session.refresh(p)
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (12.3, "99900001", date.today())
    assert p.club_name == "TC Grün-Weiss Musterdorf"


def test_verein_wird_in_unserer_schreibweise_angeboten(chef, antwort):
    db.session.add(Verein(name="TC GW Musterdorf", schluessel="tc gw musterdorf", geprueft=True))
    antwort.html = seite(MAX)
    assert 'data-nuliga-verein="TC GW Musterdorf">' in _suche(chef, _max(chef, club_name="SV Woanders"))
    assert 'data-nuliga-verein="TC GW Musterdorf" checked>' in _suche(chef, _max(chef, club_name=None))


def test_treffer_ohne_id_nummer_speichert_die_lk(chef, antwort):
    antwort.html = seite(MAX[:3] + ("",) + MAX[4:])
    p = _max(chef)
    felder = dict(re.findall(r'type="hidden" name="(nuliga_id|lk)" value="([^"]*)"', _suche(chef, p, "zeile")))
    chef.post(f"/nuliga/{p.id}/uebernehmen", data=felder)
    db.session.refresh(p)
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (12.3, None, date.today())





@pytest.mark.parametrize("kaputt", [{"lk": "99"}, {"nuliga_id": "12a"}, {"nuliga_id": "1" * 21}])
def test_kaputte_angaben_werden_abgelehnt(chef, kaputt):
    p = _max(chef)
    assert chef.post(f"/nuliga/{p.id}/uebernehmen", data={"nuliga_id": "1", "lk": "9,9", **kaputt}).status_code == 400
    db.session.refresh(p)
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (None, None, None)


# --- Seite und Schalter ------------------------------------------------------------------------

def test_spielerliste_kennzeichnet_gepruefte_und_zaehlt_nur_teilnehmer(chef):
    neulich, frueher = date.today() - timedelta(days=30), date.today() - timedelta(days=200)
    offen, fertig = _max(chef), _max(chef, first_name="Eva", lk_geprueft_am=neulich)
    abgelaufen = _max(chef, first_name="Ute", lk=9.5, lk_geprueft_am=frueher)
    db.session.add(Player(first_name="Nicht", last_name="Dabei", zuletzt_dabei=date(2025, 1, 1)))
    db.session.commit()
    html = chef.get("/players").get_data(as_text=True)
    zeilen = {int(pid): zeile for pid, zeile in re.findall(r'<tr data-player-id="(\d+)"(.*?)</tr>', html, re.S)}
    assert "data-ungeprueft" in zeilen[offen.id] and "geprüft am" not in zeilen[offen.id]
    assert "data-ungeprueft" not in zeilen[fertig.id] and f"geprüft am {neulich:%d.%m.%Y}" in zeilen[fertig.id]
    assert "data-ungeprueft" in zeilen[abgelaufen.id] and "9,5" in zeilen[abgelaufen.id]
    assert "Prüfung abgelaufen" in zeilen[abgelaufen.id] and "Prüfung abgelaufen" not in zeilen[fertig.id]
    assert "18 Spieler sind noch nicht geprüft" in html


def test_standardmaessig_aus(auth_client, tournament, antwort):
    pid = Player.query.first().id
    assert auth_client.post(f"/nuliga/{pid}").status_code == 404
    assert auth_client.post(f"/nuliga/{pid}/uebernehmen").status_code == 404 and not antwort.anfragen
    html = auth_client.get("/players").get_data(as_text=True)
    assert "nuliga.js" not in html and "LK und Verein bei nuLiga nachsehen" in html
    auth_client.post("/config", data={"tournament_name": "Test", "nuliga_enabled": "on"})
    html = auth_client.get("/players").get_data(as_text=True)
    assert "nuliga.js" in html and "LK und Verein bei nuLiga nachsehen" not in html


@pytest.mark.parametrize("name, erwartet", [("TC Blau-Weiß Dorf e.V.", "TC BW Dorf"), ("TC Fremd", "TC Fremd")])
def test_bekannter_name(app, name, erwartet):
    db.session.add(Verein(name="TC BW Dorf", schluessel="tc bw dorf"))
    db.session.commit()
    assert vereine.bekannter_name(name) == erwartet


def test_im_archiv_wird_nicht_nachgeschlagen(chef, antwort):
    p = _max(chef)
    archiv = Turnier(archiviert_am=datetime(2025, 9, 1))
    db.session.add(archiv)
    db.session.commit()
    with chef.session_transaction() as sitzung:
        sitzung["archiv_id"] = archiv.id
    assert chef.post(f"/nuliga/{p.id}").status_code != 200 and not antwort.anfragen
    assert "nuliga.js" not in chef.get("/players").get_data(as_text=True)
