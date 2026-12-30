"""Achtelfinale: Sieger 1 trifft auf Sieger 5, nicht auf Sieger 2.

Achtelfinale 1 und 2 kommen aus demselben Gruppenpaar. Nebeneinander gepaart stünden
sich 1. und 2. einer Gruppe schon im Viertelfinale wieder gegenüber.
"""
from tennis.extensions import db as _db
from tennis.models import Match


def _spiele(client, division_id, *runden):
    daten = {}
    for m in Match.query.filter(Match.division_id == division_id, Match.round_no.in_(runden)):
        daten |= {f"s1_{m.id}_1": "6", f"s1_{m.id}_2": "1"}
    client.post("/ko/edit", data=daten)


def _paarungen(division_id, *runden):
    return [(m.team1.name, m.team2.name) for m in Match.query.filter(
        Match.division_id == division_id, Match.round_no.in_(runden)
    ).order_by(Match.round_no, Match.id)]


def test_viertelfinals_folgen_dem_plan(auth_client, achtelfinale):
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
    _spiele(auth_client, achtelfinale, 99)
    # Gewinner ist immer Team 1, also der Gruppensieger.
    assert _paarungen(achtelfinale, 100) == [
        ("A1", "E1"), ("B1", "F1"), ("C1", "G1"), ("D1", "H1")]
    assert _paarungen(achtelfinale, 108, 109, 110, 111) == [
        ("B2", "F2"), ("A2", "E2"), ("D2", "H2"), ("C2", "G2")]


def test_gruppengegner_treffen_sich_fruehestens_im_finale(auth_client, achtelfinale):
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
    # Alle aus Gruppe A gewinnen durch, egal auf welcher Seite sie stehen.
    for runde in (99, 100, 101):
        daten = {}
        for m in Match.query.filter_by(division_id=achtelfinale, round_no=runde):
            assert m.team1.name[0] != m.team2.name[0], f"Wiedersehen in Runde {runde}"
            eins = "6" if m.team1.name[0] == "A" or m.team2.name[0] != "A" else "1"
            daten |= {f"s1_{m.id}_1": eins, f"s1_{m.id}_2": "6" if eins == "1" else "1"}
        auth_client.post("/ko/edit", data=daten)
    assert {n for p in _paarungen(achtelfinale, 102) for n in p} == {"A1", "A2"}


def test_vorhandene_viertelfinals_bleiben(auth_client, achtelfinale):
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
    af = Match.query.filter_by(division_id=achtelfinale, round_no=99).order_by(Match.id).all()
    _db.session.add(Match(round_no=100, is_ko=True, division_id=achtelfinale,
                          round_label="Viertelfinale 1",
                          team1_id=af[0].team1_id, team2_id=af[1].team1_id))
    _db.session.commit()
    _spiele(auth_client, achtelfinale, 99)
    assert _paarungen(achtelfinale, 100) == [("A1", "B1")]
