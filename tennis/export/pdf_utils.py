"""Gemeinsame Bausteine der PDF-Exporte (Teilnehmerliste, Ablaufplan, Siegerehrung)."""
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from tennis.export import stil


class NumberedCanvas(canvas.Canvas):
    """Canvas mit "Seite X von Y" im Fuß.

    Die Gesamtseitenzahl steht erst am Ende fest, daher werden die Seiten-States
    zwischengespeichert und die Fußzeile erst in save() nachgestempelt.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._page_states = []

    def showPage(self):
        self._page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        if self._code:  # letzte Seite ist noch nicht durch showPage() abgeschlossen
            self.showPage()
        total = len(self._page_states)
        for state in self._page_states:
            self.__dict__.update(state)
            self._draw_page_number(total)
            super().showPage()
        super().save()

    def _draw_page_number(self, total):
        self.setFont(stil.NORMAL, 9)
        stil.fuellung(self, stil.LEISE)
        self.drawCentredString(self._pagesize[0] / 2, 30,
                               f"Seite {self._pageNumber} von {total}")


def wrap_text(text, font, size, max_width):
    """Text auf `max_width` umbrechen; Rückgabe ist die Liste der Zeilen.

    Teamnamen können lang werden ("A & B & C (TC Wiehltal)"). Ohne Umbruch liefe der
    Name in die Nachbarspalte, statt einfach zweizeilig zu stehen. Ein einzelnes Wort,
    das schon allein zu breit ist, bleibt stehen und ragt heraus – das ist immer noch
    lesbarer, als es mitten im Namen abzuschneiden.
    """
    zeilen, aktuell = [], ""
    for wort in (text or "").split():
        kandidat = f"{aktuell} {wort}".strip()
        if aktuell and stringWidth(kandidat, font, size) > max_width:
            zeilen.append(aktuell)
            aktuell = wort
        else:
            aktuell = kandidat
    if aktuell:
        zeilen.append(aktuell)
    return zeilen or [""]
