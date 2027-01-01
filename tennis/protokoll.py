"""Änderungsprotokoll: Wer hat Ergebnisse, Termine, Paarungen und Aufstellungen geändert?

Mitgeschrieben wird in der Session statt in den Routen, damit keine Stelle es vergisst und
Änderung und Eintrag immer zusammen gespeichert werden. Alles aus einer Anfrage ist ein Vorgang.
Namen stehen nie im Protokoll, nur Nummern. Direktes SQL (`Modell.__table__`, `text()`) und
`Modell.query.update()` erfasst es nicht.
"""
from datetime import datetime
from uuid import uuid4

from flask import has_request_context, request
from flask_login import current_user
from sqlalchemy import event, inspect, select

from tennis.extensions import db
from tennis.models import (AKTUELLES_TURNIER, Aenderung, Division, FreizeitMatch, KoSlot, Match, SwissMatch,
                           Team, angesehenes_archiv)

#: Was einen Termin hat.
TERMIN_ARTEN = {"spiel": Match, "swiss": SwissMatch, "freizeit": FreizeitMatch, "reservierung": KoSlot}
ARTEN = {**TERMIN_ARTEN, "team": Team, "kategorie": Division}
ART = {modell: art for art, modell in ARTEN.items()}

_ERGEBNIS = ("result_type", *(f"satz{satz}score{seite}" for satz in (1, 2, 3) for seite in (1, 2)))
_TERMIN = ("start_time", "court")
_FREIZEIT = ("team1_player1_id", "team1_player2_id", "team2_player1_id", "team2_player2_id")
#: Ändert sich ein Feld, wird seine ganze Gruppe festgehalten.
GRUPPEN = {
    "spiel": {"ergebnis": _ERGEBNIS, "termin": _TERMIN, "paarung": ("team1_id", "team2_id")},
    "swiss": {"ergebnis": _ERGEBNIS, "termin": _TERMIN, "paarung": ("team1_id", "team2_id")},
    "freizeit": {"ergebnis": _ERGEBNIS, "termin": _TERMIN, "paarung": _FREIZEIT},
    "reservierung": {"termin": _TERMIN},
    "team": {"aufstellung": ("player1_id", "player2_id", "player3_id"), "rueckzug": ("zurueckgezogen_am",)},
    "kategorie": {"finale": ("finale_start",)},
}
#: Woran man Gelöschtes später noch erkennt.
_STAMM = {"spiel": ("round_no", "round_label", "is_ko"), "swiss": ("round_no",), "freizeit": ("round_no",),
          "reservierung": ("round_no", "label", "team1_hint", "team2_hint"), "team": (), "kategorie": ("name",)}
SPIELERFELDER = {*_FREIZEIT, "player1_id", "player2_id", "player3_id"}

_VORGANG, _RUECKNAHME = "tennis.vorgang", "tennis.ruecknahme"


def stand(zeile, art):
    """Alle festgehaltenen Werte eines Objekts oder einer Tabellenzeile, wie sie gespeichert werden."""
    felder = [*_STAMM[art], *(f for gruppe in GRUPPEN[art].values() for f in gruppe)]
    werte = {f: getattr(zeile, f) for f in felder}
    return {f: w.isoformat() if isinstance(w, datetime) else w for f, w in werte.items()}


def als_ruecknahme(vorgang):
    """Alles, was diese Anfrage noch ändert, nimmt `vorgang` zurück."""
    request.environ[_RUECKNAHME] = vorgang


def _aktiv():
    # Das Protokoll endet mit dem Archivieren; Korrekturen im Archiv kann nur ein Admin machen.
    return has_request_context() and angesehenes_archiv() is None


def _schreibe(sitzung, zeilen):
    if not zeilen:
        return
    verbindung = sitzung.connection()
    gemeinsam = {
        "turnier_id": verbindung.scalar(select(AKTUELLES_TURNIER)), "am": datetime.now(),
        "vorgang": request.environ.setdefault(_VORGANG, uuid4().hex),
        "nimmt_zurueck": request.environ.get(_RUECKNAHME),
        "konto_id": current_user.id if current_user.is_authenticated else None}
    verbindung.execute(Aenderung.__table__.insert(), [gemeinsam | z for z in zeilen])


def _zeile(art, nr, aktion, division_id, vorher=None, nachher=None):
    return {"art": art, "objekt_id": nr, "aktion": aktion, "vorher": vorher, "nachher": nachher,
            "division_id": nr if art == "kategorie" else division_id}


@event.listens_for(db.session, "before_flush")
def _merke_bisherigen_stand(sitzung, *_):
    """Aus der Datenbank, denn SQLAlchemy kennt den alten Wert nicht immer."""
    nummern = {}
    if _aktiv():
        for objekt in (*sitzung.dirty, *sitzung.deleted):
            if type(objekt) in ART:
                nummern.setdefault(type(objekt), set()).add(inspect(objekt).identity[0])
    sitzung.info["bisher"] = {
        (modell, zeile.id): stand(zeile, ART[modell]) for modell, ids in nummern.items()
        for zeile in sitzung.connection().execute(
            select(modell.__table__).where(modell.__table__.c.id.in_(ids)))}


@event.listens_for(db.session, "after_flush")
def _protokolliere(sitzung, _kontext):
    # Erst hier stehen die Nummern neuer Zeilen und die über Beziehungen gesetzten Verweise fest.
    bisher = sitzung.info.pop("bisher", {})
    if not _aktiv():
        return
    zeilen = []
    for objekt in sitzung.deleted:
        nr = inspect(objekt).identity[0]
        if (type(objekt), nr) in bisher:
            zeilen.append(_zeile(ART[type(objekt)], nr, "geloescht", getattr(objekt, "division_id", None),
                                 vorher=bisher[type(objekt), nr]))
    for objekt in sitzung.dirty:
        art = ART.get(type(objekt))
        vorher = art and bisher.get((type(objekt), objekt.id))
        if not vorher:
            continue
        nachher = stand(objekt, art)
        felder = [f for gruppe in GRUPPEN[art].values() if any(vorher[f] != nachher[f] for f in gruppe)
                  for f in gruppe]
        if felder:
            zeilen.append(_zeile(art, objekt.id, "geaendert", getattr(objekt, "division_id", None),
                                 {f: vorher[f] for f in felder}, {f: nachher[f] for f in felder}))
    for objekt in sitzung.new:
        art = ART.get(type(objekt))
        if art and art != "kategorie":
            zeilen.append(_zeile(art, objekt.id, "angelegt", getattr(objekt, "division_id", None),
                                 nachher=stand(objekt, art)))
    _schreibe(sitzung, zeilen)


@event.listens_for(db.session, "do_orm_execute")
def _protokolliere_sammelloeschung(abfrage):
    """`Modell.query.filter(...).delete()` geht an den Ereignissen oben vorbei."""
    modell = abfrage.bind_mapper.class_ if abfrage.is_delete and abfrage.bind_mapper else None
    if modell not in ART or not _aktiv():
        return
    auswahl = select(modell)
    if abfrage.statement.whereclause is not None:
        auswahl = auswahl.where(abfrage.statement.whereclause)
    objekte = abfrage.session.scalars(auswahl).all()
    _schreibe(abfrage.session, [_zeile(ART[modell], o.id, "geloescht", getattr(o, "division_id", None),
                                       vorher=stand(o, ART[modell])) for o in objekte])


def leere(turnier_id):
    t = Aenderung.__table__
    db.session.execute(t.delete().where(t.c.turnier_id == turnier_id))


def ersetze_spieler(alt, neu):
    """Zwei gespeicherte Spieler sind dieselbe Person: Verweise in allen Turnieren umhängen."""
    t = Aenderung.__table__

    def umgehaengt(werte):
        return werte and {f: neu if f in SPIELERFELDER and w == alt else w for f, w in werte.items()}
    for z in db.session.execute(select(t).where(t.c.art.in_(["team", "freizeit"]))).all():
        werte = {"vorher": umgehaengt(z.vorher), "nachher": umgehaengt(z.nachher)}
        if werte != {"vorher": z.vorher, "nachher": z.nachher}:
            db.session.execute(t.update().where(t.c.id == z.id).values(**werte))
