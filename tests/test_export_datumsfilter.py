"""Der Bilder-Export hat einen Datumsfilter als Dropdown.

Den Parameter `?datum=` gab es schon, er war aber nirgends sichtbar – man musste ihn
kennen. Die Übersicht bietet ihn jetzt als Auswahl der tatsächlichen Spieltage an und
reicht ihn an Bilder und Texte weiter.
"""
from datetime import datetime

from tennis.extensions import db as _db
from tennis.models import Match


def _seed(app, tournament):
    """Zwei Spieltage: Samstag ein Gruppenspiel, Sonntag das Finale."""
    with app.app_context():
        teams, div_id = tournament["teams"], tournament["division_id"]
        _db.session.add_all([
            Match(round_no=1, division_id=div_id, team1_id=teams["A1"], team2_id=teams["A2"],
                  satz1score1=6, satz1score2=4,
                  start_time=datetime(2026, 9, 12, 9, 0), court="1"),
            Match(round_no=102, division_id=div_id, is_ko=True, round_label="Finale",
                  team1_id=teams["A1"], team2_id=teams["B1"],
                  start_time=datetime(2026, 9, 13, 14, 0), court="1"),
        ])
        _db.session.commit()


def test_dropdown_bietet_die_echten_spieltage_an(app, auth_client, tournament):
    _seed(app, tournament)
    html = auth_client.get("/export/bilder").data.decode("utf-8")

    assert 'name="datum"' in html, "Der Datumsfilter fehlt auf der Übersicht"
    assert "Ganzes Turnier" in html, "Ohne Auswahl muss der ganze Plan möglich bleiben"
    assert 'value="2026-09-12"' in html and "Samstag, 12.09.2026" in html
    assert 'value="2026-09-13"' in html and "Sonntag, 13.09.2026" in html
    assert 'value="2026-09-14"' not in html, "Tage ohne Spiele gehören nicht in die Auswahl"


def test_parameter_sind_neben_dem_filter_dokumentiert(app, auth_client, tournament):
    """Damit man sie beim Basteln eigener Links nicht wieder nachschlagen muss."""
    _seed(app, tournament)
    html = auth_client.get("/export/bilder").data.decode("utf-8")
    assert "?datum=JJJJ-MM-TT" in html
    assert "teil=gruppen|ko|alles" in html


def test_gewaehlter_tag_landet_in_den_bild_links(app, auth_client, tournament):
    _seed(app, tournament)
    html = auth_client.get("/export/bilder?datum=2026-09-13").data.decode("utf-8")

    div_id = tournament["division_id"]
    assert f"/export/division/{div_id}.png?datum=2026-09-13" in html, (
        "Die Bild-URL muss den Filter mittragen, sonst zeigt das Bild wieder alles")
    assert 'value="2026-09-13"\n                selected' in html or "selected" in html


def test_ohne_filter_bleiben_die_links_unveraendert(app, auth_client, tournament):
    """Regressionsschutz: schon verschickte Links dürfen sich nicht ändern."""
    _seed(app, tournament)
    html = auth_client.get("/export/bilder").data.decode("utf-8")
    div_id = tournament["division_id"]
    assert f"/export/division/{div_id}.png\"" in html
    assert "datum=" not in html.split('name="datum"')[1].split("</form>")[1], (
        "Ohne Auswahl darf an den Bild-URLs kein datum-Parameter hängen")


def test_filter_wirkt_auf_den_whatsapp_text(app, auth_client, tournament):
    """Der ausgelieferte Text enthält nur noch den gewählten Tag."""
    _seed(app, tournament)
    div_id = tournament["division_id"]

    sonntag = auth_client.get(f"/export/division/{div_id}.txt?teil=alles&datum=2026-09-13")
    text = sonntag.data.decode("utf-8")
    assert "Finale" in text
    assert "12.09." not in text, "Das Gruppenspiel vom Samstag gehört nicht in den Sonntag"

    samstag = auth_client.get(f"/export/division/{div_id}.txt?teil=alles&datum=2026-09-12")
    assert "13.09." not in samstag.data.decode("utf-8")


def test_unlesbares_datum_zeigt_weiter_alles(app, auth_client, tournament):
    _seed(app, tournament)
    rv = auth_client.get("/export/bilder?datum=quatsch")
    assert rv.status_code == 200
    assert "Ganzes Turnier" in rv.data.decode("utf-8")
