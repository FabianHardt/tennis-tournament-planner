"""Verwaltungsfehler, durch die Ergebnisse verloren gingen oder Seiten abstürzten."""
import re
from datetime import date, datetime

import pytest
from sqlalchemy import text

from tennis.extensions import db as _db
from tennis.models import (Division, FreizeitMatch, Group, KoSlot, Match, Participation, Player,
                    PlayerAvailability, Team)
from tests.conftest import plaetze


@pytest.fixture()
def fremdschluessel(app):
    """SQLite prüft Fremdschlüssel nur auf Wunsch, Postgres in Produktion immer."""
    if _db.engine.dialect.name == "sqlite":
        _db.session.rollback()
        _db.session.execute(text("PRAGMA foreign_keys=ON"))


def _spiel(tournament, t1, t2, division_id=None, **felder):
    m = Match(division_id=division_id or tournament["division_id"],
              team1_id=tournament["teams"][t1], team2_id=tournament["teams"][t2], **felder)
    _db.session.add(m)
    _db.session.commit()
    return m.id


def _satz(mid):
    m = _db.session.get(Match, mid, populate_existing=True)
    return m.satz1score1, m.satz1score2


def _versteckte_felder(html, action):
    """Alle Eingaben eines Formulars, so wie der Browser sie abschicken würde."""
    formular = next(f for f in re.findall(r"<form.*?</form>", html, re.S) if action in f)
    daten = {}
    for tag in re.findall(r"<input[^>]*>", formular):
        name = re.search(r'name="([^"]+)"', tag)
        wert = re.search(r'value="([^"]*)"', tag)
        if name:
            daten[name[1]] = wert[1] if wert else ""
    for name, rumpf in re.findall(r'<select name="([^"]+)".*?>(.*?)</select>', formular, re.S):
        wahl = re.search(r'<option value="([^"]*)"[^>]*\bselected\b', rumpf)
        daten[name] = wahl[1] if wahl else "normal"
    return daten


# --- Speichern aus einer veralteten Seite ---

WEGE = [("/ko/edit", dict(is_ko=True, round_no=102, round_label="Finale")),
        ("/ko/plate34/edit", dict(is_ko=False, round_no=201)),
        ("/ko/plate913/edit", dict(is_ko=False, round_no=301))]


@pytest.mark.parametrize("pfad,felder", WEGE)
def test_nicht_mitgeschicktes_spiel_bleibt(auth_client, tournament, pfad, felder):
    mid = _spiel(tournament, "A1", "B1", satz1score1=6, satz1score2=4, **felder)
    auth_client.post(pfad, data={})
    assert _satz(mid) == (6, 4)


@pytest.mark.parametrize("pfad,felder", WEGE)
def test_inzwischen_eingetragenes_ergebnis_bleibt(auth_client, tournament, pfad, felder):
    """Die Seite zeigt das Spiel noch offen, jemand anderes hat es schon eingetragen."""
    if pfad == "/ko/plate913/edit" or pfad == "/ko/plate34/edit":
        _spiel(tournament, "A2", "B2", is_ko=True, round_no=102, round_label="Finale")
    mid = _spiel(tournament, "A1", "B1", **felder)
    daten = _versteckte_felder(auth_client.get("/ko").get_data(as_text=True), f'"{pfad}"')
    assert any(name.endswith(f"_{mid}_1") for name in daten)

    m = _db.session.get(Match, mid)
    m.satz1score1, m.satz1score2 = 6, 4
    _db.session.commit()
    auth_client.post(pfad, data=daten)
    assert _satz(mid) == (6, 4)


def test_ergebnis_laesst_sich_weiter_leeren(auth_client, tournament):
    mid = _spiel(tournament, "A1", "B1", is_ko=True, round_no=102, round_label="Finale",
                 satz1score1=6, satz1score2=4)
    daten = _versteckte_felder(auth_client.get("/ko").get_data(as_text=True), '"/ko/edit"')
    daten[f"s1_{mid}_1"] = daten[f"s1_{mid}_2"] = ""
    auth_client.post("/ko/edit", data=daten)
    assert _satz(mid) == (None, None)


def test_unveraendertes_ergebnis_behaelt_seinen_zeitpunkt(auth_client, tournament):
    """Sonst stünden nach jedem Speichern alle Spiele als „gerade eingetragen“ da."""
    frueher = datetime(2026, 5, 1, 10, 0)
    mid = _spiel(tournament, "A1", "B1", is_ko=True, round_no=102, round_label="Finale",
                 satz1score1=6, satz1score2=4, result_entered_at=frueher)
    daten = _versteckte_felder(auth_client.get("/ko").get_data(as_text=True), '"/ko/edit"')
    auth_client.post("/ko/edit", data=daten)
    assert _db.session.get(Match, mid, populate_existing=True).result_entered_at == frueher


def test_freizeit_runde_zwei_laesst_runde_eins_stehen(auth_client, tournament):
    team = [_db.session.get(Team, tournament["teams"][k]) for k in ("A1", "A2")]
    ids = []
    for runde in (1, 2):
        m = FreizeitMatch(round_no=runde, division_id=tournament["division_id"],
                          team1_player1_id=team[0].player1_id, team1_player2_id=team[0].player2_id,
                          team2_player1_id=team[1].player1_id, team2_player2_id=team[1].player2_id)
        _db.session.add(m)
        _db.session.commit()
        ids.append(m.id)
    for runde, mid in enumerate(ids, 1):
        auth_client.post(f"/freizeit?round={runde}", data={
            "save_results": "1", f"result_type_{mid}": "normal",
            f"satz1score1_{mid}": "6", f"satz1score2_{mid}": "3"})
    eins = _db.session.get(FreizeitMatch, ids[0], populate_existing=True)
    assert (eins.satz1score1, eins.satz1score2) == (6, 3)


# --- Löschen ---

def _spieler_in_anderer_kategorie(tournament):
    """A1-Spieler spielt zusätzlich in einer zweiten Kategorie, dort mit Ergebnis."""
    pid = _db.session.get(Team, tournament["teams"]["A1"]).player1_id
    div = Division(name="Zweite", scoring_format="best_of_3")
    _db.session.add(div)
    _db.session.flush()
    andere = [Player(first_name=n, last_name="Z", division_id=div.id) for n in "XYZ"]
    _db.session.add_all(andere)
    _db.session.flush()
    t1 = Team(name="Doppelstarter", division_id=div.id, player1_id=pid, player2_id=andere[0].id)
    t2 = Team(name="Gegner", division_id=div.id, player1_id=andere[1].id, player2_id=andere[2].id)
    _db.session.add_all([t1, t2])
    _db.session.flush()
    m = Match(division_id=div.id, round_no=1, team1_id=t1.id, team2_id=t2.id,
              satz1score1=6, satz1score2=0)
    _db.session.add(m)
    _db.session.commit()
    return pid, m.id


def test_spieler_mit_ergebnis_in_anderer_kategorie_bleibt(auth_client, tournament):
    pid, mid = _spieler_in_anderer_kategorie(tournament)
    html = auth_client.post(f"/players/delete/{pid}", follow_redirects=True).get_data(as_text=True)
    assert "Zweite" in html
    assert _db.session.get(Player, pid) is not None
    assert _satz(mid) == (6, 0)


def test_spieler_im_dreierteam_mit_verfuegbarkeit_loeschbar(
        auth_client, tournament, fremdschluessel):
    team = _db.session.get(Team, tournament["teams"]["A1"])
    dritter = Player(first_name="Dritt", last_name="Spieler", division_id=tournament["division_id"])
    _db.session.add(dritter)
    _db.session.flush()
    team.player3_id = dritter.id
    pid, bleibt = team.player1_id, {team.player2_id, dritter.id}
    _db.session.add(PlayerAvailability(player_id=pid, date=date.today()))
    _db.session.commit()

    auth_client.post(f"/players/delete/{pid}")
    team = _db.session.get(Team, tournament["teams"]["A1"], populate_existing=True)
    assert {team.player1_id, team.player2_id} == bleibt and team.player3_id is None
    assert Player.query.filter_by(id=pid).count() == 0


def test_gruppe_mit_teams_loeschbar(auth_client, tournament, fremdschluessel):
    gid = _db.session.get(Team, tournament["teams"]["A1"]).group_id
    auth_client.post(f"/groups/delete/{gid}")
    assert Group.query.filter_by(id=gid).count() == 0
    assert _db.session.get(Team, tournament["teams"]["A1"], populate_existing=True).group_id is None


@pytest.mark.parametrize("inhalt", ["reservierung", "anmeldung"])
def test_kategorie_mit_resten_loeschbar(auth_client, tournament, fremdschluessel, inhalt):
    div = Division(name="Nur Reste")
    _db.session.add(div)
    _db.session.flush()
    if inhalt == "reservierung":
        _db.session.add(KoSlot(division_id=div.id, round_no=102, label="Finale"))
    else:
        pid = _db.session.get(Team, tournament["teams"]["A1"]).player1_id
        _db.session.add(Participation(player_id=pid, division_id=div.id))
    _db.session.commit()
    did = div.id
    antwort = auth_client.post(f"/divisions/delete/{did}", data={"force": "0"},
                               follow_redirects=True)
    assert "enthält noch Daten" in antwort.get_data(as_text=True)
    auth_client.post(f"/divisions/delete/{did}", data={"force": "1"})
    assert Division.query.filter_by(id=did).count() == 0


# --- Rückfrage vor dem Löschen aller Spiele ---

def test_zuruecksetzen_und_erzeugen_fragen_mit_zahl_nach(auth_client, tournament):
    _spiel(tournament, "A1", "A2", round_no=1, satz1score1=6, satz1score2=1)
    _spiel(tournament, "A3", "A4", round_no=1)
    _spiel(tournament, "A1", "B1", round_no=102, is_ko=True, satz1score1=6, satz1score2=1)
    html = auth_client.get("/schedule").get_data(as_text=True)
    for route in ("/schedule/generate", "/schedule/reset"):
        tag = re.search(rf"<form[^>]*{route}\"[^>]*>", html)[0]
        assert "confirm(" in tag and "3 Spiele" in tag and "2 " in tag


def test_ohne_spiele_keine_rueckfrage(auth_client, tournament):
    html = auth_client.get("/schedule").get_data(as_text=True)
    assert "confirm(" not in re.search(r'<form[^>]*/schedule/generate"[^>]*>', html)[0]


def test_gesamtplan_schuetzt_auch_endrundenergebnisse(auth_client, tournament):
    plaetze("1")
    mid = _spiel(tournament, "A1", "B1", round_no=102, is_ko=True, satz1score1=6, satz1score2=1)
    auth_client.post("/schedule/plan-all", data={
        "start_date": "2026-06-01", "start_time": "09:00", "duration": "60"})
    assert _satz(mid) == (6, 1)


# --- Weiterleitungen ---

@pytest.mark.parametrize("ziel", ["https://example.org/", "//example.org/", r"/\example.org",
                                  "javascript:alert(1)", "/\t/example.org"])
def test_kategoriewechsel_leitet_nicht_nach_aussen(auth_client, tournament, ziel):
    rv = auth_client.post("/division/select", data={
        "division_id": tournament["division_id"], "next": ziel})
    assert rv.headers["Location"] == "/"


@pytest.mark.parametrize("ziel", ["/ko?x=1", "http://localhost/schedule"])
def test_kategoriewechsel_behaelt_eigene_ziele(auth_client, tournament, ziel):
    rv = auth_client.post("/division/select", data={
        "division_id": tournament["division_id"], "next": ziel})
    assert rv.headers["Location"] == ziel


def test_ergebnisseite_verlinkt_nicht_nach_aussen(auth_client, tournament):
    mid = _spiel(tournament, "A1", "A2", round_no=1)
    html = auth_client.get(f"/match/{mid}?next=https://example.org/").get_data(as_text=True)
    assert 'href="https://example.org' not in html
    assert 'name="next" value="https://example.org' not in html
    for pfad in (f"/match/{mid}", f"/match/{mid}/edit_time"):
        rv = auth_client.post(pfad, data={"next": "https://example.org/"})
        assert "example.org" not in rv.headers["Location"]


def test_wer_keine_spiele_hat_ist_trotz_spielplan_loeschbar(auth_client, tournament, fremdschluessel):
    _spiel(tournament, "A1", "B1", round_no=1)
    frei = Player(first_name="Ohne", last_name="Spiel")
    _db.session.add(frei)
    _db.session.commit()
    pid = frei.id
    gebunden = _db.session.get(Team, tournament["teams"]["A1"]).player1_id

    html = auth_client.get("/players").get_data(as_text=True)
    knopf = {p: re.search(rf'/players/delete/{p}".*?</form>', html, re.S)[0] for p in (pid, gebunden)}
    assert "disabled" not in knopf[pid] and "disabled" in knopf[gebunden]

    for spieler in (pid, gebunden):
        auth_client.post(f"/players/delete/{spieler}")
    assert Player.query.filter_by(id=pid).count() == 0
    assert Player.query.filter_by(id=gebunden).count() == 1
