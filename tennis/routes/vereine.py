from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis import turniere, vereine
from tennis.extensions import db
from tennis.models import Verein, angesehenes_archiv
from tennis.zugriff import braucht

vereine_bp = Blueprint("vereine", __name__, url_prefix="/vereine")

MELDUNG = "Nur die Turnierleitung kann Vereine verwalten."


@vereine_bp.before_request
def _zum_aktuellen_turnier():
    """Vereine gelten für alle Turniere; ändern geht nur aus dem aktuellen heraus."""
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("vereine.liste"))
    return None


def _verein(nummer):
    return db.session.get(Verein, nummer) if nummer else None


def _nicht_mehr_da():
    flash("Diesen Verein gibt es nicht mehr. Vielleicht wurde er schon zusammengeführt.", "warning")
    return redirect(url_for("vereine.liste"))


@vereine_bp.route("")
@braucht("teilnehmer", MELDUNG, "main.index")
def liste():
    alle = vereine.alle()
    geprueft = [v for v in alle if v.geprueft]
    offen = [(v, vereine.aehnlichster(v, geprueft)) for v in alle if not v.geprueft]
    return render_template("vereine.html", offen=offen, geprueft=geprueft, spieler=vereine.spieler_je_verein())


@vereine_bp.route("/<int:nummer>", methods=["GET", "POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def bearbeiten(nummer):
    verein = _verein(nummer)
    if verein is None:
        return _nicht_mehr_da()
    if request.method == "POST":
        try:
            vereine.aendere(verein, request.form, request.form.get("geprueft") == "1")
        except vereine.Abgelehnt as grund:
            flash(str(grund), "error")
            return render_template("verein.html", verein=verein, eingabe=request.form, laengen=vereine.LAENGEN,
                                   spieler=vereine.spieler_je_verein()[nummer])
        db.session.commit()
        flash(f"„{verein.name}“ gespeichert.", "success")
        return redirect(url_for("vereine.liste"))
    return render_template("verein.html", verein=verein, laengen=vereine.LAENGEN,
                           spieler=vereine.spieler_je_verein()[nummer], eingabe={
        "name": verein.name, "ort": verein.ort, "verband": verein.verband, "nummer": verein.nummer,
        "geprueft": "1" if verein.geprueft else ""})


@vereine_bp.route("/<int:nummer>/geprueft", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def geprueft(nummer):
    verein = _verein(nummer)
    if verein is None:
        return _nicht_mehr_da()
    verein.geprueft = True
    db.session.commit()
    flash(f"„{verein.name}“ ist geprüft und wird jetzt bei der Anmeldung vorgeschlagen.", "success")
    return redirect(url_for("vereine.liste"))


@vereine_bp.route("/<int:nummer>/loeschen", methods=["POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def loeschen(nummer):
    verein = _verein(nummer)
    if verein is None:
        return _nicht_mehr_da()
    name = verein.name
    try:
        vereine.loesche(verein)
    except vereine.Abgelehnt as grund:
        flash(str(grund), "error")
        return redirect(url_for("vereine.bearbeiten", nummer=nummer))
    db.session.commit()
    flash(f"„{name}“ gelöscht.", "success")
    return redirect(url_for("vereine.liste"))


@vereine_bp.route("/<int:nummer>/zusammenfuehren", methods=["GET", "POST"])
@braucht("teilnehmer", MELDUNG, "main.index")
def zusammenfuehren(nummer):
    verein = _verein(nummer)
    if verein is None:
        return _nicht_mehr_da()
    ziel = _verein(request.values.get("mit", type=int))
    if request.method == "POST":
        if ziel is None or ziel.id == verein.id:
            flash("Bitte den Verein auswählen, der bleiben soll.", "error")
            return redirect(url_for("vereine.zusammenfuehren", nummer=nummer))
        alt, neu = verein.name, ziel.name
        vereine.fuehre_zusammen(verein, ziel)
        db.session.commit()
        flash(f"„{alt}“ gehört jetzt zu „{neu}“.", "success")
        return redirect(url_for("vereine.liste"))
    return render_template("verein_zusammenfuehren.html", verein=verein, ziel=ziel,
                           andere=[v for v in vereine.alle() if v.id != verein.id],
                           spieler=vereine.spieler_je_verein()[verein.id])
