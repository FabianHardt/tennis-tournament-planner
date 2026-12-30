"""Vorschläge, womit ein Spiel den Termin tauschen oder wohin es rücken kann."""
from collections import Counter
from datetime import datetime, time, timedelta

from tennis.einstellungen import einstellung_datum
from tennis.models import Match
from tennis.planung import finalschluss, vorgaben

HOECHSTENS = 5
HOECHSTENS_MIT_FOLGE = 3
TAKT = timedelta(minutes=15)
#: Zwei vorgeschlagene freie Termine liegen mindestens so weit auseinander, sonst wären alle fast gleich.
ABSTAND = timedelta(minutes=30)

GRUENDE = {
    "platz": "der Platz ist belegt",
    "aufruf": "das andere Spiel ist gerade auf dem Platz",
    "spieler": "jemand aus den Teams spielt dann schon",
    "folge": "die Reihenfolge der Endrunde stimmt nicht mehr",
    "verfuegbarkeit": "jemand kann dann nicht",
    "spielzeit": "der Termin liegt außerhalb der Spielzeiten",
    "gruppenphase": "die Gruppenphase ist dann schon vorbei",
    "nach_finale": "nach dem letzten Finale beginnt kein Spiel mehr",
    "finale": "die Uhrzeit des Finales ist angekündigt",
}


def _passt(pruefung, gruende):
    gruende.update(pruefung.regeln)
    return not pruefung.gesperrt and not pruefung.warnungen


def grund(gruende, sonst):
    if not gruende:
        return sonst
    return "Kein passender Vorschlag. Meistens liegt es daran: " + " oder ".join(
        GRUENDE[regel] for regel, _anzahl in gruende.most_common(2) if regel in GRUENDE) + "."


def tauschpartner(plan, eintrag, jetzt=None):
    """Bis zu fünf Einträge, mit denen `eintrag` Uhrzeit und Platz tauschen kann, und sonst der Grund.

    Zuerst derselbe Tag und die kleinste Verschiebung. Ein reiner Platztausch zur selben Uhrzeit
    steht am Ende des Tages, sonst verdrängte er alle anderen.
    """
    jetzt = jetzt or datetime.now()
    beginn, platz = eintrag.start_time, eintrag.court or None
    if beginn is None:
        return [], "Das Spiel hat noch keinen Termin zum Tauschen."
    if beginn < jetzt:
        return [], "Der bisherige Termin ist schon vorbei, deshalb lässt er sich nicht tauschen."

    andere = [(e, b, p or None) for e, (b, p) in plan.termine.items()
              if e is not eintrag and b >= jetzt and (b, p or None) != (beginn, platz)]
    andere.sort(key=lambda t: (abs((t[1].date() - beginn.date()).days), t[1] == beginn,
                               abs(t[1] - beginn), t[1], t[2] or ""))
    gefunden, gruende = [], Counter()
    for anderer, b, p in andere:
        if _passt(plan.pruefe({eintrag: (b, p), anderer: (beginn, platz)}, vollstaendig=True), gruende):
            gefunden.append(anderer)
            if len(gefunden) == HOECHSTENS:
                break
    return gefunden, None if gefunden else grund(gruende, "Es gibt kein anderes offenes Spiel mit Termin.")


def _tage(plan, eintrag):
    beginn, ende = einstellung_datum("tournament_start_date"), vorgaben.get_tournament_ende()
    if beginn and ende and beginn <= ende:
        return [beginn + timedelta(days=i) for i in range(min((ende - beginn).days, 60) + 1)]
    return sorted({b.date() for b, _platz in plan.termine.values()}
                  | ({eintrag.start_time.date()} if eintrag.start_time else set()))


def _zeiten(plan, tage, jetzt):
    zeiten = set()
    for tag in tage:
        fenster = plan.fenster(datetime.combine(tag, time(0, 0)))
        von, bis = fenster or (datetime.combine(tag, time(8, 0)), datetime.combine(tag, time(22, 0)))
        zeit = von
        while zeit + plan.dauer <= bis:
            zeiten.add(zeit)
            zeit += TAKT
        # Direkt im Anschluss an ein Spiel, auch wenn es nicht im Raster liegt.
        zeiten |= {e for b, _platz in plan.termine.values()
                   if von <= (e := b + plan.dauer) and e + plan.dauer <= bis}
    return {z for z in zeiten if z >= jetzt}


def freie_termine(plan, eintrag, jetzt=None):
    """Bis zu fünf freie Termine als (beginn, platz), nächstgelegene zuerst, und sonst der Grund."""
    jetzt = jetzt or datetime.now()
    plaetze = vorgaben.turnier_plaetze()
    if not plaetze:
        return [], vorgaben.KEINE_PLAETZE
    zeiten = _zeiten(plan, _tage(plan, eintrag), jetzt)
    if not zeiten:
        return [], "Im Turnierzeitraum liegt kein Termin mehr in der Zukunft."
    bisher = eintrag.start_time
    if bisher and bisher >= jetzt:
        zeiten.add(bisher)
    ziel = bisher or min(zeiten)
    if eintrag.court in plaetze:
        plaetze.sort(key=lambda p: p != eintrag.court)

    gefunden, gruende = [], Counter()
    for zeit in sorted(zeiten, key=lambda z: (abs((z.date() - ziel.date()).days), abs(z - ziel), z)):
        if any(abs(zeit - z) < ABSTAND for z, _platz in gefunden if z != bisher):
            continue
        versuche = Counter()
        platz = next((p for p in plaetze if (zeit, p) != (bisher, eintrag.court)
                      and _passt(plan.pruefe({eintrag: (zeit, p)}, vollstaendig=True), versuche)), None)
        if platz is None:
            # Je Uhrzeit zählt ein Grund einmal, sonst überwögen bei vielen Plätzen immer die Plätze.
            gruende.update(set(versuche) - ({"platz"} if len(versuche) > 1 else set()))
            continue
        gefunden.append((zeit, platz))
        if len(gefunden) == HOECHSTENS:
            break
    return gefunden, None if gefunden else grund(gruende, "Es gibt keinen anderen freien Termin.")


def _in_endrunde(eintrag):
    return not isinstance(eintrag, Match) or eintrag.is_ko


class Verschiebung:
    """Ein Spiel der Endrunde verlegen und die davon abhängigen Reservierungen nachrücken lassen."""

    def __init__(self, plan, eintrag, jetzt=None):
        self.plan, self.eintrag, self.jetzt = plan, eintrag, jetzt or datetime.now()
        # Das Finale zuletzt: Es liegt nach allen anderen, wo auch immer die landen.
        self.folge = sorted(plan.folgespiele(eintrag) if _in_endrunde(eintrag) else [], key=finalschluss.ist_finale)
        self.pause = timedelta(minutes=vorgaben.get_planungs_parameter()[2])
        self.plaetze = vorgaben.turnier_plaetze()
        self.zeiten = sorted(_zeiten(plan, _tage(plan, eintrag), self.jetzt)) if self.folge else []

    def termine(self, beginn, platz, gruende=None):
        """{eintrag: (beginn, platz)} für alles, was sich ändert, oder None, wenn es nicht aufgeht.

        Folgespiele behalten ihren Termin, solange die Pause davor bleibt, sonst bekommen sie den
        nächsten freien. Bis sie an der Reihe sind, zählt ihr bisheriger Platz als frei.
        """
        gruende = Counter() if gruende is None else gruende
        neu = {self.eintrag: (beginn, platz), **{s: (None, None) for s in self.folge}}
        if not _passt(self.plan.pruefe(neu, vollstaendig=True), gruende):
            return None
        for slot in self.folge:
            gesetzt = {e: t for e, t in {**self.plan.termine, **neu}.items() if t[0]}
            bisher = (slot.start_time, slot.court)
            # War die Pause schon bisher kürzer, rückt deshalb nichts nach.
            luecke = bisher[0] - self.plan.fruehestens(slot, self.plan.termine, timedelta(0))
            ab = self.plan.fruehestens(slot, gesetzt, luecke if timedelta(0) <= luecke < self.pause else self.pause)
            plaetze = sorted(self.plaetze, key=lambda p: p != slot.court)
            moeglich = [bisher] if bisher[0] >= ab else []
            moeglich += [(zeit, p) for zeit in self.zeiten if zeit >= ab for p in plaetze]
            versuche = Counter()
            termin = next((t for t in moeglich
                           if _passt(self.plan.pruefe({**neu, slot: t}, vollstaendig=True), versuche)), None)
            if termin is None:
                gruende.update(set(versuche) or {"spielzeit"})
                return None
            neu[slot] = termin
        return {e: t for e, t in neu.items() if t != (e.start_time, e.court)}

    def vorschlaege(self):
        """Bis zu drei Verschiebungen, die Folgespiele mitnehmen, nächstgelegene zuerst, und sonst der Grund."""
        if not self.plaetze:
            return [], vorgaben.KEINE_PLAETZE
        ziel = self.eintrag.start_time or self.jetzt
        gefunden, gruende = [], Counter()
        plaetze = sorted(self.plaetze, key=lambda p: p != self.eintrag.court)
        for zeit in sorted(self.zeiten, key=lambda z: (abs((z.date() - ziel.date()).days), abs(z - ziel), z)):
            if any(abs(zeit - v[self.eintrag][0]) < ABSTAND for v in gefunden):
                continue
            versuche = Counter()
            for platz in plaetze:
                neu = self.termine(zeit, platz, versuche)
                if neu is not None:
                    break
                if "platz" not in versuche:
                    break  # Auf einem anderen Platz scheitert es an derselben Regel.
            if neu is None:
                gruende.update(set(versuche))
            elif len(neu) > 1:
                gefunden.append(neu)
                if len(gefunden) == HOECHSTENS_MIT_FOLGE:
                    break
        return gefunden, None if gefunden else grund(gruende, "Es gibt keinen passenden Termin.")
