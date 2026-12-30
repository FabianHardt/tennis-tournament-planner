"""Je Spielmodus ein ganzes Turnier über die HTTP-Endpunkte der Oberfläche, samt Terminplanung.

Die Schritte von Gruppenphase und Endrunde ohne Termine prüft test_tournament_flow.py.
"""
from collections import Counter
from datetime import datetime, timedelta

import pytest
from flask import template_rendered

from tennis.extensions import db
from tennis.models import (Division, FreizeitMatch, Match, Participation, Player, Setting,
                           SwissMatch, Team)
from tennis.wertung import endstand, tabellen
from tests.conftest import plaetze

DAUER = 60
#: Wer weiter vorn steht, gewinnt jedes Spiel.
STAERKE = ["A1", "B1", "A2", "B2", "A3", "B3", "A4", "B4"]


@pytest.fixture()
def besetzung(auth_client, tournament):
    plaetze("Platz 1, Platz 2")
    for schluessel in ("swiss_enabled", "freizeit_enabled"):
        db.session.add(Setting(key=schluessel, value="true"))
    db.session.commit()
    return {tid: STAERKE.index(name) for name, tid in tournament["teams"].items()}


def _sende(client, pfad, **daten):
    """Abschicken und jede Warnung der App als Fehler werten."""
    antwort = client.post(pfad, data=daten, follow_redirects=True)
    html = antwort.get_data(as_text=True)
    assert antwort.status_code == 200
    for art in ("warning", "danger", "error"):
        assert f"alert-{art}" not in html, html[html.index(f"alert-{art}"):][:400]
    assert "alert-success" in html


def _beginn(in_tagen, vorsilbe=""):
    tag = datetime.now() + timedelta(days=in_tagen)
    felder = dict(start_date=f"{tag:%Y-%m-%d}", start_time="09:00", duration=DAUER)
    return {vorsilbe + name: wert for name, wert in felder.items()}


def _saetze(muster, spiel, erstes_gewinnt):
    """Drei Sätze, damit alle Felder durchlaufen; `muster` bildet Satz und Seite auf den Feldnamen ab."""
    sieger = [(6, 3), (4, 6), (6, 2)]
    return {muster.format(satz=nr, seite=seite, id=spiel.id): punkte
            for nr, satz in enumerate(sieger, 1)
            for seite, punkte in enumerate(satz if erstes_gewinnt else satz[::-1], 1)}


def _pruefe_termine(spiele, teilnehmer):
    """Alle Spiele haben Zeit und Platz, nichts ist doppelt belegt."""
    assert all(s.start_time and s.court for s in spiele)
    belegt = Counter()
    for s in spiele:
        belegt[s.start_time, s.court] += 1
        for wer in teilnehmer(s):
            belegt[s.start_time, wer] += 1
    assert max(belegt.values()) == 1
    for ort in {s.court for s in spiele}:
        zeiten = sorted(s.start_time for s in spiele if s.court == ort)
        assert all(b - a >= timedelta(minutes=DAUER) for a, b in zip(zeiten, zeiten[1:]))


def _teams(spiel):
    return spiel.team1_id, spiel.team2_id


def _spiele_gruppenphase(client, staerke):
    _sende(client, "/schedule/generate")
    _sende(client, "/schedule/plan", **_beginn(1))
    for m in Match.query.order_by(Match.start_time, Match.id).all():
        _sende(client, f"/match/{m.id}", result_type="normal",
               **_saetze("satz{satz}score{seite}", m, staerke[m.team1_id] < staerke[m.team2_id]))


def test_gruppenphase(auth_client, tournament, besetzung):
    _spiele_gruppenphase(auth_client, besetzung)

    spiele = Match.query.all()
    paarungen = {frozenset(_teams(m)) for m in spiele}
    nummer = {tid: name for name, tid in tournament["teams"].items()}
    assert len(spiele) == len(paarungen) == 12
    assert all(len({nummer[t][0] for t in paar}) == 1 for paar in paarungen), "Gruppen gemischt"
    _pruefe_termine(spiele, _teams)

    tabelle = [(nummer[z.team_id], z.points)
               for z in tabellen.compute_standings(tournament["division_id"])]
    for gruppe in "AB":
        assert [z for z in tabelle if z[0][0] == gruppe] == [
            (f"{gruppe}1", 6), (f"{gruppe}2", 4), (f"{gruppe}3", 2), (f"{gruppe}4", 0)]


def test_endrunde_bis_platz_acht(auth_client, tournament, besetzung):
    _spiele_gruppenphase(auth_client, besetzung)
    _sende(auth_client, "/ko/start", pause=15, mit_platzierung="on", **_beginn(2))

    def offene(ko):
        return [m for m in Match.query.filter(Match.round_no >= 100, Match.is_ko.is_(ko))
                if not m.is_completed]

    for _runde in range(2):
        for ko, pfad, muster in ((True, "/ko/edit", "s{satz}_{id}_{seite}"),
                                 (False, "/ko/plate34/edit", "p34_s{satz}_{id}_{seite}")):
            spiele = offene(ko)
            assert len(spiele) == 2
            daten = {}
            for m in spiele:
                daten |= _saetze(muster, m, besetzung[m.team1_id] < besetzung[m.team2_id])
                daten[f"result_type_{m.id}"] = "normal"
            _sende(auth_client, pfad, **daten)
    assert not offene(True) and not offene(False)
    _pruefe_termine(Match.query.all(), _teams)

    name = {n: db.session.get(Team, tid).name for n, tid in tournament["teams"].items()}
    division = db.session.get(Division, tournament["division_id"])
    raenge = endstand.endplatzierungen(division, mit_verein=False)
    assert [(r.platz, r.team, r.vorlaeufig) for r in raenge] == [
        (platz, name[wer], False) for platz, wer in enumerate(STAERKE, 1)]


def test_schweizer_system(auth_client, tournament, besetzung):
    runden = 3
    db.session.add(Setting(key="swiss_rounds", value=str(runden)))
    db.session.commit()

    for nr in range(1, runden + 1):
        _sende(auth_client, "/swiss/generate", round=nr)
        _sende(auth_client, f"/swiss?round={nr}", set_swiss_schedule="1", **_beginn(nr, "plan_"))
        daten = {}
        for m in SwissMatch.query.filter_by(round_no=nr):
            daten |= _saetze("satz{satz}score{seite}_{id}", m,
                             besetzung[m.team1_id] < besetzung[m.team2_id])
        _sende(auth_client, f"/swiss?round={nr}", **daten)

    spiele = SwissMatch.query.all()
    assert len(spiele) == len({frozenset(_teams(m)) for m in spiele}) == runden * 4
    assert set(Counter(t for m in spiele for t in _teams(m)).values()) == {runden}
    _pruefe_termine(spiele, _teams)

    # Die Auslosung ist zufällig; fest stehen nur der Sieger aller Spiele und der Verlierer aller.
    tabelle = [(z["team"].id, z["points"]) for z in tabellen.swiss_tabelle(tournament["division_id"])]
    punkte = dict(tabelle)
    assert tabelle[0] == (tournament["teams"]["A1"], 2 * runden)
    assert punkte[tournament["teams"]["B4"]] == 0
    assert sum(punkte.values()) == 2 * len(spiele)
    siege = Counter(min(_teams(m), key=besetzung.get) for m in spiele)
    assert punkte == {tid: 2 * siege[tid] for tid in besetzung}


def test_freizeit(auth_client, tournament, besetzung):
    alle = [p.id for p in Player.query]
    for pid in alle:
        db.session.add(Participation(player_id=pid, division_id=tournament["division_id"]))
    db.session.commit()

    def spieler(m):
        return (m.team1_player1_id, m.team1_player2_id, m.team2_player1_id, m.team2_player2_id)

    for nr in (1, 2):
        _sende(auth_client, f"/freizeit?round={nr}", draw_teams="1", num_parallel=4)
        runde = FreizeitMatch.query.filter_by(round_no=nr).all()
        assert sorted(pid for m in runde for pid in spieler(m)) == sorted(alle)
        _sende(auth_client, f"/freizeit?round={nr}", set_freizeit_schedule="1", **_beginn(nr, "plan_"))
        # Nur diese Runde mitschicken, wie die Seite es tut: Die vorige darf nicht verloren gehen.
        daten = {}
        for m in runde:
            daten |= _saetze("satz{satz}score{seite}_{id}", m, True)
            daten[f"result_type_{m.id}"] = "normal"
        _sende(auth_client, f"/freizeit?round={nr}", save_results="1", **daten)

    spiele = FreizeitMatch.query.all()
    assert len(spiele) == 8 and all(m.is_completed for m in spiele)
    _pruefe_termine(spiele, spieler)

    siege = Counter(pid for m in spiele for pid in spieler(m)[:2])
    gesehen = {}
    with template_rendered.connected_to(
            lambda _, template, context, **kw: gesehen.update(context), auth_client.application):
        auth_client.get("/freizeit?round=2")
    assert {z["player"].id: (z["games"], z["wins"], z["points"]) for z in gesehen["stats"]} == {
        pid: (2, siege[pid], 2 * siege[pid]) for pid in alle}
