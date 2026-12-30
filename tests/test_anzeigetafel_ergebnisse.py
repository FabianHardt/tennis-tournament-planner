"""Die Folie „Neue Ergebnisse“ der Anzeigetafel."""
from datetime import datetime, timedelta

import pytest

from tennis.extensions import db as _db
from tennis.models import Division, KoSlot, Match, Player, Team


def _match(division_id, t1, t2, start_time=None, court=None, round_no=1, label=None,
           score=None, erfasst=None):
    m = Match(round_no=round_no, division_id=division_id, team1_id=t1, team2_id=t2,
              start_time=start_time, court=court,
              round_label=label or f"Gruppe A, Runde {round_no}")
    if score:
        m.satz1score1, m.satz1score2 = score
        m.result_entered_at = erfasst or datetime.now()
    _db.session.add(m)
    return m


@pytest.fixture()
def zweite_division(app, tournament):
    with app.app_context():
        div = Division(name="Zweite", scoring_format="best_of_3", color="#ff0000")
        _db.session.add(div)
        _db.session.flush()
        teams = []
        for i in range(2):
            p1 = Player(first_name=f"X{i}", last_name="Zwei", division_id=div.id)
            p2 = Player(first_name=f"Y{i}", last_name="Zwei", division_id=div.id)
            _db.session.add_all([p1, p2])
            _db.session.flush()
            t = Team(name=f"Zweitteam {i}", division_id=div.id,
                     player1_id=p1.id, player2_id=p2.id)
            _db.session.add(t)
            _db.session.flush()
            teams.append(t.id)
        _db.session.commit()
        return {"division_id": div.id, "teams": teams}


def test_ticker_sorts_by_entry_time_across_divisions(client, app, tournament, zweite_division,
                                                    mittag):
    """Das zuletzt *erfasste* Ergebnis steht oben – auch wenn es früher angepfiffen wurde."""
    jetzt = mittag
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               start_time=jetzt - timedelta(hours=3), court="Platz 1",
               score=(6, 1), erfasst=jetzt - timedelta(minutes=2))
        _match(zweite_division["division_id"], *zweite_division["teams"],
               start_time=jetzt - timedelta(hours=1), court="Platz 2",
               score=(6, 4), erfasst=jetzt - timedelta(minutes=45))
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert "Neue Ergebnisse" in html
    # Die vor 2 Minuten erfasste Partie muss vor der vor 45 Minuten erfassten stehen.
    assert html.index("vor 2 Min") < html.index("vor 45 Min")


def test_ticker_puts_results_without_timestamp_last(client, app, tournament, zweite_division):
    """Altbestand ohne Zeitstempel darf frisch Erfasstes nicht verdrängen.

    Vorher diente die Anspielzeit als Ersatzschlüssel – bei einem Spiel, das erst später
    angesetzt ist, sortierte sich das alte Ergebnis dadurch nach ganz oben.
    """
    with app.app_context():
        # Beide Spiele am laufenden Tag – die Tafel zeigt nur diesen. Das alte Ergebnis
        # ist trotzdem *später* angesetzt: fiele der Code auf die Anspielzeit zurück,
        # stünde es dadurch vorn, und genau das soll der Test ausschließen.
        heute = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0)
        alt = _match(zweite_division["division_id"], *zweite_division["teams"],
                     start_time=heute + timedelta(hours=4), court="Platz 9", score=(6, 0))
        alt.result_entered_at = None                      # wie vor Einführung des Feldes
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               start_time=heute, court="Platz 1",
               score=(7, 5), erfasst=heute + timedelta(minutes=54))
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    folie = html[html.index('data-slide-type="ergebnisse"'):]
    assert folie.index(">7</span>") < folie.index(">0</span>")


def test_ticker_ignores_matches_without_result(client, app, tournament):
    with app.app_context():
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               start_time=datetime.now() - timedelta(hours=1), court="Platz 1")
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert "Neue Ergebnisse" not in html


def test_laufendes_spiel_steht_mit_beginn_unter_jetzt_und_gleich(client, app, tournament, mittag):
    with app.app_context():
        angepfiffen = mittag - timedelta(minutes=20)
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               start_time=angepfiffen, court="Platz 1")
        _db.session.commit()
        erwartet = angepfiffen.strftime("%H:%M")

    html = client.get("/anzeigetafel").get_data(as_text=True)
    folie = html[html.index('data-slide-type="jetzt"'):]
    assert erwartet in folie and "läuft" in folie


def test_kopf_nennt_den_stand_des_tages(client, app, tournament):
    with app.app_context():
        # Bewusst am Vormittag ansetzen statt "vor zwei Stunden": zwischen Mitternacht
        # und 02:00 lägen die Spiele sonst am Vortag und die Folie hieße nicht "Heute".
        jetzt = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0)
        _match(tournament["division_id"], tournament["teams"]["A1"], tournament["teams"]["A2"],
               start_time=jetzt - timedelta(hours=2), court="Platz 1", score=(6, 2))
        _match(tournament["division_id"], tournament["teams"]["A3"], tournament["teams"]["A4"],
               start_time=jetzt - timedelta(hours=1), court="Platz 2", round_no=2)
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert "1 von 2 gespielt" in html
    assert 'data-slide-type="tag"' not in html


def test_ko_placeholders_never_appear(client, app, tournament):
    with app.app_context():
        _db.session.add(KoSlot(
            division_id=tournament["division_id"], round_no=102, label="Finale",
            start_time=datetime.now() - timedelta(minutes=30), court="Platz 1",
            team1_hint="Sieger Halbfinale 1", team2_hint="Sieger Halbfinale 2",
        ))
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert "Sieger Halbfinale 1" not in html


def test_scoreboard_without_any_matches_still_renders(client, tournament):
    rv = client.get("/anzeigetafel")
    assert rv.status_code == 200


def test_scoreboard_refreshes_itself_without_navigating(client, tournament):
    """Ohne Auffrischen bliebe der Ticker auf dem Stand des Seitenaufrufs stehen.

    Sie darf dafür aber nicht neu laden: eine Navigation beendet den Vollbildmodus, und die
    Tafel am Beamer wäre nach einer Minute wieder ein Fenster.
    """
    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert "REFRESH_MS" in html
    assert "refreshSlides" in html
    assert "location.reload" not in html
