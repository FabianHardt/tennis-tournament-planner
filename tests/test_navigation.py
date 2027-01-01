"""Das öffentliche Menü bleibt kurz.

Neun Einträge, darunter Turnier-Jargon und ein Handbuch für Organisatoren, sind für
Spieler am Handy keine Navigation, sondern eine Wand. Öffentlich bleiben die sechs
Einträge, die jemand ohne Login tatsächlich braucht.
"""
import re
from datetime import datetime, timedelta

import pytest

from tennis import einstellungen
from tennis.extensions import db as _db
from tennis.models import Setting, User

#: Was ein Besucher ohne Login im Menü sehen soll – und sonst nichts.
OEFFENTLICH = [">Start<", ">Mein Spielplan<", ">Spielplan<", ">Endrunde<"]

#: Einträge, die hinter dem Login gehören.
NUR_ANGEMELDET = [">Spieler<", ">Teams<", ">Gruppen<", ">Kategorien<",
                  ">Export<", ">Konfiguration<", ">Handbuch<",
                  # Die Tafel legt die Turnierleitung auf einen grossen Schirm.
                  ">Anzeigetafel<"]


@pytest.fixture()
def anon_client(auth_client, tournament):
    """Abgemeldeter Besucher – siehe tests/test_public_courts.py zur g-Cache-Falle."""
    auth_client.post("/logout", follow_redirects=True)
    return auth_client


def _gliederung(client):
    """Die direkten Einträge und je Gruppe deren Einträge."""
    menue = _menue(client)
    gruppen = {}
    for block in re.findall(r"<details.*?</details>", menue, re.DOTALL):
        name = re.search(r"<summary><span>(.*?)</span>", block).group(1)
        gruppen[name] = re.findall(r"<a [^>]*>(.*?)</a>", block)
    direkt = re.sub(r"<details.*?</details>", "", menue, flags=re.DOTALL)
    return re.findall(r"<a [^>]*>(.*?)</a>", direkt), gruppen


def _einstellen(**werte):
    for key, value in werte.items():
        einstellungen.setze_einstellung(key, value)
    _db.session.commit()


def _menue(client):
    html = client.get("/").get_data(as_text=True)
    treffer = re.search(r'<ul class="nav-menu"[^>]*>(.*?)</nav>', html, re.DOTALL)
    assert treffer, "Das Menü fehlt"
    return treffer.group(1)


def test_oeffentliches_menue_hat_genau_diese_eintraege(app, anon_client):
    menue = _menue(anon_client)
    for eintrag in OEFFENTLICH:
        assert eintrag in menue, f"{eintrag} fehlt im öffentlichen Menü"


def test_verwaltung_bleibt_hinter_dem_login(app, anon_client):
    menue = _menue(anon_client)
    for eintrag in NUR_ANGEMELDET:
        assert eintrag not in menue, f"{eintrag} gehört nicht ins öffentliche Menü"


def test_handbuch_ist_fuer_admins_weiterhin_erreichbar(app, auth_client, tournament):
    assert re.search(r'href="/handbuch/turnierleitung/"[^>]*>Handbuch<', _menue(auth_client))


def test_freizeit_taucht_oeffentlich_nicht_auf(app, anon_client, tournament):
    """Die Freizeitseite verlangt ohnehin ein Login – ein Link dahin führt ins Leere."""
    with anon_client.application.app_context():
        _db.session.add(Setting(key="freizeit_enabled", value="true"))
        _db.session.commit()
    assert "🎉 Freizeit" not in _menue(anon_client)


def test_kein_turnier_jargon_im_oeffentlichen_menue(app, anon_client):
    menue = _menue(anon_client)
    for jargon in ("Round Robin", ">🏆 KO<", "Swiss<"):
        assert jargon not in menue, f"{jargon} sagt Teilnehmern nichts"


def test_kategorie_leiste_ist_beschriftet(app, anon_client, tournament):
    """Ohne Beschriftung ist unklar, wozu die Leiste da ist."""
    html = anon_client.get("/schedule").get_data(as_text=True)
    assert "Kategorie:" in html


def test_ergebnisse_heissen_kampflos_statt_walkover(app, tournament):
    """"Walkover" ist Turniersprache; auf dem Zettel steht "kampflos"."""
    from tennis.anzeige import texte

    class Partie:
        result_type = "walkover_team1"
        satz1score1 = satz1score2 = None
        satz2score1 = satz2score2 = None
        satz3score1 = satz3score2 = None

    assert texte.format_score(Partie()) == "kampflos"


def test_spielplan_im_menue_oeffnet_den_plan_nach_zeit(app, anon_client):
    """„Wann spielt wer?“ ist die häufigste Frage; die Gruppen sind einen Klick entfernt."""
    assert re.search(r'href="/schedule"[^>]*>Spielplan<', _menue(anon_client))


def test_beide_ansichten_bleiben_gegenseitig_erreichbar(app, anon_client):
    for pfad in ("/schedule", "/schedule/board"):
        html = anon_client.get(pfad).get_data(as_text=True)
        umschalter = html[html.index('class="umschalter"'):].split("</nav>")[0]
        assert 'href="/schedule"' in umschalter and 'href="/schedule/board"' in umschalter
        assert f'href="{pfad}" aria-current="page"' in umschalter


def test_admins_sehen_wenige_direkte_eintraege_und_drei_gruppen(app, auth_client, tournament):
    gestern = datetime.now() - timedelta(days=1)
    _einstellen(registration_deadline=f"{gestern:%Y-%m-%dT%H:%M}", swiss_enabled="false")
    direkt, gruppen = _gliederung(auth_client)
    assert direkt == ["Start", "Spielplan", "Endrunde", "Plätze"]
    assert gruppen == {
        "Teilnehmer": ["Anmeldungen", "Spieler", "Teams", "Vereine", "Gruppen", "Verfügbarkeiten"],
        "Verwaltung": ["Kategorien", "Konfiguration", "Turniere", "Konten", "Spiele verschieben", "Änderungen", "Durchsage", "Export", "Anzeigetafel"],
        "admin": ["Mein Spielplan", "Handbuch"],
    }
    _einstellen(swiss_enabled="true", freizeit_enabled="true")
    assert _gliederung(auth_client)[0] == [
        "Start", "Spielplan", "Endrunde", "Schweizer System", "Plätze", "Freizeit"]


@pytest.mark.parametrize("frist, beginn, direkt", [
    (1, None, True),
    (-1, None, False),
    (-1, 5, False),
    (1, -1, True),
    (None, 1, True),
    (None, 0, False),
    (None, -1, False),
    (None, None, True),
])
def test_anmeldungen_stehen_waehrend_der_anmeldephase_neben_start(
        app, auth_client, tournament, frist, beginn, direkt):
    def tag(abstand, muster):
        return "" if abstand is None else (datetime.now() + timedelta(days=abstand)).strftime(muster)

    _einstellen(registration_deadline=tag(frist, "%Y-%m-%dT%H:%M"),
                tournament_start_date=tag(beginn, "%Y-%m-%d"))
    oben, gruppen = _gliederung(auth_client)
    assert (oben[1] == "Anmeldungen") is direkt
    assert ("Anmeldungen" in gruppen["Teilnehmer"]) is not direkt


def test_gruppe_der_aktuellen_seite_ist_markiert(app, auth_client, tournament):
    html = auth_client.get("/teams").get_data(as_text=True)
    markiert = re.findall(r"<details[^>]*data-aktuell[^>]*>\s*<summary><span>(.*?)</span>", html)
    assert markiert == ["Teilnehmer"]
    assert "data-aktuell" not in _menue(auth_client)


def test_besucher_und_anmeldezugang_behalten_ihr_menue(app, anon_client):
    assert _gliederung(anon_client)[1] == {}
    konto = User(username="vorstand", rolle="anmeldung")
    konto.set_password("geheim")
    _db.session.add(konto)
    _db.session.commit()
    anon_client.post("/login", data={"username": "vorstand", "password": "geheim"})
    direkt, gruppen = _gliederung(anon_client)
    assert gruppen == {}
    assert direkt[:2] == ["Start", "Mein Spielplan"] and direkt[-1] == "Anmeldungen"
    assert "Abmelden" in _menue(anon_client)


def _anmelden(client, rolle):
    konto = User(username=rolle, rolle=rolle)
    konto.set_password("geheim")
    _db.session.add(konto)
    _db.session.commit()
    client.post("/login", data={"username": rolle, "password": "geheim"})


def test_menue_je_rolle(app, anon_client):
    _einstellen(swiss_enabled="false")
    _anmelden(anon_client, "turnierleitung")
    assert _gliederung(anon_client)[1]["Verwaltung"] == ["Kategorien", "Spiele verschieben", "Änderungen", "Durchsage", "Export", "Anzeigetafel"]
    anon_client.post("/logout")
    _anmelden(anon_client, "spielbetrieb")
    assert _gliederung(anon_client) == (["Start", "Plätze", "Mein Spielplan", "Spielplan", "Endrunde"], {})
    anon_client.post("/logout")
    _anmelden(anon_client, "anzeige")
    assert _gliederung(anon_client) == (["Start", "Mein Spielplan", "Spielplan", "Endrunde", "Anzeigetafel"], {})
