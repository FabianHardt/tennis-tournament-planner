"""Anmeldungen aufnehmen, ändern und abmelden – mit dem Anmeldezugang und als Admin."""
from datetime import date, datetime, timedelta

import pytest

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import (Anmeldung, Division, Match, Participation, Player, PlayerAvailability,
                           Team, User)


@pytest.fixture
def vorstand(app, client):
    """Angemeldet mit dem Zugang, der nur Anmeldungen aufnehmen darf."""
    for name, rolle in (("vorstand", "anmeldung"), ("chef", "admin")):
        user = User(username=name, rolle=rolle)
        user.set_password("geheim")
        db.session.add(user)
    db.session.add_all([Division(name="Herren", discipline="Herren Doppel"),
                        Division(name="Damen", discipline="Damen Doppel"),
                        Division(name="Mixed", discipline="Mixed"),
                        Division(name="Einzel", discipline="Herren Einzel")])
    db.session.commit()
    _als(client, "vorstand")
    return client


def _als(client, name):
    client.post("/logout")
    return client.post("/login", data={"username": name, "password": "geheim"})


def _div(name="Herren"):
    return Division.query.filter_by(name=name).one()


def _daten(*namen, konkurrenz="Herren", **mehr):
    kategorie = Division.query.filter_by(name=konkurrenz).first()
    daten = {"konkurrenz": kategorie.id if kategorie else konkurrenz}
    for nr, name in enumerate(namen, 1):
        daten[f"p{nr}_vorname"], daten[f"p{nr}_nachname"] = name.split()
    return {**daten, **mehr}


def _neu(client, *namen, **mehr):
    return client.post("/anmeldungen/neu", data=_daten(*namen, **mehr), follow_redirects=True).get_data(as_text=True)


def _aendern(client, a, *namen, **mehr):
    """Das Formular so abschicken, wie es die Seite ausfüllt, mit einzelnen Änderungen."""
    daten = _daten(*namen, **mehr) if namen else {"konkurrenz": a.division.id if a.division else "", **mehr}
    for nr, p in enumerate(a.spieler, 1):
        for feld, wert in (("id", p.id), ("vorname", p.first_name), ("nachname", p.last_name),
                           ("geburtsjahr", p.birth_year or ""), ("verein", p.club_name or ""),
                           ("handy", p.mobile_phone or "")):
            daten.setdefault(f"p{nr}_{feld}", wert)
    return client.post(f"/anmeldungen/{a.id}", data=daten, follow_redirects=True).get_data(as_text=True)


def _frist(**dauer):
    setze_einstellung("registration_deadline", (datetime.now() + timedelta(**dauer)).strftime("%Y-%m-%dT%H:%M"))
    db.session.commit()


def _spiel(division, team):
    db.session.add(Match(round_no=1, division_id=division.id, team1_id=team.id, team2_id=team.id))
    db.session.commit()


# --- Zugang ---

def test_anmeldezugang_landet_auf_der_liste_ohne_menue_und_bleibt_angemeldet(vorstand):
    antwort = _als(vorstand, "vorstand")
    assert antwort.location.endswith("/anmeldungen")
    merker = next(c for c in antwort.headers.getlist("Set-Cookie") if c.startswith("remember_token"))
    ablauf = datetime.strptime(merker.split("Expires=")[1].split(";")[0], "%a, %d %b %Y %H:%M:%S GMT")
    assert ablauf > datetime.now() + timedelta(days=360)
    html = vorstand.get("/anmeldungen").get_data(as_text=True)
    assert "Neue Anmeldung" in html
    assert 'id="nav-menu"' not in html and "division-tab-strip" not in html


def test_admin_behaelt_menue_und_kurzen_merker(vorstand):
    antwort = _als(vorstand, "chef")
    assert not any(c.startswith("remember_token=1") for c in antwort.headers.getlist("Set-Cookie"))
    assert 'id="nav-menu"' in vorstand.get("/anmeldungen").get_data(as_text=True)


def test_ohne_login_kommt_niemand_an_die_anmeldungen(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    vorstand.post("/logout")
    for pfad in ("", "/neu", "/1", "/1/fertig", "/1/abmelden", "/spieler?q=Anton"):
        antwort = vorstand.get("/anmeldungen" + pfad)
        assert antwort.status_code == 302 and "/login" in antwort.location, pfad
    assert vorstand.post("/anmeldungen/1/abmelden").status_code == 302
    assert Anmeldung.query.one().abgemeldet_am is None


# --- Aufnehmen ---

def test_paar_steht_ohne_weiteres_zutun_als_team_in_der_kategorie(vorstand):
    html = _neu(vorstand, "Anton Alt", "Bernd Bald", p1_geburtsjahr="1950", p1_verein="TC Muster",
                p1_handy="0170 1", bemerkung="Freitag erst ab 18 Uhr")
    assert "Angemeldet sind" in html and "Anton Alt und Bernd Bald" in html
    team = Team.query.one()
    assert (team.name, team.division.name) == ("Anton Alt & Bernd Bald", "Herren")
    assert (team.player1.birth_year, team.player1.club_name, team.player1.mobile_phone) == (1950, "TC Muster", "0170 1")
    assert {p.gender for p in Player.query} == {"Mann"}
    assert Participation.query.filter_by(division_id=_div().id, status="active").count() == 2
    html = vorstand.get("/anmeldungen").get_data(as_text=True)
    assert "Freitag erst ab 18 Uhr" in html and 'href="/anmeldungen/1"' in html


def test_dritter_spieler(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald", "Carl Clever")
    assert Team.query.one().player3.name == "Carl Clever"


def test_nur_konkurrenz_und_name_sind_pflicht(vorstand):
    html = _neu(vorstand, "Anton Alt")
    assert "Sucht noch einen Partner" in html and "Handynummer fehlt noch" in html
    assert "Geburtsjahr fehlt noch: Anton Alt" in html
    assert Team.query.count() == 0 and Anmeldung.query.count() == 1


@pytest.mark.parametrize("aendern, meldung", [
    ({"konkurrenz": ""}, "Bitte eine Konkurrenz auswählen"),
    ({"konkurrenz": "9" * 30}, "Bitte eine Konkurrenz auswählen"),
    ({"p1_nachname": ""}, "Bitte Vorname und Nachname eintragen"),
    ({"p2_vorname": ""}, "Bitte Vorname und Nachname eintragen"),
    ({"p1_geburtsjahr": "65"}, "Das Geburtsjahr von Anton Alt stimmt nicht"),
    ({"p1_verein": "x" * 201}, "ist zu lang"),
    ({"bemerkung": "x" * 1001}, "Bemerkung ist zu lang"),
    ({"p2_vorname": "Anton", "p2_nachname": "alt"}, "Derselbe Name steht zweimal"),
])
def test_fehler_nennen_was_zu_tun_ist_und_behalten_die_eingabe(vorstand, aendern, meldung):
    html = _neu(vorstand, "Anton Alt", "Bernd Bald", **aendern)
    assert meldung in html and 'value="' + aendern.get("p1_vorname", "Anton") + '"' in html
    assert Player.query.count() == Anmeldung.query.count() == Team.query.count() == 0


def test_einzel_braucht_keinen_partner(vorstand):
    html = _neu(vorstand, "Anton Alt", "Bernd Bald", konkurrenz="Einzel")
    assert "Sucht noch" not in html
    assert Player.query.one().name == "Anton Alt" and Team.query.count() == 0


def test_mixed_ergaenzt_das_geschlecht_des_partners(vorstand):
    _neu(vorstand, "Anton Alt", "Berta Bald", konkurrenz="Mixed", p1_geschlecht="Mann")
    assert {p.first_name: p.gender for p in Player.query} == {"Anton": "Mann", "Berta": "Frau"}
    assert "Mann oder Frau fehlt noch" in _neu(vorstand, "Carla Clever", "Dieter Dick", konkurrenz="Mixed")
    assert "ein Mann und eine Frau" in _neu(vorstand, "Emil Eck", "Fritz Fuchs", konkurrenz="Mixed",
                                            p1_geschlecht="Mann", p2_geschlecht="Mann")


def test_altersgrenzen_rechnen_mit_dem_turnierjahr(vorstand):
    setze_einstellung("tournament_start_date", "2030-08-10")
    setze_einstellung("minimum_age", "16")
    _div().minimum_team_age = 100
    db.session.commit()
    assert "wird im Turnierjahr erst 15" in _neu(vorstand, "Anton Alt", p1_geburtsjahr="2015")
    assert "Zusammen sind die beiden 99 Jahre alt" in _neu(
        vorstand, "Anton Alt", "Bernd Bald", p1_geburtsjahr="1980", p2_geburtsjahr="1981")
    assert "Angemeldet sind" in _neu(
        vorstand, "Anton Alt", "Bernd Bald", p1_geburtsjahr="1980", p2_geburtsjahr="1980")


def test_tage_werden_zu_verfuegbarkeiten_und_lassen_sich_zuruecknehmen(vorstand):
    beginn = date.today() + timedelta(days=100)
    setze_einstellung("tournament_start_date", beginn.isoformat())
    setze_einstellung("tournament_end_date", (beginn + timedelta(days=2)).isoformat())
    db.session.commit()
    _neu(vorstand, "Anton Alt", "Bernd Bald", p1_tage=[beginn.isoformat(), "2001-01-01", "quatsch"])
    eintrag = PlayerAvailability.query.one()
    assert (eintrag.player.first_name, eintrag.date, eintrag.ganztags) == ("Anton", beginn, True)

    from tennis.planung.spieltermine import _slot_violates_player_availability as belegt
    fruehe = datetime.combine(beginn, datetime.min.time()) + timedelta(hours=9)
    assert belegt([eintrag.player_id], fruehe, fruehe + timedelta(hours=1))
    assert not belegt([eintrag.player_id], fruehe + timedelta(days=1), fruehe + timedelta(days=1, hours=1))

    db.session.add(PlayerAvailability(player_id=eintrag.player_id, date=beginn + timedelta(days=1),
                                      available_from=datetime.min.replace(hour=18).time()))
    db.session.commit()
    _aendern(vorstand, Anmeldung.query.one())
    assert [v.ganztags for v in PlayerAvailability.query] == [False]


# --- Bekannte Spieler ---

def _bekannt(**mehr):
    p = Player(**{"first_name": "Anton", "last_name": "Alt", "club_name": "TC Muster",
                  "mobile_phone": "0170 1", "birth_year": 1950, **mehr})
    db.session.add(p)
    db.session.commit()
    return p


def test_vorschlaege_beim_tippen(vorstand):
    _bekannt()
    _bekannt(last_name="Öztürk")
    treffer = vorstand.get("/anmeldungen/spieler?q=al ant").get_json()
    assert [(t["nachname"], t["geburtsjahr"], t["handy"]) for t in treffer] == [("Alt", "1950", "0170 1")]
    assert len(vorstand.get("/anmeldungen/spieler?q=öz").get_json()) == 1
    assert vorstand.get("/anmeldungen/spieler?q=a").get_json() == []


def test_gleicher_name_wird_nachgefragt_und_nie_von_selbst_zusammengefuehrt(vorstand):
    p = _bekannt()
    assert "Es gibt schon Anton Alt aus TC Muster. Ist das dieselbe Person?" in _neu(vorstand, "anton ALT")
    assert Player.query.count() == 1 and Anmeldung.query.count() == 0

    _neu(vorstand, "Anton Alt", p1_wahl=str(p.id), p1_handy="0171 2")
    assert Player.query.count() == 1
    assert (p.mobile_phone, p.club_name, p.birth_year) == ("0171 2", "TC Muster", 1950)

    _neu(vorstand, "Anton Alt", p1_wahl="neu", konkurrenz="Einzel")
    assert Player.query.count() == 2


def test_partnerwechsel_benennt_niemanden_um(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    a = Anmeldung.query.one()
    html = _aendern(vorstand, a, p2_vorname="Bodo")
    assert "Bisher stand hier Bernd Bald. Ist Bodo Bald dieselbe Person?" in html

    _aendern(vorstand, a, p2_vorname="Bodo", p2_wahl="andere")
    assert {p.name for p in Player.query} == {"Anton Alt", "Bernd Bald", "Bodo Bald"}
    assert Team.query.one().name == "Anton Alt & Bodo Bald"
    bernd = Player.query.filter_by(first_name="Bernd").one()
    assert Participation.query.filter_by(player_id=bernd.id).count() == 0 and bernd.division_id is None

    _aendern(vorstand, a, p2_vorname="Bobo", p2_wahl="berichtigt")
    assert Player.query.count() == 3 and Team.query.one().name == "Anton Alt & Bobo Bald"


def test_niemand_ist_in_einer_konkurrenz_doppelt(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    anton = Player.query.filter_by(first_name="Anton").one()
    html = _neu(vorstand, "Carl Clever", "Anton Alt", p2_id=anton.id)
    assert "Anton Alt ist in Herren schon angemeldet, zusammen mit Bernd Bald" in html
    assert Anmeldung.query.count() == 1


def test_zwei_partnersuchen_werden_ein_team(vorstand):
    _neu(vorstand, "Anton Alt", bemerkung="spielt links")
    _neu(vorstand, "Bernd Bald", bemerkung="nur vormittags")
    bernd = Player.query.filter_by(first_name="Bernd").one()
    a = Anmeldung.query.order_by(Anmeldung.id).first()
    _aendern(vorstand, a, p2_id=bernd.id, p2_vorname="Bernd", p2_nachname="Bald", bemerkung="spielt links")
    assert Anmeldung.query.one().bemerkung == "spielt links\nnur vormittags"
    assert Team.query.one().name == "Anton Alt & Bernd Bald"


def test_frau_passt_nicht_zu_den_herren(vorstand):
    p = _bekannt(first_name="Anna", gender="Frau")
    html = _neu(vorstand, "Anna Alt", p1_id=p.id)
    assert "passt nicht zu Herren" in html
    assert p.gender == "Frau"


# --- Ändern und Abmelden ---

def test_konkurrenz_wechseln_nimmt_team_und_teilnahmen_mit(vorstand):
    _neu(vorstand, "Anton Alt", "Berta Bald", konkurrenz="Mixed", p1_geschlecht="Mann")
    _neu(vorstand, "Carl Clever", "Dieter Dick", konkurrenz="Herren")
    a = Anmeldung.query.order_by(Anmeldung.id.desc()).first()
    neue = Division(name="Herren 60", discipline="Herren Doppel")
    db.session.add(neue)
    db.session.commit()
    _aendern(vorstand, a, konkurrenz=neue.id)
    assert a.team.division is neue
    assert {t.division.name for t in Participation.query.filter(
        Participation.player_id.in_([p.id for p in a.spieler]))} == {"Herren 60"}


def test_abmelden_fragt_nach_und_laesst_sich_rueckgaengig_machen(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald", "Carl Clever")
    a, team = Anmeldung.query.one(), Team.query.one()
    team.name = "Die Asse"
    db.session.commit()
    assert "Ja, abmelden" in vorstand.get(f"/anmeldungen/{a.id}/abmelden").get_data(as_text=True)
    assert Team.query.count() == 1

    html = vorstand.post(f"/anmeldungen/{a.id}/abmelden", follow_redirects=True).get_data(as_text=True)
    assert "Doch wieder anmelden" in html and Team.query.count() == Participation.query.count() == 0
    assert Player.query.count() == 3

    vorstand.post(f"/anmeldungen/{a.id}/wieder-anmelden")
    team = Team.query.one()
    assert (team.name, team.player3.first_name, team.division.name) == ("Die Asse", "Carl", "Herren")
    assert Participation.query.count() == 3 and a.abgemeldet_am is None


def test_wieder_anmelden_geht_nicht_neben_einer_neuen_anmeldung(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    a = Anmeldung.query.one()
    vorstand.post(f"/anmeldungen/{a.id}/abmelden")
    _neu(vorstand, "Anton Alt", "Carl Clever", p1_id=a.player1_id)
    html = vorstand.post(f"/anmeldungen/{a.id}/wieder-anmelden", follow_redirects=True).get_data(as_text=True)
    assert "inzwischen anders angemeldet" in html and Team.query.count() == 1


def test_mit_spielplan_sind_neue_teams_und_abmeldungen_gesperrt(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    a = Anmeldung.query.one()
    _spiel(_div(), a.team)
    for name in ("vorstand", "chef"):
        _als(vorstand, name)
        assert "steht schon" in _neu(vorstand, "Carl Clever", "Dieter Dick")
        assert "steht schon" in vorstand.post(f"/anmeldungen/{a.id}/abmelden", follow_redirects=True).get_data(as_text=True)
        assert Team.query.count() == 1
        assert "Gespeichert" in _aendern(vorstand, a, p1_handy=f"0170 {name}")
    ersatz = {"p2_id": "", "p2_vorname": "Emil", "p2_nachname": "Eck"}
    _aendern(vorstand, a, **ersatz)
    assert a.team.player2.name == "Emil Eck"
    _als(vorstand, "vorstand")
    assert "steht schon" in _aendern(vorstand, a, p2_id="", p2_vorname="Fritz", p2_nachname="Fuchs")


# --- Meldefrist ---

def test_nach_der_frist_kann_der_anmeldezugang_nichts_mehr_aendern(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    a = Anmeldung.query.one()
    _frist(minutes=-2)
    assert "wenden sich bitte an die Turnierleitung" in _neu(vorstand, "Carl Clever")
    _aendern(vorstand, a, p1_handy="0170 9")
    vorstand.post(f"/anmeldungen/{a.id}/abmelden")
    assert Anmeldung.query.count() == 1 and a.abgemeldet_am is None and a.player1.mobile_phone is None
    html = vorstand.get("/anmeldungen").get_data(as_text=True)
    assert "Neue Anmeldung</a>" not in html and "Anton Alt" in html
    assert 'href="/anmeldungen/1"' not in html
    assert vorstand.get("/anmeldungen/spieler?q=Anton").get_json() == []


def test_admin_meldet_nach_der_frist_nur_mit_bestaetigung_an(vorstand):
    _als(vorstand, "chef")
    _frist(minutes=-2)
    assert "Trotzdem anmelden" in vorstand.get("/anmeldungen/neu").get_data(as_text=True)
    assert "Die Meldefrist ist am" in _neu(vorstand, "Anton Alt", "Bernd Bald")
    assert Anmeldung.query.count() == Player.query.count() == 0
    _neu(vorstand, "Anton Alt", "Bernd Bald", trotzdem="1")
    a = Anmeldung.query.one()
    _aendern(vorstand, a, p1_handy="0170 9")
    assert a.player1.mobile_phone == "0170 9"
    vorstand.post(f"/anmeldungen/{a.id}/abmelden")
    vorstand.post(f"/anmeldungen/{a.id}/wieder-anmelden")
    assert a.abgemeldet_am is not None
    vorstand.post(f"/anmeldungen/{a.id}/wieder-anmelden", data={"trotzdem": "1"})
    assert a.abgemeldet_am is None


def test_team_von_hand_nach_der_frist_nur_mit_bestaetigung(auth_client, tournament):
    neue = [Player(first_name=n, last_name="Neu", division_id=tournament["division_id"]) for n in "XY"]
    db.session.add_all(neue)
    db.session.commit()
    daten = {"player1": neue[0].id, "player2": neue[1].id}
    _frist(minutes=-2)
    assert 'name="trotzdem"' in auth_client.get("/teams").get_data(as_text=True)
    auth_client.post("/teams/create", data=daten)
    assert Team.query.count() == 8
    auth_client.post("/teams/create", data={**daten, "trotzdem": "1"})
    assert Team.query.count() == 9


# --- Zusammenspiel mit der Verwaltung ---

def test_admins_sehen_neue_und_geaenderte_anmeldungen(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    a = Anmeldung.query.one()

    def marken():
        _als(vorstand, "chef")
        html = vorstand.get("/anmeldungen").get_data(as_text=True)
        return [m for m in ("Neu", "Geändert") if f'an-marke">{m}<' in html]

    assert marken() == ["Neu"]
    vorstand.post("/anmeldungen/gesehen", data={"stand": (datetime.now() - timedelta(hours=1)).isoformat()})
    assert marken() == ["Neu"]
    vorstand.post("/anmeldungen/gesehen", data={"stand": datetime.now().isoformat()})
    assert marken() == []
    _als(vorstand, "vorstand")
    _aendern(vorstand, a)
    assert marken() == []
    _als(vorstand, "vorstand")
    _aendern(vorstand, a, p1_handy="0170 9")
    assert marken() == ["Geändert"]


def test_selbst_registrierte_teams_stehen_in_derselben_liste(vorstand):
    setze_einstellung("self_registration_enabled", "true")
    db.session.commit()
    daten = {f"player{n}_{f}": w for n in (1, 2) for f, w in {
        "first_name": f"Vor{n}", "last_name": "Online", "club": "TC", "mobile": "1", "birth_year": "1970"}.items()}
    vorstand.post("/register", data={**daten, "privacy_accepted": "on"})
    html = vorstand.get("/anmeldungen").get_data(as_text=True)
    assert "Vor1 Online und Vor2 Online" in html and "Konkurrenz fehlt noch" in html
    a = Anmeldung.query.one()
    assert a.ist_neu
    _aendern(vorstand, a, konkurrenz=_div().id)
    assert Team.query.one().division is _div() and Participation.query.count() == 2


def test_losen_loeschen_und_tauschen_halten_die_anmeldungen_aktuell(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald", bemerkung="Notiz")
    _neu(vorstand, "Carl Clever")
    _neu(vorstand, "Dieter Dick")
    _als(vorstand, "chef")
    with vorstand.session_transaction() as s:
        s["division_id"] = _div().id
    vorstand.post("/teams/auto-draw")
    offene = Anmeldung.query.all()
    assert len(offene) == 2 and all(a.team and set(a.spieler) == {a.player1, a.player2} for a in offene)
    assert {p.first_name for a in offene for p in a.spieler} == {"Anton", "Bernd", "Carl", "Dieter"}

    a, b = offene
    raus = b.spieler[1]
    vorstand.post(f"/players/delete/{raus.id}")
    assert len(b.spieler) == 1 and b.team is None
    vorstand.post("/teams/reset")
    assert "Das Team wurde aufgelöst" in vorstand.get("/anmeldungen").get_data(as_text=True)


def test_kategorie_mit_anmeldungen_laesst_sich_loeschen(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    _als(vorstand, "chef")
    nr = _div().id
    vorstand.post(f"/divisions/delete/{nr}")
    assert Anmeldung.query.count() == 1
    vorstand.post(f"/divisions/delete/{nr}", data={"force": "1"})
    assert Anmeldung.query.count() == Team.query.count() == 0 and Player.query.count() == 2


# --- Wiederkehrende Spieler ---

def test_vorschlag_nennt_letztes_turnier_und_partner(vorstand):
    from tennis import turniere
    _neu(vorstand, "Anton Alt", "Bernd Bald")
    _neu(vorstand, "Clara Neu", konkurrenz="Einzel")
    treffer = lambda q: vorstand.get(f"/anmeldungen/spieler?q={q}").get_json()[0]
    assert (treffer("Anton")["zuletzt"], treffer("Anton")["partner"]) == (None, [])
    setze_einstellung("tournament_end_date", "2026-08-16")
    db.session.commit()
    turniere.beginne_neues(turniere.aktuelles_turnier().id, "Neu", date(2027, 8, 1), date(2027, 8, 3))
    anton = treffer("Anton")
    assert anton["zuletzt"] == 2026
    assert [(p["nachname"], p["kategorie"]) for p in anton["partner"]] == [("Bald", "Herren")]
    assert (treffer("Clara")["zuletzt"], treffer("Clara")["partner"]) == (2026, [])
    Player.query.filter_by(last_name="Bald").update({"first_name": ""})
    db.session.commit()
    assert treffer("Anton")["partner"] == []


def test_loeschwunsch_in_der_anmeldung(vorstand):
    _neu(vorstand, "Anton Alt", "Bernd Bald", p1_loeschen="1")
    a = Anmeldung.query.one()
    assert [p.loeschwunsch for p in a.spieler] == [True, False]
    assert 'name="p1_loeschen" value="1" checked' in vorstand.get(f"/anmeldungen/{a.id}").get_data(as_text=True)
    _aendern(vorstand, a)
    assert not a.spieler[0].loeschwunsch


def test_registrierung_verspricht_dasselbe_wie_die_datenschutzerklaerung(vorstand):
    setze_einstellung("self_registration_enabled", "true")
    db.session.commit()
    vorstand.post("/logout")
    text = vorstand.get("/register").get_data(as_text=True)
    assert "zwei Jahre nach Ihrer letzten Teilnahme" in text and "ausschließlich" not in text
