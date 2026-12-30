"""Was Schweizer System und Freizeit gemeinsam nutzen – und wo sie früher auseinanderliefen."""
from datetime import datetime

import pytest

from tennis.planung import spieltermine
from tennis.wertung import ergebnisse
from tennis.extensions import db as _db
from tennis.models import Division, FreizeitMatch, Match, Player, Setting, SwissMatch, Team
from tests.conftest import plaetze

PLAN = {"plan_start_date": "2026-08-15", "plan_start_time": "10:00", "plan_duration": "60"}


@pytest.fixture(autouse=True)
def modi_an(tournament):
    for name in ("swiss_enabled", "freizeit_enabled"):
        _db.session.merge(Setting(key=name, value="true"))
    _db.session.commit()


@pytest.fixture()
def swiss_spiel(auth_client, tournament):
    auth_client.post("/swiss/generate", data={"round": 1})
    return SwissMatch.query.first().id


def _freizeitspiel(tournament, versatz=0):
    ids = [p.id for p in Player.query.order_by(Player.id).offset(versatz).limit(4)]
    m = FreizeitMatch(round_no=1, division_id=tournament["division_id"],
                      team1_player1_id=ids[0], team1_player2_id=ids[1],
                      team2_player1_id=ids[2], team2_player2_id=ids[3])
    _db.session.add(m)
    _db.session.commit()
    return m.id


def _ergebnis(mid, a="", b="", typ="normal", stand=None):
    daten = {f"result_type_{mid}": typ, f"satz1score1_{mid}": a, f"satz1score2_{mid}": b}
    return daten if stand is None else {**daten, f"stand_{mid}": stand}


def _mixed(tournament, frauen=8, ohne=0):
    _db.session.get(Division, tournament["division_id"]).discipline = "Mixed"
    spieler = Player.query.order_by(Player.id).all()
    for i, p in enumerate(spieler):
        p.gender = "Frau" if i < frauen else "Mann"
    for p in spieler[len(spieler) - ohne:]:
        p.gender = None
    _db.session.commit()


# --- Ergebnisse ---------------------------------------------------------------

def test_swiss_alte_seite_ueberschreibt_kein_neueres_ergebnis(auth_client, swiss_spiel):
    leer = ergebnisse.ergebnis_stand(_db.session.get(SwissMatch, swiss_spiel))
    assert f'name="stand_{swiss_spiel}"' in auth_client.get("/swiss?round=1").get_data(as_text=True)
    auth_client.post("/swiss?round=1", data=_ergebnis(swiss_spiel, "6", "1", stand=leer))
    auth_client.post("/swiss?round=1", data=_ergebnis(swiss_spiel, stand=leer))
    assert _db.session.get(SwissMatch, swiss_spiel).satz1score1 == 6


def test_swiss_zaehlt_ein_korrigiertes_wo_als_gespielt(auth_client, swiss_spiel):
    team = _db.session.get(SwissMatch, swiss_spiel).team1_id
    verlauf = []
    for daten in (_ergebnis(swiss_spiel, "6", "1"), _ergebnis(swiss_spiel, typ="walkover_team1"),
                  _ergebnis(swiss_spiel, typ="walkover_team1"), _ergebnis(swiss_spiel, "6", "1"),
                  _ergebnis(swiss_spiel)):
        auth_client.post("/swiss?round=1", data=daten)
        verlauf.append(_db.session.get(Team, team).games_played)
    assert verlauf == [1, 0, 0, 1, 0]


def test_freizeit_wo_senkt_den_spielzaehler_nicht(auth_client, tournament):
    mid = _freizeitspiel(tournament)
    pid = _db.session.get(FreizeitMatch, mid).team1_player1_id
    _db.session.get(Player, pid).games_played = 3
    _db.session.commit()
    for _ in range(3):
        auth_client.post("/freizeit?round=1", data={
            "save_results": "1", **_ergebnis(mid, typ="walkover_team1")})
    assert _db.session.get(Player, pid).games_played == 3


def test_freilos_ist_erledigt_aber_nicht_gespielt():
    m = SwissMatch(round_no=1, team1_id=1, result_type="bye")
    assert m.is_completed and not m.is_played
    assert ergebnisse.determine_winner(m)["winner"] == "team1"


# --- Zeitplan -----------------------------------------------------------------

def test_freizeit_belegt_keinen_vergebenen_platz(auth_client, tournament):
    plaetze("Platz 1")
    t = tournament["teams"]
    _db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=t["B1"],
                          team2_id=t["B2"], start_time=datetime(2026, 8, 15, 10), court="Platz 1"))
    mid = _freizeitspiel(tournament)
    auth_client.post("/freizeit?round=1", data={**PLAN, "set_freizeit_schedule": "1"})
    m = _db.session.get(FreizeitMatch, mid)
    assert (m.start_time, m.court) == (datetime(2026, 8, 15, 11), "Platz 1")


def test_gemeinsame_planung_setzt_niemanden_gleichzeitig_an(auth_client, tournament):
    """Dieselbe Person in zwei Kategorien: verschiedene Teams, aber nur ein Körper."""
    t = {k: _db.session.get(Team, v) for k, v in tournament["teams"].items()}
    andere = Division(name="Zweite")
    _db.session.add(andere)
    _db.session.flush()
    x = Team(name="X", division_id=andere.id, player1_id=t["A1"].player1_id, player2_id=t["B1"].player1_id)
    y = Team(name="Y", division_id=andere.id, player1_id=t["B2"].player1_id, player2_id=t["B3"].player1_id)
    _db.session.add_all([x, y])
    _db.session.flush()
    _db.session.add_all([
        Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A1"].id, team2_id=t["A2"].id),
        Match(round_no=1, division_id=andere.id, team1_id=x.id, team2_id=y.id)])
    _db.session.commit()
    geplant, offen = spieltermine.plan_all_divisions_with_constraints(
        datetime(2026, 8, 15, 10), 60, ["Platz 1", "Platz 2"])
    assert not offen and len({zeit for _m, zeit, _c in geplant}) == 2


@pytest.mark.parametrize("pfad,schalter", [
    ("/swiss?round=1", "set_swiss_schedule"), ("/freizeit?round=1", "set_freizeit_schedule")])
@pytest.mark.parametrize("aenderung,meldung", [
    ({"plan_start_time": ""}, "Datum, Uhrzeit und Spieldauer"), ({"plan_duration": "-5"}, "Datum, Uhrzeit und Spieldauer"), ({"plan_duration": ""}, "Datum, Uhrzeit und Spieldauer"),
    ({"plan_start_date": "morgen"}, "Ungültiges Datum")])
def test_beide_modi_melden_eingabefehler_gleich(auth_client, pfad, schalter, aenderung, meldung):
    plaetze()
    html = auth_client.post(pfad, data={**PLAN, schalter: "1", **aenderung},
                            follow_redirects=True).get_data(as_text=True)
    assert meldung in html


# --- Mixed --------------------------------------------------------------------

def test_freizeit_mixed_lost_nach_geschlecht_und_mischt(auth_client, tournament):
    _mixed(tournament)
    auslosungen = set()
    for _ in range(8):
        FreizeitMatch.query.delete()
        _db.session.commit()
        auth_client.post("/freizeit?round=1", data={"draw_teams": "1", "num_parallel": "4"})
        spiele = FreizeitMatch.query.all()
        assert len(spiele) == 4
        for m in spiele:
            assert {m.team1_player1.gender, m.team1_player2.gender} == {"Mann", "Frau"}
            assert {m.team2_player1.gender, m.team2_player2.gender} == {"Mann", "Frau"}
        auslosungen.add(tuple(tuple(spieltermine.spieler_ids(m)) for m in spiele))
    assert len(auslosungen) > 1


def test_freizeit_mixed_nennt_personen_ohne_geschlecht(auth_client, tournament):
    _mixed(tournament, frauen=15, ohne=1)
    html = auth_client.post("/freizeit?round=1", data={"draw_teams": "1"},
                            follow_redirects=True).get_data(as_text=True)
    assert FreizeitMatch.query.count() == 0
    assert "2 Frauen und 2 Männer" in html and "Pete Hotel2" in html


def test_unmoegliche_mixed_losung_laesst_die_teams_stehen(auth_client, tournament):
    _mixed(tournament, frauen=16)
    auth_client.post("/teams/auto-draw")
    assert Team.query.count() == 8


def test_teams_seite_und_losung_nennen_personen_ohne_geschlecht(auth_client, tournament):
    _mixed(tournament, ohne=1)
    html = auth_client.post("/teams/auto-draw", follow_redirects=True).get_data(as_text=True)
    assert Team.query.count() == 7
    assert html.count("Ohne Geschlecht und deshalb nicht dabei: Pete Hotel2") == 2
