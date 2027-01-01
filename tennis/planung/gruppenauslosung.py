"""Teams auf Gruppen losen: Gesetzte in verschiedene Gruppen, gleiche Vereine möglichst getrennt."""
import random
import re
from collections import Counter, defaultdict, namedtuple
from itertools import combinations

VERSUCHE = 30

#: `plaetze` und `gleichauf`: [(Team, LK, Spieler ohne LK)], `ohne_lk`: Teams, bei denen keine bekannt ist.
Empfehlung = namedtuple("Empfehlung", "plaetze gleichauf ohne_lk")


def setzliste(teams, anzahl_gruppen):
    """Die gesetzten Teams der Reihe nach, höchstens eins je Gruppe."""
    gesetzt = sorted((t for t in teams if t.setzplatz), key=lambda t: (t.setzplatz, t.id))
    return gesetzt[:anzahl_gruppen]


def team_lk(team):
    """(Durchschnitt der bekannten LKs oder None, Spieler ohne LK)."""
    spieler = [p for p in (team.player1, team.player2, team.player3) if p]
    bekannt = [p.lk for p in spieler if p.lk is not None]
    return round(sum(bekannt) / len(bekannt), 2) if bekannt else None, [p for p in spieler if p.lk is None]


def empfehlung(teams, anzahl_gruppen):
    """Setzliste nach LK, die niedrigste zuerst. `gleichauf` hätte den letzten Platz genauso verdient."""
    bewertet = [(t, *team_lk(t)) for t in teams]
    sortiert = sorted((b for b in bewertet if b[1] is not None), key=lambda b: (b[1], b[0].id))
    plaetze, rest = sortiert[:anzahl_gruppen], sortiert[anzahl_gruppen:]
    return Empfehlung(plaetze, [b for b in rest if b[1] == plaetze[-1][1]], [t for t, lk, _ in bewertet if lk is None])


def _vereine(team):
    """{Vergleichsform: Schreibweise} aller Vereine im Team."""
    vereine = {}
    for spieler in (team.player1, team.player2, team.player3):
        name = ((spieler and spieler.club_name) or "").strip()
        worte = re.findall(r"\w+", re.sub(r"\be\.?\s*v\b\.?", " ", name.casefold()))
        if worte:
            vereine.setdefault(" ".join(worte), name)
    return vereine


def lose(teams, gruppen, vereine_trennen=True, zufall=random):
    """{team_id: group_id}, die Gruppen höchstens ein Team auseinander."""
    if not gruppen or len(teams) < len(gruppen):
        raise ValueError("Es braucht mindestens ein Team je Gruppe.")
    gesetzt = setzliste(teams, len(gruppen))
    vereine = {t.id: set(_vereine(t)) for t in teams} if vereine_trennen else {}
    je_verein = Counter(v for namen in vereine.values() for v in namen)
    # So viele Paare aus demselben Verein bleiben auch bei bester Verteilung in einer Gruppe.
    unvermeidbar = sum(_paare(anzahl // len(gruppen) + (nr < anzahl % len(gruppen)))
                       for anzahl in je_verein.values() for nr in range(len(gruppen)))
    beste = None
    for _ in range(VERSUCHE):
        zuordnung = _ziehe(teams, gesetzt, [g.id for g in gruppen], zufall)
        if not vereine_trennen:
            return zuordnung
        doppelt = _entzerre(zuordnung, {t.id for t in gesetzt}, vereine, zufall)
        if beste is None or doppelt < beste[0]:
            beste = doppelt, zuordnung
        if doppelt <= unvermeidbar:
            break
    return beste[1]


def _paare(anzahl):
    return anzahl * (anzahl - 1) // 2


def _ziehe(teams, gesetzt, gruppen, zufall):
    gruppen = zufall.sample(gruppen, len(gruppen))
    zuordnung = {t.id: gruppe for t, gruppe in zip(gesetzt, gruppen)}
    # Sonst bekämen immer die Gruppen mit den Gesetzten das überzählige Team.
    gruppen = zufall.sample(gruppen, len(gruppen))
    plaetze = Counter(gruppen[nr % len(gruppen)] for nr in range(len(teams))) - Counter(zuordnung.values())
    rest = [t.id for t in teams if t.id not in zuordnung]
    zufall.shuffle(rest)
    return zuordnung | dict(zip(rest, plaetze.elements()))


def _entzerre(zuordnung, gesetzt, vereine, zufall):
    """Tauscht Teams, solange das Paare aus demselben Verein trennt; gibt die übrigen zurück.

    Gesetzte tauschen nur untereinander, damit sie in verschiedenen Gruppen bleiben.
    """
    anzahl = Counter((gruppe, v) for team, gruppe in zuordnung.items() for v in vereine[team])
    paare = [(a, b) for a, b in combinations(zuordnung, 2) if (a in gesetzt) == (b in gesetzt)]
    while True:
        zufall.shuffle(paare)
        gewinn, tausch = 0, None
        for a, b in paare:
            ga, gb = zuordnung[a], zuordnung[b]
            if ga == gb:
                continue
            neu = (sum(anzahl[ga, v] - 1 - anzahl[gb, v] for v in vereine[a] - vereine[b])
                   + sum(anzahl[gb, v] - 1 - anzahl[ga, v] for v in vereine[b] - vereine[a]))
            if neu > gewinn:
                gewinn, tausch = neu, (a, b)
        if tausch is None:
            return sum(_paare(n) for n in anzahl.values())
        a, b = tausch
        for team, ziel in ((a, zuordnung[b]), (b, zuordnung[a])):
            anzahl.subtract((zuordnung[team], v) for v in vereine[team])
            anzahl.update((ziel, v) for v in vereine[team])
        zuordnung[a], zuordnung[b] = zuordnung[b], zuordnung[a]


def gleiche_vereine(teams):
    """[(Verein, Teams)] für jeden Verein, der unter diesen Teams mehrfach vorkommt."""
    namen, beteiligte = {}, defaultdict(list)
    for team in teams:
        for schluessel, name in _vereine(team).items():
            namen.setdefault(schluessel, name)
            beteiligte[schluessel].append(team)
    return [(namen[s], dabei) for s, dabei in beteiligte.items() if len(dabei) > 1]


def ziehung(teams, gruppen):
    """[(Gruppe, [(Nummer, Team)])] in der Reihenfolge, in der die Live-Auslosung die Teams zieht.

    Erst die Gesetzten, dann die übrigen gemischt. Dieselbe Zuordnung ergibt immer dieselbe Reihenfolge.
    None, solange Teams keine Gruppe haben oder Gruppen leer sind.
    """
    if len(gruppen) < 2 or {t.group_id for t in teams} != {g.id for g in gruppen}:
        return None
    gesetzt = setzliste(teams, len(gruppen))
    rest = sorted((t for t in teams if t not in gesetzt), key=lambda t: t.id)
    random.Random(str([(t.id, t.group_id) for t in rest])).shuffle(rest)
    nummeriert = list(enumerate(gesetzt + rest, 1))
    return [(g, [(nr, t) for nr, t in nummeriert if t.group_id == g.id]) for g in gruppen]
