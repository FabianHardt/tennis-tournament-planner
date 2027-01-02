"""Termine für KO- und Platzierungsrunden, auch als Reservierung vor der Auslosung."""
from collections import Counter
from datetime import datetime, timedelta

from tennis.division_utils import get_divisions
from tennis.extensions import db
from tennis.models import Division, KoSlot, Match
from tennis.planung import finalschluss
from tennis.planung.spieltermine import (
    _existing_bookings,
    _plan_matches_with_constraints,
    _verschraenkt,
    spieler_ids,
    spielerkonflikte,
)
from tennis.planung.vorgaben import (
    _im_zeitfenster,
    get_finale_zeiten,
    get_planungs_parameter,
    get_tournament_day_window,
)
from tennis.wertung import phasen
from tennis.wertung.phasen import gruppenphase_filter, NACH_GRUPPENPHASE_AB


def plan_ko_matches_with_constraints(division_id, start_dt, duration_min, courts, max_days=30):
    """
    Wie plan_schedule_with_constraints, aber für die KO-Spiele einer Division, die noch
    keinen Termin haben. Bereits verplante KO-Spiele bleiben unangetastet.
    """
    matches = Match.query.filter(
        Match.is_ko.is_(True),
        Match.division_id == division_id,
        Match.start_time.is_(None),
    ).order_by(Match.round_no, Match.id).all()
    return _plan_matches_with_constraints(matches, start_dt, duration_min, courts, max_days)


def tausche_termine(spieler, minuten):
    """Termine so tauschen, dass alle können. `spieler` ist {spiel: Spieler-IDs}.

    Kann jemand nicht, tauscht das Spiel mit einem anderen aus `spieler` derselben Runde, sofern
    danach beide passen. Setzt nichts; gibt ({spiel: (beginn, platz)}, [(spiel, konflikte)]) zurück.
    """
    spiele = list(spieler)
    termine = {m: (m.start_time, m.court) for m in spiele}
    fremde = [(beginn, pids) for beginn, _ende, _platz, pids in _existing_bookings(minuten, spiele)]

    def konflikte(m):
        andere = fremde + [(termine[n][0], spieler[n]) for n in spiele if n is not m and termine[n][0]]
        return spielerkonflikte(spieler[m], termine[m][0], minuten, andere)

    for m in spiele:
        if not konflikte(m):
            continue
        for n in spiele:
            if n is m or n.round_no != m.round_no or not termine[n][0]:
                continue
            termine[m], termine[n] = termine[n], termine[m]
            if not konflikte(m) and not konflikte(n):
                break
            termine[m], termine[n] = termine[n], termine[m]
    return termine, [(m, k) for m in spiele if (k := konflikte(m))]


def _ausweichtermin(match, fruehestens, minuten, pause_min, courts):
    """Nächstgelegener freier Termin am selben Tag vor der Folgerunde, an dem alle können, sonst None."""
    division = match.division
    if division and division.finale_start and match.round_no in (101, 102, 103):
        return None  # Halbfinale und Finale sind angekündigt
    dauer = timedelta(minutes=minuten)
    fenster = get_tournament_day_window(match.start_time)
    ende = fenster[1] if fenster else datetime.combine(match.start_time.date(), datetime.max.time())
    # Eine Reservierung, die noch auf ihre Teams wartet, ist eine spätere Runde.
    folgende = [s.start_time for s in KoSlot.query.filter(
        KoSlot.division_id == match.division_id, KoSlot.start_time > match.start_time)
        if (s.round_no < NACH_GRUPPENPHASE_AB) == match.is_ko]
    if folgende:
        ende = min(ende, min(folgende) - timedelta(minutes=pause_min))
    ab, bis = finalschluss.grenzen(match)
    fruehestens = max(fruehestens, ab or fruehestens)
    ende = min(ende, bis + dauer) if bis else ende
    belegung = _existing_bookings(minuten, [match])
    andere = [(beginn, pids) for beginn, _e, _p, pids in belegung]
    spieler = set(spieler_ids(match))
    zeiten, zeit = [], fruehestens
    while zeit + dauer <= ende:
        zeiten.append(zeit)
        zeit += timedelta(minutes=15)
    for zeit in sorted(zeiten, key=lambda z: abs(z - match.start_time)):
        if spielerkonflikte(spieler, zeit, minuten, andere):
            continue
        for court in dict.fromkeys([match.court, *courts]):
            if court and _platz_frei(zeit, minuten, court, belegung, []):
                return zeit, court
    return None


def _beachte_einschraenkungen(spiele, minuten, pause_min, courts):
    """Reservierungen entstehen, bevor die Teams feststehen; jetzt zählt, wer wann kann."""
    termine, offen = tausche_termine({m: set(spieler_ids(m)) for m in spiele}, minuten)
    for m, (beginn, court) in termine.items():
        m.start_time, m.court = beginn, court
    for m, _konflikte in offen:
        fruehestens = min(n.start_time for n in spiele
                          if n.round_no == m.round_no and n.start_time.date() == m.start_time.date())
        neu = _ausweichtermin(m, fruehestens, minuten, pause_min, courts)
        if neu:
            m.start_time, m.court = neu


def terminkonflikte(division_ids, minuten=None):
    """Offene Spiele der Endrunde, zu deren Termin jemand nicht kann: [(spiel, konflikte)]."""
    minuten = minuten or get_planungs_parameter()[1]
    spiele = [m for m in Match.query.filter(
        db.or_(Match.is_ko.is_(True), Match.round_no >= NACH_GRUPPENPHASE_AB),
        Match.division_id.in_(division_ids), Match.start_time.isnot(None),
    ).order_by(Match.start_time, Match.id) if not m.is_completed]
    ergebnis = []
    for m in spiele:
        andere = [(beginn, pids) for beginn, _e, _p, pids in _existing_bookings(minuten, [m])]
        if konflikte := spielerkonflikte(set(spieler_ids(m)), m.start_time, minuten, andere):
            ergebnis.append((m, konflikte))
    return ergebnis


def adopt_ko_slots(division_id, zeitplan=None):
    """Reservierte Termine an die inzwischen existierenden KO-Spiele übergeben.

    Ein Spiel ohne Termin übernimmt Zeit und Platz des Slots mit gleichem Label; der Slot
    wird danach gelöscht, ebenso ein Slot, dessen Spiel schon einen Termin hat. Kann jemand
    zu der Zeit nicht, wird getauscht oder ausgewichen. `zeitplan` ist (dauer, pause, plätze),
    ohne Angabe aus der Konfiguration. Gibt die Anzahl der übernommenen Termine zurück.
    """
    slots = {
        s.label: s
        for s in KoSlot.query.filter(
            KoSlot.division_id == division_id, KoSlot.start_time.isnot(None)
        ).all()
    }
    if not slots:
        return 0

    uebernommen = []
    # Auch Platzierungs- und Trostrunden holen sich ihren reservierten Termin: sie sind
    # zwar is_ko=False, entstehen aber genauso erst mit dem Tableau und werden genauso
    # vorab reserviert.
    for match in Match.query.filter(
        db.or_(Match.is_ko.is_(True), Match.round_no >= NACH_GRUPPENPHASE_AB),
        Match.division_id == division_id,
    ).order_by(Match.round_no, Match.id).all():
        slot = slots.pop(match.round_label, None)
        if slot is None:
            continue
        if match.start_time is None:
            match.start_time = slot.start_time
            match.court = slot.court
            uebernommen.append(match)
        db.session.delete(slot)
    if uebernommen:
        if zeitplan is None:
            courts, dauer, pause = get_planungs_parameter()
        else:
            dauer, pause, courts = zeitplan
        _beachte_einschraenkungen(uebernommen, dauer, pause, courts)
    return len(uebernommen)


def _platz_frei(zeit, duration_min, court, bookings, reserviert):
    """Ist `court` im Slot ab `zeit` frei — gegenüber Spielen und schon gesetzten Slots?"""
    ende = zeit + timedelta(minutes=duration_min)
    name = (court or "").strip()
    for b_start, b_ende, b_court, _pids in bookings:
        if b_court == name and b_start < ende and zeit < b_ende:
            return False
    for r_start, r_court in reserviert:
        r_ende = r_start + timedelta(minutes=duration_min)
        if r_court == name and r_start < ende and zeit < r_ende:
            return False
    return True


def _ko_wellen(je_kategorie_nach_runde):
    """Runden mehrerer Kategorien zu global synchronisierten Wellen zusammenfassen.

    `je_kategorie_nach_runde` ist eine Liste von (division_id, {round_no: [eintraege]}).
    Gleiche Runden verschiedener Kategorien landen in derselben Welle: erst alle
    Viertelfinals, dann alle Halbfinals usw. Kategorien mit kleinerem Tableau steigen
    entsprechend später ein – ein Halbfinale wartet auf die Viertelfinals der anderen.

    Gibt eine Liste von Wellen zurück, jede eine Liste von (division_id, eintrag).
    """
    from tennis.routes.ko import KO_ROUND_NO, KO_WELLEN_REIHENFOLGE

    vorhanden = {rn for _did, nach_runde in je_kategorie_nach_runde for rn in nach_runde}
    reihenfolge = [tuple(KO_ROUND_NO[label] for label in gruppe) for gruppe in KO_WELLEN_REIHENFOLGE]
    # Unbekannte Rundennummern (z. B. aus späteren Erweiterungen) hinten anhängen,
    # statt sie stillschweigend zu verlieren.
    bekannt = {rn for gruppe in reihenfolge for rn in gruppe}
    reihenfolge += [(rn,) for rn in sorted(vorhanden - bekannt)]

    wellen = []
    for gruppe in reihenfolge:
        je_kategorie = []
        for did, nach_runde in je_kategorie_nach_runde:
            eintraege = [e for rn in gruppe for e in nach_runde.get(rn, [])]
            if eintraege:
                je_kategorie.append((did, eintraege))
        welle = _verschraenkt(je_kategorie)
        if welle:
            wellen.append(welle)
    return wellen


def _nach_runde(eintraege, round_no_of):
    gruppiert = {}
    for eintrag in eintraege:
        gruppiert.setdefault(round_no_of(eintrag), []).append(eintrag)
    return gruppiert


def _belegte_plaetze(belegung, zeit, duration_min):
    """Plätze, die während [zeit, zeit+duration) schon vergeben sind.

    Gezählt wird über die Überschneidung, nicht über gleiche Startzeiten: bei
    gestaffelten Finalterminen beginnt der Block einer Kategorie versetzt zum Slot einer
    anderen und ragt in ihn hinein – ein Finale um 15:00 blockiert das Halbfinale um
    15:30 genauso, obwohl die Startzeiten verschieden sind.
    """
    dauer = timedelta(minutes=duration_min)
    ende = zeit + dauer
    return sum(n for t, n in belegung.items() if t < ende and zeit < t + dauer)


def _finalblock(fix_nach_finale, start_je_division, duration_min, courts, pause_min):
    """Finale und Spiel um Platz 3 auf ihre Slots legen, ab dem angekündigten Termin.

    Das Finale hat Vorrang auf die angekündigte Uhrzeit; erst danach kommt das Spiel um
    Platz 3 dazu, das ja von den Halbfinal-Verlierern bestritten wird und deshalb nicht
    davor liegen kann. Passt nicht alles auf die Plätze, verlängert sich der Finalblock
    nach hinten – die angekündigte Zeit bleibt so der Beginn des Blocks.

    Gibt (gruppen, finale_zeit_je_division) zurück; `gruppen` ist
    [(eintraege, startzeit)] in zeitlicher Reihenfolge.
    """
    from tennis.routes.ko import KO_ROUND_NO

    schritt = timedelta(minutes=duration_min + pause_min)
    belegung = {}          # startzeit -> Anzahl belegter Plätze
    gruppen = {}           # startzeit -> [(division_id, eintrag)]
    finale_zeit = {}       # division_id -> tatsächliche Startzeit des Finales

    # Finals vor Platz-3-Spielen, damit bei Platzmangel das Platz-3-Spiel weicht.
    reihenfolge = sorted(
        fix_nach_finale,
        key=lambda e: (start_je_division[e[0]], e[2] != KO_ROUND_NO["Finale"], e[0]),
    )
    for division_id, eintrag, round_no in reihenfolge:
        zeit = start_je_division[division_id]
        while _belegte_plaetze(belegung, zeit, duration_min) >= len(courts):
            zeit = zeit + schritt
        belegung[zeit] = belegung.get(zeit, 0) + 1
        gruppen.setdefault(zeit, []).append((division_id, eintrag))
        if round_no == KO_ROUND_NO["Finale"]:
            finale_zeit[division_id] = zeit

    return ([(eintraege, zeit) for zeit, eintraege in sorted(gruppen.items())],
            finale_zeit, belegung)


#: Wie viele Slots ein Halbfinalblock höchstens nach vorn rücken darf, bevor die Suche
#: nach freien Plätzen als aussichtslos gilt. Großzügig – der Engpass wird ohnehin
#: gleich danach beim Vorrunden-Fenster gemeldet.
_MAX_HF_SLOTS = 50


def _halbfinalblock(fix_halbfinale, finale_zeit, duration_min, courts, pause_min,
                    belegung=None):
    """Halbfinals so spät wie möglich vor das jeweils eigene Finale legen.

    Eine Kategorie bleibt dabei immer zusammen: beide Halbfinalisten sollen dieselbe
    Pause vor dem Finale haben. Reichen die Plätze für alle Kategorien eines Slots nicht,
    rücken ganze Kategorien einen Slot nach vorn – und zwar *gleichmäßig* auf die nötigen
    Slots verteilt, statt den spätesten randvoll zu packen. So bleiben in jedem Slot
    Plätze für Platzierungsspiele frei.

    `belegung` (startzeit -> belegte Plätze) bringt die Plätze mit, die der Finalblock
    schon verbraucht. Bei gestaffelten Finalterminen fällt das Finale der einen Kategorie
    sonst mit dem Halbfinale der anderen zusammen, und der Lauf scheitert später an
    einem Slot, den die Planung für frei hielt.

    Gibt [(eintraege, startzeit)] in zeitlicher Reihenfolge zurück.
    """
    schritt = timedelta(minutes=duration_min + pause_min)
    belegung = dict(belegung or {})

    je_division = {}
    for division_id, eintrag in fix_halbfinale:
        je_division.setdefault(division_id, []).append((division_id, eintrag))

    # Kategorien mit demselben Zielslot konkurrieren um dieselben Plätze.
    nach_ziel = {}
    for division_id, eintraege in je_division.items():
        ziel = finale_zeit[division_id] - schritt
        nach_ziel.setdefault(ziel, []).append((division_id, eintraege))

    gruppen = {}
    # Späteste Ziele zuerst, damit früher startende Kategorien in die Slots ausweichen,
    # die vor der Showtime liegen – und nicht umgekehrt in sie hinein.
    for ziel in sorted(nach_ziel, reverse=True):
        kategorien = sorted(nach_ziel[ziel], key=lambda k: k[0])
        spiele_gesamt = sum(len(e) for _did, e in kategorien)
        # Richtwert für die gleichmäßige Verteilung; die Platzprüfung je Slot darf
        # darüber hinausgehen, wenn der Finalblock Plätze wegnimmt.
        slots = max(1, -(-spiele_gesamt // len(courts)))

        offen = list(kategorien)
        i = 0
        while offen:
            if i >= _MAX_HF_SLOTS:
                namen = ", ".join(str(did) for did, _e in offen)
                raise ValueError(
                    f"Vor dem Finale ist kein Slot mit genug freien Plätzen für die "
                    f"Halbfinals (Kategorie-IDs {namen}) – bitte mehr Plätze angeben "
                    f"oder die Finaltermine weiter auseinanderlegen."
                )
            zeit = ziel - i * schritt
            frei = max(0, len(courts) - _belegte_plaetze(belegung, zeit, duration_min))
            # Rest gleichmäßig auf die verbleibenden Slots: der späteste Slot zuerst.
            anzahl = -(-len(offen) // max(1, slots - i))
            # ... aber nie mehr, als hier tatsächlich Plätze frei sind. Kategorien sind
            # dabei unteilbar, es fällt also immer eine ganze heraus.
            while anzahl > 0 and sum(len(e) for _d, e in offen[:anzahl]) > frei:
                anzahl -= 1
            for _did, eintraege in offen[:anzahl]:
                gruppen.setdefault(zeit, []).extend(eintraege)
                belegung[zeit] = belegung.get(zeit, 0) + len(eintraege)
            offen = offen[anzahl:]
            i += 1

    return [(eintraege, zeit) for zeit, eintraege in sorted(gruppen.items())]


def _verfuegbare_slots(start_dt, deadline, duration_min, pause_min, hoechstens):
    """Wie viele Slots à `duration_min` zwischen Start und `deadline` spielbar sind.

    Gezählt wird entlang der konfigurierten Tagesfenster. Die reine Differenz aus Start
    und Deadline würde die Nacht mitzählen: ein Lauf, der am Vortag beginnt, hätte
    rechnerisch fast einen ganzen Tag mehr Zeit, als tatsächlich gespielt wird.

    Bricht bei `hoechstens` ab – mehr muss der Aufrufer nicht wissen.
    """
    schritt = timedelta(minutes=duration_min + pause_min)
    dauer = timedelta(minutes=duration_min)
    zeit = _im_zeitfenster(start_dt, duration_min)
    n = 0
    while zeit is not None and n < hoechstens and zeit + dauer <= deadline:
        n += 1
        zeit = _im_zeitfenster(zeit + schritt, duration_min)
    return n


def _wellen_fahrplan(wellen, start_dt, duration_min, courts, pause_min, round_no_of,
                     finale_zeiten=None):
    """Startzeit je Welle festlegen – Showtime fix, Vorrunden gleichmäßig davor.

    Kategorien mit konfiguriertem `Division.finale_start` bekommen einen festen
    Finalblock (Finale + Spiel um Platz 3) und davor einen Halbfinalblock. Alle übrigen
    KO-Runden werden auf das Fenster zwischen `start_dt` und dem frühesten Halbfinale
    verteilt, sodass zwischen den Runden keine großen Löcher bleiben.

    Ohne konfigurierten Finaltermin bleibt es beim bisherigen Verhalten: eine Welle nach
    der anderen, jeweils `pause_min` nach dem Ende der vorherigen.

    Gibt [(eintraege, startzeit_oder_None, ist_fix, slot_abstand_min)] zurück.
    `startzeit_oder_None` ist None für den freilaufenden Fall – dann bestimmt der Aufrufer
    die Zeit wie bisher aus dem Ende der Vorwelle. `slot_abstand_min` ist der Abstand, um
    den der Aufrufer weiterrückt, wenn die Plätze einer Welle nicht für alle Spiele
    reichen; über ihn wird die Streckung auch innerhalb einer Welle wirksam.
    """
    from tennis.routes.ko import KO_ROUND_NO, KO_RUNDEN_NACH_HALBFINALE

    if finale_zeiten is None:
        finale_zeiten = get_finale_zeiten()

    fix_halbfinale, fix_nach_finale, freie_wellen = [], [], []
    for welle in wellen:
        rest = []
        for division_id, eintrag in welle:
            round_no = round_no_of(eintrag)
            if division_id not in finale_zeiten:
                rest.append((division_id, eintrag))
            elif round_no == KO_ROUND_NO["Halbfinale"]:
                fix_halbfinale.append((division_id, eintrag))
            elif round_no in KO_RUNDEN_NACH_HALBFINALE:
                fix_nach_finale.append((division_id, eintrag, round_no))
            else:
                rest.append((division_id, eintrag))
        if rest:
            freie_wellen.append(rest)

    if not fix_halbfinale and not fix_nach_finale:
        return [(welle, None, False, duration_min) for welle in wellen]

    # Gespielt wird frühestens im nächsten Spielfenster. Von einem Startwunsch davor aus
    # gerechnet wäre das Fenster bis zum Halbfinale zu groß: die Vorrunden würden zu weit
    # gestreckt und liefen am Ende in die Showtime hinein, obwohl die Rechnung aufging.
    start_dt = _im_zeitfenster(start_dt, duration_min) or start_dt

    final_gruppen, finale_zeit, final_belegung = _finalblock(
        fix_nach_finale, finale_zeiten, duration_min, courts, pause_min
    )
    # Kategorien ohne eigenes Finale im Tableau (z.B. nur Platzierungsrunden) hängen
    # ihre Halbfinals an den konfigurierten Termin.
    for division_id in {did for did, _e in fix_halbfinale}:
        finale_zeit.setdefault(division_id, finale_zeiten[division_id])
    hf_gruppen = _halbfinalblock(
        fix_halbfinale, finale_zeit, duration_min, courts, pause_min, final_belegung
    )

    deadline = min(
        [zeit for _e, zeit in hf_gruppen] or [zeit for _e, zeit in final_gruppen]
    )
    fahrplan = [(eintraege, zeit, True, duration_min)
                for eintraege, zeit in hf_gruppen + final_gruppen]

    if not freie_wellen:
        return sorted(fahrplan, key=lambda f: f[1])

    # Verteilt wird nicht in Wellen, sondern in Slots: eine Welle mit mehr Spielen als
    # Plätzen belegt selbst mehrere Slots, und auch die müssen auseinandergezogen werden.
    # Fremde Belegungen können im Einzelfall einen Slot mehr erzwingen; die Platzschleife
    # des Aufrufers fängt das ab, die Verteilung ist dann nur etwas weniger exakt.
    slots_je_welle = [max(1, -(-len(w) // len(courts))) for w in freie_wellen]
    gesamt_slots = sum(slots_je_welle)
    fenster = (deadline - start_dt).total_seconds() / 60
    kompakt = duration_min + pause_min

    if _verfuegbare_slots(start_dt, deadline, duration_min, pause_min,
                          gesamt_slots) < gesamt_slots:
        raise ValueError(
            f"Die KO-Vorrunden passen nicht mehr vor das Halbfinale um "
            f"{deadline.strftime('%d.%m. %H:%M')} – bitte früher beginnen, mehr Plätze "
            f"wählen oder den Finaltermin später legen."
        )

    # Das Fenster gleichmäßig auf die Slots aufteilen – die Lücke vor der Showtime zählt
    # als eine davon mit, sonst bliebe am Ende doch ein Sprung übrig. Nur innerhalb eines
    # Tages: über Nacht schiebt `_im_zeitfenster` die Wellen ohnehin auf den nächsten
    # Turniertag, "gleichmäßig" wäre dort sinnlos.
    abstand = kompakt
    if start_dt.date() == deadline.date():
        abstand = max(kompakt, int(fenster // gesamt_slots) // 5 * 5)

    # Die Startzeiten entlang der Tagesfenster fortschreiben statt mit reiner
    # Datumsarithmetik: sonst landen Wellen rechnerisch in der Nacht, und der Aufrufer
    # schiebt sie erst beim Platzieren auf den nächsten Tag – hinter die Showtime.
    zeit = start_dt
    for welle, slots in zip(freie_wellen, slots_je_welle):
        fahrplan.append((welle, zeit, False, abstand))
        naechste = zeit + timedelta(minutes=slots * abstand)
        zeit = _im_zeitfenster(naechste, duration_min) or naechste

    return sorted(fahrplan, key=lambda f: f[1])


def _reserviere_wellen(wellen, start_dt, duration_min, courts, pause_min, max_wellen,
                       finale_zeiten=None):
    """Wellen nacheinander auf die Plätze legen; innerhalb einer Welle parallel.

    Die Startzeit je Welle kommt aus `_wellen_fahrplan`: Halbfinale und Finale liegen auf
    ihren festen Terminen, die Vorrunden gleichmäßig davor. Ohne konfigurierten
    Finaltermin beginnt wie bisher jede Welle `pause_min` nach dem Ende der vorherigen.
    Reicht die Platzzahl für eine Welle nicht, rückt sie um je einen Slot weiter – und
    springt dabei über die Nacht auf den nächsten Turniertag (`_im_zeitfenster`).
    """
    bookings = _existing_bookings(duration_min, exclude=[])
    reserviert = []
    angelegt = []

    zu_spaet = ValueError(
        "Die KO-Phase passt nicht mehr in den Turnierzeitraum – bitte früher beginnen, "
        "mehr Plätze wählen oder das Turnierende in der Konfiguration verlängern."
    )

    fahrplan = _wellen_fahrplan(wellen, start_dt, duration_min, courts, pause_min,
                                lambda e: e["round_no"], finale_zeiten)

    # Beginn der Showtime. Der Fahrplan rechnet mit freien Plätzen; belegen fremde
    # Buchungen die Vorrunden-Slots, rückt eine Welle beim Platzieren immer weiter vor.
    # Ohne diese Grenze liefe sie in die angekündigten Halbfinals hinein und der Lauf
    # scheiterte dort mit "kein Platz frei" – am falschen Spiel.
    showtime = min([zeit for _w, zeit, ist_fix, _a in fahrplan if ist_fix], default=None)

    wellen_start = _im_zeitfenster(start_dt, duration_min)
    if wellen_start is None:
        raise zu_spaet
    for i, (welle, vorgabe, ist_fix, abstand) in enumerate(fahrplan):
        if vorgabe is not None:
            wellen_start = _im_zeitfenster(vorgabe, duration_min)
            if wellen_start is None:
                if ist_fix:
                    # Ein Showtime-Block liegt nach Feierabend. "Früher beginnen" hilft
                    # hier nicht – die Uhrzeit hängt am Finaltermin, nicht am Start.
                    labels = sorted({e["label"] for _d, e in welle})
                    fenster = get_tournament_day_window(vorgabe)
                    bis = f" (Spielzeit endet {fenster[1].strftime('%H:%M')})" if fenster else ""
                    raise ValueError(
                        f"{' und '.join(labels)} läge am {vorgabe.strftime('%d.%m.')} um "
                        f"{vorgabe.strftime('%H:%M')} und damit außerhalb der Spielzeit"
                        f"{bis}. Der Finalblock braucht mehr Platz: bitte den Finaltermin "
                        f"früher legen, mehr Plätze wählen oder die Spielzeit verlängern."
                    )
                raise zu_spaet
        rundenende = wellen_start
        zeit = wellen_start
        for division_id, eintrag in welle:
            platziert = False
            for _ in range(max_wellen):
                if zeit is None:
                    raise zu_spaet
                if (not ist_fix and showtime is not None
                        and zeit + timedelta(minutes=duration_min) > showtime):
                    raise ValueError(
                        f"Die KO-Vorrunden passen nicht mehr vor das Halbfinale um "
                        f"{showtime.strftime('%d.%m. %H:%M')} – auf den Plätzen liegen bis "
                        f"dahin schon andere Spiele. Bitte früher beginnen, mehr Plätze "
                        f"wählen oder den Finaltermin später legen."
                    )
                for court in courts:
                    if _platz_frei(zeit, duration_min, court, bookings, reserviert):
                        slot = KoSlot(
                            division_id=division_id, round_no=eintrag["round_no"],
                            label=eintrag["label"], start_time=zeit, court=court,
                            team1_hint=eintrag["team1_hint"], team2_hint=eintrag["team2_hint"],
                        )
                        db.session.add(slot)
                        angelegt.append(slot)
                        reserviert.append((zeit, (court or "").strip()))
                        rundenende = max(rundenende, zeit + timedelta(minutes=duration_min))
                        platziert = True
                        break
                if platziert:
                    break
                if ist_fix:
                    # Halbfinale und Finale dürfen nicht stillschweigend verrutschen –
                    # ihre Uhrzeit ist angekündigt.
                    break
                zeit = _im_zeitfenster(zeit + timedelta(minutes=abstand), duration_min)
            if not platziert and ist_fix:
                raise ValueError(
                    f"Für „{eintrag['label']}“ ist um {wellen_start.strftime('%H:%M')} kein "
                    f"Platz frei – bitte mehr Plätze angeben oder die Finaltermine der "
                    f"Kategorien staffeln."
                )
            if not platziert:
                raise ValueError(
                    "Für die KO-Phase wurde kein freier Platz gefunden – bitte späteren Start "
                    "oder mehr Plätze wählen."
                )
        wellen_start = _im_zeitfenster(rundenende + timedelta(minutes=pause_min), duration_min)
        # Nur relevant, wenn die nächste Welle diesen Anschluss überhaupt braucht. Wellen
        # mit fester Vorgabe (Halbfinale, Finale) bringen ihre Zeit selbst mit – dort
        # verdeckte der Abbruch sonst den eigentlichen Grund.
        if (wellen_start is None and i < len(fahrplan) - 1
                and fahrplan[i + 1][1] is None):
            raise zu_spaet

    return angelegt


def gruende(division_ids=None):
    """Warum es für diese Kategorien keine Endrunde gibt, zum Anhängen an eine Meldung."""
    saetze = [f" {d.name}: {grund}" for d in get_divisions() if division_ids is None or d.id in division_ids
              if (grund := phasen.endrunde_hindernis(d))]
    return "".join(saetze)


def _ko_plan_oder_fehler(division, mit_platzierung):
    from tennis.routes.ko import ko_bracket_plan

    plan = ko_bracket_plan(division, mit_platzierung=mit_platzierung)
    if not plan:
        raise ValueError((division and phasen.endrunde_hindernis(division)) or
            "Das KO-Tableau lässt sich noch nicht ableiten – dafür braucht die Kategorie "
            "zwei, drei, vier oder acht Gruppen und genug Teams je Gruppe."
        )
    return plan


def reserve_ko_slots(division_id, start_dt, duration_min, courts, pause_min=0,
                     mit_platzierung=False, max_wellen=50):
    """Termine für die komplette KO-Phase einer Kategorie reservieren.

    Die Runden liegen hintereinander (jede beginnt `pause_min` nach dem Ende der
    vorherigen), innerhalb einer Runde werden die Spiele parallel auf die Plätze verteilt.
    Plätze, die durch Spiele anderer Kategorien schon belegt sind, werden gemieden.
    Vorhandene Reservierungen der Kategorie werden ersetzt.

    Für einen gemeinsamen Lauf über alle Kategorien siehe
    `reserve_ko_slots_all_divisions` – nur der mischt die Kategorien auch aktiv
    über die Plätze, statt fremden Belegungen bloß auszuweichen.
    """
    if not courts:
        raise ValueError("Ohne Plätze lässt sich nichts reservieren.")
    division = db.session.get(Division, division_id)
    plan = _ko_plan_oder_fehler(division, mit_platzierung)

    KoSlot.query.filter(KoSlot.division_id == division_id).delete()
    db.session.flush()

    wellen = _ko_wellen([(division_id, _nach_runde(plan, lambda e: e["round_no"]))])
    slots = _reserviere_wellen(wellen, start_dt, duration_min, courts, pause_min, max_wellen)
    return _mit_schluss(slots, [division_id], duration_min, pause_min, courts)


def reserve_ko_slots_all_divisions(start_dt, duration_min, courts, pause_min=0,
                                   mit_platzierung=False, max_wellen=50, division_ids=None):
    """KO-Termine *aller* Kategorien in einem gemeinsamen Lauf reservieren, auf Wunsch nur für `division_ids`.

    Die Runden werden global synchronisiert: erst die Viertelfinals aller Kategorien,
    dann alle Halbfinals usw. Innerhalb einer Welle werden die Kategorien verschränkt,
    sodass zur selben Uhrzeit unterschiedliche Kategorien auf den Plätzen stehen.

    Kategorien ohne ableitbares Tableau werden übersprungen; ihre Namen stehen im
    zweiten Rückgabewert. Gibt (angelegte_slots, uebersprungene_namen) zurück.
    """
    if not courts:
        raise ValueError("Ohne Plätze lässt sich nichts reservieren.")

    je_kategorie = []
    uebersprungen = []
    for division in get_divisions():
        if division_ids is not None and division.id not in division_ids:
            continue
        try:
            plan = _ko_plan_oder_fehler(division, mit_platzierung)
        except ValueError:
            uebersprungen.append(division.name)
            continue
        je_kategorie.append((division.id, _nach_runde(plan, lambda e: e["round_no"])))

    if not je_kategorie:
        raise ValueError(
            "Für keine Kategorie lässt sich ein KO-Tableau ableiten – dafür braucht jede "
            "zwei, drei, vier oder acht Gruppen und genug Teams je Gruppe." + gruende()
        )

    KoSlot.query.filter(KoSlot.division_id.in_([did for did, _ in je_kategorie])).delete()
    db.session.flush()

    wellen = _ko_wellen(je_kategorie)
    slots = _reserviere_wellen(wellen, start_dt, duration_min, courts, pause_min, max_wellen)
    return _mit_schluss(slots, [did for did, _ in je_kategorie], duration_min, pause_min, courts), uebersprungen


def _ko_startzeitpunkt(duration_min, pause_min):
    """Wann die KO-Phase beginnt, wenn niemand ein Startdatum eingibt.

    Die KO-Phase folgt der Gruppenphase, deshalb: nach dem letzten bereits terminierten
    Spiel. Gibt es noch keines, der konfigurierte Turnierstart; sonst jetzt.
    """
    from tennis.models import Setting

    letztes = (
        Match.query.filter(Match.start_time.isnot(None))
        .order_by(Match.start_time.desc()).first()
    )
    if letztes:
        return letztes.start_time + timedelta(minutes=duration_min + pause_min)

    datum = Setting.query.filter_by(key="tournament_start_date").first()
    uhrzeit = Setting.query.filter_by(key="tournament_daily_start_time").first()
    if datum and datum.value:
        try:
            return datetime.strptime(
                f"{datum.value} {(uhrzeit.value if uhrzeit and uhrzeit.value else '09:00')}",
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            pass
    return datetime.now()


def _freier_termin(eintrag, ab, bis, dauer_min, courts):
    """Erster Termin (beginn, platz) von `ab` bis `bis`, an dem ein Platz frei ist und alle können."""
    spieler = set() if isinstance(eintrag, KoSlot) else set(spieler_ids(eintrag))
    belegung = _existing_bookings(dauer_min, [eintrag])
    andere = [(beginn, pids) for beginn, _e, _p, pids in belegung]
    zeit = _im_zeitfenster(ab, dauer_min)
    while zeit is not None and zeit <= bis:
        if not spieler or not spielerkonflikte(spieler, zeit, dauer_min, andere):
            for court in courts:
                if _platz_frei(zeit, dauer_min, court, belegung, []):
                    return zeit, court
        zeit = _im_zeitfenster(zeit + timedelta(minutes=15), dauer_min)
    return None


def _fruehestens(eintrag, schritt, sonst):
    """Ab wann `eintrag` beginnen kann: nach den Spielen, auf deren Ergebnis er wartet."""
    from tennis.planung.terminpruefung import _vorgaenger

    runden = [e for modell in (Match, KoSlot) for e in modell.query.filter(
        modell.division_id == eintrag.division_id, modell.start_time.isnot(None)) if e is not eintrag]
    if isinstance(eintrag, KoSlot):
        davor = _vorgaenger(eintrag, runden)
    else:
        spieler = set(spieler_ids(eintrag))
        davor = [m for m in runden if isinstance(m, Match) and m.round_no < NACH_GRUPPENPHASE_AB and not m.is_ko
                 and spieler & set(spieler_ids(m))]
    return max((e.start_time + schritt for e in davor), default=sonst)


def _ende_der_trostrunden(eintraege, division_ids, dauer_min, schritt, courts):
    """Geschätzter Beginn des letzten Trostspiels: Spätere Runden werden erst noch ausgelost.

    Alle Kategorien teilen sich die Plätze, deshalb zählen ihre Spiele zusammen, und was
    sonst noch danach liegt.
    """
    erste = [e for e in eintraege if e.round_no == 201 and e.division_id in division_ids]
    if not erste:
        return None
    zeit = max(e.start_time for e in erste)
    sonst = sum(e.start_time > zeit for e in eintraege)
    spiele = Counter(e.division_id for e in erste)
    feld = {d: phasen.trost_feldgroesse(d) for d in spiele}
    for runde in range(1, max(feld.values()).bit_length()):
        noch = sum(n for d, n in spiele.items() if feld[d].bit_length() > runde) + (sonst if runde == 1 else 0)
        for _ in range(-(-noch // max(len(courts), 1))):
            danach = _im_zeitfenster(zeit + schritt, dauer_min)
            if danach is None:
                return zeit
            zeit = danach
    return zeit


def setze_finals_ans_ende(division_ids, dauer_min, pause_min, courts):
    """Nicht angekündigte Finals hinter alle anderen Spiele legen, wenn danach noch welche kämen."""
    eintraege = [e for modell in (Match, KoSlot) for e in modell.query.filter(modell.start_time.isnot(None))]
    finals = [e for e in eintraege if finalschluss.ist_finale(e)]
    andere = [e for e in eintraege if e not in finals]
    schritt = timedelta(minutes=dauer_min + pause_min)

    def ende():
        trost = _ende_der_trostrunden(andere, division_ids, dauer_min, schritt, courts)
        return max([e.start_time for e in andere] + ([trost] if trost else []), default=None)

    beweglich = [e for e in finals if e.division_id in division_ids and not e.division.finale_start
                 and not (isinstance(e, Match) and e.is_completed)]
    letztes_spiel = ende()
    if not beweglich or letztes_spiel is None or max(e.start_time for e in finals) >= letztes_spiel:
        return

    bisher = {e: (e.start_time, e.court) for e in beweglich}
    ab = min(e.start_time for e in beweglich)
    for finale in beweglich:
        finale.start_time = finale.court = None
    db.session.flush()
    # Was bisher auf die Finals folgte, rückt an deren Stelle; was gleichzeitig lag, bleibt es.
    danach = {}
    for e in andere:
        if isinstance(e, KoSlot) and e.division_id in division_ids and e.start_time > ab:
            danach.setdefault(e.start_time, []).append(e)
            bisher[e] = (e.start_time, e.court)
    for beginn, runde in sorted(danach.items()):
        belegung = _existing_bookings(dauer_min, runde)
        zeit = _im_zeitfenster(max(ab, *(_fruehestens(e, schritt, ab) for e in runde)), dauer_min)
        while zeit is not None and zeit < beginn:
            frei = [c for c in courts if _platz_frei(zeit, dauer_min, c, belegung, [])]
            if len(frei) >= len(runde):
                for e, court in zip(runde, frei):
                    e.start_time, e.court = zeit, court
                db.session.flush()
                break
            zeit = _im_zeitfenster(zeit + timedelta(minutes=15), dauer_min)

    # Reicht der Tag nicht, spielen die Finals neben den letzten anderen Spielen.
    letztes_spiel = ende()
    zeiten, zeit = [], _im_zeitfenster(letztes_spiel + schritt, dauer_min)
    while zeit is not None and len(zeiten) < len(beweglich):
        zeiten.append(zeit)
        zeit = _im_zeitfenster(zeit + timedelta(minutes=dauer_min), dauer_min)
    for zeit in [*zeiten, letztes_spiel]:
        belegung = _existing_bookings(dauer_min, beweglich)
        frei = [c for c in courts if _platz_frei(zeit, dauer_min, c, belegung, [])]
        for finale, court in zip(list(beweglich), frei):
            finale.start_time, finale.court = zeit, court
            beweglich.remove(finale)
        db.session.flush()
        if not beweglich:
            return
    for finale in beweglich:
        zeit, platz = bisher[finale]
        belegung = _existing_bookings(dauer_min, [finale])
        frei = [c for c in dict.fromkeys([platz, *courts]) if _platz_frei(zeit, dauer_min, c, belegung, [])]
        if not frei:
            # Nachgerückte Spiele stehen jetzt dort: dann gilt wieder der ganze alte Plan.
            for e, (beginn, court) in bisher.items():
                e.start_time, e.court = beginn, court
            break
        finale.start_time, finale.court = zeit, frei[0]
        db.session.flush()
    db.session.flush()


def halte_schluss_ein(division_ids, dauer_min, pause_min, courts):
    """Nach dem letzten Finale beginnt nichts mehr: Finals ans Ende, sonst die übrigen Spiele davor.

    Angekündigte Finals bleiben stehen. Gibt die Einträge zurück, für die davor keine Zeit ist.
    """
    setze_finals_ans_ende(division_ids, dauer_min, pause_min, courts)
    letztes = finalschluss.letzter_beginn()
    schritt, ohne_zeit = timedelta(minutes=dauer_min + pause_min), []
    for e in sorted(finalschluss.spiele_danach(), key=lambda e: (e.start_time, e.round_no, e.id)):
        if e.division_id not in division_ids:
            continue
        termin = _freier_termin(e, _fruehestens(e, schritt, letztes - schritt), letztes, dauer_min, courts)
        if termin:
            e.start_time, e.court = termin
            db.session.flush()
        else:
            ohne_zeit.append(e)
    return ohne_zeit


def _mit_schluss(slots, division_ids, dauer_min, pause_min, courts):
    if ohne_zeit := halte_schluss_ein(division_ids, dauer_min, pause_min, courts):
        from tennis.planung.terminpruefung import bezeichnung
        raise ValueError(f"{bezeichnung(ohne_zeit[0])} passt nicht mehr vor das letzte Finale um "
                         f"{finalschluss.letzter_beginn():%d.%m. %H:%M}. Bitte früher beginnen oder das Finale "
                         f"später ansetzen.")
    return slots


def plane_offene_gruppenspiele(division_id, zeitplan=None, spaetester_beginn=None):
    """Trostspiele einer Kategorie ohne Termin nachträglich verplanen.

    Trostgruppen entstehen erst beim Erzeugen des KO-Tableaus und sind `is_ko=False`: Der
    Gruppen-Zeitplan lief vorher, die KO-Planung fasst sie nicht an. Gruppenspiele ohne Termin
    bleiben liegen: Sie gehören in die Gruppenphase, und kampflos gewertete brauchen keinen Platz.

    `zeitplan` ist (start, dauer, pause) aus einem Formular. Ohne die Angabe gilt die
    Konfiguration; ohne konfigurierte Plätze passiert nichts.
    Spiele, die erst nach `spaetester_beginn` anfangen könnten, bleiben ohne Termin.
    Gibt (anzahl_geplant, offene_spiele) zurück.
    """
    offen = Match.query.filter(
        Match.is_ko.is_(False),
        db.not_(gruppenphase_filter()),
        Match.division_id == division_id,
        Match.start_time.is_(None),
    ).order_by(Match.round_no, Match.id).all()
    if not offen:
        return 0, []

    courts, duration, pause = get_planungs_parameter()
    if zeitplan:
        start, duration, pause = zeitplan
        letztes = max((m.start_time for m in Match.query.filter(
            gruppenphase_filter(), Match.division_id == division_id,
            Match.start_time.isnot(None))), default=None)
        if letztes:
            start = max(start, letztes + timedelta(minutes=duration + pause))
        abstand = duration + pause
    else:
        start, abstand = _ko_startzeitpunkt(duration, pause), None
    if not courts:
        return 0, offen

    planned, unscheduled = _plan_matches_with_constraints(
        offen, start, duration, courts, slot_abstand_min=abstand, spaetester_beginn=spaetester_beginn
    )
    for match, start, court in planned:
        match.start_time = start
        match.court = court
    return len(planned), unscheduled


def reserviere_ko_termine_falls_noetig():
    """KO-Termine aller Kategorien reservieren, wenn für die KO-Phase noch nichts feststeht.

    Für Aufrufer ohne Zeitplan-Formular – aktuell der Ablaufplan-Export, der dadurch auch
    dann vollständig ist, wenn noch niemand die KO-Termine gesetzt hat. Die Parameter
    kommen aus der Konfiguration (`PLANUNG_DEFAULTS`).

    Läuft bewusst nur, solange es weder Reservierungen noch terminierte KO-Spiele gibt:
    der Export ist ein GET und wird beliebig oft aufgerufen, von Hand angepasste Termine
    dürfen dabei nicht verlorengehen. Gibt die Anzahl angelegter Reservierungen zurück.
    """
    if KoSlot.query.first():
        return 0
    if Match.query.filter(Match.is_ko.is_(True), Match.start_time.isnot(None)).first():
        return 0

    courts, duration, pause = get_planungs_parameter()
    if not courts:
        return 0

    try:
        slots, _uebersprungen = reserve_ko_slots_all_divisions(
            _ko_startzeitpunkt(duration, pause), duration, courts, pause_min=pause
        )
    except ValueError:
        # Kein ableitbares Tableau o. Ä. – der Ablaufplan wird dann eben ohne KO-Termine
        # erzeugt, statt den Export scheitern zu lassen.
        db.session.rollback()
        return 0
    return len(slots)


def plan_all_ko_with_constraints(start_dt, duration_min, courts, pause_min=0, max_days=30):
    """KO-Spiele *aller* Kategorien gemeinsam verplanen, Runde für Runde.

    Wie `plan_ko_matches_with_constraints`, aber über alle Kategorien: die Runden sind
    global synchronisiert (erst alle Viertelfinals, dann alle Halbfinals …) und innerhalb
    einer Runde verschränkt, damit zur selben Uhrzeit unterschiedliche Kategorien spielen.

    Die Termine werden dabei direkt an den Matches gesetzt, damit die nächste Welle die
    Belegungen der vorherigen sieht (`_existing_bookings` liest aus der DB). Der Aufrufer
    muss also nur noch committen; (planned, unscheduled) wird trotzdem zurückgegeben.
    """
    je_kategorie = []
    for division in get_divisions():
        matches = Match.query.filter(
            Match.is_ko.is_(True),
            Match.division_id == division.id,
            Match.start_time.is_(None),
        ).order_by(Match.round_no, Match.id).all()
        if matches:
            je_kategorie.append((division.id, _nach_runde(matches, lambda m: m.round_no)))

    if not je_kategorie:
        return [], []

    planned, unscheduled = [], []
    zeit = start_dt
    fahrplan = _wellen_fahrplan(_ko_wellen(je_kategorie), start_dt, duration_min, courts,
                                pause_min, lambda m: m.round_no)
    for welle, vorgabe, _ist_fix, abstand in fahrplan:
        if vorgabe is not None:
            zeit = vorgabe
        matches = [match for _division_id, match in welle]
        welle_planned, welle_pending = _plan_matches_with_constraints(
            matches, zeit, duration_min, courts, max_days, slot_abstand_min=abstand
        )
        for match, start, court in welle_planned:
            match.start_time = start
            match.court = court
        planned.extend(welle_planned)
        unscheduled.extend(welle_pending)
        if welle_planned:
            ende = max(start for _m, start, _c in welle_planned) + timedelta(minutes=duration_min)
            zeit = ende + timedelta(minutes=pause_min)

    return planned, unscheduled
