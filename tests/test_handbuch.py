import re
from pathlib import Path

import pytest

from tennis.extensions import db
from tennis.models import User
from tennis.routes import handbuch
from tennis.zugriff import ROLLEN

ROOT = Path(__file__).resolve().parent.parent
HANDBUECHER = {"mkdocs.yml": ROOT / "docs", "mkdocs-spieler.yml": ROOT / "docs_spieler"}
GEHEIM = "Nur für die Turnierleitung"


@pytest.mark.parametrize("konfiguration, quelle", HANDBUECHER.items())
def test_navigation_und_seiten_passen_zusammen(konfiguration, quelle):
    """`zensical build --strict` meldet Menüeinträge ohne Seite nicht."""
    nav = (ROOT / konfiguration).read_text(encoding="utf-8").split("\nnav:\n", 1)[1]
    im_menue = re.findall(r":\s*(\S+\.md)\s*$", nav, flags=re.M)
    seiten = {
        pfad.relative_to(quelle).as_posix()
        for pfad in quelle.rglob("*.md")
        if "entwicklung" not in pfad.relative_to(quelle).parts
    }
    assert len(im_menue) == len(set(im_menue))
    assert set(im_menue) == seiten


@pytest.mark.parametrize("konfiguration", HANDBUECHER)
def test_eigene_stylesheets_sind_vorhanden(konfiguration):
    dateien = re.findall(r"^\s*- (\S+\.css)\s*$", (ROOT / konfiguration).read_text(encoding="utf-8"), flags=re.M)
    assert dateien
    for datei in dateien:
        assert (ROOT / "overrides" / datei).is_file(), datei


def test_spielerhandbuch_verweist_nur_auf_eigene_seiten():
    quelle = HANDBUECHER["mkdocs-spieler.yml"]
    for seite in quelle.rglob("*.md"):
        for ziel in re.findall(r"\]\(([^)#]+)", seite.read_text(encoding="utf-8")):
            pfad = (seite.parent / ziel).resolve()
            assert pfad.is_relative_to(quelle) and pfad.is_file(), f"{seite.name}: {ziel}"


def test_links_ins_spielerhandbuch_haben_ein_ziel():
    texte = [p.read_text(encoding="utf-8") for p in HANDBUECHER["mkdocs.yml"].rglob("*.md")]
    ziele = {z for t in texte for z in re.findall(r"\]\(/handbuch/([^)#]*)", t)}
    assert "" in ziele
    for ziel in ziele - {""}:
        assert (HANDBUECHER["mkdocs-spieler.yml"] / f"{ziel.rstrip('/')}.md").is_file(), ziel


@pytest.fixture()
def gebaut(tmp_path, monkeypatch):
    """Zwei kleine Handbücher, damit die Tests ohne `make docs` laufen."""
    for datei, inhalt in {
        "spieler/index.html": "Für Spieler",
        "spieler/search.json": "Für Spieler",
        "spieler/mein-spielplan/index.html": "Meine Spiele",
        "turnierleitung/index.html": GEHEIM,
        "turnierleitung/search.json": GEHEIM,
        "turnierleitung/sitemap.xml": GEHEIM,
        "turnierleitung/anzeige/index.html": GEHEIM,
        "turnierleitung/konfiguration/index.html": GEHEIM,
        "turnierleitung/assets/bilder/teams.png": GEHEIM,
    }.items():
        pfad = tmp_path / datei
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(inhalt, encoding="utf-8")
    monkeypatch.setattr(handbuch, "_BUILD_DIR", str(tmp_path))
    return tmp_path


GESCHUETZT = ["", "search.json", "sitemap.xml", "konfiguration/", "assets/bilder/teams.png"]


def test_ohne_login_nur_das_spielerhandbuch(client, gebaut):
    assert client.get("/handbuch", follow_redirects=True).text == "Für Spieler"
    assert client.get("/handbuch/search.json").text == "Für Spieler"
    for pfad in GESCHUETZT:
        antwort = client.get(f"/handbuch/turnierleitung/{pfad}")
        assert antwort.status_code == 302 and "/login" in antwort.location, pfad


@pytest.mark.parametrize("pfad", [
    "../turnierleitung/search.json", "%2e%2e/turnierleitung/search.json", "..%2fturnierleitung/search.json",
    "mein-spielplan/../../turnierleitung/search.json", "/turnierleitung/search.json",
    "./turnierleitung/search.json", "..%5cturnierleitung/search.json",
])
def test_kein_umweg_zum_geschuetzten_handbuch(client, gebaut, pfad):
    assert GEHEIM not in client.get(f"/handbuch/{pfad}", follow_redirects=True).text


@pytest.mark.parametrize("rolle", ROLLEN)
def test_jeder_zugang_liest_das_vollstaendige_handbuch(app, client, gebaut, rolle):
    konto = User(username="konto", rolle=rolle)
    konto.set_password("geheim")
    db.session.add(konto)
    db.session.commit()
    client.post("/login", data={"username": "konto", "password": "geheim"})
    for pfad in GESCHUETZT:
        antwort = client.get(f"/handbuch/turnierleitung/{pfad}")
        assert antwort.status_code == 200 and antwort.text == GEHEIM, pfad
    assert client.get("/handbuch/").text == "Für Spieler"


def test_alte_adressen_leiten_um(client, gebaut):
    assert client.get("/handbuch/konfiguration/").location == "/handbuch/turnierleitung/konfiguration/"
    assert client.get("/handbuch/anzeige/").location == "/handbuch/mein-spielplan/"
    assert client.get("/handbuch/mein-spielplan").location == "/handbuch/mein-spielplan/"
    assert client.get("/handbuch/gibt-es-nicht/").status_code == 404


def test_alte_anzeige_adresse_mit_login(auth_client, gebaut):
    assert auth_client.get("/handbuch/anzeige/").location == "/handbuch/turnierleitung/anzeige/"


def test_fuss_fuehrt_zum_passenden_handbuch(auth_client):
    def ziel():
        fuss = auth_client.get("/").text.split('<footer class="fuss">')[1]
        return re.search(r'href="([^"]+)"[^>]*>Handbuch<', fuss).group(1)

    assert ziel() == "/handbuch/turnierleitung/"
    auth_client.post("/logout")
    assert ziel() == "/handbuch/"
