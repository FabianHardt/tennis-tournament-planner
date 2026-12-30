"""Tests für den Spielleiter-Ablaufplan: Datensammlung und PDF-Route."""
from datetime import datetime

import pytest

from tennis.anzeige import uebersicht
from tennis.planung import endrunde
from tennis.extensions import db as _db
from tennis.models import Division, KoSlot, Match, Player, SwissMatch, Team


def _team(division_id, name, nachname):
    p1 = Player(first_name="Anna", last_name=nachname, division_id=division_id)
    p2 = Player(first_name="Bert", last_name=nachname, division_id=division_id)
    _db.session.add_all([p1, p2])
    _db.session.flush()
    team = Team(name=name, division_id=division_id, player1_id=p1.id, player2_id=p2.id)
    _db.session.add(team)
    _db.session.flush()
    return team.id


@pytest.fixture()
def zweite_division(app, tournament):
    """Eine zweite Kategorie mit zwei Teams — für die Prüfung über Kategoriegrenzen hinweg."""
    with app.app_context():
        div = Division(name="Zweite", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        teams = (_team(div.id, "Zeta", "Zeta"), _team(div.id, "Yankee", "Yankee"))
        _db.session.commit()
        return {"division_id": div.id, "teams": teams}


def _match(division_id, team1_id, team2_id, start_time=None, court=None, is_ko=False):
    m = Match(
        round_no=1, division_id=division_id, team1_id=team1_id, team2_id=team2_id,
        start_time=start_time, court=court, is_ko=is_ko,
        round_label="Halbfinale" if is_ko else None,
    )
    _db.session.add(m)
    return m


def test_entries_are_ordered_chronologically_across_divisions(app, tournament, zweite_division):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               datetime(2026, 8, 13, 18, 0), "Platz 1")
        _match(zweite_division["division_id"], *zweite_division["teams"],
               start_time=datetime(2026, 8, 13, 16, 30), court="Platz 1")
        _db.session.commit()

        geplant, _ = uebersicht.collect_schedule_entries()
        assert [e["division"].name for e in geplant] == ["Zweite", "Test"]


def test_same_slot_is_ordered_by_court_number_not_alphabetically(app, tournament):
    with app.app_context():
        slot = datetime(2026, 8, 13, 16, 30)
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               slot, "Platz 10")
        _match(tournament["division_id"], tournament["teams"]["A3"], tournament["teams"]["A4"],
               slot, "Platz 9")
        _db.session.commit()

        geplant, _ = uebersicht.collect_schedule_entries()
        assert [e["court"] for e in geplant] == ["Platz 9", "Platz 10"]


def test_matches_without_time_go_to_the_appendix(app, tournament):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               datetime(2026, 8, 13, 16, 30), "Platz 1")
        _match(tournament["division_id"], tournament["teams"]["A3"], tournament["teams"]["A4"])
        _db.session.commit()

        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert len(geplant) == 1
        assert len(ohne_termin) == 1
        assert ohne_termin[0]["start_time"] is None


def test_kind_and_label_per_match_type(app, tournament):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               datetime(2026, 8, 13, 16, 30), "Platz 1")
        _match(tournament["division_id"], tournament["teams"]["A3"], tournament["teams"]["A4"],
               datetime(2026, 8, 13, 17, 45), "Platz 1", is_ko=True)
        _db.session.add(SwissMatch(
            round_no=3, division_id=tournament["division_id"],
            team1_id=tournament["teams"]["B1"], team2_id=tournament["teams"]["B2"],
            start_time=datetime(2026, 8, 13, 19, 0), court="Platz 1",
        ))
        _db.session.commit()

        geplant, _ = uebersicht.collect_schedule_entries()
        nach_art = {e["kind"]: e["label"] for e in geplant}
        assert nach_art["Gruppe"] == "Gruppe A, Runde 1"
        assert nach_art["KO"] == "Halbfinale"
        assert nach_art["Schweizer System"] == "Runde 3"


def test_swiss_bye_wird_nicht_aufgefuehrt(app, tournament):
    """Freilose standen früher als "Freilos" im Plan – sie werden aber nie gespielt."""
    with app.app_context():
        _db.session.add(SwissMatch(
            round_no=1, division_id=tournament["division_id"],
            team1_id=tournament["teams"]["A1"], team2_id=None,
            start_time=datetime(2026, 8, 13, 16, 30),
        ))
        _db.session.commit()

        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert not [e for e in geplant + ohne_termin if e["kind"] == "Schweizer System"]


def test_reserved_ko_slots_appear_chronologically_between_matches(app, tournament):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               datetime(2026, 8, 13, 16, 30), "Platz 1")
        _match(tournament["division_id"], tournament["teams"]["A3"], tournament["teams"]["A4"],
               datetime(2026, 8, 15, 12, 0), "Platz 1")
        _db.session.add(KoSlot(
            division_id=tournament["division_id"], round_no=101, label="Halbfinale 1",
            start_time=datetime(2026, 8, 15, 10, 0), court="Platz 1",
            team1_hint="1. Gruppe A", team2_hint="2. Gruppe B",
        ))
        _db.session.commit()

        geplant, _ = uebersicht.collect_schedule_entries()
        assert [e["kind"] for e in geplant] == ["Gruppe", "KO-Platzhalter", "Gruppe"]
        platzhalter = geplant[1]
        assert platzhalter["match"] is None
        assert (platzhalter["team1"], platzhalter["team2"]) == ("1. Gruppe A", "2. Gruppe B")


def test_appendix_orders_ko_matches_by_round(app, tournament):
    with app.app_context():
        finale = _match(tournament["division_id"], tournament["teams"]["A1"],
                        tournament["teams"]["A2"], is_ko=True)
        finale.round_no, finale.round_label = 102, "Finale"
        hf = _match(tournament["division_id"], tournament["teams"]["A3"],
                    tournament["teams"]["A4"], is_ko=True)
        hf.round_no, hf.round_label = 101, "Halbfinale 1"
        _db.session.commit()

        _, ohne_termin = uebersicht.collect_schedule_entries()
        assert [e["label"] for e in ohne_termin] == ["Halbfinale 1", "Finale"]


def test_pdf_route_renders_placeholders(auth_client, app, tournament):
    with app.app_context():
        _db.session.add(KoSlot(
            division_id=tournament["division_id"], round_no=102, label="Finale",
            start_time=datetime(2026, 8, 16, 15, 0), court="Platz 1",
            team1_hint="Sieger Halbfinale 1", team2_hint="Sieger Halbfinale 2",
        ))
        _db.session.commit()

    rv = auth_client.get("/spielleiterplan/pdf")
    assert rv.status_code == 200
    assert rv.data.startswith(b"%PDF")


def test_pdf_route_returns_a_pdf(auth_client, app, tournament):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               datetime(2026, 8, 13, 16, 30), "Platz 1")
        _db.session.commit()

    rv = auth_client.get("/spielleiterplan/pdf")
    assert rv.status_code == 200
    assert rv.mimetype == "application/pdf"
    assert rv.data.startswith(b"%PDF")
    assert len(rv.data) > 1000


def test_pdf_route_works_without_any_matches(auth_client, tournament):
    rv = auth_client.get("/spielleiterplan/pdf")
    assert rv.status_code == 200
    assert rv.data.startswith(b"%PDF")


def _seiten(pdf_bytes):
    return pdf_bytes.count(b"/Type /Page") - pdf_bytes.count(b"/Type /Pages")


def test_ko_phase_beginnt_auf_neuer_seite(app, auth_client, tournament):
    """Regression: reservierte KO-Termine haben kind "KO-Platzhalter", nicht "KO".

    Der Seitenumbruch prüfte nur auf "KO" und griff deshalb bei einem Turnier, dessen
    KO-Paarungen noch offen sind, nie.
    """
    teams = tournament["teams"]
    div_id = tournament["division_id"]

    with app.app_context():
        _match(div_id, teams["A1"], teams["A2"], datetime(2026, 8, 13, 10, 0), "Platz 1")
        _db.session.commit()

    nur_gruppen = auth_client.get("/spielleiterplan/pdf")
    assert nur_gruppen.status_code == 200
    seiten_ohne_ko = _seiten(nur_gruppen.data)

    with app.app_context():
        _db.session.add(KoSlot(division_id=div_id, round_no=101, label="Halbfinale 1",
                               start_time=datetime(2026, 8, 14, 10, 0), court="Platz 1",
                               team1_hint="1. Gruppe A", team2_hint="2. Gruppe B"))
        _db.session.commit()

    mit_ko = auth_client.get("/spielleiterplan/pdf")
    assert mit_ko.status_code == 200
    assert _seiten(mit_ko.data) > seiten_ohne_ko, (
        "Der KO-Platzhalter muss einen Seitenumbruch auslösen"
    )


def test_ablaufplan_ohne_spiele_rendert(app, auth_client, tournament):
    rv = auth_client.get("/spielleiterplan/pdf")
    assert rv.status_code == 200
    assert rv.data.startswith(b"%PDF")


def _swiss(division_id, team1_id, team2_id=None):
    m = SwissMatch(round_no=1, division_id=division_id, team1_id=team1_id, team2_id=team2_id)
    _db.session.add(m)
    return m


def _flag(key, value):
    from tennis.models import Setting
    s = Setting.query.filter_by(key=key).first()
    if s:
        s.value = value
    else:
        _db.session.add(Setting(key=key, value=value))


def test_abgeschalteter_modus_taucht_nicht_im_ablaufplan_auf(app, tournament):
    """Altbestand eines deaktivierten Modus stand unter "Noch ohne Termin"."""
    teams = tournament["teams"]
    with app.app_context():
        _swiss(tournament["division_id"], teams["A1"], teams["A2"])
        _flag("swiss_enabled", "false")
        _db.session.commit()

        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert not any(e["kind"] == "Schweizer System" for e in geplant + ohne_termin)

        _flag("swiss_enabled", "true")
        _db.session.commit()
        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert any(e["kind"] == "Schweizer System" for e in geplant + ohne_termin)


def test_freizeitmodus_aus_bedeutet_keine_freizeit_eintraege(app, tournament):
    from tennis.models import FreizeitMatch
    with app.app_context():
        spieler = Player.query.limit(4).all()
        _db.session.add(FreizeitMatch(
            round_no=1, division_id=tournament["division_id"],
            team1_player1_id=spieler[0].id, team1_player2_id=spieler[1].id,
            team2_player1_id=spieler[2].id, team2_player2_id=spieler[3].id,
        ))
        _flag("freizeit_enabled", "false")
        _db.session.commit()

        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert not any(e["kind"] == "Freizeit" for e in geplant + ohne_termin)


def test_ko_erzeugen_uebernimmt_reservierte_termine(app, auth_client, tournament):
    """Reservierung + erzeugte KO-Spiele ergaben zwei Eintraege fuer dasselbe Spiel.

    Der Platzhalter trug den Termin, das echte Spiel stand ohne Termin im Anhang.
    ko_generate adoptiert die Slots jetzt sofort.
    """
    div_id = tournament["division_id"]
    with app.app_context():
        # Gruppenspiele mit Ergebnis, damit die Tabelle eine KO-Auslosung hergibt.
        teams = tournament["teams"]
        for a, b in (("A1", "A2"), ("A3", "A4"), ("B1", "B2"), ("B3", "B4")):
            m = _match(div_id, teams[a], teams[b], datetime(2026, 8, 13, 10, 0), "Platz 1")
            m.satz1score1, m.satz1score2 = 6, 1
            m.satz2score1, m.satz2score2 = 6, 2
        _db.session.commit()

        endrunde.reserve_ko_slots(div_id, datetime(2026, 8, 15, 10, 0), 60,
                               ["Platz 1", "Platz 2"], pause_min=0)
        _db.session.commit()
        slots_vorher = KoSlot.query.filter_by(division_id=div_id).count()
        assert slots_vorher > 0

    rv = auth_client.post("/ko/generate")
    assert rv.status_code in (200, 302)

    with app.app_context():
        erste_runde = Match.query.filter(
            Match.is_ko.is_(True), Match.division_id == div_id,
            Match.round_label.like("Halbfinale%"),
        ).all()
        assert erste_runde, "Es müssen KO-Spiele der ersten Runde entstanden sein"
        assert all(m.start_time is not None for m in erste_runde), (
            "Jedes erzeugte KO-Spiel muss seinen reservierten Termin übernommen haben"
        )

        # Kein Slot darf zu einem existierenden Spiel doppelt bestehen bleiben.
        labels_matches = {m.round_label for m in erste_runde}
        labels_slots = {s.label for s in KoSlot.query.filter_by(division_id=div_id).all()}
        assert not (labels_matches & labels_slots), (
            f"Slot und Spiel gleichzeitig vorhanden: {labels_matches & labels_slots}"
        )

        geplant, ohne_termin = uebersicht.collect_schedule_entries()
        assert not [e for e in ohne_termin if e["kind"] in ("KO", "KO-Platzhalter")]
