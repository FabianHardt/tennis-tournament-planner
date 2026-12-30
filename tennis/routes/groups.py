from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from tennis.extensions import db
from tennis.division_utils import get_active_division_id
from tennis.models import Group, Team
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
    return render_template("groups.html", groups=all_groups, teams=all_teams)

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
