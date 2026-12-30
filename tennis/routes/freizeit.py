from flask import Blueprint, render_template, request, redirect, url_for, flash
from tennis.models import db, FreizeitMatch
from tennis.einstellungen import einstellung_zahl, spielzeiten
from tennis.division_utils import get_active_division_id, get_division_players
import random
from tennis.planung import spieltermine
from tennis.wertung import ergebnisse
from tennis import utils
from tennis.zugriff import braucht, darf
from datetime import datetime

freizeit_bp = Blueprint('freizeit', __name__)


def _wenig_gespielte_zuerst(spieler, mindestens):
    """Nach bisherigen Spielen sortiert, die vordere Hälfte gemischt."""
    spieler = sorted(spieler, key=lambda p: p.games_played or 0)
    k = max(mindestens, len(spieler) // 2)
    return random.sample(spieler[:k], min(k, len(spieler))) + spieler[k:]


@freizeit_bp.route('/freizeit', methods=['GET', 'POST'])
@braucht("ergebnisse", 'Nur Turnierleitung und Spielbetrieb können den Freizeitmodus öffnen.', 'main.index', 'danger')
def freizeit():

    division_id = get_active_division_id()

    players = get_division_players(division_id)

    from tennis.models import Division
    active_division = Division.query.get(division_id)
    freizeit_team_mode = "mixed" if active_division and (active_division.discipline or "").lower() == "mixed" else "doppel"
    max_rounds = einstellung_zahl("freizeit_rounds", 5)
    matches = FreizeitMatch.query.filter(
        FreizeitMatch.division_id == division_id
    ).order_by(FreizeitMatch.round_no, FreizeitMatch.id).all()
    round_no = request.args.get('round', 1, type=int)
    num_parallel = request.form.get('num_parallel', 2, type=int) if request.method == 'POST' else 2

    if not darf("spielplan") and {'draw_teams', 'set_freizeit_schedule'} & request.form.keys():
        flash('Nur die Turnierleitung kann auslosen und Termine setzen.', 'danger')
        return redirect(url_for('freizeit.freizeit', round=round_no))

    if request.method == 'POST' and 'draw_teams' in request.form:
        # IDs already used in this round (avoid duplicates)
        used_ids = set()
        for m in matches:
            if m.round_no == round_no:
                used_ids.update(pid for pid in [
                    m.team1_player1_id, m.team1_player2_id,
                    m.team2_player1_id, m.team2_player2_id,
                ] if pid)

        frei = [p for p in players if p.id not in used_ids]
        if freizeit_team_mode == 'mixed':
            herren, damen, ohne = utils.nach_geschlecht(frei)
            if len(herren) < 2 or len(damen) < 2:
                meldung = ('Für eine Mixed-Partie braucht es 2 Frauen und 2 Männer, frei sind '
                           f'{len(damen)} und {len(herren)}.')
                if ohne:
                    meldung += (' Bei diesen Personen fehlt das Geschlecht: '
                                + ', '.join(p.name for p in ohne) + '.')
                flash(meldung, 'warning')
                return redirect(url_for('freizeit.freizeit', round=round_no))
            pool = [p for paar in zip(_wenig_gespielte_zuerst(damen, 2),
                                      _wenig_gespielte_zuerst(herren, 2)) for p in paar]
        else:
            if len(frei) < 4:
                flash(f'Nicht genug Spieler für die Auslosung (benötigt: 4, verfügbar: {len(frei)}).', 'warning')
                return redirect(url_for('freizeit.freizeit', round=round_no))
            pool = _wenig_gespielte_zuerst(frei, 4)

        vierer = [pool[i:i + 4] for i in range(0, len(pool) - 3, 4)][:num_parallel]
        for a, b, c, d in vierer:
            db.session.add(FreizeitMatch(
                round_no=round_no,
                team1_player1_id=a.id, team1_player2_id=b.id,
                team2_player1_id=c.id, team2_player2_id=d.id,
                start_time=datetime.now(),
                division_id=division_id,
            ))

        db.session.commit()
        flash(f'{len(vierer)} Paarung(en) für Runde {round_no} ausgelost.', 'success')
        return redirect(url_for('freizeit.freizeit', round=round_no))

    # Zeitplan für diese Runde setzen
    if request.method == 'POST' and 'set_freizeit_schedule' in request.form:
        flash(*spieltermine.plane_runde(spieltermine.plan_freizeit_round_with_constraints,
                                 division_id, round_no, request.form))
        return redirect(url_for('freizeit.freizeit', round=round_no))

    # Ergebnisse speichern
    if request.method == 'POST' and 'save_results' in request.form:
        fehler = ergebnisse.speichere_ergebnisse(
            matches, request.form,
            lambda m: [m.team1_player1, m.team1_player2, m.team2_player1, m.team2_player2])
        db.session.commit()
        if fehler:
            flash("Einige Ergebnisse konnten nicht gespeichert werden: " + "; ".join(fehler), "warning")
        else:
            flash('Ergebnisse gespeichert.', 'success')
        return redirect(url_for('freizeit.freizeit', round=round_no))


    # Spielerstatistik für Ergebnistabelle berechnen - zentrale Sieger-Logik
    # (utils.determine_winner) statt einer eigenen, nur auf Satz 1 schauenden
    # Implementierung, damit alle eingetragenen Sätze zählen und das
    # Scoring-Format der Division berücksichtigt wird (wie bei Rundenverfahren/KO).
    scoring_format = ergebnisse.spielformat(None, active_division)
    player_stats = {p.id: {'player': p, 'games': 0, 'wins': 0, 'points': 0} for p in players}
    for m in matches:
        result = ergebnisse.determine_winner(m, scoring_format)
        if result["winner"] is None:
            continue
        if result["winner"] == "team1":
            for pid in [m.team1_player1_id, m.team1_player2_id]:
                if pid and pid in player_stats:
                    player_stats[pid]['wins'] += 1
                    player_stats[pid]['points'] += 2
        elif result["winner"] == "team2":
            for pid in [m.team2_player1_id, m.team2_player2_id]:
                if pid and pid in player_stats:
                    player_stats[pid]['wins'] += 1
                    player_stats[pid]['points'] += 2
        else:  # Unentschieden
            for pid in [m.team1_player1_id, m.team1_player2_id, m.team2_player1_id, m.team2_player2_id]:
                if pid and pid in player_stats:
                    player_stats[pid]['points'] += 1
        if not result["is_walkover"]:
            # Spiele zählen (nur normale Ergebnisse, kein Walkover/Aufgabe)
            for pid in [m.team1_player1_id, m.team1_player2_id, m.team2_player1_id, m.team2_player2_id]:
                if pid and pid in player_stats:
                    player_stats[pid]['games'] += 1
    stats_sorted = sorted(player_stats.values(), key=lambda s: (-s['points'], -s['wins'], s['player'].name))

    # Filter matches for current round
    round_matches = [m for m in matches if m.round_no == round_no]
    return render_template(
        'freizeit.html',
        players=players,
        matches=round_matches,
        round_no=round_no,
        max_rounds=max_rounds,
        num_parallel=num_parallel,
        stats=stats_sorted,
        **spielzeiten(),
    )
