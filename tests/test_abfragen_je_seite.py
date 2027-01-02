"""Das Layout soll nicht bei jedem Seitenaufruf alles neu abfragen."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import event

from tennis import turniere
from tennis.einstellungen import einstellung, setze_einstellung
from tennis.extensions import db
from tennis.models import Setting, Turnier
from tests.conftest import plaetze
from tests.test_endrunde_verteilung import _aktiv
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _gruppenphase

SAMSTAG = date(2026, 8, 15)


@contextmanager
def gezaehlt():
    abfragen = []

    def merke(_verbindung, _cursor, sql, *_):
        abfragen.append(sql)
    event.listen(db.engine, "before_cursor_execute", merke)
    try:
        yield abfragen
    finally:
        event.remove(db.engine, "before_cursor_execute", merke)


@pytest.fixture
def turnier(auth_client):
    """Drei Kategorien mit je 16 Teams in vier Gruppen, Gruppenphase gespielt, Endrunde ausgelost."""
    plaetze(", ".join(f"Platz {n}" for n in range(1, 9)))
    for key, wert in {"tournament_start_date": str(SAMSTAG),
                      "tournament_end_date": str(SAMSTAG + timedelta(days=1))}.items():
        db.session.add(Setting(key=key, value=wert))
    for name in ("Damen", "Herren", "Mixed"):
        div = _division_mit_gruppen(4, 4)
        div.name = name
        _gruppenphase(div)
        _aktiv(auth_client, div)
    seite = auth_client.post("/ko/start", follow_redirects=True, data={
        "start_date": str(SAMSTAG), "start_time": "10:00", "duration": "60", "pause": "15",
        "mit_platzierung": "on", "alle_kategorien": "on"}).text
    assert "alert-success" in seite
    return auth_client


def _einstellungen(abfragen):
    return sum("FROM settings" in sql for sql in abfragen)


@pytest.mark.parametrize("pfad", ["/", "/schedule", "/ko", "/plaetze", "/players", "/konten"])
def test_jede_seite_liest_die_einstellungen_nur_einmal(turnier, pfad):
    with gezaehlt() as abfragen:
        assert turnier.get(pfad).status_code == 200
    assert _einstellungen(abfragen) == 1


def test_besucher_lesen_die_einstellungen_nur_einmal(turnier):
    turnier.post("/logout")
    with gezaehlt() as abfragen:
        assert turnier.get("/schedule").status_code == 200
    assert _einstellungen(abfragen) == 1


def test_layout_der_turnierleitung_bleibt_bei_wenigen_abfragen(turnier):
    """Die Kontenseite selbst braucht eine Abfrage, der Rest ist Layout: Hinweise, Menü, Kategorien.

    Vor dem Umbau waren es 71, davon 45 für den Tabellenabgleich und 21 für Einstellungen.
    """
    with gezaehlt() as abfragen:
        assert turnier.get("/konten").status_code == 200
    assert len(abfragen) <= 30


def test_startseite_laedt_teams_nicht_einzeln(turnier):
    """Vor dem Umbau 371 Abfragen: Einstellungen einzeln, dazu jedes Team und jede Trostrunde je Spiel."""
    turnier.post("/logout")
    with gezaehlt() as abfragen:
        assert turnier.get("/").status_code == 200
    assert len(abfragen) <= 70


# --- Der Merker je Anfrage darf nichts Veraltetes liefern ---

def test_gesetzter_wert_gilt_sofort(app):
    with app.test_request_context():
        assert einstellung("tournament_name", "leer") == "leer"
        setze_einstellung("tournament_name", "Sommerturnier")
        assert einstellung("tournament_name") == "Sommerturnier"
        setze_einstellung("tournament_name", "Herbstturnier")
        assert einstellung("tournament_name") == "Herbstturnier"


def test_direkt_geschriebene_zeilen_gelten_nach_dem_speichern(app):
    with app.test_request_context():
        assert einstellung("welcome_text") == ""
        db.session.add(Setting(key="welcome_text", value="Hallo"))
        db.session.flush()
        assert einstellung("welcome_text") == "Hallo"
        Setting.query.filter_by(key="welcome_text").update({"value": "Willkommen"})
        assert einstellung("welcome_text") == "Willkommen"
        Setting.query.filter_by(key="welcome_text").delete()
        assert einstellung("welcome_text") == ""


def test_verworfene_aenderung_gilt_nicht_weiter(app):
    with app.test_request_context():
        setze_einstellung("welcome_text", "Entwurf")
        assert einstellung("welcome_text") == "Entwurf"
        db.session.rollback()
        assert einstellung("welcome_text") == ""


def test_archiv_und_aktuelles_turnier_bleiben_getrennt(app):
    with app.test_request_context():
        alt = Turnier(archiviert_am=datetime.now())
        db.session.add(alt)
        db.session.flush()
        db.session.add(Setting(turnier_id=alt.id, key="tournament_name", value="Vorjahr"))
        setze_einstellung("tournament_name", "Dieses Jahr")
        db.session.commit()

        assert einstellung("tournament_name") == "Dieses Jahr"
        with turniere.angesehen(alt.id):
            assert einstellung("tournament_name") == "Vorjahr"
        assert einstellung("tournament_name") == "Dieses Jahr"


def test_naechste_anfrage_liest_neu(auth_client):
    setze_einstellung("tournament_name", "Erster Name")
    db.session.commit()
    assert "Erster Name" in auth_client.get("/").text
    setze_einstellung("tournament_name", "Zweiter Name")
    db.session.commit()
    seite = auth_client.get("/").text
    assert "Zweiter Name" in seite and "Erster Name" not in seite
