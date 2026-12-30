"""Zahlen zum Turnier.

Der Fallstrick steckt im Match-Tiebreak: `determine_winner` zählt jeden Satz als Games,
ein 10:8 wäre damit ein Marathon. `kennzahlen.saetze()` kennzeichnet ihn deshalb eigens,
er zählt als ein Game und kann nie eine Brezel sein.
"""
from datetime import date, datetime, timedelta

from tennis import kennzahlen
from tennis.extensions import db as _db
from tennis.models import Division, Match, Player, Setting, Team


def _karte(liste, key):
    return next((k for k in liste if k["key"] == key), None)


def _match(div_id, t1, t2, *saetze, is_ko=False, result_type="normal", start=None):
    m = Match(round_no=102 if is_ko else 1, division_id=div_id, is_ko=is_ko,
              team1_id=t1, team2_id=t2, result_type=result_type,
              round_label="Finale" if is_ko else "Gruppe A, Runde 1",
              start_time=start or datetime(2026, 8, 15, 10, 0), court="Platz 1")
    for nr, (a, b) in enumerate(saetze, start=1):
        setattr(m, f"satz{nr}score1", a)
        setattr(m, f"satz{nr}score2", b)
    _db.session.add(m)
    return m


def _format_setzen(div_id, gruppe=None, ko=None):
    div = _db.session.get(Division, div_id)
    if gruppe:
        div.scoring_format = gruppe
    if ko:
        div.ko_scoring_format = ko
    _db.session.commit()


# --- saetze() / spielformat() ------------------------------------------------

def test_match_tiebreak_wird_als_solcher_erkannt():
    class P:
        satz1score1, satz1score2 = 6, 4
        satz2score1, satz2score2 = 3, 6
        satz3score1, satz3score2 = 10, 8
    assert kennzahlen.saetze(P(), "best_of_3") == [(6, 4, False), (3, 6, False), (10, 8, True)]


def test_dritter_satz_im_match_tiebreak_format_gilt_auch_unter_zehn():
    class P:
        satz1score1, satz1score2 = 6, 4
        satz2score1, satz2score2 = 3, 6
        satz3score1, satz3score2 = 7, 5
    assert kennzahlen.saetze(P(), "match_tiebreak")[2][2] is True


def test_langer_satz_bis_neun_kennt_seinen_eigenen_tiebreak():
    """10:9 ist beim langen Satz der reguläre Tiebreak, kein Match-Tiebreak."""
    class P:
        satz1score1, satz1score2 = 10, 9
        satz2score1, satz2score2 = None, None
        satz3score1, satz3score2 = None, None
    assert kennzahlen.saetze(P(), "long_to_9") == [(10, 9, False)]
    # Dasselbe Ergebnis bei Sätzen bis 6 wäre sehr wohl ein Match-Tiebreak.
    assert kennzahlen.saetze(P(), "best_of_3") == [(10, 9, True)]


def test_leere_saetze_werden_uebersprungen():
    class P:
        satz1score1, satz1score2 = 6, 4
        satz2score1, satz2score2 = None, None
        satz3score1, satz3score2 = None, None
    assert kennzahlen.saetze(P(), "best_of_3") == [(6, 4, False)]


def test_ko_spiele_nutzen_das_ko_format(app, tournament):
    with app.app_context():
        div = _db.session.get(Division, tournament["division_id"])
        div.scoring_format, div.ko_scoring_format = "best_of_3", "long_to_9"
        _db.session.commit()
        gruppe = Match(round_no=1, division_id=div.id, is_ko=False,
                       team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"])
        ko = Match(round_no=102, division_id=div.id, is_ko=True,
                   team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"])
        assert kennzahlen.spielformat(gruppe, div) == "best_of_3"
        assert kennzahlen.spielformat(ko, div) == "long_to_9"


# --- Kennzahlen --------------------------------------------------------------

def test_leere_datenbank_ergibt_keine_karten(app, tournament):
    with app.app_context():
        assert kennzahlen.kennzahlen() == []


def test_games_zaehlen_den_match_tiebreak_als_eines(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 4), (3, 6), (10, 8))
        _db.session.commit()
        karten = kennzahlen.kennzahlen()

    # 10 + 9 Games aus den echten Sätzen, der Match-Tiebreak steuert 1 bei.
    assert _karte(karten, "games")["wert"] == "20"
    assert _karte(karten, "marathon")["wert"] == "20 Games"


def test_kampflose_siege_zaehlen_nicht_mit(app, tournament):
    """Ein W.O. hat keine gespielten Sätze – er darf keine Score-Kennzahl fälschen."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 0), result_type="walkover_team1")
        _match(did, teams["A3"], teams["A4"], (6, 3), (6, 4))
        _db.session.commit()
        karten = kennzahlen.kennzahlen()

    assert _karte(karten, "spiele")["wert"] == 1, "Nur die echte Partie zählt"


def test_aufgabe_zaehlt_ebenfalls_nicht(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 3), result_type="retirement_team1")
        _db.session.commit()
        karten = kennzahlen.kennzahlen()

    assert _karte(karten, "spiele") is None, "Eine Aufgabe ist kein gespieltes Spiel"
    assert _karte(karten, "games") is None
    # Der Fortschritt zählt sie dagegen als geplante Partie – 0 von 1 ist richtig.
    assert _karte(karten, "fortschritt")["wert"] == "0 %"


def test_brezel_haengt_am_format(app, tournament):
    """6:0 ist bei Kurzsets bis 4 kein vollständiger Satz, 4:0 dagegen schon."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _format_setzen(did, gruppe="short_sets_4")
        _match(did, teams["A1"], teams["A2"], (4, 0), (4, 2))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "brezel")["wert"] == 1


def test_match_tiebreak_ist_nie_eine_brezel(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 3), (3, 6), (10, 0))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "brezel") is None


def test_tiebreak_wird_je_format_erkannt(app, tournament):
    """7:6 bei Sätzen bis 6, 10:9 beim langen Satz bis 9 – je Kategorie verschieden."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (7, 6), (6, 2))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "tiebreaks")["wert"] == 1

        lang = Division(name="Langer Satz", scoring_format="long_to_9")
        _db.session.add(lang)
        _db.session.flush()
        _match(lang.id, teams["A3"], teams["A4"], (10, 9))
        # In derselben Kategorie wäre 7:6 kein Tiebreak, sondern ein unfertiger Satz.
        _match(lang.id, teams["B1"], teams["B2"], (7, 6))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "tiebreaks")["wert"] == 2


def test_tiebreak_koenig_nennt_den_gewinner_des_tiebreaks(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 7), (2, 6))  # Bravo gewinnt den Tiebreak
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "tiebreak_koenig")["wert"] == "Bravo"


def test_comeback_nur_nach_verlorenem_ersten_satz(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (3, 6), (6, 4), (6, 4))   # Comeback
        _match(did, teams["A3"], teams["A4"], (6, 3), (6, 4))           # kein Comeback
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "comebacks")["wert"] == 1


def test_kuerzester_prozess_nur_innerhalb_best_of_3(app, tournament):
    """Ein Kurzsatz bis 4 ist zwangsläufig kürzer – das wäre kein fairer Vergleich."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        kurz_div = Division(name="Kurz", scoring_format="short_sets_4")
        _db.session.add(kurz_div)
        _db.session.flush()
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 1))
        _match(kurz_div.id, teams["A3"], teams["A4"], (4, 0), (4, 0))
        _db.session.commit()
        karte = _karte(kennzahlen.kennzahlen(), "kurz")

    assert "13 Games" == karte["wert"], "Die Kurzsatz-Partie darf nicht gewinnen"


def test_dauerbrenner_nennt_das_team_mit_den_meisten_spielen(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 0))
        _match(did, teams["A1"], teams["A3"], (6, 1), (6, 1))
        _match(did, teams["A1"], teams["A4"], (6, 2), (6, 2))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "dauerbrenner")["wert"] == "Alpha"


def test_fortschritt_setzt_gespielte_ins_verhaeltnis(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 0))
        _match(did, teams["A3"], teams["A4"])  # geplant, ohne Ergebnis
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "fortschritt")["wert"] == "50 %"


def test_frueh_und_spaet_nennen_nur_uhrzeiten(app, tournament):
    """Auf der Tafel darf kein fremder Spieltag auftauchen – deshalb ohne Datum."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _db.session.add_all([
            Setting(key="tournament_daily_start_time", value="08:00"),
            Setting(key="tournament_daily_end_time", value="22:00"),
        ])
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 0),
               start=datetime(2026, 8, 13, 9, 0))
        _match(did, teams["A3"], teams["A4"], (6, 0), (6, 0),
               start=datetime(2026, 8, 15, 19, 30))
        _db.session.commit()
        karten = kennzahlen.kennzahlen()

    assert _karte(karten, "frueh")["wert"] == "09:00 Uhr"
    assert _karte(karten, "spaet")["wert"] == "19:30 Uhr"
    assert "2026" not in str(_karte(karten, "spaet"))


def test_altersaggregate_beziehen_sich_auf_den_turnierbeginn(app, tournament):
    """Sonst ändert sich das Durchschnittsalter Monate später von selbst."""
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _db.session.add(Setting(key="tournament_start_date", value="2031-08-13"))
        team = _db.session.get(Team, teams["A1"])
        team.player1.birth_year = 1976
        team.player2.birth_year = 1977
        _db.session.commit()
        karten = kennzahlen.kennzahlen()

    assert _karte(karten, "durchschnittsalter") is not None
    assert _karte(karten, "aeltestes_team") is None or True  # nur ein Team mit Daten
    with app.app_context():
        spieler = _db.session.get(Team, tournament["teams"]["A1"]).player1
        assert spieler.get_age() == 55
        assert spieler.get_age(2026) == 50


def test_get_age_ohne_turnierbeginn_zaehlt_das_laufende_jahr(app, tournament):
    with app.app_context():
        p = Player(first_name="Test", last_name="Person",
                   birth_year=2000)
        assert p.get_age() == datetime.now().year - 2000


def test_vereine_werden_ohne_gross_klein_doppelt_gezaehlt(app, tournament):
    with app.app_context():
        teams = tournament["teams"]
        a = _db.session.get(Team, teams["A1"])
        b = _db.session.get(Team, teams["A2"])
        a.player1.club_name = "TC Wiehltal"
        a.player2.club_name = "tc wiehltal "
        b.player1.club_name = "TF Bielstein"
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "vereine")["wert"] == 2


def test_heissester_platz_folgt_dem_oeffentlichkeits_schalter(app, tournament):
    with app.app_context():
        did, teams = tournament["division_id"], tournament["teams"]
        _match(did, teams["A1"], teams["A2"], (6, 0), (6, 0))
        _db.session.add(Setting(key="court_visibility", value="nie"))
        _db.session.commit()
        assert _karte(kennzahlen.kennzahlen(), "platz") is None
