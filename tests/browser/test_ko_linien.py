"""Die Linien im Endrundenbaum führen dorthin, wo die Teams wirklich weiterspielen."""
from pathlib import Path

import pytest

from tennis.extensions import db as _db
from tennis.models import Match
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _aktiv, _gruppenphase, _start

pytestmark = pytest.mark.browser

WEGE = {99: (100, 108, 109, 110, 111), 100: (101, 106, 107), 101: (102, 103),
        106: (104, 105), 107: (104, 105),
        **{runde: (112, 113, 116, 117) for runde in (108, 109, 110, 111)}}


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
    assert len(erwartet) == 16 + 8 + 4 + 4 + 8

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


def test_linien_bei_drei_gruppen(page, auth_client):
    """Vom Viertelfinale führen Linien ins Halbfinale und zum Spiel um Platz 5, vom Freilos nur ins Halbfinale."""
    div = _division_mit_gruppen(3, 3)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    _start(auth_client, mit_platzierung="on")

    def linien():
        page.set_content(auth_client.get("/ko").get_data(as_text=True))
        page.wait_for_selector("#koConnectors polyline", state="attached")
        nummer = {str(m.id): str(m.round_no) for m in Match.query}
        return sorted((nummer.get(a, a.split("-")[0]), nummer.get(b, b.split("-")[0]))
                      for a, b in page.eval_on_selector_all(
                          "#koConnectors polyline", "els => els.map(e => [e.dataset.von, e.dataset.nach])"))

    assert linien() == [("freilos", "offen")] * 2
    for m in Match.query.filter_by(round_no=100).all():
        auth_client.post(f"/match/{m.id}", data={"result_type": "normal", "satz1score1": 6, "satz1score2": 1})
    assert linien() == [("100", "101")] * 2 + [("100", "104")] * 2 + [("freilos", "101")] * 2


def test_linien_beginnen_in_der_mitte_und_folgen_dem_zwoelferfeld(page, auth_client):
    div = _division_mit_gruppen(4, 3, 3)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    _start(auth_client, mit_platzierung="on")
    for m in Match.query.filter_by(round_no=99).all():
        auth_client.post(f"/match/{m.id}", data={"result_type": "normal", "satz1score1": 6, "satz1score2": 1})
    page.set_content(auth_client.get("/ko").get_data(as_text=True))
    page.wait_for_selector("#koConnectors polyline", state="attached")
    page.add_style_tag(path=str(Path(__file__).parents[2] / "tennis" / "static" / "styles.css"))
    page.evaluate("drawConnectors()")
    nummer = {str(m.id): str(m.round_no) for m in Match.query}
    linien = page.eval_on_selector_all("#koConnectors polyline", """els => els.map(e => {
        const oben = document.querySelector('.ko-tree-container').getBoundingClientRect().top;
        const abstand = (id, y) => {
            const box = document.querySelector(`[data-match-id="${id}"]`);
            const termin = box.querySelector('.baum-termin'), r = box.getBoundingClientRect();
            const von = termin ? termin.getBoundingClientRect().bottom : r.top;
            return y - ((von + r.bottom) / 2 - oben);
        };
        return [e.dataset.von, e.dataset.nach, abstand(e.dataset.von, e.points[0].y),
                abstand(e.dataset.nach, e.points[3].y)];
    })""")
    assert sorted((nummer.get(a, "freilos"), nummer[b]) for a, b, *_ in linien) == (
        [("99", "100")] * 4 + [("99", "112")] * 2 + [("99", "113")] * 2 + [("freilos", "100")] * 4)
    assert page.locator("#koTree .baum-termin").count(), "auch Spiele mit Terminzeile müssen dabei sein"
    assert all(abs(x) < 1.5 for *_, von, nach in linien for x in (von, nach)), linien
