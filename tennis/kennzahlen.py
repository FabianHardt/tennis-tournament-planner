"""Zahlen zum Turnier – für die Startseite und die Anzeigetafel.

Der zentrale Fallstrick steckt in `determine_winner`: die Funktion zählt jeden Satz als
Games. Ein Match-Tiebreak 10:8 wäre damit ein Marathon, obwohl er zehn Minuten dauert.
Deshalb rechnen die Kennzahlen hier nicht über `determine_winner`, sondern über
`saetze()`, das den Match-Tiebreak eigens kennzeichnet.
"""
from collections import Counter
from datetime import datetime

from tennis.anzeige import texte, uebersicht
from tennis.planung import vorgaben
from tennis.einstellungen import einstellung, einstellung_datum, modus_aktiv, plaetze_stufe, turnierjahr
from tennis.models import Division, Match, Player, SwissMatch, Team
from tennis.wertung.ergebnisse import spielformat

#: Auf wie viel ein regulärer Satz im jeweiligen Format gespielt wird. Bestimmt, was
#: als "zu Null" (Brezel) und was als Tiebreak-Satz gilt.
SATZLAENGE = {
    "best_of_3": 6,
    "one_set": 6,
    "match_tiebreak": 6,
    "short_sets_4": 4,
    "long_to_9": 9,
}


def saetze(match, fmt):
    """Die gespielten Sätze als [(punkte1, punkte2, ist_match_tiebreak)].

    Ein Match-Tiebreak ersetzt den dritten Satz. Er zählt für die Games-Statistik als
    1:0 – zehn gewonnene Punkte sind keine zehn Spiele – und kann nie eine Brezel sein.

    Ein zweistelliger Wert allein reicht als Erkennungsmerkmal nicht: beim langen Satz
    bis 9 ist 10:9 der reguläre Tiebreak dieses Satzes und damit ein ganz normaler
    Satzgewinn. Deshalb wird der zum Format passende Tiebreak-Stand ausgenommen.
    """
    laenge = SATZLAENGE.get(fmt, 6)
    roh = [
        (match.satz1score1, match.satz1score2),
        (getattr(match, "satz2score1", None), getattr(match, "satz2score2", None)),
        (getattr(match, "satz3score1", None), getattr(match, "satz3score2", None)),
    ]
    ergebnis = []
    for nr, (s1, s2) in enumerate(roh, start=1):
        if s1 is None or s2 is None:
            continue
        regulaerer_tiebreak = max(s1, s2) == laenge + 1 and min(s1, s2) == laenge
        ist_mtb = ((nr == 3 and fmt == "match_tiebreak")
                   or (max(s1, s2) >= 10 and not regulaerer_tiebreak))
        ergebnis.append((s1, s2, ist_mtb))
    return ergebnis


def _gewertete_partien():
    """Alle Partien mit echtem Ergebnis, je mit Kategorie und Format.

    Kampflose Siege und Aufgaben bleiben draußen: ihre Satzzahlen sind keine
    gespielten Sätze und würden jede Score-Kennzahl verfälschen.
    """
    divisionen = {d.id: d for d in Division.query.all()}
    partien = []
    for modell in (Match, SwissMatch):
        for m in modell.query.all():
            if (getattr(m, "result_type", None) or "normal") != "normal":
                continue
            division = divisionen.get(m.division_id)
            fmt = spielformat(m, division)
            gespielt = saetze(m, fmt)
            if not gespielt:
                continue
            partien.append({"match": m, "division": division, "fmt": fmt,
                            "saetze": gespielt})
    return partien


def _games(gespielt):
    """Gespielte Spiele (Games) einer Partie; der Match-Tiebreak zählt als eines."""
    return sum(1 if mtb else s1 + s2 for s1, s2, mtb in gespielt)


def _teamnamen(m, division):
    return (texte.team_display_name(getattr(m, "team1", None), division),
            texte.team_display_name(getattr(m, "team2", None), division))


def _satz_text(gespielt):
    return " / ".join(f"{s1}:{s2}" for s1, s2, _ in gespielt)


def _stichtag():
    """Der Turnierbeginn – Altersklassen beziehen sich darauf, nicht auf heute."""
    return einstellung_datum("tournament_start_date")


def _spieler_in_teams():
    """Nur wer in einem Team steht, spielt auch mit."""
    ids = set()
    for t in Team.query.all():
        ids.update(i for i in (t.player1_id, t.player2_id, t.player3_id) if i)
    return Player.query.filter(Player.id.in_(ids)).all() if ids else []


def _karte(key, titel, wert, untertitel=None):
    return {"key": key, "titel": titel, "wert": wert,
            "untertitel": untertitel}


def termine(jetzt=None):
    """Feste Termine des Turniers: aus der Konfiguration und aus den Kategorien.

    Die Konfiguration nimmt eine Zeile je Termin im Format `TT.MM. HH:MM | Text`
    (z. B. `16.08. 18:00 | Siegerehrung & Grillen`). Eine Zeile, die nicht passt,
    wird nicht verworfen, sondern als reiner Text übernommen – lieber ein Termin
    ohne Uhrzeit als ein stillschweigend verschluckter Hinweis.

    Das Jahr steht bewusst nicht im Format: es ergibt sich aus dem Turnierbeginn.
    """
    jetzt = jetzt or datetime.now()
    jahr = (_stichtag() or jetzt.date()).year
    eintraege = []

    for zeile in einstellung("startseite_termine").splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue
        wann, _, text = zeile.partition("|")
        wann, text = wann.strip(), text.strip()
        if not text:  # kein Trenner: die ganze Zeile ist der Text
            eintraege.append({"zeitpunkt": None, "datum": "", "uhrzeit": "",
                              "text": zeile, "vorbei": False})
            continue
        zeitpunkt, mit_uhrzeit = None, False
        for muster, hat_zeit in (("%d.%m. %H:%M", True), ("%d.%m.%Y %H:%M", True),
                                 ("%d.%m.%Y", False), ("%d.%m.", False)):
            try:
                roh = datetime.strptime(wann, muster)
            except ValueError:
                continue
            zeitpunkt = roh.replace(year=jahr) if roh.year == 1900 else roh
            mit_uhrzeit = hat_zeit
            break
        eintraege.append({
            "zeitpunkt": zeitpunkt,
            "datum": zeitpunkt.strftime("%d.%m.") if zeitpunkt else wann,
            "uhrzeit": zeitpunkt.strftime("%H:%M") if zeitpunkt and mit_uhrzeit else "",
            "text": text,
            "vorbei": bool(zeitpunkt and zeitpunkt < jetzt),
        })

    # Die Finaltermine sind angekündigt und stehen fest – sie gehören dazu.
    for d in Division.query.filter(Division.finale_start.isnot(None)).order_by(
            Division.finale_start).all():
        eintraege.append({
            "zeitpunkt": d.finale_start,
            "datum": d.finale_start.strftime("%d.%m."),
            "uhrzeit": d.finale_start.strftime("%H:%M"),
            "text": f"Finale {d.name}",
            "vorbei": d.finale_start < jetzt,
        })

    # Termine ohne Zeitpunkt ans Ende, sonst chronologisch.
    eintraege.sort(key=lambda e: (e["zeitpunkt"] is None, e["zeitpunkt"] or datetime.max))
    return eintraege


def kennzahlen(jetzt=None):
    """Die Kennzahlen-Karten, nur die mit Daten.

    Rückgabe je Karte: `{key, titel, wert, untertitel}`. Die Startseite zeigt
    alle, die Anzeigetafel rotiert drei bis vier je Slide.
    """
    jetzt = jetzt or datetime.now()
    partien = _gewertete_partien()
    karten = []

    # --- Umfang ---------------------------------------------------------------
    gesamt_geplant = Match.query.count() + SwissMatch.query.count()
    gespielt_heute = sum(1 for p in partien
                         if p["match"].start_time
                         and p["match"].start_time.date() == jetzt.date())
    if partien:
        karten.append(_karte(
            "spiele", "Spiele gespielt", len(partien),
            f"davon {gespielt_heute} heute" if gespielt_heute else None))

        alle_saetze = sum(len(p["saetze"]) for p in partien)
        karten.append(_karte("saetze", "Sätze gespielt", alle_saetze))

        alle_games = sum(_games(p["saetze"]) for p in partien)
        karten.append(_karte("games", "Games geschlagen", f"{alle_games:,}".replace(",", ".")))

    if gesamt_geplant:
        anteil = round(len(partien) / gesamt_geplant * 100)
        karten.append(_karte("fortschritt", "Turnier-Fortschritt", f"{anteil} %",
                             f"{len(partien)} von {gesamt_geplant} Spielen"))

    # --- Ausreißer ------------------------------------------------------------
    if partien:
        marathon = max(partien, key=lambda p: _games(p["saetze"]))
        t1, t2 = _teamnamen(marathon["match"], marathon["division"])
        karten.append(_karte(
            "marathon", "Marathon-Match", f"{_games(marathon['saetze'])} Games",
            f"{t1} – {t2} · {_satz_text(marathon['saetze'])}"))

    # Der kürzeste Prozess ist nur innerhalb desselben Formats vergleichbar: ein
    # Kurzsatz bis 4 ist zwangsläufig kürzer als zwei Sätze bis 6.
    vollstaendig = [p for p in partien if p["fmt"] == "best_of_3" and len(p["saetze"]) >= 2]
    if vollstaendig:
        kurz = min(vollstaendig, key=lambda p: _games(p["saetze"]))
        t1, t2 = _teamnamen(kurz["match"], kurz["division"])
        karten.append(_karte(
            "kurz", "Kürzester Prozess", f"{_games(kurz['saetze'])} Games",
            f"{t1} – {t2} · {_satz_text(kurz['saetze'])}"))

    # --- Muster im Ergebnis ---------------------------------------------------
    brezeln = 0
    tiebreaks = 0
    tiebreak_sieger = Counter()
    for p in partien:
        laenge = SATZLAENGE.get(p["fmt"], 6)
        for s1, s2, mtb in p["saetze"]:
            if mtb:
                continue
            if min(s1, s2) == 0 and max(s1, s2) == laenge:
                brezeln += 1
            # Ein Tiebreak-Satz geht eine Runde über die reguläre Länge hinaus.
            if max(s1, s2) == laenge + 1 and min(s1, s2) == laenge:
                tiebreaks += 1
                gewinner = 0 if s1 > s2 else 1
                name = _teamnamen(p["match"], p["division"])[gewinner]
                tiebreak_sieger[name] += 1
    if brezeln:
        karten.append(_karte("brezel", "Brezeln", brezeln, "Sätze zu Null"))
    if tiebreaks:
        karten.append(_karte("tiebreaks", "Tiebreaks", tiebreaks))
        name, anzahl = tiebreak_sieger.most_common(1)[0]
        karten.append(_karte(
            "tiebreak_koenig", "Tiebreak-Könige", name,
            "1 gewonnener Tiebreak" if anzahl == 1 else f"{anzahl} gewonnene Tiebreaks"))

    comebacks = 0
    for p in partien:
        if len(p["saetze"]) < 2:
            continue
        erster = p["saetze"][0]
        satz_siege = [0, 0]
        for s1, s2, _ in p["saetze"]:
            satz_siege[0 if s1 > s2 else 1] += 1
        sieger = 0 if satz_siege[0] > satz_siege[1] else 1
        verlor_ersten = (erster[0] < erster[1]) if sieger == 0 else (erster[1] < erster[0])
        if verlor_ersten:
            comebacks += 1
    if comebacks:
        karten.append(_karte("comebacks", "Comebacks", comebacks,
                             "Sieg nach verlorenem ersten Satz"))

    # --- Menschen und Plätze --------------------------------------------------
    einsaetze = Counter()
    for p in partien:
        for team in (getattr(p["match"], "team1", None), getattr(p["match"], "team2", None)):
            if team is not None:
                einsaetze[texte.team_display_name(team, p["division"])] += 1
    if einsaetze:
        name, anzahl = einsaetze.most_common(1)[0]
        karten.append(_karte("dauerbrenner", "Dauerbrenner", name,
                             ("1 Spiel bestritten" if anzahl == 1 else f"{anzahl} Spiele bestritten")))

    # Nur Uhrzeiten, keine Daten: auf der Tafel steht sonst ein fremder Spieltag.
    zeiten = [m.start_time for m in Match.query.filter(Match.start_time.isnot(None)).all()]
    zeiten += [m.start_time for m in SwissMatch.query.filter(SwissMatch.start_time.isnot(None)).all()]
    zeiten = [z for z in zeiten if vorgaben.get_tournament_day_window(z)]
    if zeiten:
        frueh = min(zeiten, key=lambda z: (z.hour, z.minute))
        spaet = max(zeiten, key=lambda z: (z.hour, z.minute))
        karten.append(_karte("frueh", "Frühaufsteher", frueh.strftime("%H:%M") + " Uhr",
                             "früheste Anspielzeit"))
        karten.append(_karte("spaet", "Nachteule", spaet.strftime("%H:%M") + " Uhr",
                             "späteste Anspielzeit"))

    if plaetze_stufe() == "immer":
        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        plaetze = Counter(e["court"] for e in geplant + ohne_termin
                          if e["kind"] != "KO-Platzhalter" and e["court"])
        if plaetze:
            court, anzahl = plaetze.most_common(1)[0]
            karten.append(_karte("platz", "Heißester Platz", court,
                                 f"{anzahl} Spiele"))

    spieler = _spieler_in_teams()
    vereine = {(p.club_name or "").strip().lower() for p in spieler}
    vereine.discard("")
    if vereine:
        karten.append(_karte("vereine", "Vereine", len(vereine),
                             "aus der ganzen Region"))

    jahr = turnierjahr()
    alter = [a for a in (p.get_age(jahr) for p in spieler) if a is not None]
    if alter:
        karten.append(_karte("durchschnittsalter", "Durchschnittsalter",
                             f"{round(sum(alter) / len(alter))} Jahre"))
        karten.append(_karte("erfahrung", "Zusammen", f"{sum(alter):,}".replace(",", ".") + " Jahre",
                             "Lebenserfahrung am Netz"))

    # Alterssumme des Teams – in Ü-Kategorien ist genau das die maßgebliche Größe,
    # deshalb darf der Teamname hier stehen.
    team_alter = []
    for t in Team.query.all():
        mitglieder = [p for p in (t.player1, t.player2, t.player3) if p]
        werte = [p.get_age(jahr) for p in mitglieder]
        if mitglieder and all(w is not None for w in werte):
            team_alter.append((sum(werte), texte.team_display_name(t, t.division)))
    if len(team_alter) >= 2:
        aeltestes = max(team_alter)
        juengstes = min(team_alter)
        karten.append(_karte("aeltestes_team", "Höchste Alterssumme",
                             f"{aeltestes[0]} Jahre", aeltestes[1]))
        karten.append(_karte("juengstes_team", "Niedrigste Alterssumme",
                             f"{juengstes[0]} Jahre", juengstes[1]))

    return karten
