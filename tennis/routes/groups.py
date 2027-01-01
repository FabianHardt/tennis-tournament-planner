from flask import Blueprint, abort, render_template, request, redirect, url_for, flash
from flask_login import current_user
from tennis.anzeige import texte
from tennis.extensions import db
from tennis.division_utils import get_active_division_id
from tennis.models import Division, Group, Team
from tennis.planung import gruppenauslosung, spieltermine
from tennis.zugriff import braucht, darf, oeffentlich

groups_bp = Blueprint("groups", __name__)

@groups_bp.route("/groups", methods=["GET", "POST"])
@oeffentlich
def groups():
    division_id = get_active_division_id()
    if request.method == "POST":
        # POST operations require authentication
        if not current_user.is_authenticated:
            flash("Sie müssen angemeldet sein, um Gruppen zu erstellen.", "warning")
            return redirect(url_for("auth.login"))
        if not darf("teilnehmer"):
            flash("Nur die Turnierleitung kann Gruppen verwalten.", "warning")
            return redirect(url_for("groups.groups"))

        group_name = request.form.get("group_name")
        if not group_name:
            flash("Gruppenname ist erforderlich.", "error")
        else:
            new_group = Group(name=group_name, division_id=division_id)
            db.session.add(new_group)
            db.session.commit()
            flash("Gruppe wurde angelegt.", "success")
            count = Group.query.filter_by(division_id=division_id).count()
            if count not in {2, 4, 8}:
                flash(
                    f"Hinweis: {count} Gruppen – empfohlen sind 2, 4 oder 8 für ein vollständiges KO-Bracket.",
                    "warning",
                )
            return redirect(url_for("groups.groups"))

    all_groups = Group.query.filter(Group.division_id == division_id).all()
    all_teams = Team.query.filter(Team.division_id == division_id).all()
    zeigbar = darf("anzeigetafel") and any(d.id == division_id for d in live_auslosungen())
    return render_template("groups.html", groups=all_groups, teams=all_teams, live_auslosung=zeigbar)

@groups_bp.route("/groups/delete/<int:gid>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def delete_group(gid):
    division_id = get_active_division_id()
    group = Group.query.filter_by(id=gid, division_id=division_id).first()
    if group:
        Team.query.filter_by(group_id=group.id).update({"group_id": None})
        db.session.delete(group)
        db.session.commit()
        flash("Gruppe wurde gelöscht.", "success")
    else:
        flash("Gruppe nicht gefunden.", "error")
    return redirect(url_for("groups.groups"))

@groups_bp.route("/teams/assign-group", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def assign_group():
    # type=int ist zwingend: die Spalten sind INTEGER, und PostgreSQL vergleicht
    # anders als SQLite keinen VARCHAR-Parameter mit einer Integer-Spalte.
    # Leeres group_id ("– keine –") wird zu None und hebt die Zuordnung auf.
    team_id = request.form.get("team_id", type=int)
    group_id = request.form.get("group_id", type=int)
    division_id = get_active_division_id()

    if not team_id:
        flash("Team-ID ist erforderlich.", "error")
    else:
        team = Team.query.filter_by(id=team_id, division_id=division_id).first()
        if not team:
            flash("Team nicht gefunden.", "error")
        elif group_id is None:
            team.group_id = None
            db.session.commit()
            flash("Gruppenzuordnung wurde aufgehoben.", "success")
        else:
            group = Group.query.filter_by(id=group_id, division_id=division_id).first()
            if group:
                team.group_id = group.id
                db.session.commit()
                flash("Team wurde der Gruppe zugeordnet.", "success")
            else:
                flash("Gruppe nicht gefunden.", "error")

    anchor = f"#team-{team_id}" if team_id else ""
    return redirect(url_for("groups.groups") + anchor)

@groups_bp.route("/groups/reset-assignments", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def reset_group_assignments():
    division_id = get_active_division_id()
    teams = Team.query.filter(Team.division_id == division_id).all()
    for team in teams:
        team.group_id = None
    db.session.commit()
    flash("Alle Gruppenzuordnungen wurden zurückgesetzt!", "success")
    return redirect(url_for("groups.groups"))


def _teams_und_gruppen(division_id):
    return (Team.query.filter_by(division_id=division_id).order_by(Team.name, Team.id).all(),
            Group.query.filter_by(division_id=division_id).order_by(Group.name, Group.id).all())


def live_auslosungen():
    """Kategorien, deren Auslosung sich zeigen lässt: alle Teams zugeordnet, noch kein Spielplan."""
    return [d for d in Division.query.order_by(Division.id)
            if gruppenauslosung.ziehung(*_teams_und_gruppen(d.id)) and not spieltermine.has_any_matches(d.id)]


@groups_bp.route("/groups/auslosung/<int:division_id>")
@braucht("anzeigetafel", "Die Anzeigetafel legt die Turnierleitung auf.", "groups.groups")
def auslosung_live(division_id):
    kategorie = Division.query.filter_by(id=division_id).first_or_404()
    felder = gruppenauslosung.ziehung(*_teams_und_gruppen(division_id)) or abort(404)
    return render_template("auslosung_live.html", kategorie=kategorie, felder=felder,
                           name=lambda team: texte.team_display_name(team, kategorie))


def _auslosbar():
    """(Teams, Gruppen, Hindernis) der aktiven Kategorie."""
    division_id = get_active_division_id()
    teams, gruppen = _teams_und_gruppen(division_id)
    hindernis = None
    if spieltermine.has_any_matches(division_id):
        hindernis = ("Gruppen können nicht ausgelost werden, nachdem der Spielplan erstellt wurde. "
                     "Bitte zuerst den Spielplan zurücksetzen.")
    elif len(gruppen) < 2:
        hindernis = "Zum Auslosen bitte zuerst mindestens zwei Gruppen anlegen."
    elif len(teams) < len(gruppen):
        hindernis = "Zum Auslosen braucht es mindestens so viele Teams wie Gruppen."
    return teams, gruppen, hindernis


def _gelost(teams, gruppen):
    """Die Zuordnung aus der Vorschau, None, wenn sie nicht mehr zu Teams und Gruppen passt."""
    try:
        paare = [tuple(map(int, teil.split(":"))) for teil in request.form.get("zuordnung", "").split(",")]
        zuordnung = {team: gruppe for team, gruppe in paare}
    except ValueError:
        return None
    if (len(paare) != len(teams) or zuordnung.keys() != {t.id for t in teams}
            or set(zuordnung.values()) != {g.id for g in gruppen}):
        return None
    return zuordnung


def _vorschau(teams, gruppen, zuordnung, vereine_trennen):
    gesetzt = {t.id: nr for nr, t in enumerate(gruppenauslosung.setzliste(teams, len(gruppen)), 1)}
    felder = [(g, sorted((t for t in teams if zuordnung[t.id] == g.id), key=lambda t: gesetzt.get(t.id, len(teams))))
              for g in gruppen]
    return render_template(
        "gruppen_vorschau.html", felder=felder, gesetzt=gesetzt, vereine_trennen=vereine_trennen,
        team_mit_verein=texte.team_mit_verein,
        zuordnung=",".join(f"{team}:{gruppe}" for team, gruppe in zuordnung.items()),
        gleiche=[(g, verein, dabei) for g, drin in felder for verein, dabei in gruppenauslosung.gleiche_vereine(drin)]
        if vereine_trennen else [],
        gesetzte_zusammen=[g for g, drin in felder if sum(t.id in gesetzt for t in drin) > 1],
        ersetzt=any(t.group_id for t in teams))


@groups_bp.route("/groups/auslosen", methods=["GET", "POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def auslosen():
    teams, gruppen, hindernis = _auslosbar()
    if hindernis:
        flash(hindernis, "error")
        return redirect(url_for("groups.groups"))
    if request.method == "GET":
        empfehlung = gruppenauslosung.empfehlung(teams, len(gruppen))
        uebernommen = request.args.get("setzliste") == "lk"
        return render_template("gruppen_auslosen.html", teams=teams, gruppen=gruppen,
                               empfehlung=empfehlung, uebernommen=uebernommen,
                               gesetzt=[t for t, _lk, _ohne in empfehlung.plaetze] if uebernommen
                               else gruppenauslosung.setzliste(teams, len(gruppen)),
                               vereine_trennen=request.args.get("vereine") != "0")

    vereine_trennen = "vereine_trennen" in request.form
    if "setzplatz" in request.form:
        gewaehlt = [nr for nr in request.form.getlist("setzplatz", type=int) if nr]
        je_id = {t.id: t for t in teams}
        if len(set(gewaehlt)) != len(gewaehlt):
            flash("Ein Team steht mehrfach in der Setzliste.", "error")
            return redirect(url_for("groups.auslosen", vereine=int(vereine_trennen)))
        if len(gewaehlt) > len(gruppen) or not je_id.keys() >= set(gewaehlt):
            flash("Teams oder Gruppen haben sich inzwischen geändert. Bitte die Setzliste prüfen.", "error")
            return redirect(url_for("groups.auslosen", vereine=int(vereine_trennen)))
        for team in teams:
            team.setzplatz = gewaehlt.index(team.id) + 1 if team.id in gewaehlt else None
        db.session.commit()
    return _vorschau(teams, gruppen, gruppenauslosung.lose(teams, gruppen, vereine_trennen), vereine_trennen)


@groups_bp.route("/groups/auslosen/tauschen", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def auslosung_tauschen():
    teams, gruppen, hindernis = _auslosbar()
    zuordnung = None if hindernis else _gelost(teams, gruppen)
    if zuordnung is None:
        return _auslosung_veraltet(hindernis)
    eins, zwei = request.form.get("team1", type=int), request.form.get("team2", type=int)
    if eins not in zuordnung or zwei not in zuordnung or zuordnung[eins] == zuordnung[zwei]:
        flash("Bitte zwei Teams aus verschiedenen Gruppen wählen.", "error")
    else:
        zuordnung[eins], zuordnung[zwei] = zuordnung[zwei], zuordnung[eins]
    return _vorschau(teams, gruppen, zuordnung, "vereine_trennen" in request.form)


@groups_bp.route("/groups/auslosen/uebernehmen", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Gruppen verwalten.", "groups.groups")
def auslosung_uebernehmen():
    teams, gruppen, hindernis = _auslosbar()
    zuordnung = None if hindernis else _gelost(teams, gruppen)
    if zuordnung is None:
        return _auslosung_veraltet(hindernis)
    for team in teams:
        team.group_id = zuordnung[team.id]
    db.session.commit()
    flash(f"Auslosung übernommen: {len(teams)} Teams in {len(gruppen)} Gruppen.", "success")
    return redirect(url_for("groups.groups"))


def _auslosung_veraltet(hindernis):
    flash(hindernis or "Teams oder Gruppen haben sich inzwischen geändert. Bitte neu auslosen.", "error")
    return redirect(url_for("groups.groups" if hindernis else "groups.auslosen"))
