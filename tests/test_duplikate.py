"""Doppelt angelegte Spieler: warnen, als verschieden markieren, zusammenführen."""
from datetime import date, datetime, time, timedelta

import pytest

from tennis import duplikate, turniere
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import (Anmeldung, Division, FreizeitMatch, Match, Participation, Player, PlayerAvailability,
                           Team, Turnierteilnahme)

BANNER = "vielleicht doppelt angelegt"
ALLE = turniere.ALLE_TURNIERE


@pytest.fixture
def chef(auth_client):
    for name in ("Herren", "Mixed"):
        db.session.add(Division(name=name, discipline="Herren Doppel"))
    db.session.commit()
    return auth_client


def _p(vor, nach, **angaben):
    p = Player(first_name=vor, last_name=nach, **angaben)
    db.session.add(p)
    db.session.commit()
    return p


def _div(name="Herren"):
    return Division.query.filter_by(name=name).one()


def _team(a, b, division="Herren", name=None):
    d = _div(division).id if division else None
    anmeldung = Anmeldung(player1_id=a.id, player2_id=b.id, division_id=d)
    team = Team(name=name or f"{a.name} & {b.name}", player1_id=a.id, player2_id=b.id, division_id=d,
                anmeldung=anmeldung)
    db.session.add(team)
    for p in (a, b) if d else ():
        db.session.add(Participation(player_id=p.id, division_id=d))
    db.session.commit()
    return team


def _zusammen(client, a, b, **wahl):
    seite = client.post(f"/players/zusammenfuehren/{a.id}/{b.id}", data=wahl, follow_redirects=True)
    db.session.expire_all()
    return seite.get_data(as_text=True)


def _gefunden():
    return duplikate.anzahl()


# --- Finden ------------------------------------------------------------------------------------

@pytest.mark.parametrize("eins, zwei, treffer", [
    ((("Max", "Müller"), {}), (("max", "Mueller "), {}), True),
    ((("Max", "Muster"), {}), (("Muster", "Max"), {}), True),
    ((("René", "Groß"), {}), (("Rene", "Gross"), {}), True),
    ((("Anna-Lena", "Beck"), {}), (("Anna Lena", "Beck"), {}), True),
    ((("Max", "Meier"), {}), (("Max", "Meyer"), {}), False),
    ((("Max", "Meier"), {"mobile_phone": "0170 123 4567"}), (("Max", "Meyer"), {"mobile_phone": "+49 170/1234567"}), True),
    ((("Max", "Meier"), {"birth_year": 1960, "club_name": "TC X"}),
     (("Max", "Meyer"), {"birth_year": 1960, "club_name": "tc x"}), True),
    ((("Max", "Meier"), {"birth_year": 1960}), (("Max", "Meyer"), {"birth_year": 1960}), False),
    ((("Max", "Muster"), {"mobile_phone": "0170 1234567"}), (("Max Peter", "Muster"), {"mobile_phone": "0170 1234567"}), True),
    ((("Jan", "Beck"), {"mobile_phone": "0170 1234567", "gender": "Mann"}),
     (("Jana", "Beck"), {"mobile_phone": "0170 1234567", "gender": "Frau"}), False),
    ((("Eva", "Beck"), {"mobile_phone": "0170 1234567"}), (("Udo", "Beck"), {"mobile_phone": "0170 1234567"}), False),
    ((("", "Beck"), {}), (("", "Beck"), {}), False),
])
def test_erkennen(app, eins, zwei, treffer):
    for name, angaben in (eins, zwei):
        _p(*name, **angaben)
    assert _gefunden() == treffer


def test_warnung_nur_fuer_admins_und_bis_zur_entscheidung(chef):
    a = _p("Max", "Muster")
    assert BANNER not in chef.get("/").get_data(as_text=True)
    chef.post("/players", data={"first_name": "Max", "last_name": "Muster"})
    assert BANNER in chef.get("/players").get_data(as_text=True)
    b = Player.query.filter(Player.id != a.id).one()
    assert "Gleicher Name" in chef.get("/players/duplikate").get_data(as_text=True)
    chef.post(f"/players/verschieden/{b.id}/{a.id}")
    seite = chef.get("/players/duplikate").get_data(as_text=True)
    assert _gefunden() == 0 and "Als verschieden markiert (1)" in seite
    _p("Max", "Muster")
    assert _gefunden() == 2
    chef.post("/logout")
    assert BANNER not in chef.get("/").get_data(as_text=True)


# --- Zusammenführen ----------------------------------------------------------------------------

def test_angaben_waehlen_und_leere_ergaenzen(chef):
    a = _p("Max", "Muster", birth_year=1960, zuletzt_dabei=date(2024, 8, 1))
    b = _p("Max", "Mustér", birth_year=1961, mobile_phone="0170 1", gender="Mann", zuletzt_dabei=date(2026, 8, 1), loeschwunsch=True)
    seite = chef.get(f"/players/zusammenfuehren/{b.id}/{a.id}").get_data(as_text=True)
    assert "Geburtsjahr: Was stimmt?" in seite and "Handynummer: Was stimmt?" not in seite
    assert "nur noch einmal gespeichert" in _zusammen(chef, b, a, geburtsjahr=b.id, name="999")
    p = Player.query.one()
    assert (p.id, p.name, p.birth_year, p.mobile_phone, p.gender) == (a.id, "Max Muster", 1961, "0170 1", "Mann")
    assert p.zuletzt_dabei == date(2026, 8, 1) and p.loeschwunsch


def test_alles_zieht_mit_um_und_teamname_folgt(chef):
    a, b, u, k = _p("Max", "Meier"), _p("Max", "Meyer"), _p("Udo", "Frei"), _p("Kai", "Neu")
    team, eigen = _team(b, u), _team(b, k, "Mixed", name="Die Wilden")
    db.session.add_all([
        Participation(player_id=a.id, division_id=_div().id, status="withdrawn"),
        FreizeitMatch(round_no=1, division_id=_div().id, team1_player1_id=b.id, team2_player1_id=k.id),
        PlayerAvailability(player_id=a.id, date=date(2027, 8, 1), available_until=time(0)),
        PlayerAvailability(player_id=b.id, date=date(2027, 8, 1), available_until=time(0)),
        PlayerAvailability(player_id=b.id, date=date(2027, 8, 2), available_from=time(17))])
    a.fee, a.games_played, b.fee, b.games_played = 30, 1, 30, 2
    db.session.commit()
    alt = b.id
    _zusammen(chef, a, b)
    assert team.player1_id == a.id and team.anmeldung.player1_id == a.id
    assert (team.name, eigen.name) == ("Max Meier & Udo Frei", "Die Wilden")
    assert {(t.division.name, t.status) for t in Participation.query.filter_by(player_id=a.id)} == {
        ("Herren", "active"), ("Mixed", "active")}
    assert PlayerAvailability.query.filter_by(player_id=a.id).count() == 2
    assert (a.fee, a.games_played, Turnierteilnahme.query.count()) == (30, 3, 1)
    assert FreizeitMatch.query.one().team1_player1_id == a.id
    assert _verweise_auf(alt) == []


def _verweise_auf(pid):
    return [f"{t.name}.{s.name}" for t in db.metadata.sorted_tables for s in duplikate._spieler_spalten(t)
            if db.session.execute(db.select(t).where(s == pid)).first()]


def test_auch_archivierte_turniere_ziehen_mit(chef):
    a, u = _p("Max", "Muster"), _p("Udo", "Frei")
    team = _team(a, u)
    a.fee = 20
    db.session.commit()
    archiv = turniere.aktuelles_turnier().id
    turniere.beginne_neues(archiv, "Neu", date(2027, 8, 1), date(2027, 8, 3))
    b = _p("Max", "Muster")
    _team(b, _p("Kai", "Neu"))
    a.fee, b.fee = 0, 25
    db.session.commit()
    neu = b.id
    _zusammen(chef, a, b)
    assert _verweise_auf(neu) == [] and Player.query.filter_by(last_name="Muster").count() == 1
    assert Team.query.execution_options(**ALLE).filter_by(player1_id=a.id).count() == 2
    assert {t.fee for t in Turnierteilnahme.query.execution_options(**ALLE)} == {20, 25}
    assert team.id in {t.id for t in Team.query.execution_options(**ALLE)}


def test_im_archiv_wird_nichts_zusammengefuehrt(chef):
    a, b = _p("Max", "Muster"), _p("Max", "Muster")
    archiv = turniere.aktuelles_turnier().id
    turniere.beginne_neues(archiv, "Neu", date(2027, 8, 1), date(2027, 8, 3))
    for auf in ("0", "1"):
        chef.post(f"/turniere/{archiv}/oeffnen", data={"auf": auf})
        chef.post(f"/turniere/{archiv}/ansehen")
        assert BANNER not in chef.get("/").get_data(as_text=True)
        _zusammen(chef, a, b)
        assert Player.query.count() == 2
    # Die Seite selbst wechselt ins aktuelle Turnier.
    chef.get("/players/duplikate")
    _zusammen(chef, a, b)
    assert Player.query.count() == 1


def test_zweimal_selbst_angemeldet(chef):
    """Erst eine Anmeldung abmelden, dann lassen sich beide Personen zusammenführen."""
    a, u, b, v = _p("Max", "Muster"), _p("Udo", "Frei"), _p("Max", "Muster"), _p("Udo", "Frei")
    _team(a, u, None)
    zweite = _team(b, v, None).anmeldung.id
    assert "Beide sind ohne Kategorie gemeldet" in _zusammen(chef, a, b)
    assert Player.query.count() == 4
    chef.post(f"/anmeldungen/{zweite}/abmelden")
    _zusammen(chef, a, b)
    _zusammen(chef, u, v)
    assert Player.query.count() == 2 and Team.query.count() == 1 and _gefunden() == 0


def test_im_selben_team_sind_es_zwei_personen(chef):
    a, b = _p("Max", "Muster"), _p("Max", "Muster")
    _team(a, b)
    assert "Es sind also zwei Personen" in _zusammen(chef, a, b)
    assert Player.query.count() == 2


def test_hinweis_auf_ueberschneidung_verfuegbarkeit_und_zweite_kategorie(chef):
    a, b = _p("Max", "Muster"), _p("Max", "Muster")
    beginn = (datetime.now() + timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)
    for p, kategorie in ((a, "Herren"), (b, "Mixed")):
        t1 = _team(p, _p("Udo", kategorie), kategorie)
        t2 = _team(_p("Kai", kategorie), _p("Jan", kategorie), kategorie)
        db.session.add(Match(round_no=1, division_id=t1.division_id, team1_id=t1.id, team2_id=t2.id,
                             start_time=beginn, court=kategorie))
    db.session.add(PlayerAvailability(player_id=a.id, date=beginn.date(), available_until=time(0)))
    setze_einstellung("multiple_categories_allowed", "false")
    db.session.commit()
    seite = chef.get(f"/players/zusammenfuehren/{a.id}/{b.id}").get_data(as_text=True)
    assert "Steht danach in Herren und Mixed" in seite
    assert seite.count("Zwei Spiele zur gleichen Zeit") == 1
    assert "kann an diesem Tag nicht" in seite


def test_doppelt_abgeschickt_und_unsinnige_adressen(chef):
    a, b = _p("Max", "Muster"), _p("Max", "Muster")
    nr_a, nr_b = a.id, b.id
    _zusammen(chef, a, b)
    seite = chef.post(f"/players/zusammenfuehren/{nr_a}/{nr_b}", follow_redirects=True).get_data(as_text=True)
    assert "gibt es nicht mehr" in seite
    assert chef.get(f"/players/zusammenfuehren/{nr_a}/{nr_a}").status_code == 404
    assert Player.query.count() == 1


def test_verschiedene_ziehen_beim_zusammenfuehren_mit(chef):
    a, b, c = (_p("Max", "Muster") for _ in range(3))
    chef.post(f"/players/verschieden/{b.id}/{c.id}")
    assert _gefunden() == 2
    _zusammen(chef, a, b)
    assert _gefunden() == 0
