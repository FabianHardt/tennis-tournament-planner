from flask import Blueprint, abort, render_template, request, redirect, url_for, flash
from datetime import date, datetime
from sqlalchemy.orm import joinedload
from tennis import anmeldungen, datenpflege, duplikate, turniere, vereine
from tennis.anzeige.texte import auto_team_name, is_singles_division
from tennis.extensions import db
from tennis.division_utils import get_divisions
from tennis.planung.spieltermine import has_any_matches, unpassende_spiele
from tennis.routes.teams import _validate_team_players
from tennis.zugriff import braucht, darf
from tennis.models import (Division, FreizeitMatch, Match, Participation, Player, PlayerAvailability,
                    SwissMatch, Team, angesehenes_archiv, geburtsjahr_aus, geschlecht_aus, lk_aus)
from tennis.einstellungen import einstellung_zahl, turnierjahr
from tennis.utils import GESCHLECHT_JE_DISZIPLIN

players_bp = Blueprint("players", __name__)

def get_minimum_age():
    """Hole das konfigurierte Mindestalter"""
    return einstellung_zahl("minimum_age")

def kategorien_mit_spielen():
    """Je Spieler-ID die Namen der Kategorien, in denen es schon Spiele mit ihm gibt."""
    teams = {t.id: (t.player1_id, t.player2_id, t.player3_id) for t in Team.query}
    ergebnis = {}

    def merke(spiel, spieler):
        name = spiel.division.name if spiel.division else "ohne Kategorie"
        for pid in filter(None, spieler):
            ergebnis.setdefault(pid, set()).add(name)

    for modell in (Match, SwissMatch):
        for m in modell.query.options(joinedload(modell.division)):
            merke(m, teams.get(m.team1_id, ()) + teams.get(m.team2_id, ()))
    for m in FreizeitMatch.query.options(joinedload(FreizeitMatch.division)):
        merke(m, (m.team1_player1_id, m.team1_player2_id, m.team2_player1_id, m.team2_player2_id))
    return ergebnis

def validate_minimum_age(geburtsjahr):
    """Validiere, ob das Mindestalter im Turnierjahr erreicht ist"""
    minimum_age = get_minimum_age()
    if minimum_age == 0:
        return True, None  # Keine Altersbeschränkung

    if not geburtsjahr:
        return False, f"Bitte Geburtsjahr angeben (Mindestalter: {minimum_age} Jahre)"

    age = turnierjahr() - geburtsjahr
    if age < minimum_age:
        return False, (f"Spieler muss im Turnierjahr mindestens {minimum_age} Jahre alt sein "
                       f"(wird {age} Jahre)")

    return True, None

@players_bp.route("/players", methods=["GET", "POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def players():
    
    if request.method == "POST":
        # Hinzufügen ist auch nach der Auslosung erlaubt: neue Spieler landen im
        # Sammelbecken und berühren den bestehenden Spielplan nicht.
        # Spieler hinzufügen
        player_first_name = request.form.get("first_name", "").strip()
        player_last_name = request.form.get("last_name", "").strip()
        player_club = request.form.get("club_name", "").strip()
        player_phone = request.form.get("mobile_phone", "").strip()
        player_gender = geschlecht_aus(request.form)

        if not player_first_name or not player_last_name:
            flash("Bitte Vorname und Nachname ausfüllen.", "error")
            return redirect(request.url)

        try:
            geburtsjahr = geburtsjahr_aus(request.form)
        except ValueError:
            flash("Ungültiges Geburtsjahr. Bitte vierstellig angeben, zum Beispiel 1965.", "error")
            return redirect(request.url)

        # Validiere Mindestalter
        is_valid, error_message = validate_minimum_age(geburtsjahr)
        if not is_valid:
            flash(error_message, "error")
            return redirect(request.url)

        new_player = Player(
            first_name=player_first_name,
            last_name=player_last_name,
            division_id=None,
            club_name=player_club if player_club else None,
            mobile_phone=player_phone if player_phone else None,
            gender=player_gender,
            birth_year=geburtsjahr,
        )
        db.session.add(new_player)
        db.session.commit()
        flash("Spieler hinzugefügt.", "success")
        return redirect(url_for("players.players"))

    # Spieler und Teams für das Dropdown-Menü abrufen
    all_players = Player.query.order_by(Player.last_name, Player.first_name).all()
    teams = Team.query.all()
    all_divisions = get_divisions(include_admin=darf("kategorien"))

    SINGLES_DISCIPLINES = {"Herren Einzel", "Damen Einzel"}

    # Division-Lookup für schnellen Zugriff
    divs_by_id = {d.id: d for d in Division.query.all()}

    # Spieler-IDs mit aktiver Participation (einer Division zugeordnet)
    assigned_to_division = {
        p.player_id for p in Participation.query.filter_by(status="active").all()
    }

    # Spieler-IDs in einem Team
    players_in_teams = set()
    for team in teams:
        for player_obj in [team.player1, team.player2, team.player3]:
            if player_obj:
                players_in_teams.add(player_obj.id)

    # Fehlzuordnungen: Spieler deren Geschlecht nicht zur Disziplin passt
    # Speichere auch den Grund (Divisionsname + erwartetes Geschlecht)
    mismatch_info = {}  # player_id -> reason string
    for player in all_players:
        if player.id in players_in_teams:
            continue
        for part in player.participations:
            if part.status != "active":
                continue
            div = divs_by_id.get(part.division_id)
            if div and div.discipline in GESCHLECHT_JE_DISZIPLIN:
                required = GESCHLECHT_JE_DISZIPLIN[div.discipline]
                if player.gender and player.gender != required:
                    mismatch_info[player.id] = (
                        f"Falsche Disziplin: {div.name} erwartet {required}"
                    )
                    break

    # Sammelbecken: weder Division noch Team, ODER Fehlzuordnung
    frueher = turniere.nur_in_anderen_turnieren()
    pool_players = [
        p for p in all_players
        if p.id not in frueher and (p.id not in assigned_to_division and p.id not in players_in_teams)
        or p.id in mismatch_info
    ]

    # Einzel-Abschnitte: Spieler in Einzel-Disziplinen, kein Team, keine Fehlzuordnung
    singles_data = {}  # discipline_name -> [player]
    singles_player_ids = set()
    for player in all_players:
        if player.id in players_in_teams or player.id in mismatch_info:
            continue
        for part in player.participations:
            if part.status != "active":
                continue
            div = divs_by_id.get(part.division_id)
            if div and div.discipline in SINGLES_DISCIPLINES:
                singles_data.setdefault(div.discipline, []).append(player)
                singles_player_ids.add(player.id)
                break

    # Disziplinen in fester Reihenfolge sortieren
    singles_sections = [
        {'discipline': disc, 'players': singles_data[disc]}
        for disc in ["Damen Einzel", "Herren Einzel"]
        if disc in singles_data
    ]

    # Gruppiere verbleibende Spieler nach Teams
    grouped_data = []
    for team in teams:
        team_players = []
        for player_obj in [team.player1, team.player2, team.player3]:
            if player_obj:
                team_players.append(player_obj)
        if team_players:
            grouped_data.append({'type': 'team', 'team': team, 'players': team_players})

    DOUBLES_DISCIPLINES = {"Herren Doppel", "Damen Doppel", "Mixed"}

    # Einzelne Spieler (Division zugeordnet, kein Team, keine Einzel-Disziplin, keine Fehlzuordnung)
    for player in all_players:
        if player.id not in players_in_teams and player.id in assigned_to_division \
                and player.id not in singles_player_ids and player.id not in mismatch_info:
            needs_team = any(
                divs_by_id.get(part.division_id) and
                divs_by_id[part.division_id].discipline in DOUBLES_DISCIPLINES
                for part in player.participations if part.status == "active"
            )
            grouped_data.append({'type': 'player', 'player': player, 'needs_team': needs_team})

    dabei = turniere.im_aktuellen_turnier()
    return render_template(
        "players.html",
        ungeprueft={p.id for p in all_players
                    if p.id in dabei and p.first_name and p.last_name and not p.lk_geprueft_am},
        grouped_data=grouped_data,
        pool_players=pool_players,
        fruehere_spieler=[p for p in all_players if p.id in frueher and p.last_name != datenpflege.ENTFERNT],
        entfernbar=set() if angesehenes_archiv() else frueher,
        mismatch_info=mismatch_info,
        singles_sections=singles_sections,
        teams=teams,
        all_divisions=all_divisions,
        mit_spielen=kategorien_mit_spielen(),
        jahr=turnierjahr(),
        vereine=vereine.vorschlaege(auch_ungeprueft=True),
    )

@players_bp.route("/availability", methods=["GET"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Verfügbarkeiten ansehen.", "main.index")
def availability():
    all_players = Player.query.order_by(Player.last_name, Player.first_name).all()
    frueher = turniere.nur_in_anderen_turnieren()
    constraints = (
        PlayerAvailability.query.join(Player)
        .order_by(PlayerAvailability.date, Player.last_name, Player.first_name)
        .all()
    )
    return render_template(
        "player_availability.html",
        all_players=[p for p in all_players if p.id not in frueher],
        constraints=constraints,
        unpassende=unpassende_spiele(),
    )

@players_bp.route("/availability/add", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Zeit-Einschränkungen anlegen.", "players.availability", "error")
def availability_add():

    player_id = request.form.get("player_id", type=int)
    date_str = request.form.get("date", "").strip()
    from_str = request.form.get("available_from", "").strip()
    until_str = request.form.get("available_until", "").strip()

    player = Player.query.get(player_id) if player_id else None
    if not player:
        flash("Bitte einen Spieler auswählen.", "error")
        return redirect(url_for("players.availability"))

    if not date_str:
        flash("Bitte ein Datum angeben.", "error")
        return redirect(url_for("players.availability"))
    try:
        date_val = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Ungültiges Datum.", "error")
        return redirect(url_for("players.availability"))

    if not from_str and not until_str:
        flash("Bitte mindestens eine Uhrzeit-Grenze (ab/bis) angeben.", "error")
        return redirect(url_for("players.availability"))

    try:
        from_val = datetime.strptime(from_str, "%H:%M").time() if from_str else None
        until_val = datetime.strptime(until_str, "%H:%M").time() if until_str else None
    except ValueError:
        flash("Ungültige Uhrzeit.", "error")
        return redirect(url_for("players.availability"))

    if from_val and until_val and from_val >= until_val:
        flash("„Ab“ muss vor „bis“ liegen.", "error")
        return redirect(url_for("players.availability"))

    entry = PlayerAvailability(
        player_id=player.id,
        date=date_val,
        available_from=from_val,
        available_until=until_val,
    )
    db.session.add(entry)
    db.session.commit()
    flash(f"Einschränkung für {player.name} am {date_val.strftime('%d.%m.%Y')} gespeichert.", "success")
    return redirect(url_for("players.availability"))

@players_bp.route("/availability/<int:aid>/delete", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Zeit-Einschränkungen löschen.", "players.availability", "error")
def availability_delete(aid):

    entry = PlayerAvailability.query.get(aid)
    if entry:
        db.session.delete(entry)
        db.session.commit()
        flash("Einschränkung gelöscht.", "success")
    return redirect(url_for("players.availability"))

@players_bp.route("/players/delete/<int:pid>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def delete_player(pid):
    player = Player.query.get_or_404(pid)

    gesperrt = kategorien_mit_spielen().get(pid)
    if gesperrt:
        flash(f"{player.name} kann nicht gelöscht werden: Es gibt Spiele in "
              f"{', '.join(sorted(gesperrt))}. Bitte dort zuerst den Spielplan zurücksetzen.",
              "error")
        return redirect(url_for("players.players"))

    if turniere.in_anderem_turnier(player):
        flash(f"{player.name} kann nicht gelöscht werden: Die Ergebnisse eines anderen "
              "Turniers gehören dazu.", "error")
        return redirect(url_for("players.players"))

    teams = Team.query.filter(
        (Team.player1_id == pid) | (Team.player2_id == pid) | (Team.player3_id == pid)
    ).all()

    for team in teams:
        bleiben = [p for p in (team.player1, team.player2, team.player3) if p and p.id != pid]
        if len(bleiben) < 2:
            db.session.delete(team)
            continue
        if team.name == auto_team_name([team.player1, team.player2, team.player3]):
            team.name = auto_team_name(bleiben)
        team.player1, team.player2, team.player3 = bleiben[0], bleiben[1], None

    anmeldungen.entferne_spieler(player)
    PlayerAvailability.query.filter_by(player_id=pid).delete()
    # Lösche alle Participations des Spielers, bevor der Spieler gelöscht wird
    Participation.query.filter_by(player_id=pid).delete()
    
    db.session.delete(player)
    db.session.commit()
    flash("Spieler gelöscht.", "success")
    return redirect(url_for("players.players"))

@players_bp.route("/players/<int:pid>/daten-entfernen", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def entferne_daten(pid):
    player = Player.query.get_or_404(pid)
    if angesehenes_archiv() or pid in turniere.im_aktuellen_turnier():
        flash(f"{player.name} ist beim aktuellen Turnier dabei. Bitte dort zuerst abmelden und löschen.", "error")
        return redirect(url_for("players.players"))
    name = player.name
    datenpflege.entferne(player)
    flash(f"Alle Daten von {name} wurden gelöscht. In früheren Ergebnissen steht jetzt "
          f"„{datenpflege.ENTFERNT}“.", "success")
    return redirect(url_for("players.players"))

def _zum_aktuellen_turnier():
    """Zusammengeführt wird über alle Turniere; das geht nur aus dem aktuellen heraus."""
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("players.duplikate_liste"))
    return None


def _paar(a, b):
    if a == b:
        abort(404)
    return [db.session.get(Player, i) for i in sorted((a, b))]


def _nicht_mehr_da():
    flash("Einen der beiden Einträge gibt es nicht mehr. Vielleicht wurden sie schon zusammengeführt.", "warning")
    return redirect(url_for("players.duplikate_liste"))


@players_bp.route("/players/duplikate")
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def duplikate_liste():
    umleitung = _zum_aktuellen_turnier()
    if umleitung:
        return umleitung
    offen, verschieden = duplikate.paare()
    return render_template("duplikate.html", offen=offen, verschieden=verschieden,
                           kategorien=anmeldungen.kategorien_je_spieler())


@players_bp.route("/players/zusammenfuehren/<int:a>/<int:b>", methods=["GET", "POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def zusammenfuehren(a, b):
    umleitung = _zum_aktuellen_turnier()
    if umleitung:
        return umleitung
    bleibt, geht = _paar(a, b)
    if not (bleibt and geht):
        return _nicht_mehr_da()
    hindernisse = duplikate.hindernisse(bleibt, geht)
    if request.method == "POST" and not hindernisse:
        duplikate.fuehre_zusammen(bleibt, geht, {f: request.form.get(f, type=int) for f in duplikate.ANGABEN})
        db.session.commit()
        flash(f"{bleibt.name} ist jetzt nur noch einmal gespeichert.", "success")
        return redirect(url_for("players.duplikate_liste"))
    return render_template("spieler_zusammenfuehren.html", a=bleibt, b=geht, hindernisse=hindernisse,
                           hinweise=[] if hindernisse else duplikate.hinweise(bleibt, geht),
                           angaben=duplikate.angaben(bleibt, geht))


@players_bp.route("/players/verschieden/<int:a>/<int:b>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def verschiedene_personen(a, b):
    umleitung = _zum_aktuellen_turnier()
    if umleitung:
        return umleitung
    eins, zwei = _paar(a, b)
    if not (eins and zwei):
        return _nicht_mehr_da()
    duplikate.markiere_verschieden(eins, zwei)
    db.session.commit()
    flash(f"{eins.name} und {zwei.name} gelten als verschiedene Personen. Die App warnt nicht mehr.", "success")
    return redirect(url_for("players.duplikate_liste"))


@players_bp.route("/players/edit/<int:pid>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def edit_player(pid):
    player = Player.query.get_or_404(pid)
    new_name = request.form.get("name")
    new_club = request.form.get("club_name")
    new_phone = request.form.get("mobile_phone")
    new_gender = geschlecht_aus(request.form)

    if not new_name:
        flash("Name darf nicht leer sein.", "error")
        return redirect(url_for("players.players"))
    try:
        geburtsjahr = geburtsjahr_aus(request.form)
    except ValueError:
        flash("Ungültiges Geburtsjahr. Bitte vierstellig angeben, zum Beispiel 1965.", "error")
        return redirect(url_for("players.players"))
    
    try:
        lk = lk_aus(request.form)
    except ValueError:
        flash("Ungültige LK. Bitte eine Zahl zwischen 1,0 und 25,0 angeben, zum Beispiel 12,3.", "error")
        return redirect(url_for("players.players"))
    nuliga_id = request.form.get("nuliga_id", "").strip()
    if nuliga_id and not (nuliga_id.isascii() and nuliga_id.isdigit() and len(nuliga_id) <= 20):
        flash("Ungültige ID-Nummer. Sie besteht nur aus Ziffern.", "error")
        return redirect(url_for("players.players"))

    # Split name: letztes Wort ist last_name, alles andere ist first_name
    name_parts = new_name.strip().split() if new_name else []
    if len(name_parts) == 0:
        flash("Bitte geben Sie einen Namen ein.", "error")
        return redirect(url_for("players.players"))
    elif len(name_parts) == 1:
        first_name = name_parts[0]
        last_name = ""
    else:
        last_name = name_parts[-1]
        first_name = " ".join(name_parts[:-1])
    
    if geburtsjahr:
        is_valid, error_message = validate_minimum_age(geburtsjahr)
        if not is_valid:
            flash(error_message, "error")
            return redirect(url_for("players.players"))
    
    # Teams, deren Name automatisch aus den Spielernamen entstanden ist, ziehen
    # bei einer Namensänderung mit – manuell gesetzte Teamnamen bleiben stehen.
    auto_named = anmeldungen.automatisch_benannte_teams([pid])

    player.first_name = first_name
    player.last_name = last_name
    player.club_name = new_club
    player.mobile_phone = new_phone
    player.gender = new_gender
    if "loeschwunsch_gefragt" in request.form:
        player.loeschwunsch = request.form.get("loeschwunsch") == "1"
    if "birth_year" in request.form:
        player.birth_year = geburtsjahr
    if "lk" in request.form:
        neu = lk, nuliga_id or None
        if neu != (player.lk, player.nuliga_id):
            player.lk_geprueft_am = None
        player.lk, player.nuliga_id = neu
        if request.form.get("lk_geprueft") == "1":
            player.lk_geprueft_am = date.today()

    for t in auto_named:
        t.name = auto_team_name([t.player1, t.player2, t.player3])

    db.session.commit()
    msg = "Spieler geändert."
    if auto_named:
        msg += f" {len(auto_named)} Teamname(n) automatisch angepasst."
    flash(msg, "success")
    return redirect(url_for("players.players"))



def _ziehe_teams_um(player, division):
    """Teams von `player` nach `division` holen, wenn alle dort sind und jemand die alte Kategorie verlassen hat.

    `Player.division_id` taugt dafür nicht: Beim Wechsel bleibt es auf der alten Kategorie stehen.
    """
    db.session.flush()
    teams = Team.query.filter(
        (Team.player1_id == player.id) | (Team.player2_id == player.id) | (Team.player3_id == player.id)).all()
    if is_singles_division(division) or has_any_matches(division.id):
        return []
    umgezogen = []
    for team in teams:
        if team.division_id == division.id or (team.division_id and has_any_matches(team.division_id)):
            continue
        spieler = [p for p in (team.player1, team.player2, team.player3) if p]
        kategorien = [{t.division_id for t in Participation.query.filter_by(player_id=p.id, status="active")}
                      for p in spieler]
        if not all(division.id in k for k in kategorien) or all(team.division_id in k for k in kategorien):
            continue
        if _validate_team_players(division.id, spieler, exclude_team_id=team.id, bisherige=spieler):
            continue
        team.division_id, team.group_id, team.setzplatz = division.id, None, None
        db.session.flush()
        anmeldungen.verknuepfe(team)
        umgezogen.append(team)
    return umgezogen


@players_bp.route("/players/<int:pid>/participations", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def add_participation(pid):
    """Füge einen Spieler zu einer Division hinzu und verschiebe ihn aus der Admin-Division wenn nötig"""
    player = Player.query.get_or_404(pid)
    
    selected_division_id = request.form.get("division_id", "").strip()
    if not selected_division_id:
        flash("Division nicht angegeben.", "error")
        return redirect(url_for("players.players"))
    
    try:
        selected_division_id = int(selected_division_id)
    except ValueError:
        flash("Ungültige Division.", "error")
        return redirect(url_for("players.players"))
    
    # Prüfe ob Division existiert
    division = Division.query.get(selected_division_id)
    if not division:
        flash("Division nicht gefunden.", "error")
        return redirect(url_for("players.players"))
    
    # Prüfe ob Teilnahme bereits existiert
    existing = Participation.query.filter_by(
        player_id=pid,
        division_id=selected_division_id
    ).first()
    
    if existing:
        flash(f"Spieler ist bereits in '{division.name}' registriert.", "warning")
        return redirect(url_for("players.players"))
    
    woanders = anmeldungen.schon_woanders([player], division)
    if woanders:
        flash(f"{woanders[player]} Bitte dort zuerst herausnehmen, auch aus dem Team.", "warning")
        return redirect(url_for("players.players"))

    # Erstelle neue Teilnahme
    participation = Participation(
        player_id=pid,
        division_id=selected_division_id,
        status="active"
    )
    db.session.add(participation)
    
    # Update division_id für den Spieler wenn noch nicht gesetzt
    if player.division_id is None:
        player.division_id = selected_division_id
    
    umgezogen = _ziehe_teams_um(player, division)
    db.session.commit()
    msg = f"Spieler in '{division.name}' registriert."
    if umgezogen:
        msg += f" Mit umgezogen: {', '.join(t.name for t in umgezogen)}."
    flash(msg, "success")
    return redirect(url_for("players.players"))


@players_bp.route("/players/bulk-participations", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def bulk_add_participation():
    """Ordne mehrere Pool-Spieler gleichzeitig einer Division zu."""
    player_ids = request.form.getlist("player_ids")
    division_id_str = request.form.get("division_id", "").strip()

    if not player_ids:
        flash("Keine Spieler ausgewählt.", "error")
        return redirect(url_for("players.players"))

    if not division_id_str:
        flash("Keine Kategorie ausgewählt.", "error")
        return redirect(url_for("players.players"))

    try:
        division_id = int(division_id_str)
    except ValueError:
        flash("Ungültige Kategorie.", "error")
        return redirect(url_for("players.players"))

    division = Division.query.get(division_id)
    if not division:
        flash("Kategorie nicht gefunden.", "error")
        return redirect(url_for("players.players"))

    added = 0
    skipped = 0
    woanders = anmeldungen.schon_woanders(
        Player.query.filter(Player.id.in_([int(i) for i in player_ids if i.isdecimal() and len(i) < 10])), division)
    for pid_str in player_ids:
        try:
            pid = int(pid_str)
        except ValueError:
            continue
        player = Player.query.get(pid)
        if not player:
            continue
        existing = Participation.query.filter_by(player_id=pid, division_id=division_id).first()
        if existing:
            skipped += 1
            continue
        if player in woanders:
            continue
        db.session.add(Participation(player_id=pid, division_id=division_id, status="active"))
        if player.division_id is None:
            player.division_id = division_id
        added += 1

    db.session.commit()
    msg = f"{added} Spieler in '{division.name}' registriert."
    if skipped:
        msg += f" {skipped} bereits registriert (übersprungen)."
    flash(msg, "success")
    if woanders:
        flash("Nicht dabei, weil nur eine Kategorie je Person erlaubt ist und sie schon in einer anderen stehen: "
              + ", ".join(p.name for p in woanders) + ".", "warning")
    return redirect(url_for("players.players"))


@players_bp.route("/players/<int:pid>/participations/<int:div_id>", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Spieler verwalten.", "main.index")
def remove_participation(pid, div_id):
    """Entferne einen Spieler aus einer Division"""
    player = Player.query.get_or_404(pid)
    
    participation = Participation.query.filter_by(
        player_id=pid,
        division_id=div_id
    ).first_or_404()
    
    div_name = participation.division.name if participation.division else f"Division {div_id}"
    db.session.delete(participation)
    db.session.commit()
    flash(f"Spieler aus '{div_name}' abgemeldet.", "success")
    return redirect(url_for("players.players"))
