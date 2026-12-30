from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user

from tennis import konten, turniere
from tennis.extensions import db
from tennis.models import User, angesehenes_archiv
from tennis.zugriff import ROLLEN, braucht, darf

konten_bp = Blueprint("konten", __name__)

MELDUNG = "Nur Admins können Konten verwalten."


def _seite(eingabe=None):
    return render_template("konten.html", konten=konten.alle(), rollen=ROLLEN, eingabe=eingabe or {},
                           passwort_mindestens=konten.PASSWORT_MINDESTENS)


def _zurueck():
    # Wer sich selbst gesperrt oder herabgestuft hat, darf die Liste nicht mehr sehen.
    return redirect(url_for("konten.liste" if current_user.is_active and darf("konten") else "main.index"))


@konten_bp.route("/konten")
@braucht("konten", MELDUNG)
def liste():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("konten.liste"))
    return _seite()


@konten_bp.route("/konten/neu", methods=["POST"])
@braucht("konten", MELDUNG)
def neu():
    name, rolle = request.form.get("name", ""), request.form.get("rolle", "")
    try:
        konto = konten.lege_an(name, rolle, request.form.get("passwort", ""))
    except konten.Abgelehnt as grund:
        flash(str(grund), "error")
        return _seite({"name": name, "rolle": rolle})
    flash(f"Konto „{konto.username}“ angelegt.", "success")
    return _zurueck()


@konten_bp.route("/konten/<int:nummer>/rolle", methods=["POST"])
@braucht("konten", MELDUNG)
def rolle(nummer):
    konto = db.get_or_404(User, nummer)
    try:
        konten.setze_rolle(konto, request.form.get("rolle", ""))
        flash(f"„{konto.username}“ hat jetzt die Rolle {ROLLEN[konto.rolle].name}.", "success")
    except konten.Abgelehnt as grund:
        flash(str(grund), "error")
    return _zurueck()


@konten_bp.route("/konten/<int:nummer>/passwort", methods=["POST"])
@braucht("konten", MELDUNG)
def passwort(nummer):
    konto = db.get_or_404(User, nummer)
    try:
        konten.setze_passwort(konto, request.form.get("passwort", ""))
    except konten.Abgelehnt as grund:
        flash(str(grund), "error")
        return _zurueck()
    if konto.id == current_user.id:
        login_user(konto, remember="remember_token" in request.cookies)
        flash("Dein Passwort ist geändert. Deine anderen Geräte sind abgemeldet.", "success")
    else:
        flash(f"Neues Passwort für „{konto.username}“ gesetzt. Alle Geräte dieses Kontos sind abgemeldet.", "success")
    return _zurueck()


@konten_bp.route("/konten/<int:nummer>/sperren", methods=["POST"])
@braucht("konten", MELDUNG)
def sperren(nummer):
    konto = db.get_or_404(User, nummer)
    try:
        if request.form.get("gesperrt") == "0":
            konten.entsperre(konto)
            flash(f"„{konto.username}“ kann sich wieder anmelden.", "success")
        else:
            konten.sperre(konto)
            flash(f"„{konto.username}“ ist gesperrt und auf allen Geräten abgemeldet.", "success")
    except konten.Abgelehnt as grund:
        flash(str(grund), "error")
    return _zurueck()
