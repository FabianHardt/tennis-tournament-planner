"""Doppelt angelegte Spieler finden und zusammenführen.

Die App führt nie von selbst zusammen. Gearbeitet wird direkt auf den Tabellen, weil die
Verweise aller Turniere mitziehen müssen, auch die der archivierten.
"""
import json
import re
import unicodedata
from collections import defaultdict, namedtuple
from difflib import SequenceMatcher
from itertools import combinations

from sqlalchemy import or_, select

from tennis import anmeldungen, protokoll, turniere
from tennis.anzeige.texte import auto_team_name
from tennis.datenpflege import ENTFERNT
from tennis.einstellungen import einstellung, modus_aktiv, setze_einstellung
from tennis.extensions import db
from tennis.models import (Anmeldung, Division, FreizeitMatch, Participation, Player, PlayerAvailability,
                           Team, Turnierteilnahme, Verein)
from tennis.planung import terminpruefung

VERSCHIEDENE = "verschiedene_spieler"
AEHNLICH_AB = 0.85

#: Angaben, bei denen der Admin zwischen beiden Einträgen wählt.
ANGABEN = {"name": ("Name", ("first_name", "last_name")), "verein": ("Verein", ("verein_id",)),
           "handy": ("Handynummer", ("mobile_phone",)), "geburtsjahr": ("Geburtsjahr", ("birth_year",)),
           "geschlecht": ("Geschlecht", ("gender",)), "lk": ("LK", ("lk",)),
           "nuliga": ("ID-Nummer bei nuLiga", ("nuliga_id",))}

Paar = namedtuple("Paar", "a b grund")


# --- Finden ---

def worte(text):
    text = (text or "").casefold()
    for umlaut, ersatz in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(umlaut, ersatz)
    ohne_akzente = "".join(z for z in unicodedata.normalize("NFKD", text) if not unicodedata.combining(z))
    return tuple(sorted(re.findall(r"\w+", ohne_akzente)))


def _handy(nummer):
    ziffern = re.sub(r"\D", "", nummer or "")
    return ziffern[-9:] if len(ziffern) >= 7 else None


def aehnlich(a, b):
    if len(a) > 1 and len(b) > 1 and (set(a) <= set(b) or set(b) <= set(a)):
        return True
    return SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() >= AEHNLICH_AB


def _alle_paare():
    """{(kleinere ID, größere ID): Grund} ohne Rücksicht auf die als verschieden markierten."""
    p = Player.__table__.c
    spieler = db.session.execute(
        select(p.id, p.first_name, p.last_name, Verein.name.label("club_name"), p.mobile_phone, p.birth_year, p.gender)
        .select_from(Player.__table__.outerjoin(Verein.__table__))
        .where(p.first_name != "", p.last_name != ENTFERNT).order_by(p.id)).all()
    namen = {s.id: worte(f"{s.first_name} {s.last_name}") for s in spieler}
    gleich, handy, jahrgang = defaultdict(list), defaultdict(list), defaultdict(list)
    for s in spieler:
        gleich[namen[s.id]].append(s)
        if _handy(s.mobile_phone):
            handy[_handy(s.mobile_phone)].append(s)
        if s.birth_year and worte(s.club_name):
            jahrgang[s.birth_year, worte(s.club_name)].append(s)

    paare = {}
    for name, gruppe in gleich.items():
        for a, b in combinations(gruppe, 2) if name else ():
            paare[a.id, b.id] = "Gleicher Name"
    for gruende, grund in ((handy, "gleiche Handynummer"), (jahrgang, "gleicher Jahrgang und Verein")):
        for gruppe in gruende.values():
            for a, b in combinations(gruppe, 2):
                verschiedenes_geschlecht = a.gender and b.gender and a.gender != b.gender
                if not verschiedenes_geschlecht and aehnlich(namen[a.id], namen[b.id]):
                    paare.setdefault((a.id, b.id), f"Ähnlicher Name, {grund}")
    return paare


def _verschiedene():
    try:
        return {tuple(paar) for paar in json.loads(einstellung(VERSCHIEDENE) or "[]")}
    except (ValueError, TypeError):
        return set()


def anzahl():
    return len(_alle_paare().keys() - _verschiedene())


def paare():
    """(offene Paare, als verschieden markierte Paare), nach Namen."""
    alle, verschiedene = _alle_paare(), _verschiedene()
    spieler = {p.id: p for p in Player.query.filter(Player.id.in_({i for paar in alle for i in paar}))}
    liste = sorted((Paar(spieler[a], spieler[b], grund) for (a, b), grund in alle.items()),
                   key=lambda x: (x.a.last_name.casefold(), x.a.first_name.casefold(), x.a.id, x.b.id))
    return ([x for x in liste if (x.a.id, x.b.id) not in verschiedene],
            [x for x in liste if (x.a.id, x.b.id) in verschiedene])


def markiere_verschieden(a, b):
    """Den Commit macht der Aufrufer."""
    _speichere_verschiedene(_verschiedene() | {tuple(sorted((a.id, b.id)))})


def _speichere_verschiedene(verschiedene):
    setze_einstellung(VERSCHIEDENE, json.dumps(sorted(verschiedene)))


# --- Prüfen ---

def _spieler_spalten(tabelle):
    return [s for s in tabelle.c if any(fk.column.table.name == "players" for fk in s.foreign_keys)]


def _zeilen(tabelle, ids, *bedingungen):
    """(Zeile, Spieler darin) für alle Zeilen aller Turniere mit einem dieser Spieler."""
    spalten = _spieler_spalten(tabelle)
    for z in db.session.execute(select(tabelle).where(or_(*(s.in_(ids) for s in spalten)), *bedingungen)):
        yield z, {getattr(z, s.name) for s in spalten} & ids


def hindernisse(a, b):
    """Warum sich die beiden nicht zusammenführen lassen, als Sätze."""
    ids = {a.id, b.id}
    t, an = Team.__table__, Anmeldung.__table__
    ohne_team = an.c.id.notin_(select(t.c.anmeldung_id).where(t.c.anmeldung_id.isnot(None)))
    teams = list(_zeilen(t, ids))
    ohne = list(_zeilen(an, ids, ohne_team))
    if any(wer == ids for _z, wer in [*teams, *ohne, *_zeilen(FreizeitMatch.__table__, ids)]):
        return ["Die beiden sind zusammen gemeldet oder standen im selben Spiel. Es sind also zwei Personen."]

    kategorien = {pid: {z.division_id for z, wer in [*teams, *((z, w) for z, w in ohne if not z.abgemeldet_am)]
                        if pid in wer} for pid in ids}
    d = Division.__table__
    aktuell = turniere.aktuelles_turnier().id
    saetze = []
    for nummer in sorted(kategorien[a.id] & kategorien[b.id], key=lambda n: n or 0):
        division = db.session.execute(select(d.c.name, d.c.turnier_id).where(d.c.id == nummer)).first()
        wo = f"in {division.name}" if division else "ohne Kategorie"
        if division and division.turnier_id != aktuell:
            saetze.append(f"Im Turnier {turniere.turnier_name(division.turnier_id)} sind beide {wo} gemeldet, "
                          "in verschiedenen Teams.")
        else:
            saetze.append(f"Beide sind {wo} gemeldet. Bitte zuerst eine der beiden Anmeldungen abmelden. "
                          "Steht der Spielplan schon, stattdessen unter „Teams“ die Aufstellung ändern.")
    return saetze


def hinweise(a, b):
    """Was nach dem Zusammenführen im aktuellen Turnier zu klären wäre, als Sätze."""
    je_spieler = anmeldungen.kategorien_je_spieler()
    kategorien = sorted(d.name for d in je_spieler.get(a.id, set()) | je_spieler.get(b.id, set()))
    saetze = []
    if len(kategorien) > 1 and not modus_aktiv("multiple_categories_allowed"):
        saetze.append(f"Steht danach in {' und '.join(kategorien)}. "
                      "In diesem Turnier ist nur eine Kategorie je Person erlaubt.")
    plan = terminpruefung.Plan()
    spiele = {p: [(e, beginn) for e, (beginn, _platz) in plan.termine.items() if p.id in plan.spieler(e)]
              for p in (a, b)}
    for e, beginn in spiele[a]:
        for anderes, anderer_beginn in spiele[b]:
            if abs(beginn - anderer_beginn) < plan.dauer:
                saetze.append(f"Zwei Spiele zur gleichen Zeit: {terminpruefung.bezeichnung(e)} "
                              f"und {terminpruefung.bezeichnung(anderes)}.")
    for wer, spielt in ((a, b), (b, a)):
        for e, beginn in spiele[spielt]:
            saetze += [f"{terminpruefung.bezeichnung(e)}: {satz}" for satz in plan.nicht_verfuegbar({wer.id}, beginn)]
    return saetze


# --- Zusammenführen ---

def _wert(player, feld):
    if feld == "verein":
        return player.club_name or ""
    if feld == "lk":
        return player.lk_text
    return " ".join(str(getattr(player, s) or "") for s in ANGABEN[feld][1]).strip()


def angaben(a, b):
    """[(Feld, Bezeichnung, [(Spieler-ID, Wert)])]; mehr als ein Wert heißt, der Admin wählt."""
    liste = []
    for feld, (bezeichnung, _spalten) in ANGABEN.items():
        werte = [(p.id, _wert(p, feld)) for p in (a, b) if _wert(p, feld)]
        if len(werte) == 2 and werte[0][1] == werte[1][1]:
            werte.pop()
        liste.append((feld, bezeichnung, werte))
    return liste


def fuehre_zusammen(bleibt, geht, wahl):
    """Alles von `geht` auf `bleibt` übertragen und `geht` löschen. Den Commit macht der Aufrufer.

    `wahl` ist {Feld: Spieler-ID}, von wem die Angabe stammt. `hindernisse` prüft der Aufrufer vorher.
    """
    umbenennen = anmeldungen.automatisch_benannte_teams([bleibt.id, geht.id])

    def geprueftes(p):
        return p.lk, p.nuliga_id, p.verein_id
    pruefungen = [(geprueftes(p), p.lk_geprueft_am) for p in (bleibt, geht) if p.lk_geprueft_am]
    for feld, _bezeichnung, werte in angaben(bleibt, geht):
        moeglich = [pid for pid, _w in werte]
        if moeglich and (wahl.get(feld) if wahl.get(feld) in moeglich else moeglich[0]) == geht.id:
            for spalte in ANGABEN[feld][1]:
                setattr(bleibt, spalte, getattr(geht, spalte))
    bleibt.lk_geprueft_am = max((am for werte, am in pruefungen if werte == geprueftes(bleibt)), default=None)
    bleibt.zuletzt_dabei = max(bleibt.zuletzt_dabei, geht.zuletzt_dabei)
    bleibt.loeschwunsch = bleibt.loeschwunsch or geht.loeschwunsch
    bleibt.division_id = bleibt.division_id or geht.division_id
    db.session.flush()

    neu, alt = bleibt.id, geht.id
    _loese_ueberschneidungen(neu, alt)
    for tabelle in db.metadata.sorted_tables:
        for spalte in _spieler_spalten(tabelle):
            db.session.execute(tabelle.update().where(spalte == alt).values({spalte.name: neu}))
    _speichere_verschiedene({paar for x, y in _verschiedene()
                             if len(paar := tuple(sorted({neu if i == alt else i for i in (x, y)}))) == 2})
    protokoll.ersetze_spieler(alt, neu)
    db.session.execute(Player.__table__.delete().where(Player.__table__.c.id == alt))
    db.session.flush()  # expire_all() verwirft Ungeschriebenes
    db.session.expunge(geht)
    db.session.expire_all()
    for team in umbenennen:
        team.name = auto_team_name([team.player1, team.player2, team.player3])


def _loese_ueberschneidungen(neu, alt):
    """Zeilen, die es je Spieler nur einmal geben darf, vor dem Umhängen zusammenfassen."""
    def nach(tabelle, pid, schluessel):
        return {schluessel(z): z for z in db.session.execute(select(tabelle).where(tabelle.c.player_id == pid))}

    def verschmelze(tabelle, schluessel, werte=None):
        vorhandene = nach(tabelle, neu, schluessel)
        for k, z in nach(tabelle, alt, schluessel).items():
            if k not in vorhandene:
                continue
            if werte:
                db.session.execute(tabelle.update().where(tabelle.c.id == vorhandene[k].id)
                                   .values(**werte(vorhandene[k], z)))
            db.session.execute(tabelle.delete().where(tabelle.c.id == z.id))

    verschmelze(Participation.__table__, lambda z: z.division_id,
                lambda x, y: {"status": "active" if "active" in (x.status, y.status) else x.status,
                              "registered_at": min(x.registered_at, y.registered_at)})
    # Beide Einträge bekommen beim Verteilen der Teambeträge dasselbe Startgeld; es fällt nur einmal an.
    verschmelze(Turnierteilnahme.__table__, lambda z: z.turnier_id,
                lambda x, y: {"fee": max(x.fee, y.fee), "games_played": x.games_played + y.games_played})
    verschmelze(PlayerAvailability.__table__,
                lambda z: (z.turnier_id, z.date, z.available_from, z.available_until))
