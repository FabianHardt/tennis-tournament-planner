"""Zugriff auf die Einstellungen aus /config. Einzige Stelle, die `Setting` dafür liest."""
import json
from datetime import datetime, timedelta

from flask import has_request_context, request
from sqlalchemy import event

from tennis.extensions import db
from tennis.models import Setting, angesehenes_archiv

#: Schalter ohne gespeicherten Wert gelten als an – bis auf diese.
STANDARD_AUS = {"freizeit_enabled", "self_registration_enabled", "ruhmeshalle_enabled", "nuliga_enabled"}


_MERKER = "tennis.einstellungen"


def _geladene():
    """Alle Einstellungen des angesehenen Turniers, je Anfrage einmal geladen; None ohne Anfrage."""
    if not has_request_context():
        return None
    # Nicht in `g`: das überlebt in Tests mehrere Anfragen, weil die conftest einen App-Context offen hält.
    je_turnier = request.environ.setdefault(_MERKER, {})
    archiv = angesehenes_archiv()
    nummer = archiv.id if archiv else None
    if nummer not in je_turnier:
        je_turnier[nummer] = {s.key: s.value for s in Setting.query}
    return je_turnier[nummer]


def _vergiss(*_):
    if has_request_context():
        request.environ.pop(_MERKER, None)


@event.listens_for(db.session, "after_flush")
def _vergiss_nach_aenderung(sitzung, _kontext):
    if any(isinstance(o, Setting) for o in (*sitzung.new, *sitzung.dirty, *sitzung.deleted)):
        _vergiss()


@event.listens_for(db.session, "do_orm_execute")
def _vergiss_nach_sammelaenderung(abfrage):
    if (abfrage.is_update or abfrage.is_delete) and abfrage.bind_mapper and abfrage.bind_mapper.class_ is Setting:
        _vergiss()


event.listen(db.session, "after_rollback", _vergiss)


def einstellung(key, default=""):
    geladene = _geladene()
    if geladene is not None:
        return geladene.get(key, default)
    s = Setting.query.filter_by(key=key).first()
    return s.value if s else default


def setze_einstellung(key, value):
    """Wert setzen; den Commit macht der Aufrufer."""
    s = Setting.query.filter_by(key=key).first()
    if s:
        s.value = value
    else:
        db.session.add(Setting(key=key, value=value))
    # Gilt sofort, auch wenn bis zum nächsten Lesen nichts gespeichert wird.
    _vergiss()


def modus_aktiv(key):
    return einstellung(key, "false" if key in STANDARD_AUS else "true") == "true"


#: Ab wann Teilnehmer einen Platz sehen. Die Turnierleitung sieht immer alle.
PLAETZE_STUFEN = ("immer", "aufruf", "nie")


def plaetze_stufe():
    wert = einstellung("court_visibility")
    return wert if wert in PLAETZE_STUFEN else "aufruf"


def einstellung_zahl(key, default=0):
    try:
        return int(einstellung(key, default))
    except (TypeError, ValueError):
        return default


def einstellung_datum(key):
    """Datum oder None, wenn nichts (Gültiges) eingetragen ist."""
    try:
        return datetime.strptime(einstellung(key), "%Y-%m-%d").date()
    except ValueError:
        return None


def anmeldefrist():
    """Ende der Anmeldung oder None, wenn nichts (Gültiges) eingetragen ist."""
    try:
        return datetime.strptime(einstellung("registration_deadline"), "%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def meldefrist_abgelaufen():
    """Das Fristende, wenn es vorbei ist, sonst None. Gilt für alle Anmeldewege."""
    frist = anmeldefrist()
    return frist if frist and datetime.now() > frist else None


def anmeldephase():
    """Ob noch Anmeldungen kommen: bis zur Frist, ohne Frist bis zum ersten Turniertag."""
    if anmeldefrist():
        return not meldefrist_abgelaufen()
    beginn = einstellung_datum("tournament_start_date")
    return beginn is None or datetime.now().date() < beginn


def turnierjahr():
    beginn = einstellung_datum("tournament_start_date")
    return (beginn or datetime.now()).year


def turniertage():
    """Alle Tage vom Turnierbeginn bis zum Turnierende, leer ohne gültigen Zeitraum."""
    beginn, ende = einstellung_datum("tournament_start_date"), einstellung_datum("tournament_end_date")
    if not beginn or (ende and not 0 <= (ende - beginn).days <= 60):
        return []
    return [beginn + timedelta(days=n) for n in range(((ende or beginn) - beginn).days + 1)]


def registrierung_gesperrt():
    """Grund, warum sich gerade niemand selbst anmelden kann, sonst None."""
    if not modus_aktiv("self_registration_enabled"):
        return "Die Selbst-Registrierung ist derzeit deaktiviert."
    frist = meldefrist_abgelaufen()
    if frist:
        return f"Die Anmeldefrist ist am {frist:%d.%m.%Y um %H:%M} Uhr abgelaufen."
    return None


def turniername():
    return einstellung("tournament_name") or "Tennis Turnier"


def spielzeiten():
    """Turnierzeitraum und Spielzeiten, so wie die Planungsformulare sie brauchen."""
    try:
        tage = json.loads(einstellung("tournament_day_times") or "[]") or []
    except ValueError:
        tage = []
    return {
        "tournament_start_date": einstellung("tournament_start_date"),
        "tournament_end_date": einstellung("tournament_end_date"),
        "tournament_daily_start_time": einstellung("tournament_daily_start_time", "09:00"),
        "tournament_daily_end_time": einstellung("tournament_daily_end_time", "18:00"),
        "tournament_day_times": tage,
    }
