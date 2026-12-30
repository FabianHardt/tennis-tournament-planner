"""
Tests für „Plätze für Teilnehmer“ (`court_visibility`): immer, erst beim Aufruf, nie.

Angemeldete sehen immer alle Plätze. Die Anzeigetafel richtet sich nach der Stufe, obwohl sie
unter einem Admin-Konto läuft.
"""
from datetime import datetime, timedelta

import pytest

from tennis.extensions import db as _db
from tennis.models import Match, Setting, SwissMatch, Team
from tests.conftest import plaetze_fuer_teilnehmer

COURT = "Center Court 42"


@pytest.fixture()
def public_client(auth_client, tournament):
    """Nicht angemeldeter Besucher.

    Ein neuer `app.test_client()` reicht dafür nicht: die conftest hält einen App-Context
    über den ganzen Test offen, den Flask pro Request wiederverwendet — Flask-Login liest
    seinen gecachten User dann aus `g` und jeder Client gilt als angemeldet. Erst ein
    echtes Logout setzt den Cache auf anonym zurück.
    """
    auth_client.post("/logout", follow_redirects=True)
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    return auth_client


@pytest.fixture()
def match_with_court(app, tournament):
    """Ein geplantes Gruppenspiel und ein Swiss-Match, beide mit gesetztem Platz."""
    with app.app_context():
        _db.session.add(Match(
            round_no=1,
            division_id=tournament["division_id"],
            team1_id=tournament["teams"]["A1"],
            team2_id=tournament["teams"]["A2"],
            court=COURT,
        ))
        _db.session.add(SwissMatch(
            round_no=1,
            division_id=tournament["division_id"],
            team1_id=tournament["teams"]["A1"],
            team2_id=tournament["teams"]["A2"],
            court=COURT,
        ))
        _db.session.commit()


def _set_public_courts(app, enabled):
    with app.app_context():
        plaetze_fuer_teilnehmer("immer" if enabled else "nie")


PUBLIC_PATHS = ["/schedule", "/schedule/board", "/swiss", "/mein-spielplan?team_id={team_id}"]


@pytest.mark.parametrize("path", PUBLIC_PATHS)
def test_courts_visible_publicly_when_enabled(public_client, app, tournament, match_with_court, path):
    _set_public_courts(app, True)
    rv = public_client.get(path.format(team_id=tournament["teams"]["A1"]))
    assert rv.status_code == 200
    assert COURT in rv.get_data(as_text=True)


@pytest.mark.parametrize("path", PUBLIC_PATHS)
def test_courts_hidden_publicly_when_disabled(public_client, app, tournament, match_with_court, path):
    _set_public_courts(app, False)
    rv = public_client.get(path.format(team_id=tournament["teams"]["A1"]))
    assert rv.status_code == 200
    assert COURT not in rv.get_data(as_text=True)


@pytest.mark.parametrize("path", PUBLIC_PATHS)
def test_courts_still_visible_for_logged_in_users_when_disabled(auth_client, app, tournament, match_with_court, path):
    _set_public_courts(app, False)
    rv = auth_client.get(path.format(team_id=tournament["teams"]["A1"]))
    assert rv.status_code == 200
    assert COURT in rv.get_data(as_text=True)


def _gespeichert():
    eintrag = Setting.query.filter_by(key="court_visibility").first()
    return eintrag and eintrag.value


def test_konfiguration_speichert_die_stufe(auth_client, tournament):
    seite = auth_client.get("/config").get_data(as_text=True)
    assert '<option value="aufruf" selected>' in seite, "Vorgabe für neue Installationen"
    for stufe in ("nie", "immer", "aufruf"):
        auth_client.post("/config", data={"tournament_name": "Test", "court_visibility": stufe})
        assert _gespeichert() == stufe
        assert f'<option value="{stufe}" selected>' in auth_client.get("/config").get_data(as_text=True)


@pytest.mark.parametrize("daten", [{}, {"court_visibility": "quatsch"}])
def test_ohne_gueltige_stufe_bleibt_die_bisherige(auth_client, tournament, daten):
    plaetze_fuer_teilnehmer("nie")
    auth_client.post("/config", data={"tournament_name": "Test", **daten})
    assert _gespeichert() == "nie"


@pytest.fixture()
def spieltag(app, tournament, mittag):
    """Fünf gleichzeitige Partien, eine spätere, eine laufende und eine gespielte."""
    did, t = tournament["division_id"], tournament["teams"]
    with app.app_context():
        def spiel(minuten, platz, runde=1, **felder):
            _db.session.add(Match(round_no=runde, division_id=did, team1_id=t["A1"], team2_id=t["A2"],
                                  start_time=mittag + timedelta(minutes=minuten),
                                  court=f"Court-{platz}", **felder))

        for platz in range(1, 6):
            spiel(30, platz)
        spiel(120, 1, runde=2)
        spiel(-10, 6)
        spiel(-90, 7, satz1score1=6, satz1score2=1,
              satz2score1=6, satz2score2=1)
        _db.session.commit()


def test_anzeigetafel_nennt_plaetze_wenn_oeffentlich(auth_client, spieltag, plaetze_immer):
    html = auth_client.get("/anzeigetafel").get_data(as_text=True)
    assert 'data-slide-type="jetzt"' in html
    assert "Court-1" in html


def test_anzeigetafel_ohne_plaetze_zeigt_naechste_spiele_nach_uhrzeit(auth_client, app, spieltag):
    _set_public_courts(app, False)
    html = auth_client.get("/anzeigetafel").get_data(as_text=True)
    assert "Court-" not in html
    assert 'data-slide-type="ergebnisse"' in html

    slides = [s for s in html.split('<section class="atz-slide"') if 'data-slide-type="jetzt"' in s[:80]]
    assert len(slides) == 4, "Zwei Folien, die nach drei anderen wiederkommen"
    jetzt = "".join(slides[:2])
    assert jetzt.count("in 30 Min") == 5, "Gleichzeitige Partien bleiben zusammen"
    assert jetzt.count('<article class="tafel') == 6, "Dazu das laufende Spiel, aber nicht das spätere"


def test_anzeigetafel_ohne_plaetze_und_ohne_offene_spiele(auth_client, app, tournament):
    _set_public_courts(app, False)
    html = auth_client.get("/anzeigetafel").get_data(as_text=True)
    assert 'data-slide-type="jetzt"' not in html


# --- Jede Ansicht in jeder Stufe ---

GEPLANT, WIRKLICH = "Geplant-7", "Wirklich-3"


@pytest.fixture()
def turniertag(tournament):
    """Je Modus ein wartendes und ein aufgerufenes Spiel, alle mit geplantem Platz."""
    did, t = tournament["division_id"], tournament["teams"]
    jetzt = datetime.now().replace(second=0, microsecond=0)
    aufruf = {"aufgerufen_am": jetzt, "aufruf_platz": WIRKLICH}
    paare = [("A1", "A2", aufruf), ("B1", "B2", {})]
    for a, b, felder in paare:
        gemeinsam = dict(division_id=did, team1_id=t[a], team2_id=t[b], start_time=jetzt, court=GEPLANT, **felder)
        _db.session.add_all([Match(round_no=1, **gemeinsam), SwissMatch(round_no=1, **gemeinsam)])
    for nr, (a, b, felder) in enumerate(paare, start=1):
        _db.session.add(Match(round_no=101, is_ko=True, round_label=f"Halbfinale {nr}", division_id=did,
                              team1_id=t[a], team2_id=t[b], start_time=jetzt, court=GEPLANT, **felder))
    _db.session.commit()
    return {"aufgerufen": _db.session.get(Team, t["A1"]).player1_id,
            "wartend": _db.session.get(Team, t["B1"]).player1_id}


ANSICHTEN = ["/", "/startseite/heute", "/schedule", "/schedule/board", "/swiss", "/ko",
             "/mein-spielplan?player_id={aufgerufen}", "/mein-spielplan?player_id={wartend}"]


@pytest.mark.parametrize("stufe", ["immer", "aufruf", "nie"])
@pytest.mark.parametrize("pfad", ANSICHTEN)
def test_besucher_sehen_je_stufe_das_richtige(public_client, turniertag, pfad, stufe):
    plaetze_fuer_teilnehmer(stufe)
    html = public_client.get(pfad.format(**turniertag)).get_data(as_text=True)
    assert (GEPLANT in html) == (stufe == "immer" and "{aufgerufen}" not in pfad)
    assert (WIRKLICH in html) == (stufe != "nie" and "{wartend}" not in pfad)
    if "{aufgerufen}" not in pfad:
        assert (" ca. " in html or ">ca. " in html) == (stufe != "immer")


@pytest.mark.parametrize("stufe", ["immer", "aufruf", "nie"])
@pytest.mark.parametrize("pfad", ["/schedule", "/swiss", "/ko", "/plaetze"])
def test_turnierleitung_sieht_immer_alles(auth_client, turniertag, pfad, stufe):
    plaetze_fuer_teilnehmer(stufe)
    html = auth_client.get(pfad).get_data(as_text=True)
    assert GEPLANT in html and WIRKLICH in html and "ca. " not in html


@pytest.mark.parametrize("stufe", ["immer", "aufruf", "nie"])
def test_anzeigetafel_je_stufe(auth_client, turniertag, stufe):
    plaetze_fuer_teilnehmer(stufe)
    html = auth_client.get("/anzeigetafel").get_data(as_text=True)
    assert (GEPLANT in html, WIRKLICH in html) == (stufe == "immer", stufe != "nie")
    assert "Jetzt und gleich" in html
    assert ("ca. " in html) == (stufe != "immer")


@pytest.mark.parametrize("stufe", ["immer", "aufruf", "nie"])
def test_kalender_nennt_den_platz_nur_bei_immer(public_client, turniertag, stufe):
    plaetze_fuer_teilnehmer(stufe)
    for wer in turniertag.values():
        text = public_client.get(f"/mein-spielplan.ics?player_id={wer}").get_data(as_text=True)
        assert ("LOCATION" in text) == (stufe == "immer")
        assert ("Die Uhrzeit ist ungefähr" in text) == (stufe != "immer")
