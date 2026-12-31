"""Endrunde aus drei Gruppen: sechs Teams, zwei Freilose, die übrigen spielen je Gruppenplatz jeder gegen jeden."""
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from tennis.extensions import db
from tennis.models import Division, Group, KoSlot, Match, Setting, Team
from tennis.planung.terminpruefung import Plan
from tennis.routes.ko import ko_bracket_plan, tabellenabweichung, trost_paarungen
from tennis.wertung import endstand, phasen, tabellen, weiterkommen
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _aktiv, _gruppenphase, _start

SAMSTAG = date(2026, 8, 15)


def _team(name):
    return Team.query.filter_by(name=name).one().id


def _paarung(label):
    db.session.expire_all()
    m = Match.query.filter_by(round_label=label).first()
    return m and tuple(db.session.get(Team, t).name for t in (m.team1_id, m.team2_id))


def _freilose(div):
    return [t.name for t in phasen.freilose(div.id)]


def _ergebnis(client, label, sieger, **extra):
    m = Match.query.filter_by(round_label=label).one()
    punkte = (6, 1) if m.team1_id == _team(sieger) else (1, 6)
    return client.post(f"/match/{m.id}", follow_redirects=True, data={
        "result_type": "normal", "satz1score1": punkte[0], "satz1score2": punkte[1], **extra}).text


@pytest.fixture()
def drei_gruppen(auth_client):
    """Gruppensieger der Reihe nach: T10, T00, T20. Zweite: T11, T01, T21."""
    div = _division_mit_gruppen(3, 3)
    verloren = {f"Gruppe {g}": n for g, n in (("A", 2), ("B", 0), ("C", 4))}
    for m in _gruppenphase(div):
        n = verloren[m.team1.group.name]
        m.satz1score1, m.satz1score2 = (6, n) if m.satz1score1 else (n, 6)
    db.session.commit()
    _aktiv(auth_client, div)
    return div


def test_die_zwei_besten_gruppensieger_haben_ein_freilos(auth_client, drei_gruppen):
    seite = _start(auth_client, mit_platzierung="on")
    assert "übersprungen" not in seite and "gescheitert" not in seite
    assert _freilose(drei_gruppen) == ["T10", "T00"]
    assert _paarung("Viertelfinale 1") == ("T01", "T21")
    assert _paarung("Viertelfinale 2") == ("T20", "T11"), "nicht gegen den Zweiten der eigenen Gruppe"
    trost = Match.query.filter(Match.round_no.between(210, 299)).all()
    assert {t for m in trost for t in (m.team1.name, m.team2.name)} == {"T02", "T12", "T22"}
    assert phasen.platzierungsbereiche(drei_gruppen.id) == {"trost": (7, 9)}
    assert all(m.start_time and m.court for m in Match.query.filter(Match.round_no >= 99))
    assert {s.label for s in KoSlot.query} == {"Halbfinale 1", "Halbfinale 2", "Finale", "Spiel um Platz 3",
                                               "Spiel um Platz 5"}


def test_bis_zum_letzten_platz(auth_client, drei_gruppen):
    _start(auth_client, mit_platzierung="on")
    _ergebnis(auth_client, "Viertelfinale 1", "T01")
    assert _paarung("Halbfinale 1") is None
    _ergebnis(auth_client, "Viertelfinale 2", "T11")
    assert _paarung("Halbfinale 1") == ("T10", "T01") and _paarung("Halbfinale 2") == ("T00", "T11")
    assert _paarung("Spiel um Platz 5") == ("T21", "T20")
    for label, sieger in (("Halbfinale 1", "T10"), ("Halbfinale 2", "T00"), ("Finale", "T00"),
                          ("Spiel um Platz 3", "T11"), ("Spiel um Platz 5", "T20")):
        _ergebnis(auth_client, label, sieger)
    for m in Match.query.filter(Match.round_no >= 210):
        m.satz1score1, m.satz1score2 = (6, 0) if m.team1_id < m.team2_id else (0, 6)
    db.session.commit()

    raenge = endstand.endplatzierungen(drei_gruppen, mit_verein=False)
    erwartet = ["T00", "T10", "T11", "T01", "T20", "T21", "T02", "T12", "T22"]
    assert [(r.platz, r.team) for r in raenge] == [
        (i, Team.query.filter_by(name=n).one().name) for i, n in enumerate(erwartet, 1)]
    assert not any(r.vorlaeufig for r in raenge) and not KoSlot.query.count()


@pytest.mark.parametrize("teams", [3, 4, 5, 6])
def test_uebrige_teams_spielen_um_eigene_plaetze_ohne_wiedersehen(auth_client, teams):
    div = _division_mit_gruppen(3, teams)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    _start(auth_client, mit_platzierung="on")
    spiele = Match.query.filter(Match.round_no >= 200).all()
    assert {m.team1.group_id == m.team2.group_id for m in spiele} == {False}
    assert set(Counter(t for m in spiele for t in (m.team1_id, m.team2_id)).values()) == {2}
    assert list(phasen.trostgruppen_bereiche(div.id).values()) == [
        (7 + 3 * i, 9 + 3 * i) for i in range(teams - 2)]
    # Der Letzte der Dritten steht vor dem Ersten der Vierten, auch mit weniger Punkten.
    for m in spiele:
        m.satz1score1, m.satz1score2 = (6, 0) if m.team1_id < m.team2_id else (0, 6)
    db.session.commit()
    hinten = [r.team for r in endstand.endplatzierungen(div, mit_verein=False) if r.platz >= 7]
    assert hinten == [f"T{g}{platz}" for platz in range(2, teams) for g in range(3)]


def test_verschieden_grosse_gruppen_zaehlen_je_spiel(app):
    div = _division_mit_gruppen(3, 4)
    db.session.delete(Team.query.filter_by(name="T03").one())
    db.session.commit()
    for m in _gruppenphase(div):
        # A mit zwei Spielen 6:1, B mit drei Spielen 6:2, C 6:3: nach Summe läge B vorn.
        n = {"A": 1, "B": 2, "C": 3}[m.team1.group.name[-1]]
        m.satz1score1, m.satz1score2 = (6, n) if m.satz1score1 else (n, 6)
    db.session.commit()
    from tennis.routes.ko import _freilose_laut_tabelle, get_group_standings
    assert json.loads(_freilose_laut_tabelle(get_group_standings(div.id), 2)) == [_team("T00"), _team("T10")]


@pytest.mark.parametrize("groessen, erwartet", [
    ((4, 3, 3), [["T02", "T12", "T22", "T03"]]),
    ((4, 4, 3), [["T02", "T12", "T22"], ["T03", "T13"]]),
    ((4, 4, 4, 3), [["T02", "T12", "T22", "T32"], ["T03", "T13", "T23"]]),
])
def test_trostgruppen_bei_verschieden_grossen_gruppen(app, groessen, erwartet):
    div = _division_mit_gruppen(len(groessen), 4)
    for i, n in enumerate(groessen):
        if n == 3:
            db.session.delete(Team.query.filter_by(name=f"T{i}3").one())
    db.session.commit()
    _gruppenphase(div)
    gruppen = {}
    for runde, _label, a, b in trost_paarungen({
            g.name: tabellen.compute_standings(div.id, [t.id for t in Team.query.filter_by(group_id=g.id)])
            for g in Group.query}):
        gruppen.setdefault((runde - 210) // 10, set()).update((a, b))
    assert list(gruppen.values()) == [{_team(n) for n in g} for g in erwartet]


def test_geaenderter_sieger_im_viertelfinale(auth_client, drei_gruppen):
    _start(auth_client, mit_platzierung="on")
    _ergebnis(auth_client, "Viertelfinale 1", "T01")
    _ergebnis(auth_client, "Viertelfinale 2", "T20")
    seite = _ergebnis(auth_client, "Viertelfinale 2", "T11")
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', seite)
    assert kennung, "die App fragt nach"
    _ergebnis(auth_client, "Viertelfinale 2", "T11", bestaetigt=kennung[1])
    assert _paarung("Halbfinale 2") == ("T00", "T11")
    assert set(_paarung("Spiel um Platz 5")) == {"T21", "T20"}


def test_entferntes_ergebnis_reserviert_mit_platzhalter(auth_client, drei_gruppen):
    _start(auth_client, mit_platzierung="on")
    _ergebnis(auth_client, "Viertelfinale 1", "T01")
    _ergebnis(auth_client, "Viertelfinale 2", "T20")
    m = Match.query.filter_by(round_label="Viertelfinale 2").one()
    leer = {"result_type": "normal", "satz1score1": "", "satz1score2": ""}
    seite = auth_client.post(f"/match/{m.id}", data=leer, follow_redirects=True).text
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]
    auth_client.post(f"/match/{m.id}", data={**leer, "bestaetigt": kennung}, follow_redirects=True)
    assert _paarung("Halbfinale 1") is None and _paarung("Spiel um Platz 5") is None
    slot = KoSlot.query.filter_by(label="Halbfinale 2").one()
    assert (slot.team1_hint, slot.team2_hint) == ("Zweitbester Gruppensieger", "Sieger Viertelfinale 2")
    _ergebnis(auth_client, "Viertelfinale 2", "T11")
    assert _paarung("Halbfinale 2") == ("T00", "T11")


def test_von_hand_eingesetztes_team_gibt_sein_freilos_ab(auth_client, drei_gruppen):
    _start(auth_client)
    vf1, vf2 = Match.query.filter_by(round_no=100).order_by(Match.id)
    auth_client.post("/ko/reassign", data={
        f"team1_{vf1.id}": vf1.team1_id, f"team2_{vf1.id}": vf1.team2_id,
        f"team1_{vf2.id}": _team("T10"), f"team2_{vf2.id}": vf2.team2_id})
    db.session.expire_all()
    assert _freilose(drei_gruppen) == ["T20", "T00"]
    assert "Freilos in der ersten Runde" in auth_client.get("/ko").text


@pytest.mark.parametrize("aktion, freilose", [("anpassen", ["T00", "T10"]), ("lassen", ["T10", "T00"])])
def test_spaetes_gruppenergebnis_aendert_die_freilose(auth_client, drei_gruppen, aktion, freilose):
    _start(auth_client)
    for m in Match.query.filter(Match.round_no < 99):
        if m.team1.group.name == "Gruppe B":
            m.satz1score1, m.satz1score2 = (6, 3) if m.satz1score1 else (3, 6)
    db.session.commit()
    abweichung = tabellenabweichung(drei_gruppen)
    assert abweichung and not abweichung["gespielt"]
    auth_client.post("/ko/tabellenabgleich", data={
        "division_id": drei_gruppen.id, "stand": abweichung["stand"], "aktion": aktion})
    db.session.expire_all()
    assert _freilose(drei_gruppen) == freilose
    assert tabellenabweichung(drei_gruppen) is None


def test_mein_spielplan_nennt_freilos_und_weg(auth_client, drei_gruppen):
    _start(auth_client, mit_platzierung="on")
    frei, spielt = (Team.query.filter_by(name=n).one() for n in ("T10", "T01"))
    aussicht = weiterkommen.ausblick(frei)
    assert "Freilos" in aussicht["satz"]
    assert [r for r, _zeit in aussicht["wege"][0]["runden"]] == ["Halbfinale", "Finale"]
    assert weiterkommen.ausblick(spielt) is None
    kennzeichen = weiterkommen.kennzeichen(drei_gruppen)
    assert kennzeichen[frei.id] == weiterkommen.SICHER
    assert kennzeichen[_team("T02")] == weiterkommen.UNMOEGLICH
    _ergebnis(auth_client, "Viertelfinale 1", "T01")
    _ergebnis(auth_client, "Viertelfinale 2", "T20")
    assert weiterkommen.ausblick(frei) is None, "jetzt steht das Halbfinale im Spielplan"


def test_weg_vor_der_auslosung_nennt_alle_moeglichkeiten(auth_client, drei_gruppen):
    plaetze()
    auth_client.post("/ko/slots/reserve", data={"start_date": "2026-08-16", "start_time": "10:00",
                                                "duration": "60", "pause": "15"})
    erster = {w["platz"]: [r for r, _ in w["runden"]] for w in
              weiterkommen.ausblick(Team.query.filter_by(name="T00").one())["wege"]}
    assert erster == {"Als bester Gruppensieger": ["Halbfinale", "Finale"],
                      "Als zweitbester Gruppensieger": ["Halbfinale", "Finale"],
                      "Als drittbester Gruppensieger": ["Viertelfinale", "Halbfinale", "Finale"]}
    zweiter = weiterkommen.ausblick(Team.query.filter_by(name="T01").one())["wege"]
    assert zweiter and {w["platz"] for w in zweiter} == {"Als Gruppenzweiter"}


def test_reservierungen_haengen_an_allen_gruppenspielen(app):
    div = _division_mit_gruppen(3, 3)
    _gruppenphase(div, offen=9)
    beginn = datetime.now() + timedelta(days=2)
    for m in Match.query:
        m.start_time, m.court = beginn, "Platz 1"
    e = next(e for e in ko_bracket_plan(div) if e["label"] == "Halbfinale 1")
    db.session.add(KoSlot(division_id=div.id, start_time=beginn + timedelta(hours=5), court="Platz 1", **e))
    db.session.commit()
    plan = Plan()
    assert all([s.label for s in plan.folgespiele(m)] == ["Halbfinale 1"] for m in Match.query)


def test_seiten_zeigen_freilose_und_platzhalter(auth_client, drei_gruppen):
    _start(auth_client, mit_platzierung="on")
    seite = auth_client.get("/ko").text
    baum = seite[seite.index('id="koTree"'):seite.index("ko-mobile-view")]
    assert re.search(r"T10\s*</span>.*?Sieger Viertelfinale 1", baum, re.S)
    assert re.findall(r"(T\d\d)</span><span class=\"freilos-marke\">Freilos", baum) == ["T10", "T00"]
    assert "Verlierer Viertelfinale 1" in baum and "Platz 7/8" not in baum
    handy = seite[seite.index("ko-mobile-view"):]
    assert "Bester Gruppensieger" not in handy
    assert re.findall(r"<b>Freilos</b>.*?(T\d\d).*?Weiter im (Halbfinale \d), (?:ca\. )?\d\d:\d\d Uhr", handy, re.S) == [
        ("T10", "Halbfinale 1"), ("T00", "Halbfinale 2")]
    # Reservierungen sehen auch Besucher, die noch keine Namen sehen dürfen.
    assert KoSlot.query.filter_by(label="Halbfinale 1").one().team1_hint == "Bester Gruppensieger"
    for pfad in ("/", "/schedule", "/schedule/board", "/anzeigetafel"):
        assert auth_client.get(pfad).status_code == 200


def test_gleichmaessig_verteilt_auch_ohne_tableau_die_trostspiele(auth_client):
    """Fünf Gruppen ergeben kein Tableau, ihre Trostspiele brauchen trotzdem Termine."""
    mit, ohne = _division_mit_gruppen(2, 3), _division_mit_gruppen(5, 3)
    _gruppenphase(mit), _gruppenphase(ohne)
    for key, wert in {"tournament_start_date": SAMSTAG, "tournament_end_date": SAMSTAG + timedelta(days=1)}.items():
        db.session.add(Setting(key=key, value=str(wert)))
    db.session.commit()
    _aktiv(auth_client, mit)
    seite = _start(auth_client, gleichmaessig="on", alle_kategorien="on")
    assert "ohne Tableau übersprungen: Kat5" in seite
    trost = Match.query.filter(Match.division_id == ohne.id, Match.round_no >= 200).all()
    assert trost and all(m.start_time and m.court for m in trost)


def test_freilose_ohne_endrunde_zaehlen_nicht(auth_client, drei_gruppen):
    _start(auth_client)
    Match.query.filter(Match.is_ko.is_(True)).delete()
    db.session.commit()
    assert db.session.get(Division, drei_gruppen.id).ko_freilose and _freilose(drei_gruppen) == []
