"""Ein archiviertes Turnier taucht nirgends auf und wird von nichts verändert."""
import re
from datetime import date, datetime, timedelta

import pytest
from flask import g

from tennis import turniere
from tennis.einstellungen import einstellung, setze_einstellung
from tennis.extensions import db
from tennis.models import (Anmeldung, Division, FreizeitMatch, Group, KoSlot, Match, Participation, Player,
                           PlayerAvailability, Setting, SwissMatch, Team, Turnier, Turnierteilnahme)

MARKE = "Archivmarke"
MODI = ("ko_enabled", "roundrobin_enabled", "swiss_enabled", "freizeit_enabled", "ruhmeshalle_enabled",
        "nuliga_enabled")
#: Hier sehen Admins mit Absicht auch andere Turniere: deren Spieler und die Liste der Archive.
UEBERGREIFEND = {"/players", "/turniere", "/ruhmeshalle"}


def _spiele(division, teams, spieler, zeit, turnier=None):
    """Von jeder Art Spiel eines, teils mit Ergebnis."""
    satz = {"satz1score1": 6, "satz1score2": 2, "satz2score1": 6, "satz2score2": 3, "result_entered_at": zeit}
    paar = {"division_id": division, "team1_id": teams[0], "team2_id": teams[1], "start_time": zeit}
    frei = dict(zip(("team1_player1_id", "team1_player2_id", "team2_player1_id", "team2_player2_id"), spieler))
    eigen = {"turnier_id": turnier} if turnier else {}
    db.session.add_all([
        Match(round_no=1, court="Platz 1", round_label="Gruppe A, Runde 1", **paar, **satz),
        Match(round_no=100, is_ko=True, court="Platz 2", round_label="Finale", **paar),
        SwissMatch(round_no=1, court="Platz 3", **paar, **satz),
        FreizeitMatch(round_no=1, division_id=division, start_time=zeit, court="Platz 4", **frei, **satz),
        KoSlot(division_id=division, round_no=101, label="Spiel um Platz 3", start_time=zeit, court="Platz 5"),
        PlayerAvailability(player_id=spieler[0], date=zeit.date(), available_until=zeit.time(), **eigen),
        Turnierteilnahme(player_id=spieler[0], fee=12.5, games_played=3, **eigen)])


@pytest.fixture
def aktuell(auth_client, tournament):
    zeit = datetime.now().replace(minute=0, second=0, microsecond=0)
    for modus in MODI:
        setze_einstellung(modus, "true")
    setze_einstellung("court_visibility", "immer")
    setze_einstellung("tournament_name", "Aktueller Cup")
    setze_einstellung("tournament_start_date", date.today().isoformat())
    setze_einstellung("tournament_end_date", (date.today() + timedelta(days=2)).isoformat())
    teams = [tournament["teams"][k] for k in ("A1", "A2")]
    spieler = [p for t in teams for p in (db.session.get(Team, t).player1_id, db.session.get(Team, t).player2_id)]
    for p in Player.query:
        db.session.add(Participation(player_id=p.id, division_id=tournament["division_id"]))
    db.session.add(Anmeldung(player1_id=spieler[0], bemerkung="aktuell"))
    _spiele(tournament["division_id"], teams, spieler, zeit)
    db.session.commit()
    return {**tournament, "zeit": zeit, "spieler": spieler}


def _archiv_anlegen(aktuell):
    """Vorjahr mit gleichem Kategorienamen; ein Spieler ist in beiden Turnieren dabei."""
    archiv = Turnier(archiviert_am=datetime.now())
    db.session.add(archiv)
    db.session.flush()
    division = Division(turnier_id=archiv.id, name="Test")
    neue = [Player(first_name=MARKE, last_name=f"Nr{n}") for n in range(3)]
    db.session.add_all([division, *neue, Setting(turnier_id=archiv.id, key="tournament_name", value=MARKE),
                        Setting(turnier_id=archiv.id, key="ko_enabled", value="false")])
    db.session.flush()
    gruppe = Group(name=MARKE, division_id=division.id)
    db.session.add(gruppe)
    db.session.flush()
    spieler = [aktuell["spieler"][0]] + [p.id for p in neue]
    anmeldungen = [Anmeldung(turnier_id=archiv.id, division_id=division.id, player1_id=a, player2_id=b, bemerkung=MARKE)
                   for a, b in (spieler[:2], spieler[2:])]
    db.session.add_all(anmeldungen)
    db.session.flush()
    teams = [Team(name=f"{MARKE} {n}", division_id=division.id, group_id=gruppe.id, anmeldung_id=a.id,
                  player1_id=a.player1_id, player2_id=a.player2_id) for n, a in enumerate(anmeldungen)]
    db.session.add_all(teams + [Participation(player_id=p, division_id=division.id) for p in spieler])
    db.session.flush()
    _spiele(division.id, [t.id for t in teams], spieler, aktuell["zeit"] - timedelta(minutes=30), archiv.id)
    ids = {"turnier": archiv.id, "division_id": division.id, "group_id": gruppe.id, "team_id": teams[0].id,
           "tid": teams[0].id, "aid": anmeldungen[0].id, "player_id": neue[0].id, "pid": neue[0].id}
    ids["mid"] = db.session.execute(db.select(db.func.max(Match.__table__.c.id))).scalar()
    db.session.commit()
    return ids


def _archivdaten(ids):
    """Alle Zeilen des Archivs, am Filter vorbei gelesen."""
    stand = {}
    for modell in turniere.MIT_TURNIER + turniere.MIT_KATEGORIE:
        t = modell.__table__
        bedingung = (t.c.turnier_id == ids["turnier"] if "turnier_id" in t.c
                     else t.c.division_id == ids["division_id"])
        stand[t.name] = sorted(map(repr, db.session.execute(db.select(t).where(bedingung))))
    # Das Protokoll endet mit dem Archivieren.
    assert all(zeilen for tabelle, zeilen in stand.items() if tabelle != "aenderungen"), stand
    return stand


def _regeln(app, methode):
    return [r for r in app.url_map.iter_rules() if methode in r.methods
            and r.endpoint not in ("static", "auth.logout") and not r.endpoint.startswith("handbuch.")]


def _seiten(client, regeln):
    seiten = {}
    for r in regeln:
        if r.arguments:
            continue
        antwort = client.get(r.rule)
        text = antwort.get_data(as_text=True) if "text" in antwort.mimetype else ""
        seiten[r.rule] = antwort.status_code, re.sub(r"\d\d:\d\d(:\d\d(\.\d+)?)?", "", text)
    return seiten


def _nach_abmeldung(client):
    client.post("/logout")
    client.delete_cookie("session")


@pytest.mark.parametrize("angemeldet", [True, False])
def test_keine_seite_aendert_sich_durch_ein_archiv(app, auth_client, aktuell, mittag, angemeldet):
    if not angemeldet:
        _nach_abmeldung(auth_client)
    regeln = _regeln(app, "GET")
    _seiten(auth_client, regeln)  # verbraucht Hinweismeldungen und die Markierung „neu“
    vorher = _seiten(auth_client, regeln)
    assert sum(status == 200 for status, _ in vorher.values()) > (25 if angemeldet else 6)
    _archiv_anlegen(aktuell)
    nachher = _seiten(auth_client, regeln)
    assert {p for p in vorher if vorher[p] != nachher[p]} == (UEBERGREIFEND if angemeldet else set())


@pytest.mark.parametrize("angemeldet", [True, False])
def test_archiv_ist_ueber_nummern_nicht_erreichbar(app, auth_client, aktuell, angemeldet):
    ids = _archiv_anlegen(aktuell)
    if not angemeldet:
        _nach_abmeldung(auth_client)
    with auth_client.session_transaction() as sitzung:
        sitzung["division_id"] = ids["division_id"]
    geprueft = 0
    for r in _regeln(app, "GET"):
        werte = {a: ids.get(a, "gruppen" if a == "teil" else ids["mid"]) for a in r.arguments}
        with app.test_request_context():
            pfad = app.url_map.bind("localhost").build(r.endpoint, werte)
        if pfad in UEBERGREIFEND and angemeldet:
            continue
        antwort = auth_client.get(pfad)
        assert MARKE.encode() not in antwort.get_data(), pfad
        if "division_id" in r.arguments:
            assert antwort.status_code in (302, 404), pfad
        geprueft += 1
    assert geprueft > 30
    for name in ("player_id", "player", "spieler"):
        for pfad in ("/my-schedule", "/my-schedule.ics"):
            assert MARKE not in auth_client.get(f"{pfad}?{name}={ids['pid']}").get_data(as_text=True)


def test_kein_absenden_aendert_ein_archiv(app, auth_client, aktuell):
    ids = _archiv_anlegen(aktuell)
    stand = _archivdaten(ids)
    alles = {"force": "1", "division_id": ids["division_id"], "player_id": ids["pid"], "team_id": ids["team_id"],
             "group_id": ids["group_id"], "name": MARKE + "x", "player1_id": ids["pid"], "default_fee": "99",
             "team_fee": "99", "set_team_fee": "1", "alle": "1", f"fee_{ids['pid']}": "77"}
    # „Daten entfernen“ soll als einzige Aktion auch frühere Ergebnisse ändern.
    regeln = [r for r in _regeln(app, "POST") if r.endpoint != "players.entferne_daten"]
    assert len(regeln) > 30
    for nummern in (ids, {"division_id": aktuell["division_id"], "pid": aktuell["spieler"][0]}):
        for r in sorted(regeln, key=lambda r: "delete" in r.rule):
            werte = {a: nummern.get(a, ids["mid"]) for a in r.arguments}
            pfad = app.url_map.bind("localhost").build(r.endpoint, werte, method="POST")
            auth_client.post(pfad, data=alles)
            db.session.rollback()
            assert _archivdaten(ids) == stand, pfad


@pytest.mark.parametrize("knopf, modell", [("reset_swiss", SwissMatch), ("reset_freizeit", FreizeitMatch)])
def test_zuruecksetzen_laesst_das_archiv_stehen(auth_client, aktuell, knopf, modell):
    ids = _archiv_anlegen(aktuell)
    stand = _archivdaten(ids)
    auth_client.post("/config", data={knopf: "1"})
    assert modell.query.count() == 0
    assert _archivdaten(ids) == stand


def test_spieler_mit_frueheren_ergebnissen_bleibt(auth_client, aktuell):
    ids = _archiv_anlegen(aktuell)
    antwort = auth_client.post(f"/players/delete/{ids['pid']}", follow_redirects=True)
    assert "Ergebnisse eines anderen Turniers" in antwort.get_data(as_text=True)
    assert db.session.get(Player, ids["pid"])


def test_startgeld_und_einstellungen_gelten_je_turnier(app, aktuell):
    ids = _archiv_anlegen(aktuell)
    beide = db.session.get(Player, aktuell["spieler"][0])
    beide.fee = 40
    setze_einstellung("tournament_name", "Neu")
    db.session.commit()
    betraege = db.session.execute(db.select(Turnierteilnahme.__table__.c.turnier_id, Turnierteilnahme.__table__.c.fee)
                                  .where(Turnierteilnahme.__table__.c.player_id == beide.id)).all()
    assert dict(map(tuple, betraege))[ids["turnier"]] == 12.5 and beide.fee == 40
    assert einstellung("tournament_name") == "Neu"
    namen = Setting.query.execution_options(**turniere.ALLE_TURNIERE).filter_by(key="tournament_name")
    assert {s.value for s in namen} == {"Neu", MARKE}


def test_kategoriename_darf_sich_in_einem_neuen_turnier_wiederholen(app, aktuell):
    _archiv_anlegen(aktuell)
    assert Division.query.filter_by(name="Test").count() == 1
    db.session.add(Division(name="Test"))
    with pytest.raises(db.exc.IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_jede_tabelle_mit_turnierdaten_ist_begrenzt():
    """Neue Modelle müssen in `turniere.py` eingetragen werden, außer sie gelten turnierübergreifend."""
    uebergreifend = {"players", "users", "turniere", "vereine"}
    begrenzt = {m.__tablename__ for m in turniere.MIT_TURNIER + turniere.MIT_KATEGORIE}
    assert {t.name for t in db.metadata.sorted_tables} == begrenzt | uebergreifend


# --- Archiv ansehen, schützen, neues Turnier beginnen ---

@pytest.fixture
def anfrage(app, auth_client):
    """Jede Anfrage im eigenen Kontext wie im Betrieb; die conftest hält sonst einen für alle offen."""
    def senden(pfad, daten=None, methode=None, **kwargs):
        db.session.commit()
        with app.app_context():
            antwort = auth_client.open(pfad, method=methode or ("GET" if daten is None else "POST"), data=daten, **kwargs)
            text = antwort.get_data(as_text=True) if "text" in antwort.mimetype else ""
        db.session.expire_all()
        return antwort, text
    return senden


def _roh(modell, turnier=None):
    t = modell.__table__
    return db.session.execute(db.select(db.func.count()).select_from(t).where(
        t.c.turnier_id == turnier if turnier else db.true())).scalar()


NEU = {"name": "Cup 2027", "beginn": "2027-08-12", "ende": "2027-08-15"}


def _beginnen(anfrage, **abweichend):
    bisher = turniere.aktuelles_turnier().id
    anfrage("/turniere/neu", {"bisher": bisher, **NEU, **abweichend})
    return bisher


def test_archiv_ansehen_zeigt_nur_das_archiv(anfrage, aktuell):
    ids = _archiv_anlegen(aktuell)
    anfrage(f"/turniere/{ids['turnier']}/ansehen", {})
    for pfad in ("/", "/schedule", "/teams", "/groups", "/divisions", "/export/"):
        antwort, text = anfrage(pfad)
        assert antwort.status_code == 200 and f"Archiv: {MARKE}" in text, pfad
        assert "Bravo" not in text and "Aktueller Cup" not in text, pfad
    assert MARKE + " 0" in anfrage("/teams")[1]
    assert anfrage("/mein-spielplan")[0].status_code == 302
    anfrage("/turniere/aktuell", {})
    text = anfrage("/players")[1].split("Teams und ihre Spieler")[1]
    assert "Bravo" in text and MARKE not in text


def test_archiv_ansicht_gilt_nur_fuer_admins(app, anfrage, auth_client, aktuell):
    ids = _archiv_anlegen(aktuell)
    anfrage(f"/turniere/{ids['turnier']}/ansehen", {})
    with auth_client.session_transaction() as sitzung:
        for kennung in ("_user_id", "_fresh"):
            sitzung.pop(kennung)
        assert sitzung["archiv_id"] == ids["turnier"]
    text = anfrage("/")[1]
    assert MARKE not in text and "Aktueller Cup" in text
    assert "/login" in anfrage("/turniere")[0].location


def test_archiv_ist_schreibgeschuetzt(app, anfrage, aktuell):
    ids = _archiv_anlegen(aktuell)
    stand = _archivdaten(ids)
    anfrage(f"/turniere/{ids['turnier']}/ansehen", {})
    for r in _regeln(app, "POST"):
        if r.endpoint.startswith("turniere.") or r.endpoint in ("auth.login", "divisions.division_select"):
            continue
        pfad = app.url_map.bind("localhost").build(r.endpoint, {a: ids.get(a, ids["mid"]) for a in r.arguments}, method="POST")
        antwort, _ = anfrage(pfad, {"force": "1", "name": "x"})
        assert antwort.location == "/turniere", pfad
    for r in _regeln(app, "GET"):
        if not r.arguments:
            assert anfrage(r.rule)[0].status_code < 400, r.rule
    assert _archivdaten(ids) == stand


@pytest.mark.parametrize("schreiben", [
    lambda: db.session.add(Team(name="x", player1_id=1, player2_id=2)) or db.session.flush(),
    lambda: Match.query.delete(),
    lambda: Setting.query.update({"value": "x"}),
])
def test_datenbankschicht_lehnt_schreiben_ins_archiv_ab(app, aktuell, schreiben):
    ids = _archiv_anlegen(aktuell)
    with app.test_request_context():
        g.archiv = turniere.Archiv(ids["turnier"], MARKE, False)
        try:
            with pytest.raises(turniere.Schreibgeschuetzt):
                schreiben()
        finally:
            db.session.rollback()
            g.archiv = None


@pytest.mark.parametrize("aktion, daten", [("oeffnen", {"auf": "1"}), ("loeschen", {"name": MARKE})])
def test_oeffnen_und_loeschen_gehen_auch_aus_der_archivansicht(anfrage, aktuell, aktion, daten):
    ids = _archiv_anlegen(aktuell)
    anfrage(f"/turniere/{ids['turnier']}/ansehen", {})
    anfrage(f"/turniere/{ids['turnier']}/{aktion}", daten)
    turnier = db.session.get(Turnier, ids["turnier"])
    assert turnier.geoeffnet_am if aktion == "oeffnen" else turnier is None


def test_geoeffnetes_archiv_laesst_sich_korrigieren_ohne_das_aktuelle_zu_beruehren(anfrage, aktuell):
    ids = _archiv_anlegen(aktuell)
    anfrage(f"/turniere/{ids['turnier']}/oeffnen", {"auf": "1"})
    vorher = Division.query.count(), einstellung("tournament_name")
    anfrage("/divisions", {"name": "Nachgetragen"})
    anfrage("/config", {"tournament_name": "Korrigiert"})
    assert (Division.query.count(), einstellung("tournament_name")) == vorher
    assert _roh(Division, ids["turnier"]) == 2 and turniere.turnier_name(ids["turnier"]) == "Korrigiert"
    anfrage(f"/turniere/{ids['turnier']}/oeffnen", {"auf": "0"})
    anfrage("/divisions", {"name": "Zu spät"})
    assert _roh(Division, ids["turnier"]) == 2


def test_neues_turnier_uebernimmt_die_vorlage_und_sonst_nichts(anfrage, aktuell):
    for key, wert in {"tournament_courts": "Platz 1, Platz 2", "registration_deadline": "2026-08-01T12:00",
                      "tournament_group_phase_end": "2026-08-14", "startseite_termine": "16.08. | Grillen",
                      "tournament_day_times": '[{"date": "2026-08-13"}]'}.items():
        setze_einstellung(key, wert)
    alt = db.session.get(Division, aktuell["division_id"])
    alt.discipline, alt.finale_start, alt.minimum_team_age = "Mixed", aktuell["zeit"], 90
    db.session.commit()
    _, text = anfrage("/turniere/neu")
    assert "sind noch 2 Spiele" in text or "ist noch ein Spiel" in text
    zeilen = {m: _roh(m) for m in (Anmeldung, PlayerAvailability, Turnierteilnahme)}
    bisher = _beginnen(anfrage)

    assert turniere.aktuelles_turnier().id != bisher
    assert [t.id for t in turniere.archivierte_turniere()] == [bisher]
    assert [Team.query.count(), Match.query.count(), Anmeldung.query.count(), Group.query.count()] == [0] * 4
    assert {m: _roh(m) for m in zeilen} == zeilen
    neu = Division.query.filter_by(name="Test").one()
    assert (neu.name, neu.discipline, neu.minimum_team_age, neu.finale_start) == ("Test", "Mixed", 90, None)
    assert einstellung("tournament_name") == "Cup 2027" and einstellung("tournament_start_date") == "2027-08-12"
    assert einstellung("tournament_courts") == "Platz 1, Platz 2" and einstellung("swiss_enabled") == "true"
    assert not any(einstellung(k) for k in turniere.NUR_EIN_TURNIER)
    assert turniere.turnier_name(bisher) == "Aktueller Cup"


def test_nach_dem_wechsel_sind_anmeldungen_wieder_moeglich(anfrage, aktuell):
    _beginnen(anfrage)
    _, text = anfrage("/players")
    assert "Aus anderen Turnieren (16)" in text and 'id="sammelbecken-details"' not in text
    neu = Division.query.filter_by(name="Test").one()
    anfrage("/division/select", {"division_id": neu.id})
    for pid in aktuell["spieler"][:2]:
        anfrage(f"/players/{pid}/participations", {"division_id": neu.id})
    anfrage("/teams/create", {"player1": aktuell["spieler"][0], "player2": aktuell["spieler"][1]})
    team = Team.query.one()
    assert team.division_id == neu.id and Anmeldung.query.count() == 1
    assert "Aus anderen Turnieren (14)" in anfrage("/players")[1]


@pytest.mark.parametrize("falsch", [
    {"name": " "}, {"name": "aktueller cup"}, {"beginn": ""}, {"ende": "2027-08-01"}, {"ende": "2028-08-15"},
])
def test_unvollstaendige_angaben_archivieren_nichts(anfrage, aktuell, falsch):
    _beginnen(anfrage, **falsch)
    assert Turnier.query.count() == 1 and turniere.archivierte_turniere() == []


def test_doppelt_abgeschickt_beginnt_nur_ein_turnier(anfrage, aktuell):
    bisher = _beginnen(anfrage)
    anfrage("/turniere/neu", {"bisher": bisher, **NEU, "name": "Cup 2027 b"})
    assert Turnier.query.count() == 2


def test_loeschen_nur_mit_namen_und_nur_das_archiv(anfrage, aktuell):
    ids = _archiv_anlegen(aktuell)
    aktuelles = turniere.aktuelles_turnier().id
    spieler, vorher = Player.query.count(), [m.query.count() for m in turniere.MIT_TURNIER + turniere.MIT_KATEGORIE]
    pfad = f"/turniere/{ids['turnier']}/loeschen"
    anfrage(pfad, {"name": "falsch"})
    assert Turnier.query.count() == 2
    assert anfrage(f"/turniere/{aktuelles}/loeschen", {"name": "Aktueller Cup"})[0].status_code == 404
    anfrage(pfad, {"name": MARKE})
    assert [t.id for t in Turnier.query] == [aktuelles] and Player.query.count() == spieler
    assert [m.query.count() for m in turniere.MIT_TURNIER + turniere.MIT_KATEGORIE] == vorher
    assert all(_roh(m) == m.query.count() for m in turniere.MIT_TURNIER)
    assert Team.query.execution_options(**turniere.ALLE_TURNIERE).count() == Team.query.count()


def test_zwei_archive_werden_auseinandergehalten(anfrage, aktuell):
    erstes = _beginnen(anfrage, name="Zweiter")
    zweites = _beginnen(anfrage, name="Dritter")
    for nummer, name in ((erstes, "Aktueller Cup"), (zweites, "Zweiter"), (erstes, "Aktueller Cup")):
        anfrage(f"/turniere/{nummer}/ansehen", {})
        text = anfrage("/players")[1].split('id="fruehere-spieler"')
        assert f"Archiv: {name}" in text[0] and ("Alpha" in text[-1].split("Teams und ihre Spieler")[1]) == (nummer == erstes)
