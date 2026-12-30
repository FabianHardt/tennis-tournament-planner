from urllib.parse import urlparse

from flask import request


def eigenes_ziel(ziel, ersatz):
    """`ziel`, wenn es auf diese Anwendung zeigt, sonst `ersatz`."""
    # Browser lesen "\\" als "/" und überspringen Steuerzeichen: "/\\boese.de" führt
    # damit nach außen, obwohl urlparse darin einen eigenen Pfad sieht.
    if not ziel or "\\" in ziel or any(ord(z) < 32 for z in ziel) or ziel.startswith("//"):
        return ersatz
    # Nur volle Adressen und absolute Pfade: "http:boese.de" lesen Browser auf einer
    # https-Seite als fremden Host, urlparse dagegen als Pfad.
    voll = urlparse(ziel)
    eigen = voll.scheme in ("http", "https") and voll.netloc == request.host
    return ziel if eigen or ziel.startswith("/") else ersatz


GESCHLECHT_JE_DISZIPLIN = {
    "Herren Einzel": "Mann", "Herren Doppel": "Mann",
    "Damen Einzel": "Frau", "Damen Doppel": "Frau",
}


def nach_geschlecht(spieler):
    """(Männer, Frauen, ohne Angabe) – Grundlage für alle Mixed-Paarungen."""
    spieler = list(spieler)
    return ([p for p in spieler if p.gender == "Mann"],
            [p for p in spieler if p.gender == "Frau"],
            [p for p in spieler if p.gender not in ("Mann", "Frau")])
