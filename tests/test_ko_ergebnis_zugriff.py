"""Ergebniseingabe der KO-Phase ist Admins vorbehalten – auch sichtbar.

Das Formular für die Plätze 9–12 wurde ohne Admin-Prüfung gerendert und stand damit
jedem Besucher vor Augen. Absenden scheiterte zwar am @login_required, aber ein
Eingabeformular, das nach dem Ausfüllen auf die Anmeldeseite wirft, ist irreführend –
und die Route selbst prüfte nur, *ob* jemand angemeldet ist, nicht ob er Admin ist.
"""
import pytest

from tennis.extensions import db as _db
from tennis.models import Match, User


EINGABE_ROUTEN = ["/ko/edit", "/ko/plate34/edit", "/ko/plate913/edit"]


@pytest.mark.parametrize("pfad", EINGABE_ROUTEN)
def test_anonym_kein_ergebnis_eintragen(client, pfad):
    antwort = client.post(pfad, data={}, follow_redirects=False)
    assert antwort.status_code == 302
    assert "/login" in antwort.headers.get("Location", "")


@pytest.mark.parametrize("pfad", EINGABE_ROUTEN)
def test_ohne_adminrecht_kein_ergebnis_eintragen(app, client, pfad):
    """Angemeldet allein reicht nicht – sonst dürfte ein Helfer das Tableau umschreiben."""
    with app.app_context():
        helfer = User(username="helfer", rolle="anmeldung")
        helfer.set_password("geheim123")
        _db.session.add(helfer)
        _db.session.commit()

    client.post("/login", data={"username": "helfer", "password": "geheim123"},
                follow_redirects=True)
    antwort = client.post(pfad, data={}, follow_redirects=True)
    assert "Nur Turnierleitung und Spielbetrieb" in antwort.data.decode("utf-8")


def test_eingabeformular_nur_fuer_admins_sichtbar(app, client, auth_client, tournament):
    """Regression: die Eingabe für Platz 9–12 stand auch ohne Anmeldung auf der Seite."""
    division_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        # Je ein Spiel der Trostrunde und der Restplätze, damit beide Abschnitte da sind.
        _db.session.add(Match(round_no=301, division_id=division_id, is_ko=False,
                              team1_id=teams["B1"], team2_id=teams["B2"]))
        _db.session.add(Match(round_no=201, division_id=division_id, is_ko=False,
                              team1_id=teams["A1"], team2_id=teams["A2"],
                              round_label="Platzierung R1 – 1"))
        _db.session.commit()

    admin = auth_client.get("/ko").data.decode("utf-8")
    assert 'action="/ko/plate913/edit"' in admin, "Admin sieht die Eingabe nicht mehr"

    # Abmelden statt eines zweiten Clients: auth_client meldet denselben Client an, den
    # die client-Fixture liefert – ein "anonymer" Aufruf darüber wäre der Admin.
    auth_client.post("/logout", follow_redirects=True)
    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id
    anonym = auth_client.get("/ko").data.decode("utf-8")
    for pfad in EINGABE_ROUTEN:
        assert f'action="{pfad}"' not in anonym, f"{pfad} ist ohne Anmeldung sichtbar"
