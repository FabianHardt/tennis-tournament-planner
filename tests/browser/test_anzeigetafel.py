"""Die Anzeigetafel am Beamer: nichts abgeschnitten, frische Folien ohne Neuladen."""
import re
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db as _db
from tennis.models import Division, Group, Match, Player, Team
from tests.test_ruhmeshalle import _archiv

from . import pages
from .conftest import befuellter_server
from .test_spielbetrieb import konten_und_turnier

pytestmark = pytest.mark.browser

LANG = "Maximiliane von Hohenstein-Oberberg & Friedrich-Wilhelm Mühlenkamp & Ann-Kathrin Dornbach"


EINGEPASST = """() => [...document.querySelectorAll('.atz-slide')]
    .every(s => s.scrollHeight <= s.clientHeight && s.scrollWidth <= s.clientWidth)"""


def _voller_tag(app):
    """Acht Plätze, lange Namen, eine Sechsergruppe und eine Endrunde."""
    konten_und_turnier(app)
    with app.app_context():
        setze_einstellung("tournament_courts", ", ".join(f"Platz {i}" for i in range(1, 9)))
        setze_einstellung("court_visibility", "immer")
        jetzt = datetime.now().replace(second=0, microsecond=0)
        for name, ko in (("Mixed", False), ("Damen Doppel 50+", True)):
            kategorie = Division(name=name, scoring_format="best_of_3")
            _db.session.add(kategorie)
            _db.session.flush()
            gruppe = Group(name="Gruppe A", division_id=kategorie.id)
            _db.session.add(gruppe)
            _db.session.flush()
            teams = []
            for i in range(8 if ko else 6):
                paar = [Player(first_name=f"{n}{i}", last_name="Lang", division_id=kategorie.id) for n in "ab"]
                _db.session.add_all(paar)
                _db.session.flush()
                teams.append(Team(name=f"{LANG} {i}", division_id=kategorie.id, group_id=gruppe.id,
                                  player1_id=paar[0].id, player2_id=paar[1].id))
            _db.session.add_all(teams)
            _db.session.flush()
            for i in range(8):
                m = Match(division_id=kategorie.id, team1_id=teams[i % 4].id, team2_id=teams[4 + i % 2].id,
                          round_no=1, start_time=jetzt, court=f"Platz {i + 1}")
                if ko:
                    m.is_ko, m.round_no, m.round_label = True, 100, f"Viertelfinale {i + 1}"
                    if i >= 4:
                        break
                    if i % 2:
                        m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2 = 6, 7, 7, 6
                        m.satz3score1, m.satz3score2, m.result_entered_at = 10, 8, jetzt
                _db.session.add(m)
        setze_einstellung("ruhmeshalle_enabled", "true")
        _db.session.commit()
        _archiv("Muster-Cup der Tennisfreunde am See", 2025,
                namen=("Oberhuber-Musterhausen-Beispielstein", "Hohenstein-Oberberg", "Dachs", "Elster"),
                runden=((102, "Finale", 0, 1), (103, "Spiel um Platz 3", 2, 3)))
    return app


@pytest.fixture(scope="module")
def _server():
    with befuellter_server(_voller_tag) as (url, app):
        yield url, app


@pytest.fixture()
def browser_context_args(_server):
    return {"base_url": _server[0]}


# Ohne Webfont hängt die Breite vom Rechner am Beamer ab, Verdana steht für eine breite Schrift.
@pytest.mark.parametrize("schrift", [None, "Verdana, 'DejaVu Sans'"])
@pytest.mark.parametrize("breite, hoehe", [(1920, 1080), (1280, 720)])
def test_nichts_ist_abgeschnitten(page, breite, hoehe, schrift):
    page.set_viewport_size({"width": breite, "height": hoehe})
    pages.login(page, "anzeige", "sommer-2027")
    typen = set()
    for rund in range(3):
        page.goto(f"/anzeigetafel?rund={rund}")
        page.evaluate("document.body.classList.add('atz-fullscreen')")
        if schrift:
            page.add_style_tag(content="#atz-slides { margin-bottom: 1px; }"  # passt neu ein
                               f".atz-slide * {{ font-family: {schrift} !important; }}")
        page.wait_for_function(EINGEPASST)
        folien = page.evaluate("""() => [...document.querySelectorAll('.atz-slide')].map(s => {
            const r = s.getBoundingClientRect();
            const raus = [...s.querySelectorAll('*')].some(e => {
                const k = e.getBoundingClientRect();
                return k.bottom > r.bottom + 1 || k.top < r.top - 1 || k.right > r.right + 1;
            });
            return [s.dataset.slideType, raus];
        })""")
        assert [typ for typ, raus in folien if raus] == []
        typen |= {typ for typ, _ in folien}
        assert page.evaluate("getComputedStyle(document.getElementById('atz-schirm')).height") == f"{hoehe}px"
    assert {"jetzt", "ergebnisse", "tabelle", "endrunde", "zahlen", "ruhmeshalle"} <= typen


def test_auffrischen_wechselt_rund_ums_turnier_erst_nach_dem_zeigen(page):
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.install()
    anfragen = []
    page.on("request", lambda r: anfragen.append(r.url.split("rund=")[1]) if "rund=" in r.url else None)
    pages.login(page, "anzeige", "sommer-2027")
    page.goto("/anzeigetafel")
    anzahl = page.locator(".atz-slide").count()
    page.locator("#atz-prev").click()
    expect(page.locator(".atz-slide.active")).to_have_attribute("data-rund", "")
    expect(page.locator("#atz-counter")).to_have_text(f"{anzahl} / {anzahl}")
    page.locator("#atz-next").click()
    with page.expect_response("**/anzeigetafel?rund=1"):
        page.clock.run_for(71_000)
    assert anfragen[0] == "1"
    assert page.locator(".atz-slide.active").count() == 1


def test_im_vollbild_erscheinen_die_knoepfe_nur_bei_mausbewegung(page):
    page.set_viewport_size({"width": 1280, "height": 720})
    page.clock.install()
    pages.login(page, "anzeige", "sommer-2027")
    leiste = page.locator("#atz-controls")
    expect(leiste).to_have_css("opacity", "1")
    assert leiste.evaluate("e => e.clientHeight") < 100, "Die Knöpfe stehen in einer Zeile"
    page.locator("#atz-fullscreen").click()
    expect(page.locator("body")).to_have_class("atz-fullscreen")
    page.mouse.move(600, 300)
    page.mouse.move(610, 310)
    expect(leiste).to_have_css("opacity", "1")
    assert page.locator("#atz-schirm").bounding_box()["y"] == 0

    # Der Zeiger bleibt auf der Folie liegen: Die Knöpfe gehen, die Tafel läuft weiter.
    vorher = page.locator("#atz-counter").text_content()
    page.clock.run_for(11_000)
    expect(leiste).to_have_css("opacity", "0")
    assert page.locator("#atz-counter").text_content() != vorher


def test_kopf_zeigt_uhrzeit_und_stand(page):
    page.set_viewport_size({"width": 1280, "height": 720})
    pages.login(page, "anzeige", "sommer-2027")
    expect(page.locator("#atz-uhr")).to_have_text(re.compile(r"^\d\d:\d\d$"))
    expect(page.locator("#atz-stand")).to_have_text(re.compile(r"\d+ von \d+ gespielt"))
