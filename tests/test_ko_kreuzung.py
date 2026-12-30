"""Der Platzhalter-Plan muss die Paarung abbilden, die ko_edit_results später wirklich baut.

Das Tableau kreuzt: Sieger Viertelfinale 1 trifft im Halbfinale auf Sieger Viertelfinale 3,
nicht auf den aus Viertelfinale 2. Weil Viertelfinale 1 und 2 beide aus dem Gruppenpaar A/B
kommen, würde eine sequenzielle Paarung die beiden Gruppensieger A und B schon im
Halbfinale zusammenbringen – und im Ablaufplan stünden Platzhalter, die der Realität
widersprechen.
"""
from tennis.extensions import db as _db
from tennis.models import Match
from tennis.routes.ko import ko_bracket_plan


def _plan_paarungen(division, runde_no):
    return [(e["team1_hint"], e["team2_hint"])
            for e in ko_bracket_plan(division, mit_platzierung=True)
            if e["round_no"] == runde_no]


def test_plan_kreuzt_die_halbfinals(app, vier_gruppen_division):
    with app.app_context():
        division = vier_gruppen_division()
        assert _plan_paarungen(division, 101) == [
            ("Sieger Viertelfinale 1", "Sieger Viertelfinale 3"),
            ("Sieger Viertelfinale 2", "Sieger Viertelfinale 4"),
        ]
        # Die Verlierer-Schiene kreuzt genauso.
        assert _plan_paarungen(division, 106) == [
            ("Verlierer Viertelfinale 1", "Verlierer Viertelfinale 3")]
        assert _plan_paarungen(division, 107) == [
            ("Verlierer Viertelfinale 2", "Verlierer Viertelfinale 4")]


def test_echte_halbfinals_folgen_demselben_kreuz(app, auth_client, vier_gruppen_division):
    """Gegenprobe: die aus Ergebnissen erzeugten Halbfinals paaren wie der Plan."""
    with app.app_context():
        division = vier_gruppen_division()
        division_id = division.id
        vf = Match.query.filter_by(division_id=division_id, is_ko=True,
                                   round_no=100).order_by(Match.round_label).all()
        assert len(vf) == 4, [m.round_label for m in vf]
        sieger = {}
        daten = {}
        for i, m in enumerate(vf):
            daten[f"match_id_{i}"] = m.id
            daten[f"result_type_{i}"] = "normal"
            daten[f"s1_{m.id}_1"] = "6"
            daten[f"s1_{m.id}_2"] = "2"
            sieger[m.round_label] = m.team1_id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id
    auth_client.post("/ko/edit", data=daten, follow_redirects=True)

    with app.app_context():
        hf = Match.query.filter_by(division_id=division_id, is_ko=True,
                                   round_no=101).order_by(Match.round_label).all()
        assert len(hf) == 2, [m.round_label for m in hf]
        paarungen = {(m.team1_id, m.team2_id) for m in hf}
        erwartet = {
            (sieger["Viertelfinale 1"], sieger["Viertelfinale 3"]),
            (sieger["Viertelfinale 2"], sieger["Viertelfinale 4"]),
        }
        assert paarungen == erwartet, (
            f"Halbfinals paaren anders als der Plan: {paarungen} statt {erwartet}")
