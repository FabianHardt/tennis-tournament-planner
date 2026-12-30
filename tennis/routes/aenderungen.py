"""„Änderungen“: das Protokoll ansehen und einen Vorgang nach einer Vorschau zurücknehmen."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis import protokoll, turniere
from tennis.anzeige import aenderungen
from tennis.division_utils import get_divisions
from tennis.extensions import db
from tennis.models import Match, angesehenes_archiv
from tennis.planung.ruecknahme import Ruecknahme, hindernis
from tennis.routes import ko
from tennis.routes.platzvergabe import _sperre
from tennis.zugriff import braucht

aenderungen_bp = Blueprint("aenderungen", __name__)

darf_sehen = braucht("aenderungen", "Nur die Turnierleitung darf das Änderungsprotokoll sehen.")


def _objekt(wert):
    art, _, nr = (wert or "").partition("-")
    return (art, int(nr)) if art in protokoll.ARTEN and nr.isascii() and nr.isdigit() and len(nr) < 10 else None


@aenderungen_bp.route("/aenderungen")
@darf_sehen
def liste():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("aenderungen.liste"))
    kategorie, objekt = request.args.get("kategorie", type=int), _objekt(request.args.get("spiel"))
    vorgaenge, namen, aeltere = aenderungen.lade(kategorie, objekt, request.args.get("vor", type=int))

    def passt(e):
        return (kategorie is None or e.division_id == kategorie) and (objekt is None or (e.art, e.nr) == objekt)
    karten = [{"vorgang": v, "titel": aenderungen.titel(v), "eintraege": [e for e in v.eintraege if passt(e)],
               "zurueck": hindernis(v, namen) is None} for v in vorgaenge]
    return render_template("aenderungen.html", karten=karten, namen=namen, kategorien=get_divisions(),
                           kategorie=kategorie, objekt=objekt, aeltere=aeltere, spiele=aenderungen.SPIELE)


def _setze_fort(spiele):
    """Ein wieder eingetragenes Ergebnis kann eine Runde vollständig machen."""
    ko_spiele = [m for m in spiele if isinstance(m, Match) and m.is_completed]
    meldung = "".join(ko.lege_endrunde_fort(d) for d in {m.division_id for m in ko_spiele if m.is_ko})
    return meldung + "".join(ko.lege_trostrunde_fort(d) for d in
                             {m.division_id for m in ko_spiele if ko.ist_trostrundenspiel(m)})


@aenderungen_bp.route("/aenderungen/<kennung>", methods=["GET", "POST"])
@darf_sehen
def zuruecknehmen(kennung):
    zurueck = redirect(url_for("aenderungen.liste"))
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return zurueck
    if request.method == "POST":
        _sperre()
    vorgang, namen = aenderungen.finde(kennung)
    grund = hindernis(vorgang, namen) if vorgang else "Diese Änderung gibt es nicht mehr."
    if grund:
        flash(f"Nicht zurückgenommen. {grund}", "warning")
        return zurueck
    ruecknahme = Ruecknahme(vorgang, namen)
    bestaetigt = request.form.get("bestaetigt")
    if request.method == "GET" or ruecknahme.gesperrt or bestaetigt != ruecknahme.kennung:
        return render_template("aenderung_zuruecknehmen.html", vorgang=vorgang, namen=namen, ruecknahme=ruecknahme,
                               titel=aenderungen.titel(vorgang), inzwischen_geaendert=bool(bestaetigt))

    # Eine offene Warnung zur Gruppentabelle bleibt stehen, wie beim Tauschen der Gegner.
    kategorien = {m.division for m in ruecknahme.seiten if isinstance(m, Match)}
    merken = [d.id for d in kategorien if not ko.tabellenabweichung(d)]
    protokoll.als_ruecknahme(vorgang.kennung)
    ruecknahme.speichere()
    for division_id in merken:
        ko._merke_grundlage(division_id)
    db.session.commit()
    flash("Zurückgenommen." + _setze_fort(ruecknahme.ergebnisse), "success")
    return zurueck
