"""Export-Bereich: Übersicht sowie Gruppenphase als PNG-Bild und als WhatsApp-Text.

Die Seiten (/export, /export/bilder) sind Admins vorbehalten. Die PNG- und TXT-Routen
bleiben bewusst öffentlich, damit weitergegebene Links bei den Empfängern funktionieren;
Platznummern sind dort nicht enthalten.
"""
import unicodedata
from datetime import datetime

from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template,
                   request, send_file, url_for)

from tennis.anzeige import texte
from tennis.wertung import endstand, phasen, tabellen
from tennis.export.logo import logo_base64, logo_png
from tennis.export.aushang_pdf import render_aushang_pdf
from tennis.division_utils import get_divisions
from tennis.export.export_render import (
    DivisionExport,
    GroupBlock,
    MatchLine,
    StandingLine,
    format_when,
    render_division_image,
    render_division_text,
)
from tennis.extensions import db, limiter
from tennis.models import Division, Group, KoSlot, Match, Team
from tennis.einstellungen import turniername, turniertage
from tennis.zugriff import braucht, oeffentlich
from tennis.export.siegerehrung_pdf import render_siegerehrung_pdf
from tennis.export.urkunden_pdf import Urkunde, render_urkunden_pdf

export_bp = Blueprint("export_images", __name__, url_prefix="/export")


def _slug(text):
    normalized = unicodedata.normalize("NFKD", text or "")
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    out = "".join(c if c.isalnum() else "-" for c in ascii_text)
    return "-".join(part for part in out.split("-") if part) or "export"


#: Erlaubte Werte für ?teil= — Default bleibt "gruppen", damit geteilte Links gleich bleiben.
TEILE = {
    "gruppen": "Gruppenphase",
    "ko": "KO-Phase",
    "alles": "Gruppen & KO",
}


#: Anzeigenamen kommen aus utils, damit Ablaufplan und Export dieselben verwenden.
_KO_RUNDE_ANZEIGE = phasen.KO_ANZEIGE_NAMEN


def _ko_runde_name(match):
    """Überschrift der KO-Runde, unter der ein Spiel einsortiert wird."""
    from tennis.routes.ko import KO_ROUND_NO

    if match.round_no in _KO_RUNDE_ANZEIGE:
        return _KO_RUNDE_ANZEIGE[match.round_no]
    nach_nummer = {no: name for name, no in KO_ROUND_NO.items()}
    return nach_nummer.get(match.round_no) or match.round_label or f"Runde {match.round_no}"


def _ko_block(division, datum=None):
    """Die komplette KO-Phase einer Kategorie als ein Block, nach Runde gegliedert.

    Enthält drei Sorten Einträge, die zusammen erst den ganzen Plan ergeben:
    die echten KO-Spiele, die Trostrunden (`is_ko=False`, aber Teil der KO-Phase – sie
    entstehen erst mit dem Tableau) und die reservierten Termine, deren Paarung noch von
    Ergebnissen abhängt und die deshalb mit ihrem Platzhalter erscheinen.

    Die Runden stehen in der Reihenfolge ihres frühesten Termins – sonst landete etwa
    "Platz5-HF1" (round_no 106) hinter "Spiel um Platz 5" (104), obwohl es davor gespielt
    wird. Ohne Termine bleibt die Rundennummer als Reihenfolge.
    """
    from tennis.routes.schedule import _format_score

    matches = (
        Match.query
        .filter(
            Match.division_id == division.id,
            db.or_(Match.is_ko.is_(True),
                   Match.round_no >= phasen.NACH_GRUPPENPHASE_AB),
        )
        .order_by(Match.start_time.is_(None), Match.start_time, Match.round_no, Match.id)
        .all()
    )
    slots = (
        KoSlot.query
        .filter(KoSlot.division_id == division.id)
        .order_by(KoSlot.start_time.is_(None), KoSlot.start_time, KoSlot.round_no, KoSlot.id)
        .all()
    )
    if datum is not None:
        matches = [m for m in matches if m.start_time and m.start_time.date() == datum]
        slots = [s for s in slots if s.start_time and s.start_time.date() == datum]
    if not matches and not slots:
        return None

    runden = {}
    for match in matches:
        runden.setdefault(_ko_runde_name(match), []).append((
            match.start_time, match.round_no,
            texte.team_display_name(match.team1, division),
            texte.team_display_name(match.team2, division),
            _format_score(match) or "",
        ))
    for slot in slots:
        runden.setdefault(_KO_RUNDE_ANZEIGE.get(slot.round_no, slot.label), []).append((
            slot.start_time, slot.round_no,
            slot.team1_hint or "?", slot.team2_hint or "?", "",
        ))

    def sortierschluessel(eintrag):
        _name, zeilen = eintrag
        termine = [z[0] for z in zeilen if z[0]]
        return (0, min(termine)) if termine else (1, datetime.max), zeilen[0][1]

    block = GroupBlock(name="KO-Phase")
    for name, zeilen in sorted(runden.items(), key=sortierschluessel):
        for start_time, _rn, team1, team2, score in sorted(
                zeilen, key=lambda z: (z[0] is None, z[0] or datetime.max)):
            block.matches.append(MatchLine(
                round_label=name,
                when=format_when(start_time),
                team1=team1, team2=team2, score=score,
            ))
    return block


def _build_division_export(division, teil="gruppen", datum=None):
    from tennis.routes.schedule import _format_score

    groups = Group.query.filter(Group.division_id == division.id).order_by(Group.id).all()
    standings = tabellen.compute_standings(division_id=division.id)
    position = {row.team_id: i for i, row in enumerate(standings)}
    by_team = {row.team_id: row for row in standings}

    teams = Team.query.filter(Team.division_id == division.id).all()
    teams_by_group = {}
    for team in teams:
        teams_by_group.setdefault(team.group_id, []).append(team)

    matches = (
        Match.query
        .filter(Match.division_id == division.id, phasen.gruppenphase_filter())
        .order_by(Match.round_no, Match.start_time.is_(None), Match.start_time, Match.id)
        .all()
    )
    if datum is not None:
        matches = [m for m in matches if m.start_time and m.start_time.date() == datum]
    matches_by_group = {}
    for match in matches:
        group_id = match.team1.group_id if match.team1 else None
        matches_by_group.setdefault(group_id, []).append(match)

    blocks = []
    if teil == "ko":
        groups = []
    for group in groups:
        team_ids = {t.id for t in teams_by_group.get(group.id, [])}
        rows = sorted(
            (by_team[tid] for tid in team_ids if tid in by_team),
            key=lambda r: position.get(r.team_id, 9999),
        )
        block = GroupBlock(name=group.name)
        for rank, row in enumerate(rows, start=1):
            block.rows.append(StandingLine(
                rank=rank, team=row.anzeigename, played=row.played, wins=row.wins,
                losses=row.losses, points=row.points, games_for=row.sets_for,
                games_against=row.sets_against, diff=row.set_diff,
            ))
        for match in matches_by_group.get(group.id, []):
            label = match.round_label or f"Runde {match.round_no}"
            # "Gruppe A, Runde 1" -> "Runde 1": die Gruppe steht schon in der Überschrift.
            if label.startswith(f"{group.name}, "):
                label = label[len(group.name) + 2:]
            block.matches.append(MatchLine(
                round_label=label,
                when=format_when(match.start_time),
                team1=texte.team_display_name(match.team1, division),
                team2=texte.team_display_name(match.team2, division),
                score=_format_score(match) or "",
            ))
        blocks.append(block)

    if teil in ("ko", "alles"):
        ko = _ko_block(division, datum)
        if ko:
            blocks.append(ko)

    return DivisionExport(
        tournament_name=turniername(),
        division_name=division.name,
        division_color=division.color,
        abschnitt=(TEILE.get(teil, TEILE["gruppen"])
                   + (f" · nur {WOCHENTAGE[datum.weekday()]} {datum:%d.%m.}" if datum else "")),
        groups=blocks,
        generated_at=datetime.now(),
    )


def _get_division(division_id):
    division = db.session.get(Division, division_id)
    if division is None:
        abort(404)
    return division


#: Für die Kopfzeile eines Tagesauszugs.
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _datum():
    """`?datum=JJJJ-MM-TT` einlesen; ohne Angabe (oder unlesbar) bleibt der ganze Plan."""
    wert = (request.args.get("datum") or "").strip()
    if not wert:
        return None
    try:
        return datetime.strptime(wert, "%Y-%m-%d").date()
    except ValueError:
        return None


def _teil():
    """`?teil=` einlesen; unbekannte Werte fallen auf die Gruppenphase zurück."""
    wert = (request.args.get("teil") or "gruppen").strip().lower()
    return wert if wert in TEILE else "gruppen"


#: Wochentage für die Beschriftung des Datumsfilters – die App ist durchgehend deutsch.
_WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def _spieltage():
    """Alle Tage, an denen überhaupt etwas angesetzt ist – für den Datumsfilter.

    Gibt Paare (date, Beschriftung) zurück, z. B. (2026-08-15, "Samstag, 15.08.2026").
    """
    zeiten = db.session.query(Match.start_time).filter(Match.start_time.isnot(None)).distinct()
    tage = sorted({z[0].date() for z in zeiten})
    return [(tag, f"{_WOCHENTAGE[tag.weekday()]}, {tag.strftime('%d.%m.%Y')}") for tag in tage]


@export_bp.route("/division/<int:division_id>.png")
@oeffentlich
@limiter.limit("60 per minute")
def division_png(division_id):
    division = _get_division(division_id)
    cols = request.args.get("cols", type=int)
    teil = _teil()
    datum = _datum()
    png = render_division_image(_build_division_export(division, teil, datum), cols=cols)

    resp = Response(png, mimetype="image/png")
    resp.headers["Content-Disposition"] = (
        f'inline; filename="{_slug(turniername())}-{_slug(division.name)}'
        f'{"" if teil == "gruppen" else "-" + teil}.png"'
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@export_bp.route("/division/<int:division_id>.txt")
@oeffentlich
@limiter.limit("60 per minute")
def division_txt(division_id):
    division = _get_division(division_id)
    text = render_division_text(_build_division_export(division, _teil(), _datum()))

    resp = Response(text, mimetype="text/plain")
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@export_bp.route("/bilder")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def overview():
    divisions = get_divisions()
    datum = _datum()
    texts = {d.id: render_division_text(_build_division_export(d, "gruppen", datum))
             for d in divisions}
    # KO-Text nur, wo es überhaupt KO-Spiele gibt – sonst hätte der Reiter nichts zu zeigen.
    ko_texts = {}
    for d in divisions:
        if _ko_block(d, datum):
            ko_texts[d.id] = render_division_text(_build_division_export(d, "ko", datum))
    return render_template("export_images.html", export_divisions=divisions, texts=texts,
                           ko_texts=ko_texts, spieltage=_spieltage(), datum=datum)


@export_bp.route("/siegerehrung")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def siegerehrung():
    """Endergebnisse je Kategorie – die Vorlage für die Siegerehrung."""
    divisions = get_divisions()
    return render_template(
        "export_siegerehrung.html",
        export_divisions=divisions,
        platzierungen={d.id: endstand.endplatzierungen(d) for d in divisions},
        turnier=turniername(),
        stand=datetime.now(),
    )


@export_bp.route("/siegerehrung.pdf")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def siegerehrung_pdf():
    """Dieselbe Liste als PDF – der Druckdialog sieht auf jedem Gerät anders aus."""
    divisions = get_divisions()
    puffer = render_siegerehrung_pdf(
        divisions,
        {d.id: endstand.endplatzierungen(d) for d in divisions},
        turniername(),
        datetime.now(),
    )
    return send_file(puffer, as_attachment=True, download_name="siegerehrung.pdf",
                     mimetype="application/pdf")


#: Diese Plätze sind bei den Urkunden vorausgewählt.
PODEST = 3


def _urkunden_datum():
    """Der letzte Turniertag, ohne Zeitraum in der Konfiguration heute."""
    tage = turniertage()
    return tage[-1] if tage else datetime.now().date()


@export_bp.route("/urkunden")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def urkunden():
    divisions = get_divisions()
    return render_template(
        "export_urkunden.html",
        export_divisions=divisions,
        platzierungen={d.id: endstand.endplatzierungen(d, mit_verein=False) for d in divisions},
        podest=PODEST,
        mit_logo=bool(logo_base64()),
        turnier=turniername(),
        datum=_urkunden_datum(),
    )


@export_bp.route("/urkunden.pdf")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def urkunden_pdf():
    """`platz` nennt je Urkunde "<Kategorie>-<Platz>", `kategorie` grenzt auf eine ein."""
    gewaehlt = set(request.args.getlist("platz"))
    nur = request.args.get("kategorie", type=int)
    if nur:
        gewaehlt = {wahl for wahl in gewaehlt if wahl.startswith(f"{nur}-")}

    blaetter = []
    for division in get_divisions():
        for eintrag in endstand.endplatzierungen(division):
            wahl = f"{division.id}-{eintrag.platz}"
            if wahl not in gewaehlt or eintrag.vorlaeufig:
                continue
            gewaehlt.remove(wahl)
            spieler = [p.name for p in eintrag.spieler]
            gruppen = [spieler] if request.args.get("je") == "team" else [[name] for name in spieler]
            blaetter += [Urkunde(division.name, eintrag.platz, namen) for namen in gruppen]

    # Übrig bleibt, was sich seit dem Öffnen der Seite geändert hat.
    if gewaehlt or not blaetter:
        flash("Ein ausgewählter Platz steht nicht mehr fest. Bitte neu auswählen." if gewaehlt
              else "Bitte mindestens einen Platz auswählen.", "error")
        return redirect(url_for("export_images.urkunden"))
    return send_file(render_urkunden_pdf(blaetter, turniername(), _urkunden_datum(), logo_png()),
                     as_attachment=True, download_name="urkunden.pdf", mimetype="application/pdf")


@export_bp.route("/aushang.pdf")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def aushang_pdf():
    """Ein Blatt zum Aufhängen: QR-Code zu „Mein Spielplan"."""
    # TLS endet am Proxy; ohne Vorgabe stünde http:// auf dem gedruckten Blatt.
    schema = "https" if current_app.config.get("SESSION_COOKIE_SECURE") else request.scheme
    adresse = url_for("schedule.my_schedule", _external=True, _scheme=schema)
    return send_file(render_aushang_pdf(turniername(), adresse),
                     download_name="aushang.pdf", mimetype="application/pdf")


@export_bp.route("/")
@braucht("export", "Nur die Turnierleitung kann Exporte abrufen.", "main.index")
def index():
    """Einstieg für alle Exporte."""
    return render_template("export.html")
