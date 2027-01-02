"""Welche Runde ist was: Gruppenphase, KO, Trostrunde, weitere Plätze."""
import json
import re

from tennis.division_utils import get_divisions
from tennis.extensions import db
from tennis.models import Division, Group, Match, Team

#: Nebenrunden für die im KO ausgeschiedenen Teams. Sie sind keine KO-Spiele, können
#: aber erst nach der Gruppenphase stattfinden – ihre Teilnehmer stehen vorher nicht fest.
TROSTGRUPPEN_PRAEFIX = "Trostgruppe"

#: Ab dieser Rundennummer beginnen die Runden, die erst mit dem KO-Tableau entstehen:
#: Platzierungsrunden (201 …) und Trostgruppen (211 …). Die Gruppenphase nutzt 1, 2, 3.
#: Das Label allein reicht als Abgrenzung nicht – "Platzierung R1 – 1" trägt kein
#: Trostgruppen-Präfix, gehört aber genauso wenig in Gruppentabelle und Gruppen-Zeitplan.
NACH_GRUPPENPHASE_AB = 200

#: Ab hier spielen die Teams, die auch in der Trostrunde (200–299) keinen Platz haben.
RESTPLAETZE_AB = 300

#: Interne Kurzlabels, die für Teilnehmer nichts sagen. Die beiden Halbfinals einer
#: Platzierungsrunde gehören außerdem unter dieselbe Überschrift.
KO_ANZEIGE_NAMEN = {
    106: "Halbfinale um Platz 5–8",
    107: "Halbfinale um Platz 5–8",
    108: "Viertelfinale der Verlierer",
    109: "Viertelfinale der Verlierer",
    110: "Viertelfinale der Verlierer",
    111: "Viertelfinale der Verlierer",
    112: "Halbfinale um Platz 9–12",
    113: "Halbfinale um Platz 9–12",
    116: "Halbfinale um Platz 13–16",
    117: "Halbfinale um Platz 13–16",
}


#: Endrunden mit Freilosen: (Gruppen, weiter je Gruppe) -> Teams mit Freilos in der ersten Runde.
FREILOSFELDER = {(3, 2): 2, (2, 3): 2, (4, 3): 4, (3, 4): 4}


def endrunde_moeglich(anzahl_gruppen, breite):
    """Ob sich aus so vielen Gruppen mit so vielen Aufsteigern ein Tableau bilden lässt."""
    return (anzahl_gruppen, breite) in FREILOSFELDER or (
        anzahl_gruppen % 2 == 0 and breite % 2 == 0 and anzahl_gruppen * breite in (4, 8, 16))


def endrunde_hindernis(division):
    """Warum aus den Gruppen der Kategorie keine Endrunde wird, als Satz; None, wenn nichts dagegen spricht."""
    gruppen = Group.query.filter_by(division_id=division.id).order_by(Group.name).all()
    breite = division.ko_per_group or 2
    if len(gruppen) < 2:
        return None
    if not endrunde_moeglich(len(gruppen), breite):
        moeglich = [str(b) for b in (2, 3, 4, 8) if endrunde_moeglich(len(gruppen), b)]
        if not moeglich:
            return "Eine Endrunde gibt es nur mit zwei, drei, vier oder acht Gruppen."
        return (f"Bei {len(gruppen)} Gruppen geht „Weiter je Gruppe“ nur mit "
                f"{' oder '.join([', '.join(moeglich[:-1]), moeglich[-1]] if moeglich[1:] else moeglich)}.")
    groessen = {g.name: Team.query.filter_by(group_id=g.id).count() for g in gruppen}
    zu_klein = [f"{name} hat nur {n}" for name, n in groessen.items() if n < breite]
    if any(groessen.values()) and zu_klein:
        return f"Es sollen {breite} Teams je Gruppe weiterkommen, aber {', '.join(zu_klein)}."
    return None


def freilos_hinweise(division_id):
    """Platzhalter der Teams mit Freilos, das erste trifft auf den Sieger des ersten Spiels usw."""
    gruppen = Group.query.filter_by(division_id=division_id).order_by(Group.name).all()
    if len(gruppen) == 3:
        return ("Bester Gruppensieger", "Zweitbester Gruppensieger", "Bester Gruppenzweiter",
                "Drittbester Gruppensieger")
    return tuple(f"1. {g.name}" for g in gruppen)


def ko_anzeige_name(round_no, round_label):
    """Lesbare Bezeichnung einer KO-Runde; interne Kurzlabels werden ersetzt."""
    return KO_ANZEIGE_NAMEN.get(round_no) or round_label or f"Runde {round_no}"


def ist_trostgruppe(match):
    return (match.round_label or "").startswith(TROSTGRUPPEN_PRAEFIX)


def gruppenphase_filter():
    """SQL-Bedingung für echte Gruppenspiele: weder KO noch Trostgruppe.

    `is_ko.is_(False)` allein reicht nicht. Die Trostgruppen sind Jeder-gegen-Jeden und
    deshalb bewusst keine KO-Spiele – sie entstehen aber erst beim Erzeugen des
    KO-Tableaus und gehören nicht zur Vorrunde. Wer nur nach `is_ko` filtert, zeigt sie
    im Gruppen-Zeitplan an und rechnet sie in Gruppentabellen und Fortschrittsanzeigen
    mit. Für die Zeitplanung ist der Filter dagegen *nicht* gedacht: dort werden die
    Trostgruppen bewusst mitgeplant (siehe `_gruppenphase_zuerst`).
    """
    from sqlalchemy import and_, not_, or_

    return and_(
        Match.is_ko.is_(False),
        Match.round_no < NACH_GRUPPENPHASE_AB,
        or_(Match.round_label.is_(None),
            not_(Match.round_label.startswith(TROSTGRUPPEN_PRAEFIX))),
    )


def _gruppenphase_zuerst(matches):
    """Echte Gruppenspiele vor Trostgruppen, sonst Reihenfolge wie gehabt.

    Ohne das belegten Trostgruppen-Spiele Slots der Gruppenphase und schoben deren
    Partien auf spätere Turniertage – obwohl sie selbst erst danach gespielt werden
    können.
    """
    return sorted(matches, key=lambda m: (ist_trostgruppe(m), m.round_no, m.id))


def offene_gruppenspiele(division_ids=None):
    """Noch nicht gewertete Gruppenspiele je Kategorie als Liste (name, anzahl)."""
    abfrage = Match.query.filter(gruppenphase_filter())
    if division_ids is not None:
        abfrage = abfrage.filter(Match.division_id.in_(division_ids))
    offen = {}
    for match in abfrage:
        if not match.is_completed:
            offen[match.division_id] = offen.get(match.division_id, 0) + 1
    return [(d.name, offen[d.id]) for d in get_divisions() if d.id in offen]


def _spiele_in_runde(division_id, round_no):
    return Match.query.filter_by(division_id=division_id, is_ko=True, round_no=round_no).count()


def ist_sechserfeld(division_id):
    """Sechs Teams: Das Viertelfinale hat nur zwei Spiele, zwei Teams haben ein Freilos."""
    return _spiele_in_runde(division_id, 100) == 2


def ist_zwoelferfeld(division_id):
    """Zwölf Teams: Das Achtelfinale hat nur vier Spiele, vier Teams haben ein Freilos."""
    return _spiele_in_runde(division_id, 99) == 4


def freilose(division_id):
    """Die Teams mit Freilos in der Reihenfolge von `freilos_hinweise()`; sonst leer."""
    division = db.session.get(Division, division_id) if division_id else None
    if division is None or not division.ko_freilose:
        return []
    if not (ist_sechserfeld(division_id) or ist_zwoelferfeld(division_id)):
        return []
    return [t for t in (db.session.get(Team, tid) for tid in json.loads(division.ko_freilose)) if t]


def _erster_platzierungsrang(division_id):
    """Ab welchem Rang die Platzierungsrunde spielt: eins hinter dem KO-Feld.

    Vier Teams im KO -> die Platzierungsrunde macht die Plätze 5 bis 8 aus.
    """
    teams = {t for m in Match.query.filter_by(division_id=division_id, is_ko=True).all()
             for t in (m.team1_id, m.team2_id)}
    teams |= {t.id for t in freilose(division_id)}
    return len(teams) + 1 if teams else None


def platzierungsbereiche(division_id):
    """Um welche Plätze Trostrunde und Restplätze gehen: {"trost": (9, 16), "rest": (17, 20)}.

    Ein Eintrag fehlt, wenn es die Runde nicht gibt oder das KO-Feld noch nicht steht.
    """
    ab = _erster_platzierungsrang(division_id)
    trost, rest = set(), set()
    for m in Match.query.filter(Match.division_id == division_id, Match.is_ko.is_(False),
                                Match.round_no >= NACH_GRUPPENPHASE_AB):
        (rest if m.round_no >= RESTPLAETZE_AB else trost).update({m.team1_id, m.team2_id} - {None})
    bereiche = {}
    for name, teams in (("trost", trost), ("rest", rest)):
        if ab and teams:
            bereiche[name] = (ab, ab + len(teams) - 1)
            ab += len(teams)
    return bereiche


def trostgruppe_nr(match):
    return (match.round_no - 210) // 10


def trostgruppen_nach_rang(anzahl_gruppen):
    """Ob jede Trostgruppe aus den Teams desselben Gruppenplatzes besteht und eigene Plätze ausspielt.

    Bei mehr Gruppen wären das zu viele Spiele je Team, dort zählt eine gemeinsame Tabelle.
    """
    return anzahl_gruppen <= 4


def trostgruppen_bereiche(division_id):
    """{Nummer der Trostgruppe: (erster, letzter Platz)}, leer bei einer gemeinsamen Tabelle."""
    if not trostgruppen_nach_rang(Group.query.filter_by(division_id=division_id).count()):
        return {}
    teams = {}
    for m in Match.query.filter(Match.division_id == division_id, Match.is_ko.is_(False),
                                Match.round_no >= 210, Match.round_no < RESTPLAETZE_AB):
        teams.setdefault(trostgruppe_nr(m), set()).update({m.team1_id, m.team2_id} - {None})
    ab, bereiche = _erster_platzierungsrang(division_id), {}
    for nr in sorted(teams) if ab else ():
        bereiche[nr] = (ab, ab + len(teams[nr]) - 1)
        ab += len(teams[nr])
    return bereiche


def trostfelder(gruppengroessen, breite):
    """Wie viele Felder der Trostrunde über Kreuz spielen, jedes so breit wie die Endrunde; 0: keins.

    Das zweite Feld machen bei 6er-Gruppen die Fünften und Sechsten, wenn sonst jeder gegen jeden zu
    viele Spiele wären.
    """
    anzahl = len(gruppengroessen)
    if not anzahl or anzahl % 2 or breite % 2 or min(gruppengroessen) < 2 * breite:
        return 0
    felder = min(gruppengroessen) // breite - 1 if anzahl >= 4 else 1
    if sum(gruppengroessen) - (felder + 1) * breite * anzahl != 1:
        return felder
    # Ein einzelnes Team bliebe ohne Spiel.
    return 0 if felder == 1 and trostgruppen_nach_rang(anzahl) else 1


def trost_feldgroesse(division_id):
    """Spiele je Feld in der ersten Runde der Trostrunde über Kreuz: so viele wie in der Endrunde."""
    if not division_id:
        return 0
    erste_runde = Match.query.filter_by(division_id=division_id, round_no=201).count()
    ko = [nr for nr, in db.session.query(Match.round_no).filter_by(division_id=division_id, is_ko=True)]
    endrunde = ko.count(min(ko)) if ko else 0
    return endrunde if endrunde > 1 and erste_runde % endrunde == 0 else erste_runde


def trost_feld(spiel, feldgroesse=None):
    """(Position in der Runde, erste Position des Feldes, Spiele im Feld) in der Trostrunde über Kreuz.

    Nach jeder Runde teilt sich ein Feld: Seine Sieger spielen in der nächsten Runde auf der
    vorderen Hälfte der Positionen um die besseren Plätze, seine Verlierer auf der hinteren.
    Wer viele Spiele einer Kategorie abfragt, gibt `feldgroesse` (`trost_feldgroesse()`) mit.
    """
    treffer = re.match(r"^Platzierung R\d+\s*[–-]\s*(\d+)", spiel.round_label or "")
    position = int(treffer.group(1)) - 1 if treffer else 0
    if feldgroesse is None:
        feldgroesse = trost_feldgroesse(getattr(spiel, "division_id", None))
    groesse = max(feldgroesse >> (spiel.round_no - 201), 2)
    return position, position // groesse * groesse, groesse


def trostrunde_anzeige_name(match, ab_rang=None, feldgroesse=None):
    """Lesbarer Name eines Spiels der Trostrunde (round_no 200+).

    Alles ab `NACH_GRUPPENPHASE_AB` ist die Trostrunde: die Teams, die es nicht ins
    KO geschafft haben, spielen ihre Plätze unter sich aus. Je nach Feldgröße als
    kleines Tableau ("Platzierung R1 – 1", "Platzierung Finale") oder als
    Jeder-gegen-Jeden ("Trostgruppe 1, Runde 2").

    Die internen Bezeichnungen bleiben in der Datenbank stehen – über sie ordnet
    `adopt_ko_slots` die reservierten Termine zu. In der Oberfläche haben sie nichts
    zu suchen: "Platzierung Finale" liest sich wie *das* Finale, gemeint ist aber das
    Spiel um Platz 5 der Trostrunde.
    """
    label = (match.round_label or "").strip() or f"Runde {match.round_no}"

    if label.startswith(TROSTGRUPPEN_PRAEFIX):
        return label  # "Trostgruppe 1, Runde 2" sagt schon alles

    # "Platzierung R1 – 2" = zweites Spiel der ersten Runde. Die Nummer muss bleiben,
    # sonst heißen im Ablaufplan zwei Partien gleich.
    runde = re.match(r"^Platzierung R(\d+)(?:\s*[–-]\s*(\d+))?", label)
    if runde:
        name = f"Trostrunde, Runde {runde.group(1)}"
        if runde.group(2):
            name += f" – Spiel {runde.group(2)}"
        if not ab_rang:
            return name
        _position, beginn, groesse = trost_feld(match, feldgroesse)
        erster = ab_rang + 2 * beginn
        return f"{name} (um Platz {erster}–{erster + 2 * groesse - 1})"

    if label.startswith("Platzierung Finale"):
        return (f"Trostrunde – Spiel um Platz {ab_rang}" if ab_rang
                else "Trostrunde – Endspiel")

    platz = _spiel_um_platz(label)
    if platz:
        return f"Trostrunde – Spiel um Platz {platz}"

    return label


def _spiel_um_platz(round_label):
    """Aus "Spiel um Platz 5" die 5 ziehen; sonst None."""
    treffer = re.match(r"^Spiel um Platz (\d+)$", (round_label or "").strip())
    return int(treffer.group(1)) if treffer else None
