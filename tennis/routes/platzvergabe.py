"""Plätze am Turniertag: Spiele aufrufen, starten und den Aufruf zurücknehmen."""
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis.anzeige import uebersicht
from tennis.extensions import db
from tennis.models import KoSlot, Match, SwissMatch, Turnier
from tennis.planung import platzvergabe, terminpruefung, vorgaben
from tennis.routes.termine import ART, ARTEN
from tennis.zugriff import braucht

platzvergabe_bp = Blueprint("platzvergabe", __name__)

darf_vergeben = braucht("plaetze", "Nur Turnierleitung und Spielbetrieb dürfen Plätze vergeben.", "main.index")


def _spiel_aus_formular():
    art, _, nr = request.form.get("spiel", "").partition("-")
    modell = ARTEN.get(art)
    if modell in (None, KoSlot) or not (nr.isascii() and nr.isdigit()):
        return None
    return modell.query.filter_by(id=int(nr)).first()


def _sperre():
    """Zwei gleichzeitige Aufrufe nacheinander abarbeiten, sonst bekämen beide denselben Platz."""
    db.session.execute(db.select(Turnier.id).where(Turnier.archiviert_am.is_(None)).with_for_update())


def _zeilen(vergabe):
    """Je Spiel, was die Seite davon zeigt."""
    geplant, ohne_termin = uebersicht.collect_schedule_entries()
    eintraege = {e["match"]: e for e in geplant + ohne_termin if e["match"] is not None}

    def zeile(m):
        return {**eintraege[m], "wert": f"{ART[type(m)]}-{m.id}",
                "hindernis": vergabe.im_einsatz(m), "hinweise": vergabe.hinweise(m)}
    return zeile


def _ergebnis_ziel(m):
    """Wo das Ergebnis eingetragen wird: eigene Seite oder die Runde im jeweiligen Modus."""
    if isinstance(m, Match):
        return url_for("schedule.match_edit", mid=m.id, next=url_for("platzvergabe.plaetze"))
    return url_for("swiss.swiss" if isinstance(m, SwissMatch) else "freizeit.freizeit", round=m.round_no)


@platzvergabe_bp.route("/plaetze")
@darf_vergeben
def plaetze():
    vergabe = platzvergabe.Vergabe()
    zeile, vorschlaege = _zeilen(vergabe), vergabe.vorschlaege()
    karten = [{
        "platz": platz,
        "spiel": zeile(m) if m else None,
        "minuten": int((vergabe.jetzt - (m.begonnen_am or m.aufgerufen_am)).total_seconds() // 60) if m else None,
        "ergebnis": _ergebnis_ziel(m) if m else None,
        "vorschlag": zeile(vorschlaege[platz]) if platz in vorschlaege else None,
    } for platz, m in vergabe.plaetze()]
    danach = [m for m in vergabe.heute() if m not in vorschlaege.values()]
    return render_template("plaetze.html", karten=karten, danach=[zeile(m) for m in danach[:6]],
                           weitere=max(len(danach) - 6, 0), jetzt=vergabe.jetzt,
                           keine_plaetze=vorgaben.KEINE_PLAETZE)


@platzvergabe_bp.route("/plaetze/auswahl")
@darf_vergeben
def auswahl():
    vergabe = platzvergabe.Vergabe()
    platz = next((n for n, m in vergabe.plaetze()
                  if m is None and platzvergabe.gleicher_platz(n, request.args.get("platz"))), None)
    if platz is None:
        flash("Dieser Platz ist nicht frei.", "warning")
        return redirect(url_for("platzvergabe.plaetze"))
    zeile, heute = _zeilen(vergabe), vergabe.heute()
    return render_template("plaetze_auswahl.html", platz=platz, heute=[zeile(m) for m in heute],
                           andere=[zeile(m) for m in vergabe.wartend if m not in heute])


@platzvergabe_bp.route("/plaetze/aufrufen", methods=["POST"])
@darf_vergeben
def aufrufen():
    _sperre()
    zurueck = redirect(url_for("platzvergabe.plaetze"))
    spiel, vergabe = _spiel_aus_formular(), platzvergabe.Vergabe()
    gewuenscht = request.form.get("platz")
    platz = next((n for n in vorgaben.turnier_plaetze() if platzvergabe.gleicher_platz(n, gewuenscht)), None)
    if spiel is None or platz is None:
        flash("Nicht aufgerufen. Das Spiel oder den Platz gibt es nicht mehr.", "warning")
        return zurueck
    if spiel in vergabe.auf_platz:
        flash(f"Das Spiel ist schon auf {spiel.aufruf_platz}.", "warning")
        return zurueck
    if spiel not in vergabe.wartend:
        flash("Nicht aufgerufen. Das Spiel hat schon ein Ergebnis oder ist nicht eingeplant.", "warning")
        return zurueck
    belegt = vergabe.spiel_auf(platz)
    if belegt:
        flash(f"Nicht aufgerufen. {platz} ist schon belegt: {terminpruefung.bezeichnung(belegt)}.", "warning")
        return zurueck
    hindernis = vergabe.im_einsatz(spiel)
    if hindernis:
        flash(f"Nicht aufgerufen. {hindernis}", "warning")
        return zurueck
    hinweise = vergabe.hinweise(spiel)
    if hinweise and request.form.get("trotzdem") != "1":
        flash("Noch nicht aufgerufen. " + " ".join(hinweise), "warning")
        return redirect(url_for("platzvergabe.auswahl", platz=platz))
    spiel.nimm_aufruf_zurueck()
    spiel.aufgerufen_am, spiel.aufruf_platz = datetime.now(), platz
    db.session.commit()
    flash(f"Aufgerufen auf {platz}: {terminpruefung.bezeichnung(spiel)}.", "success")
    return zurueck


@platzvergabe_bp.route("/plaetze/beginn", methods=["POST"])
@darf_vergeben
def beginn():
    spiel = _spiel_aus_formular()
    if spiel is None or not spiel.auf_platz():
        flash("Das Spiel ist nicht mehr auf dem Platz.", "warning")
    elif not spiel.begonnen_am:
        spiel.begonnen_am = datetime.now()
        db.session.commit()
        flash(f"Begonnen auf {spiel.aufruf_platz}: {terminpruefung.bezeichnung(spiel)}.", "success")
    return redirect(url_for("platzvergabe.plaetze"))


@platzvergabe_bp.route("/plaetze/zuruecknehmen", methods=["POST"])
@darf_vergeben
def zuruecknehmen():
    spiel = _spiel_aus_formular()
    if spiel is None or not spiel.auf_platz():
        flash("Das Spiel ist nicht mehr auf dem Platz.", "warning")
    else:
        platz = spiel.aufruf_platz
        spiel.nimm_aufruf_zurueck()
        db.session.commit()
        flash(f"Aufruf zurückgenommen, {platz} ist wieder frei.", "success")
    return redirect(url_for("platzvergabe.plaetze"))
