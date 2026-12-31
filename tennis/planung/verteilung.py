"""Die Endrunde gleichmäßig über die Turniertage verteilen, damit auf der Anlage immer gespielt wird."""
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from tennis.division_utils import get_divisions
from tennis.extensions import db
from tennis.models import Division, KoSlot, Match
from tennis.planung import endrunde, finalschluss, vorgaben
from tennis.planung.spieltermine import _existing_bookings, spieler_ids, spielerkonflikte
from tennis.utils import GESCHLECHT_JE_DISZIPLIN
from tennis.wertung import phasen

#: So viel Zeit bleibt am letzten Tag nach den Finals für die Siegerehrung.
NACH_DEN_FINALS = timedelta(minutes=60)
TAKT = timedelta(minutes=15)

# Gewichte: Zuerst zählen die Einschränkungen, dann die gleichmäßige Belegung (Quadrat der Spiele je
# Uhrzeit), zuletzt Wünsche wie „Viertelfinale früh, Halbfinale am Nachmittag“.
EINSCHRAENKUNG, NEBEN_FINALE, GETRENNTES_HALBFINALE, NICHT_AM_FINALTAG = 60, 40, 4, 3
GETRENNTE_RUNDE, VERTAUSCHTE_TROSTRUNDE = 1.5, 1
ZWISCHENZEIT = 5
REIHENFOLGE, WARTEZEIT, KATEGORIE_GEHAEUFT = 0.5, 0.3, 0.15


@dataclass(eq=False)
class _Spiel:
    division_id: int
    label: str
    round_no: int
    eintrag: dict = None            # Runde aus dem Tableau, wird zur Reservierung
    match: Match = None             # schon ausgelostes Spiel
    vorher: list = field(default_factory=list)
    danach: list = field(default_factory=list)
    spieler: frozenset = frozenset()
    #: Uhrzeiten, die infrage kommen, mit ihrem Abzug
    zeiten: dict = field(default_factory=dict)

    @property
    def trost(self):
        return self.eintrag is None

    @property
    def spaetere_runde(self):
        """Trostrunde, deren Teams erst aus der vorigen folgen: hält nur die Zeit frei."""
        return self.trost and self.match is None


def _geschlecht(division):
    bekannt = GESCHLECHT_JE_DISZIPLIN.get(division.discipline or "")
    if bekannt:
        return bekannt
    text = f"{division.discipline or ''} {division.name}".lower()
    if "mixed" in text:
        return None
    return "Frau" if "damen" in text else "Mann" if "herren" in text else None


def finalzeiten(divisionen, start_dt, dauer_min, anzahl_plaetze):
    """{division_id: Beginn des Finales}: der angekündigte Termin, sonst ein Vorschlag.

    Vorgeschlagen wird das Ende des letzten Turniertags, erst die Damen, dann die Herren, damit
    möglichst viele zusehen können.
    """
    zeiten = {d.id: d.finale_start for d in divisionen if d.finale_start}
    gruppen = {}
    for d in divisionen:
        gruppen.setdefault(_geschlecht(d), []).append(d)
    bloecke = []
    for geschlecht in ("Frau", None, "Mann"):
        offen = [d for d in gruppen.get(geschlecht, []) if d.id not in zeiten]
        angekuendigt = {zeiten[d.id] for d in gruppen.get(geschlecht, []) if d.id in zeiten}
        if len(angekuendigt) == 1 and len(gruppen[geschlecht]) <= anzahl_plaetze:
            zeiten.update({d.id: next(iter(angekuendigt)) for d in offen})
        else:
            bloecke += [offen[i:i + anzahl_plaetze] for i in range(0, len(offen), anzahl_plaetze)]

    dauer = timedelta(minutes=dauer_min)
    tag = max(vorgaben.get_tournament_ende() or start_dt.date(), start_dt.date())
    fenster = vorgaben.get_tournament_day_window(datetime.combine(tag, time(12, 0)))
    ende = fenster[1] if fenster else datetime.combine(tag, time(18, 0))
    letzter = ende - NACH_DEN_FINALS - dauer
    letzter -= timedelta(minutes=letzter.minute % 15)
    for i, block in enumerate(reversed(bloecke)):
        zeiten.update({d.id: letzter - i * dauer for d in block})
    return zeiten


def _raster(start_dt, letzter_tag, schritt, dauer):
    zeiten, tag = [], start_dt.date()
    while tag <= letzter_tag:
        fenster = vorgaben.get_tournament_day_window(datetime.combine(tag, time(12, 0)))
        von, bis = fenster or (datetime.combine(tag, time(9, 0)), datetime.combine(tag, time(20, 0)))
        zeit = max(von, start_dt)
        while zeit + dauer <= bis:
            zeiten.append(zeit)
            zeit += schritt
        tag += timedelta(days=1)
    return zeiten


class Verteilung:
    """Spiele der Endrunde und ihre Uhrzeiten; `loese()` rechnet, `speichere()` setzt die Termine."""

    def __init__(self, division_ids, start_dt, dauer_min, plaetze, pause_min=0, mit_platzierung=False):
        self.plaetze, self.dauer_min = plaetze, dauer_min
        self.dauer = timedelta(minutes=dauer_min)
        self.schritt = self.dauer + timedelta(minutes=pause_min)
        self.start = start_dt
        self.uebersprungen, self.ohne_termin = [], []
        self.spiele, self.zeit = [], {}

        tableaus, mit_endrunde = {}, []
        for d in get_divisions():
            try:
                plan = endrunde._ko_plan_oder_fehler(d, mit_platzierung)
            except ValueError:
                if d.id in division_ids:
                    self.uebersprungen.append(d.name)
                continue
            mit_endrunde.append(d)
            if d.id in division_ids:
                tableaus[d] = plan
        if not tableaus:
            raise ValueError("Für keine Kategorie lässt sich ein KO-Tableau ableiten – dafür braucht jede "
                             "zwei, drei, vier oder acht Gruppen und genug Teams je Gruppe." + endrunde.gruende(division_ids))
        # Alle Kategorien mitzählen, sonst lägen die Finals beim Start je Kategorie alle auf derselben Zeit.
        self.finale = finalzeiten(mit_endrunde, start_dt, dauer_min, len(plaetze))
        for d, plan in tableaus.items():
            self._lade(d, plan)
        self._lade_belegung()
        self._bestimme_zeiten()

    # --- Aufbau ------------------------------------------------------------------------------------

    def _lade(self, division, plan):
        eigene = [m for m in Match.query.filter(Match.division_id == division.id).order_by(Match.round_no, Match.id)
                  if m.is_ko or m.round_no >= phasen.NACH_GRUPPENPHASE_AB]
        je_label = {m.round_label: m for m in eigene if m.is_ko}
        runden = {}
        for eintrag in plan:
            match = je_label.get(eintrag["label"])
            runden[eintrag["label"]] = _Spiel(
                division.id, eintrag["label"], eintrag["round_no"], eintrag=eintrag, match=match,
                spieler=frozenset(spieler_ids(match)) if match else frozenset())
        for spiel in runden.values():
            for hinweis in (spiel.eintrag["team1_hint"], spiel.eintrag["team2_hint"]):
                treffer = re.match(r"(?:Sieger|Verlierer) (.+)$", hinweis or "")
                vorher = treffer and runden.get(treffer.group(1))
                if vorher and vorher not in spiel.vorher:
                    spiel.vorher.append(vorher)
                    vorher.danach.append(spiel)
        self.spiele += runden.values()
        self.spiele += [_Spiel(division.id, m.round_label, m.round_no, match=m, spieler=frozenset(spieler_ids(m)))
                        for m in eigene if not m.is_ko and not m.is_completed]
        self._lade_spaetere_trostrunden(division, [s for s in self.spiele if s.division_id == division.id
                                                   and s.trost and s.round_no == 201])

    def _lade_spaetere_trostrunden(self, division, runde):
        # Alle spielen weiter, bis jeder Platz ausgespielt ist, siehe `ko._naechste_trostrunde()`.
        feld = phasen.trost_feldgroesse(division.id) if runde else 0
        while feld > 1 and feld % 2 == 0:
            nr = runde[0].round_no + 1
            naechste = [_Spiel(division.id, f"Trostrunde, Runde {nr - 200}", nr, vorher=list(runde)) for _ in runde]
            for s in runde:
                s.danach += naechste
            self.spiele += naechste
            runde, feld = naechste, feld // 2

    def _lade_belegung(self):
        eigene = [s.match for s in self.spiele if s.match]
        divisionen = {s.division_id for s in self.spiele}
        KoSlot.query.filter(KoSlot.division_id.in_(divisionen)).delete()
        db.session.flush()
        self.fremd = _existing_bookings(self.dauer_min, eigene)

    def _ist_finale(self, spiel):
        return not spiel.trost and spiel.label == "Finale"

    def _bestimme_zeiten(self):
        """Je Spiel die möglichen Uhrzeiten: Finals fest, Halbfinals am Tag davor, der Rest frei."""
        letzter_tag = max(self.finale[s.division_id].date() for s in self.spiele)
        self.raster = _raster(self.start, letzter_tag, self.schritt, self.dauer)
        finals = sorted({self.finale[s.division_id] for s in self.spiele if self._ist_finale(s)})
        # Während der Finals und danach wird nur gespielt, wenn es sonst nicht aufgeht.
        neben_finale = {t for t in self.raster if any(f.date() == t.date() and t + self.dauer > f for f in finals)}
        self.je_tag = {}
        for t in self.raster:
            self.je_tag.setdefault(t.date(), []).append(t)
        fremde_finals = [t for did, t in finalschluss.finaltermine().items()
                         if did not in {s.division_id for s in self.spiele}]
        self.schluss = max(finals + fremde_finals)
        gruppenende = self._ende_der_gruppenphase()
        self._gleichzeitig = {}

        for s in self.spiele:
            finale = self.finale[s.division_id]
            if self._ist_finale(s):
                s.zeiten = {finale: 0}
                continue
            halbfinale = not s.trost and s.round_no == 101
            if not s.trost:
                self._gleichzeitig.setdefault((s.division_id, re.sub(r"\s*\d+$", "", s.label)), []).append(s)
            tage = [t for t in self.je_tag if t < finale.date()]
            for t in self.raster:
                if t > self.schluss:
                    continue
                if s.trost and t < gruppenende.get(s.division_id, t):
                    continue
                if halbfinale and (t.date() != tage[-1] if tage else t.date() != finale.date()):
                    continue
                abzug = NEBEN_FINALE if t in neben_finale else 0
                if s.spieler and spielerkonflikte(s.spieler, t, self.dauer_min, []):
                    if s.trost:
                        continue
                    abzug += EINSCHRAENKUNG
                if any(s.spieler & pids and b < t + self.dauer and t < e for b, e, _platz, pids in self.fremd):
                    continue
                s.zeiten[t] = abzug + self._wunsch(s, t, halbfinale, finale)
        self._grenzen()
        for s in self.spiele:
            brauchbar = [k for t, k in s.zeiten.items() if self._frueheste[s] <= t <= self._spaeteste[s]]
            if s.spieler and s.zeiten and min(brauchbar, default=EINSCHRAENKUNG) >= EINSCHRAENKUNG:
                self._zeiten_im_viertelstundentakt(s)

    def _zeiten_im_viertelstundentakt(self, s):
        """Kann zu keiner Uhrzeit des Rasters jemand, kommen auch die Zeiten dazwischen infrage."""
        for tag in {t.date() for t in s.zeiten}:
            erste = self.je_tag[tag][0]
            fenster = vorgaben.get_tournament_day_window(erste)
            letzte = fenster[1] - self.dauer if fenster else self.je_tag[tag][-1]
            for i in range(int((letzte - erste) / TAKT) + 1):
                t = erste + i * TAKT
                if t in s.zeiten or t > self.schluss or spielerkonflikte(s.spieler, t, self.dauer_min, []) or any(
                        s.spieler & pids and b < t + self.dauer and t < e for b, e, _platz, pids in self.fremd):
                    continue
                s.zeiten[t] = ZWISCHENZEIT
                for n in s.danach:
                    danach = t + self.schritt
                    if danach <= letzte and any(z.date() == tag for z in n.zeiten) and not (
                            n.spieler and spielerkonflikte(n.spieler, danach, self.dauer_min, [])):
                        n.zeiten.setdefault(danach, ZWISCHENZEIT)

    def _ende_der_gruppenphase(self):
        letzte = {}
        for m in Match.query.filter(phasen.gruppenphase_filter(), Match.start_time.isnot(None)):
            letzte[m.division_id] = max(letzte.get(m.division_id, m.start_time), m.start_time)
        return {did: beginn + self.schritt for did, beginn in letzte.items()}

    def _wunsch(self, s, t, halbfinale, finale):
        am_tag = self.je_tag[t.date()]
        if halbfinale:
            return REIHENFOLGE * abs(am_tag.index(t) - max(len(am_tag) - 2, 0))
        if s.label == "Spiel um Platz 3" and not s.trost:
            return 0 if t.date() == finale.date() else NICHT_AM_FINALTAG
        if s.round_no in (99, 100) or s.round_no == 201:
            # Danach kommen noch Runden, deshalb früh.
            return REIHENFOLGE * self.raster.index(t)
        return 0

    # --- Rechnen -----------------------------------------------------------------------------------

    def _frei(self, t):
        return (len(self.plaetze) - len({p for b, e, p, _ids in self.fremd if b < t + self.dauer and t < e and p})
                - sum(abs(z - t) < self.dauer for z in self.zeit.values()))

    def _erlaubt(self, s, t):
        """Passt `s` um `t` zu Plätzen, Reihenfolge und Mitspielern? `s` selbst hat dabei keinen Termin."""
        z = self.zeit
        return (self._frei(t) > 0
                and all(v not in z or z[v] + self.schritt <= t for v in s.vorher)
                and all(n not in z or t + self.schritt <= z[n] for n in s.danach)
                and not (s.spieler and any(abs(z[a] - t) < self.schritt and a.spieler & s.spieler
                                           for a in self._mitspieler[s] if a in z)))

    def _kosten(self):
        kosten = sum(s.zeiten[t] for s, t in self.zeit.items())
        belegt = Counter(self.zeit.values())
        kosten += sum((n + self._grundlast.get(t, 0)) ** 2 for t, n in belegt.items())
        kosten += KATEGORIE_GEHAEUFT * sum(
            n * n for n in Counter((s.division_id, t) for s, t in self.zeit.items()).values())
        for (_did, runde), spiele in self._gleichzeitig.items():
            getrennt = GETRENNTES_HALBFINALE if "HF" in runde or runde == "Halbfinale" else GETRENNTE_RUNDE
            kosten += getrennt * max(0, len({self.zeit[s] for s in spiele if s in self.zeit}) - 1)
        kosten += VERTAUSCHTE_TROSTRUNDE * sum(
            self.zeit[a] > self.zeit[b] for a, b in self._trostfolge if a in self.zeit and b in self.zeit)
        ohne_abzug = 2 * self.schritt
        for s, t in self.zeit.items():
            for v in s.vorher:
                davor = self.zeit.get(v)
                if davor and t - davor > ohne_abzug and davor.date() == t.date():
                    kosten += WARTEZEIT * ((t - davor) / self.schritt - 2) ** 2
        return kosten

    def _einsetzen(self, s):
        """`s` auf die günstigste erlaubte Uhrzeit legen. Gibt False zurück, wenn es keine gibt."""
        moeglich = []
        for t in s.zeiten:
            if self._frueheste[s] <= t <= self._spaeteste[s] and self._erlaubt(s, t):
                self.zeit[s] = t
                moeglich.append((self._kosten(), t))
                del self.zeit[s]
        if moeglich:
            self.zeit[s] = min(moeglich)[1]
        return bool(moeglich)

    def _grenzen(self):
        """Früheste und späteste Uhrzeit je Spiel, damit davor und danach alle Runden Platz haben."""
        self._frueheste, self._spaeteste = {}, {}

        def frueheste(s):
            if s not in self._frueheste:
                ab = max((frueheste(v) + self.schritt for v in s.vorher), default=self.start)
                self._frueheste[s] = min((t for t in s.zeiten if t >= ab), default=datetime.max - self.schritt)
            return self._frueheste[s]

        def spaeteste(s):
            if s not in self._spaeteste:
                bis = min((spaeteste(n) - self.schritt for n in s.danach), default=datetime.max)
                self._spaeteste[s] = max((t for t in s.zeiten if t <= bis), default=datetime.min + self.schritt)
            return self._spaeteste[s]

        for s in self.spiele:
            frueheste(s), spaeteste(s)

    def loese(self):
        self._grenzen()
        self._mitspieler = {s: [a for a in self.spiele if a is not s and a.spieler & s.spieler] for s in self.spiele}
        self._grundlast = {t: sum(b < t + self.dauer and t < e for b, e, _p, _ids in self.fremd) for t in self.raster}

        trost = [s for s in self.spiele if s.trost]
        self._trostfolge = [(a, b) for a in trost for b in trost
                            if a not in b.vorher
                            and (a.division_id, a.round_no // 10) == (b.division_id, b.round_no // 10)
                            and a.round_no < b.round_no]

        def tiefe(s):
            return 1 + max((tiefe(n) for n in s.danach), default=0)

        # Finals zuerst, danach was am wenigsten Spielraum hat.
        reihenfolge = sorted(self.spiele, key=lambda s: (
            not self._ist_finale(s), s.trost, -tiefe(s), len(s.zeiten), s.round_no, s.division_id, s.label or ""))
        for s in reihenfolge:
            if self._einsetzen(s):
                continue
            if not s.trost:
                raise ValueError(
                    f"„{phasen.ko_anzeige_name(s.round_no, s.label)}“ "
                    f"({db.session.get(Division, s.division_id).name}) passt nicht mehr vor das Finale um "
                    f"{self.finale[s.division_id]:%d.%m. %H:%M}. Bitte früher beginnen, das Finale später ansetzen "
                    f"oder „Gleichmäßig verteilen“ ausschalten.")
            if s.match:
                self.ohne_termin.append(s)
        self._verbessere()
        return self

    def _verbessere(self, durchgaenge=40):
        beweglich = [s for s in self.spiele if s in self.zeit and len(s.zeiten) > 1]
        paare = [p for p in self._gleichzeitig.values() if len(p) > 1 and all(s in self.zeit for s in p)]
        for _ in range(durchgaenge):
            vorher = self._kosten()
            for s in beweglich:
                self._versuche([s], [[t] for t in s.zeiten])
            for paar in paare:
                self._versuche(paar, [[t] * len(paar) for t in paar[0].zeiten if all(t in s.zeiten for s in paar)])
            for i, a in enumerate(beweglich):
                for b in beweglich[i + 1:]:
                    if a.spaetere_runde and b.spaetere_runde and (a.division_id, a.label) == (b.division_id, b.label):
                        continue  # noch ohne Teams, also austauschbar
                    ta, tb = self.zeit[a], self.zeit[b]
                    if ta != tb and tb in a.zeiten and ta in b.zeiten:
                        self._versuche([a, b], [[tb, ta]])
            if self._kosten() >= vorher - 1e-9:
                break

    def _versuche(self, spiele, vorschlaege):
        bisher = [self.zeit[s] for s in spiele]
        beste, bestes = self._kosten(), bisher
        for zeiten in vorschlaege:
            for s in spiele:
                self.zeit.pop(s, None)
            for s, t in zip(spiele, zeiten):
                if not self._erlaubt(s, t):
                    break
                self.zeit[s] = t
            else:
                kosten = self._kosten()
                if kosten < beste - 1e-9:
                    beste, bestes = kosten, zeiten
        self.zeit.update(zip(spiele, bestes))

    # --- Ergebnis ----------------------------------------------------------------------------------

    def speichere(self):
        """Termine setzen, ohne Commit. Gibt die angelegten Reservierungen zurück."""
        belegt = [(b, e, p) for b, e, p, _ids in self.fremd]
        slots = []
        for s, t in sorted(self.zeit.items(), key=lambda e: (not self._ist_finale(e[0]), e[1], e[0].trost,
                                                             e[0].round_no, e[0].division_id, e[0].label or "")):
            besetzt = {p for b, e, p in belegt if b < t + self.dauer and t < e}
            platz = next(p for p in self.plaetze if p not in besetzt)
            belegt.append((t, t + self.dauer, platz))
            if s.spaetere_runde:
                continue
            if s.trost:
                s.match.start_time, s.match.court = t, platz
            else:
                slots.append(KoSlot(division_id=s.division_id, round_no=s.round_no, label=s.label, start_time=t,
                                    court=platz, team1_hint=s.eintrag["team1_hint"],
                                    team2_hint=s.eintrag["team2_hint"]))
        db.session.add_all(slots)
        db.session.flush()
        return slots

    @property
    def trost_mit_termin(self):
        return sum(s.trost and not s.spaetere_runde for s in self.zeit)

    @property
    def freigehalten(self):
        """[(beginn, name, kategorie)] der Trostrunden, die erst nach der vorigen ausgelost werden."""
        return [(t, s.label, db.session.get(Division, s.division_id).name)
                for s, t in self.zeit.items() if s.spaetere_runde]
