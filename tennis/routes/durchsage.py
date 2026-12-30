from datetime import datetime, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis import durchsage, turniere
from tennis.extensions import db
from tennis.models import angesehenes_archiv
from tennis.zugriff import braucht, oeffentlich

durchsage_bp = Blueprint("durchsage", __name__)

darf_durchsagen = braucht("durchsage", "Nur die Turnierleitung kann Durchsagen machen.")


def _seite(text="", bis=""):
    jetzt = datetime.now().replace(second=0, microsecond=0)
    vorschlag = jetzt + timedelta(minutes=60 + -jetzt.minute % 5)
    return render_template("durchsage.html", text=text, bis=bis or f"{vorschlag:%Y-%m-%dT%H:%M}",
                           laenge=durchsage.LAENGE)


@durchsage_bp.route("/durchsage")
@darf_durchsagen
def bearbeiten():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("durchsage.bearbeiten"))
    laufend, vorschlag = durchsage.aktuelle(), request.args.get("vorschlag", "")
    return _seite(laufend.text, f"{laufend.bis:%Y-%m-%dT%H:%M}") if laufend and not vorschlag else _seite(
        vorschlag, request.args.get("bis", ""))


@durchsage_bp.route("/durchsage", methods=["POST"])
@darf_durchsagen
def speichern():
    text, bis = request.form.get("text", ""), request.form.get("bis", "")
    try:
        durchsage.setze(text, bis)
    except durchsage.Abgelehnt as grund:
        flash(str(grund), "error")
        return _seite(text, bis)
    db.session.commit()
    flash("Die Durchsage ist jetzt für alle zu sehen.", "success")
    return redirect(url_for("durchsage.bearbeiten"))


@durchsage_bp.route("/durchsage/beenden", methods=["POST"])
@darf_durchsagen
def beenden():
    durchsage.beende()
    db.session.commit()
    flash("Die Durchsage ist beendet.", "success")
    return redirect(url_for("durchsage.bearbeiten"))


@durchsage_bp.route("/durchsage/aktuell")
@oeffentlich
def aktuell():
    """Nur der Kasten, zum Nachladen auf offenen Seiten."""
    return render_template("_durchsage.html")
