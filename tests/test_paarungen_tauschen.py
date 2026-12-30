"""Gegner tauschen: welche Spiele es betrifft, was gesperrt ist, was warnt und was vorgeschlagen wird."""
from datetime import time, timedelta

import pytest

from tennis.extensions import db
from tennis.models import Division, FreizeitMatch, KoSlot, Match, PlayerAvailability, SwissMatch, Team
from tennis.planung.paarungstausch import Paarungen, seiten
from tennis.planung.terminpruefung import Plan
from tests.conftest import plaetze
from tests.test_terminpruefung import _ergebnis, _setze
from tests.test_termine_tauschen import JETZT, TAG, _felder, um


@pytest.fixture
def anlegen(tournament):
    plaetze("Platz 1, Platz 2")
    _setze(swiss_enabled="true", freizeit_enabled="true")
    did, t = tournament["division_id"], tournament["teams"]

    def spiel(a, b, runde=100, label=None, modell=Match, beginn=None, platz=None, **felder):
        if modell is Match:
            felder = {"is_ko": 99 <= runde < 200, "round_label": label, **felder}
        m = modell(round_no=runde, division_id=did, team1_id=t[a], team2_id=t[b] if b else None,
                   start_time=beginn, court=platz, **felder)
        db.session.add(m)
        db.session.commit()
        return m
    return spiel


@pytest.fixture
def viertelfinale(anlegen):
    return [anlegen("A1", "B2", label="Viertelfinale 1", beginn=um(10), platz="Platz 1"),
            anlegen("B1", "A2", label="Viertelfinale 2", beginn=um(12), platz="Platz 1"),
            anlegen("A3", "B4", label="Viertelfinale 3", beginn=um(14), platz="Platz 1")]


def _paarungen(m):
    return Paarungen(Plan(), m)


def _namen(m):
    return tuple(s.name for s in seiten(m))


def _pfad(m, art="spiel"):
    return f"/termin/{art}/{m.id}"


def _tausche(client, m, gegen, seite=2, gegen_seite=2, art="spiel"):
    """Bis zur Bestätigung und zurück; gibt die Seite mit „vorher → nachher“ zurück."""
    html = client.post(_pfad(m, art), data={"seite": seite, "gegen": f"{gegen.id}-{gegen_seite}"},
                       follow_redirects=True).get_data(as_text=True)
    if "Noch ist nichts gespeichert" in html:
        client.post(_pfad(m, art), data=_felder(html))
        db.session.expire_all()
    return html


# --- Welche Spiele -----------------------------------------------------------------------------

def test_ko_paarungen_tauschen(viertelfinale, auth_client):
    eins, zwei, _drei = viertelfinale
    html = _tausche(auth_client, eins, zwei)
    assert html.count("Bisher:") == html.count("Neu:") == 2 and "Trotzdem" not in html
    assert (_namen(eins), _namen(zwei)) == (("Alpha", "Bravo"), ("Echo", "Foxtrot"))
    assert (eins.start_time, zwei.start_time) == (um(10), um(12))


@pytest.mark.parametrize("runde, labels", [
    (201, ("Platzierung R1 – 1", "Platzierung R1 – 2")), (106, ("Platz5-HF1", "Platz5-HF2"))])
def test_trostrunde_und_platzierung(anlegen, auth_client, runde, labels):
    eins = anlegen("A1", "B2", runde, labels[0])
    zwei = anlegen("B1", "A2", runde + (runde == 106), labels[1])
    _tausche(auth_client, eins, zwei)
    assert _namen(eins) == ("Alpha", "Bravo")


def test_schweizer_system(anlegen, auth_client):
    eins, zwei = (anlegen(a, b, 1, modell=SwissMatch) for a, b in (("A1", "A2"), ("A3", "A4")))
    frei = anlegen("B1", None, 1, modell=SwissMatch, result_type="bye")
    andere_runde = anlegen("B2", "B3", 2, modell=SwissMatch)
    assert _paarungen(eins).partner == [zwei]
    assert not _paarungen(frei).moeglich
    for gegen in (frei, andere_runde):
        assert "lassen sich nicht tauschen" in _tausche(auth_client, eins, gegen, art="swiss")
    _tausche(auth_client, eins, zwei, seite=1, gegen_seite=2, art="swiss")
    assert (_namen(eins), _namen(zwei)) == (("Delta", "Bravo"), ("Charlie", "Alpha"))


@pytest.fixture
def freizeit(tournament):
    _setze(freizeit_enabled="true")
    paare = [db.session.get(Team, tournament["teams"][k]) for k in ("A1", "A2", "B1", "B2")]

    def spiel(a, b, runde=1):
        m = FreizeitMatch(round_no=runde, division_id=tournament["division_id"],
                          team1_player1_id=paare[a].player1_id, team1_player2_id=paare[a].player2_id,
                          team2_player1_id=paare[b].player1_id, team2_player2_id=paare[b].player2_id)
        db.session.add(m)
        db.session.commit()
        return m
    return spiel


def test_freizeit_tauscht_ganze_paare(freizeit, auth_client):
    eins, zwei = freizeit(0, 1), freizeit(2, 3)
    seite = auth_client.get(_pfad(eins, "freizeit")).get_data(as_text=True)
    assert "Gegner tauschen" in seite and "Termin steht noch nicht fest" in seite
    vorher = (eins.team2_player1_id, eins.team2_player2_id)
    neu = (zwei.team2_player1_id, zwei.team2_player2_id)
    _tausche(auth_client, eins, zwei, art="freizeit")
    assert (eins.team2_player1_id, eins.team2_player2_id) == neu
    assert (zwei.team2_player1_id, zwei.team2_player2_id) == vorher


def test_freizeit_wiedersehen_zaehlt_je_person(freizeit):
    eins, zwei = freizeit(0, 1), freizeit(2, 3)
    frueher = freizeit(0, 3, runde=2)
    frueher.team1_player2_id, frueher.team2_player1_id = eins.team2_player1_id, zwei.team1_player1_id
    db.session.commit()
    p = _paarungen(eins)
    assert "Runde 2" in p.pruefe(p.tausch(1, zwei, 1)).warnungen[0]


@pytest.mark.parametrize("runde, label", [
    (1, None), (211, "Trostgruppe 1, Runde 1"), (301, None), (102, "Finale"), (103, "Spiel um Platz 3"),
    (202, "Platzierung Finale"), (202, "Spiel um Platz 7")])
def test_kein_gegnertausch(anlegen, auth_client, runde, label):
    """Bei Jeder gegen Jeden würden Spiele doppelt, bei Platzierungsspielen steht fest, worum es geht."""
    eins, zwei = anlegen("A1", "A2", runde, label), anlegen("A3", "A4", runde, label)
    assert "Gegner tauschen" not in auth_client.get(_pfad(eins)).get_data(as_text=True)
    assert "lassen sich nicht tauschen" in _tausche(auth_client, eins, zwei)
    assert _namen(eins) == ("Alpha", "Bravo")


def test_reservierung_hat_keine_gegner(tournament, auth_client):
    slot = KoSlot(division_id=tournament["division_id"], round_no=100, label="Viertelfinale 1", start_time=um(10))
    db.session.add(slot)
    db.session.commit()
    seite = auth_client.get(_pfad(slot, "reservierung"))
    assert seite.status_code == 200 and "Gegner tauschen" not in seite.get_data(as_text=True)


def test_nur_dieselbe_kategorie(viertelfinale, anlegen):
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    fremd = anlegen("B3", "A4", label="Viertelfinale 1")
    fremd.division_id = andere.id
    db.session.commit()
    assert fremd not in _paarungen(viertelfinale[0]).partner


# --- Regeln ------------------------------------------------------------------------------------

def test_spiel_mit_ergebnis_bleibt(viertelfinale, auth_client):
    eins, zwei, drei = viertelfinale
    _ergebnis(zwei)
    assert _paarungen(eins).partner == [drei]
    assert "lassen sich nicht tauschen" in _tausche(auth_client, eins, zwei)
    assert _namen(eins) == ("Alpha", "Foxtrot")


def test_naechste_runde_schon_ausgelost(viertelfinale, anlegen, auth_client):
    eins, zwei, _drei = viertelfinale
    anlegen("A1", "B1", 101, "Halbfinale 1")
    assert _paarungen(eins).vorschlaege(JETZT) == (
        [], "Die nächste Runde ist schon ausgelost, die Paarungen bleiben.")
    assert "Nicht gespeichert." in _tausche(auth_client, eins, zwei)
    assert _namen(eins) == ("Alpha", "Foxtrot")


def test_spieler_doppelt_ist_gesperrt_auch_in_anderer_kategorie(viertelfinale, tournament, auth_client):
    eins, zwei, _drei = viertelfinale
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    a2 = db.session.get(Team, tournament["teams"]["A2"])
    mixed = Team(name="Mix", division_id=andere.id, player1_id=a2.player1_id, player2_id=a2.player2_id)
    db.session.add(mixed)
    db.session.flush()
    db.session.add(Match(round_no=1, division_id=andere.id, team1_id=mixed.id, team2_id=mixed.id,
                         start_time=um(10, 30), court="Platz 2"))
    db.session.commit()
    html = _tausche(auth_client, eins, zwei)
    assert "Nicht gespeichert." in html and "Carol Bravo1 und Dave Bravo2 haben dann schon ein Spiel" in html
    assert _namen(eins) == ("Alpha", "Foxtrot")
    assert all("Bravo" not in _neue_namen(v, eins) for v in _paarungen(eins).vorschlaege(JETZT)[0])


def test_niemand_auf_beiden_seiten(viertelfinale, tournament):
    eins, zwei, _drei = viertelfinale
    zwei.team2.player3_id = eins.team1.player1_id
    db.session.commit()
    p = _paarungen(eins)
    assert "auf beiden Seiten" in p.pruefe(p.tausch(1, zwei, 1)).gesperrt[0]


def _kann_nicht(team):
    db.session.add(PlayerAvailability(player_id=team.player1_id, date=TAG, available_from=time(11)))
    db.session.commit()


def test_verfuegbarkeit_warnt_und_laesst_sich_bestaetigen(viertelfinale, auth_client):
    eins, zwei, _drei = viertelfinale
    _kann_nicht(zwei.team2)
    html = _tausche(auth_client, eins, zwei)
    assert "Carol Bravo1 kann erst ab 11:00 Uhr" in html and "Trotzdem speichern" in html
    assert _namen(eins) == ("Alpha", "Bravo")


def test_alte_einschraenkung_warnt_nicht_verhindert_aber_vorschlaege(viertelfinale):
    """Alpha bleibt im Spiel: Dass es dort schon vorher nicht passte, liegt nicht am Tausch."""
    eins, zwei, _drei = viertelfinale
    _kann_nicht(eins.team1)
    p = _paarungen(eins)
    assert p.pruefe(p.tausch(1, zwei, 1)).warnungen == []
    vorschlaege = p.vorschlaege(JETZT)[0]
    assert vorschlaege and all("Alpha" not in _neue_namen(v, eins) for v in vorschlaege)


def test_wiedersehen_warnt(viertelfinale, anlegen, auth_client):
    eins, zwei, _drei = viertelfinale
    _ergebnis(anlegen("A2", "A1", 1))
    html = _tausche(auth_client, eins, zwei)
    assert "Alpha und Bravo treffen mehr als einmal aufeinander, auch hier: Gruppenphase." in html
    assert "Trotzdem speichern" in html
    assert _namen(eins) == ("Alpha", "Bravo")


# --- Vorschläge --------------------------------------------------------------------------------

def _neue_namen(vorschlag, m):
    return {s.name for s in vorschlag[3][m]}


def test_naechstes_spiel_zuerst_wiedersehen_zuletzt(viertelfinale, anlegen):
    eins, zwei, drei = viertelfinale
    liste, grund = _paarungen(eins).vorschlaege(JETZT)
    assert grund is None and [v[1] for v in liste] == [zwei, zwei, drei, drei]
    assert [_neue_namen(v, eins) for v in liste[:2]] == [{"Alpha", "Bravo"}, {"Alpha", "Echo"}]
    anlegen("A1", "A2", 1)
    liste, _grund = _paarungen(eins).vorschlaege(JETZT)
    assert [v[4] for v in liste] == [False, False, False, True]
    assert "Bravo" in _neue_namen(liste[-1], eins) | _neue_namen(liste[-1], zwei)


def test_hoechstens_fuenf(viertelfinale, anlegen):
    anlegen("B3", "A4", label="Viertelfinale 4", beginn=um(16), platz="Platz 1")
    assert len(_paarungen(viertelfinale[0]).vorschlaege(JETZT)[0]) == 5


def test_ohne_termine(anlegen):
    eins, zwei = anlegen("A1", "B2", label="Viertelfinale 1"), anlegen("B1", "A2", label="Viertelfinale 2")
    assert len(_paarungen(eins).vorschlaege()[0]) == 2 and _paarungen(zwei).vorschlaege()[0]


def test_gruende_ohne_vorschlag(viertelfinale):
    eins, zwei, drei = viertelfinale
    assert "schon vorbei" in _paarungen(eins).vorschlaege(um(11))[1]
    for m in viertelfinale:
        for team in (m.team1, m.team2):
            db.session.add(PlayerAvailability(player_id=team.player1_id, date=TAG, available_until=time(0)))
    db.session.commit()
    assert "jemand kann dann nicht" in _paarungen(eins).vorschlaege(JETZT)[1]
    _ergebnis(zwei)
    _ergebnis(drei)
    assert "kein anderes offenes Spiel" in _paarungen(eins).vorschlaege(JETZT)[1]


# --- Speichern ---------------------------------------------------------------------------------

@pytest.mark.parametrize("dazwischen", ["paarung", "termin", "ergebnis"])
def test_plan_aendert_sich_vor_dem_bestaetigen(viertelfinale, auth_client, dazwischen):
    eins, zwei, drei = viertelfinale
    felder = _felder(auth_client.post(_pfad(eins), data={"seite": 2, "gegen": f"{zwei.id}-2"}).get_data(as_text=True))
    if dazwischen == "paarung":
        zwei.team2, drei.team2 = drei.team2, zwei.team2
    elif dazwischen == "termin":
        zwei.start_time += timedelta(hours=4)
    else:
        _ergebnis(zwei)
    db.session.commit()
    vorher = _namen(eins), _namen(zwei)
    html = auth_client.post(_pfad(eins), data=felder, follow_redirects=True).get_data(as_text=True)
    assert ("lassen sich nicht tauschen" if dazwischen == "ergebnis"
            else "Der Plan hat sich inzwischen geändert") in html
    db.session.expire_all()
    assert (_namen(eins), _namen(zwei)) == vorher


@pytest.mark.parametrize("daten", [
    {"gegen": ""}, {"gegen": "quatsch"}, {"gegen": "9999-1", "seite": "1"}, {"gegen": "{zwei}-3", "seite": "1"},
    {"gegen": "{zwei}-1", "seite": "0"}, {"gegen": "{zwei}-1"}, {"gegen": "{eins}-1", "seite": "2"}])
def test_unsinnige_eingaben(viertelfinale, auth_client, daten):
    eins, zwei, _drei = viertelfinale
    daten = {k: v.format(eins=eins.id, zwei=zwei.id) for k, v in daten.items()}
    assert auth_client.post(_pfad(eins), data=daten).status_code == 302
    db.session.expire_all()
    assert (_namen(eins), _namen(zwei)) == (("Alpha", "Foxtrot"), ("Echo", "Bravo"))
