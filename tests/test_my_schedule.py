"""„Mein Spielplan": ein Name, alle Kategorien, gemerkt.

Vorher hing die Seite an der aktiven Kategorie: wer in zwei Kategorien antrat, musste
erst die richtige treffen, um seine Spiele zu sehen – und beim nächsten Besuch wieder
von vorn anfangen.
"""
from datetime import datetime, timedelta

from tennis.extensions import db as _db
from tennis.models import Division, Match, Player, Setting, Team
from tennis.routes.schedule import MEIN_SPIELER_COOKIE, naechstes_spiel


def _zweite_kategorie(spieler_id):
    """Eine zweite Kategorie, in der derselbe Spieler in einem anderen Team steht."""
    div = Division(name="Zweite", scoring_format="best_of_3", color="#ff9800")
    _db.session.add(div)
    _db.session.flush()
    partner = Player(first_name="Partner", last_name="Zwei", division_id=div.id)
    gegner1 = Player(first_name="Gegner", last_name="Eins", division_id=div.id)
    gegner2 = Player(first_name="Gegner", last_name="Zwei", division_id=div.id)
    _db.session.add_all([partner, gegner1, gegner2])
    _db.session.flush()
    meins = Team(name="Zweitteam", division_id=div.id,
                 player1_id=spieler_id, player2_id=partner.id)
    andere = Team(name="Gegnerteam", division_id=div.id,
                  player1_id=gegner1.id, player2_id=gegner2.id)
    _db.session.add_all([meins, andere])
    _db.session.flush()
    _db.session.add(Match(round_no=1, division_id=div.id, team1_id=meins.id,
                          team2_id=andere.id, round_label="Gruppe A, Runde 1",
                          start_time=datetime.now() + timedelta(hours=3), court="Platz 7"))
    _db.session.commit()
    return div.id


def _spieler_id(app, tournament, key="A1"):
    with app.app_context():
        return _db.session.get(Team, tournament["teams"][key]).player1_id


def test_spiele_aus_zwei_kategorien_stehen_auf_einer_seite(app, client, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _db.session.add(Match(round_no=1, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Gruppe A, Runde 1",
                              start_time=datetime.now() + timedelta(hours=1),
                              court="Platz 1"))
        _db.session.commit()
        _zweite_kategorie(pid)

    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "Test" in html and "Zweite" in html, (
        "Beide Kategorien des Spielers gehören auf seine Seite")
    assert "Zweitteam" in html


def test_der_name_wird_gemerkt_und_beim_naechsten_besuch_genutzt(app, client, tournament):
    pid = _spieler_id(app, tournament)

    rv = client.get(f"/mein-spielplan?player_id={pid}")
    assert rv.status_code == 200
    keks = client.get_cookie(MEIN_SPIELER_COOKIE, domain="localhost")
    assert keks is not None and keks.value == str(pid)

    # Zweiter Besuch ohne Parameter: der Plan steht trotzdem da.
    html = client.get("/mein-spielplan").get_data(as_text=True)
    assert "Wie heißt du?" not in html, "Wer schon gewählt hat, sieht das Suchfeld nicht mehr"


def test_anderer_name_loescht_die_merkung(app, client, tournament):
    pid = _spieler_id(app, tournament)
    client.get(f"/mein-spielplan?player_id={pid}")

    rv = client.get("/mein-spielplan?reset=1")
    assert rv.status_code == 302
    assert client.get_cookie(MEIN_SPIELER_COOKIE, domain="localhost") is None

    assert "Wie heißt du?" in client.get("/mein-spielplan").get_data(as_text=True)


def test_unbekannte_merkung_wird_verworfen(app, client, tournament):
    client.set_cookie(MEIN_SPIELER_COOKIE, "999999", domain="localhost")
    html = client.get("/mein-spielplan").get_data(as_text=True)
    assert "Wie heißt du?" in html, "Eine ID, die auf niemanden zeigt, darf nicht hängenbleiben"


def test_unfug_im_cookie_stuerzt_nicht_ab(app, client, tournament):
    client.set_cookie(MEIN_SPIELER_COOKIE, "kein-int", domain="localhost")
    assert client.get("/mein-spielplan").status_code == 200


def test_team_id_bleibt_als_alter_link_gueltig(app, client, tournament):
    """Kompatibilität: alte Links und der Aufruf aus der Kategorie heraus."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _db.session.add(Match(round_no=1, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Gruppe A, Runde 1",
                              start_time=datetime.now() + timedelta(hours=1),
                              court="Platz 1"))
        _db.session.commit()

    html = client.get(f"/mein-spielplan?team_id={tournament['teams']['A1']}").get_data(as_text=True)
    assert "Alpha" in html or "Anna" in html


def test_naechstes_spiel_ist_die_naechste_offene_partie(app, client, tournament):
    jetzt = datetime.now()
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        # Bereits gespielt, spaeter am Tag noch zwei offene.
        gespielt = Match(round_no=1, division_id=did, team1_id=teams["A1"],
                         team2_id=teams["A2"], round_label="Gruppe A, Runde 1",
                         start_time=jetzt - timedelta(hours=2), court="Platz 1")
        gespielt.satz1score1, gespielt.satz1score2 = 6, 3
        gespielt.satz2score1, gespielt.satz2score2 = 6, 4
        _db.session.add(gespielt)
        _db.session.add(Match(round_no=2, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A3"], round_label="Gruppe A, Runde 2",
                              start_time=jetzt + timedelta(hours=4), court="Platz 2"))
        _db.session.add(Match(round_no=3, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A4"], round_label="Gruppe A, Runde 3",
                              start_time=jetzt + timedelta(hours=1), court="Platz 3"))
        _db.session.commit()

    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "Dein nächstes Spiel" in html
    assert "Gruppe A, Runde 3" in html, "Die zeitlich nächste offene Partie zählt"


def test_naechstes_spiel_ohne_offene_partie_ist_none():
    assert naechstes_spiel([]) is None
    fertig = [{"is_completed": True, "start_time": datetime.now()}]
    assert naechstes_spiel(fertig) is None


def test_platzangaben_folgen_dem_schalter(app, client, tournament):
    # Abmelden ist nötig: die conftest hält einen App-Context offen, Flask-Login liest
    # seinen User aus `g` und jeder Client gälte sonst als angemeldet
    # (siehe tests/test_public_courts.py).
    client.post("/logout", follow_redirects=True)
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _db.session.add(Match(round_no=1, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Gruppe A, Runde 1",
                              start_time=datetime.now() + timedelta(hours=1),
                              court="Platz 42"))
        _db.session.add(Setting(key="court_visibility", value="nie"))
        _db.session.commit()

    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "Platz 42" not in html, "Ohne öffentliche Plätze auch keine Platzangabe in der Karte"


def test_kalenderdatei_enthaelt_die_eigenen_spiele(app, client, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _db.session.add(Match(round_no=1, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Gruppe A, Runde 1",
                              start_time=datetime(2026, 8, 15, 10, 0), court="Platz 1"))
        _db.session.add(Setting(key="court_visibility", value="immer"))
        _db.session.commit()

    rv = client.get(f"/mein-spielplan.ics?player_id={pid}")
    assert rv.status_code == 200
    assert rv.mimetype == "text/calendar"
    text = rv.get_data(as_text=True)
    assert text.startswith("BEGIN:VCALENDAR") and text.rstrip().endswith("END:VCALENDAR")
    assert "DTSTART:20260815T100000" in text
    assert "LOCATION:Platz 1" in text
    assert text.count("BEGIN:VEVENT") == 1


def test_kalender_ueberspringt_spiele_ohne_termin(app, client, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _db.session.add(Match(round_no=1, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Gruppe A, Runde 1"))
        _db.session.commit()

    text = client.get(f"/mein-spielplan.ics?player_id={pid}").get_data(as_text=True)
    assert "BEGIN:VEVENT" not in text, "Ohne Anspielzeit gibt es nichts einzutragen"


def test_kalender_ohne_spieler_fuehrt_zurueck(app, client, tournament):
    assert client.get("/mein-spielplan.ics").status_code == 302


def test_auswahl_listet_nur_spieler_mit_team(app, client, tournament):
    with app.app_context():
        _db.session.add(Player(first_name="Ohne", last_name="Team",
                               division_id=tournament["division_id"]))
        _db.session.commit()

    html = client.get("/mein-spielplan").get_data(as_text=True)
    assert "Ohne Team" not in html, "Wer in keinem Team steht, hat auch keinen Spielplan"


def test_ergebnis_steht_aus_sicht_des_eigenen_teams(app, client, tournament):
    """"9:3 – Niederlage" liest sich wie ein Fehler. Es war 3:9."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        # Der Spieler steht in A2, die Partie ist als A1 gegen A2 gespeichert.
        pid = _db.session.get(Team, teams["A2"]).player1_id
        m = Match(round_no=1, division_id=did, team1_id=teams["A1"], team2_id=teams["A2"],
                  round_label="Gruppe A, Runde 1", start_time=datetime.now(),
                  court="Platz 1")
        m.satz1score1, m.satz1score2 = 9, 3
        _db.session.add(m)
        _db.session.commit()

    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "3:9" in html
    assert ">9:3<" not in html, "Der Stand darf nicht aus Sicht des Gegners dastehen"


def test_trostrunde_heisst_nicht_gruppenphase(app, client, tournament):
    """Die Trostrunde ist bewusst kein KO-Spiel – aber auch keine Vorrunde."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        pid = _db.session.get(Team, teams["A1"]).player1_id
        _db.session.add(Match(round_no=211, division_id=did, team1_id=teams["A1"],
                              team2_id=teams["A2"], round_label="Trostgruppe 1, Runde 1",
                              start_time=datetime.now(), court="Platz 1"))
        _db.session.commit()

    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "Trostrunde" in html
    assert "Gruppenphase" not in html
