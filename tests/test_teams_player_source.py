"""Die Team-Seite muss Spieler über ihre Teilnahme finden.

`Player.division_id` stammt aus der Zeit vor der Mehrfach-Teilnahme. Die
Routen `add_participation`/`remove_participation` pflegen es nicht mit —
wer eine Teilnahme über die Oberfläche in eine andere Kategorie verschiebt,
lässt das Altfeld also auf der alten Kategorie stehen.

Die Team-Seite filterte genau danach. Folge: verschobene Spieler tauchten in
der Auswahlliste der Zielkategorie nicht auf, und selbst mit passender ID
lehnte `teams_create` sie mit "Spieler gehören nicht zur aktiven Kategorie"
ab. Sie waren damit nirgends mehr einem Team zuzuordnen.
"""
from tennis.extensions import db as _db
from tennis.models import Division, Participation, Player, Team


def _verschobener_spieler(app, von_division, nach_division, vorname):
    """Spieler mit Teilnahme in `nach_division`, aber Altfeld auf `von_division`."""
    with app.app_context():
        p = Player(first_name=vorname, last_name="Verschoben",
                   division_id=von_division, gender="Frau")
        _db.session.add(p)
        _db.session.flush()
        _db.session.add(Participation(player_id=p.id, division_id=nach_division,
                                      status="active"))
        _db.session.commit()
        return p.id


def _zweite_division(app):
    with app.app_context():
        d = Division(name="Ziel", scoring_format="best_of_3")
        _db.session.add(d)
        _db.session.commit()
        return d.id


def test_verschobener_spieler_steht_zur_auswahl(auth_client, app, tournament):
    quelle = tournament["division_id"]
    ziel = _zweite_division(app)
    pid = _verschobener_spieler(app, quelle, ziel, "Anna")

    with auth_client.session_transaction() as sess:
        sess["division_id"] = ziel

    html = auth_client.get("/teams").get_data(as_text=True)
    assert "Anna Verschoben" in html, (
        "Spieler mit Teilnahme in dieser Kategorie muss in der Auswahlliste stehen, "
        "auch wenn das Altfeld Player.division_id noch auf die alte zeigt"
    )


def test_verschobener_spieler_kann_ins_team(auth_client, app, tournament):
    quelle = tournament["division_id"]
    ziel = _zweite_division(app)
    p1 = _verschobener_spieler(app, quelle, ziel, "Berta")
    p2 = _verschobener_spieler(app, quelle, ziel, "Clara")

    with auth_client.session_transaction() as sess:
        sess["division_id"] = ziel

    rv = auth_client.post("/teams/create",
                          data={"player1": str(p1), "player2": str(p2), "team_name": ""},
                          follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        team = Team.query.filter_by(division_id=ziel).first()
        assert team is not None, "Team wurde nicht angelegt"
        assert {team.player1_id, team.player2_id} == {p1, p2}


def test_fremder_spieler_wird_weiter_abgelehnt(auth_client, app, tournament):
    """Die Zugehörigkeitsprüfung darf nicht einfach wegfallen."""
    quelle = tournament["division_id"]
    ziel = _zweite_division(app)
    drin = _verschobener_spieler(app, quelle, ziel, "Dora")

    with app.app_context():
        fremd = Player(first_name="Emil", last_name="Fremd",
                       division_id=quelle, gender="Frau")
        _db.session.add(fremd)
        _db.session.commit()
        fremd_id = fremd.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = ziel

    rv = auth_client.post("/teams/create",
                          data={"player1": str(drin), "player2": str(fremd_id)},
                          follow_redirects=True)
    assert "gehören nicht zur aktiven Kategorie" in rv.get_data(as_text=True)

    with app.app_context():
        assert Team.query.filter_by(division_id=ziel).count() == 0


def test_altfeld_ohne_teilnahme_funktioniert_weiter(auth_client, app, tournament):
    """Altdatensätze ohne Participation dürfen nicht verschwinden."""
    division_id = tournament["division_id"]
    with app.app_context():
        p = Player(first_name="Frieda", last_name="Altbestand",
                   division_id=division_id, gender="Frau")
        _db.session.add(p)
        _db.session.commit()

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    html = auth_client.get("/teams").get_data(as_text=True)
    assert "Frieda Altbestand" in html
