"""Lesbarkeit der Spielerseiten: Schriftgröße, Kontrast und Trefferflächen.

Viele Teilnehmende sind über 60 und lesen am Handy im Freien. Gemessen wird im Browser,
weil erst die Kaskade aus Stylesheet, Inline-Stil und Transparenz ergibt, was ankommt.
"""
from datetime import datetime, timedelta

import pytest
from playwright.sync_api import expect

from tennis import zugriff
from tennis.extensions import db as _db
from tennis.models import KoSlot, Match, Setting, Team
from tests.browser.conftest import _turnier_anlegen, befuellter_server
from tests.conftest import achtelfinale_anlegen

pytestmark = pytest.mark.browser

MIN_SCHRIFT = 16
MIN_ZIEL = 48

SCHIRME = {"handy": {"width": 390, "height": 844}, "desktop": {"width": 1280, "height": 900}}

#: (Pfad, angemeldeter Name nötig, Kategorie). Die Anmeldungen misst test_anmeldung.py.
SEITEN = {
    "start": ("/", False, "gruppen"),
    "start-mit-name": ("/", True, "gruppen"),
    "mein-spielplan-suche": ("/mein-spielplan", False, "gruppen"),
    "mein-spielplan": ("/mein-spielplan", True, "gruppen"),
    "spielplan": ("/schedule/board", False, "gruppen"),
    "spielplan-liste": ("/schedule", False, "gruppen"),
    "endrunde-klein": ("/ko", False, "gruppen"),
    "endrunde-gross": ("/ko", False, "sechzehn"),
    "registrierung": ("/register", False, "gruppen"),
    "impressum": ("/impressum", False, "gruppen"),
    "datenschutz": ("/datenschutz", False, "gruppen"),
    "anmelden": ("/login", False, "gruppen"),
    "nicht-gefunden": ("/gibt-es-nicht", False, "gruppen"),
}

MESSEN = r"""([minSchrift, minZiel]) => {
  const zahl = s => { const m = (s.match(/[\d.]+/g) || []).map(Number);
                      return m.length < 4 ? [...m.slice(0, 3), 1] : m.slice(0, 4); };
  const misch = (o, u) => [0, 1, 2].map(i => o[i] * o[3] + u[i] * (1 - o[3])).concat(1);
  const hell = c => { const f = c.slice(0, 3).map(v => { v /= 255;
      return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
      return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const kontrast = (a, b) => { const x = hell(a), y = hell(b);
      return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const schichten = c => {
      const verlauf = c.backgroundImage.includes('gradient')
          ? (c.backgroundImage.match(/rgba?\([^)]*\)/g) || []).map(zahl) : [];
      return verlauf.length ? verlauf : [zahl(c.backgroundColor)]; };
  // Alle Farben, die hinter dem Element liegen können (ein Verlauf hat mehrere).
  const grund = e => {
      const darueber = [];
      let unten = [[255, 255, 255, 1]];
      for (let b = e; b; b = b.parentElement) {
          const s = schichten(getComputedStyle(b));
          if (s.every(f => f[3] >= .99)) { unten = s; break; }
          darueber.push(s);
      }
      return darueber.reverse().reduce(
          (u, s) => s.flatMap(o => u.map(x => misch(o, x))), unten); };
  const name = e => e.tagName.toLowerCase() + '.' + (e.getAttribute('class') || '')
      + ' „' + e.textContent.trim().replace(/\s+/g, ' ').slice(0, 30) + '“';
  const klein = new Set(), blass = new Set(), schmal = new Set();
  for (const e of document.querySelectorAll('body *')) {
      if (e.closest('svg') || ['SCRIPT', 'STYLE', 'OPTION'].includes(e.tagName)) continue;
      const text = [...e.childNodes].filter(k => k.nodeType === 3).map(k => k.textContent).join('');
      if (!/[\p{L}\p{N}]/u.test(text)) continue;
      const r = e.getBoundingClientRect(), c = getComputedStyle(e);
      if (!r.width || !r.height || c.visibility === 'hidden') continue;
      const gr = parseFloat(c.fontSize);
      if (gr < minSchrift - .01) klein.add(name(e) + ' ' + gr.toFixed(1) + 'px');
      let deckung = 1;
      for (let b = e; b; b = b.parentElement) deckung *= parseFloat(getComputedStyle(b).opacity);
      const farbe = zahl(c.color); farbe[3] *= deckung;
      const wert = Math.min(...grund(e).map(g => kontrast(misch(farbe, g), g)));
      const gross = gr >= 24 || (gr >= 18.66 && +c.fontWeight >= 700);
      if (wert < (gross ? 3 : 4.5)) blass.add(name(e) + ' ' + wert.toFixed(1) + ':1');
  }
  for (const e of document.querySelectorAll('a, button, select, summary, input:not([type=hidden])')) {
      // Ein Kästchen trifft man über seine Beschriftung.
      const r = (['checkbox', 'radio'].includes(e.type) && e.closest('label') || e).getBoundingClientRect();
      if (r.width && r.height && r.height < minZiel - .5)
          schmal.add(name(e) + ' ' + r.height.toFixed(0) + 'px');
  }
  return {klein: [...klein], blass: [...blass], schmal: [...schmal]};
}"""


def _alles_anlegen(app):
    """Gruppenphase, laufende Endrunde mit Trostrunde und ein fertiges 16er-Tableau."""
    gruppen = _turnier_anlegen(app)
    jetzt = datetime.now()
    with app.app_context():
        t = [team.id for team in Team.query.order_by(Team.id)]
        pid = _db.session.get(Team, t[0]).player1_id
        _db.session.add(Setting(key="self_registration_enabled", value="true"))

        def spiel(runde, label, a, b, ko=True, **felder):
            _db.session.add(Match(round_no=runde, round_label=label, is_ko=ko,
                                  division_id=gruppen, team1_id=t[a], team2_id=t[b], **felder))
        spiel(101, "Halbfinale 1", 0, 5, satz1score1=6, satz1score2=2)
        spiel(101, "Halbfinale 2", 4, 1, result_type="walkover_team1")
        spiel(102, "Finale", 0, 4, start_time=jetzt - timedelta(minutes=5), court="Platz 1")
        spiel(103, "Spiel um Platz 3", 5, 1, start_time=jetzt - timedelta(days=1),
              court="Platz 2", satz1score1=6, satz1score2=4)
        for runde, a, b, stand in ((311, 2, 7, 6), (312, 3, 6, None)):
            spiel(runde, "Restplätze", a, b, ko=False, satz1score1=stand,
                  satz1score2=1 if stand else None)
        spiel(201, "Platzierung 1", 2, 7, ko=False, satz1score1=9, satz1score2=5)
        spiel(201, "Platzierung 2", 6, 3, ko=False)
        _db.session.add(KoSlot(division_id=gruppen, round_no=202, label="Platzierung Finale",
                               start_time=jetzt + timedelta(days=2)))
        _db.session.add(Setting(key="welcome_text", value="Willkommen beim Turnier."))
        _db.session.commit()

        sechzehn = achtelfinale_anlegen()
        client = app.test_client()
        app.config["WTF_CSRF_ENABLED"] = False
        client.post("/login", data={"username": "admin", "password": "admin"})
        with client.session_transaction() as sess:
            sess["division_id"] = sechzehn
        # Bis zu den Halbfinals: danach stehen Platzhalter und Paarungen nebeneinander.
        for _ in range(2):
            daten = {}
            for m in Match.query.filter_by(division_id=sechzehn):
                if not m.is_completed:
                    daten |= {f"s1_{m.id}_1": "6", f"s1_{m.id}_2": "1"}
            client.post("/ko/edit", data=daten)
        client.post("/logout")
        app.config["WTF_CSRF_ENABLED"] = True
        assert Match.query.filter_by(division_id=sechzehn, round_no=101).count() == 2
    return {"spieler": pid, "gruppen": "Herren Doppel", "sechzehn": "Sechzehn"}


@pytest.fixture(scope="module")
def spieler_server():
    with befuellter_server(_alles_anlegen) as (url, daten):
        yield {"url": url, **daten}


@pytest.fixture()
def browser_context_args(spieler_server):
    return {"base_url": spieler_server["url"]}


@pytest.mark.parametrize("schirm", SCHIRME)
@pytest.mark.parametrize("seite", SEITEN)
def test_lesbar_und_treffsicher(page, spieler_server, seite, schirm):
    pfad, mit_name, kategorie = SEITEN[seite]
    page.set_viewport_size(SCHIRME[schirm])
    page.goto("/schedule")
    page.locator(".division-tab", has_text=spieler_server[kategorie]).click()
    if mit_name:
        page.goto(f"/mein-spielplan?player_id={spieler_server['spieler']}")
    page.goto(pfad)
    if schirm == "handy":
        page.locator("#burger-btn").click()
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    # Am Handy liegt jede Runde in einem eigenen Reiter; gemessen werden alle.
    page.add_style_tag(content="@media (max-width: 768px) {"
                               " .ko-tab-panel { display: block !important } }")
    _pruefe_lesbarkeit(page)


@pytest.mark.parametrize("schirm", SCHIRME)
@pytest.mark.parametrize("pfad", ("/", "/schedule"))
def test_vor_dem_turnier_lesbar(page, spieler_server, monkeypatch, pfad, schirm):
    monkeypatch.setattr(zugriff, "namen_verborgen", lambda: True)
    page.set_viewport_size(SCHIRME[schirm])
    page.goto(pfad)
    expect(page.locator("main, .container").first).to_contain_text("einen Tag vor Turnierbeginn")
    if schirm == "handy":
        page.locator("#burger-btn").click()
    _pruefe_lesbarkeit(page)


def _vor_der_endrunde(app):
    kategorie = _turnier_anlegen(app)
    with app.app_context():
        for nr, label in enumerate(("Halbfinale 1", "Halbfinale 2", "Finale")):
            _db.session.add(KoSlot(division_id=kategorie, round_no=101 + nr // 2, label=label,
                                   start_time=datetime.now() + timedelta(days=1, hours=nr)))
        _db.session.commit()
        return [t.player1_id for t in Team.query.order_by(Team.id)]


@pytest.fixture(scope="module")
def offene_endrunde():
    with befuellter_server(_vor_der_endrunde) as (url, spieler):
        yield url, spieler


@pytest.mark.parametrize("schirm", SCHIRME)
def test_aussichten_auf_die_endrunde_lesbar(page, offene_endrunde, schirm):
    url, spieler = offene_endrunde
    page.set_viewport_size(SCHIRME[schirm])
    page.goto(f"{url}/schedule/board")
    expect(page.locator(".weiter.ja").first).to_be_visible()
    expect(page.locator(".weiter:not(.ja)").first).to_be_visible()
    _pruefe_lesbarkeit(page)
    page.goto(f"{url}/mein-spielplan?player_id={spieler[0]}")
    expect(page.get_by_text("Als Gruppenerster")).to_be_visible()
    _pruefe_lesbarkeit(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _pruefe_lesbarkeit(page):
    fund = page.evaluate(MESSEN, [MIN_SCHRIFT, MIN_ZIEL])
    assert fund == {"klein": [], "blass": [], "schmal": []}, "\n".join(
        f"{art}: {zeile}" for art, zeilen in fund.items() for zeile in zeilen)


def test_vergessenes_geschlecht_wird_bei_der_registrierung_gemeldet(page, spieler_server):
    page.goto("/register")
    for nr in (1, 2):
        for feld, wert in (("first_name", "Dora"), ("last_name", "Beispiel"),
                           ("club", "TC Test"), ("mobile", "0170 0000000"), ("birth_year", "1980")):
            page.fill(f"#player{nr}_{feld}", wert)
    page.check("[name=privacy_accepted]")
    page.click(".reg button[type=submit]")
    assert page.url.endswith("/register")
    expect(page.locator(".fehlt")).to_have_count(2)
    expect(page.locator(".fehlt").first).to_be_in_viewport()
    for nr, wert in ((1, "Frau"), (2, "Mann")):
        page.check(f"[name=player{nr}_gender][value={wert}]")
    expect(page.locator(".fehlt")).to_have_count(0)
    page.click(".reg button[type=submit]")
    expect(page.locator(".alert")).to_contain_text("Registrierung erfolgreich")
