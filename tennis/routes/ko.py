from flask import Blueprint, render_template, request, redirect, url_for, flash
from tennis.extensions import db
from tennis.division_utils import get_active_division_id, get_divisions
from tennis.models import Division, Match, Team, Group, KoSlot, angesehenes_archiv
from datetime import datetime, timedelta
import json
from itertools import permutations
from tennis.anzeige import texte
from tennis.planung import endrunde, ergebnisverlust, finalschluss, folgerunde, paarungstausch, rueckzug, spieltermine, terminpruefung, verteilung, vorgaben
from tennis.routes.termine import aendere_termin
from tennis.wertung import endstand, ergebnisse, phasen, tabellen
from tennis.zugriff import braucht, darf, oeffentlich

ko_bp = Blueprint("ko", __name__)

def get_group_standings(division_id=None):
    # Liefert pro Gruppe die sortierte Tabelle
    division_id = division_id or get_active_division_id()
    groups = Group.query.filter(Group.division_id == division_id).order_by(Group.id).all()
    group_tables = {}
    gesamt = tabellen.compute_standings(division_id=division_id) if groups else []
    gruppe_von = {t.id: t.group_id for t in Team.query.filter(Team.group_id.in_([g.id for g in groups]))}
    for group in groups:
        group_tables[group.name] = [row for row in gesamt if gruppe_von.get(row.team_id) == group.id]
    return group_tables

def _freilosfeld(group_tables, ko_per_group):
    """(Freilose, Spiele der ersten Runde) bei sechs oder zwölf Teams, sonst None.

    Das erste Team mit Freilos trifft auf den Sieger des ersten Spiels usw. Teams aus derselben Gruppe
    sollen sich möglichst spät wiedersehen.
    """
    form = (len(group_tables), ko_per_group)
    if form not in phasen.FREILOSFELDER or any(len(t) < ko_per_group for t in group_tables.values()):
        return None
    gruppen = [zeilen for _, zeilen in sorted(group_tables.items())]
    if form == (2, 3):
        a, b = gruppen
        return [a[0], b[0]], [(b[1], a[2]), (a[1], b[2])]
    if form == (4, 3):
        a, b, c, d = gruppen
        # Achtelfinale 1 und 3 führen in die Hälfte von A und C, dort spielt sonst nur B und D.
        return [t[0] for t in gruppen], [(b[1], d[2]), (a[1], c[2]), (d[1], b[2]), (c[1], a[2])]

    def bilanz(gruppe, platz):
        # Je Spiel, weil die Gruppen verschieden groß sein können. Kampflose Spiele haben keine Sätze.
        zeile = gruppe[platz]
        gespielt = max(zeile.played, 1)
        return (-zeile.points / (len(gruppe) - 1), -(zeile.set_wins - zeile.set_losses) / gespielt,
                -zeile.set_diff / gespielt, zeile.team_name.lower())

    if form == (3, 2):
        erste, zweite, dritte = sorted(gruppen, key=lambda g: bilanz(g, 0))
        return [erste[0], zweite[0]], [(zweite[1], dritte[1]), (dritte[0], erste[1])]

    ersten, zweiten, dritten, vierten = (
        [(g[platz], nr) for nr, g in sorted(enumerate(gruppen), key=lambda e: bilanz(e[1], platz))]
        for platz in range(4))
    # Reihenfolge wie `phasen.freilos_hinweise()`: Spiel 1 und 3 führen ins selbe Halbfinale.
    gesetzt = [ersten[0], ersten[1], zweiten[0], ersten[2]]
    # Die Besten bekommen die schwächsten Gegner, im selben Viertel soll aber keine Gruppe doppelt vorkommen.
    oben = [dritten[1], dritten[0], zweiten[1], zweiten[2]]
    unten = [dritten[2], vierten[0], vierten[2], vierten[1]]

    def kosten(spiele):
        doppelt = sum(eins[1] == zwei[1] for eins, zwei in spiele)
        viertel = sum((eins[1] == frei[1]) + (zwei[1] == frei[1]) for frei, (eins, zwei) in zip(gesetzt, spiele))
        getauscht = sum(s[0] is not o for s, o in zip(spiele, oben)) + sum(s[1] is not u for s, u in zip(spiele, unten))
        return doppelt, viertel, getauscht

    spiele = min((list(zip(o, u)) for o in permutations(oben) for u in permutations(unten)), key=kosten)
    return [zeile for zeile, _ in gesetzt], [(eins[0], zwei[0]) for eins, zwei in spiele]


def _freilose_laut_tabelle(group_tables, ko_per_group):
    feld = _freilosfeld(group_tables, ko_per_group)
    return json.dumps([zeile.team_id for zeile in feld[0]]) if feld else None


def generate_ko_matches(group_tables, ko_per_group=2):
    """Erzeuge KO-Matches nach Gruppenplatzierung (generische Formel).

    Jedes benachbarte Gruppenpaar trägt ko_per_group Spiele bei; die
    Kreuzpaarung sorgt dafür, dass Platz 1 auf Platz 2 des Nachbarn trifft.
    Später­e Runden (HF, Finale, Platz 3 …) werden per ko_edit_results erzeugt.
    """
    group_names = sorted(group_tables.keys())
    n_groups = len(group_names)
    if feld := _freilosfeld(group_tables, ko_per_group):
        runde = "Viertelfinale" if len(feld[1]) == 2 else "Achtelfinale"
        return [{"round": f"{runde} {nr}", "team1_id": a.team_id, "team2_id": b.team_id,
                 "team1": a.team_name, "team2": b.team_name} for nr, (a, b) in enumerate(feld[1], 1)]
    if not phasen.endrunde_moeglich(n_groups, ko_per_group) or n_groups % 2 or ko_per_group % 2:
        return []

    # Gesamtzahl der Erstrundenspiele bestimmt den Rundenbezeichner
    n_first_round = (n_groups // 2) * ko_per_group
    round_base = {2: "Halbfinale", 4: "Viertelfinale", 8: "Achtelfinale"}[n_first_round]

    ko_matches = []
    match_no = 0
    for i in range(0, n_groups - 1, 2):
        ga = group_tables[group_names[i]]
        gb = group_tables[group_names[i + 1]]
        if len(ga) < ko_per_group or len(gb) < ko_per_group:
            return []
        for j in range(ko_per_group // 2):
            # Kreuzpaarung: ga[j] vs gb[ko_per_group-1-j], gb[j] vs ga[ko_per_group-1-j]
            match_no += 1
            ko_matches.append({
                "round": f"{round_base} {match_no}",
                "team1_id": ga[j].team_id,
                "team2_id": gb[ko_per_group - 1 - j].team_id,
                "team1": ga[j].team_name,
                "team2": gb[ko_per_group - 1 - j].team_name,
            })
            match_no += 1
            ko_matches.append({
                "round": f"{round_base} {match_no}",
                "team1_id": gb[j].team_id,
                "team2_id": ga[ko_per_group - 1 - j].team_id,
                "team1": gb[j].team_name,
                "team2": ga[ko_per_group - 1 - j].team_name,
            })
    return ko_matches

#: Rundennummern wie in ko_generate/ko_edit_results — hier für die Vorausplanung gebraucht.
KO_ROUND_NO = {
    "Achtelfinale": 99,
    "Viertelfinale": 100,
    "Halbfinale": 101,
    "Finale": 102,
    "Spiel um Platz 3": 103,
    "Spiel um Platz 5": 104,
    "Spiel um Platz 7": 105,
    "Platz5-HF1": 106,
    "Platz5-HF2": 107,
    "Verlierer-VF 1": 108,
    "Verlierer-VF 2": 109,
    "Verlierer-VF 3": 110,
    "Verlierer-VF 4": 111,
    "Platz9-HF1": 112,
    "Platz9-HF2": 113,
    "Spiel um Platz 9": 114,
    "Spiel um Platz 11": 115,
    "Platz13-HF1": 116,
    "Platz13-HF2": 117,
    "Spiel um Platz 13": 118,
    "Spiel um Platz 15": 119,
}

#: Runden, die erst nach dem Halbfinale gespielt werden können, weil ihre Teilnehmer
#: aus dem Halbfinale kommen. Bei gesetztem Finaltermin wandern sie mit in den
#: Finalblock, statt in den frei verteilten Teil davor.
KO_RUNDEN_NACH_HALBFINALE = {102, 103}

_KO_FOLGERUNDE = {"Achtelfinale": "Viertelfinale", "Viertelfinale": "Halbfinale",
                  "Halbfinale": "Finale"}

#: Wellen, in denen die KO-Runden gespielt werden – die Achse für die Terminplanung.
#: Nach round_no zu sortieren wäre falsch: "Platz5-HF1" (106) wird vor "Spiel um Platz 5"
#: (104) gespielt. Was in einer Welle steht, hat keine gemeinsamen Teams und läuft
#: gleichzeitig; jede Welle braucht die Ergebnisse früherer Wellen.
KO_WELLEN_REIHENFOLGE = [
    ("Achtelfinale",),
    ("Viertelfinale",),
    ("Verlierer-VF 1", "Verlierer-VF 2", "Verlierer-VF 3", "Verlierer-VF 4"),
    ("Halbfinale",),
    ("Finale",),
    ("Spiel um Platz 3",),
    ("Platz5-HF1", "Platz5-HF2", "Platz9-HF1", "Platz9-HF2", "Platz13-HF1", "Platz13-HF2"),
    ("Spiel um Platz 5", "Spiel um Platz 7", "Spiel um Platz 9", "Spiel um Platz 11",
     "Spiel um Platz 13", "Spiel um Platz 15"),
]


def ko_bracket_plan(division, mit_platzierung=False):
    """Rundenstruktur der KO-Phase, bevor irgendein Ergebnis vorliegt.

    Gibt Dicts mit round_no, label, team1_hint und team2_hint zurück — dieselben Labels, die
    ko_generate und ko_edit_results später an den echten Matches setzen. Grundlage für die
    Terminreservierung; ohne auslosbares Tableau ist die Liste leer.
    """
    if division is None:
        return []
    ko_per_group = division.ko_per_group or 2
    gruppen = Group.query.filter(Group.division_id == division.id).order_by(Group.name).all()
    n_groups = len(gruppen)
    if not phasen.endrunde_moeglich(n_groups, ko_per_group) or phasen.endrunde_hindernis(division):
        return []
    if (n_groups, ko_per_group) in phasen.FREILOSFELDER:
        return _plan_mit_freilosen(division, [g.name for g in gruppen], mit_platzierung)

    n_first_round = (n_groups // 2) * ko_per_group
    round_base = {2: "Halbfinale", 4: "Viertelfinale", 8: "Achtelfinale"}[n_first_round]

    plan = []
    # Erste Runde: dieselbe Kreuzpaarung wie generate_ko_matches, nur mit Gruppenplatz
    # statt Team — "1. Gruppe A" trifft auf "2. Gruppe B".
    match_no = 0
    for i in range(0, n_groups - 1, 2):
        ga, gb = gruppen[i].name, gruppen[i + 1].name
        for j in range(ko_per_group // 2):
            match_no += 1
            plan.append({
                "round_no": KO_ROUND_NO[round_base], "label": f"{round_base} {match_no}",
                "team1_hint": f"{j + 1}. {ga}", "team2_hint": f"{ko_per_group - j}. {gb}",
            })
            match_no += 1
            plan.append({
                "round_no": KO_ROUND_NO[round_base], "label": f"{round_base} {match_no}",
                "team1_hint": f"{j + 1}. {gb}", "team2_hint": f"{ko_per_group - j}. {ga}",
            })

    # Folgerunden: gekreuzt, genau wie ko_edit_results die Sieger paart – dort trifft
    # winners[i] auf winners[i + hälfte]. Sequenziell zu paaren ergäbe Platzhalter, die
    # der späteren Realität widersprechen: aus "1. Gruppe A" und "1. Gruppe B" würde ein
    # Halbfinale, obwohl sich diese beiden erst im Finale begegnen können.
    vorrunde = [e["label"] for e in plan]
    runde = round_base
    while len(vorrunde) > 1 and runde in _KO_FOLGERUNDE:
        runde = _KO_FOLGERUNDE[runde]
        haelfte = len(vorrunde) // 2
        naechste = []
        for idx in range(haelfte):
            label = runde if runde == "Finale" else f"{runde} {idx + 1}"
            plan.append({
                "round_no": KO_ROUND_NO[runde], "label": label,
                "team1_hint": f"Sieger {vorrunde[idx]}",
                "team2_hint": f"Sieger {vorrunde[idx + haelfte]}",
            })
            naechste.append(label)
        vorrunde = naechste

    if any(e["label"] == "Finale" for e in plan):
        plan.append({
            "round_no": KO_ROUND_NO["Spiel um Platz 3"], "label": "Spiel um Platz 3",
            "team1_hint": "Verlierer Halbfinale 1", "team2_hint": "Verlierer Halbfinale 2",
        })

    if mit_platzierung:
        plan.extend(_platzierungsspiele(round_base))

    return plan


def _plan_mit_freilosen(division, gruppen, mit_platzierung):
    """`ko_bracket_plan` für sechs oder zwölf Teams, die Paarungen wie in `_freilosfeld()`."""
    freilose = phasen.freilos_hinweise(division.id)
    if len(gruppen) == 2:
        a, b = gruppen
        erste = [(f"2. {b}", f"3. {a}"), (f"2. {a}", f"3. {b}")]
    elif len(gruppen) == 4:
        a, b, c, d = gruppen
        erste = [(f"2. {b}", f"3. {d}"), (f"2. {a}", f"3. {c}"), (f"2. {d}", f"3. {b}"), (f"2. {c}", f"3. {a}")]
    elif (division.ko_per_group or 2) == 2:
        erste = [("Gruppenzweiter", "Gruppenzweiter"), ("Drittbester Gruppensieger", "Gruppenzweiter")]
    else:
        # Wer wo spielt, zeigt erst die Tabelle.
        erste = [("Gruppenzweiter oder Gruppendritter", "Gruppendritter oder Gruppenvierter")] * 4
    runde = "Viertelfinale" if len(erste) == 2 else "Achtelfinale"
    danach = _KO_FOLGERUNDE[runde]
    plan = [(f"{runde} {nr}", *paar) for nr, paar in enumerate(erste, 1)]
    plan += [(f"{danach} {nr}", freilos, f"Sieger {runde} {nr}")
             for nr, freilos in enumerate(freilose[:len(erste)], 1)]
    if len(erste) == 4:
        plan += [(f"Halbfinale {nr}", f"Sieger Viertelfinale {nr}", f"Sieger Viertelfinale {nr + 2}") for nr in (1, 2)]
    plan += [("Finale", "Sieger Halbfinale 1", "Sieger Halbfinale 2"),
             ("Spiel um Platz 3", "Verlierer Halbfinale 1", "Verlierer Halbfinale 2")]
    if mit_platzierung and len(erste) == 2:
        plan.append(("Spiel um Platz 5", "Verlierer Viertelfinale 1", "Verlierer Viertelfinale 2"))
    elif mit_platzierung:
        plan += [("Platz9-HF1", "Verlierer Achtelfinale 1", "Verlierer Achtelfinale 2"),
                 ("Platz9-HF2", "Verlierer Achtelfinale 3", "Verlierer Achtelfinale 4"),
                 ("Spiel um Platz 9", "Sieger Platz9-HF1", "Sieger Platz9-HF2"),
                 ("Spiel um Platz 11", "Verlierer Platz9-HF1", "Verlierer Platz9-HF2")]
    plan = [{"round_no": KO_ROUND_NO.get(label) or KO_ROUND_NO[label.split()[0]], "label": label,
             "team1_hint": eins, "team2_hint": zwei} for label, eins, zwei in plan]
    return plan + (_platzierungsspiele("Viertelfinale") if mit_platzierung and len(erste) == 4 else [])


#: Interne Bezeichnungen, die so nicht auf einer Spielerseite stehen sollen.
_KO_LESBAR = (("Platz5-HF", "Halbfinale Platz 5–8, Spiel "),
              ("Platz9-HF", "Halbfinale Platz 9–12, Spiel "),
              ("Platz13-HF", "Halbfinale Platz 13–16, Spiel "),
              ("Verlierer-VF ", "Viertelfinale der Verlierer "))

#: Reiter der Handy-Ansicht: (Titel, Runden der Hauptrunde, Platzierungsrunden)
_KO_REITER = (("Achtelfinale", (99,), ()),
              ("Viertelfinale", (100,), (108, 109, 110, 111)),
              ("Halbfinale", (101,), (106, 107, 112, 113, 116, 117)),
              ("Finale", (102,), (103, 104, 105, 114, 115, 118, 119)))


def _lesbar(text):
    for intern, anzeige in _KO_LESBAR:
        text = text.replace(intern, anzeige)
    return text


def ko_reiter(division, matches, slots):
    """Die Endrunde nach Runden, auch die noch nicht ausgespielten.

    Je Reiter `titel`, `haupt`, `neben`, `freilose` und `aktuell`; je Spiel `match` (oder None),
    `reservierung`, `name`, `teams` (Platzhalter), `start_time`, `court` und `weg`.
    """
    plan = ko_bracket_plan(division, mit_platzierung=True)
    echte = {m.round_label: m for m in matches}
    reserviert = {s.label: s for s in slots}
    namen = {hinweis: texte.team_display_name(team, division)
             for hinweis, team in zip(phasen.freilos_hinweise(division.id), phasen.freilose(division.id))} if division else {}
    wege = {}
    for ziel in plan:
        for hinweis in (ziel["team1_hint"], ziel["team2_hint"]):
            wege[hinweis] = ziel["label"]

    def spiel(label, round_no, hinweise, match=None):
        match = match or echte.get(label)
        termin = match or reserviert.get(label)
        ziel = wege.get(f"Sieger {label}")
        ziel_termin = (echte.get(ziel) or reserviert.get(ziel)) if ziel else None
        return {
            "match": match, "reservierung": None if match else termin, "round_no": round_no,
            "name": _lesbar(label or phasen.ko_anzeige_name(round_no, None)),
            "teams": [namen.get(h) or _lesbar(h) for h in hinweise],
            "start_time": termin.start_time if termin else None,
            "court": (match.platz if match else termin.court) if termin else None,
            "weg": _lesbar(ziel) if ziel else None,
            "weg_zeit": ziel_termin.start_time if ziel_termin else None,
        }

    spiele = [spiel(e["label"], e["round_no"], (e["team1_hint"], e["team2_hint"])) for e in plan]
    geplant = {e["label"] for e in plan}
    spiele += [spiel(m.round_label, m.round_no, (), m) for m in matches if m.round_label not in geplant]

    reiter = []
    for titel, haupt, neben in _KO_REITER:
        eintrag = {"titel": titel,
                   "haupt": [s for s in spiele if s["round_no"] in haupt],
                   "neben": [s for s in spiele if s["round_no"] in neben]}
        eintrag["freilose"] = [
            {"team": team, "weg": wege[hinweis],
             "weg_zeit": next((s["start_time"] for s in spiele if s["name"] == wege[hinweis]), None)}
            for hinweis, team in namen.items() if hinweis in wege] if min((m.round_no for m in matches), default=0) in haupt else []
        if eintrag["haupt"] or eintrag["neben"]:
            reiter.append(eintrag)
    offen = [r for r in reiter
             if any(not s["match"] or not s["match"].is_completed for s in r["haupt"])]
    for r in reiter:
        r["aktuell"] = r is (offen[0] if offen else reiter[-1])
    return reiter


def _platzierungsspiele(round_base):
    """Nebenrunden für die Verlierer der ersten KO-Runden, wie ko_edit_results sie anlegt."""
    def spiel(label, hinweis1, hinweis2):
        return {"round_no": KO_ROUND_NO[label], "label": label,
                "team1_hint": hinweis1, "team2_hint": hinweis2}

    if round_base not in ("Achtelfinale", "Viertelfinale"):
        return []
    spiele = [
        spiel("Platz5-HF1", "Verlierer Viertelfinale 1", "Verlierer Viertelfinale 3"),
        spiel("Platz5-HF2", "Verlierer Viertelfinale 2", "Verlierer Viertelfinale 4"),
        spiel("Spiel um Platz 5", "Sieger Platz5-HF1", "Sieger Platz5-HF2"),
        spiel("Spiel um Platz 7", "Verlierer Platz5-HF1", "Verlierer Platz5-HF2"),
    ]
    if round_base == "Achtelfinale":
        spiele += [
            spiel(f"Verlierer-VF {i}", f"Verlierer Achtelfinale {i}", f"Verlierer Achtelfinale {i + 4}")
            for i in range(1, 5)
        ] + [
            spiel("Platz9-HF1", "Sieger Verlierer-VF 1", "Sieger Verlierer-VF 3"),
            spiel("Platz9-HF2", "Sieger Verlierer-VF 2", "Sieger Verlierer-VF 4"),
            spiel("Spiel um Platz 9", "Sieger Platz9-HF1", "Sieger Platz9-HF2"),
            spiel("Spiel um Platz 11", "Verlierer Platz9-HF1", "Verlierer Platz9-HF2"),
            spiel("Platz13-HF1", "Verlierer Verlierer-VF 1", "Verlierer Verlierer-VF 3"),
            spiel("Platz13-HF2", "Verlierer Verlierer-VF 2", "Verlierer Verlierer-VF 4"),
            spiel("Spiel um Platz 13", "Sieger Platz13-HF1", "Sieger Platz13-HF2"),
            spiel("Spiel um Platz 15", "Verlierer Platz13-HF1", "Verlierer Platz13-HF2"),
        ]
    return spiele


def compute_plate34_standings(division_id, plate34_matches):
    """Berechne Tabelle für Platz-3/4 Round-Robin Matches.

    Dünner Wrapper um tabellen.compute_standings(): die Teams werden aus den
    übergebenen Matches abgeleitet, die Matches selbst direkt übergeben
    (statt neu per Query zu holen). Nutzt dadurch das echte Scoring-Format
    der Division (vorher fest auf "long_to_9" verdrahtet) und denselben
    Head-to-Head-Tiebreak wie die reguläre Tabelle.
    """
    team_ids = {m.team1_id for m in plate34_matches} | {m.team2_id for m in plate34_matches}
    if not team_ids:
        return []
    return tabellen.compute_standings(division_id=division_id, team_ids=team_ids, matches=plate34_matches)


def generate_plate34_matches(group_tables, ko_per_group=2, division_id=None):
    """Generiere Platzierungsspiele-Matches für Teams ab Platz ko_per_group+1.

    Überkreuz-KO (wie Hauptrunde), wenn die Gruppen groß genug sind, siehe `phasen.trostfelder()`.
    Sonst Round-Robin-Fallback (z.B. bei 3er-Gruppen).
    """
    division_id = division_id or get_active_division_id()
    Match.query.filter(Match.round_no >= 200, Match.round_no < 300, Match.division_id == division_id).delete()
    db.session.flush()

    for round_no, label, team1_id, team2_id in trost_paarungen(group_tables, ko_per_group):
        db.session.add(Match(round_no=round_no, round_label=label, division_id=division_id,
                             is_ko=False, team1_id=team1_id, team2_id=team2_id))
    db.session.flush()


def _trostgruppen(tabellen_sortiert, ko_per_group):
    """Die übrigen Teams in Gruppen: Dritte unter sich, Vierte unter sich usw.

    So trifft niemand auf einen Gegner aus der eigenen Gruppe. Wer allein übrig bliebe, spielt mit
    denen davor.
    """
    if not phasen.trostgruppen_nach_rang(len(tabellen_sortiert)):
        uebrige = [zeile.team_id for tab in tabellen_sortiert for zeile in tab[ko_per_group:]]
        return [uebrige[i:i + 4] for i in range(0, len(uebrige), 4)] if len(uebrige) > 1 else []
    gruppen = []
    for rang in range(ko_per_group, max(map(len, tabellen_sortiert), default=0)):
        teams = [tab[rang].team_id for tab in tabellen_sortiert if len(tab) > rang]
        if gruppen and (len(teams) == 1 or len(gruppen[-1]) == 1):
            gruppen[-1] += teams
        else:
            gruppen.append(teams)
    return [g for g in gruppen if len(g) > 1]


def trost_paarungen(group_tables, ko_per_group=2):
    """Die erste Trostrunde laut Tabelle als Liste (round_no, label, team1_id, team2_id)."""
    tabellen_sortiert = [[z for platz, z in enumerate(zeilen) if platz < ko_per_group or not z.ohne_endrunde]
                         for _, zeilen in sorted(group_tables.items())]
    paarungen = []
    if felder := phasen.trostfelder([len(tab) for tab in tabellen_sortiert], ko_per_group):
        for ab in range(ko_per_group, (felder + 1) * ko_per_group, ko_per_group):
            for tab_a, tab_b in zip(tabellen_sortiert[::2], tabellen_sortiert[1::2]):
                a, b = (tab[ab: ab + ko_per_group] for tab in (tab_a, tab_b))
                for j in range(ko_per_group // 2):
                    for eins, zwei in ((a, b), (b, a)):
                        paarungen.append((201, f"Platzierung R1 – {len(paarungen) + 1}",
                                          eins[j].team_id, zwei[ko_per_group - 1 - j].team_id))
        return paarungen
    # Jeder gegen jeden
    for nr, team_ids in enumerate(_trostgruppen(tabellen_sortiert, ko_per_group)):
        for runde, spiele in enumerate(spieltermine.round_robin_pairs(team_ids), start=1):
            paarungen += [(210 + nr * 10 + runde, f"Trostgruppe {nr + 1}, Runde {runde}", t1, t2)
                          for t1, t2 in spiele]
    return paarungen


def get_non_ko_teams(group_tables, ko_per_group=2, division_id=None):
    """Sammle alle Teams, die nicht in der KO-Phase sind (Plätze ko_per_group+1 und schlechter)."""
    division_id = division_id or get_active_division_id()

    # Sammle alle KO-Teams (Top ko_per_group Platzierungen aus jeder Gruppe)
    ko_team_ids = set()

    for group_name, standings in group_tables.items():
        for i in range(min(ko_per_group, len(standings))):
            ko_team_ids.add(standings[i].team_id)
    
    # Sammle alle Teams der Division außer KO-Teams
    all_teams = Team.query.filter_by(division_id=division_id).all()
    non_ko_teams = [t for t in all_teams if t.id not in ko_team_ids and not t.ohne_endrunde]
    
    # Sortiere nach aktueller Platzierung (einfacher Fallback)
    team_standings = tabellen.compute_standings(division_id=division_id)
    team_standings_map = {row.team_id: row for row in team_standings}
    non_ko_teams.sort(
        key=lambda t: (
            -team_standings_map.get(t.id).points if t.id in team_standings_map else 0,
            -team_standings_map.get(t.id).set_diff if t.id in team_standings_map else 0
        )
    )
    
    return non_ko_teams

def generate_plate9_13_matches(ko_per_group=2, division_id=None):
    """Generiere Round-Robin Matches für Teams jenseits der Platzierungsspiele (plate34).

    Schließt Teams aus, die bereits in plate34 (round_no 200-299) gespielt werden,
    damit keine Duplikate entstehen.
    """
    division_id = division_id or get_active_division_id()

    # Lösche alte Platz 9+ Matches
    Match.query.filter(Match.round_no >= 300, Match.division_id == division_id).delete()
    db.session.flush()

    # Teams, die bereits in plate34 (round 200-299) sind, ausschließen
    plate34_team_ids = set()
    for m in Match.query.filter(
        Match.round_no >= 200, Match.round_no < 300, Match.division_id == division_id
    ).all():
        if m.team1_id:
            plate34_team_ids.add(m.team1_id)
        if m.team2_id:
            plate34_team_ids.add(m.team2_id)

    # Non-KO Teams holen und plate34-Teams entfernen
    group_tables = get_group_standings(division_id)
    all_non_ko = get_non_ko_teams(group_tables, ko_per_group, division_id)
    plate913_teams = [t for t in all_non_ko if t.id not in plate34_team_ids]

    if len(plate913_teams) < 2:
        return

    team_ids = [t.id for t in plate913_teams]
    round_pairings = spieltermine.round_robin_pairs(team_ids)

    match_counter = 0
    for round_no, pairings in enumerate(round_pairings, start=1):
        for team1_id, team2_id in pairings:
            match = Match(
                round_no=300 + round_no,
                division_id=division_id,
                team1_id=team1_id,
                team2_id=team2_id,
                is_ko=False
            )
            db.session.add(match)
            match_counter += 1

    db.session.flush()

def compute_plate9_13_standings(division_id, plate913_matches):
    """Berechne Tabelle für Plätze 9-13 Round-Robin Matches.

    Dünner Wrapper um tabellen.compute_standings() (siehe compute_plate34_standings) -
    vorher eine eigene, dritte Satz-Zähl-Implementierung ohne Scoring-Format-
    Bewusstsein und ohne Head-to-Head-Tiebreak.
    """
    team_ids = {m.team1_id for m in plate913_matches if m.team1_id} | \
               {m.team2_id for m in plate913_matches if m.team2_id}
    if not team_ids:
        return []
    return tabellen.compute_standings(division_id=division_id, team_ids=team_ids, matches=plate913_matches)

def get_first_round_ko_matches(division_id):
    """KO-Matches der ersten Runde (kleinste round_no) plus ob sie noch editierbar sind.

    Editierbar nur, solange in der KO-Phase noch KEIN Ergebnis eingetragen ist –
    danach hängen Folgerunden und Platzierungsspiele an den Resultaten.
    """
    ko_matches = Match.query.filter(
        Match.is_ko.is_(True), Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()
    if not ko_matches:
        return [], False
    first_round_no = min(m.round_no for m in ko_matches)
    first_round = [m for m in ko_matches if m.round_no == first_round_no]
    editable = not any(m.is_completed for m in ko_matches)
    return first_round, editable


def get_group_phase_teams(division_id):
    """Alle Teams der Division, die einer Gruppe zugeordnet sind (Gruppenphase)."""
    return Team.query.filter(
        Team.division_id == division_id, Team.group_id.isnot(None), Team.zurueckgezogen_am.is_(None)
    ).order_by(Team.name).all()


@ko_bp.route("/ko/reassign", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann das KO-Tableau anpassen.", "ko.ko_view", "error")
def ko_reassign():
    """Manuelle Anpassung des KO-Tableaus (erste Runde): Teams tauschen oder
    andere Gruppenphasen-Teams einsetzen, um Spiel-Dopplungen zu vermeiden."""

    division_id = get_active_division_id()
    first_round, editable = get_first_round_ko_matches(division_id)
    if not first_round:
        flash("Es gibt keine KO-Spiele, die angepasst werden könnten.", "error")
        return redirect(url_for("ko.ko_view"))
    if not editable:
        flash("Team-Zuordnungen können nicht mehr geändert werden, sobald in der "
              "KO-Phase Ergebnisse eingetragen sind.", "error")
        return redirect(url_for("ko.ko_view"))

    eligible_ids = {t.id for t in get_group_phase_teams(division_id)}

    # Auswahl einlesen und validieren
    new_assign = {}
    for m in first_round:
        raw1 = request.form.get(f"team1_{m.id}")
        raw2 = request.form.get(f"team2_{m.id}")
        try:
            t1, t2 = int(raw1), int(raw2)
        except (TypeError, ValueError):
            flash("Ungültige Team-Auswahl.", "error")
            return redirect(url_for("ko.ko_view"))
        if t1 not in eligible_ids or t2 not in eligible_ids:
            flash("Es können nur Teams aus der Gruppenphase eingesetzt werden.", "error")
            return redirect(url_for("ko.ko_view"))
        if t1 == t2:
            flash("Ein Match kann nicht zweimal dasselbe Team enthalten.", "error")
            return redirect(url_for("ko.ko_view"))
        new_assign[m.id] = (t1, t2)

    # Jedes Team darf in der ersten Runde nur einmal vorkommen
    all_selected = [tid for pair in new_assign.values() for tid in pair]
    duplicates = {tid for tid in all_selected if all_selected.count(tid) > 1}
    if duplicates:
        names = ", ".join(sorted(
            (db.session.get(Team, d).name or f"Team {d}") for d in duplicates
        ))
        flash(f"Jedes Team darf in der 1. Runde nur einmal vorkommen. "
              f"Mehrfach ausgewählt: {names}", "error")
        return redirect(url_for("ko.ko_view"))

    if freilose := [t.id for t in phasen.freilose(division_id)]:
        # Wer aus der ersten Runde fällt, übernimmt das Freilos des Teams, das hineinkommt.
        heraus = [t for m in first_round for t in (m.team1_id, m.team2_id) if t not in all_selected]
        db.session.get(Division, division_id).ko_freilose = json.dumps(
            [heraus.pop(0) if t in all_selected else t for t in freilose])
    for m in first_round:
        m.team1_id, m.team2_id = new_assign[m.id]
    _merke_grundlage(division_id)
    db.session.commit()
    flash("KO-Tableau wurde angepasst.", "success")
    return redirect(url_for("ko.ko_view"))


# --- Abgleich der Auslosung mit der Gruppentabelle ---
# Ein nachgetragenes oder berichtigtes Gruppenergebnis kann die Reihenfolge einer Gruppe
# ändern, wenn die Endrunde schon ausgelost ist. Von Hand geänderte Paarungen sind keine
# Abweichung, deshalb wird mit der gemerkten Grundlage verglichen, nicht mit den Spielen.

def _laut_tabelle(division, gruppen=None):
    """(erste KO-Runde, erste Trostrunde), wie sie sich jetzt aus der Tabelle ergeben."""
    gruppen = get_group_standings(division.id) if gruppen is None else gruppen
    breite = division.ko_per_group or 2
    return generate_ko_matches(gruppen, breite), trost_paarungen(gruppen, breite)


def _freilose_der_kategorie(division, gruppen=None):
    gruppen = get_group_standings(division.id) if gruppen is None else gruppen
    return _freilose_laut_tabelle(gruppen, division.ko_per_group or 2)


def _als_grundlage(ko, trost, freilose=None):
    return json.dumps({
        **({"freilose": json.loads(freilose)} if freilose else {}),
        "ko": [[m["round"], *sorted((m["team1_id"], m["team2_id"]))] for m in ko],
        # Innerhalb einer Trostgruppe spielt jeder gegen jeden, die Reihenfolge ist egal.
        "trost": sorted({(label if runde < 210 else f"{(runde - 210) // 10}", *sorted((t1, t2)))
                         for runde, label, t1, t2 in trost}),
    })


def _merke_grundlage(division_id):
    division = db.session.get(Division, division_id)
    if division:
        gruppen = get_group_standings(division.id)
        division.ko_grundlage = _als_grundlage(*_laut_tabelle(division, gruppen),
                                               _freilose_der_kategorie(division, gruppen))


def _endrundenspiele(division_id):
    return Match.query.filter(
        Match.division_id == division_id,
        db.or_(Match.is_ko.is_(True), Match.round_no >= phasen.NACH_GRUPPENPHASE_AB),
    ).order_by(Match.round_no, Match.id).all()


def _spielname(match):
    if match.is_ko:
        return phasen.ko_anzeige_name(match.round_no, match.round_label)
    if match.round_no >= phasen.RESTPLAETZE_AB:
        return "Spiel um die weiteren Plätze"
    return phasen.trostrunde_anzeige_name(match)


def _aenderungen(spiele, ko, trost):
    """Was sich beim Anpassen ändern würde: (Liste (spiel, team1_id, team2_id), gesperrt).

    Gesperrt ist es, wenn ein betroffenes Spiel schon ein Ergebnis oder eine Folgerunde hat.
    None, wenn das Tableau einen anderen Aufbau hat, als die Tabelle jetzt ergäbe.
    """
    ko_spiele = [m for m in spiele if m.is_ko]
    ko_runde = min((m.round_no for m in ko_spiele), default=None)
    erste_ko = {m.round_label: m for m in ko_spiele if m.round_no == ko_runde}
    trostspiele = [m for m in spiele if not m.is_ko and m.round_no < phasen.RESTPLAETZE_AB]
    erste_trost = [m for m in trostspiele if m.round_no == 201 or m.round_no >= 210]
    if (set(erste_ko) != {m["round"] for m in ko}
            or [m.round_no for m in erste_trost] != [t[0] for t in trost]):
        return None

    neu = [(erste_ko[m["round"]], m["team1_id"], m["team2_id"]) for m in ko]
    gruppen = {}
    for spiel, (runde, _label, t1, t2) in zip(erste_trost, trost):
        gruppen.setdefault(runde // 10 if runde >= 210 else spiel.id, []).append((spiel, t1, t2))
    for eintraege in gruppen.values():
        # In einer Trostgruppe mit denselben Teams ändert sich nichts, auch wenn sie anders gereiht sind.
        if {t for m, _, _ in eintraege for t in (m.team1_id, m.team2_id)} != {t for e in eintraege for t in e[1:]}:
            neu += eintraege

    vorher = {t for m in [*erste_ko.values(), *erste_trost] for t in (m.team1_id, m.team2_id)}
    nachher = {t for m in ko for t in (m["team1_id"], m["team2_id"])} | {t for e in trost for t in e[2:]}
    # Wer neu in Endrunde oder Trostrunde steht, tauscht mit dem, der herausgefallen ist.
    tausch = dict(zip(sorted(nachher - vorher), sorted(vorher - nachher)))
    neu += [(m, tausch.get(m.team1_id, m.team1_id), tausch.get(m.team2_id, m.team2_id))
            for m in spiele if not m.is_ko and m.round_no >= phasen.RESTPLAETZE_AB]

    geaendert = [e for e in neu if {e[0].team1_id, e[0].team2_id} != set(e[1:])]
    gesperrt = (
        any(m.is_completed for m, _, _ in geaendert)
        or any(m.is_ko for m, _, _ in geaendert) and len(ko_spiele) > len(erste_ko)
        or any(m.round_no == 201 for m, _, _ in geaendert) and len(trostspiele) > len(erste_trost))
    return geaendert, gesperrt


def tabellenabweichung(division, gruppen=None):
    """Was an der Auslosung nicht mehr zur Gruppentabelle passt, sonst None.

    `gruppen` erspart die Tabellen, wenn der Aufrufer sie schon gerechnet hat.
    """
    if division is None:
        return None
    spiele = _endrundenspiele(division.id)
    if not spiele:
        return None
    gruppen = get_group_standings(division.id) if gruppen is None else gruppen
    ko, trost = _laut_tabelle(division, gruppen)
    freilose = _freilose_der_kategorie(division, gruppen)
    stand = _als_grundlage(ko, trost, freilose)
    if stand == division.ko_grundlage:
        return None
    aenderungen, gesperrt = _aenderungen(spiele, ko, trost) or (None, False)
    andere_freilose = bool(freilose and division.ko_freilose and freilose != division.ko_freilose)
    if andere_freilose and len({m.round_no for m in spiele if m.is_ko}) > 1:
        gesperrt = True
    if aenderungen == [] and not andere_freilose:
        return None  # von Hand schon so gesetzt, wie es die Tabelle jetzt verlangt
    # Ohne gemerkte Grundlage (vor deren Einführung ausgelost) zählen die Paarungen selbst. Dann ist
    # auch eine Handänderung verdächtig, deshalb nur melden, was sich noch ändern lässt.
    if not division.ko_grundlage and (not aenderungen or gesperrt):
        return None
    namen = {t.id: texte.team_display_name(t, division) for t in Team.query.filter_by(division_id=division.id)}

    def paarung(t1, t2):
        return f"{namen.get(t1, '–')} gegen {namen.get(t2, '–')}"

    bisher = {m.round_label: m for m in spiele}
    soll = [(m["round"], m["team1_id"], m["team2_id"]) for m in ko]
    soll += [(label, t1, t2) for runde, label, t1, t2 in trost if runde < 210]
    zeilen = []
    if andere_freilose:
        zeilen.append(("Freilose", *(", ".join(namen.get(t, "–") for t in json.loads(f))
                                     for f in (division.ko_freilose, freilose))))
    for label, t1, t2 in soll:
        m = bisher.get(label)
        if m is None:
            zeilen.append((label, "–", paarung(t1, t2)))
        elif {m.team1_id, m.team2_id} != {t1, t2}:
            zeilen.append((_spielname(m), paarung(m.team1_id, m.team2_id), paarung(t1, t2)))
    return {"stand": stand, "gespielt": gesperrt, "aenderungen": aenderungen, "zeilen": zeilen,
            "ohne_grundlage": not division.ko_grundlage}


def abweichende_kategorien():
    return [d for d in get_divisions() if tabellenabweichung(d)]


def _termine_nach_anpassen(aenderungen):
    """Wie `endrunde.tausche_termine`, mit den neuen Teams statt der eingetragenen."""
    spieler = {m: {pid for t in teams for pid in spieltermine._player_ids_for_team(db.session.get(Team, t))}
               for m, *teams in aenderungen}
    return endrunde.tausche_termine(spieler, vorgaben.get_planungs_parameter()[1])


def _konfliktmeldung(konflikte, hoechstens=10):
    """Je Spiel eine Zeile, mit Kategorie: „Viertelfinale 1“ gibt es in jeder.

    Begrenzt, weil Meldungen im Sitzungs-Cookie liegen und der höchstens 4 KB fasst.
    """
    zeilen = [f"{m.division.name}, {_spielname(m)} ({texte.wann_und_wo(m.start_time, m.court)}): {'; '.join(k)}"
              for m, k in konflikte[:hoechstens]]
    if len(konflikte) > hoechstens:
        zeilen.append(f"… und {len(konflikte) - hoechstens} weitere")
    return "\n".join(["Diese Termine passen nicht, bitte über „Ändern / Tauschen“ ändern:", *zeilen])


def terminvorschau(abweichung):
    """Verlegte Spiele und offene Terminkonflikte als Text, für die Seite und die Meldung."""
    if not abweichung or abweichung["gespielt"] or not abweichung["aenderungen"]:
        return {"termine": {}, "verlegt": [], "konflikte": []}
    termine, offen = _termine_nach_anpassen(abweichung["aenderungen"])
    return {
        "termine": termine,
        "verlegt": [f"{_spielname(m)}: {texte.wann_und_wo(*termin)}" for m, termin in termine.items()
                    if termin != (m.start_time, m.court)],
        "konflikte": [f"{_spielname(m)} ({texte.wann_und_wo(*termine[m])}): {'; '.join(k)}" for m, k in offen],
    }


@ko_bp.route("/ko/tabellenabgleich", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann das KO-Tableau anpassen.", "ko.ko_view", "error")
def ko_tabellenabgleich():
    division = Division.query.filter_by(id=request.form.get("division_id", type=int)).first_or_404()
    abweichung = tabellenabweichung(division)
    ziel = redirect(url_for("ko.ko_view"))
    if abweichung is None:
        flash("Die Paarungen passen schon zur Gruppentabelle.", "success")
        return ziel
    if abweichung["stand"] != request.form.get("stand"):
        flash("Die Tabelle hat sich inzwischen noch einmal geändert. Bitte die Paarungen erneut prüfen.", "warning")
        return ziel
    if request.form.get("aktion") == "anpassen":
        if abweichung["gespielt"]:
            flash("In betroffenen Spielen stehen schon Ergebnisse, deshalb lassen sich die Paarungen nicht "
                  "mehr anpassen.", "warning")
            return ziel
        if abweichung["aenderungen"] is None:
            flash("Das Tableau hat einen anderen Aufbau als bei der Auslosung. Bitte unter „Erweitert“ die "
                  "KO-Spiele neu erzeugen.", "warning")
            return ziel
        vorschau = terminvorschau(abweichung)
        for spiel, team1_id, team2_id in abweichung["aenderungen"]:
            spiel.team1_id, spiel.team2_id = team1_id, team2_id
            spiel.start_time, spiel.court = vorschau["termine"][spiel]
        division.ko_freilose = _freilose_der_kategorie(division)
        meldung = "Die Paarungen entsprechen jetzt der Gruppentabelle. "
        meldung += (f"Getauschte Termine: {'; '.join(vorschau['verlegt'])}." if vorschau["verlegt"]
                    else "Die Termine sind gleich geblieben.")
        if vorschau["konflikte"]:
            flash("\n".join(["Diese Termine passen noch nicht, bitte über „Ändern / Tauschen“ ändern:",
                             *vorschau["konflikte"]]), "warning")
    else:
        meldung = "Die Paarungen bleiben, wie sie sind."
    division.ko_grundlage = abweichung["stand"]
    gewertet = rueckzug.werte_kampflos(division.id)
    db.session.commit()
    flash(meldung + (setze_fort(gewertet) if gewertet else ""), "success")
    return ziel


def _erzeuge_ko_tableau(division_id, terminiere_trostgruppen=True):
    """KO-Spiele einer Kategorie aus den Gruppentabellen neu anlegen.

    Gibt (meldung, offen_ohne_termin) zurück. Ohne `terminiere_trostgruppen` committet der Aufrufer.
    Herausgelöst aus `ko_generate`, damit der
    zusammengefasste Ablauf (`ko_start`) dieselbe Logik nutzt statt sie zu kopieren.

    `division_id` wird konsequent durchgereicht: die Helfer greifen sonst auf die
    Kategorie aus der Session zurück, und ein Lauf über alle Kategorien würde für jede
    von ihnen die Tabelle der gerade aktiven auswerten.
    """
    division = db.session.get(Division, division_id)
    ko_per_group = (division.ko_per_group if division and division.ko_per_group else 2)
    rueckzug.raeume_plaetze(division_id)
    group_tables = get_group_standings(division_id)
    ko_matches = generate_ko_matches(group_tables, ko_per_group)
    # Termine je Runden-Label merken. Die reservierten Slots sind beim ersten Erzeugen
    # aufgebraucht worden (adopt_ko_slots löscht sie); ohne dieses Merken verlöre ein
    # zweiter Lauf die Uhrzeiten ersatzlos und ohne Warnung.
    alte_termine = {
        m.round_label: (m.start_time, m.court)
        for m in Match.query.filter(Match.is_ko.is_(True),
                                    Match.division_id == division_id).all()
        if m.round_label and m.start_time
    }
    # Lösche alle existierenden KO-Matches, damit die Eingabe immer möglich ist
    Match.query.filter(Match.is_ko.is_(True), Match.division_id == division_id).delete()
    db.session.flush()
    # Lege neue KO-Matches an (nur erste Runde mit echten Teams — spätere Runden
    # werden automatisch in ko_edit_results nach Spielabschluss erstellt)
    for m in ko_matches:
        team1 = db.session.get(Team, m["team1_id"])
        team2 = db.session.get(Team, m["team2_id"])
        if not team1 or not team2:
            continue
        round_label = m["round"]
        # "Viertelfinale 3" -> "Viertelfinale"; hier entstehen nur Erstrundenspiele.
        round_no = KO_ROUND_NO.get(round_label.split()[0], KO_ROUND_NO["Viertelfinale"])
        start_time, court = alte_termine.get(round_label, (None, None))
        match = Match(
            round_no=round_no,
            team1_id=team1.id,
            team2_id=team2.id,
            round_label=round_label,
            is_ko=True,
            division_id=division_id,
            start_time=start_time,
            court=court,
        )
        db.session.add(match)
    if division:
        division.ko_freilose = _freilose_laut_tabelle(group_tables, ko_per_group)
    db.session.flush()
    behalten = sum(1 for m in ko_matches if m["round"] in alte_termine)
    
    # Generiere auch Platz 3/4 Matches
    generate_plate34_matches(group_tables, ko_per_group, division_id)

    # Generiere auch Platz 9-13 Matches
    generate_plate9_13_matches(ko_per_group, division_id)
    _merke_grundlage(division_id)
    db.session.flush()
    rueckzug.werte_kampflos(division_id)

    # `ko_start` vergibt gleich alle Termine neu. Übernähmen die Spiele hier noch die alten
    # Reservierungen, blieben die neuen als doppelte Termine stehen.
    if not terminiere_trostgruppen:
        return "KO-Spiele wurden neu angelegt.", []
    db.session.commit()
    uebernommen = _adoptiere_reservierte_termine(division_id)
    meldung = _mit_termin_hinweis("KO-Spiele wurden neu angelegt.", uebernommen)
    if behalten:
        spiele = "1 Spiel hat" if behalten == 1 else f"{behalten} Spiele haben"
        meldung += f" {spiele} den bisherigen Termin behalten."

    # Die Trostgruppen entstehen erst hier und sind keine KO-Spiele – ohne diesen Lauf
    # blieben sie ohne Termin, weil der Gruppen-Zeitplan längst gelaufen ist.
    geplant, offen = endrunde.plane_offene_gruppenspiele(
        division_id, spaetester_beginn=finalschluss.letzter_beginn())
    if geplant:
        db.session.commit()
        meldung += f" {geplant} Spiel(e) der Trostgruppen wurden terminiert."
    return meldung, offen


def _offene_text(offen):
    """[("Damen", 1), ("Herren", 2)] -> "noch offene Gruppenspiele: Damen (1), Herren (2)"."""
    return "noch offene Gruppenspiele: " + ", ".join(f"{name} ({n})" for name, n in offen)


def frage_vor_verlust(spiele, titel, umfang, knopf, zurueck):
    """Seite zum Bestätigen, wenn mit `spiele` Ergebnisse oder laufende Spiele gelöscht würden, sonst None."""
    verlust = ergebnisverlust.Verlust(spiele)
    bestaetigt = request.form.get("bestaetigt")
    if not verlust.noetig or bestaetigt == verlust.kennung:
        return None
    felder = [(name, wert) for name, wert in request.form.items(multi=True) if name not in ("csrf_token", "bestaetigt")]
    return render_template("spiele_loeschen.html", verlust=verlust, titel=titel, umfang=umfang, knopf=knopf,
                           zurueck=zurueck, felder=felder, erneut=bool(bestaetigt))


def _frage_vor_neuer_endrunde(division_id, titel):
    return frage_vor_verlust(
        _endrundenspiele(division_id), titel,
        "Alle Spiele der Endrunde, Trostrunde und um die Plätze werden gelöscht und aus den Gruppentabellen "
        "neu angelegt.", "Endrunde löschen und neu anlegen", url_for("ko.ko_view"))


@ko_bp.route("/ko/generate", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf das KO-Tableau erzeugen.", "ko.ko_view")
def ko_generate():
    """KO-Tableau der aktiven Kategorie neu anlegen (Einzelschritt)."""
    division_id = get_active_division_id()
    if seite := _frage_vor_neuer_endrunde(division_id, "KO-Spiele neu erzeugen"):
        return seite
    meldung, offen = _erzeuge_ko_tableau(division_id)
    offene_gruppenspiele = phasen.offene_gruppenspiele([division_id])
    if offene_gruppenspiele:
        flash(f"Achtung, {_offene_text(offene_gruppenspiele)}. Die Paarungen beruhen auf einer "
              f"unvollständigen Tabelle.", "warning")
    if offen:
        flash(f"{meldung} {len(offen)} Spiel(e) konnten nicht terminiert werden – bitte Plätze in "
              f"der Konfiguration hinterlegen oder den Zeitplan manuell setzen: "
              f"{spieltermine.paarungen_text(offen, hoechstens=10)}", "warning")
    else:
        flash(meldung, "success")
    return redirect(url_for("ko.ko_view"))

def _mit_grund(namen):
    """Kategorien ohne Endrunde als Text, in Klammern der Grund."""
    gruende = {d.name: phasen.endrunde_hindernis(d) for d in get_divisions() if d.name in namen}
    return ", ".join(f"{name} ({gruende[name].rstrip('.')})" if gruende.get(name) else name for name in namen)


def _finalplan():
    """[(beginn, [Kategorien])] der Finals, wie „Gleichmäßig verteilen“ sie ansetzt."""
    mit_endrunde = [d for d in get_divisions() if ko_bracket_plan(d)]
    ende = vorgaben.get_tournament_ende()
    if not mit_endrunde or not (ende or all(d.finale_start for d in mit_endrunde)):
        return []
    beginn = datetime.combine(ende, datetime.min.time()) if ende else datetime.now()
    zeiten = verteilung.finalzeiten(mit_endrunde, beginn, vorgaben.get_planungs_parameter()[1],
                                    max(len(vorgaben.turnier_plaetze()), 1))
    bloecke = {}
    for d in mit_endrunde:
        bloecke.setdefault(zeiten[d.id], []).append(d.name)
    return sorted(bloecke.items())


def _belegung(division_ids, freigehalten=()):
    """[(tag, [(beginn, [(name, kategorie)])])] aller Endrundenspiele samt Reservierungen, für die Vorschau."""
    tage = {}
    spiele = [(beginn, None, name, kategorie) for beginn, name, kategorie in freigehalten]
    spiele += [(m.start_time, m.court, _spielname(m), m.division.name) for did in division_ids
              for m in _endrundenspiele(did) if m.start_time]
    spiele += [(s.start_time, s.court, phasen.ko_anzeige_name(s.round_no, s.label), s.division.name)
               for s in KoSlot.query.filter(KoSlot.division_id.in_(division_ids)) if s.start_time]
    for beginn, _platz, name, kategorie in sorted(spiele, key=lambda s: (s[0], s[1] or "")):
        tage.setdefault(beginn.date(), {}).setdefault(beginn, []).append((name, kategorie))
    return [(texte.tag_label(tag), list(zeiten.items())) for tag, zeiten in tage.items()]


@ko_bp.route("/ko/start", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf die KO-Phase starten.", "ko.ko_view", "danger")
def ko_start():
    """Ein Knopf für die ganze KO-Phase: Paarungen anlegen und alles terminieren.

    Fasst die drei Einzelschritte zusammen, deren Reihenfolge sonst niemand erraten kann:
    erst das Tableau aus den Gruppentabellen, dann Termine für *alle* Runden – auch die,
    deren Teilnehmer noch nicht feststehen –, dann übernehmen die schon existierenden
    Spiele ihren Termin. Die Einzelschritte bleiben unter "Erweitert" erhalten.

    Mit `vorschau` zeigt die Seite das Ergebnis und nimmt danach alles zurück. Bei allen Kategorien
    bleiben die außen vor, in deren Endrunde schon gespielt wird.
    """
    vorschau = "vorschau" in request.form
    gleichmaessig = request.form.get("gleichmaessig") == "on"
    speichere = db.session.flush if vorschau else db.session.commit
    alle = request.form.get("alle_kategorien") == "on"
    division_ids = ([d.id for d in get_divisions()] if alle
                    else [get_active_division_id()])
    try:
        start_dt, duration, courts = vorgaben.zeitplan_formular(request.form)
        pause = request.form.get("pause", type=int) or 0
        mit_platzierung = request.form.get("mit_platzierung") == "on"
    except ValueError as e:
        flash(str(e), "warning")
        return redirect(url_for("ko.ko_view"))

    teile, warnungen = [], []
    gespielt = ergebnisverlust.Verlust(m for did in division_ids for m in _endrundenspiele(did))
    if alle and gespielt.noetig:
        division_ids = [did for did in division_ids if not ergebnisverlust.Verlust(_endrundenspiele(did)).noetig]
        hinweis = f"ausgelassen, weil die Endrunde dort schon läuft: {gespielt}"
        if not division_ids:
            flash(f"Nichts geändert, alle Kategorien {hinweis}.", "warning")
            return redirect(url_for("ko.ko_view"))
        warnungen.append(hinweis)
    elif vorschau and gespielt.noetig:
        warnungen.append(f"Beim Starten gehen verloren: {gespielt}")
    elif seite := _frage_vor_neuer_endrunde(division_ids[0], "KO-Phase neu starten"):
        return seite
    offene_gruppenspiele = phasen.offene_gruppenspiele(division_ids)
    if offene_gruppenspiele:
        warnungen.append(f"{_offene_text(offene_gruppenspiele)} – die Paarungen beruhen auf "
                         f"einer unvollständigen Tabelle")
    # Erst nur die Paarungen. Die Trostgruppen bekommen ihre Termine ganz zum Schluss,
    # sonst belegen sie die Plätze, die gleich für die Showtime reserviert werden.
    for division_id in division_ids:
        _erzeuge_ko_tableau(division_id, terminiere_trostgruppen=False)
    speichere()

    verteilt = None
    try:
        for match in Match.query.filter(
            Match.division_id.in_(division_ids),
            db.or_(Match.is_ko.is_(True), Match.round_no >= phasen.NACH_GRUPPENPHASE_AB),
        ):
            match.start_time = match.court = None
        if gleichmaessig:
            verteilt = verteilung.Verteilung(division_ids, start_dt, duration, courts, pause, mit_platzierung).loese()
            slots = verteilt.speichere()
            if verteilt.uebersprungen:
                warnungen.append(f"ohne Tableau übersprungen: {_mit_grund(verteilt.uebersprungen)}")
        elif alle:
            slots, uebersprungen = endrunde.reserve_ko_slots_all_divisions(
                start_dt, duration, courts, pause_min=pause,
                mit_platzierung=mit_platzierung, division_ids=division_ids)
            if uebersprungen:
                warnungen.append(f"ohne Tableau übersprungen: {_mit_grund(uebersprungen)}")
        else:
            slots = endrunde.reserve_ko_slots(
                division_ids[0], start_dt, duration, courts, pause_min=pause,
                mit_platzierung=mit_platzierung)
        speichere()
        teile.append(f"{len(slots)} Termine reserviert")
    except ValueError as e:
        # Die Paarungen stehen trotzdem – nur die Terminierung ist gescheitert.
        db.session.rollback()
        if vorschau:
            flash(str(e), "warning")
            return redirect(url_for("ko.ko_view"))
        for division_id in division_ids:
            _adoptiere_reservierte_termine(division_id)
        flash(f"Die Paarungen wurden angelegt, aber die Terminierung ist gescheitert: {e}",
              "warning")
        return redirect(url_for("ko.ko_view"))

    uebernommen = sum(endrunde.adopt_ko_slots(did, (duration, pause, courts)) for did in division_ids)
    speichere()
    if uebernommen:
        teile.append(f"{uebernommen} davon direkt an die feststehenden Paarungen vergeben")

    # Jetzt erst die Trostgruppen – sie weichen den reservierten Terminen aus.
    trost_geplant, trost_offen, nach_finale = 0, [], []
    if verteilt:
        trost_geplant, trost_offen = verteilt.trost_mit_termin, [s.match for s in verteilt.ohne_termin]
        for division in get_divisions():
            if division.id in division_ids and division.name in verteilt.uebersprungen:
                geplant, offen = endrunde.plane_offene_gruppenspiele(
                    division.id, (start_dt, duration, pause), finalschluss.letzter_beginn())
                trost_geplant += geplant
                trost_offen += offen
    else:
        angekuendigt = all(d.finale_start for d in Division.query.filter(Division.id.in_(division_ids))
                           if ko_bracket_plan(d))
        for division_id in division_ids:
            geplant, offen = endrunde.plane_offene_gruppenspiele(
                division_id, (start_dt, duration, pause), finalschluss.letzter_beginn() if angekuendigt else None)
            trost_geplant += geplant
            trost_offen += offen
        for spiel in endrunde.halte_schluss_ein(division_ids, duration, pause, courts):
            spiel.start_time = spiel.court = None
            (nach_finale if isinstance(spiel, KoSlot) else trost_offen).append(spiel)
    speichere()
    if trost_geplant:
        teile.append(f"{trost_geplant} Trostrunden-Spiel(e) terminiert")
    if trost_offen:
        warnungen.append(f"{len(trost_offen)} Trostrunden-Spiel(e) ohne Termin: "
                         f"{spieltermine.paarungen_text(trost_offen, hoechstens=10)}")
    if nach_finale:
        warnungen.append("vor dem letzten Finale ist keine Zeit mehr für: "
                         + ", ".join(terminpruefung.bezeichnung(s) for s in nach_finale))
    if danach := finalschluss.spiele_danach():
        warnungen.append(f"{len(danach)} Spiel(e) beginnen erst nach dem letzten Finale: " + ", ".join(
            f"{terminpruefung.bezeichnung(e)}, {texte.wann_und_wo(e.start_time)}" for e in danach[:10]))
    konflikte = endrunde.terminkonflikte(division_ids, duration)
    if vorschau:
        tage = _belegung(division_ids, verteilt.freigehalten if verteilt else ())
        meldung = _konfliktmeldung(konflikte) if konflikte else None
        # Vor dem Rendern: Beim Aufbau der Seite kann etwas anderes committen.
        db.session.rollback()
        return render_template(
            "endrunde_vorschau.html", tage=tage, anzahl_plaetze=len(courts), warnungen=warnungen, konflikte=meldung,
            felder=[(k, v) for k, v in request.form.items() if k not in ("csrf_token", "vorschau")])

    umfang = "Alle Kategorien" if alle and not gespielt.noetig else "KO-Phase"
    meldung = f"{umfang} gestartet: " + ", ".join(teile) + "."
    if warnungen:
        flash(f"{meldung} Hinweis: {'; '.join(warnungen)}.", "warning")
    else:
        flash(meldung, "success")
    if konflikte:
        flash(_konfliktmeldung(konflikte), "warning")
    return redirect(url_for("ko.ko_view"))


@ko_bp.route("/ko/termine-reset", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_termine_reset():
    """Notfall: alle KO-Termine der Kategorie lösen, Paarungen und Ergebnisse bleiben."""

    alle = request.form.get("alle_kategorien") == "on"
    division_ids = ([d.id for d in get_divisions()] if alle
                    else [get_active_division_id()])

    geloescht = KoSlot.query.filter(KoSlot.division_id.in_(division_ids)).delete(
        synchronize_session="fetch")
    matches = Match.query.filter(Match.is_ko.is_(True),
                                 Match.division_id.in_(division_ids),
                                 Match.start_time.isnot(None)).all()
    for m in matches:
        m.start_time = None
        m.court = None
    db.session.commit()

    flash(f"{len(matches)} KO-Spiel(e) ohne Termin, {geloescht} Reservierung(en) entfernt. "
          f"Paarungen und Ergebnisse sind unverändert – die KO-Phase lässt sich jetzt neu "
          f"terminieren.", "success")
    return redirect(url_for("ko.ko_view"))


def _adoptiere_reservierte_termine(division_id):
    """Neu entstandenen KO-Spielen sofort ihren reservierten Termin geben.

    Wird nach jedem Schritt aufgerufen, der KO-Spiele anlegt. Ohne das stünden Slot und
    Spiel gleichzeitig im Ablaufplan – der Platzhalter mit Termin, das echte Spiel ohne –,
    bis jemand "Planen" drückt. Gibt die Anzahl übernommener Termine zurück.
    """
    uebernommen = endrunde.adopt_ko_slots(division_id)
    if uebernommen:
        db.session.commit()
        _warne_vor_konflikten([division_id])
    return uebernommen


def _warne_vor_konflikten(division_ids):
    konflikte = endrunde.terminkonflikte(division_ids)
    if konflikte:
        flash(_konfliktmeldung(konflikte), "warning")


def _mit_termin_hinweis(meldung, uebernommen):
    if not uebernommen:
        return meldung
    spiele = "1 Spiel hat" if uebernommen == 1 else f"{uebernommen} Spiele haben"
    return f"{meldung} {spiele} den reservierten Termin übernommen."


def _pairs_or_warn(matches, scoring_format, round_label):
    """Berechnet für jedes Match in `matches` (Sieger, Verlierer) über
    ergebnisse.match_winner_loser(). Enthält die Runde ein Unentschieden, wird
    eine Warnung geflasht und None zurückgegeben (Runde gilt dann als noch
    nicht bereit für die nächste Runden-Erzeugung)."""
    pairs = [ergebnisse.match_winner_loser(m, scoring_format) for m in matches]
    undecided = sum(1 for p in pairs if p is None)
    if undecided:
        flash(
            f"Unentschieden bei {undecided} Spiel(en) in {round_label} – "
            f"bitte eindeutigen Sieger eintragen, um fortzufahren.",
            "warning",
        )
        return None
    return pairs


def _bis_niemand_kampflos_weiterkommt(lege_fort, division_id):
    """Trifft eine neue Runde auf ein zurückgezogenes Team, ist sie vielleicht schon entschieden."""
    meldung = lege_fort(division_id)
    while rueckzug.werte_kampflos(division_id):
        db.session.commit()
        meldung += lege_fort(division_id)
    return meldung


def setze_fort(spiele):
    """Nach dem Werten von `spiele`, auch aus mehreren Kategorien: die Runden danach anlegen."""
    spiele = [m for m in spiele if isinstance(m, Match) and m.is_completed]
    meldung = "".join(lege_endrunde_fort(d) for d in {m.division_id for m in spiele if m.is_ko})
    return meldung + "".join(lege_trostrunde_fort(d) for d in
                             {m.division_id for m in spiele if ist_trostrundenspiel(m)})


def lege_endrunde_fort(division_id):
    return _bis_niemand_kampflos_weiterkommt(_lege_endrunde_fort, division_id)


def lege_trostrunde_fort(division_id):
    return _bis_niemand_kampflos_weiterkommt(_lege_trostrunde_fort, division_id)


def _lege_endrunde_fort(division_id):
    """Folgerunden der Endrunde anlegen, sobald alle Spiele davor entschieden sind.

    Gehört hinter jeden Weg, auf dem ein KO-Ergebnis gespeichert wird. Gibt den Zusatz
    für die Erfolgsmeldung zurück.
    """
    division = db.session.get(Division, division_id)
    # KO-Bracket nutzt das (optional abweichende) KO-Format; die Platzierungs-
    # Round-Robins (plate34 / plate9-13) bleiben auf dem Gruppen-Format.
    scoring_format = division.effective_ko_scoring_format if division else "best_of_3"

    # Step 0: Wenn alle Achtelfinale abgeschlossen -> Viertelfinale + Verlierer-VF erzeugen
    af_matches = Match.query.filter_by(is_ko=True, round_no=99, division_id=division_id).order_by(Match.id).all()
    if af_matches and all(m.is_completed for m in af_matches):
        vf_exists = Match.query.filter_by(is_ko=True, round_no=100, division_id=division_id).count() > 0
        pairs = _pairs_or_warn(af_matches, scoring_format, "Achtelfinale")
        if not vf_exists and pairs:
            af_winners = [w for w, l in pairs]
            af_losers = [l for w, l in pairs]
            freilose = phasen.freilose(division_id)
            if len(freilose) == len(pairs) == 4:
                begegnungen = [(100, f"Viertelfinale {i}", gesetzt, sieger)
                               for i, (gesetzt, sieger) in enumerate(zip(freilose, af_winners), start=1)]
                begegnungen += [(112, "Platz9-HF1", *af_losers[:2]), (113, "Platz9-HF2", *af_losers[2:])]
                for round_no, label, eins, zwei in begegnungen:
                    db.session.add(Match(round_no=round_no, is_ko=True, team1_id=eins.id, team2_id=zwei.id,
                                         round_label=label, division_id=division_id))
                pairs = []
            # Achtelfinale 1 und 2 kommen aus demselben Gruppenpaar: nebeneinander gepaart
            # träfen sich 1. und 2. einer Gruppe schon im Viertelfinale wieder.
            haelfte = len(pairs) // 2
            for i in range(haelfte):
                db.session.add(Match(
                    round_no=100, is_ko=True,
                    team1_id=af_winners[i].id, team2_id=af_winners[i + haelfte].id,
                    round_label=f"Viertelfinale {i + 1}",
                    division_id=division_id,
                ))
                db.session.add(Match(
                    round_no=108 + i, is_ko=True,
                    team1_id=af_losers[i].id, team2_id=af_losers[i + haelfte].id,
                    round_label=f"Verlierer-VF {i + 1}",
                    division_id=division_id,
                ))
            db.session.commit()

    # Step 1: Wenn alle Viertelfinale abgeschlossen -> Halbfinale + Platz5-HF erzeugen
    # HF und Platz5-HF werden unabhängig voneinander geprüft, damit bei vorab
    # eingetragenen HF-Ergebnissen trotzdem die Verlierer-Halbfinale erstellt werden.
    vf_matches = Match.query.filter_by(is_ko=True, round_no=100, division_id=division_id).order_by(Match.id).all()
    if vf_matches and all(m.is_completed for m in vf_matches):
        pairs = _pairs_or_warn(vf_matches, scoring_format, "Viertelfinale")
        if pairs:
            winners = [w for w, l in pairs]
            losers = [l for w, l in pairs]

            hf_exists = Match.query.filter_by(is_ko=True, round_no=101, division_id=division_id).count() > 0
            freilose = phasen.freilose(division_id)
            if not hf_exists and len(freilose) == len(winners) == 2:
                for i, (gesetzt, sieger) in enumerate(zip(freilose, winners), start=1):
                    db.session.add(Match(round_no=101, is_ko=True, team1_id=gesetzt.id, team2_id=sieger.id,
                                         round_label=f"Halbfinale {i}", division_id=division_id))
                db.session.add(Match(round_no=104, is_ko=True, team1_id=losers[0].id, team2_id=losers[1].id,
                                     round_label="Spiel um Platz 5", division_id=division_id))
            if not hf_exists and len(winners) >= 4:
                db.session.add(Match(
                    round_no=101, is_ko=True,
                    team1_id=winners[0].id, team2_id=winners[2].id,
                    round_label="Halbfinale 1",
                    division_id=division_id,
                ))
                db.session.add(Match(
                    round_no=101, is_ko=True,
                    team1_id=winners[1].id, team2_id=winners[3].id,
                    round_label="Halbfinale 2",
                    division_id=division_id,
                ))

            p5hf_exists = Match.query.filter_by(is_ko=True, round_no=106, division_id=division_id).count() > 0
            if not p5hf_exists and len(losers) >= 4:
                db.session.add(Match(
                    round_no=106, is_ko=True,
                    team1_id=losers[0].id, team2_id=losers[2].id,
                    round_label="Platz5-HF1",
                    division_id=division_id,
                ))
                db.session.add(Match(
                    round_no=107, is_ko=True,
                    team1_id=losers[1].id, team2_id=losers[3].id,
                    round_label="Platz5-HF2",
                    division_id=division_id,
                ))

            db.session.commit()

    # Step 1.5: Wenn alle Verlierer-VF abgeschlossen -> Platz9-HF und Platz13-HF erzeugen
    verlvf_matches = Match.query.filter(
        Match.is_ko == True, Match.division_id == division_id,
        Match.round_no >= 108, Match.round_no <= 111,
    ).order_by(Match.round_no, Match.id).all()
    if verlvf_matches and all(m.is_completed for m in verlvf_matches):
        platz9hf_exists = Match.query.filter_by(is_ko=True, round_no=112, division_id=division_id).count() > 0
        pairs = _pairs_or_warn(verlvf_matches, scoring_format, "Verlierer-Viertelfinale")
        if not platz9hf_exists and pairs:
            for platz, seite, erste_runde in ((9, 0, 112), (13, 1, 116)):
                teams = [paar[seite] for paar in pairs]
                for i in range(2):
                    db.session.add(Match(
                        round_no=erste_runde + i, is_ko=True,
                        team1_id=teams[i].id, team2_id=teams[i + 2].id,
                        round_label=f"Platz{platz}-HF{i + 1}",
                        division_id=division_id,
                    ))
            db.session.commit()

    # Step 2: Wenn alle Halbfinale abgeschlossen -> Finale UND Platz 3 parallel erzeugen
    hf_matches = Match.query.filter_by(is_ko=True, round_no=101, division_id=division_id).order_by(Match.id).all()
    if hf_matches and all(m.is_completed for m in hf_matches):
        finale_exists = Match.query.filter_by(is_ko=True, round_no=102, division_id=division_id).count() > 0
        pairs = _pairs_or_warn(hf_matches, scoring_format, "Halbfinale")
        if not finale_exists and pairs:
            hf_winners = [w for w, l in pairs]
            hf_losers = [l for w, l in pairs]

            # Finale: Gewinner der Halbfinale
            db.session.add(Match(
                round_no=102, is_ko=True,
                team1_id=hf_winners[0].id, team2_id=hf_winners[1].id,
                round_label="Finale",
                division_id=division_id,
            ))

            # Platz 3: Verlierer der Halbfinale (parallel zum Finale!)
            db.session.add(Match(
                round_no=103, is_ko=True,
                team1_id=hf_losers[0].id, team2_id=hf_losers[1].id,
                round_label="Spiel um Platz 3",
                division_id=division_id,
            ))
            db.session.commit()

    # Step 3: Sobald die Platz5-Halbfinals abgeschlossen sind -> Platz 5 und 7
    # erzeugen. Bewusst NICHT ans Hauptfinale gekoppelt: die beiden Endspiele
    # hängen inhaltlich nur an den Platz5-HF (Sieger -> Platz 5, Verlierer ->
    # Platz 7). Analog zu Step 4 (Platz 9/11), das ebenfalls nur an seinen HF hängt.
    platz5hf1 = Match.query.filter_by(is_ko=True, round_no=106, division_id=division_id).first()
    platz5hf2 = Match.query.filter_by(is_ko=True, round_no=107, division_id=division_id).first()

    if platz5hf1 and platz5hf2 and platz5hf1.is_completed and platz5hf2.is_completed:
        platz5_exists = Match.query.filter_by(is_ko=True, round_no=104, division_id=division_id).count() > 0
        if not platz5_exists:
            pairs = _pairs_or_warn([platz5hf1, platz5hf2], scoring_format, "Platz5-Halbfinale")
            if pairs:
                (p5hf1_winner, p5hf1_loser), (p5hf2_winner, p5hf2_loser) = pairs

                db.session.add(Match(
                    round_no=104, is_ko=True,
                    team1_id=p5hf1_winner.id, team2_id=p5hf2_winner.id,
                    round_label="Spiel um Platz 5",
                    division_id=division_id,
                ))
                db.session.add(Match(
                    round_no=105, is_ko=True,
                    team1_id=p5hf1_loser.id, team2_id=p5hf2_loser.id,
                    round_label="Spiel um Platz 7",
                    division_id=division_id,
                ))

                db.session.commit()

    # Step 4: Platz9-HF bzw. Platz13-HF abgeschlossen -> die beiden Spiele um die Plätze erzeugen
    for platz, halbfinals, spiel_um in ((9, (112, 113), 114), (13, (116, 117), 118)):
        hf = Match.query.filter(Match.is_ko, Match.division_id == division_id,
                                Match.round_no.in_(halbfinals)).order_by(Match.round_no).all()
        if len(hf) != 2 or not all(m.is_completed for m in hf):
            continue
        if Match.query.filter_by(is_ko=True, round_no=spiel_um, division_id=division_id).count():
            continue
        pairs = _pairs_or_warn(hf, scoring_format, f"Platz{platz}-Halbfinale")
        if not pairs:
            continue
        for i, (eins, zwei) in enumerate(zip(*pairs)):
            db.session.add(Match(
                round_no=spiel_um + i, is_ko=True,
                team1_id=eins.id, team2_id=zwei.id,
                round_label=f"Spiel um Platz {platz + 2 * i}",
                division_id=division_id,
            ))
        db.session.commit()

    return _mit_termin_hinweis("", _adoptiere_reservierte_termine(division_id))


def pruefe_folgerunde(vorher, zurueck):
    """Nach dem Eintragen und vor dem Commit: (Seite zum Bestätigen oder None, Zusatz zur Meldung).

    Kommt eine Seite zurück, ist nichts gespeichert. `vorher` stammt aus `folgerunde.merke_sieger()`.
    """
    korrektur = folgerunde.Korrektur(vorher)
    if not korrektur.noetig:
        return None, ""
    bestaetigt = request.form.get("bestaetigt")
    if not korrektur.gesperrt and bestaetigt == korrektur.kennung:
        return None, korrektur.speichere()
    felder = [(name, wert) for name, wert in request.form.items(multi=True) if name not in ("csrf_token", "bestaetigt")]
    # Vor dem Anzeigen, denn beim Aufbau der Seite kann etwas anderes speichern.
    db.session.rollback()
    return render_template("folgerunde_anpassen.html", k=korrektur, felder=felder, zurueck=zurueck,
                           erneut=bool(bestaetigt), bezeichnung=terminpruefung.bezeichnung, wo=paarungstausch.wo,
                           paarung=paarungstausch.paarung, wann_und_wo=texte.wann_und_wo), ""


@ko_bp.route("/ko/edit", methods=["POST"])
@braucht("ergebnisse", "Nur Turnierleitung und Spielbetrieb dürfen Ergebnisse eintragen.", "ko.ko_view", "danger")
def ko_edit_results():
    division_id = get_active_division_id()

    db_ko_matches = Match.query.filter(
        Match.is_ko.is_(True), Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()
    errors, vorher = [], folgerunde.merke_sieger(db_ko_matches)
    for match in db_ko_matches:
        error = ergebnisse.uebernimm_ergebnis(
            match, request.form, lambda satz, seite: f"s{satz}_{match.id}_{seite}")
        if error:
            errors.append(f"Spiel {match.id}: {error}")
    seite, angepasst = pruefe_folgerunde(vorher, url_for("ko.ko_view"))
    if seite:
        return seite
    db.session.commit()
    if errors:
        flash("Einige Ergebnisse konnten nicht gespeichert werden: " + "; ".join(errors), "warning")

    flash("KO-Ergebnisse gespeichert." + angepasst + lege_endrunde_fort(division_id), "success")
    return redirect(url_for("ko.ko_view"))


def ist_trostrundenspiel(match):
    return phasen.NACH_GRUPPENPHASE_AB <= match.round_no < phasen.RESTPLAETZE_AB


def _naechste_trostrunde(division_id, round_no, paare):
    """[(Bezeichnung, Team 1, Team 2)] der nächsten Trostrunde aus den (Sieger, Verlierer) der vorigen.

    Alle spielen weiter: In jedem Feld (siehe `phasen.trost_feld()`) trifft über Kreuz Sieger auf
    Sieger und Verlierer auf Verlierer, bis jeder Platz ausgespielt ist.
    """
    groesse = phasen.trost_feldgroesse(division_id) >> (round_no - 202)
    if groesse < 2 or groesse % 2:
        return []
    haelfte = groesse // 2
    begegnungen = [(feld[i][seite], feld[i + haelfte][seite])
                   for beginn in range(0, len(paare), groesse) for feld in [paare[beginn:beginn + groesse]]
                   for seite in (0, 1) for i in range(haelfte)]
    ab_rang = phasen._erster_platzierungsrang(division_id)

    def bezeichnung(nr):
        if haelfte > 1:
            return f"Platzierung R{round_no - 200} – {nr + 1}"
        if nr == 0:
            return "Platzierung Finale"
        return f"Spiel um Platz {ab_rang + 2 * nr}" if ab_rang else "Platzierung Verlierer"

    return [(bezeichnung(nr), *teams) for nr, teams in enumerate(begegnungen)]


def _lege_trostrunde_fort(division_id):
    """Wie `_lege_endrunde_fort`, für die über Kreuz gespielte Trostrunde (201–209)."""
    scoring_format = ergebnisse.spielformat(None, db.session.get(Division, division_id))
    folgerunde = None
    for current_round_no in (201, 202, 203, 204):
        rnd_matches = Match.query.filter_by(
            round_no=current_round_no, division_id=division_id
        ).order_by(Match.id).all()

        if not rnd_matches:
            break
        # Mit dem Finale der Trostrunde sind alle Plätze ausgespielt.
        if any((m.round_label or "").startswith("Platzierung Finale") for m in rnd_matches):
            break
        if not all(m.is_completed for m in rnd_matches):
            break

        next_round_no = current_round_no + 1
        next_exists = Match.query.filter_by(
            round_no=next_round_no, division_id=division_id
        ).count() > 0
        if next_exists:
            continue

        pairs = _pairs_or_warn(rnd_matches, scoring_format, f"Platzierungsrunde {current_round_no - 200}")
        if not pairs:
            break
        for label, team1, team2 in _naechste_trostrunde(division_id, next_round_no, pairs):
            db.session.add(Match(round_no=next_round_no, division_id=division_id, is_ko=False,
                                 team1_id=team1.id, team2_id=team2.id, round_label=label))

        db.session.commit()
        folgerunde = (rnd_matches, next_round_no)
        break  # process one round at a time per save

    meldung = _mit_termin_hinweis("", _adoptiere_reservierte_termine(division_id))
    if folgerunde:
        vorrunde, runde = folgerunde
        neue = Match.query.filter_by(
            round_no=runde, division_id=division_id, start_time=None).order_by(Match.id).all()
        geplant = spieltermine.plane_folgerunde(vorrunde, neue)
        db.session.commit()
        if geplant:
            meldung += f" {geplant} Spiel(e) der nächsten Runde terminiert."
        if any(m.start_time for m in vorrunde) and vorgaben.turnier_plaetze() and geplant < len(neue):
            meldung += (f" {len(neue) - geplant} Spiel(e) der nächsten Runde haben keinen Termin: "
                        f"Bis zum letzten Finale passt es nicht mehr.")
    return meldung


@ko_bp.route("/ko/plate34/edit", methods=["POST"])
@braucht("ergebnisse", "Nur Turnierleitung und Spielbetrieb dürfen Ergebnisse eintragen.", "ko.ko_view", "danger")
def plate34_edit_results():
    division_id = get_active_division_id()

    plate34_matches = Match.query.filter(
        Match.round_no >= 200, Match.round_no < 300, Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()

    errors, vorher = [], folgerunde.merke_sieger(plate34_matches)
    for match in plate34_matches:
        error = ergebnisse.uebernimm_ergebnis(
            match, request.form, lambda satz, seite: f"p34_s{satz}_{match.id}_{seite}")
        if error:
            errors.append(f"Spiel {match.id}: {error}")

    seite, angepasst = pruefe_folgerunde(vorher, url_for("ko.ko_view"))
    if seite:
        return seite
    db.session.commit()
    if errors:
        flash("Einige Ergebnisse konnten nicht gespeichert werden: " + "; ".join(errors), "warning")

    flash("Ergebnisse der Trostrunde gespeichert." + angepasst + lege_trostrunde_fort(division_id), "success")
    return redirect(url_for("ko.ko_view"))


@ko_bp.route("/ko/plate913/edit", methods=["POST"])
@braucht("ergebnisse", "Nur Turnierleitung und Spielbetrieb dürfen Ergebnisse eintragen.", "ko.ko_view", "danger")
def plate913_edit_results():
    division_id = get_active_division_id()
    plate913_matches = Match.query.filter(
        Match.round_no >= phasen.RESTPLAETZE_AB, Match.is_ko.is_(False),
        Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()

    errors = []
    for match in plate913_matches:
        error = ergebnisse.uebernimm_ergebnis(
            match, request.form, lambda satz, seite: f"p913_s{satz}_{match.id}_{seite}")
        if error:
            errors.append(f"Spiel {match.id}: {error}")

    db.session.commit()
    if errors:
        flash("Einige Ergebnisse konnten nicht gespeichert werden: " + "; ".join(errors), "warning")
    uebernommen = _adoptiere_reservierte_termine(division_id)
    flash(_mit_termin_hinweis("Ergebnisse der weiteren Plätze gespeichert.", uebernommen), "success")
    return redirect(url_for("ko.ko_view"))

def _showtime_hinweis(slots):
    """Kurzer Zusatz für die Erfolgsmeldung, wenn feste Finaltermine im Spiel waren.

    Interessant ist vor allem, ob Halbfinals gestaffelt werden mussten, weil die Plätze
    nicht für alle Kategorien gleichzeitig reichten – das sieht man sonst erst in der
    Terminliste.
    """
    hf_zeiten = sorted({s.start_time for s in slots
                        if s.round_no == KO_ROUND_NO["Halbfinale"] and s.start_time})
    finale_zeiten = sorted({s.start_time for s in slots
                            if s.round_no == KO_ROUND_NO["Finale"] and s.start_time})
    if not hf_zeiten or not finale_zeiten:
        return ""

    teile = [f" Finale ab {finale_zeiten[0].strftime('%H:%M')}"]
    if len(hf_zeiten) > 1:
        teile.append(
            f"Halbfinals gestaffelt ab {hf_zeiten[0].strftime('%H:%M')} "
            f"(die Plätze reichen nicht für alle Kategorien gleichzeitig)"
        )
    else:
        teile.append(f"Halbfinale {hf_zeiten[0].strftime('%H:%M')}")
    teile.append(f"alle übrigen KO-Spiele davor verteilt")
    return ", ".join(teile) + "."


def _reserviere(reservieren, meldung):
    """Gemeinsamer Ablauf beim Reservieren, für eine oder alle Kategorien.

    `reservieren(start, dauer, plätze, **optionen)` gibt (slots, übersprungene Kategorien) zurück.
    """
    try:
        slots, uebersprungen = reservieren(
            *vorgaben.zeitplan_formular(request.form),
            pause_min=request.form.get("pause", type=int) or 0,
            mit_platzierung=request.form.get("mit_platzierung") == "on",
        )
        db.session.commit()
        for division_id in {s.division_id for s in slots}:
            endrunde.adopt_ko_slots(division_id)
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        flash(str(e), "warning")
        return redirect(url_for("ko.ko_view"))

    text = meldung(slots)
    if uebersprungen:
        flash(f"{text} Ohne ableitbares Tableau übersprungen: {', '.join(uebersprungen)}.", "warning")
    else:
        flash(text, "success")
    return redirect(url_for("ko.ko_view"))


@ko_bp.route("/ko/slots/reserve", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_slots_reserve():
    """Termine für die komplette KO-Phase vorab reservieren."""
    division_id = get_active_division_id()
    return _reserviere(
        lambda *zeitplan, **optionen: (endrunde.reserve_ko_slots(division_id, *zeitplan, **optionen), []),
        lambda slots: (f"{len(slots)} KO-Termine reserviert.{_showtime_hinweis(slots)} Sobald die "
                       f"Paarungen feststehen, übernehmen die Spiele diese Termine automatisch."))


@ko_bp.route("/ko/slots/reserve-all", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_slots_reserve_all():
    """KO-Termine aller Kategorien in einem gemeinsamen, verschränkten Lauf reservieren."""
    return _reserviere(
        endrunde.reserve_ko_slots_all_divisions,
        lambda slots: (f"{len(slots)} KO-Termine über alle Kategorien reserviert – pro Zeitfenster "
                       f"gemischt auf die Plätze verteilt.{_showtime_hinweis(slots)}"))


@ko_bp.route("/ko/slots/clear", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_slots_clear():
    anzahl = KoSlot.query.filter(KoSlot.division_id == get_active_division_id()).delete()
    db.session.commit()
    flash(f"{anzahl} reservierte KO-Termine entfernt.", "success")
    return redirect(url_for("ko.ko_view"))


@ko_bp.route("/ko/slot/<int:slot_id>/edit", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_slot_edit(slot_id):
    slot = KoSlot.query.filter_by(id=slot_id, division_id=get_active_division_id()).first_or_404()
    return aendere_termin(slot, request.form.get("start_date"), request.form.get("start_time"),
                          request.form.get("court", "").strip() or None, url_for("ko.ko_view"))


@ko_bp.route("/ko/slot/<int:slot_id>/delete", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_slot_delete(slot_id):
    slot = KoSlot.query.filter_by(id=slot_id, division_id=get_active_division_id()).first_or_404()
    label = slot.label
    db.session.delete(slot)
    db.session.commit()
    flash(f"Reservierung „{label}“ entfernt.", "success")
    return redirect(url_for("ko.ko_view"))


def _verplane_ko(division_ids, planen, neu_text):
    """KO-Spiele ohne Termin verplanen – reservierte Termine zuerst."""
    if not Match.query.filter(Match.is_ko.is_(True), Match.division_id.in_(division_ids)).first():
        flash("Es gibt noch keine KO-Spiele. Bitte erst das KO-Tableau erzeugen.", "warning")
        return redirect(url_for("ko.ko_view"))

    uebernommen = sum(endrunde.adopt_ko_slots(division_id) for division_id in division_ids)
    try:
        planned, unscheduled = planen(*vorgaben.zeitplan_formular(request.form))
    except ValueError as e:
        db.session.rollback()
        flash(str(e), "warning")
        return redirect(url_for("ko.ko_view"))
    spieltermine.setze_termine(planned)
    db.session.flush()
    _start, dauer, plaetze = vorgaben.zeitplan_formular(request.form)
    for spiel in endrunde.halte_schluss_ein(division_ids, dauer, request.form.get("pause", type=int) or 0, plaetze):
        spiel.start_time = spiel.court = None
        unscheduled.append(spiel)
    db.session.commit()
    _warne_vor_konflikten(division_ids)

    teile = []
    if uebernommen:
        teile.append(f"{uebernommen} Spiel(e) haben ihren reservierten Termin übernommen")
    if planned:
        teile.append(f"{len(planned)} Spiel(e) {neu_text}")
    if not teile:
        teile.append("Alle KO-Spiele hatten bereits einen Termin")
    meldung = ", ".join(teile) + "."
    if unscheduled:
        flash(f"{meldung} {len(unscheduled)} Spiel(e) konnten nicht eingeplant werden, wegen "
              f"Zeit-Einschränkungen oder weil vor dem letzten Finale keine Zeit mehr ist.", "warning")
    else:
        flash(meldung, "success")
    return redirect(url_for("ko.ko_view"))


@ko_bp.route("/ko/plan", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_plan():
    division_id = get_active_division_id()
    return _verplane_ko(
        [division_id],
        lambda *zeitplan: endrunde.plan_ko_matches_with_constraints(division_id, *zeitplan),
        "neu verplant")


@ko_bp.route("/ko/plan-all", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf den KO-Zeitplan ändern.", "ko.ko_view", "danger")
def ko_plan_all():
    pause = request.form.get("pause", type=int) or 0
    return _verplane_ko(
        [div.id for div in get_divisions()],
        lambda *zeitplan: endrunde.plan_all_ko_with_constraints(*zeitplan, pause_min=pause),
        "über alle Kategorien gemeinsam verplant")


@ko_bp.route("/ko")
@oeffentlich
def ko_view():
    division_id = get_active_division_id()
    division = db.session.get(Division, division_id)
    ko_per_group = (division.ko_per_group if division and division.ko_per_group else 2)
    group_tables = get_group_standings()
    ko_matches = generate_ko_matches(group_tables, ko_per_group)
    db_ko_matches = Match.query.filter(
        Match.is_ko.is_(True), Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()
    ko_count = len(db_ko_matches)
    darf_abgleichen = darf("spielplan") and not angesehenes_archiv()
    abweichung = tabellenabweichung(division, group_tables) if darf_abgleichen else None

    # Manuelle Anpassung des Tableaus (erste Runde, solange keine Ergebnisse)
    reassign_matches, reassign_editable = get_first_round_ko_matches(division_id)
    reassign_teams = get_group_phase_teams(division_id)

    # Lade Platz 3/4 Matches
    plate34_all = Match.query.filter(
        Match.round_no >= 200, Match.round_no < 300, Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()

    # Format erkennen: Bracket (round_no 201-209) vs. Round-Robin (round_no 210+)
    plate34_is_bracket = (not plate34_all) or all(m.round_no < 210 for m in plate34_all)
    plate34_matches = plate34_all

    plate34_by_round: dict = {}
    plate34_grouped = []
    if plate34_is_bracket:
        for m in plate34_all:
            plate34_by_round.setdefault(m.round_no, []).append(m)
    else:
        # Round-Robin: gruppiere nach (round_no - 210) // 10
        from collections import defaultdict
        _rr_groups = defaultdict(list)
        for m in plate34_all:
            _rr_groups[phasen.trostgruppe_nr(m)].append(m)
        trost_bereiche = phasen.trostgruppen_bereiche(division_id)
        plate34_grouped = [
            {"group_idx": gi, "label": f"Trostgruppe {gi + 1}",
             "matches": _rr_groups[gi], "bereich": trost_bereiche.get(gi),
             "standings": compute_plate34_standings(division_id, _rr_groups[gi])}
            for gi in sorted(_rr_groups.keys())
        ]

    # Lesbare Namen für die Trostrunde: die internen Bezeichnungen ("Platzierung
    # Finale") stehen in der Datenbank, in der Oberfläche wäre "Finale" irreführend.
    trost_ab_rang = phasen._erster_platzierungsrang(division_id)
    trostrunde_namen = {m.id: phasen.trostrunde_anzeige_name(m, trost_ab_rang)
                        for m in plate34_all}

    # Teams, die weder in der Endrunde noch in der Trostrunde (200–299) stehen.
    # Ohne Match.id als zweites Kriterium liefert die Datenbank Zeilen gleicher
    # Rundennummer in beliebiger Reihenfolge – und die ändert sich, sobald eine Zeile
    # aktualisiert wird. Die Anzeige stünde dann anders als die Verarbeitung.
    plate913_matches = Match.query.filter(
        Match.round_no >= phasen.RESTPLAETZE_AB, Match.is_ko.is_(False),
        Match.division_id == division_id
    ).order_by(Match.round_no, Match.id).all()
    plate913_standings = compute_plate9_13_standings(division_id, plate913_matches)
    
    ko_slots = KoSlot.query.filter(KoSlot.division_id == division_id).order_by(
        KoSlot.start_time.is_(None), KoSlot.start_time, KoSlot.round_no, KoSlot.id
    ).all()

    # Aus dem Finaltermin folgt die Halbfinal-Zeit; beides wird im Zeitplan-Kasten
    # angezeigt, damit man sieht, worauf die Reservierung hinplant.
    _courts, _dauer, _pause = vorgaben.get_planungs_parameter()
    halbfinale_start = (
        division.finale_start - timedelta(minutes=_dauer + _pause)
        if division and division.finale_start else None
    )

    return render_template(
        "ko.html",
        finale_start=division.finale_start if division else None,
        halbfinale_start=halbfinale_start,
        finalplan=_finalplan() if darf_abgleichen else [],
        ko_matches=ko_matches,
        db_ko_matches=db_ko_matches,
        ko_count=ko_count,
        ko_slots=ko_slots,
        ko_reiter=ko_reiter(division, db_ko_matches, ko_slots),
        reassign_matches=reassign_matches,
        reassign_editable=reassign_editable,
        reassign_teams=reassign_teams,
        plate34_matches=plate34_matches,
        plate34_is_bracket=plate34_is_bracket,
        trostrunde_namen=trostrunde_namen,
        plate34_by_round=plate34_by_round,
        plate34_grouped=plate34_grouped,
        plate913_matches=plate913_matches,
        plate913_standings=plate913_standings,
        plaetze=phasen.platzierungsbereiche(division_id),
        freilose=phasen.freilose(division_id),
        abweichung=abweichung,
        terminvorschau=terminvorschau(abweichung),
        offen_hier=sum(n for _name, n in phasen.offene_gruppenspiele([division_id])),
        offen_alle=phasen.offene_gruppenspiele(),
        endplaetze=endstand.endplatzierungen(division, mit_verein=False) if division else [],
        # Nur ein Hinweis für die Eingabe – auf die Wertung wirkt sich das Format nicht
        # aus, dort zählt immer, wer mehr Sätze gewonnen hat.
        ko_format_name=ergebnisse.scoring_format_name(
            division.effective_ko_scoring_format if division else None),
        # Plätze/Dauer/Pause aus der Konfiguration – die Formulare belegen sich damit
        # vor, statt sie bei jedem Lauf neu abzufragen.
        **vorgaben.get_planungs_defaults(),
    )