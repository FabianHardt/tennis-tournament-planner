"""Trostrunde und übrige Plätze getrennt, Platzierungstermine nach dem Achtelfinale."""
import re
from datetime import datetime, timedelta

import pytest

from tennis.planung import endrunde
from tennis.wertung import endstand
from tennis.extensions import db as _db
from tennis.models import Division, KoSlot, Match, Team
from tennis.routes.ko import _erzeuge_ko_tableau
from tests.test_ko_bracket_plan import _division_mit_gruppen


def _text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _endrunde(client, division_id):
    with client.session_transaction() as sess:
        sess["division_id"] = division_id
    return client.get("/ko").get_data(as_text=True)


def _tableau(app, n_gruppen, teams_je_gruppe):
    div = _division_mit_gruppen(n_gruppen, teams_je_gruppe)
    with app.test_request_context():
        _erzeuge_ko_tableau(div.id, terminiere_trostgruppen=False)
        _db.session.commit()
    return div


def _alles_spielen(division_id, *bedingungen):
    for m in Match.query.filter(Match.division_id == division_id, *bedingungen):
        m.satz1score1, m.satz1score2, m.satz2score1, m.satz2score2 = 6, 1, 6, 1
    _db.session.commit()


@pytest.mark.parametrize("gruppen,teams,bereich", [
    (2, 4, "Plätze 5–8"), (4, 3, "Plätze 9–12"), (4, 4, "Plätze 9–16")])
def test_trostrunde_steht_einmal_mit_echten_plaetzen(app, auth_client, gruppen, teams, bereich):
    div = _tableau(app, gruppen, teams)
    html = _endrunde(auth_client, div.id)
    text = _text(html)
    assert re.search(rf"Trostrunde[^.]{{0,30}}{bereich}", text)
    assert "Weitere Plätze" not in text and "Gruppenphase Plätze" not in text
    assert 'name="p34_s1_' in html and 'name="p913_s1_' not in html


def test_spielnamen_nennen_dieselben_plaetze_wie_die_ueberschrift(app, auth_client):
    div = _tableau(app, 4, 4)
    text = _text(_endrunde(auth_client, div.id))
    assert text.count("(um Platz 9–16)") >= 4 and "(um Platz 9–12)" not in text


def test_uebrige_teams_bekommen_einen_eigenen_kasten(app, auth_client):
    div = _tableau(app, 4, 5)
    html = _endrunde(auth_client, div.id)
    text = _text(html)
    assert "Plätze 9–16" in text
    assert "Weitere Plätze 17–20" in text
    trost = {m.id for m in Match.query.filter(Match.round_no.between(200, 299))}
    rest = {m.id for m in Match.query.filter(Match.round_no >= 300)}
    assert trost and rest
    assert {int(i) for i in re.findall(r'name="p34_s1_(\d+)_1"', html)} == trost
    assert {int(i) for i in re.findall(r'name="p913_s1_(\d+)_1"', html)} == rest


def test_endgueltige_plaetze_erst_wenn_sie_feststehen(app, auth_client):
    div = _tableau(app, 4, 3)
    assert "Endgültige Platzierungen" not in _text(_endrunde(auth_client, div.id))

    trost = Match.query.filter(Match.division_id == div.id, Match.round_no >= 200).all()
    trost[0].satz1score1, trost[0].satz1score2 = 6, 1
    _db.session.commit()
    assert "Endgültige Platzierungen" not in _text(_endrunde(auth_client, div.id))

    _alles_spielen(div.id, Match.round_no >= 200)
    text = _text(_endrunde(auth_client, div.id))
    kasten = text[text.index("Endgültige Platzierungen"):]
    assert [int(p) for p in re.findall(r"\d+ Platz (\d+)", kasten)][:4] == [9, 10, 11, 12]


def test_trostrunden_endspiel_entscheidet_nicht_die_punkte(app, auth_client):
    """Wer das Endspiel gewinnt, wird Fünfter – auch mit schlechterer Bilanz."""
    div = _tableau(app, 2, 4)
    r1 = Match.query.filter_by(division_id=div.id, round_no=201).order_by(Match.id).all()
    _db.session.add(Match(round_no=202, round_label="Platzierung Finale", division_id=div.id,
                          is_ko=False, team1_id=r1[0].team1_id, team2_id=r1[1].team1_id,
                          satz1score1=9, satz1score2=8))
    _db.session.commit()
    text = _text(_endrunde(auth_client, div.id))
    sieger = _db.session.get(Team, r1[0].team1_id).name
    kasten = text[text.index("Endgültige Platzierungen"):]
    assert re.match(rf"Endgültige Platzierungen\s+5 Platz 5 {re.escape(sieger)} Spiel um Platz 5: 9:8 6 Platz 6",
                    kasten)


def test_siegerehrung_kennt_auch_die_uebrigen_plaetze(app):
    div = _tableau(app, 4, 5)
    _alles_spielen(div.id, Match.round_no >= 300)
    plaetze = [p for p in endstand.endplatzierungen(div) if p.platz >= 17]
    assert [p.platz for p in plaetze] == [17, 18, 19, 20]
    assert not any(p.vorlaeufig for p in plaetze)


# --- Termine nach dem Achtelfinale ---

#: Runde -> Runden, aus denen ihre Teams kommen.
VORRUNDEN = {100: (99,), 101: (100,), 102: (101,), 103: (101,),
             106: (100,), 107: (100,), 104: (106, 107), 105: (106, 107),
             108: (99,), 109: (99,), 110: (99,), 111: (99,),
             112: (108, 109, 110, 111), 113: (108, 109, 110, 111),
             114: (112, 113), 115: (112, 113),
             116: (108, 109, 110, 111), 117: (108, 109, 110, 111),
             118: (116, 117), 119: (116, 117)}


def _reservieren(division_id, plaetze=4):
    start = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    endrunde.reserve_ko_slots(division_id, start, 30, [f"P{i}" for i in range(1, plaetze + 1)],
                           mit_platzierung=True)
    _db.session.commit()
    return KoSlot.query.filter_by(division_id=division_id).all()


@pytest.mark.parametrize("plaetze", [2, 4])
def test_keine_runde_beginnt_vor_dem_ende_ihrer_vorrunde(app, achtelfinale, plaetze):
    slots = _reservieren(achtelfinale, plaetze)
    zeiten = {}
    for s in slots:
        zeiten.setdefault(s.round_no, []).append(s.start_time)
    assert set(VORRUNDEN) <= set(zeiten)
    for runde, vorher in VORRUNDEN.items():
        for v in vorher:
            assert min(zeiten[runde]) >= max(zeiten[v]) + timedelta(minutes=30), (runde, v)


def test_zusammengehoerige_platzierungsspiele_laufen_gleichzeitig(app, achtelfinale):
    zeiten = {s.label: s.start_time for s in _reservieren(achtelfinale, 6)}
    for gruppe in (["Verlierer-VF 1", "Verlierer-VF 2", "Verlierer-VF 3", "Verlierer-VF 4"],
                   ["Platz5-HF1", "Platz5-HF2", "Platz9-HF1", "Platz9-HF2",
                    "Platz13-HF1", "Platz13-HF2"],
                   ["Spiel um Platz 5", "Spiel um Platz 7", "Spiel um Platz 9",
                    "Spiel um Platz 11", "Spiel um Platz 13", "Spiel um Platz 15"]):
        assert len({zeiten[label] for label in gruppe}) == 1, gruppe


def test_jedes_spiel_nach_dem_achtelfinale_bekommt_seinen_termin(auth_client, achtelfinale):
    """Reservierung und tatsächliche Paarungen müssen zusammenpassen, samt Platzhaltern."""
    hinweise = {s.label: (s.team1_hint, s.team2_hint) for s in _reservieren(achtelfinale)}
    with auth_client.session_transaction() as sess:
        sess["division_id"] = achtelfinale
    for _ in range(4):
        daten = {}
        for m in Match.query.filter_by(division_id=achtelfinale):
            if not m.is_completed:
                daten |= {f"s1_{m.id}_1": "6", f"s1_{m.id}_2": "1"}
        auth_client.post("/ko/edit", data=daten)

    spiele = {m.round_label: m for m in Match.query.filter_by(division_id=achtelfinale)}
    assert len(spiele) == 8 + 4 + 2 + 2 + 16
    ohne = [label for label, m in spiele.items() if m.round_no > 99 and not m.start_time]
    assert not ohne
    # Es gewinnt immer Team 1 – daran lassen sich die Platzhalter nachrechnen.
    for label, paar in hinweise.items():
        for seite, hinweis in enumerate(paar):
            art, _, quelle = hinweis.partition(" ")
            if art not in ("Sieger", "Verlierer"):
                continue
            vorher = spiele[quelle]
            soll = vorher.team1_id if art == "Sieger" else vorher.team2_id
            ist = (spiele[label].team1_id, spiele[label].team2_id)[seite]
            assert ist == soll, (label, hinweis)
