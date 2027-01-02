"""Regeln auf den Seiten Teams und Spieler: Aufstellung, Löschen, Kategorien, Mindestalter, Zeiten."""
from datetime import date, datetime, time
from html import unescape

import pytest
from flask import g

from tennis.einstellungen import setze_einstellung, turnierjahr
from tennis.extensions import db
from tennis.models import Anmeldung, Division, Participation, Player, PlayerAvailability, Team
from tests.test_anmeldungen import _als, _div, _spiel, vorstand  # noqa: F401


@pytest.fixture
def chef(vorstand):  # noqa: F811
    db.session.add(Division(name="Herren B", discipline="Herren Doppel"))
    # Das Alter zählt im Turnierjahr, nicht im laufenden Jahr.
    setze_einstellung("tournament_start_date", f"{datetime.now().year + 1}-07-01")
    db.session.commit()
    _als(vorstand, "chef")
    return vorstand


def _spieler(name, *kategorien, geschlecht="Mann", alter=None):
    vor, nach = name.split()
    p = Player(first_name=vor, last_name=nach, gender=geschlecht,
               birth_year=turnierjahr() - alter if alter else None)
    db.session.add(p)
    db.session.flush()
    db.session.add_all(Participation(player_id=p.id, division_id=_div(k).id) for k in kategorien)
    db.session.commit()
    return p


def _post(client, pfad, **daten):
    html = client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
    db.session.expire_all()
    return unescape(html)


def _aktiv(client, kategorie):
    g.pop("active_division", None)  # der offene App-Context der conftest behält sie sonst über Anfragen hinweg
    with client.session_transaction() as s:
        s["division_id"] = _div(kategorie).id


def _aufstellung(spieler):
    return {f"player{nr}": p.id for nr, p in enumerate(spieler, 1)}


def _lege_an(client, *spieler, kategorie="Herren"):
    _aktiv(client, kategorie)
    html = _post(client, "/teams/create", **_aufstellung(spieler))
    assert "wurde angelegt" in html
    return Team.query.order_by(Team.id.desc()).first()


def _mitglieder(team):
    return [p for p in (team.player1, team.player2, team.player3) if p]


# --- Aufstellung -------------------------------------------------------------------------------

@pytest.fixture(params=["anlegen", "tauschen"])
def stelle_auf(request, chef):
    """Schickt eine Aufstellung ab; gibt die Seite zurück und ob sie gespeichert wurde."""
    def _stelle_auf(kategorie, spieler):
        if request.param == "anlegen":
            vorher = Team.query.count()
            _aktiv(chef, kategorie)
            html = _post(chef, "/teams/create", **_aufstellung(spieler))
            return html, Team.query.count() == vorher + 1

        mindestens, _div(kategorie).minimum_team_age = _div(kategorie).minimum_team_age, 0
        db.session.commit()
        zweites = "Frau" if kategorie in ("Mixed", "Damen") else "Mann"
        erstes = "Frau" if kategorie == "Damen" else "Mann"
        bisher = [_spieler("Alt Eins", kategorie, geschlecht=erstes),
                  _spieler("Alt Zwei", kategorie, geschlecht=zweites)]
        team = _lege_an(chef, *bisher, kategorie=kategorie)
        _div(kategorie).minimum_team_age = mindestens
        db.session.commit()
        html = _post(chef, f"/teams/{team.id}/members", **_aufstellung(spieler))
        assert _mitglieder(team) in (bisher, spieler)
        return html, _mitglieder(team) == spieler
    return _stelle_auf


@pytest.mark.parametrize("nummern", [(0, 0), (0, 1, 0), (0, 1, 1)])
def test_niemand_steht_doppelt_im_team(stelle_auf, nummern):
    spieler = [_spieler("Max Muster", "Herren"), _spieler("Udo Frei", "Herren")]
    html, gespeichert = stelle_auf("Herren", [spieler[n] for n in nummern])
    assert "nicht mehrfach im selben Team" in html and not gespeichert


@pytest.mark.parametrize("platz", [0, 1, 2])
def test_niemand_steht_in_zwei_teams(chef, stelle_auf, platz):
    vergeben = [_spieler(f"Team{n} Voll", "Herren") for n in range(3)]
    _lege_an(chef, *vergeben)
    html, gespeichert = stelle_auf("Herren", [_spieler("Max Muster", "Herren"), vergeben[platz]])
    assert f"{vergeben[platz].name} ist bereits im Team" in html and not gespeichert


@pytest.mark.parametrize("kategorie, geschlechter, meldung", [
    ("Mixed", ("Mann", "Mann"), "je 1 Mann und 1 Frau"),
    ("Mixed", ("Frau", "Frau"), "je 1 Mann und 1 Frau"),
    ("Mixed", ("Mann", None), "je 1 Mann und 1 Frau"),
    ("Herren", ("Mann", "Frau"), "müssen Männer sein"),
    ("Herren", ("Mann", "Mann", "Frau"), "müssen Männer sein"),
    ("Herren", ("Mann", None), "müssen Männer sein"),
    ("Damen", ("Frau", "Mann"), "müssen Frauen sein"),
    ("Damen", ("Frau", "Frau", "Mann"), "müssen Frauen sein"),
    ("Mixed", ("Mann", "Frau"), None),
    ("Mixed", ("Frau", "Mann"), None),
    ("Herren", ("Mann", "Mann", "Mann"), None),
    ("Damen", ("Frau", "Frau"), None),
])
def test_geschlecht_passt_zur_disziplin(stelle_auf, kategorie, geschlechter, meldung):
    spieler = [_spieler(f"Neu{n} Muster", kategorie, geschlecht=g) for n, g in enumerate(geschlechter)]
    html, gespeichert = stelle_auf(kategorie, spieler)
    assert gespeichert is (meldung is None)
    assert meldung is None or meldung in html


@pytest.mark.parametrize("alter, meldung", [
    ((50, 49), "Alterssumme zu gering: 99 Jahre"),
    ((70, 50, 49), "Alterssumme zu gering: 99 Jahre"),
    ((70, None), "Geburtsjahr für beide Spieler"),
    ((None, None), "Geburtsjahr für beide Spieler"),
    ((50, 50), None),
    ((70, 51, 49), None),
])
def test_alterssumme_der_beiden_juengsten(stelle_auf, alter, meldung):
    _div().minimum_team_age = 100
    spieler = [_spieler(f"Neu{n} Muster", "Herren", alter=a) for n, a in enumerate(alter)]
    html, gespeichert = stelle_auf("Herren", spieler)
    assert gespeichert is (meldung is None)
    assert meldung is None or meldung in html


# --- Team löschen ------------------------------------------------------------------------------

def test_geloeschtes_team_laesst_spieler_und_anmeldung_stehen(chef):
    p, q, neu = (_spieler(n, "Herren") for n in ("Max Muster", "Udo Frei", "Kai Neu"))
    team = _lege_an(chef, p, q)
    _post(chef, f"/teams/{team.id}/members", player1=p.id, player2=neu.id)
    assert "wurde gelöscht" in _post(chef, f"/teams/delete/{team.id}")
    assert Team.query.count() == 0 and Player.query.count() == 3
    assert Participation.query.filter_by(division_id=_div().id, status="active").count() == 3
    a = Anmeldung.query.one()
    assert (a.team, a.division, a.spieler, a.abgemeldet_am) == (None, _div(), [p, neu], None)
    # Ein neues Team übernimmt dieselbe Anmeldung.
    assert _lege_an(chef, p, neu).anmeldung is a and Anmeldung.query.count() == 1


def test_mit_spielplan_bleibt_das_team(chef):
    team = _lege_an(chef, _spieler("Max Muster", "Herren"), _spieler("Udo Frei", "Herren"))
    _spiel(_div(), team)
    assert "können nicht gelöscht werden" in _post(chef, f"/teams/delete/{team.id}")
    assert Team.query.one().anmeldung is Anmeldung.query.one()


def test_team_einer_anderen_kategorie_bleibt(chef):
    team = _lege_an(chef, _spieler("Max Muster", "Herren"), _spieler("Udo Frei", "Herren"))
    _aktiv(chef, "Mixed")
    assert "Team nicht gefunden." in _post(chef, f"/teams/delete/{team.id}")
    assert Team.query.count() == 1


# --- Kategorie zuordnen ------------------------------------------------------------------------

def test_team_zieht_erst_mit_dem_letzten_spieler_um(chef):
    spieler = [_spieler(n) for n in ("Max Muster", "Udo Frei", "Kai Neu")]
    a = Anmeldung(player1=spieler[0], player2=spieler[1], player3=spieler[2], division_id=_div().id)
    team = Team(name="Die Drei", division_id=_div().id, anmeldung=a, player1=spieler[0], player2=spieler[1],
                player3=spieler[2], setzplatz=1)
    db.session.add_all([a, team])
    db.session.commit()
    for p, erwartet in zip(spieler, ("Herren", "Herren", "Herren B")):
        _post(chef, f"/players/{p.id}/participations", division_id=_div("Herren B").id)
        assert (team.division.name, a.eigene_division.name) == (erwartet, erwartet)
        assert team.setzplatz == (1 if erwartet == "Herren" else None)


def test_schon_zugeordnete_werden_uebersprungen_und_gezaehlt(chef):
    spieler = [_spieler("Max Muster", "Herren"), _spieler("Udo Frei", "Herren"), _spieler("Kai Neu")]
    html = _post(chef, "/players/bulk-participations", player_ids=[p.id for p in spieler], division_id=_div().id)
    assert "1 Spieler in 'Herren' registriert. 2 bereits registriert (übersprungen)." in html
    teilnahmen = Participation.query.filter_by(division_id=_div().id)
    assert sorted(t.player_id for t in teilnahmen) == sorted(p.id for p in spieler)


# --- Spieler anlegen und ändern ----------------------------------------------------------------

@pytest.mark.parametrize("mindestalter, alter, erlaubt", [
    (16, 15, False), (16, 16, True), (16, None, False), (0, 3, True), (0, None, True)])
def test_mindestalter_beim_anlegen(chef, mindestalter, alter, erlaubt):
    setze_einstellung("minimum_age", str(mindestalter))
    db.session.commit()
    html = _post(chef, "/players", first_name="Max", last_name="Muster",
                 birth_year=turnierjahr() - alter if alter else "")
    assert Player.query.count() == int(erlaubt)
    assert erlaubt or "Mindestalter: 16" in html or "mindestens 16 Jahre" in html


def test_mindestalter_beim_aendern(chef):
    setze_einstellung("minimum_age", "16")
    p = _spieler("Max Muster", alter=40)
    vorher = p.birth_year
    html = _post(chef, f"/players/edit/{p.id}", first_name="Udo", last_name="Frei", birth_year=turnierjahr() - 15)
    assert "mindestens 16 Jahre" in html and (p.name, p.birth_year) == ("Max Muster", vorher)
    _post(chef, f"/players/edit/{p.id}", first_name="Udo", last_name="Frei", birth_year=turnierjahr() - 16)
    assert (p.name, p.get_age()) == ("Udo Frei", 16)


@pytest.mark.parametrize("name, jahr, meldung", [
    ("", "1980", "Bitte einen Vornamen angeben"),
    ("   ", "1980", "Bitte einen Vornamen angeben"),
    ("Udo", "80", "Ungültiges Geburtsjahr"),
    ("Udo", "1899", "Ungültiges Geburtsjahr"),
    ("Udo", "3000", "Ungültiges Geburtsjahr"),
    ("Udo", "achtzig", "Ungültiges Geburtsjahr"),
])
def test_ungueltige_eingaben_aendern_nichts(chef, name, jahr, meldung):
    p = _spieler("Max Muster", alter=40)
    p.club_name, p.mobile_phone = "TC Muster", "0170 1"
    db.session.commit()

    def _stand():
        return p.name, p.birth_year, p.club_name, p.mobile_phone, p.gender
    vorher = _stand()
    html = _post(chef, f"/players/edit/{p.id}", first_name=name, last_name="Frei", birth_year=jahr, club_name="TC Neu",
                 mobile_phone="0170 2", gender="Frau")
    assert meldung in html and _stand() == vorher


# --- Zeit-Einschränkungen ----------------------------------------------------------------------

@pytest.mark.parametrize("tag, ab, bis, meldung", [
    ("", "10:00", "", "Bitte ein Datum angeben"),
    ("07.08.2026", "10:00", "", "Ungültiges Datum"),
    ("2026-02-30", "10:00", "", "Ungültiges Datum"),
    ("2026-08-07", "", "", "mindestens eine Uhrzeit-Grenze"),
    ("2026-08-07", "25:00", "", "Ungültige Uhrzeit"),
    ("2026-08-07", "", "abends", "Ungültige Uhrzeit"),
    ("2026-08-07", "18:00", "10:00", "„Ab“ muss vor „bis“ liegen"),
    ("2026-08-07", "10:00", "10:00", "„Ab“ muss vor „bis“ liegen"),
])
def test_ungueltige_zeiten_werden_nicht_gespeichert(chef, tag, ab, bis, meldung):
    p = _spieler("Max Muster", "Herren")
    html = _post(chef, "/availability/add", player_id=p.id, date=tag, available_from=ab, available_until=bis)
    assert meldung in html and PlayerAvailability.query.count() == 0


def test_ohne_spieler_wird_nichts_gespeichert(chef):
    html = _post(chef, "/availability/add", player_id="999", date="2026-08-07", available_from="10:00")
    assert "Bitte einen Spieler auswählen" in html and PlayerAvailability.query.count() == 0


def test_zeitfenster_wird_gespeichert(chef):
    p = _spieler("Max Muster", "Herren")
    _post(chef, "/availability/add", player_id=p.id, date="2026-08-07", available_from="10:00",
          available_until="18:00")
    e = PlayerAvailability.query.one()
    assert (e.player_id, e.date, e.available_from, e.available_until) == (p.id, date(2026, 8, 7), time(10), time(18))
