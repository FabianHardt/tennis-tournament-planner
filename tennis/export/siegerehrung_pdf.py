"""Die Siegerehrungsliste als PDF.

Die Seite lässt sich zwar drucken, der Druckdialog sieht aber auf jedem Gerät anders
aus – auf dem Handy oft gar nicht wie auf dem PC. Ein PDF ist auf allen Geräten
dasselbe Blatt und lässt sich außerdem weitergeben.

Bewusst ohne Emoji: die eingebettete Schrift hat keine Medaillen-Zeichen. Die
ersten drei Plätze werden stattdessen fett gesetzt und hinterlegt.
"""
from io import BytesIO

from reportlab.lib.pagesizes import A4

from tennis.export import stil
from tennis.export.pdf_utils import NumberedCanvas, wrap_text

#: Seitenränder und Fußzeile ("Seite X von Y" sitzt auf y=30).
RAND = 45
UNTERKANTE = 60

#: Spalten: x-Position und Breite, in Punkt ab dem linken Rand.
SPALTE_PLATZ = (RAND, 34)
SPALTE_TEAM = (RAND + 40, 250)
SPALTE_PARTIE = (RAND + 300, 110)
SPALTE_ERGEBNIS = (RAND + 415, 95)

ZEILENHOEHE = 14
ZEILENABSTAND = 14


def _kopf(c, hoehe, turnier, stand):
    stil.band_pdf(c, 104)
    stil.text(c, RAND, hoehe - 58, "Siegerehrung", stil.TITEL, 28, stil.WEISS)
    stil.text(c, RAND, hoehe - 80, f"{turnier} – Stand {stand:%d.%m.%Y %H:%M} Uhr",
              stil.NORMAL, 11, stil.WEISS)
    return hoehe - 142


def _spaltenkopf(c, y):
    stil.fuellung(c, stil.LEISE)
    c.setFont(stil.FETT, 9)
    for (x, _), titel in ((SPALTE_PLATZ, "Platz"), (SPALTE_TEAM, "Team"),
                          (SPALTE_PARTIE, "Entschieden durch"),
                          (SPALTE_ERGEBNIS, "Ergebnis")):
        c.drawString(x, y, titel)
    y -= 6
    stil.strich(c, stil.TINTE, 1.2)
    c.line(RAND, y, A4[0] - RAND, y)
    return y - 20


def _eintrag_hoehe(eintrag):
    """Wie hoch die Zeile wird – Teamnamen können zweizeilig werden."""
    zeilen = max(len(wrap_text(eintrag.team, stil.FETT, 11, SPALTE_TEAM[1])) + eintrag.vorlaeufig,
                 len(wrap_text(eintrag.entschieden_durch, stil.NORMAL, 9, SPALTE_PARTIE[1])),
                 len(wrap_text(eintrag.ergebnis, stil.NORMAL, 9, SPALTE_ERGEBNIS[1])))
    return zeilen * ZEILENHOEHE + ZEILENABSTAND


def _eintrag(c, y, eintrag):
    hoehe = _eintrag_hoehe(eintrag)
    if eintrag.platz <= 3:  # Podest hervorheben, da ohne Medaillen-Zeichen
        stil.fuellung(c, stil.AKZENT_HELL)
        c.rect(RAND - 6, y - hoehe + ZEILENABSTAND + 6, A4[0] - 2 * RAND + 12,
               hoehe - 2, fill=1, stroke=0)

    stil.fuellung(c, stil.AKZENT_DUNKEL)
    c.setFont(stil.TITEL, 14)
    c.drawString(SPALTE_PLATZ[0], y, f"{eintrag.platz}.")

    stil.fuellung(c, stil.TINTE)
    zeile = y
    for text in wrap_text(eintrag.team, stil.FETT, 11, SPALTE_TEAM[1]):
        c.setFont(stil.FETT, 11)
        c.drawString(SPALTE_TEAM[0], zeile, text)
        zeile -= ZEILENHOEHE
    if eintrag.vorlaeufig:
        stil.fuellung(c, stil.LEISE)
        c.setFont(stil.NORMAL, 9)
        c.drawString(SPALTE_TEAM[0], zeile, "(vorläufig)")

    stil.fuellung(c, stil.LEISE)
    for (x, breite), text in ((SPALTE_PARTIE, eintrag.entschieden_durch),
                              (SPALTE_ERGEBNIS, eintrag.ergebnis)):
        zeile = y
        for stueck in wrap_text(text, stil.NORMAL, 9, breite):
            c.setFont(stil.NORMAL, 9)
            c.drawString(x, zeile, stueck)
            zeile -= ZEILENHOEHE
    return y - hoehe


def render_siegerehrung_pdf(divisionen, platzierungen, turnier, stand):
    """Ein Blatt je Kategorie – so lässt sich pro Kategorie eins mitnehmen.

    `platzierungen` ist ein Dict division_id -> Liste aus `endstand.endplatzierungen()`.
    Rückgabe ist ein BytesIO am Anfang, bereit für send_file.
    """
    puffer = BytesIO()
    c = NumberedCanvas(puffer, pagesize=A4)
    c.setTitle(f"Siegerehrung – {turnier}")
    breite, hoehe = A4

    if not divisionen:
        y = _kopf(c, hoehe, turnier, stand)
        stil.fuellung(c, stil.LEISE)
        c.setFont(stil.NORMAL, 11)
        c.drawString(RAND, y, "Es sind noch keine Kategorien angelegt.")

    for nummer, division in enumerate(divisionen):
        if nummer:
            c.showPage()
        y = _kopf(c, hoehe, turnier, stand)

        stil.fuellung(c, stil.AKZENT_DUNKEL)
        c.setFont(stil.TITEL, 17)
        c.drawString(RAND, y, division.name)
        y -= 22

        liste = platzierungen.get(division.id) or []
        if not liste:
            stil.fuellung(c, stil.LEISE)
            c.setFont(stil.NORMAL, 11)
            c.drawString(RAND, y, "Noch keine Entscheidung gefallen.")
            continue

        y = _spaltenkopf(c, y)
        for eintrag in liste:
            if y - _eintrag_hoehe(eintrag) < UNTERKANTE:
                c.showPage()
                y = _kopf(c, hoehe, turnier, stand)
                stil.fuellung(c, stil.AKZENT_DUNKEL)
                c.setFont(stil.TITEL, 17)
                c.drawString(RAND, y, f"{division.name} (Fortsetzung)")
                y = _spaltenkopf(c, y - 22)
            y = _eintrag(c, y, eintrag)

    c.save()
    puffer.seek(0)
    return puffer
