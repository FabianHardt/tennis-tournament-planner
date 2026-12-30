"""Was ein öffentliches Repository voraussetzt: kein bekannter Schlüssel im Betrieb, Betreiber aus der Umgebung."""
import re
from pathlib import Path

import pytest

import tennis
from tennis import create_app

WURZEL = Path(__file__).parent.parent
BETREIBER = {"BETREIBER_NAME": "Erika <Muster>", "BETREIBER_STRASSE": "Musterstr. 1", "BETREIBER_ORT": "12345 Musterstadt",
             "BETREIBER_EMAIL": "info@example.org", "BETREIBER_TELEFON": "01234 5678"}
SPEICHER = {"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"}


@pytest.mark.parametrize("schluessel", [None, "", *sorted(tennis.OEFFENTLICHE_SCHLUESSEL)])
def test_im_betrieb_nur_mit_eigenem_schluessel(monkeypatch, schluessel):
    monkeypatch.setenv("FLASK_DEBUG", "false")
    if schluessel is None:
        monkeypatch.delenv("SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("SECRET_KEY", schluessel)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(SPEICHER)
    monkeypatch.setenv("SECRET_KEY", "ein eigener Wert")
    assert create_app(SPEICHER).config["SECRET_KEY"] == "ein eigener Wert"


def test_beispielwerte_im_repo_sind_gesperrt():
    gefunden = set()
    for datei in (".env.example", "docker-compose.yml", "deploy/.env.example", "deploy/.env.deploy.example"):
        gefunden |= set(re.findall(r'SECRET_KEY="?([\w-]+)', (WURZEL / datei).read_text(encoding="utf-8")))
    assert gefunden and gefunden <= tennis.OEFFENTLICHE_SCHLUESSEL


@pytest.mark.parametrize("seite", ["/impressum", "/datenschutz"])
def test_betreiber_kommt_aus_der_umgebung(client, app, monkeypatch, seite):
    html = client.get(seite).get_data(as_text=True)
    assert "Die Angaben zum Betreiber fehlen noch." in html
    for name, wert in BETREIBER.items():
        monkeypatch.setenv(name, wert)
    monkeypatch.setitem(app.config, "BETREIBER", create_app(SPEICHER).config["BETREIBER"])
    html = client.get(seite).get_data(as_text=True)
    assert "Erika &lt;Muster&gt;<br>Musterstr. 1<br>12345 Musterstadt" in html and "mailto:info@example.org" in html
    assert ("01234 5678" in html) == (seite == "/impressum") and "fehlen noch" not in html


def test_deploy_uebergibt_alle_angaben_zum_betreiber():
    for datei in ("scripts/deploy.sh", "deploy/docker-compose.prod.yml", "deploy/docker-compose.yml",
                  "deploy/.env.deploy.example", "deploy/.env.example", ".env.example"):
        text = (WURZEL / datei).read_text(encoding="utf-8")
        assert [n for n in BETREIBER if n not in text] == [], datei
