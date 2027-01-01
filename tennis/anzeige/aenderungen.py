"""Das Änderungsprotokoll lesbar machen: Vorgänge laden, zusammenfassen und benennen."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import func, or_

from tennis.anzeige import texte
from tennis.extensions import db
from tennis.models import Aenderung, Division, Player, Team, User
from tennis.protokoll import ARTEN, GRUPPEN, stand
from tennis.wertung.phasen import ko_anzeige_name

JE_SEITE = 30
SPIELE = ("spiel", "swiss", "freizeit")

_WAS = {"ergebnis": ("Ergebnis", "Ergebnisse"), "termin": ("Termin", "Termine"),
        "paarung": ("Paarung", "Paarungen"), "aufstellung": ("Aufstellung", "Aufstellungen"),
        "finale": ("Angekündigtes Finale", "Angekündigte Finals"), "rueckzug": ("Rückzug", "Rückzüge")}
_WER = {"spiel": ("Spiel", "Spiele"), "swiss": ("Spiel", "Spiele"), "freizeit": ("Freizeitspiel", "Freizeitspiele"),
        "reservierung": ("Reservierung", "Reservierungen"), "team": ("Team", "Teams"),
        "kategorie": ("Kategorie", "Kategorien")}


@dataclass
class Eintrag:
    """Was ein Vorgang insgesamt an einem Objekt geändert hat."""
    art: str
    nr: int
    aktion: str
    division_id: int | None
    vorher: dict
    nachher: dict
    #: Letzte Zeile im Protokoll; trennt Objekte, deren Nummer nach dem Löschen neu vergeben wurde.
    zeile: int

    def gruppen(self):
        return [g for g, felder in GRUPPEN[self.art].items() if felder[0] in self.nachher]


@dataclass
class Vorgang:
    kennung: str
    am: datetime
    konto_id: int | None
    nimmt_zurueck: str | None
    eintraege: list = field(default_factory=list)
    zurueckgenommen: bool = False
    #: Gelöschte Reservierungen, deren Termin ein neues Spiel übernommen hat.
    eingeloest: list = field(default_factory=list)


def _fasse_zusammen(zeilen):
    """Mehrere Zeilen zu einem Objekt werden eine: von ganz vorher bis ganz nachher."""
    eintraege, offen = [], {}
    for z in zeilen:
        schluessel = z.art, z.objekt_id
        neu = Eintrag(z.art, z.objekt_id, z.aktion, z.division_id, dict(z.vorher or {}), dict(z.nachher or {}), z.id)
        alt = offen.get(schluessel)
        if alt is None or alt.aktion == "geloescht" or z.aktion == "angelegt":
            eintraege.append(neu)
            offen[schluessel] = neu
            continue
        alt.zeile = z.id
        if z.aktion == "geaendert":
            alt.nachher |= neu.nachher
            if alt.aktion == "geaendert":
                alt.vorher = neu.vorher | alt.vorher
        elif alt.aktion == "angelegt":
            eintraege.remove(alt)
            del offen[schluessel]
        else:
            alt.aktion, alt.vorher, alt.nachher = "geloescht", neu.vorher | alt.vorher, {}
    for e in list(eintraege):
        if e.aktion == "geaendert":
            for felder in GRUPPEN[e.art].values():
                if felder[0] in e.nachher and all(e.vorher[f] == e.nachher[f] for f in felder):
                    for f in felder:
                        del e.vorher[f], e.nachher[f]
            if not e.nachher:
                eintraege.remove(e)
    return eintraege


def _trenne_eingeloeste(eintraege, namen):
    """Hat ein Spiel seine Reservierung übernommen, ist deren Löschen keine eigene Nachricht."""
    spiele = {(e.division_id, namen.werte(e).get("round_label")) for e in eintraege
              if e.art == "spiel" and e.aktion != "geloescht"}
    eingeloest = [e for e in eintraege if e.art == "reservierung" and e.aktion == "geloescht"
                  and (e.division_id, e.vorher.get("label")) in spiele]
    return [e for e in eintraege if e not in eingeloest], eingeloest


def _baue(zeilen):
    je_vorgang = {}
    for z in zeilen:
        je_vorgang.setdefault(z.vorgang, []).append(z)
    namen = Namen([(z.art, z.objekt_id) for z in zeilen])
    vorgaenge = []
    for kennung, seine in je_vorgang.items():
        eintraege, eingeloest = _trenne_eingeloeste(_fasse_zusammen(seine), namen)
        if eintraege:
            letzte = seine[-1]
            vorgaenge.append((letzte.id, Vorgang(kennung, letzte.am, letzte.konto_id, letzte.nimmt_zurueck, eintraege,
                                                 eingeloest=eingeloest)))
    zurueck = {n for (n,) in Aenderung.query.with_entities(Aenderung.nimmt_zurueck).filter(
        Aenderung.nimmt_zurueck.in_(je_vorgang)).distinct()}
    for _id, v in vorgaenge:
        v.zurueckgenommen = v.kennung in zurueck
    return [v for _id, v in sorted(vorgaenge, key=lambda t: -t[0])], namen


def lade(division_id=None, objekt=None, vor=None):
    """(Vorgänge, Namen, ab wo es ältere gibt), neueste zuerst.

    `objekt` ist (art, nummer). Ausgewählt werden ganze Vorgänge, in denen etwas davon vorkommt.
    """
    letzte = func.max(Aenderung.id)
    treffer = Aenderung.query.with_entities(Aenderung.vorgang)
    if division_id is not None:
        treffer = treffer.filter(Aenderung.division_id == division_id)
    if objekt:
        treffer = treffer.filter(Aenderung.art == objekt[0], Aenderung.objekt_id == objekt[1])
    auswahl = (Aenderung.query.with_entities(Aenderung.vorgang, letzte)
               .filter(Aenderung.vorgang.in_(treffer)).group_by(Aenderung.vorgang))
    if vor is not None:
        auswahl = auswahl.having(letzte < vor)
    gefunden = auswahl.order_by(letzte.desc()).limit(JE_SEITE + 1).all()
    seite = gefunden[:JE_SEITE]
    zeilen = Aenderung.query.filter(Aenderung.vorgang.in_([v for v, _l in seite])).order_by(Aenderung.id).all()
    return *_baue(zeilen), seite[-1][1] if len(gefunden) > JE_SEITE else None


def finde(kennung):
    """(Vorgang oder None, Namen)"""
    vorgaenge, namen = _baue(Aenderung.query.filter_by(vorgang=kennung).order_by(Aenderung.id).all())
    return (vorgaenge[0] if vorgaenge else None), namen


class Namen:
    """Setzt zu den gespeicherten Nummern die heutigen Namen ein, auch bei Gelöschtem."""

    def __init__(self, objekte):
        nummern = {}
        for art, nr in objekte:
            nummern.setdefault(art, set()).add(nr)
        self._objekte = {(art, o.id): o for art, ids in nummern.items()
                         for o in ARTEN[art].query.filter(ARTEN[art].id.in_(ids))}
        self._geloescht = {}
        gefragt = or_(Aenderung.art == "team", Aenderung.objekt_id.in_({nr for _art, nr in objekte}))
        for z in Aenderung.query.filter(Aenderung.aktion == "geloescht", gefragt).order_by(Aenderung.id):
            self._geloescht.setdefault((z.art, z.objekt_id), []).append((z.id, z.vorher))
        self._teams = {t.id: t.name for t in Team.query}
        self._kategorien = {d.id: d.name for d in Division.query}
        self._konten = {u.id: u.username for u in User.query}
        self._spieler = {}

    def objekt(self, eintrag):
        """Das Spiel, Team usw., solange es noch dasselbe ist; sonst None."""
        if any(zeile >= eintrag.zeile for zeile, _w in self._geloescht.get((eintrag.art, eintrag.nr), [])):
            return None
        return self._objekte.get((eintrag.art, eintrag.nr))

    def werte(self, eintrag):
        """Alle bekannten Angaben, für Gelöschtes die letzten vor dem Löschen."""
        objekt = self.objekt(eintrag)
        if objekt is not None:
            return stand(objekt, eintrag.art)
        return next((w for zeile, w in self._geloescht.get((eintrag.art, eintrag.nr), [])
                     if zeile >= eintrag.zeile), {**eintrag.vorher, **eintrag.nachher})

    def konto(self, vorgang):
        return self._konten.get(vorgang.konto_id, "Ohne Anmeldung")

    def _person(self, nr):
        if nr not in self._spieler:
            spieler = db.session.get(Player, nr)
            self._spieler[nr] = spieler.name if spieler else "gelöschter Spieler"
        return self._spieler[nr]

    def _personen(self, nummern):
        return " & ".join(self._person(nr) for nr in nummern if nr) or "–"

    def _team(self, nr):
        if nr is None:
            return "Freilos"
        if nr in self._teams:
            return self._teams[nr]
        geloescht = self._geloescht.get(("team", nr))
        return self._aufstellung(geloescht[-1][1]) if geloescht else "gelöschtes Team"

    def _aufstellung(self, werte):
        return self._personen(werte[f] for f in GRUPPEN["team"]["aufstellung"])

    def seiten(self, art, werte):
        if art == "freizeit":
            return (self._personen((werte["team1_player1_id"], werte["team1_player2_id"])),
                    self._personen((werte["team2_player1_id"], werte["team2_player2_id"])))
        return self._team(werte["team1_id"]), self._team(werte["team2_id"])

    def name(self, eintrag):
        werte, art = self.werte(eintrag), eintrag.art
        if art == "kategorie":
            return werte.get("name") or self._kategorien.get(eintrag.nr, "Gelöschte Kategorie")
        if art == "reservierung":
            text = ko_anzeige_name(werte.get("round_no"), werte.get("label"))
        elif art == "team":
            text = self._team(eintrag.nr)
        else:
            text = " vs. ".join(self.seiten(art, werte)) if "round_no" in werte else "Gelöschtes Spiel"
            if werte.get("is_ko"):
                text = f"{ko_anzeige_name(werte['round_no'], werte['round_label'])}, {text}"
        kategorie = self._kategorien.get(eintrag.division_id)
        return f"{text} ({kategorie})" if kategorie else text

    def _text(self, gruppe, eintrag, werte):
        if gruppe == "ergebnis":
            return self._ergebnis(eintrag, werte)
        if gruppe == "paarung":
            return " vs. ".join(self.seiten(eintrag.art, werte))
        if gruppe == "aufstellung":
            return self._aufstellung(werte)
        if gruppe == "rueckzug":
            return "zurückgezogen" if werte["zurueckgezogen_am"] else "spielt mit"
        beginn = werte["finale_start" if gruppe == "finale" else "start_time"]
        if beginn is None and not werte.get("court"):
            return "ohne Termin"
        return texte.wann_und_wo(beginn and datetime.fromisoformat(beginn), werte.get("court"))

    def _ergebnis(self, eintrag, werte):
        text = texte.format_score(SimpleNamespace(**werte)) or "ohne Ergebnis"
        sieger = {"team1": 0, "team2": 1}.get((werte["result_type"] or "").rpartition("_")[2])
        alles = {**self.werte(eintrag), **werte}
        if sieger is not None and "round_no" in alles:
            return f"{text}, Sieg für {self.seiten(eintrag.art, alles)[sieger]}"
        return text

    def zeilen(self, eintrag):
        """[(was, vorher, nachher)]; bei Angelegtem und Gelöschtem fehlt die andere Seite."""
        if eintrag.aktion == "geaendert":
            return [(_WAS[g][0], self._text(g, eintrag, eintrag.vorher), self._text(g, eintrag, eintrag.nachher))
                    for g in eintrag.gruppen()]
        werte = eintrag.vorher or eintrag.nachher
        gezeigt = [g for g, felder in GRUPPEN[eintrag.art].items() if g != "paarung"
                   and any(werte.get(f) not in (None, "normal") for f in felder)]
        texte_ = [(_WAS[g][0], self._text(g, eintrag, werte)) for g in gezeigt]
        return [(was, t, None) if eintrag.aktion == "geloescht" else (was, None, t) for was, t in texte_]


def _verb(eintrag, gruppe):
    if gruppe in ("paarung", "aufstellung"):
        return "geändert"
    felder = GRUPPEN[eintrag.art][gruppe]
    leer = [all(werte[f] in (None, "normal") for f in felder) for werte in (eintrag.vorher, eintrag.nachher)]
    if leer[1]:
        return "zurückgenommen" if gruppe == "rueckzug" else "entfernt"
    return ("eingetragen" if gruppe in ("ergebnis", "rueckzug") else "festgelegt") if leer[0] else "geändert"


def titel(vorgang):
    """„2 Ergebnisse eingetragen, 1 Spiel angelegt“; ohne Zahl, wenn es nur eines ist."""
    zaehler = Counter()
    for e in vorgang.eintraege:
        if e.aktion == "geaendert":
            zaehler.update((_WAS[g], _verb(e, g)) for g in e.gruppen())
        else:
            zaehler[_WER[e.art], "angelegt" if e.aktion == "angelegt" else "gelöscht"] += 1
    if sum(zaehler.values()) == 1:
        ((einzahl, _mehrzahl), verb), = zaehler
        return f"{einzahl} {verb}"
    return ", ".join(f"{n} {namen[n > 1]} {verb}" for (namen, verb), n in zaehler.items())
