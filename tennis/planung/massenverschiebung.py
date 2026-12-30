"""Viele Spiele eines Tages auf einmal verschieben, etwa nach einer Regenpause."""
from collections import Counter
from datetime import datetime, time, timedelta

from tennis.anzeige import texte
from tennis.models import KoSlot
from tennis.planung import finalschluss, tauschvorschlaege, terminpruefung, vorgaben


def _platz(name):
    return terminpruefung._platz(name)


def tage(plan, jetzt=None):
    """Tage ab heute, an denen offene Spiele oder Reservierungen liegen."""
    heute = (jetzt or datetime.now()).date()
    return sorted({b.date() for b, _p in plan.termine.values() if b.date() >= heute})


def erster_beginn(plan, tag):
    """Beginn des ersten offenen Spiels an `tag`, das nicht gerade läuft."""
    return min((b for e, (b, _p) in plan.termine.items() if b.date() == tag and not _laeuft(e)), default=None)


def alle_plaetze(plan):
    """Die Plätze der Konfiguration, dazu andere, auf denen offene Spiele geplant sind."""
    namen = {_platz(n): n for n in vorgaben.turnier_plaetze()}
    for _b, platz in plan.termine.values():
        if _platz(platz):
            namen.setdefault(_platz(platz), platz)
    return list(namen.values())


def _laeuft(eintrag):
    return not isinstance(eintrag, KoSlot) and eintrag.auf_platz()


def _angekuendigt(eintrag):
    return finalschluss.ist_finale(eintrag) and eintrag.division and eintrag.division.finale_start


def _bleibt_stehen(eintrag, ausgenommen, mit_finale):
    """Warum ein Eintrag seinen Termin behält, sonst None."""
    if _laeuft(eintrag):
        return f"Das Spiel ist gerade auf {eintrag.aufruf_platz}."
    if _angekuendigt(eintrag) and not mit_finale:
        return "Die Uhrzeit des Finales ist angekündigt."
    return "Von dir herausgenommen." if eintrag in ausgenommen else None


class Massenverschiebung:
    """Neue Termine für alle offenen Spiele ab `ab`; gespeichert wird hier nichts.

    Mit `um` rückt jedes Spiel um dieselbe Spanne, ohne `um` kommen alle auf freie Termine der
    nächsten Tage. Was am neuen Termin gegen eine Regel verstößt, bekommt den nächstgelegenen
    freien. Reservierungen, die auf ein verschobenes Spiel warten, rücken nur nach, wenn sie müssen.

    `neu` sind die Änderungen, `ausgewichen` und `unmoeglich` nennen je Eintrag den Grund,
    `bleibt` alles aus der Auswahl, was seinen Termin behält.
    """

    def __init__(self, plan, ab, um=None, plaetze=None, ausgenommen=(), mit_finale=False, jetzt=None):
        self.plan, self.jetzt, self.um = plan, jetzt or datetime.now(), um
        self.pause = timedelta(minutes=vorgaben.get_planungs_parameter()[2])
        self.neu, self.ausgewichen, self.unmoeglich = {}, {}, {}
        self._stehen_bleiben = ausgenommen, mit_finale
        self.betroffen, self.bleibt = self.auswahl(plan, ab, plaetze, ausgenommen, mit_finale)
        if self.betroffen:
            self.erster = min(plan.termine[e][0] for e in self.betroffen)
            self._plane(ab)

    @staticmethod
    def auswahl(plan, ab, plaetze=None, ausgenommen=(), mit_finale=False):
        """(was verschoben wird, {was stehen bleibt: Grund}) am Tag von `ab`; ohne `plaetze` auf allen."""
        gewaehlt = None if plaetze is None else {_platz(p) for p in plaetze}
        betroffen, bleibt = [], {}
        for e, (b, p) in plan.termine.items():
            if b.date() != ab.date() or b < ab or not (gewaehlt is None or _platz(p) in gewaehlt):
                continue
            grund = _bleibt_stehen(e, ausgenommen, mit_finale)
            if grund:
                bleibt[e] = grund
            else:
                betroffen.append(e)
        return betroffen, bleibt

    def _plane(self, ab):
        plan = self.plan
        folge = {e: plan.folgespiele(e) for e in self.betroffen}
        nachruecker = {s for folgen in folge.values() for s in folgen if s not in folge}
        self.bleibt |= {s: grund for s in nachruecker if (grund := _bleibt_stehen(s, *self._stehen_bleiben))}
        nachruecker -= self.bleibt.keys()
        bisher = {e: plan.termine[e] for e in [*self.betroffen, *nachruecker]}
        self._wunsch = {e: (b, p) if e in nachruecker else (b + self.um, p) if self.um else None
                        for e, (b, p) in bisher.items()}
        self._ab = self.erster + self.um if self.um else datetime.combine(ab.date() + timedelta(days=1), time(0, 0))
        spieltage = tauschvorschlaege._tage(plan, self.betroffen[0])

        reihe = sorted(bisher, key=lambda e: (bisher[e][0], _platz(bisher[e][1]), e.id))
        finals = [e for e in reihe if finalschluss.ist_finale(e)]
        spiele = [e for e in reihe if e not in finals]
        # Bis sie an der Reihe sind, halten Nachrücker und Finals ihren Termin frei.
        self._reserviert = {e: self._wunsch[e] for e in [*nachruecker, *finals] if self._wunsch[e]}
        self._finals = {e: (None, None) for e in finals}
        plan.termine = {e: t for e, t in plan.termine.items() if e not in bisher}

        offen, wartet = [], set()
        for e in spiele:
            if e not in wartet and self._wunsch[e] and self._geht(e, self._wunsch[e]):
                self._setze(e, self._wunsch[e])
            else:
                offen.append(e)
                wartet |= set(folge.get(e) or [s for s, vorher in plan._folge if vorher is e])
        self._zeiten = sorted(z for z in tauschvorschlaege._zeiten(plan, spieltage, self.jetzt) if z >= self._ab)
        for e in [*offen, *finals]:
            self._suche(e)
        for e in [e for e, t in self.neu.items() if t == (e.start_time, e.court)]:
            del self.neu[e]
            if e in self.ausgewichen:
                self.bleibt[e] = f"{self.ausgewichen.pop(e)} Der bisherige Termin passt noch."

    def _setze(self, eintrag, termin):
        self.neu[eintrag] = self.plan.termine[eintrag] = termin
        self._reserviert.pop(eintrag, None)
        if eintrag in self._finals:
            self._finals[eintrag] = termin

    def _frei(self, eintrag, termin, pause=timedelta(0)):
        """Schnelle Vorprüfung auf Platz, Spieler und Runden, bevor `Plan.pruefe` alle Regeln prüft."""
        beginn, platz = termin
        spieler, dauer = self.plan.spieler(eintrag), self.plan.dauer
        for belegt in (self.plan.termine, self._reserviert):
            for anderer, (b, p) in belegt.items():
                abstand = abs(b - beginn)
                if anderer is eintrag or abstand >= dauer + pause:
                    continue
                if abstand < dauer and _platz(platz) and _platz(platz) == _platz(p):
                    return "platz"
                if spieler and spieler & self.plan.spieler(anderer):
                    return "spieler"
        if beginn < self.plan.fruehestens(eintrag, self.plan.termine, timedelta(0)):
            return "folge"
        return "nach_finale" if eintrag in self._finals and self._finale_zu_frueh(eintrag, beginn) else None

    def _finale_zu_frueh(self, eintrag, beginn):
        """Ob nach dem letzten Finale noch ein verschobenes Spiel begänne; erst prüfbar, wenn alle Finals liegen."""
        if (not self.plan._finals_stehen_fest
                or any(not b for f, (b, _platz_) in self._finals.items() if f is not eintrag)):
            return False
        termine = {f.division_id: b for f, (b, _platz_) in self._finals.items()} | {eintrag.division_id: beginn}
        letztes = max((self.plan._finals | termine).values())
        return any(b > letztes for e, (b, _platz_) in self.neu.items() if e not in self._finals)

    def _pruefe(self, eintrag, termin):
        return self.plan.pruefe({**self._finals, eintrag: termin}, vollstaendig=True)

    def _verstoesse(self, eintrag, pruefung):
        # Ein Finale wird nur mit ausdrücklicher Zustimmung verschoben, die Ankündigung zieht mit.
        return pruefung.regeln - ({"finale"} if eintrag in self._finals else set())

    def _geht(self, eintrag, termin, gruende=None, pause=timedelta(0)):
        belegt = self._frei(eintrag, termin, pause)
        verstoesse = {belegt} if belegt else self._verstoesse(eintrag, self._pruefe(eintrag, termin))
        if gruende is not None:
            gruende.update(verstoesse)
        return not verstoesse

    def _suche(self, eintrag):
        """Den Wunschtermin oder den nächstgelegenen freien nehmen; ohne Wunsch den frühesten."""
        wunsch = self._wunsch[eintrag]
        warum, gruende = None, Counter()
        if wunsch:
            if self._geht(eintrag, wunsch, gruende):
                return self._setze(eintrag, wunsch)
            pruefung = self._pruefe(eintrag, wunsch)
            saetze = pruefung.gesperrt or (pruefung.warnungen if self._verstoesse(eintrag, pruefung) else [])
            warum = saetze[0] if saetze else (
                f"{texte.wann_und_wo(*wunsch)} geht nicht: {tauschvorschlaege.GRUENDE[min(gruende)]}.")

        ziel, platz = wunsch or (self._ab, eintrag.court)
        ab = self.plan.fruehestens(eintrag, self.plan.termine, self.pause)
        zeiten = sorted((z for z in self._zeiten if z >= ab),
                        key=lambda z: (abs((z.date() - ziel.date()).days), abs(z - ziel), z))
        plaetze = sorted(vorgaben.turnier_plaetze(), key=lambda p: _platz(p) != _platz(platz))
        gruende = Counter()
        # Lieber mit Pause zwischen zwei Spielen derselben Person, notfalls ohne.
        for pause in (self.pause, timedelta(0)):
            for zeit in zeiten:
                for p in plaetze:
                    versuch = Counter()
                    if self._geht(eintrag, (zeit, p), versuch, pause):
                        self._setze(eintrag, (zeit, p))
                        if warum:
                            self.ausgewichen[eintrag] = warum
                        return
                    gruende.update(versuch)
                    if "platz" not in versuch:
                        break  # Auf einem anderen Platz scheitert es an derselben Regel.
        self._reserviert.pop(eintrag, None)
        if not plaetze:
            sonst = vorgaben.KEINE_PLAETZE
        else:
            sonst = tauschvorschlaege.grund(gruende, "Im Turnierzeitraum ist kein Termin mehr frei.")
        self.unmoeglich[eintrag] = f"{warum} {sonst}" if warum else sonst
