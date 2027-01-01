"""Welche Folien die Anzeigetafel in welcher Reihenfolge zeigt."""
from math import ceil

from tennis import kennzahlen
from tennis.anzeige import plaetze, uebersicht
from tennis.anzeige.texte import tag_label, WOCHENTAGE
from tennis.models import Division, Group, KoSlot, Match, SwissMatch, Team
from tennis.planung import vorgaben
from tennis.routes.ko import KO_ROUND_NO, ko_reiter
from tennis.wertung import endstand, ruhmeshalle, tabellen

SPIELE_JE_FOLIE = 4
TEAMS_JE_FOLIE = 6
ERGEBNISSE = 8
NAECHSTE = 4
ZAHLEN_JE_FOLIE = 4
TERMINE = 5

#: So viele andere Folien liegen zwischen zwei Mal „Jetzt und gleich“.
ABSTAND = 3

#: Auf der Startseite ja, auf dem Beamer nicht: stellt Verlierer oder das Alter eines Teams heraus.
NICHT_AUF_DER_TAFEL = {"kurz", "aeltestes_team", "juengstes_team"}


def tagesdaten():
    return uebersicht.heute_uebersicht(sicht=plaetze.fuer_besucher())


def stand(daten):
    """„14 von 24 gespielt“ für den Kopf der Tafel; None ohne Spiele."""
    if not daten["zeilen"]:
        return None
    return " · ".join(filter(None, [_tag(daten), f"{len(daten['erledigt'])} von {len(daten['zeilen'])} gespielt"]))


def folien(daten=None, rund=0):
    """Ein Durchlauf der Tafel als Liste von Folien.

    `rund` zählt, wie oft die Folie „Rund ums Turnier“ schon zu sehen war, und wählt die nächste aus.
    """
    sicht = plaetze.fuer_besucher()
    daten = daten or tagesdaten()
    neu = daten["erledigt"][:ERGEBNISSE]
    kategorien = Division.query.order_by(Division.id).all()

    andere = _ergebnisse(daten, neu)
    for kategorie in kategorien:
        andere += _stand(kategorie, daten, sicht, {z["match"] for z in neu})
    andere += _rund_ums_turnier(kategorien, daten, rund)
    return _verschraenke(_jetzt_und_gleich(daten, sicht), andere)


def _verschraenke(jetzt_folien, andere):
    if not jetzt_folien or not andere:
        return jetzt_folien or andere
    return [folie for i in range(0, len(andere), ABSTAND)
            for folie in jetzt_folien + andere[i:i + ABSTAND]]


def _seiten(typ, titel, zeilen, je_folie, **felder):
    # Gleichmäßig verteilt, damit am Ende keine Folie mit einer einzigen Zeile steht.
    groesse = ceil(len(zeilen) / ceil(len(zeilen) / je_folie)) if zeilen else 1
    teile = [zeilen[i:i + groesse] for i in range(0, len(zeilen), groesse)]
    return [{"typ": typ, "titel": titel, "zeilen": teil, "kategorie": None, "farbe": None, "info": None,
             "seite": f"{nr}/{len(teile)}" if len(teile) > 1 else None, **felder}
            for nr, teil in enumerate(teile, start=1)]


def _jetzt_und_gleich(daten, sicht):
    if not daten["anzeigetag"] or daten["anzeigetag"] < daten["heute"]:
        return []
    # Fehlen Ergebnisse, gelten ohne Aufruf auch längst beendete Spiele als laufend.
    laufend = daten["laufend"][-(len(vorgaben.turnier_plaetze()) or SPIELE_JE_FOLIE):]
    naechste = daten["kommend"]
    if naechste:
        # Gleichzeitig beginnende bleiben zusammen, sonst fehlte eines davon ohne Hinweis.
        letzter_beginn = naechste[:NAECHSTE][-1]["start_time"]
        naechste = [z for z in naechste if z["start_time"] <= letzter_beginn]
    zeilen = [{**z, "zeit": f"{'' if z['laeuft'] else sicht.ca}"
                            f"{z['laeuft_seit' if z['laeuft'] else 'start_time']:%H:%M}",
               "status": uebersicht.wann(z, daten["jetzt"])} for z in laufend + naechste]
    return _seiten("jetzt", "Jetzt und gleich", zeilen, SPIELE_JE_FOLIE, info=_tag(daten))


def _tag(daten):
    return None if daten["ist_heute"] else tag_label(daten["anzeigetag"])


def _ergebnisse(daten, neu):
    if not neu:
        return []
    return _seiten("ergebnisse", "Neue Ergebnisse", neu, SPIELE_JE_FOLIE, info=_tag(daten))


def _stand(kategorie, daten, sicht, schon_gezeigt):
    felder = {"kategorie": kategorie.name, "farbe": kategorie.color}
    spiele = Match.query.filter_by(division_id=kategorie.id, is_ko=True).order_by(Match.round_no, Match.id).all()
    if spiele:
        return _endrunde(kategorie, spiele, daten, sicht, schon_gezeigt, felder)
    if SwissMatch.query.filter_by(division_id=kategorie.id).first():
        zeilen = [{"platz": z["rank"], "team": z["anzeigename"], "spiele": z["played"], "punkte": z["points"],
                   "saetze": f"{z['set_wins']}:{z['set_losses']}"}
                  for z in tabellen.swiss_tabelle(kategorie.id)]
        return _seiten("tabelle", "Schweizer System", zeilen, TEAMS_JE_FOLIE, **felder)
    return _gruppen(kategorie, felder)


def _gruppen(kategorie, felder):
    gruppe_von = {t.id: t.group_id for t in Team.query.filter_by(division_id=kategorie.id)}
    stand = tabellen.compute_standings(division_id=kategorie.id)
    ergebnis = []
    for gruppe in Group.query.filter_by(division_id=kategorie.id).order_by(Group.id):
        zeilen = [{"platz": platz, "team": z.anzeigename, "spiele": z.played, "punkte": z.points,
                   "saetze": f"{z.set_wins}:{z.set_losses}"}
                  for platz, z in enumerate((z for z in stand if gruppe_von.get(z.team_id) == gruppe.id), start=1)]
        if len(zeilen) > 1:
            ergebnis += _seiten("tabelle", gruppe.name, zeilen, TEAMS_JE_FOLIE, **felder)
    return ergebnis


def _endrunde(kategorie, spiele, daten, sicht, schon_gezeigt, felder):
    runden = ko_reiter(kategorie, spiele, KoSlot.query.filter_by(division_id=kategorie.id).all())
    zeile_von = {z["match"]: z for z in daten["alle_zeilen"]}
    aktuell = next(i for i, runde in enumerate(runden) if runde["aktuell"])
    ergebnis = []
    for runde in runden[aktuell:aktuell + 2]:
        # Platzierungsspiele ohne Termin und Paarung stehen noch nicht fest.
        partien = runde["haupt"] + [s for s in runde["neben"] if s["match"] or s["reservierung"]]
        zeilen = [_endrundenspiel(s, zeile_von.get(s["match"]), daten, sicht, schon_gezeigt) for s in partien]
        ergebnis += _seiten("endrunde", runde["titel"], zeilen, SPIELE_JE_FOLIE, **felder)
    return ergebnis


def _endrundenspiel(spiel, zeile, daten, sicht, schon_gezeigt):
    if zeile is None:
        team1, team2 = spiel["teams"] or ("–", "–")
        zeile = {"team1": team1, "team2": team2, "winner": None, "score": None, "laeuft": False,
                 "match": spiel["match"]}
    if zeile["score"]:
        # Jedes Ergebnis steht nur einmal je Durchlauf.
        status = "gespielt" if spiel["match"] in schon_gezeigt else None
    elif zeile["laeuft"]:
        status = uebersicht.wann(zeile, daten["jetzt"])
    elif spiel["start_time"]:
        beginn = spiel["start_time"]
        tag = "" if beginn.date() == daten["heute"] else f"{WOCHENTAGE[beginn.weekday()][:2]}, {beginn:%d.%m.} "
        status = f"{tag}{sicht.ca}{beginn:%H:%M} Uhr"
    else:
        status = "Termin offen"
    return {**zeile, "label": spiel["name"], "status": status}


def _rund_ums_turnier(kategorien, daten, rund):
    """Höchstens eine Folie je Durchlauf. Am Tag eines Finales gehen die Sieger vor."""
    sieger = _sieger(kategorien)
    finaltag = any(z["match"].round_no == KO_ROUND_NO["Finale"] and getattr(z["match"], "is_ko", False)
                   and z["tag"] == daten["heute"] for z in daten["alle_zeilen"])
    auswahl = sieger if sieger and finaltag else sieger + _termine(daten)
    # Aus jeder dieser Listen kommt je Runde nur eine Folie, sonst verdrängten sie die übrigen.
    reihen = [] if sieger and finaltag else [r for r in (_zahlen(daten["jetzt"]), _ruhmeshalle()) if r]
    anzahl = len(auswahl) + len(reihen)
    if not anzahl:
        return []
    runde, stelle = divmod(rund, anzahl)
    if stelle < len(auswahl):
        return [auswahl[stelle]]
    reihe = reihen[stelle - len(auswahl)]
    return [reihe[runde % len(reihe)]]


def _sieger(kategorien):
    ergebnis = []
    for kategorie in kategorien:
        podest = [p for p in endstand.endplatzierungen(kategorie, mit_verein=False)
                  if p.platz <= 3 and not p.vorlaeufig]
        if podest and podest[0].platz == 1:
            ergebnis += _seiten("sieger", "Sieger", podest, len(podest),
                                kategorie=kategorie.name, farbe=kategorie.color)
    return ergebnis


def _ruhmeshalle():
    if not ruhmeshalle.eingeschaltet():
        return []
    return [folie for jahrgang in ruhmeshalle.jahrgaenge() for kategorie, podest in jahrgang.kategorien
            for folie in _seiten("ruhmeshalle", "Ruhmeshalle", [{"platz": p, "team": namen} for p, namen in podest],
                                 len(podest), kategorie=kategorie, info=jahrgang.titel)]


def _termine(daten):
    kommend = [t for t in kennzahlen.termine(daten["jetzt"]) if not t["vorbei"]][:TERMINE]
    fenster = vorgaben.get_tournament_day_window(daten["jetzt"]) if daten["ist_heute"] else None
    spielzeit = f"{fenster[0]:%H:%M} bis {fenster[1]:%H:%M} Uhr" if fenster else None
    if not kommend and not spielzeit:
        return []
    return _seiten("termine", "Termine", kommend or [{"text": "Spielzeit heute", "datum": spielzeit}], TERMINE,
                   info=f"heute {spielzeit}" if kommend and spielzeit else None)


def _zahlen(jetzt):
    karten = [k for k in kennzahlen.kennzahlen(jetzt) if k["key"] not in NICHT_AUF_DER_TAFEL]
    return _seiten("zahlen", "Zahlen zum Turnier", karten, ZAHLEN_JE_FOLIE, seite=None)
