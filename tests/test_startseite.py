"""Die Startseite beantwortet „Was ist jetzt los?" statt Zähler zu zeigen.

Vorher war sie ein Admin-Dashboard: Spieler-, Team- und Match-Zähler plus
Kategorie-Karten. Wer ohne Login herkam – und das sind die Spieler –, fand nichts über
heute, jetzt oder das eigene nächste Spiel.
"""
import pathlib
import re
from datetime import datetime, timedelta

from tennis import kennzahlen
from tennis.extensions import db as _db
from tennis.models import Division, Match, Setting, Team
from tennis.routes.schedule import MEIN_SPIELER_COOKIE


def _spiel(div_id, t1, t2, start, court="Platz 1", score=None, erfasst=None):
    m = Match(round_no=1, division_id=div_id, is_ko=False, team1_id=t1, team2_id=t2,
              start_time=start, court=court, round_label="Gruppe A, Runde 1")
    if score:
        m.satz1score1, m.satz1score2 = score
        m.satz2score1, m.satz2score2 = score
        m.result_entered_at = erfasst or start
    _db.session.add(m)
    return m


# --- Grundgerüst -------------------------------------------------------------

def test_leere_startseite_faellt_nicht_um(app, client, tournament):
    rv = client.get("/")
    assert rv.status_code == 200
    assert "Es steht noch kein Spielplan" in rv.get_data(as_text=True)


def test_kategorie_leiste_ist_auf_der_startseite_aus(app, client, tournament):
    """Die Seite gilt über alle Kategorien – eine Auswahl oben wäre irreführend."""
    html = client.get("/").get_data(as_text=True)
    assert 'id="division-tab-strip"' not in html
    # Auf anderen Seiten bleibt sie stehen.
    assert 'id="division-tab-strip"' in client.get("/schedule").get_data(as_text=True)


def test_statuszeile_nennt_tag_und_fortschritt(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt.replace(hour=0, minute=0), score=(6, 1))
        _spiel(did, teams["A3"], teams["A4"], jetzt.replace(hour=23, minute=59))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "1 von 2 Spielen gespielt" in html
    assert "Tag 1 von 1" in html


# --- Der Heute-Block ---------------------------------------------------------

def test_laufende_und_kommende_spiele_stehen_getrennt(app, client, tournament):
    jetzt = datetime.now()
    # rund um Mitternacht lägen die Spiele sonst auf einem anderen Tag
    vorhin = max(jetzt - timedelta(minutes=20), jetzt.replace(hour=0, minute=0, second=0, microsecond=0))
    gleich = min(jetzt + timedelta(minutes=40), jetzt.replace(hour=23, minute=59, second=59))
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], vorhin, "Platz 1")
        _spiel(did, teams["A3"], teams["A4"], gleich, "Platz 2")
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Jetzt auf den Plätzen" in html
    assert "Als Nächstes" in html
    assert "Alpha" in html and "Charlie" in html


def test_ruhetag_sagt_wann_es_weitergeht(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(days=2))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Heute wird nicht gespielt" in html


def test_ticker_zeigt_frisch_eingetragene_ergebnisse(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt - timedelta(hours=1),
               score=(6, 2), erfasst=jetzt - timedelta(minutes=3))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Gerade eingetragen" in html
    assert "vor 3 Min" in html


def test_partial_route_liefert_nur_den_block(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt - timedelta(minutes=20))
        _db.session.commit()

    rv = client.get("/startseite/heute")
    assert rv.status_code == 200
    html = rv.get_data(as_text=True)
    assert "Jetzt auf den Plätzen" in html
    assert "<html" not in html.lower(), "Das Partial darf keine ganze Seite sein"


def test_platzangaben_folgen_dem_schalter(app, client, tournament):
    client.post("/logout", follow_redirects=True)  # siehe tests/test_public_courts.py
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(hours=1), "Center 42")
        _db.session.add(Setting(key="court_visibility", value="nie"))
        _db.session.commit()

    assert "Center 42" not in client.get("/").get_data(as_text=True)


# --- Mein nächstes Spiel -----------------------------------------------------

def test_ohne_merkung_erscheint_das_namensfeld(app, client, tournament):
    html = client.get("/").get_data(as_text=True)
    assert "Wie heißt du?" in html


def test_mit_merkung_erscheint_das_eigene_naechste_spiel(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(hours=2), "Platz 5")
        _db.session.commit()

    client.set_cookie(MEIN_SPIELER_COOKIE, str(pid), domain="localhost")
    html = client.get("/").get_data(as_text=True)
    assert "Dein nächstes Spiel" in html
    assert "Wie heißt du?" not in html, "Wer schon gewählt hat, braucht das Feld nicht"


def test_ohne_weiteres_spiel_wird_der_name_trotzdem_begruesst(app, client, tournament):
    with app.app_context():
        pid = _db.session.get(Team, tournament["teams"]["A1"]).player1_id
    client.set_cookie(MEIN_SPIELER_COOKIE, str(pid), domain="localhost")

    html = client.get("/").get_data(as_text=True)
    assert "kein weiteres Spiel" in html


# --- Termine -----------------------------------------------------------------

def test_termine_werden_aus_der_konfiguration_gelesen(app, tournament):
    with app.app_context():
        _db.session.add(Setting(key="startseite_termine",
                                value="16.08. 18:00 | Siegerehrung & Grillen\n"
                                      "13.08. | Auslosung"))
        _db.session.add(Setting(key="tournament_start_date", value="2026-08-13"))
        _db.session.commit()
        liste = kennzahlen.termine(jetzt=datetime(2026, 8, 14, 12, 0))

    assert [t["text"] for t in liste] == ["Auslosung", "Siegerehrung & Grillen"]
    assert liste[0]["datum"] == "13.08." and liste[0]["uhrzeit"] == ""
    assert liste[1]["uhrzeit"] == "18:00"
    assert liste[0]["vorbei"] is True, "Der 13.08. liegt vor dem 14.08."
    assert liste[1]["vorbei"] is False


def test_kaputte_terminzeile_bleibt_als_text_stehen(app, tournament):
    """Lieber ein Termin ohne Uhrzeit als ein verschluckter Hinweis."""
    with app.app_context():
        _db.session.add(Setting(key="startseite_termine", value="Grillen am Abend"))
        _db.session.commit()
        liste = kennzahlen.termine()

    assert liste[0]["text"] == "Grillen am Abend"
    assert liste[0]["zeitpunkt"] is None


def test_finaltermine_der_kategorien_kommen_dazu(app, tournament):
    with app.app_context():
        div = _db.session.get(Division, tournament["division_id"])
        div.finale_start = datetime(2026, 8, 16, 15, 0)
        _db.session.commit()
        liste = kennzahlen.termine(jetzt=datetime(2026, 8, 14, 12, 0))

    assert any(t["text"] == "Finale Test" and t["uhrzeit"] == "15:00" for t in liste)


def test_termine_werden_maskiert_ausgegeben(app, client, tournament):
    """Anders als der Willkommenstext ist das Feld nicht als HTML gedacht."""
    with app.app_context():
        _db.session.add(Setting(key="startseite_termine",
                                value="16.08. 18:00 | <b>Fett</b> & frei"))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "&lt;b&gt;Fett&lt;/b&gt;" in html
    assert "<b>Fett</b>" not in html


def test_leere_terminliste_blendet_den_block_aus(app, client, tournament):
    assert "📅 Termine" not in client.get("/").get_data(as_text=True)


# --- Zahlen ------------------------------------------------------------------

def test_kennzahlen_erscheinen_auf_der_startseite(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt - timedelta(hours=1), score=(6, 1))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Zahlen zum Turnier" in html
    assert "Spiele gespielt" in html


def test_startseite_bleibt_fuer_admins_erreichbar(app, auth_client, tournament):
    assert auth_client.get("/").status_code == 200


def test_nach_dem_turnier_wird_nicht_von_einem_naechsten_tag_geredet(app, client, tournament):
    """Der nächstliegende Spieltag kann auch hinter uns liegen."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], datetime.now() - timedelta(days=3),
               score=(6, 1))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert "Das Turnier ist gespielt" in html
    assert "nächste Spieltag ist" not in html


# --- Handyansicht -------------------------------------------------------------

def test_kategorie_karten_koennen_schmaler_als_300px_werden(app, client, tournament):
    """Auf einem 360-px-Handy bleiben nach Container und Innenabstand rund 300 px –
    eine feste Mindestbreite von 300 px schneidet die Karte rechts ab."""
    css = (pathlib.Path(__file__).resolve().parents[1] / "tennis" / "static" / "styles.css"
           ).read_text(encoding="utf-8")
    assert "minmax(min(300px, 100%), 1fr)" in css
    assert "minmax(300px, 1fr)" not in css


def test_keine_feste_mindestbreite_ohne_min_in_rastern(app, client, tournament):
    """Gilt für jedes auto-fit-Raster: ohne min() reisst es auf schmalen Geräten aus."""
    wurzel = pathlib.Path(__file__).resolve().parents[1] / "tennis"
    quellen = [wurzel / "static" / "styles.css"] + list((wurzel / "templates").glob("*.html"))
    for datei in quellen:
        text = datei.read_text(encoding="utf-8")
        # Kommentare erst raus – sie erklaeren die Falle und nennen sie dabei.
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        for treffer in re.findall(r"minmax\(([^)]*(?:\([^)]*\))?[^)]*)\)", text):
            if treffer.strip().startswith(("min(", "0", "auto")):
                continue
            assert False, f"{datei.name}: minmax({treffer}) ohne min() – bricht am Handy"


def test_teamnamen_der_top3_werden_umgebrochen_statt_abgeschnitten(app, client, tournament):
    """Drei Namen passen auf Kartenbreite nie in eine Zeile; mit Ellipse bliebe
    von der Paarung ein Wortanfang übrig."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        # Die Top-3-Liste erscheint erst, wenn die Kategorie Gruppenspiele hat.
        _spiel(did, teams["A1"], teams["A2"], datetime.now() - timedelta(hours=1),
               score=(6, 1))
        _db.session.commit()

    html = client.get("/").get_data(as_text=True)
    assert 'class="kat-top3-name"' in html
    css = (pathlib.Path(__file__).resolve().parents[1] / "tennis" / "static" / "styles.css"
           ).read_text(encoding="utf-8")
    block = css[css.index(".kat-top3-name"):css.index(".kat-top3-name") + 300]
    assert "overflow-wrap: anywhere" in block
    assert "text-overflow: ellipsis" not in block
