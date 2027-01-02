"""Spielliste über alle Modi und die Übersicht „Heute“."""
from datetime import datetime, time, timedelta

from tennis.anzeige import plaetze
from tennis.anzeige.texte import (
    _freizeit_pair_name,
    format_score,
    in_wie_lange,
    tag_label,
    team_display_name,
    vor_wie_lange,
    WOCHENTAGE,
)
from tennis.division_utils import get_divisions
from tennis.einstellungen import modus_aktiv
from sqlalchemy.orm import selectinload

from tennis.models import FreizeitMatch, KoSlot, Match, SwissMatch, Team
from tennis.wertung.ergebnisse import determine_winner
from tennis.wertung.phasen import (
    _erster_platzierungsrang,
    ist_trostgruppe,
    ko_anzeige_name,
    NACH_GRUPPENPHASE_AB,
    trost_feldgroesse,
    trostrunde_anzeige_name,
)


def _court_sort_key(court):
    """Sortierschlüssel für Platznamen: "Platz 10" gehört hinter "Platz 9"."""
    if not court:
        return (1, 0, "")
    digits = "".join(c for c in court if c.isdigit())
    if digits:
        return (0, int(digits), court)
    return (0, 0, court)


def plaetze_vergeben(jetzt):
    """Ob heute schon Spiele aufgerufen wurden. Dann zählt der Aufruf und nicht die Uhrzeit."""
    tagesbeginn = datetime.combine(jetzt.date(), time())
    return any(modell.query.filter(modell.aufgerufen_am >= tagesbeginn,
                                   modell.aufgerufen_am < tagesbeginn + timedelta(days=1)).first()
               for modell in (Match, SwissMatch, FreizeitMatch))


def ergebnis_zeile(eintrag, jetzt, sicht, echt=False):
    """Ein Eintrag aus `collect_schedule_entries()` als Anzeigezeile.

    `sicht` bestimmt, ob die Zeile einen Platz nennt (`plaetze.Platzsicht`).
    `echt`: Heute werden Plätze vergeben, dann läuft nur, was aufgerufen ist. Sonst gilt die Uhrzeit.
    """
    m = eintrag["match"]
    auf_platz = m.auf_platz(jetzt)
    # Ein vorgezogenes Spiel gehört zu dem Tag, an dem es gespielt wird.
    vergeben = m.aufgerufen_am if auf_platz or m.is_completed else None
    beginn = eintrag["start_time"] or vergeben
    score = format_score(m)
    sieger = determine_winner(m)["winner"] if score else None
    return {
        "match": m,
        "division": eintrag["division"].name if eintrag["division"] else "",
        "division_id": eintrag["division"].id if eintrag["division"] else None,
        "color": (eintrag["division"].color if eintrag["division"] else None) or "#26c6da",
        "label": eintrag["label"],
        "round_no": eintrag["round_no"],
        "team1": eintrag["team1"],
        "team2": eintrag["team2"],
        "score": score,
        "winner": sieger,
        "start_time": beginn,
        "tag": (vergeben or beginn).date() if beginn else None,
        "court": sicht.platz(m.court, m.aufgerufener_platz),
        "result_entered_at": getattr(m, "result_entered_at", None),
        "seit": vor_wie_lange(getattr(m, "result_entered_at", None), jetzt),
        "laeuft": auf_platz or bool(not echt and score is None and beginn and beginn <= jetzt),
        "aufgerufen": auf_platz and not m.begonnen_am,
        "laeuft_seit": (m.begonnen_am or m.aufgerufen_am) if auf_platz else beginn,
    }


def wann(zeile, jetzt):
    if zeile["aufgerufen"]:
        return "aufgerufen"
    if zeile["laeuft"]:
        return "läuft"
    # Die geplante Uhrzeit ist vorbei, der Aufruf steht noch aus.
    return "gleich" if zeile["start_time"] <= jetzt else in_wie_lange(zeile["start_time"], jetzt)


def heute_uebersicht(jetzt=None, ticker_limit=4, sicht=None):
    """Was gerade läuft, was noch kommt, was schon durch ist – für Startseite und Tafel.

    Beide zeigen denselben Ausschnitt: den *laufenden* Spieltag. Ist heute kein
    Spieltag (Ruhetag, vor Turnierbeginn, danach), fällt die Auswahl auf den
    nächsten Tag mit Partien (sonst den letzten), damit die Seite nicht leer bleibt – `anzeigetag`
    sagt dann, worauf man schaut, und unterscheidet sich von `heute`.

    `jetzt` ist injizierbar, damit sich "läuft gerade" testen lässt.
    """
    jetzt = jetzt or datetime.now()
    sicht = sicht or plaetze.fuer_angemeldete()
    geplant, ohne_termin = collect_schedule_entries()
    # Reservierte KO-Termine haben noch keine Paarung und gehören nirgends hin.
    spiele = [e for e in geplant + ohne_termin if e["kind"] != "KO-Platzhalter"]
    echt = plaetze_vergeben(jetzt)
    alle_zeilen = [ergebnis_zeile(e, jetzt, sicht, echt) for e in spiele]

    tage = sorted({z["tag"] for z in alle_zeilen if z["tag"]})
    heute = jetzt.date()
    if tage:
        # Ein Ruhetag schaut nach vorn; zurück geht es erst, wenn nichts mehr kommt.
        anzeigetag = next((tag for tag in tage if tag >= heute), tage[-1])
    else:
        anzeigetag = None
    # Reservierte Termine zählen hier mit: nach der Gruppenphase stehen die Paarungen der
    # Endrunde oft noch nicht fest, das Turnier ist damit aber nicht vorbei.
    naechster_spieltag = min((e["start_time"].date() for e in geplant
                              if e["start_time"].date() >= heute), default=None)

    zeilen = [z for z in alle_zeilen if z["tag"] and z["tag"] == anzeigetag]

    laufend = sorted([z for z in zeilen if z["laeuft"]],
                     key=lambda z: (z["laeuft_seit"], _court_sort_key(z["court"])))
    kommend = sorted([z for z in zeilen
                      if not z["score"] and not z["laeuft"]],
                     key=lambda z: (z["start_time"], _court_sort_key(z["court"])))
    # Ergebnisse ohne Zeitstempel (vor Einführung des Feldes erfasst) gelten als "ganz alt"
    # und rutschen nach hinten – die Anspielzeit taugt hier nicht als Ersatz, sie kann in
    # der Zukunft liegen und würde frisch Eingetragenes verdrängen.
    erledigt = sorted([z for z in zeilen if z["score"]],
                      key=lambda z: z["result_entered_at"] or datetime.min, reverse=True)

    # Je Platz die nächste offene Partie – der nützlichste Blick für Wartende.
    naechste_je_platz = []
    for court in sorted({z["court"] for z in laufend + kommend if z["court"]},
                        key=_court_sort_key):
        offen = [z for z in laufend + kommend if z["court"] == court]
        if not offen:
            continue
        naechste = min(offen, key=lambda z: (not z["laeuft"], z["start_time"]))
        naechste_je_platz.append({**naechste, "wann": wann(naechste, jetzt)})

    spieltage = [{
        "datum": tag,
        "label": tag_label(tag),
        "gesamt": sum(1 for z in alle_zeilen if z["tag"] == tag),
        "gespielt": sum(1 for z in alle_zeilen if z["tag"] == tag and z["score"]),
        "heute": tag == heute,
        "vorbei": tag < heute,
    } for tag in tage]

    return {
        "jetzt": jetzt,
        "heute": heute,
        "anzeigetag": anzeigetag,
        "ist_heute": anzeigetag == heute,
        "naechster_spieltag": naechster_spieltag,
        "alle_zeilen": alle_zeilen,
        "zeilen": zeilen,
        "laufend": laufend,
        "kommend": kommend,
        "erledigt": erledigt,
        "ticker": erledigt[:ticker_limit],
        "naechste_je_platz": naechste_je_platz,
        "spieltage": spieltage,
    }


def mit_teams(modell):
    """Abfrage, die Teams samt Gruppe und erstem Spieler mitlädt statt je Spiel einzeln."""
    return modell.query.options(*(
        selectinload(seite).options(selectinload(Team.group), selectinload(Team.player1))
        for seite in (modell.team1, modell.team2)))


def collect_schedule_entries():
    """Alle Spiele aller Kategorien chronologisch, für den Spielleiter-Ablaufplan.

    Rückgabe: (geplant, ohne_termin). Ein Eintrag ist ein Dict mit start_time, court,
    division, kind, label, round_no, team1, team2 und dem Originalobjekt unter "match" —
    Letzteres, damit Aufrufer ein bereits erfasstes Ergebnis formatieren können; bei
    reservierten KO-Terminen ist es None.
    """
    divisionen = {d.id: d for d in get_divisions(include_admin=True)}

    def _division(division_id):
        return divisionen.get(division_id)

    ab_rang, feldgroesse = {}, {}

    def _trostname(m):
        if m.division_id not in ab_rang:
            ab_rang[m.division_id] = _erster_platzierungsrang(m.division_id)
            feldgroesse[m.division_id] = trost_feldgroesse(m.division_id)
        return trostrunde_anzeige_name(m, ab_rang[m.division_id], feldgroesse[m.division_id])

    entries = []

    for m in mit_teams(Match).all():
        division = _division(m.division_id)
        if m.is_ko:
            kind, label = "KO", ko_anzeige_name(m.round_no, m.round_label)
        elif ist_trostgruppe(m):
            # Eigenes Label: die Gruppe des Teams stammt aus der Vorrunde und die interne
            # Rundennummer (211 …) ist keine Runde, die jemand lesen will.
            kind, label = "Trostrunde", (m.round_label or f"Trostrunde {m.round_no}")
        elif m.round_no >= NACH_GRUPPENPHASE_AB:
            # Platzierungsrunden. Ohne diesen Zweig landeten sie im Gruppen-Fall und
            # hießen im Ablaufplan "Gruppe A, Runde 201" – nach einer Gruppenrunde, die
            # es nicht gibt, benannt nach der Gruppe, aus der ein Team mal kam.
            kind = "Platzierung"
            label = _trostname(m)
        else:
            gruppe = m.team1.group.name if m.team1 and m.team1.group else None
            kind = "Gruppe"
            label = f"{gruppe}, Runde {m.round_no}" if gruppe else f"Runde {m.round_no}"
        entries.append({
            "start_time": m.start_time, "court": m.platz, "division": division,
            "kind": kind, "label": label, "round_no": m.round_no,
            "team1": team_display_name(m.team1, division),
            "team2": team_display_name(m.team2, division),
            "match": m,
        })

    # Nur Modi sammeln, die auch eingeschaltet sind: sonst stehen Altbestände eines
    # abgeschalteten Modus im Ablaufplan unter "Noch ohne Termin", obwohl sie in der
    # Oberfläche nirgends auftauchen und nie gespielt werden.
    if modus_aktiv("swiss_enabled"):
        # Freilose brauchen keinen Termin und gehören deshalb nicht in den Ablaufplan.
        for m in mit_teams(SwissMatch).filter(SwissMatch.team2_id.isnot(None)).all():
            division = _division(m.division_id)
            entries.append({
                "start_time": m.start_time, "court": m.platz, "division": division,
                "kind": "Schweizer System", "label": f"Runde {m.round_no}",
                "round_no": m.round_no,
                "team1": team_display_name(m.team1, division),
                "team2": team_display_name(m.team2, division),
                "match": m,
            })

    for m in (FreizeitMatch.query.all() if modus_aktiv("freizeit_enabled") else []):
        entries.append({
            "start_time": m.start_time, "court": m.platz, "division": _division(m.division_id),
            "kind": "Freizeit", "label": f"Runde {m.round_no}", "round_no": m.round_no,
            "team1": _freizeit_pair_name(m.team1_player1, m.team1_player2),
            "team2": _freizeit_pair_name(m.team2_player1, m.team2_player2),
            "match": m,
        })

    for slot in KoSlot.query.all():
        entries.append({
            "start_time": slot.start_time, "court": slot.court,
            "division": _division(slot.division_id),
            "kind": "KO-Platzhalter",
            "label": ko_anzeige_name(slot.round_no, slot.label), "round_no": slot.round_no,
            "team1": slot.team1_hint or "", "team2": slot.team2_hint or "",
            "match": None,
        })

    def _division_name(e):
        return e["division"].name if e["division"] else ""

    geplant = sorted(
        (e for e in entries if e["start_time"]),
        key=lambda e: (e["start_time"], _court_sort_key(e["court"]), _division_name(e)),
    )
    # Ohne Termin: nach Runde, damit z. B. Achtelfinale vor Finale steht.
    ohne_termin = sorted(
        (e for e in entries if not e["start_time"]),
        key=lambda e: (_division_name(e), e["round_no"], e["label"], e["team1"]),
    )
    return geplant, ohne_termin


def spielplan_nach_tagen(matches, jetzt=None):
    """Alle Spiele als Tage mit Uhrzeiten; `aktiv` ist der Tag, der zuerst offen steht.

    Das ist heute, sonst der nächste Tag mit Spielen, sonst der letzte.
    """
    jetzt = jetzt or datetime.now()
    tage = {}
    for m in sorted((m for m in matches if m.start_time),
                    key=lambda m: (m.start_time, _court_sort_key(m.court or ""), m.id)):
        tage.setdefault(m.start_time.date(), {}).setdefault(m.start_time.strftime("%H:%M"), []).append(m)
    heute = jetzt.date()
    aktiv = next((t for t in tage if t >= heute), max(tage, default=None))
    return [{
        "datum": tag,
        "name": "Heute" if tag == heute else WOCHENTAGE[tag.weekday()],
        "zeiten": list(zeiten.items()),
        "gesamt": sum(len(z) for z in zeiten.values()),
        "gespielt": sum(m.is_completed for z in zeiten.values() for m in z),
        "aktiv": tag == aktiv,
    } for tag, zeiten in tage.items()]
