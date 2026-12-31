"""Urkunden für die Siegerehrung als PDF, eine je Seite."""
from collections import namedtuple
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from tennis.export import stil
from tennis.export.pdf_utils import wrap_text

#: `namen` sind die Spieler, die auf dieser Urkunde stehen.
Urkunde = namedtuple("Urkunde", "kategorie platz namen")

RAND = 60
BREITE = A4[0] - 2 * RAND
MITTE = A4[0] / 2
BAND, BAND_MIT_LOGO = 190, 140
LOGO = (240, 70)
UNTERSCHRIFTEN = ("Turnierleitung", "Vorstand")


def _passende_groesse(zeilen, schrift, groesse):
    """Verkleinert so weit, dass auch die breiteste Zeile auf das Blatt passt."""
    breiteste = max(stringWidth(zeile, schrift, groesse) for zeile in zeilen)
    return min(groesse, groesse * BREITE / breiteste) if breiteste else groesse


def _mittig(c, y, zeilen, schrift, groesse, farbe=stil.TINTE):
    groesse = _passende_groesse(zeilen, schrift, groesse)
    c.setFont(schrift, groesse)
    stil.fuellung(c, farbe)
    for zeile in zeilen:
        c.drawCentredString(MITTE, y, zeile)
        y -= groesse * 1.35
    return y


def _zeichne(c, urkunde, turnier, datum, logo):
    hoehe = A4[1]
    band = BAND_MIT_LOGO if logo else BAND
    stil.band_pdf(c, band)
    if logo:
        breite, hoch = LOGO
        c.drawImage(logo, MITTE - breite / 2, hoehe - band - 14 - hoch, breite, hoch,
                    mask="auto", preserveAspectRatio=True)
    _mittig(c, hoehe - band / 2 - 25, ["Urkunde"], stil.TITEL, 56, stil.WEISS)

    y = _mittig(c, hoehe - BAND - 65, wrap_text(turnier, stil.FETT, 20, BREITE), stil.FETT, 20)
    _mittig(c, y - 4, wrap_text(urkunde.kategorie, stil.NORMAL, 16, BREITE), stil.NORMAL, 16, stil.LEISE)

    _mittig(c, 420, [f"{urkunde.platz}. Platz"], stil.TITEL, 64, stil.AKZENT_DUNKEL)
    _mittig(c, 350, urkunde.namen, stil.FETT, 30)

    _mittig(c, 195, [f"{datum:%d.%m.%Y}"], stil.NORMAL, 13)
    stil.strich(c, stil.TINTE)
    for x, wer in zip((RAND, A4[0] - RAND - 200), UNTERSCHRIFTEN):
        c.line(x, 110, x + 200, 110)
        stil.text(c, x, 95, wer, farbe=stil.LEISE)


def render_urkunden_pdf(urkunden, turnier, datum, logo=None):
    """`logo` sind PNG-Daten. Rückgabe ist ein BytesIO am Anfang, bereit für send_file."""
    puffer = BytesIO()
    c = canvas.Canvas(puffer, pagesize=A4)
    c.setTitle(f"Urkunden – {turnier}")
    bild = ImageReader(BytesIO(logo)) if logo else None
    for urkunde in urkunden:
        _zeichne(c, urkunde, turnier, datum, bild)
        c.showPage()
    c.save()
    puffer.seek(0)
    return puffer
