"""„Sicher weiter“, „nicht mehr möglich“ und der Satz in „Mein Spielplan“ (#138)."""
import random
import re
from datetime import datetime
from itertools import product
from types import SimpleNamespace

import pytest

from tennis.extensions import db
from tennis.models import Division, Group, KoSlot, Match, Player, Setting, Team
from tennis.routes.ko import generate_ko_matches, get_group_standings, trost_paarungen
from tennis.wertung import tabellen, weiterkommen
from tennis.wertung.weiterkommen import OFFEN, SICHER, UNMOEGLICH

SIEG, KNAPP, NIEDERLAGE = (6, 0, 6, 0), (7, 6, 7, 6), (0, 6, 0, 6)
KAMPFLOS, REMIS = "walkover_team1", (6, 4, 4, 6)
A_PAARE = [("A1", "A2"), ("A3", "A4"), ("A1", "A3"), ("A2", "A4"), ("A1", "A4"), ("A2", "A3")]


def _setze(ziel, ergebnis):
    if isinstance(ergebnis, str):
        ziel.result_type = ergebnis
    elif ergebnis:
        ziel.satz1score1, ziel.satz1score2, ziel.satz2score1, ziel.satz2score2 = ergebnis


@pytest.fixture()
def gruppe_a(tournament):
    """`gruppe_a({("A1", "A2"): SIEG, …})` legt alle Spiele der Gruppe A an, ohne Eintrag offen."""
    def anlegen(ergebnisse):
        Match.query.delete()
        for t1, t2 in A_PAARE:
            m = Match(round_no=1, division_id=tournament["division_id"],
                      team1_id=tournament["teams"][t1], team2_id=tournament["teams"][t2])
            _setze(m, ergebnisse.get((t1, t2)))
            db.session.add(m)
        db.session.commit()
        lagen = weiterkommen.lagen(_division(tournament))
        return {k: lagen.get(tid) for k, tid in tournament["teams"].items() if k[0] == "A"}
    return anlegen


def _division(tournament):
    return db.session.get(Division, tournament["division_id"])


def _team(tournament, key):
    return db.session.get(Team, tournament["teams"][key])


def _satz(tournament, key):
    return weiterkommen.ausblick(_team(tournament, key))["satz"]


def _unentschieden(erlaubt):
    db.session.add(Setting(key="draws_allowed", value="true" if erlaubt else "false"))
    db.session.commit()


def _reale_plaetze(division, team_ids, ergebnisse):
    """Plätze je Team über alle Ausgänge, gerechnet nur mit der Tabelle selbst."""
    spiele = Match.query.filter(Match.team1_id.in_(team_ids)).all()
    offen = [m for m in spiele if not m.is_completed]
    plaetze = {tid: set() for tid in team_ids}
    for ausgang in product(ergebnisse, repeat=len(offen)):
        gedacht = []
        for m, ergebnis in zip(offen, ausgang):
            g = SimpleNamespace(team1_id=m.team1_id, team2_id=m.team2_id, result_type="normal",
                                satz1score1=None, satz1score2=None)
            _setze(g, ergebnis)
            gedacht.append(g)
        tabelle = tabellen.compute_standings(
            division.id, team_ids=team_ids, matches=[m for m in spiele if m.is_completed] + gedacht)
        for platz, zeile in enumerate(tabelle, 1):
            plaetze[zeile.team_id].add(platz)
    return plaetze


@pytest.mark.parametrize("remis", (False, True))
def test_gegenprobe_mit_allen_ausgaengen(gruppe_a, tournament, remis):
    _unentschieden(remis)
    moeglich = [SIEG, KNAPP, NIEDERLAGE, (6, 7, 6, 7), KAMPFLOS, "retirement_team2"]
    if remis:
        moeglich.append(REMIS)
    zufall = random.Random(138)
    gesehen = set()
    for _ in range(30):
        offen = zufall.sample(A_PAARE, zufall.choice((1, 2, 3)))
        lagen = gruppe_a({p: zufall.choice(moeglich) for p in A_PAARE if p not in offen})
        ids = [tournament["teams"][k] for k in lagen]
        plaetze = _reale_plaetze(_division(tournament), ids, moeglich)
        for key, lage in lagen.items():
            real = plaetze[tournament["teams"][key]]
            gesehen.add(lage.status)
            assert lage.bester <= min(real) and max(real) <= lage.schlechtester
            if lage.status == SICHER:
                assert max(real) <= 2
            elif lage.status == UNMOEGLICH:
                assert min(real) > 2
    assert gesehen == {SICHER, UNMOEGLICH, OFFEN}


def test_direkter_vergleich_entscheidet_bei_gleichen_punkten(gruppe_a, tournament):
    _unentschieden(True)
    # Mit einem Unentschieden steht A2 wie A3 bei 3 Punkten, hat aber gegen A3 gewonnen.
    lagen = gruppe_a({("A1", "A2"): SIEG, ("A1", "A3"): REMIS, ("A1", "A4"): SIEG,
                      ("A2", "A3"): KNAPP, ("A3", "A4"): SIEG})
    assert lagen["A1"].status == SICHER and lagen["A4"].status == UNMOEGLICH
    assert _satz(tournament, "A2") == (
        "Mit einem Sieg oder Unentschieden im letzten Spiel seid ihr sicher weiter.")


def test_dreiergleichstand_haengt_an_den_saetzen(gruppe_a, tournament):
    _unentschieden(False)
    # Gewinnt A3 gegen A1, stehen A1, A2 und A3 mit je 4 Punkten im Kreis.
    lagen = gruppe_a({("A1", "A2"): SIEG, ("A2", "A3"): SIEG, ("A1", "A4"): SIEG,
                      ("A2", "A4"): SIEG, ("A3", "A4"): SIEG})
    assert lagen["A3"].status == OFFEN
    assert _satz(tournament, "A3") == (
        "Mit einem Sieg im letzten Spiel könnt ihr es schaffen. Bei gleichen Punkten "
        "entscheidet dann das Satzverhältnis.")
    assert _satz(tournament, "A1") == "Mit einem Sieg im letzten Spiel seid ihr sicher weiter."
    assert _satz(tournament, "A2").startswith("Eure Gruppenspiele sind vorbei.")
    assert _satz(tournament, "A4") == (
        "Die Endrunde ist nicht mehr möglich. Für euch geht es in der Trostrunde weiter.")


def test_kampfloser_sieg_zaehlt_wie_ein_sieg(gruppe_a):
    _unentschieden(False)
    lagen = gruppe_a({("A1", "A2"): KAMPFLOS, ("A1", "A3"): KAMPFLOS, ("A1", "A4"): KAMPFLOS})
    assert lagen["A1"].status == SICHER


def test_unentschieden_nur_wenn_erlaubt(gruppe_a, tournament):
    ergebnisse = {("A1", "A2"): SIEG, ("A1", "A3"): SIEG, ("A1", "A4"): SIEG,
                  ("A2", "A4"): SIEG, ("A3", "A4"): REMIS}
    # A2 hat 2 Punkte, A3 einen: Ein Unentschieden reicht A2.
    _unentschieden(True)
    gruppe_a(ergebnisse)
    assert _satz(tournament, "A2") == (
        "Mit einem Sieg oder Unentschieden im letzten Spiel seid ihr sicher weiter.")
    Setting.query.filter_by(key="draws_allowed").one().value = "false"
    db.session.commit()
    assert _satz(tournament, "A2") == "Mit einem Sieg im letzten Spiel seid ihr sicher weiter."


def test_braucht_hilfe(gruppe_a, tournament):
    _unentschieden(False)
    # A3 kommt höchstens auf 2 Punkte. Das reicht nur, wenn A2 gegen A4 verliert.
    gruppe_a({("A1", "A2"): SIEG, ("A1", "A3"): SIEG, ("A2", "A3"): SIEG, ("A1", "A4"): SIEG})
    assert _satz(tournament, "A3").startswith(
        "Ihr könnt es noch schaffen, braucht aber Hilfe aus den anderen Spielen.")


def test_einzel_wird_mit_du_angesprochen(gruppe_a, tournament):
    _division(tournament).discipline = "Herren Einzel"
    gruppe_a({("A1", "A2"): SIEG, ("A1", "A3"): SIEG, ("A1", "A4"): SIEG})
    assert _satz(tournament, "A1") == "Du bist sicher in der Endrunde."


def test_ohne_vollstaendigen_spielplan_keine_aussage(gruppe_a, tournament):
    gruppe_a({("A1", "A2"): SIEG, ("A1", "A3"): SIEG, ("A1", "A4"): SIEG})
    db.session.delete(Match.query.filter_by(team1_id=tournament["teams"]["A2"]).first())
    db.session.commit()
    assert weiterkommen.lagen(_division(tournament)) == {}


def test_zu_viele_offene_spiele_und_ausgeschaltete_endrunde(gruppe_a, tournament):
    _unentschieden(True)
    assert set(gruppe_a({}).values()) == {None}
    gruppe_a(dict.fromkeys(A_PAARE, SIEG))
    assert weiterkommen.lagen(_division(tournament))
    db.session.add(Setting(key="ko_enabled", value="false"))
    db.session.commit()
    assert weiterkommen.lagen(_division(tournament)) == {}


def test_ungerade_gruppenzahl_hat_keine_endrunde(gruppe_a, tournament):
    db.session.add(Group(name="Gruppe C", division_id=tournament["division_id"]))
    gruppe_a(dict.fromkeys(A_PAARE, SIEG))
    assert weiterkommen.lagen(_division(tournament)) == {}


def test_nach_der_auslosung_gilt_das_tableau(gruppe_a, tournament):
    gruppe_a(dict.fromkeys(A_PAARE, SIEG))
    teams = tournament["teams"]
    db.session.add(Match(round_no=101, is_ko=True, round_label="Halbfinale 1",
                         division_id=tournament["division_id"],
                         team1_id=teams["A4"], team2_id=teams["B1"]))
    db.session.commit()
    marken = weiterkommen.kennzeichen(_division(tournament))
    assert marken[teams["A4"]] == SICHER and marken[teams["A1"]] == UNMOEGLICH
    assert weiterkommen.ausblick(_team(tournament, "A1")) is None


@pytest.mark.parametrize("groessen", ((3, 3), (3, 4), (4, 4), (5, 5), (4, 5), (6, 6), (2, 2), (2, 3)))
def test_ankuendigung_passt_zur_echten_trostrunde(app, groessen):
    division = Division(name="Groessen", ko_per_group=2)
    db.session.add(division)
    db.session.flush()
    for nr, groesse in enumerate(groessen):
        gruppe = Group(name=f"Gruppe {'AB'[nr]}", division_id=division.id)
        db.session.add(gruppe)
        db.session.flush()
        teams = []
        for i in range(groesse):
            p = Player(first_name=f"P{i}", last_name="X")
            db.session.add(p)
            db.session.flush()
            teams.append(Team(name=f"{nr}-{i}", division_id=division.id, group_id=gruppe.id,
                              player1_id=p.id, player2_id=p.id))
        db.session.add_all(teams)
        db.session.flush()
        db.session.add_all(
            Match(round_no=1, division_id=division.id, team1_id=a.id, team2_id=b.id,
                  satz1score1=6, satz1score2=0)
            for i, a in enumerate(teams) for b in teams[i + 1:])
    db.session.commit()

    tabellen_ = get_group_standings(division.id)
    im_ko = {m[s] for m in generate_ko_matches(tabellen_, 2) for s in ("team1_id", "team2_id")}
    trost = {tid for *_, a, b in trost_paarungen(tabellen_, 2) for tid in (a, b)}
    alle = {t.id: t for t in Team.query.filter_by(division_id=division.id)}
    rest = alle.keys() - im_ko - trost
    for tid, team in alle.items():
        satz = weiterkommen.ausblick(team)["satz"]
        assert ("sicher" in satz) == (tid in im_ko)
        assert ("Trostrunde" in satz) == (tid in trost)
        assert ("weiteren Plätze" in satz) == (tid in rest and len(rest) >= 2)


def test_spielplan_kennzeichnet_teams(gruppe_a, tournament, client):
    _unentschieden(False)
    gruppe_a({("A1", "A2"): SIEG, ("A1", "A3"): SIEG, ("A2", "A3"): SIEG, ("A1", "A4"): SIEG,
              ("A2", "A4"): SIEG})
    html = client.get("/schedule/board").get_data(as_text=True)
    zeilen = {k: re.search(rf"<td>{k}.*?</td>", html, re.S).group(0)
              for k in ("Alpha", "Bravo", "Charlie")}
    assert "sicher weiter" in zeilen["Alpha"] and "sicher weiter" in zeilen["Bravo"]
    assert "nicht mehr möglich" in zeilen["Charlie"]


def test_mein_spielplan_zeigt_satz_und_weg_ohne_platz(gruppe_a, tournament, client):
    _unentschieden(False)
    gruppe_a({("A1", "A2"): SIEG, ("A2", "A3"): SIEG, ("A1", "A4"): SIEG,
              ("A2", "A4"): SIEG, ("A3", "A4"): SIEG})
    for nr, (label, zeit) in enumerate((("Halbfinale 1", datetime(2026, 8, 15, 14)),
                                        ("Halbfinale 2", datetime(2026, 8, 15, 15, 30)),
                                        ("Finale", datetime(2026, 8, 16, 11)))):
        db.session.add(KoSlot(division_id=tournament["division_id"], round_no=101 + nr // 2,
                              label=label, start_time=zeit, court="Centercourt"))
    db.session.commit()
    pid = _team(tournament, "A1").player1_id
    html = client.get(f"/mein-spielplan?player_id={pid}").get_data(as_text=True)
    assert "Mit einem Sieg im letzten Spiel seid ihr sicher weiter." in html
    assert re.search(r"Als Gruppenerster.*?Halbfinale: Samstag, 15\.08\., gegen 14 Uhr"
                     r".*?Finale: Sonntag, 16\.08\., gegen 11 Uhr"
                     r".*?Als Gruppenzweiter.*?gegen 15:30 Uhr", html, re.S)
    assert "Voraussichtlich" in html and "Centercourt" not in html

    # Wer ausgeschieden ist, bekommt keinen Weg ins Finale mehr gezeigt.
    assert weiterkommen.ausblick(_team(tournament, "A4"))["wege"] == []


def test_weg_steht_schon_vor_dem_ersten_spiel(tournament):
    db.session.add(KoSlot(division_id=tournament["division_id"], round_no=101,
                          label="Halbfinale 2", start_time=datetime(2026, 8, 15, 14)))
    db.session.commit()
    aussicht = weiterkommen.ausblick(_team(tournament, "A1"))
    assert aussicht["satz"] is None
    assert [w["platz"] for w in aussicht["wege"]] == ["Als Gruppenzweiter"]
