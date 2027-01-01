"""Ob Spiele zu neuen Terminen stattfinden können: eine Prüfung für jede Änderung von Hand."""
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from tennis.anzeige.texte import paarung, wann_und_wo
from tennis.einstellungen import modus_aktiv
from tennis.models import FreizeitMatch, KoSlot, Match, Player, PlayerAvailability, SwissMatch
from tennis.planung import finalschluss, spieltermine, vorgaben
from tennis.wertung.phasen import NACH_GRUPPENPHASE_AB, ist_trostgruppe, ko_anzeige_name


@dataclass(frozen=True)
class Pruefung:
    """`gesperrt` verhindert das Speichern, `warnungen` lassen sich bestätigen."""
    gesperrt: list
    warnungen: list
    #: Ändert sich, sobald andere Termine oder Warnungen im Spiel sind als beim Bestätigen gezeigt.
    kennung: str
    #: Welche Regeln verletzt sind, als Schlüssel; daraus begründet `tauschvorschlaege` fehlende Vorschläge.
    regeln: frozenset


def bezeichnung(eintrag):
    if isinstance(eintrag, KoSlot):
        name = ko_anzeige_name(eintrag.round_no, eintrag.label)
    else:
        name = paarung(eintrag)
        if isinstance(eintrag, Match) and eintrag.is_ko:
            name = f"{ko_anzeige_name(eintrag.round_no, eintrag.round_label)}, {name}"
    division = eintrag.division
    return f"{name} ({division.name})" if division else name


def _abgeschlossen(eintrag):
    return not isinstance(eintrag, KoSlot) and eintrag.is_completed


def _ist_gruppenspiel(eintrag):
    return (isinstance(eintrag, Match) and not eintrag.is_ko
            and eintrag.round_no < NACH_GRUPPENPHASE_AB and not ist_trostgruppe(eintrag))


def _offene_eintraege():
    """Offene Spiele und Reservierungen aller Kategorien, auch ohne Termin.

    Spiele mit Ergebnis fehlen: Ihr Platz ist wieder frei, auch wenn sie kürzer dauerten als geplant.
    """
    spiele = [m for m in Match.query if not m.is_completed]
    if modus_aktiv("swiss_enabled"):
        spiele += [m for m in SwissMatch.query if not m.is_completed]
    if modus_aktiv("freizeit_enabled"):
        # Beim Auslosen bekommt ein Freizeitspiel die aktuelle Uhrzeit; geplant ist es erst mit Platz.
        spiele += [m for m in FreizeitMatch.query if not m.is_completed and (m.court or "").strip()]
    # Eine Reservierung, deren Spiel es schon gibt, zählt nicht mehr.
    vergeben = {(d, label) for d, label in Match.query.with_entities(Match.division_id, Match.round_label)}
    return spiele + [s for s in KoSlot.query if (s.division_id, s.label) not in vergeben]


def _platz(name):
    return " ".join((name or "").split()).casefold()


def _vorgaenger(slot, eintraege):
    """Einträge, deren Ergebnis die Reservierung braucht, laut ihren Platzhaltern."""
    gebraucht = set()
    for hinweis in (slot.team1_hint, slot.team2_hint):
        spiel = re.match(r"(?:Sieger|Verlierer) (.+)$", hinweis or "")
        gruppe = re.match(r"\d+\. (.+)$", hinweis or "")
        for e in eintraege:
            if e.division_id != slot.division_id or e is slot:
                continue
            if spiel:
                label = e.label if isinstance(e, KoSlot) else getattr(e, "round_label", None)
                passt = label == spiel.group(1)
            elif "Gruppen" in (hinweis or ""):  # „Bester Gruppensieger“ hängt an allen Gruppen
                passt = _ist_gruppenspiel(e)
            else:
                passt = (gruppe and _ist_gruppenspiel(e) and e.team1 and e.team1.group
                         and e.team1.group.name == gruppe.group(1))
            if passt:
                gebraucht.add(e)
    return sorted(gebraucht, key=lambda e: e.id)


class Plan:
    """Der Plan, einmal geladen, damit sich viele mögliche Änderungen schnell prüfen lassen.

    Gilt nur für eine Anfrage und nur, solange an den Spielen nichts gesetzt wird.
    """

    def __init__(self):
        self.minuten = vorgaben.get_planungs_parameter()[1]
        self.dauer = timedelta(minutes=self.minuten)
        self.offen = _offene_eintraege()
        self.termine = {e: (e.start_time, e.court) for e in self.offen if e.start_time}
        self._folge = [(slot, vorher) for slot in self.offen if isinstance(slot, KoSlot)
                       for vorher in _vorgaenger(slot, self.offen)]
        self._eingeschraenkt = {(v.player_id, v.date) for v in PlayerAvailability.query}
        self._turnierende = vorgaben.get_tournament_ende()
        self._gruppenende = vorgaben.get_gruppenphase_ende()
        self._finals = finalschluss.finaltermine()
        self._finals_stehen_fest = finalschluss.steht_fest(self._finals)
        self._spieler, self._fenster, self._nicht_verfuegbar = {}, {}, {}

    def folgespiele(self, eintrag):
        """Reservierungen, die direkt oder über weitere Runden auf `eintrag` warten, frühere Runden zuerst."""
        gefunden, neu = [], [eintrag]
        while neu:
            neu = [slot for slot, vorher in self._folge if vorher in neu]
            gefunden = [s for s in gefunden if s not in neu] + list(dict.fromkeys(neu))
        return [s for s in gefunden if s in self.termine]

    def fruehestens(self, eintrag, termine, pause):
        """Ab wann `eintrag` nach seinen Vorgängern beginnen kann; ohne Vorgänger mit Termin jederzeit."""
        return max((termine[vorher][0] + self.dauer + pause for slot, vorher in self._folge
                    if slot is eintrag and vorher in termine), default=datetime.min)

    def spieler(self, eintrag):
        if eintrag not in self._spieler:
            self._spieler[eintrag] = (set() if isinstance(eintrag, KoSlot)
                                      else set(spieltermine.spieler_ids(eintrag)))
        return self._spieler[eintrag]

    def setze_spieler(self, eintrag, ids):
        """So prüfen, als wären andere Spieler in `eintrag`."""
        self._spieler[eintrag] = set(ids)

    def fenster(self, beginn):
        tag = beginn.date()
        if tag not in self._fenster:
            self._fenster[tag] = vorgaben.get_tournament_day_window(beginn)
        return self._fenster[tag]

    def nicht_verfuegbar(self, spieler, beginn):
        eingeschraenkt = frozenset(pid for pid in spieler if (pid, beginn.date()) in self._eingeschraenkt)
        if (eingeschraenkt, beginn) not in self._nicht_verfuegbar:
            self._nicht_verfuegbar[eingeschraenkt, beginn] = [
                f"{satz}." for satz in spieltermine.spielerkonflikte(eingeschraenkt, beginn, self.minuten, [])]
        return self._nicht_verfuegbar[eingeschraenkt, beginn]

    @staticmethod
    def doppelt_satz(spieler, anderer, beginn):
        namen = [p.name for p in Player.query.filter(Player.id.in_(spieler)).order_by(Player.id)]
        return (f"{' und '.join(namen)} {'haben' if len(namen) > 1 else 'hat'} dann schon ein Spiel: "
                f"{bezeichnung(anderer)}, {wann_und_wo(beginn)}.")

    def _falsche_reihenfolge(self, verlegt, termine):
        for slot, vorher in self._folge:
            if (slot not in verlegt and vorher not in verlegt) or slot not in termine or vorher not in termine:
                continue
            beginn, ende = termine[slot][0], termine[vorher][0] + self.dauer
            if ende > beginn:
                yield (f"{bezeichnung(slot)}, {wann_und_wo(beginn)}, kann erst nach "
                       f"{bezeichnung(vorher)} beginnen, geplant bis {wann_und_wo(ende)}.")

    def _nach_dem_finale(self, verlegt, neue_termine, termine):
        # Ein Finale ohne neuen Termin wird gerade erst verlegt, dann prüft das der letzte Schritt.
        if not self._finals_stehen_fest or any(finalschluss.ist_finale(e) and not beginn
                                               for e, (beginn, _platz_) in neue_termine.items()):
            return
        bisher = max(self._finals.values())
        letztes = max((self._finals | {e.division_id: beginn for e, (beginn, _platz_) in neue_termine.items()
                                       if beginn and finalschluss.ist_finale(e)}).values())
        for e, (beginn, _platz_) in termine.items():
            if beginn > letztes and not finalschluss.ist_finale(e) and (e in verlegt or beginn <= bisher):
                yield (f"Nach dem letzten Finale, {wann_und_wo(letztes)}, beginnt kein Spiel mehr: "
                       f"{bezeichnung(e)}, {wann_und_wo(beginn)}.")

    def _warnungen(self, eintrag, beginn):
        ende = beginn + self.dauer
        for satz in self.nicht_verfuegbar(self.spieler(eintrag), beginn):
            yield "verfuegbarkeit", satz
        fenster = self.fenster(beginn)
        if fenster and (beginn < fenster[0] or ende > fenster[1]):
            yield "spielzeit", (f"Das Spiel ({beginn:%H:%M} bis {ende:%H:%M} Uhr) liegt außerhalb der Spielzeiten "
                                f"an diesem Tag ({fenster[0]:%H:%M} bis {fenster[1]:%H:%M} Uhr).")
        if self._turnierende and beginn.date() > self._turnierende:
            yield "spielzeit", f"Das Turnier endet am {self._turnierende:%d.%m.%Y}."
        if self._gruppenende and _ist_gruppenspiel(eintrag) and beginn.date() > self._gruppenende:
            yield "gruppenphase", f"Die Gruppenphase endet am {self._gruppenende:%d.%m.%Y}."
        if isinstance(eintrag, (Match, KoSlot)):
            from tennis.routes.ko import KO_ROUND_NO
            angekuendigt = eintrag.division and eintrag.division.finale_start
            if eintrag.round_no == KO_ROUND_NO["Finale"] and angekuendigt and beginn != angekuendigt:
                yield "finale", f"Das Finale ist für {wann_und_wo(angekuendigt)} angekündigt."

    def pruefe(self, neue_termine, vollstaendig=False):
        """Neue Termine gegen den ganzen Plan prüfen, bevor sie an den Spielen gesetzt werden.

        `neue_termine` ist {spiel oder Reservierung: (beginn, platz)}; mehrere Einträge gelten
        gleichzeitig, wie bei einem Tausch. Geprüft wird nur, was sich ändert: Ein neuer Platz
        scheitert nicht an einem Zeitproblem, das es vorher schon gab. `vollstaendig` schaltet das
        für Vorschläge ab.
        """
        geaendert = {e: t for e, t in neue_termine.items() if t != (e.start_time, e.court or None)}
        verlegt = {e for e, (beginn, _platz_) in geaendert.items() if beginn and (vollstaendig or beginn != e.start_time)}
        termine = {e: t for e, t in {**self.termine, **neue_termine}.items() if t[0]}

        gesperrt, warnungen = [], []
        gemeldet = set()
        for eintrag, (beginn, platz) in geaendert.items():
            if _abgeschlossen(eintrag):
                gesperrt.append(("ergebnis", f"{bezeichnung(eintrag)} hat schon ein Ergebnis, der Termin bleibt."))
                continue
            if not isinstance(eintrag, KoSlot) and eintrag.auf_platz():
                gesperrt.append(("aufruf", f"{bezeichnung(eintrag)} ist gerade auf {eintrag.aufruf_platz}, "
                                           "der Termin bleibt."))
                continue
            if not beginn:
                continue
            for anderer, (anderer_beginn, anderer_platz) in termine.items():
                if (anderer is eintrag or anderer_beginn >= beginn + self.dauer
                        or beginn >= anderer_beginn + self.dauer):
                    continue
                paar = frozenset((eintrag, anderer))
                if paar in gemeldet:
                    continue
                if _platz(platz) and _platz(platz) == _platz(anderer_platz):
                    gesperrt.append(("platz", f"{platz} ist schon belegt: {bezeichnung(anderer)}, "
                                              f"{wann_und_wo(anderer_beginn)}."))
                    gemeldet.add(paar)
                doppelt = self.spieler(eintrag) & self.spieler(anderer) if eintrag in verlegt else None
                if doppelt:
                    gesperrt.append(("spieler", self.doppelt_satz(doppelt, anderer, anderer_beginn)))
                    gemeldet.add(paar)
            if eintrag in verlegt:
                warnungen += self._warnungen(eintrag, beginn)
        gesperrt += [("folge", satz) for satz in self._falsche_reihenfolge(verlegt, termine)]
        gesperrt += [("nach_finale", satz) for satz in self._nach_dem_finale(verlegt, neue_termine, termine)]

        saetze = [satz for _regel, satz in warnungen]
        stand = [(type(e).__name__, e.id, str(e.start_time), e.court, str(t[0]), t[1])
                 for e, t in neue_termine.items()]
        kennung = hashlib.sha256(repr((sorted(stand, key=repr), saetze)).encode()).hexdigest()[:16]
        return Pruefung([satz for _regel, satz in gesperrt], saetze, kennung,
                        frozenset(regel for regel, _satz in gesperrt + warnungen))


def pruefe(neue_termine):
    return Plan().pruefe(neue_termine)


def nach_spielertausch(team, neue):
    """Zu welchen geplanten Spielen von `team` die Spieler `neue` nicht können, als Sätze.

    Die neue Aufstellung muss schon eingetragen sein.
    """
    plan, ids = Plan(), {p.id for p in neue}
    saetze = []
    for spiel, (beginn, platz) in sorted(plan.termine.items(), key=lambda eintrag: eintrag[1][0]):
        if team not in (getattr(spiel, "team1", None), getattr(spiel, "team2", None)):
            continue
        gruende = list(plan.nicht_verfuegbar(ids, beginn))
        for anderer, (anderer_beginn, _platz_) in plan.termine.items():
            doppelt = ids & plan.spieler(anderer)
            if (anderer is not spiel and doppelt and anderer_beginn < beginn + plan.dauer
                    and beginn < anderer_beginn + plan.dauer):
                gruende.append(plan.doppelt_satz(doppelt, anderer, anderer_beginn))
        if gruende:
            saetze.append(f"{bezeichnung(spiel)}, {wann_und_wo(beginn, platz)}: {' '.join(gruende)}")
    return saetze
