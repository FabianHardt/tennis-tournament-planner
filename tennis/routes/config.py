from flask import Blueprint, render_template, request, redirect, url_for, flash
from tennis import anmeldungen
from tennis.extensions import db
from tennis.einstellungen import (PLAETZE_STUFEN, einstellung, modus_aktiv, plaetze_stufe,
                                  setze_einstellung, spielzeiten)
from tennis.export import logo
from tennis.planung import vorgaben
from tennis.zugriff import braucht

config_bp = Blueprint("config", __name__)

#: Haken im Formular; ihre Vorgabe steht in `einstellungen.STANDARD_AUS`.
SCHALTER = ("ko_enabled", "roundrobin_enabled", "swiss_enabled",
            "freizeit_enabled", "self_registration_enabled",
            "draws_allowed", "multiple_categories_allowed", "ruhmeshalle_enabled", "nuliga_enabled")

#: Übrige Felder mit ihrer Vorgabe. Die Zeitplan-Vorgaben stehen in `planung.vorgaben`.
FELDER = {
    "swiss_rounds": "5",
    "freizeit_rounds": "5",
    "minimum_age": "0",
    "registration_deadline": "",
    "tournament_name": "Tennis Turnier",
    "welcome_text": "",
    "startseite_termine": "",
    "tournament_start_date": "",
    "tournament_end_date": "",
    "tournament_daily_start_time": "09:00",
    "tournament_daily_end_time": "18:00",
    "tournament_day_times": "[]",
}


def _uebernimm_logo():
    datei = request.files.get("logo")
    if datei and datei.filename:
        try:
            logo.speichere_logo(datei)
        except ValueError as fehler:
            flash(str(fehler), "error")
    elif request.form.get("logo_entfernen") == "on":
        logo.entferne_logo()


def _nenne_mehrfach_gemeldete(hoechstens=10):
    doppelt = anmeldungen.mehrfach_gemeldet()
    if not doppelt:
        return
    zeilen = [f"{p.name}: {', '.join(kategorien)}" for p, kategorien in doppelt[:hoechstens]]
    if len(doppelt) > hoechstens:
        zeilen.append(f"… und {len(doppelt) - hoechstens} weitere")
    flash("\n".join(["Schon in mehreren Kategorien gemeldet. Sie bleiben dort, bis sie unter „Spieler“ "
                     "oder „Teams“ herausgenommen werden:", *zeilen]), "warning")


@config_bp.route("/config", methods=["GET", "POST"])
@braucht("konfiguration", "Nur Admins können die Konfiguration ändern.", "main.index")
def config():
    if request.method == "POST":
        if request.form.get("reset_swiss") == "1":
            from tennis.models import SwissMatch, Team
            SwissMatch.query.delete()
            for team in Team.query.all():
                team.games_played = 0
                db.session.add(team)
            db.session.commit()
            flash("Alle Ergebnisse im Schweizer System wurden gelöscht und Spielzähler zurückgesetzt.", "success")
            return redirect(url_for("config.config"))
        if request.form.get("reset_freizeit") == "1":
            from tennis.models import FreizeitMatch, Turnierteilnahme
            FreizeitMatch.query.delete()
            Turnierteilnahme.query.update({"games_played": 0})
            db.session.commit()
            flash("Alle Ergebnisse im Freizeitmodus wurden gelöscht und Spielzähler zurückgesetzt.", "success")
            return redirect(url_for("config.config"))
        for key in SCHALTER:
            setze_einstellung(key, "true" if request.form.get(key) == "on" else "false")
        for key, default in FELDER.items():
            setze_einstellung(key, request.form.get(key, default))
        # Fehlt das Feld (Seite noch von vor dem Update offen), bleibt es beim bisherigen Wert.
        if request.form.get("court_visibility") in PLAETZE_STUFEN:
            setze_einstellung("court_visibility", request.form["court_visibility"])
        for key, default in vorgaben.PLANUNG_DEFAULTS.items():
            wert = request.form.get(key, default).strip() or default
            if key == "tournament_courts":
                wert = ", ".join(vorgaben.parse_courts(wert))
            setze_einstellung(key, wert)
        _uebernimm_logo()
        db.session.commit()
        flash("Konfiguration gespeichert.", "success")
        if not modus_aktiv("multiple_categories_allowed"):
            _nenne_mehrfach_gemeldete()
        return redirect(url_for("config.config"))
    return render_template(
        "config.html",
        court_visibility=plaetze_stufe(),
        logo=logo.logo_base64(),
        **{key: modus_aktiv(key) for key in SCHALTER},
        **{**{key: einstellung(key, default) for key, default in FELDER.items()}, **spielzeiten()},
        **vorgaben.get_planungs_defaults(),
    )
