"""Die Warnung nach einem späten Gruppenergebnis: lesbar und bis zum Anpassen bedienbar."""
import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import Division, Group, Match, Player, Team
from tennis.routes.ko import _erzeuge_ko_tableau
from tests.browser.conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server
from tests.browser.test_lesbarkeit import SCHIRME, _pruefe_lesbarkeit
from tests.browser.test_turniere import _bild

pytestmark = pytest.mark.browser


def _anlegen(app):
    _turnier_anlegen(app)
    with app.app_context():
        div = Division(name="Damen Spätrunde", scoring_format="one_set")
        db.session.add(div)
        db.session.flush()
        for g in "AB":
            gruppe = Group(name=f"Gruppe {g}", division_id=div.id)
            db.session.add(gruppe)
            db.session.flush()
            teams = []
            for n in range(1, 5):
                spieler = [Player(first_name=v, last_name=f"Muster{g}{n}") for v in ("Ida", "Ute")]
                db.session.add_all(spieler)
                db.session.flush()
                teams.append(Team(name=f"Team {g}{n}", division_id=div.id, group_id=gruppe.id,
                                  player1_id=spieler[0].id, player2_id=spieler[1].id))
            db.session.add_all(teams)
            db.session.flush()
            for i, a in enumerate(teams):
                for b in teams[i + 1:]:
                    db.session.add(Match(round_no=1, division_id=div.id, team1_id=a.id, team2_id=b.id,
                                         satz1score1=6, satz1score2=2, round_label=f"Gruppe {g}, Runde 1"))
        db.session.commit()
        with app.test_request_context():
            _erzeuge_ko_tableau(div.id)
        spiel = Match.query.filter_by(division_id=div.id, round_no=1).order_by(Match.id).first()
        spiel.satz1score1, spiel.satz1score2 = 2, 6
        db.session.commit()


@pytest.fixture
def browser_context_args():
    with befuellter_server(_anlegen) as (url, _):
        yield {"base_url": url}


@pytest.mark.parametrize("schirm", SCHIRME)
def test_warnung_pruefen_und_anpassen(page, schirm):
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/login")
    page.fill("#username", ADMIN_USER)
    page.fill("#password", ADMIN_PASS)
    page.press("#password", "Enter")
    page.wait_for_url(lambda url: not url.endswith("/login"))
    page.goto("/teams")
    _bild(page, f"warnung-{schirm}")
    page.get_by_role("button", name="Paarungen prüfen").click()
    page.wait_for_url("**/ko")
    kasten = page.locator(".hinweis", has_text="passen nicht mehr zur Gruppentabelle")
    expect(kasten).to_have_count(1)
    expect(kasten).to_contain_text("Laut Tabelle: Team A2 gegen Team B2")
    _bild(page, f"abgleich-{schirm}")
    # Nur der Warnkasten: Die Planungswerkzeuge darunter sind für Admins kleiner gesetzt.
    kasten.evaluate("k => [...k.parentElement.children].forEach(e => { if (e !== k) e.style.display = 'none' })")
    _pruefe_lesbarkeit(page)
    page.reload()
    page.get_by_role("button", name="Paarungen anpassen").click()
    expect(page.get_by_text("Die Paarungen entsprechen jetzt der Gruppentabelle.")).to_be_visible()
    expect(kasten).to_have_count(0)
