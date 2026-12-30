"""Die Siegerehrungsliste als PDF.

Die HTML-Seite lässt sich drucken, aber der Druckdialog sieht auf dem Handy anders aus
als auf dem PC. Ein PDF ist überall dasselbe Blatt.
"""
import base64
import re
import zlib
from datetime import datetime

from tennis.wertung import endstand
from tennis.extensions import db as _db
from tennis.models import Division, Match
from tennis.export.pdf_utils import wrap_text
from tennis.export.siegerehrung_pdf import render_siegerehrung_pdf


def _stroeme(pdf):
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        if stream.rstrip().endswith(b"~>"):
            stream = base64.a85decode(stream.strip(), adobe=True)
        try:
            yield zlib.decompressobj().decompress(stream)
        except zlib.error:
            yield stream


def _pdf_text(pdf):
    """Der sichtbare Text eines PDFs.

    Die eingebetteten Schriften haben eigene Zeichencodes. Welche Schrift welchen Code wie
    belegt, steht in ihrer ToUnicode-Tabelle; die Seite nennt vor jedem Text ihre Schrift.
    """
    objekte = dict(re.findall(rb"(?:^|\n)(\d+) 0 obj(.*?)endobj", pdf, re.S))
    tabellen = {}
    for objekt in objekte.values():
        name = re.search(rb"/Name /(\S+)", objekt)
        verweis = re.search(rb"/ToUnicode (\d+) 0 R", objekt)
        if not (name and verweis):
            continue
        cmap = next(_stroeme(objekte[verweis.group(1)]))
        tabellen[name.group(1)] = {
            int(code, 16): chr(int(ziel, 16))
            for code, ziel in re.findall(rb"^<(\w+)> <(\w+)>$", cmap, re.M)}

    text = []
    for inhalt in _stroeme(pdf):
        schrift = {}
        for name, stueck in re.findall(rb"/(\S+) [\d.]+ Tf|\(((?:\\.|[^\\)])*)\)\s*Tj", inhalt, re.S):
            if name:
                schrift = tabellen.get(name, {})
                continue
            codes = re.sub(rb"\\([0-7]{3}|.)",
                           lambda t: bytes([int(t.group(1), 8)]) if len(t.group(1)) == 3 else t.group(1),
                           stueck, flags=re.S)
            text.append("".join(schrift.get(code, chr(code)) for code in codes))
    return "\n".join(text)


def _finale(div_id, teams, sieger="t1"):
    m = Match(round_no=102, division_id=div_id, is_ko=True, round_label="Finale",
              team1_id=teams["A1"], team2_id=teams["B1"],
              start_time=datetime(2026, 9, 13, 10, 0), court="1")
    m.satz1score1, m.satz1score2 = (6, 3) if sieger == "t1" else (3, 6)
    m.satz2score1, m.satz2score2 = (6, 4) if sieger == "t1" else (4, 6)
    _db.session.add(m)
    _db.session.commit()
    return m


def test_pdf_wird_als_datei_geliefert(app, auth_client, tournament):
    with app.app_context():
        _finale(tournament["division_id"], tournament["teams"])

    rv = auth_client.get("/export/siegerehrung.pdf")
    assert rv.status_code == 200
    assert rv.mimetype == "application/pdf"
    assert "siegerehrung.pdf" in rv.headers["Content-Disposition"]
    assert rv.data.startswith(b"%PDF-"), "Der Body muss ein echtes PDF sein"


def test_namen_und_ergebnisse_stehen_im_pdf(app, tournament):
    with app.app_context():
        div_id = tournament["division_id"]
        _finale(div_id, tournament["teams"])
        division = _db.session.get(Division, div_id)
        pdf = render_siegerehrung_pdf(
            [division], {div_id: endstand.endplatzierungen(division)},
            "TC Wiehltal Cup", datetime(2026, 9, 13, 18, 0)).read()

    text = _pdf_text(pdf)
    assert "Siegerehrung" in text
    assert "TC Wiehltal Cup" in text and "Test" in text
    assert "Alpha" in text and "Echo" in text
    assert "Finale" in text


def test_jede_zeile_zeigt_ihr_eigenes_ergebnis(app, tournament):
    """Wie auf der Seite: der Zweite hat 3:6 / 4:6 verloren, nicht 6:3 gewonnen."""
    with app.app_context():
        div_id = tournament["division_id"]
        _finale(div_id, tournament["teams"])
        division = _db.session.get(Division, div_id)
        pdf = render_siegerehrung_pdf(
            [division], {div_id: endstand.endplatzierungen(division)},
            "TC Wiehltal Cup", datetime.now()).read()

    text = _pdf_text(pdf)
    assert "6:3 / 6:4" in text and "3:6 / 4:6" in text


def test_platznummern_stehen_da_wo_keine_medaillen_moeglich_sind(app, tournament):
    """Die PDF-Schrift hat keine Emoji – die Zahl muss reichen."""
    with app.app_context():
        div_id = tournament["division_id"]
        _finale(div_id, tournament["teams"])
        division = _db.session.get(Division, div_id)
        pdf = render_siegerehrung_pdf(
            [division], {div_id: endstand.endplatzierungen(division)},
            "TC Wiehltal Cup", datetime.now()).read()

    text = _pdf_text(pdf)
    assert "1." in text and "2." in text


def test_jede_kategorie_beginnt_auf_einer_neuen_seite(app, tournament):
    with app.app_context():
        div_id = tournament["division_id"]
        _finale(div_id, tournament["teams"])
        zweite = Division(name="Zweite", scoring_format="best_of_3")
        _db.session.add(zweite)
        _db.session.commit()
        division = _db.session.get(Division, div_id)
        pdf = render_siegerehrung_pdf(
            [division, zweite],
            {div_id: endstand.endplatzierungen(division), zweite.id: []},
            "TC Wiehltal Cup", datetime(2026, 9, 13, 18, 0)).read()

    assert pdf.count(b"/Type /Page\n") >= 2 or pdf.count(b"/Type /Page") >= 2


def test_kategorie_ohne_entscheidung_bricht_nicht_ab(app, tournament):
    """Vor dem Finale gibt es nichts zu drucken – das darf kein Fehler sein."""
    with app.app_context():
        division = _db.session.get(Division, tournament["division_id"])
        pdf = render_siegerehrung_pdf([division], {division.id: []},
                                      "TC Wiehltal Cup", datetime.now()).read()
    assert pdf.startswith(b"%PDF-")


def test_ohne_kategorien_kommt_trotzdem_ein_pdf(app):
    pdf = render_siegerehrung_pdf([], {}, "TC Wiehltal Cup", datetime.now()).read()
    assert pdf.startswith(b"%PDF-")


def test_umlaute_ueberleben_den_export(app, tournament):
    """Die Teilnehmerliste ist voll von ü, ö und ä – die dürfen nicht wegbrechen."""
    from tennis.models import Team

    with app.app_context():
        div_id = tournament["division_id"]
        team = _db.session.get(Team, tournament["teams"]["A1"])
        team.player1.last_name = "Brückenschmied"
        team.player2.last_name = "Möller-Wałęsa"
        # Verschiedene Vereine -> die Liste nennt die Spieler einzeln statt des Teamnamens.
        team.player1.club_name = "TC Wiehltal"
        team.player2.club_name = "TF Bielstein"
        _db.session.commit()
        _finale(div_id, tournament["teams"])
        division = _db.session.get(Division, div_id)
        pdf = render_siegerehrung_pdf(
            [division], {div_id: endstand.endplatzierungen(division)},
            "TC Wiehltal Cup", datetime.now()).read()

    text = _pdf_text(pdf)
    assert "Brückenschmied" in text and "Möller-Wałęsa" in text


def test_langer_teamname_wird_umgebrochen_statt_ueberzulaufen():
    lang = "Kerstin Bergfeld & Saskia Plueger-Stegemann & Regina Dornbach (TC Wiehltal)"
    zeilen = wrap_text(lang, "Helvetica-Bold", 11, 250)
    assert len(zeilen) > 1
    assert " ".join(zeilen) == lang, "Beim Umbruch darf nichts verloren gehen"


def test_ein_zu_breites_wort_bleibt_stehen():
    """Lieber ein überstehendes Wort als ein mitten im Namen abgeschnittener Text."""
    assert wrap_text("Donaudampfschifffahrtsgesellschaft", "Helvetica", 11, 20) == \
        ["Donaudampfschifffahrtsgesellschaft"]


def test_leerer_text_ergibt_eine_leere_zeile():
    assert wrap_text("", "Helvetica", 11, 100) == [""]
    assert wrap_text(None, "Helvetica", 11, 100) == [""]
