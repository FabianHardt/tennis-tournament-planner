"""Endplatzierungen je Kategorie – die Vorlage für die Siegerehrung.

Die Plätze stehen an drei verschiedenen Stellen im Datenmodell (KO-Entscheidungsspiele,
Finale der Platzierungsrunde, Tabelle der Trostgruppe). `endstand.endplatzierungen` führt
sie zu einer Liste zusammen.
"""
from datetime import datetime

import pytest

from tennis.anzeige import texte
from tennis.wertung import endstand
from tennis.extensions import db as _db
from tennis.models import Division, Match


def _match(div_id, teams, round_no, label, t1, t2, sieger=None, is_ko=True):
    """Ein Entscheidungsspiel; `sieger` = "t1"/"t2" trägt ein passendes Ergebnis ein."""
    m = Match(round_no=round_no, division_id=div_id, is_ko=is_ko, round_label=label,
              team1_id=teams[t1], team2_id=teams[t2],
              start_time=datetime(2026, 9, 13, 10, 0), court="1")
    if sieger == "t1":
        m.satz1score1, m.satz1score2 = 6, 3
        m.satz2score1, m.satz2score2 = 6, 4
    elif sieger == "t2":
        m.satz1score1, m.satz1score2 = 3, 6
        m.satz2score1, m.satz2score2 = 4, 6
    _db.session.add(m)
    return m


def _liste(app, division_id):
    with app.app_context():
        division = _db.session.get(Division, division_id)
        return endstand.endplatzierungen(division)


def test_finale_ergibt_platz_eins_und_zwei(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 102, "Finale", "A1", "B1", sieger="t2")
        _db.session.commit()

    liste = _liste(app, tournament["division_id"])
    assert [(e.platz, e.team) for e in liste] == [(1, "Echo"), (2, "Alpha")]
    assert liste[0].entschieden_durch == "Finale"
    assert liste[0].ergebnis == "6:3 / 6:4", "Das Ergebnis steht aus Sicht des Siegers"
    assert liste[1].ergebnis == "3:6 / 4:6", (
        "Der Zweite hat nicht 6:3 gewonnen – jede Zeile zeigt ihr eigenes Ergebnis")


def test_spiel_um_platz_n_ergibt_n_und_n_plus_eins(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 103, "Spiel um Platz 3", "A2", "B2", sieger="t1")
        _match(div_id, teams, 105, "Spiel um Platz 7", "A3", "B3", sieger="t2")
        _db.session.commit()

    assert [(e.platz, e.team) for e in _liste(app, tournament["division_id"])] == [
        (3, "Bravo"), (4, "Foxtrot"), (7, "Golf"), (8, "Charlie")]


def test_platzierungsfinale_haengt_am_umfang_des_ko_feldes(app, tournament):
    """Vier Teams im KO -> die Platzierungsrunde macht Platz 5 aus."""
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 101, "Halbfinale 1", "A1", "A2", sieger="t1")
        _match(div_id, teams, 101, "Halbfinale 2", "B1", "B2", sieger="t1")
        _match(div_id, teams, 202, "Platzierung Finale", "A3", "B3",
               sieger="t1", is_ko=False)
        _db.session.commit()

    liste = _liste(app, tournament["division_id"])
    assert (5, "Charlie") in [(e.platz, e.team) for e in liste]
    assert (6, "Golf") in [(e.platz, e.team) for e in liste]
    # Die interne Bezeichnung "Platzierung Finale" gehört nicht auf den Ehrungszettel.
    fuenfter = next(e for e in liste if e.platz == 5)
    assert fuenfter.entschieden_durch == "Spiel um Platz 5"


def test_offene_entscheidung_wird_uebersprungen_statt_geraten(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 102, "Finale", "A1", "B1")  # ohne Ergebnis
        _match(div_id, teams, 103, "Spiel um Platz 3", "A2", "B2", sieger="t1")
        _db.session.commit()

    plaetze = [e.platz for e in _liste(app, tournament["division_id"])]
    assert 1 not in plaetze and 2 not in plaetze, "Vor dem Finale gibt es keinen Sieger"
    assert plaetze == [3, 4]


def test_trostgruppe_wird_nach_tabelle_hinter_dem_ko_feld_eingeordnet(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        # Vier Teams im KO -> Trostrunde beginnt bei Platz 5.
        _match(div_id, teams, 101, "Halbfinale 1", "A1", "A2", sieger="t1")
        _match(div_id, teams, 101, "Halbfinale 2", "B1", "B2", sieger="t1")
        # Trostgruppe: A3 gewinnt beide, B3 gewinnt eins, A4 keins.
        _match(div_id, teams, 211, "Trostgruppe 1, Runde 1", "A3", "B3",
               sieger="t1", is_ko=False)
        _match(div_id, teams, 212, "Trostgruppe 1, Runde 2", "A3", "A4",
               sieger="t1", is_ko=False)
        _match(div_id, teams, 213, "Trostgruppe 1, Runde 3", "B3", "A4",
               sieger="t1", is_ko=False)
        _db.session.commit()

    liste = [(e.platz, e.team) for e in _liste(app, tournament["division_id"])]
    assert (5, "Charlie") in liste, "Sieger der Trostrunde steht direkt hinter dem KO-Feld"
    assert (6, "Golf") in liste
    assert (7, "Delta") in liste


def test_unfertige_trostrunde_ist_als_vorlaeufig_markiert(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 101, "Halbfinale 1", "A1", "A2", sieger="t1")
        _match(div_id, teams, 101, "Halbfinale 2", "B1", "B2", sieger="t1")
        _match(div_id, teams, 211, "Trostgruppe 1, Runde 1", "A3", "B3",
               sieger="t1", is_ko=False)
        _match(div_id, teams, 212, "Trostgruppe 1, Runde 2", "A3", "A4", is_ko=False)
        _db.session.commit()

    trost = [e for e in _liste(app, tournament["division_id"]) if e.platz >= 5]
    assert trost, "Auch der Zwischenstand gehört in die Liste"
    assert all(e.vorlaeufig for e in trost), "Solange eine Partie fehlt, ist der Rang offen"


def test_entschiedene_ko_plaetze_sind_nicht_vorlaeufig(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 102, "Finale", "A1", "B1", sieger="t1")
        _db.session.commit()

    assert not any(e.vorlaeufig for e in _liste(app, tournament["division_id"]))


def test_seite_zeigt_die_kategorien_getrennt(app, auth_client, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _match(div_id, teams, 102, "Finale", "A1", "B1", sieger="t1")
        _db.session.commit()

    rv = auth_client.get("/export/siegerehrung")
    assert rv.status_code == 200
    html = rv.data.decode("utf-8")
    assert "Siegerehrung" in html
    assert "Test" in html, "Die Kategorie muss als Überschrift erscheinen"
    assert "Alpha" in html and "Finale" in html


# Der Zugriffsschutz (anonym / Nicht-Admin) wird zentral in test_export_zugriff.py
# geprüft – die Route steht dort in EXPORT_SEITEN.


def test_kategorie_ohne_entscheidung_bleibt_leer_statt_zu_raten(app, auth_client, tournament):
    rv = auth_client.get("/export/siegerehrung")
    assert rv.status_code == 200
    assert "Noch keine Entscheidung gefallen" in rv.data.decode("utf-8")


def test_aufgabe_steht_als_grund_statt_einer_leeren_spalte(app, tournament):
    """Bei Aufgabe gibt es keine Sätze – die Spalte darf trotzdem nicht leer bleiben."""
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        m = _match(div_id, teams, 103, "Spiel um Platz 3", "A1", "B1")
        m.result_type = "retirement_team1"
        _db.session.commit()

    liste = _liste(app, tournament["division_id"])
    assert [(e.platz, e.team) for e in liste] == [(3, "Alpha"), (4, "Echo")]
    assert liste[0].ergebnis == "Aufgabe"


def test_walkover_wird_als_solcher_benannt(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        m = _match(div_id, teams, 102, "Finale", "A1", "B1")
        m.result_type = "walkover_team2"
        _db.session.commit()

    assert _liste(app, tournament["division_id"])[0].ergebnis == "kampflos"


def test_vor_der_aufgabe_gespielte_saetze_bleiben_sichtbar(app, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        m = _match(div_id, teams, 102, "Finale", "A1", "B1", sieger="t1")
        m.result_type = "retirement_team1"
        _db.session.commit()

    liste = _liste(app, tournament["division_id"])
    assert liste[0].ergebnis == "6:3 / 6:4 (Aufgabe)"
    assert liste[1].ergebnis == "3:6 / 4:6 (Aufgabe)", (
        "Auch bei Aufgabe gehört der Satzstand in der zweiten Zeile gedreht")


def test_aufgabe_ohne_saetze_steht_in_beiden_zeilen_gleich(app, tournament):
    """Ohne gespielte Sätze gibt es nichts zu drehen – der Grund bleibt der Grund."""
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        m = _match(div_id, teams, 102, "Finale", "A1", "B1")
        m.result_type = "retirement_team2"
        _db.session.commit()

    liste = _liste(app, tournament["division_id"])
    assert [e.ergebnis for e in liste[:2]] == ["Aufgabe", "Aufgabe"]


def _verein_setzen(teams, key, *vereine):
    """Den Spielern eines Teams Vereine zuweisen (None = kein Verein hinterlegt)."""
    from tennis.models import Team
    team = _db.session.get(Team, teams[key])
    for spieler, verein in zip((team.player1, team.player2, team.player3), vereine):
        if spieler is not None:
            spieler.club_name = verein
    _db.session.commit()
    return team


def test_gleicher_verein_steht_einmal_hinter_dem_team(app, tournament):
    with app.app_context():
        division = _db.session.get(Division, tournament["division_id"])
        team = _verein_setzen(tournament["teams"], "A1", "TC Wiehltal", "TC Wiehltal")
        assert texte.team_mit_verein(team, division) == "Alpha (TC Wiehltal)"


def test_verschiedene_vereine_stehen_hinter_jedem_namen(app, tournament):
    with app.app_context():
        division = _db.session.get(Division, tournament["division_id"])
        team = _verein_setzen(tournament["teams"], "A1", "TC Wiehltal", "TC Lindlar")
        assert texte.team_mit_verein(team, division) == \
            "Anna Alpha1 (TC Wiehltal) & Bob Alpha2 (TC Lindlar)"


def test_fehlender_verein_laesst_den_namen_allein_stehen(app, tournament):
    """94 von 100 Datensätzen haben einen Verein – die übrigen dürfen nicht stören."""
    with app.app_context():
        division = _db.session.get(Division, tournament["division_id"])
        team = _verein_setzen(tournament["teams"], "A1", "TC Wiehltal", None)
        assert texte.team_mit_verein(team, division) == \
            "Anna Alpha1 (TC Wiehltal) & Bob Alpha2"

        ohne = _verein_setzen(tournament["teams"], "A2", None, None)
        assert texte.team_mit_verein(ohne, division) == "Bravo"


def test_siegerliste_zeigt_den_verein(app, auth_client, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _verein_setzen(teams, "A1", "TC Wiehltal", "TC Wiehltal")
        _match(div_id, teams, 102, "Finale", "A1", "B1", sieger="t1")
        _db.session.commit()

    assert "TC Wiehltal" in auth_client.get("/export/siegerehrung").data.decode("utf-8")
