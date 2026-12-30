"""Freie Plätze vergeben: Vorschläge, Aufruf, Beginn, Zurücknehmen und was Besucher sehen."""
from datetime import datetime, time, timedelta

import pytest

from tennis.anzeige import uebersicht
from tennis.extensions import db
from tennis.models import (Division, FreizeitMatch, Match, Player, PlayerAvailability, Setting,
                           SwissMatch, Team)
from tennis.planung import paarungstausch, terminpruefung
from tennis.planung.platzvergabe import Vergabe
from tests.conftest import plaetze, plaetze_fuer_teilnehmer

JETZT = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)


def in_min(minuten):
    return JETZT + timedelta(minutes=minuten)


@pytest.fixture
def spiele(tournament):
    """Zwei Plätze, vier Spiele nach Uhrzeit; das dritte teilt sich Teams mit den ersten beiden."""
    plaetze("Platz 1, Platz 2")
    did, t = tournament["division_id"], tournament["teams"]

    def spiel(a, b, minuten, platz):
        m = Match(round_no=1, division_id=did, team1_id=t[a], team2_id=t[b],
                  start_time=in_min(minuten), court=platz)
        db.session.add(m)
        return m

    eintraege = [spiel("A1", "A2", 0, "Platz 1"), spiel("A3", "A4", 0, "Platz 2"),
                 spiel("A1", "A3", 1, "Platz 1"), spiel("B1", "B2", 2, "Platz 2")]
    db.session.commit()
    return eintraege


def rufe_auf(m, platz, wann=JETZT):
    m.aufgerufen_am, m.aufruf_platz = wann, platz
    db.session.commit()


def ergebnis(m, wann, **felder):
    m.satz1score1, m.satz1score2, m.result_entered_at = 6, 2, wann
    for feld, wert in felder.items():
        setattr(m, feld, wert)
    db.session.commit()


def spieler(m, nr=1):
    return db.session.get(Player, m.team1.player1_id if nr == 1 else m.team2.player1_id)


def post(client, ziel, m=None, folgen=True, **daten):
    if m is not None:
        daten["spiel"] = f"spiel-{m.id}"
    return client.post(f"/plaetze/{ziel}", data=daten, follow_redirects=folgen).get_data(as_text=True)


# --- Vorschläge ---

def test_vorschlag_nach_geplanter_reihenfolge(spiele):
    assert Vergabe(JETZT).vorschlaege() == {"Platz 1": spiele[0], "Platz 2": spiele[1]}


def test_geplanter_platz_bleibt_wenn_er_frei_ist(spiele):
    spiele[0].court, spiele[1].court = "platz 2 ", "Platz 1"
    db.session.commit()
    assert Vergabe(JETZT).vorschlaege() == {"Platz 2": spiele[0], "Platz 1": spiele[1]}


def test_wer_gerade_spielt_wird_nicht_vorgeschlagen(spiele):
    rufe_auf(spiele[0], "Platz 1")
    spiele[1].start_time = in_min(10)
    db.session.commit()
    v = Vergabe(JETZT)
    assert v.vorschlaege() == {"Platz 2": spiele[3]}
    assert "spielt" in v.im_einsatz(spiele[2]) or "spielen" in v.im_einsatz(spiele[2])


def test_auch_ein_spiel_in_einer_anderen_kategorie_zaehlt(spiele):
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    team = Team(name="Mixer", division_id=andere.id, player1_id=spieler(spiele[0]).id,
                player2_id=spieler(spiele[3]).id)
    gegner = Team(name="Gegner", division_id=andere.id, player1_id=spieler(spiele[1]).id,
                  player2_id=spieler(spiele[1], 2).id)
    db.session.add_all([team, gegner])
    db.session.flush()
    mixed = Match(round_no=1, division_id=andere.id, team1_id=team.id, team2_id=gegner.id, start_time=in_min(-60))
    db.session.add(mixed)
    rufe_auf(mixed, "Platz 1")
    assert Vergabe(JETZT).vorschlaege() == {}


@pytest.mark.parametrize("vor_minuten, vorgeschlagen", [(5, False), (14, False), (16, True)])
def test_pause_nach_dem_letzten_spiel(spiele, vor_minuten, vorgeschlagen):
    ergebnis(spiele[0], in_min(-vor_minuten))
    ergebnis(spiele[1], in_min(-60))
    v = Vergabe(JETZT)
    assert (spiele[2] in v.vorschlaege().values()) == vorgeschlagen
    assert any("Pause bis" in s for s in v.hinweise(spiele[2])) != vorgeschlagen


def test_keine_pause_nach_kampflosem_spiel_oder_nachgetragenem_ergebnis(spiele):
    spiele[0].result_type, spiele[0].result_entered_at = "walkover_team1", in_min(-5)
    ergebnis(spiele[1], in_min(-5), start_time=in_min(-24 * 60))
    assert spiele[2] in Vergabe(JETZT).vorschlaege().values()


def test_verfuegbarkeit(spiele):
    db.session.add(PlayerAvailability(player_id=spieler(spiele[0]).id, date=JETZT.date(),
                                      available_from=time(14)))
    db.session.commit()
    v = Vergabe(JETZT)
    assert v.vorschlaege()["Platz 2"] == spiele[1]
    assert spiele[0] not in v.vorschlaege().values()
    assert "kann erst ab 14:00 Uhr" in v.hinweise(spiele[0])[0]


def test_nur_spiele_von_heute(spiele):
    for m in spiele:
        m.start_time += timedelta(days=1)
    db.session.commit()
    v = Vergabe(JETZT)
    assert v.vorschlaege() == {} and len(v.wartend) == 4


def test_angekuendigtes_finale_nicht_zu_frueh(spiele):
    finale, *andere = spiele
    for m in andere:
        db.session.delete(m)
    finale.is_ko, finale.round_no, finale.round_label = True, 102, "Finale"
    finale.division.finale_start = finale.start_time = in_min(60)
    db.session.commit()
    assert finale not in Vergabe(JETZT).vorschlaege().values()
    assert finale in Vergabe(in_min(51)).vorschlaege().values()


def test_schweizer_system_und_freizeit(spiele, tournament):
    t = tournament["teams"]
    for m in spiele:
        db.session.delete(m)
    db.session.add(Setting(key="freizeit_enabled", value="true"))
    swiss = SwissMatch(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"], team2_id=t["A2"],
                       start_time=JETZT, court="Platz 1")
    p = [db.session.get(Team, t[k]).player1_id for k in ("B1", "B2")]
    frei = FreizeitMatch(round_no=1, division_id=tournament["division_id"], team1_player1_id=p[0],
                         team2_player1_id=p[1], start_time=JETZT, court="Platz 2")
    db.session.add_all([swiss, frei])
    db.session.commit()
    assert Vergabe(JETZT).vorschlaege() == {"Platz 1": swiss, "Platz 2": frei}


# --- Aufrufen, starten, beenden ---

@pytest.fixture
def jetzt_spiele(spiele):
    """Dieselben Spiele um die echte Uhrzeit herum, denn die Routen rechnen mit ihr."""
    for m in spiele:
        m.start_time += datetime.now() - JETZT
    db.session.commit()
    return spiele


def test_ablauf_bis_zum_ergebnis(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    geplant = m.start_time
    assert "Aufgerufen auf Platz 2" in post(auth_client, "aufrufen", m, platz="Platz 2")
    assert (m.aufruf_platz, m.court, m.start_time) == ("Platz 2", "Platz 1", geplant)
    assert "Begonnen auf Platz 2" in post(auth_client, "beginn", m)
    assert m.begonnen_am >= m.aufgerufen_am

    seite = auth_client.get("/plaetze").get_data(as_text=True)
    assert "läuft seit" in seite and f"/match/{m.id}?next=/plaetze" in seite
    antwort = auth_client.post(f"/match/{m.id}?next=/plaetze",
                               data={"satz1score1": "6", "satz1score2": "2", "next": "/plaetze"})
    assert antwort.location == "/plaetze"
    assert Vergabe().spiel_auf("Platz 2") is None
    assert m.platz == "Platz 2", "Nach dem Spiel bleibt stehen, wo wirklich gespielt wurde"


def test_ergebnis_geht_auch_aus_einer_anderen_kategorie(auth_client, jetzt_spiele):
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.commit()
    with auth_client.session_transaction() as sess:
        sess["division_id"] = andere.id
    assert auth_client.get(f"/match/{jetzt_spiele[0].id}").status_code == 200


def test_zuruecknehmen(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    post(auth_client, "aufrufen", m, platz="Platz 1")
    assert "Platz 1 ist wieder frei" in post(auth_client, "zuruecknehmen", m)
    assert (m.aufgerufen_am, m.begonnen_am, m.aufruf_platz) == (None, None, None)
    assert "nicht mehr auf dem Platz" in post(auth_client, "zuruecknehmen", m)


def test_nach_dem_ergebnis_laesst_sich_nichts_zuruecknehmen(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    rufe_auf(m, "Platz 1", datetime.now())
    ergebnis(m, datetime.now())
    assert "nicht mehr auf dem Platz" in post(auth_client, "zuruecknehmen", m)
    assert m.aufruf_platz == "Platz 1"


@pytest.mark.parametrize("nr, platz, meldung", [
    (3, "Platz 1", "Platz 1 ist schon belegt"),
    (2, "Platz 2", "noch auf Platz 1"),
    (0, "Platz 2", "schon auf Platz 1"),
    (3, "Platz 9", "gibt es nicht mehr"),
])
def test_was_nicht_geht(auth_client, jetzt_spiele, nr, platz, meldung):
    rufe_auf(jetzt_spiele[0], "Platz 1", datetime.now())
    assert meldung in post(auth_client, "aufrufen", jetzt_spiele[nr], platz=platz, trotzdem="1")
    assert [m.aufruf_platz for m in jetzt_spiele] == ["Platz 1", None, None, None]


@pytest.mark.parametrize("wert", ["", "spiel-", "spiel-x", "spiel-999", "reservierung-1", "unsinn-1"])
def test_unsinnige_eingaben(auth_client, jetzt_spiele, wert):
    for ziel in ("aufrufen", "beginn", "zuruecknehmen"):
        assert "Das Spiel" in post(auth_client, ziel, spiel=wert, platz="Platz 1")


def test_hinweis_braucht_bestaetigung(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    db.session.add(PlayerAvailability(player_id=spieler(m).id, date=datetime.now().date(),
                                      available_until=PlayerAvailability.GANZTAGS))
    db.session.commit()
    seite = post(auth_client, "aufrufen", m, platz="Platz 1")
    assert "Noch nicht aufgerufen" in seite and "kann an diesem Tag nicht" in seite
    assert "Trotzdem aufrufen" in seite and m.aufgerufen_am is None
    post(auth_client, "aufrufen", m, platz="Platz 1", trotzdem="1")
    assert m.aufruf_platz == "Platz 1"


def test_aufruf_von_gestern_belegt_nichts_mehr(spiele):
    rufe_auf(spiele[0], "Platz 1", in_min(-24 * 60))
    v = Vergabe(JETZT)
    assert v.spiel_auf("Platz 1") is None and spiele[0] in v.wartend


def test_entferntes_ergebnis_belegt_den_platz_nicht_wieder(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    rufe_auf(m, "Platz 1", datetime.now())
    ergebnis(m, datetime.now())
    rufe_auf(jetzt_spiele[3], "Platz 1", datetime.now())
    auth_client.post(f"/match/{m.id}", data={"result_type": "normal"})
    assert not m.is_completed and m.aufgerufen_am is None
    assert Vergabe().spiel_auf("Platz 1") is jetzt_spiele[3]


def test_leer_gespeichertes_ergebnis_laesst_das_spiel_auf_dem_platz(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    rufe_auf(m, "Platz 1", datetime.now())
    auth_client.post(f"/match/{m.id}", data={"result_type": "normal"})
    assert m.auf_platz()


def test_belegter_platz_bleibt_sichtbar_wenn_er_aus_der_konfiguration_faellt(spiele):
    rufe_auf(spiele[0], "Platz 1")
    plaetze("Platz 2")
    assert [n for n, _m in Vergabe(JETZT).plaetze()] == ["Platz 2", "Platz 1"]


def test_ohne_plaetze_verweist_die_seite_auf_die_konfiguration(auth_client, spiele):
    plaetze("")
    assert "noch keine Plätze eingetragen" in auth_client.get("/plaetze").get_data(as_text=True)


def test_termin_und_gegner_bleiben_waehrend_des_spiels(auth_client, jetzt_spiele):
    m = jetzt_spiele[0]
    rufe_auf(m, "Platz 1", datetime.now())
    pruefung = terminpruefung.pruefe({m: (m.start_time + timedelta(hours=3), "Platz 2")})
    assert "gerade auf Platz 1" in pruefung.gesperrt[0]
    assert "zuerst den Aufruf" in auth_client.get(f"/termin/spiel/{m.id}",
                                                  follow_redirects=True).get_data(as_text=True)
    for x in jetzt_spiele:
        x.is_ko, x.round_no = True, 101
    db.session.commit()
    plan = terminpruefung.Plan()
    assert not paarungstausch.Paarungen(plan, m).moeglich
    assert m not in paarungstausch.Paarungen(plan, jetzt_spiele[1]).partner


# --- Was Besucher sehen ---

def test_ohne_aufruf_zaehlt_weiter_die_uhrzeit(spiele):
    daten = uebersicht.heute_uebersicht(jetzt=in_min(1))
    assert len(daten["laufend"]) == 3


def test_nach_dem_ersten_aufruf_zaehlt_was_wirklich_laeuft(spiele, plaetze_immer):
    rufe_auf(spiele[3], "Platz 1")
    daten = uebersicht.heute_uebersicht(jetzt=in_min(1))
    assert [(z["court"], z["aufgerufen"]) for z in daten["laufend"]] == [("Platz 1", True)]
    assert len(daten["kommend"]) == 3, "Überfällige Spiele warten noch"
    assert [(z["court"], z["wann"]) for z in daten["naechste_je_platz"]] == [
        ("Platz 1", "aufgerufen"), ("Platz 2", "gleich")]


def test_vorgezogenes_spiel_zaehlt_zu_heute(spiele, auth_client):
    spiele[3].start_time = in_min(24 * 60)
    spiele[2].start_time = None
    rufe_auf(spiele[3], "Platz 1")
    rufe_auf(spiele[2], "Platz 2")
    daten = uebersicht.heute_uebersicht(jetzt=in_min(1))
    assert len(daten["laufend"]) == 2 and len(daten["spieltage"]) == 1
    for pfad in ("/", "/startseite/heute", "/anzeigetafel", "/schedule", "/plaetze", "/spielleiterplan/pdf"):
        assert auth_client.get(pfad).status_code == 200, pfad


def test_mein_spielplan_nennt_den_wirklichen_platz(client, auth_client, jetzt_spiele):
    m = jetzt_spiele[3]
    m.start_time = None
    rufe_auf(m, "Platz 1", datetime.now())
    client.post("/logout")
    seite = client.get(f"/mein-spielplan?player_id={spieler(m).id}").get_data(as_text=True)
    assert "Jetzt dran" in seite and "Jetzt auf Platz 1" in seite and "Platz 2" not in seite
    plaetze_fuer_teilnehmer("nie")
    for pfad in (f"/mein-spielplan?player_id={spieler(m).id}", "/startseite/heute", "/schedule"):
        assert "Platz 1" not in client.get(pfad).get_data(as_text=True), pfad
