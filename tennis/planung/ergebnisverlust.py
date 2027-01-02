"""Was verloren ginge, wenn Spiele gelöscht und neu angelegt werden."""
import hashlib

from tennis.planung import rueckzug


def _anzahl(n, einzahl, mehrzahl):
    return f"{n} {einzahl if n == 1 else mehrzahl}"


class Verlust:
    """Ergebnisse und laufende Spiele unter den Spielen, die gelöscht werden sollen."""

    def __init__(self, spiele):
        spiele = list(spiele)
        self.spiele = len(spiele)
        # Kampflos durch Rückzug entsteht beim Anlegen von selbst wieder.
        ergebnisse = [m for m in spiele if m.is_completed and not rueckzug.kampflos_durch_rueckzug(m)]
        laufend = [m for m in spiele if m.auf_platz()]
        self.ergebnisse, self.laufend = len(ergebnisse), len(laufend)
        je_kategorie = {}
        for stelle, liste in enumerate((ergebnisse, laufend)):
            for m in liste:
                je_kategorie.setdefault(m.division.name, [0, 0])[stelle] += 1
        #: [(Kategorie, „3 Ergebnisse, 1 Spiel auf dem Platz“)]
        self.kategorien = [(name, self._text(*zahlen)) for name, zahlen in je_kategorie.items()]
        self.kennung = hashlib.sha256(repr(sorted(
            (m.id, m.result_type, m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2, m.satz3score1,
             m.satz3score2, m.aufgerufen_am) for m in ergebnisse + laufend)).encode()).hexdigest()[:16]

    @property
    def noetig(self):
        """Ob vor dem Löschen ausdrücklich gefragt werden muss."""
        return bool(self.ergebnisse or self.laufend)

    @staticmethod
    def _text(ergebnisse, laufend):
        teile = []
        if ergebnisse:
            teile.append(_anzahl(ergebnisse, "Ergebnis", "Ergebnisse"))
        if laufend:
            teile.append(_anzahl(laufend, "Spiel auf dem Platz", "Spiele auf dem Platz"))
        return ", ".join(teile)

    def __str__(self):
        return ", ".join(f"{name} ({text})" for name, text in self.kategorien)
