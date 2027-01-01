"""Spieler ersetzen: Ergebnisse, Termine und Endrunde bleiben, ein neuer Spieler lässt sich dabei anlegen."""
import re
from datetime import date, datetime, time, timedelta

import pytest

from tennis.einstellungen import setze_einstellung, turnierjahr
from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, Participation, Player, PlayerAvailability, SwissMatch, Team
from tennis.wertung.tabellen import compute_standings
from tests.test_anmeldungen import _als, _div, vorstand  # noqa: F401
from tests.test_teams_und_spieler import _aktiv, _aufstellung, _lege_an, _mitglieder, _post, _spieler, chef  # noqa: F401

TAG = date.today() + timedelta(days=30)


def _um(stunde):
    return datetime.combine(TAG, time(stunde))


@pytest.fixture
def paare(chef):  # noqa: F811
    """Zwei Herren-Teams mit Gruppenspiel, offenem Spiel und Endrunde."""
    max_, kai, ole, jan = (_spieler(f"{v} Muster{v}", "Herren") for v in ("Max", "Kai", "Ole", "Jan"))
    a, b = _lege_an(chef, max_, kai), _lege_an(chef, ole, jan)
    db.session.add_all([
        Match(round_no=1, division_id=a.division_id, team1_id=a.id, team2_id=b.id, result_type="normal",
              satz1score1=6, satz1score2=3, satz2score1=6, satz2score2=4, start_time=_um(9), court="Platz 1"),
        Match(round_no=2, division_id=a.division_id, team1_id=b.id, team2_id=a.id, start_time=_um(12),
              court="Platz 2"),
        Match(round_no=1002, division_id=a.division_id, team1_id=a.id, team2_id=b.id, is_ko=True,
              round_label="Halbfinale 1", result_type="walkover_team1")])
    db.session.commit()
    return a, b


def _stand():
    felder = [c.name for c in Match.__table__.columns]
    return [[getattr(m, f) for f in felder] for m in Match.query.order_by(Match.id)]


def _tabelle(team):
    return {z.team_id: (z.played, z.points, z.sets_for, z.sets_against, z.set_wins)
            for z in compute_standings(team.division_id)}


def _ersetze(client, team, **daten):
    return _post(client, f"/teams/{team.id}/ersatz", **daten)


def _neu(nr, name, **mehr):
    vor, nach = name.split()
    return {f"p{nr}_wer": "neu", f"p{nr}_vorname": vor, f"p{nr}_nachname": nach,
            **{f"p{nr}_{k}": v for k, v in mehr.items()}}


def _namen(team):
    return [p.name for p in _mitglieder(team)]


def _bestaetigung(html):
    return re.search(r'name="bestaetigt" value="(\w+)"', html)[1]


# --- Was bleibt ---

def test_seite_nennt_ergebnisse_und_offene_spiele(chef, paare):  # noqa: F811
    assert f"/teams/{paare[0].id}/ersatz" in chef.get("/teams").get_data(as_text=True)
    html = chef.get(f"/teams/{paare[0].id}/ersatz").get_data(as_text=True)
    assert "2 Ergebnisse bleiben" in html
    assert "Platz 2" in html and "Platz 1" not in html
    assert "Wer spielt für Max MusterMax?" in html


@pytest.mark.parametrize("beide", [False, True])
def test_ergebnisse_termine_und_tabelle_bleiben(chef, paare, beide):  # noqa: F811
    team = paare[0]
    spiele, tabelle, nummer = _stand(), _tabelle(team), team.id
    daten = _neu(2, "Tim Ersatz", geburtsjahr="1970", verein="TC Beispiel", handy="0123")
    if beide:
        daten |= {"p1_wer": _spieler("Udo Liste", "Herren").id}
    html = _ersetze(chef, team, **daten)
    assert "Ergebnisse und Termine sind geblieben" in html
    assert team.id == nummer
    assert _namen(team) == ["Udo Liste" if beide else "Max MusterMax", "Tim Ersatz"]
    assert team.name == " & ".join(_namen(team))
    assert team.anmeldung.spieler == _mitglieder(team)
    assert _stand() == spiele
    assert _tabelle(team) == tabelle
    tim = team.player2
    assert (tim.birth_year, tim.club_name, tim.mobile_phone) == (1970, "TC Beispiel", "0123")


def test_ersetzter_bleibt_in_der_kategorie_und_kann_zurueck(chef, paare):  # noqa: F811
    team = paare[0]
    kai = team.player2
    _ersetze(chef, team, **_neu(2, "Tim Ersatz"))
    assert Participation.query.filter_by(player_id=kai.id, division_id=team.division_id, status="active").one()
    _ersetze(chef, team, p2_wer=kai.id)
    assert _namen(team) == ["Max MusterMax", "Kai MusterKai"]


def test_eigener_teamname_und_andere_teams_bleiben(chef, paare):  # noqa: F811
    team, anderes = paare
    team.name = "Die Netzroller"
    db.session.commit()
    _ersetze(chef, team, **_neu(1, "Tim Ersatz"))
    assert team.name == "Die Netzroller"
    assert _namen(anderes) == ["Ole MusterOle", "Jan MusterJan"]


def test_dritter_spieler_bleibt_an_seinem_platz(chef):  # noqa: F811
    team = _lege_an(chef, *(_spieler(f"{v} Drei", "Herren") for v in ("Max", "Kai", "Ole")))
    _ersetze(chef, team, **_neu(2, "Tim Ersatz"))
    assert _namen(team) == ["Max Drei", "Tim Ersatz", "Ole Drei"]


# --- Bekannte Namen ---

def test_gleicher_name_wird_nachgefragt_und_nicht_doppelt_angelegt(chef, paare):  # noqa: F811
    team = paare[0]
    tim = _spieler("Tim Bekannt")
    daten = _neu(2, "Tim Bekannt")
    html = _ersetze(chef, team, **daten)
    assert "Ist das dieselbe Person?" in html and 'name="p2_gefragt" value="Tim Bekannt"' in html
    assert _namen(team) == ["Max MusterMax", "Kai MusterKai"]
    _ersetze(chef, team, **daten, p2_wahl=tim.id, p2_gefragt="Tim Bekannt")
    assert team.player2 == tim
    assert Player.query.filter_by(last_name="Bekannt").count() == 1


def test_gleicher_name_aber_jemand_anderes(chef, paare):  # noqa: F811
    tim = _spieler("Tim Bekannt")
    _ersetze(chef, paare[0], **_neu(2, "Tim Bekannt"), p2_wahl="neu", p2_gefragt="Tim Bekannt")
    assert paare[0].player2.name == "Tim Bekannt" and paare[0].player2 != tim


def test_antwort_gilt_nicht_fuer_einen_anderen_namen(chef, paare):  # noqa: F811
    _spieler("Udo Bekannt")
    html = _ersetze(chef, paare[0], **_neu(2, "Udo Bekannt"), p2_wahl="neu", p2_gefragt="Tim Bekannt")
    assert "Ist das dieselbe Person?" in html
    assert Player.query.filter_by(last_name="Bekannt").count() == 1


# --- Termine ---

def test_warnt_wenn_der_ersatz_an_dem_tag_nicht_kann(chef, paare):  # noqa: F811
    team = paare[0]
    udo = _spieler("Udo Liste", "Herren")
    db.session.add(PlayerAvailability(player_id=udo.id, date=TAG, available_until=PlayerAvailability.GANZTAGS))
    db.session.commit()
    html = _ersetze(chef, team, p2_wer=udo.id)
    assert "Udo Liste kann an diesem Tag nicht" in html and "Noch ist nichts gespeichert" in html
    assert html.count("Udo Liste kann an diesem Tag nicht") == 1  # das gespielte Spiel zählt nicht
    assert _namen(team) == ["Max MusterMax", "Kai MusterKai"] and team.name == "Max MusterMax & Kai MusterKai"
    _ersetze(chef, team, p2_wer=udo.id, bestaetigt=_bestaetigung(html))
    assert team.player2 == udo
    assert PlayerAvailability.query.filter_by(player_id=udo.id).one().ganztags


@pytest.mark.parametrize("stunde, warnt", [(12, True), (18, False)])
def test_warnt_bei_gleichzeitigem_spiel_in_anderer_kategorie(chef, paare, stunde, warnt):  # noqa: F811
    setze_einstellung("multiple_categories_allowed", "true")
    udo = _spieler("Udo Liste", "Herren", "Herren B")
    zweites = _lege_an(chef, udo, _spieler("Leo Liste", "Herren B"), kategorie="Herren B")
    gegner = _lege_an(chef, *(_spieler(f"{v} Gegner", "Herren B") for v in ("Ali", "Ben")), kategorie="Herren B")
    db.session.add(Match(round_no=1, division_id=zweites.division_id, team1_id=zweites.id, team2_id=gegner.id,
                         start_time=_um(stunde), court="Platz 3"))
    db.session.commit()
    _aktiv(chef, "Herren")
    html = _ersetze(chef, paare[0], p1_wer=udo.id)
    assert ("Udo Liste hat dann schon ein Spiel" in html) is warnt
    assert (paare[0].player1 == udo) is not warnt


def test_bestaetigung_gilt_nur_fuer_die_gezeigten_warnungen(chef, paare):  # noqa: F811
    udo, leo = _spieler("Udo Liste", "Herren"), _spieler("Leo Liste", "Herren")
    db.session.add_all(PlayerAvailability(player_id=p.id, date=TAG, available_until=PlayerAvailability.GANZTAGS)
                       for p in (udo, leo))
    db.session.commit()
    kennung = _bestaetigung(_ersetze(chef, paare[0], p2_wer=udo.id))
    assert "Leo Liste kann an diesem Tag nicht" in _ersetze(chef, paare[0], p2_wer=leo.id, bestaetigt=kennung)
    assert paare[0].player2.name == "Kai MusterKai"


def test_schnelle_aenderung_auf_der_teamseite_warnt_danach(chef, paare):  # noqa: F811
    team = paare[0]
    udo = _spieler("Udo Liste", "Herren")
    db.session.add(PlayerAvailability(player_id=udo.id, date=TAG, available_from=time(15)))
    db.session.commit()
    html = _post(chef, f"/teams/{team.id}/members", **_aufstellung([team.player1, udo]))
    assert team.player2 == udo
    assert "Passt nicht zum Spielplan" in html and "Udo Liste kann erst ab 15:00 Uhr" in html
    html = _post(chef, f"/teams/{team.id}/members", **_aufstellung([team.player1, udo]))
    assert "Passt nicht zum Spielplan" not in html


def test_schweizer_runde_und_reservierungen(chef, paare):  # noqa: F811
    setze_einstellung("swiss_enabled", "true")
    team, anderes = paare
    udo = _spieler("Udo Liste", "Herren")
    db.session.add_all([
        SwissMatch(round_no=1, division_id=team.division_id, team1_id=team.id, team2_id=anderes.id,
                   start_time=_um(16), court="Platz 4"),
        KoSlot(division_id=team.division_id, round_no=1003, label="Finale", start_time=_um(17), court="Platz 1"),
        PlayerAvailability(player_id=udo.id, date=TAG, available_until=time(15))])
    db.session.commit()
    html = _ersetze(chef, team, p2_wer=udo.id)
    assert html.count("Udo Liste kann nur bis 15:00 Uhr") == 1 and "Platz 4" in html


# --- Was nicht geht ---

@pytest.mark.parametrize("daten, meldung", [
    ({}, "Bitte auswählen, wer für wen einspringt"),
    ({"p1_wer": "99999"}, "nicht mehr frei"),
    ({"p1_wer": "neu"}, "Bitte Vorname und Nachname eintragen"),
    (_neu(1, "Tim Ersatz", geburtsjahr="65"), "Geburtsjahr"),
    (_neu(1, "Kai MusterKai"), "Kai MusterKai"),
])
def test_unvollstaendiges_aendert_nichts(chef, paare, daten, meldung):  # noqa: F811
    vorher = Player.query.count()
    html = _ersetze(chef, paare[0], **daten)
    assert meldung in html and "Ergebnisse und Termine sind geblieben" not in html
    assert _namen(paare[0]) == ["Max MusterMax", "Kai MusterKai"]
    assert Player.query.count() == vorher


def test_wer_schon_in_einem_team_steht_geht_nicht(chef, paare):  # noqa: F811
    ole = paare[1].player1
    assert "nicht mehr frei" in _ersetze(chef, paare[0], p1_wer=ole.id)
    html = _ersetze(chef, paare[0], **_neu(1, ole.name), p1_wahl=ole.id, p1_gefragt=ole.name)
    assert "schon angemeldet" in html
    assert _namen(paare[0]) == ["Max MusterMax", "Kai MusterKai"]


def test_nur_eine_kategorie_je_person(chef, paare):  # noqa: F811
    setze_einstellung("multiple_categories_allowed", "false")
    tim = _spieler("Tim Woanders", "Herren B")
    html = _ersetze(chef, paare[0], **_neu(1, tim.name), p1_wahl=tim.id, p1_gefragt=tim.name)
    assert "nur eine Kategorie je Person" in html
    assert _namen(paare[0]) == ["Max MusterMax", "Kai MusterKai"]


@pytest.mark.parametrize("alter, meldung", [(30, "mindestens 100"), (None, "Geburtsjahr für beide"), (60, None)])
def test_alterssumme_gilt_auch_fuer_den_ersatz(chef, alter, meldung):  # noqa: F811
    team = _lege_an(chef, *(_spieler(f"{v} Alt", "Herren", alter=55) for v in ("Max", "Kai")))
    _div("Herren").minimum_team_age = 100
    db.session.commit()
    html = _ersetze(chef, team, **_neu(2, "Tim Ersatz", geburtsjahr=turnierjahr() - alter if alter else ""))
    assert (meldung or "Ergebnisse und Termine sind geblieben") in html
    assert (team.player2.name == "Tim Ersatz") is (meldung is None)


@pytest.fixture
def mixed(chef):  # noqa: F811
    return _lege_an(chef, _spieler("Max Mix", "Mixed"), _spieler("Eva Mix", "Mixed", geschlecht="Frau"),
                    kategorie="Mixed")


def test_mixed_bietet_je_platz_das_passende_geschlecht_an(chef, mixed):  # noqa: F811
    _spieler("Udo Liste", "Mixed")
    _spieler("Ina Liste", "Mixed", geschlecht="Frau")
    auswahl = re.findall(r"<select.*?</select>", chef.get(f"/teams/{mixed.id}/ersatz").get_data(as_text=True), re.S)
    assert ["Udo Liste" in a for a in auswahl] == [True, False]
    assert ["Ina Liste" in a for a in auswahl] == [False, True]


def test_mixed_uebernimmt_das_geschlecht_des_platzes(chef, mixed):  # noqa: F811
    _ersetze(chef, mixed, **_neu(1, "Tim Ersatz"), **_neu(2, "Ida Ersatz"))
    assert [(p.name, p.gender) for p in _mitglieder(mixed)] == [("Tim Ersatz", "Mann"), ("Ida Ersatz", "Frau")]


def test_mixed_nimmt_keine_zwei_frauen(chef, mixed):  # noqa: F811
    ina = _spieler("Ina Bekannt", geschlecht="Frau")
    html = _ersetze(chef, mixed, **_neu(1, ina.name), p1_wahl=ina.id, p1_gefragt=ina.name)
    assert "ein Mann und eine Frau" in html
    assert mixed.player1.name == "Max Mix" and ina.gender == "Frau"


def test_team_ohne_anmeldung_bekommt_eine(chef, paare):  # noqa: F811
    team = paare[0]
    db.session.delete(team.anmeldung)
    team.anmeldung = None
    db.session.commit()
    _ersetze(chef, team, **_neu(2, "Tim Ersatz"))
    assert team.anmeldung.spieler == _mitglieder(team)


def test_nicht_im_einzel_und_nicht_fuer_fremde_kategorien(chef, paare):  # noqa: F811
    _aktiv(chef, "Herren B")
    assert "Team nicht gefunden" in _post(chef, f"/teams/{paare[0].id}/ersatz")
    einzel = Team(name="Solo", division_id=_div("Einzel").id, player1_id=paare[0].player1_id,
                  player2_id=paare[0].player2_id)
    db.session.add(einzel)
    db.session.commit()
    _aktiv(chef, "Einzel")
    assert "Team nicht gefunden" in _post(chef, f"/teams/{einzel.id}/ersatz")
    assert Division.query.count() == 5
