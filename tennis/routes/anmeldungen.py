from datetime import datetime
from itertools import groupby

from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from tennis import anmeldungen, vereine
from tennis.anzeige.texte import WOCHENTAGE
from tennis.division_utils import get_divisions
from tennis.einstellungen import anmeldefrist, meldefrist_abgelaufen, turniername, turniertage
from tennis.extensions import db
from tennis.models import Anmeldung
from tennis.planung.spieltermine import has_any_matches, unpassende_spiele
from tennis.zugriff import braucht, darf, oeffentlich

anmeldungen_bp = Blueprint("anmeldungen", __name__, url_prefix="/anmeldungen")


def _zu_spaet():
    """Nach der Meldefrist kann nur noch etwas ändern, wer Anmeldungen prüft."""
    frist = meldefrist_abgelaufen()
    if frist and not darf("anmeldungen_pruefen"):
        flash(anmeldungen.frist_text(frist), "warning")
        return redirect(url_for("anmeldungen.liste"))
    return None


def _offene(aid):
    return Anmeldung.query.filter_by(id=aid, abgemeldet_am=None).first_or_404()


@anmeldungen_bp.route("")
@braucht("anmeldungen")
def liste():
    alle = Anmeldung.query.order_by(Anmeldung.id.desc()).all()
    eintraege = [{"a": a, "division": a.division, "spieler": a.spieler,
                  "offen": anmeldungen.noch_zu_klaeren(a),
                  "tage": [(p, _tage_kurz(p)) for p in a.spieler]}
                 for a in alle if not a.abgemeldet_am]

    def kategorie(e):
        return e["division"].name if e["division"] else "Ohne Konkurrenz"

    def nachname(e):
        return (kategorie(e), e["spieler"][0].last_name.casefold() if e["spieler"] else "")

    return render_template(
        "anmeldungen.html",
        klaeren=[e for e in eintraege if e["offen"]],
        fertig=[e for e in eintraege if not e["offen"]],
        abgemeldet=[a for a in alle if a.abgemeldet_am],
        druckliste=[(name, list(gruppe)) for name, gruppe in
                    groupby(sorted(eintraege, key=nachname), key=kategorie)],
        ungesehen=sum(a.ist_neu or a.ist_geaendert for a in alle),
        frist=anmeldefrist(), abgelaufen=meldefrist_abgelaufen(), jetzt=datetime.now())


def _tage_kurz(player):
    tage = sorted(datetime.fromisoformat(t) for t in anmeldungen.nicht_verfuegbar(player))
    return ", ".join(f"{WOCHENTAGE[t.weekday()]} {t:%d.%m.}" for t in tage)


@anmeldungen_bp.route("/neu", methods=["GET", "POST"])
@braucht("anmeldungen")
def neu():
    return _zu_spaet() or _formular(None)


@anmeldungen_bp.route("/<int:aid>", methods=["GET", "POST"])
@braucht("anmeldungen")
def bearbeiten(aid):
    return _zu_spaet() or _formular(_offene(aid))


def _formular(anmeldung):
    fehler = []
    if request.method == "POST":
        daten = anmeldungen.daten_aus_formular(request.form)
        entwurf = str(anmeldung.id) if anmeldung else "neu"
        anmeldung, fehler = anmeldungen.speichere(
            daten, anmeldung, admin=darf("anmeldungen_pruefen"), trotzdem=bool(request.form.get("trotzdem")))
        if not fehler:
            db.session.commit()
            session["entwurf_gespeichert"] = entwurf
            return redirect(url_for("anmeldungen.fertig", aid=anmeldung.id))
        db.session.rollback()
    else:
        daten = (anmeldungen.daten_aus_anmeldung(anmeldung) if anmeldung
                 else anmeldungen.leere_daten())
    konkurrenzen = [(d, has_any_matches(d.id)) for d in get_divisions()]
    return render_template(
        "anmeldung_formular.html", anmeldung=anmeldung, daten=daten, fehler=fehler,
        konkurrenzen=konkurrenzen, tage=turniertage(),
        vereine=vereine.vorschlaege(auch_ungeprueft=True),
        frist=meldefrist_abgelaufen() if anmeldung is None else None)


@anmeldungen_bp.route("/<int:aid>/fertig")
@braucht("anmeldungen")
def fertig(aid):
    anmeldung = _offene(aid)
    return render_template("anmeldung_fertig.html", anmeldung=anmeldung,
                           offen=anmeldungen.noch_zu_klaeren(anmeldung),
                           unpassende=unpassende_spiele([p.id for p in anmeldung.spieler]),
                           entwurf=session.pop("entwurf_gespeichert", None),
                           abgelaufen=meldefrist_abgelaufen())


@anmeldungen_bp.route("/<int:aid>/abmelden", methods=["GET", "POST"])
@braucht("anmeldungen")
def abmelden(aid):
    zu_spaet = _zu_spaet()
    if zu_spaet:
        return zu_spaet
    anmeldung = _offene(aid)
    if request.method == "GET":
        return render_template("anmeldung_abmelden.html", anmeldung=anmeldung)
    grund = anmeldungen.melde_ab(anmeldung, admin=darf("anmeldungen_pruefen"))
    namen = " und ".join(p.name for p in anmeldung.spieler)
    if grund:
        db.session.rollback()
        flash(grund, "warning")
    else:
        db.session.commit()
        flash(f"Abgemeldet: {namen}. Unten in der Liste lässt sich das rückgängig machen.", "success")
    return redirect(url_for("anmeldungen.liste"))


@anmeldungen_bp.route("/<int:aid>/wieder-anmelden", methods=["POST"])
@braucht("anmeldungen")
def wieder_anmelden(aid):
    zu_spaet = _zu_spaet()
    if zu_spaet:
        return zu_spaet
    anmeldung = Anmeldung.query.filter(Anmeldung.id == aid,
                                       Anmeldung.abgemeldet_am.isnot(None)).first_or_404()
    frist = meldefrist_abgelaufen()
    if frist and not request.form.get("trotzdem"):
        grund = (f"Die Meldefrist ist am {frist:%d.%m.%Y um %H:%M} Uhr abgelaufen. "
                 "Bitte „Trotzdem anmelden“ ankreuzen.")
    else:
        grund = anmeldungen.melde_wieder_an(anmeldung, admin=darf("anmeldungen_pruefen"))
    if grund:
        db.session.rollback()
        flash(grund, "warning")
        return redirect(url_for("anmeldungen.liste"))
    db.session.commit()
    return redirect(url_for("anmeldungen.fertig", aid=anmeldung.id))


@anmeldungen_bp.route("/gesehen", methods=["POST"])
@braucht("anmeldungen_pruefen", "Nur die Turnierleitung kann Anmeldungen als gesehen markieren.", "anmeldungen.liste")
def gesehen():
    try:
        stand = min(datetime.fromisoformat(request.form.get("stand", "")), datetime.now())
    except (ValueError, TypeError):
        return redirect(url_for("anmeldungen.liste"))
    for a in Anmeldung.query:
        # Was nach dem Laden der Seite dazukam, hat noch niemand gesehen.
        if (a.ist_neu or a.ist_geaendert) and (a.geaendert_am or a.erstellt_am) <= stand:
            a.geprueft_am = stand
    db.session.commit()
    return redirect(url_for("anmeldungen.liste"))


@anmeldungen_bp.route("/spieler")
@braucht("anmeldungen")
def spieler_suche():
    """Bekannte Spieler zur Eingabe, für die Vorschläge beim Tippen."""
    if meldefrist_abgelaufen() and not darf("anmeldungen_pruefen"):
        return jsonify([])
    return jsonify([{**anmeldungen.person_aus(p), **anmeldungen.letztes_mal(p)}
                    for p in anmeldungen.suche_spieler(request.args.get("q", ""))])


@anmeldungen_bp.route("/app.webmanifest")
@oeffentlich
def manifest():
    """Damit ein Symbol auf dem Startbildschirm direkt die Anmeldungen öffnet."""
    antwort = jsonify({
        "name": f"Anmeldungen {turniername()}", "short_name": "Anmeldungen", "lang": "de",
        "start_url": url_for("anmeldungen.liste"), "scope": "/", "display": "minimal-ui",
        "background_color": "#ffffff", "theme_color": "#ffffff",
        "icons": [{"src": url_for("static", filename="favicon.png"), "sizes": "any", "type": "image/png"}]})
    antwort.mimetype = "application/manifest+json"
    return antwort
