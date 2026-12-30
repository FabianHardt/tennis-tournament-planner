"""Layoutregeln, die sich am Quelltext prüfen lassen.

Die echten Breitenmessungen stehen in `tests/browser/test_mobile_layout.py` und
brauchen einen Browser. Was sich dagegen ohne Browser feststellen lässt — feste
Mindestbreiten, kaputte Attribute, pauschale Umbruchverbote —, gehört in den
Standardlauf, damit es sofort auffällt.
"""
import pathlib
import re

import pytest

WURZEL = pathlib.Path(__file__).resolve().parents[1]
STYLES = WURZEL / "tennis" / "static" / "styles.css"
TEMPLATES = sorted((WURZEL / "tennis" / "templates").glob("*.html"))


def _ohne_kommentare(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


@pytest.mark.parametrize("datei", TEMPLATES, ids=lambda p: p.name)
def test_style_attribute_nutzen_gerade_anfuehrungszeichen(datei):
    """`style=”…”` mit typografischen Zeichen ist kein gültiges Attribut.

    Der Browser liest es nicht als Style, sondern als Attributnamen — die Regel
    greift stillschweigend nicht.
    """
    text = datei.read_text(encoding="utf-8")
    assert not re.search(r'style\s*=\s*[”“]', text), (
        f"{datei.name}: typografische Anführungszeichen in einem style-Attribut")


@pytest.mark.parametrize("datei", TEMPLATES, ids=lambda p: p.name)
def test_keine_festen_mindestbreiten_ueber_dem_handy(datei):
    """Am Handy bleiben rund 336 px nutzbare Breite.

    Alles darüber als `min-width` sprengt die Seite oder erzwingt Querscrollen.
    """
    text = _ohne_kommentare(datei.read_text(encoding="utf-8"))
    # `@media (min-width: 900px)` ist ein Breakpoint, keine Elementbreite.
    text = re.sub(r"@media[^{]*\{", "", text)
    zu_breit = [w for w in re.findall(r"min-width:\s*(\d+)px", text) if int(w) > 300]
    assert not zu_breit, (
        f"{datei.name}: min-width {zu_breit} px – am Handy stehen nur ~336 px zur Verfügung")


@pytest.mark.parametrize("datei", [STYLES] + TEMPLATES, ids=lambda p: p.name)
def test_raster_schrumpfen_auf_schmalen_geraeten(datei):
    """Jedes auto-fit-Raster braucht `min()`, sonst reisst es aus dem Bildschirm."""
    text = _ohne_kommentare(datei.read_text(encoding="utf-8"))
    for treffer in re.findall(r"minmax\(([^)]*(?:\([^)]*\))?[^)]*)\)", text):
        assert treffer.strip().startswith(("min(", "0", "auto")), (
            f"{datei.name}: minmax({treffer}) ohne min() – bricht am Handy")


def test_kein_pauschales_umbruchverbot_in_tabellenzellen():
    """`white-space: nowrap` auf allen Zellen macht lange Teamnamen unumbrechbar.

    Genau das war die Hauptursache dafür, dass die Tabellen am Handy zwei- bis
    fünfmal so breit wie der Bildschirm waren. Kurze Zellen (Uhrzeiten, Ergebnisse)
    bekommen die Regel gezielt über `.nowrap`.
    """
    css = _ohne_kommentare(STYLES.read_text(encoding="utf-8"))
    # Regelblöcke suchen, die Zellen ohne weitere Einschränkung treffen.
    for block in re.findall(r"([^{}]+)\{([^}]*)\}", css):
        selektor, inhalt = block[0].strip(), block[1]
        if "white-space" not in inhalt or "nowrap" not in inhalt:
            continue
        for teil in (t.strip() for t in selektor.split(",")):
            assert not re.fullmatch(r"[.\w\s-]*\b(th|td)\b", teil), (
                f"Pauschales nowrap auf Zellen: '{teil}' – lange Namen können dann "
                f"nie umbrechen. Gezielt '.nowrap' verwenden.")


def test_tabellenschrift_waechst_am_handy_nicht():
    """Mobil größere Tabellenschrift macht die Tabelle breiter, nicht lesbarer.

    Fließtext darf am Handy größer werden — Tabellen konkurrieren dagegen um die
    knappe Breite.
    """
    css = _ohne_kommentare(STYLES.read_text(encoding="utf-8"))
    for query in re.findall(r"@media[^{]*max-width[^{]*\{(.*?\n    \})", css, re.S):
        for selektor, inhalt in re.findall(r"([^{}]+)\{([^}]*)\}", query):
            if not re.search(r"\b(table|th|td)\b", selektor):
                continue
            groesse = re.search(r"font-size:\s*(\d+)px", inhalt)
            assert not groesse or int(groesse.group(1)) <= 15, (
                f"'{selektor.strip()}' setzt die Tabellenschrift am Handy auf "
                f"{groesse.group(1)}px – das macht Tabellen breiter")


def test_qr_code_ist_ohne_zusatzpaket_erzeugbar():
    """Der QR-Code der Anzeigetafel entsteht mit ReportLab, das für die PDF-Exporte
    ohnehin dabei ist – ein eigenes QR-Paket wäre dafür nicht nötig gewesen."""
    from tennis.anzeige import gestaltung

    svg = gestaltung.qr_svg("https://example.org/mein-spielplan")
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert 'viewBox="0 0' in svg
    assert "<path" in svg, "Ein Pfad statt hunderter Rechtecke"
    assert "example.org" in svg, "Der Text gehört als Beschriftung hinein"


def test_qr_code_hat_eine_ruhezone():
    """Ohne den hellen Rand finden viele Scanner den Code nicht."""
    import re

    from tennis.anzeige import gestaltung

    svg = gestaltung.qr_svg("https://example.org/x", rand=4)
    seite = int(re.search(r'viewBox="0 0 (\d+)', svg).group(1))
    # Kleinster QR-Code sind 21 Module; mit 4 Modulen Rand je Seite also >= 29.
    assert seite >= 29
    assert f'<rect width="{seite}" height="{seite}" fill="#fff"' in svg
