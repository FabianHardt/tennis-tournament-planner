"""Ändert sich in der Endrunde oder Trostrunde ein Sieger, passt die schon angelegte nächste Runde nicht mehr."""
import hashlib

from tennis.extensions import db
from tennis.models import KoSlot, Match
from tennis.planung import paarungstausch, terminpruefung
from tennis.wertung import ergebnisse, phasen

#: Wohin die Sieger einer Runde kommen; die Verlierer spielen in den übrigen Spielen der nächsten.
_SIEGER_NACH = {99: (100,), 100: (101,), 101: (102,), 106: (104,), 108: (112, 113), 112: (114,), 116: (118,)}


def _entschieden(spiel):
    """(Sieger, Verlierer) oder None."""
    return ergebnisse.match_winner_loser(spiel, ergebnisse.spielformat(spiel, spiel.division))


def merke_sieger(spiele):
    """Vor dem Eintragen aufrufen, das Ergebnis geht danach an `Korrektur`."""
    return {m: _entschieden(m) for m in spiele}


def _sieger_ziele(spiel, danach):
    """Die Spiele aus `danach`, in denen die Sieger der Runde stehen."""
    if spiel.is_ko:
        return [m for m in danach if m.round_no in _SIEGER_NACH[paarungstausch.runde(spiel)]]
    _position, beginn, groesse = phasen.trost_feld(spiel)
    return sorted(danach, key=lambda m: m.id)[beginn:beginn + groesse // 2]


class Korrektur:
    """Was die eingetragenen, noch nicht gespeicherten Ergebnisse an der nächsten Runde ändern.

    Der Sieger rückt an die Stelle des bisherigen und umgekehrt. Steht kein Sieger mehr fest,
    entfallen die Spiele und ihre Termine werden wieder reserviert.
    """

    def __init__(self, vorher):
        self._vorher = vorher
        #: [(Spiel, bisheriger Sieger, neuer Sieger)], nur wenn das die nächste Runde betrifft
        self.sieger, self.entfaellt, self.unklar = [], [], []
        self._seiten = {}
        for spiel, alt in vorher.items():
            neu = _entschieden(spiel)
            if neu == alt or not (danach := paarungstausch.folgerunde(spiel)):
                continue
            if neu is None:
                self.entfaellt += [m for m in danach if m not in self.entfaellt]
            elif not self._tausche(spiel, neu, danach):
                continue
            self.sieger.append((spiel, alt and alt[0], neu and neu[0]))
        self.paarungen = {m: s for m, s in self._seiten.items()
                          if m not in self.entfaellt and s != paarungstausch.seiten(m)}
        self.gesperrt = [satz for m in (*self.paarungen, *self.entfaellt) if (satz := self._sperre(m))]
        self.warnungen = [] if self.gesperrt else self._pruefe_termine()
        self.kennung = hashlib.sha256(repr((
            [(m.id, w and w.id) for m, _alt, w in self.sieger],
            [(m.id, m.team1_id, m.team2_id, s[0].id, s[1].id, m.start_time, m.court)
             for m, s in self.paarungen.items()],
            [(m.id, m.start_time, m.court) for m in self.entfaellt],
            self.warnungen, self.unklar)).encode()).hexdigest()[:16]

    @property
    def noetig(self):
        return bool(self.sieger)

    def _tausche(self, spiel, neu, danach):
        """Ob sich dadurch etwas ändert."""
        sieger, verlierer = neu
        im_ziel = {t for m in _sieger_ziele(spiel, danach)
                   for t in self._seiten.get(m, paarungstausch.seiten(m))}
        if sieger in im_ziel:
            return False
        if verlierer not in im_ziel:
            self.unklar.append(f"In der nächsten Runde steht weder {sieger.name} noch {verlierer.name}. "
                               "Bitte prüfe dort die Paarungen.")
            return True
        gegen = {sieger: verlierer, verlierer: sieger}
        for m in danach:
            alt = self._seiten.get(m, paarungstausch.seiten(m))
            self._seiten[m] = tuple(gegen.get(t, t) for t in alt)
        return True

    @staticmethod
    def _sperre(spiel):
        name = terminpruefung.bezeichnung(spiel)
        if spiel.is_completed:
            return f"{name} hat schon ein Ergebnis. Entferne zuerst dieses Ergebnis."
        if spiel.auf_platz():
            return f"{name} ist auf {spiel.aufruf_platz} gerufen. Nimm zuerst den Aufruf zurück."
        return None

    def _pruefe_termine(self):
        """Die Paarung steht durch das Ergebnis fest, deshalb sperrt hier kein Termin."""
        if not self.paarungen:
            return []
        plan = terminpruefung.Plan()
        for m in self.entfaellt:
            plan.termine.pop(m, None)
        pruefung = paarungstausch.Paarungen(plan, next(iter(self.paarungen))).pruefe(
            self.paarungen, wiedersehen=False)
        return [*pruefung.gesperrt, *pruefung.warnungen]

    def _hinweis(self, folgespiel, seite):
        """Der Platzhalter, wie ihn die Reservierung vor der Auslosung hatte."""
        team = paarungstausch.seiten(folgespiel)[seite]
        for m in Match.query.filter_by(division_id=folgespiel.division_id, is_ko=folgespiel.is_ko).order_by(Match.id):
            stand = self._vorher.get(m) or _entschieden(m)
            if stand and team in stand and folgespiel in paarungstausch.folgerunde(m):
                return f"{'Sieger' if team == stand[0] else 'Verlierer'} {m.round_label}"
        freilose = phasen.freilose(folgespiel.division_id)
        return dict(zip(freilose, phasen.freilos_hinweise(folgespiel.division_id))).get(team, "")

    def speichere(self):
        """Ohne Commit; gibt den Zusatz für die Erfolgsmeldung zurück."""
        reservierungen = [
            KoSlot(division_id=m.division_id, round_no=m.round_no, label=m.round_label, start_time=m.start_time,
                   court=m.court, team1_hint=self._hinweis(m, 0), team2_hint=self._hinweis(m, 1))
            for m in self.entfaellt if m.start_time and m.round_label]
        for m, seiten in self.paarungen.items():
            paarungstausch.setze_seiten(m, seiten)
        for m in self.entfaellt:
            db.session.delete(m)
        db.session.add_all(reservierungen)
        meldung = " Die nächste Runde ist angepasst." if self.paarungen else ""
        if self.entfaellt:
            meldung += " Die nächste Runde entfällt, bis alle Sieger feststehen."
        return meldung
