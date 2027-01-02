"""Vereine vorschlagen, prüfen und zusammenführen. Zugeordnet wird über `player.club_name`."""
import re
from collections import defaultdict
from difflib import SequenceMatcher

from tennis.duplikate import aehnlich, worte
from tennis.extensions import db
from tennis.models import Player, Verein

LAENGEN = {"name": 200, "ort": 120, "verband": 20, "nummer": 20}

FARBEN = "blau|gelb|gold|gruen|rot|schwarz|weiss"
KURZFORMEN = {"tennisclub": "tc", "tennisfreunde": "tf", "tennisverein": "tv"}


class Abgelehnt(Exception):
    """Die Angaben passen nicht; der Text ist für die Turnierleitung."""


def alle():
    return sorted(Verein.query, key=lambda v: v.schluessel)


def vorschlaege(auch_ungeprueft=False):
    """[{name, ort}] nach Namen. Ungeprüfte hat vielleicht gerade jemand frei eingetippt,
    deshalb gehören sie nicht auf öffentliche Seiten."""
    return [{"name": v.name, "ort": v.ort or ""} for v in alle() if auch_ungeprueft or v.geprueft]


def spieler_je_verein():
    """{Verein-ID: Spieler nach Namen}, auch die aus früheren Turnieren."""
    spieler = defaultdict(list)
    for p in Player.query.filter(Player.verein_id.isnot(None)).order_by(Player.last_name, Player.first_name):
        spieler[p.verein_id].append(p)
    return spieler


# --- Ähnliche finden ---

def _vergleichsform(name):
    """„Tennisclub Blau-Weiß Musterdorf e.V.“ und „TC BW Musterdorf“ ergeben dasselbe."""
    text = re.sub(r"\be\.?\s*v\b\.?", " ", name.casefold())
    for umlaut, ersatz in (("ü", "ue"), ("ß", "ss")):
        text = text.replace(umlaut, ersatz)
    text = re.sub(rf"\b(?:{FARBEN})(?:[\s/-]+(?:{FARBEN}))+\b",
                  lambda m: "".join(w[0] for w in re.findall(r"\w+", m[0])), text)
    return worte(" ".join(KURZFORMEN.get(w, w) for w in re.findall(r"\w+", text)))


def gleich(a, b):
    return _vergleichsform(a) == _vergleichsform(b)


def bekannter_name(name):
    """Unsere Schreibweise dieses Vereins, geprüfte zuerst; unverändert, wenn wir ihn nicht kennen."""
    return next((v.name for v in sorted(alle(), key=lambda v: not v.geprueft) if gleich(v.name, name)), name)


def aehnlichster(verein, kandidaten):
    """Der Verein, der vermutlich gemeint ist, sonst None."""
    gesucht = _vergleichsform(verein.name)
    treffer = []
    for k in kandidaten:
        form = _vergleichsform(k.name)
        if k.id != verein.id and aehnlich(gesucht, form):
            treffer.append((SequenceMatcher(None, " ".join(gesucht), " ".join(form)).ratio(), -k.id, k))
    return max(treffer)[2] if treffer else None


# --- Ändern. Den Commit macht der Aufrufer. ---

def aendere(verein, angaben, geprueft):
    werte = {feld: " ".join((angaben.get(feld) or "").split()) for feld in LAENGEN}
    if not werte["name"]:
        raise Abgelehnt("Bitte einen Namen eintragen.")
    if any(len(werte[feld]) > laenge for feld, laenge in LAENGEN.items()):
        raise Abgelehnt("Eine der Angaben ist zu lang.")
    schluessel = werte["name"].casefold()
    if Verein.query.filter(Verein.schluessel == schluessel, Verein.id != verein.id).first():
        raise Abgelehnt(f"„{werte['name']}“ gibt es schon. Bitte die beiden zusammenführen.")
    verein.name, verein.schluessel, verein.geprueft = werte["name"], schluessel, geprueft
    verein.ort, verein.verband, verein.nummer = (werte[f] or None for f in ("ort", "verband", "nummer"))


def loesche(verein):
    if Player.query.filter_by(verein_id=verein.id).first():
        raise Abgelehnt(f"Zu „{verein.name}“ gehören noch Spieler. Bitte mit dem richtigen Verein zusammenführen.")
    db.session.delete(verein)


def fuehre_zusammen(geht, bleibt):
    """Alle Spieler von `geht` wechseln zu `bleibt`, `geht` wird gelöscht."""
    p, v = Player.__table__, Verein.__table__
    db.session.execute(p.update().where(p.c.verein_id == geht.id).values(verein_id=bleibt.id))
    db.session.execute(v.delete().where(v.c.id == geht.id))
    db.session.expunge(geht)
    db.session.expire_all()
