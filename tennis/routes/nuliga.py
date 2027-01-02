from datetime import date

from flask import Blueprint, abort, redirect, render_template, request, url_for

from tennis import nuliga, turniere, vereine
from tennis.extensions import db, limiter
from tennis.models import Player, angesehenes_archiv, lk_aus
from tennis.zugriff import braucht

nuliga_bp = Blueprint("nuliga", __name__, url_prefix="/nuliga")

MELDUNG = "Nur die Turnierleitung kann Spieler nachschlagen."


@nuliga_bp.before_request
def _zum_aktuellen_turnier():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("nuliga.liste"))
    return None


def _spieler(pid):
    """Der Spieler, sonst 404, auch wenn das Nachschlagen ausgeschaltet ist."""
    player = db.session.get(Player, pid)
    if not nuliga.eingeschaltet() or player is None or player.nur_nachname:
        abort(404)
    return player


@nuliga_bp.route("")
@braucht("teilnehmer", MELDUNG, "main.index")
def liste():
    if not nuliga.eingeschaltet():
        abort(404)
    dabei = turniere.im_aktuellen_turnier()
    spieler = [p for p in Player.query.order_by(Player.last_name, Player.first_name)
               if p.id in dabei and p.first_name and p.last_name]
    return render_template("nuliga.html", offen=[p for p in spieler if not p.lk_geprueft_am],
                           geprueft=[p for p in spieler if p.lk_geprueft_am])


@nuliga_bp.route("/<int:pid>", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
@limiter.limit("30 per minute")
def nachschlagen(pid):
    player = _spieler(pid)
    try:
        treffer = nuliga.passende(player, nuliga.suche(player.first_name, player.last_name))
    except nuliga.NichtErreichbar:
        return "nuLiga antwortet gerade nicht. Bitte später noch einmal versuchen.", 502
    return render_template("_nuliga_treffer.html", p=player, treffer=[
        (t, nuliga.abweichungen(player, t), nuliga.anderer_verein(player, t.verein)) for t in treffer])


@nuliga_bp.route("/<int:pid>/uebernehmen", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def uebernehmen(pid):
    """Einen bestätigten Treffer speichern; ohne Treffer nur festhalten, dass nachgesehen wurde."""
    player = _spieler(pid)
    nummer, verein = request.form.get("nuliga_id", "").strip(), request.form.get("verein", "").strip()
    try:
        lk = lk_aus(request.form)
    except ValueError:
        abort(400)
    if len(nummer) > 20 or not (nummer.isascii() and (nummer.isdigit() or not nummer)) or len(verein) > 200:
        abort(400)
    if "nuliga_id" in request.form:
        player.lk, player.nuliga_id = lk, nummer or player.nuliga_id
        if verein:
            player.club_name = vereine.bekannter_name(verein)
    player.lk_geprueft_am = date.today()
    db.session.commit()
    return render_template("_nuliga_gespeichert.html", p=player)
