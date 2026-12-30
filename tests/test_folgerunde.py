"""Geändertes Ergebnis der Endrunde: vor dem Speichern warnen und die nächste Runde anpassen."""
import re
from datetime import datetime

import pytest

from tennis.extensions import db
from tennis.models import Match, PlayerAvailability, User
from tests.test_aenderungen import (_ergebnis, _finale, _halbfinals, _nimm_zurueck, _reservierungen, _titel,
                                    _vorgaenge, finals)  # noqa: F401
from tests.test_termine_tauschen import um

FRAGE = "Nächste Runde anpassen?"


def _text(antwort):
    return antwort.get_data(as_text=True)


def _bestaetige(client, pfad, antwort):
    """Schickt das Formular der Vorschau so ab, wie es der Browser täte."""
    html = _text(antwort)
    felder = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', html))
    assert "bestaetigt" in felder, html
    return _text(client.post(pfad, data=felder, follow_redirects=True))


def _paarung(m):
    db.session.expire_all()
    return m.team1_id, m.team2_id


def test_anderer_sieger_kommt_ins_finale(finals, auth_client):  # noqa: F811
    eins, zwei = finals
    finale, dritter = _finale(), Match.query.filter_by(round_no=103).one()
    vorher, vorgaenge = (_paarung(finale), _paarung(dritter)), len(_vorgaenge())
    antwort = _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    assert FRAGE in _text(antwort) and "16:00 Uhr, Platz 1" in _text(antwort)
    assert (_paarung(finale), _paarung(dritter)) == vorher and zwei.satz1score1 == 6
    assert len(_vorgaenge()) == vorgaenge

    html = _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert "Ergebnis gespeichert. Die nächste Runde ist angepasst." in html
    assert _paarung(finale) == (eins.team1_id, zwei.team2_id) and _paarung(dritter) == (eins.team2_id, zwei.team1_id)
    assert (finale.start_time, finale.court) == (um(16), "Platz 1") and zwei.satz1score1 == 1
    assert _titel()[0] == "1 Ergebnis geändert, 2 Paarungen geändert"

    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert (_paarung(finale), _paarung(dritter)) == vorher and zwei.satz1score1 == 6
    # Danach geht auch noch die erste Eingabe zurück.
    assert "Zurückgenommen." in _nimm_zurueck(auth_client, _vorgaenge()[2])
    assert _finale() is None


def test_rueckfrage_speichert_auch_dann_nichts_wenn_die_seite_speichert(finals, auth_client, monkeypatch):  # noqa: F811
    from tennis.routes import ko
    echt = ko.render_template

    def mit_commit(*args, **kwargs):
        db.session.commit()
        return echt(*args, **kwargs)
    monkeypatch.setattr(ko, "render_template", mit_commit)
    assert FRAGE in _text(_ergebnis(auth_client, finals[1], 1, 6, 1, 6))
    db.session.expire_all()
    assert finals[1].satz1score1 == 6


def test_gleicher_sieger_fragt_nicht(finals, auth_client):  # noqa: F811
    assert FRAGE not in _text(_ergebnis(auth_client, finals[1], 7, 5, 6, 4))
    assert _titel()[0] == "Ergebnis geändert"


def test_erstes_ergebnis_fragt_nicht(tournament, auth_client):
    for m in _halbfinals(tournament["division_id"], tournament["teams"]):
        assert FRAGE not in _text(_ergebnis(auth_client, m, 6, 1, 6, 1))
    assert _finale() is not None


def test_kampflos_zaehlt_als_sieg(finals, auth_client):  # noqa: F811
    zwei = finals[1]
    _bestaetige(auth_client, f"/match/{zwei.id}", _ergebnis(auth_client, zwei, result_type="walkover_team2"))
    assert _finale().team2_id == zwei.team2_id and zwei.result_type == "walkover_team2"


@pytest.mark.parametrize("was", ["gespielt", "aufgerufen"])
@pytest.mark.parametrize("saetze", [(1, 6, 1, 6), ()])
def test_finale_schon_angefasst(finals, auth_client, was, saetze):  # noqa: F811
    finale = _finale()
    if was == "gespielt":
        _ergebnis(auth_client, finale, 6, 1, 6, 1)
    else:
        finale.aufgerufen_am, finale.aufruf_platz = datetime.now(), "Platz 1"
        db.session.commit()
    vorher = _paarung(finale)
    html = _text(_ergebnis(auth_client, finals[1], *saetze))
    assert "Das geht so nicht" in html and 'name="bestaetigt"' not in html
    assert ("hat schon ein Ergebnis" if was == "gespielt" else "ist auf Platz 1 gerufen") in html
    assert _paarung(finale) == vorher and finals[1].satz1score1 == 6


def test_ergebnis_entfernen_macht_die_finals_wieder_zu_reservierungen(finals, auth_client):  # noqa: F811
    zwei = finals[1]
    antwort = _ergebnis(auth_client, zwei)
    assert "Diese Spiele entfallen" in _text(antwort) and _finale() is not None
    html = _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert "Ergebnis entfernt. Die nächste Runde entfällt" in html
    assert _finale() is None and Match.query.filter_by(round_no=103).count() == 0
    assert _reservierungen() == [("Finale", um(16), "Platz 1", "Sieger Halbfinale 1", "Sieger Halbfinale 2")]
    assert "Zurückgenommen." in _nimm_zurueck(auth_client)
    assert _finale().start_time == um(16) and _reservierungen() == [] and zwei.is_completed


def test_wer_nicht_kann_wird_gemeldet(finals, auth_client):  # noqa: F811
    zwei = finals[1]
    db.session.add(PlayerAvailability(player_id=zwei.team2.player1_id, date=um(16).date(),
                                      available_from=um(18).time()))
    db.session.commit()
    antwort = _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    assert "Bitte beachten" in _text(antwort) and "Ändere danach den Termin" in _text(antwort)
    _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert _finale().team2_id == zwei.team2_id


def test_zwischendurch_geaendert_fragt_noch_einmal(finals, auth_client):  # noqa: F811
    zwei = finals[1]
    antwort = _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    _finale().court = "Platz 2"
    db.session.commit()
    assert "inzwischen geändert" in _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert _finale().team2_id == zwei.team1_id


def test_tabelle_der_ko_seite_mit_beiden_halbfinals(finals, auth_client):  # noqa: F811
    felder = {f"s{satz}_{m.id}_{seite}": wert for m in finals for satz in (1, 2) for seite, wert in ((1, "2"), (2, "6"))}
    antwort = auth_client.post("/ko/edit", data=felder)
    assert FRAGE in _text(antwort) and _finale().team1_id == finals[0].team1_id
    html = _bestaetige(auth_client, "/ko/edit", antwort)
    assert "KO-Ergebnisse gespeichert. Die nächste Runde ist angepasst." in html
    assert _paarung(_finale()) == (finals[0].team2_id, finals[1].team2_id)


def test_nach_gegnertausch_im_halbfinale_bleibt_der_platz(tournament, auth_client):
    """Steht der Sieger durch einen Tausch im anderen Halbfinale, wird er dort ersetzt."""
    did, t = tournament["division_id"], tournament["teams"]
    paare = (("A1", "B2"), ("B1", "A2"), ("A3", "B4"), ("B3", "A4"))
    spiele = [Match(round_no=100, is_ko=True, round_label=f"Viertelfinale {i}", division_id=did,
                    team1_id=t[a], team2_id=t[b]) for i, (a, b) in enumerate(paare, 1)]
    db.session.add_all(spiele)
    db.session.commit()
    for m in spiele:
        _ergebnis(auth_client, m, 6, 1, 6, 1)
    h1, h2 = Match.query.filter_by(round_no=101).order_by(Match.id)
    assert _paarung(h1) == (t["A1"], t["A3"]) and _paarung(h2) == (t["B1"], t["B3"])
    h1.team1_id, h2.team1_id = t["B1"], t["A1"]
    db.session.commit()
    _bestaetige(auth_client, f"/match/{spiele[0].id}", _ergebnis(auth_client, spiele[0], 1, 6, 1, 6))
    assert _paarung(h1) == (t["B1"], t["A3"]) and _paarung(h2) == (t["B2"], t["B3"])
    verlierer = {x for m in Match.query.filter(Match.round_no.in_((106, 107))) for x in (m.team1_id, m.team2_id)}
    assert verlierer == {t["A1"], t["A2"], t["B4"], t["A4"]}


def test_trostrunde(tournament, auth_client):
    did, t = tournament["division_id"], tournament["teams"]
    spiele = [Match(round_no=201, round_label=f"Platzierung R1 – {i}", division_id=did, team1_id=t[a], team2_id=t[b])
              for i, (a, b) in enumerate((("A1", "B2"), ("B1", "A2")), 1)]
    db.session.add_all(spiele)
    db.session.commit()
    for m in spiele:
        _ergebnis(auth_client, m, 6, 1, 6, 1)
    felder = {f"p34_s{satz}_{spiele[1].id}_{seite}": wert for satz in (1, 2) for seite, wert in ((1, "2"), (2, "6"))}
    _bestaetige(auth_client, "/ko/plate34/edit", auth_client.post("/ko/plate34/edit", data=felder))
    endspiel, verlierer = Match.query.filter_by(round_no=202).order_by(Match.id)
    assert _paarung(endspiel) == (t["A1"], t["A2"]) and _paarung(verlierer) == (t["B2"], t["B1"])

    endspiel.start_time, endspiel.court = um(17), "Platz 2"
    db.session.commit()
    _bestaetige(auth_client, f"/match/{spiele[0].id}", _ergebnis(auth_client, spiele[0]))
    assert Match.query.filter_by(round_no=202).count() == 0
    assert _reservierungen() == [("Platzierung Finale", um(17), "Platz 2", "Sieger Platzierung R1 – 1",
                                  "Sieger Platzierung R1 – 2")]
    assert auth_client.get("/ko").status_code == auth_client.get("/schedule/board").status_code == 200
    _ergebnis(auth_client, spiele[0], 6, 1, 6, 1)
    assert Match.query.filter_by(round_no=202, start_time=um(17)).count() == 1 and _reservierungen() == []


def test_paarungen_ohne_beide_teams_bleiben(finals, auth_client):  # noqa: F811
    eins, zwei = finals
    finale = _finale()
    finale.team2_id = eins.team2_id
    db.session.commit()
    antwort = _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    assert "steht weder" in _text(antwort)
    _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert _paarung(finale) == (eins.team1_id, eins.team2_id) and zwei.satz1score1 == 1


def test_spielbetrieb_darf_bestaetigen(finals, auth_client):  # noqa: F811
    konto = User(username="helfer", rolle="spielbetrieb")
    konto.set_password("sommer-2027")
    db.session.add(konto)
    db.session.commit()
    auth_client.post("/logout")
    auth_client.post("/login", data={"username": "helfer", "password": "sommer-2027"})
    zwei = finals[1]
    antwort = _ergebnis(auth_client, zwei, 1, 6, 1, 6)
    assert "/aenderungen" not in _text(antwort)
    assert "angepasst" in _bestaetige(auth_client, f"/match/{zwei.id}", antwort)
    assert _finale().team2_id == zwei.team2_id
