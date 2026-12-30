"""Ob ein Unentschieden gespeichert werden darf, entscheidet die Konfiguration."""
import json
import re
from html import unescape

import pytest

from tennis.anzeige import texte
from tennis.einstellungen import modus_aktiv, setze_einstellung
from tennis.extensions import db as _db
from tennis.models import FreizeitMatch, Match, Player, SwissMatch

FELDER = ["satz1score1", "satz1score2", "satz2score1", "satz2score2", "satz3score1", "satz3score2"]
VERBOTEN = "Unentschieden ist nicht erlaubt"


@pytest.fixture()
def verboten(tournament):
    setze_einstellung("draws_allowed", "false")
    for modus in ("swiss_enabled", "freizeit_enabled"):
        setze_einstellung(modus, "true")
    _db.session.commit()


def _spiel(tournament, **felder):
    m = Match(round_no=felder.pop("round_no", 1), division_id=tournament["division_id"],
              team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"], **felder)
    _db.session.add(m)
    _db.session.commit()
    return m.id


def _speichern(client, mid, *saetze, typ="normal"):
    daten = dict(zip(FELDER, saetze), result_type=typ)
    return client.post(f"/match/{mid}", data=daten, follow_redirects=True).get_data(as_text=True)


def _stand(modell, mid):
    m = _db.session.get(modell, mid)
    _db.session.refresh(m)
    return [getattr(m, f) for f in FELDER]


def test_ohne_einstellung_bleibt_unentschieden_erlaubt(auth_client, tournament):
    mid = _spiel(tournament)
    assert "Ergebnis gespeichert" in _speichern(auth_client, mid, "6", "3", "3", "6")
    assert _stand(Match, mid)[:4] == [6, 3, 3, 6]


@pytest.mark.parametrize("saetze, hinweis", [
    (("6", "6"), "Satz 1 steht 6:6"),
    (("6", "3", "5", "5"), "Satz 2 steht 5:5"),
    (("6", "3", "3", "6"), "Nach Sätzen steht es 1:1"),
])
def test_verboten_wird_abgelehnt_und_das_alte_ergebnis_bleibt(
        auth_client, tournament, verboten, saetze, hinweis):
    mid = _spiel(tournament, satz1score1=6, satz1score2=1)
    html = _speichern(auth_client, mid, *saetze)
    assert VERBOTEN in html and hinweis in html
    assert _stand(Match, mid) == [6, 1, None, None, None, None]


@pytest.mark.parametrize("saetze, typ, meldung", [
    (("9", "7"), "normal", "Ergebnis gespeichert"),
    (("6", "3", "3", "6", "10", "8"), "normal", "Ergebnis gespeichert"),
    ((), "retirement_team1", "Ergebnis gespeichert"),
    ((), "normal", "Ergebnis entfernt"),
])
def test_verboten_laesst_alles_andere_zu(auth_client, tournament, verboten, saetze, typ, meldung):
    assert meldung in _speichern(auth_client, _spiel(tournament), *saetze, typ=typ)


def test_verboten_gilt_in_den_listen_aller_spielmodi(auth_client, tournament, verboten):
    ko = _spiel(tournament, round_no=102, is_ko=True)
    trost = _spiel(tournament, round_no=201)
    spieler = [p.id for p in Player.query.order_by(Player.id).limit(4)]
    swiss = SwissMatch(round_no=1, division_id=tournament["division_id"],
                       team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"])
    frei = FreizeitMatch(round_no=1, division_id=tournament["division_id"],
                         team1_player1_id=spieler[0], team1_player2_id=spieler[1],
                         team2_player1_id=spieler[2], team2_player2_id=spieler[3])
    _db.session.add_all([swiss, frei])
    _db.session.commit()

    for modell, mid, ziel, feld in (
            (Match, ko, "/ko/edit", "s1_{}_{}"),
            (Match, trost, "/ko/plate34/edit", "p34_s1_{}_{}"),
            (SwissMatch, swiss.id, "/swiss?round=1", None),
            (FreizeitMatch, frei.id, "/freizeit?round=1", None)):
        namen = ([feld.format(mid, 1), feld.format(mid, 2)] if feld
                 else [f"satz1score1_{mid}", f"satz1score2_{mid}"])
        for zahlen, erwartet in (("66", None), ("64", 6)):
            daten = dict(zip(namen, zahlen), **{f"result_type_{mid}": "normal", "save_results": "1"})
            html = auth_client.post(ziel, data=daten, follow_redirects=True).get_data(as_text=True)
            assert (VERBOTEN in html) == (erwartet is None), (ziel, zahlen)
            assert _stand(modell, mid)[0] == erwartet, (ziel, zahlen)


def test_schalter_in_der_konfiguration(auth_client, tournament):
    assert re.search(r'name="draws_allowed" checked', auth_client.get("/config").get_data(as_text=True))
    assert "<body>" in auth_client.get("/schedule").get_data(as_text=True)
    auth_client.post("/config", data={"ko_enabled": "on"})
    assert not modus_aktiv("draws_allowed")
    assert "<body data-ohne-unentschieden>" in auth_client.get("/schedule").get_data(as_text=True)
    auth_client.post("/config", data={"ko_enabled": "on", "draws_allowed": "on"})
    assert modus_aktiv("draws_allowed")


def test_spielzeiten_stehen_vollstaendig_im_formular(auth_client, tournament):
    tage = [{"date": "2026-08-13", "start": "16:30", "end": "21:30"}]
    setze_einstellung("tournament_day_times", json.dumps(tage))
    _db.session.commit()
    html = auth_client.get("/config").get_data(as_text=True)
    wert = re.search(r'name="tournament_day_times"[^>]*?value="([^"]*)"', html)[1]
    assert json.loads(unescape(wert)) == tage


def test_betraege_mit_komma(auth_client, tournament):
    assert texte.euro(20) == "20,00 €"
    html = auth_client.post("/export/teilnehmerliste/set_default_fee", data={"default_fee": "12.5"},
                            follow_redirects=True).get_data(as_text=True)
    assert "12,50 €" in html
