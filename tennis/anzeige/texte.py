"""Namen, Zeiten und Ergebnisse als lesbarer Text."""
from datetime import datetime

from tennis.models import FreizeitMatch


def paarung(match):
    """"Team 1 vs. Team 2" für Meldungen."""
    if isinstance(match, FreizeitMatch):
        namen = (_freizeit_pair_name(match.team1_player1, match.team1_player2),
                 _freizeit_pair_name(match.team2_player1, match.team2_player2))
    else:
        namen = [t.name if t else "?" for t in (match.team1, match.team2)]
    return " vs. ".join(namen)


def euro(betrag):
    return f"{betrag:.2f} €".replace(".", ",")


def zeitpunkt(datum, uhrzeit):
    """Datum und Uhrzeit aus einem Formular. None, wenn eins fehlt; ValueError, wenn ungültig."""
    datum, uhrzeit = str(datum or "").strip(), str(uhrzeit or "").strip()
    if not datum or not uhrzeit:
        return None
    return datetime.strptime(f"{datum} {uhrzeit}", "%Y-%m-%d %H:%M")


def is_singles_division(division):
    return bool(division and division.discipline in ("Einzel", "Herren Einzel", "Damen Einzel"))


def auto_team_name(players):
    """Automatisch generierter Teamname aus den Spielernamen."""
    return " & ".join(p.name for p in players if p)[:200]


def team_display_name(team, division):
    """Anzeigename eines Teams: im Einzel der Spielername, sonst der Teamname."""
    if team is None:
        return "–"
    if is_singles_division(division) and team.player1:
        return team.player1.name
    return team.name or "–"


def spielernamen(team, division):
    """Die Namen aller Spieler eines Teams, im Einzel nur einer."""
    if is_singles_division(division) and team.player1:
        return [team.player1.name]
    return [p.name for p in (team.player1, team.player2, team.player3) if p]


#: Wochentage ausgeschrieben – "Sa" liest sich auf einem Beamer aus zehn Metern schlecht.
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def tag_label(tag):
    """"Samstag, 15.08.2026" – die Beschriftung eines Spieltags."""
    return f"{WOCHENTAGE[tag.weekday()]}, {tag.strftime('%d.%m.%Y')}"


def wann_und_wo(zeitpunkt, platz=None, ca=""):
    """"Samstag, 15.08., 10:15 Uhr, Platz 2" – Termin einer Partie als Satzanfang.

    `ca` steht vor der Uhrzeit, siehe `plaetze.Platzsicht`.
    """
    text = (f"{WOCHENTAGE[zeitpunkt.weekday()]}, {zeitpunkt.strftime('%d.%m.')}, {ca}{zeitpunkt.strftime('%H:%M')} Uhr"
            if zeitpunkt else "Termin steht noch nicht fest")
    return f"{text}, {platz}" if platz else text


def kurz_wann_und_wo(zeitpunkt, platz=None, ca=""):
    """„So 27.12., 11:00 · Platz 2“ – für Spielkarten, wo wann_und_wo() umbricht."""
    text = (f"{WOCHENTAGE[zeitpunkt.weekday()][:2]} {zeitpunkt.strftime('%d.%m.')}, {ca}{zeitpunkt.strftime('%H:%M')}"
            if zeitpunkt else "Termin offen")
    return f"{text} · {platz}" if platz else text


def ungefaehr_wann(zeitpunkt):
    """„Samstag, 15.08., gegen 14 Uhr“ – für Termine, die sich noch verschieben können."""
    uhrzeit = f"{zeitpunkt.hour}:{zeitpunkt.minute:02d}" if zeitpunkt.minute else zeitpunkt.hour
    return f"{WOCHENTAGE[zeitpunkt.weekday()]}, {zeitpunkt.strftime('%d.%m.')}, gegen {uhrzeit} Uhr"


def format_score(m, gedreht=False):
    """Lesbarer Satzstand einer Partie, oder None wenn noch nichts erfasst ist.

    `gedreht` dreht den Stand auf die Sicht von Team 2. Wer seinen eigenen Spielplan
    liest, will „3:9 – Niederlage" sehen und nicht „9:3 – Niederlage".
    """
    rt = getattr(m, "result_type", None) or "normal"
    if rt in ("walkover_team1", "walkover_team2"):
        return "kampflos"
    if rt in ("retirement_team1", "retirement_team2"):
        return "Aufgabe"
    parts = []
    for s1, s2 in [
        (m.satz1score1, m.satz1score2),
        (getattr(m, "satz2score1", None), getattr(m, "satz2score2", None)),
        (getattr(m, "satz3score1", None), getattr(m, "satz3score2", None)),
    ]:
        if s1 is not None and s2 is not None:
            parts.append(f"{s2}:{s1}" if gedreht else f"{s1}:{s2}")
    return " / ".join(parts) if parts else None


def vor_wie_lange(zeitpunkt, jetzt):
    """"vor 3 Min" / "vor 2 Std" – kurz genug für eine Beamer-Zeile."""
    if not zeitpunkt:
        return ""
    minuten = int((jetzt - zeitpunkt).total_seconds() // 60)
    if minuten < 1:
        return "gerade eben"
    if minuten < 60:
        return f"vor {minuten} Min"
    stunden = minuten // 60
    if stunden < 24:
        return f"vor {stunden} Std"
    return zeitpunkt.strftime("%d.%m. %H:%M")


def in_wie_lange(zeitpunkt, jetzt):
    """"in 25 Min" / "in 2 Std" – das Gegenstück für Partien, die noch kommen.

    Ein Zeitpunkt in der Vergangenheit ergibt "jetzt": auf der Tafel steht daneben
    ohnehin, dass die Partie läuft.
    """
    if not zeitpunkt:
        return ""
    minuten = int((zeitpunkt - jetzt).total_seconds() // 60)
    if minuten <= 0:
        return "jetzt"
    if minuten < 60:
        return f"in {minuten} Min"
    stunden = minuten // 60
    if stunden < 24:
        return f"in {stunden} Std"
    return zeitpunkt.strftime("%d.%m. %H:%M")


def _freizeit_pair_name(p1, p2):
    return " & ".join(p.name for p in (p1, p2) if p) or "–"


def team_mit_verein(team, division):
    """Teamname samt Verein – für die Siegerliste, wo vorgelesen wird.

    Spielen alle aus demselben Verein, steht er einmal hinter dem Team. Sonst hängt
    er hinter jedem Namen, weil er sonst dem falschen zugeordnet würde. Fehlt der
    Verein (nicht jeder Datensatz hat einen), bleibt der Name einfach allein stehen.
    """
    if team is None:
        return "–"

    spieler = [p for p in (team.player1, team.player2, team.player3) if p]
    if not spieler:
        return team_display_name(team, division)

    vereine = [(p.club_name or "").strip() for p in spieler]
    if not any(vereine):
        return team_display_name(team, division)  # nichts hinterlegt – Name bleibt Name
    if all(vereine) and len(set(vereine)) == 1:
        return f"{team_display_name(team, division)} ({vereine[0]})"

    teile = []
    for p, verein in zip(spieler, vereine):
        teile.append(f"{p.name} ({verein})" if verein else p.name)
    return " & ".join(teile)
