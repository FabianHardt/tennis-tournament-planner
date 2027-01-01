"""Feste Finaltermine je Kategorie und lückenlose Verteilung der KO-Vorrunden.

Ziel des Features: Das Finale einer Kategorie findet zu einer ankündbaren Uhrzeit statt,
die Halbfinals liegen so spät wie möglich davor, und alle übrigen KO-Spiele sind bis dahin
durch – gleichmäßig über das Fenster verteilt, damit keine Leerlaufphasen entstehen.
"""
import json
from datetime import datetime, timedelta

import pytest

from tennis.planung import endrunde, vorgaben
from tennis.extensions import db as _db
from tennis.models import Division, Group, KoSlot, Player, Team
from tennis.routes.ko import KO_ROUND_NO, KO_RUNDEN_NACH_HALBFINALE
from tests.conftest import plaetze

DAUER = 60
PAUSE = 15
SCHRITT = timedelta(minutes=DAUER + PAUSE)


def _kategorie(name, n_gruppen=4, teams_je_gruppe=2, finale_start=None):
    """Kategorie mit vollem Tableau; 4 Gruppen à 2 Teams -> Viertelfinale aufwärts."""
    div = Division(name=name, scoring_format="best_of_3", ko_per_group=2,
                   finale_start=finale_start)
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


def _plaetze(n):
    return [f"Platz {i + 1}" for i in range(n)]


def _zeiten(division_id, round_no):
    return sorted(s.start_time for s in KoSlot.query.filter_by(
        division_id=division_id, round_no=round_no).all())


@pytest.fixture()
def vier_kategorien(app):
    """Vier Kategorien mit demselben Finaltermin – der Fall aus der Praxis."""
    finale = datetime(2026, 8, 15, 17, 0)
    with app.app_context():
        ids = {name: _kategorie(name, finale_start=finale) for name in "ABCD"}
        _db.session.commit()
        yield ids, finale


def test_finale_liegt_exakt_auf_dem_konfigurierten_termin(app, vier_kategorien):
    ids, finale = vier_kategorien
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6), pause_min=PAUSE
        )
        _db.session.commit()

        for name, div_id in ids.items():
            assert _zeiten(div_id, KO_ROUND_NO["Finale"]) == [finale], (
                f"Finale der Kategorie {name} nicht auf {finale}")


def test_halbfinale_direkt_vor_dem_finale_wenn_die_plaetze_reichen(app):
    """Eine Kategorie allein: beide Halbfinals genau Spieldauer + Pause vor dem Finale."""
    finale = datetime(2026, 8, 15, 17, 0)
    with app.app_context():
        div_id = _kategorie("Solo", finale_start=finale)
        _db.session.commit()

        endrunde.reserve_ko_slots(div_id, datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6),
                               pause_min=PAUSE)
        _db.session.commit()

        assert _zeiten(div_id, KO_ROUND_NO["Halbfinale"]) == [finale - SCHRITT] * 2


def test_halbfinals_werden_kategorieweise_rueckwaerts_gestaffelt(app, vier_kategorien):
    """8 Halbfinals auf 6 Plätzen: zwei Slots, je Kategorie beide HFs zusammen.

    Gleichmäßig verteilt (2 + 2 Kategorien), nicht randvoll gepackt (3 + 1) – so bleiben
    in beiden Slots Plätze für Platzierungsspiele frei.
    """
    ids, finale = vier_kategorien
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6), pause_min=PAUSE
        )
        _db.session.commit()

        hf_zeit_je_kategorie = {}
        for name, div_id in ids.items():
            zeiten = _zeiten(div_id, KO_ROUND_NO["Halbfinale"])
            assert len(set(zeiten)) == 1, (
                f"Die Halbfinals der Kategorie {name} liegen nicht im selben Slot: {zeiten}")
            hf_zeit_je_kategorie[name] = zeiten[0]

        belegt = sorted(set(hf_zeit_je_kategorie.values()))
        assert belegt == [finale - 2 * SCHRITT, finale - SCHRITT]
        verteilung = sorted(
            list(hf_zeit_je_kategorie.values()).count(z) for z in belegt)
        assert verteilung == [2, 2], f"Kategorien ungleich verteilt: {hf_zeit_je_kategorie}"


def test_alle_uebrigen_ko_spiele_liegen_vor_dem_halbfinale(app):
    """Auch die Platzierungsrunden müssen vor der Showtime durch sein.

    Zwei Kategorien mit vollem Platzierungstableau sind 16 Spiele – mit 6 Plätzen und
    einem Start um 7:00 passt das vor die Halbfinals.
    """
    finale = datetime(2026, 8, 15, 17, 0)
    with app.app_context():
        _kategorie("Eins", finale_start=finale)
        _kategorie("Zwei", finale_start=finale)
        _db.session.commit()

        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 7, 0), DAUER, _plaetze(6), pause_min=PAUSE,
            mit_platzierung=True,
        )
        _db.session.commit()

        frueheste_hf = min(s.start_time for s in KoSlot.query.filter_by(
            round_no=KO_ROUND_NO["Halbfinale"]).all())
        # Finale und Spiel um Platz 3 werden von Halbfinalisten bestritten und gehören
        # deshalb in den Finalblock, nicht davor.
        nach_hf = {KO_ROUND_NO["Halbfinale"], KO_ROUND_NO["Finale"],
                   KO_ROUND_NO["Spiel um Platz 3"]}
        zu_spaet = [
            (s.label, s.start_time) for s in KoSlot.query.all()
            if s.round_no not in nach_hf
            and s.start_time + timedelta(minutes=DAUER) > frueheste_hf
        ]
        assert not zu_spaet, f"Diese Spiele laufen in die Showtime hinein: {zu_spaet}"


def test_vorrunden_werden_ohne_grosse_luecken_verteilt(app, vier_kategorien):
    """Bei großem Fenster darf am Ende kein Leerlauf-Block übrig bleiben."""
    with app.app_context():
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6), pause_min=PAUSE
        )
        _db.session.commit()

        frueheste_hf = min(s.start_time for s in KoSlot.query.filter_by(
            round_no=KO_ROUND_NO["Halbfinale"]).all())
        vorrunden = sorted({s.start_time for s in KoSlot.query.all()
                            if s.start_time < frueheste_hf})
        assert len(vorrunden) > 1, "Zu wenige Vorrunden-Slots für einen Verteilungstest"

        # Leerlauf zwischen den Slots – inklusive der Lücke vor dem Halbfinale, die früher
        # den gesamten Rest des Fensters verschluckt hat.
        grenzen = vorrunden + [frueheste_hf]
        leerlauf = [(b - a).total_seconds() / 60 - DAUER
                    for a, b in zip(grenzen, grenzen[1:])]
        assert max(leerlauf) - min(leerlauf) <= 5, (
            f"Leerlauf ungleichmäßig verteilt: {leerlauf}")


def test_zu_enges_fenster_bricht_ab_und_aendert_nichts(app, vier_kategorien):
    """Passen die Vorrunden nicht mehr davor, wird gar nichts geschrieben."""
    with app.app_context():
        with pytest.raises(ValueError, match="Halbfinale"):
            endrunde.reserve_ko_slots_all_divisions(
                datetime(2026, 8, 15, 16, 0), DAUER, _plaetze(6), pause_min=PAUSE
            )
        _db.session.rollback()
        assert KoSlot.query.count() == 0


def test_unterschiedliche_finaltermine_bleiben_getrennt(app):
    frueh = datetime(2026, 8, 15, 15, 0)
    spaet = datetime(2026, 8, 15, 18, 0)
    with app.app_context():
        a = _kategorie("Frueh", finale_start=frueh)
        b = _kategorie("Spaet", finale_start=spaet)
        _db.session.commit()

        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6), pause_min=PAUSE
        )
        _db.session.commit()

        assert _zeiten(a, KO_ROUND_NO["Finale"]) == [frueh]
        assert _zeiten(b, KO_ROUND_NO["Finale"]) == [spaet]
        # Jedes Halbfinale hängt am eigenen Finale, nicht am fremden.
        assert _zeiten(a, KO_ROUND_NO["Halbfinale"]) == [frueh - SCHRITT] * 2
        assert _zeiten(b, KO_ROUND_NO["Halbfinale"]) == [spaet - SCHRITT] * 2


def test_ohne_finaltermin_bleibt_der_zeitplan_wie_bisher(app):
    """Regression: ohne konfigurierten Termin läuft die KO-Phase kompakt durch."""
    start = datetime(2026, 8, 15, 9, 0)
    with app.app_context():
        div_id = _kategorie("Ohne")
        _db.session.commit()

        endrunde.reserve_ko_slots(div_id, start, DAUER, _plaetze(6), pause_min=PAUSE)
        _db.session.commit()

        zeiten = sorted({s.start_time for s in KoSlot.query.all()})
        assert zeiten[0] == start
        # Runde für Runde direkt hintereinander, keine Streckung.
        assert all(b - a == SCHRITT for a, b in zip(zeiten, zeiten[1:])), zeiten


def _spielfenster(datum, start, ende):
    """Tagesfenster setzen – ohne das plant `_im_zeitfenster` rund um die Uhr."""
    from tennis.models import Setting

    _db.session.merge(Setting(key="tournament_day_times", value=json.dumps(
        [{"date": datum, "start": start, "end": ende}])))
    _db.session.merge(Setting(key="tournament_start_date", value=datum))
    _db.session.merge(Setting(key="tournament_end_date", value=datum))
    _db.session.commit()


def _doppelbelegungen(dauer_min=DAUER):
    """(zeit, platz)-Paare, auf denen sich zwei reservierte Spiele überschneiden."""
    slots = KoSlot.query.all()
    treffer = []
    for i, a in enumerate(slots):
        for b in slots[i + 1:]:
            if (a.court or "") != (b.court or ""):
                continue
            dauer = timedelta(minutes=dauer_min)
            if a.start_time < b.start_time + dauer and b.start_time < a.start_time + dauer:
                treffer.append((a.start_time, a.court, a.label, b.label))
    return treffer


def test_startwunsch_vor_dem_spielfenster_streckt_die_vorrunden_nicht_in_die_showtime(
        app, vier_kategorien):
    """Regression: Startwunsch vor Spielbeginn führte die Vorrunden ins Halbfinale.

    Das Fenster bis zum Halbfinale wurde ab dem *gewünschten* Start gerechnet, gespielt
    wurde aber erst ab Fensterbeginn. Die Vorrunden wurden dadurch zu weit gestreckt und
    ihr letzter Slot überlappte das Halbfinale – der Lauf brach mit „kein Platz frei" ab.
    """
    _ids, finale = vier_kategorien
    with app.app_context():
        _spielfenster("2026-08-15", "11:00", "20:00")

        # 09:00 liegt zwei Stunden vor Spielbeginn.
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 9, 0), DAUER, _plaetze(6), pause_min=PAUSE
        )
        _db.session.commit()

        assert not _doppelbelegungen(), _doppelbelegungen()

        frueheste_hf = min(s.start_time for s in KoSlot.query.filter_by(
            round_no=KO_ROUND_NO["Halbfinale"]).all())
        # Halbfinale, Finale und die Runden danach (Spiel um Platz 3) bilden die
        # Showtime; alles andere muss davor durch sein.
        showtime = {KO_ROUND_NO["Halbfinale"], KO_ROUND_NO["Finale"], *KO_RUNDEN_NACH_HALBFINALE}
        vorrunden = [s for s in KoSlot.query.all() if s.round_no not in showtime]
        assert vorrunden, "Testaufbau ohne Vorrunden"
        # Kein Vorrundenspiel darf in die Showtime hineinragen.
        zu_spaet = [(s.label, s.round_no, s.start_time) for s in vorrunden
                    if s.start_time + timedelta(minutes=DAUER) > frueheste_hf]
        assert not zu_spaet, f"ragt ins Halbfinale ({frueheste_hf}): {zu_spaet}"
        # Und nichts darf vor dem Spielfenster liegen.
        assert min(s.start_time for s in KoSlot.query.all()) >= datetime(2026, 8, 15, 11, 0)


def test_gestaffelte_finaltermine_kollidieren_nicht_mit_fremden_finalbloecken(app):
    """Regression: Finale der einen Kategorie belegte den Halbfinal-Slot der anderen.

    Bei versetzten Terminen beginnen die Blöcke nicht zur selben Uhrzeit, überlappen sich
    aber: Ein Finale um 15:00 (60 Minuten) blockiert das Halbfinale um 15:30. Die
    Platzprüfung verglich nur gleiche Startzeiten und hielt den Slot für frei.
    """
    frueh = datetime(2026, 8, 15, 15, 0)
    spaet = datetime(2026, 8, 15, 16, 0)
    with app.app_context():
        _spielfenster("2026-08-15", "10:00", "20:00")
        a = _kategorie("Frueh", finale_start=frueh)
        b = _kategorie("Spaet", finale_start=spaet)
        _db.session.commit()

        # Pause 0: der Halbfinal-Slot der späten Kategorie fällt mitten in den
        # Finalblock der frühen.
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 10, 0), DAUER, _plaetze(6), pause_min=0
        )
        _db.session.commit()

        assert not _doppelbelegungen(), _doppelbelegungen()
        assert _zeiten(a, KO_ROUND_NO["Finale"]) == [frueh]
        assert _zeiten(b, KO_ROUND_NO["Finale"]) == [spaet]


def test_belegte_plaetze_verdraengen_die_vorrunden_nicht_in_die_showtime(app):
    """Regression: fremde Buchungen schoben die Vorrunden in die Halbfinal-Slots.

    Der Fahrplan rechnet mit freien Plätzen. Liegen dort schon Spiele, rückt eine Welle
    beim Platzieren Slot für Slot weiter – früher bis in die angekündigte Showtime, wo
    der Lauf dann am Halbfinale mit „kein Platz frei" scheiterte. Jetzt bricht er an der
    richtigen Stelle mit der richtigen Begründung ab.
    """
    from tennis.models import Match

    finale = datetime(2026, 8, 16, 16, 0)
    with app.app_context():
        _spielfenster("2026-08-16", "11:00", "18:00")
        div_id = _kategorie("Eng", finale_start=finale)
        _db.session.commit()

        # Alle sechs Plätze über den ganzen Vormittag mit fremden Spielen belegen.
        teams = Team.query.filter_by(division_id=div_id).limit(2).all()
        for stunde in range(11, 15):
            for platz in _plaetze(6):
                _db.session.add(Match(
                    round_no=1, division_id=div_id, team1_id=teams[0].id,
                    team2_id=teams[1].id, is_ko=False,
                    start_time=datetime(2026, 8, 16, stunde, 0), court=platz))
        _db.session.commit()
        vorher = KoSlot.query.count()

        with pytest.raises(ValueError, match="Halbfinale"):
            endrunde.reserve_ko_slots_all_divisions(
                datetime(2026, 8, 16, 11, 0), DAUER, _plaetze(6), pause_min=PAUSE
            )
        _db.session.rollback()
        assert KoSlot.query.count() == vorher, "Trotz Abbruch wurden Slots geschrieben"


def test_lauf_ueber_nacht_rechnet_nur_mit_spielbarer_zeit(app):
    """Regression: über Nacht zählte die Rechnung die Stunden ohne Spielbetrieb mit.

    Ein Lauf, der am Vortag beginnt, hatte rechnerisch fast einen ganzen Tag mehr Zeit
    als tatsächlich gespielt wird. Die Vorrunden wurden dadurch zu spät angesetzt und
    liefen in die Showtime des Finaltags.
    """
    finale = datetime(2026, 8, 16, 16, 0)
    with app.app_context():
        from tennis.models import Setting
        _db.session.merge(Setting(key="tournament_day_times", value=json.dumps([
            {"date": "2026-08-15", "start": "10:00", "end": "19:00"},
            {"date": "2026-08-16", "start": "11:00", "end": "18:00"},
        ])))
        _db.session.merge(Setting(key="tournament_start_date", value="2026-08-15"))
        _db.session.merge(Setting(key="tournament_end_date", value="2026-08-16"))
        for name in "ABCD":
            _kategorie(name, finale_start=finale)
        _db.session.commit()

        # 8 Plätze: mit 6 passen 48 Spiele bei dieser Rundendauer nicht in die zwei Tage.
        endrunde.reserve_ko_slots_all_divisions(
            datetime(2026, 8, 15, 10, 0), DAUER, _plaetze(8), pause_min=PAUSE,
            mit_platzierung=True,
        )
        _db.session.commit()

        assert not _doppelbelegungen(), _doppelbelegungen()

        frueheste_hf = min(s.start_time for s in KoSlot.query.filter_by(
            round_no=KO_ROUND_NO["Halbfinale"]).all())
        showtime = {KO_ROUND_NO["Halbfinale"], KO_ROUND_NO["Finale"], *KO_RUNDEN_NACH_HALBFINALE}
        zu_spaet = [(s.label, s.start_time) for s in KoSlot.query.all()
                    if s.round_no not in showtime
                    and s.start_time + timedelta(minutes=DAUER) > frueheste_hf]
        assert not zu_spaet, f"ragt ins Halbfinale ({frueheste_hf}): {zu_spaet}"

        # Und nichts darf in der Nacht zwischen den Spieltagen liegen.
        for s in KoSlot.query.all():
            fenster = vorgaben.get_tournament_day_window(s.start_time)
            assert fenster and fenster[0] <= s.start_time <= fenster[1], (
                f"{s.label} um {s.start_time} liegt außerhalb der Spielzeiten")


def test_finalblock_nach_feierabend_nennt_den_echten_grund(app):
    """Ein Showtime-Block nach Spielzeitende darf nicht "früher beginnen" empfehlen.

    Vier Finals plus vier Spiele um Platz 3 sind acht Partien; auf sechs Plätzen rutschen
    zwei in einen zweiten Slot, der über das Ende der Spielzeit hinausragt. Die Uhrzeit
    hängt am Finaltermin, nicht am Start – ein früherer Start ändert daran nichts.
    """
    finale = datetime(2026, 8, 16, 16, 0)
    with app.app_context():
        _spielfenster("2026-08-16", "11:00", "18:00")
        # Nur zwei Gruppen je Kategorie: das Tableau beginnt beim Halbfinale, es gibt
        # also keine Vorrunden – so scheitert der Lauf am Finalblock und nicht vorher.
        for name in "ABCD":
            _kategorie(name, n_gruppen=2, teams_je_gruppe=2, finale_start=finale)
        _db.session.commit()

        with pytest.raises(ValueError) as fehler:
            endrunde.reserve_ko_slots_all_divisions(
                datetime(2026, 8, 16, 11, 0), DAUER, _plaetze(6), pause_min=PAUSE,
                mit_platzierung=False,
            )
        text = str(fehler.value)
        assert "außerhalb der Spielzeit" in text, text
        assert "Spiel um Platz 3" in text, text
        assert "früher beginnen" not in text, f"irreführender Rat: {text}"


def _voller_abend(n_plaetze, stunde=17):
    """Eine andere Kategorie belegt zum Schluss alle Plätze; danach endet der einzige Spieltag."""
    from tennis.models import Match

    _spielfenster("2026-08-15", "10:00", "18:00")
    plaetze(", ".join(_plaetze(n_plaetze)))
    fremd = _kategorie("Fremd", n_gruppen=1)
    eins, zwei = Team.query.filter_by(division_id=fremd).all()
    _db.session.add_all(Match(round_no=1, division_id=fremd, team1_id=eins.id, team2_id=zwei.id, court=platz,
                              start_time=datetime(2026, 8, 15, stunde)) for platz in _plaetze(n_plaetze))
    _db.session.commit()


@pytest.mark.parametrize("stunde", [16, 17])
@pytest.mark.parametrize("n_plaetze", [1, 2, 3])
@pytest.mark.parametrize("gruppen", [(2,), (4,), (2, 2), (2, 4)])
def test_finale_ohne_spaeteren_termin_belegt_keinen_platz_doppelt(auth_client, gruppen, n_plaetze, stunde):
    """Regression: Das Spiel um Platz 3 rückte auf den Platz des Finales, das dann dorthin zurückkam."""
    _voller_abend(n_plaetze, stunde)
    for i, n in enumerate(gruppen):
        _kategorie(f"K{i}", n_gruppen=n)
    _db.session.commit()
    auth_client.post("/ko/slots/reserve-all", data={
        "start_date": "2026-08-15", "start_time": "10:00", "duration": DAUER, "pause": PAUSE})
    _db.session.expire_all()
    assert not _doppelbelegungen()
    for finale in KoSlot.query.filter_by(label="Finale"):
        halbfinals = _zeiten(finale.division_id, KO_ROUND_NO["Halbfinale"])
        assert finale.start_time >= max(halbfinals) + SCHRITT


def test_finale_und_platz_3_liegen_nebeneinander_wenn_der_abend_voll_ist(auth_client):
    _voller_abend(3)
    div_id = _kategorie("Herren", n_gruppen=2)
    _db.session.commit()
    endrunde.reserve_ko_slots(div_id, datetime(2026, 8, 15, 10), DAUER, _plaetze(3), pause_min=PAUSE)
    spaet = {s.label: (s.start_time, s.court) for s in KoSlot.query if s.round_no != KO_ROUND_NO["Halbfinale"]}
    assert {t for t, _p in spaet.values()} == {datetime(2026, 8, 15, 11, 15)}
    assert len({p for _t, p in spaet.values()}) == 2


def test_ohne_freien_platz_gilt_wieder_der_alte_plan(app):
    """Auf dem einzigen Platz ist das nachgerückte Spiel im Weg: Beide gehen zurück."""
    _voller_abend(1)
    div_id = _kategorie("Herren", n_gruppen=2)
    zeiten = [datetime(2026, 8, 15, 14), datetime(2026, 8, 15, 15, 15)]
    slots = [KoSlot(division_id=div_id, round_no=KO_ROUND_NO[label], label=label, start_time=zeit, court="Platz 1")
             for label, zeit in zip(("Finale", "Spiel um Platz 3"), zeiten)]
    _db.session.add_all(slots)
    _db.session.commit()
    endrunde.setze_finals_ans_ende([div_id], DAUER, PAUSE, ["Platz 1"])
    assert [s.start_time for s in slots] == zeiten
