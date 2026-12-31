"""„Weiter je Gruppe“ mit 2, 3 oder 4: Felder mit sechs und zwölf Teams und was die App sonst sagt."""
import json
import random
import re
from collections import Counter

import pytest

from tennis.extensions import db
from tennis.models import Division, Group, KoSlot, Match, Setting, Team
from tennis.routes.ko import _freilosfeld, generate_ko_matches, get_group_standings, ko_bracket_plan, tabellenabweichung
from tennis.wertung import endstand, phasen, weiterkommen
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _aktiv, _gruppenphase, _start
from tests.test_trostrunde_raenge import _spiele_zu_ende

FELDER = [(2, 3), (4, 3), (3, 4)]


def _kategorie(client, gruppen, breite, teams=None, offen=0):
    div = _division_mit_gruppen(gruppen, teams or breite, breite)
    _gruppenphase(div, offen=offen)
    _aktiv(client, div)
    return div


def _namen(*spiele):
    return [(m.team1.name, m.team2.name) for m in spiele]


def _runde(*nummern):
    db.session.expire_all()
    return Match.query.filter(Match.is_ko, Match.round_no.in_(nummern)).order_by(Match.round_no, Match.id).all()


def _team1_gewinnt(client, *nummern):
    for m in _runde(*nummern):
        client.post(f"/match/{m.id}", data={"result_type": "normal", "satz1score1": 6, "satz1score2": 1})


def test_zwei_gruppen_mit_je_drei(auth_client):
    div = _kategorie(auth_client, 2, 3)
    _start(auth_client, mit_platzierung="on")
    assert [t.name for t in phasen.freilose(div.id)] == ["T00", "T10"]
    assert _namen(*_runde(100)) == [("T11", "T02"), ("T01", "T12")]
    _team1_gewinnt(auth_client, 100)
    assert _namen(*_runde(101, 104)) == [("T00", "T11"), ("T10", "T01"), ("T02", "T12")]


def test_vier_gruppen_mit_je_drei(auth_client):
    div = _kategorie(auth_client, 4, 3)
    _start(auth_client, mit_platzierung="on")
    assert [t.name for t in phasen.freilose(div.id)] == ["T00", "T10", "T20", "T30"]
    assert _namen(*_runde(99)) == [("T11", "T32"), ("T01", "T22"), ("T31", "T12"), ("T21", "T02")]
    _team1_gewinnt(auth_client, 99)
    assert _namen(*_runde(100)) == [("T00", "T11"), ("T10", "T01"), ("T20", "T31"), ("T30", "T21")]
    assert _namen(*_runde(112, 113)) == [("T32", "T22"), ("T12", "T02")]
    assert not _runde(108, 109, 110, 111)


@pytest.mark.parametrize("gruppen, breite", FELDER)
@pytest.mark.parametrize("mehr", [0, 2])
@pytest.mark.parametrize("gleichmaessig", [{}, {"gleichmaessig": "on"}])
def test_jeder_platz_wird_ausgespielt(auth_client, gruppen, breite, mehr, gleichmaessig):
    div = _kategorie(auth_client, gruppen, breite, breite + mehr)
    for key, wert in (("start", "2026-08-15"), ("end", "2026-08-16")):
        db.session.add(Setting(key=f"tournament_{key}_date", value=wert))
    db.session.commit()
    seite = _start(auth_client, mit_platzierung="on", **gleichmaessig)
    assert "gescheitert" not in seite and "übersprungen" not in seite
    geplant = {s.label for s in KoSlot.query} | {m.round_label for m in _runde(99, 100)}
    assert geplant == {e["label"] for e in ko_bracket_plan(div, mit_platzierung=True)}
    _spiele_zu_ende(auth_client, random.Random(5))
    raenge = endstand.endplatzierungen(db.session.get(Division, div.id), mit_verein=False)
    anzahl = gruppen * (breite + mehr)
    assert [r.platz for r in raenge] == list(range(1, anzahl + 1)) and len({r.team for r in raenge}) == anzahl
    assert not KoSlot.query.count(), "jede Reservierung passt zu einem Spiel"
    if gruppen > 2 or not mehr:
        zahl = Counter(t for m in Match.query.filter(Match.round_no >= 99) for t in (m.team1_id, m.team2_id))
        assert min(zahl.values()) >= 2 and len(zahl) == anzahl


def test_achtelfinale_bei_drei_gruppen_ohne_gruppenduell(app):
    """Egal wie die Tabellen ausgehen: zwölf verschiedene Teams, im Achtelfinale niemand aus der eigenen Gruppe."""
    div = _division_mit_gruppen(3, 5, 4)
    spiele, wuerfel = _gruppenphase(div), random.Random(1)
    gruppe = {t.id: t.group_id for t in Team.query}
    for _ in range(25):
        for m in spiele:
            m.satz1score1, m.satz1score2 = wuerfel.choice([(6, wuerfel.randint(0, 4)), (wuerfel.randint(0, 4), 6)])
        db.session.commit()
        tabellen_ = get_group_standings(div.id)
        frei, paare = _freilosfeld(tabellen_, 4)
        feld = [z.team_id for z in frei] + [z.team_id for paar in paare for z in paar]
        assert sorted(feld) == sorted(z.team_id for t in tabellen_.values() for z in t[:4])
        assert {t[0].team_id for t in tabellen_.values()} <= {z.team_id for z in frei}
        assert all(gruppe[a.team_id] != gruppe[b.team_id] for a, b in paare)


def test_geaenderter_sieger_im_achtelfinale(auth_client):
    _kategorie(auth_client, 4, 3)
    _start(auth_client, mit_platzierung="on")
    _team1_gewinnt(auth_client, 99)
    spiel = _runde(99)[0]
    neu = {"result_type": "normal", "satz1score1": 1, "satz1score2": 6}
    seite = auth_client.post(f"/match/{spiel.id}", data=neu, follow_redirects=True).text
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]
    auth_client.post(f"/match/{spiel.id}", data={**neu, "bestaetigt": kennung})
    assert _namen(_runde(100)[0], _runde(112)[0]) == [("T00", "T32"), ("T11", "T22")]

    leer = {"result_type": "normal", "satz1score1": "", "satz1score2": ""}
    seite = auth_client.post(f"/match/{spiel.id}", data=leer, follow_redirects=True).text
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]
    auth_client.post(f"/match/{spiel.id}", data={**leer, "bestaetigt": kennung})
    assert not _runde(100, 112, 113)
    hinweise = {s.label: (s.team1_hint, s.team2_hint) for s in KoSlot.query}
    assert hinweise["Viertelfinale 1"] == ("1. " + Group.query.order_by(Group.name).first().name,
                                           "Sieger Achtelfinale 1")
    assert hinweise["Platz9-HF1"] == ("Verlierer Achtelfinale 1", "Verlierer Achtelfinale 2")


def test_nur_die_freilose_aendern_sich(auth_client):
    """Tauschen zwei Gruppensieger mit Freilos die Reihenfolge, muss es kein Spiel der ersten Runde betreffen."""
    div = _kategorie(auth_client, 3, 4)
    _start(auth_client)
    assert tabellenabweichung(div) is None
    vorher = json.loads(div.ko_freilose)
    div.ko_freilose = json.dumps([vorher[1], vorher[0], *vorher[2:]])
    grundlage = json.loads(div.ko_grundlage)
    grundlage["freilose"] = json.loads(div.ko_freilose)
    div.ko_grundlage = json.dumps(grundlage)
    db.session.commit()
    abweichung = tabellenabweichung(div)
    assert abweichung["zeilen"][0][0] == "Freilose" and not abweichung["gespielt"]
    auth_client.post("/ko/tabellenabgleich", data={
        "division_id": div.id, "stand": abweichung["stand"], "aktion": "anpassen"})
    db.session.expire_all()
    assert json.loads(div.ko_freilose) == vorher and tabellenabweichung(div) is None


def test_mein_spielplan_mit_freilos_im_achtelfinale(auth_client):
    div = _kategorie(auth_client, 4, 3)
    _start(auth_client, mit_platzierung="on")
    aussicht = weiterkommen.ausblick(Team.query.filter_by(name="T00").one())
    assert "im Achtelfinale ein Freilos" in aussicht["satz"] and "direkt im Viertelfinale" in aussicht["satz"]
    assert [r for r, _ in aussicht["wege"][0]["runden"]] == ["Viertelfinale", "Halbfinale", "Finale"]
    assert set(weiterkommen.kennzeichen(div).values()) == {weiterkommen.SICHER}


def test_wege_vor_der_auslosung_bei_drei_gruppen_mit_je_vier(auth_client):
    _kategorie(auth_client, 3, 4, 5)
    plaetze()
    auth_client.post("/ko/slots/reserve", data={"start_date": "2026-08-16", "start_time": "10:00",
                                                "duration": "60", "pause": "15"})

    def wege(name):
        return {(w["platz"], w["runden"][0][0]) for w in
                weiterkommen.ausblick(Team.query.filter_by(name=name).one())["wege"]}

    assert wege("T00") == {(f"Als {n} Gruppensieger", "Viertelfinale")
                           for n in ("bester", "zweitbester", "drittbester")}
    assert wege("T01") == {("Als bester Gruppenzweiter", "Viertelfinale"), ("Als Gruppenzweiter", "Achtelfinale")}
    assert wege("T03") == {("Als Gruppenvierter", "Achtelfinale")}


def test_baum_und_handy_zeigen_vier_freilose(auth_client):
    _kategorie(auth_client, 4, 3)
    _start(auth_client, mit_platzierung="on")
    seite = auth_client.get("/ko").text
    baum = seite[seite.index('id="koTree"'):seite.index("ko-mobile-view")]
    assert re.findall(r"(T\d\d)</span><span class=\"freilos-marke\">", baum) == ["T00", "T10", "T20", "T30"]
    assert "Sieger Achtelfinale 4" in baum
    assert len(re.findall(r"Weiter im Viertelfinale \d, ", seite)) == 4


@pytest.mark.parametrize("gruppen, teams, wert, gespeichert, meldung", [
    (2, 4, "3", 3, None),
    (4, 6, "4", 4, None),
    (3, 4, "3", 3, "geht „Weiter je Gruppe“ nur mit 2 oder 4"),
    (8, 4, "4", 4, "geht „Weiter je Gruppe“ nur mit 2."),
    (4, 3, "4", 4, "Es sollen 4 Teams je Gruppe weiterkommen, aber Gruppe A hat nur 3"),
    (2, 4, "5", 4, None),
    (2, 4, "99", 8, "Es sollen 8 Teams"),
    (6, 4, "2", 2, "nur mit zwei, drei, vier oder acht Gruppen"),
])
def test_einstellung_sagt_ob_es_geht(auth_client, gruppen, teams, wert, gespeichert, meldung):
    div = _division_mit_gruppen(gruppen, teams)
    seite = auth_client.post(f"/divisions/{div.id}/ko-per-group", data={"ko_per_group": wert},
                             follow_redirects=True).text
    assert db.session.get(Division, div.id).ko_per_group == gespeichert
    assert ("So entsteht keine Endrunde" in seite) == bool(meldung) and (meldung or "") in seite


def test_ohne_gruppen_kein_hinweis(auth_client):
    div = Division(name="Neu")
    db.session.add(div)
    db.session.commit()
    assert phasen.endrunde_hindernis(div) is None


@pytest.mark.parametrize("gruppen, teams, breite, grund", [
    (2, 3, 4, "aber Gruppe A hat nur 3"), (3, 5, 3, "nur mit 2 oder 4"), (6, 3, 2, "nur mit zwei, drei")])
@pytest.mark.parametrize("extra", [{}, {"gleichmaessig": "on"}, {"alle_kategorien": "on"}])
def test_unpassende_gruppen_reservieren_nichts(auth_client, gruppen, teams, breite, grund, extra):
    div = _kategorie(auth_client, gruppen, breite, teams)
    seite = _start(auth_client, **extra)
    assert grund in seite
    assert not KoSlot.query.count() and not Match.query.filter(Match.is_ko).count()
    assert ko_bracket_plan(div) == [] and generate_ko_matches(get_group_standings(div.id), breite) == []


def test_uebersprungene_kategorie_nennt_den_grund(auth_client):
    gut = _kategorie(auth_client, 2, 2, 3)
    _kategorie(auth_client, 3, 3, 4)
    _aktiv(auth_client, gut)
    seite = _start(auth_client, alle_kategorien="on")
    assert "ohne Tableau übersprungen: Kat3 (Bei 3 Gruppen geht" in seite


def test_trostrunde_bei_drei_aufsteigern_spielt_je_gruppenrang(auth_client):
    """Ein Feld über Kreuz gäbe es nur mit gerader Zahl von Aufsteigern."""
    assert phasen.trostfelder([6, 6], 3) == 0
    _kategorie(auth_client, 2, 3, 6)
    _start(auth_client, mit_platzierung="on")
    spiele = Match.query.filter(~Match.is_ko, Match.round_no >= 200)
    assert sorted(sorted(paar) for paar in _namen(*spiele)) == [["T03", "T13"], ["T04", "T14"], ["T05", "T15"]]
