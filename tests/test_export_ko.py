"""Tests für den KO-Teil des Bild-/WhatsApp-Text-Exports (?teil=ko|alles)."""
from datetime import datetime

from tennis.extensions import db as _db
from tennis.models import Match


def _seed(app, tournament):
    """Ein Gruppenspiel und zwei KO-Spiele (Halbfinale, Finale) anlegen."""
    with app.app_context():
        teams, div_id = tournament["teams"], tournament["division_id"]
        _db.session.add_all([
            Match(round_no=1, division_id=div_id, team1_id=teams["A1"], team2_id=teams["A2"],
                  satz1score1=6, satz1score2=4, start_time=datetime(2026, 9, 12, 9, 0), court="1"),
            Match(round_no=101, division_id=div_id, is_ko=True, round_label="Halbfinale 1",
                  team1_id=teams["A1"], team2_id=teams["B2"],
                  start_time=datetime(2026, 9, 13, 10, 0), court="1"),
            Match(round_no=102, division_id=div_id, is_ko=True, round_label="Finale",
                  team1_id=teams["A1"], team2_id=teams["B1"],
                  start_time=datetime(2026, 9, 13, 14, 0), court="1"),
        ])
        _db.session.commit()


def _txt(client, division_id, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"/export/division/{division_id}.txt" + (f"?{query}" if query else "")
    rv = client.get(url)
    assert rv.status_code == 200
    return rv.data.decode("utf-8")


def test_default_export_still_shows_only_the_group_phase(app, auth_client, tournament):
    _seed(app, tournament)
    text = _txt(auth_client, tournament["division_id"])
    assert "Gruppenphase" in text
    assert "KO-Phase" not in text
    assert "Halbfinale" not in text


def test_shared_links_without_teil_are_unchanged(app, auth_client, tournament):
    """Regressionsschutz: bereits verschickte Links dürfen sich nicht verändern."""
    _seed(app, tournament)
    assert _txt(auth_client, tournament["division_id"]) == _txt(
        auth_client, tournament["division_id"], teil="gruppen"
    )


def test_ko_part_shows_ko_rounds_and_no_standings(app, auth_client, tournament):
    _seed(app, tournament)
    text = _txt(auth_client, tournament["division_id"], teil="ko")
    assert "KO-Phase" in text
    assert "Halbfinale" in text
    assert "Finale" in text
    assert "Tabelle" not in text        # KO-Block hat keine Tabellenzeilen
    assert "Gruppe A" not in text


def test_everything_part_contains_both(app, auth_client, tournament):
    _seed(app, tournament)
    text = _txt(auth_client, tournament["division_id"], teil="alles")
    assert "Gruppen & KO" in text
    assert "Gruppe A" in text
    assert "Finale" in text


def test_unknown_teil_falls_back_to_the_group_phase(app, auth_client, tournament):
    _seed(app, tournament)
    assert _txt(auth_client, tournament["division_id"], teil="quatsch") == _txt(
        auth_client, tournament["division_id"]
    )


def test_ko_png_renders_and_has_its_own_filename(app, auth_client, tournament):
    _seed(app, tournament)
    rv = auth_client.get(f"/export/division/{tournament['division_id']}.png?teil=ko")
    assert rv.status_code == 200
    assert rv.mimetype == "image/png"
    assert "-ko.png" in rv.headers["Content-Disposition"]

    ohne = auth_client.get(f"/export/division/{tournament['division_id']}.png")
    assert "-ko.png" not in ohne.headers["Content-Disposition"]


def test_division_without_ko_matches_yields_an_empty_ko_part(app, auth_client, tournament):
    text = _txt(auth_client, tournament["division_id"], teil="ko")
    assert "Noch nichts zu zeigen (KO-Phase)." in text


def test_overview_offers_the_ko_buttons_only_with_ko_matches(app, auth_client, tournament):
    html = auth_client.get("/export/bilder").get_data(as_text=True)
    assert "KO-Bild öffnen" not in html

    _seed(app, tournament)
    html = auth_client.get("/export/bilder").get_data(as_text=True)
    assert "KO-Bild öffnen" in html
    assert "teil=ko" in html
