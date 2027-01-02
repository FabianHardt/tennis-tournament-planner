"""LK und Verein in der LK-Rangliste von nuLiga nachschlagen und mit dem Spieler vergleichen.

Gesucht wird nur nach dem Namen. nuLiga hat keine Schnittstelle, deshalb wird die Trefferseite gelesen.
"""
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tennis import vereine
from tennis.einstellungen import modus_aktiv
from tennis.models import angesehenes_archiv

ADRESSE = "https://tvm.liga.nu/cgi-bin/WebObjects/nuLigaTENDE.woa/wa/rankingListLKSearch"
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

    @property
    def lk_text(self):
        return "" if self.lk is None else f"{self.lk:.1f}".replace(".", ",")


def eingeschaltet():
    return modus_aktiv("nuliga_enabled") and not angesehenes_archiv()


def suche(vorname, nachname):
    """Alle Treffer zu genau diesem Namen, leer ohne Treffer."""
    daten = urlencode({"searchForLastname": nachname, "searchForFirstname": vorname, "searchForLicenceNr": "",
                       "federation": "TVM", "rankingListLKSearch": "Spieler suchen",
                       "WOSubmitAction": "rankingListLKSearch"}).encode()
    try:
        # Keinen eigenen User-Agent setzen.
        with urlopen(Request(ADRESSE, daten), timeout=ZEITLIMIT) as antwort:
            html = antwort.read(HOECHSTENS).decode("utf-8", "replace")
    except (OSError, HTTPException) as fehler:
        raise NichtErreichbar(str(fehler)) from fehler
    return lies(html)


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


def passende(player, treffer):
    """Nur der Treffer mit der gespeicherten ID-Nummer, sonst alle."""
    return [t for t in treffer if player.nuliga_id and t.nuliga_id == player.nuliga_id] or treffer


def abweichungen(player, treffer):
    """Was nicht mit unseren Angaben übereinstimmt, als Sätze. Eine andere LK zählt nicht, nuLiga ist aktueller."""
    saetze = []
    if player.nuliga_id and player.nuliga_id != treffer.nuliga_id:
        saetze.append(f"Andere ID-Nummer, bei uns steht {player.nuliga_id}.")
    if not player.birth_year:
        saetze.append("Bei uns fehlt der Jahrgang. Bitte prüfen, ob es dieselbe Person ist.")
    elif treffer.jahrgang and player.birth_year != treffer.jahrgang:
        saetze.append(f"Anderer Jahrgang, bei uns steht {player.birth_year}. Vielleicht ist es jemand anderes.")
    elif not treffer.jahrgang and not (player.nuliga_id and player.nuliga_id == treffer.nuliga_id):
        saetze.append("nuLiga nennt keinen Jahrgang. Bitte prüfen, ob es dieselbe Person ist.")
    if anderer_verein(player, treffer.verein):
        saetze.append(f"Anderer Verein, bei uns steht {player.club_name}." if player.club_name
                      else "Bei uns fehlt der Verein.")
    if player.lk is not None and treffer.lk is None:
        saetze.append(f"nuLiga nennt keine LK, bei uns steht {player.lk_text}.")
    return saetze


def anderer_verein(player, name):
    return bool(name) and not vereine.gleich(player.club_name or "", name)
