"""Ergebniseingabe der Turnierleitung am Handy: lesbar, treffbar und wirklich speicherbar."""
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis.extensions import db
from tennis.models import FreizeitMatch, Match, Player, Setting, SwissMatch, Team

from tests.conftest import plaetze
from .conftest import ADMIN_PASS, ADMIN_USER, _turnier_anlegen, befuellter_server

pytestmark = pytest.mark.browser

SEITEN = ["/schedule", "/schedule/board", "/match/{offen}", "/ko",
          "/swiss?round=1", "/freizeit?round=1"]

MESSEN = """() => {
  const maengel = [];
  document.querySelectorAll('.container input:not([type=hidden]), .container select, '
      + '.container button, .tafel-knopf, .umschalter a, summary').forEach(e => {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const wer = `${e.tagName} ${e.name || e.textContent.trim()}`;
    if (r.left < -1 || r.right > innerWidth + 1) maengel.push(`${wer}: ragt bis ${r.right}`);
    if (e.type === 'checkbox') return;
    if (/INPUT|SELECT/.test(e.tagName) && parseFloat(getComputedStyle(e).fontSize) < 16)
      maengel.push(`${wer}: Schrift unter 16px`);
    if (r.height < 47.5) maengel.push(`${wer}: nur ${r.height}px hoch`);
    if (e.type === 'number' && e.matches('.satz-eingabe') && r.width < 47.5)
      maengel.push(`${wer}: nur ${r.width}px breit`);
  });
  if (document.documentElement.scrollWidth > innerWidth)
    maengel.push(`Seite ${document.documentElement.scrollWidth}px breit`);
  return maengel;
}"""


def _daten(app):
    division_id = _turnier_anlegen(app)
    jetzt = datetime.now()
    with app.app_context():
        teams = [t.id for t in Team.query.order_by(Team.id)]
        spieler = [p.id for p in Player.query.order_by(Player.id)]
        for schluessel in ("swiss_enabled", "freizeit_enabled"):
            db.session.add(Setting(key=schluessel, value="true"))

        def spiel(runde, name, a, b, ko, **ergebnis):
            m = Match(round_no=runde, round_label=name, is_ko=ko, division_id=division_id,
                      team1_id=teams[a], team2_id=teams[b], court="Platz 1",
                      start_time=jetzt + timedelta(hours=1), **ergebnis)
            db.session.add(m)
            return m

        gespielt = dict(satz1score1=6, satz1score2=2, satz2score1=6, satz2score2=2)
        spiel(101, "Halbfinale 1", 0, 5, True, **gespielt)
        spiel(101, "Halbfinale 2", 4, 1, True, **gespielt)
        spiele = {
            "finale": spiel(102, "Finale", 0, 4, True),
            "trost": spiel(201, "Platzierung 1", 2, 7, False),
            "weitere": spiel(300, "Platz 9", 6, 3, False),
        }
        for i in range(2):
            spiele[f"swiss{i}"] = SwissMatch(
                round_no=1, division_id=division_id, team1_id=teams[i], team2_id=teams[7 - i],
                start_time=jetzt, court="Platz 2", **(gespielt if i == 0 else {}))
            spiele[f"freizeit{i}"] = FreizeitMatch(
                round_no=1, division_id=division_id, start_time=jetzt,
                team1_player1_id=spieler[4 * i], team1_player2_id=spieler[4 * i + 1],
                team2_player1_id=spieler[4 * i + 2], team2_player2_id=spieler[4 * i + 3],
                **(gespielt if i == 0 else {}))
        db.session.add_all(spiele.values())
        db.session.commit()
        ids = {name: m.id for name, m in spiele.items()}
        ids["offen"] = Match.query.filter(
            Match.round_no < 100, Match.satz1score1.is_(None)).first().id
        ids["app"] = app
        return ids


@pytest.fixture(scope="module")
def server():
    with befuellter_server(_daten) as (url, ids):
        yield {"url": url, "ids": ids}


@pytest.fixture(scope="module")
def anmeldung(server, browser):
    """Einmal je Modul anmelden: die Login-Route begrenzt die Versuche."""
    kontext = browser.new_context(base_url=server["url"])
    seite = kontext.new_page()
    seite.goto("/login")
    seite.fill("input[name=username]", ADMIN_USER)
    seite.fill("input[name=password]", ADMIN_PASS)
    seite.press("input[name=password]", "Enter")
    seite.wait_for_url(lambda url: "/login" not in url)
    zustand = kontext.storage_state()
    kontext.close()
    return zustand


@pytest.fixture()
def browser_context_args(server, anmeldung):
    return {"base_url": server["url"], "viewport": {"width": 390, "height": 844},
            "is_mobile": True, "has_touch": True, "storage_state": anmeldung}


@pytest.fixture()
def ids(server):
    return server["ids"]


@pytest.fixture()
def admin(page):
    return page


@pytest.fixture()
def freie_bahn(ids, request):
    """Das Spiel des Tests ohne Ergebnis, alle anderen weit weg.

    Andere Tests tragen hier Ergebnisse ein, und je nach Tageszeit läge zur neuen Uhrzeit ein anderes Spiel.
    """
    with ids["app"].app_context():
        spiel = (db.session.get(SwissMatch, ids["swiss1"]) if "schweizer" in request.node.name
                 else db.session.get(Match, ids["offen"]))
        spiel.result_type = "normal"
        for satz in (1, 2, 3):
            setattr(spiel, f"satz{satz}score1", None)
            setattr(spiel, f"satz{satz}score2", None)
        andere = [(type(m), m.id, m.start_time) for modell in (Match, SwissMatch, FreizeitMatch)
                  for m in modell.query.filter(modell.start_time.isnot(None)) if m is not spiel]
        for modell, mid, beginn in andere:
            db.session.get(modell, mid).start_time = beginn + timedelta(days=40)
        db.session.commit()
    yield
    with ids["app"].app_context():
        for modell, mid, beginn in andere:
            db.session.get(modell, mid).start_time = beginn
        db.session.commit()


@pytest.mark.parametrize("gross", [False, True], ids=["normal", "grosse-schrift"])
@pytest.mark.parametrize("breite", [360, 390])
@pytest.mark.parametrize("pfad", SEITEN)
def test_felder_sind_lesbar_und_treffbar(admin, ids, pfad, breite, gross):
    admin.set_viewport_size({"width": breite, "height": 780})
    admin.goto(pfad.format(**ids))
    if gross:
        admin.click("#schrift-schalter")
    for knopf in admin.locator(".gespielte-zeigen").all():
        knopf.click()
    for knopf in admin.locator("details[data-handy-zu] > summary").all():
        knopf.click()
    for knopf in admin.locator(".gespielte-spiele > summary").all():
        knopf.click()
    assert admin.evaluate(MESSEN) == []


@pytest.mark.parametrize("pfad, spiel, muster", [
    ("/ko", "finale", "s{satz}_{id}_{seite}"),
    ("/ko", "trost", "p34_s{satz}_{id}_{seite}"),
    ("/ko", "weitere", "p913_s{satz}_{id}_{seite}"),
    ("/swiss?round=1", "swiss1", "satz{satz}score{seite}_{id}"),
    ("/freizeit?round=1", "freizeit1", "satz{satz}score{seite}_{id}"),
])
def test_ergebnis_laesst_sich_eintippen_und_speichern(admin, ids, pfad, spiel, muster):
    def feld(satz, seite):
        return admin.locator(f'[name="{muster.format(satz=satz, seite=seite, id=ids[spiel])}"]')

    admin.goto(pfad)
    feld(1, 1).tap()
    # Tab-Reihenfolge: Satz für Satz, obwohl die Teams untereinander stehen.
    for ziffer in "6475":
        admin.keyboard.type(ziffer)
        admin.keyboard.press("Tab")
    formular = admin.locator("form", has=feld(1, 1))
    formular.locator(".speicherleiste button").tap()
    expect(admin.locator(".alert-success")).to_be_visible()

    werte = [feld(satz, seite).input_value() for satz in (1, 2, 3) for seite in (1, 2)]
    assert werte == ["6", "4", "7", "5", "", ""]


@pytest.mark.parametrize("pfad, spiel", [("/swiss?round=1", "swiss0"),
                                         ("/freizeit?round=1", "freizeit0")])
def test_gespieltes_ergebnis_laesst_sich_korrigieren(admin, ids, pfad, spiel):
    admin.goto(pfad)
    feld = admin.locator(f'[name="satz1score2_{ids[spiel]}"]')
    if admin.locator(".gespielte-zeigen").count():
        expect(feld).to_be_hidden()
        admin.locator(".gespielte-zeigen").tap()
    feld.tap()
    admin.keyboard.type("3")
    admin.locator(".speicherleiste button").tap()
    expect(admin.locator(".alert-success")).to_be_visible()
    expect(feld).to_have_value("3")


def test_kampflos_leert_und_sperrt_die_saetze(admin, ids):
    admin.goto("/swiss?round=1")
    nummer = ids["swiss1"]
    feld = admin.locator(f'[name="satz1score1_{nummer}"]')
    if admin.locator(".gespielte-zeigen").count():
        admin.locator(".gespielte-zeigen").tap()
    if not feld.is_visible():
        admin.locator(".gespielte-zeigen").tap()
    feld.fill("6")
    typ = admin.locator(f'[name="result_type_{nummer}"]')
    typ.select_option("walkover_team2")
    expect(feld).to_have_value("")
    expect(feld).to_have_css("pointer-events", "none")
    typ.select_option("normal")
    expect(feld).to_have_css("pointer-events", "auto")


def _anlauf(admin, ids):
    return admin.locator(f'#spiel-{ids["offen"]}')


def test_nach_dem_speichern_weiter_mit_dem_naechsten_spiel(admin, ids):
    admin.goto("/schedule")
    karte = _anlauf(admin, ids)
    expect(karte).to_be_visible()
    karte.locator(".tafel-knopf").first.tap()
    # Eingaben während des Ladens gehen verloren.
    admin.wait_for_url("**/match/**")
    admin.locator('[name="satz1score1"]').fill("6")
    admin.locator('[name="satz1score2"]').fill("1")
    admin.locator('.spiel-knoepfe button').first.tap()
    admin.wait_for_url(f"**/schedule#spiel-{ids['offen']}")
    expect(admin.locator(".alert-success")).to_be_in_viewport()
    expect(karte).to_be_in_viewport()

    # Korrektur: Das Spiel bleibt an seinem Platz im Plan, dorthin geht es auch zurück.
    karte.locator(".tafel-knopf").first.tap()
    admin.wait_for_url("**/match/**")
    admin.locator('[name="satz1score2"]').fill("2")
    admin.locator('.spiel-knoepfe button').first.tap()
    admin.wait_for_url(f"**/schedule#spiel-{ids['offen']}")
    expect(karte).to_be_in_viewport()
    expect(karte.locator(".satz")).to_have_text(["6", "2"])
    expect(admin.locator(".alert-success")).to_be_in_viewport()


@pytest.mark.parametrize("ziel, andere", [("/schedule", "/schedule/board"),
                                          ("/schedule/board", "/schedule")])
def test_reiter_wechseln_die_ansicht(admin, ziel, andere):
    admin.goto(andere)
    admin.locator(f'.umschalter a[href="{ziel}"]').tap()
    admin.wait_for_url(f"**{ziel}")
    expect(admin.locator(".umschalter a[aria-current]")).to_have_attribute("href", ziel)
    links, rechts = [a.bounding_box() for a in admin.locator(".umschalter a").all()]
    assert links["y"] == rechts["y"], "Die Reiter stehen nicht nebeneinander"
    admin.set_viewport_size({"width": 1280, "height": 900})
    expect(admin.locator(".umschalter")).to_be_visible()
    expect(admin.locator("#nav-menu").get_by_role("link", name="Spielplan", exact=True)).to_have_count(1)


@pytest.mark.parametrize("pfad", ["/ko", "/swiss?round=1", "/freizeit?round=1", "/schedule"])
def test_am_desktop_bleibt_alles_offen(admin, pfad):
    admin.set_viewport_size({"width": 1280, "height": 900})
    admin.goto(pfad)
    expect(admin.locator(".gespielte-zeigen:visible")).to_have_count(0)
    assert admin.locator("tr.gespielt:not(:visible)").count() == 0
    assert admin.evaluate("document.documentElement.scrollWidth") <= 1280


@pytest.mark.parametrize("pfad, breite", [("/swiss?round=1", 1280), ("/swiss?round=1", 390), ("/swiss?round=1", 360)])
def test_termin_und_stift_stehen_in_einer_zeile(admin, pfad, breite):
    admin.set_viewport_size({"width": breite, "height": 844})
    admin.goto(pfad)
    zu_hoch = admin.evaluate("""() => [...document.querySelectorAll('.termin-zeile')]
        .filter(z => z.offsetParent && z.offsetHeight > 50).length""")
    assert admin.locator(".termin-zeile:visible").count() and zu_hoch == 0
    if breite < 769:
        versetzt = admin.evaluate("""() => [...document.querySelectorAll('td:has(> .termin-zeile)')]
            .filter(z => z.offsetParent && z.offsetHeight > 70).length""")
        assert versetzt == 0


@pytest.mark.parametrize("breite", [360, 390, 1280])
def test_termin_laesst_sich_im_spielplan_aendern(admin, ids, freie_bahn, breite):
    admin.set_viewport_size({"width": breite, "height": 844})
    admin.goto("/schedule")
    zeile = _anlauf(admin, ids)
    neu = f"11:{breite % 60:02d}"
    zeile.get_by_role("link", name="Ändern / Tauschen").click()
    admin.locator('#termin-selbst [name="start_date"]').fill(datetime.now().strftime("%Y-%m-%d"))
    admin.locator('#termin-selbst [name="start_time"]').fill(neu)
    admin.get_by_role("button", name="Weiter").click()
    admin.get_by_role("button", name="speichern").click()
    expect(admin.locator(".spielzeit", has=zeile).locator(".uhrzeit")).to_contain_text(neu)
    expect(zeile).to_be_in_viewport()


def test_termin_laesst_sich_im_schweizer_system_aendern(admin, ids, freie_bahn):
    admin.goto("/swiss?round=1")
    stift = f'a[href*="/termin/swiss/{ids["swiss1"]}?"]'
    if not admin.locator(stift).is_visible():
        admin.locator(".gespielte-zeigen").tap()
    admin.locator(stift).tap()
    admin.locator('#termin-selbst [name="start_time"]').fill("11:47")
    admin.get_by_role("button", name="Weiter").tap()
    admin.get_by_role("button", name="speichern").tap()
    expect(admin.locator(f'.swiss-time-cell[data-mid="{ids["swiss1"]}"]')).to_contain_text("11:47")


@pytest.mark.parametrize("breite", [360, 390])
@pytest.mark.parametrize("pfad", ["/config", "/divisions", "/players", "/teams", "/groups",
                                  "/availability", "/swiss", "/freizeit"])
def test_verwaltungsseiten_laufen_nicht_ueber(admin, pfad, breite):
    admin.set_viewport_size({"width": breite, "height": 844})
    admin.goto(pfad)
    if pfad == "/config":
        for feld, wert in (("t_start", "2026-08-13"), ("t_end", "2026-08-16")):
            admin.locator(f"#{feld}").fill(wert)
            admin.locator(f"#{feld}").dispatch_event("change")
        expect(admin.locator(".day-end")).to_have_count(4)
        rechts = admin.locator(".day-end").first.evaluate(
            "e => e.getBoundingClientRect().right")
        assert rechts < breite, "Das Spielende je Tag ist nur durch Scrollen erreichbar"
    zu_breit = admin.evaluate("""breite => [...document.querySelectorAll('fieldset, .container')]
        .filter(e => e.getBoundingClientRect().right > breite + 1).length""", breite)
    assert admin.evaluate("document.documentElement.scrollWidth") <= breite
    assert not zu_breit


def test_spielerliste_ist_am_handy_lesbar(admin):
    admin.goto("/players")
    name = admin.locator('[id^="player-name-"]').first
    assert name.bounding_box()["width"] > 200, "Namen brachen Buchstabe für Buchstabe um"
    knopf = admin.locator(".spieler-tabelle button:visible", has_text="Ändern").first.bounding_box()
    assert knopf["x"] + knopf["width"] <= 390, "Bearbeiten lag außerhalb des Bildschirms"


def test_teilnehmerliste_laesst_am_handy_platz_fuer_den_namen(admin):
    admin.goto("/export/teilnehmerliste")
    kopf = admin.locator("table").first.locator("th:visible")
    assert [t.strip() for t in kopf.all_inner_texts()] == ["", "Name", "Betrag (€)"]


def _gemeldet(feld):
    return feld.evaluate("e => document.activeElement === e && e.validationMessage")


def _nur_eine_zahl(admin, zusatz=""):
    """Frühere Tests können dieses Spiel schon eingetragen haben."""
    for satz in (1, 2, 3):
        for seite in (1, 2):
            admin.locator(f'[name="satz{satz}score{seite}{zusatz}"]').fill("")
    admin.locator(f'[name="satz1score1{zusatz}"]').fill("7")


def test_unvollstaendiges_ergebnis_wird_nicht_abgeschickt(admin, ids):
    gesendet = []
    admin.on("request", lambda r: r.method == "POST" and gesendet.append(r.url))

    admin.goto(f"/match/{ids['trost']}")
    _nur_eine_zahl(admin)
    speichern = admin.locator(".spiel-knoepfe button").first
    speichern.tap()
    zweites = admin.locator('[name="satz1score2"]')
    assert "Ergebnis unvollständig" in _gemeldet(zweites)
    expect(admin.locator('[name="satz1score1"]')).to_have_value("7")
    assert not gesendet

    admin.goto("/swiss?round=1")
    _nur_eine_zahl(admin, f'_{ids["swiss1"]}')
    admin.locator(f'[name="satz1score1_{ids["swiss1"]}"]').press("Enter")
    assert "Ergebnis unvollständig" in _gemeldet(
        admin.locator(f'[name="satz1score2_{ids["swiss1"]}"]'))
    assert not gesendet

    admin.locator(f'[name="satz1score2_{ids["swiss1"]}"]').fill("5")
    admin.locator(f'[name="satz1score2_{ids["swiss1"]}"]').press("Enter")
    expect(admin.locator(".alert-success")).to_contain_text("Ergebnisse gespeichert")


def test_ergebnis_entfernen_geht_auch_nach_einer_meldung(admin, ids):
    admin.goto(f"/match/{ids['weitere']}")
    _nur_eine_zahl(admin)
    admin.locator(".spiel-knoepfe button").first.tap()
    assert _gemeldet(admin.locator('[name="satz1score2"]'))
    admin.on("dialog", lambda d: d.accept())
    admin.locator(".spiel-knoepfe button.secondary").tap()
    expect(admin.locator(".alert-success")).to_contain_text("Ergebnis entfernt")


@pytest.mark.parametrize("pfad", ["/groups", "/teams", "/divisions"])
def test_loeschen_bricht_nicht_um(admin, pfad):
    admin.goto(pfad)
    knoepfe = admin.get_by_role("button", name="Löschen", exact=True)
    assert knoepfe.count()
    hoehen = knoepfe.evaluate_all("ks => ks.map(k => k.getBoundingClientRect().height)")
    assert max(hoehen) <= 50


def _unentschieden_erlauben(admin, erlaubt):
    admin.goto("/config")
    admin.locator('[name="draws_allowed"]').set_checked(erlaubt)
    admin.get_by_role("button", name="Speichern", exact=True).click()
    expect(admin.locator(".alert-success")).to_contain_text("Konfiguration gespeichert")


def test_verbotenes_unentschieden_wird_nicht_abgeschickt(admin, ids):
    _unentschieden_erlauben(admin, False)
    try:
        gesendet = []
        admin.on("request", lambda r: r.method == "POST" and gesendet.append(r.url))
        admin.goto(f"/match/{ids['weitere']}")
        _nur_eine_zahl(admin)
        admin.locator('[name="satz1score2"]').fill("7")
        speichern = admin.locator(".spiel-knoepfe button").first
        speichern.tap()
        assert "Satz 1 steht 7:7" in _gemeldet(admin.locator('[name="satz1score2"]'))

        admin.locator('[name="satz1score2"]').fill("5")
        admin.locator('[name="satz2score1"]').fill("3")
        admin.locator('[name="satz2score2"]').fill("6")
        speichern.tap()
        assert "steht es 1:1" in _gemeldet(admin.locator('[name="satz2score2"]'))
        assert not gesendet

        admin.locator('[name="satz2score1"]').fill("6")
        admin.locator('[name="satz2score2"]').fill("3")
        speichern.tap()
        expect(admin.locator(".alert-success")).to_contain_text("Ergebnis gespeichert")
    finally:
        _unentschieden_erlauben(admin, True)


def _gruppenformat(admin, format):
    admin.goto("/divisions")
    wahl = admin.locator('[name="scoring_format"]').first
    if wahl.input_value() != format:
        with admin.expect_navigation():
            wahl.select_option(format)


def test_langer_satz_zeigt_ein_feldpaar_und_passende_hinweise(admin, ids):
    _gruppenformat(admin, "long_to_9")
    try:
        admin.goto(f"/match/{ids['weitere']}")
        if admin.locator('[name="satz2score1"]').input_value():
            _nur_eine_zahl(admin)
            admin.locator('[name="satz1score2"]').fill("5")
            admin.locator(".spiel-knoepfe button").first.tap()
            expect(admin.locator(".alert-success")).to_be_visible()
            admin.goto(f"/match/{ids['weitere']}")
        zweiter = admin.locator('[name="satz2score1"]')
        hinweis = admin.locator("#score-warnings")
        expect(zweiter).to_be_hidden()
        assert admin.evaluate(MESSEN) == []
        admin.locator('[name="satz1score1"]').fill("9")
        admin.locator('[name="satz1score2"]').fill("8")
        expect(hinweis).to_be_hidden()
        admin.locator('[name="satz1score1"]').fill("6")
        expect(hinweis).to_contain_text("ein langer Satz geht bis 9")

        # Doch über mehrere Sätze gespielt: Die Felder sind erreichbar und bleiben danach offen.
        admin.get_by_role("button", name="Weitere Sätze eintragen").tap()
        expect(zweiter).to_be_focused()
        for name, wert in (("satz1score2", "3"), ("satz2score1", "6"), ("satz2score2", "4")):
            admin.locator(f'[name="{name}"]').fill(wert)
        expect(hinweis).to_be_hidden()
        admin.locator(".spiel-knoepfe button").first.tap()
        expect(admin.locator(".alert-success")).to_contain_text("Ergebnis gespeichert")
        admin.goto(f"/match/{ids['weitere']}")
        expect(zweiter).to_be_visible()
        expect(zweiter).to_have_value("6")
    finally:
        _gruppenformat(admin, "best_of_3")


def test_tauschen_am_handy(admin, ids, freie_bahn):
    """Vom Spielplan über den Vorschlag bis zum gespeicherten Tausch."""
    morgen = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    with ids["app"].app_context():
        spiel = db.session.get(Match, ids["offen"])
        spiel.start_time = morgen
        db.session.add(Match(round_no=9, division_id=spiel.division_id, team1_id=spiel.team1_id,
                             team2_id=spiel.team2_id, start_time=morgen.replace(hour=14), court="Platz 1"))
        plaetze()
    admin.goto("/schedule")
    admin.goto(admin.locator(f'a[href*="/termin/spiel/{ids["offen"]}?"]').get_attribute("href"))
    assert admin.evaluate(MESSEN) == []
    assert admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
    vorschlag = admin.locator('[name="mit"]').first
    art, nr = vorschlag.get_attribute("value").split("-")
    vorschlag.tap()
    expect(admin.get_by_role("heading", name="So speichern?")).to_be_visible()
    assert admin.evaluate(MESSEN) == []
    admin.get_by_role("button", name="Speichern", exact=True).tap()
    expect(admin.locator(".alert-success")).to_contain_text("Termine getauscht")
    assert art == "spiel"
    with ids["app"].app_context():
        assert db.session.get(Match, int(nr)).start_time == morgen


def test_gegner_tauschen_am_handy(admin, ids):
    """Vorschlag und eigene Auswahl passen auf die Seite, und der Tausch wird gespeichert."""
    with ids["app"].app_context():
        teams = [t.id for t in Team.query.order_by(Team.id)]
        division_id = db.session.get(SwissMatch, ids["swiss1"]).division_id
        spiele = [SwissMatch(round_no=3, division_id=division_id, team1_id=teams[i], team2_id=teams[i + 1])
                  for i in (0, 2)]
        db.session.add_all(spiele)
        db.session.commit()
        eins, zwei = (m.id for m in spiele)
    admin.goto(f"/termin/swiss/{eins}?next=/swiss?round=3")
    expect(admin.get_by_role("heading", name="Gegner tauschen")).to_be_visible()
    assert admin.evaluate(MESSEN) == []
    expect(admin.locator('button[name="gegen"]').first).to_be_visible()
    admin.locator('select[name="gegen"]').select_option(f"{zwei}-2")
    admin.locator("#gegner-selbst button").tap()
    expect(admin.get_by_role("heading", name="So speichern?")).to_be_visible()
    assert admin.evaluate(MESSEN) == []
    admin.get_by_role("button", name="Speichern", exact=True).tap()
    expect(admin.locator(".alert-success")).to_contain_text("Gegner getauscht")
    with ids["app"].app_context():
        assert db.session.get(SwissMatch, eins).team2_id == teams[3]
