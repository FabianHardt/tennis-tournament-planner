import json
import re
from datetime import date
from html import unescape

import pytest

from tennis.extensions import db
from tennis.models import Division, Group, Participation, Player, Setting

NAME = "D'Arc"
BOESE = "');alert(1);//"


@pytest.fixture
def registrierung_an(app):
    db.session.add(Setting(key="self_registration_enabled", value="true"))
    db.session.commit()


def _registrieren(client, **mehr):
    daten = {f"player{n}_{feld}": wert for n in (1, 2) for feld, wert in {
        "first_name": f"Vor{n}", "last_name": "Nach", "club": "TC", "mobile": "1", "birth_year": "1970"}.items()}
    return client.post("/register", data={**daten, "privacy_accepted": "on", **mehr})


def test_registrierung_speichert_das_geschlecht_wie_die_verwaltung(client, registrierung_an):
    html = client.get("/register").get_data(as_text=True)
    werte = re.findall(r'name="player1_gender" value="([^"]+)"', html)
    assert werte == ["Mann", "Frau"]
    assert "Disziplin" not in html

    _registrieren(client, player1_gender=werte[0], player2_gender=werte[1])
    assert {p.first_name: p.gender for p in Player.query.all()} == {"Vor1": "Mann", "Vor2": "Frau"}


def test_unbekanntes_geschlecht_wird_nicht_gespeichert(client, registrierung_an):
    _registrieren(client, player1_gender="Herr", player2_gender="x")
    assert [p.gender for p in Player.query.all()] == [None, None]


def _aufrufe(html, funktion):
    for quote in "\"'":
        for attribut in re.findall(rf"on\w+={quote}([^{quote}]*){quote}", html):
            aufruf = unescape(attribut)
            if funktion in aufruf:
                yield aufruf


@pytest.mark.parametrize("disziplin", ["Mixed", "Herren Einzel", None])
@pytest.mark.parametrize("name", [NAME, BOESE])
def test_bearbeiten_uebergibt_alle_angaben(auth_client, disziplin, name):
    d = Division(name="K", discipline=disziplin)
    db.session.add(d)
    db.session.flush()
    p = Player(first_name="Jo", last_name=name, gender="Frau", division_id=d.id, lk=12.3,
               nuliga_id="99900001", lk_geprueft_am=date(2026, 5, 1))
    db.session.add(p)
    db.session.flush()
    if disziplin:
        db.session.add(Participation(player_id=p.id, division_id=d.id))
    db.session.commit()

    html = auth_client.get("/players").get_data(as_text=True)
    aufrufe = list(_aufrufe(html, "openEditPlayer("))
    assert aufrufe
    for aufruf in aufrufe:
        argumente = json.loads("[" + re.fullmatch(r"openEditPlayer\((.*)\)", aufruf)[1] + "]")
        assert argumente == [p.id, f"Jo {name}", "", "", "", "Frau", False, "12,3", "99900001", "01.05.2026"]


def test_rueckfragen_vertragen_namen_mit_apostroph(auth_client):
    d = Division(name=NAME)
    db.session.add(d)
    db.session.flush()
    db.session.add(Group(name=NAME, division_id=d.id))
    db.session.commit()
    with auth_client.session_transaction() as s:
        s["division_id"] = d.id
    for seite in ("/divisions", "/groups"):
        fragen = [a for a in _aufrufe(auth_client.get(seite).get_data(as_text=True), "confirm(") if NAME.split("'")[1] in a]
        assert fragen, seite
        for frage in fragen:
            assert NAME in json.loads(re.search(r"confirm\((.*)\)", frage, re.S)[1])
