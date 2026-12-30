"""Zusammengefasste KO-Bedienung: ein Knopf, Termin-Erhalt und Notfall-Reset.

Der Ablauf aus drei Einzelschritten (erzeugen / reservieren / planen) war für Anwender
nicht durchschaubar, und ein zweites "Erzeugen" verwarf die bereits vergebenen Termine
ersatzlos, weil die reservierten Slots beim ersten Lauf verbraucht worden waren.
"""
from datetime import datetime

from tennis.planung import endrunde, spieltermine
from tennis.wertung import phasen
from tennis.extensions import db as _db
from tennis.models import KoSlot, Match, Setting
from tests.conftest import plaetze


def _ergebnisse_eintragen(division_id):
    """Alle Gruppenspiele entscheiden, damit ein Tableau ableitbar ist."""
    for i, m in enumerate(Match.query.filter(
            phasen.gruppenphase_filter(), Match.division_id == division_id).all()):
        m.satz1score1, m.satz1score2 = (6, 0) if i % 2 == 0 else (0, 6)
    _db.session.commit()


def _formular(**extra):
    plaetze()
    daten = {"start_date": "2026-08-15", "start_time": "10:00",
             "duration": "60", "pause": "15"}
    daten.update(extra)
    return daten


def test_ein_knopf_legt_paarungen_an_und_terminiert_alles(app, auth_client, tournament):
    division_id = tournament["division_id"]
    with app.app_context():
        _ergebnisse_eintragen(division_id)

    antwort = auth_client.post("/ko/start", data=_formular(), follow_redirects=True)
    assert antwort.status_code == 200

    with app.app_context():
        ko = Match.query.filter(Match.is_ko.is_(True),
                                Match.division_id == division_id).all()
        assert ko, "Der Ein-Knopf-Ablauf hat keine Paarungen angelegt"
        # Die erste Runde steht fest und muss deshalb einen echten Termin haben.
        ohne_termin = [m.round_label for m in ko if m.start_time is None]
        assert not ohne_termin, f"Paarungen ohne Termin: {ohne_termin}"
        # Für die späteren Runden bleiben Reservierungen mit Platzhaltern stehen.
        assert KoSlot.query.filter_by(division_id=division_id).count() > 0


def test_erneutes_erzeugen_behaelt_die_termine(app, auth_client, tournament):
    """Regression: der zweite Lauf verwarf Uhrzeit und Platz ersatzlos."""
    division_id = tournament["division_id"]
    with app.app_context():
        _ergebnisse_eintragen(division_id)

    auth_client.post("/ko/start", data=_formular(), follow_redirects=True)

    with app.app_context():
        vorher = {m.round_label: (m.start_time, m.court)
                  for m in Match.query.filter(Match.is_ko.is_(True),
                                              Match.division_id == division_id).all()}
        assert any(t for t, _c in vorher.values()), "Testaufbau ohne Termine"

    auth_client.post("/ko/generate", follow_redirects=True)

    with app.app_context():
        nachher = {m.round_label: (m.start_time, m.court)
                   for m in Match.query.filter(Match.is_ko.is_(True),
                                               Match.division_id == division_id).all()}
        for label, (zeit, platz) in vorher.items():
            assert nachher.get(label) == (zeit, platz), (
                f"{label} hat seinen Termin verloren: {vorher[label]} -> {nachher.get(label)}")


def test_termine_zuruecksetzen_laesst_paarungen_und_ergebnisse_stehen(
        app, auth_client, tournament):
    division_id = tournament["division_id"]
    with app.app_context():
        _ergebnisse_eintragen(division_id)

    auth_client.post("/ko/start", data=_formular(), follow_redirects=True)

    with app.app_context():
        ko = Match.query.filter(Match.is_ko.is_(True),
                                Match.division_id == division_id).all()
        paarungen = {(m.round_label, m.team1_id, m.team2_id) for m in ko}
        # Ein Ergebnis eintragen, das den Reset überleben muss.
        ko[0].satz1score1, ko[0].satz1score2 = 6, 3
        _db.session.commit()

    auth_client.post("/ko/termine-reset", follow_redirects=True)

    with app.app_context():
        ko = Match.query.filter(Match.is_ko.is_(True),
                                Match.division_id == division_id).all()
        assert {(m.round_label, m.team1_id, m.team2_id) for m in ko} == paarungen
        assert all(m.start_time is None and m.court is None for m in ko)
        assert KoSlot.query.filter_by(division_id=division_id).count() == 0
        behalten = [m for m in ko if m.satz1score1 == 6 and m.satz1score2 == 3]
        assert behalten, "Der Reset hat ein eingetragenes Ergebnis verworfen"


def test_alle_kategorien_nutzen_ihre_eigene_gruppentabelle(app, auth_client, tournament):
    """Regression: der Lauf über alle Kategorien wertete viermal die aktive aus.

    `_erzeuge_ko_tableau` bekam zwar eine Kategorie übergeben, die Helfer griffen aber
    auf `get_active_division_id()` zurück. Die Paarungen der übrigen Kategorien wurden
    damit aus fremden Gruppentabellen gebildet – mit Teams, die gar nicht dazugehören.
    """
    from tennis.models import Division, Group, Player, Team

    erste = tournament["division_id"]
    with app.app_context():
        _ergebnisse_eintragen(erste)

        # Zweite Kategorie mit eigenen Teams anlegen.
        zweite = Division(name="Zweite", scoring_format="best_of_3", ko_per_group=2)
        _db.session.add(zweite)
        _db.session.flush()
        for g in range(2):
            gruppe = Group(name=f"Gruppe {chr(65 + g)}", division_id=zweite.id)
            _db.session.add(gruppe)
            _db.session.flush()
            for t in range(2):
                p1 = Player(first_name=f"Z{g}{t}a", last_name="X", division_id=zweite.id)
                p2 = Player(first_name=f"Z{g}{t}b", last_name="X", division_id=zweite.id)
                _db.session.add_all([p1, p2])
                _db.session.flush()
                _db.session.add(Team(name=f"Z-{g}-{t}", division_id=zweite.id,
                                     group_id=gruppe.id,
                                     player1_id=p1.id, player2_id=p2.id))
        _db.session.commit()
        zweite_id = zweite.id
        _ergebnisse_eintragen(zweite_id)
        eigene_teams = {t.id for t in Team.query.filter_by(division_id=zweite_id)}

    auth_client.post("/ko/start", data=_formular(alle_kategorien="on"),
                     follow_redirects=True)

    with app.app_context():
        ko = Match.query.filter(Match.is_ko.is_(True),
                                Match.division_id == zweite_id).all()
        assert ko, "Für die zweite Kategorie wurden keine Paarungen angelegt"
        fremd = [(m.round_label, m.team1_id, m.team2_id) for m in ko
                 if m.team1_id not in eigene_teams or m.team2_id not in eigene_teams]
        assert not fremd, f"Paarungen mit kategoriefremden Teams: {fremd}"


def test_reservierte_ko_termine_blockieren_den_platz(app, tournament):
    """Regression: die Trostrunden landeten auf Plätzen, die für KO reserviert waren.

    `_existing_bookings` kannte Match, SwissMatch und FreizeitMatch – aber nicht KoSlot.
    Ein reservierter Termin belegt den Platz jedoch genauso wie ein echtes Spiel, nur die
    Paarung steht noch nicht fest.
    """
    from datetime import timedelta

    with app.app_context():
        division_id = tournament["division_id"]
        zeit = datetime(2026, 8, 15, 10, 0)
        _db.session.add(KoSlot(division_id=division_id, round_no=101,
                               label="Halbfinale 1", start_time=zeit, court="Platz 1",
                               team1_hint="Sieger VF1", team2_hint="Sieger VF2"))
        _db.session.commit()

        belegt = spieltermine._existing_bookings(60, exclude=[])
        treffer = [b for b in belegt if b[2] == "Platz 1" and b[0] == zeit]
        assert treffer, "Reservierter KO-Termin fehlt in der Platzbelegung"

        # Und der Platz gilt für diesen Zeitraum als besetzt.
        assert not endrunde._platz_frei(zeit, 60, "Platz 1", belegt, [])
        # Überlappend ebenfalls, nicht nur bei exakt gleicher Startzeit.
        assert not endrunde._platz_frei(zeit + timedelta(minutes=30), 60, "Platz 1", belegt, [])
        # Ein anderer Platz bleibt frei.
        assert endrunde._platz_frei(zeit, 60, "Platz 2", belegt, [])
