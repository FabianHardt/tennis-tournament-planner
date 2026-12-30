"""SOLL-Turnierstruktur: KO-Feldgrößen, Platzierungsrunden und Scoring pro Phase.

Prüft die vom Nutzer definierte Soll-Struktur gegen das echte Verhalten der App
(über dieselben HTTP-Endpunkte wie das UI), für alle vier Konstellationen:

  * 12 Teams (4 Gruppen à 3):  KO-Feld 8, die 4 Nicht-Qualifizierten spielen
                               Jeder-gegen-Jeden um die Plätze 9–12.
  * 8 Teams (2 Gruppen à 4):   alle 8 rücken ins KO, keine Platzierungsrunde.
  * 7 Teams (Gruppen 4 + 3):   KO-Feld 4, die restlichen 3 spielen
                               Jeder-gegen-Jeden um die Plätze 5–7.

Spielformat: Gruppenphase "langer Satz bis 9" (long_to_9), KO "zwei Sätze"
(best_of_3). Für die 8er-Division rücken alle Teams vor -> ko_per_group = 4.
"""
import pytest

from tennis.extensions import db as _db
from tennis.models import Division, Group, Match, Player, Team


# ---------------------------------------------------------------------------
# Fixture-Factory: Division mit definierten Gruppengrößen + SOLL-Konfiguration
# ---------------------------------------------------------------------------

def _make_division(name, group_sizes, ko_per_group):
    """Lege Division, Gruppen und Teams an. Teams werden in Reihenfolge erzeugt;
    Team-Index 0 ist in jeder Gruppe das (später) stärkste Team.

    Rückgabe: dict mit division_id und group_teams = {group_name: [team_id,...]}
    (in Erzeugungsreihenfolge = Soll-Platzierung nach den Gruppenspielen)."""
    div = Division(
        name=name,
        scoring_format="long_to_9",       # Gruppenphase: langer Satz bis 9
        ko_scoring_format="best_of_3",     # KO: zwei Sätze normal
        ko_per_group=ko_per_group,
    )
    _db.session.add(div)
    _db.session.flush()

    group_teams = {}
    t_counter = 0
    for g_idx, size in enumerate(group_sizes):
        gname = f"Gruppe {chr(ord('A') + g_idx)}"
        grp = Group(name=gname, division_id=div.id)
        _db.session.add(grp)
        _db.session.flush()
        ids = []
        for _ in range(size):
            t_counter += 1
            p1 = Player(first_name=f"P{t_counter}a", last_name="X", division_id=div.id)
            p2 = Player(first_name=f"P{t_counter}b", last_name="X", division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            team = Team(
                name=f"{name}-T{t_counter}",
                division_id=div.id,
                player1_id=p1.id,
                player2_id=p2.id,
                group_id=grp.id,
            )
            _db.session.add(team)
            _db.session.flush()
            ids.append(team.id)
        group_teams[gname] = ids

    _db.session.commit()
    return {"division_id": div.id, "group_teams": group_teams}


@pytest.fixture()
def division_factory(app, auth_client):
    """Gibt eine Funktion zurück, die eine Division baut und als aktiv setzt."""
    def _factory(name, group_sizes, ko_per_group):
        with app.app_context():
            info = _make_division(name, group_sizes, ko_per_group)
        with auth_client.session_transaction() as sess:
            sess["division_id"] = info["division_id"]
        return info
    return _factory


# ---------------------------------------------------------------------------
# Helfer: Gruppenspiele deterministisch ausspielen
# ---------------------------------------------------------------------------

def _all_matches(app, division_id, is_ko=False):
    with app.app_context():
        q = Match.query.filter_by(division_id=division_id, is_ko=is_ko)
        return [
            {"id": m.id, "t1": m.team1_id, "t2": m.team2_id,
             "round_no": m.round_no, "round_label": m.round_label}
            for m in q.order_by(Match.round_no, Match.id).all()
        ]


def _play_group_phase(app, auth_client, info):
    """Trägt für alle Gruppenspiele Ergebnisse ein, sodass in jeder Gruppe das
    Team mit dem kleineren Erzeugungs-Index gewinnt (deterministische Tabelle).
    Gruppenformat ist long_to_9 -> ein Satz bis 9."""
    division_id = info["division_id"]
    # Erwünschter Rang je Team: Position in der Erzeugungsreihenfolge der Gruppe.
    rank = {}
    for team_ids in info["group_teams"].values():
        for pos, tid in enumerate(team_ids):
            rank[tid] = pos

    assert auth_client.post("/schedule/generate").status_code in (200, 302)
    for m in _all_matches(app, division_id, is_ko=False):
        t1, t2 = m["t1"], m["t2"]
        # kleineres rank => Sieger, 9:1
        if rank[t1] < rank[t2]:
            s1, s2 = 9, 1
        else:
            s1, s2 = 1, 9
        rv = auth_client.post(f"/match/{m['id']}", data={
            "result_type": "normal",
            "satz1score1": str(s1), "satz1score2": str(s2),
        })
        assert rv.status_code in (200, 302)


def _ko_first_round(app, division_id):
    """Teams und round_no der ersten KO-Runde (kleinste round_no unter is_ko)."""
    ko = _all_matches(app, division_id, is_ko=True)
    if not ko:
        return [], None
    first = min(m["round_no"] for m in ko)
    teams = set()
    for m in ko:
        if m["round_no"] == first:
            teams.add(m["t1"])
            teams.add(m["t2"])
    return teams, first


def _placement_rr_teams(app, division_id, lo, hi):
    """Team-IDs in Platzierungs-Round-Robins im round_no-Bereich [lo, hi)."""
    with app.app_context():
        rows = Match.query.filter(
            Match.division_id == division_id,
            Match.is_ko.is_(False),
            Match.round_no >= lo, Match.round_no < hi,
        ).all()
    teams = set()
    for m in rows:
        if m.team1_id:
            teams.add(m.team1_id)
        if m.team2_id:
            teams.add(m.team2_id)
    return teams


# ---------------------------------------------------------------------------
# Strukturtests je Konstellation
# ---------------------------------------------------------------------------

def test_12er_acht_ins_ko_vier_in_platzierung(app, auth_client, division_factory):
    """12 Teams (4×3): KO-Feld 8, die 4 Gruppendritten spielen um 9–12."""
    info = division_factory("Zwölfer", [3, 3, 3, 3], ko_per_group=2)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)

    assert auth_client.post("/ko/generate").status_code in (200, 302)

    ko_teams, first_round = _ko_first_round(app, div_id)
    assert len(ko_teams) == 8, f"KO-Feld sollte 8 Teams haben, hat {len(ko_teams)}"
    assert first_round == 100, "8er-Feld startet im Viertelfinale (round_no=100)"

    # Die 4 Gruppendritten (Index 2) sind die Nicht-Qualifizierten -> Platz 9–12.
    expected_non_ko = {ids[2] for ids in info["group_teams"].values()}
    assert expected_non_ko.isdisjoint(ko_teams), "Gruppendritte dürfen nicht im KO sein"

    plate = _placement_rr_teams(app, div_id, 200, 400)
    assert plate == expected_non_ko, (
        f"Platzierungsrunde 9–12 sollte genau die 4 Gruppendritten enthalten, "
        f"hat {plate}"
    )
    assert len(plate) == 4


def test_8er_alle_ins_ko_keine_platzierung(app, auth_client, division_factory):
    """8 Teams (2×4) mit ko_per_group=4: alle 8 ins KO, keine Platzierungsrunde."""
    info = division_factory("Achter", [4, 4], ko_per_group=4)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)

    assert auth_client.post("/ko/generate").status_code in (200, 302)

    ko_teams, first_round = _ko_first_round(app, div_id)
    assert len(ko_teams) == 8, f"Alle 8 Teams müssen ins KO, sind {len(ko_teams)}"
    assert first_round == 100, "8er-Feld startet im Viertelfinale (round_no=100)"

    plate = _placement_rr_teams(app, div_id, 200, 400)
    assert plate == set(), f"Keine Platzierungsrunde erwartet, gefunden: {plate}"


def test_7er_vier_ins_ko_drei_in_platzierung(app, auth_client, division_factory):
    """7 Teams (4+3): KO-Feld 4, die restlichen 3 spielen um 5–7."""
    info = division_factory("Siebener", [4, 3], ko_per_group=2)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)

    assert auth_client.post("/ko/generate").status_code in (200, 302)

    ko_teams, first_round = _ko_first_round(app, div_id)
    assert len(ko_teams) == 4, f"KO-Feld sollte 4 Teams haben, hat {len(ko_teams)}"
    assert first_round == 101, "4er-Feld startet im Halbfinale (round_no=101)"

    # Nicht-Qualifizierte: Gruppe A Index 2+3, Gruppe B Index 2 -> 3 Teams.
    groups = list(info["group_teams"].values())
    expected_non_ko = {groups[0][2], groups[0][3], groups[1][2]}
    assert expected_non_ko.isdisjoint(ko_teams)

    plate = _placement_rr_teams(app, div_id, 200, 400)
    assert plate == expected_non_ko, (
        f"Platzierungsrunde 5–7 sollte genau die 3 Nicht-Qualifizierten enthalten, "
        f"hat {plate}"
    )
    assert len(plate) == 3


# ---------------------------------------------------------------------------
# Scoring-Format pro Phase
# ---------------------------------------------------------------------------

def test_effective_ko_scoring_format_fallback(app):
    """effective_ko_scoring_format nutzt das KO-Format, sonst das Gruppenformat."""
    with app.app_context():
        d1 = Division(name="MitKO", scoring_format="long_to_9", ko_scoring_format="best_of_3")
        d2 = Division(name="OhneKO", scoring_format="long_to_9", ko_scoring_format=None)
        _db.session.add_all([d1, d2])
        _db.session.commit()
        assert d1.effective_ko_scoring_format == "best_of_3"
        assert d2.effective_ko_scoring_format == "long_to_9", "Fallback aufs Gruppenformat"


def test_scoring_format_aendert_den_sieger_nicht(app, auth_client, division_factory):
    """Dieselben Satzergebnisse werden in jeder Phase gleich gewertet.

    Gruppe (long_to_9) und KO (best_of_3) sind unterschiedlich eingestellt,
    trotzdem gilt beide Male dieselbe Wertung: bei geteilten Sätzen
    (6:4 / 3:6) steht es 1:1 -> unentschieden, es braucht den dritten Satz."""
    info = division_factory("FormatTest", [4, 4], ko_per_group=4)
    div_id = info["division_id"]

    with app.app_context():
        from tennis.wertung.ergebnisse import determine_winner
        division = _db.session.get(Division, div_id)
        assert division.scoring_format == "long_to_9"
        assert division.effective_ko_scoring_format == "best_of_3"

        # Kunstmatch: Satz1 6:4 (team1), Satz2 3:6 (team2), kein 3. Satz.
        class _M:
            result_type = "normal"
            satz1score1, satz1score2 = 6, 4
            satz2score1, satz2score2 = 3, 6
            satz3score1 = satz3score2 = None

        grp = determine_winner(_M(), division.scoring_format)
        assert grp["winner"] == "draw", "Auch bei long_to_9 zählen alle gespielten Sätze"

        ko = determine_winner(_M(), division.effective_ko_scoring_format)
        assert ko["winner"] == "draw", "KO best_of_3: 1:1 Sätze ist unentschieden"
        assert grp == ko, "Das eingestellte Format darf den Sieger nicht verändern"


def test_ko_bracket_uses_best_of_three(app, auth_client, division_factory):
    """Im KO wird ein 2:0-Satzsieg als Sieg gewertet und die nächste Runde
    korrekt erzeugt (best_of_3-Auswertung über /ko/edit)."""
    info = division_factory("KoScoring", [4, 4], ko_per_group=4)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)
    assert auth_client.post("/ko/generate").status_code in (200, 302)

    # Viertelfinale: alle 4 Spiele mit 6:1, 6:2 (best_of_3) entscheiden.
    ko = _all_matches(app, div_id, is_ko=True)
    vf = [m for m in ko if m["round_no"] == 100]
    assert len(vf) == 4
    data = {}
    for m in ko:
        data[f"result_type_{m['id']}"] = "normal"
    for idx, m in enumerate(ko):
        if m["round_no"] == 100:
            data[f"s1_{m['id']}_1"], data[f"s1_{m['id']}_2"] = "6", "1"
            data[f"s2_{m['id']}_1"], data[f"s2_{m['id']}_2"] = "6", "2"
    rv = auth_client.post("/ko/edit", data=data, follow_redirects=True)
    assert rv.status_code == 200
    assert "Unentschieden" not in rv.data.decode(), "2:0 darf kein Unentschieden sein"

    # Halbfinale (round_no=101) muss erzeugt worden sein.
    ko_after = _all_matches(app, div_id, is_ko=True)
    assert 101 in {m["round_no"] for m in ko_after}, "Halbfinale nach VF erwartet"


# ---------------------------------------------------------------------------
# Ende-zu-Ende: Platzierungs-Round-Robin 9–12 wird gespielt und ausgewertet
# ---------------------------------------------------------------------------

def test_12er_platzierung_9_12_wird_ausgespielt(app, auth_client, division_factory):
    """Die 4 Gruppendritten spielen ihre Platzierungsrunde (long_to_9) zu Ende;
    compute_plate34_standings liefert eine vollständige 9–12-Tabelle."""
    info = division_factory("Zwölfer2", [3, 3, 3, 3], ko_per_group=2)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)
    assert auth_client.post("/ko/generate").status_code in (200, 302)

    expected = {ids[2] for ids in info["group_teams"].values()}

    # Alle Platzierungsspiele (round 200–299) ausspielen – ein Satz bis 9.
    with app.app_context():
        plate = Match.query.filter(
            Match.division_id == div_id, Match.is_ko.is_(False),
            Match.round_no >= 200, Match.round_no < 300,
        ).order_by(Match.round_no, Match.id).all()
        plate_ids = [m.id for m in plate]
    assert len(plate_ids) == 6, f"4er-Round-Robin = 6 Spiele, hat {len(plate_ids)}"

    data = {}
    for idx, mid in enumerate(plate_ids):
        data[f"result_type_{mid}"] = "normal"
        data[f"p34_s1_{mid}_1"] = "9"
        data[f"p34_s1_{mid}_2"] = "3"
    rv = auth_client.post("/ko/plate34/edit", data=data, follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        from tennis.routes.ko import compute_plate34_standings
        plate = Match.query.filter(
            Match.division_id == div_id, Match.is_ko.is_(False),
            Match.round_no >= 200, Match.round_no < 300,
        ).all()
        assert all(m.is_completed for m in plate), "Alle 9–12-Spiele müssen fertig sein"
        standings = compute_plate34_standings(div_id, plate)
        ranked_ids = {row.team_id for row in standings}
        assert ranked_ids == expected, (
            f"9–12-Tabelle sollte genau die 4 Gruppendritten ranken, hat {ranked_ids}"
        )
        assert len(standings) == 4


# ---------------------------------------------------------------------------
# Platz 5/7 entstehen aus den Platz5-Halbfinals, unabhängig vom Hauptfinale
# ---------------------------------------------------------------------------

def _post_ko_edit(app, auth_client, div_id, set_scores):
    """POST an /ko/edit. set_scores: {round_label: (s1_1, s1_2, s2_1, s2_2)}.
    Bereits eingetragene Ergebnisse werden erneut mitgeschickt, damit der
    Endpunkt sie nicht löscht (Form-Felder sind positionsindiziert)."""
    with app.app_context():
        ko = Match.query.filter_by(is_ko=True, division_id=div_id).order_by(Match.round_no).all()
        snap = [{"id": m.id, "label": m.round_label,
                 "s1_1": m.satz1score1, "s1_2": m.satz1score2,
                 "s2_1": m.satz2score1, "s2_2": m.satz2score2} for m in ko]
    data = {}
    for idx, m in enumerate(snap):
        data[f"result_type_{m['id']}"] = "normal"
        s1_1, s1_2, s2_1, s2_2 = set_scores.get(
            m["label"], (m["s1_1"], m["s1_2"], m["s2_1"], m["s2_2"]))
        if s1_1 is not None:
            data[f"s1_{m['id']}_1"], data[f"s1_{m['id']}_2"] = str(s1_1), str(s1_2)
        if s2_1 is not None:
            data[f"s2_{m['id']}_1"], data[f"s2_{m['id']}_2"] = str(s2_1), str(s2_2)
    rv = auth_client.post("/ko/edit", data=data)
    assert rv.status_code in (200, 302)


def test_platz5_7_entstehen_ohne_finale(app, auth_client, division_factory):
    """Sind beide Platz5-Halbfinals gespielt, müssen „Spiel um Platz 5" und
    „Spiel um Platz 7" erzeugt werden – auch wenn das Hauptfinale noch offen ist."""
    info = division_factory("Platz57", [4, 4], ko_per_group=4)
    div_id = info["division_id"]
    _play_group_phase(app, auth_client, info)
    assert auth_client.post("/ko/generate").status_code in (200, 302)

    # Viertelfinale eintragen (best_of_3, 2:0) -> erzeugt Halbfinale + Platz5-HF.
    _post_ko_edit(app, auth_client, div_id, {
        f"Viertelfinale {i}": (6, 1, 6, 2) for i in range(1, 5)
    })
    with app.app_context():
        rounds = {m.round_no for m in Match.query.filter_by(is_ko=True, division_id=div_id)}
    assert {106, 107} <= rounds, "Platz5-Halbfinals müssen nach dem VF existieren"
    assert 104 not in rounds, "Platz 5 darf es vor gespielten Platz5-HF noch nicht geben"

    # Nur die Platz5-Halbfinals spielen – Halbfinale/Finale bleiben offen.
    _post_ko_edit(app, auth_client, div_id, {
        "Platz5-HF1": (6, 2, 6, 3),
        "Platz5-HF2": (6, 4, 6, 2),
    })

    with app.app_context():
        ko = Match.query.filter_by(is_ko=True, division_id=div_id).all()
        rounds = {m.round_no for m in ko}
        labels = {m.round_no: m.round_label for m in ko}
    assert 104 in rounds and 105 in rounds, (
        "Platz 5 und Platz 7 müssen aus den Platz5-HF entstehen, auch ohne Finale"
    )
    assert labels[104] == "Spiel um Platz 5"
    assert labels[105] == "Spiel um Platz 7"
    # Kernpunkt der Entkopplung: das Hauptfinale ist noch gar nicht erzeugt.
    assert 102 not in rounds, "Finale ist ungespielt – Platz 5/7 dürfen davon nicht abhängen"
