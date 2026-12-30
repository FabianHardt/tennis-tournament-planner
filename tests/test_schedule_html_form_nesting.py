"""Jeder Button im Zeitplan-Block muss an seine eigene Route senden.

Im Planungsformular steckte ein zweites <form> ("Zeitplan entfernen"). HTML
erlaubt keine verschachtelten Formulare: Browser ignorieren das innere
Start-Tag komplett. Der Button gehört dadurch zum äußeren Formular und
sendet an dessen action — "Zeitplan entfernen" hätte also den Zeitplan neu
gesetzt statt ihn zu löschen. Zusätzlich hätte die Pflichtfeld-Prüfung des
äußeren Formulars zugeschlagen.

Der Flask-Testclient bemerkt so etwas nie, weil er POSTs direkt simuliert,
statt HTML zu parsen. Deshalb hier ein Parser, der die HTML5-Regel für
<form> nachbildet (ein einzelner "form element pointer" statt eines Stacks).

Verwandt: test_swiss_html_form_nesting.py für dieselbe Falle auf der
Swiss-Seite.
"""
from html.parser import HTMLParser


class _ButtonActionParser(HTMLParser):
    """Ordnet jedem <button> die Action zu, die ein Browser tatsächlich nutzt.

    HTML5 kennt genau einen "form element pointer": ein <form>-Start-Tag wird
    ignoriert, solange bereits eines offen ist, und ein </form> schließt immer
    das aktuell offene Formular. Ein `formaction` am Button schlägt die Action
    des Formulars.
    """

    def __init__(self):
        super().__init__()
        self.offene_action = None
        self.buttons = []          # (text, wirksame_action)
        self._im_button = False
        self._puffer = ""
        self._button_action = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            if self.offene_action is None:
                self.offene_action = a.get("action", "")
        elif tag == "button":
            self._im_button = True
            self._puffer = ""
            self._button_action = a.get("formaction") or self.offene_action

    def handle_data(self, data):
        if self._im_button:
            self._puffer += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.offene_action = None
        elif tag == "button":
            self.buttons.append((self._puffer.strip(), self._button_action))
            self._im_button = False


def _action_fuer(html, text_teil):
    parser = _ButtonActionParser()
    parser.feed(html)
    treffer = [(t, a) for t, a in parser.buttons if text_teil in t]
    assert treffer, f"Button '{text_teil}' nicht gefunden"
    return treffer[0][1]


def test_jeder_zeitplan_button_sendet_an_seine_eigene_route(auth_client, app, tournament):
    html = auth_client.get("/schedule").get_data(as_text=True)

    erwartet = {
        "Zeitplan setzen": "/schedule/plan",
        "Alle Kategorien auslosen": "/schedule/plan-all",
        "Zeitplan entfernen": "/schedule/plan/clear",
        "Spielplan erzeugen": "/schedule/generate",
        "Zurücksetzen": "/schedule/reset",
    }
    for beschriftung, route in erwartet.items():
        action = _action_fuer(html, beschriftung)
        assert action == route, (
            f"Button '{beschriftung}' sendet an '{action}' statt an '{route}'. "
            f"Typische Ursache: ein verschachteltes <form>, dessen Start-Tag der "
            f"Browser ignoriert, sodass der Button zum äußeren Formular gehört."
        )


def test_kein_verschachteltes_form_auf_der_spielplanseite(auth_client, app, tournament):
    """Ein <form>-Start-Tag, während bereits eines offen ist, ist ungültig."""
    html = auth_client.get("/schedule").get_data(as_text=True)

    class _Nesting(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tiefe = 0
            self.verschachtelt = 0

        def handle_starttag(self, tag, attrs):
            if tag == "form":
                if self.tiefe > 0:
                    self.verschachtelt += 1
                self.tiefe += 1

        def handle_endtag(self, tag):
            if tag == "form" and self.tiefe > 0:
                self.tiefe -= 1

    p = _Nesting()
    p.feed(html)
    assert p.verschachtelt == 0, f"{p.verschachtelt} verschachtelte <form>-Elemente gefunden"
