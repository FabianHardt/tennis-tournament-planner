"""Gruppen auslosen: Setzliste, Vereinstrennung, Vorschau und Übernehmen."""
import random
import re
from collections import Counter
from types import SimpleNamespace

import pytest

from tennis.extensions import db
from tennis.models import Group, Match, Player, Team
from tennis.planung import gruppenauslosung


def _team(nr, *vereine, setzplatz=None):
    spieler = [SimpleNamespace(club_name=v) for v in (*vereine, None, None)[:2]]
    return SimpleNamespace(id=nr, setzplatz=setzplatz, player1=spieler[0], player2=spieler[1], player3=None)


def _gruppen(anzahl):
    return [SimpleNamespace(id=100 + nr) for nr in range(anzahl)]


def _doppelte(teams, zuordnung):
    return [treffer for g in set(zuordnung.values())
            for treffer in gruppenauslosung.gleiche_vereine([t for t in teams if zuordnung[t.id] == g])]


@pytest.mark.parametrize("trennen", [True, False])
@pytest.mark.parametrize("n_teams, n_gruppen", [(2, 2), (7, 2), (9, 4), (16, 4), (17, 8)])
def test_gruppen_gleich_gross_und_gesetzte_getrennt(n_teams, n_gruppen, trennen):
    teams = [_team(nr, f"V{nr % 3}", setzplatz=nr if nr <= n_gruppen else None) for nr in range(1, n_teams + 1)]
    for start in range(20):
        zuordnung = gruppenauslosung.lose(teams, _gruppen(n_gruppen), trennen, random.Random(start))
        groessen = Counter(zuordnung.values())
        assert zuordnung.keys() == {t.id for t in teams} and len(groessen) == n_gruppen
        assert max(groessen.values()) - min(groessen.values()) <= 1
        assert len({zuordnung[nr] for nr in range(1, n_gruppen + 1)}) == n_gruppen


def test_gleiche_vereine_werden_getrennt_wenn_es_aufgeht():
    teams = [_team(nr, f"V{nr % 4}", f"V{nr % 4}", setzplatz=nr if nr <= 4 else None) for nr in range(1, 17)]
    for start in range(20):
        assert not _doppelte(teams, gruppenauslosung.lose(teams, _gruppen(4), True, random.Random(start)))


def test_geht_es_nicht_auf_bleiben_so_wenige_wie_moeglich():
    teams = [_team(nr, "TC Muster" if nr <= 5 else None) for nr in range(1, 13)]
    for start in range(20):
        doppelt = _doppelte(teams, gruppenauslosung.lose(teams, _gruppen(4), True, random.Random(start)))
        assert [(verein, len(dabei)) for verein, dabei in doppelt] == [("TC Muster", 2)]


def test_ein_team_zaehlt_zu_jedem_seiner_vereine():
    a, b, c = _team(1, "TC Nord", "TC Süd"), _team(2, "tc nord e.V."), _team(3, "TC Süd")
    assert gruppenauslosung.gleiche_vereine([a, b, c]) == [("TC Nord", [a, b]), ("TC Süd", [a, c])]
    assert gruppenauslosung.gleiche_vereine([_team(4), _team(5, " ")]) == []


def test_jede_gruppe_kann_den_ersten_gesetzten_und_das_ueberzaehlige_team_bekommen():
    teams = [_team(nr, setzplatz=1 if nr == 1 else None) for nr in range(1, 10)]
    lose = [gruppenauslosung.lose(teams, _gruppen(4), True, random.Random(start)) for start in range(100)]
    assert len({z[1] for z in lose}) == 4
    assert len({Counter(z.values()).most_common(1)[0][0] for z in lose}) == 4


def _gruppe_je_team():
    db.session.expire_all()
    return {t.id: t.group_id for t in Team.query}


def _zuordnung(antwort):
    text = antwort.get_data(as_text=True)
    return re.search(r'name="zuordnung" value="([^"]+)"', text).group(1), text


def _meldungen(client):
    with client.session_transaction() as sess:
        return " ".join(text for _art, text in sess.pop("_flashes", []))


def test_vorschau_speichert_nur_die_setzliste(auth_client, tournament):
    t, vorher = tournament["teams"], _gruppe_je_team()
    assert "Setzplatz 2" in auth_client.get("/groups/auslosen").get_data(as_text=True)
    _, text = _zuordnung(auth_client.post("/groups/auslosen", data={
        "setzplatz": [t["A2"], t["A1"]], "vereine_trennen": "on"}))
    assert "Nr. 1" in text and "bisherige Zuordnung ersetzt" in text
    assert _gruppe_je_team() == vorher
    assert {x.id: x.setzplatz for x in Team.query if x.setzplatz} == {t["A2"]: 1, t["A1"]: 2}
    auth_client.post("/groups/auslosen", data={"vereine_trennen": "1"})
    db.session.expire_all()
    assert Team.query.filter(Team.setzplatz.isnot(None)).count() == 2, "Neu losen behält die Setzliste"
    auth_client.post("/groups/auslosen", data={"setzplatz": ["", ""]})
    db.session.expire_all()
    assert Team.query.filter(Team.setzplatz.isnot(None)).count() == 0


def test_tauschen_und_uebernehmen(auth_client, tournament):
    zuordnung, _ = _zuordnung(auth_client.post("/groups/auslosen", data={"setzplatz": ["", ""]}))
    gelost = dict(tuple(map(int, teil.split(":"))) for teil in zuordnung.split(","))
    eins = next(iter(gelost))
    zwei = next(team for team, gruppe in gelost.items() if gruppe != gelost[eins])
    zuordnung, _ = _zuordnung(auth_client.post("/groups/auslosen/tauschen", data={
        "zuordnung": zuordnung, "team1": eins, "team2": zwei}))
    auth_client.post("/groups/auslosen/uebernehmen", data={"zuordnung": zuordnung})
    assert _gruppe_je_team() == gelost | {eins: gelost[zwei], zwei: gelost[eins]}


def test_tausch_in_derselben_gruppe_aendert_nichts(auth_client, tournament):
    zuordnung, _ = _zuordnung(auth_client.post("/groups/auslosen"))
    eins = zuordnung.split(":")[0]
    danach, text = _zuordnung(auth_client.post("/groups/auslosen/tauschen", data={
        "zuordnung": zuordnung, "team1": eins, "team2": eins}))
    assert danach == zuordnung and "verschiedenen Gruppen" in text


def test_vorschau_nennt_gleiche_vereine_und_zwei_gesetzte(auth_client, tournament):
    t = tournament["teams"]
    for spieler in Player.query:
        spieler.club_name = "TC Muster"
    for nr, team in enumerate((t["A1"], t["A2"]), 1):
        db.session.get(Team, team).setzplatz = nr
    db.session.commit()
    bisher = ",".join(f"{team}:{gruppe}" for team, gruppe in _gruppe_je_team().items())
    daten = {"zuordnung": bisher, "team1": t["A3"], "team2": t["B3"]}
    _, text = _zuordnung(auth_client.post("/groups/auslosen/tauschen", data=daten | {"vereine_trennen": "1"}))
    assert "mehrere Teams von TC Muster" in text and "Gruppe A: mehrere gesetzte Teams" in text
    _, text = _zuordnung(auth_client.post("/groups/auslosen/tauschen", data=daten))
    assert "mehrere Teams von" not in text


@pytest.mark.parametrize("kaputt", ["", "1:x", "1:2:3", "999:1"])
def test_veraltete_oder_kaputte_vorschau_wird_abgelehnt(auth_client, tournament, kaputt):
    vorher = _gruppe_je_team()
    auth_client.post("/groups/auslosen/uebernehmen", data={"zuordnung": kaputt})
    assert "neu auslosen" in _meldungen(auth_client)
    assert _gruppe_je_team() == vorher


def test_setzliste_lehnt_doppelte_und_fremde_teams_ab(auth_client, tournament):
    a1 = tournament["teams"]["A1"]
    auth_client.post("/groups/auslosen", data={"setzplatz": [a1, a1]})
    assert "mehrfach" in _meldungen(auth_client)
    auth_client.post("/groups/auslosen", data={"setzplatz": [a1, 999]})
    assert "geändert" in _meldungen(auth_client)
    assert Team.query.filter(Team.setzplatz.isnot(None)).count() == 0


def test_mit_spielplan_gesperrt(auth_client, tournament):
    zuordnung, _ = _zuordnung(auth_client.post("/groups/auslosen"))
    vorher, t = _gruppe_je_team(), tournament["teams"]
    db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["A2"]))
    db.session.commit()
    auth_client.get("/groups/auslosen")
    assert "Spielplan" in _meldungen(auth_client)
    for pfad in ("auslosen", "auslosen/tauschen", "auslosen/uebernehmen"):
        auth_client.post(f"/groups/{pfad}", data={"zuordnung": zuordnung})
        assert "Spielplan" in _meldungen(auth_client)
    assert _gruppe_je_team() == vorher


def test_braucht_gruppen_und_genug_teams(auth_client, tournament):
    db.session.add_all(Group(name=f"Gruppe {nr}", division_id=tournament["division_id"]) for nr in range(7))
    db.session.commit()
    auth_client.get("/groups/auslosen")
    assert "so viele Teams wie Gruppen" in _meldungen(auth_client)
    Team.query.update({"group_id": None})
    Group.query.delete()
    db.session.commit()
    auth_client.get("/groups/auslosen")
    assert "zwei Gruppen anlegen" in _meldungen(auth_client)


# --- Empfehlung nach LK ------------------------------------------------------------------------

def _mit_lk(nr, *lks):
    spieler = [SimpleNamespace(lk=lk) for lk in lks] + [None] * (3 - len(lks))
    return SimpleNamespace(id=nr, player1=spieler[0], player2=spieler[1], player3=spieler[2])


@pytest.mark.parametrize("lks, schnitt, ohne", [
    ((12.3, 9.8), 11.05, 0), ((10, 11, 12.1), 11.03, 0), ((8.5, None), 8.5, 1), ((None, None), None, 2), ((7.0,), 7, 0)])
def test_team_lk_ist_der_durchschnitt_der_bekannten(lks, schnitt, ohne):
    lk, fehlend = gruppenauslosung.team_lk(_mit_lk(1, *lks))
    assert (lk, len(fehlend)) == (schnitt, ohne)


def test_empfehlung_niedrigste_lk_zuerst_und_nennt_gleichauf_und_fehlende():
    teams = [_mit_lk(1, 20, 20), _mit_lk(2, None, None), _mit_lk(3, 5, 7), _mit_lk(4, 9, None), _mit_lk(5, 8, 10)]
    e = gruppenauslosung.empfehlung(teams, 2)
    assert [(t.id, lk, len(ohne)) for t, lk, ohne in e.plaetze] == [(3, 6, 0), (4, 9, 1)]
    assert [t.id for t, _lk, _ohne in e.gleichauf] == [5] and [t.id for t in e.ohne_lk] == [2]
    assert gruppenauslosung.empfehlung(teams[1:2], 2) == ([], [], teams[1:2])
    assert len(gruppenauslosung.empfehlung(teams, 8).plaetze) == 4


def _ausgewaehlt(html):
    return [int(nr) for nr in re.findall(r'<option value="(\d+)" selected', html)]


def test_empfehlung_fuellt_die_setzliste_und_speichert_erst_beim_auslosen(auth_client, tournament):
    t = tournament["teams"]
    assert "Noch bei keinem Team" in auth_client.get("/groups/auslosen").get_data(as_text=True)
    for name, lks in (("B3", (6, 7)), ("A2", (9.5, None)), ("A1", (15, 15))):
        team = db.session.get(Team, t[name])
        team.player1.lk, team.player2.lk = lks
    db.session.get(Team, t["A1"]).setzplatz = 1
    db.session.commit()
    html = auth_client.get("/groups/auslosen").get_data(as_text=True)
    assert _ausgewaehlt(html) == [t["A1"]] and "LK 6,50" in html
    assert f"LK fehlt bei {db.session.get(Team, t['A2']).player2.name}" in html and "Nicht berücksichtigt" in html
    html = auth_client.get("/groups/auslosen?setzliste=lk&vereine=0").get_data(as_text=True)
    assert _ausgewaehlt(html) == [t["B3"], t["A2"]] and 'name="vereine_trennen" checked' not in html
    db.session.expire_all()
    assert [x.id for x in Team.query if x.setzplatz] == [t["A1"]]
    auth_client.post("/groups/auslosen", data={"setzplatz": _ausgewaehlt(html)})
    db.session.expire_all()
    assert {x.id: x.setzplatz for x in Team.query if x.setzplatz} == {t["B3"]: 1, t["A2"]: 2}


# --- Live-Auslosung ----------------------------------------------------------------------------

def _gezogen(html):
    lose = re.findall(r'data-nr="(\d+)" data-name="([^"]+)" data-gruppe="([^"]+)"', html)
    return [(team, gruppe) for _nr, team, gruppe in sorted(lose, key=lambda los: int(los[0]))]


def test_live_auslosung_zeigt_das_gespeicherte_ergebnis_gesetzte_zuerst(auth_client, tournament):
    t = tournament["teams"]
    db.session.get(Team, t["B3"]).setzplatz = 1
    db.session.get(Team, t["A2"]).setzplatz = 2
    db.session.commit()
    pfad = f"/groups/auslosung/{tournament['division_id']}"
    gezogen = _gezogen(auth_client.get(pfad).get_data(as_text=True))
    assert gezogen[:2] == [("Golf", "Gruppe B"), ("Bravo", "Gruppe A")]
    assert dict(gezogen) == {team.name: team.group.name for team in Team.query}
    assert _gezogen(auth_client.get(pfad).get_data(as_text=True)) == gezogen


def test_live_auslosung_wird_nur_vor_dem_spielplan_angeboten(auth_client, tournament):
    pfad, t = f"/groups/auslosung/{tournament['division_id']}", tournament["teams"]
    for seite in ("/groups", "/anzeigetafel"):
        assert pfad in auth_client.get(seite).get_data(as_text=True)
    db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["A2"]))
    db.session.commit()
    for seite in ("/groups", "/anzeigetafel"):
        assert pfad not in auth_client.get(seite).get_data(as_text=True)


def test_ohne_fertige_gruppen_keine_live_auslosung(auth_client, tournament):
    db.session.get(Team, tournament["teams"]["A1"]).group_id = None
    db.session.commit()
    assert auth_client.get(f"/groups/auslosung/{tournament['division_id']}").status_code == 404
    assert auth_client.get("/groups/auslosung/999").status_code == 404
    assert "/groups/auslosung/" not in auth_client.get("/groups").get_data(as_text=True)
