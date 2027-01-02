"""Änderungsprotokoll: Wer hat was geändert, und was lässt sich zurücknehmen?"""
import re
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import inspect

from tennis import protokoll, turniere
from tennis.anzeige import aenderungen
from tennis.extensions import db
from tennis.models import (Aenderung, Division, FreizeitMatch, KoSlot, Match, Participation, Player, PlayerAvailability,
                           SwissMatch, Team, User)
from tests.test_endrunde_verteilung import SA, _start, turnier  # noqa: F401
from tests.test_ergebnisverlust import bestaetige
from tests.test_ko_tabellenabgleich import _gleiche_ab, _letztes_ergebnis, _tausche_gegner, ausgelost  # noqa: F401
from tests.test_termine_tauschen import TAG, plan, um  # noqa: F401
from tests.test_terminpruefung import _setze

SAETZE = ("satz1score1", "satz1score2", "satz2score1", "satz2score2", "satz3score1", "satz3score2")


def _ergebnis(client, m, *saetze, **felder):
    return client.post(f"/match/{m.id}", data={**dict(zip(SAETZE, map(str, saetze))), **felder}, follow_redirects=True)


def _termin(client, m, beginn, platz):
    felder = {"start_date": beginn.date().isoformat(), "start_time": f"{beginn:%H:%M}", "court": platz}
    html = client.post(f"/termin/spiel/{m.id}", data=felder).get_data(as_text=True)
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)
    return client.post(f"/termin/spiel/{m.id}", data={**felder, "bestaetigt": kennung})


def _vorgaenge(**filter_):
    db.session.expire_all()
    return aenderungen.lade(**filter_)[0]


def _titel():
    return [aenderungen.titel(v) for v in _vorgaenge()]


def _nimm_zurueck(client, vorgang=None):
    """Vorschau öffnen und bestätigen; gibt die letzte Seite zurück."""
    pfad = f"/aenderungen/{(vorgang or _vorgaenge()[0]).kennung}"
    html = client.get(pfad, follow_redirects=True).get_data(as_text=True)
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', html)
    if not kennung:
        return html
    return client.post(pfad, data={"bestaetigt": kennung.group(1)}, follow_redirects=True).get_data(as_text=True)


def _alles():
    """Alle Werte, die das Protokoll kennt."""
    db.session.expire_all()
    return {(art, o.id): protokoll.stand(o, art) for art, modell in protokoll.ARTEN.items() for o in modell.query}


# --- Mitschreiben ------------------------------------------------------------------------------

def test_ergebnis_mit_konto_vorher_und_nachher(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 2)
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert _titel() == ["Ergebnis geändert", "Ergebnis eingetragen"]
    assert "Alpha vs. Bravo (Test)" in html and "6:3 / 6:4" in html and "6:3 / 6:2" in html
    assert "Uhr · admin" in html and "ohne Ergebnis" in html


def test_unveraendert_gespeichertes_steht_nicht_im_protokoll(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    assert len(_vorgaenge()) == 1


def test_kampflos_nennt_den_sieger(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], result_type="walkover_team2")
    assert "kampflos, Sieg für Bravo" in auth_client.get("/aenderungen").get_data(as_text=True)


def test_terminwechsel_und_filter_nach_spiel(plan, auth_client):  # noqa: F811
    _termin(auth_client, plan["a12"], um(15), "Platz 2")
    _ergebnis(auth_client, plan["b12"], 6, 1, 6, 1)
    assert _titel() == ["Ergebnis eingetragen", "Termin geändert"]
    html = auth_client.get(f"/aenderungen?spiel=spiel-{plan['a12'].id}").get_data(as_text=True)
    assert "15:00 Uhr, Platz 2" in html and "6:1 / 6:1" not in html
    did = plan["a12"].division_id
    assert len(_vorgaenge(division_id=did)) == 2 and _vorgaenge(division_id=did + 99) == []


def test_loeschen_haelt_namen_und_ergebnis_fest(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    bestaetige(auth_client, "/schedule/reset")
    assert _titel()[0] == "5 Spiele gelöscht"
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert "Alpha vs. Bravo (Test)" in html and "Ergebnis: 6:3 / 6:4" in html
    auth_client.post("/teams/reset")
    assert _titel()[0].startswith("8 Teams gelöscht")
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert "Anna Alpha1 &amp; Bob Alpha2 vs. Carol Bravo1 &amp; Dave Bravo2" in html


def test_aufstellung(tournament, auth_client):
    team = db.session.get(Team, tournament["teams"]["A1"])
    ersatz = Player(first_name="Eva", last_name="Ersatz")
    db.session.add(ersatz)
    db.session.flush()
    db.session.add(Participation(player_id=ersatz.id, division_id=team.division_id))
    db.session.commit()
    auth_client.post(f"/teams/{team.id}/members", data={"player1": team.player1_id, "player2": ersatz.id})
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert _titel() == ["Aufstellung geändert"]
    assert "Anna Alpha1 &amp; Bob Alpha2" in html and "Anna Alpha1 &amp; Eva Ersatz" in html
    assert "Rückgängig machen" not in html
    assert "unter „Teams“" in _nimm_zurueck(auth_client)


def test_nur_nummern_im_protokoll(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    auth_client.post("/schedule/reset")
    auth_client.post("/teams/reset")
    inhalt = " ".join(f"{z.vorher} {z.nachher}" for z in Aenderung.query)
    namen = [n for p in Player.query for n in (p.first_name, p.last_name)] + ["Alpha", "Bravo"]
    assert [n for n in namen if n in inhalt] == []


def test_ohne_speichern_kein_eintrag(plan, app):  # noqa: F811
    with app.test_request_context():
        plan["a12"].satz1score1 = 6
        db.session.flush()
        assert Aenderung.query.count() == 1
        db.session.rollback()
        assert Aenderung.query.count() == 0


def test_sammelloeschung_nur_was_die_bedingung_trifft(plan, app):  # noqa: F811
    with app.test_request_context():
        Match.query.filter(Match.court == "Platz 2").delete()
        db.session.commit()
        assert [z.objekt_id for z in Aenderung.query] == [inspect(plan["a34"]).identity[0]]


def test_jedes_ergebnisfeld_und_jeder_verweis_wird_erfasst():
    """Neue Spalten an Spielen gehören ins Protokoll oder bewusst in diese Liste."""
    egal = {"id", "division_id", "result_entered_at", "aufgerufen_am", "begonnen_am", "aufruf_platz"}
    for art in protokoll.TERMIN_ARTEN:
        felder = {f for g in protokoll.GRUPPEN[art].values() for f in g} | set(protokoll._STAMM[art])
        assert set(protokoll.ARTEN[art].__table__.c.keys()) - felder - egal == set(), art


# --- Zurücknehmen ------------------------------------------------------------------------------

def test_ergebnis_zurueck_und_wieder_her(plan, auth_client):  # noqa: F811
    m = plan["a12"]
    _ergebnis(auth_client, m, 6, 3, 6, 4)
    erstes = _vorgaenge()[0]
    _ergebnis(auth_client, m, 3, 6, 4, 6)
    assert "Seitdem noch einmal geändert" in _nimm_zurueck(auth_client, erstes) and m.satz1score1 == 3
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    db.session.expire_all()
    assert (m.satz1score1, m.satz2score2) == (6, 4)
    html = auth_client.get("/aenderungen").get_data(as_text=True)
    assert "Rückgängig: Ergebnis geändert" in html and "Wurde zurückgenommen." in html
    # Danach lässt sich auch die erste Eingabe zurücknehmen.
    _nimm_zurueck(auth_client, erstes)
    db.session.expire_all()
    assert not m.is_completed and m.result_entered_at is None


def test_ansehen_aendert_nichts(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    vorher, anzahl = _alles(), Aenderung.query.count()
    auth_client.get(f"/aenderungen/{_vorgaenge()[0].kennung}")
    assert _alles() == vorher and Aenderung.query.count() == anzahl
    auth_client.post(f"/aenderungen/{_vorgaenge()[0].kennung}", data={"bestaetigt": "falsch"})
    assert _alles() == vorher


def test_gruppenergebnis_bleibt_wenn_die_endrunde_steht(plan, app, auth_client):  # noqa: F811
    m = plan["a12"]
    _ergebnis(auth_client, m, 6, 3, 6, 4)
    eingetragen = _vorgaenge()[0]
    with app.test_request_context():
        db.session.add(Match(round_no=101, is_ko=True, round_label="Halbfinale 1", division_id=m.division_id,
                             team1_id=m.team1_id, team2_id=m.team2_id))
        db.session.commit()
    assert "nächste Runde baut schon darauf auf" in _nimm_zurueck(auth_client, eingetragen) and m.is_completed


def test_verschobene_spiele_kommen_zusammen_zurueck(plan, auth_client):  # noqa: F811
    vorher = _alles()
    felder = {"tag": TAG.isoformat(), "ab": "09:00", "art": "um", "minuten": "60", "platz": ["Platz 1", "Platz 2"]}
    html = auth_client.post("/verschieben", data=felder).get_data(as_text=True)
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)
    auth_client.post("/verschieben", data={**felder, "speichern": "1", "bestaetigt": kennung})
    assert _titel() == ["4 Termine geändert"] and _alles() != vorher
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _alles() == vorher


def test_alter_platz_inzwischen_belegt(plan, auth_client):  # noqa: F811
    a, b = plan["a12"], plan["b34"]
    _termin(auth_client, a, um(16), "Platz 1")
    verlegt = _vorgaenge()[0]
    _termin(auth_client, b, um(10), "Platz 1")
    html = _nimm_zurueck(auth_client, verlegt)
    assert "Platz 1 ist schon belegt" in html and "Das geht nicht mehr" in html
    db.session.expire_all()
    assert a.start_time == um(16)


def test_warnung_muss_bestaetigt_werden(plan, auth_client):  # noqa: F811
    m = plan["a12"]
    _termin(auth_client, m, um(16), "Platz 1")
    vorgang = _vorgaenge()[0]
    html = auth_client.get(f"/aenderungen/{vorgang.kennung}").get_data(as_text=True)
    alte = re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)
    db.session.add(PlayerAvailability(player_id=m.team1.player1_id, date=TAG, available_from=time(15)))
    db.session.commit()
    html = auth_client.post(f"/aenderungen/{vorgang.kennung}", data={"bestaetigt": alte}).get_data(as_text=True)
    assert "inzwischen geändert" in html and "Trotzdem zurücknehmen" in html
    db.session.expire_all()
    assert m.start_time == um(16)
    _nimm_zurueck(auth_client, vorgang)
    db.session.expire_all()
    assert m.start_time == um(10)


def test_ankuendigung_des_finales_geht_mit_zurueck(plan, auth_client):  # noqa: F811
    d = plan["a12"].division
    finale = KoSlot(division_id=d.id, round_no=102, label="Finale", start_time=um(16, tag=1), court="Platz 1")
    d.finale_start = um(16, tag=1)
    db.session.add(finale)
    db.session.commit()
    felder = {"tag": um(0, tag=1).date().isoformat(), "ab": "12:00", "art": "um", "minuten": "60",
              "platz": ["Platz 1", "Platz 2"], "mit_finale": "on"}
    html = auth_client.post("/verschieben", data=felder).get_data(as_text=True)
    kennung = re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)
    auth_client.post("/verschieben", data={**felder, "speichern": "1", "bestaetigt": kennung})
    db.session.expire_all()
    assert d.finale_start == um(17, tag=1)
    html = auth_client.get(f"/aenderungen/{_vorgaenge()[0].kennung}").get_data(as_text=True)
    assert "Bitte beachten" not in html
    _nimm_zurueck(auth_client)
    db.session.expire_all()
    assert d.finale_start == finale.start_time == um(16, tag=1)


def test_gegnertausch_zurueck_ohne_warnung_zur_tabelle(ausgelost, auth_client):  # noqa: F811
    from tennis.routes import ko
    vorher = _alles()
    _tausche_gegner(auth_client)
    assert _titel()[0] == "2 Paarungen geändert"
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _alles() == vorher
    assert ko.tabellenabweichung(Division.query.filter_by(name="Test").one()) is None


def test_angepasste_auslosung_zurueck(ausgelost, auth_client):  # noqa: F811
    _letztes_ergebnis(auth_client)
    vorher = _alles()
    _gleiche_ab(auth_client, "anpassen")
    assert _alles() != vorher
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _alles() == vorher


def _halbfinals(did, t):
    spiele = [Match(round_no=101, is_ko=True, round_label=f"Halbfinale {i}", division_id=did, team1_id=t[a],
                    team2_id=t[b]) for i, (a, b) in enumerate((("A1", "B2"), ("B1", "A2")), 1)]
    db.session.add_all(spiele)
    db.session.commit()
    return spiele


@pytest.fixture()
def finals(tournament, auth_client):
    """Beide Halbfinals eingetragen, das Finale hat seinen reservierten Termin übernommen."""
    did = tournament["division_id"]
    eins, zwei = _halbfinals(did, tournament["teams"])
    db.session.add(KoSlot(division_id=did, round_no=102, label="Finale", start_time=um(16), court="Platz 1",
                          team1_hint="Sieger Halbfinale 1", team2_hint="Sieger Halbfinale 2"))
    db.session.commit()
    _ergebnis(auth_client, eins, 6, 1, 6, 1)
    _ergebnis(auth_client, zwei, 6, 1, 6, 1)
    return eins, zwei


def _finale():
    db.session.expire_all()
    return Match.query.filter_by(round_no=102).first()


def _reservierungen():
    return [(s.label, s.start_time, s.court, s.team1_hint, s.team2_hint) for s in KoSlot.query]


def test_letztes_halbfinale_zurueck_samt_finals(finals, auth_client):
    eins, zwei = finals
    # Die eingelöste Reservierung des Finales ist keine eigene Meldung.
    assert _titel()[0] == "1 Ergebnis eingetragen, 2 Spiele angelegt" and _reservierungen() == []
    vorschau = auth_client.get(f"/aenderungen/{_vorgaenge()[0].kennung}").get_data(as_text=True)
    assert "Diese Spiele entfallen wieder" in vorschau and "bleiben reserviert" in vorschau
    assert _finale() is not None
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _finale() is None and Match.query.filter_by(round_no=103).count() == 0
    assert eins.is_completed and not zwei.is_completed
    assert _reservierungen() == [("Finale", um(16), "Platz 1", "Sieger Halbfinale 1", "Sieger Halbfinale 2")]

    _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    assert (_finale().team2_id, _finale().start_time) == (zwei.team2_id, um(16))


def test_zurueckgenommenes_halbfinale_wieder_herstellen(finals, auth_client):
    zwei = finals[1]
    _nimm_zurueck(auth_client)
    ruecknahme = _vorgaenge()[0]
    vorschau = auth_client.get(f"/aenderungen/{ruecknahme.kennung}").get_data(as_text=True)
    assert "legt die App die nächste Runde wieder an" in vorschau
    assert "Zurückgenommen." in _nimm_zurueck(auth_client, ruecknahme)
    assert zwei.is_completed and _finale().start_time == um(16) and _reservierungen() == []
    _nimm_zurueck(auth_client)
    assert _finale() is None and len(_reservierungen()) == 1


def test_erstes_halbfinale_erst_nach_dem_letzten(finals, auth_client):
    zweites, erstes = _vorgaenge()
    assert "Nimm zuerst das Ergebnis zurück, mit dem sie angelegt wurde" in _nimm_zurueck(auth_client, erstes)
    _nimm_zurueck(auth_client, zweites)
    assert "Zurückgenommen." in _nimm_zurueck(auth_client, erstes)
    db.session.expire_all()
    assert not finals[0].is_completed


@pytest.mark.parametrize("was", ["gespielt", "verlegt", "aufgerufen"])
def test_finale_schon_angefasst(finals, auth_client, was):
    vorgang, finale = _vorgaenge()[0], _finale()
    if was == "gespielt":
        _ergebnis(auth_client, finale, 6, 1, 6, 1)
    elif was == "verlegt":
        finale.court = "Platz 2"
    else:
        finale.aufgerufen_am, finale.aufruf_platz = datetime.now(), "Platz 1"
    db.session.commit()
    html = _nimm_zurueck(auth_client, vorgang)
    assert ("Schon auf einen Platz gerufen" if was == "aufgerufen" else "Seitdem noch einmal geändert") in html
    assert _finale() is not None and finals[1].is_completed


def test_berichtigte_saetze_und_dann_das_ganze_zurueck(finals, auth_client):
    eingetragen = _vorgaenge()[0]
    _ergebnis(auth_client, finals[1], 6, 2, 6, 2)
    # Das Finale stand schon vor der Berichtigung, sie allein lässt sich deshalb zurücknehmen.
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _finale() is not None and finals[1].satz1score2 == 1
    assert "Zurückgenommen." in _nimm_zurueck(auth_client, eingetragen)
    assert _finale() is None


def test_berichtigung_bleibt_wenn_das_finale_danach_gespielt_wurde(finals, auth_client):
    _ergebnis(auth_client, finals[1], 6, 2, 6, 2)
    berichtigt = _vorgaenge()[0]
    _ergebnis(auth_client, _finale(), 6, 1, 6, 1)
    assert "nächste Runde baut schon darauf auf" in _nimm_zurueck(auth_client, berichtigt)


def test_reservierter_termin_inzwischen_vergeben(finals, app, auth_client):
    """Das Finale ist beim Übernehmen ausgewichen, auf seinem alten Termin liegt jetzt ein anderes Spiel."""
    vorgang, finale = _vorgaenge()[0], _finale()
    zeile = Aenderung.query.filter_by(art="reservierung", aktion="geloescht").one()
    zeile.vorher = zeile.vorher | {"start_time": um(11).isoformat()}
    db.session.add(Match(round_no=1, division_id=finale.division_id, team1_id=finals[0].team1_id,
                         team2_id=finals[0].team2_id, start_time=um(11), court="Platz 1"))
    db.session.commit()
    assert "Platz 1 ist schon belegt" in _nimm_zurueck(auth_client, vorgang)
    assert _finale() is not None and _reservierungen() == []


def test_trostrunde_zurueck_samt_naechster_runde(tournament, auth_client):
    did, t = tournament["division_id"], tournament["teams"]
    spiele = [Match(round_no=201, round_label=f"Platzierung R1 – {i}", division_id=did, team1_id=t[a], team2_id=t[b])
              for i, (a, b) in enumerate((("A1", "B2"), ("B1", "A2")), 1)]
    db.session.add_all(spiele)
    db.session.commit()
    for m in spiele:
        _ergebnis(auth_client, m, 6, 1, 6, 1)
    assert Match.query.filter_by(round_no=202).count() == 2
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert Match.query.filter_by(round_no=202).count() == 0


def test_wieder_eingetragenes_ergebnis_setzt_die_endrunde_fort(tournament, auth_client):
    eins, zwei = _halbfinals(tournament["division_id"], tournament["teams"])
    zwei.satz1score1, zwei.satz1score2 = 6, 1
    eins.satz1score1, eins.satz1score2 = 6, 1
    db.session.commit()
    _ergebnis(auth_client, eins)
    assert _titel() == ["Ergebnis entfernt"] and Match.query.filter_by(round_no=102).count() == 0
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert Match.query.filter_by(round_no=102).count() == 1


def test_swiss_und_freizeit_fuehren_die_spielzaehler_mit(tournament, auth_client):
    _setze(swiss_enabled="true", freizeit_enabled="true")
    did, t = tournament["division_id"], tournament["teams"]
    teams = [db.session.get(Team, t[k]) for k in ("A1", "A2")]
    swiss = SwissMatch(round_no=1, division_id=did, team1_id=t["A1"], team2_id=t["A2"])
    frei = FreizeitMatch(round_no=1, division_id=did, team1_player1_id=teams[0].player1_id,
                         team2_player1_id=teams[1].player1_id)
    db.session.add_all([swiss, frei])
    db.session.commit()

    def zaehler():
        db.session.expire_all()
        return [x.games_played or 0 for x in (*teams, frei.team1_player1, frei.team2_player1)]
    auth_client.post("/swiss?round=1", data={f"satz1score1_{swiss.id}": "6", f"satz1score2_{swiss.id}": "2"})
    auth_client.post("/freizeit?round=1", data={"save_results": "1", f"satz1score1_{frei.id}": "6",
                                                f"satz1score2_{frei.id}": "2"})
    assert zaehler() == [1, 1, 1, 1] and _titel() == ["Ergebnis eingetragen"] * 2
    for vorgang in _vorgaenge():
        _nimm_zurueck(auth_client, vorgang)
    assert zaehler() == [0, 0, 0, 0] and not swiss.is_completed and not frei.is_completed


def test_swiss_ergebnis_bleibt_wenn_die_naechste_runde_steht(tournament, app, auth_client):
    _setze(swiss_enabled="true")
    did, t = tournament["division_id"], tournament["teams"]
    m = SwissMatch(round_no=1, division_id=did, team1_id=t["A1"], team2_id=t["A2"])
    db.session.add(m)
    db.session.commit()
    auth_client.post("/swiss?round=1", data={f"satz1score1_{m.id}": "6", f"satz1score2_{m.id}": "2"})
    eingetragen = _vorgaenge()[0]
    with app.test_request_context():
        db.session.add(SwissMatch(round_no=2, division_id=did, team1_id=t["A1"], team2_id=t["A3"]))
        db.session.commit()
    assert "nächste Runde baut schon darauf auf" in _nimm_zurueck(auth_client, eingetragen)


def test_verplante_endrunde_mit_vier_kategorien(turnier, auth_client):  # noqa: F811
    _start(auth_client)
    vorher = _alles()
    for wert in ("30", "180"):
        felder = {"tag": SA.isoformat(), "ab": "10:00", "art": "um", "minuten": "frei", "minuten_frei": wert,
                  "platz": [f"Platz {i}" for i in range(1, 7)], "mit_finale": "on"}
        with pytest.MonkeyPatch.context() as mp:
            from tennis.planung import massenverschiebung
            from tennis.routes import verschieben

            class Uhr(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime.combine(SA, time(8))
            mp.setattr(verschieben, "datetime", Uhr)
            mp.setattr(massenverschiebung, "datetime", Uhr)
            html = auth_client.post("/verschieben", data=felder).get_data(as_text=True)
            kennung = re.search(r'name="bestaetigt" value="(\w+)"', html).group(1)
            auth_client.post("/verschieben", data={**felder, "speichern": "1", "bestaetigt": kennung})
        assert _alles() != vorher, wert
        assert "Zurückgenommen." in _nimm_zurueck(auth_client), wert
        assert _alles() == vorher, wert


# --- Zusammenfassen, Aufbewahren, Zugriff ------------------------------------------------------

def test_mehrere_schritte_einer_anfrage_werden_eine_zeile(plan, app):  # noqa: F811
    m = plan["a12"]
    with app.test_request_context():
        m.court = "Platz 3"
        db.session.commit()
        m.court, m.start_time = "Platz 4", um(12)
        db.session.commit()
        neu = Match(round_no=1, division_id=m.division_id, team1_id=m.team1_id, team2_id=m.team2_id)
        db.session.add(neu)
        db.session.commit()
        neu.court = "Platz 1"
        db.session.commit()
        db.session.delete(neu)
        db.session.commit()
    vorgang, = _vorgaenge()
    eintrag, = vorgang.eintraege
    assert (eintrag.vorher["court"], eintrag.nachher["court"]) == ("Platz 1", "Platz 4")
    with app.test_request_context():
        m.court = "Platz 3"
        db.session.commit()
        m.court = "Platz 4"
        db.session.commit()
    assert len(_vorgaenge()) == 1


def test_neu_vergebene_nummer_ist_ein_anderes_spiel(plan, app):  # noqa: F811
    m = plan["a13"]
    nr, did, t1, t2 = m.id, m.division_id, plan["b12"].team1_id, plan["b12"].team2_id
    with app.test_request_context():
        db.session.delete(m)
        db.session.commit()
    with app.test_request_context():
        db.session.add(Match(id=nr, round_no=1, division_id=did, team1_id=t1, team2_id=t2))
        db.session.commit()
    vorgaenge, namen, _ = aenderungen.lade(objekt=("spiel", nr))
    assert [namen.name(v.eintraege[0]).split(" vs. ")[0] for v in vorgaenge] == ["Echo", "Alpha"]


def test_seitenweise(plan, app, auth_client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aenderungen, "JE_SEITE", 2)
    for i in range(1, 6):
        _ergebnis(auth_client, plan["a12"], 6, i % 5)
    gesehen, vor = [], None
    while True:
        vorgaenge, _namen, vor = aenderungen.lade(vor=vor)
        gesehen += [v.kennung for v in vorgaenge]
        if vor is None:
            break
    assert len(gesehen) == len(set(gesehen)) == 5
    assert "Ältere anzeigen" in auth_client.get("/aenderungen").get_data(as_text=True)


def test_neues_turnier_beginnt_ohne_protokoll(plan, auth_client):  # noqa: F811
    _ergebnis(auth_client, plan["a12"], 6, 3, 6, 4)
    alt = turniere.aktuelles_turnier().id
    turniere.beginne_neues(alt, "Cup", TAG + timedelta(days=300), TAG + timedelta(days=301))
    zeilen = Aenderung.query.execution_options(**turniere.ALLE_TURNIERE)
    assert zeilen.filter_by(turnier_id=alt).count() == 0


def test_zusammengefuehrte_spieler_ziehen_im_protokoll_mit(plan, app):  # noqa: F811
    team = plan["a12"].team1
    alt, neu = team.player1_id, plan["b12"].team1.player1_id
    with app.test_request_context():
        team.player3_id = neu
        db.session.commit()
    protokoll.ersetze_spieler(alt, 4711)
    db.session.expire_all()
    z = Aenderung.query.filter_by(art="team").one()
    assert (z.vorher["player1_id"], z.nachher["player1_id"], z.nachher["player3_id"]) == (4711, 4711, neu)


def test_nur_die_turnierleitung_sieht_das_protokoll(plan, app, auth_client):  # noqa: F811
    for rolle, status in (("spielbetrieb", 302), ("turnierleitung", 200)):
        konto = User(username=rolle, rolle=rolle)
        konto.set_password("sommer-2027")
        db.session.add(konto)
        db.session.commit()
        auth_client.post("/logout")
        auth_client.post("/login", data={"username": rolle, "password": "sommer-2027"})
        _ergebnis(auth_client, plan["a12"], 6, 3 if status == 302 else 2)
        assert auth_client.get("/aenderungen").status_code == status
    assert "· spielbetrieb" in auth_client.get("/aenderungen").get_data(as_text=True)


@pytest.mark.parametrize("pfad", ["/aenderungen?spiel=quatsch-1", "/aenderungen?spiel=spiel-²", "/aenderungen?vor=x",
                                  "/aenderungen?kategorie=", "/aenderungen?spiel=spiel-99999999999999"])
def test_unsinnige_filter(plan, auth_client, pfad):  # noqa: F811
    assert auth_client.get(pfad).status_code == 200


def test_unbekannter_vorgang(auth_client):
    assert "gibt es nicht mehr" in auth_client.get("/aenderungen/abc", follow_redirects=True).get_data(as_text=True)
