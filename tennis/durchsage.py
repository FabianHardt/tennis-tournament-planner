"""Kurze Durchsage für alle Besucher, etwa bei Regen. Verschwindet nach der Ablaufzeit von selbst."""
from collections import namedtuple
from datetime import datetime, timedelta

from tennis.einstellungen import einstellung, setze_einstellung
from tennis.models import angesehenes_archiv

LAENGE = 160
LAENGSTENS = timedelta(days=7)

Durchsage = namedtuple("Durchsage", "text bis")


class Abgelehnt(ValueError):
    """Die Angabe geht so nicht; der Text ist für die Oberfläche."""


def aktuelle():
    """Die laufende Durchsage oder None. Im Archiv gibt es keine."""
    if angesehenes_archiv():
        return None
    text = einstellung("durchsage_text")
    try:
        bis = datetime.fromisoformat(einstellung("durchsage_bis"))
    except ValueError:
        return None
    return Durchsage(text, bis) if text and datetime.now() < bis else None


def setze(text, bis):
    """Durchsage prüfen und setzen; den Commit macht der Aufrufer."""
    text, jetzt = " ".join(text.split()), datetime.now()
    if not text:
        raise Abgelehnt("Bitte einen Text eingeben.")
    if len(text) > LAENGE:
        raise Abgelehnt(f"Der Text darf höchstens {LAENGE} Zeichen lang sein.")
    try:
        ende = datetime.strptime(bis, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise Abgelehnt("Bitte angeben, bis wann die Durchsage zu sehen sein soll.") from None
    if ende <= jetzt:
        raise Abgelehnt("Das Ende der Durchsage liegt in der Vergangenheit.")
    if ende > jetzt + LAENGSTENS:
        raise Abgelehnt(f"Eine Durchsage ist höchstens {LAENGSTENS.days} Tage zu sehen.")
    setze_einstellung("durchsage_text", text)
    setze_einstellung("durchsage_bis", ende.isoformat())


def beende():
    setze_einstellung("durchsage_text", "")
    setze_einstellung("durchsage_bis", "")
