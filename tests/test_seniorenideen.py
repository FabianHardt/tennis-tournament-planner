"""Mein Spielplan als Sätze, Namenssuche, große Schrift, kurze Startseite, Aushang."""
import re
from datetime import datetime, timedelta

import pytest

from tennis.anzeige import texte
from tennis.extensions import db as _db
from tennis.models import Match, Setting, Team


def _text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _spiel(tournament, gegner, label, start, **felder):
    m = Match(round_no=1, round_label=label, division_id=tournament["division_id"],
              team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"][gegner],
              start_time=start, **felder)
    _db.session.add(m)
    _db.session.commit()
    return m


@pytest.fixture()
def spielerin(tournament):
    return _db.session.get(Team, tournament["teams"]["A1"]).player1_id


def _mein_spielplan(client, spielerin):
    return _text(client.get(f"/mein-spielplan?player_id={spielerin}").get_data(as_text=True))


def test_wann_und_wo_ist_ein_lesbarer_satz():
    zeit = datetime(2026, 8, 15, 10, 15)
    assert texte.wann_und_wo(zeit, "Platz 2") == "Samstag, 15.08., 10:15 Uhr, Platz 2"
    assert texte.wann_und_wo(zeit, None) == "Samstag, 15.08., 10:15 Uhr"
    assert texte.wann_und_wo(None, None) == "Termin steht noch nicht fest"
    assert texte.wann_und_wo(None, "Platz 2") == "Termin steht noch nicht fest, Platz 2"


def test_erst_kommende_dann_gespielte_spiele(auth_client, tournament, spielerin):
    jetzt = datetime.now()
    _spiel(tournament, "A2", "Runde-Alt", jetzt - timedelta(days=2), satz1score1=6, satz1score2=1)
    _spiel(tournament, "A3", "Runde-Neu", jetzt - timedelta(days=1), satz1score1=2, satz1score2=6)
    _spiel(tournament, "A4", "Runde-Spaeter", jetzt + timedelta(days=2), court="Platz 3")
    _spiel(tournament, "B1", "Runde-Gleich", jetzt + timedelta(days=1), court="Platz 2")

    text = _mein_spielplan(auth_client, spielerin)
    stellen = [text.index(s) for s in ("Runde-Gleich", "Danach", "Runde-Spaeter",
                                       "Gespielte Spiele", "Runde-Neu", "Runde-Alt")]
    assert stellen == sorted(stellen), text
    assert text.count("Runde-Gleich") == 1, "Das nächste Spiel steht schon in der Karte"
    assert "1 Sieg · 1 Niederlage" in text


def test_ein_spiel_ist_ein_satz(auth_client, tournament, spielerin):
    start = datetime.now() + timedelta(days=3)
    _spiel(tournament, "A2", "Runde 1", start - timedelta(days=1))
    spaeter = _spiel(tournament, "A3", "Runde 2", start, court="Platz 2")
    gegner = texte.team_display_name(spaeter.team2, spaeter.division)

    text = _mein_spielplan(auth_client, spielerin)
    assert f"{texte.wann_und_wo(start, 'Platz 2')} – gegen {gegner}" in text


def test_vergessenes_ergebnis_wird_benannt(auth_client, tournament, spielerin):
    _spiel(tournament, "A2", "Runde 1", datetime.now() - timedelta(days=1))
    _spiel(tournament, "A3", "Runde 2", datetime.now() + timedelta(days=1))
    assert "Ergebnis noch nicht eingetragen" in _mein_spielplan(auth_client, spielerin)


@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan"])
def test_namenssuche_mit_auswahl_als_rueckfallebene(auth_client, tournament, pfad):
    html = auth_client.get(pfad).get_data(as_text=True)
    assert "namenssuche.js" in html
    assert 'name="player_id"' in html, "Ohne JavaScript muss die Auswahl funktionieren"


@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan", "/schedule", "/schedule/board",
                                  "/ko", "/impressum", "/datenschutz"])
def test_schalter_grosse_schrift_auf_jeder_seite(auth_client, tournament, pfad):
    assert 'id="schrift-schalter"' in auth_client.get(pfad).get_data(as_text=True)


def test_anzeigetafel_ohne_schriftschalter(auth_client, tournament):
    assert 'id="schrift-schalter"' not in auth_client.get("/anzeigetafel").get_data(as_text=True)


def test_turnierzahlen_sind_eingeklappt(auth_client, tournament):
    _spiel(tournament, "A2", "Runde 1", datetime.now(), satz1score1=6, satz1score2=1)
    html = auth_client.get("/").get_data(as_text=True)
    assert re.search(r"<details[^>]*>\s*<summary[^>]*>[^<]*Zahlen zum Turnier", html)


def test_endrunde_nennt_uhrzeit_und_platz(auth_client, tournament):
    start = datetime.now() + timedelta(days=1)
    for runde, label, a, b, platz in ((101, "Halbfinale 1", "A1", "B2", "Platz 5"),
                                      (201, "Platzierung 1", "A3", "B3", "Platz 6")):
        _db.session.add(Match(round_no=runde, round_label=label, is_ko=runde < 200,
                              division_id=tournament["division_id"], start_time=start, court=platz,
                              team1_id=tournament["teams"][a], team2_id=tournament["teams"][b]))
    _db.session.commit()
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    auth_client.post("/logout")
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]

    def endrunde(sichtbar):
        eintrag = Setting.query.filter_by(key="court_visibility").first()
        if eintrag:
            eintrag.value = sichtbar
        else:
            _db.session.add(Setting(key="court_visibility", value=sichtbar))
        _db.session.commit()
        return _text(auth_client.get("/ko").get_data(as_text=True))

    offen = endrunde("immer")
    assert texte.kurz_wann_und_wo(start, "Platz 5") in offen
    assert texte.kurz_wann_und_wo(start, "Platz 6") in offen
    verdeckt = endrunde("nie")
    assert texte.kurz_wann_und_wo(start, ca="ca. ") in verdeckt
    assert "Platz 5" not in verdeckt.replace("Platz 5–8", "") and "Platz 6" not in verdeckt


def test_aushang_ist_eine_seite_mit_adresse(auth_client, tournament):
    from tennis.export.aushang_pdf import render_aushang_pdf

    antwort = auth_client.get("/export/aushang.pdf")
    assert antwort.status_code == 200
    assert antwort.mimetype == "application/pdf"
    assert antwort.data.startswith(b"%PDF-")

    kurz = render_aushang_pdf("TC Cup", "https://example.org/mein-spielplan").read()
    lang = render_aushang_pdf("Sehr langer Turniername " * 6,
                              "https://turnier.ein-sehr-langer-vereinsname.example.org/mein-spielplan").read()
    for pdf in (kurz, lang):
        assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
