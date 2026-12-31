"""Aktuelles Turnier und Archiv: Abfragen begrenzen, Archive schützen, Jahreswechsel.

Der Filter sitzt in der Session statt in den einzelnen Abfragen, damit keine vergessene
Stelle Daten eines anderen Turniers anzeigt, ändert oder löscht. Er gilt für das aktuelle
Turnier oder für das Archiv, das ein Admin gerade ansieht (`g.archiv`). Reines SQL
(`text()`) erfasst er nicht.
"""
from collections import namedtuple
from contextlib import contextmanager
from datetime import date, datetime
from functools import lru_cache

from flask import g, session
from sqlalchemy import event, or_, select, true, union
from sqlalchemy.orm import with_loader_criteria

from tennis import protokoll
from tennis.extensions import db
from tennis.models import (AKTUELLES_TURNIER, Aenderung, Anmeldung, Division, FreizeitMatch, Group, KoSlot, Match,
                           Participation, Player, PlayerAvailability, Setting, SwissMatch, Team, Turnier,
                           Turnierteilnahme, angesehenes_archiv)
from tennis.zugriff import darf

MIT_TURNIER = (Division, Setting, Anmeldung, PlayerAvailability, Turnierteilnahme, Aenderung)
MIT_KATEGORIE = (Team, Group, Match, SwissMatch, FreizeitMatch, KoSlot, Participation)

#: `Team.query.execution_options(**ALLE_TURNIERE)` sieht alle Turniere.
ALLE_TURNIERE = {"alle_turniere": True}

#: Einstellungen mit Datum; sie gelten nur für ein Turnier und werden nicht übernommen.
NUR_EIN_TURNIER = {"tournament_day_times", "tournament_group_phase_end", "registration_deadline",
                   "startseite_termine", "durchsage_text", "durchsage_bis"}

OHNE_KATEGORIE = "Ohne Kategorie"

Archiv = namedtuple("Archiv", "id name geoeffnet")


class Schreibgeschuetzt(Exception):
    """Etwas wollte in ein archiviertes Turnier schreiben."""


# --- Abfragen begrenzen ---

def _kategorien(nummer):
    return select(Division.__table__.c.id).where(Division.__table__.c.turnier_id == nummer)


@lru_cache(maxsize=32)
def _filter(archiv_id=None):
    nummer = AKTUELLES_TURNIER if archiv_id is None else archiv_id
    optionen = [with_loader_criteria(m, m.turnier_id == nummer, include_aliases=True) for m in MIT_TURNIER]
    for m in MIT_KATEGORIE:
        bedingung = m.division_id.in_(_kategorien(nummer))
        if archiv_id is None:
            # Zeilen ohne Kategorie stammen aus alten Datenbanken und zählen zum aktuellen Turnier.
            bedingung = or_(m.division_id.is_(None), bedingung)
        optionen.append(with_loader_criteria(m, bedingung, include_aliases=True))
    return optionen


def gesperrt():
    archiv = angesehenes_archiv()
    return archiv is not None and not archiv.geoeffnet


@event.listens_for(db.session, "do_orm_execute")
def _nur_ein_turnier(abfrage):
    schreibt = abfrage.is_update or abfrage.is_delete
    if not (abfrage.is_select or schreibt) or abfrage.is_column_load:
        return
    if schreibt and gesperrt():
        raise Schreibgeschuetzt
    if not abfrage.execution_options.get("alle_turniere"):
        archiv = angesehenes_archiv()
        abfrage.statement = abfrage.statement.options(*_filter(archiv.id if archiv else None))


@event.listens_for(db.session, "before_flush")
def _archiv_schuetzen(sitzung, *_):
    if gesperrt() and (sitzung.new or sitzung.deleted
                       or any(sitzung.is_modified(objekt) for objekt in sitzung.dirty)):
        raise Schreibgeschuetzt


# --- Turniere ---

def turnier_name(nummer):
    s = (Setting.query.execution_options(**ALLE_TURNIERE)
         .filter_by(turnier_id=nummer, key="tournament_name").first())
    return (s and s.value) or "Tennis Turnier"


def aktuelles_turnier():
    return Turnier.query.filter(Turnier.archiviert_am.is_(None)).order_by(Turnier.id.desc()).first()


def archivierte_turniere():
    return Turnier.query.filter(Turnier.archiviert_am.isnot(None)).order_by(Turnier.id.desc()).all()


def waehle_ansicht():
    """Zu Beginn jeder Anfrage: Welches Turnier sieht dieser Besucher?"""
    g.archiv = None
    nummer = session.get("archiv_id")
    if nummer is None:
        return
    turnier = db.session.get(Turnier, nummer) if darf("turniere") else None
    if turnier is None or turnier.archiviert_am is None:
        session.pop("archiv_id")
        return
    g.archiv = Archiv(turnier.id, turnier_name(turnier.id), turnier.geoeffnet_am is not None)


@contextmanager
def angesehen(nummer):
    """Im Block gelten alle Abfragen für dieses Archiv, schreibgeschützt; None ist das aktuelle Turnier."""
    vorher = angesehenes_archiv()
    g.archiv = None if nummer is None else Archiv(nummer, turnier_name(nummer), False)
    try:
        yield
    finally:
        g.archiv = vorher


def zeige_archiv(nummer):
    """Ansicht dieser Sitzung umschalten; None zeigt wieder das aktuelle Turnier."""
    session.pop("division_id", None)
    session.pop("archiv_id", None)
    if nummer is not None:
        session["archiv_id"] = nummer


def setze_geoeffnet(turnier, auf):
    g.archiv = None  # sonst greift der Schreibschutz, wenn das Archiv gerade angesehen wird
    t = Turnier.__table__
    db.session.execute(t.update().where(t.c.id == turnier.id)
                       .values(geoeffnet_am=datetime.now() if auf else None))
    db.session.commit()


def zusammenfassung():
    """Was beim aktuellen Turnier ins Archiv wandert, und was noch offen ist."""
    spiele = [s for m in (Match, SwissMatch, FreizeitMatch) for s in m.query]
    offen = {}
    for spiel in spiele:
        if not spiel.is_completed:
            name = spiel.division.name if spiel.division else "Ohne Kategorie"
            offen[name] = offen.get(name, 0) + 1
    return {"kategorien": Division.query.count(), "teams": Team.query.count(), "spiele": len(spiele),
            "offen": sorted(offen.items()), "offen_gesamt": sum(offen.values())}


def _letzter_tag(nummer):
    """Turnierende, höchstens heute; ohne gültige Angabe heute."""
    s = (Setting.query.execution_options(**ALLE_TURNIERE)
         .filter_by(turnier_id=nummer, key="tournament_end_date").first())
    try:
        return min(date.fromisoformat(s.value if s else ""), date.today())
    except ValueError:
        return date.today()


def _kategorie_nachtragen(nummer):
    """Selbst registrierte Teams ohne Kategorie würden sonst ins neue Turnier rutschen."""
    tabellen = [m.__table__ for m in MIT_KATEGORIE]
    if not any(db.session.execute(select(t.c.id).where(t.c.division_id.is_(None)).limit(1)).first()
               for t in tabellen):
        return
    d = Division.__table__
    ziel = db.session.scalar(select(d.c.id).where(d.c.turnier_id == nummer, d.c.name == OHNE_KATEGORIE))
    if ziel is None:
        division = Division(turnier_id=nummer, name=OHNE_KATEGORIE)
        db.session.add(division)
        db.session.flush()
        ziel = division.id
    for t in tabellen:
        db.session.execute(t.update().where(t.c.division_id.is_(None)).values(division_id=ziel))


def beginne_neues(bisher_id, name, beginn, ende):
    """Aktuelles Turnier archivieren, neues mit denselben Kategorien und Einstellungen anlegen.

    Gibt None zurück, wenn `bisher_id` nicht mehr das aktuelle Turnier ist (doppelt abgeschickt).
    """
    archiviert = Turnier.query.filter_by(id=bisher_id, archiviert_am=None).update(
        {"archiviert_am": datetime.now()})
    if not archiviert:
        db.session.rollback()
        return None
    _kategorie_nachtragen(bisher_id)
    p = Player.__table__
    db.session.execute(p.update().where(p.c.id.in_(_spieler_ids(lambda t: t == bisher_id)))
                       .values(zuletzt_dabei=_letzter_tag(bisher_id)))
    neu = Turnier()
    db.session.add(neu)
    db.session.flush()

    def vorlage(modell):
        zeilen = modell.query.execution_options(**ALLE_TURNIERE).filter_by(turnier_id=bisher_id)
        return [{s.key: getattr(z, s.key) for s in modell.__table__.c} | {"turnier_id": neu.id}
                for z in zeilen]

    for werte in vorlage(Division):
        if werte["name"] == OHNE_KATEGORIE:
            continue
        db.session.add(Division(**{**werte, "id": None, "finale_start": None, "ko_grundlage": None,
                                  "ko_freilose": None}))
    eigene = {"tournament_name": name, "tournament_start_date": beginn.isoformat(),
              "tournament_end_date": ende.isoformat()}
    einstellungen = {w["key"]: w["value"] for w in vorlage(Setting) if w["key"] not in NUR_EIN_TURNIER}
    for key, value in {**einstellungen, **eigene}.items():
        db.session.add(Setting(turnier_id=neu.id, key=key, value=value))
    protokoll.leere(bisher_id)
    db.session.commit()
    return neu


def loesche_archiv(turnier):
    """Ein archiviertes Turnier mit allem, was daran hängt. Die Spieler bleiben gespeichert."""
    assert turnier.archiviert_am is not None
    g.archiv = None
    nummer = turnier.id
    kategorien = _kategorien(nummer)
    players = Player.__table__
    db.session.execute(players.update().where(players.c.division_id.in_(kategorien)).values(division_id=None))
    for t in reversed(db.metadata.sorted_tables):
        if "turnier_id" in t.c:
            db.session.execute(t.delete().where(t.c.turnier_id == nummer))
        elif "division_id" in t.c and t is not players:
            db.session.execute(t.delete().where(t.c.division_id.in_(kategorien)))
    db.session.execute(Turnier.__table__.delete().where(Turnier.__table__.c.id == nummer))
    db.session.commit()


# --- Spieler über Turniere hinweg ---

def _spieler_ids(dabei, modelle=MIT_TURNIER + MIT_KATEGORIE):
    """Nummern aller Spieler, die in den Turnieren vorkommen, die `dabei(spalte)` auswählt."""
    abfragen = []
    for t in (m.__table__ for m in modelle):
        bezug = t.c.turnier_id if "turnier_id" in t.c else select(Division.__table__.c.turnier_id).where(
            Division.__table__.c.id == t.c.division_id).scalar_subquery()
        abfragen += [select(s).where(s.isnot(None), dabei(bezug)) for s in t.c
                     if any(fk.column.table.name == "players" for fk in s.foreign_keys)]
    return set(db.session.execute(union(*abfragen)).scalars())


def _angesehen():
    archiv = angesehenes_archiv()
    return archiv.id if archiv else AKTUELLES_TURNIER


def in_anderem_turnier(player):
    """Ob der Spieler noch in einem anderen Turnier vorkommt und deshalb bleiben muss."""
    return player.id in _spieler_ids(lambda t: t != _angesehen())


def im_aktuellen_turnier():
    """Nummern der Spieler des aktuellen Turniers, auch wenn gerade ein Archiv angesehen wird."""
    return _spieler_ids(lambda t: or_(t == AKTUELLES_TURNIER, t.is_(None)))


def in_ergebnissen():
    """Nummern aller Spieler, auf die Teams, Spiele oder Anmeldungen irgendeines Turniers verweisen."""
    return _spieler_ids(lambda t: true(), MIT_KATEGORIE + (Anmeldung,))


def nur_in_anderen_turnieren():
    """Nummern der gespeicherten Spieler, die hier nicht dabei sind, aber in einem anderen Turnier."""
    return _spieler_ids(lambda t: t != _angesehen()) - _spieler_ids(lambda t: t == _angesehen())
