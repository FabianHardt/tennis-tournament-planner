"""Kategorieübergreifende KO-Terminplanung.

Ziel des Features: zu jeder Uhrzeit stehen unterschiedliche Kategorien auf den Plätzen,
und die Runden laufen über alle Kategorien im Gleichschritt (erst alle Viertelfinals,
dann alle Halbfinals).
"""
from datetime import datetime

import pytest

from tennis.planung import endrunde
from tennis.extensions import db as _db
from tennis.models import Division, Group, KoSlot, Match, Player, Setting, Team
from tennis.routes.ko import KO_ROUND_NO


def _kategorie(name, n_gruppen, teams_je_gruppe=2):
    div = Division(name=name, scoring_format="best_of_3", ko_per_group=2)
    _db.session.add(div)
    _db.session.flush()
    for g in range(n_gruppen):
        gruppe = Group(name=f"{name} Gruppe {chr(65 + g)}", division_id=div.id)
        _db.session.add(gruppe)
        _db.session.flush()
        for t in range(teams_je_gruppe):
            p1 = Player(first_name=f"{name}{g}{t}a", last_name="X", division_id=div.id)
            p2 = Player(first_name=f"{name}{g}{t}b", last_name="X", division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            _db.session.add(Team(name=f"{name}-{g}-{t}", division_id=div.id,
                                 group_id=gruppe.id, player1_id=p1.id, player2_id=p2.id))
    _db.session.flush()
    return div.id


@pytest.fixture()
def zwei_kategorien(app):
    """Zwei Kategorien mit unterschiedlich großem Tableau.

    "Klein" hat 2 Gruppen und startet damit im Halbfinale, "Gross" hat 4 Gruppen und
    startet im Viertelfinale – der Fall, für den die Wellen-Synchronisation zählt.
    """
    with app.app_context():
        klein = _kategorie("Klein", n_gruppen=2)
        gross = _kategorie("Gross", n_gruppen=4)
        _db.session.commit()
        yield {"klein": klein, "gross": gross}


def _slots_nach_zeit(app):
    with app.app_context():
        slots = KoSlot.query.order_by(KoSlot.start_time, KoSlot.court).all()
        nach_zeit = {}
        for s in slots:
            nach_zeit.setdefault(s.start_time, []).append((s.division_id, s.round_no, s.court))
        return nach_zeit


def test_reservierung_mischt_die_kategorien_je_zeitfenster(app, zwei_kategorien):
    with app.app_context():
        slots, uebersprungen = endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2", "Platz 3"], pause_min=0
        )
        _db.session.commit()

    assert slots and not uebersprungen
    nach_zeit = _slots_nach_zeit(app)

    gemischt = [z for z, eintraege in nach_zeit.items()
                if len({did for did, _rn, _c in eintraege}) > 1]
    assert gemischt, (
        "In keinem Zeitfenster stehen zwei Kategorien gleichzeitig auf den Plätzen: "
        f"{ {str(z): e for z, e in nach_zeit.items()} }"
    )


def test_reservierung_haelt_die_runden_im_gleichschritt(app, zwei_kategorien):
    """Alle Viertelfinals liegen vor allen Halbfinals – auch kategorieübergreifend."""
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2", "Platz 3"], pause_min=0
        )
        _db.session.commit()

        def zeiten(round_no):
            return [s.start_time for s in KoSlot.query.filter_by(round_no=round_no).all()]

        viertelfinale = zeiten(KO_ROUND_NO["Viertelfinale"])
        halbfinale = zeiten(KO_ROUND_NO["Halbfinale"])
        finale = zeiten(KO_ROUND_NO["Finale"])

        assert viertelfinale and halbfinale and finale
        assert max(viertelfinale) < min(halbfinale)
        assert max(halbfinale) < min(finale)


def test_reservierung_belegt_keinen_platz_doppelt(app, zwei_kategorien):
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2"], pause_min=0
        )
        _db.session.commit()

    for zeit, eintraege in _slots_nach_zeit(app).items():
        plaetze = [court for _did, _rn, court in eintraege]
        assert len(plaetze) == len(set(plaetze)), f"Platz doppelt belegt um {zeit}: {plaetze}"


def test_einzellauf_beruehrt_andere_kategorien_nicht(app, zwei_kategorien):
    """Die Einzel-Reservierung ersetzt nur die Slots ihrer eigenen Kategorie."""
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2"], pause_min=0
        )
        _db.session.commit()
        vorher_gross = KoSlot.query.filter_by(division_id=zwei_kategorien["gross"]).count()

        endrunde.reserve_ko_slots(zwei_kategorien["klein"], datetime(2026, 8, 15, 9, 0),
                               60, ["Platz 1"], pause_min=0)
        _db.session.commit()

        assert KoSlot.query.filter_by(division_id=zwei_kategorien["gross"]).count() == vorher_gross


def test_ablaufplan_reserviert_nur_wenn_nichts_feststeht(app, zwei_kategorien):
    with app.app_context():
        _db.session.add(Setting(key="tournament_courts", value="Platz 1, Platz 2"))
        _db.session.commit()

        angelegt = endrunde.reserviere_ko_termine_falls_noetig()
        _db.session.commit()
        assert angelegt > 0

        # Zweiter Aufruf darf die bestehenden Reservierungen nicht ersetzen.
        vorher = {(s.label, s.start_time, s.court) for s in KoSlot.query.all()}
        assert endrunde.reserviere_ko_termine_falls_noetig() == 0
        assert {(s.label, s.start_time, s.court) for s in KoSlot.query.all()} == vorher


def test_ablaufplan_reserviert_nicht_ohne_konfigurierte_plaetze(app, zwei_kategorien):
    with app.app_context():
        assert endrunde.reserviere_ko_termine_falls_noetig() == 0
        assert KoSlot.query.count() == 0


def test_plan_all_ko_synchronisiert_die_runden(app, zwei_kategorien):
    """Auch der Lauf über existierende KO-Spiele hält die Runden im Gleichschritt."""
    with app.app_context():
        teams = {}
        for key, div_id in zwei_kategorien.items():
            teams[key] = [t.id for t in Team.query.filter_by(division_id=div_id).all()]

        # Gross startet im Viertelfinale, Klein im Halbfinale.
        for i in range(0, 8, 2):
            _db.session.add(Match(round_no=KO_ROUND_NO["Viertelfinale"], is_ko=True,
                                  division_id=zwei_kategorien["gross"],
                                  round_label=f"Viertelfinale {i // 2 + 1}",
                                  team1_id=teams["gross"][i], team2_id=teams["gross"][i + 1]))
        for i in range(0, 4, 2):
            _db.session.add(Match(round_no=KO_ROUND_NO["Halbfinale"], is_ko=True,
                                  division_id=zwei_kategorien["klein"],
                                  round_label=f"Halbfinale {i // 2 + 1}",
                                  team1_id=teams["klein"][i], team2_id=teams["klein"][i + 1]))
        _db.session.commit()

        planned, unscheduled = endrunde.plan_all_ko_with_constraints(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2", "Platz 3"], pause_min=0
        )
        _db.session.commit()

        assert planned and not unscheduled
        zeiten = {}
        for match, start, _court in planned:
            zeiten.setdefault(match.round_no, []).append(start)

        assert max(zeiten[KO_ROUND_NO["Viertelfinale"]]) < min(zeiten[KO_ROUND_NO["Halbfinale"]])


def test_verlierer_viertelfinale_liegen_vor_dem_halbfinale(app, zwei_kategorien):
    """Die Verlierer-VF (108–111) entstehen aus den Achtelfinal-Verlierern.

    Ihre Rundennummern fehlten in KO_WELLEN_REIHENFOLGE, wodurch `_ko_wellen` sie als
    unbekannt hinten anhängte – sie landeten hinter dem Finale statt neben dem
    Viertelfinale.
    """
    with app.app_context():
        teams = [t.id for t in Team.query.filter_by(
            division_id=zwei_kategorien["gross"]).all()]
        for i in range(0, 8, 2):
            _db.session.add(Match(round_no=KO_ROUND_NO["Viertelfinale"], is_ko=True,
                                  division_id=zwei_kategorien["gross"],
                                  round_label=f"Viertelfinale {i // 2 + 1}",
                                  team1_id=teams[i], team2_id=teams[i + 1]))
        for i in range(0, 4, 2):
            _db.session.add(Match(round_no=KO_ROUND_NO[f"Verlierer-VF {i // 2 + 1}"],
                                  is_ko=True, division_id=zwei_kategorien["gross"],
                                  round_label=f"Verlierer-VF {i // 2 + 1}",
                                  team1_id=teams[i], team2_id=teams[i + 1]))
        _db.session.add(Match(round_no=KO_ROUND_NO["Halbfinale"], is_ko=True,
                              division_id=zwei_kategorien["gross"],
                              round_label="Halbfinale 1",
                              team1_id=teams[0], team2_id=teams[1]))
        _db.session.commit()

        planned, _unscheduled = endrunde.plan_all_ko_with_constraints(
            datetime(2026, 8, 14, 9, 0), 60, ["Platz 1", "Platz 2", "Platz 3"], pause_min=0
        )
        _db.session.commit()

        zeiten = {}
        for match, start, _court in planned:
            zeiten.setdefault(match.round_no, []).append(start)

        verlierer_vf = [z for rn in (108, 109) for z in zeiten.get(rn, [])]
        assert verlierer_vf, "Keine Verlierer-VF verplant"
        assert max(verlierer_vf) < min(zeiten[KO_ROUND_NO["Halbfinale"]])


def test_konfigurierte_plaetze_belegen_die_formulare_vor(app, auth_client, tournament):
    with app.app_context():
        _db.session.add(Setting(key="tournament_courts", value="Sandplatz 7, Sandplatz 8"))
        _db.session.add(Setting(key="tournament_match_duration", value="45"))
        _db.session.add(Setting(key="tournament_ko_pause", value="20"))
        _db.session.commit()

    for pfad in ("/schedule", "/ko"):
        html = auth_client.get(pfad).data.decode("utf-8")
        assert "Sandplatz 7, Sandplatz 8" in html, f"Plätze fehlen in {pfad}"
        assert 'value="45"' in html, f"Spieldauer fehlt in {pfad}"
    assert 'value="20"' in auth_client.get("/ko").data.decode("utf-8")
