"""Die zusätzlichen Slides der Anzeigetafel.

Die Tafel konnte bisher nur Tabellen und Ergebnisse. Was Wartende in der Halle
tatsächlich fragen – „wann bin ich dran?" – stand nirgends.

Auswahl und Reihenfolge prüft tests/test_tafel.py.
"""
from datetime import datetime, timedelta

import pytest

from tennis.extensions import db as _db
from tennis.models import Division, Match, Setting, Team


def _spiel(div_id, t1, t2, start, court="Platz 1", score=None, is_ko=False, label=None):
    m = Match(round_no=102 if is_ko else 1, division_id=div_id, is_ko=is_ko,
              team1_id=t1, team2_id=t2, start_time=start, court=court,
              round_label=label or ("Finale" if is_ko else "Gruppe A, Runde 1"))
    if score:
        m.satz1score1, m.satz1score2 = score
        m.satz2score1, m.satz2score2 = score
        m.result_entered_at = start
    _db.session.add(m)
    return m


def _tafel(client):
    rv = client.get("/anzeigetafel")
    assert rv.status_code == 200
    return rv.get_data(as_text=True)


@pytest.mark.usefixtures("plaetze_immer")
def test_jetzt_und_gleich_nennt_laufende_und_naechste_spiele(app, client, tournament, mittag):
    jetzt = mittag
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(minutes=25), "Platz 1")
        _spiel(did, teams["A3"], teams["A4"], jetzt + timedelta(minutes=95), "Platz 1")
        _spiel(did, teams["B1"], teams["B2"], jetzt - timedelta(minutes=10), "Platz 2")
        _db.session.commit()

    html = _tafel(client)
    assert "Jetzt und gleich" in html
    assert "in 25 Min" in html, "Die Restzeit bis zum Anspiel fehlt"
    assert "läuft" in html


def test_zahlen_slide_erscheint_sobald_es_ergebnisse_gibt(app, client, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], datetime.now() - timedelta(hours=1),
               score=(6, 1))
        _db.session.commit()

    html = _tafel(client)
    assert 'data-slide-type="zahlen"' in html
    assert "Zahlen zum Turnier" in html


def test_ohne_ergebnisse_gibt_es_keinen_zahlen_slide(app, client, tournament):
    assert 'data-slide-type="zahlen"' not in _tafel(client)


def test_sieger_slide_erst_wenn_platz_eins_feststeht(app, client, tournament):
    """Ein vorläufiger Rang gehört nicht auf einen Beamer, den alle sehen."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        # Nur ein Spiel um Platz 3 – Platz 1 ist damit noch offen.
        _spiel(did, teams["A2"], teams["B2"], datetime.now() - timedelta(hours=2),
               score=(6, 2), is_ko=True, label="Spiel um Platz 3")
        _db.session.commit()

    assert 'data-slide-type="sieger"' not in _tafel(client)

    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["B1"], datetime.now() - timedelta(hours=1),
               score=(6, 3), is_ko=True, label="Finale")
        _db.session.commit()

    html = _tafel(client)
    assert 'data-slide-type="sieger"' in html
    sieger = html[html.index('data-slide-type="sieger"'):]
    assert "1." in sieger and "Alpha" in sieger


def test_termine_slide_zeigt_nur_was_noch_kommt(app, client, tournament):
    gestern, morgen = (datetime.now() + timedelta(days=tage) for tage in (-1, 1))
    with app.app_context():
        _db.session.add(Setting(
            key="startseite_termine",
            value=f"{gestern:%d.%m.%Y %H:%M} | Laengst vorbei\n{morgen:%d.%m.%Y %H:%M} | Siegerehrung"))
        _db.session.commit()

    html = _tafel(client)
    assert 'data-slide-type="termine"' in html
    assert "Siegerehrung" in html
    assert "Laengst vorbei" not in html, "Vergangene Termine gehören nicht auf die Tafel"


def test_kopfzeile_verweist_auf_den_eigenen_spielplan(app, client, tournament):
    assert "/mein-spielplan" in _tafel(client)


def test_bestehende_marker_bleiben_erhalten(app, client, tournament):
    """Sicherheitsnetz: die Refresh-Mechanik hängt an diesen Namen."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], datetime.now() - timedelta(hours=1),
               score=(6, 1))
        _db.session.commit()

    html = _tafel(client)
    for marker in ('data-slide-type="ergebnisse"', "data-rund", "refreshSlides", "REFRESH_MS"):
        assert marker in html, f"{marker} fehlt – die Tafel-Mechanik hängt daran"
    assert "location.reload" not in html


def test_leere_tafel_bleibt_die_leere_tafel(app, auth_client):
    """Ohne jede Kategorie: die Tafel sagt das, statt leer zu bleiben.

    Bewusst ohne die `tournament`-Fixture – die legt schon Gruppen mit Teams an und
    damit Tabellen-Slides. `auth_client`, weil die Tafel hinter dem Login liegt.
    """
    assert "Noch keine Daten vorhanden." in _tafel(auth_client)


def test_ohne_termine_und_ohne_spieltag_faellt_der_termin_slide_weg(app, client, tournament):
    """Nach dem Turnier stünde sonst ein Zeitfenster da, in dem nichts stattfindet."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _db.session.add_all([
            Setting(key="tournament_daily_start_time", value="09:00"),
            Setting(key="tournament_daily_end_time", value="18:00"),
        ])
        _spiel(did, teams["A1"], teams["A2"], datetime.now() - timedelta(days=3),
               score=(6, 1))
        _db.session.commit()

    assert 'data-slide-type="termine"' not in _tafel(client)


# --- Zugang und der Weg aufs Handy -------------------------------------------

def test_tafel_ist_der_turnierleitung_vorbehalten(app, client, tournament):
    """Sie gehört auf den großen Schirm; Teilnehmer haben passendere Seiten."""
    client.post("/logout", follow_redirects=True)
    rv = client.get("/anzeigetafel")
    assert rv.status_code == 302
    assert "/login" in rv.headers["Location"] or "mein-spielplan" in rv.headers["Location"]


def test_nicht_admin_wird_auf_den_eigenen_spielplan_geschickt(app, auth_client, tournament):
    from tennis.extensions import db as _db
    from tennis.models import User

    with auth_client.application.app_context():
        helfer = User(username="helfer", rolle="anmeldung")
        helfer.set_password("helfer")
        _db.session.add(helfer)
        _db.session.commit()
    auth_client.post("/logout", follow_redirects=True)
    auth_client.post("/login", data={"username": "helfer", "password": "helfer"})

    rv = auth_client.get("/anzeigetafel")
    assert rv.status_code == 302
    assert "mein-spielplan" in rv.headers["Location"]


def test_qr_code_fuehrt_auf_den_eigenen_spielplan(app, auth_client, tournament):
    """Vom Fernseher aufs Handy: abscannen statt abtippen."""
    html = _tafel(auth_client)
    assert "<svg" in html and "QR-Code zu" in html
    assert "/mein-spielplan" in html


def test_am_handy_steht_ein_hinweis_statt_der_tafel(app, auth_client, tournament):
    """Die Tafel ist fuer den Beamer gebaut und am Handy unbedienbar."""
    html = _tafel(auth_client)
    assert "atz-nur-grosser-schirm" in html
    assert "am Handy nicht zu" in html
