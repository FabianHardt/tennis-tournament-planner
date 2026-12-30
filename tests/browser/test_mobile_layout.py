"""Layoutmessungen am Handy (390 × 844) im echten Browser.

Warum im Browser und nicht als Textprüfung: ob eine Tabelle in die Breite passt,
entscheidet die Kaskade aus Schriftgröße, Padding, Umbruchregeln und Inhalt. Das
lässt sich nicht am CSS-Quelltext ablesen, nur messen.

Die beiden Zusicherungen gehören zusammen. Nur auf Breite zu prüfen wäre eine Falle:
erlaubt man einfach überall Umbruch, schrumpft jede Tabelle auf Bildschirmbreite — und
die Seite wächst auf neun Bildschirme Höhe. Gemessen wurde genau das (Matrix
1929 → 517 px breit, Seite 1255 → 7474 px hoch). Deshalb steht neben jeder
Breitenprüfung eine Höhenprüfung.

Lauf: `make test-mobil` (nicht Teil von `make test`).
"""
import pytest

pytestmark = pytest.mark.browser

#: Das Gerät, auf das es ankommt: gängiges Handy im Hochformat.
HANDY = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 900}

#: Öffentliche Seiten – die, die Teilnehmer ohne Login aufrufen.
#: Die Anzeigetafel fehlt bewusst: sie liegt hinter dem Login und ist am Handy
#: durch einen Hinweis ersetzt.
OEFFENTLICH = ["/", "/schedule", "/schedule/board", "/mein-spielplan", "/ko"]

#: Was mehr als eine Bildschirmbreite belegen darf, weil es bewusst scrollt.
ERLAUBT_BREITER = (".table-scroll-wrapper", ".division-tab-strip-inner",
                   ".ko-tab-strip", ".matrix-scroll")

#: Obergrenzen. Die Breite darf 20 % über den Bildschirm gehen (eine Spalte, die
#: knapp herausragt, ist verkraftbar); die Höhe ist das Gegenstück dazu.
MAX_BREITE = HANDY["width"] * 1.2

#: Höhengrenzen je Seite.
#:
#: Ein Kartenlayout tauscht Breite gegen Höhe — das ist gewollt: senkrecht zu scrollen
#: ist die natürliche Geste am Handy, waagerecht nicht. Die Grenze soll deshalb nicht
#: Kürze erzwingen, sondern den entgleisten Fall fangen: Umbruch ohne Kartenlayout
#: ergab gemessen 7474px (Spielplan-Matrix) und 8896px (Tabelle) — acht bis elf
#: Bildschirme für Inhalte, die vorher auf zwei passten.
#:
#: Gemessen an den echten Turnierdaten nach dem Umbau: Spielplan 3940px,
#: Tabelle 4700px, Endrunde 3296px, grafische Ansicht 2442px.
#: Mit der größeren Schrift (mindestens 16px) kommt die Spielplan-Liste auf 5066px.
MAX_HOEHE = {"/": 7000, "/schedule": 5500}
MAX_HOEHE_STANDARD = 5000


@pytest.fixture()
def browser_context_args(mobil_server):
    """Handy-Viewport, gegen den einmal je Modul gebooteten Server.

    Ersetzt die Fixture aus conftest.py vollständig – sonst würde deren
    `live_server` für jeden Test einen zweiten Server hochfahren.
    """
    return {"base_url": mobil_server["url"], "viewport": HANDY}


def _breiteste_tabelle(page):
    """(Breite, Beschreibung) der breitesten Tabelle – oder (0, "") ohne Tabelle."""
    return page.evaluate("""() => {
        let breit = 0, wer = "";
        document.querySelectorAll('table').forEach(t => {
            if (t.scrollWidth > breit) {
                breit = t.scrollWidth;
                wer = t.className || t.closest('section,article,div')?.className || 'table';
            }
        });
        return [breit, wer];
    }""")


# --- Grundzusicherungen ------------------------------------------------------

@pytest.mark.parametrize("pfad", OEFFENTLICH)
def test_seite_laeuft_nicht_seitlich_ueber(page, pfad):
    """Die Seite selbst darf nie breiter sein als der Schirm."""
    page.goto(pfad)
    breite = page.evaluate("document.documentElement.scrollWidth")
    assert breite <= HANDY["width"] + 1, f"{pfad}: Seite ist {breite}px breit"


@pytest.mark.parametrize("pfad", OEFFENTLICH)
def test_kein_einzelnes_element_sprengt_den_schirm(page, pfad):
    """Fängt feste px-Breiten und `min-width`, die neu hereinkommen."""
    page.goto(pfad)
    taeter = page.evaluate("""(erlaubt) => {
        const out = [];
        document.querySelectorAll('body *').forEach(el => {
            if (el.getBoundingClientRect().width <= 391) return;
            if (erlaubt.some(sel => el.matches(sel) || el.closest(sel))) return;
            out.push(el.tagName.toLowerCase() + '.' + (el.className || '').toString().slice(0, 30)
                     + '=' + Math.round(el.getBoundingClientRect().width));
        });
        return out.slice(0, 5);
    }""", list(ERLAUBT_BREITER))
    assert not taeter, f"{pfad}: zu breite Elemente: {taeter}"


@pytest.mark.parametrize("pfad", OEFFENTLICH)
def test_seite_wird_nicht_endlos_hoch(page, pfad):
    """Gegenstück zur Breitenprüfung: Umbruch darf die Seite nicht aufblähen."""
    page.goto(pfad)
    hoehe = page.evaluate("document.body.scrollHeight")
    grenze = MAX_HOEHE.get(pfad, MAX_HOEHE_STANDARD)
    assert hoehe <= grenze, (
        f"{pfad}: Seite ist {hoehe}px hoch ({hoehe / 844:.1f} Bildschirme, erlaubt {grenze}px)")


# --- Das eigentliche Ziel ----------------------------------------------------

@pytest.mark.parametrize("pfad", ["/", "/mein-spielplan"])
def test_tabellen_passen_in_die_breite(page, pfad):
    """Seiten, die das Ziel schon erfüllen – hier als Regressionsschutz."""
    page.goto(pfad)
    breite, wer = _breiteste_tabelle(page)
    assert breite <= MAX_BREITE, f"{pfad}: '{wer}' ist {breite}px breit (Ziel ≤ {MAX_BREITE:.0f})"


@pytest.mark.parametrize("pfad", ["/schedule", "/schedule/board", "/ko"])
def test_tabellen_der_umbauseiten_passen_in_die_breite(page, pfad):
    """Die Seiten aus dem Umbau."""
    page.goto(pfad)
    breite, wer = _breiteste_tabelle(page)
    assert breite <= MAX_BREITE, f"{pfad}: '{wer}' ist {breite}px breit (Ziel ≤ {MAX_BREITE:.0f})"


# --- Struktur ----------------------------------------------------------------

@pytest.mark.parametrize("pfad", OEFFENTLICH)
def test_keine_doppelt_geschachtelten_scroller(page, pfad):
    """Ein Scrollcontainer im Scrollcontainer ist mit dem Finger nicht bedienbar."""
    doppelt = page.evaluate("""() => {
        const out = [];
        document.querySelectorAll('.table-scroll-wrapper').forEach(w => {
            let p = w.parentElement;
            while (p && p !== document.body) {
                const s = getComputedStyle(p);
                if (s.overflowX === 'auto' || s.overflowX === 'scroll') {
                    out.push((p.className || p.tagName).toString().slice(0, 40));
                    break;
                }
                p = p.parentElement;
            }
        });
        return out;
    }""")
    assert not doppelt, f"{pfad}: Scroller in Scroller unter {doppelt}"


def test_kategorieleiste_bleibt_beim_scrollen_sichtbar(page):
    """Navbar und Kategorieleiste kleben beide oben – die Leiste darf nicht
    dahinter verschwinden."""
    page.goto("/schedule")
    page.evaluate("window.scrollTo(0, 600)")
    page.wait_for_timeout(150)
    lage = page.evaluate("""() => {
        const leiste = document.getElementById('division-tab-strip');
        const nav = document.querySelector('nav.navbar');
        if (!leiste || !nav) return null;
        const l = leiste.getBoundingClientRect(), n = nav.getBoundingClientRect();
        return {leiste_oben: l.top, leiste_unten: l.bottom, nav_unten: n.bottom};
    }""")
    assert lage, "Kategorieleiste oder Navbar nicht gefunden"
    assert lage["leiste_unten"] > 0, "Die Kategorieleiste ist aus dem Bild gescrollt"
    assert lage["leiste_oben"] >= lage["nav_unten"] - 1, (
        f"Die Kategorieleiste liegt hinter der Navbar "
        f"(Leiste bei {lage['leiste_oben']:.0f}, Navbar endet bei {lage['nav_unten']:.0f})")


def test_touchziele_sind_gross_genug(page):
    """Unter 44 px wird am Handy regelmäßig danebengetippt."""
    page.goto("/")
    zu_klein = page.evaluate("""() => {
        const out = [];
        document.querySelectorAll('a, button, select, input[type=submit]').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) return;      // ausgeblendet
            // Fließtextlinks und die Wortmarke sind keine Bedienziele.
            if (el.closest('footer, .st-meta, p, .nav-brand')) return;
            if (r.height < 44) out.push((el.textContent || el.tagName).trim().slice(0, 28)
                                        + '=' + Math.round(r.height) + 'px');
        });
        return out.slice(0, 8);
    }""")
    assert not zu_klein, f"Zu kleine Touchziele: {zu_klein}"


# --- Desktop darf sich nicht verschlechtern ----------------------------------

def test_desktop_bleibt_unveraendert_breit(browser, mobil_server):
    """Gegenprobe: Die Mobilmaßnahmen dürfen die Desktopdarstellung nicht kippen."""
    kontext = browser.new_context(base_url=mobil_server["url"], viewport=DESKTOP)
    seite = kontext.new_page()
    try:
        for pfad in OEFFENTLICH:
            seite.goto(pfad)
            breite = seite.evaluate("document.documentElement.scrollWidth")
            assert breite <= DESKTOP["width"] + 1, f"{pfad}: Desktop läuft über ({breite}px)"
    finally:
        kontext.close()


def test_matrix_ist_am_desktop_weiterhin_da(browser, mobil_server):
    """Die Kreuztabelle ist der Zweck von /schedule/board – am großen Schirm bleibt sie."""
    kontext = browser.new_context(base_url=mobil_server["url"], viewport=DESKTOP)
    seite = kontext.new_page()
    try:
        seite.goto("/schedule/board")
        sichtbar = seite.evaluate("""() => {
            const t = document.querySelector('table.kreuz');
            return !!t && t.getBoundingClientRect().width > 0;
        }""")
        assert sichtbar, "Die Matrix ist am Desktop nicht sichtbar"
    finally:
        kontext.close()


# --- Mobilmenü ---------------------------------------------------------------

def _menue_offen(page):
    return page.evaluate("document.getElementById('nav-menu').classList.contains('open')")


def test_menue_oeffnet_und_schliesst_ueber_den_burger(page):
    page.goto("/")
    assert not _menue_offen(page), "Das Menü ist ungeöffnet nicht sichtbar"
    page.click("#burger-btn")
    assert _menue_offen(page)
    assert page.get_attribute("#burger-btn", "aria-expanded") == "true"
    page.click("#burger-btn")
    assert not _menue_offen(page)


def test_escape_schliesst_das_menue(page):
    page.goto("/")
    page.click("#burger-btn")
    page.keyboard.press("Escape")
    assert not _menue_offen(page)


def test_klick_daneben_schliesst_das_menue(page):
    page.goto("/")
    page.click("#burger-btn")
    page.mouse.click(200, 700)
    assert not _menue_offen(page)


def test_breiteres_fenster_setzt_das_menue_zurueck(page):
    """Sonst bliebe `.menu-open` hängen und die Wortmarke dauerhaft ausgeblendet."""
    page.goto("/")
    page.click("#burger-btn")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.wait_for_timeout(120)
    assert not _menue_offen(page)
    page.set_viewport_size(HANDY)
