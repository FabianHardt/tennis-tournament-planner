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
        gefunden = nuliga.passende(player, nuliga.suche(player.first_name, player.last_name))
    except nuliga.NichtErreichbar:
        return "nuLiga antwortet gerade nicht. Bitte später noch einmal versuchen.", 502
    treffer = [{"t": t, "abweichungen": nuliga.abweichungen(player, t),
                "verein": vereine.bekannter_name(t.verein) if nuliga.anderer_verein(player, t.verein) else None}
               for t in gefunden]
    return jsonify(zeile=render_template("_nuliga_zeile.html", p=player, treffer=treffer),
                   treffer=render_template("_nuliga_treffer.html", p=player, treffer=treffer))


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
