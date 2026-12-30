"""Farben, Schriften und Kopfband der PDFs und Bilder – passend zu static/styles.css."""
import math
import os

from PIL import Image, ImageDraw
from reportlab.lib.colors import Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

TINTE = (35, 52, 82)
LEISE = (79, 93, 117)
FLAECHE = (243, 246, 248)
LINIE = (216, 223, 230)
AKZENT = (27, 180, 186)
AKZENT_DUNKEL = (0, 107, 115)
AKZENT_HELL = (228, 244, 245)
WEISS = (255, 255, 255)
VERLAUF = ((0, (10, 95, 138)), (0.48, (0, 116, 123)), (1, (44, 117, 80)))

NORMAL, FETT, TITEL = "Montserrat-Normal", "Montserrat-Fett", "Montserrat-Titel"

# ReportLab und Pillow lesen kein woff2, daher liegen hier eigene TTF-Schnitte.
SCHRIFTEN = os.path.join(os.path.dirname(__file__), "schriften")

for _name in (NORMAL, FETT, TITEL):
    pdfmetrics.registerFont(TTFont(_name, os.path.join(SCHRIFTEN, f"{_name}.ttf")))

# Tennisplatz in Zentimetern wie in static/platzlinien.svg.
_PLATZ = (((0, 0), (2377, 0)), ((0, 1097), (2377, 1097)), ((0, 0), (0, 1097)),
          ((2377, 0), (2377, 1097)), ((0, 137), (2377, 137)), ((0, 960), (2377, 960)),
          ((548, 137), (548, 960)), ((1829, 137), (1829, 960)),
          ((548, 548), (1829, 548)), ((1188, -60), (1188, 1157)))


def _platzlinien(breite, hoehe):
    """Linien des gedrehten Platzes, rechts im Band; y zeigt nach unten."""
    masstab = hoehe * 2.6 / 1097
    cos, sin = math.cos(math.radians(-16)), math.sin(math.radians(-16))
    links, oben = breite - 2377 * masstab * 0.8, -hoehe * 0.1

    def punkt(p):
        x, y = p[0] * masstab, p[1] * masstab
        return links + x * cos - y * sin, oben + x * sin + y * cos

    return [(punkt(a), punkt(b)) for a, b in _PLATZ]


def fuellung(c, farbe):
    c.setFillColorRGB(*(w / 255 for w in farbe))


def strich(c, farbe, breite=0.8):
    c.setStrokeColorRGB(*(w / 255 for w in farbe))
    c.setLineWidth(breite)


def text(c, x, y, inhalt, schrift=NORMAL, groesse=10, farbe=TINTE, rechts=False):
    c.setFont(schrift, groesse)
    fuellung(c, farbe)
    (c.drawRightString if rechts else c.drawString)(x, y, inhalt)


def band_pdf(c, hoehe, linien=0.3):
    """Vereinsverlauf über die volle Blattbreite; `linien` ist die Deckkraft der Platzlinien."""
    breite, blatt = c._pagesize
    c.saveState()
    pfad = c.beginPath()
    pfad.rect(0, blatt - hoehe, breite, hoehe)
    c.clipPath(pfad, stroke=0, fill=0)
    c.linearGradient(0, blatt, breite, blatt,
                     [Color(*(w / 255 for w in f)) for _, f in VERLAUF],
                     [s for s, _ in VERLAUF])
    if linien:
        c.setStrokeColorRGB(1, 1, 1)
        c.setStrokeAlpha(linien)
        c.setLineWidth(max(1, hoehe / 60))
        for (x1, y1), (x2, y2) in _platzlinien(breite, hoehe):
            c.line(x1, blatt - y1, x2, blatt - y2)
    c.restoreState()


def listenkopf(c, titel, turnier, stand, rand=50):
    """Kopf der Arbeitslisten: nur ein schmaler Streifen, die Blätter gehen oft durch den Drucker."""
    breite, blatt = c._pagesize
    band_pdf(c, 10, linien=0)
    text(c, rand, blatt - 52, titel, TITEL, 20)
    text(c, rand, blatt - 68, turnier, farbe=LEISE)
    text(c, breite - rand, blatt - 68, f"Stand: {stand:%d.%m.%Y, %H:%M}", farbe=LEISE, rechts=True)


def band_bild(breite, hoehe):
    """Dasselbe Band als Pillow-Bild."""
    zeile = Image.new("RGB", (breite, 1))
    for x in range(breite):
        anteil = x / max(1, breite - 1)
        for (s1, f1), (s2, f2) in zip(VERLAUF, VERLAUF[1:]):
            if anteil <= s2:
                t = (anteil - s1) / (s2 - s1)
                zeile.putpixel((x, 0), tuple(round(a + (b - a) * t) for a, b in zip(f1, f2)))
                break
    band = zeile.resize((breite, hoehe))
    # Doppelt groß gezeichnet und verkleinert: Pillow glättet schräge Linien nicht.
    maske = Image.new("L", (breite * 2, hoehe * 2))
    stift = ImageDraw.Draw(maske)
    for a, b in _platzlinien(breite * 2, hoehe * 2):
        stift.line([a, b], fill=77, width=max(2, hoehe // 30))
    band.paste(WEISS, (0, 0), maske.resize((breite, hoehe), Image.LANCZOS))
    return band
