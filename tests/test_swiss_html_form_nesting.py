"""
Regressionstest für einen Bug, der beim manuellen Testen im echten Browser
auffiel: das Popup-Formular zur Uhrzeit-Bearbeitung war innerhalb des
Ergebnis-Formulars verschachtelt. HTML erlaubt kein verschachteltes <form>
- Browser ignorieren das innere <form>-Start-Tag, schließen aber beim
zugehörigen </form> das ÄUSSERE (einzige tatsächlich offene) Formular
vorzeitig. Das machte den "Ergebnisse speichern"-Button faktisch wirkungslos
(kein umschließendes <form> mehr), obwohl Flask's Test-Client (der HTML nie
parst, sondern POSTs direkt simuliert) das nie bemerkt hätte.

Dieser Test bildet exakt das Verhalten der HTML-Parsing-Spec nach (ein
einzelner "aktuell offenes Formular"-Zeiger statt eines Stacks) und prüft,
dass zentrale interaktive Elemente tatsächlich innerhalb eines offenen
Formulars landen.
"""
from html.parser import HTMLParser

from tennis.extensions import db as _db
from tennis.models import Division, Player, Team, Setting


def _make_team(division_id, n):
    p1 = Player(first_name=f"P{n}a", last_name="Test", division_id=division_id)
    p2 = Player(first_name=f"P{n}b", last_name="Test", division_id=division_id)
    _db.session.add_all([p1, p2])
    _db.session.flush()
    team = Team(name=f"Team {n}", division_id=division_id, player1_id=p1.id, player2_id=p2.id)
    _db.session.add(team)
    _db.session.flush()
    return team.id


class _FormNestingParser(HTMLParser):
    """Bildet die HTML5-Parsing-Regel für <form> nach: es gibt genau einen
    'form element pointer'. Ein <form>-Start-Tag wird ignoriert, solange
    bereits eines offen ist; ein </form>-Ende-Tag schließt IMMER das
    aktuell offene Formular (falls eines offen ist) - unabhängig davon,
    ob es zum zuletzt gesehenen Start-Tag "passt"."""

    def __init__(self):
        super().__init__()
        self.form_open = False
        self.button_texts_with_form_state = []  # (text, was_form_open)
        self._in_button = False
        self._button_buffer = ""

    def handle_starttag(self, tag, attrs):
        if tag == "form":
            if not self.form_open:
                self.form_open = True
        elif tag == "button":
            self._in_button = True
            self._button_buffer = ""

    def handle_data(self, data):
        if self._in_button:
            self._button_buffer += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.form_open = False
        elif tag == "button":
            self.button_texts_with_form_state.append((self._button_buffer.strip(), self.form_open))
            self._in_button = False


def test_score_save_button_is_inside_a_form(app, auth_client):
    """'Ergebnisse speichern' muss innerhalb eines (nicht durch fehlerhafte
    Verschachtelung vorzeitig geschlossenen) <form> liegen, sonst tut ein
    echter Klick im Browser nichts."""
    with app.app_context():
        div = Division(name="FormNestingCheck", scoring_format="best_of_3")
        _db.session.add(div)
        _db.session.flush()
        team_ids = [_make_team(div.id, i) for i in range(4)]
        _db.session.add(Setting(key="swiss_rounds", value="3"))
        _db.session.commit()
        division_id = div.id

    with auth_client.session_transaction() as sess:
        sess["division_id"] = division_id

    rv = auth_client.get("/swiss?round=1")
    html = rv.get_data(as_text=True)

    parser = _FormNestingParser()
    parser.feed(html)

    save_button_states = [
        was_open for text, was_open in parser.button_texts_with_form_state
        if text == "Ergebnisse speichern"
    ]
    assert save_button_states, "Button 'Ergebnisse speichern' nicht gefunden"
    assert all(save_button_states), (
        "Der 'Ergebnisse speichern'-Button liegt nicht (mehr) innerhalb eines "
        "offenen <form> - vermutlich ein verschachteltes <form> davor, das "
        "vom Browser das äußere Formular vorzeitig schließt."
    )
