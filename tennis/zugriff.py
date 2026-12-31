from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, current_app, flash, redirect, request, url_for
from flask_login import current_user

from tennis.einstellungen import einstellung_datum
from tennis.extensions import db, login_manager
from tennis.models import FreizeitMatch, Match, SwissMatch

#: Alles, was ein Konto dürfen kann. Routen, Menü und Knöpfe fragen dasselbe Recht ab.
RECHTE = {
    "anmeldungen": "Anmeldungen bis zur Meldefrist aufnehmen und ändern",
    "anmeldungen_pruefen": "Anmeldungen als gesehen markieren, auch nach der Meldefrist ändern",
    "teilnehmer": "Spieler, Teams, Gruppen und Verfügbarkeiten",
    "kategorien": "Kategorien anlegen, ändern und löschen",
    "spielplan": "Auslosung, Spielpläne, Termine und Freizeitmodus",
    "ergebnisse": "Ergebnisse eintragen und korrigieren",
    "plaetze": "Spiele aufrufen und Plätze vergeben",
    "export": "Listen, Aushänge und Gebühren",
    "anzeigetafel": "Anzeigetafel zeigen",
    "durchsage": "Durchsagen an alle machen und beenden",
    "aenderungen": "Änderungsprotokoll sehen und Änderungen zurücknehmen",
    "ruhmeshalle": "Sieger früherer Turniere sehen",
    "konfiguration": "Einstellungen und Hinweise zum Server",
    "turniere": "Turniere, Archiv und Löschfrist",
    "konten": "Konten anlegen, ändern und sperren",
    "handbuch": "Handbuch der Turnierleitung lesen",
    "namen_immer": "Namen und Spiele auch außerhalb des Turnierzeitraums sehen",
    "plaetze_immer": "Plätze auch sehen, wenn sie für Besucher ausgeblendet sind",
}


@dataclass(frozen=True)
class Rolle:
    name: str
    beschreibung: str
    rechte: frozenset
    startseite: str = "main.index"
    #: So lange bleibt das Gerät immer angemeldet; None überlässt es dem Häkchen beim Login.
    angemeldet_bleiben: timedelta | None = None


ROLLEN = {
    "admin": Rolle("Admin", "darf alles, auch Konten, Konfiguration und Turniere verwalten.", frozenset(RECHTE)),
    "turnierleitung": Rolle("Turnierleitung", "führt das Turnier durch: Kategorien, Teilnehmer, Spielpläne, "
                            "Ergebnisse, Plätze und Export.",
                            frozenset(RECHTE) - {"konten", "konfiguration", "turniere"}),
    # Das eigene Handy der Helfer: angemeldet über das Turnierwochenende, danach nicht mehr.
    "spielbetrieb": Rolle("Spielbetrieb", "trägt Ergebnisse ein und ruft Spiele auf.",
                          frozenset({"ergebnisse", "plaetze", "handbuch", "namen_immer", "plaetze_immer"}),
                          startseite="platzvergabe.plaetze", angemeldet_bleiben=timedelta(days=3)),
    # Das Gerät des Vorsitzenden soll angemeldet bleiben; ein neues Passwort meldet es ab.
    "anmeldung": Rolle("Anmeldung", "nimmt Anmeldungen auf und ändert sie bis zur Meldefrist.",
                       frozenset({"anmeldungen", "handbuch", "namen_immer", "plaetze_immer"}),
                       startseite="anmeldungen.liste", angemeldet_bleiben=timedelta(days=365)),
    # Der Rechner am Beamer soll einen Neustart während des Turniers überstehen.
    "anzeige": Rolle("Anzeige", "zeigt die Anzeigetafel am Beamer und kann nichts ändern.",
                     frozenset({"anzeigetafel", "handbuch"}),
                     startseite="schedule.anzeigetafel", angemeldet_bleiben=timedelta(days=30)),
}

#: Öffentliche Seiten mit Namen. Die Startseite fehlt hier, sie zeigt vorab eine eigene Fassung.
SEITEN_MIT_NAMEN = {
    "main.startseite_heute", "groups.groups", "ko.ko_view", "swiss.swiss",
    "schedule.schedule", "schedule.schedule_board", "schedule.standings",
    "schedule.my_schedule", "schedule.my_schedule_ics",
    "export_images.division_png", "export_images.division_txt",
}

VORLAUF = timedelta(days=1)
NACHLAUF = timedelta(weeks=2)


def _spieltag(auswahl):
    """Der erste (`min`) oder letzte (`max`) Tag, an dem ein Spiel angesetzt ist."""
    sql = getattr(db.func, auswahl.__name__)
    zeiten = [z for z in (db.session.query(sql(m.start_time)).scalar()
                          for m in (Match, SwissMatch, FreizeitMatch)) if z]
    return auswahl(zeiten).date() if zeiten else None


def namen_zeitraum():
    """Erster und letzter Tag, an dem Besucher Namen sehen; None, solange kein Termin feststeht.

    Fehlt der Turnierbeginn, zählt das früheste Spiel – sonst bliebe der Plan während
    des Turniers verborgen, nur weil jemand das Feld vergessen hat. Ein Turnierende vor
    dem Beginn stammt vom Vorjahr und zählt nicht, dann gilt das letzte Spiel.
    """
    beginn = einstellung_datum("tournament_start_date") or _spieltag(min)
    if beginn is None:
        return None
    ende = einstellung_datum("tournament_end_date")
    if ende is None or ende < beginn:
        ende = max(beginn, _spieltag(max) or beginn)
    return beginn - VORLAUF, ende + NACHLAUF


def namen_verborgen():
    """Ob Besucher ohne Login keine Namen, Teams und Spiele sehen dürfen."""
    zeitraum = namen_zeitraum()
    return zeitraum is None or not zeitraum[0] <= datetime.now().date() <= zeitraum[1]


def namen_wieder_verborgen():
    """Ob das Turnier so lange vorbei ist, dass Besucher keine Namen mehr sehen."""
    zeitraum = namen_zeitraum()
    return zeitraum is not None and datetime.now().date() > zeitraum[1]


def rolle_von(konto):
    """Die Rolle des Kontos; None für Besucher und unbekannte Rollen, die damit nichts dürfen."""
    return ROLLEN.get(konto.rolle) if getattr(konto, "is_authenticated", False) else None


def darf(recht):
    """Ob das angemeldete Konto das Recht hat. Auch in Vorlagen verfügbar."""
    if recht not in RECHTE:
        raise ValueError(f"Unbekanntes Recht: {recht}")
    rolle = rolle_von(current_user)
    return rolle is not None and recht in rolle.rechte


def oeffentlich(view):
    """Route ohne Login. Prüft sie einzelne Aktionen selbst, dann mit `darf()`."""
    view.zugriff = None
    return view


def braucht(recht, meldung="Dafür fehlt diesem Zugang die Berechtigung.", ziel="main.index", kategorie="warning"):
    """Route nur mit diesem Recht. Abgemeldete kommen zum Login, alle anderen mit `meldung` nach `ziel`."""
    if recht not in RECHTE:
        raise ValueError(f"Unbekanntes Recht: {recht}")

    def decorator(view):
        @wraps(view)
        def geschuetzt(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if not darf(recht):
                flash(meldung, kategorie)
                return redirect(url_for(ziel))
            return view(*args, **kwargs)
        geschuetzt.zugriff = recht
        return geschuetzt
    return decorator


def sperre_ohne_angabe():
    """Vor jeder Anfrage: Eine Route ohne `@braucht` oder `@oeffentlich` bleibt zu."""
    view = current_app.view_functions.get(request.endpoint)
    if view and request.endpoint != "static" and not hasattr(view, "zugriff"):
        abort(403)
