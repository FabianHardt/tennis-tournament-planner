"""Ein Team zieht zurück: Gespieltes bleibt, der Rest geht kampflos an die Gegner, und es lässt sich zurücknehmen."""
import re
from datetime import datetime, timedelta
from html import unescape

import pytest

from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Aenderung, Division, KoSlot, Match, SwissMatch, Team
from tennis.planung import rueckzug
from tennis.planung.ruecknahme import hindernis
from tennis.anzeige import aenderungen
from tennis.routes.ko import tabellenabweichung
from tennis.routes.swiss import swiss_pairings
from tennis.wertung import phasen, tabellen, weiterkommen
from tests.conftest import plaetze
from tests.test_drei_gruppen import drei_gruppen  # noqa: F401
from tests.test_ergebnisverlust import bestaetige

REIHENFOLGE = ("A1", "A2", "A3", "A4"), ("B1", "B2", "B3", "B4")


@pytest.fixture
def turnier(tournament, auth_client):
    """Gruppen, in denen das Team mit der kleineren Nummer gewinnt. Gibt {Kürzel: Team} zurück."""
    teams = {k: db.session.get(Team, nr) for k, nr in tournament["teams"].items()}
    setze_einstellung("ko_enabled", "true")
    db.session.commit()
    return teams


def _gruppenspiele(teams, offen=()):
    """Alle Gruppenspiele; `offen` nennt Paare ohne Ergebnis."""
    for gruppe in REIHENFOLGE:
        for i, a in enumerate(gruppe):
            for b in gruppe[i + 1:]:
                satz = (None, None) if (a, b) in offen else (6, 2)
                db.session.add(Match(round_no=1, division_id=teams[a].division_id, team1_id=teams[a].id,
                                     team2_id=teams[b].id, round_label=f"Gruppe {a[0]}, Runde 1",
                                     satz1score1=satz[0], satz1score2=satz[1], satz2score1=satz[0],
                                     satz2score2=satz[1]))
    db.session.commit()


def _post(client, pfad, **daten):
    html = client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
    db.session.expire_all()
    return unescape(html)


def _zurueck(client, team):
    return _post(client, f"/teams/{team.id}/rueckzug")


def _wieder_dabei(client, team):
    return _post(client, f"/teams/{team.id}/rueckzug/zuruecknehmen")


def _vorschau(client, team):
    return unescape(client.get(f"/teams/{team.id}/rueckzug").get_data(as_text=True))


def _spiel(label):
    return Match.query.filter_by(round_label=label).first()


def _sieg(client, label, seite=1):
    m = _spiel(label)
    return _post(client, f"/match/{m.id}", satz1score1=6 if seite == 1 else 1, satz1score2=1 if seite == 1 else 6)


def _tabelle(teams, gruppe="A"):
    return [z.team_name for z in tabellen.compute_standings(
        teams["A1"].division_id, team_ids=[t.id for k, t in teams.items() if k[0] == gruppe])]


def _endrundenteams():
    return {t.name for m in Match.query.filter(Match.is_ko | (Match.round_no >= 200)) for t in (m.team1, m.team2)}


def _alles():
    db.session.expire_all()
    return [[[getattr(o, c.name) for c in modell.__table__.columns] for o in modell.query.order_by(modell.id)]
            for modell in (Match, SwissMatch, Team, KoSlot, Division)]


# --- Gruppenphase ---

def test_gespieltes_bleibt_und_offenes_geht_an_den_gegner(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4"), ("A2", "A3")])
    gespielt = {m.id: (m.satz1score1, m.result_type) for m in Match.query if m.is_completed}
    html = _zurueck(auth_client, turnier["A1"])
    assert "Alpha ist zurückgezogen. Ein Spiel geht kampflos an den Gegner." in html
    assert {m.id: (m.satz1score1, m.result_type) for m in Match.query if m.id in gespielt} == gespielt
    gegen_a4 = Match.query.filter_by(team1_id=turnier["A1"].id, team2_id=turnier["A4"].id).one()
    assert gegen_a4.result_type == "walkover_team2"
    offen = [m for m in Match.query if not m.is_completed]
    assert [(m.team1.name, m.team2.name) for m in offen] == [("Bravo", "Charlie")]


def test_steht_hinten_und_die_anderen_ruecken_auf(turnier, auth_client):
    _gruppenspiele(turnier)
    assert _tabelle(turnier) == ["Alpha", "Bravo", "Charlie", "Delta"]
    _zurueck(auth_client, turnier["A1"])
    assert _tabelle(turnier) == ["Bravo", "Charlie", "Delta", "Alpha"]
    _post(auth_client, "/ko/generate")
    halbfinals = {t.name for m in Match.query.filter_by(round_no=101) for t in (m.team1, m.team2)}
    assert halbfinals == {"Bravo", "Charlie", "Echo", "Foxtrot"}
    assert "Alpha" not in _endrundenteams(), "auch nicht in der Trostrunde"
    assert {"Delta", "Golf", "Hotel"} <= _endrundenteams()
    assert tabellenabweichung(turnier["A1"].division) is None


def test_vorschau_zeigt_alles_und_speichert_nichts(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4")])
    vorher, protokoll = _alles(), Aenderung.query.count()
    html = _vorschau(auth_client, turnier["A1"])
    assert "2 Ergebnisse bleiben" in html and "Sieg für Delta" in html
    assert "Die anderen der Gruppe rücken auf" in html and "Gruppe A danach" in html
    zeilen = re.findall(r"<tr><td>(\d)</td><td>(.*?)</td><td>\d+</td><td>(\d)</td></tr>", html)
    assert zeilen[0] == ("1", "Bravo", "2") and zeilen[-1] == ("4", "Alpha (zurückgezogen)", "1")
    assert _alles() == vorher and Aenderung.query.count() == protokoll


def test_zuruecknehmen_stellt_alles_wieder_her(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4"), ("A1", "A3")])
    vorher = _alles()
    _zurueck(auth_client, turnier["A1"])
    assert _alles() != vorher
    assert "2 Spiele sind wieder offen" in _wieder_dabei(auth_client, turnier["A1"])
    assert _alles() == vorher


def test_frueheres_kampfloses_spiel_bleibt_beim_zuruecknehmen(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4")])
    frueher = Match.query.filter_by(team1_id=turnier["A1"].id, team2_id=turnier["A3"].id).one()
    _post(auth_client, f"/match/{frueher.id}", result_type="walkover_team2")
    _zurueck(auth_client, turnier["A1"])
    assert "Ein Spiel ist wieder offen" in _wieder_dabei(auth_client, turnier["A1"])
    assert frueher.result_type == "walkover_team2"


def test_zwei_teams_einer_gruppe_ziehen_zurueck(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A2"), ("A1", "A3"), ("A2", "A3")])
    _zurueck(auth_client, turnier["A1"])
    _zurueck(auth_client, turnier["A2"])
    duell = Match.query.filter_by(team1_id=turnier["A1"].id, team2_id=turnier["A2"].id).one()
    assert duell.result_type == "walkover_team2", "Bravo war länger dabei"
    _wieder_dabei(auth_client, turnier["A1"])
    assert duell.result_type == "walkover_team1"
    assert not Match.query.filter_by(team1_id=turnier["A1"].id, team2_id=turnier["A3"].id).one().is_completed


def test_zu_kleine_gruppe_wird_trotzdem_ausgelost_und_geht_kampflos_aus(turnier, auth_client):
    _gruppenspiele(turnier)
    turnier["A1"].division.ko_per_group = 4
    db.session.commit()
    assert "es bleiben aber nur 3" in _vorschau(auth_client, turnier["A1"])
    _zurueck(auth_client, turnier["A1"])
    _post(auth_client, "/ko/generate")
    spiele = [m for m in Match.query.filter_by(is_ko=True) if turnier["A1"] in (m.team1, m.team2)]
    assert len(spiele) == 1 and spiele[0].result_type.startswith("walkover")
    assert sum(not m.is_completed for m in Match.query.filter_by(round_no=100)) == 3


@pytest.mark.parametrize("begonnen, art", [(False, "walkover_team2"), (True, "retirement_team2")])
def test_laufendes_spiel_zaehlt_als_aufgabe(turnier, auth_client, begonnen, art):
    _gruppenspiele(turnier, offen=[("A1", "A4")])
    m = Match.query.filter_by(team1_id=turnier["A1"].id, team2_id=turnier["A4"].id).one()
    m.aufgerufen_am, m.aufruf_platz = datetime.now(), "Platz 1"
    m.begonnen_am = datetime.now() if begonnen else None
    db.session.commit()
    assert ("als Aufgabe" in _vorschau(auth_client, turnier["A1"])) is begonnen
    _zurueck(auth_client, turnier["A1"])
    assert m.result_type == art and not m.auf_platz()
    assert bool(m.aufruf_platz) is begonnen
    _wieder_dabei(auth_client, turnier["A1"])
    assert not m.is_completed and not m.auf_platz()


def test_aussichten_rechnen_ohne_das_team(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A2", "A3")])
    division = turnier["A1"].division
    _zurueck(auth_client, turnier["A1"])
    lagen = weiterkommen.lagen(division)
    assert lagen[turnier["A1"].id].status == weiterkommen.UNMOEGLICH
    assert lagen[turnier["A2"].id].status == weiterkommen.SICHER
    assert lagen[turnier["A3"].id].status == weiterkommen.SICHER
    assert lagen[turnier["A4"].id].status == weiterkommen.UNMOEGLICH
    assert weiterkommen.ausblick(turnier["A1"]) is None


def test_neuer_spielplan_wertet_wieder_kampflos(turnier, auth_client):
    _gruppenspiele(turnier)
    _zurueck(auth_client, turnier["A1"])
    bestaetige(auth_client, "/schedule/generate")
    eigene = rueckzug.spiele(turnier["A1"])
    assert len(eigene) == 3 and all(m.result_type.startswith("walkover") for m in eigene)
    assert sum(not m.is_completed for m in Match.query) == 9


# --- Endrunde ---

@pytest.fixture
def endrunde(turnier, auth_client):
    """Halbfinals: Alpha gegen Foxtrot, Echo gegen Bravo. Trostrunde: Charlie gegen Hotel, Golf gegen Delta."""
    _gruppenspiele(turnier)
    _post(auth_client, "/ko/generate")
    return turnier


def test_nach_der_auslosung_rueckt_niemand_nach(endrunde, auth_client):
    html = _vorschau(auth_client, endrunde["A1"])
    assert "rückt niemand nach" in html and "Auch spätere Spiele" in html
    _zurueck(auth_client, endrunde["A1"])
    halbfinale = _spiel("Halbfinale 1")
    assert {halbfinale.team1.name, halbfinale.team2.name} == {"Alpha", "Foxtrot"}
    assert rueckzug.ergebnisse.match_winner_loser(halbfinale)[0].name == "Foxtrot"
    assert _tabelle(endrunde)[0] == "Alpha", "der erspielte Gruppenplatz bleibt"
    assert tabellenabweichung(endrunde["A1"].division) is None


def test_auch_das_spiel_um_platz_drei_geht_kampflos_aus(endrunde, auth_client):
    _zurueck(auth_client, endrunde["A1"])
    _sieg(auth_client, "Halbfinale 2")
    platz3 = _spiel("Spiel um Platz 3")
    assert "Alpha" in (platz3.team1.name, platz3.team2.name)
    assert rueckzug.ergebnisse.match_winner_loser(platz3)[0].name == "Bravo"
    assert not _spiel("Finale").is_completed


def test_letztes_halbfinale_legt_das_finale_an_und_laesst_sich_zuruecknehmen(endrunde, auth_client):
    _sieg(auth_client, "Halbfinale 2")
    db.session.add(KoSlot(division_id=endrunde["A1"].division_id, round_no=102, label="Finale", court="Platz 1",
                          start_time=datetime.now().replace(microsecond=0) + timedelta(days=1),
                          team1_hint="Sieger Halbfinale 1", team2_hint="Sieger Halbfinale 2"))
    db.session.commit()
    termin = KoSlot.query.one().start_time
    _zurueck(auth_client, endrunde["A1"])
    assert _spiel("Finale").start_time == termin and KoSlot.query.count() == 0
    assert "Ein Spiel ist wieder offen" in _wieder_dabei(auth_client, endrunde["A1"])
    assert _spiel("Finale") is None and _spiel("Spiel um Platz 3") is None
    assert [(s.label, s.start_time, s.team1_hint) for s in KoSlot.query] == [("Finale", termin, "Sieger Halbfinale 1")]
    assert not _spiel("Halbfinale 1").is_completed and _spiel("Halbfinale 2").is_completed


def test_nach_gespieltem_finale_geht_es_nicht_mehr_zurueck(endrunde, auth_client):
    _sieg(auth_client, "Halbfinale 2")
    _zurueck(auth_client, endrunde["A1"])
    _sieg(auth_client, "Finale")
    vorher = _alles()
    html = _wieder_dabei(auth_client, endrunde["A1"])
    assert "lässt sich nicht zurücknehmen" in html and "hat schon ein Ergebnis" in html
    assert _alles() == vorher


def test_trostrunde_geht_kampflos_weiter(endrunde, auth_client):
    runde1 = Match.query.filter_by(round_no=201).order_by(Match.id).all()
    eigenes = next(m for m in runde1 if endrunde["A3"] in (m.team1, m.team2))
    anderes = next(m for m in runde1 if m is not eigenes)
    _post(auth_client, f"/match/{anderes.id}", satz1score1=6, satz1score2=1)
    _zurueck(auth_client, endrunde["A3"])
    runde2 = Match.query.filter_by(round_no=202).all()
    assert len(runde2) == 2
    for m in runde2:
        assert m.is_completed is (endrunde["A3"] in (m.team1, m.team2))
    assert "Ein Spiel ist wieder offen" in _wieder_dabei(auth_client, endrunde["A3"])
    assert Match.query.filter_by(round_no=202).count() == 0


def test_vor_der_auslosung_zurueckgezogen_bleibt_danach_draussen(turnier, auth_client):
    _gruppenspiele(turnier)
    _zurueck(auth_client, turnier["A1"])
    _post(auth_client, "/ko/generate")
    assert "ohne das Team ausgelost" in _wieder_dabei(auth_client, turnier["A1"])
    assert turnier["A1"].zurueckgezogen_am


def test_neu_auslosen_laesst_das_team_weg(endrunde, auth_client):
    _zurueck(auth_client, endrunde["A1"])
    _post(auth_client, "/ko/generate")
    assert "Alpha" not in _endrundenteams()
    assert {"Bravo", "Charlie"} <= {t.name for m in Match.query.filter_by(round_no=101) for t in (m.team1, m.team2)}


def test_beide_halbfinalgegner_ziehen_zurueck(endrunde, auth_client):
    _zurueck(auth_client, endrunde["A1"])
    _zurueck(auth_client, endrunde["B2"])
    _sieg(auth_client, "Halbfinale 2")
    assert _spiel("Finale").is_completed and _spiel("Spiel um Platz 3").is_completed
    assert rueckzug.ergebnisse.match_winner_loser(_spiel("Finale"))[0].name == "Echo"


def test_spaetes_gruppenspiel_nach_der_auslosung(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A3", "A4")])
    _post(auth_client, "/ko/generate")
    _zurueck(auth_client, turnier["A4"])
    assert Match.query.filter_by(team1_id=turnier["A3"].id, team2_id=turnier["A4"].id).one().is_completed
    _wieder_dabei(auth_client, turnier["A4"])
    assert not Match.query.filter_by(team1_id=turnier["A3"].id, team2_id=turnier["A4"].id).one().is_completed


def test_team_mit_freilos_faellt_aus(drei_gruppen, auth_client):  # noqa: F811
    _post(auth_client, "/ko/generate")
    gesetzt = phasen.freilose(drei_gruppen.id)[0]
    assert "Auch spätere Spiele" in _vorschau(auth_client, gesetzt)
    assert "Offene Spiele gab es nicht" in _zurueck(auth_client, gesetzt)
    _sieg(auth_client, "Viertelfinale 1")
    _sieg(auth_client, "Viertelfinale 2")
    halbfinale = _spiel("Halbfinale 1")
    assert gesetzt == halbfinale.team1 and halbfinale.result_type == "walkover_team2"
    assert not _spiel("Halbfinale 2").is_completed


def test_start_mit_vorschau_und_terminen(turnier, auth_client):
    plaetze()
    _gruppenspiele(turnier)
    _zurueck(auth_client, turnier["A1"])
    daten = {"start_date": f"{datetime.now() + timedelta(days=3):%Y-%m-%d}", "start_time": "09:00", "duration": "60"}
    vorher = _alles()
    _post(auth_client, "/ko/start", vorschau="1", **daten)
    assert _alles() == vorher
    _post(auth_client, "/ko/start", **daten)
    assert Match.query.filter_by(is_ko=True).count() == 2 and "Alpha" not in _endrundenteams()


# --- Schweizer System ---

@pytest.fixture
def schweizer(turnier):
    setze_einstellung("swiss_enabled", "true")
    for a, b in (("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")):
        db.session.add(SwissMatch(round_no=1, division_id=turnier[a].division_id, team1_id=turnier[a].id,
                                  team2_id=turnier[b].id))
    db.session.commit()
    return turnier


def test_schweizer_system_lost_das_team_nicht_mehr(schweizer, auth_client):
    assert "nicht mehr ausgelost" in _vorschau(auth_client, schweizer["A1"])
    _zurueck(auth_client, schweizer["A1"])
    assert SwissMatch.query.filter_by(team1_id=schweizer["A1"].id).one().result_type == "walkover_team2"
    _post(auth_client, "/swiss/generate", round=2)
    runde2 = SwissMatch.query.filter_by(round_no=2).all()
    dabei = [t for m in runde2 for t in (m.team1, m.team2) if t]
    assert len(dabei) == 7 and schweizer["A1"] not in dabei
    assert sum(m.team2 is None for m in runde2) == 1
    assert "Schweizer System ist schon ausgelost" in _wieder_dabei(auth_client, schweizer["A1"])
    assert "Alpha (zurückgezogen)" in auth_client.get("/swiss").get_data(as_text=True)


def test_schweizer_system_zuruecknehmen(schweizer, auth_client):
    vorher = _alles()
    _zurueck(auth_client, schweizer["A1"])
    _wieder_dabei(auth_client, schweizer["A1"])
    assert _alles() == vorher


def test_schweizer_system_mit_zu_wenigen_teams(schweizer, auth_client):
    for k in list(schweizer)[:7]:
        _zurueck(auth_client, schweizer[k])
    with auth_client.application.test_request_context():
        from flask import session
        session["division_id"] = schweizer["A1"].division_id
        paarungen, freilos = swiss_pairings(2)
    assert paarungen == [] and freilos == schweizer["B4"]


# --- Sichtbar, Protokoll, Sperren ---

def test_ist_fuer_alle_sichtbar_ohne_grund(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4")])
    _zurueck(auth_client, turnier["A1"])
    assert "Rückzug zurücknehmen" in auth_client.get("/teams").get_data(as_text=True)
    assert "zurückgezogen" in auth_client.get("/groups").get_data(as_text=True)
    auth_client.post("/logout")
    spieler = turnier["A1"].player1_id
    assert "Alpha ist zurückgezogen" in auth_client.get(f"/mein-spielplan?player_id={spieler}").get_data(as_text=True)
    plan = auth_client.get("/schedule/board").get_data(as_text=True)
    assert plan.count(">zurückgezogen<") == 1


def test_protokoll_nennt_den_rueckzug_und_verweist_auf_teams(turnier, auth_client):
    _gruppenspiele(turnier, offen=[("A1", "A4")])
    _zurueck(auth_client, turnier["A1"])
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert "spielt mit" in html and "zurückgezogen" in html
    vorgang, namen = aenderungen.finde(Aenderung.query.order_by(Aenderung.id.desc()).first().vorgang)
    assert hindernis(vorgang, namen) == "Den Rückzug eines Teams änderst du unter „Teams“."
    _wieder_dabei(auth_client, turnier["A1"])
    vorgang, _ = aenderungen.finde(Aenderung.query.order_by(Aenderung.id.desc()).first().vorgang)
    assert "Rückzug zurückgenommen" in aenderungen.titel(vorgang)


def test_ohne_spielplan_zweimal_oder_fremdes_team(turnier, auth_client):
    assert "Der Spielplan steht noch nicht" in _zurueck(auth_client, turnier["A1"])
    assert turnier["A1"].zurueckgezogen_am is None
    _gruppenspiele(turnier)
    assert "nicht zurückgezogen" in _wieder_dabei(auth_client, turnier["A1"])
    _zurueck(auth_client, turnier["A1"])
    seit = turnier["A1"].zurueckgezogen_am
    assert "schon zurückgezogen" in _zurueck(auth_client, turnier["A1"])
    assert turnier["A1"].zurueckgezogen_am == seit
    assert "Team nicht gefunden" in _post(auth_client, "/teams/99999/rueckzug")
    assert "Team nicht gefunden" in _post(auth_client, "/teams/99999/rueckzug/zuruecknehmen")
    assert "Team nicht gefunden" in _post(auth_client, f"/teams/{turnier['A1'].id}/ersatz")
