from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis import datenpflege, turniere
from tennis.extensions import db
from tennis.models import Turnier, angesehenes_archiv
from tennis.zugriff import braucht

turniere_bp = Blueprint("turniere", __name__)

#: Wohin die Knöpfe je Archiv führen.
ZIELE = {"siegerehrung": "export_images.siegerehrung", "tabellen": "schedule.schedule_board",
         "endrunde": "ko.ko_view", "spiele": "schedule.schedule"}

MELDUNG = "Nur Admins können Turniere verwalten."


def _archiv_oder_404(nummer):
    return Turnier.query.filter(Turnier.id == nummer, Turnier.archiviert_am.isnot(None)).first_or_404()


@turniere_bp.route("/turniere")
@braucht("turniere", MELDUNG, "main.index")
def liste():
    aktuell = turniere.aktuelles_turnier()
    return render_template("turniere.html", aktuell_name=turniere.turnier_name(aktuell.id),
                           archive=[(t, turniere.turnier_name(t.id)) for t in turniere.archivierte_turniere()])


def _angaben():
    """(name, beginn, ende) aus dem Formular, dazu eine Meldung, wenn etwas nicht passt."""
    name = " ".join(request.form.get("name", "").split())
    vergeben = {turniere.turnier_name(t.id).casefold() for t in Turnier.query}
    try:
        beginn, ende = (datetime.strptime(request.form.get(f, ""), "%Y-%m-%d").date() for f in ("beginn", "ende"))
    except ValueError:
        return None, "Bitte Beginn und Ende des Turniers eintragen."
    if not name:
        return None, "Bitte einen Namen eintragen."
    if name.casefold() in vergeben:
        return None, f"Ein Turnier „{name}“ gibt es schon. Bitte einen anderen Namen wählen, zum Beispiel mit Jahr."
    if not 0 <= (ende - beginn).days <= 60:
        return None, "Das Ende muss nach dem Beginn liegen, höchstens 60 Tage später."
    return (name, beginn, ende), None


@turniere_bp.route("/turniere/neu", methods=["GET", "POST"])
@braucht("turniere", MELDUNG, "main.index")
def neu():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("turniere.neu"))
    if request.method == "POST":
        angaben, fehler = _angaben()
        if fehler:
            flash(fehler, "error")
        elif turniere.beginne_neues(request.form.get("bisher", type=int), *angaben) is None:
            flash("Das neue Turnier wurde schon begonnen.", "warning")
            return redirect(url_for("turniere.liste"))
        else:
            turniere.zeige_archiv(None)
            flash(f"„{angaben[0]}“ ist jetzt das aktuelle Turnier.", "success")
            return redirect(url_for("turniere.liste"))
    aktuell = turniere.aktuelles_turnier()
    return render_template("turnier_neu.html", aktuell=aktuell, aktuell_name=turniere.turnier_name(aktuell.id),
                           **turniere.zusammenfassung())


@turniere_bp.route("/turniere/loeschfrist", methods=["GET", "POST"])
@braucht("turniere", MELDUNG, "main.index")
def loeschfrist():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("turniere.loeschfrist"))
    if request.method == "POST":
        # Nur wer auf der bestätigten Liste stand, nicht wer inzwischen dazugekommen ist.
        anzahl = datenpflege.loesche_abgelaufene(request.form.getlist("spieler", type=int))
        flash(f"Persönliche Daten gelöscht: {anzahl} Spieler.", "success")
        return redirect(url_for("turniere.liste"))
    return render_template("loeschfrist.html", spieler=datenpflege.abgelaufene())


@turniere_bp.route("/turniere/<int:nummer>/ansehen", methods=["POST"])
@braucht("turniere", MELDUNG, "main.index")
def ansehen(nummer):
    turniere.zeige_archiv(_archiv_oder_404(nummer).id)
    return redirect(url_for(ZIELE.get(request.form.get("ziel"), "main.index")))


@turniere_bp.route("/turniere/aktuell", methods=["POST"])
@braucht("turniere", MELDUNG, "main.index")
def zurueck():
    turniere.zeige_archiv(None)
    return redirect(url_for("main.index"))


@turniere_bp.route("/turniere/<int:nummer>/oeffnen", methods=["POST"])
@braucht("turniere", MELDUNG, "main.index")
def oeffnen(nummer):
    """Archiv für Korrekturen öffnen oder wieder sperren."""
    turnier = _archiv_oder_404(nummer)
    auf = request.form.get("auf") == "1"
    turniere.setze_geoeffnet(turnier, auf)
    turniere.zeige_archiv(turnier.id)
    flash("Das Turnier ist für Korrekturen geöffnet. Bitte danach wieder sperren." if auf
          else "Das Turnier ist wieder schreibgeschützt.", "warning" if auf else "success")
    return redirect(url_for("main.index"))


@turniere_bp.route("/turniere/<int:nummer>/loeschen", methods=["POST"])
@braucht("turniere", MELDUNG, "main.index")
def loeschen(nummer):
    turnier = _archiv_oder_404(nummer)
    name = turniere.turnier_name(turnier.id)
    if request.form.get("name", "").strip() != name:
        flash(f"Nicht gelöscht: Der eingegebene Name stimmt nicht mit „{name}“ überein.", "error")
        return redirect(url_for("turniere.liste"))
    turniere.loesche_archiv(turnier)
    turniere.zeige_archiv(None)
    flash(f"„{name}“ wurde endgültig gelöscht.", "success")
    return redirect(url_for("turniere.liste"))
