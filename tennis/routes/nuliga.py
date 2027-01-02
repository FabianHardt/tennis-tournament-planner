from datetime import date

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from tennis import nuliga, vereine
from tennis.extensions import db, limiter
from tennis.models import Player, lk_aus
from tennis.zugriff import braucht

nuliga_bp = Blueprint("nuliga", __name__, url_prefix="/nuliga")

MELDUNG = "Nur die Turnierleitung kann Spieler nachschlagen."


def _spieler(pid):
    """Der Spieler, sonst 404, auch wenn das Nachschlagen ausgeschaltet ist."""
    player = db.session.get(Player, pid)
    if not nuliga.eingeschaltet() or player is None or player.nur_nachname:
        abort(404)
    return player


@nuliga_bp.route("/<int:pid>", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
@limiter.limit("30 per minute")
def nachschlagen(pid):
    """Die Treffer, einmal kurz für die Spielerliste und einmal ausführlich für „Spieler ändern“."""
    player = _spieler(pid)
    try:
        fund = nuliga.finde(player)
    except nuliga.NichtErreichbar:
        return "nuLiga antwortet gerade nicht. Bitte später noch einmal versuchen.", 502
    treffer = [{"t": t, "abweichungen": nuliga.abweichungen(player, t),
                "vereine": [vereine.bekannter_name(v) for v in t.vereine] if nuliga.anderer_verein(player, t) else []}
               for t in fund.treffer]
    return jsonify({teil: render_template(f"_nuliga_{teil}.html", p=player, treffer=treffer, fund=fund)
                    for teil in ("zeile", "treffer")})


@nuliga_bp.route("/<int:pid>/uebernehmen", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def uebernehmen(pid):
    """Einen passenden Treffer speichern; ohne Treffer nur festhalten, dass nachgesehen wurde."""
    player = _spieler(pid)
    nummer = request.form.get("nuliga_id", "").strip()
    try:
        lk = lk_aus(request.form)
    except ValueError:
        abort(400)
    if len(nummer) > 20 or not (nummer.isascii() and (nummer.isdigit() or not nummer)):
        abort(400)
    if "nuliga_id" in request.form:
        player.lk, player.nuliga_id = lk, nummer or player.nuliga_id
    player.lk_geprueft_am = date.today()
    db.session.commit()
    flash(f"{player.name} ist geprüft.", "success")
    return redirect(url_for("players.players"))
