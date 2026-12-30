"""Viele Spiele auf einmal verschieben: Formular, Vorschau und gemeinsames Speichern."""
from datetime import datetime, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from tennis import turniere
from tennis.anzeige import texte
from tennis.extensions import db
from tennis.models import angesehenes_archiv
from tennis.planung import finalschluss, terminpruefung
from tennis.planung.massenverschiebung import Massenverschiebung, alle_plaetze, erster_beginn, tage
from tennis.routes.platzvergabe import _sperre
from tennis.routes.termine import ART
from tennis.zugriff import braucht

verschieben_bp = Blueprint("verschieben", __name__)

darf_verschieben = braucht("spielplan", "Nur die Turnierleitung darf Spiele verschieben.")

HOECHSTENS_MINUTEN = 12 * 60
#: Angaben aus dem Formular, die Vorschau und Speichern unverändert weiterreichen.
FELDER = ("tag", "ab", "art", "minuten", "minuten_frei", "weiter", "platz", "mit_finale")


class UngueltigeAngabe(ValueError):
    """Der Text ist für die Oberfläche."""


def _wert(eintrag):
    return f"{ART[type(eintrag)]}-{eintrag.id}"


def _formular(plan, angaben):
    moeglich = tage(plan)
    tag = angaben.get("tag") or (moeglich[0].isoformat() if moeglich else "")
    erster = {t.isoformat(): f"{b:%H:%M}" for t in moeglich if (b := erster_beginn(plan, t))}
    return render_template(
        "verschieben.html", tage=[(t.isoformat(), texte.tag_label(t)) for t in moeglich], tag=tag, erster=erster,
        ab=angaben.get("ab") or erster.get(tag, ""), angaben=angaben, plaetze=alle_plaetze(plan),
        gewaehlt=angaben.getlist("platz"), hoechstens=HOECHSTENS_MINUTEN)


def _zeit(feld, meldung):
    try:
        zeit = texte.zeitpunkt(request.form.get("tag"), request.form.get(feld))
    except ValueError:
        zeit = None
    if zeit is None:
        raise UngueltigeAngabe(meldung)
    return zeit


def _spanne(ab, erster):
    """Um wie viel verschoben wird, None für „auf die nächsten Tage“."""
    art = request.form.get("art")
    if art == "tag":
        return None
    if art == "weiter":
        weiter = _zeit("weiter", "Bitte angeben, um wie viel Uhr es weitergeht.")
        if weiter <= erster:
            raise UngueltigeAngabe(f"Das erste Spiel ist für {erster:%H:%M} Uhr geplant. "
                                   "Weitergehen kann es nur später.")
        return weiter - erster
    if art != "um":
        raise UngueltigeAngabe("Bitte auswählen, wohin die Spiele verschoben werden.")
    wert = request.form.get("minuten", "")
    minuten = (request.form.get("minuten_frei", "") if wert == "frei" else wert).strip()
    if not (minuten.isascii() and minuten.isdigit() and len(minuten) < 6 and 1 <= int(minuten) <= HOECHSTENS_MINUTEN):
        raise UngueltigeAngabe(f"Bitte zwischen 1 und {HOECHSTENS_MINUTEN} Minuten angeben.")
    return timedelta(minutes=int(minuten))


def _verschiebung(plan):
    ab = _zeit("ab", "Bitte Tag und Uhrzeit angeben.")
    # Sind alle Plätze angekreuzt, gehören auch Spiele ohne Platz dazu.
    plaetze = request.form.getlist("platz")
    if not plaetze:
        raise UngueltigeAngabe("Bitte mindestens einen Platz auswählen.")
    if set(alle_plaetze(plan)) <= set(plaetze):
        plaetze = None
    ausgenommen = set(request.form.getlist("bleibt"))
    wahl = {"plaetze": plaetze, "ausgenommen": [e for e in plan.termine if _wert(e) in ausgenommen],
            "mit_finale": "mit_finale" in request.form}

    betroffen = Massenverschiebung.auswahl(plan, ab, **wahl)[0]
    if not betroffen:
        raise UngueltigeAngabe("In dieser Auswahl gibt es kein Spiel, das sich verschieben lässt.")
    erster = min(plan.termine[e][0] for e in betroffen)
    um = _spanne(ab, erster)
    if um and erster + um < datetime.now():
        raise UngueltigeAngabe(f"Das erste Spiel würde um {erster + um:%H:%M} Uhr beginnen, das ist schon vorbei.")
    return Massenverschiebung(plan, ab, um, **wahl)


def _zeilen(verschiebung):
    """Je Änderung (Wert, Name, bisher, neu, Hinweis, herausnehmbar): was ausweicht zuerst, sonst nach neuer Uhrzeit."""
    betroffen = set(verschiebung.betroffen)
    zeilen = []
    for e, (beginn, platz) in sorted(verschiebung.neu.items(),
                                     key=lambda t: (t[0] not in verschiebung.ausgewichen, t[1][0], t[1][1] or "")):
        hinweis = verschiebung.ausgewichen.get(e)
        if hinweis:
            hinweis = f"Weicht aus: {hinweis}"
        elif e not in betroffen:
            hinweis = "Rückt nach, weil es auf ein verschobenes Spiel wartet."
        zeilen.append((_wert(e), terminpruefung.bezeichnung(e), texte.wann_und_wo(e.start_time, e.court),
                       texte.wann_und_wo(beginn, platz), hinweis))
    return zeilen


def _speichere(verschiebung):
    beginn = min(b for b, _platz in verschiebung.neu.values())
    anzahl = len(verschiebung.neu)
    for e, termin in verschiebung.neu.items():
        e.start_time, e.court = termin
        if finalschluss.ist_finale(e) and e.division and e.division.finale_start:
            e.division.finale_start = termin[0]
    db.session.commit()
    flash(f"{anzahl} Termine verschoben." if anzahl > 1 else "Ein Termin verschoben.", "success")
    heute = beginn.date() == datetime.now().date()
    wann = f"um {beginn:%H:%M} Uhr" if heute else f"am {texte.WOCHENTAGE[beginn.weekday()]} um {beginn:%H:%M} Uhr"
    return redirect(url_for("durchsage.bearbeiten", vorschlag=f"Die Spiele verschieben sich, es geht {wann} weiter.",
                            bis=f"{beginn:%Y-%m-%dT%H:%M}"))


@verschieben_bp.route("/verschieben")
@darf_verschieben
def formular():
    if angesehenes_archiv():
        turniere.zeige_archiv(None)
        return redirect(url_for("verschieben.formular"))
    return _formular(terminpruefung.Plan(), request.args)


@verschieben_bp.route("/verschieben", methods=["POST"])
@darf_verschieben
def vorschau():
    if "zurueck" in request.form:
        return _formular(terminpruefung.Plan(), request.form)
    bestaetigt = request.form.get("bestaetigt")
    if bestaetigt:
        _sperre()
    try:
        verschiebung = _verschiebung(terminpruefung.Plan())
    except UngueltigeAngabe as grund:
        flash(str(grund), "warning")
        return _formular(terminpruefung.Plan(), request.form)

    # Das Ergebnis noch einmal als Ganzes gegen den unveränderten Plan prüfen.
    pruefung = terminpruefung.pruefe(verschiebung.neu)
    geht = bool(verschiebung.neu) and not verschiebung.unmoeglich and not pruefung.gesperrt
    if geht and bestaetigt == pruefung.kennung and "speichern" in request.form:
        return _speichere(verschiebung)
    herausgenommen = set(request.form.getlist("bleibt"))
    return render_template(
        "verschieben_vorschau.html", zeilen=_zeilen(verschiebung), pruefung=pruefung, geht=geht,
        unmoeglich=[(_wert(e), terminpruefung.bezeichnung(e), texte.wann_und_wo(e.start_time, e.court), grund)
                    for e, grund in verschiebung.unmoeglich.items()],
        bleibt=[(_wert(e), terminpruefung.bezeichnung(e), texte.wann_und_wo(e.start_time, e.court), grund)
                for e, grund in verschiebung.bleibt.items()],
        herausgenommen=herausgenommen, inzwischen_geaendert="speichern" in request.form,
        felder=[(feld, wert) for feld in FELDER for wert in request.form.getlist(feld)])
