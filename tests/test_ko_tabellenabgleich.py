"""Ein spätes Gruppenergebnis kann die Auslosung der Endrunde überholen – dann wird gewarnt."""
from datetime import date, datetime, time

import pytest

from tennis.extensions import db
from tennis.models import Division, Match, Player, PlayerAvailability, Team
from tennis.routes.ko import tabellenabweichung

WARNUNG = "passen nicht mehr zur Gruppentabelle"
#: Gruppe B wie im August 2026: Mit dem letzten Spiel (B3 gegen B4) haben drei Teams 4 Punkte.
SPIELE = [("A1", "A2", 9, 1), ("A1", "A3", 9, 2), ("A1", "A4", 9, 3), ("A2", "A3", 9, 1), ("A2", "A4", 9, 2),
          ("A3", "A4", 9, 5), ("B2", "B3", 9, 2), ("B1", "B3", 6, 9), ("B1", "B2", 9, 6), ("B1", "B4", 9, 3),
          ("B2", "B4", 9, 3), ("B3", "B4", None, None)]


@pytest.fixture
def ausgelost(auth_client, tournament):
    div = db.session.get(Division, tournament["division_id"])
    div.scoring_format = "long_to_9"
    t = tournament["teams"]
    for a, b, x, y in SPIELE:
        db.session.add(Match(round_no=1, division_id=div.id, team1_id=t[a], team2_id=t[b], satz1score1=x, satz1score2=y,
                             round_label=f"Gruppe {a[0]}, Runde 1"))
    db.session.commit()
    auth_client.post("/ko/generate")
    for n, m in enumerate(_endrunde()):
        m.start_time, m.court = datetime(2026, 8, 15, 10 + n), f"Platz {n + 1}"
    db.session.commit()
    return t


def _endrunde():
    return Match.query.filter(db.or_(Match.is_ko.is_(True), Match.round_no >= 200)).order_by(Match.id).all()


def _paarungen():
    db.session.expire_all()
    return {m.round_label: (m.team1.name, m.team2.name) for m in _endrunde()}


def _letztes_ergebnis(client, x=9, y=3):
    m = Match.query.filter(Match.round_no == 1).order_by(Match.id.desc()).first()
    client.post(f"/match/{m.id}", data={"satz1score1": x, "satz1score2": y})


def _abweichung():
    db.session.expire_all()
    return tabellenabweichung(Division.query.filter_by(name="Test").one())


def _gleiche_ab(client, aktion, stand=None):
    return client.post("/ko/tabellenabgleich", follow_redirects=True, data={
        "division_id": Division.query.filter_by(name="Test").one().id, "aktion": aktion,
        "stand": stand or _abweichung()["stand"]}).get_data(as_text=True)


def test_spaetes_ergebnis_warnt_auf_allen_seiten(ausgelost, auth_client):
    assert _paarungen()["Halbfinale 1"] == ("Alpha", "Foxtrot")
    assert WARNUNG not in auth_client.get("/").get_data(as_text=True)
    _letztes_ergebnis(auth_client)
    for pfad in ("/", "/schedule", "/players"):
        assert auth_client.get(pfad).get_data(as_text=True).count(WARNUNG) == 1, pfad
    seite = auth_client.get("/ko").get_data(as_text=True)
    assert seite.count(WARNUNG) == 1
    assert "Bisher: Alpha gegen Foxtrot" in seite and "Laut Tabelle: Alpha gegen Echo" in seite
    assert WARNUNG not in auth_client.get("/anzeigetafel").get_data(as_text=True)
    auth_client.post("/logout")
    assert WARNUNG not in auth_client.get("/").get_data(as_text=True)


def test_ergebnis_ohne_folgen_warnt_nicht(ausgelost, auth_client):
    erstes = Match.query.filter_by(round_no=1).order_by(Match.id).first()
    auth_client.post(f"/match/{erstes.id}", data={"satz1score1": 9, "satz1score2": 5})
    assert _abweichung() is None


def test_anpassen_tauscht_teams_und_behaelt_termine(ausgelost, auth_client):
    termine = [(m.id, m.start_time, m.court) for m in _endrunde()]
    _letztes_ergebnis(auth_client)
    assert "Termine sind gleich geblieben" in _gleiche_ab(auth_client, "anpassen")
    db.session.expire_all()
    assert [(m.id, m.start_time, m.court) for m in _endrunde()] == termine
    angepasst = _paarungen()
    assert angepasst["Halbfinale 1"] == ("Alpha", "Echo") and _abweichung() is None
    auth_client.post("/ko/generate")
    assert _paarungen() == angepasst


def test_so_lassen_gilt_bis_zur_naechsten_aenderung(ausgelost, auth_client):
    _letztes_ergebnis(auth_client)
    vorher = _paarungen()
    _gleiche_ab(auth_client, "lassen")
    assert _paarungen() == vorher and _abweichung() is None
    _letztes_ergebnis(auth_client, 3, 9)
    assert _abweichung() is not None


def test_nach_dem_ersten_endrundenergebnis_nur_noch_warnung(ausgelost, auth_client):
    halbfinale = Match.query.filter_by(is_ko=True).first()
    auth_client.post(f"/match/{halbfinale.id}", data={"satz1score1": 6, "satz1score2": 1})
    _letztes_ergebnis(auth_client)
    seite = auth_client.get("/ko").get_data(as_text=True)
    assert WARNUNG in seite and 'value="anpassen"' not in seite
    vorher = _paarungen()
    _gleiche_ab(auth_client, "anpassen")
    assert _paarungen() == vorher and _abweichung() is not None


def test_von_hand_geaenderte_paarung_ist_keine_abweichung(ausgelost, auth_client):
    eins, zwei = Match.query.filter_by(is_ko=True).order_by(Match.id).all()
    auth_client.post("/ko/reassign", data={
        f"team1_{eins.id}": eins.team1_id, f"team2_{eins.id}": zwei.team2_id,
        f"team1_{zwei.id}": zwei.team1_id, f"team2_{zwei.id}": eins.team2_id})
    assert _paarungen()["Halbfinale 1"] == ("Alpha", "Bravo") and _abweichung() is None


def test_veraltete_bestaetigung_wird_abgelehnt(ausgelost, auth_client):
    _letztes_ergebnis(auth_client)
    vorher = _paarungen()
    assert "erneut prüfen" in _gleiche_ab(auth_client, "anpassen", stand="{}")
    assert _paarungen() == vorher and _abweichung() is not None


def test_trostgruppe_jeder_gegen_jeden(auth_client, tournament):
    """Bei ungleich großen Gruppen rückt ein Team aus der Trostgruppe in die Endrunde."""
    div = db.session.get(Division, tournament["division_id"])
    div.scoring_format = "long_to_9"
    t = tournament["teams"]
    db.session.get(Team, t["B4"]).group_id = None
    for a, b, x, y in SPIELE:
        if "B4" not in (a, b):
            db.session.add(Match(round_no=1, division_id=div.id, team1_id=t[a], team2_id=t[b], satz1score1=x, satz1score2=y))
    db.session.commit()
    auth_client.post("/ko/generate")
    # Echo verliert auch gegen Foxtrot und fällt aus der Endrunde.
    m = Match.query.filter_by(round_no=1, team1_id=t["B1"], team2_id=t["B2"]).one()
    auth_client.post(f"/match/{m.id}", data={"satz1score1": 1, "satz1score2": 9})
    assert _abweichung() is not None
    _gleiche_ab(auth_client, "anpassen")
    form = lambda: sorted((s.round_no, *sorted((s.team1_id, s.team2_id))) for s in _endrunde())
    angepasst = form()
    auth_client.post("/ko/generate")
    assert {x[1:] for x in form()} == {x[1:] for x in angepasst}


def _sperre_zeit(team_id, tag, **zeiten):
    spieler = db.session.get(Team, team_id).player1
    db.session.add(PlayerAvailability(player_id=spieler.id, date=tag, **zeiten))
    db.session.commit()


def _termine():
    db.session.expire_all()
    return {m.round_label: (m.start_time, m.court) for m in _endrunde()}


def test_termine_tauschen_wenn_jemand_nicht_kann(ausgelost, auth_client):
    """Echo rückt ins Halbfinale 1 um 10 Uhr, kann aber erst ab 11."""
    vorher = _termine()
    _sperre_zeit(ausgelost["B1"], date(2026, 8, 15), available_from=time(11))
    _letztes_ergebnis(auth_client)
    seite = auth_client.get("/ko").get_data(as_text=True)
    assert "tauschen diese Spiele ihren Termin" in seite and "passen diese Termine nicht" not in seite
    assert "Getauschte Termine: Halbfinale 1: Samstag, 15.08., 11:00 Uhr, Platz 2" in _gleiche_ab(auth_client, "anpassen")
    nachher = _termine()
    assert (nachher["Halbfinale 1"], nachher["Halbfinale 2"]) == (vorher["Halbfinale 2"], vorher["Halbfinale 1"])
    assert {k: v for k, v in nachher.items() if "Halb" not in k} == {k: v for k, v in vorher.items() if "Halb" not in k}


def test_unloesbarer_terminkonflikt_wird_genannt(ausgelost, auth_client):
    vorher = _termine()
    _sperre_zeit(ausgelost["B1"], date(2026, 8, 15), available_until=PlayerAvailability.GANZTAGS)
    _letztes_ergebnis(auth_client)
    grund = "Halbfinale 1 (Samstag, 15.08., 10:00 Uhr, Platz 1): Iris Echo1 kann an diesem Tag nicht"
    assert grund in auth_client.get("/ko").get_data(as_text=True)
    assert grund in _gleiche_ab(auth_client, "anpassen")
    assert _termine() == vorher and _paarungen()["Halbfinale 1"] == ("Alpha", "Echo")


def test_doppelt_verplante_spieler_werden_genannt(ausgelost, auth_client):
    """Wer in einer anderen Kategorie zur selben Zeit spielt, kann nicht nachrücken."""
    _letztes_ergebnis(auth_client)
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    p = db.session.get(Team, ausgelost["B1"]).player1_id
    gegner = [Player(first_name="Uwe", last_name=f"Muster{n}") for n in range(3)]
    db.session.add_all(gegner)
    db.session.flush()
    teams = [Team(name="X", division_id=andere.id, player1_id=p, player2_id=gegner[0].id),
             Team(name="Y", division_id=andere.id, player1_id=gegner[1].id, player2_id=gegner[2].id)]
    db.session.add_all(teams)
    db.session.flush()
    for stunde in (10, 11):
        db.session.add(Match(round_no=1, division_id=andere.id, team1_id=teams[0].id, team2_id=teams[1].id,
                             start_time=datetime(2026, 8, 15, stunde), court="Platz 9"))
    db.session.commit()
    assert "Iris Echo1 hat zur gleichen Zeit ein anderes Spiel" in auth_client.get("/ko").get_data(as_text=True)


def test_ergebnis_in_nicht_betroffenem_spiel_sperrt_nicht(ausgelost, auth_client):
    """A1 und A2 tauschen nur die Plätze in der Endrunde, die Trostrunde läuft schon."""
    trost = Match.query.filter(Match.round_no == 201).first()
    auth_client.post(f"/match/{trost.id}", data={"satz1score1": 9, "satz1score2": 4})
    m = Match.query.filter_by(round_no=1, team1_id=ausgelost["A1"], team2_id=ausgelost["A2"]).one()
    auth_client.post(f"/match/{m.id}", data={"satz1score1": 1, "satz1score2": 9})
    abweichung = _abweichung()
    assert {z[0] for z in abweichung["zeilen"]} == {"Halbfinale 1", "Halbfinale 2"} and not abweichung["gespielt"]
    _gleiche_ab(auth_client, "anpassen")
    db.session.expire_all()
    assert _abweichung() is None and db.session.get(Match, trost.id).satz1score1 == 9


def test_vor_dem_update_ausgelost(ausgelost, auth_client):
    """Ohne gemerkte Grundlage zählen die Paarungen selbst, solange sie sich noch ändern lassen."""
    div = Division.query.filter_by(name="Test").one()
    div.ko_grundlage = None
    db.session.commit()
    assert _abweichung() is None
    _letztes_ergebnis(auth_client)
    assert "von Hand geändert" in auth_client.get("/ko").get_data(as_text=True)
    _gleiche_ab(auth_client, "lassen")
    assert _abweichung() is None
    div = Division.query.filter_by(name="Test").one()
    div.ko_grundlage = None
    halbfinale = Match.query.filter_by(is_ko=True).first()
    halbfinale.satz1score1, halbfinale.satz1score2 = 9, 1
    db.session.commit()
    assert _abweichung() is None


def _tausche_gegner(client):
    eins, zwei = Match.query.filter_by(is_ko=True).order_by(Match.id).all()
    pfad, daten = f"/termin/spiel/{eins.id}", {"seite": 2, "gegen": f"{zwei.id}-2"}
    html = client.post(pfad, data=daten).get_data(as_text=True)
    kennung = html.split('name="bestaetigt" value="')[1].split('"')[0]
    client.post(pfad, data={**daten, "bestaetigt": kennung})
    db.session.expire_all()


def test_gegnertausch_ist_keine_abweichung(ausgelost, auth_client):
    vorher = _paarungen()
    _tausche_gegner(auth_client)
    assert _paarungen() != vorher and _abweichung() is None


def test_gegnertausch_ohne_gemerkte_grundlage(ausgelost, auth_client):
    Division.query.update({"ko_grundlage": None})
    db.session.commit()
    _tausche_gegner(auth_client)
    assert _abweichung() is None


def test_gegnertausch_laesst_offene_warnung_stehen(ausgelost, auth_client):
    _letztes_ergebnis(auth_client)
    assert _abweichung() is not None
    vorher = _paarungen()
    _tausche_gegner(auth_client)
    assert _paarungen() != vorher and _abweichung() is not None


def _grundlage():
    db.session.expire_all()
    return Division.query.filter_by(name="Test").one().ko_grundlage


def test_abgleich_aendert_nichts_wenn_die_tabelle_wieder_passt(ausgelost, auth_client):
    vorher, grundlage = (_paarungen(), _termine()), _grundlage()
    _letztes_ergebnis(auth_client)
    stand = _abweichung()["stand"]
    _letztes_ergebnis(auth_client, "", "")
    assert _abweichung() is None
    assert "passen schon zur Gruppentabelle" in _gleiche_ab(auth_client, "anpassen", stand)
    assert (_paarungen(), _termine()) == vorher and _grundlage() == grundlage


def test_abgleich_passt_kein_tableau_mit_anderem_aufbau_an(ausgelost, auth_client):
    """Kommen je Gruppe vier statt zwei Teams weiter, gäbe es ein Viertelfinale."""
    vorher, grundlage = (_paarungen(), _termine()), _grundlage()
    Division.query.filter_by(name="Test").one().ko_per_group = 4
    db.session.commit()
    assert "einen anderen Aufbau" in _gleiche_ab(auth_client, "anpassen")
    assert (_paarungen(), _termine()) == vorher and _grundlage() == grundlage
    assert _abweichung() is not None
