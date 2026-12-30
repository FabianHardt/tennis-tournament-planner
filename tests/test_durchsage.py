"""Durchsage an alle: setzen, ablaufen, beenden und wo sie steht."""
from datetime import datetime, timedelta

import pytest

from tennis import durchsage, turniere
from tennis.einstellungen import einstellung, setze_einstellung
from tennis.extensions import db

TEXT = "Regenpause, es geht um 15:30 Uhr weiter"
SEITEN = ("/", "/mein-spielplan", "/durchsage/aktuell")


def _in(**abstand):
    return (datetime.now() + timedelta(**abstand)).strftime("%Y-%m-%dT%H:%M")


def _sende(client, text=TEXT, bis=None):
    return client.post("/durchsage", data={"text": text, "bis": _in(hours=1) if bis is None else bis},
                       follow_redirects=True).get_data(as_text=True)


def _text(client, pfad):
    return client.get(pfad).get_data(as_text=True)


def test_durchsage_sehen_alle_bis_sie_beendet_wird(auth_client, tournament):
    assert "jetzt für alle zu sehen" in _sende(auth_client, f"  {TEXT}\n ")
    assert TEXT in _text(auth_client, "/anzeigetafel")
    auth_client.post("/logout")
    for seite in SEITEN:
        assert TEXT in _text(auth_client, seite), seite
    assert TEXT not in _text(auth_client, "/schedule")

    auth_client.post("/login", data={"username": "admin", "password": "admin"})
    auth_client.post("/durchsage/beenden")
    assert durchsage.aktuelle() is None
    for seite in (*SEITEN, "/anzeigetafel"):
        assert TEXT not in _text(auth_client, seite), seite


def test_auch_vor_dem_turnier_ohne_namen_zu_sehen(app, client):
    durchsage.setze(TEXT, _in(hours=1))
    db.session.commit()
    client.post("/logout")
    for seite in ("/", "/mein-spielplan"):
        assert TEXT in _text(client, seite), seite


def test_abgelaufene_durchsage_verschwindet(auth_client):
    _sende(auth_client)
    setze_einstellung("durchsage_bis", (datetime.now() - timedelta(seconds=1)).isoformat())
    db.session.commit()
    for seite in SEITEN:
        assert TEXT not in _text(auth_client, seite), seite


@pytest.mark.parametrize("angaben, grund", [
    ({"text": "  "}, "Bitte einen Text"),
    ({"text": "x" * 161}, "höchstens 160 Zeichen"),
    ({"bis": ""}, "bis wann"),
    ({"bis": "morgen"}, "bis wann"),
    ({"bis": _in(minutes=-5)}, "Vergangenheit"),
    ({"bis": _in(days=8)}, "höchstens 7 Tage"),
])
def test_ungueltige_angaben_lassen_die_alte_stehen(auth_client, angaben, grund):
    _sende(auth_client)
    antwort = _sende(auth_client, **{"text": "Neuer Text", **angaben})
    assert grund in antwort
    assert durchsage.aktuelle().text == TEXT


def test_eingabe_bleibt_nach_fehler_stehen(auth_client):
    assert ">Kaffee ist fertig</textarea>" in _sende(auth_client, "Kaffee ist fertig", "")


def test_durchsage_ist_reiner_text(auth_client):
    _sende(auth_client, "<b>Achtung</b> & los")
    for seite in SEITEN:
        assert "&lt;b&gt;Achtung&lt;/b&gt; &amp; los" in _text(auth_client, seite), seite


def test_nicht_im_archiv_und_nicht_im_naechsten_turnier(auth_client, tournament):
    _sende(auth_client)
    archiv = turniere.aktuelles_turnier().id
    heute = datetime.now().date()
    turniere.beginne_neues(archiv, "Cup 2027", heute, heute)
    db.session.commit()
    assert not einstellung("durchsage_text")
    _sende(auth_client, "Willkommen zum neuen Turnier")
    auth_client.get("/")
    with auth_client.session_transaction() as sitzung:
        sitzung["archiv_id"] = archiv
    assert TEXT not in _text(auth_client, "/")
    assert auth_client.get("/durchsage").location == "/durchsage"
