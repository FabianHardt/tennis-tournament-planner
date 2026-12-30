"""
Integration test: full tournament flow via HTTP endpoints.

Scenario
--------
8 teams, 2 groups of 4.  All results are entered through the same HTTP
endpoints the UI uses.  After each step the test asserts that the
application produced the expected state.

Group A standings (deterministic scores):
  Alpha 1st · Bravo 2nd · Charlie 3rd · Delta 4th

Group B standings (same pattern):
  Echo 1st · Foxtrot 2nd · Golf 3rd · Hotel 4th

KO bracket (ko_per_group=2, 2 groups → 2 Halbfinale matches):
  HF1: Alpha vs Foxtrot  →  Alpha wins 6-3
  HF2: Echo   vs Bravo   →  Echo   wins 6-4
  → auto-create: Finale (Alpha vs Echo), Platz3 (Foxtrot vs Bravo)
  Finale:  Alpha wins 7-5  →  Platz1=Alpha, Platz2=Echo
  Platz3:  Bravo wins 6-4  →  Platz3=Bravo, Platz4=Foxtrot
"""

import pytest
from tennis.models import Match, Team, Group
from tennis.extensions import db


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_matches(app, division_id):
    """Return all non-KO matches for the division, ordered by round_no/id."""
    with app.app_context():
        return [
            {"id": m.id, "t1": m.team1_id, "t2": m.team2_id,
             "round_no": m.round_no, "is_ko": m.is_ko}
            for m in Match.query.filter_by(division_id=division_id, is_ko=False)
                               .order_by(Match.round_no, Match.id).all()
        ]


def get_ko_matches(app, division_id):
    """Return all KO matches ordered by round_no/id."""
    with app.app_context():
        return [
            {"id": m.id, "round_no": m.round_no, "round_label": m.round_label,
             "t1": m.team1_id, "t2": m.team2_id,
             "s1_1": m.satz1score1, "s1_2": m.satz1score2}
            for m in Match.query.filter_by(division_id=division_id, is_ko=True)
                               .order_by(Match.round_no, Match.id).all()
        ]


def team_name(app, team_id):
    with app.app_context():
        t = db.session.get(Team, team_id)
        return t.name if t else "?"


def post_match_result(client, match_id, s1_1, s1_2, s2_1=None, s2_2=None):
    """POST a result to /match/<id>."""
    data = {
        "result_type": "normal",
        "satz1score1": str(s1_1),
        "satz1score2": str(s1_2),
    }
    if s2_1 is not None:
        data["satz2score1"] = str(s2_1)
        data["satz2score2"] = str(s2_2)
    rv = client.post(f"/match/{match_id}", data=data)
    assert rv.status_code in (200, 302), f"POST /match/{match_id} failed: {rv.status_code}"


def post_ko_edit(client, ko_matches_snapshot, scores_by_idx):
    """
    POST to /ko/edit.

    ko_matches_snapshot : list from get_ko_matches() — defines the ordering (idx)
    scores_by_idx       : {idx: (s1_1, s1_2)} — only provided indices are sent
    """
    data = {}
    for idx, m in enumerate(ko_matches_snapshot):
        if idx in scores_by_idx:
            s1, s2 = scores_by_idx[idx]
            data[f"s1_{m['id']}_1"] = str(s1)
            data[f"s1_{m['id']}_2"] = str(s2)
        else:
            # Re-send existing scores so the endpoint doesn't clear them
            if m["s1_1"] is not None:
                data[f"s1_{m['id']}_1"] = str(m["s1_1"])
                data[f"s1_{m['id']}_2"] = str(m["s1_2"])
        data[f"result_type_{m['id']}"] = "normal"
    rv = client.post("/ko/edit", data=data)
    assert rv.status_code in (200, 302), f"POST /ko/edit failed: {rv.status_code}"


# ---------------------------------------------------------------------------
# Round-robin results for one group
# ---------------------------------------------------------------------------

# Each entry: (winner_key, loser_key, winner_games, loser_games)
# We'll look up the actual match by team IDs.
GROUP_A_RESULTS = [
    ("A1", "A2", 6, 2),
    ("A1", "A3", 6, 1),
    ("A1", "A4", 6, 0),
    ("A2", "A3", 6, 4),
    ("A2", "A4", 6, 1),
    ("A3", "A4", 6, 2),
]
GROUP_B_RESULTS = [
    ("B1", "B2", 6, 2),
    ("B1", "B3", 6, 1),
    ("B1", "B4", 6, 0),
    ("B2", "B3", 6, 4),
    ("B2", "B4", 6, 1),
    ("B3", "B4", 6, 2),
]


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def test_full_tournament_flow(app, auth_client, tournament):
    """Walk through the entire tournament: round-robin → KO → final placements."""
    client = auth_client
    div_id = tournament["division_id"]
    teams = tournament["teams"]  # key → team_id

    # Reverse map: team_id → key
    id_to_key = {v: k for k, v in teams.items()}

    # -----------------------------------------------------------------------
    # 1. Generate round-robin schedule
    # -----------------------------------------------------------------------
    rv = client.post("/schedule/generate")
    assert rv.status_code in (200, 302)

    rr_matches = get_matches(app, div_id)
    # 2 groups × C(4,2) = 2×6 = 12 round-robin matches
    assert len(rr_matches) == 12, f"Expected 12 RR matches, got {len(rr_matches)}"

    # -----------------------------------------------------------------------
    # 2. Enter round-robin results
    # -----------------------------------------------------------------------
    all_results = GROUP_A_RESULTS + GROUP_B_RESULTS

    for winner_key, loser_key, wg, lg in all_results:
        winner_id = teams[winner_key]
        loser_id = teams[loser_key]
        # Find the match (either team can be team1 or team2)
        match = next(
            (m for m in rr_matches
             if set([m["t1"], m["t2"]]) == {winner_id, loser_id}),
            None,
        )
        assert match is not None, f"No match found for {winner_key} vs {loser_key}"
        # Score from winner's perspective
        if match["t1"] == winner_id:
            post_match_result(client, match["id"], wg, lg)
        else:
            post_match_result(client, match["id"], lg, wg)

    # -----------------------------------------------------------------------
    # 3. Verify standings via /schedule/board page
    # -----------------------------------------------------------------------
    rv = client.get("/schedule/board")
    assert rv.status_code == 200
    html = rv.data.decode()
    # Alpha and Echo should appear as top teams (3 wins each)
    assert "Alpha" in html
    assert "Echo" in html

    # Verify DB-level standings: Alpha must be 1st in group A
    with app.app_context():
        from tennis.wertung.tabellen import compute_standings
        standings = compute_standings(division_id=div_id)
        group_a_ids = {teams["A1"], teams["A2"], teams["A3"], teams["A4"]}
        group_a = [r for r in standings if r.team_id in group_a_ids]
        group_a.sort(key=lambda r: (-r.points, -r.set_diff, -r.sets_for))
        assert group_a[0].team_id == teams["A1"], "Alpha must be 1st in Group A"
        assert group_a[1].team_id == teams["A2"], "Bravo must be 2nd in Group A"
        assert group_a[2].team_id == teams["A3"], "Charlie must be 3rd in Group A"
        assert group_a[3].team_id == teams["A4"], "Delta must be 4th in Group A"

        group_b_ids = {teams["B1"], teams["B2"], teams["B3"], teams["B4"]}
        group_b = [r for r in standings if r.team_id in group_b_ids]
        group_b.sort(key=lambda r: (-r.points, -r.set_diff, -r.sets_for))
        assert group_b[0].team_id == teams["B1"], "Echo must be 1st in Group B"
        assert group_b[1].team_id == teams["B2"], "Foxtrot must be 2nd in Group B"

    # -----------------------------------------------------------------------
    # 4. Generate KO bracket
    # -----------------------------------------------------------------------
    rv = client.post("/ko/generate")
    assert rv.status_code in (200, 302)

    ko_matches = get_ko_matches(app, div_id)
    hf_matches = [m for m in ko_matches if m["round_no"] == 101]
    assert len(hf_matches) == 2, f"Expected 2 Halbfinale matches, got {len(hf_matches)}"

    # Verify correct cross-pairing: HF1 = A1 vs B2, HF2 = B1 vs A2
    hf_team_pairs = [
        frozenset([id_to_key.get(m["t1"]), id_to_key.get(m["t2"])])
        for m in hf_matches
    ]
    assert frozenset(["A1", "B2"]) in hf_team_pairs, \
        f"Expected HF Alpha vs Foxtrot. Got: {hf_team_pairs}"
    assert frozenset(["B1", "A2"]) in hf_team_pairs, \
        f"Expected HF Echo vs Bravo. Got: {hf_team_pairs}"

    # -----------------------------------------------------------------------
    # 5. Enter Halbfinale results
    #    HF with Alpha/Foxtrot: Alpha wins 6-3
    #    HF with Echo/Bravo:    Echo wins 6-4
    # -----------------------------------------------------------------------
    ko_snap = get_ko_matches(app, div_id)
    hf_scores = {}
    for idx, m in enumerate(ko_snap):
        if m["round_no"] != 101:
            continue
        pair = frozenset([id_to_key.get(m["t1"]), id_to_key.get(m["t2"])])
        if pair == frozenset(["A1", "B2"]):
            # Alpha wins: if Alpha is t1 → 6-3, else 3-6
            if id_to_key[m["t1"]] == "A1":
                hf_scores[idx] = (6, 3)
            else:
                hf_scores[idx] = (3, 6)
        elif pair == frozenset(["B1", "A2"]):
            # Echo wins: if Echo is t1 → 6-4, else 4-6
            if id_to_key[m["t1"]] == "B1":
                hf_scores[idx] = (6, 4)
            else:
                hf_scores[idx] = (4, 6)

    assert len(hf_scores) == 2, "Should have scores for both HF matches"
    post_ko_edit(client, ko_snap, hf_scores)

    # -----------------------------------------------------------------------
    # 6. Verify auto-creation of Finale and Platz3
    # -----------------------------------------------------------------------
    ko_matches = get_ko_matches(app, div_id)
    round_nos = [m["round_no"] for m in ko_matches]
    assert 102 in round_nos, "Finale (round_no=102) must be auto-created after HF"
    assert 103 in round_nos, "Platz3 (round_no=103) must be auto-created after HF"

    finale = next(m for m in ko_matches if m["round_no"] == 102)
    platz3 = next(m for m in ko_matches if m["round_no"] == 103)

    # Finale: Alpha vs Echo
    finale_pair = frozenset([id_to_key.get(finale["t1"]), id_to_key.get(finale["t2"])])
    assert finale_pair == frozenset(["A1", "B1"]), \
        f"Finale should be Alpha vs Echo, got {finale_pair}"

    # Platz3: Foxtrot vs Bravo
    platz3_pair = frozenset([id_to_key.get(platz3["t1"]), id_to_key.get(platz3["t2"])])
    assert platz3_pair == frozenset(["B2", "A2"]), \
        f"Platz3 should be Foxtrot vs Bravo, got {platz3_pair}"

    # -----------------------------------------------------------------------
    # 7. Enter Finale and Platz3 results
    #    Finale: Alpha wins 7-5
    #    Platz3: Bravo wins 6-4
    # -----------------------------------------------------------------------
    ko_snap = get_ko_matches(app, div_id)
    final_scores = {}
    for idx, m in enumerate(ko_snap):
        if m["round_no"] == 102:
            # Alpha wins
            if id_to_key.get(m["t1"]) == "A1":
                final_scores[idx] = (7, 5)
            else:
                final_scores[idx] = (5, 7)
        elif m["round_no"] == 103:
            # Bravo wins
            if id_to_key.get(m["t1"]) == "A2":
                final_scores[idx] = (6, 4)
            else:
                final_scores[idx] = (4, 6)

    post_ko_edit(client, ko_snap, final_scores)

    # -----------------------------------------------------------------------
    # 8. Verify final placements on /ko page
    # -----------------------------------------------------------------------
    rv = client.get("/ko")
    assert rv.status_code == 200
    html = rv.data.decode()

    # The "Endgültige Platzierungen" section must contain all expected teams
    assert "Alpha" in html, "Alpha (Platz 1) must appear in KO page"
    assert "Echo" in html,  "Echo  (Platz 2) must appear in KO page"
    assert "Bravo" in html, "Bravo (Platz 3/4) must appear in KO page"
    assert "Foxtrot" in html, "Foxtrot (Platz 3/4) must appear in KO page"

    # Platz 1 section should list Alpha before Echo
    platz1_pos = html.find("Platz 1")
    platz2_pos = html.find("Platz 2")
    alpha_pos = html.rfind("Alpha")  # last occurrence (in placements section)
    echo_pos = html.rfind("Echo")

    assert platz1_pos < alpha_pos, "Alpha should appear after 'Platz 1' label"
    assert platz2_pos < echo_pos,  "Echo should appear after 'Platz 2' label"

    # DB-level verification: check completed Finale match winner
    with app.app_context():
        from tennis.routes.ko import ko_bp
        from tennis.wertung.ergebnisse import determine_winner
        finale_db = Match.query.filter_by(
            division_id=div_id, round_no=102, is_ko=True
        ).first()
        assert finale_db is not None
        assert finale_db.is_completed
        sets_1 = [finale_db.satz1score1, finale_db.satz2score1, finale_db.satz3score1]
        sets_2 = [finale_db.satz1score2, finale_db.satz2score2, finale_db.satz3score2]
        team1_sets = sum(1 for a, b in zip(sets_1, sets_2)
                         if a is not None and b is not None and a > b)
        team2_sets = sum(1 for a, b in zip(sets_1, sets_2)
                         if a is not None and b is not None and b > a)
        winner_id = finale_db.team1_id if team1_sets > team2_sets else finale_db.team2_id
        assert winner_id == teams["A1"], \
            f"Alpha must win the Finale. Winner was: {team_name(app, winner_id)}"


def test_round_robin_schedule_has_all_matchups(app, auth_client, tournament):
    """Every team in a group must play exactly once against every other team."""
    client = auth_client
    div_id = tournament["division_id"]
    teams = tournament["teams"]

    rv = client.post("/schedule/generate")
    assert rv.status_code in (200, 302)

    matches = get_matches(app, div_id)
    assert len(matches) == 12  # C(4,2) × 2 groups

    # Each team plays exactly 3 matches within its group
    for group_keys in [["A1", "A2", "A3", "A4"], ["B1", "B2", "B3", "B4"]]:
        for key in group_keys:
            tid = teams[key]
            count = sum(1 for m in matches if tid in (m["t1"], m["t2"]))
            assert count == 3, f"Team {key} should have 3 matches, found {count}"

    # No team plays a cross-group match in the round-robin
    group_a_ids = {teams[k] for k in ["A1", "A2", "A3", "A4"]}
    group_b_ids = {teams[k] for k in ["B1", "B2", "B3", "B4"]}
    for m in matches:
        assert not (m["t1"] in group_a_ids and m["t2"] in group_b_ids), \
            "Round-robin must not cross group boundaries"
        assert not (m["t1"] in group_b_ids and m["t2"] in group_a_ids), \
            "Round-robin must not cross group boundaries"


def test_ko_generate_requires_completed_rr(app, auth_client, tournament):
    """KO can be generated even without round-robin results (empty standings → no crash)."""
    client = auth_client
    rv = client.post("/schedule/generate")
    assert rv.status_code in (200, 302)

    # KO generation should succeed (teams exist, standings may be all-zero)
    rv = client.post("/ko/generate")
    assert rv.status_code in (200, 302)

    ko = get_ko_matches(app, tournament["division_id"])
    hf = [m for m in ko if m["round_no"] == 101]
    assert len(hf) == 2, "Two Halbfinale matches must be created"


def test_match_result_cleared_when_scores_empty(app, auth_client, tournament):
    """POSTing empty scores to /match/<id> clears any existing result."""
    client = auth_client
    div_id = tournament["division_id"]

    rv = client.post("/schedule/generate")
    assert rv.status_code in (200, 302)

    matches = get_matches(app, div_id)
    mid = matches[0]["id"]

    # Set a result
    post_match_result(client, mid, 6, 2)
    with app.app_context():
        m = db.session.get(Match, mid)
        assert m.satz1score1 == 6

    # Clear it by posting empty scores
    rv = client.post(f"/match/{mid}", data={"result_type": "normal",
                                             "satz1score1": "",
                                             "satz1score2": ""})
    assert rv.status_code in (200, 302)
    with app.app_context():
        m = db.session.get(Match, mid)
        assert m.satz1score1 is None, "Score should be None after clearing"


def test_walkover_result(app, auth_client, tournament):
    """A walkover result is stored correctly and match is_completed."""
    client = auth_client
    div_id = tournament["division_id"]

    rv = client.post("/schedule/generate")
    assert rv.status_code in (200, 302)

    matches = get_matches(app, div_id)
    mid = matches[0]["id"]

    rv = client.post(f"/match/{mid}", data={"result_type": "walkover_team1"})
    assert rv.status_code in (200, 302)

    with app.app_context():
        m = db.session.get(Match, mid)
        assert m.result_type == "walkover_team1"
        assert m.is_completed


def test_ko_tie_blocks_round_advancement(app, auth_client, tournament):
    """Ein unentschiedenes KO-Ergebnis (z.B. 1:1 Sätze) darf die nächste
    Runde nicht automatisch erzeugen - stattdessen muss eine Warnung
    erscheinen, die zur Korrektur auffordert."""
    client = auth_client
    div_id = tournament["division_id"]

    assert client.post("/schedule/generate").status_code in (200, 302)
    assert client.post("/ko/generate").status_code in (200, 302)

    ko_snap = get_ko_matches(app, div_id)
    hf_matches = [m for m in ko_snap if m["round_no"] == 101]
    assert len(hf_matches) == 2

    # Ein Halbfinale unentschieden (1:1 Sätze), das andere eindeutig
    tied_idx = next(idx for idx, m in enumerate(ko_snap) if m["round_no"] == 101)
    decisive_idx = next(
        idx for idx, m in enumerate(ko_snap)
        if m["round_no"] == 101 and idx != tied_idx
    )
    data = {}
    data[f"result_type_{ko_snap[tied_idx]['id']}"] = "normal"
    data[f"s1_{ko_snap[tied_idx]['id']}_1"] = "6"
    data[f"s1_{ko_snap[tied_idx]['id']}_2"] = "3"
    data[f"s2_{ko_snap[tied_idx]['id']}_1"] = "3"
    data[f"s2_{ko_snap[tied_idx]['id']}_2"] = "6"
    data[f"result_type_{ko_snap[decisive_idx]['id']}"] = "normal"
    data[f"s1_{ko_snap[decisive_idx]['id']}_1"] = "6"
    data[f"s1_{ko_snap[decisive_idx]['id']}_2"] = "2"
    data[f"s2_{ko_snap[decisive_idx]['id']}_1"] = "6"
    data[f"s2_{ko_snap[decisive_idx]['id']}_2"] = "4"

    rv = client.post("/ko/edit", data=data, follow_redirects=True)
    assert rv.status_code == 200
    html = rv.data.decode()
    assert "Unentschieden" in html, "Warnung bei Unentschieden erwartet"

    # Finale darf NICHT erzeugt worden sein, solange ein HF unentschieden ist
    ko_after = get_ko_matches(app, div_id)
    assert 102 not in [m["round_no"] for m in ko_after]

    # Korrektur: 3. Satz nachtragen, damit das HF einen eindeutigen Sieger hat
    data[f"s3_{ko_snap[tied_idx]['id']}_1"] = "10"
    data[f"s3_{ko_snap[tied_idx]['id']}_2"] = "8"
    rv = client.post("/ko/edit", data=data, follow_redirects=True)
    assert rv.status_code == 200

    ko_after = get_ko_matches(app, div_id)
    assert 102 in [m["round_no"] for m in ko_after], "Finale sollte jetzt erzeugt werden"
