from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from tennis.extensions import db
from tennis.division_utils import get_active_division_id
from tennis.models import Team, SwissMatch
from tennis.einstellungen import einstellung_zahl, modus_aktiv, spielzeiten
import random
from collections import Counter
from tennis.planung import spieltermine
from tennis.wertung import ergebnisse, tabellen
from tennis.zugriff import braucht, darf, oeffentlich

swiss_bp = Blueprint("swiss", __name__)


def swiss_pairings(round_no):
    """
    Gibt (pairings, bye_team) zurück. `bye_team` ist das Team, das in dieser
    Runde spielfrei ist (nur bei ungerader Teamanzahl), sonst None.
    """
    division_id = get_active_division_id()
    teams = Team.query.filter(Team.division_id == division_id, Team.zurueckgezogen_am.is_(None)).all()
    stand = {z["team"].id: z for z in tabellen.swiss_tabelle(division_id)}

    bye_team = None
    if len(teams) % 2 == 1:
        bye_team = _freilos_team(teams, stand, division_id)
        teams = [t for t in teams if t.id != bye_team.id]

    # Sortiere Teams nach Punkten, Satzverhältnis, Spieleverhältnis, dann zufällig
    def sort_key(t):
        z = stand[t.id]
        return (-z["points"], -z["set_diff"], -z["game_diff"], random.random())
    sorted_teams = sorted(teams, key=sort_key)
    # Finde bereits gespielte Paarungen
    # Nur abgeschlossene Matches aus vorherigen Runden als "gespielt" zählen.
    # Dadurch blockieren geplante, aber noch nicht gespielte Paarungen keine neuen Paarungen.
    played = set()
    for m in SwissMatch.query.filter(SwissMatch.round_no < round_no, SwissMatch.division_id == division_id).all():
        if m.team2_id is None:
            continue  # Freilos einer früheren Runde - keine echte Paarung
        if m.is_completed:
            played.add(frozenset([m.team1_id, m.team2_id]))

    punkte = [stand[t.id]["points"] for t in sorted_teams]
    pairs_by_index = _beste_paarung(sorted_teams, punkte, played)
    if pairs_by_index is None:
        # Keine gültige Paarung ohne Wiederholung möglich (extrem seltener
        # Randfall) - Wiederholungen zulassen, damit trotzdem alle spielen.
        pairs_by_index = _beste_paarung(sorted_teams, punkte, set())

    pairings = [(sorted_teams[i], sorted_teams[j]) for i, j in pairs_by_index]
    return pairings, bye_team


def _freilos_team(teams, stand, division_id):
    """Wer in dieser Runde spielfrei ist: zuerst zählt, wer noch nie ohne Spiel gewonnen hat,
    dann die wenigsten Punkte, dann die meisten gespielten Partien (wie FIDE C.04.6, 3.4)."""
    freilose, kampflos, gespielt = Counter(), Counter(), Counter()
    for m in SwissMatch.query.filter_by(division_id=division_id):
        if m.result_type == "bye":
            freilose[m.team1_id] += 1
        elif (m.result_type or "").startswith("walkover"):
            sieger = ergebnisse.determine_winner(m)["winner"]
            kampflos[m.team1_id if sieger == "team1" else m.team2_id] += 1
        elif m.is_completed:
            gespielt.update((m.team1_id, m.team2_id))
    return min(teams, key=lambda t: (
        freilose[t.id], kampflos[t.id], stand[t.id]["points"], -gespielt[t.id],
        stand[t.id]["set_diff"], stand[t.id]["game_diff"], random.random()))


def _beste_paarung(teams, punkte, verboten, max_schritte=50_000):
    """Paart alle Teams (gerade Anzahl) mit möglichst punktgleichen Gegnern.

    `teams` ist nach Rang sortiert, `punkte` gehört dazu, `verboten` enthält die schon
    gespielten Paarungen. Minimiert wird die Summe der quadrierten Punktabstände: Zwei
    kleine Abstände sind besser als ein großer. Unter gleich guten Lösungen gewinnt die
    mit den ranghöchsten Nachbarn.

    Gibt eine Liste von Index-Paaren zurück, oder None wenn unlösbar.
    """
    n = len(teams)
    beste, beste_kosten = None, float("inf")
    gesehen = {}
    schritte = 0

    def suche(frei, kosten, paare):
        nonlocal beste, beste_kosten, schritte
        if not frei:
            beste, beste_kosten = paare, kosten
            return
        # Ohne Rücksicht auf Wiederholungen wären Nachbarn optimal – besser geht es nicht.
        mindestens = sum((punkte[a] - punkte[b]) ** 2 for a, b in zip(frei[::2], frei[1::2]))
        if kosten + mindestens >= beste_kosten or gesehen.get(frei, float("inf")) <= kosten:
            return
        schritte += 1
        gesehen[frei] = kosten
        erster, rest = frei[0], frei[1:]
        for k, j in enumerate(rest):
            # Die Grenze hält große Felder schnell; eine gültige Paarung liegt dann schon vor.
            if beste is not None and schritte > max_schritte:
                return
            if frozenset([teams[erster].id, teams[j].id]) not in verboten:
                suche(rest[:k] + rest[k + 1:], kosten + (punkte[erster] - punkte[j]) ** 2,
                      paare + [(erster, j)])

    suche(tuple(range(n)), 0, [])
    return beste

def freilos_hinweis(teams, runden):
    """Wie viele Spiele und Freilose jedes Team erwartet; None, solange es zu wenige Teams gibt.

    Folgt der Regel in swiss_pairings(): Niemand bekommt ein zweites Freilos, solange
    noch ein Team ohne Freilos übrig ist.
    """
    if teams < 2 or runden < 1:
        return None
    kopf = f"{teams} Teams, {runden} {'Runde' if runden == 1 else 'Runden'}: "
    if teams % 2 == 0:
        return kopf + f"Jedes Team spielt {runden}-mal, Freilose gibt es nicht."
    if runden > teams:
        return kopf + ("Jedes Team hat mindestens ein Freilos. Wer mehrere bekommt, "
                       "hängt vom Turnierverlauf ab.")
    if runden == teams:
        return kopf + f"Jedes Team hat ein Freilos und spielt {runden - 1}-mal."
    ohne = teams - runden
    mit_text = ("Ein Team hat ein Freilos und spielt" if runden == 1
                else f"{runden} Teams haben je ein Freilos und spielen")
    ohne_text = "ein Team spielt" if ohne == 1 else f"{ohne} Teams spielen"
    return kopf + f"{mit_text} {runden - 1}-mal, {ohne_text} {runden}-mal."


def _latest_completed_round_no(division_id):
    """Höchste Runde, für die WIRKLICH alle Ergebnisse eingetragen sind.

    Wichtig für rank_change (siehe swiss()): eine Runde wird auf dieser
    Seite bereits beim bloßen Betrachten angelegt (implizite Generierung
    per GET, kein Entwurf/Veröffentlichen-Konzept). Würde man stattdessen
    einfach "die höchste existierende round_no" als Vergleichsbasis nehmen,
    würde allein das Ansehen der nächsten (noch komplett leeren) Runde die
    Pfeile verfälschen/verschwinden lassen.
    """
    matches = SwissMatch.query.filter(SwissMatch.division_id == division_id).all()
    by_round = {}
    for m in matches:
        by_round.setdefault(m.round_no, []).append(m)
    completed = [r for r, ms in by_round.items() if all(m.is_completed for m in ms)]
    return max(completed) if completed else None


@swiss_bp.route("/swiss/generate", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann Paarungen erzeugen.", "swiss.swiss")
def swiss_generate():
    """Paarungen einer Runde anlegen – ausdrücklich und nur für Admins.

    Früher passierte das beiläufig beim Rendern der Seite. Ein GET (auch durch einen
    Crawler oder eine Link-Vorschau) legte damit Spiele in einer Kategorie an, die gar
    kein Schweizer System spielt.
    """
    round_no = request.form.get("round", type=int) or 1
    division_id = get_active_division_id()
    if not modus_aktiv("swiss_enabled"):
        flash("Das Schweizer System ist in der Konfiguration abgeschaltet.", "warning")
        return redirect(url_for("main.index"))

    if SwissMatch.query.filter_by(round_no=round_no, division_id=division_id).first():
        flash("Für diese Runde gibt es bereits Paarungen.", "warning")
        return redirect(url_for("swiss.swiss", round=round_no))

    pairings, bye_team = swiss_pairings(round_no)
    for t1, t2 in pairings:
        db.session.add(SwissMatch(round_no=round_no, team1_id=t1.id, team2_id=t2.id,
                                  division_id=division_id))
    if bye_team:
        db.session.add(SwissMatch(round_no=round_no, team1_id=bye_team.id, team2_id=None,
                                  division_id=division_id, result_type="bye"))
    db.session.commit()
    flash(f"{len(pairings)} Paarung(en) für Runde {round_no} erzeugt."
          + (" Ein Team hat ein Freilos." if bye_team else ""), "success")
    return redirect(url_for("swiss.swiss", round=round_no))


@swiss_bp.route("/swiss", methods=["GET", "POST"])
@oeffentlich
def swiss():
    round_no = request.args.get("round", type=int) or 1
    division_id = get_active_division_id()
    # Ist der Modus abgeschaltet, ist die Seite auch nicht über die Adresse erreichbar –
    # das Menü blendet sie zwar aus, die Route war aber weiter offen.
    if not modus_aktiv("swiss_enabled"):
        flash("Das Schweizer System ist in der Konfiguration abgeschaltet.", "warning")
        return redirect(url_for("main.index"))
    # Maximale Rundenzahl aus Settings holen (Default: 5)
    max_rounds = einstellung_zahl("swiss_rounds", 5)

    if request.method == "POST":
        # Für POST-Aktionen ist Login erforderlich
        if not current_user.is_authenticated:
            flash("Bitte logge dich ein, um Änderungen vorzunehmen.", "warning")
            return redirect(url_for("auth.login"))
        zeitplan = request.form.get("set_swiss_schedule") == "1"
        if not darf("spielplan" if zeitplan else "ergebnisse"):
            flash("Nur die Turnierleitung darf den Zeitplan ändern." if zeitplan
                  else "Nur Turnierleitung und Spielbetrieb dürfen Ergebnisse eintragen.", "danger")
            return redirect(url_for("swiss.swiss", round=round_no))

        if zeitplan:
            flash(*spieltermine.plane_runde(spieltermine.plan_swiss_round_with_constraints,
                                     division_id, round_no, request.form))
            return redirect(url_for("swiss.swiss", round=round_no))
        # Ergebnisse speichern für alle Sätze
        # Freilose haben kein Formular zur Ergebniseingabe
        errors = ergebnisse.speichere_ergebnisse(
            SwissMatch.query.filter(SwissMatch.division_id == division_id,
                                    SwissMatch.round_no == round_no,
                                    SwissMatch.team2_id.isnot(None)).all(),
            request.form, lambda m: [m.team1, m.team2])
        db.session.commit()
        if errors:
            flash("Einige Ergebnisse konnten nicht gespeichert werden: " + "; ".join(errors), "warning")
        else:
            flash("Ergebnisse gespeichert.", "success")
        return redirect(url_for("swiss.swiss", round=round_no))

    # Prüfe, ob Paarungen für diese Runde existieren
    matches = SwissMatch.query.filter_by(round_no=round_no, division_id=division_id).all()
    final_round = round_no > max_rounds
    if final_round:
        # Nach der letzten Runde: keine neuen Paarungen mehr, Tabelle ist final
        matches = []
    # Paarungen entstehen nur auf ausdrücklichen Klick (POST, siehe swiss_generate).
    # Früher legte sie schon ein GET an – dadurch genügte ein Seitenaufruf, um in einer
    # Kategorie eine Swiss-Runde zu erzeugen, die dort niemand spielt.
    kann_generieren = (
        not matches
        and not final_round
        and darf("spielplan")
    )

    tabelle = tabellen.swiss_tabelle(division_id)
    # Rangänderung seit der letzten ABGESCHLOSSENEN Runde (für Auf-/Abstiegs-
    # Pfeile im Punktestand). Bewusst NICHT einfach "die höchste existierende
    # round_no" - da Runden hier implizit beim Ansehen erzeugt werden, würde
    # allein das Aufrufen der nächsten (noch leeren) Runde die Vergleichsbasis
    # verschieben und die Pfeile verfälschen. Vor Runde 2 gibt es noch keine
    # sinnvolle Vergleichsbasis (die "vorherige" Rangfolge wäre rein
    # alphabetisch), daher erst ab da.
    latest_completed_round_no = _latest_completed_round_no(division_id)
    rank_change = {}
    if latest_completed_round_no is not None and latest_completed_round_no >= 2:
        vorher = {z["team"].id: z["rank"] for z in
                  tabellen.swiss_tabelle(division_id, bis_runde=latest_completed_round_no - 1)}
        rank_change = {z["team"].id: vorher[z["team"].id] - z["rank"] for z in tabelle}

    all_results_entered = bool(matches) and all(m.is_completed for m in matches)

    # Endrunde nur anzeigen, wenn alle Ergebnisse der letzten Runde eingetragen sind
    show_final = (round_no > max_rounds) or (round_no == max_rounds and all_results_entered)
    return render_template(
        "swiss.html",
        matches=matches,
        round_no=round_no,
        tabelle=tabelle,
        rank_change=rank_change,
        freilos_hinweis=freilos_hinweis(sum(not z["team"].zurueckgezogen_am for z in tabelle), max_rounds),
        kann_generieren=kann_generieren,
        max_rounds=max_rounds,
        final_round=show_final,
        all_results_entered=all_results_entered,
        **spielzeiten(),
    )
