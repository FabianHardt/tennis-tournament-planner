"""Gegner zweier offener Spiele derselben Runde tauschen: was geht, was warnt, was passt am besten."""
import hashlib
from collections import Counter
from datetime import datetime

from sqlalchemy import or_

from tennis.models import FreizeitMatch, Match, SwissMatch
from tennis.planung import spieltermine, tauschvorschlaege
from tennis.planung.terminpruefung import Pruefung, _ist_gruppenspiel, bezeichnung
from tennis.wertung.phasen import (NACH_GRUPPENPHASE_AB, ist_sechserfeld, ist_zwoelferfeld, ko_anzeige_name, trost_feld,
                                   trostrunde_anzeige_name)

#: KO-Runden, deren Spiele eigene Nummern tragen, und die Runde, die auf jede folgt. Spiele um
#: einen Platz fehlen: Dort steht mit den Teams auch fest, worum es geht.
_KO_RUNDE = {99: 99, 100: 100, 101: 101, 106: 106, 107: 106, 108: 108, 109: 108, 110: 108, 111: 108,
             112: 112, 113: 112, 116: 116, 117: 116}
_KO_DANACH = {99: (100, 108, 109, 110, 111), 100: (101, 106, 107), 101: (102, 103), 106: (104, 105),
              108: (112, 113, 116, 117), 112: (114, 115), 116: (118, 119)}


def _danach(spiel):
    """Rundennummern, in denen Sieger und Verlierer von `spiel` weiterspielen."""
    if not spiel.is_ko:
        return (spiel.round_no + 1,)
    if spiel.round_no == 100 and ist_sechserfeld(spiel.division_id):
        return 101, 104
    if spiel.round_no == 99 and ist_zwoelferfeld(spiel.division_id):
        return 100, 112, 113
    return _KO_DANACH[runde(spiel)]


def runde(spiel):
    """Woran man Spiele derselben Runde erkennt; None, wenn sich Gegner nicht tauschen lassen."""
    if isinstance(spiel, SwissMatch):
        return spiel.round_no if spiel.team2_id else None
    if isinstance(spiel, FreizeitMatch):
        return spiel.round_no
    if not isinstance(spiel, Match):
        return None
    if spiel.is_ko:
        return _KO_RUNDE.get(spiel.round_no)
    if not (spiel.round_label or "").startswith("Platzierung R"):
        return None
    # Sieger und Verlierer spielen um verschiedene Plätze.
    return spiel.round_no, trost_feld(spiel)[1]


def folgerunde(spiel):
    """Schon ausgeloste Spiele, die auf dem Ergebnis von `spiel` aufbauen."""
    if isinstance(spiel, SwissMatch):
        return SwissMatch.query.filter(SwissMatch.division_id == spiel.division_id,
                                       SwissMatch.round_no > spiel.round_no).all()
    if not isinstance(spiel, Match):
        return []
    andere = Match.query.filter(Match.division_id == spiel.division_id)
    if _ist_gruppenspiel(spiel):
        return andere.filter(or_(Match.is_ko, Match.round_no >= NACH_GRUPPENPHASE_AB)).all()
    if runde(spiel) is None:
        return []
    return andere.filter(Match.is_ko.is_(spiel.is_ko), Match.round_no.in_(_danach(spiel))).all()


def seiten(spiel):
    """Beide Seiten eines Spiels: zwei Teams oder, im Freizeitmodus, zwei Spielerpaare."""
    if isinstance(spiel, FreizeitMatch):
        return ((spiel.team1_player1, spiel.team1_player2), (spiel.team2_player1, spiel.team2_player2))
    return spiel.team1, spiel.team2


def setze_seiten(spiel, neue):
    if isinstance(spiel, FreizeitMatch):
        (spiel.team1_player1, spiel.team1_player2), (spiel.team2_player1, spiel.team2_player2) = neue
    else:
        spiel.team1, spiel.team2 = neue


def name(seite):
    if isinstance(seite, tuple):
        return " & ".join(p.name for p in seite if p)
    return seite.name


def paarung(zwei_seiten):
    return " vs. ".join(name(s) for s in zwei_seiten)


def spieler_der_seiten(zwei_seiten):
    return set().union(*(_spieler(s) for s in zwei_seiten))


def _spieler(seite):
    if isinstance(seite, tuple):
        return {p.id for p in seite if p}
    return set(spieltermine._player_ids_for_team(seite))


def _gegner(seite):
    """Wer sich wiedersehen kann: das Team, im Freizeitmodus mit wechselnden Partnern jede Person."""
    return _spieler(seite) if isinstance(seite, tuple) else {seite.id}


def _gegner_im_spiel(spiel):
    if isinstance(spiel, FreizeitMatch):
        return ({spiel.team1_player1_id, spiel.team1_player2_id} - {None},
                {spiel.team2_player1_id, spiel.team2_player2_id} - {None})
    return {spiel.team1_id}, {spiel.team2_id} - {None}


def wo(spiel):
    if not isinstance(spiel, Match):
        return f"Runde {spiel.round_no}"
    if _ist_gruppenspiel(spiel):
        return "Gruppenphase"
    if spiel.is_ko:
        return ko_anzeige_name(spiel.round_no, spiel.round_label)
    return trostrunde_anzeige_name(spiel)


def termin(spiel):
    # Ohne Platz ist die Uhrzeit eines Freizeitspiels nur der Zeitpunkt der Auslosung.
    if isinstance(spiel, FreizeitMatch) and not (spiel.court or "").strip():
        return None, None
    return spiel.start_time, spiel.court


class Paarungen:
    """Mögliche Gegnertausche für ein Spiel. Gilt wie der `Plan` nur für eine Anfrage."""

    def __init__(self, plan, spiel):
        self.plan, self.spiel = plan, spiel
        self.runde = runde(spiel)
        self.moeglich = self.runde is not None and not spiel.is_completed and not spiel.auf_platz()
        self.partner, self._alle = [], []
        if self.moeglich:
            self._alle = type(spiel).query.filter_by(division_id=spiel.division_id).order_by(type(spiel).id).all()
            self.partner = [m for m in self._alle if m is not spiel and not m.is_completed and not m.auf_platz()
                            and runde(m) == self.runde and self._ist_ko(m) == self._ist_ko(spiel)]

    @staticmethod
    def _ist_ko(spiel):
        return isinstance(spiel, Match) and spiel.is_ko

    def _naechste_runde_steht(self):
        if not isinstance(self.spiel, Match) or self.runde is None:
            return False
        danach = _danach(self.spiel)
        return any(m.round_no in danach and self._ist_ko(m) == self.spiel.is_ko for m in self._alle)

    def tausch(self, seite, anderes, andere_seite):
        """Die neuen Seiten beider Spiele, wenn `seite` (0 oder 1) mit `andere_seite` tauscht."""
        hier, dort = list(seiten(self.spiel)), list(seiten(anderes))
        hier[seite], dort[andere_seite] = dort[andere_seite], hier[seite]
        return {self.spiel: tuple(hier), anderes: tuple(dort)}

    def _wiedersehen(self, neu):
        for eins, zwei in neu.values():
            a, b = _gegner(eins), _gegner(zwei)
            runden = []
            for m in self._alle:
                if m in neu:
                    continue
                c, d = _gegner_im_spiel(m)
                if (a & c and b & d) or (a & d and b & c):
                    runden.append(wo(m))
            if runden:
                wer = (f"{name(eins)} und {name(zwei)} treffen" if not isinstance(eins, tuple)
                       else f"Bei {paarung((eins, zwei))} treffen Gegner")
                yield f"{wer} mehr als einmal aufeinander, auch hier: {', '.join(dict.fromkeys(runden))}."

    def pruefe(self, neu, vollstaendig=False, wiedersehen=True):
        """Neue Seiten prüfen. Wie bei Terminen zählt nur, wer neu in ein Spiel kommt;
        `vollstaendig` prüft für Vorschläge auch alle anderen."""
        plan = self.plan
        gesperrt, warnungen = [], []
        gesperrt += [("ergebnis", f"{bezeichnung(m)} hat schon ein Ergebnis, die Paarung bleibt.")
                     for m in neu if m.is_completed]
        if self._naechste_runde_steht():
            gesperrt.append(("folge", "Die nächste Runde ist schon ausgelost, die Paarungen bleiben."))
        spieler = {m: _spieler(eins) | _spieler(zwei) for m, (eins, zwei) in neu.items()}
        gemeldet = set()
        for m, (eins, zwei) in neu.items():
            if _spieler(eins) & _spieler(zwei):
                gesperrt.append(("spieler", f"In {paarung((eins, zwei))} stünde jemand auf beiden Seiten."))
            if m not in plan.termine:
                continue
            beginn = plan.termine[m][0]
            betroffen = spieler[m] if vollstaendig else spieler[m] - plan.spieler(m)
            for anderer, (anderer_beginn, _platz) in plan.termine.items():
                paar = frozenset((m, anderer))
                if anderer is m or paar in gemeldet or abs(anderer_beginn - beginn) >= plan.dauer:
                    continue
                doppelt = betroffen & (spieler[anderer] if anderer in neu else plan.spieler(anderer))
                if doppelt:
                    gesperrt.append(("spieler", plan.doppelt_satz(doppelt, anderer, anderer_beginn)))
                    gemeldet.add(paar)
            warnungen += [("verfuegbarkeit", satz) for satz in plan.nicht_verfuegbar(betroffen, beginn)]
        if wiedersehen:
            warnungen += [("wiedersehen", satz) for satz in self._wiedersehen(neu)]

        saetze = [satz for _regel, satz in warnungen]
        stand = [(type(m).__name__, m.id, str(m.start_time), m.court, paarung(seiten(m)), paarung(s))
                 for m, s in neu.items()]
        kennung = hashlib.sha256(repr((stand, saetze)).encode()).hexdigest()[:16]
        return Pruefung([satz for _regel, satz in gesperrt], saetze, kennung,
                        frozenset(regel for regel, _satz in gesperrt + warnungen))

    def vorschlaege(self, jetzt=None):
        """Bis zu fünf Tausche als (seite, anderes Spiel, andere Seite, neue Seiten, wiedersehen),
        und sonst der Grund. Zuerst ohne Wiedersehen, dann derselbe Tag und die kleinste Verschiebung.
        """
        jetzt = jetzt or datetime.now()
        if self._naechste_runde_steht():
            return [], "Die nächste Runde ist schon ausgelost, die Paarungen bleiben."
        if not self.partner:
            return [], "In dieser Runde gibt es kein anderes offenes Spiel."

        def beginn(m):
            return self.plan.termine.get(m, (None,))[0]

        hier = beginn(self.spiel)
        if hier and hier < jetzt:
            return [], "Der Termin des Spiels ist schon vorbei, deshalb gibt es keine Vorschläge."
        moeglich, gruende = [], Counter()
        for anderes in self.partner:
            dort = beginn(anderes)
            if dort and dort < jetzt:
                continue
            abstand = ((abs((dort.date() - hier.date()).days), abs(dort - hier).total_seconds())
                       if hier and dort else (0, 0) if hier == dort else (999, 0))
            # Zuerst bleibt Team 1 stehen und bekommt den Gegner des anderen Spiels.
            for seite, andere_seite in ((1, 1), (1, 0), (0, 0), (0, 1)):
                neu = self.tausch(seite, anderes, andere_seite)
                pruefung = self.pruefe(neu, vollstaendig=True)
                if pruefung.regeln - {"wiedersehen"}:
                    gruende.update(pruefung.regeln - {"wiedersehen"})
                    continue
                moeglich.append(((len(pruefung.warnungen), *abstand),
                                 (seite, anderes, andere_seite, neu, bool(pruefung.warnungen))))
        moeglich.sort(key=lambda m: m[0])

        gefunden, gesehen = [], set()
        for _rang, vorschlag in moeglich:
            # Dieselben zwei Paarungen mit vertauschten Terminen wären kein neuer Vorschlag.
            paare = frozenset(frozenset(name(s) for s in zwei) for zwei in vorschlag[3].values())
            if paare not in gesehen:
                gesehen.add(paare)
                gefunden.append(vorschlag)
        return (gefunden[:tauschvorschlaege.HOECHSTENS],
                None if gefunden else tauschvorschlaege.grund(gruende, "Die anderen Spiele dieser Runde haben "
                                                                       "schon begonnen."))
