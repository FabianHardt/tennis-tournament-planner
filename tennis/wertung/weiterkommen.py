"""Wer ist sicher in der Endrunde, und was fehlt den anderen noch?

Durchgespielt werden Sieg und Niederlage (wenn erlaubt auch Unentschieden) in jedem offenen
Gruppenspiel. Wie hoch es ausgeht, ist unbekannt: Hängt ein Platz an Sätzen oder Spielen,
gilt er als offen.
"""
import re
from dataclasses import dataclass
from itertools import product
from types import SimpleNamespace

from tennis.anzeige import texte
from tennis.einstellungen import modus_aktiv
from tennis.models import Group, KoSlot, Match, Team
from tennis.wertung import phasen, tabellen
from tennis.wertung.ergebnisse import spielformat
from tennis.wertung.phasen import freilos_hinweise, freilose, gruppenphase_filter

SICHER, UNMOEGLICH, OFFEN = "sicher", "unmoeglich", "offen"

#: Mehr Ausgänge je Gruppe werden nicht durchgespielt, damit die Seiten schnell bleiben.
#: Das sind acht offene Spiele, mit Unentschieden fünf.
HOECHSTENS_AUSGAENGE = 256

_SIEG, _REMIS, _NIEDERLAGE = 2, 1, 0


@dataclass
class Lage:
    status: str
    bester: int       # bestmöglicher Gruppenplatz
    schlechtester: int
    offene: int = 0   # eigene offene Spiele
    #: So viele Siege reichen auf jeden Fall, None wenn auch alle nicht reichen.
    siege_noetig: int | None = None
    #: Beim letzten Spiel reicht auch ein Unentschieden.
    remis_reicht: bool = False
    #: Auch wenn alle eigenen Spiele gewonnen werden, kann es an Sätzen oder Spielen hängen.
    saetze_entscheiden: bool = False
    #: Auch mit lauter Siegen kann es wegen der anderen Spiele nicht reichen.
    braucht_hilfe: bool = False


def lagen(division):
    """{team_id: Lage} für alle Gruppen der Kategorie, die sich sicher beurteilen lassen."""
    gruppen = _gruppen(division)
    if not gruppen:
        return {}
    ergebnis = {}
    for team_ids in gruppen.values():
        ergebnis.update(_gruppenlage(division, team_ids))
    return ergebnis


def kennzeichen(division):
    """{team_id: SICHER oder UNMOEGLICH} für die Tabelle; was offen ist, fehlt."""
    im_ko = _teams_im_ko(division)
    if im_ko:
        im_ko |= {t.id for t in freilose(division.id)}
        # Nach dem Auslosen gilt, wer wirklich spielt, auch nach Änderungen von Hand.
        return {t.id: SICHER if t.id in im_ko else UNMOEGLICH
                for t in Team.query.filter_by(division_id=division.id) if t.group_id}
    return {tid: lage.status for tid, lage in lagen(division).items() if lage.status != OFFEN}


def ausblick(team):
    """Aussichten eines Teams für „Mein Spielplan“: {"satz": …, "wege": […]} oder None."""
    division = team.division
    if division is None or team.group is None or team.zurueckgezogen_am:
        return None
    if im_ko := _teams_im_ko(division):
        mit_freilos = freilose(division.id)
        if team not in mit_freilos or team.id in im_ko:
            return None
        runde, danach = (("Achtelfinale", "Viertelfinale") if phasen.ist_zwoelferfeld(division.id)
                         else ("Viertelfinale", "Halbfinale"))
        satz = (f"Du hast im {runde} ein Freilos und stehst" if texte.is_singles_division(division)
                else f"Ihr habt im {runde} ein Freilos und steht")
        hinweis = dict(zip(mit_freilos, freilos_hinweise(division.id))).get(team)
        return {"satz": f"{satz} direkt im {danach}.", "wege": _wege(division, [(f"Ab dem {danach}", hinweis)])}
    gruppen = _gruppen(division)
    if team.group_id not in gruppen:
        return None
    lage = _gruppenlage(division, gruppen[team.group_id]).get(team.id)
    breite = division.ko_per_group or 2
    plaetze = range(1, breite + 1)
    if lage:
        plaetze = range(lage.bester, min(lage.schlechtester, breite) + 1)
    satz = None
    if lage:
        satz = _satz(lage, texte.is_singles_division(division))
        if lage.status == UNMOEGLICH:
            satz += _danach(lage, _groessen_ohne_rueckzug(gruppen, breite), breite,
                            texte.is_singles_division(division))
    wege = _wege(division, _einstiege(len(gruppen), breite, team.group.name, plaetze))
    return {"satz": satz, "wege": wege} if satz or wege else None


def _teams_im_ko(division):
    return {tid for m in Match.query.filter_by(division_id=division.id, is_ko=True)
            for tid in (m.team1_id, m.team2_id)}


def _gruppen(division):
    """{group_id: [team_id, …]}, leer wenn aus den Gruppen keine Endrunde entstehen kann."""
    if not modus_aktiv("ko_enabled"):
        return {}
    gruppen = {g.id: [] for g in Group.query.filter_by(division_id=division.id)}
    for team in Team.query.filter_by(division_id=division.id):
        if team.group_id in gruppen:
            gruppen[team.group_id].append(team.id)
    breite = division.ko_per_group or 2
    if not phasen.endrunde_moeglich(len(gruppen), breite) or any(len(ids) < breite for ids in gruppen.values()):
        return {}
    return gruppen


def _ohne_endrunde(team_ids):
    return {t.id for t in Team.query.filter(Team.id.in_(team_ids), Team.ohne_endrunde)}


def _groessen_ohne_rueckzug(gruppen, breite):
    """Wie viele Teams je Gruppe noch spielen, siehe `ko.trost_paarungen`."""
    return [max(len(ids) - len(_ohne_endrunde(ids)), breite) for ids in gruppen.values()]


def _gruppenlage(division, team_ids):
    """{team_id: Lage} einer Gruppe, leer wenn der Spielplan unvollständig oder zu offen ist."""
    breite = division.ko_per_group or 2
    raus = _ohne_endrunde(team_ids)
    if len(team_ids) - len(raus) <= breite:
        return {tid: Lage(UNMOEGLICH, len(team_ids), len(team_ids)) if tid in raus else Lage(SICHER, 1, len(team_ids))
                for tid in team_ids}
    eigene = set(team_ids)
    spiele = Match.query.filter(
        Match.division_id == division.id, gruppenphase_filter(),
        Match.team1_id.in_(eigene) | Match.team2_id.in_(eigene)).all()
    paare = {frozenset((m.team1_id, m.team2_id)) for m in spiele}
    # Fehlt eine Paarung oder spielt jemand gegen eine andere Gruppe, stimmt „sicher“ nicht.
    if (any(not paar <= eigene for paar in paare)
            or len(paare) != len(eigene) * (len(eigene) - 1) // 2):
        return {}

    gespielt = [m for m in spiele if m.is_completed]
    offen = [m for m in spiele if not m.is_completed]
    tabelle = tabellen.compute_standings(division.id, team_ids=team_ids, matches=gespielt)
    if not offen:
        return {z.team_id: Lage(SICHER if platz <= breite else UNMOEGLICH, platz, platz)
                for platz, z in enumerate(tabelle, 1)}
    tabelle = [z for z in tabelle if z.team_id not in raus]

    ausgaenge = ("team1", "draw", "team2") if modus_aktiv("draws_allowed") else ("team1", "team2")
    if len(ausgaenge) ** len(offen) > HOECHSTENS_AUSGAENGE:
        return {}

    format_ = spielformat(None, division)
    # Je Team und Ausgang: (eigene Ergebnisse, bester Platz, schlechtester Platz)
    verlauf = {z.team_id: [] for z in tabelle}
    for ausgang in product(ausgaenge, repeat=len(offen)):
        eigene_punkte = {tid: [] for tid in team_ids}
        for spiel, sieger in zip(offen, ausgang):
            punkte1 = {"team1": _SIEG, "draw": _REMIS, "team2": _NIEDERLAGE}[sieger]
            eigene_punkte[spiel.team1_id].append(punkte1)
            eigene_punkte[spiel.team2_id].append(_SIEG - punkte1)
        gedacht = [_gedachtes_spiel(m, sieger) for m, sieger in zip(offen, ausgang)]
        for tid, (bester, schlechtester) in _platzspannen(
                tabelle, gespielt, gedacht, eigene_punkte, format_).items():
            verlauf[tid].append((eigene_punkte[tid], bester, schlechtester))
    return ({tid: _bewerte(faelle, breite) for tid, faelle in verlauf.items()}
            | {tid: Lage(UNMOEGLICH, len(team_ids), len(team_ids)) for tid in raus})


def _gedachtes_spiel(match, sieger):
    ergebnis = ({"result_type": "normal", "satz1score1": 0, "satz1score2": 0} if sieger == "draw"
                else {"result_type": f"walkover_{sieger}"})
    return SimpleNamespace(team1_id=match.team1_id, team2_id=match.team2_id, **ergebnis)


def _platzspannen(tabelle, gespielt, gedacht, eigene_punkte, format_):
    """{team_id: (bester, schlechtester Platz)}, wenn die offenen Spiele so ausgehen."""
    nach_punkten = {}
    for zeile in tabelle:
        punkte = zeile.points + sum(eigene_punkte[zeile.team_id])
        nach_punkten.setdefault(punkte, []).append(zeile)
    spannen, davor = {}, 0
    for _, gleiche in sorted(nach_punkten.items(), reverse=True):
        kriterien, bekannt = {}, {}
        if len(gleiche) > 1:
            ids = {z.team_id for z in gleiche}
            h2h = tabellen._h2h_stats(ids, gespielt + gedacht, format_)
            direkt_offen = {tid for m in gedacht if m.team1_id in ids and m.team2_id in ids
                            for tid in (m.team1_id, m.team2_id)}
            for z in gleiche:
                kriterien[z.team_id] = tabellen.rangkriterien(z, h2h)
                bekannt[z.team_id] = (True, z.team_id not in direkt_offen,
                                      not eigene_punkte[z.team_id])
        for z in gleiche:
            vergleiche = [_steht_vor(z.team_id, a.team_id, kriterien, bekannt)
                          for a in gleiche if a is not z]
            spannen[z.team_id] = (davor + 1 + vergleiche.count(False),
                                  davor + len(gleiche) - vergleiche.count(True))
        davor += len(gleiche)
    return spannen


def _steht_vor(a, b, kriterien, bekannt):
    """True oder False, wenn feststeht, wer von zwei punktgleichen Teams vorn liegt, sonst None."""
    for wert_a, wert_b, sicher_a, sicher_b in zip(kriterien[a], kriterien[b], bekannt[a], bekannt[b]):
        if not (sicher_a and sicher_b):
            return None
        if wert_a != wert_b:
            return wert_a < wert_b
    return None


def _bewerte(faelle, breite):
    bester = min(b for _, b, _ in faelle)
    schlechtester = max(s for _, _, s in faelle)
    offene = len(faelle[0][0])
    if schlechtester <= breite:
        return Lage(SICHER, bester, schlechtester, offene)
    if bester > breite:
        return Lage(UNMOEGLICH, bester, schlechtester, offene)

    def reicht(bedingung):
        return all(s <= breite for eigene, _, s in faelle if bedingung(eigene))

    siege_noetig = next((n for n in range(1, offene + 1)
                         if reicht(lambda eigene: eigene.count(_SIEG) >= n)), None)
    beste = [(b, s) for eigene, b, s in faelle if eigene.count(_SIEG) == offene]
    return Lage(
        OFFEN, bester, schlechtester, offene, siege_noetig,
        remis_reicht=offene == 1 and siege_noetig == 1
        and any(eigene == [_REMIS] for eigene, _, _ in faelle)
        and reicht(lambda eigene: eigene[0] >= _REMIS),
        saetze_entscheiden=any(b <= breite < s for b, s in beste),
        braucht_hilfe=any(b > breite for b, _ in beste))


def _satz(lage, einzel):
    def form(du, ihr):
        return du if einzel else ihr

    if lage.status == SICHER:
        return form("Du bist sicher in der Endrunde.", "Ihr seid sicher in der Endrunde.")
    if lage.status == UNMOEGLICH:
        return "Die Endrunde ist nicht mehr möglich."
    if lage.siege_noetig:
        weiter = form("bist du sicher weiter.", "seid ihr sicher weiter.")
        if lage.offene == 1:
            womit = "einem Sieg oder Unentschieden" if lage.remis_reicht else "einem Sieg"
            return f"Mit {womit} im letzten Spiel {weiter}"
        siege = "einem Sieg" if lage.siege_noetig == 1 else f"{lage.siege_noetig} Siegen"
        return f"Mit {siege} in den letzten {lage.offene} Spielen {weiter}"
    if not lage.offene:
        satz = form("Deine Gruppenspiele sind vorbei. Du kannst",
                    "Eure Gruppenspiele sind vorbei. Ihr könnt")
        satz += " es noch schaffen, das entscheidet sich in den anderen Spielen."
    elif lage.braucht_hilfe:
        satz = form("Du kannst es noch schaffen, brauchst",
                    "Ihr könnt es noch schaffen, braucht")
        satz += " aber Hilfe aus den anderen Spielen."
    else:
        siege = ("einem Sieg im letzten Spiel" if lage.offene == 1
                 else f"Siegen in den letzten {lage.offene} Spielen")
        return (f"Mit {siege} {form('kannst du', 'könnt ihr')} es schaffen. Bei gleichen Punkten "
                "entscheidet dann das Satzverhältnis.")
    if lage.saetze_entscheiden:
        satz += " Bei gleichen Punkten entscheidet dann das Satzverhältnis."
    return satz


def _danach(lage, gruppengroessen, breite, einzel):
    """Wie es ohne Endrunde weitergeht, nach denselben Regeln wie `ko.trost_paarungen`."""
    uebrige = sum(gruppengroessen) - breite * len(gruppengroessen)
    if uebrige < 2:
        return ""
    fuer_wen = "dich" if einzel else "euch"
    felder = phasen.trostfelder(gruppengroessen, breite)
    letzter = (felder + 1) * breite
    if not felder or lage.schlechtester <= letzter:
        return f" Für {fuer_wen} geht es in der Trostrunde weiter."
    if lage.bester > letzter and uebrige - felder * breite * len(gruppengroessen) < 2:
        return ""
    return f" Für {fuer_wen} geht es mit Spielen um die weiteren Plätze weiter."


def _einstiege(anzahl_gruppen, breite, gruppe, plaetze):
    """[(Überschrift, Platzhalter im Tableau)] für die Gruppenplätze."""
    if anzahl_gruppen != 3:
        return [(_als_platz(platz), f"{platz}. {gruppe}") for platz in plaetze]
    hinweise = {1: ["Bester Gruppensieger", "Zweitbester Gruppensieger", "Drittbester Gruppensieger"],
                2: ["Gruppenzweiter"]}
    if breite == 4:
        oben, unten = "Gruppenzweiter oder Gruppendritter", "Gruppendritter oder Gruppenvierter"
        hinweise |= {2: ["Bester Gruppenzweiter", oben], 3: [oben, unten], 4: [unten]}
    return [(_als_platz(platz) if " oder " in h or " " not in h else f"Als {h[0].lower()}{h[1:]}", h)
            for platz in plaetze for h in hinweise[platz]]


def _wege(division, einstiege):
    """Je Einstieg die reservierten Termine bis zum Finale.

    [{"platz": "Als Gruppenerster", "runden": [("Viertelfinale", datetime), …]}, …]
    """
    from tennis.routes.ko import ko_bracket_plan

    termine = {s.label: s.start_time for s in KoSlot.query.filter_by(division_id=division.id)
               if s.start_time}
    if not termine:
        return []
    # Gruppenzweite können bei drei Gruppen in beiden Viertelfinals landen.
    ziele = {}
    for spiel in ko_bracket_plan(division):
        for hinweis in {spiel["team1_hint"], spiel["team2_hint"]}:
            ziele.setdefault(hinweis, []).append(spiel["label"])
    wege = []
    for ueberschrift, hinweis in einstiege:
        for label in ziele.get(hinweis, ()):
            runden = []
            while label:
                if label in termine:
                    runden.append((re.sub(r" \d+$", "", label), termine[label]))
                label = ziele.get(f"Sieger {label}", [None])[0]
            weg = {"platz": ueberschrift, "runden": runden}
            if runden and weg not in wege:
                wege.append(weg)
    return wege


def _als_platz(platz):
    namen = {1: "Gruppenerster", 2: "Gruppenzweiter", 3: "Gruppendritter", 4: "Gruppenvierter"}
    return f"Als {namen.get(platz) or f'{platz}. der Gruppe'}"
