"""Der Zeitplan-Block der KO-Seite darf keine verschachtelten Formulare erzeugen.

Die Termin- und Platzfelder in den Tabellen gehören per HTML5-`form`-Attribut zu einem
Formular außerhalb der Tabellenzelle. Würde stattdessen ein <form> um die Zeile gelegt,
ignorierte der Browser das innere Start-Tag und die Buttons sendeten an die falsche Action.

Verwandt: tests/test_schedule_html_form_nesting.py und tests/test_swiss_html_form_nesting.py.
"""
from datetime import datetime
from html.parser import HTMLParser

from tennis.extensions import db as _db
from tennis.models import KoSlot, Match


class _FormTiefe(HTMLParser):
    """Zählt, ob je ein <form> geöffnet wird, während schon eines offen ist."""

    def __init__(self):
        super().__init__()
        self.offen = 0
        self.verschachtelt = False

    def handle_starttag(self, tag, attrs):
        if tag == "form":
            if self.offen:
                self.verschachtelt = True
            self.offen += 1

    def handle_endtag(self, tag):
        if tag == "form" and self.offen:
            self.offen -= 1


def _ko_seite(auth_client, app, tournament):
    with app.app_context():
        _db.session.add(Match(
            round_no=101, division_id=tournament["division_id"], is_ko=True,
            round_label="Halbfinale 1",
            team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"],
            start_time=datetime(2026, 8, 15, 10, 0), court="Platz 1",
        ))
        _db.session.add(KoSlot(
            division_id=tournament["division_id"], round_no=102, label="Finale",
            start_time=datetime(2026, 8, 16, 15, 0), court="Platz 1",
            team1_hint="Sieger Halbfinale 1", team2_hint="Sieger Halbfinale 2",
        ))
        _db.session.commit()
    rv = auth_client.get("/ko")
    assert rv.status_code == 200
    return rv.get_data(as_text=True)


def test_ko_page_has_no_nested_forms(auth_client, app, tournament):
    parser = _FormTiefe()
    parser.feed(_ko_seite(auth_client, app, tournament))
    assert not parser.verschachtelt, "Auf der KO-Seite steckt ein <form> in einem <form>."


def test_ko_page_offers_reserve_plan_and_correction(auth_client, app, tournament):
    html = _ko_seite(auth_client, app, tournament)
    assert "/ko/slots/reserve" in html
    assert "/ko/plan" in html
    assert "/ko/slot/" in html          # Slot bearbeiten/löschen
    assert "/edit_time" in html         # Termin eines echten KO-Spiels korrigieren
