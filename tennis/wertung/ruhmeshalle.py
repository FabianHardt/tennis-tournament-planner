"""Die ersten drei Plätze aller archivierten Turniere, nur mit Nachnamen."""
from collections import namedtuple

from tennis import turniere
from tennis.division_utils import get_divisions
from tennis.einstellungen import modus_aktiv, turniername, turniertage
from tennis.wertung import endstand

PODEST = 3

#: `titel` nennt das Jahr, falls der Turniername es nicht schon enthält.
#: `kategorien` ist eine Liste aus (Name der Kategorie, [(Platz, Nachnamen)]).
Jahrgang = namedtuple("Jahrgang", "turnier jahr titel kategorien")


def eingeschaltet():
    """Es zählt der Schalter des aktuellen Turniers, auch wenn jemand gerade ein Archiv ansieht."""
    with turniere.angesehen(None):
        return modus_aktiv("ruhmeshalle_enabled")


def _podest(division):
    return [(e.platz, " / ".join(p.last_name for p in e.spieler))
            for e in endstand.endplatzierungen(division) if e.platz <= PODEST and not e.vorlaeufig]


def jahrgaenge():
    """Neuestes Turnier zuerst. Kategorien ohne Endplatzierung fehlen."""
    ergebnis = []
    for turnier in turniere.archivierte_turniere():
        with turniere.angesehen(turnier.id):
            tage = turniertage()
            kategorien = [(d.name, _podest(d)) for d in get_divisions()]
            name, jahr = turniername(), (tage[-1] if tage else turnier.archiviert_am).year
            ergebnis.append(Jahrgang(name, jahr, name if str(jahr) in name else f"{name} ({jahr})",
                                     [(k, podest) for k, podest in kategorien if podest]))
    return sorted(ergebnis, key=lambda j: j.jahr, reverse=True)
