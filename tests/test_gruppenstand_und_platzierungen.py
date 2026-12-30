"""Gruppenstand im Spielplan und Platzierungen auf der Endrundenseite.

Beides stand früher auf der Seite „Tabelle“. Die Platzierungen müssen dieselben sein
wie in der Siegerehrung, und der Direktvergleich darf nur innerhalb einer Gruppe zählen.
"""
import re

from tennis.wertung import endstand, tabellen
from tennis.extensions import db as _db
from tennis.models import Division, Match, Team


def _spiel(div_id, teams, t1, t2, round_no=1, label=None, sieger=None,
           is_ko=False):
    m = Match(round_no=round_no, division_id=div_id, is_ko=is_ko, round_label=label,
              team1_id=teams[t1], team2_id=teams[t2],
              court="1")
    if sieger == "t1":
        m.satz1score1, m.satz1score2 = 6, 3
        m.satz2score1, m.satz2score2 = 6, 4
    elif sieger == "t2":
        m.satz1score1, m.satz1score2 = 3, 6
        m.satz2score1, m.satz2score2 = 4, 6
    _db.session.add(m)
    return m


def _seite(auth_client, pfad):
    with auth_client.session_transaction() as sess:
        sess.setdefault("division_id", Division.query.first().id)
    rv = auth_client.get(pfad)
    assert rv.status_code == 200
    return rv.data.decode("utf-8")


def test_gruppenstand_steht_mit_punkten_und_differenz_im_spielplan(app, auth_client, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _spiel(div_id, teams, "A2", "A1", sieger="t2")
        _db.session.commit()

    html = _seite(auth_client, "/schedule/board")
    tabellen_html = re.findall(r'<table class="stand">.*?</table>', html, re.S)
    assert len(tabellen_html) == 2, "Je Gruppe ein Stand"
    erste = re.search(r"<tbody>\s*<tr>(.*?)</tr>", tabellen_html[0], re.S).group(1)
    assert [re.sub(r"<[^>]+>", "", z) for z in re.findall(r"<td.*?</td>", erste)] == [
        "1", "Alpha", "1", "2", "+5"]
    assert "direkte Duell" in html


def test_nach_dem_finale_steht_die_platzierung_in_der_endrunde(app, auth_client, tournament):
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _spiel(div_id, teams, "A1", "B1", round_no=102, label="Finale",
               sieger="t2", is_ko=True)
        _db.session.commit()

    html = _seite(auth_client, "/ko")
    kasten = html[html.index("Endgültige Platzierungen"):]
    assert "Echo" in kasten and "Finale: 6:3 / 6:4" in kasten


def test_dieselbe_reihenfolge_wie_in_der_siegerehrung(app, auth_client, tournament):
    """Ein Stand, zwei Seiten – sie dürfen nicht auseinanderlaufen."""
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _spiel(div_id, teams, "A1", "B1", round_no=102, label="Finale",
               sieger="t1", is_ko=True)
        _spiel(div_id, teams, "A2", "B2", round_no=103, label="Spiel um Platz 3",
               sieger="t2", is_ko=True)
        _db.session.commit()
        division = _db.session.get(Division, div_id)
        erwartet = [(e.platz, e.team) for e in endstand.endplatzierungen(division)]

    html = _seite(auth_client, "/ko")
    for platz, team in erwartet:
        assert team in html, f"Platz {platz} fehlt auf der Endrundenseite"
    assert erwartet[0][0] == 1


def test_verlierer_sieht_sein_eigenes_ergebnis(app, auth_client, tournament):
    """Beide Zeilen einer Partie zeigten dasselbe Ergebnis – das des Siegers."""
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        _spiel(div_id, teams, "A1", "B1", round_no=102, label="Finale",
               sieger="t1", is_ko=True)
        _db.session.commit()
        division = _db.session.get(Division, div_id)
        liste = endstand.endplatzierungen(division, mit_verein=False)

    assert [(e.platz, e.ergebnis) for e in liste] == [(1, "6:3 / 6:4"), (2, "3:6 / 4:6")]
    assert "3:6 / 4:6" in _seite(auth_client, "/ko")


def test_ohne_verein_auf_der_oeffentlichen_endrunde(app, auth_client, tournament):
    """Der Verein gehört auf den Ehrungszettel, nicht auf die öffentliche Seite.

    Bei zwei verschiedenen Vereinen setzt `team_mit_verein` die Einzelnamen ein, der
    Turnierbaum darüber zeigt aber weiter den Teamnamen.
    """
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        team = _db.session.get(Team, teams["A1"])
        for spieler in (team.player1, team.player2):
            spieler.club_name = "TC Wiehltal"
        _spiel(div_id, teams, "A1", "B1", round_no=102, label="Finale",
               sieger="t1", is_ko=True)
        _db.session.commit()

    html = _seite(auth_client, "/ko")
    assert "Alpha" in html
    assert "TC Wiehltal" not in html


def test_vorlaeufige_plaetze_erst_nach_dem_ersten_ergebnis(app, auth_client, tournament):
    """Ohne Ergebnis wäre die Reihenfolge nur alphabetisch."""
    div_id, teams = tournament["division_id"], tournament["teams"]
    _spiel(div_id, teams, "A1", "A2", round_no=101, label="Halbfinale 1", sieger="t1", is_ko=True)
    _spiel(div_id, teams, "B1", "B2", round_no=101, label="Halbfinale 2", sieger="t1", is_ko=True)
    erstes = _spiel(div_id, teams, "A3", "B3", round_no=211, label="Trostgruppe 1, Runde 1")
    _spiel(div_id, teams, "A3", "A4", round_no=212, label="Trostgruppe 1, Runde 2")
    _db.session.commit()
    assert "Platzierungen</h2>" not in _seite(auth_client, "/ko")

    erstes.satz1score1, erstes.satz1score2 = 9, 3
    _db.session.commit()
    html = _seite(auth_client, "/ko")
    assert ">Platzierungen</h2>" in html and "Endgültige" not in html
    assert "(vorläufig)" in html and "können sich noch ändern" in html


def test_direktvergleich_zaehlt_nur_innerhalb_der_gruppe(app, auth_client, tournament):
    """Der Fall aus dem Turnier 2026: punktgleich über Gruppengrenzen hinweg.

    Zwei Teams derselben Gruppe holen im Direktvergleich zwangsläufig Punkte
    gegeneinander, ein punktgleiches Team der anderen Gruppe kann das nicht – es
    landete dadurch hinter ihnen, obwohl seine Differenz deutlich besser war.
    """
    with app.app_context():
        div_id, teams = tournament["division_id"], tournament["teams"]
        # Gruppe A: A1 gewinnt hoch gegen A3 und A4 -> 4 Punkte, starke Differenz.
        _spiel(div_id, teams, "A1", "A3", sieger="t1")
        _spiel(div_id, teams, "A1", "A4", sieger="t1")
        _spiel(div_id, teams, "A2", "A3", sieger="t1")
        # Gruppe B: B1 und B2 gewinnen je zwei -> ebenfalls 4 Punkte.
        _spiel(div_id, teams, "B1", "B3", sieger="t1")
        _spiel(div_id, teams, "B1", "B4", sieger="t1")
        _spiel(div_id, teams, "B2", "B3", sieger="t1")
        _spiel(div_id, teams, "B2", "B4", sieger="t1")
        _db.session.commit()

        gruppe_a = [t.id for t in Team.query.filter_by(division_id=div_id).all()
                    if t.name in ("Alpha", "Bravo", "Charlie", "Delta")]
        tabelle = tabellen.compute_standings(division_id=div_id, team_ids=gruppe_a)

    assert tabelle[0].team_name == "Alpha", (
        "Innerhalb der Gruppe entscheidet der Direktvergleich – gegen Teams der "
        "anderen Gruppe darf er gar nicht erst angewandt werden")


def test_ohne_login_erreichbar(client, tournament):
    client.post("/logout")
    with client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    for pfad in ("/schedule/board", "/ko"):
        assert client.get(pfad).status_code == 200


def test_alter_link_auf_die_tabelle_fuehrt_zum_gruppenstand(client, tournament):
    client.post("/logout")
    rv = client.get("/standings")
    assert rv.status_code == 302 and rv.headers["Location"] == "/schedule/board"


def test_tabelle_steht_nirgends_mehr_im_angebot(auth_client, tournament):
    for pfad in ("/", "/config", "/anzeigetafel"):
        html = auth_client.get(pfad).get_data(as_text=True)
        assert "/standings" not in html and "standings_enabled" not in html
