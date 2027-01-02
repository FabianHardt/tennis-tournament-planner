"""Jede geschützte Route muss Angemeldete ohne Adminrechte abweisen und nichts ändern."""
import re

import pytest

from tennis.extensions import db as _db
from tennis.models import Match, Setting, User

ROUTEN = """
GET  /config
POST /config
GET  /divisions
POST /divisions/delete/1
POST /divisions/update_color/1
POST /divisions/update_minimum_age/1
POST /divisions/update_scoring_format/1
POST /divisions/update_ko_scoring_format/1
POST /divisions/update_meta/1
POST /divisions/1/ko-per-group
POST /divisions/1/finale-start
GET  /export/
GET  /export/bilder
GET  /export/siegerehrung
GET  /export/siegerehrung.pdf
GET  /export/urkunden
GET  /export/urkunden.pdf
GET  /export/aushang.pdf
GET  /export/teilnehmerliste
POST /export/teilnehmerliste
GET  /export/teilnehmerliste/pdf
GET  /spielleiterplan/pdf
GET  /anzeigetafel
GET  /aenderungen
GET  /aenderungen/1
POST /aenderungen/1
GET  /verschieben
POST /verschieben
GET  /durchsage
POST /durchsage
POST /durchsage/beenden
GET  /freizeit
POST /ko/edit
POST /ko/start
POST /ko/reassign
POST /ko/tabellenabgleich
POST /ko/plan
POST /ko/plan-all
POST /ko/plate34/edit
POST /ko/plate913/edit
POST /ko/slots/reserve
POST /ko/slots/reserve-all
POST /ko/slots/clear
POST /ko/termine-reset
POST /ko/slot/1/edit
POST /ko/slot/1/delete
POST /match/1/edit_time
POST /swiss
POST /swiss/generate
GET  /plaetze
GET  /plaetze/auswahl
POST /plaetze/aufrufen
POST /plaetze/beginn
POST /plaetze/zuruecknehmen
GET  /termin/spiel/1
POST /termin/spiel/1
POST /availability/add
POST /availability/1/delete
POST /teams/rename/1
POST /teams/1/members
GET  /teams/1/ersatz
POST /teams/1/ersatz
GET  /teams/1/rueckzug
POST /teams/1/rueckzug
POST /teams/1/rueckzug/zuruecknehmen
GET  /players
POST /players
POST /players/delete/1
POST /players/edit/1
POST /players/1/daten-entfernen
GET  /players/duplikate
GET  /players/zusammenfuehren/1/2
POST /players/zusammenfuehren/1/2
POST /players/verschieden/1/2
GET  /nuliga
POST /nuliga/1
POST /nuliga/1/uebernehmen
GET  /vereine
GET  /vereine/1
POST /vereine/1
POST /vereine/1/geprueft
POST /vereine/1/loeschen
GET  /vereine/1/zusammenfuehren
POST /vereine/1/zusammenfuehren
POST /players/1/participations
POST /players/bulk-participations
POST /players/1/participations/1
POST /groups
POST /groups/delete/1
POST /groups/reset-assignments
GET  /groups/auslosen
POST /groups/auslosen
POST /groups/auslosen/tauschen
POST /groups/auslosen/uebernehmen
GET  /groups/auslosung/1
POST /teams/assign-group
POST /teams/create
POST /teams/delete/1
POST /teams/auto-draw
POST /teams/reset
POST /schedule/reset
POST /schedule/generate
POST /schedule/plan
POST /schedule/plan-all
POST /schedule/plan/clear
POST /export/teilnehmerliste/set_default_fee
POST /anmeldungen/gesehen
GET  /teams
GET  /availability
POST /ko/generate
GET  /match/1
POST /match/1
GET  /ruhmeshalle
GET  /turniere
GET  /turniere/neu
GET  /turniere/loeschfrist
POST /turniere/loeschfrist
POST /turniere/neu
POST /turniere/aktuell
POST /turniere/1/ansehen
POST /turniere/1/oeffnen
POST /turniere/1/loeschen
GET  /konten
POST /konten/neu
POST /konten/1/rolle
POST /konten/1/passwort
POST /konten/1/sperren
""".split("\n")[1:-1]


@pytest.fixture()
def helfer(auth_client, tournament):
    t = tournament["teams"]
    _db.session.add_all([
        Setting(key="swiss_enabled", value="true"),
        Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["A2"])])
    user = User(username="helfer", rolle="anmeldung")
    user.set_password("helfer")
    _db.session.add(user)
    _db.session.commit()
    auth_client.post("/logout")
    auth_client.post("/login", data={"username": "helfer", "password": "helfer"})
    return auth_client


@pytest.mark.parametrize("route", ROUTEN)
def test_ohne_adminrechte_wird_abgewiesen(helfer, route):
    methode, pfad = route.split()
    antwort = helfer.open(pfad, method=methode, data={"start_date": "2027-08-14"})
    assert antwort.status_code == 302
    with helfer.session_transaction() as sess:
        meldungen = [text for _kategorie, text in sess.get("_flashes", [])]
    assert any(re.match("Nur (Admins|die Turnierleitung|Turnierleitung und Spielbetrieb) |Die Anzeigetafel legt", text) for text in meldungen), meldungen
