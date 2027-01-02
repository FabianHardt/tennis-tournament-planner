"""LK und Verein in der LK-Rangliste von nuLiga nachschlagen und mit dem Spieler vergleichen.

Gesucht wird nur nach ID-Nummer oder Name, zuerst beim Verband des Vereins. nuLiga hat keine Schnittstelle, deshalb
wird die Trefferseite gelesen. Ähnlich geschriebene Namen kennt nur die Spielersuche auf tvm-tennis.de.
"""
import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tennis import vereine
from tennis.einstellungen import modus_aktiv
from tennis.models import angesehenes_archiv

ADRESSE = "https://{}.liga.nu/cgi-bin/WebObjects/nuLigaTENDE.woa/wa/rankingListLKSearch"
#: Verbände (`Verein.verband`), deren LK-Rangliste sich so abfragen lässt.
VERBAENDE = ("TVM", "WTV", "BTV")
AEHNLICHE = "https://tvm-tennis.de/api/getPlayers"
SPALTEN = {"name": "Name, Vorname", "nuliga_id": "ID-Nummer", "verein": "Verein", "lk": "LK"}
ZEITLIMIT = 10
HOECHSTENS = 2_000_000


class NichtErreichbar(Exception):
    """nuLiga antwortet nicht oder anders als erwartet."""


@dataclass(frozen=True)
class Treffer:
    name: str
    jahrgang: int | None
    nuliga_id: str
    verein: str
    lk: float | None
    weitere: tuple = ()  # Vereine, bei denen dieselbe Person auch gemeldet ist
    nachname: str = ""  # nur bei ähnlichen Namen

    @property
    def vereine(self):
        return tuple(v for v in (self.verein, *self.weitere) if v)

    @property
    def vorname(self):
        return self.name.removesuffix(self.nachname).strip()

    @property
    def lk_text(self):
        return "" if self.lk is None else f"{self.lk:.1f}".replace(".", ",")


@dataclass(frozen=True)
class Fund:
    treffer: list
    aehnlich: bool = False  # nur ähnlich geschriebene Namen
    hinweis: str = ""


def eingeschaltet():
    return modus_aktiv("nuliga_enabled") and not angesehenes_archiv()


def finde(player):
    """Treffer über die gespeicherte ID-Nummer, sonst über den Namen, sonst ähnlich geschriebene Namen."""
    eigener = player.verein.verband if player.verein else None
    verbaende = list(dict.fromkeys(v for v in (eigener, "TVM") if v in VERBAENDE))
    fragen = [{"nummer": player.nuliga_id}] if player.nuliga_id else []
    fragen.append({"vorname": player.first_name, "nachname": player.last_name})
    for frage in fragen:
        for verband in verbaende:
            treffer = suche(verband, **frage)
            if treffer:
                return Fund(treffer)
    hinweis = (f"Der Verein gehört zum Verband {eigener}, dort kann die App nicht suchen."
               if eigener and eigener not in VERBAENDE else "")
    try:
        return Fund(aehnliche(player), True, hinweis)
    except NichtErreichbar:
        return Fund([], True, f"{hinweis} Nach ähnlichen Namen konnte die App gerade nicht suchen.".strip())


def suche(verband, vorname="", nachname="", nummer=""):
    """Alle Treffer zu genau diesem Namen oder dieser ID-Nummer, leer ohne Treffer."""
    daten = urlencode({"searchForLastname": nachname, "searchForFirstname": vorname, "searchForLicenceNr": nummer,
                       "federation": verband, "rankingListLKSearch": "Spieler suchen",
                       "WOSubmitAction": "rankingListLKSearch"}).encode()
    return _je_person(lies(_hole(Request(ADRESSE.format(verband.lower()), daten))))


def _hole(anfrage):
    try:
        # Keinen eigenen User-Agent setzen.
        with urlopen(anfrage, timeout=ZEITLIMIT) as antwort:
            return antwort.read(HOECHSTENS).decode("utf-8", "replace")
    except (OSError, HTTPException) as fehler:
        raise NichtErreichbar(str(fehler)) from fehler


def _je_person(treffer):
    """Wer in mehreren Vereinen gemeldet ist, steht mehrfach mit derselben ID-Nummer in der Liste."""
    personen = {}
    for nr, t in enumerate(treffer):
        schluessel = t.nuliga_id or nr
        erster = personen.get(schluessel)
        personen[schluessel] = replace(erster, weitere=(*erster.weitere, t.verein)) if erster else t
    return list(personen.values())


def aehnliche(player):
    """Ähnlich geschriebene Namen beim TVM, bei denen Jahrgang oder Verein passt."""
    html = _hole(Request(AEHNLICHE + "?" + urlencode({
        "firstname": player.first_name, "lastname": player.last_name, "region": "DE.WE.TVM", "phoneticSearch": "true",
        "firstResult": 0, "maxResults": 10})))
    try:
        treffer = [_aehnlicher(p) for p in json.loads(html)["playerAbbr"] or []]
    except (ValueError, KeyError, TypeError, AttributeError) as fehler:
        raise NichtErreichbar("unbekannter Aufbau der Spielersuche") from fehler
    return [t for t in treffer if t.nuliga_id and (t.jahrgang and t.jahrgang == player.birth_year
                                                   or player.club_name and not anderer_verein(player, t))]


def _aehnlicher(p):
    # Mitternacht in Deutschland steht dort als 22 oder 23 Uhr UTC am Vortag.
    geboren = p.get("birthDate")
    jahrgang = (datetime.fromisoformat(geboren) + timedelta(hours=2)).year if geboren else None
    lk, nummer, nachname = p.get("fedRank"), str(p.get("licenceNr") or ""), p["lastname"].strip()
    return Treffer(f"{p['firstname'].strip()} {nachname}", jahrgang, nummer if nummer.isascii() and nummer.isdigit() else "",
                   " ".join((p.get("clubName") or "").split()),
                   float(lk) if isinstance(lk, (int, float)) and 1 <= lk <= 25 else None, nachname=nachname)


class _Tabelle(HTMLParser):
    """Zellen der Trefferliste (`table.result-set`), je Zeile eine Liste."""

    def __init__(self):
        super().__init__()
        self.zeilen, self.drin, self.zelle = [], False, None

    def handle_starttag(self, tag, attrs):
        if tag == "table" and "result-set" in (dict(attrs).get("class") or "").split():
            self.drin = True
        elif self.drin and tag == "tr":
            self.zeilen.append([])
        elif self.drin and tag in ("td", "th") and self.zeilen:
            self.zelle = []

    def handle_endtag(self, tag):
        if tag == "table":
            self.drin = False
        elif tag in ("td", "th") and self.zelle is not None:
            self.zeilen[-1].append(" ".join("".join(self.zelle).split()))
            self.zelle = None

    def handle_data(self, data):
        if self.zelle is not None:
            self.zelle.append(data)


def lies(html):
    tabelle = _Tabelle()
    tabelle.feed(html)
    if not tabelle.zeilen:
        if "keine Treffer" in html:
            return []
        raise NichtErreichbar("weder Treffer noch „keine Treffer“")
    kopf, *zeilen = tabelle.zeilen
    try:
        wo = {feld: kopf.index(titel) for feld, titel in SPALTEN.items()}
        return [_treffer({feld: zeile[nr] for feld, nr in wo.items()}) for zeile in zeilen if zeile]
    except (ValueError, IndexError) as fehler:
        raise NichtErreichbar("unbekannter Aufbau der Trefferliste") from fehler


def _treffer(zeile):
    nachname, vorname, jahrgang = re.fullmatch(r"([^,]*),?\s*(.*?)\s*(?:\((\d{4})\))?", zeile["name"]).groups()
    lk = re.fullmatch(r"(?:LK\s*)?(\d{1,2}(?:,\d)?)", zeile["lk"])
    return Treffer(f"{vorname} {nachname}".strip(), int(jahrgang) if jahrgang else None, zeile["nuliga_id"],
                   zeile["verein"], float(lk[1].replace(",", ".")) if lk else None)


def abweichungen(player, treffer):
    """Was nicht mit unseren Angaben übereinstimmt, als Sätze. Eine andere LK zählt nicht, nuLiga ist aktueller."""
    saetze = []
    if treffer.nachname:
        saetze.append(f"Andere Schreibweise, bei uns steht {player.name}.")
    if player.nuliga_id and player.nuliga_id != treffer.nuliga_id:
        saetze.append(f"Andere ID-Nummer, bei uns steht {player.nuliga_id}.")
    if not player.birth_year:
        saetze.append("Bei uns fehlt der Jahrgang. Bitte prüfen, ob es dieselbe Person ist.")
    elif treffer.jahrgang and player.birth_year != treffer.jahrgang:
        saetze.append(f"Anderer Jahrgang, bei uns steht {player.birth_year}. Vielleicht ist es jemand anderes.")
    elif not treffer.jahrgang and not (player.nuliga_id and player.nuliga_id == treffer.nuliga_id):
        saetze.append("nuLiga nennt keinen Jahrgang. Bitte prüfen, ob es dieselbe Person ist.")
    if anderer_verein(player, treffer):
        saetze.append(f"Anderer Verein, bei uns steht {player.club_name}." if player.club_name
                      else "Bei uns fehlt der Verein.")
    if player.lk is not None and treffer.lk is None:
        saetze.append(f"nuLiga nennt keine LK, bei uns steht {player.lk_text}.")
    return saetze


def anderer_verein(player, treffer):
    """Ob keiner der Vereine des Treffers unserer ist."""
    return bool(treffer.vereine) and not any(vereine.gleich(player.club_name or "", v) for v in treffer.vereine)
