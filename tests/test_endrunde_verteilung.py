"""„Gleichmäßig verteilen“: Finals am Ende, Halbfinals am Tag davor, dazwischen immer Betrieb."""
import re
from collections import Counter
from datetime import date, datetime, time, timedelta

import pytest
from flask import g

from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, PlayerAvailability, Setting
from tennis.planung import finalschluss
from tennis.planung.terminpruefung import Plan
from tennis.planung.verteilung import finalzeiten
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import _gruppenphase

SA, SO = date(2026, 8, 15), date(2026, 8, 16)
FORMULAR = {"start_date": SA.isoformat(), "start_time": "10:00", "duration": "60", "pause": "15",
            "gleichmaessig": "on", "mit_platzierung": "on", "alle_kategorien": "on"}


def _aktiv(client, division):
    g.pop("active_division", None)  # die conftest hält einen App-Context offen
    with client.session_transaction() as sess:
        sess["division_id"] = division.id


def um(tag, stunde, minute=0):
    return datetime.combine(tag, time(stunde, minute))


@pytest.fixture
def turnier(app, auth_client):
    """Zwei Damen- und zwei Herren-Kategorien, Samstag 10–19 Uhr und Sonntag 11–18 Uhr."""
    plaetze("Platz 1, Platz 2, Platz 3, Platz 4, Platz 5, Platz 6")
    for key, wert in {"tournament_start_date": "2026-08-13", "tournament_end_date": SO.isoformat(),
                      "tournament_day_times": '[{"date": "2026-08-15", "start": "10:00", "end": "19:00"},'
                                              ' {"date": "2026-08-16", "start": "11:00", "end": "18:00"}]'}.items():
        db.session.add(Setting(key=key, value=wert))
    divisionen = {}
    for name, disziplin, gruppen, teams in (("Damen", "Damen Doppel", 2, 4), ("Damen jung", "Damen Doppel", 4, 3),
                                            ("Herren", "Herren Doppel", 2, 4), ("Herren jung", "Herren Doppel", 4, 3)):
        d = _division_mit_gruppen(gruppen, teams)
        d.name, d.discipline = name, disziplin
        _gruppenphase(d)
        divisionen[name] = d
    _aktiv(auth_client, divisionen["Damen"])
    return divisionen


def _start(client, **extra):
    return client.post("/ko/start", data={**FORMULAR, **extra}, follow_redirects=True).get_data(as_text=True)


def _termine():
    """[(beginn, platz, label, division_id, spieler)] aller Endrundenspiele."""
    spiele = [(m.start_time, m.court, m.round_label, m.division_id,
               {m.team1.player1_id, m.team1.player2_id, m.team2.player1_id, m.team2.player2_id} - {None})
              for m in Match.query.filter(Match.round_no >= 99) if m.start_time]
    return spiele + [(s.start_time, s.court, s.label, s.division_id, set()) for s in KoSlot.query]


def _um(label):
    return {(db.session.get(Division, d).name, t) for t, _p, name, d, _s in _termine() if name == label}


def test_finals_nacheinander_am_letzten_tag(turnier, auth_client):
    _start(auth_client)
    assert _um("Finale") == {("Damen", um(SO, 15)), ("Damen jung", um(SO, 15)),
                             ("Herren", um(SO, 16)), ("Herren jung", um(SO, 16))}


def test_halbfinals_am_samstag_und_je_kategorie_gleichzeitig(turnier, auth_client):
    _start(auth_client)
    eins, zwei = _um("Halbfinale 1"), _um("Halbfinale 2")
    assert eins == zwei and len(eins) == 4 and all(t.date() == SA for _name, t in eins)


def test_plaetze_sind_gleichmaessig_belegt(turnier, auth_client):
    _start(auth_client)
    alle = _termine()
    assert not Match.query.filter(Match.round_no >= 99, Match.start_time.is_(None)).count()
    je_zeit = Counter(t for t, _p, label, _d, _s in alle if label != "Finale")
    raster = [um(SA, 10) + i * timedelta(minutes=75) for i in range(7)] + [
        um(SO, 11) + i * timedelta(minutes=75) for i in range(3)]
    assert set(je_zeit) == set(raster), "keine Uhrzeit bleibt leer, neben den Finals spielt niemand"


def test_vorschau_zeigt_gleichmaessige_belegung(turnier, auth_client):
    seite = auth_client.post("/ko/start", data={**FORMULAR, "vorschau": "1"}).get_data(as_text=True)
    *belegt, damen, herren = [int(n) for n in re.findall(r"(\d) von 6", seite)]
    assert (damen, herren) == (2, 2) and max(belegt) - min(belegt) <= 2


def test_nichts_doppelt_und_genug_pause(turnier, auth_client):
    _start(auth_client)
    alle = _termine()
    for i, (t1, p1, l1, d1, s1) in enumerate(alle):
        for t2, p2, l2, d2, s2 in alle[i + 1:]:
            assert p1 != p2 or abs(t1 - t2) >= timedelta(minutes=60), (l1, l2)
            assert not s1 & s2 or abs(t1 - t2) >= timedelta(minutes=75), (l1, l2)
    beginn = {(d, label): t for t, _p, label, d, _s in alle}
    for s in KoSlot.query:
        for hinweis in (s.team1_hint, s.team2_hint):
            vorher = re.match(r"(?:Sieger|Verlierer) (.+)$", hinweis)
            if vorher:
                assert beginn[s.division_id, vorher[1]] + timedelta(minutes=75) <= s.start_time


def test_angekuendigtes_finale_gilt(turnier, auth_client):
    turnier["Herren"].finale_start = um(SO, 14, 30)
    db.session.commit()
    _start(auth_client)
    # Die andere Herren-Kategorie schließt sich dem angekündigten Termin an.
    assert {("Herren", um(SO, 14, 30)), ("Herren jung", um(SO, 14, 30))} <= _um("Finale")


def test_kategorie_ohne_endrunde_verschiebt_die_finals_nicht(turnier, auth_client):
    db.session.add(Division(name="Offen"))
    db.session.commit()
    assert "ohne Tableau übersprungen: Offen" in _start(auth_client)
    assert ("Damen", um(SO, 15)) in _um("Finale")


def test_einschraenkungen_werden_beachtet(turnier, auth_client):
    """Wer erst ab 14 Uhr kann, spielt sein Viertelfinale danach."""
    _start(auth_client)
    vf = Match.query.filter_by(round_label="Viertelfinale 1", division_id=turnier["Damen jung"].id).one()
    trost = Match.query.filter(Match.round_no >= 200, Match.division_id == turnier["Herren jung"].id).first()
    betroffen = {vf.team1.player1_id, trost.team1.player1_id}
    for spieler_id in betroffen:
        db.session.add(PlayerAvailability(player_id=spieler_id, date=SA, available_from=time(14, 0)))
    db.session.commit()
    seite = _start(auth_client)
    assert "Diese Termine passen nicht" not in seite
    for t, _p, _l, _d, spieler in _termine():
        if spieler & betroffen:
            assert t.date() == SO or t.hour >= 14


def test_eine_kategorie_weicht_den_anderen_aus(turnier, auth_client):
    _start(auth_client)
    vorher = {(t, p) for t, p, _l, d, _s in _termine() if d != turnier["Herren"].id}
    _aktiv(auth_client, turnier["Herren"])
    auth_client.post("/ko/start", data={k: v for k, v in FORMULAR.items() if k != "alle_kategorien"})
    alle = _termine()
    assert vorher <= {(t, p) for t, p, *_rest in alle}
    assert len({(t, p) for t, p, *_rest in alle}) == len(alle)
    assert ("Herren", um(SO, 16)) in _um("Finale")


def test_vorschau_speichert_nichts(turnier, auth_client):
    seite = auth_client.post("/ko/start", data={**FORMULAR, "vorschau": "1"}).get_data(as_text=True)
    assert "Vorschau der Endrunde" in seite and "Sonntag, 16.08.2026" in seite and "von 6" in seite
    assert 'name="gleichmaessig" value="on"' in seite and 'name="vorschau"' not in seite
    db.session.expire_all()
    assert not KoSlot.query.count() and not Match.query.filter(Match.round_no >= 99).count()


def test_vorschau_laesst_bestehende_endrunde_in_ruhe(turnier, auth_client):
    _start(auth_client)
    vorher = sorted((t, p, label, d) for t, p, label, d, _s in _termine())
    auth_client.post("/ko/start", data={**FORMULAR, "vorschau": "1", "start_time": "12:00"})
    db.session.expire_all()
    assert sorted((t, p, label, d) for t, p, label, d, _s in _termine()) == vorher


def test_zu_wenig_zeit_wird_gemeldet(turnier, auth_client):
    seite = _start(auth_client, start_date=SO.isoformat(), start_time="13:30")
    assert "passt nicht mehr vor das Finale um 16.08. 1" in seite and not KoSlot.query.count()


def test_alles_an_einem_tag(turnier, auth_client):
    Setting.query.filter_by(key="tournament_end_date").one().value = SA.isoformat()
    db.session.commit()
    _start(auth_client, mit_platzierung="")
    assert {t.date() for t, *_rest in _termine()} == {SA}
    assert {t for _name, t in _um("Finale")} == {um(SA, 16), um(SA, 17)}


def test_zu_viele_finals_fuer_die_plaetze(turnier):
    zeiten = finalzeiten(list(turnier.values()), um(SA, 10), 60, 1)
    assert sorted(zeiten.values()) == [um(SO, 13), um(SO, 14), um(SO, 15), um(SO, 16)]


def test_formular_nennt_die_finaltermine(turnier, auth_client):
    seite = " ".join(auth_client.get("/ko").get_data(as_text=True).split())
    assert "<strong>16.08. 15:00 Uhr</strong> Damen, Damen jung" in seite
    assert "<strong>16.08. 16:00 Uhr</strong> Herren, Herren jung" in seite


def _spaeter_als_finale():
    alle = _termine()
    letztes = max(t for t, _p, label, _d, _s in alle if label == "Finale")
    return [(label, t) for t, _p, label, _d, _s in alle if t > letztes and label != "Finale"]


@pytest.mark.parametrize("gleichmaessig", ["on", ""])
def test_nach_dem_letzten_finale_beginnt_nichts(turnier, auth_client, gleichmaessig):
    seite = _start(auth_client, gleichmaessig=gleichmaessig)
    assert _um("Finale") and not _spaeter_als_finale()
    assert "erst nach dem letzten Finale" not in seite
    alle = _termine()
    assert len({(t, p) for t, p, *_rest in alle}) == len(alle)


def test_angekuendigtes_finale_ohne_verteilen_bleibt_das_letzte(turnier, auth_client):
    for d in turnier.values():
        d.finale_start = um(SA, 18)
    db.session.commit()
    _start(auth_client, gleichmaessig="")
    assert {t for _name, t in _um("Finale")} == {um(SA, 18)}
    assert not _spaeter_als_finale()


def _ab(spieler_id, stunde, minute=0):
    db.session.add(PlayerAvailability(player_id=spieler_id, date=SO, available_from=time(stunde, minute)))
    db.session.commit()


def _halbfinals_spielen(client, division):
    _aktiv(client, division)
    daten = {}
    for m in Match.query.filter_by(division_id=division.id, round_no=101):
        daten |= {f"s1_{m.id}_1": "6", f"s1_{m.id}_2": "1", f"s2_{m.id}_1": "6", f"s2_{m.id}_2": "1",
                  f"result_type_{m.id}": "normal"}
    client.post("/ko/edit", data=daten, follow_redirects=True)


def test_ausweichen_geht_nicht_hinter_das_finale(turnier, auth_client):
    """Wer Sonntag erst ab 16:30 Uhr kann, bekommt für Platz 3 keinen Termin nach dem Finale."""
    _start(auth_client)
    hf = Match.query.filter_by(division_id=turnier["Herren"].id, round_label="Halbfinale 1").one()
    _ab(hf.team2.player1_id, 16, 30)
    _halbfinals_spielen(auth_client, turnier["Herren"])
    assert Match.query.filter_by(division_id=turnier["Herren"].id, round_label="Spiel um Platz 3").one().start_time
    assert not _spaeter_als_finale()


def test_naechste_trostrunde_liegt_vor_den_finals(turnier, auth_client):
    _start(auth_client)
    _aktiv(auth_client, turnier["Damen"])
    daten = {}
    for m in Match.query.filter_by(division_id=turnier["Damen"].id, round_no=201):
        daten |= {f"p34_s1_{m.id}_1": "9", f"p34_s1_{m.id}_2": "4", f"result_type_{m.id}": "normal"}
    auth_client.post("/ko/plate34/edit", data=daten, follow_redirects=True)
    neue = Match.query.filter_by(division_id=turnier["Damen"].id, round_no=202).all()
    assert len(neue) == 2 and all(m.start_time and m.start_time < um(SO, 15) for m in neue)


def test_vorschau_zeigt_die_naechste_trostrunde(turnier, auth_client):
    seite = auth_client.post("/ko/start", data={**FORMULAR, "vorschau": "1"}).get_data(as_text=True)
    assert seite.count("Trostrunde, Runde 2 (Damen)") == 2


def test_von_hand_geht_nichts_hinter_das_finale(turnier, auth_client):
    _start(auth_client)
    plan = Plan()
    trost = Match.query.filter(Match.round_no >= 200, Match.start_time.isnot(None)).first()
    assert "Nach dem letzten Finale" in " ".join(plan.pruefe({trost: (um(SO, 16, 30), "Platz 6")}).gesperrt)
    assert not plan.pruefe({trost: (um(SO, 16), "Platz 6")}).gesperrt


def test_letztes_finale_rueckt_nicht_vor_andere_spiele(turnier, auth_client):
    _start(auth_client)
    finals = KoSlot.query.filter_by(label="Finale").all()
    frueh = {f: (um(SO, 12), f"Platz {i}") for i, f in enumerate(finals, 1)}
    assert "beginnt kein Spiel mehr" in " ".join(Plan().pruefe(frueh).gesperrt)
    # Ein einzelnes Finale darf vorrücken, solange ein anderes das letzte bleibt.
    erstes = min(finals, key=lambda f: f.start_time)
    assert "beginnt kein Spiel mehr" not in " ".join(Plan().pruefe({erstes: (um(SO, 14, 30), "Platz 6")}).gesperrt)


def test_ohne_finaltermin_gilt_keine_grenze(turnier):
    assert finalschluss.letzter_beginn() is None and not finalschluss.spiele_danach()


def test_zeit_zwischen_den_runden_wenn_sonst_jemand_nicht_kann(turnier, auth_client):
    """Von 13 bis 14:15 Uhr liegt keine Uhrzeit des Rasters, trotzdem passt dort ein Viertelfinale."""
    _start(auth_client)
    vf = Match.query.filter_by(round_label="Viertelfinale 1", division_id=turnier["Damen jung"].id).one()
    spieler_id = vf.team1.player1_id
    db.session.add(PlayerAvailability(player_id=spieler_id, date=SA, available_from=time(13), available_until=time(14, 15)))
    db.session.commit()
    seite = _start(auth_client)
    assert "Diese Termine passen nicht" not in seite
    assert [t for t, *_rest, spieler in _termine() if spieler_id in spieler][0] in (um(SA, 13), um(SA, 13, 15))
