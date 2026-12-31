"""Ruhmeshalle: Podest aller Archive, nur Nachnamen und nur für die Turnierleitung."""
from datetime import datetime

import pytest
from flask import g

from tennis import datenpflege, turniere
from tennis.einstellungen import setze_einstellung, turniername
from tennis.extensions import db
from tennis.models import Division, Match, Player, Setting, Team, Turnier
from tennis.wertung.ruhmeshalle import eingeschaltet, jahrgaenge


@pytest.fixture(autouse=True)
def _eingeschaltet(tournament):
    setze_einstellung("ruhmeshalle_enabled", "true")
    db.session.commit()


def _archiv(name, jahr, namen=("Adler", "Biber", "Dachs", "Elster"), runden=((102, "Finale", 0, 1),)):
    """Ein altes Turnier mit Zweierteams; ihre Vornamen beginnen alle mit „Vorname“."""
    turnier = Turnier(archiviert_am=datetime(jahr, 12, 1))
    db.session.add(turnier)
    db.session.flush()
    division = Division(turnier_id=turnier.id, name="Mixed", scoring_format="best_of_3")
    db.session.add_all([division, Setting(turnier_id=turnier.id, key="tournament_name", value=name),
                        Setting(turnier_id=turnier.id, key="tournament_start_date", value=f"{jahr}-09-10"),
                        Setting(turnier_id=turnier.id, key="tournament_end_date", value=f"{jahr}-09-13")])
    db.session.flush()
    teams = []
    for n in namen:
        paar = [Player(first_name=f"Vorname{n}{i}", last_name=f"{n}{i}") for i in (1, 2)]
        db.session.add_all(paar)
        db.session.flush()
        teams.append(Team(name=f"Vorname{n}", division_id=division.id, player1_id=paar[0].id, player2_id=paar[1].id))
    db.session.add_all(teams)
    db.session.flush()
    for runde, label, a, b in runden:
        db.session.add(Match(round_no=runde, round_label=label, is_ko=runde < 200, division_id=division.id,
                             team1_id=teams[a].id, team2_id=teams[b].id,
                             satz1score1=6, satz1score2=1, satz2score1=6, satz2score2=2))
    db.session.commit()
    return turnier


def test_neuestes_turnier_zuerst_und_nur_das_podest(auth_client, tournament):
    runden = ((102, "Finale", 1, 0), (103, "Spiel um Platz 3", 2, 3))
    _archiv("Cup alt", 2024)
    _archiv("Cup neu", 2025, runden=runden)
    neu, alt = jahrgaenge()
    assert (neu.turnier, neu.jahr, alt.turnier, alt.jahr) == ("Cup neu", 2025, "Cup alt", 2024)
    assert neu.kategorien == [("Mixed", [(1, "Biber1 / Biber2"), (2, "Adler1 / Adler2"), (3, "Dachs1 / Dachs2")])]
    assert alt.kategorien == [("Mixed", [(1, "Adler1 / Adler2"), (2, "Biber1 / Biber2")])]


def test_seite_zeigt_keine_vornamen(auth_client, tournament):
    _archiv("Cup alt", 2024)
    html = auth_client.get("/ruhmeshalle").get_data(as_text=True)
    assert "Cup alt (2024)" in html and "Adler1 / Adler2" in html
    assert "Vorname" not in html


def test_laufendes_turnier_fehlt(auth_client, tournament):
    db.session.add(Match(round_no=102, round_label="Finale", is_ko=True, division_id=tournament["division_id"],
                         team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["B1"],
                         satz1score1=6, satz1score2=1, satz2score1=6, satz2score2=2))
    db.session.commit()
    html = auth_client.get("/ruhmeshalle").get_data(as_text=True)
    assert "Alpha1" not in html and "Noch gibt es keine früheren Turniere" in html


def test_vorlaeufige_plaetze_fehlen(auth_client, tournament, monkeypatch):
    from tennis.wertung import endstand
    _archiv("Cup alt", 2024)
    echt = endstand.endplatzierungen
    monkeypatch.setattr(endstand, "endplatzierungen",
                        lambda d: [e._replace(vorlaeufig=e.platz == 2) for e in echt(d)])
    assert jahrgaenge()[0].kategorien == [("Mixed", [(1, "Adler1 / Adler2")])]


def test_turnier_ohne_endrunde(auth_client, tournament):
    _archiv("Cup alt", 2024, runden=())
    assert "keine Endplatzierungen" in auth_client.get("/ruhmeshalle").get_data(as_text=True)


def test_auf_wunsch_entfernte_erscheinen_ohne_namen(auth_client, tournament):
    _archiv("Cup alt", 2024)
    spieler = Player.query.filter_by(last_name="Adler1").one()
    auth_client.post(f"/players/{spieler.id}/daten-entfernen")
    auth_client.get("/players")  # zeigt die Meldung an, die den Namen noch einmal nennt
    html = auth_client.get("/ruhmeshalle").get_data(as_text=True)
    assert "Adler1" not in html and f"{datenpflege.ENTFERNT} / Adler2" in html


def test_ansicht_bleibt_unveraendert(app, auth_client, tournament):
    """Auch wer gerade ein Archiv ansieht, sieht alle Jahre und danach weiter dieses Archiv."""
    alt = _archiv("Cup alt", 2024)
    _archiv("Cup neu", 2025)
    auth_client.post(f"/turniere/{alt.id}/ansehen")
    html = auth_client.get("/ruhmeshalle").get_data(as_text=True)
    assert html.index("Cup neu") < html.index("Cup alt (2024)")
    assert "Archiv: Cup alt" in html
    auth_client.post("/turniere/aktuell")


def test_block_stellt_die_ansicht_auch_nach_einem_fehler_wieder_her(app, tournament):
    archiv = _archiv("Cup alt", 2024)
    vorher = turniername()
    with pytest.raises(turniere.Schreibgeschuetzt):
        with turniere.angesehen(archiv.id):
            assert turniername() == "Cup alt"
            db.session.add(Division(name="Neu"))
            db.session.flush()
    db.session.rollback()
    assert g.get("archiv") is None and turniername() == vorher


def _tafelfolien(client, runden=12):
    seiten = [client.get(f"/anzeigetafel?rund={r}").get_data(as_text=True) for r in range(runden)]
    return [s.split('data-slide-type="ruhmeshalle"')[1].split("</section>")[0]
            for s in seiten if 'data-slide-type="ruhmeshalle"' in s]


def test_anzeigetafel_zeigt_nacheinander_jedes_jahr(auth_client, tournament):
    _archiv("Cup alt", 2024)
    _archiv("Cup 2025", 2025)
    folien = _tafelfolien(auth_client)
    assert "Cup 2025</span>" in folien[0] and "Cup alt (2024)" in folien[1]
    assert "Adler1 / Adler2" in folien[0]
    assert not any("Vorname" in f for f in folien)


def test_anzeigetafel_am_finaltag_ohne_ruhmeshalle(auth_client, tournament, mittag):
    _archiv("Cup alt", 2024)
    db.session.add(Match(round_no=102, round_label="Finale", is_ko=True, division_id=tournament["division_id"],
                         team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["B1"], start_time=mittag,
                         satz1score1=6, satz1score2=1, satz2score1=6, satz2score2=2))
    db.session.commit()
    assert _tafelfolien(auth_client, 4) == []


def test_anzeigetafel_ohne_frueheres_turnier(auth_client, tournament):
    assert _tafelfolien(auth_client, 4) == []


def test_ausgeschaltet_erscheint_sie_nirgends(auth_client, tournament):
    alt = _archiv("Cup alt", 2024)
    satz = "können mit Nachnamen auf der Anzeigetafel im Verein stehen"
    assert satz in auth_client.get("/datenschutz").get_data(as_text=True)
    auth_client.post("/config", data={"tournament_name": "Test"})
    assert _tafelfolien(auth_client, 6) == []
    assert satz not in auth_client.get("/datenschutz").get_data(as_text=True)
    assert 'href="/ruhmeshalle"' not in auth_client.get("/").get_data(as_text=True)
    antwort = auth_client.get("/ruhmeshalle", follow_redirects=True).get_data(as_text=True)
    assert "Die Ruhmeshalle ist in der Konfiguration abgeschaltet." in antwort and "Adler1" not in antwort
    auth_client.post("/config", data={"tournament_name": "Test", "ruhmeshalle_enabled": "on"})
    auth_client.post(f"/turniere/{alt.id}/ansehen")
    assert 'href="/ruhmeshalle"' in auth_client.get("/").get_data(as_text=True), "Der Schalter des Archivs zählt nicht"
    assert "Adler1" in auth_client.get("/ruhmeshalle").get_data(as_text=True)


def test_ist_zunaechst_aus(app, tournament):
    Setting.query.filter_by(key="ruhmeshalle_enabled").delete()
    assert not eingeschaltet()


def test_ohne_anmeldung_gesperrt(auth_client, tournament):
    _archiv("Cup alt", 2024)
    auth_client.post("/logout")
    antwort = auth_client.get("/ruhmeshalle")
    assert antwort.status_code == 302 and "/login" in antwort.location
    tafel = auth_client.get("/anzeigetafel")
    assert tafel.status_code == 302 and "/login" in tafel.location
    assert "Ruhmeshalle" not in auth_client.get("/").get_data(as_text=True)
