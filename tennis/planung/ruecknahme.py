"""Eine Änderung aus dem Protokoll zurücknehmen: ob das geht, was dagegen spricht, und das Eintragen."""
import hashlib
from datetime import datetime
from types import SimpleNamespace

from tennis.extensions import db
from tennis.models import Aenderung, Division, FreizeitMatch, KoSlot, Match, Player, SwissMatch, Team
from tennis.planung import paarungstausch, terminpruefung
from tennis.protokoll import ART, GRUPPEN, stand
from tennis.wertung import ergebnisse


def _mit_folgerunde(vorgang, aktion):
    """Ob außer Ergebnissen nur Spiele der nächsten Runde betroffen sind, `aktion` ist „angelegt“ oder „geloescht“.

    Entfallen sie mit einem Ergebnis, wird ihr Termin wieder zur Reservierung.
    """
    erlaubt = {("spiel", aktion)}
    if aktion == "geloescht":
        erlaubt.add(("reservierung", "angelegt"))
    return {(e.art, e.aktion) for e in vorgang.eintraege if e.aktion != "geaendert"} <= erlaubt


def hindernis(vorgang, namen):
    """Warum sich der Vorgang grundsätzlich nicht zurücknehmen lässt, sonst None."""
    gruppen = {g for e in vorgang.eintraege if e.aktion == "geaendert" for g in e.gruppen()}
    if "rueckzug" in gruppen:
        return "Den Rückzug eines Teams änderst du unter „Teams“."
    if any(e.aktion != "geaendert" for e in vorgang.eintraege) and not (
            "ergebnis" in gruppen and (_mit_folgerunde(vorgang, "angelegt") or _mit_folgerunde(vorgang, "geloescht"))):
        return "Angelegtes und Gelöschtes lässt sich nicht zurücknehmen."
    if "aufstellung" in gruppen:
        return "Aufstellungen änderst du unter „Teams“."
    if gruppen == {"finale"}:
        return "Die angekündigte Uhrzeit eines Finales änderst du unter „Kategorien“."
    for e in vorgang.eintraege:
        if e.aktion == "geloescht" or (e.art, e.aktion) == ("reservierung", "angelegt"):
            continue
        objekt = namen.objekt(e)
        if objekt is None:
            return f"Das gibt es nicht mehr: {namen.name(e)}."
        jetzt = stand(objekt, e.art)
        if any(jetzt[f] != wert for f, wert in e.nachher.items()):
            return f"Seitdem noch einmal geändert: {namen.name(e)}."
        if e.aktion == "angelegt" and objekt.aufgerufen_am:
            return f"Schon auf einen Platz gerufen: {namen.name(e)}."
    return None


def _zeitpunkt(wert):
    return datetime.fromisoformat(wert) if wert else None


def _probe(werte):
    """Ein Spiel zum Ausprobieren, damit das Prüfen nichts verändert."""
    return SimpleNamespace(**werte)


def _trage_ein(spiel, werte):
    """Wie über das Formular, mit denselben Prüfungen; gibt die Fehlermeldung zurück."""
    saetze = [str(w) if (w := werte[f"satz{satz}score{seite}"]) is not None else ""
              for satz in (1, 2, 3) for seite in (1, 2)]
    return ergebnisse.apply_match_result(spiel, werte["result_type"] or "normal", *saetze)


def _baut_darauf_auf(spiel, zeile, entfaellt):
    """Ob die nächste Runde erst nach Protokollzeile `zeile` ausgelost, umgestellt oder gespielt wurde.

    Stand sie vorher schon, kennt sie den früheren Stand und das Zurücknehmen schadet ihr nicht.
    """
    nummern = [m.id for m in paarungstausch.folgerunde(spiel) if m not in entfaellt]
    spaeter = Aenderung.query.filter(Aenderung.art == ART[type(spiel)], Aenderung.objekt_id.in_(nummern),
                                     Aenderung.id > zeile)
    return any({"team1_id", "result_type"} & (z.nachher or {}).keys() for z in spaeter)


def _teilnehmer(spiel):
    """Wessen Spielzähler das Ergebnis verändert, siehe `ergebnisse.speichere_ergebnisse()`."""
    if isinstance(spiel, SwissMatch):
        return [spiel.team1, spiel.team2]
    if isinstance(spiel, FreizeitMatch):
        return [spiel.team1_player1, spiel.team1_player2, spiel.team2_player1, spiel.team2_player2]
    return []


class Ruecknahme:
    """Setzt `hindernis(...) is None` voraus. Ändert bis `speichere()` nichts."""

    def __init__(self, vorgang, namen):
        self.termine, self.seiten, self.ergebnisse, self.finals = {}, {}, {}, {}
        self.gesperrt, self.warnungen = [], []
        self.entfaellt = {namen.objekt(e): e for e in vorgang.eintraege if e.aktion == "angelegt" and e.art == "spiel"}
        self.legt_wieder_an = any(e.aktion == "geloescht" for e in vorgang.eintraege)
        self.reservierungen = [self._reservierung(e) for e in vorgang.eingeloest] if self.entfaellt else []
        self._zeilen = {}
        # Die nächste Runde ist mit dem Ergebnis umgestellt worden, siehe `planung/folgerunde.py`.
        mit_ergebnis = any("ergebnis" in e.gruppen() for e in vorgang.eintraege if e.aktion == "geaendert")
        for e in vorgang.eintraege:
            if e.aktion != "geaendert":
                continue
            objekt = namen.objekt(e)
            self._zeilen[objekt] = e.zeile
            for gruppe in e.gruppen():
                werte = {f: e.vorher[f] for f in GRUPPEN[e.art][gruppe]}
                if gruppe == "termin":
                    self.termine[objekt] = _zeitpunkt(werte["start_time"]), werte["court"]
                elif gruppe == "ergebnis":
                    self.ergebnisse[objekt] = werte
                elif gruppe == "finale":
                    self.finals[objekt] = _zeitpunkt(werte["finale_start"])
                else:
                    self._merke_seiten(objekt, werte, namen.name(e), mit_ergebnis)
        self._pruefe_ergebnisse()
        pruefungen = [*self._pruefe_termine(), *self._pruefe_seiten()] if not self.gesperrt else []
        for pruefung in pruefungen:
            self.gesperrt += pruefung.gesperrt
            self.warnungen += pruefung.warnungen
        self.kennung = hashlib.sha256(repr(
            (vorgang.kennung, [p.kennung for p in pruefungen], self.warnungen)).encode()).hexdigest()[:16]

    @staticmethod
    def _reservierung(eintrag):
        werte = dict(eintrag.vorher)
        termin = _zeitpunkt(werte.pop("start_time")), werte.pop("court")
        division = db.session.get(Division, eintrag.division_id)
        return KoSlot(division_id=division.id, division=division, **werte), termin

    def _merke_seiten(self, spiel, werte, name, mit_ergebnis):
        if isinstance(spiel, FreizeitMatch):
            wer = {f: nr and db.session.get(Player, nr) for f, nr in werte.items()}
            fehlt = any(nr and not wer[f] for f, nr in werte.items())
            seiten = ((wer["team1_player1_id"], wer["team1_player2_id"]),
                      (wer["team2_player1_id"], wer["team2_player2_id"]))
        else:
            seiten = tuple(nr and db.session.get(Team, nr) for nr in werte.values())
            fehlt = not all(seiten)
        if fehlt:
            self.gesperrt.append(f"Eines der früheren Teams gibt es nicht mehr: {name}.")
        elif isinstance(spiel, Match) and spiel.auf_platz():
            self.gesperrt.append(f"Schon auf einen Platz gerufen: {name}.")
        elif paarungstausch.runde(spiel) is None and not mit_ergebnis:
            self.gesperrt.append(f"Diese Paarung lässt sich nicht zurücktauschen: {name}.")
        else:
            self.seiten[spiel] = seiten

    def _pruefe_ergebnisse(self):
        for spiel, werte in self.ergebnisse.items():
            name = terminpruefung.bezeichnung(spiel)
            if _baut_darauf_auf(spiel, self._zeilen[spiel], {*self.entfaellt, *self.seiten}):
                rat = ("" if not isinstance(spiel, Match) or terminpruefung._ist_gruppenspiel(spiel) else
                       " Nimm zuerst das Ergebnis zurück, mit dem sie angelegt wurde.")
                self.gesperrt.append(f"Die nächste Runde baut schon darauf auf: {name}.{rat}")
            elif fehler := _trage_ein(_probe(werte), werte):
                self.gesperrt.append(f"{name}: {fehler}")

    def _pruefe_termine(self):
        # Hat das Spiel den reservierten Termin unverändert übernommen, ist er danach sicher frei.
        frei = {(m.division_id, m.round_label, m.start_time, m.court) for m in self.entfaellt}
        termine = self.termine | {slot: termin for slot, termin in self.reservierungen
                                  if (slot.division_id, slot.label, *termin) not in frei}
        if not termine:
            return []
        plan = terminpruefung.Plan()
        for spiel in self.entfaellt:
            plan.termine.pop(spiel, None)
        for spiel, seiten in self.seiten.items():
            plan.setze_spieler(spiel, paarungstausch.spieler_der_seiten(seiten))
        # Die Ankündigung geht mit zurück, eine Warnung davor wäre falsch.
        jetzt = {d: d.finale_start for d in self.finals}
        with db.session.no_autoflush:
            try:
                for division, beginn in self.finals.items():
                    division.finale_start = beginn
                return [plan.pruefe(termine)]
            finally:
                for division, beginn in jetzt.items():
                    division.finale_start = beginn

    def _pruefe_seiten(self):
        plan = terminpruefung.Plan()
        plan.termine |= {e: t for e, t in self.termine.items() if t[0]}
        runden = {}
        for spiel, seiten in self.seiten.items():
            schluessel = type(spiel), spiel.division_id, paarungstausch.runde(spiel)
            runden.setdefault(schluessel, {})[spiel] = seiten
        return [paarungstausch.Paarungen(plan, next(iter(neu))).pruefe(neu) for neu in runden.values()]

    def speichere(self):
        """Alles zusammen eintragen, ohne Commit."""
        for spiel in self.entfaellt:
            db.session.delete(spiel)
        for slot, (beginn, platz) in self.reservierungen:
            slot.start_time, slot.court = beginn, platz
            db.session.add(slot)
        for spiel, werte in self.ergebnisse.items():
            vorher = spiel.is_played
            _trage_ein(spiel, werte)
            ergebnisse.adjust_games_played(_teilnehmer(spiel), vorher, spiel.is_played)
        for eintrag, (beginn, platz) in self.termine.items():
            eintrag.start_time, eintrag.court = beginn, platz
        for spiel, seiten in self.seiten.items():
            paarungstausch.setze_seiten(spiel, seiten)
        for division, beginn in self.finals.items():
            division.finale_start = beginn
