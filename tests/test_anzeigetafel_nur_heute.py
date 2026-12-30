"""Die Anzeigetafel zeigt nur den laufenden Spieltag.

Am Samstag interessiert niemanden mehr, was am Donnerstag passiert ist. Die Tabellen
weiter unten auf der Tafel tragen weiterhin den Gesamtstand über alle Tage.
"""
import re
from datetime import datetime, timedelta

from tennis.extensions import db as _db
from tennis.models import Match


def _spiel(division_id, t1, t2, start_time, court, score=None, round_no=1):
    m = Match(round_no=round_no, division_id=division_id, is_ko=False,
              team1_id=t1, team2_id=t2, start_time=start_time, court=court,
              round_label=f"Gruppe A, Runde {round_no}")
    if score:
        m.satz1score1, m.satz1score2 = score
        m.result_entered_at = start_time
    _db.session.add(m)
    return m


def test_nur_der_heutige_spieltag_erscheint(client, app, tournament):
    heute = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0)
    vorgestern = heute - timedelta(days=2)
    with app.app_context():
        teams = tournament["teams"]
        did = tournament["division_id"]
        _spiel(did, teams["A1"], teams["A2"], vorgestern, "Platz 1", (9, 2))
        _spiel(did, teams["A3"], teams["A4"], heute, "Platz 2", (9, 4), round_no=2)
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert '<span class="satz">4</span>' in html, "Der heutige Spieltag fehlt"
    assert '<span class="satz">2</span>' not in html, "Ein vergangener Spieltag ist noch zu sehen"


def test_ohne_spiele_heute_zeigt_den_naechstliegenden_tag(client, app, tournament):
    """Ruhetag oder vor Turnierbeginn: die Tafel bleibt nicht leer."""
    vorgestern = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0) \
        - timedelta(days=2)
    with app.app_context():
        teams = tournament["teams"]
        _spiel(tournament["division_id"], teams["A1"], teams["A2"],
               vorgestern, "Platz 1", (9, 2))
        _db.session.commit()

    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert f"{vorgestern:%d.%m.%Y}" in html, (
        "Ohne Spiele am heutigen Tag sollte der nächstliegende Spieltag einspringen")


def test_gesamtstand_bleibt_ueber_alle_tage(client, app, tournament):
    """Die Tabellen zählen weiterhin alle Tage, nicht nur den heutigen."""
    heute = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0)
    vorgestern = heute - timedelta(days=2)
    with app.app_context():
        teams = tournament["teams"]
        did = tournament["division_id"]
        # Zwei Siege für A1 an verschiedenen Tagen
        _spiel(did, teams["A1"], teams["A2"], vorgestern, "Platz 1", (9, 2))
        _spiel(did, teams["A1"], teams["A3"], heute, "Platz 2", (9, 1), round_no=2)
        _db.session.commit()

        from tennis.wertung import tabellen
        tabelle = {r.team_id: r for r in tabellen.compute_standings(division_id=did)}
        assert tabelle[teams["A1"]].wins == 2, (
            "Der Gesamtstand muss beide Tage enthalten")

    html = client.get("/anzeigetafel").get_data(as_text=True)
    zeile = html[html.index('<tr class="erster">'):].split("</tr>")[0]
    assert re.findall(r"<td>([\d:]+)</td>", zeile) == ["1", "2", "4", "2:0"]
