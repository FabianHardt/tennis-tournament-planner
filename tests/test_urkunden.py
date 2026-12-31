"""Urkunden: wer eine bekommt, was darauf steht und dass alles auf das Blatt passt."""
from datetime import date
from io import BytesIO

import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tennis.einstellungen import setze_einstellung
from tennis.export import logo, urkunden_pdf
from tennis.export.urkunden_pdf import Urkunde, render_urkunden_pdf
from tennis.extensions import db as _db
from tennis.models import Division, Match, Player, Team
from tennis.wertung.phasen import RESTPLAETZE_AB
from tests.test_siegerehrung_pdf import _pdf_text


def _spiel(tournament, label, team1, team2, runde=102, ergebnis=(6, 3), is_ko=True):
    m = Match(round_no=runde, division_id=tournament["division_id"], is_ko=is_ko, round_label=label,
              team1_id=tournament["teams"][team1], team2_id=tournament["teams"][team2])
    if ergebnis:
        m.satz1score1, m.satz1score2 = m.satz2score1, m.satz2score2 = ergebnis
    _db.session.add(m)
    _db.session.commit()
    return m


@pytest.fixture()
def finale(tournament):
    return _spiel(tournament, "Finale", "A1", "B1")


def _pdf(client, tournament, *plaetze, **weitere):
    return client.get("/export/urkunden.pdf", query_string={
        "platz": [f"{tournament['division_id']}-{p}" for p in plaetze], **weitere})


def _seiten(pdf):
    return pdf.count(b"/Type /Page\n")


def test_jeder_spieler_bekommt_eine_eigene(auth_client, tournament, finale):
    setze_einstellung("tournament_name", "Muster-Cup")
    setze_einstellung("tournament_start_date", "2026-09-10")
    setze_einstellung("tournament_end_date", "2026-09-13")
    _db.session.commit()

    rv = _pdf(auth_client, tournament, 1, 2)
    assert rv.mimetype == "application/pdf"
    assert "urkunden.pdf" in rv.headers["Content-Disposition"]
    assert _seiten(rv.data) == 4
    text = _pdf_text(rv.data)
    for erwartet in ("Anna Alpha1", "Bob Alpha2", "Iris Echo1", "1. Platz", "2. Platz",
                     "Muster-Cup", "Test", "13.09.2026", "Turnierleitung"):
        assert erwartet in text


def test_eine_gemeinsame_je_team(auth_client, tournament, finale):
    rv = _pdf(auth_client, tournament, 1, je="team")
    assert _seiten(rv.data) == 1
    text = _pdf_text(rv.data)
    assert "Anna Alpha1" in text and "Bob Alpha2" in text and "Iris" not in text


def test_im_einzel_steht_nur_ein_name(auth_client, tournament, finale):
    _db.session.get(Division, tournament["division_id"]).discipline = "Einzel"
    _db.session.commit()
    rv = _pdf(auth_client, tournament, 1)
    assert _seiten(rv.data) == 1
    assert "Bob" not in _pdf_text(rv.data)


def test_nur_eine_kategorie(auth_client, tournament, finale):
    zweite = Division(name="Zweite", scoring_format="best_of_3")
    _db.session.add(zweite)
    _db.session.flush()
    teams = []
    for name in ("Xaver", "Yann"):
        spieler = Player(first_name=name, last_name="Muster", division_id=zweite.id)
        _db.session.add(spieler)
        _db.session.flush()
        teams.append(Team(name=name, division_id=zweite.id, player1_id=spieler.id, player2_id=spieler.id))
    _db.session.add_all(teams)
    _db.session.flush()
    _db.session.add(Match(round_no=102, division_id=zweite.id, is_ko=True, round_label="Finale",
                          team1_id=teams[0].id, team2_id=teams[1].id,
                          satz1score1=6, satz1score2=0, satz2score1=6, satz2score2=0))
    _db.session.commit()

    wahl = [f"{tournament['division_id']}-1", f"{zweite.id}-1"]
    alle = _pdf_text(auth_client.get("/export/urkunden.pdf", query_string={"platz": wahl}).data)
    assert "Anna Alpha1" in alle and "Xaver Muster" in alle
    eine = _pdf_text(auth_client.get("/export/urkunden.pdf",
                                     query_string={"platz": wahl, "kategorie": zweite.id}).data)
    assert "Anna" not in eine and "Xaver Muster" in eine


def test_seite_nennt_offene_plaetze(auth_client, tournament, finale):
    html = auth_client.get("/export/urkunden").get_data(as_text=True)
    div_id = tournament["division_id"]
    assert f'value="{div_id}-1" checked' in html and f'value="{div_id}-2" checked' in html
    assert "3. Platz: noch nicht entschieden" in html
    assert f'value="{div_id}-3"' not in html


def test_vorlaeufige_plaetze_werden_genannt_aber_nicht_gedruckt(auth_client, tournament):
    from tennis.wertung import endstand

    _spiel(tournament, "Halbfinale 1", "A1", "B2", runde=101)
    _spiel(tournament, "Halbfinale 2", "B1", "A2", runde=101)
    _spiel(tournament, "Rest", "A3", "B3", runde=RESTPLAETZE_AB, is_ko=False)
    _spiel(tournament, "Rest", "A3", "B4", runde=RESTPLAETZE_AB, is_ko=False, ergebnis=None)
    division = _db.session.get(Division, tournament["division_id"])
    vorlaeufig = [e.platz for e in endstand.endplatzierungen(division) if e.vorlaeufig]
    assert vorlaeufig

    html = auth_client.get("/export/urkunden").get_data(as_text=True)
    assert "noch vorläufig, wird nicht gedruckt" in html
    assert f'value="{division.id}-{vorlaeufig[0]}"' not in html

    rv = _pdf(auth_client, tournament, vorlaeufig[0])
    assert rv.status_code == 302
    assert "steht nicht mehr fest" in auth_client.get(rv.headers["Location"]).get_data(as_text=True)


def test_ohne_auswahl_kommt_ein_hinweis(auth_client, tournament, finale):
    rv = auth_client.get("/export/urkunden.pdf", follow_redirects=True)
    assert "mindestens einen Platz" in rv.get_data(as_text=True)


def test_ohne_anmeldung_gesperrt(auth_client, tournament, finale):
    auth_client.post("/logout")
    rv = _pdf(auth_client, tournament, 1)
    assert rv.status_code == 302 and "/login" in rv.headers["Location"]


def _bild(format="PNG", groesse=(1200, 400), **angaben):
    puffer = BytesIO()
    Image.new("RGB", groesse, "navy").save(puffer, format, **angaben)
    return puffer.getvalue()


def _hochladen(client, inhalt, name="logo.png", **felder):
    return client.post("/config", data={"logo": (BytesIO(inhalt), name), **felder},
                       follow_redirects=True).get_data(as_text=True)


def test_logo_hochladen_drucken_entfernen(auth_client, tournament, finale):
    ohne = _pdf(auth_client, tournament, 1).data
    assert b"/Subtype /Image" not in ohne
    assert "Soll das Vereinslogo" in auth_client.get("/export/urkunden").get_data(as_text=True)

    html = _hochladen(auth_client, _bild(), tournament_name="Muster-Cup")
    assert "Hinterlegtes Vereinslogo" in html
    assert Image.open(BytesIO(logo.logo_png())).size == (600, 200)
    assert b"/Subtype /Image" in _pdf(auth_client, tournament, 1).data
    assert "Soll das Vereinslogo" not in auth_client.get("/export/urkunden").get_data(as_text=True)

    auth_client.post("/config", data={"tournament_name": "Muster-Cup"})
    assert logo.logo_png(), "Speichern ohne neue Datei behält das Logo"
    auth_client.post("/config", data={"logo_entfernen": "on"})
    assert logo.logo_png() is None


def test_logo_verliert_versteckte_angaben(auth_client, tournament):
    exif = Image.Exif()
    exif[0x010F] = "Geheimkamera"
    _hochladen(auth_client, _bild("JPEG", exif=exif), "logo.jpg")
    assert b"Geheimkamera" not in logo.logo_png()
    assert not Image.open(BytesIO(logo.logo_png())).getexif()


@pytest.mark.parametrize("inhalt,meldung", [
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "PNG- oder JPG-Datei"),
    (_bild()[:200], "PNG- oder JPG-Datei"),
    (_bild("GIF"), "PNG- oder JPG-Datei"),
    (b"x" * (logo.MAX_BYTES + 1), "höchstens 5 MB"),
    (_bild(groesse=(8000, 5001)), "zu viele Bildpunkte"),
], ids=["svg", "abgeschnitten", "gif", "zu gross", "zu viele Pixel"])
def test_unbrauchbares_logo_aendert_das_alte_nicht(auth_client, tournament, inhalt, meldung):
    _hochladen(auth_client, _bild())
    vorher = logo.logo_png()
    assert meldung in _hochladen(auth_client, inhalt)
    assert logo.logo_png() == vorher


@pytest.mark.parametrize("bild", [None, _bild()], ids=["ohne Logo", "mit Logo"])
def test_lange_namen_und_drei_spieler_passen_auf_eine_seite(monkeypatch, bild):
    zeilen = []

    class Blatt(canvas.Canvas):
        def drawCentredString(self, x, y, text, *args, **kwargs):
            breite = self.stringWidth(text, self._fontname, self._fontsize)
            # Unterlängen und Versalhöhe der Montserrat, mit etwas Luft
            zeilen.append((x - breite / 2, x + breite / 2, y - 0.25 * self._fontsize, y + 0.75 * self._fontsize))
            super().drawCentredString(x, y, text, *args, **kwargs)

    monkeypatch.setattr(urkunden_pdf.canvas, "Canvas", Blatt)
    pdf = render_urkunden_pdf(
        [Urkunde("Mixed Doppel der Altersklasse 50 und älter, zusammen mindestens 110 Jahre", 12,
                 ["Maximiliane-Charlotte Oberhuber-Freifrau von Musterhausen-Beispielstein",
                  "Jörg Müller", "Wanda Wałęsa"])],
        "Offene Stadtmeisterschaften im Tennis-Doppel des Tennisclubs Musterhausen am See 2026",
        date(2026, 9, 13), bild).read()

    assert _seiten(pdf) == 1
    assert all(links >= 59 and rechts <= A4[0] - 59 for links, rechts, _, _ in zeilen)
    for (_, _, unten, _), (_, _, _, oben) in zip(zeilen, zeilen[1:]):
        assert oben <= unten, "Zeilen überlappen"
    assert zeilen[-1][2] > 110
    text = _pdf_text(pdf)
    assert "Wanda Wałęsa" in text and "Jörg Müller" in text
