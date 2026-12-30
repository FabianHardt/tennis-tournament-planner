"""Kontenverwaltung: anlegen, Rolle ändern, Passwort setzen, sperren."""
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from tennis.extensions import db
from tennis.models import Turnier, User

PASSWORT = "sommer-2027"


@pytest.fixture()
def konto(auth_client):
    """Nummer eines zweiten Kontos mit der Rolle „Anmeldung“."""
    return _konto("vorstand", "anmeldung")


def _konto(name, rolle):
    neu = User(username=name, rolle=rolle)
    neu.set_password(PASSWORT)
    db.session.add(neu)
    db.session.commit()
    return neu.id


def _admin():
    return User.query.filter_by(rolle="admin").order_by(User.id).first()


def _sende(client, pfad, **daten):
    return client.post(f"/konten/{pfad}", data=daten, follow_redirects=True).get_data(as_text=True)


def _login(client, name, passwort=PASSWORT):
    return client.post("/login", data={"username": name, "password": passwort}, follow_redirects=True)


def _geraet(app, name, passwort=PASSWORT):
    """Ein zweites, angemeldetes Gerät."""
    geraet = app.test_client()
    _login(geraet, name, passwort)
    return geraet


def _angemeldet(app, geraet):
    """Eigener App-Context, sonst liefert Flask-Login den zuletzt gemerkten Benutzer."""
    with app.app_context():
        return "/login" not in geraet.get("/anmeldungen").headers.get("Location", "")


def test_konto_anlegen_und_anmelden(auth_client):
    text = _sende(auth_client, "neu", name="  Erika   Muster ", rolle="anmeldung", passwort=PASSWORT)
    assert "Konto „Erika Muster“ angelegt" in text
    assert User.query.filter_by(username="Erika Muster").one().rolle == "anmeldung"
    auth_client.post("/logout")
    assert _login(auth_client, "Erika Muster").request.path == "/anmeldungen"


@pytest.mark.parametrize("angaben, meldung", [
    ({"name": " "}, "Benutzernamen eintragen"),
    ({"name": "VORSTAND"}, "gibt es schon"),
    ({"rolle": "chef"}, "Rolle auswählen"),
    ({"passwort": "kurz"}, "mindestens 8 Zeichen"),
])
def test_falsche_angaben_legen_nichts_an_und_bleiben_stehen(auth_client, konto, angaben, meldung):
    vorher = User.query.count()
    text = _sende(auth_client, "neu", **{"name": "neu-hier", "rolle": "anmeldung", "passwort": PASSWORT, **angaben})
    assert meldung in text
    assert User.query.count() == vorher
    assert f'value="{angaben.get("name", "neu-hier")}"' in text
    assert PASSWORT not in text


def test_rolle_aendern(auth_client, konto):
    assert "hat jetzt die Rolle Admin" in _sende(auth_client, f"{konto}/rolle", rolle="admin")
    assert db.session.get(User, konto).rolle == "admin"
    assert "Rolle auswählen" in _sende(auth_client, f"{konto}/rolle", rolle="chef")
    assert db.session.get(User, konto).rolle == "admin"


def test_letzter_aktiver_admin_bleibt(auth_client, konto):
    admin = _admin()
    gesperrt = _konto("frueher", "admin")
    _sende(auth_client, f"{gesperrt}/sperren", gesperrt="1")
    assert "letzte aktive Admin" in _sende(auth_client, f"{admin.id}/rolle", rolle="anmeldung")
    assert "letzte aktive Admin" in _sende(auth_client, f"{admin.id}/sperren", gesperrt="1")
    db.session.refresh(admin)
    assert admin.rolle == "admin" and admin.is_active


def test_admin_kann_sich_selbst_herabstufen_wenn_ein_anderer_bleibt(auth_client):
    admin = _admin()
    _konto("zweite", "admin")
    antwort = auth_client.post(f"/konten/{admin.id}/rolle", data={"rolle": "anmeldung"})
    assert antwort.location == "/"
    assert auth_client.get("/konten").status_code == 302


def test_sperren_wirkt_sofort_auf_allen_geraeten(app, auth_client, konto):
    geraete = [_geraet(app, "vorstand") for _ in range(2)]
    assert all(_angemeldet(app, g) for g in geraete)
    _login(auth_client, _admin().username, "admin")
    assert "gesperrt und auf allen Geräten abgemeldet" in _sende(auth_client, f"{konto}/sperren", gesperrt="1")
    assert not any(_angemeldet(app, g) for g in geraete)
    # Nur mit dem Merker-Cookie, wie nach dem Schließen des Browsers.
    geraete[0].delete_cookie("session")
    assert not _angemeldet(app, geraete[0])


def test_gesperrtes_konto_kommt_erst_nach_dem_entsperren_wieder_hinein(auth_client, konto):
    _sende(auth_client, f"{konto}/sperren", gesperrt="1")
    assert "Gesperrt seit" in auth_client.get("/konten").get_data(as_text=True)
    auth_client.post("/logout")
    assert "Dieses Konto ist gesperrt" in _login(auth_client, "vorstand").get_data(as_text=True)
    assert "ist gesperrt" not in _login(auth_client, "vorstand", "falsch").get_data(as_text=True)
    db.session.get(User, konto).gesperrt_am = None
    db.session.commit()
    assert _login(auth_client, "vorstand").request.path == "/anmeldungen"


def test_entsperren(auth_client, konto):
    _sende(auth_client, f"{konto}/sperren", gesperrt="1")
    assert "kann sich wieder anmelden" in _sende(auth_client, f"{konto}/sperren", gesperrt="0")
    assert db.session.get(User, konto).is_active


def test_neues_passwort_meldet_geraete_ab(app, auth_client, konto):
    geraet = _geraet(app, "vorstand")
    assert _angemeldet(app, geraet)
    _login(auth_client, _admin().username, "admin")
    assert "mindestens 8 Zeichen" in _sende(auth_client, f"{konto}/passwort", passwort="kurz")
    assert _angemeldet(app, geraet)
    text = _sende(auth_client, f"{konto}/passwort", passwort="winter-2028")
    assert "Neues Passwort für „vorstand“" in text and "winter-2028" not in text
    assert not _angemeldet(app, geraet)
    assert db.session.get(User, konto).check_password("winter-2028")


def test_eigenes_passwort_aendern_ohne_sich_abzumelden(app, auth_client):
    admin = _admin()
    assert "Dein Passwort ist geändert" in _sende(auth_client, f"{admin.id}/passwort", passwort=PASSWORT)
    assert _angemeldet(app, auth_client)


def test_unbekanntes_konto(auth_client):
    for pfad in ("rolle", "passwort", "sperren"):
        assert auth_client.post(f"/konten/999/{pfad}").status_code == 404


def test_konten_verlassen_das_archiv(auth_client):
    archiv = Turnier(archiviert_am=datetime(2025, 9, 1))
    db.session.add(archiv)
    db.session.commit()
    with auth_client.session_transaction() as sitzung:
        sitzung["archiv_id"] = archiv.id
    assert auth_client.get("/konten").location == "/konten"
    with auth_client.session_transaction() as sitzung:
        assert "archiv_id" not in sitzung


def test_ohne_anmeldung_meldung_auf_deutsch(client):
    text = client.get("/konten", follow_redirects=True).get_data(as_text=True)
    assert "Bitte melde dich an, um diese Seite zu öffnen." in text and "Please log in" not in text


ENTRYPOINT = Path(__file__).parent.parent / "deploy" / "docker-entrypoint.sh"


@pytest.mark.parametrize("force, erwartet", [("0", ("anmeldung", True, False)), ("1", ("admin", False, True))])
def test_neustart_macht_herabgestuftes_konto_nur_mit_force_zum_admin(tmp_path, force, erwartet):
    """Ohne ADMIN_FORCE darf ein Neustart nicht rückgängig machen, was in der App geändert wurde."""
    skript = re.findall(r"<<'PY'\n(.*?)\nPY\n", ENTRYPOINT.read_text(), re.S)[-1]
    vorher = ("from datetime import datetime\nfrom app import app, db\nfrom tennis.models import User\n"
              "with app.app_context():\n    db.create_all()\n"
              "    u = User(username='chef', rolle='anmeldung', gesperrt_am=datetime.now())\n"
              "    u.set_password('altes-passwort')\n    db.session.add(u)\n    db.session.commit()\n")
    nachher = ("\nwith app.app_context():\n    u = User.query.one()\n"
               "    print('ERGEBNIS', (u.rolle, u.gesperrt_am is not None, u.check_password('aus-der-umgebung')))\n")
    umgebung = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/start.db", "ADMIN_USERNAME": "chef",
                "ADMIN_PASSWORD": "aus-der-umgebung", "ADMIN_FORCE": force}
    lauf = subprocess.run([sys.executable, "-c", vorher + skript + nachher], cwd=ENTRYPOINT.parent.parent,
                          env=umgebung, capture_output=True, text=True, timeout=60)
    assert f"ERGEBNIS {erwartet}" in lauf.stdout, lauf.stdout + lauf.stderr
