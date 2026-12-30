"""Trostgruppen gehören zur KO-Phase, nicht zur Vorrunde.

Sie sind Jeder-gegen-Jeden und deshalb bewusst `is_ko=False`, entstehen aber erst beim
Erzeugen des KO-Tableaus. Wer nur nach `is_ko` filtert, zeigt sie im Gruppen-Zeitplan an
und rechnet sie in die Gruppentabelle – und damit nachträglich in das Tableau, das aus
dieser Tabelle abgeleitet wurde.
"""
from tennis.wertung import phasen, tabellen
from tennis.extensions import db as _db
from tennis.models import Match, Team


def _trostgruppenspiel(division_id, team1, team2, score1=9, score2=0, runde=1):
    """Ein Trostgruppen-Spiel, so wie ko_generate es anlegt: kein KO, Label mit Präfix."""
    m = Match(round_no=210 + runde, division_id=division_id, is_ko=False,
              team1_id=team1.id, team2_id=team2.id,
              round_label=f"Trostgruppe 1, Runde {runde}",
              satz1score1=score1, satz1score2=score2)
    _db.session.add(m)
    return m


def test_trostgruppe_taucht_nicht_im_zeitplan_auf(app, auth_client, tournament):
    with app.app_context():
        a1 = _db.session.get(Team, tournament["teams"]["A1"])
        b1 = _db.session.get(Team, tournament["teams"]["B1"])
        _trostgruppenspiel(tournament["division_id"], a1, b1)
        _db.session.commit()

    html = auth_client.get("/schedule").data.decode("utf-8")
    assert "Trostgruppe" not in html, "Trostrunde erscheint im Gruppen-Zeitplan"

    html = auth_client.get("/schedule/board").data.decode("utf-8")
    assert "Trostgruppe" not in html, "Trostrunde erscheint in der grafischen Ansicht"


def test_trostgruppe_veraendert_die_gruppentabelle_nicht(app, tournament):
    """Das Ergebnis einer Trostrunde darf keine Siege in der Gruppentabelle erzeugen."""
    with app.app_context():
        a1 = _db.session.get(Team, tournament["teams"]["A1"])
        b1 = _db.session.get(Team, tournament["teams"]["B1"])
        division_id = tournament["division_id"]

        vorher = {r.team_id: (r.played, r.wins, r.points)
                  for r in tabellen.compute_standings(division_id=division_id)}

        _trostgruppenspiel(division_id, a1, b1)
        _db.session.commit()

        nachher = {r.team_id: (r.played, r.wins, r.points)
                   for r in tabellen.compute_standings(division_id=division_id)}

        assert nachher == vorher, (
            "Trostrunden-Ergebnis hat die Gruppentabelle verändert: "
            f"{a1.id} {vorher.get(a1.id)} -> {nachher.get(a1.id)}"
        )


def test_gruppenphase_filter_trennt_sauber(app, tournament):
    """Der Filter lässt echte Gruppenspiele durch und hält KO wie Trostgruppe zurück."""
    with app.app_context():
        a1 = _db.session.get(Team, tournament["teams"]["A1"])
        b1 = _db.session.get(Team, tournament["teams"]["B1"])
        division_id = tournament["division_id"]

        gruppenspiele = Match.query.filter(phasen.gruppenphase_filter()).count()

        _trostgruppenspiel(division_id, a1, b1)
        _db.session.add(Match(round_no=100, division_id=division_id, is_ko=True,
                              team1_id=a1.id, team2_id=b1.id,
                              round_label="Viertelfinale 1"))
        # Ein Gruppenspiel ohne Label darf der Filter nicht versehentlich aussortieren.
        _db.session.add(Match(round_no=1, division_id=division_id, is_ko=False,
                              team1_id=a1.id, team2_id=b1.id, round_label=None))
        _db.session.commit()

        assert Match.query.filter(phasen.gruppenphase_filter()).count() == gruppenspiele + 1
