from datetime import datetime

from flask import Blueprint, render_template
from sqlalchemy import or_

from tennis import kennzahlen as kennzahlen_modul, zugriff
from tennis.anzeige import texte, uebersicht
from tennis.wertung import phasen, tabellen
from tennis.division_utils import get_divisions
from tennis.extensions import db
from tennis.models import (Division, FreizeitMatch, Match, Participation, Player,
                    SwissMatch, Team)
from tennis.einstellungen import modus_aktiv
from tennis.routes.schedule import _meine_partien, _spieler_aus_cookie, naechstes_spiel

main_bp = Blueprint("main", __name__)


def _turnier_status(heute_daten, jetzt):
    """Die Statuszeile: welcher Spieltag, wie weit ist das Turnier.

    Bevorzugt werden die konfigurierten Turniergrenzen; ohne sie ergibt sich der
    Rahmen aus den Spieltagen, die im Plan stehen.
    """
    spieltage = heute_daten["spieltage"]
    gesamt = sum(t["gesamt"] for t in spieltage)
    gespielt = sum(t["gespielt"] for t in spieltage)

    tag_nummer = tag_gesamt = None
    if spieltage and heute_daten["anzeigetag"]:
        datumsliste = [t["datum"] for t in spieltage]
        tag_gesamt = len(datumsliste)
        if heute_daten["anzeigetag"] in datumsliste:
            tag_nummer = datumsliste.index(heute_daten["anzeigetag"]) + 1

    return {
        "tag_label": texte.tag_label(heute_daten["anzeigetag"]) if heute_daten["anzeigetag"] else None,
        "ist_heute": heute_daten["ist_heute"],
        "tag_nummer": tag_nummer,
        "tag_gesamt": tag_gesamt,
        "gespielt": gespielt,
        "gesamt": gesamt,
        "prozent": round(gespielt / gesamt * 100) if gesamt else 0,
    }


def _heute_kontext(jetzt=None):
    """Der Kontext des Live-Blocks – von der Startseite und der Partial-Route genutzt."""
    daten = uebersicht.heute_uebersicht(jetzt=jetzt, ticker_limit=5)
    return {
        "heute": daten,
        "status": _turnier_status(daten, daten["jetzt"]),
    }


@main_bp.route("/startseite/heute")
@zugriff.oeffentlich
def startseite_heute():
    """Nur der Live-Block, für die Selbstaktualisierung der Startseite.

    Eigene Route statt eines vollen Seiten-Reloads: die Startseite tauscht alle
    60 Sekunden nur diesen Ausschnitt aus, ohne dass die Seite springt.
    """
    return render_template("_startseite_heute.html", **_heute_kontext())


def vorab_seite():
    """Was Besucher ohne Login sehen, solange die Namen nicht öffentlich sind."""
    return render_template("vorab.html", zeitraum=zugriff.namen_zeitraum(),
                           vorbei=zugriff.namen_wieder_verborgen(),
                           termine=kennzahlen_modul.termine(),
                           kategorien=get_divisions(include_admin=False))


@main_bp.route("/")
@zugriff.oeffentlich
def index():
    """Die Startseite: was heute läuft, wann ich spiele, wie es steht.

    Bewusst kein Dashboard mehr. Wer ohne Login herkommt, will „Was ist jetzt los?"
    beantwortet bekommen – Zähler über Spieler und Teams beantworten das nicht.
    """
    verborgen = zugriff.namen_verborgen()
    if verborgen and not zugriff.darf("namen_immer"):
        return vorab_seite()

    jetzt = datetime.now()
    ko_enabled = modus_aktiv("ko_enabled")
    roundrobin_enabled = modus_aktiv("roundrobin_enabled")
    swiss_enabled = modus_aktiv("swiss_enabled")
    freizeit_enabled = modus_aktiv("freizeit_enabled")

    # --- Mein nächstes Spiel (nur wenn der Browser einen Namen gemerkt hat) ---
    spieler = _spieler_aus_cookie()
    mein_naechstes = naechstes_spiel(_meine_partien(spieler.id), jetzt) if spieler else None

    # --- Kategorien: Fortschritt und Top 3 ---
    divisions_data = []
    spieler_je = _anzahl_je_kategorie(Participation.division_id, Participation.status == "active")
    teams_je = _anzahl_je_kategorie(Team.division_id)
    swiss_je = _anzahl_je_kategorie(SwissMatch.division_id)
    gruppenspiele = {}
    for m in Match.query.filter(phasen.gruppenphase_filter()):
        gruppenspiele.setdefault(m.division_id, []).append(m)
    for div in get_divisions(include_admin=False):
        players_count = spieler_je.get(div.id, 0)
        rr_matches = gruppenspiele.get(div.id, [])
        rr_total_div = len(rr_matches)
        rr_completed_div = sum(1 for m in rr_matches if m.is_completed)
        swiss_total_div = swiss_je.get(div.id, 0)

        # Ziel für den Wechsel: das Format, das diese Kategorie tatsächlich nutzt
        # (anhand vorhandener Spiele), sonst Fallback auf die aktivierten Modi.
        if rr_total_div > 0:
            switch_endpoint = "schedule.schedule_board"
        elif swiss_total_div > 0:
            switch_endpoint = "swiss.swiss"
        elif roundrobin_enabled:
            switch_endpoint = "schedule.schedule_board"
        elif swiss_enabled:
            switch_endpoint = "swiss.swiss"
        elif ko_enabled:
            switch_endpoint = "ko.ko_view"
        elif freizeit_enabled:
            switch_endpoint = "freizeit.freizeit"
        else:
            switch_endpoint = "schedule.schedule_board"

        divisions_data.append({
            "id": div.id,
            "name": div.name,
            "color": div.color or "#26c6da",
            "discipline": div.discipline or "",
            "age_class": div.age_class or "",
            "players": players_count,
            "teams": teams_je.get(div.id, 0),
            "rr_total": rr_total_div,
            "rr_completed": rr_completed_div,
            "switch_endpoint": switch_endpoint,
            "top3": _top3(div, rr_total_div, swiss_total_div),
        })

    seen_disciplines: list[str] = []
    groups_map: dict[str, list] = {}
    for d in divisions_data:
        key = d["discipline"] or "Sonstige"
        if key not in groups_map:
            groups_map[key] = []
            seen_disciplines.append(key)
        groups_map[key].append(d)
    discipline_groups = [{"discipline": disc, "divisions": groups_map[disc]}
                         for disc in seen_disciplines]

    return render_template(
        "index.html",
        discipline_groups=discipline_groups,
        verborgen=verborgen,
        zeitraum=zugriff.namen_zeitraum(),
        vorbei=zugriff.namen_wieder_verborgen(),
        mein_spieler=spieler,
        mein_naechstes=mein_naechstes,
        alle_spieler=_spieler_fuer_auswahl(),
        zahlen=kennzahlen_modul.kennzahlen(jetzt),
        termine=kennzahlen_modul.termine(jetzt),
        **_heute_kontext(jetzt),
    )


def _anzahl_je_kategorie(spalte, *bedingungen):
    """{Kategorie: Anzahl Zeilen} mit einer Abfrage statt einer je Kategorie."""
    return dict(db.session.query(spalte, db.func.count()).filter(*bedingungen).group_by(spalte).all())


def _spieler_fuer_auswahl():
    """Spieler, die in einem Team stehen – für das „Wie heißt du?"-Feld."""
    return Player.query.filter(
        or_(Player.id.in_(db.session.query(Team.player1_id)),
            Player.id.in_(db.session.query(Team.player2_id)),
            Player.id.in_(db.session.query(Team.player3_id)))
    ).order_by(Player.last_name, Player.first_name).all()


def _top3(div, rr_total_div, swiss_total_div):
    """Die ersten drei einer Kategorie – je nach tatsächlich genutztem Modus.

    Ohne die Fallunterscheidung zeigte die Kachel für Swiss-Kategorien immer 0 Punkte,
    weil `compute_standings` nur Gruppenspiele auswertet.
    """
    try:
        if rr_total_div > 0:
            standings = tabellen.compute_standings(div.id)
            return [{"rank": i + 1, "name": row.anzeigename, "points": row.points}
                    for i, row in enumerate(standings[:3])]
        if swiss_total_div > 0:
            return [{"rank": z["rank"], "name": z["anzeigename"], "points": z["points"]}
                    for z in tabellen.swiss_tabelle(div.id)[:3]]
    except Exception:
        pass
    return []


@main_bp.route("/datenschutz")
@zugriff.oeffentlich
def datenschutz():
    return render_template("datenschutz.html")


@main_bp.route("/impressum")
@zugriff.oeffentlich
def impressum():
    return render_template("impressum.html")
