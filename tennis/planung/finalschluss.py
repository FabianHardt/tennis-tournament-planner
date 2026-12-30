"""Nach dem letzten Finale beginnt kein Spiel mehr: die Regel für alle Planungen und Änderungen."""
from tennis.division_utils import get_divisions
from tennis.models import KoSlot, Match

FINALE = 102


def ist_finale(eintrag):
    return eintrag.round_no == FINALE and (isinstance(eintrag, KoSlot)
                                           or (isinstance(eintrag, Match) and eintrag.is_ko))


def _eintraege():
    return [e for modell in (Match, KoSlot) for e in modell.query.filter(modell.start_time.isnot(None))]


def steht_fest(finaltermine):
    """Hat jede Kategorie mit Endrunde ein Finale? Vorher ist offen, welches das letzte ist."""
    from tennis.routes.ko import ko_bracket_plan

    return bool(finaltermine) and all(d.id in finaltermine or not ko_bracket_plan(d) for d in get_divisions())


def finaltermine():
    """{division_id: Beginn}: der Termin des Finales, vor dem Reservieren der angekündigte."""
    termine = {d.id: d.finale_start for d in get_divisions() if d.finale_start}
    return termine | {e.division_id: e.start_time for e in _eintraege() if ist_finale(e)}


def letzter_beginn():
    """Beginn des letzten Finales, None solange er noch offen ist."""
    termine = finaltermine()
    return max(termine.values()) if steht_fest(termine) else None


def grenzen(eintrag):
    """(frühestens, spätestens) für den Beginn von `eintrag`, None ohne Grenze.

    Auch ein Finale kann die Regel verletzen: wenn es das letzte ist und vor andere Spiele rückt.
    """
    if not ist_finale(eintrag):
        return None, letzter_beginn()
    andere_finals = {did: t for did, t in finaltermine().items() if did != eintrag.division_id}
    letztes_spiel = max((e.start_time for e in _eintraege() if not ist_finale(e)), default=None)
    if letztes_spiel is None or max(andere_finals.values(), default=letztes_spiel.min) >= letztes_spiel:
        return None, None
    return letztes_spiel, None


def spiele_danach():
    """Offene Spiele und Reservierungen, die nach dem letzten Finale beginnen."""
    letztes = letzter_beginn()
    if letztes is None:
        return []
    return [e for e in _eintraege()
            if e.start_time > letztes and not ist_finale(e) and not (isinstance(e, Match) and e.is_completed)]
