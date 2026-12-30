"""Endrunde: Paarungen von Hand, gescheiterte Terminierung und die große Trostrunde."""
from datetime import datetime

import pytest

from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, Team
from tests.conftest import plaetze
from tests.test_ko_bracket_plan import _division_mit_gruppen
from tests.test_ko_start_termine_und_warnung import FORMULAR, _aktiv, _gruppenphase

BEGINN = datetime(2026, 8, 15, 10)


def _text(antwort):
    return antwort.get_data(as_text=True)


# --- Paarungen von Hand ---

@pytest.fixture
def viertelfinale(auth_client, vier_gruppen_division):
    div = vier_gruppen_division()
    div.ko_grundlage = "unberührt"
    db.session.commit()
    _aktiv(auth_client, div)
    return div.id


def _paarungen(division_id):
    db.session.expire_all()
    spiele = Match.query.filter_by(division_id=division_id, is_ko=True).order_by(Match.id)
    return [(m.id, m.team1_id, m.team2_id) for m in spiele]


def _auswahl(division_id, **ersetzt):
    """Formular mit den jetzigen Teams; `erstes` und `zweites` ersetzen die Teams im ersten Spiel."""
    daten = {}
    for mid, team1, team2 in _paarungen(division_id):
        daten |= {f"team1_{mid}": team1, f"team2_{mid}": team2}
    erstes_spiel = _paarungen(division_id)[0][0]
    for feld, seite in (("erstes", 1), ("zweites", 2)):
        if feld in ersetzt:
            daten[f"team{seite}_{erstes_spiel}"] = ersetzt[feld]
    return {k: v for k, v in daten.items() if v is not None}


def _team(name, division_id, **felder):
    vorlage = Team.query.first()
    team = Team(name=name, division_id=division_id, player1_id=vorlage.player1_id,
                player2_id=vorlage.player2_id, **felder)
    db.session.add(team)
    db.session.commit()
    return team.id


def _lehnt_ab(client, division_id, daten, meldung):
    vorher = _paarungen(division_id)
    assert meldung in _text(client.post("/ko/reassign", data=daten, follow_redirects=True))
    assert _paarungen(division_id) == vorher
    assert db.session.get(Division, division_id).ko_grundlage == "unberührt"


@pytest.mark.parametrize("wert", ["", "abc", None])
def test_ungueltige_auswahl_wird_abgelehnt(auth_client, viertelfinale, wert):
    _lehnt_ab(auth_client, viertelfinale, _auswahl(viertelfinale, zweites=wert), "Ungültige Team-Auswahl")


def test_nur_teams_aus_der_gruppenphase_der_kategorie(auth_client, viertelfinale):
    andere = Division(name="Andere")
    db.session.add(andere)
    db.session.flush()
    gruppe = db.session.get(Team, _paarungen(viertelfinale)[0][1]).group_id
    for team in (_team("Ohne Gruppe", viertelfinale), _team("Fremd", andere.id, group_id=gruppe), 999999):
        _lehnt_ab(auth_client, viertelfinale, _auswahl(viertelfinale, zweites=team), "nur Teams aus der Gruppenphase")


def test_team_spielt_nicht_gegen_sich_selbst(auth_client, viertelfinale):
    erstes = _paarungen(viertelfinale)[0][1]
    _lehnt_ab(auth_client, viertelfinale, _auswahl(viertelfinale, zweites=erstes), "nicht zweimal dasselbe Team")


def test_team_steht_nur_einmal_in_der_ersten_runde(auth_client, viertelfinale):
    doppelt = db.session.get(Team, _paarungen(viertelfinale)[1][1])
    _lehnt_ab(auth_client, viertelfinale, _auswahl(viertelfinale, zweites=doppelt.id),
              f"Mehrfach ausgewählt: {doppelt.name}")


def test_mit_ergebnis_bleibt_das_tableau_gesperrt(auth_client, viertelfinale):
    spiele = Match.query.filter_by(division_id=viertelfinale, is_ko=True).order_by(Match.id).all()
    spiele[-1].satz1score1, spiele[-1].satz1score2 = 6, 1
    spiele[-1].satz2score1, spiele[-1].satz2score2 = 6, 2
    db.session.commit()
    (_, a1, a2), (_, b1, b2) = _paarungen(viertelfinale)[:2]
    daten = _auswahl(viertelfinale, zweites=b2) | {f"team2_{spiele[1].id}": a2}
    _lehnt_ab(auth_client, viertelfinale, daten, "nicht mehr geändert werden")


def test_ausgeschiedenes_team_laesst_sich_einsetzen(auth_client, viertelfinale):
    gruppe = db.session.get(Team, _paarungen(viertelfinale)[0][1]).group_id
    nachruecker = _team("Dritter", viertelfinale, group_id=gruppe)
    vorher = _paarungen(viertelfinale)
    auth_client.post("/ko/reassign", data=_auswahl(viertelfinale, zweites=nachruecker))
    assert _paarungen(viertelfinale) == [(vorher[0][0], vorher[0][1], nachruecker), *vorher[1:]]


def test_ohne_ko_spiele_gibt_es_nichts_anzupassen(auth_client, tournament):
    assert "keine KO-Spiele" in _text(auth_client.post("/ko/reassign", follow_redirects=True))


# --- KO-Start, wenn die Terminierung scheitert ---

@pytest.fixture
def startklar(auth_client):
    div = _division_mit_gruppen(4, 2)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    plaetze()
    return div.id


def _unmoeglicher_finaltermin(division_id):
    """Das Finale beginnt mit der Endrunde, für die Runden davor ist kein Platz."""
    db.session.get(Division, division_id).finale_start = BEGINN
    db.session.commit()


def _termine():
    db.session.expire_all()
    spiele = {m.round_label: (m.start_time, m.court) for m in Match.query.filter_by(is_ko=True)}
    return spiele, {s.label: (s.start_time, s.court) for s in KoSlot.query}


def _alles():
    db.session.expire_all()
    return [[tuple(getattr(z, s.key) for s in modell.__table__.columns)
             for z in modell.query.order_by(modell.id)] for modell in (Match, KoSlot, Division)]


def _start(client, **extra):
    return _text(client.post("/ko/start", data={**FORMULAR, **extra}, follow_redirects=True))


ARTEN = pytest.mark.parametrize("art", [{}, {"alle_kategorien": "on"}, {"gleichmaessig": "on"}],
                                ids=["einzeln", "alle", "gleichmaessig"])


@ARTEN
def test_paarungen_uebernehmen_die_reservierten_termine(auth_client, startklar, art):
    auth_client.post("/ko/slots/reserve", data=FORMULAR)
    _, reserviert = _termine()
    assert {"Viertelfinale 1", "Halbfinale 1", "Finale"} <= set(reserviert)
    _unmoeglicher_finaltermin(startklar)

    assert "die Terminierung ist gescheitert" in _start(auth_client, **art)

    spiele, slots = _termine()
    assert set(spiele) == {f"Viertelfinale {n}" for n in range(1, 5)}
    assert spiele | slots == reserviert and not set(spiele) & set(slots)


@ARTEN
def test_ohne_reservierung_bleiben_die_paarungen_ohne_termin(auth_client, startklar, art):
    _unmoeglicher_finaltermin(startklar)
    assert "die Terminierung ist gescheitert" in _start(auth_client, **art)
    spiele, slots = _termine()
    assert len(spiele) == 4 and set(spiele.values()) == {(None, None)} and not slots


@ARTEN
@pytest.mark.parametrize("schon_gestartet", [False, True])
def test_gescheiterte_vorschau_speichert_nichts(auth_client, startklar, schon_gestartet, art):
    if schon_gestartet:
        _start(auth_client)
    _unmoeglicher_finaltermin(startklar)
    vorher = _alles()
    seite = _start(auth_client, vorschau="1", **art)
    assert "Finaltermin" in seite and "Paarungen wurden angelegt" not in seite
    assert _alles() == vorher


# --- Trostrunde mit vier Spielen in der ersten Runde ---

def _einzeln(client, spiele, siegseite):
    for m_id in spiele:
        punkte = (9, 4) if siegseite[m_id] == 1 else (4, 9)
        client.post(f"/match/{m_id}", data={"satz1score1": punkte[0], "satz1score2": punkte[1]})


def _gesammelt(client, spiele, siegseite):
    daten = {}
    for m_id in spiele:
        punkte = (9, 4) if siegseite[m_id] == 1 else (4, 9)
        daten |= {f"p34_s1_{m_id}_1": punkte[0], f"p34_s1_{m_id}_2": punkte[1], f"result_type_{m_id}": "normal"}
    client.post("/ko/plate34/edit", data=daten)


def _runde(nummer):
    db.session.expire_all()
    return Match.query.filter_by(round_no=nummer).order_by(Match.id).all()


@pytest.mark.parametrize("trage_ein", [_einzeln, _gesammelt])
def test_grosse_trostrunde_laeuft_bis_zu_den_letzten_beiden_spielen(auth_client, trage_ein):
    div = _division_mit_gruppen(4, 4)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    auth_client.post("/ko/generate")

    def spiele_runde(nummer, seiten):
        """Trägt alle Spiele der Runde ein und liefert (Sieger, Verlierer) je Spiel."""
        spiele = [(m.id, m.team1_id, m.team2_id) for m in _runde(nummer)]
        assert len(spiele) == len(seiten)
        siegseite = {m_id: seite for (m_id, _, _), seite in zip(spiele, seiten)}
        ids = list(siegseite)
        trage_ein(auth_client, ids[:-1], siegseite)
        assert not _runde(nummer + 1), "die nächste Runde kommt erst nach dem letzten Spiel"
        trage_ein(auth_client, ids[-1:], siegseite)
        folge = [m.id for m in _runde(nummer + 1)]
        trage_ein(auth_client, ids, siegseite)
        assert [m.id for m in _runde(nummer + 1)] == folge, "erneutes Speichern legt nichts doppelt an"
        return [(t1, t2) if s == 1 else (t2, t1) for (_, t1, t2), s in zip(spiele, seiten)]

    def paarungen(nummer):
        return [(m.round_label, m.team1_id, m.team2_id) for m in _runde(nummer)]

    (s1, v1), (s2, v2), (s3, v3), (s4, v4) = spiele_runde(201, (1, 2, 2, 1))
    assert paarungen(202) == [("Platzierung R2 – 1", s1, s3), ("Platzierung R2 – 2", s2, s4),
                              ("Platzierung R2 – 3", v1, v3), ("Platzierung R2 – 4", v2, v4)]

    (ss1, sv1), (ss2, sv2), (vs1, vv1), (vs2, vv2) = spiele_runde(202, (2, 1, 1, 2))
    # Acht Teams stehen im Viertelfinale, die Trostrunde spielt also ab Platz 9.
    assert paarungen(203) == [("Platzierung Finale", ss1, ss2), ("Spiel um Platz 11", sv1, sv2),
                              ("Spiel um Platz 13", vs1, vs2), ("Spiel um Platz 15", vv1, vv2)]

    spiele_runde(203, (1, 1, 2, 2))
    assert not _runde(204)


@pytest.mark.parametrize("gruppen", [4, 8])
def test_teams_einer_gruppe_treffen_sich_in_der_trostrunde_erst_im_finale_wieder(auth_client, gruppen):
    div = _division_mit_gruppen(gruppen, 4)
    _gruppenphase(div)
    _aktiv(auth_client, div)
    auth_client.post("/ko/generate")
    gruppe = {t.id: t.group_id for t in Team.query}

    def gewinnt(m):
        """Die beiden Teams aus der ersten Gruppe gewinnen immer, das bringt sie am frühesten zusammen."""
        return 2 if gruppe[m.team2_id] == erste_gruppe else 1

    erste_gruppe = min(gruppe.values())
    nummer = 201
    while not any(m.round_label == "Platzierung Finale" for m in _runde(nummer)):
        spiele = _runde(nummer)
        assert spiele and all(gruppe[m.team1_id] != gruppe[m.team2_id] for m in spiele)
        _gesammelt(auth_client, [m.id for m in spiele], {m.id: gewinnt(m) for m in spiele})
        nummer += 1
    finale = _runde(nummer)[0]
    assert gruppe[finale.team1_id] == gruppe[finale.team2_id] == erste_gruppe
