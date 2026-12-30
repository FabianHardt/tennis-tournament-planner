"""Aushang fürs Vereinsheim: ein A4-Blatt mit QR-Code zu „Mein Spielplan"."""
from io import BytesIO

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from tennis.export import stil
from tennis.export.pdf_utils import wrap_text

RAND = 50
QR_GROESSE = 390
SCHRITTE = ("Handykamera auf das Quadrat richten",
            "Den Link antippen, der erscheint",
            "Den eigenen Namen eintippen – fertig")


def _passend(text, schrift, groesse, breite, zeilen=1):
    """Größte Schriftgröße, bei der `text` in Breite und Zeilenzahl passt."""
    while groesse > 9:
        umbruch = wrap_text(text, schrift, groesse, breite)
        if len(umbruch) <= zeilen and all(
                stringWidth(z, schrift, groesse) <= breite for z in umbruch):
            break
        groesse -= 1
    return groesse


def render_aushang_pdf(turnier, adresse):
    puffer = BytesIO()
    breite, hoehe = A4
    innen = breite - 2 * RAND
    c = canvas.Canvas(puffer, pagesize=A4)
    c.setTitle(f"Aushang – {turnier}")

    stil.band_pdf(c, 176, linien=0.14)
    c.setFillColorRGB(1, 1, 1)
    groesse = _passend(turnier, stil.NORMAL, 20, innen, zeilen=2)
    zeilen = wrap_text(turnier, stil.NORMAL, groesse, innen)
    y = hoehe - (62 if len(zeilen) == 1 else 44)
    c.setFont(stil.NORMAL, groesse)
    for zeile in zeilen:
        c.drawCentredString(breite / 2, y, zeile)
        y -= groesse * 1.25
    frage = "Wann spiele ich?"
    c.setFont(stil.TITEL, _passend(frage, stil.TITEL, 52, innen))
    c.drawCentredString(breite / 2, hoehe - 136, frage)
    y = hoehe - 178

    # Stufe Q: der Code bleibt lesbar, auch wenn das Blatt knittert oder nass wird.
    code = qr.QrCodeWidget(adresse, barLevel="Q", barBorder=4,
                           barWidth=QR_GROESSE, barHeight=QR_GROESSE)
    bild = Drawing(QR_GROESSE, QR_GROESSE)
    bild.add(code)
    y -= QR_GROESSE
    renderPDF.draw(bild, c, (breite - QR_GROESSE) / 2, y)

    y -= 28
    for nummer, schritt in enumerate(SCHRITTE, 1):
        stil.fuellung(c, stil.AKZENT_DUNKEL)
        c.circle(RAND + 16, y + 7, 16, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(stil.FETT, 19)
        c.drawCentredString(RAND + 16, y, str(nummer))
        stil.fuellung(c, stil.TINTE)
        c.setFont(stil.NORMAL, 21)
        c.drawString(RAND + 46, y, schritt)
        y -= 42

    stil.fuellung(c, stil.LEISE)
    c.setFont(stil.NORMAL, 14)
    c.drawCentredString(breite / 2, y - 6, "Ohne Kamera: diese Adresse eintippen")
    kurz = adresse.split("://", 1)[-1]
    stil.fuellung(c, stil.AKZENT_DUNKEL)
    c.setFont(stil.FETT, _passend(kurz, stil.FETT, 20, innen))
    c.drawCentredString(breite / 2, y - 32, kurz)

    c.save()
    puffer.seek(0)
    return puffer
