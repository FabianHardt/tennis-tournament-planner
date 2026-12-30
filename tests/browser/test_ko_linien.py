"""Die Linien im Endrundenbaum führen dorthin, wo die Teams wirklich weiterspielen."""
import pytest

from tennis.extensions import db as _db
from tennis.models import Match

pytestmark = pytest.mark.browser

WEGE = {99: (100, 108, 109, 110, 111), 100: (101, 106, 107), 101: (102, 103),
        106: (104, 105), 107: (104, 105),
        108: (112, 113), 109: (112, 113), 110: (112, 113), 111: (112, 113)}


@pytest.fixture()
def browser_context_args():
    return {"viewport": {"width": 1900, "height": 1400}}


def test_linien_folgen_den_paarungen(page, auth_client, achtelfinale):
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
    for _ in range(4):
        daten = {}
        for m in Match.query.filter_by(division_id=achtelfinale):
            if not m.is_completed:
                daten |= {f"s1_{m.id}_1": "6", f"s1_{m.id}_2": "1"}
        auth_client.post("/ko/edit", data=daten)

    spiele = Match.query.filter_by(division_id=achtelfinale).all()
    erwartet = {
        (str(von.id), str(nach.id)) for von in spiele for nach in spiele
        if nach.round_no in WEGE.get(von.round_no, ())
        and {von.team1_id, von.team2_id} & {nach.team1_id, nach.team2_id}
    }
    assert len(erwartet) == 16 + 8 + 4 + 4 + 4

    page.set_content(auth_client.get("/ko").get_data(as_text=True))
    page.wait_for_selector("#koConnectors polyline", state="attached")
    linien = page.eval_on_selector_all(
        "#koConnectors polyline", "els => els.map(e => [e.dataset.von, e.dataset.nach])")
    assert len(linien) == len(erwartet)
    assert {tuple(l) for l in linien} == erwartet


def test_linien_trotz_offener_platzierungsspiele(page, auth_client, viertelfinale_mit_halbfinale):
    """Platzhalter haben keine Teams und dürfen das Zeichnen nicht abbrechen."""
    fehler = []
    page.on("pageerror", lambda e: fehler.append(str(e)))
    page.set_content(auth_client.get("/ko").get_data(as_text=True))
    page.wait_for_selector("#koConnectors polyline", state="attached")
    assert page.locator("#koConnectors polyline").count() == 4
    assert not fehler


@pytest.fixture()
def viertelfinale_mit_halbfinale(auth_client, achtelfinale):
    """Halbfinals stehen, die Spiele um Platz 5–8 noch nicht."""
    spiele = Match.query.filter_by(division_id=achtelfinale, round_no=99).order_by(Match.id).all()
    for m in spiele[4:]:
        _db.session.delete(m)
    for nr, m in enumerate(spiele[:4], 1):
        m.round_no, m.round_label, m.satz1score1, m.satz1score2 = 100, f"Viertelfinale {nr}", 6, 1
    for nr in (1, 2):
        _db.session.add(Match(round_no=101, is_ko=True, division_id=achtelfinale,
                              round_label=f"Halbfinale {nr}", team1_id=spiele[nr - 1].team1_id,
                              team2_id=spiele[nr + 1].team1_id))
    _db.session.commit()
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
