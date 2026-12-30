"""Welchen Platz wer sieht: die eine Regel für alle Ansichten."""
from tennis.einstellungen import plaetze_stufe
from tennis.zugriff import darf


class Platzsicht:
    """Gilt für eine Anfrage. `alle` zeigt jeden Platz, wie es die Turnierleitung braucht."""

    def __init__(self, alle=False):
        self.stufe = plaetze_stufe()
        self.alle = alle
        #: Vor geplanten Uhrzeiten, solange nur der Aufruf verbindlich ist.
        self.ca = "" if alle or self.stufe == "immer" else "ca. "

    def platz(self, geplant, wirklich=None):
        """`wirklich` ist der Platz aus dem Aufruf (`match.aufgerufener_platz`)."""
        if self.alle or self.stufe == "immer":
            return wirklich or geplant
        return wirklich if self.stufe == "aufruf" else None


def fuer_besucher():
    """Auch für die Anzeigetafel: Sie läuft unter einem Admin-Konto, aber alle lesen mit."""
    return Platzsicht()


def fuer_angemeldete():
    """Mit dem Recht `plaetze_immer` alle Plätze, sonst gilt die Einstellung."""
    return Platzsicht(alle=darf("plaetze_immer"))
