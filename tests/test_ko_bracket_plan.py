"""Tests für ko_bracket_plan: die Rundenstruktur der KO-Phase vor dem ersten Ergebnis."""
import pytest

from tennis.extensions import db as _db
from tennis.models import Division, Group, Player, Team
from tennis.routes.ko import KO_ROUND_NO, ko_bracket_plan


def _division_mit_gruppen(n_groups, teams_je_gruppe=2, ko_per_group=2):
    div = Division(name=f"Kat{n_groups}", scoring_format="best_of_3", ko_per_group=ko_per_group)
    _db.session.add(div)
    _db.session.flush()
    for i in range(n_groups):
        gruppe = Group(name=f"Gruppe {chr(65 + i)}", division_id=div.id)
        _db.session.add(gruppe)
        _db.session.flush()
        for j in range(teams_je_gruppe):
            p1 = Player(first_name="A", last_name=f"{i}{j}a", division_id=div.id)
            p2 = Player(first_name="B", last_name=f"{i}{j}b", division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            _db.session.add(Team(name=f"T{i}{j}", division_id=div.id, group_id=gruppe.id,
                                 player1_id=p1.id, player2_id=p2.id))
    _db.session.commit()
    return div


def test_four_groups_yield_quarterfinals_through_final(app):
    with app.app_context():
        div = _division_mit_gruppen(4)
        plan = ko_bracket_plan(div)
        labels = [e["label"] for e in plan]

    assert labels == [
        "Viertelfinale 1", "Viertelfinale 2", "Viertelfinale 3", "Viertelfinale 4",
        "Halbfinale 1", "Halbfinale 2",
        "Finale", "Spiel um Platz 3",
    ]


def test_first_round_hints_use_group_places_crosswise(app):
    with app.app_context():
        div = _division_mit_gruppen(4)
        plan = ko_bracket_plan(div)
        erste = [(e["team1_hint"], e["team2_hint"]) for e in plan if e["label"].startswith("Viertel")]

    # Kreuzpaarung wie in generate_ko_matches: 1. A gegen 2. B und 1. B gegen 2. A
    assert erste[0] == ("1. Gruppe A", "2. Gruppe B")
    assert erste[1] == ("1. Gruppe B", "2. Gruppe A")
    assert erste[2] == ("1. Gruppe C", "2. Gruppe D")
    assert erste[3] == ("1. Gruppe D", "2. Gruppe C")


def test_later_rounds_reference_the_previous_round(app):
    with app.app_context():
        div = _division_mit_gruppen(4)
        plan = {e["label"]: e for e in ko_bracket_plan(div)}

    # Gekreuzt, wie ko_edit_results die Sieger paart: Viertelfinale 1 und 2 kommen beide
    # aus dem Gruppenpaar A/B, sequenziell gepaart stünden die Gruppensieger A und B
    # schon im Halbfinale gegeneinander.
    assert plan["Halbfinale 1"]["team1_hint"] == "Sieger Viertelfinale 1"
    assert plan["Halbfinale 1"]["team2_hint"] == "Sieger Viertelfinale 3"
    assert plan["Halbfinale 2"]["team1_hint"] == "Sieger Viertelfinale 2"
    assert plan["Halbfinale 2"]["team2_hint"] == "Sieger Viertelfinale 4"
    assert plan["Finale"]["team1_hint"] == "Sieger Halbfinale 1"
    assert plan["Spiel um Platz 3"]["team1_hint"] == "Verlierer Halbfinale 1"


def test_two_groups_start_at_the_semifinal(app):
    with app.app_context():
        div = _division_mit_gruppen(2)
        labels = [e["label"] for e in ko_bracket_plan(div)]

    assert labels == ["Halbfinale 1", "Halbfinale 2", "Finale", "Spiel um Platz 3"]


def test_eight_groups_start_at_the_round_of_sixteen(app):
    with app.app_context():
        div = _division_mit_gruppen(8)
        labels = [e["label"] for e in ko_bracket_plan(div)]

    assert labels[:8] == [f"Achtelfinale {i}" for i in range(1, 9)]
    assert labels[8:12] == [f"Viertelfinale {i}" for i in range(1, 5)]
    assert labels[-2:] == ["Finale", "Spiel um Platz 3"]


def test_round_numbers_match_the_mapping_used_when_generating_matches(app):
    with app.app_context():
        div = _division_mit_gruppen(4)
        plan = ko_bracket_plan(div, mit_platzierung=True)

    for eintrag in plan:
        basis = eintrag["label"].rsplit(" ", 1)[0] if eintrag["label"][-1].isdigit() else eintrag["label"]
        if basis in KO_ROUND_NO:
            assert eintrag["round_no"] == KO_ROUND_NO[basis], eintrag["label"]


def test_placement_matches_only_on_request(app):
    with app.app_context():
        div = _division_mit_gruppen(4)
        ohne = [e["label"] for e in ko_bracket_plan(div)]
        mit = [e["label"] for e in ko_bracket_plan(div, mit_platzierung=True)]

    assert "Spiel um Platz 5" not in ohne
    assert mit[len(ohne):] == ["Platz5-HF1", "Platz5-HF2", "Spiel um Platz 5", "Spiel um Platz 7"]


@pytest.mark.parametrize("n_groups", [1, 5])
def test_odd_or_single_group_yields_no_plan(app, n_groups):
    with app.app_context():
        div = _division_mit_gruppen(n_groups)
        assert ko_bracket_plan(div) == []


def test_no_division_yields_no_plan(app):
    with app.app_context():
        assert ko_bracket_plan(None) == []
