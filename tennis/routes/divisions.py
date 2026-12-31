from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from tennis.anzeige import texte
from tennis.planung import vorgaben
from tennis import utils
from tennis.wertung import phasen
from tennis.extensions import db
from tennis.division_utils import get_active_division, get_divisions
from tennis.zugriff import braucht, oeffentlich
from tennis.models import (Anmeldung, Division, FreizeitMatch, Group, KoSlot, Match, Participation, Player,
                    SwissMatch, Team)


divisions_bp = Blueprint("divisions", __name__)


@divisions_bp.route("/divisions", methods=["GET", "POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien verwalten.", "main.index")
def divisions():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        color = request.form.get("color", "#26c6da").strip()
        if not name:
            flash("Bitte einen Kategorienamen angeben.", "warning")
            return redirect(url_for("divisions.divisions"))
        if Division.query.filter_by(name=name).first():
            flash("Kategorie existiert bereits.", "warning")
            return redirect(url_for("divisions.divisions"))
        db.session.add(Division(name=name, color=color))
        db.session.commit()
        flash("Kategorie wurde angelegt.", "success")
        return redirect(url_for("divisions.divisions"))
    return render_template(
        "divisions.html",
        divisions=get_divisions(include_admin=True),
        active_division=get_active_division(),
    )


@divisions_bp.route("/divisions/delete/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien löschen.", "main.index")
def delete_division(division_id):
    division = Division.query.get_or_404(division_id)
    force = request.form.get("force") == "1"
    has_data = (
        Player.query.filter_by(division_id=division.id).count()
        or Team.query.filter_by(division_id=division.id).count()
        or Group.query.filter_by(division_id=division.id).count()
        or Match.query.filter_by(division_id=division.id).count()
        or SwissMatch.query.filter_by(division_id=division.id).count()
        or FreizeitMatch.query.filter_by(division_id=division.id).count()
        or KoSlot.query.filter_by(division_id=division.id).count()
        or Participation.query.filter_by(division_id=division.id).count()
        or Anmeldung.query.filter_by(division_id=division.id).count()
    )
    if has_data and not force:
        flash("Kategorie enthält noch Daten und kann nicht gelöscht werden.", "warning")
        return redirect(url_for("divisions.divisions"))
    if has_data and force:
        KoSlot.query.filter_by(division_id=division.id).delete()
        FreizeitMatch.query.filter_by(division_id=division.id).delete()
        SwissMatch.query.filter_by(division_id=division.id).delete()
        Match.query.filter_by(division_id=division.id).delete()
        Team.query.filter_by(division_id=division.id).delete()
        Group.query.filter_by(division_id=division.id).delete()
        Participation.query.filter_by(division_id=division.id).delete()
        Anmeldung.query.filter_by(division_id=division.id).delete()
        Player.query.filter(Player.division_id == division.id).update({"division_id": None})
        db.session.flush()
    db.session.delete(division)
    db.session.commit()
    if session.get("division_id") == division_id:
        session.pop("division_id", None)
    flash(f"Kategorie '{division.name}' wurde gelöscht.", "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/update_color/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_color(division_id):
    division = Division.query.get_or_404(division_id)
    color = request.form.get("color", "#26c6da").strip()
    division.color = color
    db.session.commit()
    flash("Farbe wurde aktualisiert.", "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/update_minimum_age/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_minimum_age(division_id):
    division = Division.query.get_or_404(division_id)
    minimum_team_age = request.form.get("minimum_team_age", type=int) or 0
    division.minimum_team_age = minimum_team_age
    db.session.commit()
    flash("Mindestalter wurde aktualisiert.", "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/update_scoring_format/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_scoring_format(division_id):
    division = Division.query.get_or_404(division_id)
    scoring_format = request.form.get("scoring_format", "best_of_3").strip()
    from tennis.wertung.ergebnisse import VALID_SCORING_FORMATS
    if scoring_format not in VALID_SCORING_FORMATS:
        scoring_format = "best_of_3"
    division.scoring_format = scoring_format
    db.session.commit()
    flash("Spielformat wurde aktualisiert.", "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/update_ko_scoring_format/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_ko_scoring_format(division_id):
    """KO-Spielformat setzen. Leerer Wert = wie Gruppenphase (Fallback)."""
    division = Division.query.get_or_404(division_id)
    ko_scoring_format = request.form.get("ko_scoring_format", "").strip()
    from tennis.wertung.ergebnisse import VALID_SCORING_FORMATS
    if ko_scoring_format == "":
        division.ko_scoring_format = None  # wie Gruppenphase
    elif ko_scoring_format in VALID_SCORING_FORMATS:
        division.ko_scoring_format = ko_scoring_format
    else:
        flash("Ungültiges KO-Spielformat.", "warning")
        return redirect(url_for("divisions.divisions"))
    db.session.commit()
    flash("KO-Spielformat wurde aktualisiert.", "success")
    return redirect(url_for("divisions.divisions"))



VALID_DISCIPLINES = {"Herren Einzel", "Herren Doppel", "Damen Einzel", "Damen Doppel", "Mixed", "Herren", "Damen", "Einzel", ""}


@divisions_bp.route("/divisions/update_meta/<int:division_id>", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_meta(division_id):
    """Speichert discipline und age_class einer Division."""
    division = Division.query.get_or_404(division_id)
    discipline = request.form.get("discipline", "").strip()
    age_class = request.form.get("age_class", "").strip()
    if discipline not in VALID_DISCIPLINES:
        flash("Ungültige Disziplin.", "warning")
        return redirect(url_for("divisions.divisions"))
    if len(age_class) > 30:
        age_class = age_class[:30]
    division.discipline = discipline if discipline else None
    division.age_class = age_class if age_class else None
    db.session.commit()
    flash("Metadaten aktualisiert.", "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/<int:division_id>/ko-per-group", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_ko_per_group(division_id):
    division = db.session.get(Division, division_id)
    if not division:
        flash("Kategorie nicht gefunden.", "error")
        return redirect(url_for("divisions.divisions"))
    val = request.form.get("ko_per_group", type=int) or 2
    division.ko_per_group = val if val in (2, 3, 4, 6, 8) else min(8, max(2, (val // 2) * 2))
    db.session.commit()
    if hindernis := phasen.endrunde_hindernis(division):
        flash(f"{division.name}: {hindernis} So entsteht keine Endrunde.", "warning")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/divisions/<int:division_id>/finale-start", methods=["POST"])
@braucht("kategorien", "Nur die Turnierleitung kann Kategorien bearbeiten.", "main.index")
def update_division_finale_start(division_id):
    """Festen Finaltermin der Kategorie setzen oder löschen.

    Aus ihm leitet die KO-Planung die Halbfinal-Zeit ab und verteilt alle übrigen
    KO-Spiele gleichmäßig davor (siehe utils._wellen_fahrplan).
    """
    division = db.session.get(Division, division_id)
    if not division:
        flash("Kategorie nicht gefunden.", "error")
        return redirect(url_for("divisions.divisions"))

    datum = request.form.get("finale_date", "").strip()
    uhrzeit = request.form.get("finale_time", "").strip()
    # Gelöscht wird nur auf ausdrücklichen Wunsch (✕) oder wenn beide Felder leer sind.
    # Ein halb ausgefülltes Formular ist eine unfertige Eingabe, kein Löschbefehl.
    if request.form.get("loeschen") or not (datum or uhrzeit):
        division.finale_start = None
        db.session.commit()
        flash(f"Finaltermin für „{division.name}“ entfernt – die KO-Phase läuft dort "
              f"wieder ohne feste Endzeit durch.", "success")
        return redirect(url_for("divisions.divisions"))

    if not datum or not uhrzeit:
        flash("Bitte Datum und Uhrzeit für den Finaltermin angeben.", "warning")
        return redirect(url_for("divisions.divisions"))

    try:
        finale_start = texte.zeitpunkt(datum, uhrzeit)
    except ValueError:
        flash("Ungültiges Datums-/Zeitformat für den Finaltermin.", "warning")
        return redirect(url_for("divisions.divisions"))

    division.finale_start = finale_start
    db.session.commit()

    meldung = f"Finaltermin für „{division.name}“: {finale_start.strftime('%d.%m.%Y %H:%M')}."
    fenster = vorgaben.get_tournament_day_window(finale_start)
    if fenster and not (fenster[0] <= finale_start <= fenster[1]):
        flash(f"{meldung} Achtung: Der Termin liegt außerhalb der konfigurierten "
              f"Spielzeiten dieses Tages.", "warning")
    else:
        flash(meldung, "success")
    return redirect(url_for("divisions.divisions"))


@divisions_bp.route("/division/select", methods=["POST"])
@oeffentlich
def division_select():
    division_id = request.form.get("division_id", type=int)
    next_url = utils.eigenes_ziel(request.form.get("next") or request.referrer,
                                  url_for("main.index"))
    if division_id and Division.query.get(division_id):
        session["division_id"] = division_id
    return redirect(next_url)
