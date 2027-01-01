"""Schalter „Spieler dürfen in mehreren Kategorien antreten“."""
from datetime import datetime

import pytest
from flask import g

from tennis import anmeldungen
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Anmeldung, Division, Group, Participation, Player, Setting, Team, Turnier
from tests.test_anmeldungen import _aendern, _als, _div, _neu, _spiel, vorstand  # noqa: F401

GRENZE = "nur eine Kategorie je Person erlaubt"


def _nur_eine(an=True):
    setze_einstellung("multiple_categories_allowed", "false" if an else "true")
    db.session.commit()


@pytest.fixture
def chef(vorstand):  # noqa: F811
    db.session.add(Division(name="Herren B", discipline="Herren Doppel"))
    db.session.commit()
    _als(vorstand, "chef")
    _nur_eine()
    return vorstand


def _spieler(name, *kategorien):
    vor, nach = name.split()
    p = Player(first_name=vor, last_name=nach, gender="Mann")
    db.session.add(p)
    db.session.flush()
    for k in kategorien:
        db.session.add(Participation(player_id=p.id, division_id=_div(k).id))
    db.session.commit()
    return p


def _kategorien(p):
    db.session.expire_all()
    return sorted(t.division.name for t in Participation.query.filter_by(player_id=p.id))


def _aktiv(client, name):
    g.pop("active_division", None)
    with client.session_transaction() as s:
        s["division_id"] = _div(name).id


def _post(client, pfad, **daten):
    return client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)


# --- Spielerseite ------------------------------------------------------------------------------

def test_ohne_einstellung_bleibt_es_erlaubt(chef):
    Setting.query.filter_by(key="multiple_categories_allowed").delete()
    p = _spieler("Max Muster", "Herren")
    _post(chef, f"/players/{p.id}/participations", division_id=_div("Mixed").id)
    assert _kategorien(p) == ["Herren", "Mixed"]


def test_zweite_kategorie_wird_abgelehnt_und_wechsel_geht(chef):
    p = _spieler("Max Muster", "Herren")
    html = _post(chef, f"/players/{p.id}/participations", division_id=_div("Mixed").id)
    assert "Max Muster ist schon in Herren gemeldet." in html and GRENZE in html
    assert _kategorien(p) == ["Herren"]
    _post(chef, f"/players/{p.id}/participations/{_div().id}")
    _post(chef, f"/players/{p.id}/participations", division_id=_div("Mixed").id)
    assert _kategorien(p) == ["Mixed"]


def test_mehrere_zuordnen_laesst_nur_betroffene_aus(chef):
    p, q = _spieler("Max Muster", "Herren"), _spieler("Udo Frei")
    html = _post(chef, "/players/bulk-participations", player_ids=[p.id, q.id, "quatsch"],
                 division_id=_div("Mixed").id)
    assert "Nicht dabei" in html and "1 Spieler in" in html
    assert (_kategorien(p), _kategorien(q)) == (["Herren"], ["Mixed"])


# --- Teams -------------------------------------------------------------------------------------

def _team(client, p, q, kategorie="Herren B"):
    _aktiv(client, kategorie)
    return _post(client, "/teams/create", player1=p.id, player2=q.id)


def test_team_mit_jemandem_aus_anderer_kategorie(chef):
    p, q = _spieler("Max Muster", "Herren", "Herren B"), _spieler("Udo Frei", "Herren B")
    assert "Max Muster ist schon in Herren gemeldet." in _team(chef, p, q)
    assert Team.query.count() == 0
    _nur_eine(False)
    _team(chef, p, q)
    assert Team.query.count() == 1


def test_alte_doppelmeldung_blockiert_den_tausch_des_partners_nicht(chef):
    p, q, neu, woanders = (_spieler("Max Muster", "Herren", "Herren B"), _spieler("Udo Frei", "Herren B"),
                           _spieler("Kai Neu", "Herren B"), _spieler("Jan Fremd", "Herren", "Herren B"))
    _nur_eine(False)
    _team(chef, p, q)
    _nur_eine()
    team = Team.query.one()
    _post(chef, f"/teams/{team.id}/members", player1=p.id, player2=woanders.id)
    db.session.expire_all()
    assert team.player2 is q
    _post(chef, f"/teams/{team.id}/members", player1=p.id, player2=neu.id)
    db.session.expire_all()
    assert team.player2 is neu


def test_losen_ohne_herausgenommene_und_doppelte(chef):
    """`Player.division_id` bleibt beim Herausnehmen stehen; so kam jemand in zwei Auslosungen."""
    gewechselt = _spieler("Max Muster", "Herren")
    gewechselt.division_id = _div("Herren B").id
    for name in ("Udo Frei", "Kai Neu"):
        _spieler(name, "Herren B")
    _aktiv(chef, "Herren B")
    html = _post(chef, "/teams/auto-draw")
    assert "Nicht mitgelost" in html and "Max Muster" in html
    team = Team.query.one()
    assert gewechselt not in (team.player1, team.player2, team.player3)


# --- Team zieht mit in die neue Kategorie ------------------------------------------------------

def _paar(client, kategorie="Herren"):
    """Über die Oberfläche zugeordnet, damit auch `Player.division_id` gesetzt ist."""
    _nur_eine(False)
    paar = [_spieler("Max Muster"), _spieler("Udo Frei")]
    for p in paar:
        _dazu(client, p, kategorie)
    return paar


def _dazu(client, p, kategorie):
    html = _post(client, f"/players/{p.id}/participations", division_id=_div(kategorie).id)
    db.session.expire_all()
    return html


def _wechsel(client, p, von="Herren", nach="Herren B"):
    _post(client, f"/players/{p.id}/participations/{_div(von).id}")
    return _dazu(client, p, nach)


def test_team_zieht_mit_wenn_beide_gewechselt_haben(chef):
    p, q = _paar(chef)
    _team(chef, p, q, "Herren")
    team = Team.query.one()
    team.group = Group(name="Gruppe A", division_id=_div().id)
    db.session.commit()
    assert "Mit umgezogen" not in _wechsel(chef, p)
    assert team.division.name == "Herren" and team.group
    assert "Mit umgezogen: Max Muster &amp; Udo Frei" in _wechsel(chef, q)
    assert team.division.name == "Herren B" and team.group is None
    assert team.anmeldung.eigene_division.name == "Herren B"


@pytest.mark.parametrize("spielplan", [False, True])
def test_weitere_kategorie_verschiebt_das_team_nicht_zurueck(chef, spielplan):
    p, q = _paar(chef)
    for spieler in (p, q):
        _wechsel(chef, spieler)
    _team(chef, p, q, "Herren B")
    team = Team.query.one()
    if spielplan:
        _spiel(_div("Herren B"), team)
    _dazu(chef, p, "Mixed")
    assert team.division.name == "Herren B"


def test_team_bleibt_wenn_beide_nur_zusaetzlich_antreten(chef):
    p, q = _paar(chef)
    _team(chef, p, q, "Herren")
    for spieler in (p, q):
        _dazu(chef, spieler, "Herren B")
    assert Team.query.one().division.name == "Herren"


@pytest.mark.parametrize("mit_spielen", ["Herren", "Herren B"])
def test_mit_spielplan_zieht_kein_team_um(chef, mit_spielen):
    p, q = _paar(chef)
    _team(chef, p, q, "Herren")
    team = Team.query.one()
    _spiel(_div(mit_spielen), team)
    for spieler in (p, q):
        _wechsel(chef, spieler)
    assert team.division.name == "Herren"


@pytest.mark.parametrize("nach", ["Mixed", "Einzel"])
def test_team_bleibt_wenn_es_nicht_in_die_neue_kategorie_passt(chef, nach):
    p, q = _paar(chef)
    _team(chef, p, q, "Herren")
    for spieler in (p, q):
        _wechsel(chef, spieler, nach=nach)
    assert Team.query.one().division.name == "Herren"


# --- Anmeldungen -------------------------------------------------------------------------------

def _person(p, nr=1):
    return {f"p{nr}_id": p.id}


def test_anmeldung_in_zweiter_kategorie(chef):
    _neu(chef, "Max Muster", "Udo Frei")
    max_ = Player.query.filter_by(last_name="Muster").one()
    html = _neu(chef, "Kai Neu", "Max Muster", konkurrenz="Herren B", **_person(max_, 2))
    assert "Max Muster ist schon in Herren gemeldet." in html
    assert Anmeldung.query.count() == 1 and _kategorien(max_) == ["Herren"]


def test_anmeldung_wechselt_die_konkurrenz(chef):
    _neu(chef, "Max Muster", "Udo Frei")
    a = Anmeldung.query.one()
    html = _aendern(chef, a, konkurrenz=_div("Herren B").id)
    assert GRENZE not in html
    db.session.expire_all()
    assert a.division.name == "Herren B" and _kategorien(a.spieler[0]) == ["Herren B"]


def test_alte_doppelmeldung_laesst_sich_weiter_bearbeiten(chef):
    _nur_eine(False)
    _neu(chef, "Max Muster", "Udo Frei")
    a = Anmeldung.query.one()
    db.session.add(Participation(player_id=a.spieler[0].id, division_id=_div("Mixed").id))
    _nur_eine()
    assert GRENZE not in _aendern(chef, a, p1_handy="0151 000")
    db.session.expire_all()
    assert a.spieler[0].mobile_phone == "0151 000"
    # In eine dritte Kategorie darf er aber nicht wechseln.
    assert "schon in Mixed gemeldet" in _aendern(chef, a, konkurrenz=_div("Herren B").id)


def test_abmelden_macht_frei_und_wieder_anmelden_prueft(chef):
    _neu(chef, "Max Muster", "Udo Frei")
    a = Anmeldung.query.one()
    max_ = a.spieler[0]
    _post(chef, f"/anmeldungen/{a.id}/abmelden")
    assert GRENZE not in _neu(chef, "Max Muster", "Kai Neu", konkurrenz="Herren B", **_person(max_))
    assert _kategorien(max_) == ["Herren B"]
    assert "Max Muster ist schon in Herren B gemeldet." in _post(chef, f"/anmeldungen/{a.id}/wieder-anmelden")
    db.session.expire_all()
    assert a.abgemeldet_am is not None


# --- Konfiguration -----------------------------------------------------------------------------

def test_schalter_speichern_und_betroffene_nennen(chef):
    _nur_eine(False)
    p = _spieler("Max Muster", "Herren", "Mixed")
    _spieler("Udo Frei", "Herren")
    assert 'name="multiple_categories_allowed" checked' in chef.get("/config").get_data(as_text=True)
    assert "Max Muster" not in _post(chef, "/config", multiple_categories_allowed="on")
    html = _post(chef, "/config")
    assert "Max Muster: Herren, Mixed" in html and "Udo Frei" not in html
    assert 'name="multiple_categories_allowed" >' in html
    assert _kategorien(p) == ["Herren", "Mixed"]


def test_lange_liste_wird_gekuerzt(chef):
    for i in range(13):
        _spieler(f"Max Muster{i:02}", "Herren", "Mixed")
    assert len(anmeldungen.mehrfach_gemeldet()) == 13
    assert "… und 3 weitere" in _post(chef, "/config")


def test_andere_turniere_zaehlen_nicht(chef):
    p, herren, mixed = _spieler("Max Muster", "Herren"), _div().id, _div("Mixed").id
    alt = Turnier(archiviert_am=datetime(2025, 9, 1))
    db.session.add(alt)
    db.session.flush()
    # Das neueste offene Turnier gilt; Herren rutscht ins Archiv.
    db.session.execute(Division.__table__.update().where(Division.__table__.c.id == herren).values(turnier_id=alt.id))
    db.session.commit()
    _post(chef, f"/players/{p.id}/participations", division_id=mixed)
    db.session.expire_all()
    assert Participation.query.filter_by(player_id=p.id, division_id=mixed).count() == 1
