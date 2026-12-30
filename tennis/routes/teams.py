import random
from flask import Blueprint, render_template, request, redirect, url_for, flash
from tennis.einstellungen import meldefrist_abgelaufen, turnierjahr
from tennis import anmeldungen
from tennis.anzeige.texte import auto_team_name as _auto_team_name
from tennis.extensions import db
from tennis.division_utils import get_active_division_id, get_active_division, get_division_players
from tennis.models import Player, Team, Group, Division
from tennis.zugriff import braucht
from tennis.utils import GESCHLECHT_JE_DISZIPLIN, nach_geschlecht

teams_bp = Blueprint("teams", __name__)


def _ohne_geschlecht_hinweis(spieler):
    """Ohne Geschlecht passt niemand in Herren, Damen oder Mixed – das soll nicht wortlos passieren."""
    if not spieler:
        return ""
    return (" Ohne Geschlecht und deshalb nicht dabei: " + ", ".join(p.name for p in spieler)
            + ". Bitte unter Spieler ergänzen.")


def _validate_team_players(division_id, players, exclude_team_id=None, bisherige=()):
    """Prüfe die Spielerzusammenstellung eines Teams.

    Gibt (fehlermeldung, flash_kategorie) zurück oder None, wenn alles passt.
    Wird sowohl beim Anlegen als auch beim nachträglichen Austauschen von
    Spielern verwendet; `bisherige` standen schon im Team.
    """
    players = [p for p in players if p]

    # Doppelte Spieler verhindern
    ids = [p.id for p in players]
    if len(ids) != len(set(ids)):
        return "Ein Spieler kann nicht mehrfach im selben Team sein.", "warning"

    # Zugehörigkeit über dieselbe Quelle prüfen, aus der die Auswahlliste kommt:
    # Player.division_id allein reicht nicht, weil die Teilnahme-Routen dieses
    # Altfeld nicht mitpflegen.
    erlaubte_ids = {p.id for p in get_division_players(division_id)}
    if any(p.id not in erlaubte_ids for p in players):
        return "Spieler gehören nicht zur aktiven Kategorie.", "error"

    # Kein Spieler darf in zwei Teams derselben Kategorie stehen
    andere_teams = Team.query.filter(Team.division_id == division_id)
    if exclude_team_id is not None:
        andere_teams = andere_teams.filter(Team.id != exclude_team_id)
    belegt = {}
    for t in andere_teams.all():
        for pid in (t.player1_id, t.player2_id, t.player3_id):
            if pid:
                belegt[pid] = t
    for p in players:
        if p.id in belegt:
            return f"{p.name} ist bereits im Team '{belegt[p.id].name}'.", "warning"

    division = db.session.get(Division, division_id)
    woanders = anmeldungen.schon_woanders([p for p in players if p not in bisherige], division)
    if woanders:
        return " ".join(woanders.values()), "warning"

    if division:
        if division.discipline == "Mixed":
            # Slot 1/2 sind bei Mixed Mann/Frau – hier nur die Menge prüfen
            genders = {p.gender for p in players[:2]}
            if genders != {"Mann", "Frau"}:
                return "Mixed-Kategorie: Team muss aus je 1 Mann und 1 Frau bestehen.", "warning"
        elif division.discipline == "Herren Doppel":
            if any(p.gender != "Mann" for p in players):
                return "Herren Doppel: Alle Spieler im Team müssen Männer sein.", "warning"
        elif division.discipline == "Damen Doppel":
            if any(p.gender != "Frau" for p in players):
                return "Damen Doppel: Alle Spieler im Team müssen Frauen sein.", "warning"

        # Alterssummen-Prüfung
        if division.minimum_team_age and division.minimum_team_age > 0:
            ages = sorted(p.get_age() for p in players if p.birth_year)
            if len(ages) < 2:
                return ("Bitte das Geburtsjahr für beide Spieler hinterlegen, um das "
                        "Mindestalter zu prüfen."), "warning"
            age_sum = ages[0] + ages[1]
            if age_sum < division.minimum_team_age:
                return (
                    f"Alterssumme zu gering: {age_sum} Jahre "
                    f"(Mindestalter für diese Kategorie: {division.minimum_team_age} Jahre).",
                    "warning",
                )

    return None

@teams_bp.route("/teams", methods=["GET"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "main.index")
def teams():
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    active_division = get_active_division()
    teams = Team.query.filter(Team.division_id == division_id).all()
    # IDs aller bereits verplanten Spieler sammeln
    used_ids = set()
    for t in teams:
        if t.player1_id:
            used_ids.add(t.player1_id)
        if t.player2_id:
            used_ids.add(t.player2_id)
        if t.player3_id:
            used_ids.add(t.player3_id)
    # Nur Spieler, die noch nicht verplant sind
    kandidaten = [p for p in get_division_players(division_id) if p.id not in used_ids]

    # Geschlecht-Filter je nach Disziplin
    discipline = active_division.discipline if active_division else None
    vorgabe = GESCHLECHT_JE_DISZIPLIN.get(discipline)

    def _sortiert(spieler):
        return sorted(spieler, key=lambda p: ((p.last_name or "").lower(),
                                              (p.first_name or "").lower()))

    herren, damen, ohne_geschlecht = nach_geschlecht(_sortiert(kandidaten))
    if vorgabe:
        kandidaten = herren if vorgabe == "Mann" else damen
    elif discipline != "Mixed":
        ohne_geschlecht = []

    # Mixed: separate Listen für je 1 Mann und 1 Frau
    if discipline == "Mixed":
        available_players_men, available_players_women = herren, damen
        available_players = None
    else:
        available_players = _sortiert(kandidaten)
        available_players_men   = None
        available_players_women = None

    # Prüfe, ob bereits Matches existieren
    schedule_locked = has_any_matches(division_id)

    return render_template(
        "teams.html",
        teams=teams,
        available_players=available_players,
        available_players_men=available_players_men,
        available_players_women=available_players_women,
        geschlecht_hinweis=_ohne_geschlecht_hinweis(ohne_geschlecht),
        active_division=active_division,
        schedule_locked=schedule_locked,
        jahr=turnierjahr(),
        meldefrist=meldefrist_abgelaufen(),
    )

@teams_bp.route("/teams/create", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "teams.teams")
def teams_create():
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    
    # Verhindere das Erstellen neuer Teams, wenn bereits Matches existieren
    if has_any_matches(division_id):
        flash("Teams können nicht erstellt werden, nachdem der Spielplan erstellt wurde. Bitte zuerst den Spielplan zurücksetzen.", "error")
        return redirect(url_for("teams.teams"))
    
    # type=int: die Spalten sind INTEGER, PostgreSQL vergleicht sie nicht mit
    # einem VARCHAR-Parameter (SQLite schon – deshalb fällt es dort nicht auf).
    player1_id = request.form.get("player1", type=int)
    player2_id = request.form.get("player2", type=int)
    player3_id = request.form.get("player3", type=int)
    team_name = request.form.get("team_name")

    # Spieler 1 und 2 sind Pflicht
    if not player1_id or not player2_id:
        flash("Bitte mindestens zwei Spieler auswählen!", "error")
        return redirect(url_for("teams.teams"))

    frist = meldefrist_abgelaufen()
    if frist and not request.form.get("trotzdem"):
        flash(f"Die Meldefrist ist am {frist:%d.%m.%Y um %H:%M} Uhr abgelaufen. Zum Anlegen bitte "
              "„Trotzdem anmelden“ ankreuzen.", "warning")
        return redirect(url_for("teams.teams"))

    # Teamname optional: Wenn leer, automatisch generieren
    p1 = db.session.get(Player, player1_id)
    p2 = db.session.get(Player, player2_id)
    p3 = db.session.get(Player, player3_id) if player3_id else None
    if not p1 or not p2:
        flash("Spieler nicht gefunden.", "error")
        return redirect(url_for("teams.teams"))

    fehler = _validate_team_players(division_id, [p1, p2, p3])
    if fehler:
        flash(fehler[0], fehler[1])
        return redirect(url_for("teams.teams"))

    if not team_name:
        team_name = _auto_team_name([p1, p2, p3])

    new_team = Team(
        name=team_name,
        division_id=division_id,
        player1_id=player1_id,
        player2_id=player2_id,
        player3_id=player3_id if player3_id else None
    )
    db.session.add(new_team)
    db.session.flush()
    anmeldungen.verknuepfe(new_team)
    db.session.commit()
    flash(f"Team '{team_name}' wurde angelegt!", "success")
    return redirect(url_for("teams.teams"))

@teams_bp.route("/teams/rename/<int:tid>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teamnamen ändern.", "teams.teams", "error")
def rename_team(tid):

    division_id = get_active_division_id()
    team = Team.query.filter_by(id=tid, division_id=division_id).first()
    if not team:
        flash("Team nicht gefunden.", "error")
        return redirect(url_for("teams.teams"))

    new_name = (request.form.get("team_name") or "").strip()
    if not new_name:
        flash("Teamname darf nicht leer sein.", "error")
        return redirect(url_for("teams.teams"))

    team.name = new_name
    db.session.commit()
    flash(f"Teamname wurde zu '{new_name}' geändert.", "success")
    return redirect(url_for("teams.teams"))

@teams_bp.route("/teams/<int:tid>/members", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann die Team-Aufstellung ändern.", "teams.teams", "error")
def update_team_members(tid):
    """Spieler eines bestehenden Teams austauschen oder das Team erweitern.

    Bewusst auch nach dem Erstellen des Spielplans erlaubt: das Team bleibt
    dasselbe Objekt, alle Matches/Gruppen/Ergebnisse bleiben erhalten. Wird
    gebraucht, wenn sich ein Spieler verletzt oder krank wird (1:1-Tausch) oder
    ein Zweierteam auf drei Spieler aufgestockt wird.
    """

    division_id = get_active_division_id()
    team = Team.query.filter_by(id=tid, division_id=division_id).first()
    if not team:
        flash("Team nicht gefunden.", "error")
        return redirect(url_for("teams.teams"))

    player1_id = request.form.get("player1", type=int)
    player2_id = request.form.get("player2", type=int)
    player3_id = request.form.get("player3", type=int)

    if not player1_id or not player2_id:
        flash("Ein Team braucht mindestens zwei Spieler.", "error")
        return redirect(url_for("teams.teams"))

    p1 = db.session.get(Player, player1_id)
    p2 = db.session.get(Player, player2_id)
    p3 = db.session.get(Player, player3_id) if player3_id else None
    if not p1 or not p2 or (player3_id and not p3):
        flash("Spieler nicht gefunden.", "error")
        return redirect(url_for("teams.teams"))

    fehler = _validate_team_players(division_id, [p1, p2, p3], exclude_team_id=team.id,
                                    bisherige=(team.player1, team.player2, team.player3))
    if fehler:
        flash(fehler[0], fehler[1])
        return redirect(url_for("teams.teams"))

    alte_aufstellung = [team.player1, team.player2, team.player3]
    alter_auto_name = _auto_team_name(alte_aufstellung)

    team.player1_id = p1.id
    team.player2_id = p2.id
    team.player3_id = p3.id if p3 else None

    # Automatisch generierte Namen mitziehen, manuell gesetzte unangetastet lassen
    if team.name == alter_auto_name:
        team.name = _auto_team_name([p1, p2, p3])

    db.session.flush()
    anmeldungen.verknuepfe(team)
    db.session.commit()
    flash(f"Aufstellung von '{team.name}' aktualisiert.", "success")
    return redirect(url_for("teams.teams"))

@teams_bp.route("/teams/delete/<int:tid>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "teams.teams")
def delete_team(tid):
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    
    # Verhindere das Löschen, wenn bereits Matches existieren
    if has_any_matches(division_id):
        flash("Teams können nicht gelöscht werden, nachdem der Spielplan erstellt wurde. Bitte zuerst den Spielplan zurücksetzen.", "error")
        return redirect(url_for("teams.teams"))
    
    team = Team.query.filter_by(id=tid, division_id=division_id).first()
    if not team:
        flash("Team nicht gefunden.", "error")
    else:
        db.session.delete(team)
        db.session.commit()
        flash(f"Team '{team.name}' wurde gelöscht.", "success")
    return redirect(url_for("teams.teams"))

@teams_bp.route("/teams/auto-draw", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "teams.teams")
def teams_auto_draw():
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    
    # Verhindere das automatische Losen, wenn bereits Matches existieren
    if has_any_matches(division_id):
        flash("Teams können nicht automatisch gelost werden, nachdem der Spielplan erstellt wurde. Bitte zuerst den Spielplan zurücksetzen.", "error")
        return redirect(url_for("teams.teams"))
    
    all_players = get_division_players(division_id)
    division = db.session.get(Division, division_id)
    is_mixed = division and division.discipline == "Mixed"
    woanders = anmeldungen.schon_woanders(all_players, division)
    all_players = [p for p in all_players if p not in woanders]
    if woanders:
        flash("Nicht mitgelost, weil nur eine Kategorie je Person erlaubt ist und sie auch in einer anderen "
              "stehen: " + ", ".join(p.name for p in woanders) + ".", "warning")
    herren, damen, ohne = nach_geschlecht(all_players)
    if is_mixed and not (herren and damen):
        flash("Für Mixed-Teams braucht es mindestens einen Mann und eine Frau in der Kategorie."
              + _ohne_geschlecht_hinweis(ohne), "error")
        return redirect(url_for("teams.teams"))

    vorgabe = GESCHLECHT_JE_DISZIPLIN.get(division.discipline) if division else None
    hinweis = ""
    if vorgabe:
        all_players, falsche = (herren, damen) if vorgabe == "Mann" else (damen, herren)
        if falsche:
            hinweis = (f" Passt nicht zu {division.discipline} und deshalb nicht dabei: "
                       + ", ".join(p.name for p in falsche) + ".")
        hinweis += _ohne_geschlecht_hinweis(ohne)
    if not is_mixed and len(all_players) < 2:
        flash("Mindestens 2 Spieler benötigt." + hinweis, "error")
        return redirect(url_for("teams.teams"))

    # Alle bestehenden Teams und Gruppen löschen
    Team.query.filter(Team.division_id == division_id).delete()
    Group.query.filter(Group.division_id == division_id).delete()
    db.session.commit()

    if is_mixed:
        # Mixed: je 1 Mann + 1 Frau paaren
        random.shuffle(herren)
        random.shuffle(damen)
        pairs = list(zip(herren, damen))
        leftover = len(herren) - len(damen)
        for p1, p2 in pairs:
            name = f"{p1.name} & {p2.name}"
            db.session.add(Team(name=name, division_id=division_id, player1_id=p1.id, player2_id=p2.id))
        anmeldungen.verknuepfe_alle(division_id)
        db.session.commit()
        msg = f"{len(pairs)} Mixed-Teams wurden automatisch gelost!"
        if leftover != 0:
            msg += f" {abs(leftover)} {'Männer' if leftover > 0 else 'Frauen'} konnten keinem Team zugeordnet werden."
        msg += _ohne_geschlecht_hinweis(ohne)
        flash(msg, "warning" if ohne else "success")
        return redirect(url_for("teams.teams"))

    random.shuffle(all_players)
    n = len(all_players)

    # 2er-Teams bilden
    teams_data = []
    i = 0
    while i + 1 < n:
        teams_data.append(all_players[i:i+2])
        i += 2

    # Bei ungerader Spieleranzahl: letzten Spieler dem letzten Team als Dritter hinzufügen
    odd_player = None
    if n % 2 == 1:
        odd_player = all_players[i]
        teams_data[-1].append(odd_player)

    for players in teams_data:
        name = " & ".join([p.name for p in players])
        new_team = Team(
            name=name,
            division_id=division_id,
            player1_id=players[0].id,
            player2_id=players[1].id,
            player3_id=players[2].id if len(players) > 2 else None,
        )
        db.session.add(new_team)
    anmeldungen.verknuepfe_alle(division_id)
    db.session.commit()

    msg = f"{len(teams_data)} Teams wurden automatisch gelost."
    if odd_player:
        msg += f" {odd_player.name} wurde als dritter Spieler zu einem Team hinzugefügt."
    flash(msg + hinweis, "warning" if hinweis else "success")
    return redirect(url_for("teams.teams"))

@teams_bp.route("/teams/reset", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "teams.teams")
def teams_reset():
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    
    # Verhindere das Zurücksetzen, wenn bereits Matches existieren
    if has_any_matches(division_id):
        flash("Teams können nicht zurückgesetzt werden, nachdem der Spielplan erstellt wurde. Bitte zuerst den Spielplan zurücksetzen.", "error")
        return redirect(url_for("teams.teams"))
    
    # Lösche alle Teams und Gruppen
    Team.query.filter(Team.division_id == division_id).delete()
    Group.query.filter(Group.division_id == division_id).delete()
    db.session.commit()
    flash("Alle Teams und Gruppen wurden zurückgesetzt.", "success")
    return redirect(url_for("teams.teams"))