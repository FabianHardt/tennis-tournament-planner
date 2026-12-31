from flask import Blueprint, flash, redirect, render_template, url_for

from tennis.wertung.ruhmeshalle import eingeschaltet, jahrgaenge
from tennis.zugriff import braucht

ruhmeshalle_bp = Blueprint("ruhmeshalle", __name__)


@ruhmeshalle_bp.route("/ruhmeshalle")
@braucht("ruhmeshalle", "Nur die Turnierleitung kann die Ruhmeshalle ansehen.", "main.index")
def liste():
    if not eingeschaltet():
        flash("Die Ruhmeshalle ist in der Konfiguration abgeschaltet.", "warning")
        return redirect(url_for("main.index"))
    return render_template("ruhmeshalle.html", jahrgaenge=jahrgaenge())
