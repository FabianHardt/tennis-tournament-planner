"""Ergebnisse prüfen, speichern und den Sieger bestimmen."""
from datetime import datetime

from tennis.anzeige.texte import paarung
from tennis.einstellungen import modus_aktiv

VALID_SCORING_FORMATS = {"best_of_3", "one_set", "match_tiebreak", "short_sets_4", "long_to_9"}

#: Klartext für die Eingabemaske. Das Format ist ein Hinweis darauf, wie gespielt wird –
#: auf die Siegerermittlung wirkt es sich nicht aus.
SCORING_FORMAT_NAMEN = {
    "best_of_3": "Best of 3",
    "long_to_9": "Langer Satz bis 9",
    "one_set": "1 Satz",
    "match_tiebreak": "Match-Tiebreak",
    "short_sets_4": "Kurzsets bis 4",
}


def scoring_format_name(wert):
    """Lesbarer Name eines Spielformats; unbekannte Werte bleiben, wie sie sind."""
    return SCORING_FORMAT_NAMEN.get(wert or "best_of_3", wert or "Best of 3")


VALID_RESULT_TYPES = {"normal", "walkover_team1", "walkover_team2", "retirement_team1", "retirement_team2"}


def _unvollstaendig(*saetze):
    """Fehlermeldung, wenn eine Zahl oder ein Satz davor fehlt; sonst None."""
    luecke = None
    for nr, (links, rechts) in enumerate(saetze, start=1):
        if bool(links) != bool(rechts):
            return f"Ergebnis unvollständig: Bitte in Satz {nr} beide Zahlen eintragen."
        if not links:
            luecke = luecke or nr
        elif luecke:
            return f"Ergebnis unvollständig: Satz {luecke} fehlt."
    return None


def _gleichstand(*saetze):
    """Fehlermeldung, wenn ein Satz oder das ganze Spiel unentschieden steht; sonst None."""
    bilanz = [0, 0]
    for nr, (links, rechts) in enumerate(saetze, start=1):
        if links is None or rechts is None:
            continue
        if links == rechts:
            return (f"Unentschieden ist nicht erlaubt: Satz {nr} steht {links}:{rechts}. "
                    f"Bei einem Abbruch bitte „Aufgabe“ wählen.")
        bilanz[links < rechts] += 1
    if bilanz[0] == bilanz[1]:
        return (f"Unentschieden ist nicht erlaubt: Nach Sätzen steht es {bilanz[0]}:{bilanz[1]}. "
                f"Bitte auch den entscheidenden Satz eintragen.")
    return None


def apply_match_result(match, result_type, s1_1, s1_2, s2_1=None, s2_2=None, s3_1=None, s3_2=None):
    """Validiert und speichert ein eingetragenes Ergebnis auf `match` (ein
    Objekt mit result_type/satz1..3score1/2-Feldern - Match, SwissMatch oder
    FreizeitMatch). Zentrale Stelle für Rundenverfahren und KO, damit die
    Validierungs-/Clearing-Regeln nicht pro Modus separat gepflegt werden.

    s1_1/s1_2/s2_1/s2_2/s3_1/s3_2 sind roh aus dem Formular gelesene Strings
    (bereits .strip()-t) oder None/"" für "kein Wert eingegeben". Die
    Feldnamen-Extraktion aus dem Request bleibt Sache des Aufrufers, da sie
    sich zwischen den Modi unterscheidet (flach vs. index-/id-basiert).

    Gibt bei ungültiger Eingabe eine Fehlermeldung (str) zurück, ohne `match`
    zu verändern. Bei Erfolg wird `match` direkt aktualisiert und None
    zurückgegeben - der Aufrufer übernimmt Commit sowie die genaue
    Flash-Formulierung (z.B. "Ergebnis entfernt" vs. "Ergebnis gespeichert").
    """
    if result_type not in VALID_RESULT_TYPES:
        result_type = "normal"

    if result_type != "normal":
        # Walkover/Aufgabe: Sieger steht durch result_type fest, Sätze werden geleert
        match.result_type = result_type
        for satz in (1, 2, 3):
            setattr(match, f"satz{satz}score1", None)
            setattr(match, f"satz{satz}score2", None)
        match.result_entered_at = datetime.now()
        return None

    fehler = _unvollstaendig((s1_1, s1_2), (s2_1, s2_2), (s3_1, s3_2))
    if fehler:
        return fehler

    if not s1_1:
        # Alle Felder leer -> Ergebnis vollständig löschen
        if getattr(match, "aufgerufen_am", None) and match.is_completed:
            # Sonst stünde das Spiel wieder auf seinem Platz, der längst neu vergeben sein kann.
            match.nimm_aufruf_zurueck()
        match.result_type = "normal"
        for satz in (1, 2, 3):
            setattr(match, f"satz{satz}score1", None)
            setattr(match, f"satz{satz}score2", None)
        match.result_entered_at = None
        return None

    try:
        i1, i2 = int(s1_1), int(s1_2)
        i3 = int(s2_1) if s2_1 else None
        i4 = int(s2_2) if s2_2 else None
        i5 = int(s3_1) if s3_1 else None
        i6 = int(s3_2) if s3_2 else None
        for val in (i1, i2, i3, i4, i5, i6):
            if val is not None and not 0 <= val <= 99:
                raise ValueError
    except (TypeError, ValueError):
        return "Bitte nur ganze Zahlen von 0 bis 99 eingeben."

    fehler = _gleichstand((i1, i2), (i3, i4), (i5, i6))
    if fehler and not modus_aktiv("draws_allowed"):
        return fehler

    match.result_type = "normal"
    match.satz1score1, match.satz1score2 = i1, i2
    match.satz2score1, match.satz2score2 = i3, i4
    match.satz3score1, match.satz3score2 = i5, i6
    # Ortszeit wie start_time – mit utcnow läge "vor X Minuten" zwei Stunden daneben.
    match.result_entered_at = datetime.now()
    return None


def ergebnis_stand(match):
    """Das Ergebnis als Text, wie es das Eingabeformular beim Öffnen gezeigt hat."""
    saetze = [getattr(match, f"satz{satz}score{seite}") for satz in (1, 2, 3) for seite in (1, 2)]
    return "|".join([match.result_type or "normal"]
                    + ["" if wert is None else str(wert) for wert in saetze])


def uebernimm_ergebnis(match, form, feldname):
    """Trägt das Ergebnis eines Spiels aus einem Sammelformular ein.

    Angefasst wird nur, was in diesem Formular auch geändert wurde: das Spiel muss
    enthalten sein und vom mitgeschickten `stand_<id>` abweichen. Sonst überschreibt eine
    länger offene Seite Ergebnisse, die inzwischen jemand anderes eingetragen hat.

    `feldname(satz, seite)` liefert den Namen des Eingabefelds. Rückgabe wie bei
    `apply_match_result`.
    """
    saetze = [form.get(feldname(satz, seite)) for satz in (1, 2, 3) for seite in (1, 2)]
    result_type = form.get(f"result_type_{match.id}")
    if result_type is None and all(wert is None for wert in saetze):
        return None
    result_type = result_type or "normal"
    saetze = [(wert or "").strip() for wert in saetze]
    if form.get(f"stand_{match.id}") == "|".join([result_type] + saetze):
        return None
    return apply_match_result(match, result_type, *saetze)


def speichere_ergebnisse(matches, form, teilnehmer):
    """Ergebnisse einer Runde übernehmen und `games_played` mitführen.

    `teilnehmer(match)` liefert die Teams oder Spieler, deren Zähler betroffen ist.
    Gibt die Fehlermeldungen zurück; gültige Ergebnisse sind trotzdem übernommen.
    """
    fehler = []
    for m in matches:
        vorher = m.is_played
        meldung = uebernimm_ergebnis(
            m, form, lambda satz, seite: f"satz{satz}score{seite}_{m.id}")
        if meldung:
            fehler.append(f"{paarung(m)}: {meldung}")
            continue
        adjust_games_played(teilnehmer(m), vorher, m.is_played)
    return fehler


def adjust_games_played(participants, had_result, now_has_result):
    """Erhöht/verringert `games_played` für jeden übergebenen Teilnehmer
    (Team oder Player - beide haben ein games_played-Feld), abhängig vom
    Übergang zwischen "kein Ergebnis" und "Ergebnis vorhanden". Gemeinsame
    Buchführungslogik für Swiss (pro Team) und Freizeit (pro Spieler) -
    vormals zweimal unabhängig mit identischer Increment/Decrement-Logik
    implementiert. `None`-Einträge in `participants` werden ignoriert.
    """
    if had_result and not now_has_result:
        for p in participants:
            if p:
                p.games_played = max(0, (p.games_played or 0) - 1)
    elif not had_result and now_has_result:
        for p in participants:
            if p:
                p.games_played = (p.games_played or 0) + 1


def match_winner_loser(match, scoring_format="best_of_3"):
    """Gibt (Sieger-Team, Verlierer-Team) als Team-Objekte zurück, oder None
    wenn kein eindeutiger Sieger feststeht (noch nicht gespielt ODER
    unentschieden - z.B. 1:1 Sätze). Zentrale Stelle für KO-Bracket-
    Advancement, ersetzt vormals mehrere unabhängige, teils
    scoring-format-blinde Sieger-Ermittlungen."""
    result = determine_winner(match, scoring_format)
    if result["winner"] == "team1":
        return match.team1, match.team2
    if result["winner"] == "team2":
        return match.team2, match.team1
    return None


def determine_winner(match, scoring_format="best_of_3"):
    """
    Bestimmt den Sieger eines Matches basierend auf result_type und scoring_format.

    Rückgabe-Dict:
      winner:           'team1' | 'team2' | 'draw' | None (nicht gespielt)
      is_walkover:      bool
      team1_set_wins:   int  (gewonnene Sätze)
      team2_set_wins:   int
      team1_games:      int  (Summe der Spielpunkte/Games)
      team2_games:      int
    """
    result_type = (getattr(match, "result_type", None) or "normal")
    if result_type in ("walkover_team1", "retirement_team1", "bye"):
        return {"winner": "team1", "is_walkover": True,
                "team1_set_wins": 0, "team2_set_wins": 0,
                "team1_games": 0, "team2_games": 0}
    if result_type in ("walkover_team2", "retirement_team2"):
        return {"winner": "team2", "is_walkover": True,
                "team1_set_wins": 0, "team2_set_wins": 0,
                "team1_games": 0, "team2_games": 0}

    if match.satz1score1 is None or match.satz1score2 is None:
        return {"winner": None, "is_walkover": False,
                "team1_set_wins": 0, "team2_set_wins": 0,
                "team1_games": 0, "team2_games": 0}

    s1_1, s1_2 = match.satz1score1, match.satz1score2
    s2_1 = getattr(match, "satz2score1", None)
    s2_2 = getattr(match, "satz2score2", None)
    s3_1 = getattr(match, "satz3score1", None)
    s3_2 = getattr(match, "satz3score2", None)

    # Gewertet wird immer gleich: jeder eingetragene Satz zählt, wer mehr Sätze holt,
    # gewinnt. Das Format der Kategorie beschreibt, *wie* gespielt wird – nicht, wer
    # gewinnt. Früher entschied es mit: bei "langer Satz bis 9" zählte ausschließlich
    # Satz 1. Wurde eine Partie dann doch über drei Sätze gespielt und so eingetragen,
    # erklärte die App die Verliererin zur Siegerin und schaltete sie in die nächste
    # Runde weiter. Genau das ist im Damen-Halbfinale passiert.
    t1_sw = t2_sw = t1_g = t2_g = 0
    for s1, s2 in [(s1_1, s1_2), (s2_1, s2_2), (s3_1, s3_2)]:
        if s1 is not None and s2 is not None:
            t1_g += s1; t2_g += s2
            if s1 > s2:
                t1_sw += 1
            elif s2 > s1:
                t2_sw += 1

    if t1_sw > t2_sw:
        winner = "team1"
    elif t2_sw > t1_sw:
        winner = "team2"
    else:
        winner = "draw"

    return {"winner": winner, "is_walkover": False,
            "team1_set_wins": t1_sw, "team2_set_wins": t2_sw,
            "team1_games": t1_g, "team2_games": t2_g}


def spielformat(match, division):
    """Das Format, in dem diese Partie gespielt wurde.

    KO-Spiele laufen oft kürzer als die Gruppenphase – wer das ignoriert, hält einen
    langen Satz bis 9 für einen abgebrochenen Satz bis 6.
    """
    if division is None:
        return "best_of_3"
    if getattr(match, "is_ko", False):
        return division.effective_ko_scoring_format or "best_of_3"
    return division.scoring_format or "best_of_3"
