"""Termine und Plätze für Gruppenphase, Schweizer System und Freizeit."""
from datetime import datetime, time, timedelta

from tennis.anzeige.texte import paarung
from tennis.division_utils import get_active_division_id, get_divisions
from tennis.extensions import db
from tennis.models import FreizeitMatch, KoSlot, Match, SwissMatch
from tennis.planung import finalschluss
from tennis.planung.vorgaben import (
    _im_zeitfenster,
    _planungs_deadline,
    get_gruppenphase_ende,
    get_planungs_parameter,
    get_tournament_day_window,
    zeitplan_formular,
)
from tennis.wertung.phasen import _gruppenphase_zuerst, ist_trostgruppe


def has_any_matches(division_id=None):
    """Prüft, ob bereits Matches für eine Division existieren (regulär, Swiss oder Freizeit)"""
    if division_id is None:
        division_id = get_active_division_id()
    
    regular_matches = Match.query.filter_by(division_id=division_id).count()
    swiss_matches = SwissMatch.query.filter_by(division_id=division_id).count()
    freizeit_matches = FreizeitMatch.query.filter_by(division_id=division_id).count()
    
    return (regular_matches + swiss_matches + freizeit_matches) > 0


def round_robin_pairs(team_ids):
    teams = team_ids[:]
    bye = None
    if len(teams) % 2 == 1:
        bye = -1
        teams.append(bye)
    n = len(teams)
    rounds = []
    for _ in range(n - 1):
        pairings = []
        for i in range(n // 2):
            a = teams[i]
            b = teams[n - 1 - i]
            if a != bye and b != bye:
                pairings.append((a, b))
        rounds.append(pairings)
        teams = [teams[0]] + [teams[-1]] + teams[1:-1]
    return rounds


def _player_ids_for_team(team):
    if team is None:
        return []
    return [pid for pid in (team.player1_id, team.player2_id, team.player3_id) if pid]


def spieler_ids(match):
    """Alle Spieler einer Partie – aus Teams oder, im Freizeitmodus, direkt."""
    if isinstance(match, FreizeitMatch):
        return [pid for pid in (match.team1_player1_id, match.team1_player2_id,
                                match.team2_player1_id, match.team2_player2_id) if pid]
    return _player_ids_for_team(match.team1) + _player_ids_for_team(match.team2)


def _slot_violates_player_availability(player_ids, slot_start, slot_end):
    """True, wenn mind. ein Spieler an diesem Tag eine Einschränkung hat, die
    mit dem Slot [slot_start, slot_end) kollidiert."""
    if not player_ids:
        return False
    from tennis.models import PlayerAvailability
    rows = PlayerAvailability.query.filter(
        PlayerAvailability.player_id.in_(player_ids),
        PlayerAvailability.date == slot_start.date(),
    ).all()
    for row in rows:
        if row.available_from is not None and slot_start.time() < row.available_from:
            return True
        if row.available_until is not None and slot_end.time() > row.available_until:
            return True
    return False


def spielerkonflikte(player_ids, beginn, minuten, andere_spiele):
    """Warum einzelne Spieler zu diesem Termin nicht können, als Sätze.

    `andere_spiele` sind Tupel (beginn, spieler_ids) gleicher Dauer.
    """
    if beginn is None or not player_ids:
        return []
    from tennis.models import Player, PlayerAvailability
    dauer = timedelta(minutes=minuten)
    ende = beginn + dauer
    namen = {p.id: p.name for p in Player.query.filter(Player.id.in_(player_ids))}
    saetze = []
    for v in PlayerAvailability.query.filter(PlayerAvailability.player_id.in_(player_ids),
                                             PlayerAvailability.date == beginn.date()):
        if v.ganztags:
            saetze.append(f"{namen[v.player_id]} kann an diesem Tag nicht")
        elif v.available_from is not None and beginn.time() < v.available_from:
            saetze.append(f"{namen[v.player_id]} kann erst ab {v.available_from:%H:%M} Uhr")
        elif v.available_until is not None and (ende.date() > v.date or ende.time() > v.available_until):
            saetze.append(f"{namen[v.player_id]} kann nur bis {v.available_until:%H:%M} Uhr")
    doppelt = {pid for b, pids in andere_spiele if b < ende and b + dauer > beginn for pid in pids & player_ids}
    return saetze + [f"{namen[pid]} hat zur gleichen Zeit ein anderes Spiel" for pid in sorted(doppelt)]


def _existing_bookings(duration_min, exclude):
    """Bereits verplante Spiele *aller* Divisionen als Belegungsliste.

    Die Zeitplanung läuft pro Division. Ohne diese Liste würde jede Division
    für sich bei "Platz 1, erster Slot" anfangen und die Plätze der anderen
    Divisionen doppelt belegen.

    Gibt Tupel (start, ende, platz, spieler_ids) zurück. `exclude` sind die
    Matches, die gerade neu verplant werden – deren alte Zeiten stehen noch in
    der DB und dürfen sich nicht selbst blockieren.

    Für die Dauer fremder Spiele wird dieselbe `duration_min` angenommen; die
    Modelle speichern keine eigene Spieldauer.
    """
    excl = {(type(m).__name__, m.id) for m in exclude}
    dur = timedelta(minutes=duration_min)
    bookings = []

    for model in (Match, SwissMatch):
        for m in model.query.filter(model.start_time.isnot(None)).all():
            if (model.__name__, m.id) in excl:
                continue
            pids = set(spieler_ids(m))
            bookings.append((m.start_time, m.start_time + dur, (m.court or "").strip(), pids))

    # FreizeitMatch hat default=utcnow auf start_time, ein Datensatz ohne Platz
    # ist deshalb nicht zwingend verplant – nur mit gesetztem Platz zählen.
    for m in FreizeitMatch.query.filter(
        FreizeitMatch.start_time.isnot(None), FreizeitMatch.court.isnot(None)
    ).all():
        if not (m.court or "").strip():
            continue
        bookings.append((m.start_time, m.start_time + dur, m.court.strip(), set(spieler_ids(m))))

    # Reservierte KO-Termine belegen den Platz genauso wie ein echtes Spiel – nur die
    # Paarung steht noch nicht fest. Ohne sie legte die Planung die Trostgruppen auf
    # Plätze, die für Halbfinale und Finale schon vergeben waren. Spieler sind hier
    # unbekannt (Platzhalter), deshalb nur die Platzbelegung.
    for slot in KoSlot.query.filter(
        KoSlot.start_time.isnot(None), KoSlot.court.isnot(None)
    ).all():
        if not (slot.court or "").strip():
            continue
        bookings.append((slot.start_time, slot.start_time + dur, slot.court.strip(), set()))

    return bookings


def unpassende_spiele(player_ids=None):
    """Offene Spiele, zu deren Termin jemand laut Einschränkung nicht kann, als Texte.

    `player_ids` begrenzt auf Spiele dieser Spieler. Einschränkungen kommen oft erst dazu, wenn der
    Zeitplan schon steht; die Planung kann sie dann nicht mehr berücksichtigen.
    """
    from tennis.anzeige.texte import wann_und_wo
    from tennis.models import PlayerAvailability
    abfrage = PlayerAvailability.query
    if player_ids is not None:
        abfrage = abfrage.filter(PlayerAvailability.player_id.in_(player_ids))
    eingeschraenkt = {(v.player_id, v.date) for v in abfrage}
    if not eingeschraenkt:
        return []
    minuten = get_planungs_parameter()[1]
    spiele = [m for modell in (Match, SwissMatch) for m in modell.query.filter(modell.start_time.isnot(None))
              if not m.is_completed]
    texte = []
    for m in sorted(spiele, key=lambda m: m.start_time):
        wer = {pid for pid in spieler_ids(m) if (pid, m.start_time.date()) in eingeschraenkt}
        gruende = spielerkonflikte(wer, m.start_time, minuten, [])
        if gruende:
            texte.append(f"{m.division.name}, {wann_und_wo(m.start_time, m.court)}: {paarung(m)} – "
                         f"{'; '.join(gruende)}")
    return texte


def _plane_zwischen_den_slots(matches, belegt, start_dt, deadline, dauer, abstand, courts):
    """Was ins Raster nicht passte, im Viertelstundentakt in Lücken legen.

    `belegt` ist wie bei `_existing_bookings`. `abstand` liegt mindestens zwischen dem Beginn zweier
    Spiele derselben Person. Gibt (planned, unscheduled) zurück.
    """
    from tennis.models import PlayerAvailability
    grenzen = {}
    for v in PlayerAvailability.query:
        grenzen.setdefault((v.player_id, v.date), []).append((v.available_from, v.available_until))
    belegt, planned, offen = list(belegt), [], []

    def passender_platz(spieler, zeit):
        ende = zeit + dauer
        for pid in spieler:
            for ab, bis in grenzen.get((pid, zeit.date()), ()):
                if (ab is not None and zeit.time() < ab) or (bis is not None and ende.time() > bis):
                    return None
        besetzt = set()
        for beginn, bis, court, pids in belegt:
            if pids & spieler and beginn < zeit + abstand and zeit < beginn + abstand:
                return None
            if beginn < ende and zeit < bis:
                besetzt.add(court)
        return next((c for c in courts if c not in besetzt), None)

    zeiten, zeit = [], start_dt
    while zeit < deadline:
        fenster = get_tournament_day_window(zeit)
        if fenster and zeit < fenster[0]:
            zeit = fenster[0]
        if fenster and zeit + dauer > fenster[1]:
            zeit = datetime.combine(zeit.date() + timedelta(days=1), time(0, 0))
            continue
        zeiten.append(zeit)
        zeit += timedelta(minutes=15)

    for m in matches:
        spieler = set(spieler_ids(m))
        treffer = next(((z, c) for z in zeiten if (c := passender_platz(spieler, z))), None)
        if treffer is None:
            offen.append(m)
            continue
        planned.append((m, *treffer))
        belegt.append((treffer[0], treffer[0] + dauer, treffer[1], spieler))
    return planned, offen


def _plan_matches_with_constraints(matches, start_dt, duration_min, courts, max_days=30,
                                   bis_tag=None, slot_abstand_min=None, spaetester_beginn=None):
    """
    Gemeinsamer Slot-Zuteilungs-Algorithmus für alle Spielarten. Siehe
    plan_schedule_with_constraints und plan_swiss_round_with_constraints für die
    öffentlichen Einstiegspunkte.

    Belegungen aus bereits verplanten Spielen anderer Divisionen werden
    respektiert (Platz und Spieler), siehe `_existing_bookings`.

    `slot_abstand_min` ist der Abstand zwischen zwei Slots; ohne Angabe schließt der
    nächste Slot direkt an (`duration_min`). Die KO-Planung zieht ihn auseinander, um die
    Runden gleichmäßig über das Fenster vor dem Halbfinale zu verteilen.
    """
    courts = [c.strip() for c in courts if c.strip()]
    if not courts:
        raise ValueError("Bitte mindestens einen Platz angeben.")

    if not matches:
        return [], []

    dur = timedelta(minutes=duration_min)
    pending = list(matches)
    planned = []
    fremd = _existing_bookings(duration_min, exclude=matches)

    current_time = start_dt
    deadline = _planungs_deadline(start_dt, max_days, bis_tag)
    if spaetester_beginn is not None:
        deadline = min(deadline, spaetester_beginn + timedelta(minutes=1))

    while pending and current_time < deadline:
        slot_end = current_time + dur
        window = get_tournament_day_window(current_time)
        if window:
            ws, we = window
            if current_time < ws:
                current_time = ws
                continue
            if slot_end > we:
                next_day = current_time.date() + timedelta(days=1)
                next_window = get_tournament_day_window(datetime.combine(next_day, ws.time()))
                current_time = next_window[0] if next_window else datetime.combine(next_day, ws.time())
                continue

        # Was in diesem Slot schon durch andere Divisionen belegt ist
        belegt_courts = set()
        belegt_spieler = set()
        for b_start, b_end, b_court, b_pids in fremd:
            if b_start < slot_end and b_end > current_time:
                if b_court:
                    belegt_courts.add(b_court)
                belegt_spieler |= b_pids

        used_courts = set(belegt_courts)
        placed_this_slot = []
        for m in pending:
            player_ids = spieler_ids(m)
            if belegt_spieler.intersection(player_ids):
                continue
            if _slot_violates_player_availability(player_ids, current_time, slot_end):
                continue
            free_court = next((c for c in courts if c not in used_courts), None)
            if free_court is None:
                continue
            belegt_spieler.update(player_ids)
            used_courts.add(free_court)
            planned.append((m, current_time, free_court))
            placed_this_slot.append(m)
        for m in placed_this_slot:
            pending.remove(m)

        current_time = current_time + timedelta(minutes=slot_abstand_min or duration_min)

    if pending:
        belegt = fremd + [(start, start + dur, court, set(spieler_ids(m))) for m, start, court in planned]
        nachgeplant, pending = _plane_zwischen_den_slots(
            pending, belegt, start_dt, deadline, dur, timedelta(minutes=slot_abstand_min or duration_min), courts)
        planned += nachgeplant
    return planned, pending


def plan_schedule_with_constraints(division_id, start_dt, duration_min, courts, max_days=30):
    """
    Weist allen (nicht-KO) Matches einer Division automatisch Startzeit + Platz zu.

    Matches werden slot-weise (im `duration_min`-Takt) auf die angegebenen
    Plätze verteilt. Dabei wird automatisch ausgewichen bei:
      - Team-Konflikten (ein Team spielt nie zwei Matches gleichzeitig)
      - Platzbelegung (ein Platz ist nie doppelt im selben Slot belegt) – auch
        gegenüber Spielen anderer Divisionen, die bereits einen Termin haben
      - Spielern, die zur selben Zeit schon in einer anderen Division spielen
      - individuellen Zeit-Einschränkungen einzelner Spieler (PlayerAvailability):
        ein Match wird in einen späteren Slot (ggf. am nächsten Turniertag)
        verschoben, wenn ein beteiligter Spieler zu der berechneten Zeit laut
        seiner Einschränkung nicht spielen kann.

    Reicht ein Tag nicht aus, wird beim nächsten laut `get_tournament_day_window`
    konfigurierten Zeitfenster am Folgetag weitergemacht; ist kein Zeitfenster
    konfiguriert, läuft die Uhr einfach weiter (auch über Mitternacht hinweg).

    Gibt (planned, unscheduled) zurück:
      planned:     Liste von (match, start_dt, court)
      unscheduled: Matches, die innerhalb von `max_days` Tagen ab `start_dt`
                   nicht platziert werden konnten (z. B. bei unlösbaren
                   Kombinationen aus Einschränkungen).
    """
    matches = Match.query.filter(
        Match.is_ko.is_(False), Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()
    return _plane_gruppen_dann_trost(matches, start_dt, duration_min, courts, max_days)


def _plane_gruppen_dann_trost(matches, start_dt, duration_min, courts, max_days):
    gruppenspiele = [m for m in matches if not ist_trostgruppe(m)]
    trostgruppen = [m for m in matches if ist_trostgruppe(m)]

    # Die Gruppenphase endet spätestens am konfigurierten Tag; was nicht hineinpasst,
    # wird als unplanbar gemeldet statt auf die Endrundentage zu rutschen.
    planned, unscheduled = _plan_matches_with_constraints(
        gruppenspiele, start_dt, duration_min, courts, max_days,
        bis_tag=get_gruppenphase_ende(),
    )
    if not trostgruppen:
        return planned, unscheduled

    # Zweiter Durchgang: die Trostgruppen beginnen frühestens nach dem letzten
    # Gruppenspiel – ihre Teilnehmer stehen vorher nicht fest. Die Termine der ersten
    # Runde werden dafür schon gesetzt, damit der zweite Lauf die Belegung sieht
    # (_existing_bookings liest aus der DB); der Aufrufer committet wie bisher.
    for match, start, court in planned:
        match.start_time = start
        match.court = court
    gruppenphase_ende = get_gruppenphase_ende()
    if gruppenphase_ende is not None:
        # Trostrunden gehören zur Endrunde und beginnen am Tag nach der Gruppenphase.
        ab = _im_zeitfenster(
            datetime.combine(gruppenphase_ende + timedelta(days=1), time(0, 0)), duration_min
        ) or start_dt
    else:
        ab = (max(start for _m, start, _c in planned) + timedelta(minutes=duration_min)
              if planned else start_dt)
    trost_planned, trost_offen = _plan_matches_with_constraints(
        trostgruppen, ab, duration_min, courts, max_days
    )
    for match, start, court in trost_planned:
        match.start_time = start
        match.court = court
    return planned + trost_planned, unscheduled + trost_offen


def _gleichmaessig_verschraenkt(matches_je_division):
    """Matches mehrerer Divisionen mischen, ohne deren interne Reihenfolge zu ändern.

    Jede Division wird gleichmäßig über die gesamte Liste verteilt: das i-te von
    n Spielen einer Division bekommt die relative Position (i + 0.5) / n. Große
    und kleine Divisionen laufen dadurch proportional mit und werden etwa
    gleichzeitig fertig, statt nacheinander abgearbeitet zu werden.

    Ohne diese Verschränkung würde die zuerst geplante Division alle frühen
    Slots belegen und die letzte erst am Turnierende drankommen.
    """
    return [m for _division_id, m in _verschraenkt(
        [(matches[0].division_id, matches) for matches in matches_je_division if matches])]


def plan_all_divisions_with_constraints(start_dt, duration_min, courts, max_days=30):
    """Plant die Gruppenphase *aller* Divisionen in einem gemeinsamen Durchlauf.

    Im Gegensatz zu vier einzelnen Aufrufen von plan_schedule_with_constraints
    teilen sich die Divisionen die Plätze gleichmäßig: pro Slot läuft ein Mix
    aus allen Divisionen, und alle werden etwa zur selben Zeit fertig.

    Rückgabe wie plan_schedule_with_constraints: (planned, unscheduled).
    """
    je_division = []
    for div in get_divisions():
        matches = Match.query.filter(
            Match.is_ko.is_(False), Match.division_id == div.id
        ).order_by(Match.round_no, Match.id).all()
        if matches:
            je_division.append(_gruppenphase_zuerst(matches))

    matches = _gleichmaessig_verschraenkt(je_division)
    return _plane_gruppen_dann_trost(matches, start_dt, duration_min, courts, max_days)


def plan_swiss_round_with_constraints(division_id, round_no, start_dt, duration_min, courts, max_days=30):
    """
    Wie plan_schedule_with_constraints, aber für eine einzelne Runde des
    Schweizer Systems (SwissMatch statt Match).
    """
    matches = SwissMatch.query.filter(
        SwissMatch.round_no == round_no,
        SwissMatch.division_id == division_id,
        SwissMatch.team2_id.isnot(None),  # Freilos braucht keinen Termin/Platz
    ).order_by(SwissMatch.id).all()
    return _plan_matches_with_constraints(matches, start_dt, duration_min, courts, max_days)


def plan_freizeit_round_with_constraints(division_id, round_no, start_dt, duration_min, courts, max_days=30):
    """Wie plan_swiss_round_with_constraints, für eine Runde des Freizeitmodus."""
    matches = FreizeitMatch.query.filter_by(
        round_no=round_no, division_id=division_id).order_by(FreizeitMatch.id).all()
    return _plan_matches_with_constraints(matches, start_dt, duration_min, courts, max_days)


def setze_termine(planned, vorher_leeren=()):
    """Ergebnis einer Planung auf die Spiele übertragen; den Commit macht der Aufrufer."""
    for m in vorher_leeren:
        m.start_time = m.court = None
    for m, beginn, court in planned:
        m.start_time, m.court = beginn, court


def paarungen_text(matches, mit_runde=False, hoechstens=5):
    """Die ersten Paarungen für eine Meldung, der Rest als „(+3 weitere)“."""
    text = "; ".join((f"Runde {m.round_no}: " if mit_runde else "") + paarung(m)
                     for m in matches[:hoechstens])
    rest = len(matches) - hoechstens
    return f"{text} … (+{rest} weitere)" if rest > 0 else text


def plane_runde(planer, division_id, round_no, form):
    """Zeitplan einer Runde aus dem Formular setzen (Schweizer System, Freizeit).

    Gibt (meldung, flash_kategorie) zurück.
    """
    try:
        start_dt, duration, courts = zeitplan_formular(form, "plan_")
    except ValueError as e:
        return str(e), "warning"

    planned, unscheduled = planer(division_id, round_no, start_dt, duration, courts)
    if not planned and not unscheduled:
        return "Für diese Runde gibt es noch keine Paarungen.", "warning"
    setze_termine(planned, vorher_leeren=unscheduled)
    db.session.commit()

    if unscheduled:
        return (f"Zeitplan für diese Runde gesetzt – {len(unscheduled)} Spiel(e) konnten nicht "
                f"automatisch eingeplant werden und müssen von Hand nachgetragen werden: "
                f"{paarungen_text(unscheduled)}"), "warning"
    return ("Zeitplan für diese Runde gesetzt. Belegte Plätze und Zeit-Einschränkungen "
            "einzelner Spieler wurden berücksichtigt."), "success"


def _verschraenkt(je_kategorie):
    """Einträge mehrerer Kategorien gleichmäßig mischen, Reihenfolge je Kategorie bleibt.

    `je_kategorie` ist eine Liste von (division_id, eintraege). Wie
    `_gleichmaessig_verschraenkt`, aber für beliebige Objekte statt Match-Zeilen:
    das i-te von n Einträgen einer Kategorie bekommt die Position (i + 0.5) / n.
    Dadurch liegen im selben Zeitslot Spiele verschiedener Kategorien nebeneinander,
    statt dass eine Kategorie alle Plätze eines Slots belegt.

    Gibt (division_id, eintrag)-Tupel in der gemischten Reihenfolge zurück.
    """
    mit_position = []
    for division_id, eintraege in je_kategorie:
        n = len(eintraege)
        if not n:
            continue
        for i, eintrag in enumerate(eintraege):
            mit_position.append(((i + 0.5) / n, division_id or 0, i, (division_id, eintrag)))
    mit_position.sort(key=lambda e: e[:3])
    return [e[3] for e in mit_position]


def plane_folgerunde(vorrunde, neue):
    """Der nächsten Trostrunde Termine nach ihrer Vorrunde geben.

    Hat die Vorrunde keine Termine, plant der Verein ohne Uhrzeiten – dann bleibt es
    dabei. Nach dem letzten Finale wird nichts mehr angesetzt. Gibt die Anzahl geplanter Spiele zurück.
    """
    termine = [m.start_time for m in vorrunde if m.start_time]
    if not termine or not neue:
        return 0
    courts, duration, pause = get_planungs_parameter()
    if not courts:
        return 0
    planned, _offen = _plan_matches_with_constraints(
        neue, max(termine) + timedelta(minutes=duration + pause), duration, courts,
        spaetester_beginn=finalschluss.letzter_beginn())
    for match, start, court in planned:
        match.start_time = start
        match.court = court
    return len(planned)
