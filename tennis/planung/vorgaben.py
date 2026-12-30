"""Vorgaben und Zeitfenster der Planung, aus Konfiguration und Formularen."""
from datetime import datetime, time, timedelta

from tennis.anzeige.texte import zeitpunkt
from tennis.einstellungen import einstellung, einstellung_datum, spielzeiten
from tennis.models import Division

#: Turnierweite Vorgaben für die Zeitplanung, konfigurierbar unter /config.
#: Sie belegen alle Planungsformulare vor (Gruppenphase wie KO) und sind die
#: Parameterquelle für Läufe ohne Formular – etwa den Ablaufplan-Export.
PLANUNG_DEFAULTS = {
    "tournament_courts": "",
    "tournament_match_duration": "60",
    "tournament_ko_pause": "15",
    #: Letzter Tag der Gruppenphase. Leer = keine Grenze (alles bis Turnierende).
    "tournament_group_phase_end": "",
}


def get_planungs_defaults():
    """Die Zeitplan-Vorgaben aus der Konfiguration, mit Fallback auf PLANUNG_DEFAULTS."""
    return {key: einstellung(key) or default for key, default in PLANUNG_DEFAULTS.items()}


def parse_courts(text):
    """"Platz 1, Platz 2" -> ["Platz 1", "Platz 2"]; Leeres und Doppeltes fällt weg."""
    plaetze = {}
    for name in (text or "").split(","):
        name = " ".join(name.split())
        if name:
            plaetze.setdefault(name.casefold(), name)
    return list(plaetze.values())


KEINE_PLAETZE = ("Es sind noch keine Plätze eingetragen. Bitte zuerst in der Konfiguration "
                 "Anzahl und Namen der Plätze hinterlegen.")


def turnier_plaetze():
    """Die Plätze des Turniers. Einzige Quelle ist die Konfiguration."""
    return parse_courts(get_planungs_defaults()["tournament_courts"])


def get_planungs_parameter():
    """(courts, duration_min, pause_min) aus der Konfiguration, für Läufe ohne Formular."""
    werte = get_planungs_defaults()

    def _int(key):
        try:
            return int(werte[key])
        except (TypeError, ValueError):
            return int(PLANUNG_DEFAULTS[key])

    return parse_courts(werte["tournament_courts"]), _int("tournament_match_duration"), _int("tournament_ko_pause")


def get_tournament_ende():
    """Letzter Turniertag als date, oder None wenn keiner konfiguriert ist.

    get_tournament_day_window() fällt für *jeden* Tag auf die Standard-Spielzeiten
    zurück, kennt also keine Obergrenze. Ohne diese Bremse hat die Planung Spiele
    still hinter das Turnierende gelegt, statt sie als unplanbar zu melden.
    """
    return einstellung_datum("tournament_end_date")


def get_gruppenphase_ende():
    """Letzter Tag der Gruppenphase als date, oder None wenn keiner konfiguriert ist."""
    return einstellung_datum("tournament_group_phase_end")


def _tagesende(tag):
    fenster = get_tournament_day_window(datetime.combine(tag, datetime.min.time()))
    return fenster[1] if fenster else datetime.combine(tag, time(23, 59))


def _planungs_deadline(start_dt, max_days, bis_tag=None):
    """Späteste Zeit, bis zu der geplant werden darf – Turnierende inklusive."""
    deadline = start_dt + timedelta(days=max_days)
    grenzen = [tag for tag in (bis_tag, get_tournament_ende()) if tag is not None]
    for tag in grenzen:
        # Beginnt die Planung erst nach der Grenze, ist nichts planbar.
        deadline = min(deadline, _tagesende(tag))
    return deadline


def get_tournament_day_window(match_dt):
    """Gibt (window_start, window_end) als datetime zurück oder None, wenn kein Fenster konfiguriert."""
    tag = match_dt.date()
    zeiten = spielzeiten()
    for eintrag in zeiten["tournament_day_times"]:
        if eintrag.get("date") == tag.isoformat():
            try:
                fenster = zeitpunkt(tag, eintrag.get("start")), zeitpunkt(tag, eintrag.get("end"))
            except ValueError:
                break
            if all(fenster):
                return fenster
    # Ohne gespeicherte Standardzeiten gibt es bewusst kein Fenster, auch keine Vorgabe.
    try:
        fenster = (zeitpunkt(tag, einstellung("tournament_daily_start_time")),
                   zeitpunkt(tag, einstellung("tournament_daily_end_time")))
    except ValueError:
        return None
    return fenster if all(fenster) else None


def zeitplan_formular(form, vorsilbe=""):
    """(beginn, dauer, plätze) aus einem Planungsformular; ValueError mit Meldung, wenn etwas fehlt.

    Die Plätze kommen immer aus der Konfiguration.
    """
    dauer = form.get(f"{vorsilbe}duration", type=int)
    try:
        beginn = zeitpunkt(form.get(f"{vorsilbe}start_date"), form.get(f"{vorsilbe}start_time"))
    except ValueError:
        raise ValueError("Ungültiges Datum/Zeit-Format.")
    if beginn is None or not dauer or dauer < 1:
        raise ValueError("Bitte Datum, Uhrzeit und Spieldauer angeben.")
    if dauer > 24 * 60:
        raise ValueError("Die Spieldauer darf höchstens 1440 Minuten betragen.")
    plaetze = turnier_plaetze()
    if not plaetze:
        raise ValueError(KEINE_PLAETZE)
    return beginn, dauer, plaetze


def _im_zeitfenster(zeit, duration_min, max_tage=30):
    """Rückt `zeit` in das konfigurierte Turnier-Zeitfenster, falls eines definiert ist.

    Ohne das landeten Reservierungen mitten in der Nacht, sobald die Spiele eines Tages
    nicht mehr in das Tagesfenster passen. Ist kein Fenster konfiguriert, bleibt `zeit`
    unverändert.

    Gibt None zurück, wenn dabei das Turnierende überschritten würde – der Aufrufer
    meldet das dann als "passt nicht mehr ins Turnier", statt still weiterzulaufen.
    """
    dur = timedelta(minutes=duration_min)
    ende = get_tournament_ende()
    for _ in range(max_tage):
        if ende is not None and zeit.date() > ende:
            return None
        fenster = get_tournament_day_window(zeit)
        if not fenster:
            return zeit
        fenster_start, fenster_ende = fenster
        if zeit < fenster_start:
            zeit = fenster_start
            continue
        if zeit + dur > fenster_ende:
            naechster_tag = zeit.date() + timedelta(days=1)
            zeit = datetime.combine(naechster_tag, fenster_start.time())
            continue
        return zeit
    return zeit


def get_finale_zeiten():
    """{division_id: datetime} der konfigurierten Finaltermine; Kategorien ohne bleiben weg."""
    return {
        d.id: d.finale_start
        for d in Division.query.filter(Division.finale_start.isnot(None)).all()
    }
