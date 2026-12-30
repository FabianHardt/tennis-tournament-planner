"""
Turnier-Ablauf als einzeln ausführbare Schritte.

Ausführung aller Schritte mit Ausgabe:
    pytest tests/test_tournament_steps.py -v -s

Einzelner Schritt:
    pytest tests/test_tournament_steps.py -v -s -k test_01

WICHTIG: Die Schritte bauen aufeinander auf (class-scoped DB-Zustand).
         Für sinnvolle Einzelausführung immer die ganze Klasse laufen lassen.
"""

import pytest
from tennis.models import Match, Team, Division, Player, Group
from tennis.extensions import db
from tennis import create_app
from tennis.models import User
from tests.conftest import TEST_CONFIG


# ---------------------------------------------------------------------------
# Class-scoped Fixtures – DB-Zustand bleibt über alle Schritte erhalten
# ---------------------------------------------------------------------------

# Geteilter Zustand (wird von jedem Schritt gelesen/geschrieben)
_state: dict = {}


@pytest.fixture(scope="class")
def step_app():
    application = create_app(TEST_CONFIG)
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


@pytest.fixture(scope="class")
def step_client(step_app):
    with step_app.test_client() as client:
        with step_app.app_context():
            user = User(username="admin", rolle="admin")
            user.set_password("admin")
            db.session.add(user)
            db.session.commit()
        client.post("/login", data={"username": "admin", "password": "admin"})
        yield client


@pytest.fixture(scope="class", autouse=True)
def setup_tournament(step_app, step_client):
    """
    Erzeugt Division, 8 Teams (2 Gruppen à 4) und setzt die aktive Division.
    Befüllt _state mit IDs für alle folgenden Schritte.
    """
    with step_app.app_context():
        div = Division(name="TCW-Test", scoring_format="best_of_3")
        db.session.add(div)
        db.session.flush()

        team_defs = [
            ("A1", "Alpha",   "Anna",   "Alpha1",  "Bob",    "Alpha2"),
            ("A2", "Bravo",   "Carol",  "Bravo1",  "Dave",   "Bravo2"),
            ("A3", "Charlie", "Eve",    "Charlie1","Frank",  "Charlie2"),
            ("A4", "Delta",   "Grace",  "Delta1",  "Hank",   "Delta2"),
            ("B1", "Echo",    "Iris",   "Echo1",   "Jack",   "Echo2"),
            ("B2", "Foxtrot", "Kate",   "Foxtrot1","Leo",    "Foxtrot2"),
            ("B3", "Golf",    "Mary",   "Golf1",   "Nick",   "Golf2"),
            ("B4", "Hotel",   "Olivia", "Hotel1",  "Pete",   "Hotel2"),
        ]

        teams = {}
        for key, tname, p1f, p1l, p2f, p2l in team_defs:
            p1 = Player(first_name=p1f, last_name=p1l, division_id=div.id)
            p2 = Player(first_name=p2f, last_name=p2l, division_id=div.id)
            db.session.add_all([p1, p2])
            db.session.flush()
            team = Team(name=tname, division_id=div.id,
                        player1_id=p1.id, player2_id=p2.id)
            db.session.add(team)
            db.session.flush()
            teams[key] = team.id

        grp_a = Group(name="Gruppe A", division_id=div.id)
        grp_b = Group(name="Gruppe B", division_id=div.id)
        db.session.add_all([grp_a, grp_b])
        db.session.flush()

        for key in ("A1", "A2", "A3", "A4"):
            db.session.get(Team, teams[key]).group_id = grp_a.id
        for key in ("B1", "B2", "B3", "B4"):
            db.session.get(Team, teams[key]).group_id = grp_b.id

        db.session.commit()
        _state["division_id"] = div.id
        _state["teams"] = teams  # key → team_id
        _state["id_to_key"] = {v: k for k, v in teams.items()}

    with step_client.session_transaction() as sess:
        sess["division_id"] = _state["division_id"]

    print(f"\n  [Setup] Division 'TCW-Test' (id={_state['division_id']})")
    for key, tid in _state["teams"].items():
        print(f"  [Setup] Team {key}: id={tid}")


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def _rr_matches(app, div_id):
    with app.app_context():
        return [
            {"id": m.id, "t1": m.team1_id, "t2": m.team2_id, "round_no": m.round_no}
            for m in Match.query.filter_by(division_id=div_id, is_ko=False)
                               .order_by(Match.round_no, Match.id).all()
        ]


def _ko_matches(app, div_id):
    with app.app_context():
        return [
            {"id": m.id, "round_no": m.round_no, "round_label": m.round_label,
             "t1": m.team1_id, "t2": m.team2_id,
             "s1_1": m.satz1score1, "s1_2": m.satz1score2}
            for m in Match.query.filter_by(division_id=div_id, is_ko=True)
                               .order_by(Match.round_no, Match.id).all()
        ]


def _post_match(client, mid, s1, s2):
    rv = client.post(f"/match/{mid}", data={
        "result_type": "normal",
        "satz1score1": str(s1), "satz1score2": str(s2),
    })
    assert rv.status_code in (200, 302)


def _post_ko_edit(client, snap, new_scores):
    """
    snap       : aktueller Snapshot aus _ko_matches()
    new_scores : {idx: (s1, s2)} – Ergebnisse die neu eingetragen werden
    Vorhandene Ergebnisse (s1_1 is not None) werden automatisch mitgesendet.
    """
    data = {}
    for idx, m in enumerate(snap):
        data[f"result_type_{m['id']}"] = "normal"
        if idx in new_scores:
            s1, s2 = new_scores[idx]
            data[f"s1_{m['id']}_1"] = str(s1)
            data[f"s1_{m['id']}_2"] = str(s2)
        elif m["s1_1"] is not None:
            data[f"s1_{m['id']}_1"] = str(m["s1_1"])
            data[f"s1_{m['id']}_2"] = str(m["s1_2"])
    rv = client.post("/ko/edit", data=data)
    assert rv.status_code in (200, 302)


# ---------------------------------------------------------------------------
# Die Schritte
# ---------------------------------------------------------------------------

@pytest.mark.xdist_group("turnierablauf")
class TestTournamentSteps:
    """
    Alle Schritte in einer Klasse → teilen sich den class-scoped DB-Zustand.
    Reihenfolge: pytest führt Methoden alphabetisch aus (test_01 → test_02 …).
    """

    def test_01_spielplan_generieren(self, step_app, step_client):
        """Schritt 1 – Jeder-gegen-Jeden Spielplan erzeugen."""
        rv = step_client.post("/schedule/generate")
        assert rv.status_code in (200, 302)

        matches = _rr_matches(step_app, _state["division_id"])
        print(f"\n  Erzeuge Spielplan: {len(matches)} Spiele")
        for m in matches:
            ka = _state["id_to_key"].get(m["t1"], "?")
            kb = _state["id_to_key"].get(m["t2"], "?")
            print(f"    Spiel #{m['id']:3d}  Runde {m['round_no']}:  {ka} vs {kb}")

        assert len(matches) == 12, f"Erwartet 12, bekommen {len(matches)}"
        _state["rr_matches"] = matches

    def test_02_ergebnisse_gruppe_a(self, step_app, step_client):
        """Schritt 2 – Ergebnisse Gruppe A eintragen."""
        teams = _state["teams"]
        results = [
            ("A1", "A2", 6, 2),
            ("A1", "A3", 6, 1),
            ("A1", "A4", 6, 0),
            ("A2", "A3", 6, 4),
            ("A2", "A4", 6, 1),
            ("A3", "A4", 6, 2),
        ]
        matches = _state["rr_matches"]

        print()
        for w_key, l_key, wg, lg in results:
            wid, lid = teams[w_key], teams[l_key]
            m = next(m for m in matches if {m["t1"], m["t2"]} == {wid, lid})
            s1, s2 = (wg, lg) if m["t1"] == wid else (lg, wg)
            _post_match(step_client, m["id"], s1, s2)
            print(f"  Spiel #{m['id']:3d}: {w_key} ({wg}) – {l_key} ({lg})  ✓")

    def test_03_ergebnisse_gruppe_b(self, step_app, step_client):
        """Schritt 3 – Ergebnisse Gruppe B eintragen."""
        teams = _state["teams"]
        results = [
            ("B1", "B2", 6, 2),
            ("B1", "B3", 6, 1),
            ("B1", "B4", 6, 0),
            ("B2", "B3", 6, 4),
            ("B2", "B4", 6, 1),
            ("B3", "B4", 6, 2),
        ]
        matches = _state["rr_matches"]

        print()
        for w_key, l_key, wg, lg in results:
            wid, lid = teams[w_key], teams[l_key]
            m = next(m for m in matches if {m["t1"], m["t2"]} == {wid, lid})
            s1, s2 = (wg, lg) if m["t1"] == wid else (lg, wg)
            _post_match(step_client, m["id"], s1, s2)
            print(f"  Spiel #{m['id']:3d}: {w_key} ({wg}) – {l_key} ({lg})  ✓")

    def test_04_tabelle_pruefen(self, step_app, step_client):
        """Schritt 4 – Tabellen-Reihenfolge verifizieren."""
        from tennis.wertung.tabellen import compute_standings
        teams = _state["teams"]

        with step_app.app_context():
            standings = compute_standings(division_id=_state["division_id"])

        print()
        for row in sorted(standings, key=lambda r: (-r.points, -r.set_diff)):
            key = _state["id_to_key"].get(row.team_id, "?")
            print(f"  {key:3s} ({row.team_name:10s})  Punkte: {row.points}  "
                  f"Sätze: {row.sets_for}:{row.sets_against}  Diff: {row.set_diff:+d}")

        group_a = {teams["A1"]: 1, teams["A2"]: 2, teams["A3"]: 3, teams["A4"]: 4}
        group_b = {teams["B1"]: 1, teams["B2"]: 2, teams["B3"]: 3, teams["B4"]: 4}

        grp_a_rows = sorted(
            [r for r in standings if r.team_id in group_a],
            key=lambda r: (-r.points, -r.set_diff)
        )
        grp_b_rows = sorted(
            [r for r in standings if r.team_id in group_b],
            key=lambda r: (-r.points, -r.set_diff)
        )

        for rank, row in enumerate(grp_a_rows, 1):
            assert group_a[row.team_id] == rank, \
                f"Gruppe A Platz {rank}: erwartet {[k for k,v in group_a.items() if v==rank]}, " \
                f"bekommen {_state['id_to_key'].get(row.team_id)}"
        for rank, row in enumerate(grp_b_rows, 1):
            assert group_b[row.team_id] == rank, \
                f"Gruppe B Platz {rank}: erwartet ..."

        print("\n  Tabellen-Reihenfolge korrekt ✓")

    def test_05_ko_bracket_generieren(self, step_app, step_client):
        """Schritt 5 – KO-Bracket erzeugen (Halbfinale)."""
        rv = step_client.post("/ko/generate")
        assert rv.status_code in (200, 302)

        ko = _ko_matches(step_app, _state["division_id"])
        hf = [m for m in ko if m["round_no"] == 101]

        print(f"\n  KO-Matches erzeugt: {len(ko)} gesamt, davon {len(hf)} Halbfinale")
        for m in hf:
            ka = _state["id_to_key"].get(m["t1"], "?")
            kb = _state["id_to_key"].get(m["t2"], "?")
            print(f"  HF #{m['id']:3d}: {ka} vs {kb}  (round_no={m['round_no']})")

        assert len(hf) == 2

        pairs = [frozenset([_state["id_to_key"].get(m["t1"]),
                             _state["id_to_key"].get(m["t2"])]) for m in hf]
        assert frozenset(["A1", "B2"]) in pairs, f"HF Alpha–Foxtrot fehlt: {pairs}"
        assert frozenset(["B1", "A2"]) in pairs, f"HF Echo–Bravo fehlt: {pairs}"
        print("  Paarungen korrekt ✓")

    def test_06_halbfinale_ergebnisse(self, step_app, step_client):
        """Schritt 6 – Halbfinale-Ergebnisse eintragen."""
        # Alpha schlägt Foxtrot 6:3  |  Echo schlägt Bravo 6:4
        ko_snap = _ko_matches(step_app, _state["division_id"])
        scores = {}

        print()
        for idx, m in enumerate(ko_snap):
            if m["round_no"] != 101:
                continue
            pair = frozenset([_state["id_to_key"].get(m["t1"]),
                               _state["id_to_key"].get(m["t2"])])
            if pair == frozenset(["A1", "B2"]):
                s = (6, 3) if _state["id_to_key"][m["t1"]] == "A1" else (3, 6)
                scores[idx] = s
                print(f"  HF #{m['id']:3d}: Alpha vs Foxtrot  → {s[0]}:{s[1]}")
            elif pair == frozenset(["B1", "A2"]):
                s = (6, 4) if _state["id_to_key"][m["t1"]] == "B1" else (4, 6)
                scores[idx] = s
                print(f"  HF #{m['id']:3d}: Echo   vs Bravo   → {s[0]}:{s[1]}")

        _post_ko_edit(step_client, ko_snap, scores)

    def test_07_finale_und_platz3_auto_erstellt(self, step_app, step_client):
        """Schritt 7 – Prüfen ob Finale und Platz3 automatisch erzeugt wurden."""
        ko = _ko_matches(step_app, _state["division_id"])
        round_nos = [m["round_no"] for m in ko]

        print(f"\n  Vorhandene KO-Runden: {sorted(set(round_nos))}")
        for m in ko:
            ka = _state["id_to_key"].get(m["t1"], "?")
            kb = _state["id_to_key"].get(m["t2"], "?")
            label = m["round_label"] or f"round_{m['round_no']}"
            print(f"  {label:15s} #{m['id']:3d}: {ka} vs {kb}")

        assert 102 in round_nos, "Finale (round_no=102) fehlt"
        assert 103 in round_nos, "Platz3 (round_no=103) fehlt"

        finale = next(m for m in ko if m["round_no"] == 102)
        platz3 = next(m for m in ko if m["round_no"] == 103)

        f_pair = frozenset([_state["id_to_key"].get(finale["t1"]),
                             _state["id_to_key"].get(finale["t2"])])
        p_pair = frozenset([_state["id_to_key"].get(platz3["t1"]),
                             _state["id_to_key"].get(platz3["t2"])])

        assert f_pair == frozenset(["A1", "B1"]), f"Finale: erwartet Alpha–Echo, got {f_pair}"
        assert p_pair == frozenset(["A2", "B2"]), f"Platz3: erwartet Bravo–Foxtrot, got {p_pair}"
        print("  Paarungen korrekt ✓")

    def test_08_finale_ergebnisse(self, step_app, step_client):
        """Schritt 8 – Finale und Platz3 Ergebnisse eintragen."""
        # Finale: Alpha schlägt Echo 7:5
        # Platz3:  Bravo schlägt Foxtrot 6:4
        ko_snap = _ko_matches(step_app, _state["division_id"])
        scores = {}

        print()
        for idx, m in enumerate(ko_snap):
            ka = _state["id_to_key"].get(m["t1"], "?")
            kb = _state["id_to_key"].get(m["t2"], "?")
            if m["round_no"] == 102:
                s = (7, 5) if ka == "A1" else (5, 7)
                scores[idx] = s
                print(f"  Finale #{m['id']:3d}: {ka} vs {kb}  → {s[0]}:{s[1]}")
            elif m["round_no"] == 103:
                s = (6, 4) if ka == "A2" else (4, 6)
                scores[idx] = s
                print(f"  Platz3  #{m['id']:3d}: {ka} vs {kb}  → {s[0]}:{s[1]}")

        _post_ko_edit(step_client, ko_snap, scores)

    def test_09_endplatzierungen_pruefen(self, step_app, step_client):
        """Schritt 9 – Endplatzierungen auf der KO-Seite verifizieren."""
        rv = step_client.get("/ko")
        assert rv.status_code == 200
        html = rv.data.decode()

        # Endgültige Reihenfolge aus der DB bestimmen
        with step_app.app_context():
            finale = Match.query.filter_by(
                division_id=_state["division_id"], round_no=102, is_ko=True
            ).first()
            platz3 = Match.query.filter_by(
                division_id=_state["division_id"], round_no=103, is_ko=True
            ).first()

            def winner_name(m):
                sets1 = [m.satz1score1, m.satz2score1, m.satz3score1]
                sets2 = [m.satz1score2, m.satz2score2, m.satz3score2]
                w1 = sum(1 for a, b in zip(sets1, sets2)
                         if a is not None and b is not None and a > b)
                w2 = sum(1 for a, b in zip(sets1, sets2)
                         if a is not None and b is not None and b > a)
                win_id = m.team1_id if w1 > w2 else m.team2_id
                los_id = m.team2_id if w1 > w2 else m.team1_id
                wt = db.session.get(Team, win_id)
                lt = db.session.get(Team, los_id)
                return (wt.name, lt.name)

            p1, p2 = winner_name(finale)
            p3, p4 = winner_name(platz3)

        print(f"\n  🥇 Platz 1: {p1}")
        print(f"  🥈 Platz 2: {p2}")
        print(f"  🥉 Platz 3: {p3}")
        print(f"     Platz 4: {p4}")

        assert p1 == "Alpha",   f"Platz 1: erwartet Alpha,   bekommen {p1}"
        assert p2 == "Echo",    f"Platz 2: erwartet Echo,    bekommen {p2}"
        assert p3 == "Bravo",   f"Platz 3: erwartet Bravo,   bekommen {p3}"
        assert p4 == "Foxtrot", f"Platz 4: erwartet Foxtrot, bekommen {p4}"

        # HTML-Seite enthält die Namen
        for name in ("Alpha", "Echo", "Bravo", "Foxtrot"):
            assert name in html, f"'{name}' fehlt auf der KO-Seite"

        print("\n  Endplatzierungen korrekt ✓")
