"""Tests für den Bild-/WhatsApp-Text-Export der Gruppenphase."""
from datetime import datetime
from io import BytesIO

from PIL import Image

from tennis.export import export_render
from tennis.export.export_render import DivisionExport, GroupBlock, MatchLine, StandingLine
from tennis.extensions import db as _db
from tennis.models import Match, Team


def _seed_matches(app, tournament):
    """Zwei Gruppenspiele mit Ergebnis, Termin und Platz anlegen."""
    with app.app_context():
        teams = tournament["teams"]
        div_id = tournament["division_id"]
        _db.session.add_all([
            Match(round_no=1, division_id=div_id, team1_id=teams["A1"], team2_id=teams["A2"],
                  satz1score1=6, satz1score2=4, satz2score1=6, satz2score2=3,
                  start_time=datetime(2026, 9, 12, 9, 0), court="3"),
            Match(round_no=1, division_id=div_id, team1_id=teams["B1"], team2_id=teams["B2"],
                  start_time=datetime(2026, 9, 12, 10, 30), court="1"),
        ])
        _db.session.commit()


def test_png_export_returns_image(app, auth_client, tournament):
    _seed_matches(app, tournament)
    rv = auth_client.get(f"/export/division/{tournament['division_id']}.png")

    assert rv.status_code == 200
    assert rv.headers["Content-Type"] == "image/png"
    assert rv.data.startswith(b"\x89PNG")
    img = Image.open(BytesIO(rv.data))
    assert img.width > 0 and img.height > 0


def test_png_two_columns_is_wider_and_shorter(app, auth_client, tournament):
    _seed_matches(app, tournament)
    base = f"/export/division/{tournament['division_id']}.png"
    one = Image.open(BytesIO(auth_client.get(base + "?cols=1").data))
    two = Image.open(BytesIO(auth_client.get(base + "?cols=2").data))

    assert two.width > one.width
    assert two.height < one.height


def test_text_export_structure_and_line_width(app, auth_client, tournament):
    _seed_matches(app, tournament)
    rv = auth_client.get(f"/export/division/{tournament['division_id']}.txt")

    assert rv.status_code == 200
    assert rv.headers["Content-Type"] == "text/plain; charset=utf-8"
    text = rv.data.decode("utf-8")

    assert "Test" in text
    assert "Gruppe A" in text and "Gruppe B" in text
    assert "```" in text
    for line in text.splitlines():
        assert len(line) <= export_render.MAX_TEXT_WIDTH, f"Zeile zu lang: {line!r}"


def test_export_contains_no_court_information(app, auth_client, tournament):
    _seed_matches(app, tournament)
    text = auth_client.get(f"/export/division/{tournament['division_id']}.txt").data.decode("utf-8")

    assert "Platz" not in text


def test_export_is_identical_for_anonymous_visitors(app, auth_client, tournament):
    _seed_matches(app, tournament)
    path = f"/export/division/{tournament['division_id']}.txt"
    logged_in = auth_client.get(path).data

    # In tests/conftest.py gilt jeder Client als eingeloggt - erst das Logout
    # erzeugt einen echten anonymen Request.
    auth_client.post("/logout")
    anonymous = auth_client.get(path)

    assert anonymous.status_code == 200
    assert anonymous.data == logged_in


def test_unknown_division_returns_404(auth_client, tournament):
    assert auth_client.get("/export/division/999999.png").status_code == 404
    assert auth_client.get("/export/division/999999.txt").status_code == 404


def test_group_without_teams_still_renders(app, auth_client, tournament):
    with app.app_context():
        for team in Team.query.filter_by(division_id=tournament["division_id"]).all():
            team.group_id = None
        _db.session.commit()

    rv = auth_client.get(f"/export/division/{tournament['division_id']}.png")
    assert rv.status_code == 200
    assert rv.data.startswith(b"\x89PNG")

    text = auth_client.get(f"/export/division/{tournament['division_id']}.txt").data.decode("utf-8")
    assert "Noch keine Teams zugeordnet." in text


def test_renderers_handle_empty_division():
    empty = DivisionExport(tournament_name="T", division_name="D", division_color="#26c6da")

    png = export_render.render_division_image(empty)
    assert png.startswith(b"\x89PNG")
    assert "Noch keine Gruppen eingeteilt." in export_render.render_division_text(empty)


def test_long_pairing_wraps_instead_of_being_cut_off():
    """Echte 3er-Teams passen nie in eine Zeile - der Gegner darf nicht wegfallen."""
    short = MatchLine("Runde 1", "Sa 12.09. 09:00", "Alpha", "Bravo", "")
    long = MatchLine("Runde 1", "Sa 12.09. 09:00",
                     "Johann Kowalik & Reinhard Kramer & Bernd Vossler",
                     "Thomas Hasselbrink & Theo Langenaue", "")

    assert export_render._pair_lines(short) == ["Alpha – Bravo"]

    lines = export_render._pair_lines(long)
    assert len(lines) == 2
    assert lines[0] == long.team1
    assert long.team2 in lines[1]
    max_w = export_render.PAIR_COL_W - export_render.CELL_PAD
    font = export_render._load_font(*export_render._F_MATCH)
    for line in lines:
        assert export_render._text_w(export_render._PROBE, line, font) <= max_w


def test_schrift_kommt_aus_dem_paket():
    """Mit einer Systemschrift passt die Spalte lokal und läuft im Container über."""
    assert export_render._load_font(16).path.endswith("export/schriften/Montserrat-Normal.ttf")
    assert export_render._load_font(*export_render._F_TITLE).path.endswith("Montserrat-Titel.ttf")


def test_real_world_team_names_fit_the_table_column():
    """Reale 3er-Teams aus dem Turnier duerfen in der Tabelle nicht gekuerzt werden."""
    names = [
        "Gerd Brückenschmied & Michael Kramer & Fabian Lorenz",
        "Dieter Tannhofer & Gerd Eschenfeld & Günther Reber",
        "Johann Kowalik & Reinhard Kramer & Bernd Vossler",
    ]
    font = export_render._load_font(*export_render._F_TD)
    max_w = export_render.TEAM_COL_W - export_render.CELL_PAD
    for name in names:
        width = export_render._text_w(export_render._PROBE, name, font)
        assert width <= max_w, f"{name!r} braucht {width:.0f}px, Spalte bietet {max_w}px"


def test_round_label_drops_redundant_group_prefix(app, auth_client, tournament):
    with app.app_context():
        teams = tournament["teams"]
        _db.session.add(Match(round_no=1, division_id=tournament["division_id"],
                              team1_id=teams["A1"], team2_id=teams["A2"],
                              round_label="Gruppe A, Runde 1",
                              start_time=datetime(2026, 9, 12, 9, 0)))
        _db.session.commit()

    text = auth_client.get(f"/export/division/{tournament['division_id']}.txt").data.decode("utf-8")

    assert "Gruppe A, Runde 1" not in text, "Die Gruppe steht bereits in der Überschrift"
    assert "Runde 1" in text


def test_long_team_names_do_not_break_text_width():
    rows = [StandingLine(rank=1, team="Ein sehr langer Doppel-Teamname zum Testen",
                         played=3, wins=2, losses=1, points=4,
                         games_for=30, games_against=25, diff=5)]
    matches = [MatchLine(round_label="Runde 1", when="Sa 12.09. 09:00",
                         team1="Ein sehr langer Doppel-Teamname",
                         team2="Noch ein ziemlich langer Teamname",
                         score="6:4 / 6:3")]
    data = DivisionExport(
        tournament_name="T", division_name="D", division_color="#26c6da",
        groups=[GroupBlock(name="Gruppe A", rows=rows, matches=matches)],
    )

    for line in export_render.render_division_text(data).splitlines():
        assert len(line) <= export_render.MAX_TEXT_WIDTH, f"Zeile zu lang: {line!r}"
