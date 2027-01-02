
from flask import (Blueprint, current_app, flash, make_response, redirect, render_template,
                   request, send_file, url_for)
from sqlalchemy.orm import selectinload
from tennis.extensions import db
from tennis.division_utils import get_active_division_id, get_divisions
from tennis.models import Match, Team, Group, Player, Division, SwissMatch, FreizeitMatch, Participation
from tennis import einstellungen
from tennis.einstellungen import modus_aktiv, spielzeiten
from collections import Counter, OrderedDict
from datetime import datetime, timedelta
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from tennis.export import stil
from tennis.export.pdf_utils import NumberedCanvas
from tennis.anzeige import gestaltung, plaetze, tafel, texte, uebersicht
from tennis.planung import endrunde, ergebnisverlust, folgerunde, rueckzug, spieltermine, vorgaben
from tennis.routes import ko
from tennis.routes.groups import live_auslosungen
from tennis.routes.termine import aendere_termin
from tennis.wertung import ergebnisse, phasen, tabellen, weiterkommen
from tennis import turniere, utils
from tennis.zugriff import braucht, darf, oeffentlich

schedule_bp = Blueprint("schedule", __name__)




#: Liegt in pdf_utils, weil die Siegerehrung dieselbe Fußzeile nutzt.
_NumberedCanvas = NumberedCanvas


# --- Match Time Edit (nur Admins) ---
@schedule_bp.route("/match/<int:mid>/edit_time", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung darf die Uhrzeit bearbeiten.", "schedule.schedule", "danger")
def match_time_edit(mid):
    # `next` erlaubt denselben Endpunkt von der KO-Seite aus; ohne Angabe bleibt es beim
    # Spielplan. `court` ist optional – Formulare ohne das Feld ändern den Platz nicht.
    ziel = utils.eigenes_ziel(request.form.get("next"), url_for("schedule.schedule"))
    division_id = get_active_division_id()
    match = Match.query.filter_by(id=mid, division_id=division_id).first_or_404()
    platz = match.court
    if "court" in request.form:
        platz = request.form.get("court", "").strip() or None
    return aendere_termin(match, request.form.get("start_date"), request.form.get("start_time"), platz, ziel)

def _teilnehmer_je_kategorie():
    """(Kategorie, Teams, aktive Spieler) für alle Kategorien, in denen jemand steht."""
    for division in Division.query.order_by(Division.name).all():
        teams = Team.query.filter_by(division_id=division.id).order_by(Team.name).all()
        players = (
            Player.query
            .join(Participation, (Participation.player_id == Player.id) & (Participation.division_id == division.id))
            .options(selectinload(Player.turnierteilnahme))
            .filter(Participation.status == "active")
            .order_by(Player.first_name, Player.last_name)
            .all()
        )
        if players or teams:
            yield division, teams, players


def _kaestchen(c, x, y, size=11):
    """Leeres Ankreuzkästchen im PDF."""
    stil.strich(c, stil.TINTE, 1)
    c.setFillColorRGB(1, 1, 1)
    c.rect(x, y - 1, size, size, fill=1, stroke=1)


# --- Teilnehmerliste mit Betrag (Admin) ---
# Liegt unter /export, weil sie im Menü zum Export-Bereich gehört – wie /export/bilder.
# Die alten /participants_list-Adressen leiten weiter (siehe unten), damit gespeicherte
# Links und Lesezeichen weiter funktionieren.
@schedule_bp.route("/export/teilnehmerliste", methods=["GET", "POST"])
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def participants_list():
    if request.method == "POST":
        # Teambetrag proportional verteilen (€/Team ÷ Teamgröße)
        if request.form.get("set_team_fee"):
            try:
                team_fee = float(request.form.get("team_fee", "60"))
            except (TypeError, ValueError):
                team_fee = 60.0
            updated = 0
            for team in Team.query.all():
                player_ids = [
                    pid for pid in [team.player1_id, team.player2_id, team.player3_id]
                    if pid is not None
                ]
                team_size = len(player_ids)
                if team_size == 0:
                    continue
                per_player = round(team_fee / team_size, 2)
                for pid in player_ids:
                    player = db.session.get(Player, pid)
                    if player:
                        player.fee = per_player
                        updated += 1
            db.session.commit()
            flash(
                f"Teambeträge zugewiesen: {texte.euro(team_fee)} / Team "
                f"(2er-Team: {texte.euro(team_fee / 2)}, 3er-Team: {texte.euro(team_fee / 3)}).",
                "success",
            )
            return redirect(url_for("schedule.participants_list"))
        # Betrag für Spieler individuell ändern
        for key, value in request.form.items():
            if key.startswith("fee_"):
                pid = int(key.split("_")[1])
                player = db.session.get(Player, pid)
                try:
                    player.fee = float(value)
                except ValueError:
                    pass
        db.session.commit()
        flash("Beträge wurden gespeichert.", "success")
        return redirect(url_for("schedule.participants_list"))

    # Build per-division data across ALL divisions.
    divisions_data = [{"division": division, "teams": teams, "players": players}
                      for division, teams, players in _teilnehmer_je_kategorie()]
    return render_template("participants_list.html", divisions_data=divisions_data)

# --- Standardbetrag für alle Teilnehmer setzen ---
@schedule_bp.route("/export/teilnehmerliste/set_default_fee", methods=["POST"])
@braucht("export", "Nur die Turnierleitung kann Beträge ändern.", "main.index")
def participants_list_set_default_fee():
    try:
        default_fee = float(request.form.get("default_fee", "0"))
    except ValueError:
        flash("Ungültiger Betrag.", "warning")
        return redirect(url_for("schedule.participants_list"))
    for _, _, players in _teilnehmer_je_kategorie():
        for player in players:
            player.fee = default_fee
    db.session.commit()
    flash(f"Standardbetrag ({texte.euro(default_fee)}) für alle Teilnehmer gesetzt.", "success")
    return redirect(url_for("schedule.participants_list"))

# --- Alte Adressen der Teilnehmerliste (vor dem Umzug unter /export) ---
@schedule_bp.route("/participants_list")
@oeffentlich
def participants_list_legacy():
    return redirect(url_for("schedule.participants_list"), code=301)


@schedule_bp.route("/participants_list/pdf")
@oeffentlich
def participants_list_pdf_legacy():
    return redirect(url_for("schedule.participants_list_pdf"), code=301)


# --- PDF Export Teilnehmerliste ---
@schedule_bp.route("/export/teilnehmerliste/pdf")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def participants_list_pdf():
    buffer = BytesIO()
    c = _NumberedCanvas(buffer, pagesize=A4)
    width, height = A4

    c.setTitle("Teilnehmerliste")

    def _seitenkopf():
        stil.listenkopf(c, "Teilnehmerliste", einstellungen.turniername(), datetime.now(), rand=40)
        return height - 104

    y = _seitenkopf()
    idx = 1

    ROW_H = 18          # Höhe einer Spielerzeile
    TEAM_HEAD_H = 28    # Teamkopf inkl. Abstand
    COL_HEAD_H = 18     # Spaltenkopf (#, Name, Betrag, Bezahlt)
    BLOCK_GAP = 8       # Abstand unter einem Block
    DIV_HEAD_H = 34     # Divisionskopf inkl. Abstand
    # Fußzeile "Seite X von Y" sitzt auf y=30, daher etwas mehr Rand als früher.
    BOTTOM_MARGIN = 60

    def _ensure_space(needed: int) -> bool:
        """Bricht die Seite um, wenn `needed` Punkte nicht mehr passen.

        Rückgabe True, wenn umgebrochen wurde — Aufrufer können dann z. B. den
        Spaltenkopf wiederholen.
        """
        nonlocal y
        if y - needed < BOTTOM_MARGIN:
            c.showPage()
            y = _seitenkopf()
            return True
        return False

    def _block_height(n_rows: int) -> int:
        return TEAM_HEAD_H + COL_HEAD_H + n_rows * ROW_H + BLOCK_GAP

    def _draw_col_header():
        nonlocal y
        for x, titel in ((48, "#"), (78, "Name"), (360, "Betrag"), (460, "Bezahlt")):
            stil.text(c, x, y, titel, stil.FETT, 9, stil.LEISE)
        y -= ROW_H

    for division, teams, players in _teilnehmer_je_kategorie():

        # Build a set of player IDs that belong to at least one team.
        team_player_ids: set = set()
        players_by_team: dict = {}
        for t in teams:
            tp = [p for p in players if p.id in (t.player1_id, t.player2_id, t.player3_id)]
            if tp:
                players_by_team[t.id] = (t, tp)
                team_player_ids.update(p.id for p in tp)
        solo_players = [p for p in players if p.id not in team_player_ids]

        # Division header — nie allein am Seitenende: der erste Block muss mit drauf.
        if players_by_team:
            first_block = _block_height(len(next(iter(players_by_team.values()))[1]))
        elif solo_players:
            first_block = _block_height(1)
        else:
            first_block = 0
        _ensure_space(DIV_HEAD_H + first_block)
        c.setFillColorRGB(*_hex_to_rgb(division.color))
        c.circle(46, y + 5, 5, fill=1, stroke=0)
        stil.text(c, 58, y, division.name, stil.TITEL, 15)
        stil.strich(c, stil.TINTE, 1.2)
        c.line(40, y - 8, width - 40, y - 8)
        y -= 34

        for tid, (team, team_players) in players_by_team.items():
            # Ein Team wird nie getrennt: der gesamte Block muss auf die Seite passen.
            _ensure_space(_block_height(len(team_players)))
            # Team header row
            stil.fuellung(c, stil.AKZENT_HELL)
            c.rect(40, y - 7, width - 80, 22, fill=1, stroke=0)
            stil.text(c, 48, y, team.name, stil.FETT, 11, stil.AKZENT_DUNKEL)
            y -= TEAM_HEAD_H
            _draw_col_header()
            for p in team_players:
                stil.text(c, 48, y, str(idx), groesse=10.5, farbe=stil.LEISE)
                stil.text(c, 78, y, p.name, groesse=10.5)
                stil.text(c, 360, y, texte.euro(p.fee), groesse=10.5)
                _kaestchen(c, 460, y)
                y -= ROW_H
                idx += 1
            y -= BLOCK_GAP

        # Players not assigned to any team
        if solo_players:
            # Kopf plus mindestens eine Zeile zusammenhalten; danach darf umbrochen
            # werden, da die Liste länger als eine Seite werden kann.
            _ensure_space(22 + COL_HEAD_H + ROW_H)
            stil.text(c, 48, y, "Ohne Team", stil.FETT, 11, stil.LEISE)
            y -= 22
            _draw_col_header()
            for p in solo_players:
                if _ensure_space(ROW_H):
                    _draw_col_header()
                stil.text(c, 48, y, str(idx), groesse=10.5, farbe=stil.LEISE)
                stil.text(c, 78, y, p.name, groesse=10.5)
                stil.text(c, 360, y, texte.euro(p.fee), groesse=10.5)
                _kaestchen(c, 460, y)
                y -= ROW_H
                idx += 1
            y -= BLOCK_GAP

        y -= 16  # extra gap between divisions

    c.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="teilnehmerliste.pdf", mimetype="application/pdf")


#: Liegen in utils, weil die Startseite dieselben Bausteine braucht. Die alten Namen
#: bleiben als Alias stehen – hier im Modul gibt es reichlich Aufrufstellen.
WOCHENTAGE = texte.WOCHENTAGE
_tag_label = texte.tag_label
_format_score = texte.format_score
_vor_wie_lange = texte.vor_wie_lange
_ergebnis_zeile = uebersicht.ergebnis_zeile


def _hex_to_rgb(value):
    """"#26c6da" → (0.15, 0.78, 0.85); bei Unfug ein neutrales Grau."""
    raw = (value or "").lstrip("#")
    if len(raw) != 6:
        return (0.6, 0.6, 0.6)
    try:
        return tuple(int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return (0.6, 0.6, 0.6)


@schedule_bp.route("/spielleiterplan/pdf")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def spielleiterplan_pdf():
    """Chronologischer Ablaufplan über alle Kategorien, zum Abhaken auf Papier."""

    # Steht für die KO-Phase noch gar kein Termin fest, wird sie hier einmalig über alle
    # Kategorien reserviert – sonst wäre der Ablaufplan ausgerechnet für das Turnierende leer.
    if not turniere.gesperrt() and endrunde.reserviere_ko_termine_falls_noetig():
        db.session.commit()

    geplant, ohne_termin = uebersicht.collect_schedule_entries()
    turniername = einstellungen.turniername()

    #: Alles, was erst mit dem Tableau entsteht, gehört in die Endrunde – auch wenn es
    #: technisch kein KO-Spiel ist. Reservierte Termine zählen mit, obwohl die Paarung
    #: noch offen ist; Trost- und Platzierungsrunden werden erst nach der Gruppenphase
    #: ausgespielt und haben dort nichts verloren.
    ENDRUNDE_ARTEN = ("KO", "KO-Platzhalter", "Trostrunde", "Platzierung")

    def _ist_ko(entry):
        return entry["kind"] in ENDRUNDE_ARTEN

    def _kat(entry):
        return entry["division"].name if entry["division"] else "ohne Kategorie"

    kategorien = sorted({_kat(e) for e in geplant + ohne_termin})
    # je_tag speist die Übersichtstabelle (ganzer Tag), je_abschnitt_tag den Tageskopf –
    # ein Tag mit Gruppen- und KO-Spielen erscheint sonst zweimal mit derselben Summe.
    # Nach Phase getrennt: eine gemeinsame Tagessumme las sich so, als fänden am
    # Samstag noch Gruppenspiele statt – dort laufen aber Endrunde und Trostrunden.
    je_phase_tag = OrderedDict([("Gruppenphase", OrderedDict()), ("Endrunde", OrderedDict())])
    je_abschnitt_tag = {}
    for e in geplant:
        tag = _tag_label(e["start_time"].date())
        phase = "Endrunde" if _ist_ko(e) else "Gruppenphase"
        je_phase_tag[phase].setdefault(tag, Counter())[_kat(e)] += 1
        je_abschnitt_tag.setdefault((_ist_ko(e), tag), Counter())[_kat(e)] += 1
    if ohne_termin:
        je_phase_tag.setdefault("Noch ohne Termin", OrderedDict())["Noch ohne Termin"] = Counter(
            _kat(e) for e in ohne_termin
        )

    ko_gesamt = sum(1 for e in geplant if _ist_ko(e))
    gruppen_gesamt = len(geplant) - ko_gesamt

    buffer = BytesIO()
    c = _NumberedCanvas(buffer, pagesize=A4)
    width, height = A4
    c.setTitle(f"Ablaufplan – {turniername}")

    LEFT = 50
    RIGHT = width - 50
    BOTTOM_MARGIN = 60
    DAY_HEAD_H = 36
    SLOT_HEAD_H = 26
    BLOCK_H = 64
    TEXT_LEFT = LEFT + 12

    y = height - 104
    aktueller_tag = None
    aktueller_slot = None

    def _kopfzeile():
        stil.listenkopf(c, "Ablaufplan", turniername, datetime.now(), rand=LEFT)

    def _shorten(text, max_width, font=stil.NORMAL, size=10):
        if c.stringWidth(text, font, size) <= max_width:
            return text
        gekuerzt = text
        while gekuerzt and c.stringWidth(gekuerzt + "…", font, size) > max_width:
            gekuerzt = gekuerzt[:-1]
        return gekuerzt + "…"

    def _spiele(n):
        return "1 Spiel" if n == 1 else f"{n} Spiele"

    def _uebersicht():
        """Summentabelle am Dokumentanfang: Spiele je Tag und Kategorie."""
        nonlocal y
        gesamt = len(geplant) + len(ohne_termin)

        c.setFont(stil.TITEL, 13)
        stil.fuellung(c, stil.TINTE)
        c.drawString(LEFT, y, "Übersicht")
        c.setFont(stil.NORMAL, 10)
        stil.fuellung(c, stil.LEISE)
        teile = [f"{_spiele(gesamt)} gesamt", f"Gruppenphase {gruppen_gesamt}", f"KO-Phase {ko_gesamt}"]
        if ohne_termin:
            teile.append(f"ohne Termin {len(ohne_termin)}")
        c.drawRightString(RIGHT, y, " · ".join(teile))
        y -= 20

        tag_sp = 118
        sum_sp = 46
        kat_sp = (RIGHT - LEFT - tag_sp - sum_sp) / max(1, len(kategorien))
        zeile_h = 15

        def _zelle_x(i):
            return LEFT + tag_sp + kat_sp * (i + 1) - 6

        def _block(titel, nach_tag):
            """Eine Phasentabelle: Zeilen je Tag, Spalten je Kategorie."""
            nonlocal y
            if not nach_tag:
                return
            c.setFont(stil.FETT, 9.5)
            stil.fuellung(c, stil.AKZENT_DUNKEL)
            c.drawString(LEFT, y, titel)
            c.setFont(stil.NORMAL, 8.5)
            stil.fuellung(c, stil.LEISE)
            c.drawRightString(RIGHT, y, _spiele(sum(sum(z.values()) for z in nach_tag.values())))
            y -= 15

            stil.fuellung(c, stil.FLAECHE)
            c.rect(LEFT, y - 4, RIGHT - LEFT, 16, fill=1, stroke=0)
            c.setFont(stil.FETT, 8.5)
            stil.fuellung(c, stil.AKZENT_DUNKEL)
            c.drawString(LEFT + 6, y, "Tag")
            for i, kat in enumerate(kategorien):
                c.drawRightString(_zelle_x(i), y, _shorten(kat, kat_sp - 8, stil.FETT, 8.5))
            c.drawRightString(RIGHT - 6, y, "Gesamt")
            y -= zeile_h + 3

            for tag, zaehler in nach_tag.items():
                c.setFont(stil.NORMAL, 9)
                stil.fuellung(c, stil.TINTE)
                c.drawString(LEFT + 6, y, _shorten(tag, tag_sp - 10, stil.NORMAL, 9))
                for i, kat in enumerate(kategorien):
                    anzahl = zaehler.get(kat, 0)
                    stil.fuellung(c, stil.TINTE if anzahl else stil.LEISE)
                    c.drawRightString(_zelle_x(i), y, str(anzahl) if anzahl else "\u2013")
                stil.fuellung(c, stil.TINTE)
                c.setFont(stil.FETT, 9)
                c.drawRightString(RIGHT - 6, y, str(sum(zaehler.values())))
                y -= zeile_h
            y -= 12

        for titel, nach_tag in je_phase_tag.items():
            _block(titel, nach_tag)

        stil.strich(c, stil.TINTE)
        c.line(LEFT, y + 12, RIGHT, y + 12)
        y -= 1
        c.setFont(stil.FETT, 9)
        stil.fuellung(c, stil.TINTE)
        c.drawString(LEFT + 6, y, "Gesamt")
        alle = [z for nach_tag in je_phase_tag.values() for z in nach_tag.values()]
        for i, kat in enumerate(kategorien):
            c.drawRightString(_zelle_x(i), y, str(sum(z.get(kat, 0) for z in alle)))
        c.drawRightString(RIGHT - 6, y, str(gesamt))
        y -= 34

    def _abschnittskopf(titel, anzahl):
        nonlocal y
        stil.fuellung(c, stil.AKZENT_DUNKEL)
        c.rect(LEFT, y - 7, RIGHT - LEFT, 22, fill=1, stroke=0)
        c.setFont(stil.TITEL, 12)
        c.setFillColorRGB(1, 1, 1)
        c.drawString(LEFT + 8, y, titel)
        c.setFont(stil.NORMAL, 10)
        c.drawRightString(RIGHT - 8, y, _spiele(anzahl))
        y -= 32

    def _tageskopf(label, zaehler=None):
        nonlocal y
        c.setFont(stil.TITEL, 13)
        stil.fuellung(c, stil.TINTE)
        c.drawString(LEFT, y, label)
        if zaehler:
            teile = [_spiele(sum(zaehler.values()))]
            teile += [f"{kat} {n}" for kat, n in sorted(zaehler.items()) if n]
            c.setFont(stil.NORMAL, 9)
            stil.fuellung(c, stil.LEISE)
            c.drawRightString(RIGHT, y, _shorten(" · ".join(teile), RIGHT - LEFT - 190,
                                                 stil.NORMAL, 9))
        stil.strich(c, stil.TINTE)
        c.line(LEFT, y - 7, RIGHT, y - 7)
        y -= DAY_HEAD_H

    def _slotkopf(label, anzahl=None):
        nonlocal y
        stil.fuellung(c, stil.FLAECHE)
        c.rect(LEFT, y - 6, RIGHT - LEFT, 19, fill=1, stroke=0)
        c.setFont(stil.FETT, 11)
        stil.fuellung(c, stil.AKZENT_DUNKEL)
        c.drawString(LEFT + 6, y, label)
        if anzahl:
            c.setFont(stil.NORMAL, 9)
            stil.fuellung(c, stil.LEISE)
            c.drawRightString(RIGHT - 6, y, _spiele(anzahl))
        y -= SLOT_HEAD_H

    def _ensure_space(needed, wiederholen=True):
        """Bricht um, wenn `needed` nicht mehr passt, und wiederholt die Köpfe."""
        nonlocal y
        if y - needed >= BOTTOM_MARGIN:
            return False
        c.showPage()
        _kopfzeile()
        y = height - 104
        if wiederholen:
            if aktueller_tag:
                _tageskopf(f"{aktueller_tag} (Fortsetzung)")
            if aktueller_slot:
                _slotkopf(f"{aktueller_slot} (Fortsetzung)")
        return True

    def _spielblock(entry, mit_zeitangabe=False):
        nonlocal y
        _ensure_space(BLOCK_H)
        division = entry["division"]

        c.setFillColorRGB(*_hex_to_rgb(division.color if division else None))
        c.rect(LEFT, y - 46, 3, 54, fill=1, stroke=0)

        teile = []
        if mit_zeitangabe and entry["start_time"]:
            teile.append(entry["start_time"].strftime("%d.%m. %H:%M"))
        if entry["court"]:
            teile.append(entry["court"])
        teile.append(division.name if division else "ohne Kategorie")
        label = entry["label"]
        if entry["match"] is None:
            label = f"{label} (Platzhalter)"
        teile.append(label)
        c.setFont(stil.FETT, 10)
        stil.fuellung(c, stil.TINTE)
        c.drawString(TEXT_LEFT, y, _shorten(" · ".join(teile), RIGHT - TEXT_LEFT - 95,
                                            stil.FETT, 10))

        _kaestchen(c, RIGHT - 78, y)
        c.setFont(stil.NORMAL, 9)
        stil.fuellung(c, stil.LEISE)
        c.drawString(RIGHT - 62, y + 1, "auf Platz")

        c.setFont(stil.NORMAL, 10)
        # Platzhalter tragen nur die strukturelle Bezeichnung – grau, damit der Unterschied
        # zu einer feststehenden Paarung auf dem Papier sofort sichtbar ist.
        if entry["match"] is None:
            stil.fuellung(c, stil.LEISE)
        else:
            stil.fuellung(c, stil.TINTE)
        max_name = RIGHT - TEXT_LEFT - 10
        c.drawString(TEXT_LEFT, y - 14, _shorten(entry["team1"], max_name))
        c.drawString(TEXT_LEFT, y - 27, _shorten(entry["team2"], max_name))

        c.setFont(stil.NORMAL, 9)
        stil.fuellung(c, stil.LEISE)
        c.drawString(TEXT_LEFT, y - 42, "Ergebnis:")
        ergebnis = _format_score(entry["match"]) if entry["match"] is not None else None
        if ergebnis:
            c.setFont(stil.FETT, 9)
            stil.fuellung(c, stil.TINTE)
            c.drawString(TEXT_LEFT + 52, y - 42, ergebnis)
        else:
            for i in range(3):
                x = TEXT_LEFT + 52 + i * 92
                c.drawString(x, y - 42, "____ : ____")
        y -= BLOCK_H

    _kopfzeile()
    y = height - 104

    if geplant or ohne_termin:
        _uebersicht()

    # Anzahl je Zeitslot vorab, damit der Slotkopf sie ausweisen kann.
    je_slot = Counter((e["start_time"], _ist_ko(e)) for e in geplant)

    ko_umbruch_offen = ko_gesamt > 0
    aktueller_abschnitt = None

    for entry in geplant:
        ist_ko = _ist_ko(entry)
        if aktueller_abschnitt is None:
            # Der erste Abschnitt bekommt keinen Umbruch, nur seine Überschrift.
            aktueller_abschnitt = "KO" if ist_ko else "Gruppe"
            if ist_ko:
                ko_umbruch_offen = False
            _abschnittskopf("KO-Phase" if ist_ko else "Gruppenphase",
                            ko_gesamt if ist_ko else gruppen_gesamt)
        elif ko_umbruch_offen and ist_ko:
            # Die KO-Phase beginnt auf einer neuen Seite: am Spielleitertisch werden die
            # Gruppen-Seiten abgelegt, sobald sie durch sind.
            ko_umbruch_offen = False
            aktueller_abschnitt = "KO"
            c.showPage()
            _kopfzeile()
            y = height - 104
            aktueller_tag, aktueller_slot = None, None
            _abschnittskopf("KO-Phase", ko_gesamt)

        tag = _tag_label(entry["start_time"].date())
        slot = f"{entry['start_time']:%H:%M} Uhr"
        if tag != aktueller_tag:
            if aktueller_tag is not None:
                # Jeder Spieltag beginnt auf einer neuen Seite: am Spielleitertisch wird
                # blättweise abgehakt, und ein Tageswechsel mitten auf der Seite geht
                # dabei leicht unter. Beim ersten Tag eines Abschnitts entfällt der
                # Umbruch – die Seite wurde gerade erst angefangen.
                c.showPage()
                _kopfzeile()
                y = height - 104
            else:
                _ensure_space(DAY_HEAD_H + SLOT_HEAD_H + BLOCK_H, wiederholen=False)
            aktueller_tag, aktueller_slot = None, None
            _tageskopf(tag, je_abschnitt_tag.get((ist_ko, tag)))
            aktueller_tag = tag
        if slot != aktueller_slot:
            _ensure_space(SLOT_HEAD_H + BLOCK_H)
            _slotkopf(slot, je_slot[(entry["start_time"], ist_ko)])
            aktueller_slot = slot
        _spielblock(entry)

    if ohne_termin:
        aktueller_slot = None
        _ensure_space(DAY_HEAD_H + BLOCK_H, wiederholen=False)
        aktueller_tag = None
        _tageskopf("Noch ohne Termin",
                   je_phase_tag.get("Noch ohne Termin", {}).get("Noch ohne Termin"))
        aktueller_tag = "Noch ohne Termin"
        for entry in ohne_termin:
            _spielblock(entry)

    if not geplant and not ohne_termin:
        c.setFont(stil.NORMAL, 11)
        stil.fuellung(c, stil.LEISE)
        c.drawString(LEFT, y, "Es sind noch keine Spiele angelegt.")

    c.save()
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="spielleiterplan.pdf",
                     mimetype="application/pdf")


# --- Schedule (Listenansicht) ---
@schedule_bp.route("/schedule", methods=["GET"])
@oeffentlich
def schedule():
    division_id = get_active_division_id()
    matches = Match.query.filter(
        phasen.gruppenphase_filter(), Match.division_id == division_id
    ).order_by(
        Match.round_no, Match.start_time.is_(None), Match.start_time, Match.id
    ).all()
    alle_spiele = Match.query.filter_by(division_id=division_id).all()
    return render_template(
        "schedule.html",
        tage=uebersicht.spielplan_nach_tagen(matches),
        ohne_termin=[m for m in matches if not m.start_time],
        jetzt=datetime.now(),
        plaetze_vergeben=uebersicht.plaetze_vergeben(datetime.now()),
        # Gehen Ergebnisse verloren, fragt der Server nach, sonst reicht die Rückfrage im Browser.
        fragt_browser=bool(alle_spiele) and not ergebnisverlust.Verlust(alle_spiele).noetig,
        fragt_browser_alle=darf("spielplan") and not ergebnisverlust.Verlust(Match.query.all()).noetig,
        spiele_gesamt=len(alle_spiele),
        **spielzeiten(),
        # Plätze/Dauer/Pause aus der Konfiguration – das Formular belegt sich damit vor,
        # statt sie bei jedem Lauf neu abzufragen.
        **vorgaben.get_planungs_defaults(),
    )

def _frage_vor_loeschen(division_id, titel, knopf):
    return ko.frage_vor_verlust(
        Match.query.filter_by(division_id=division_id), titel,
        "Alle Spiele dieser Kategorie werden gelöscht, auch die Endrunde.", knopf, url_for("schedule.schedule"))


# --- Schedule Reset ---
@schedule_bp.route("/schedule/reset", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann den Spielplan ändern.", "schedule.schedule")
def schedule_reset():
    division_id = get_active_division_id()
    if seite := _frage_vor_loeschen(division_id, "Spielplan zurücksetzen", "Löschen und zurücksetzen"):
        return seite
    Match.query.filter(Match.division_id == division_id).delete()
    db.session.commit()
    flash("Spielplan wurde zurückgesetzt.", "success")
    return redirect(url_for("schedule.schedule"))

# --- Schedule Generate ---
def _generate_round_robin(division_id):
    """Legt die Jeder-gegen-Jeden-Partien einer Division an (vorhandene zuerst weg).

    Gibt die Anzahl erzeugter Spiele zurück; 0 heißt "keine Gruppe mit
    mindestens 2 Teams". Committet nicht — das macht der Aufrufer.
    """
    reset_schedule(division_id)
    erzeugt = 0
    groups = Group.query.filter(Group.division_id == division_id).order_by(Group.id).all()
    for group in groups:
        teams = Team.query.filter_by(group_id=group.id).order_by(Team.id).all()
        if len(teams) < 2:
            continue
        for round_no, pairings in enumerate(spieltermine.round_robin_pairs([t.id for t in teams]), start=1):
            for t1, t2 in pairings:
                db.session.add(Match(
                    round_no=round_no,
                    team1_id=t1,
                    team2_id=t2,
                    round_label=f"{group.name}, Runde {round_no}",
                    division_id=division_id,
                ))
                erzeugt += 1
    rueckzug.werte_kampflos(division_id)
    return erzeugt


@schedule_bp.route("/schedule/generate", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann den Spielplan ändern.", "schedule.schedule")
def schedule_generate():
    division_id = get_active_division_id()
    if seite := _frage_vor_loeschen(division_id, "Spielplan neu erzeugen", "Löschen und neu erzeugen"):
        return seite
    try:
        if _generate_round_robin(division_id):
            db.session.commit()
            flash("Spielplan (Jeder-gegen-Jeden) wurde erstellt.", "success")
        else:
            flash("Es werden mindestens 2 Teams pro Gruppe benötigt, um einen Spielplan zu erzeugen.", "warning")
    except Exception as e:
        flash(f"Fehler beim Generieren des Spielplans: {e}", "danger")
    return redirect(url_for("schedule.schedule"))

def reset_schedule(division_id):
    """Löscht alle Matches (inkl. Zeitplan)."""
    Match.query.filter(Match.division_id == division_id).delete()
    db.session.commit()

# --- Zeitplan erstellen/entfernen (Admins) ---
@schedule_bp.route("/schedule/plan", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann den Spielplan ändern.", "schedule.schedule")
def schedule_plan():
    # Zeitplan aus Formdaten erstellen
    try:
        start_dt, duration, courts = vorgaben.zeitplan_formular(request.form)
    except ValueError as e:
        flash(str(e), "warning")
        return redirect(url_for("schedule.schedule"))

    division_id = get_active_division_id()
    planned, unscheduled = spieltermine.plan_schedule_with_constraints(
        division_id, start_dt, duration, courts
    )
    spieltermine.setze_termine(planned, vorher_leeren=Match.query.filter(
        Match.is_ko.is_(False), Match.division_id == division_id))
    db.session.commit()

    if unscheduled:
        flash(
            f"Zeitplan erstellt – {len(unscheduled)} Spiel(e) konnten wegen Zeit-Einschränkungen "
            f"einzelner Spieler nicht automatisch eingeplant werden und müssen manuell nachgetragen "
            f"werden (Uhrzeit bearbeiten): {spieltermine.paarungen_text(unscheduled, mit_runde=True)}",
            "warning",
        )
    else:
        flash(
            "Zeitplan wurde erstellt/aktualisiert – Zeit-Einschränkungen einzelner Spieler wurden "
            "automatisch berücksichtigt.",
            "success",
        )
    return redirect(url_for("schedule.schedule"))

@schedule_bp.route("/schedule/plan-all", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann den Spielplan ändern.", "schedule.schedule")
def schedule_plan_all():
    """Spielplan + Zeitplan für alle Divisionen in einem Rutsch.

    Die Divisionen teilen sich dieselben Plätze; deshalb wird hier in einem
    gemeinsamen, verschränkten Lauf geplant statt vier Mal nacheinander.
    Gruppen- und Teameinteilung bleiben unangetastet.
    """
    try:
        start_dt, duration, courts = vorgaben.zeitplan_formular(request.form)
    except ValueError as e:
        flash(str(e), "warning")
        return redirect(url_for("schedule.schedule"))

    if seite := ko.frage_vor_verlust(
            Match.query, "Alle Kategorien neu auslosen",
            "Alle Spiele aller Kategorien werden gelöscht, auch die Endrunde. Danach entsteht ein neuer Spielplan.",
            "Löschen und neu auslosen", url_for("schedule.schedule")):
        return seite

    try:
        divisionen = get_divisions()
        erzeugt, leer = 0, []
        for div in divisionen:
            n = _generate_round_robin(div.id)
            erzeugt += n
            if not n:
                leer.append(div.name)
        db.session.commit()

        if not erzeugt:
            flash("Keine Division hat Gruppen mit mindestens 2 Teams – es wurde nichts erzeugt.",
                  "warning")
            return redirect(url_for("schedule.schedule"))

        planned, unscheduled = spieltermine.plan_all_divisions_with_constraints(
            start_dt, duration, courts
        )
    except ValueError as e:
        flash(str(e), "warning")
        return redirect(url_for("schedule.schedule"))

    spieltermine.setze_termine(planned, vorher_leeren=Match.query.filter(Match.is_ko.is_(False)))
    db.session.commit()

    hinweis = ""
    if planned:
        letztes = max(beginn for _m, beginn, _platz in planned)
        hinweis = f" Das letzte Gruppenspiel ist am {texte.tag_label(letztes)}."
    if leer:
        hinweis += f" Ohne Spielplan geblieben (keine Gruppe mit 2+ Teams): {', '.join(leer)}."
    if unscheduled:
        flash(
            f"{erzeugt} Spiele in {len(divisionen) - len(leer)} Kategorien erzeugt und gemeinsam "
            f"verplant – {len(unscheduled)} davon konnten wegen Zeit-Einschränkungen nicht "
            f"automatisch eingeplant werden und müssen manuell nachgetragen oder kampflos gewertet "
            f"werden: {spieltermine.paarungen_text(unscheduled, hoechstens=10)}.{hinweis}",
            "warning",
        )
    else:
        flash(
            f"{erzeugt} Spiele in {len(divisionen) - len(leer)} Kategorien erzeugt und gemeinsam "
            f"auf {len(courts)} Plätze verteilt – Zeit-Einschränkungen wurden "
            f"berücksichtigt.{hinweis}",
            "success",
        )
    return redirect(url_for("schedule.schedule"))


@schedule_bp.route("/schedule/plan/clear", methods=["POST"])
@braucht("spielplan", "Nur die Turnierleitung kann den Spielplan ändern.", "schedule.schedule")
def schedule_plan_clear():
    division_id = get_active_division_id()
    for m in Match.query.filter(Match.division_id == division_id).all():
        m.start_time = None
        m.court = None
    db.session.commit()
    flash("Zeitplan entfernt (Zeiten/Plätze geleert).", "success")
    return redirect(url_for("schedule.schedule"))

# --- Schedule (grafische Ansicht) ---
@schedule_bp.route("/schedule/board", methods=["GET"])
@oeffentlich
def schedule_board():
    division_id = get_active_division_id()
    matches = Match.query.filter(
        phasen.gruppenphase_filter(), Match.division_id == division_id
    ).order_by(
        Match.round_no, Match.start_time.is_(None), Match.start_time, Match.id
    ).all()

    # Gruppen und Teams aus der DB sortieren statt aus der Match-Reihenfolge abzuleiten:
    # die richtet sich nach den Anstoßzeiten, wodurch Gruppen und Matrix-Achsen bei jedem
    # neuen Zeitplan in einer anderen Reihenfolge standen.
    gruppen = Group.query.filter(Group.division_id == division_id).order_by(Group.name).all()
    je_gruppe = {g.id: [] for g in gruppen}
    for m in matches:
        gruppen_id = m.team1.group_id if m.team1 else None
        if gruppen_id in je_gruppe:
            je_gruppe[gruppen_id].append(m)

    boards = []
    for gruppe in gruppen:
        teams = Team.query.filter_by(group_id=gruppe.id).order_by(Team.name, Team.id).all()
        if len(teams) < 2:
            continue
        boards.append({"name": gruppe.name, "teams": teams, "matches": je_gruppe[gruppe.id],
                       "stand": tabellen.compute_standings(
                           division_id=division_id, team_ids=[t.id for t in teams])})

    division = db.session.get(Division, division_id) if boards else None
    return render_template("schedule_board.html", boards=boards,
                           kennzeichen=weiterkommen.kennzeichen(division) if division else {})

# --- Match Edit (nur Admins) ---
@schedule_bp.route("/match/<int:mid>", methods=["GET", "POST"])
@braucht("ergebnisse", "Nur Turnierleitung und Spielbetrieb dürfen Ergebnisse eintragen.", "schedule.schedule")
def match_edit(mid):
    match = Match.query.filter_by(id=mid).first_or_404()
    division_id = match.division_id
    next_url = utils.eigenes_ziel(request.args.get("next") or request.referrer,
                                  url_for("schedule.schedule"))
    division = db.session.get(Division, division_id)
    scoring_format = ergebnisse.spielformat(match, division)

    if request.method == "POST":
        next_url = utils.eigenes_ziel(request.form.get("next"), next_url)
        result_type = request.form.get("result_type", "normal").strip()
        s1s1 = request.form.get("satz1score1", "").strip()
        s1s2 = request.form.get("satz1score2", "").strip()
        s2s1 = request.form.get("satz2score1", "").strip()
        s2s2 = request.form.get("satz2score2", "").strip()
        s3s1 = request.form.get("satz3score1", "").strip()
        s3s2 = request.form.get("satz3score2", "").strip()
        was_clear = result_type == "normal" and (not s1s1 or not s1s2)

        vorher = folgerunde.merke_sieger([match] if match.is_ko or ko.ist_trostrundenspiel(match) else [])
        error = ergebnisse.apply_match_result(match, result_type, s1s1, s1s2, s2s1, s2s2, s3s1, s3s2)
        if error:
            flash(error, "warning")
            return redirect(url_for("schedule.match_edit", mid=mid, next=next_url))

        seite, angepasst = ko.pruefe_folgerunde(vorher, url_for("schedule.match_edit", mid=mid, next=next_url))
        if seite:
            return seite
        db.session.commit()
        meldung = ("Ergebnis entfernt." if was_clear else "Ergebnis gespeichert.") + angepasst
        if match.is_ko:
            meldung += ko.lege_endrunde_fort(division_id)
        elif ko.ist_trostrundenspiel(match):
            meldung += ko.lege_trostrunde_fort(division_id)
        flash(meldung, "success")
        return redirect(next_url)

    return render_template("match_edit.html", match=match, next_url=next_url, scoring_format=scoring_format)

# --- Standings ---
@schedule_bp.route("/standings", methods=["GET"])
@oeffentlich
def standings():
    """Frühere Seite „Tabelle“: gemerkte Links führen zum Gruppenstand im Spielplan."""
    return redirect(url_for("schedule.schedule_board"))


#: Wie lange sich der Browser den gewählten Namen merkt – über ein Turnierwochenende
#: hinaus, damit niemand sich an jedem Spieltag neu suchen muss.
MEIN_SPIELER_COOKIE = "mein_spieler"
MEIN_SPIELER_TAGE = 60


def _spieler_auswahl():
    """Alle Spieler, die in einem Team stehen – über alle Kategorien hinweg.

    Wer in keinem Team steht, hat auch keinen Spielplan; ihn zur Auswahl zu stellen
    führt nur zu einer leeren Seite.
    """
    in_teams = set()
    for t in Team.query.all():
        in_teams.update(i for i in (t.player1_id, t.player2_id, t.player3_id) if i)
    if not in_teams:
        return []
    return (Player.query.filter(Player.id.in_(in_teams))
            .order_by(Player.last_name, Player.first_name).all())


def _teams_von(player_id):
    return Team.query.filter((Team.player1_id == player_id) | (Team.player2_id == player_id)
                             | (Team.player3_id == player_id)).order_by(Team.id).all()


def _spieler_im_team(player_id):
    """Der Spieler, sofern er in einem Team steht – sonst verriete die Nummer jeden Namen."""
    return db.session.get(Player, player_id) if _teams_von(player_id) else None


def _spieler_aus_cookie():
    """Die gemerkte Spieler-ID – serverseitig geprüft, Unfug wird ignoriert."""
    roh = request.cookies.get(MEIN_SPIELER_COOKIE)
    if not roh or not roh.isdigit():
        return None
    return _spieler_im_team(int(roh))


def _meine_partien(player_id):
    """Alle Partien eines Spielers, über sämtliche Kategorien.

    Der Spieler ist die Identität, nicht das Team: wer in zwei Kategorien antritt, hat
    zwei Teams und will trotzdem *einen* Spielplan sehen.
    """
    def _outcome(winner, is_mine_team1):
        if winner == "team1":
            return "Sieg" if is_mine_team1 else "Niederlage"
        if winner == "team2":
            return "Niederlage" if is_mine_team1 else "Sieg"
        if winner == "draw":
            return "Unentschieden"
        return None

    team_ids = {t.id for t in _teams_von(player_id)}
    partien = []
    sicht = plaetze.fuer_angemeldete()

    def _kategorie(division):
        return {"kategorie": division.name if division else "–",
                "farbe": (division.color if division else None) or "#26c6da"}

    def _aufruf(m):
        # Der Freizeitplan steht nur für Admins im Netz, Teilnehmer sehen den Platz erst beim Aufruf.
        geplant = None if isinstance(m, FreizeitMatch) else m.court
        return {"aufgerufen": m.auf_platz(), "seit": m.begonnen_am or m.aufgerufen_am,
                "court": sicht.platz(geplant, m.aufgerufener_platz)}

    def _abschnitt(m):
        """Gruppenphase, Endrunde oder Trostrunde – nach `is_ko` allein geht das nicht.

        Die Trostrunde ist bewusst kein KO-Spiel (sie wird als Jeder-gegen-Jeden oder
        kleines Tableau gespielt), gehört aber ebenso wenig zur Vorrunde.
        """
        if m.is_ko:
            return "Endrunde"
        if m.round_no >= phasen.NACH_GRUPPENPHASE_AB or phasen.ist_trostgruppe(m):
            return "Trostrunde"
        return "Gruppenphase"

    if team_ids:
        for m in (Match.query
                  .filter(Match.team1_id.in_(team_ids) | Match.team2_id.in_(team_ids))
                  .order_by(Match.start_time.is_(None), Match.start_time,
                            Match.round_no, Match.id).all()):
            meins1 = m.team1_id in team_ids
            abschnitt = _abschnitt(m)
            partien.append({
                "type": abschnitt,
                "label": (phasen.trostrunde_anzeige_name(m) if abschnitt == "Trostrunde"
                          else phasen.ko_anzeige_name(m.round_no, m.round_label)),
                # Der Anzeigename haengt an der Kategorie der Partie, nicht an der
                # gerade aktiven – sonst stuende im Einzel plötzlich ein Teamname.
                "my_team": texte.team_display_name(m.team1 if meins1 else m.team2, m.division),
                "opponent": texte.team_display_name(m.team2 if meins1 else m.team1, m.division),
                "start_time": m.start_time, **_aufruf(m),
                "score": texte.format_score(m, gedreht=not meins1),
                "result_type": m.result_type or "normal",
                "outcome": _outcome(ergebnisse.determine_winner(m)["winner"], meins1),
                "is_completed": m.is_completed,
                **_kategorie(m.division),
            })

        for m in (SwissMatch.query
                  .filter(SwissMatch.team1_id.in_(team_ids) | SwissMatch.team2_id.in_(team_ids))
                  .order_by(SwissMatch.round_no, SwissMatch.id).all()):
            meins1 = m.team1_id in team_ids
            partien.append({
                "type": "Schweizer System", "label": f"Runde {m.round_no}", **_aufruf(m),
                "my_team": texte.team_display_name(m.team1 if meins1 else m.team2, m.division),
                "opponent": texte.team_display_name(m.team2 if meins1 else m.team1, m.division),
                "start_time": m.start_time,
                "score": texte.format_score(m, gedreht=not meins1),
                "result_type": m.result_type or "normal",
                "outcome": _outcome(ergebnisse.determine_winner(m)["winner"], meins1),
                "is_completed": m.satz1score1 is not None or (m.result_type and m.result_type != "normal"),
                **_kategorie(m.division),
            })

    if modus_aktiv("freizeit_enabled"):
        for m in FreizeitMatch.query.filter(
            (FreizeitMatch.team1_player1_id == player_id) |
            (FreizeitMatch.team1_player2_id == player_id) |
            (FreizeitMatch.team2_player1_id == player_id) |
            (FreizeitMatch.team2_player2_id == player_id)
        ).order_by(FreizeitMatch.round_no, FreizeitMatch.id).all():
            meins1 = player_id in (m.team1_player1_id, m.team1_player2_id)
            t1 = texte._freizeit_pair_name(m.team1_player1, m.team1_player2)
            t2 = texte._freizeit_pair_name(m.team2_player1, m.team2_player2)
            partien.append({
                "type": "Freizeit", "label": f"Runde {m.round_no}", **_aufruf(m),
                "my_team": t1 if meins1 else t2, "opponent": t2 if meins1 else t1,
                "start_time": m.start_time,
                "score": texte.format_score(m, gedreht=not meins1),
                "result_type": m.result_type or "normal",
                "outcome": _outcome(ergebnisse.determine_winner(m)["winner"], meins1),
                "is_completed": m.satz1score1 is not None or (m.result_type and m.result_type != "normal"),
                **_kategorie(m.division),
            })

    for p in partien:
        # "Gruppe A" und "Halbfinale" sprechen für sich, "Runde 2" allein nicht.
        p["runde"] = (p["label"] if p["type"] in ("Gruppenphase", "Endrunde")
                      else f"{p['type']}, {p['label']}")
    return partien


#: So lange gilt eine angesetzte Partie ohne Ergebnis als "jetzt dran". Danach hat
#: vermutlich nur niemand das Ergebnis eingetragen.
JETZT_DRAN_HOECHSTENS = timedelta(hours=3)


def naechstes_spiel(partien, jetzt=None):
    """Die Partie, die jetzt dran ist, sonst die nächste offene.

    Turniere laufen hinterher: wer für 10:00 angesetzt ist und um 10:20 nachsieht,
    wartet noch auf genau dieses Spiel und nicht auf das am Nachmittag.
    """
    jetzt = jetzt or datetime.now()
    auf_platz = next((p for p in partien if p.get("aufgerufen")), None)
    if auf_platz:
        return {**auf_platz, "jetzt_dran": True}
    offen = [p for p in partien if not p["is_completed"] and p["start_time"]]
    begonnen = [p for p in offen if p["start_time"] <= jetzt]
    kommend = [p for p in offen if p["start_time"] > jetzt]
    zuletzt = max(begonnen, key=lambda p: p["start_time"], default=None)

    if zuletzt and jetzt - zuletzt["start_time"] <= JETZT_DRAN_HOECHSTENS:
        return {**zuletzt, "jetzt_dran": True}
    naechstes = min(kommend, key=lambda p: p["start_time"], default=zuletzt)
    return {**naechstes, "jetzt_dran": False} if naechstes else None


# --- Öffentliche Spieler-Ansicht (kein Login nötig) ---
@schedule_bp.route("/mein-spielplan", methods=["GET"])
@oeffentlich
def my_schedule():
    """Der persönliche Spielplan – ein Name, alle Kategorien, ohne Login.

    Die Kategorie spielt hier bewusst keine Rolle mehr: wer in zwei Kategorien antritt,
    musste vorher erst die richtige Kategorie treffen, um seine Spiele zu sehen. Der
    gewählte Name wird in einem Cookie gemerkt, damit der zweite Besuch direkt sitzt.
    """
    if request.args.get("reset"):
        antwort = redirect(url_for("schedule.my_schedule"))
        antwort.delete_cookie(MEIN_SPIELER_COOKIE)
        return antwort

    player_id = request.args.get("player_id", type=int)

    # Alte Links und der Zugriff aus der Kategorie heraus nutzen team_id – der erste
    # Spieler des Teams steht stellvertretend für die Paarung.
    if not player_id:
        team_id = request.args.get("team_id", type=int)
        if team_id:
            team = db.session.get(Team, team_id)
            player_id = team.player1_id if team else None

    gemerkt = None
    if not player_id:
        gemerkt = _spieler_aus_cookie()
        player_id = gemerkt.id if gemerkt else None

    spieler = gemerkt or (_spieler_im_team(player_id) if player_id else None)
    partien = _meine_partien(spieler.id) if spieler else []
    naechstes = naechstes_spiel(partien)
    danach = sorted((p for p in partien if not p["is_completed"]
                     and {**p, "jetzt_dran": (naechstes or {}).get("jetzt_dran")} != naechstes),
                    key=lambda p: p["start_time"] or datetime.max)
    gespielt = sorted((p for p in partien if p["is_completed"]),
                      key=lambda p: p["start_time"] or datetime.min, reverse=True)

    aussichten = [{"kategorie": t.division.name, **aussicht}
                  for t in (_teams_von(spieler.id) if spieler else [])
                  if (aussicht := weiterkommen.ausblick(t))]

    antwort = make_response(render_template(
        "my_schedule.html",
        aussichten=aussichten,
        alle_spieler=_spieler_auswahl(),
        spieler=spieler,
        sel_id=player_id,
        matches_info=partien,
        naechstes=naechstes,
        danach=danach,
        gespielt=gespielt,
        zurueckgezogen=[(t.division.name, texte.team_display_name(t, t.division))
                        for t in (_teams_von(spieler.id) if spieler else []) if t.zurueckgezogen_am],
        teams=list({(p["kategorie"], p["my_team"]): p for p in partien
                    if p["my_team"] != spieler.name}.values()),
        jetzt=datetime.now(),
        gemerkt=bool(gemerkt),
    ))
    if spieler:
        antwort.set_cookie(
            MEIN_SPIELER_COOKIE, str(spieler.id),
            max_age=MEIN_SPIELER_TAGE * 24 * 3600, httponly=True, samesite="Lax",
            secure=bool(current_app.config.get("SESSION_COOKIE_SECURE")),
        )
    elif request.cookies.get(MEIN_SPIELER_COOKIE):
        antwort.delete_cookie(MEIN_SPIELER_COOKIE)  # zeigt auf niemanden mehr
    return antwort


def _ics_text(wert):
    """Kommas, Semikolons und Umbrüche müssen im iCalendar-Format maskiert sein."""
    return (str(wert).replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


@schedule_bp.route("/mein-spielplan.ics", methods=["GET"])
@oeffentlich
def my_schedule_ics():
    """Die eigenen Spiele als Kalenderdatei – ein Termin je Partie mit Anspielzeit.

    Ohne Zeitzone (schwebende Zeit): das Turnier findet an einem Ort statt, und eine
    schwebende Zeit zeigt auf jedem Gerät die Uhrzeit, die auch auf dem Plan steht.
    """
    player_id = request.args.get("player_id", type=int)
    spieler = _spieler_im_team(player_id) if player_id else _spieler_aus_cookie()
    if not spieler:
        return redirect(url_for("schedule.my_schedule"))

    # Änderungen kommen im Kalender nicht an, deshalb steht dort nur ein verbindlicher Platz.
    sicht = plaetze.fuer_besucher()
    kalender = einstellungen.turniername()
    zeilen = ["BEGIN:VCALENDAR", "VERSION:2.0",
              "PRODID:-//Tennis Turnier Planer//DE", "CALSCALE:GREGORIAN",
              f"X-WR-CALNAME:{_ics_text(kalender)}"]

    for nr, p in enumerate(_meine_partien(spieler.id)):
        if not p["start_time"]:
            continue  # ohne Termin gibt es nichts einzutragen
        beginn = p["start_time"]
        ende = beginn + timedelta(hours=1)  # Richtwert; Tennis kennt keine feste Dauer
        zeilen += [
            "BEGIN:VEVENT",
            f"UID:spiel-{nr}-{spieler.id}@tennis-turnier",
            f"DTSTART:{beginn:%Y%m%dT%H%M%S}",
            f"DTEND:{ende:%Y%m%dT%H%M%S}",
            f"SUMMARY:{_ics_text(p['my_team'])} - {_ics_text(p['opponent'])}",
            f"DESCRIPTION:{_ics_text(p['kategorie'])} - {_ics_text(p['label'])}"
            + (_ics_text(". Die Uhrzeit ist ungefähr.") if sicht.ca else ""),
        ]
        if p["court"] and sicht.stufe == "immer":
            zeilen.append(f"LOCATION:{_ics_text(p['court'])}")
        zeilen.append("END:VEVENT")

    zeilen.append("END:VCALENDAR")
    antwort = make_response("\r\n".join(zeilen) + "\r\n")
    antwort.headers["Content-Type"] = "text/calendar; charset=utf-8"
    antwort.headers["Content-Disposition"] = 'attachment; filename="mein-spielplan.ics"'
    return antwort


# --- Anzeigetafel (öffentliche Anzeige, kein Login nötig) ---
@schedule_bp.route("/anzeigetafel")
@braucht("anzeigetafel", "Die Anzeigetafel legt die Turnierleitung auf. "
         "Deine Spiele stehen unter „Mein Spielplan“.", "schedule.my_schedule")
def anzeigetafel():
    """Die Diashow für Beamer oder Fernseher in der Halle – alle Kategorien.

    Bewusst hinter dem Login: die Tafel gehört auf den großen Schirm und wird von der
    Turnierleitung einmal aufgelegt. Teilnehmer finden dieselben Ergebnisse auf
    Startseite, Tabelle und "Mein Spielplan" – dort in einer Form, die auf ein Handy
    passt. Der QR-Code auf der Tafel führt genau dorthin.
    """
    daten = tafel.tagesdaten()
    return render_template(
        "anzeigetafel.html",
        stand=tafel.stand(daten),
        auslosungen=live_auslosungen(),
        folien=tafel.folien(daten, rund=max(0, request.args.get("rund", 0, type=int))),
        host=request.host,
        # Der Weg vom Fernseher aufs Handy: abscannen statt abtippen.
        qr_svg=gestaltung.qr_svg(url_for("schedule.my_schedule", _external=True), groesse=150),
    )
