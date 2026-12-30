"""Auch die Verlierer der Platzierungsrunde spielen ihren Rang aus.

Aus der Platzierungsrunde entstand bisher nur ein Finale der beiden Sieger; die beiden
Verlierer bekamen kein Spiel und teilten sich die letzten Ränge unentschieden. Die
Kategorien mit größerem Tableau ziehen ihre Verlierer-Schiene dagegen bis "Spiel um
Platz 7" durch — die beiden Schienen waren also unterschiedlich weit gebaut.
"""
from tennis.extensions import db as _db
from tennis.models import Match


def _platzierungsrunde(division_id, teams):
    """Zwei Platzierungsspiele anlegen, wie generate_plate34_matches sie erzeugt."""
    paare = [(teams["A1"], teams["A2"]), (teams["A3"], teams["A4"])]
    for i, (t1, t2) in enumerate(paare, start=1):
        _db.session.add(Match(round_no=201, division_id=division_id, is_ko=False,
                              team1_id=t1, team2_id=t2,
                              round_label=f"Platzierung R1 – {i}"))
    _db.session.commit()


def test_verlierer_der_platzierungsrunde_bekommen_ein_spiel(app, auth_client, tournament):
    division_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _platzierungsrunde(division_id, teams)
        # Ein KO-Halbfinale, damit sich die Platznummer ableiten lässt (4 KO-Teams).
        _db.session.add(Match(round_no=101, division_id=division_id, is_ko=True,
                              team1_id=teams["B1"], team2_id=teams["B2"],
                              round_label="Halbfinale 1"))
        _db.session.add(Match(round_no=101, division_id=division_id, is_ko=True,
                              team1_id=teams["B3"], team2_id=teams["B4"],
                              round_label="Halbfinale 2"))
        _db.session.commit()
        r1 = Match.query.filter_by(division_id=division_id, round_no=201).order_by(Match.id).all()
        daten = {}
        for i, m in enumerate(r1):
            daten[f"p34_match_id_{i}"] = m.id
            daten[f"p34_result_type_{i}"] = "normal"
            daten[f"p34_s1_{m.id}_1"] = "6"
            daten[f"p34_s1_{m.id}_2"] = "2"
        verlierer = {m.team2_id for m in r1}

    auth_client.post("/ko/plate34/edit", data=daten, follow_redirects=True)

    with app.app_context():
        folge = Match.query.filter_by(division_id=division_id, round_no=202).all()
        labels = sorted(m.round_label for m in folge)
        assert "Platzierung Finale" in labels, labels
        verlierer_spiel = [m for m in folge if m.round_label != "Platzierung Finale"]
        assert verlierer_spiel, f"Kein Spiel für die Verlierer angelegt: {labels}"
        m = verlierer_spiel[0]
        assert {m.team1_id, m.team2_id} == verlierer, "Falsche Teams im Verlierer-Spiel"
        # 4 Teams im KO -> Sieger um 5/6, Verlierer um 7/8
        assert m.round_label == "Spiel um Platz 7", m.round_label
