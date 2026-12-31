"""Trostrunde bei vier 6er-Gruppen und wenn genau eine Gruppe ein Team mehr hat: Jeder Platz wird ausgespielt."""
import random
from collections import Counter

import pytest

from tennis.extensions import db
from tennis.models import Division, Group, Match, Team
from tennis.wertung import endstand, phasen, weiterkommen
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _aktiv, _gruppenphase, _start


def _kategorie(client, groessen):
    div = _division_mit_gruppen(len(groessen), max(groessen))
    for i, groesse in enumerate(groessen):
        for j in range(groesse, max(groessen)):
            db.session.delete(Team.query.filter_by(name=f"T{i}{j}").one())
    db.session.commit()
    _gruppenphase(div)
    _aktiv(client, div)
    return div


def _spiele_zu_ende(client, wuerfel):
    for _ in range(6):
        db.session.expire_all()
        offen = [m.id for m in Match.query.filter(Match.round_no >= 99) if not m.is_completed]
        if not offen:
            return
        for nr in offen:
            punkte = wuerfel.choice(((6, 1), (1, 6)))
            client.post(f"/match/{nr}", data={
                "result_type": "normal", "satz1score1": punkte[0], "satz1score2": punkte[1]})
    raise AssertionError("die Endrunde wird nicht fertig")


@pytest.mark.parametrize("groessen, je_team", [
    ((6, 6, 6, 6), {3: 24}),
    ((5, 4), {1: 2, 2: 7}),
    ((5, 4, 4, 4), {3: 12, 4: 5}),
])
@pytest.mark.parametrize("gleichmaessig", [{}, {"gleichmaessig": "on"}])
def test_alle_plaetze_ausgespielt(auth_client, groessen, je_team, gleichmaessig):
    div = _kategorie(auth_client, groessen)
    _start(auth_client, mit_platzierung="on", **gleichmaessig)
    _spiele_zu_ende(auth_client, random.Random(3))
    raenge = endstand.endplatzierungen(db.session.get(Division, div.id), mit_verein=False)
    assert [r.platz for r in raenge] == list(range(1, sum(groessen) + 1))
    assert len({r.team for r in raenge}) == sum(groessen)
    spiele = Match.query.filter(Match.round_no >= 99).all()
    zahl = Counter(t for m in spiele for t in (m.team1_id, m.team2_id))
    assert Counter(zahl.values()) == je_team
    assert not any(m.round_no >= phasen.RESTPLAETZE_AB for m in spiele)


def test_fuenfte_und_sechste_spielen_ueber_kreuz_um_platz_17_bis_24(auth_client):
    div = _kategorie(auth_client, (6, 6, 6, 6))
    _start(auth_client, mit_platzierung="on")
    erste = Match.query.filter_by(round_no=201).order_by(Match.id).all()
    assert [(m.team1.name, m.team2.name) for m in erste[4:]] == [
        ("T04", "T15"), ("T14", "T05"), ("T24", "T35"), ("T34", "T25")]
    namen = [phasen.trostrunde_anzeige_name(m, 9) for m in erste]
    assert all("(um Platz 9–16)" in n for n in namen[:4]) and all("(um Platz 17–24)" in n for n in namen[4:])
    assert "um Platz 17–24" in auth_client.get("/ko").text

    for m in erste:
        auth_client.post(f"/match/{m.id}", data={"result_type": "normal", "satz1score1": 6, "satz1score2": 1})
    zweite = Match.query.filter_by(round_no=202).order_by(Match.id).all()
    vorn, hinten = ({t for m in s for t in (m.team1.name[-1], m.team2.name[-1])} for s in (zweite[:4], zweite[4:]))
    assert vorn == {"2", "3"} and hinten == {"4", "5"}
    assert phasen.platzierungsbereiche(div.id) == {"trost": (9, 24)}


def test_korrektur_im_zweiten_feld_bleibt_dort(auth_client):
    _kategorie(auth_client, (6, 6, 6, 6))
    _start(auth_client, mit_platzierung="on")
    for m in Match.query.filter_by(round_no=201).all():
        auth_client.post(f"/match/{m.id}", data={"result_type": "normal", "satz1score1": 6, "satz1score2": 1})
    spiel = Match.query.filter_by(round_no=201).order_by(Match.id).all()[4]
    tausch = {spiel.team1_id: spiel.team2_id, spiel.team2_id: spiel.team1_id}

    def zweite():
        db.session.expire_all()
        return [(m.team1_id, m.team2_id) for m in Match.query.filter_by(round_no=202).order_by(Match.id)]

    vorher = zweite()
    neu = {"result_type": "normal", "satz1score1": 1, "satz1score2": 6}
    seite = auth_client.post(f"/match/{spiel.id}", data=neu, follow_redirects=True).text
    kennung = seite.split('name="bestaetigt" value="')[1].split('"')[0]
    auth_client.post(f"/match/{spiel.id}", data={**neu, "bestaetigt": kennung})
    assert zweite() == [tuple(tausch.get(t, t) for t in paar) for paar in vorher] != vorher


@pytest.mark.parametrize("groessen, felder", [
    ((4, 4), 1), ((5, 5), 1), ((6, 6), 1), ((3, 3), 0), ((4, 3), 0), ((5, 4), 0), ((6, 4), 1),
    ((4,) * 4, 1), ((5,) * 4, 1), ((5, 4, 4, 4), 0), ((5, 5, 4, 4), 1), ((6,) * 4, 2), ((7, 6, 6, 6), 1),
    ((4,) * 8, 1), ((5, *(4,) * 7), 1), ((6,) * 8, 2), ((4,) * 3, 0), ((), 0),
])
def test_anzahl_der_felder(groessen, felder):
    assert phasen.trostfelder(groessen, 2) == felder


@pytest.mark.parametrize("groessen, name, text", [
    ((6, 6, 6, 6), "T05", "in der Trostrunde weiter"),
    ((5, 4), "T04", "in der Trostrunde weiter"),
    ((5, 5), "T04", "weiteren Plätze weiter"),
])
def test_mein_spielplan_sagt_wie_es_weitergeht(auth_client, groessen, name, text):
    _kategorie(auth_client, groessen)
    assert Group.query.count() == len(groessen)
    assert text in weiterkommen.ausblick(Team.query.filter_by(name=name).one())["satz"]
