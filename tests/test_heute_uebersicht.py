"""`uebersicht.heute_uebersicht()` – die gemeinsame Datenquelle für Startseite und Tafel.

Beide sollen dasselbe zeigen. Vorher hing die Auswahl des Spieltags in `anzeigetafel()`
fest, die Startseite hätte sie nachbauen müssen und wäre über kurz oder lang
auseinandergelaufen.
"""
from datetime import datetime, timedelta

import pytest

from tennis.anzeige import texte, uebersicht
from tennis.extensions import db as _db
from tennis.models import Match

pytestmark = pytest.mark.usefixtures("plaetze_immer")


def _spiel(division_id, t1, t2, start_time, court="Platz 1", score=None,
           round_no=1, erfasst=None):
    m = Match(round_no=round_no, division_id=division_id, is_ko=False,
              team1_id=t1, team2_id=t2, start_time=start_time, court=court,
              round_label=f"Gruppe A, Runde {round_no}")
    if score:
        m.satz1score1, m.satz1score2 = score
        m.result_entered_at = erfasst or start_time
    _db.session.add(m)
    return m


def test_laufend_kommend_erledigt_werden_getrennt(app, tournament):
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt - timedelta(minutes=30), "Platz 1")
        _spiel(did, teams["A3"], teams["A4"], jetzt + timedelta(minutes=30), "Platz 2")
        _spiel(did, teams["B1"], teams["B2"], jetzt - timedelta(hours=2), "Platz 3",
               score=(6, 3))
        _db.session.commit()

        daten = uebersicht.heute_uebersicht(jetzt=jetzt)

    assert len(daten["laufend"]) == 1, "Angepfiffen, aber ohne Ergebnis = läuft"
    assert len(daten["kommend"]) == 1
    assert len(daten["erledigt"]) == 1
    assert daten["laufend"][0]["court"] == "Platz 1"
    assert daten["kommend"][0]["court"] == "Platz 2"


def test_ohne_spiele_heute_springt_der_naechstliegende_tag_ein(app, tournament):
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    vorgestern = jetzt - timedelta(days=2)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], vorgestern, score=(6, 1))
        _db.session.commit()

        daten = uebersicht.heute_uebersicht(jetzt=jetzt)

    assert daten["anzeigetag"] == vorgestern.date()
    assert daten["ist_heute"] is False, "Die Seite muss sagen können, dass sie nicht heute zeigt"
    assert len(daten["zeilen"]) == 1


def test_ohne_jeden_spielplan_bleibt_alles_leer(app, tournament):
    with app.app_context():
        daten = uebersicht.heute_uebersicht(jetzt=datetime.now())
    assert daten["anzeigetag"] is None
    assert daten["zeilen"] == [] and daten["spieltage"] == []


def test_ticker_sortiert_nach_erfassungszeit(app, tournament):
    """Zuletzt eingetragen steht oben – nicht die späteste Anspielzeit."""
    jetzt = datetime.now().replace(hour=16, minute=0, second=0, microsecond=0)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        # Frueh angepfiffen, aber gerade eben eingetragen.
        _spiel(did, teams["A1"], teams["A2"], jetzt - timedelta(hours=5), "Platz 1",
               score=(6, 0), erfasst=jetzt - timedelta(minutes=2))
        # Spaeter angepfiffen, aber laengst eingetragen.
        _spiel(did, teams["A3"], teams["A4"], jetzt - timedelta(hours=1), "Platz 2",
               score=(6, 4), erfasst=jetzt - timedelta(hours=1))
        _db.session.commit()

        ticker = uebersicht.heute_uebersicht(jetzt=jetzt)["ticker"]

    assert ticker[0]["court"] == "Platz 1", "Das zuletzt Erfasste gehört nach oben"
    assert ticker[0]["seit"] == "vor 2 Min"


def test_ticker_limit_wird_eingehalten(app, tournament):
    jetzt = datetime.now().replace(hour=16, minute=0, second=0, microsecond=0)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        for i, (a, b) in enumerate([("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")]):
            _spiel(did, teams[a], teams[b], jetzt - timedelta(hours=i + 1),
                   f"Platz {i + 1}", score=(6, 2))
        _db.session.commit()

        assert len(uebersicht.heute_uebersicht(jetzt=jetzt, ticker_limit=2)["ticker"]) == 2


def test_naechste_je_platz_nennt_pro_platz_genau_eine_partie(app, tournament):
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(minutes=25), "Platz 1")
        _spiel(did, teams["A3"], teams["A4"], jetzt + timedelta(minutes=90), "Platz 1")
        _spiel(did, teams["B1"], teams["B2"], jetzt - timedelta(minutes=10), "Platz 2")
        _db.session.commit()

        naechste = uebersicht.heute_uebersicht(jetzt=jetzt)["naechste_je_platz"]

    assert [n["court"] for n in naechste] == ["Platz 1", "Platz 2"]
    assert naechste[0]["wann"] == "in 25 Min"
    assert naechste[1]["wann"] == "läuft", "Was angepfiffen ist, läuft – da zählt keine Restzeit"


def test_plaetze_sortieren_numerisch(app, tournament):
    """"Platz 10" gehört hinter "Platz 9", nicht dazwischen."""
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], jetzt + timedelta(minutes=10), "Platz 10")
        _spiel(did, teams["A3"], teams["A4"], jetzt + timedelta(minutes=10), "Platz 9")
        _db.session.commit()

        naechste = uebersicht.heute_uebersicht(jetzt=jetzt)["naechste_je_platz"]

    assert [n["court"] for n in naechste] == ["Platz 9", "Platz 10"]


def test_spieltage_zaehlen_fortschritt_je_tag(app, tournament):
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    gestern = jetzt - timedelta(days=1)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _spiel(did, teams["A1"], teams["A2"], gestern, "Platz 1", score=(6, 0))
        _spiel(did, teams["A3"], teams["A4"], jetzt - timedelta(hours=1), "Platz 1",
               score=(6, 1))
        _spiel(did, teams["B1"], teams["B2"], jetzt + timedelta(hours=1), "Platz 2")
        _db.session.commit()

        spieltage = uebersicht.heute_uebersicht(jetzt=jetzt)["spieltage"]

    assert [(t["gespielt"], t["gesamt"]) for t in spieltage] == [(1, 1), (1, 2)]
    assert spieltage[0]["vorbei"] is True and spieltage[1]["heute"] is True
    assert spieltage[1]["label"].endswith(jetzt.strftime("%d.%m.%Y"))


def test_ko_platzhalter_bleiben_draussen(app, tournament):
    """Reservierte KO-Termine haben noch keine Paarung – sie gehören nirgends hin."""
    jetzt = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    with app.app_context():
        from tennis.models import KoSlot
        _db.session.add(KoSlot(division_id=tournament["division_id"], round_no=102,
                               label="Finale", start_time=jetzt + timedelta(hours=2),
                               court="Platz 1"))
        _db.session.commit()

        daten = uebersicht.heute_uebersicht(jetzt=jetzt)

    assert daten["kommend"] == [], "Ein Platzhalter ohne Paarung ist keine ankündbare Partie"


def test_vor_und_in_wie_lange_runden_menschlich():
    jetzt = datetime(2026, 8, 15, 12, 0)
    assert texte.vor_wie_lange(jetzt - timedelta(seconds=30), jetzt) == "gerade eben"
    assert texte.vor_wie_lange(jetzt - timedelta(minutes=45), jetzt) == "vor 45 Min"
    assert texte.vor_wie_lange(jetzt - timedelta(hours=3), jetzt) == "vor 3 Std"
    assert texte.vor_wie_lange(None, jetzt) == ""

    assert texte.in_wie_lange(jetzt + timedelta(minutes=25), jetzt) == "in 25 Min"
    assert texte.in_wie_lange(jetzt + timedelta(hours=3), jetzt) == "in 3 Std"
    assert texte.in_wie_lange(jetzt - timedelta(minutes=5), jetzt) == "jetzt"
    assert texte.in_wie_lange(None, jetzt) == ""


def test_tag_label_schreibt_den_wochentag_aus():
    assert texte.tag_label(datetime(2026, 8, 15).date()) == "Samstag, 15.08.2026"
