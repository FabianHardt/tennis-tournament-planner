"""Termine und Paarungen von Hand ändern und tauschen – für alle Spielmodi und Reservierungen."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from tennis import protokoll, utils
from tennis.anzeige import texte
from tennis.extensions import db
from tennis.models import KoSlot, Match
from tennis.planung import paarungstausch, tauschvorschlaege, terminpruefung, vorgaben
from tennis.zugriff import braucht

termine_bp = Blueprint("termine", __name__)

ARTEN = protokoll.TERMIN_ARTEN
ART = {modell: art for art, modell in ARTEN.items()}


def _eintrag(art, nr):
    if art not in ARTEN:
        abort(404)
    return ARTEN[art].query.filter_by(id=nr).first_or_404()


def _einwand(pruefung, aenderungen, zurueck, immer_zeigen):
    """Antwort, die das Speichern aufhält: gesperrt oder noch zu bestätigen. None, wenn es losgehen kann."""
    if pruefung.gesperrt:
        flash("Nicht gespeichert. " + " ".join(pruefung.gesperrt), "danger")
        return redirect(zurueck)
    bestaetigt = request.form.get("bestaetigt")
    if bestaetigt != pruefung.kennung and (pruefung.warnungen or immer_zeigen or bestaetigt):
        return render_template(
            "termin_bestaetigen.html", pruefung=pruefung, zurueck=zurueck, inzwischen_geaendert=bool(bestaetigt),
            aenderungen=aenderungen,
            felder=[(k, v) for k, v in request.form.items() if k not in ("csrf_token", "bestaetigt")])
    return None


def _setze(neue_termine, ziel, zurueck, immer_zeigen=False, meldung="Termine getauscht."):
    """Prüfen, bei Bedarf bestätigen lassen und dann alle Termine zusammen speichern."""
    einwand = _einwand(
        terminpruefung.pruefe(neue_termine),
        [(terminpruefung.bezeichnung(e), texte.wann_und_wo(e.start_time, e.court), texte.wann_und_wo(*termin))
         for e, termin in neue_termine.items()], zurueck, immer_zeigen)
    if einwand:
        return einwand

    for eintrag, termin in neue_termine.items():
        eintrag.start_time, eintrag.court = termin
    db.session.commit()
    if len(neue_termine) > 1:
        flash(meldung, "success")
    else:
        flash("Termin gespeichert." if termin[0] else "Uhrzeit entfernt.", "success")
    return redirect(ziel)


def aendere_termin(eintrag, datum, uhrzeit, platz, ziel, zurueck=None, immer_zeigen=False):
    """Termin aus einem Formular prüfen und speichern. Gibt die Antwort der Route zurück."""
    try:
        beginn = texte.zeitpunkt(datum, uhrzeit)
    except ValueError:
        flash("Ungültiges Datums-/Zeitformat.", "warning")
        return redirect(zurueck or ziel)
    return _setze({eintrag: (beginn, platz)}, ziel, zurueck or ziel, immer_zeigen)


def _verschiebe_mit_folge(eintrag, datum, uhrzeit, platz, ziel, zurueck):
    try:
        beginn = texte.zeitpunkt(datum, uhrzeit)
    except ValueError:
        beginn = None
    neu = beginn and platz and tauschvorschlaege.Verschiebung(terminpruefung.Plan(), eintrag).termine(beginn, platz)
    if not neu:
        flash("Nicht gespeichert. So lassen sich die Spiele nicht mehr verschieben, bitte neu auswählen.", "warning")
        return redirect(zurueck)
    return _setze(neu, ziel, zurueck, immer_zeigen=True, meldung=f"{len(neu)} Termine verschoben.")


def _tausche_gegner(spiel, ziel, zurueck):
    paarungen = paarungstausch.Paarungen(terminpruefung.Plan(), spiel)
    seite = request.form.get("seite")
    nr, _, andere_seite = request.form.get("gegen", "").partition("-")
    partner = next((m for m in paarungen.partner if str(m.id) == nr), None)
    if partner is None or seite not in ("1", "2") or andere_seite not in ("1", "2"):
        flash("Diese Gegner lassen sich nicht tauschen. Das geht nur zwischen offenen Spielen derselben Runde.",
              "warning")
        return redirect(zurueck)
    neu = paarungen.tausch(int(seite) - 1, partner, int(andere_seite) - 1)
    einwand = _einwand(
        paarungen.pruefe(neu),
        [(_spiel_mit_termin(m), paarungstausch.paarung(paarungstausch.seiten(m)), paarungstausch.paarung(s))
         for m, s in neu.items()], zurueck, immer_zeigen=True)
    if einwand:
        return einwand

    from tennis.routes import ko
    # Eine offene Warnung zur Gruppentabelle bleibt stehen, sie hat mit diesem Tausch nichts zu tun.
    merken = isinstance(spiel, Match) and not ko.tabellenabweichung(spiel.division)
    for m, neue_seiten in neu.items():
        paarungstausch.setze_seiten(m, neue_seiten)
    if merken:
        ko._merke_grundlage(spiel.division_id)
    db.session.commit()
    flash("Gegner getauscht.", "success")
    return redirect(ziel)


def _spiel_mit_termin(spiel):
    return f"{paarungstausch.wo(spiel)}: {texte.wann_und_wo(*paarungstausch.termin(spiel))}"


@termine_bp.route("/termin/<art>/<int:nr>", methods=["GET", "POST"])
@braucht("spielplan", "Nur die Turnierleitung darf Termine ändern.", "main.index", "danger")
def termin(art, nr):
    eintrag = _eintrag(art, nr)
    ziel = utils.eigenes_ziel(request.values.get("next"), url_for("main.index"))
    hier = url_for("termine.termin", art=art, nr=nr, next=ziel)

    if request.method == "POST":
        if "mit" in request.form:
            partner_art, _, partner_nr = request.form["mit"].partition("-")
            if partner_art not in ARTEN or not (partner_nr.isascii() and partner_nr.isdigit()):
                flash("Bitte ein Spiel zum Tauschen auswählen.", "warning")
                return redirect(hier)
            partner = _eintrag(partner_art, int(partner_nr))
            if partner is eintrag or not eintrag.start_time or not partner.start_time:
                flash("Tauschen geht nur zwischen zwei Spielen mit Termin.", "warning")
                return redirect(hier)
            return _setze({eintrag: (partner.start_time, partner.court or None),
                           partner: (eintrag.start_time, eintrag.court or None)}, ziel, hier, immer_zeigen=True)
        if "gegen" in request.form:
            return _tausche_gegner(eintrag, ziel, hier)
        angaben = (request.form.get("start_date"), request.form.get("start_time"),
                   request.form.get("court", "").strip() or None, ziel, hier)
        if "mit_folge" in request.form:
            return _verschiebe_mit_folge(eintrag, *angaben)
        return aendere_termin(eintrag, *angaben, immer_zeigen=True)

    if not isinstance(eintrag, KoSlot) and eintrag.is_completed:
        flash("Das Spiel hat schon ein Ergebnis, der Termin lässt sich nicht mehr ändern.", "warning")
        return redirect(ziel)
    if not isinstance(eintrag, KoSlot) and eintrag.auf_platz():
        flash(f"Das Spiel ist gerade auf {eintrag.aufruf_platz}. Zum Ändern bitte zuerst den Aufruf "
              "unter „Plätze“ zurücknehmen.", "warning")
        return redirect(ziel)
    plan = terminpruefung.Plan()
    partner, kein_partner = tauschvorschlaege.tauschpartner(plan, eintrag)
    frei, nichts_frei = tauschvorschlaege.freie_termine(plan, eintrag)
    verschiebung = tauschvorschlaege.Verschiebung(plan, eintrag)
    ketten, keine_kette = verschiebung.vorschlaege() if verschiebung.folge else ([], None)
    gegner = paarungstausch.Paarungen(plan, eintrag)
    neue_gegner, kein_gegner = gegner.vorschlaege() if gegner.moeglich else ([], None)
    return render_template(
        "termin.html", art=art, gegner=gegner, neue_gegner=neue_gegner, kein_gegner=kein_gegner,
        paarung=paarungstausch.paarung, seiten=paarungstausch.seiten, seitenname=paarungstausch.name,
        spiel_mit_termin=_spiel_mit_termin, eintrag=eintrag, name=terminpruefung.bezeichnung(eintrag), ziel=ziel,
        partner=[(f"{ART[type(p)]}-{p.id}", terminpruefung.bezeichnung(p), p) for p in partner],
        kein_partner=kein_partner, frei=frei, nichts_frei=nichts_frei,
        hat_folge=bool(verschiebung.folge), keine_kette=keine_kette,
        ketten=[(*neu.pop(eintrag), [(terminpruefung.bezeichnung(e), *t) for e, t in neu.items()])
                for neu in ketten],
        plaetze=vorgaben.turnier_plaetze(), wann_und_wo=texte.wann_und_wo)
