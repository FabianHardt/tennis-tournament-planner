import pytest

from tennis.extensions import db
from tennis.models import Division, Group, Participation, Player, Team


def _kategorie(client, disziplin, geschlechter):
    d = Division(name="K", discipline=disziplin)
    db.session.add(d)
    db.session.flush()
    for i, g in enumerate(geschlechter):
        p = Player(first_name=f"P{i}", last_name=g or "Ohne", gender=g)
        db.session.add(p)
        db.session.flush()
        db.session.add(Participation(player_id=p.id, division_id=d.id))
    db.session.commit()
    with client.session_transaction() as s:
        s["division_id"] = d.id
    return d.id


def _losen(client):
    return client.post("/teams/auto-draw", follow_redirects=True).get_data(as_text=True)


def _geschlechter(division_id):
    return [p.gender for t in Team.query.filter_by(division_id=division_id)
            for p in (t.player1, t.player2, t.player3) if p]


@pytest.mark.parametrize("disziplin, passend, falsch", [
    ("Herren Doppel", "Mann", "Frau"), ("Damen Doppel", "Frau", "Mann")])
def test_doppel_lost_nur_passendes_geschlecht(auth_client, disziplin, passend, falsch):
    d = _kategorie(auth_client, disziplin, [passend] * 5 + [falsch, None])
    html = _losen(auth_client)
    assert _geschlechter(d) == [passend] * 5
    assert Team.query.count() == 2
    assert f"Passt nicht zu {disziplin} und deshalb nicht dabei: P5 {falsch}." in html
    # einmal in der Meldung, einmal dauerhaft auf der Seite
    assert html.count("Ohne Geschlecht und deshalb nicht dabei: P6 Ohne") == 2


@pytest.mark.parametrize("disziplin, geschlechter", [
    ("Herren Doppel", ["Mann", "Frau", "Frau", None]), ("Damen Doppel", ["Mann"] * 4), (None, ["Mann"])])
def test_unmoegliche_losung_laesst_teams_und_gruppen_stehen(auth_client, disziplin, geschlechter):
    d = _kategorie(auth_client, disziplin, geschlechter)
    p = Player.query.first()
    db.session.add_all([Group(name="A", division_id=d),
                        Team(name="Alt", division_id=d, player1_id=p.id, player2_id=p.id)])
    db.session.commit()
    assert "Mindestens 2 Spieler benötigt." in _losen(auth_client)
    assert [t.name for t in Team.query.all()] == ["Alt"]
    assert Group.query.count() == 1


def test_ohne_disziplin_spielt_das_geschlecht_keine_rolle(auth_client):
    d = _kategorie(auth_client, None, ["Mann", "Frau", None, None])
    html = _losen(auth_client)
    assert len(_geschlechter(d)) == 4
    assert "nicht dabei" not in html
