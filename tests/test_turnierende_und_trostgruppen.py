"""Turnierzeitraum als Grenze der Planung + Trostgruppen-Termine beim KO-Erzeugen."""
from datetime import datetime

import pytest

from tennis.anzeige import uebersicht
from tennis.planung import endrunde, spieltermine, vorgaben
from tennis.wertung import phasen
from tennis.extensions import db as _db
from tennis.models import Match, Setting, Team


def _setting(key, value):
    s = Setting.query.filter_by(key=key).first()
    if s:
        s.value = value
    else:
        _db.session.add(Setting(key=key, value=value))


@pytest.fixture()
def turnierzeitraum(app):
    """Ein einziger Turniertag mit engem Fenster — mehr als 2 Slots passen nicht."""
    with app.app_context():
        _setting("tournament_start_date", "2026-08-13")
        _setting("tournament_end_date", "2026-08-13")
        _setting("tournament_daily_start_time", "10:00")
        _setting("tournament_daily_end_time", "12:00")
        _setting("tournament_courts", "Platz 1")
        _setting("tournament_match_duration", "60")
        _db.session.commit()


def test_planung_endet_am_turnierende(app, tournament, turnierzeitraum):
    """Vorher liefen überzählige Spiele still in die Tage nach dem Turnier."""
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        for a, b in (("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")):
            _db.session.add(Match(round_no=1, division_id=div_id,
                                  team1_id=teams[a], team2_id=teams[b]))
        _db.session.commit()

        planned, unscheduled = spieltermine.plan_schedule_with_constraints(
            div_id, datetime(2026, 8, 13, 10, 0), 60, ["Platz 1"]
        )
        ende = vorgaben.get_tournament_ende()
        assert planned, "Was in den Turnierzeitraum passt, muss geplant werden"
        assert unscheduled, "Der Rest muss als unplanbar gemeldet werden"
        for _m, start, _c in planned:
            assert start.date() <= ende, f"{start} liegt nach dem Turnierende {ende}"


def test_ohne_turnierende_bleibt_die_planung_unbegrenzt(app, tournament):
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _setting("tournament_end_date", "")
        for a, b in (("A1", "A2"), ("A3", "A4")):
            _db.session.add(Match(round_no=1, division_id=div_id,
                                  team1_id=teams[a], team2_id=teams[b]))
        _db.session.commit()

        planned, unscheduled = spieltermine.plan_schedule_with_constraints(
            div_id, datetime(2026, 8, 13, 10, 0), 60, ["Platz 1"]
        )
        assert len(planned) == 2 and not unscheduled


def test_ko_reservierung_meldet_ueberlauf_statt_still_zu_verlaengern(app, tournament, turnierzeitraum):
    with app.app_context():
        with pytest.raises(ValueError, match="Turnierzeitraum"):
            endrunde.reserve_ko_slots(tournament["division_id"], datetime(2026, 8, 13, 10, 0),
                                   60, ["Platz 1"], pause_min=0, mit_platzierung=True)


def test_ko_erzeugen_terminiert_die_trostgruppen(app, auth_client, tournament):
    """Trostgruppen entstehen erst beim KO-Erzeugen und blieben ohne Termin."""
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _setting("tournament_start_date", "2026-08-13")
        _setting("tournament_end_date", "2026-08-20")
        _setting("tournament_daily_start_time", "09:00")
        _setting("tournament_daily_end_time", "20:00")
        _setting("tournament_courts", "Platz 1, Platz 2")
        _setting("tournament_match_duration", "60")
        for a, b in (("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")):
            m = Match(round_no=1, division_id=div_id, team1_id=teams[a], team2_id=teams[b],
                      start_time=datetime(2026, 8, 13, 10, 0), court="Platz 1")
            m.satz1score1, m.satz1score2 = 6, 1
            m.satz2score1, m.satz2score2 = 6, 2
            _db.session.add(m)
        _db.session.commit()

    rv = auth_client.post("/ko/generate")
    assert rv.status_code in (200, 302)

    with app.app_context():
        ohne_termin = Match.query.filter(
            Match.is_ko.is_(False), Match.division_id == div_id, Match.start_time.is_(None)
        ).all()
        assert not ohne_termin, (
            "Nach dem KO-Erzeugen darf kein Nicht-KO-Spiel ohne Termin bleiben: "
            f"{[m.round_label for m in ohne_termin]}"
        )


def test_plane_offene_gruppenspiele_laesst_bestehende_termine_in_ruhe(app, tournament):
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    fest = datetime(2026, 8, 13, 10, 0)
    with app.app_context():
        _setting("tournament_courts", "Platz 1, Platz 2")
        _setting("tournament_match_duration", "60")
        _setting("tournament_end_date", "2026-08-20")
        gesetzt = Match(round_no=1, division_id=div_id, team1_id=teams["A1"],
                        team2_id=teams["A2"], start_time=fest, court="Platz 1")
        offen = _trostspiel(div_id, teams["A3"], teams["A4"])
        # Gruppenspiele ohne Termin rückten früher mit auf die Endrundentage.
        gruppe = Match(round_no=2, division_id=div_id, team1_id=teams["B3"], team2_id=teams["B4"])
        _db.session.add_all([gesetzt, gruppe])
        _db.session.commit()
        gesetzt_id, offen_id, gruppe_id = gesetzt.id, offen.id, gruppe.id

        geplant, nicht_planbar = endrunde.plane_offene_gruppenspiele(div_id)
        _db.session.commit()

        assert geplant == 1 and nicht_planbar == []
        assert _db.session.get(Match, gruppe_id).start_time is None
        assert _db.session.get(Match, gesetzt_id).start_time == fest
        assert _db.session.get(Match, offen_id).start_time is not None


def _trostspiel(division_id, team1_id, team2_id, runde=1):
    m = Match(round_no=210 + runde, division_id=division_id, team1_id=team1_id,
              team2_id=team2_id, round_label=f"Trostgruppe 1, Runde {runde}")
    _db.session.add(m)
    return m


def test_gruppenphase_endet_am_konfigurierten_tag(app, tournament):
    """Überzählige Gruppenspiele rutschten still auf die Endrundentage."""
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _setting("tournament_start_date", "2026-08-13")
        _setting("tournament_end_date", "2026-08-20")
        _setting("tournament_daily_start_time", "10:00")
        _setting("tournament_daily_end_time", "12:00")   # nur 2 Slots je Tag
        _setting("tournament_group_phase_end", "2026-08-13")  # nur ein Gruppentag
        for a, b in (("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")):
            _db.session.add(Match(round_no=1, division_id=div_id,
                                  team1_id=teams[a], team2_id=teams[b]))
        _db.session.commit()

        planned, unscheduled = spieltermine.plan_schedule_with_constraints(
            div_id, datetime(2026, 8, 13, 10, 0), 60, ["Platz 1"]
        )
        assert unscheduled, "Was nicht in die Gruppenphase passt, muss gemeldet werden"
        for _m, start, _c in planned:
            assert start.date() <= vorgaben.get_gruppenphase_ende()


def test_trostrunden_liegen_nach_der_gruppenphase(app, tournament):
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _setting("tournament_start_date", "2026-08-13")
        _setting("tournament_end_date", "2026-08-20")
        _setting("tournament_daily_start_time", "10:00")
        _setting("tournament_daily_end_time", "18:00")
        _setting("tournament_group_phase_end", "2026-08-13")
        for a, b in (("A1", "A2"), ("A3", "A4")):
            _db.session.add(Match(round_no=1, division_id=div_id,
                                  team1_id=teams[a], team2_id=teams[b]))
        _trostspiel(div_id, teams["B1"], teams["B2"])
        _db.session.commit()

        planned, _ = spieltermine.plan_schedule_with_constraints(
            div_id, datetime(2026, 8, 13, 10, 0), 60, ["Platz 1", "Platz 2"]
        )
        nach_art = {("Trost" if phasen.ist_trostgruppe(m) else "Gruppe"): start
                    for m, start, _c in planned}
        assert nach_art["Trost"].date() > vorgaben.get_gruppenphase_ende(), (
            "Die Trostrunde darf nicht am Gruppenphasen-Tag liegen"
        )


def test_trostrunde_erscheint_nicht_als_gruppenspiel(app, tournament):
    """Im Ablaufplan stand "Gruppe A, Runde 211" statt "Trostgruppe 1, Runde 1"."""
    div_id = tournament["division_id"]
    teams = tournament["teams"]
    with app.app_context():
        _trostspiel(div_id, teams["A1"], teams["A2"]).start_time = datetime(2026, 8, 15, 10, 0)
        _db.session.commit()

        geplant, ohne = uebersicht.collect_schedule_entries()
        trost = [e for e in geplant + ohne if e["kind"] == "Trostrunde"]
        assert len(trost) == 1
        assert trost[0]["label"] == "Trostgruppe 1, Runde 1"
        assert "Runde 211" not in trost[0]["label"]
        assert not [e for e in geplant + ohne if e["kind"] == "Gruppe"]
