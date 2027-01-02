"""Zwei Jahre nach der letzten Teilnahme bleibt von einem Spieler nur der Nachname."""
from datetime import date

import pytest

from tennis import datenpflege, turniere
from tennis.anmeldungen import suche_spieler
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Anmeldung, Division, Match, Participation, Player, PlayerAvailability, Team, Turnier, Turnierteilnahme

HEUTE = date(2029, 9, 1)
GEHEIM = ("Anna", "Bob", "Carol", "Dave", "0170 5550123", "99900001", "12.3", "TC Geheim", "Knieprobleme")


@pytest.fixture
def frueher(auth_client, tournament):
    """Turnier 2026 im Archiv; Anna ist auch beim aktuellen Turnier 2029 dabei."""
    setze_einstellung("tournament_name", "Cup 2026")
    setze_einstellung("tournament_end_date", "2026-08-16")
    teams = [db.session.get(Team, tournament["teams"][k]) for k in ("A1", "A2")]
    for team in teams:
        team.name = f"Die {team.player1.first_name}s"
        for p in (team.player1, team.player2):
            p.club_name, p.mobile_phone, p.birth_year, p.gender, p.fee = "TC Geheim", "0170 5550123", 1960, "Frau", 30
            p.lk, p.nuliga_id, p.lk_geprueft_am = 12.3, "99900001", date(2026, 8, 1)
            db.session.add(PlayerAvailability(player_id=p.id, date=date(2026, 8, 13)))
        db.session.add(Anmeldung(player1_id=team.player1_id, player2_id=team.player2_id, team=team,
                                 division_id=team.division_id, bemerkung="Knieprobleme", teamname="Annas Team"))
    db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=teams[0].id, team2_id=teams[1].id,
                         satz1score1=6, satz1score2=2, satz2score1=6, satz2score2=3))
    db.session.commit()
    ids = {"anna": teams[0].player1_id, "bob": teams[0].player2_id, "carol": teams[1].player1_id,
           "teams": [t.id for t in teams], "turnier": turniere.aktuelles_turnier().id}
    turniere.beginne_neues(ids["turnier"], "Cup 2029", date(2029, 8, 16), date(2029, 8, 19))
    Player.query.update({"zuletzt_dabei": date(2026, 8, 16)})
    db.session.add(Participation(player_id=ids["anna"], division_id=Division.query.filter_by(name="Test").one().id))
    db.session.commit()
    return ids


def _loesche(heute):
    return datenpflege.loesche_abgelaufene([p.id for p in datenpflege.abgelaufene(heute)], heute)


def _person(pid):
    db.session.expire_all()
    p = db.session.get(Player, pid)
    return p and (p.first_name, p.last_name, p.club_name, p.mobile_phone, p.birth_year, p.gender)


def _teamnamen(ids):
    return [t.name for t in Team.query.execution_options(**turniere.ALLE_TURNIERE)
            .filter(Team.id.in_(ids["teams"])).order_by(Team.id)]


def test_nach_zwei_jahren_bleibt_nur_der_nachname(frueher):
    assert _loesche(HEUTE) == 15
    assert _person(frueher["bob"]) == ("", "Alpha2", None, None, None, None)
    bob = db.session.get(Player, frueher["bob"])
    assert (bob.lk, bob.nuliga_id, bob.lk_geprueft_am) == (None, None, None)
    assert _person(frueher["anna"])[:2] == ("Anna", "Alpha1")
    assert _teamnamen(frueher) == ["Anna Alpha1 & Alpha2", "Bravo1 & Bravo2"]
    alle = turniere.ALLE_TURNIERE
    assert {(a.bemerkung, a.teamname) for a in Anmeldung.query.execution_options(**alle)} == {(None, None)}
    for modell in (PlayerAvailability, Turnierteilnahme):
        assert {z.player_id for z in modell.query.execution_options(**alle)} == {frueher["anna"]}, modell
    spiel = Match.query.execution_options(**alle).one()
    assert (spiel.satz1score1, spiel.team1_id) == (6, frueher["teams"][0])
    assert _loesche(HEUTE) == 0


def test_nichts_persoenliches_bleibt_in_der_datenbank(frueher):
    Participation.query.delete()  # niemand ist mehr beim aktuellen Turnier
    db.session.commit()
    _loesche(HEUTE)
    inhalt = " ".join(repr(z) for t in db.metadata.sorted_tables if t.name != "users"
                      for z in db.session.execute(db.select(t)))
    assert [w for w in GEHEIM if w in inhalt] == [] and "Alpha1" in inhalt


@pytest.mark.parametrize("heute, anzahl", [
    (date(2028, 8, 16), 0), (date(2028, 8, 17), 15), (date(2028, 2, 29), 0),
])
def test_frist_endet_taggenau(frueher, heute, anzahl):
    assert _loesche(heute) == anzahl


def test_auch_ohne_jahreswechsel_wird_geloescht(frueher):
    assert _loesche(date(2031, 8, 20)) == 16
    assert _person(frueher["anna"])[0] == ""


def test_wer_in_keinem_ergebnis_steht_wird_ganz_geloescht(frueher):
    nur_gespeichert = Player(first_name="Nie", last_name="Dabei", zuletzt_dabei=date(2026, 8, 16))
    db.session.add(nur_gespeichert)
    db.session.commit()
    pid = nur_gespeichert.id
    turniere.loesche_archiv(db.session.get(Turnier, frueher["turnier"]))
    _loesche(HEUTE)
    assert _person(pid) is None and _person(frueher["bob"]) is None
    assert [p.first_name for p in Player.query] == ["Anna"]


def test_bereinigte_spieler_werden_nirgends_vorgeschlagen(frueher, auth_client):
    assert suche_spieler("Alpha2")
    _loesche(HEUTE)
    assert suche_spieler("Alpha2") == []


def test_jahreswechsel_merkt_sich_die_letzte_teilnahme(auth_client, tournament):
    setze_einstellung("tournament_end_date", "2026-08-16")
    unbeteiligt = Player(first_name="Nur", last_name="Gespeichert", zuletzt_dabei=date(2025, 1, 1))
    ohne_kategorie = [Player(first_name=n, last_name="Selbst") for n in "XY"]
    db.session.add_all([unbeteiligt, *ohne_kategorie])
    db.session.flush()
    db.session.add(Team(name="Selbst registriert", player1_id=ohne_kategorie[0].id, player2_id=ohne_kategorie[1].id))
    db.session.commit()
    alt = turniere.aktuelles_turnier().id
    turniere.beginne_neues(alt, "Neu", date(2027, 8, 1), date(2027, 8, 2))
    db.session.expire_all()
    assert unbeteiligt.zuletzt_dabei == date(2025, 1, 1)
    assert {p.zuletzt_dabei for p in Player.query if p != unbeteiligt} == {date(2026, 8, 16)}
    # Teams ohne Kategorie bleiben beim alten Turnier und schleppen keine Kategorie ins neue.
    assert Team.query.count() == 0
    assert "Ohne Kategorie" not in {d.name for d in Division.query}
    assert Division.query.execution_options(**turniere.ALLE_TURNIERE).filter_by(turnier_id=alt, name="Ohne Kategorie").count() == 1


def test_daten_entfernen_auf_wunsch(frueher, auth_client):
    seite = auth_client.get("/players").get_data(as_text=True)
    assert f"/players/{frueher['bob']}/daten-entfernen" in seite
    auth_client.post(f"/players/{frueher['bob']}/daten-entfernen")
    assert _person(frueher["bob"]) == ("", "Spieler entfernt", None, None, None, None)
    assert _teamnamen(frueher)[0] == "Anna Alpha1 & Spieler entfernt"
    assert f"/players/{frueher['bob']}/" not in auth_client.get("/players").get_data(as_text=True)


def test_wer_aktuell_dabei_ist_laesst_sich_nicht_entfernen(frueher, auth_client):
    auth_client.post(f"/players/{frueher['anna']}/daten-entfernen")
    assert _person(frueher["anna"])[0] == "Anna"


@pytest.fixture
def abgelaufen(frueher):
    """Bobs Frist ist nach der echten Uhr abgelaufen, die der anderen nicht."""
    Player.query.update({"zuletzt_dabei": date.today()})
    db.session.get(Player, frueher["bob"]).zuletzt_dabei = date(2020, 1, 1)
    db.session.commit()
    return frueher


def test_admin_wird_erinnert_und_nichts_geschieht_von_selbst(abgelaufen, auth_client):
    for pfad in ("/", "/players", "/turniere"):
        assert "Bei einem Spieler ist die Löschfrist abgelaufen" in auth_client.get(pfad).get_data(as_text=True)
    assert "Löschfrist" not in auth_client.get("/anzeigetafel").get_data(as_text=True)
    seite = auth_client.get("/turniere/loeschfrist").get_data(as_text=True)
    assert "Bob Alpha2" in seite and "Carol" not in seite
    assert _person(abgelaufen["bob"])[0] == "Bob"


def test_erst_die_bestaetigung_loescht_und_nur_faellige(abgelaufen, auth_client):
    auth_client.post("/turniere/loeschfrist", data={"spieler": [abgelaufen["bob"], abgelaufen["carol"]]})
    assert _person(abgelaufen["bob"])[:2] == ("", "Alpha2") and _person(abgelaufen["carol"])[0] == "Carol"
    assert "Löschfrist abgelaufen" not in auth_client.get("/").get_data(as_text=True)


def test_wer_nicht_auf_der_bestaetigten_liste_stand_bleibt(abgelaufen, auth_client):
    auth_client.post("/turniere/loeschfrist", data={"spieler": [abgelaufen["carol"]]})
    assert _person(abgelaufen["bob"])[0] == "Bob"


def test_besucher_sehen_keinen_hinweis(abgelaufen, auth_client):
    auth_client.post("/logout")
    assert "Löschfrist" not in auth_client.get("/").get_data(as_text=True)


def test_datenschutzerklaerung_nennt_die_frist_des_programms(client):
    text = client.get("/datenschutz").get_data(as_text=True)
    assert "Nur Ihren Nachnamen" in text and "zu statistischen Zwecken länger" in text
    assert datenpflege.AUFBEWAHREN_JAHRE == 2 and "zwei Jahre nach Ihrer letzten Teilnahme" in text
    assert "automatisch gelöscht" not in text
    assert "Turniersaison" not in text
    assert "löschen Ihre Daten dann nach dem Turnier" in text


@pytest.mark.parametrize("ende, heute, faellig", [
    (date(2029, 8, 19), date(2029, 9, 2), False), (date(2029, 8, 19), date(2029, 9, 3), True), (None, date(2029, 9, 3), False)])
def test_loeschwunsch_im_laufenden_turnier_erst_zwei_wochen_danach(frueher, ende, heute, faellig):
    Player.query.update({"zuletzt_dabei": date(2029, 1, 1)})
    db.session.get(Player, frueher["anna"]).loeschwunsch = True
    setze_einstellung("tournament_end_date", ende.isoformat() if ende else "")
    db.session.commit()
    assert [p.id for p in datenpflege.abgelaufene(heute)] == [frueher["anna"]] * faellig


def test_loeschwunsch_erinnert_nach_dem_turnier_und_erlischt_mit_dem_loeschen(frueher, auth_client):
    Player.query.update({"zuletzt_dabei": date.today()})
    db.session.commit()
    daten = {"first_name": "Bob", "last_name": "Alpha2", "loeschwunsch_gefragt": "1"}
    auth_client.post(f"/players/edit/{frueher['bob']}", data={**daten, "loeschwunsch": "1"})
    assert "Bob Alpha2 (auf eigenen Wunsch)" in " ".join(
        auth_client.get("/turniere/loeschfrist").get_data(as_text=True).split()).replace(", TC Geheim", "")
    auth_client.post(f"/players/edit/{frueher['bob']}", data={"first_name": "Bob", "last_name": "Alpha2"})
    assert len(datenpflege.abgelaufene()) == 1
    auth_client.post("/turniere/loeschfrist", data={"spieler": [frueher["bob"]]})
    assert _person(frueher["bob"])[0] == "" and not db.session.get(Player, frueher["bob"]).loeschwunsch
