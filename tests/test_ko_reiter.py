"""Die Runden-Reiter der Endrunde am Handy, auch für noch nicht ausgespielte Runden."""
import re

from tennis.extensions import db as _db
from tennis.models import Match


def _reiter(client, division_id):
    with client.session_transaction() as sess:
        sess["division_id"] = division_id
    html = client.get("/ko").get_data(as_text=True)
    handy = html[html.index('class="ko-mobile-view"'):html.index("function drawConnectors")]
    titel = re.findall(r'aria-selected="(true|false)">([^<]+)</button>', handy)
    felder = handy.split('role="tabpanel">')[1:]
    return [name for _, name in titel], [name for an, name in titel if an == "true"], felder


def test_alle_runden_stehen_von_anfang_an_da(auth_client, achtelfinale):
    namen, offen, felder = _reiter(auth_client, achtelfinale)
    assert namen == ["Achtelfinale", "Viertelfinale", "Halbfinale", "Finale"]
    assert offen == ["Achtelfinale"]
    assert felder[0].count('id="spiel-') == Match.query.filter_by(
        division_id=achtelfinale, round_no=99).count()
    assert "Sieger → Viertelfinale 1" in felder[0]
    assert "Sieger Halbfinale 1" in felder[3] and 'id="spiel-' not in felder[3]


def test_gespielte_runde_oeffnet_den_naechsten_reiter(auth_client, achtelfinale):
    for m in Match.query.filter_by(division_id=achtelfinale, round_no=99):
        m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2 = 6, 1, 6, 2
    _db.session.commit()
    _, offen, felder = _reiter(auth_client, achtelfinale)
    assert offen == ["Viertelfinale"]
    assert "Sieger →" not in felder[0]


def test_spiele_ohne_bezeichnung_stehen_einzeln_im_reiter(auth_client, tournament):
    from tennis.extensions import db
    from tennis.models import Division, Match
    from tennis.routes.ko import ko_reiter

    teams = tournament["teams"]
    spiele = [Match(round_no=101, is_ko=True, division_id=tournament["division_id"],
                    team1_id=teams[a], team2_id=teams[b]) for a, b in (("A1", "B1"), ("A2", "B2"))]
    db.session.add_all(spiele)
    db.session.commit()
    assert auth_client.get("/ko").status_code == 200

    reiter = ko_reiter(db.session.get(Division, tournament["division_id"]), spiele, [])
    gezeigt = [s for r in reiter for s in r["haupt"] if s["match"]]
    assert [s["match"].id for s in gezeigt] == [m.id for m in spiele]
    assert all(s["name"] for s in gezeigt)
