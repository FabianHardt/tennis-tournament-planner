"""LK, ID-Nummer und Prüfdatum am Spieler: eintragen, prüfen, zusammenführen."""
import re
from datetime import date, timedelta

import pytest

from tennis import duplikate
from tennis.extensions import db
from tennis.models import Player

FRUEHER = date(2026, 5, 1)


def _p(**mehr):
    p = Player(**{"first_name": "Max", "last_name": "Muster", "club_name": "TC Muster", **mehr})
    db.session.add(p)
    db.session.commit()
    return p


def _aendere(client, p, **mehr):
    daten = {"first_name": p.first_name, "last_name": p.last_name, "club_name": p.club_name or "", "lk": p.lk_text, "nuliga_id": p.nuliga_id or "", **mehr}
    return client.post(f"/players/edit/{p.id}", data=daten, follow_redirects=True).get_data(as_text=True)


@pytest.mark.parametrize("eingabe, lk, text", [
    ("12,3", 12.3, "12,3"), ("12.3", 12.3, "12,3"), ("7", 7, "7,0"), ("1,0", 1, "1,0"), ("25", 25, "25,0"), (" ", None, "")])
def test_lk_wird_gespeichert_und_mit_komma_gezeigt(auth_client, eingabe, lk, text):
    p = _p()
    html = _aendere(auth_client, p, lk=eingabe, nuliga_id="99900001", lk_geprueft="1")
    db.session.refresh(p)
    assert (p.lk, p.lk_text, p.nuliga_id, p.lk_geprueft_am) == (lk, text, "99900001", date.today())
    assert not text or re.search(rf"<td data-lk-zelle[^>]*>{text}\s", html)


@pytest.mark.parametrize("feld, wert, meldung", [
    *(("lk", w, "Ungültige LK") for w in ("0,9", "25,1", "12,34", "99", "LK 12", "-3", "nan", "²")),
    *(("nuliga_id", w, "Ungültige ID-Nummer") for w in ("12a", "1" * 21, "²"))])
def test_ungueltige_angaben_aendern_nichts(auth_client, feld, wert, meldung):
    p = _p(lk=10.5, nuliga_id="99900001", lk_geprueft_am=FRUEHER)
    assert meldung in _aendere(auth_client, p, name="Udo Frei", **{feld: wert})
    db.session.refresh(p)
    assert (p.name, p.lk, p.nuliga_id, p.lk_geprueft_am) == ("Max Muster", 10.5, "99900001", FRUEHER)


@pytest.mark.parametrize("aenderung, bleibt", [
    ({}, True), ({"name": "Max Mustermann"}, True), ({"mobile_phone": "0170 1"}, True), ({"club_name": "tc muster "}, True),
    ({"lk": "9,9"}, False), ({"nuliga_id": "99900002"}, False), ({"club_name": "TC Anders"}, False)])
def test_pruefung_erlischt_wenn_sich_gepruefte_angaben_aendern(auth_client, aenderung, bleibt):
    p = _p(lk=10.5, nuliga_id="99900001", lk_geprueft_am=FRUEHER)
    _aendere(auth_client, p, **aenderung)
    db.session.refresh(p)
    assert p.lk_geprueft_am == (FRUEHER if bleibt else None)


@pytest.mark.parametrize("nachname", ["von Muster", "Muster Beispiel", ""])
def test_nachname_bleibt_beim_aendern_ganz(auth_client, nachname):
    p = _p(first_name="Eva Maria", last_name=nachname)
    _aendere(auth_client, p, lk="12,3")
    db.session.refresh(p)
    assert (p.first_name, p.last_name, p.lk) == ("Eva Maria", nachname, 12.3)


@pytest.mark.parametrize("tage, gilt", [(0, True), (183, True), (184, False), (None, False)])
def test_pruefung_gilt_ein_halbes_jahr(tage, gilt):
    am = None if tage is None else date.today() - timedelta(days=tage)
    assert Player(lk_geprueft_am=am).lk_pruefung_gilt is gilt


def test_formular_ohne_lk_laesst_sie_stehen(auth_client):
    p = _p(lk=10.5, nuliga_id="99900001", lk_geprueft_am=FRUEHER)
    auth_client.post(f"/players/edit/{p.id}", data={"first_name": "Max", "last_name": "Muster", "club_name": "TC Muster"})
    db.session.refresh(p)
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (10.5, "99900001", FRUEHER)


@pytest.mark.parametrize("wahl, lk, geprueft", [("a", 10.5, FRUEHER), ("b", 11.0, None)])
def test_zusammenfuehren_behaelt_die_pruefung_nur_bei_unveraenderten_angaben(auth_client, wahl, lk, geprueft):
    paar = {"a": _p(lk=10.5, nuliga_id="99900001", lk_geprueft_am=FRUEHER), "b": _p(lk=11)}
    assert ("lk", "LK", [(paar["a"].id, "10,5"), (paar["b"].id, "11,0")]) in duplikate.angaben(paar["a"], paar["b"])
    auth_client.post(f"/players/zusammenfuehren/{paar['a'].id}/{paar['b'].id}", data={"lk": paar[wahl].id})
    p = Player.query.one()
    assert (p.lk, p.nuliga_id, p.lk_geprueft_am) == (lk, "99900001", geprueft)


def test_besucher_sehen_keine_lk(auth_client):
    _p(lk=10.5)
    assert "10,5" in auth_client.get("/players").get_data(as_text=True)
    auth_client.post("/logout")
    assert "10,5" not in auth_client.get("/players", follow_redirects=True).get_data(as_text=True)
