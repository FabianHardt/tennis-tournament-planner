"""Endrunde mit großen Kategorien: gleich viele Spiele für alle, jeder Platz ausgespielt, Termine ohne Lücken."""
import json
import random
from collections import Counter
from datetime import date, timedelta

import pytest

from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, Setting, Team
from tennis.planung.paarungstausch import Paarungen
from tennis.planung.terminpruefung import Plan
from tennis.wertung import endstand, phasen
from tests.conftest import plaetze
from tests.test_endrunde_verteilung import _aktiv
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _gruppenphase

DAUER, PAUSE = timedelta(minutes=60), timedelta(minutes=15)
SAMSTAG = date(2026, 8, 15)


def _kategorie(client, gruppen, teams, name="Kat"):
    div = _division_mit_gruppen(gruppen, teams)
    div.name, div.scoring_format = name, "long_to_9"
    _gruppenphase(div)
    _aktiv(client, div)
    return div.id


def _felder(spiele, sieger):
    """Ergebnisse für alle drei Eingabetabellen; `sieger(m)` ist 1 oder 2."""
    daten = {}
    for m in spiele:
        vorsilbe = "" if m.is_ko else "p34_" if m.round_no < 300 else "p913_"
        punkte = (9, 4) if sieger(m) == 1 else (4, 9)
        daten |= {f"{vorsilbe}s1_{m.id}_{seite}": punkte[seite - 1] for seite in (1, 2)}
        daten[f"result_type_{m.id}"] = "normal"
    return daten


def _spiele_zu_ende(client, division_ids, sieger):
    for _ in range(8):
        offen = [m for m in Match.query.filter(Match.round_no >= 99) if not m.is_completed]
        if not offen:
            return
        for division_id in division_ids:
            _aktiv(client, db.session.get(Division, division_id))
            eigene = [m for m in offen if m.division_id == division_id]
            for pfad, spiele in (("/ko/edit", [m for m in eigene if m.is_ko]),
                                 ("/ko/plate34/edit", [m for m in eigene if 200 <= m.round_no < 300]),
                                 ("/ko/plate913/edit", [m for m in eigene if m.round_no >= 300])):
                if spiele:
                    seite = client.post(pfad, data=_felder(spiele, sieger), follow_redirects=True).text
                    assert "alert-success" in seite and "alert-warning" not in seite
    raise AssertionError("Die Endrunde wird nicht fertig")


def _spiele_je_team(division_id):
    return Counter(t for m in Match.query.filter(Match.division_id == division_id, Match.round_no >= 99)
                   for t in (m.team1_id, m.team2_id))


def _trost(runde):
    db.session.expire_all()
    return Match.query.filter_by(round_no=runde).order_by(Match.id).all()


@pytest.mark.parametrize("zufall, extra", [(1, {}), (2, {}), (3, {"gleichmaessig": "on"})])
def test_zwei_grosse_kategorien_von_der_auslosung_bis_zur_siegerehrung(auth_client, zufall, extra):
    """16 und 20 Teams, Endrunde an zwei Tagen auf acht Plätzen."""
    plaetze(", ".join(f"Platz {n}" for n in range(1, 9)))
    tage = [SAMSTAG, SAMSTAG + timedelta(days=1)]
    for key, wert in {"tournament_start_date": str(tage[0]), "tournament_end_date": str(tage[1]),
                      "tournament_ko_pause": "15", "tournament_match_duration": "60",
                      "tournament_day_times": json.dumps(
                          [{"date": str(t), "start": "10:00", "end": "19:00"} for t in tage])}.items():
        db.session.add(Setting(key=key, value=wert))
    damen, herren = _kategorie(auth_client, 4, 4, "Damen"), _kategorie(auth_client, 4, 5, "Herren")
    seite = auth_client.post("/ko/start", follow_redirects=True, data={
        "start_date": str(tage[0]), "start_time": "10:00", "duration": "60", "pause": "15",
        "mit_platzierung": "on", "alle_kategorien": "on", **extra}).text
    assert "alert-success" in seite and "alert-warning" not in seite

    wuerfel = random.Random(zufall)
    _spiele_zu_ende(auth_client, (damen, herren), lambda m: wuerfel.choice((1, 2)))

    assert not KoSlot.query.count(), "jede Reservierung ist eingelöst"
    for division_id, teams in ((damen, 16), (herren, 20)):
        assert set(_spiele_je_team(division_id).values()) == {3} and len(_spiele_je_team(division_id)) == teams
        raenge = endstand.endplatzierungen(db.session.get(Division, division_id), mit_verein=False)
        assert [r.platz for r in raenge] == list(range(1, teams + 1)) and not any(r.vorlaeufig for r in raenge)
        assert len({r.team for r in raenge}) == teams

    spiele = Match.query.filter(Match.round_no >= 99).all()
    assert all(m.start_time and m.court for m in spiele)
    letztes_finale = max(m.start_time for m in spiele if m.round_label == "Finale")
    assert max(m.start_time for m in spiele) <= letztes_finale
    for i, a in enumerate(spiele):
        for b in spiele[i + 1:]:
            abstand = abs(a.start_time - b.start_time)
            assert a.court != b.court or abstand >= DAUER
            assert not {a.team1_id, a.team2_id} & {b.team1_id, b.team2_id} or abstand >= DAUER + PAUSE


def test_trostrunde_mit_sechzehn_teams(auth_client):
    plaetze(", ".join(f"Platz {n}" for n in range(1, 13)))
    division_id = _kategorie(auth_client, 8, 4)
    auth_client.post("/ko/generate")
    trostteams = {t for m in _trost(201) for t in (m.team1_id, m.team2_id)}
    _spiele_zu_ende(auth_client, [division_id], lambda m: 1)
    zahl = _spiele_je_team(division_id)
    assert len(trostteams) == 16 and {zahl[t] for t in trostteams} == {4}
    raenge = {r.platz for r in endstand.endplatzierungen(db.session.get(Division, division_id))}
    assert set(range(17, 33)) <= raenge


# --- Eine Trostrunde mit acht Teams, erste Runde gespielt ---

@pytest.fixture
def zweite_runde(auth_client):
    """In der ersten Runde gewinnt immer Team 1, dann stehen in 202 vorn die Sieger, hinten die Verlierer."""
    _kategorie(auth_client, 4, 4)
    auth_client.post("/ko/generate")
    auth_client.post("/ko/plate34/edit", data=_felder(_trost(201), lambda m: 1))
    assert len(_trost(202)) == 4
    return auth_client


def test_namen_nennen_die_plaetze_um_die_es_geht(zweite_runde):
    ab = phasen._erster_platzierungsrang(_trost(201)[0].division_id)
    assert {phasen.trostrunde_anzeige_name(m, ab) for m in _trost(201)} == {
        f"Trostrunde, Runde 1 – Spiel {n} (um Platz 9–16)" for n in range(1, 5)}
    assert [phasen.trostrunde_anzeige_name(m, ab) for m in _trost(202)] == [
        "Trostrunde, Runde 2 – Spiel 1 (um Platz 9–12)", "Trostrunde, Runde 2 – Spiel 2 (um Platz 9–12)",
        "Trostrunde, Runde 2 – Spiel 3 (um Platz 13–16)", "Trostrunde, Runde 2 – Spiel 4 (um Platz 13–16)"]


def _korrigiere(client, spiel, sieger):
    punkte = (9, 4) if sieger == 1 else (4, 9)
    daten = {"satz1score1": punkte[0], "satz1score2": punkte[1]}
    seite = client.post(f"/match/{spiel.id}", data=daten).text
    assert "Nächste Runde anpassen?" in seite
    kennung = seite.split('name="bestaetigt" value="')[1].split('"')[0]
    client.post(f"/match/{spiel.id}", data={**daten, "bestaetigt": kennung})


@pytest.mark.parametrize("nr", range(4))
def test_korrektur_tauscht_sieger_und_verlierer_zwischen_den_feldern(zweite_runde, nr):
    vorher = [(m.team1_id, m.team2_id) for m in _trost(202)]
    spiel = _trost(201)[nr]
    gegen = {spiel.team1_id: spiel.team2_id, spiel.team2_id: spiel.team1_id}
    _korrigiere(zweite_runde, spiel, 2)
    assert [(m.team1_id, m.team2_id) for m in _trost(202)] == [
        tuple(gegen.get(t, t) for t in paar) for paar in vorher]


@pytest.mark.parametrize("nr", range(4))
def test_korrektur_in_der_zweiten_runde_bleibt_im_eigenen_feld(zweite_runde, nr):
    zweite_runde.post("/ko/plate34/edit", data=_felder(_trost(202), lambda m: 1))
    vorher = [(m.team1_id, m.team2_id) for m in _trost(203)]
    spiel = _trost(202)[nr]
    gegen = {spiel.team1_id: spiel.team2_id, spiel.team2_id: spiel.team1_id}
    _korrigiere(zweite_runde, spiel, 2)
    nachher = [(m.team1_id, m.team2_id) for m in _trost(203)]
    assert nachher == [tuple(gegen.get(t, t) for t in paar) for paar in vorher]
    beruehrt = {i for i, (a, b) in enumerate(zip(vorher, nachher)) if a != b}
    assert beruehrt == ({0, 1} if nr < 2 else {2, 3})


def test_gegner_tauschen_nur_im_selben_feld(zweite_runde):
    eins, zwei, drei, vier = _trost(202)
    assert Paarungen(Plan(), eins).partner == [zwei] and Paarungen(Plan(), drei).partner == [vier]


def test_schon_laufende_trostrunde_im_alten_aufbau_wird_fertig(zweite_runde):
    """Früher spielten in der zweiten Runde nur die Sieger weiter."""
    for m in _trost(202)[2:]:
        db.session.delete(m)
    db.session.commit()
    zweite_runde.post("/ko/plate34/edit", data=_felder(_trost(202), lambda m: 1))
    assert [m.round_label for m in _trost(203)] == ["Platzierung Finale", "Spiel um Platz 11"]
    zweite_runde.post("/ko/plate34/edit", data=_felder(_trost(203), lambda m: 1))
    assert not _trost(204)
    assert Team.query.count() == 16
