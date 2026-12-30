"""Hinweise im Ergebnisformular: nur bei Ergebnissen, die es so nicht geben kann."""
import pytest

from tennis.extensions import db
from tennis.models import Division, Match, Team

from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server

pytestmark = pytest.mark.browser

#: Ergebnis im KO-Format „Best of 3“ und der erwartete Hinweis
FAELLE = [((9, 6), None), ((9, 8), None), ((8, 3), "mehr als 7"), ((6, 4, 3, 6, 10, 7), None),
          ((6, 4, 3, 6, 12, 10), None), ((5, 7, 6, 0, 13, 10), "zwei Punkten"), ((6, 4, 3, 6, 10, 9), "zwei Punkten"),
          ((6, 4, 3, 6, 6, 3), None), ((9, 1, 6, 2), "mehr als 7")]


def _anlegen(app):
    division_id = _turnier_anlegen(app)
    with app.app_context():
        db.session.get(Division, division_id).ko_scoring_format = "best_of_3"
        eins, zwei = Team.query.order_by(Team.id).limit(2)
        m = Match(round_no=101, round_label="Halbfinale 1", is_ko=True, division_id=division_id,
                  team1_id=eins.id, team2_id=zwei.id)
        db.session.add(m)
        db.session.commit()
        return m.id


@pytest.fixture(scope="module")
def server():
    with befuellter_server(_anlegen) as (url, spiel_id):
        yield url, spiel_id


@pytest.fixture
def browser_context_args(server):
    return {"base_url": server[0]}


def test_hinweise_im_ergebnisformular(page, server):
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))
    page.goto(f"/match/{server[1]}")
    if page.get_by_role("button", name="Weitere Sätze eintragen").count():
        page.get_by_role("button", name="Weitere Sätze eintragen").click()
    kasten = page.locator("#score-warnings")
    for saetze, hinweis in FAELLE:
        for i in range(6):
            page.fill(f"[name=satz{i // 2 + 1}score{i % 2 + 1}]", str(saetze[i]) if i < len(saetze) else "")
        if hinweis:
            assert hinweis in kasten.inner_text(), saetze
        else:
            assert not kasten.is_visible(), (saetze, kasten.inner_text())
