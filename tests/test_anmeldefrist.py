"""Nach der Anmeldefrist ist die Selbst-Registrierung zu, auch wenn ihr Schalter an ist."""
from datetime import datetime, timedelta

import pytest

from tennis.einstellungen import einstellung, setze_einstellung
from tennis.extensions import db as _db
from tennis.models import Team

TEAM = {
    "player1_first_name": "Anna", "player1_last_name": "Beispiel", "player1_club": "TC Muster",
    "player1_birth_year": "1990", "player1_mobile": "0123456789",
    "player2_first_name": "Berta", "player2_last_name": "Beispiel", "player2_club": "TC Muster",
    "player2_birth_year": "1990", "privacy_accepted": "on",
}


def _einstellen(frist, schalter="true"):
    setze_einstellung("self_registration_enabled", schalter)
    setze_einstellung("registration_deadline", frist)
    _db.session.commit()


def _in(**dauer):
    return (datetime.now() + timedelta(**dauer)).strftime("%Y-%m-%dT%H:%M")


@pytest.mark.parametrize("frist", ["", "kein Datum", _in(days=1)])
def test_ohne_oder_vor_der_frist_kann_man_sich_anmelden(client, frist):
    _einstellen(frist)
    assert client.get("/register").status_code == 200
    assert "Jetzt registrieren" in client.get("/login").get_data(as_text=True)
    client.post("/register", data=TEAM)
    assert Team.query.count() == 1


def test_nach_der_frist_ist_die_anmeldung_zu(client):
    _einstellen(_in(minutes=-2))
    for antwort in (client.get("/register", follow_redirects=True),
                    client.post("/register", data=TEAM, follow_redirects=True)):
        assert "Die Anmeldefrist ist am" in antwort.get_data(as_text=True)
    assert Team.query.count() == 0
    assert "Jetzt registrieren" not in client.get("/login").get_data(as_text=True)
    assert "Team anmelden" not in client.get("/").get_data(as_text=True)


def test_frist_oeffnet_keine_abgeschaltete_anmeldung(client):
    _einstellen(_in(days=1), schalter="false")
    assert "deaktiviert" in client.get("/register", follow_redirects=True).get_data(as_text=True)


def test_konfiguration_speichert_die_frist_und_behaelt_den_haken(auth_client):
    auth_client.post("/config", data={"self_registration_enabled": "on",
                                      "registration_deadline": "2020-12-31T23:59"})
    assert einstellung("registration_deadline") == "2020-12-31T23:59"
    html = auth_client.get("/config").get_data(as_text=True)
    assert 'name="registration_deadline" value="2020-12-31T23:59"' in html
    assert 'name="self_registration_enabled" checked' in html
