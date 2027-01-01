import hashlib
import random
from flask import Blueprint, render_template, request, redirect, url_for, flash
from tennis.einstellungen import meldefrist_abgelaufen, modus_aktiv, turnierjahr
from tennis import anmeldungen, vereine
from tennis.anzeige.texte import auto_team_name as _auto_team_name, is_singles_division, team_display_name, wann_und_wo
from tennis.extensions import db
from tennis.division_utils import get_active_division_id, get_active_division, get_division_players
from tennis.models import Division, Group, Match, Player, SwissMatch, Team
from tennis.planung import rueckzug, terminpruefung
from tennis.wertung import ergebnisse, phasen, tabellen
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

def _nach_namen(spieler):
    return sorted(spieler, key=lambda p: ((p.last_name or "").lower(), (p.first_name or "").lower()))

def _freie_spieler(division_id):
    """Spieler der Kategorie, die dort noch in keinem Team stehen."""
    vergeben = {pid for t in Team.query.filter_by(division_id=division_id)
                for pid in (t.player1_id, t.player2_id, t.player3_id)}
    return _nach_namen(p for p in get_division_players(division_id) if p.id not in vergeben)

@teams_bp.route("/teams", methods=["GET"])
@braucht("teilnehmer", "Nur die Turnierleitung kann Teams verwalten.", "main.index")
def teams():
    from tennis.planung.spieltermine import has_any_matches
    division_id = get_active_division_id()
    active_division = get_active_division()
    teams = Team.query.filter(Team.division_id == division_id).all()
    kandidaten = _freie_spieler(division_id)

    # Geschlecht-Filter je nach Disziplin
    discipline = active_division.discipline if active_division else None
    vorgabe = GESCHLECHT_JE_DISZIPLIN.get(discipline)

    herren, damen, ohne_geschlecht = nach_geschlecht(kandidaten)
    if vorgabe:
        kandidaten = herren if vorgabe == "Mann" else damen
    elif discipline != "Mixed":
        ohne_geschlecht = []

    # Mixed: separate Listen für je 1 Mann und 1 Frau
    if discipline == "Mixed":
        available_players_men, available_players_women = herren, damen
        available_players = None
    else:
        available_players = kandidaten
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
    neue = [p for p in (p1, p2, p3) if p and p not in alte_aufstellung]
    for satz in terminpruefung.nach_spielertausch(team, neue) if neue else ():
        flash(f"Passt nicht zum Spielplan: {satz}", "warning")
    return redirect(url_for("teams.teams"))

NEUE_PERSON = ("vorname", "nachname", "geburtsjahr", "verein", "handy")

def _ersatz_eingabe(form, nr):
    """Was für Platz `nr` eingetragen ist. Eine Antwort auf „dieselbe Person?“ gilt nur für den gefragten Namen."""
    eingabe = {f: form.get(f"p{nr}_{f}", "").strip() for f in ("wer", "wahl", *NEUE_PERSON)}
    if form.get(f"p{nr}_gefragt", "") != f"{eingabe['vorname']} {eingabe['nachname']}":
        eingabe["wahl"] = ""
    return eingabe

def _ersatz_personen(mitglieder, eingaben, frei):
    for player, eingabe in zip(mitglieder, eingaben):
        if eingabe["wer"] == "neu":
            yield {**anmeldungen.leere_person(), **{f: eingabe[f] for f in ("wahl", *NEUE_PERSON)}}
        else:
            yield anmeldungen.person_aus(frei.get(eingabe["wer"], player))

@teams_bp.route("/teams/<int:tid>/ersatz", methods=["GET", "POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann die Team-Aufstellung ändern.", "teams.teams", "error")
def ersatz(tid):
    """Einen oder beide Spieler ersetzen, auch durch jemanden, den es noch nicht gibt."""
    division_id = get_active_division_id()
    team = Team.query.filter_by(id=tid, division_id=division_id).first()
    if not team or team.zurueckgezogen_am or is_singles_division(team.division):
        flash("Team nicht gefunden.", "error")
        return redirect(url_for("teams.teams"))

    mitglieder = [p for p in (team.player1, team.player2, team.player3) if p]
    alter_name = team.name
    frei = {str(p.id): p for p in _freie_spieler(division_id)}
    eingaben = [_ersatz_eingabe(request.form, nr) for nr in range(1, len(mitglieder) + 1)]
    fehler, warnungen, kennung = [], [], ""
    if request.method == "POST":
        if not any(e["wer"] for e in eingaben):
            fehler = [anmeldungen.Fehler(0, "Bitte auswählen, wer für wen einspringt.")]
        elif any(e["wer"] not in ("", "neu", *frei) for e in eingaben):
            fehler = [anmeldungen.Fehler(0, "Diese Person ist inzwischen nicht mehr frei. Bitte neu auswählen.")]
        else:
            fehler = anmeldungen.ersetze(team, list(_ersatz_personen(mitglieder, eingaben, frei)))
        if not fehler:
            spieler = [p for p in (team.player1, team.player2, team.player3) if p]
            falsch = _validate_team_players(division_id, spieler, exclude_team_id=team.id, bisherige=mitglieder)
            fehler = [anmeldungen.Fehler(0, falsch[0])] if falsch else []
        if not fehler:
            neue = [p for p in spieler if p not in mitglieder]
            warnungen = terminpruefung.nach_spielertausch(team, neue)
            kennung = hashlib.sha256(repr(warnungen).encode()).hexdigest()[:16]
            if not warnungen or request.form.get("bestaetigt") == kennung:
                db.session.commit()
                flash(f"'{team.name}' spielt jetzt mit {' und '.join(p.name for p in spieler)}. "
                      "Ergebnisse und Termine sind geblieben.", "success")
                return redirect(url_for("teams.teams"))
        db.session.rollback()

    spiele = [m for modell in (Match, SwissMatch)
              for m in modell.query.filter((modell.team1_id == tid) | (modell.team2_id == tid))]
    offene = sorted((m for m in spiele if not m.is_completed), key=lambda m: (m.start_time is None, m.start_time or 0))
    mixed = team.division.discipline == "Mixed"
    vorgabe = GESCHLECHT_JE_DISZIPLIN.get(team.division.discipline)
    plaetze = []
    for nr, (player, eingabe) in enumerate(zip(mitglieder, eingaben), 1):
        geschlecht = player.gender if mixed and nr < 3 else vorgabe
        plaetze.append((nr, player, eingabe, [p for p in frei.values() if not geschlecht or p.gender == geschlecht]))
    return render_template(
        "team_ersatz.html", team=team, name=alter_name, plaetze=plaetze, fehler=fehler, warnungen=warnungen,
        kennung=kennung, offene=[(terminpruefung.bezeichnung(m), wann_und_wo(m.start_time, m.court)
                                  if m.start_time else "noch ohne Termin") for m in offene],
        gespielt=len(spiele) - len(offene), jahr=turnierjahr(), vereine=vereine.vorschlaege(auch_ungeprueft=True))

def _stand_der_gruppe(team):
    if not team.group_id:
        return []
    return tabellen.compute_standings(
        team.division_id, team_ids=[t.id for t in Team.query.filter_by(group_id=team.group_id)])

def _folgen_des_rueckzugs(team, stand):
    """Was der Rückzug für Endrunde und nächste Runden heißt, als Sätze. Gilt, wenn er schon eingetragen ist."""
    division = team.division
    if SwissMatch.query.filter_by(division_id=division.id).first():
        yield "Im Schweizer System wird das Team nicht mehr ausgelost."
    if not team.ohne_endrunde:
        yield "Die Endrunde ist schon ausgelost, deshalb rückt niemand nach."
        dabei = {t for m in rueckzug.spiele(team) if isinstance(m, Match) and not terminpruefung._ist_gruppenspiel(m)
                 for t in (m.team1_id, m.team2_id)} | {t.id for t in phasen.freilose(division.id)}
        if team.id in dabei:
            yield "Auch spätere Spiele des Teams gehen kampflos an die Gegner, zum Beispiel um die Plätze."
    elif stand and modus_aktiv("ko_enabled"):
        breite, bleiben = division.ko_per_group or 2, sum(not z.ohne_endrunde for z in stand)
        if bleiben >= breite:
            yield "Das Team kommt nicht in die Endrunde oder Trostrunde. Die anderen der Gruppe rücken auf."
        else:
            yield (f"Aus der Gruppe sollen {breite} Teams weiterkommen, es bleiben aber nur {bleiben}. Das Team wird "
                   "deshalb trotzdem ausgelost, und sein Gegner kommt kampflos weiter.")

@teams_bp.route("/teams/<int:tid>/rueckzug", methods=["GET", "POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann ein Team zurückziehen.", "teams.teams", "error")
def rueckzug_eintragen(tid):
    from tennis.planung.spieltermine import has_any_matches
    from tennis.routes import ko
    division_id = get_active_division_id()
    team = Team.query.filter_by(id=tid, division_id=division_id).first()
    if not team or team.zurueckgezogen_am:
        flash("Das Team ist schon zurückgezogen." if team else "Team nicht gefunden.", "warning" if team else "error")
        return redirect(url_for("teams.teams"))
    if not has_any_matches(division_id):
        flash("Der Spielplan steht noch nicht. Das Team lässt sich einfach löschen oder abmelden.", "warning")
        return redirect(url_for("teams.teams"))
    name = team_display_name(team, team.division)

    if request.method == "POST":
        gewertet = rueckzug.ziehe_zurueck(team)
        db.session.commit()
        anzahl = len(gewertet)
        meldung = (f"{name} ist zurückgezogen. " + (
            "Offene Spiele gab es nicht." if not anzahl else
            "Ein Spiel geht kampflos an den Gegner." if anzahl == 1 else f"{anzahl} Spiele gehen kampflos an die Gegner."))
        flash(meldung + ko.setze_fort(gewertet), "success")
        return redirect(url_for("teams.teams"))

    # Nur gerechnet: Ohne Flush kommt nichts davon in die Datenbank.
    with db.session.no_autoflush:
        vorher = {z.team_id: platz for platz, z in enumerate(_stand_der_gruppe(team), 1)}
        gespielt = sum(m.is_completed for m in rueckzug.spiele(team))
        gewertet = rueckzug.ziehe_zurueck(team)
        stand = _stand_der_gruppe(team)
        seite = {
            "gespielt": gespielt, "folgen": list(_folgen_des_rueckzugs(team, stand)),
            "betroffen": [(terminpruefung.bezeichnung(m), wann_und_wo(m.start_time, m.court),
                           team_display_name(ergebnisse.match_winner_loser(m)[0], team.division),
                           m.result_type.startswith("retirement")) for m in gewertet],
            "tabelle": [(platz, vorher[z.team_id], z.anzeigename, z.points) for platz, z in enumerate(stand, 1)],
            "gruppe": team.group.name if team.group else None, "kategorie": team.division.name}
        db.session.rollback()
    return render_template("team_rueckzug.html", tid=tid, name=name, **seite)

@teams_bp.route("/teams/<int:tid>/rueckzug/zuruecknehmen", methods=["POST"])
@braucht("teilnehmer", "Nur die Turnierleitung kann einen Rückzug zurücknehmen.", "teams.teams", "error")
def rueckzug_zuruecknehmen(tid):
    from tennis.routes import ko
    team = Team.query.filter_by(id=tid, division_id=get_active_division_id()).first()
    if not team or not team.zurueckgezogen_am:
        flash("Das Team ist nicht zurückgezogen." if team else "Team nicht gefunden.", "warning" if team else "error")
        return redirect(url_for("teams.teams"))
    name = team_display_name(team, team.division)
    hindernisse, offen = rueckzug.nimm_zurueck(team)
    if hindernisse:
        db.session.rollback()
        flash(f"Der Rückzug von {name} lässt sich nicht zurücknehmen. {' '.join(hindernisse)}", "warning")
        return redirect(url_for("teams.teams"))
    db.session.commit()
    flash(f"{name} spielt wieder mit. " + (
        "Ein Spiel ist wieder offen." if len(offen) == 1 else f"{len(offen)} Spiele sind wieder offen." if offen else
        "Offene Spiele gibt es zurzeit nicht.") + ko.setze_fort(rueckzug.spiele(team)), "success")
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