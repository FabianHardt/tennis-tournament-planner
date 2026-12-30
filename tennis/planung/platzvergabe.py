"""Freie Plätze am Turniertag: was gerade läuft und welches Spiel als Nächstes passt.

Vergeben wird immer von Hand (`routes/platzvergabe.py`), hier stehen nur Vorschläge und Regeln.
"""
from datetime import datetime, timedelta

from tennis.models import FreizeitMatch, KoSlot, Match, Player, SwissMatch
from tennis.planung import finalschluss, terminpruefung, vorgaben
from tennis.planung.spieltermine import spieler_ids

#: So früh vor der angekündigten Uhrzeit darf ein Finale vorgeschlagen werden.
VORLAUF_FINALE = timedelta(minutes=10)


def gleicher_platz(a, b):
    return terminpruefung._platz(a) == terminpruefung._platz(b)


class Vergabe:
    """Der Stand auf den Plätzen. Gilt wie der `Plan` nur für eine Anfrage."""

    def __init__(self, jetzt=None):
        self.jetzt = jetzt or datetime.now()
        self.plan = terminpruefung.Plan()
        offen = [m for m in self.plan.offen if not isinstance(m, KoSlot)]
        self.auf_platz = [m for m in offen if m.auf_platz(self.jetzt)]
        self.wartend = sorted((m for m in offen if m not in self.auf_platz), key=self._reihenfolge)
        self.pause = timedelta(minutes=vorgaben.get_planungs_parameter()[2])
        self._im_einsatz = {pid: m for m in self.auf_platz for pid in self.plan.spieler(m)}
        self._spielende = self._letzte_einsaetze()
        self._namen = {}

    @staticmethod
    def _reihenfolge(m):
        return (m.start_time is None, m.start_time or datetime.max, terminpruefung._platz(m.court), m.id)

    def _letzte_einsaetze(self):
        """{Spieler: wann sein letztes Spiel von heute zu Ende war}, soweit die Pause noch läuft."""
        ende = {}
        for modell in (Match, SwissMatch, FreizeitMatch):
            for m in modell.query.filter(modell.result_entered_at > self.jetzt - self.pause):
                # Kampflos hat niemand gespielt, und Ergebnisse von gestern werden oft erst heute eingetragen.
                beginn = m.aufgerufen_am or m.start_time
                if (not m.is_completed or (m.result_type or "").startswith("walkover")
                        or not beginn or beginn.date() != self.jetzt.date()):
                    continue
                for pid in spieler_ids(m):
                    ende[pid] = max(ende.get(pid, datetime.min), m.result_entered_at)
        return ende

    def plaetze(self):
        """[(platz, spiel oder None)], die aus der Konfiguration zuerst."""
        namen = vorgaben.turnier_plaetze()
        for m in self.auf_platz:
            if not any(gleicher_platz(m.aufruf_platz, n) for n in namen):
                namen.append(m.aufruf_platz)
        return [(n, self.spiel_auf(n)) for n in namen]

    def spiel_auf(self, platz):
        return next((m for m in self.auf_platz if gleicher_platz(m.aufruf_platz, platz)), None)

    def _spielernamen(self, ids):
        fehlend = set(ids) - self._namen.keys()
        if fehlend:
            self._namen.update({p.id: p.name for p in Player.query.filter(Player.id.in_(fehlend))})
        *vorn, letzter = [self._namen[pid] for pid in sorted(ids)]
        return f"{', '.join(vorn)} und {letzter}" if vorn else letzter

    def im_einsatz(self, spiel):
        """Warum das Spiel gerade gar nicht geht, sonst None."""
        wer = self.plan.spieler(spiel) & self._im_einsatz.keys()
        if not wer:
            return None
        platz = self._im_einsatz[min(wer)].aufruf_platz
        return f"{self._spielernamen(wer)} {'spielen' if len(wer) > 1 else 'spielt'} noch auf {platz}."

    def hinweise(self, spiel):
        """Was gegen das Spiel spricht. Die Turnierleitung darf sich darüber hinwegsetzen."""
        spieler = self.plan.spieler(spiel)
        saetze = list(self.plan.nicht_verfuegbar(spieler, self.jetzt))
        pausierend = spieler & self._spielende.keys()
        if pausierend:
            bis = max(self._spielende[pid] for pid in pausierend) + self.pause
            saetze.append(f"{self._spielernamen(pausierend)} "
                          f"{'haben' if len(pausierend) > 1 else 'hat'} noch Pause bis {bis:%H:%M} Uhr.")
        finale = self._angekuendigt(spiel)
        if finale and self.jetzt < finale - VORLAUF_FINALE:
            saetze.append(f"Das Finale ist für {finale:%d.%m., %H:%M} Uhr angekündigt.")
        return saetze

    @staticmethod
    def _angekuendigt(spiel):
        return spiel.division.finale_start if finalschluss.ist_finale(spiel) and spiel.division else None

    def heute(self):
        return [m for m in self.wartend if m.start_time and m.start_time.date() == self.jetzt.date()]

    def vorschlaege(self):
        """{platz: spiel} für die freien Plätze, nach geplanter Reihenfolge.

        Ein Spiel behält seinen geplanten Platz, wenn der frei ist. Niemand steht in zwei Vorschlägen.
        """
        frei = [platz for platz, spiel in self.plaetze() if spiel is None]
        gefunden, vergeben = {}, set()
        for m in self.heute():
            if not frei:
                break
            spieler = self.plan.spieler(m)
            if spieler & vergeben or self.im_einsatz(m) or self.hinweise(m):
                continue
            platz = next((p for p in frei if gleicher_platz(p, m.court)), frei[0])
            frei.remove(platz)
            gefunden[platz] = m
            vergeben |= spieler
        return gefunden
