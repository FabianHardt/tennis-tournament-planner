"""Ein Team zieht zurück: Seine offenen Spiele gehen kampflos an die Gegner, Gespieltes bleibt."""
from datetime import datetime

from sqlalchemy import or_

from tennis.extensions import db
from tennis.models import Match, SwissMatch, Team
from tennis.planung import folgerunde, paarungstausch, terminpruefung
from tennis.wertung import ergebnisse
from tennis.wertung.phasen import NACH_GRUPPENPHASE_AB


def ausgelost(division_id):
    """Ob es die Endrunde oder Trostrunde schon gibt."""
    return Match.query.filter(Match.division_id == division_id,
                              or_(Match.is_ko, Match.round_no >= NACH_GRUPPENPHASE_AB)).first() is not None


def spiele(team):
    return [m for modell in (Match, SwissMatch) for m in modell.query.filter(
        or_(modell.team1_id == team.id, modell.team2_id == team.id)).order_by(modell.round_no, modell.id)]


def _zurueckgezogene(division_id):
    # In Python gefiltert, damit es auch in der Vorschau stimmt, in der nichts in der Datenbank steht.
    return [t for t in Team.query.filter_by(division_id=division_id) if t.zurueckgezogen_am]


def raeume_plaetze(division_id):
    """Vor dem Auslosen: Auch wer erst in der vorigen Auslosung ausfiel, belegt keinen Platz mehr."""
    for team in _zurueckgezogene(division_id):
        team.ohne_endrunde = True


def werte_kampflos(division_id):
    """Alle offenen Spiele zurückgezogener Teams werten, ohne Commit. Gibt die Spiele zurück.

    Gehört hinter jeden Weg, auf dem Spiele entstehen oder neue Gegner bekommen.
    """
    raus = {t.id: t.zurueckgezogen_am for t in _zurueckgezogene(division_id)}
    if not raus:
        return []
    if not ausgelost(division_id):
        raeume_plaetze(division_id)
    gewertet = []
    for modell in (Match, SwissMatch):
        for m in modell.query.filter_by(division_id=division_id).order_by(modell.round_no, modell.id):
            if m.is_completed or not m.team2_id or not {m.team1_id, m.team2_id} & raus.keys():
                continue
            # Sind beide zurückgezogen, kommt weiter, wer länger dabei war.
            sieger = 1 if raus.get(m.team1_id, datetime.max) >= raus.get(m.team2_id, datetime.max) else 2
            art = "retirement" if m.auf_platz() and m.begonnen_am else "walkover"
            if art == "walkover":
                m.nimm_aufruf_zurueck()
            ergebnisse.apply_match_result(m, f"{art}_team{sieger}", None, None)
            gewertet.append(m)
    return gewertet


def ziehe_zurueck(team):
    """Ohne Commit; gibt die kampflos gewerteten Spiele zurück."""
    team.zurueckgezogen_am = datetime.now()
    return werte_kampflos(team.division_id)


def _ging_an_gegner(m, team, arten=("walkover", "retirement")):
    """Ob das Spiel seit dem Rückzug von `team` ohne Sätze an den Gegner ging."""
    gegner = "team2" if m.team1_id == team.id else "team1"
    return bool(m.result_type in [f"{art}_{gegner}" for art in arten]
                and m.result_entered_at and m.result_entered_at >= team.zurueckgezogen_am)


def kampflos_durch_rueckzug(m):
    return (m.result_type or "").startswith("walkover") and any(
        t and t.zurueckgezogen_am and _ging_an_gegner(m, t, ("walkover",)) for t in (m.team1, m.team2))


def _durch_rueckzug(team):
    return (m for m in spiele(team) if _ging_an_gegner(m, team))


def nimm_zurueck(team):
    """Das Team spielt wieder mit, ohne Commit. Gibt (Hindernisse, wieder offene Spiele) zurück.

    Bei Hindernissen muss der Aufrufer alles verwerfen.
    """
    if team.ohne_endrunde and ausgelost(team.division_id):
        return ["Die Endrunde ist inzwischen ohne das Team ausgelost."], []
    offen = list(_durch_rueckzug(team))
    if any(isinstance(m, SwissMatch) and paarungstausch.folgerunde(m) for m in offen):
        return ["Die nächste Runde im Schweizer System ist schon ausgelost."], []
    vorher = folgerunde.merke_sieger(
        [m for m in offen if isinstance(m, Match) and not terminpruefung._ist_gruppenspiel(m)])
    team.zurueckgezogen_am, team.ohne_endrunde = None, False
    for m in offen:
        ergebnisse.apply_match_result(m, "normal", None, None)
    korrektur = folgerunde.Korrektur(vorher)
    if korrektur.gesperrt:
        return korrektur.gesperrt, []
    korrektur.speichere()
    db.session.flush()
    werte_kampflos(team.division_id)
    return [], [m for m in offen if m not in korrektur.entfaellt and not m.is_completed]
