"""„Ändern / Tauschen“: Vorschläge, Bestätigung und gemeinsames Speichern."""
import re
from datetime import date, datetime, time, timedelta

import pytest

from tennis.extensions import db
from tennis.models import Division, KoSlot, Match, PlayerAvailability, SwissMatch, Team
from tennis.planung.tauschvorschlaege import Verschiebung, freie_termine, tauschpartner
from tennis.planung.terminpruefung import Plan
from tests.conftest import plaetze
from tests.test_terminpruefung import _ergebnis, _setze

#: Weit genug weg, dass die Route die Termine nicht als vergangen aussortiert.
TAG = date.today() + timedelta(days=30)
JETZT = datetime.combine(TAG, time(0, 0)) - timedelta(days=5)


def um(stunde, minute=0, tag=0):
    return datetime.combine(TAG + timedelta(days=tag), time(stunde, minute))


@pytest.fixture
def plan(tournament):
    plaetze("Platz 1, Platz 2")
    _setze(tournament_daily_start_time="09:00", tournament_daily_end_time="18:00",
           tournament_start_date=TAG.isoformat(), tournament_end_date=(TAG + timedelta(days=1)).isoformat())
    did, t = tournament["division_id"], tournament["teams"]

    def spiel(a, b, beginn, platz):
        m = Match(round_no=1, division_id=did, team1_id=t[a], team2_id=t[b], start_time=beginn, court=platz)
        db.session.add(m)
        return m

    eintraege = {
        "a12": spiel("A1", "A2", um(10), "Platz 1"),
        "a34": spiel("A3", "A4", um(10), "Platz 2"),
        "b12": spiel("B1", "B2", um(11), "Platz 1"),
        "b34": spiel("B3", "B4", um(14), "Platz 1"),
        "a13": spiel("A1", "A3", um(9, tag=1), "Platz 1"),
    }
    db.session.commit()
    return eintraege


def _kann(m, **zeiten):
    db.session.add(PlayerAvailability(player_id=m.team1.player1_id, date=TAG, **zeiten))
    db.session.commit()


def _partner(m, jetzt=JETZT):
    return tauschpartner(Plan(), m, jetzt)


def _frei(m, jetzt=JETZT):
    return freie_termine(Plan(), m, jetzt)


# --- Tauschpartner -----------------------------------------------------------------------------

def test_naechste_spiele_zuerst_reiner_platztausch_zuletzt(plan):
    partner, grund = _partner(plan["a12"])
    # Mit a13 geht es nicht: A3 spielte dann um 10 Uhr doppelt.
    assert partner == [plan["b12"], plan["b34"], plan["a34"]] and grund is None


def test_hoechstens_fuenf(plan, tournament):
    t = tournament["teams"]
    for i in range(4):
        db.session.add(Match(round_no=2, division_id=tournament["division_id"], team1_id=t["B1"], team2_id=t["B3"],
                             start_time=um(10 + 2 * i, tag=1), court="Platz 2"))
    db.session.commit()
    assert len(_partner(plan["a12"])[0]) == 5


def test_verfuegbarkeit_zaehlt_fuer_beide_spiele(plan):
    _kann(plan["a12"], available_until=time(12))
    _kann(plan["b12"], available_from=time(11))
    assert _partner(plan["a12"])[0] == [plan["a34"]]


def test_andere_kategorie_und_reservierung(plan, tournament):
    andere = Division(name="Mixed")
    db.session.add(andere)
    db.session.flush()
    slot = KoSlot(division_id=andere.id, round_no=101, label="Halbfinale 1", start_time=um(12), court="Platz 2")
    db.session.add(slot)
    db.session.commit()
    assert slot in _partner(plan["b12"])[0]


def test_kein_tausch_mit_gespielten_oder_vergangenen(plan):
    _ergebnis(plan["b12"])
    assert plan["b12"] not in _partner(plan["a12"])[0]
    assert plan["a12"] not in _partner(plan["b34"], jetzt=um(10, 30))[0]
    assert "schon vorbei" in _partner(plan["a12"], jetzt=um(10, 30))[1]


def test_grund_ohne_partner(plan):
    _kann(plan["a12"], available_from=time(10), available_until=time(11))
    for m in (plan["a34"], plan["a13"]):
        db.session.delete(m)
    db.session.commit()
    partner, grund = _partner(plan["a12"])
    assert partner == [] and "jemand kann dann nicht" in grund
    plan["a12"].start_time = None
    db.session.commit()
    assert "noch keinen Termin" in _partner(plan["a12"])[1]


# --- Freie Termine -----------------------------------------------------------------------------

def test_freie_termine_sind_nah_frei_und_verschieden(plan):
    m = plan["b12"]
    frei, grund = _frei(m)
    assert grund is None and len(frei) == 5
    assert frei[0] == (um(11), "Platz 2")
    assert all(b.date() == TAG for b, _p in frei)
    verschoben = [b for b, _p in frei[1:]]
    assert all(abs(x - y) >= timedelta(minutes=30) for x in verschoben for y in verschoben if x != y)
    p = Plan()
    assert all(not (e := p.pruefe({m: termin})).gesperrt and not e.warnungen for termin in frei)


def test_freie_termine_ohne_bisherigen_termin(plan):
    plan["b12"].start_time = plan["b12"].court = None
    db.session.commit()
    assert _frei(plan["b12"])[0][0] == (um(9), "Platz 1")


def test_freie_termine_liegen_in_der_zukunft(plan):
    assert all(b >= um(13, 10) for b, _p in _frei(plan["a12"], jetzt=um(13, 10))[0])
    assert "Zukunft" in _frei(plan["a12"], jetzt=um(20, tag=1))[1]


def test_ausweichen_auf_den_naechsten_tag(plan):
    _kann(plan["b12"], available_until=time(0))
    assert {b.date() for b, _p in _frei(plan["b12"])[0]} == {TAG + timedelta(days=1)}


def test_grund_ohne_freien_termin(plan):
    for tag in (0, 1):
        db.session.add(PlayerAvailability(player_id=plan["b12"].team1.player1_id, date=TAG + timedelta(days=tag),
                                          available_until=time(0)))
    db.session.commit()
    plan["b12"].start_time = None
    db.session.commit()
    frei, grund = _frei(plan["b12"])
    assert frei == [] and "jemand kann dann nicht" in grund
    plaetze("")
    assert "keine Plätze" in _frei(plan["b12"])[1]


# --- Seite -------------------------------------------------------------------------------------

def _pfad(m):
    return f"/termin/spiel/{m.id}"


def _felder(html):
    return dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"',
                           html[html.index("Noch ist nichts gespeichert"):]))


def test_tausch_erst_nach_bestaetigung(plan, auth_client):
    a12, b12 = plan["a12"], plan["b12"]
    seite = auth_client.get(_pfad(a12) + "?next=/schedule").get_data(as_text=True)
    assert f'value="spiel-{b12.id}"' in seite
    html = auth_client.post(_pfad(a12), data={"mit": f"spiel-{b12.id}", "next": "/schedule"}).get_data(as_text=True)
    assert html.count("Bisher:") == html.count("Neu:") == 2
    db.session.expire_all()
    assert a12.start_time == um(10)

    rv = auth_client.post(_pfad(a12), data=_felder(html))
    assert rv.status_code == 302 and rv.headers["Location"].endswith("/schedule")
    db.session.expire_all()
    assert (a12.start_time, b12.start_time) == (um(11), um(10))


def test_tausch_mit_platz(plan, auth_client):
    a12, a34 = plan["a12"], plan["a34"]
    html = auth_client.post(_pfad(a12), data={"mit": f"spiel-{a34.id}"}).get_data(as_text=True)
    auth_client.post(_pfad(a12), data=_felder(html))
    db.session.expire_all()
    assert (a12.court, a34.court) == ("Platz 2", "Platz 1")


@pytest.mark.parametrize("dazwischen", ["verlegt", "belegt", "ergebnis"])
def test_plan_aendert_sich_vor_dem_bestaetigen(plan, auth_client, dazwischen):
    """Dann wird keines der beiden Spiele gespeichert."""
    a12, b34 = plan["a12"], plan["b34"]
    felder = _felder(auth_client.post(_pfad(a12), data={"mit": f"spiel-{b34.id}"}).get_data(as_text=True))
    if dazwischen == "verlegt":
        b34.start_time = um(15)
    elif dazwischen == "belegt":
        plan["a13"].start_time = um(14)
        plan["a13"].court = "Platz 2"
    else:
        _ergebnis(b34)
    db.session.commit()
    vorher = b34.start_time
    html = auth_client.post(_pfad(a12), data=felder, follow_redirects=True).get_data(as_text=True)
    assert ("Der Plan hat sich inzwischen geändert" if dazwischen == "verlegt" else "Nicht gespeichert.") in html
    db.session.expire_all()
    assert (a12.start_time, b34.start_time) == (um(10), vorher)


def test_verschieben_und_entfernen(plan, auth_client):
    a12 = plan["a12"]
    for datum, uhrzeit, platz, neu in ((TAG.isoformat(), "16:00", "Platz 2", um(16)), ("", "", "", None)):
        html = auth_client.post(_pfad(a12), data={
            "start_date": datum, "start_time": uhrzeit, "court": platz}).get_data(as_text=True)
        assert "So speichern?" in html
        auth_client.post(_pfad(a12), data=_felder(html))
        db.session.expire_all()
        assert (a12.start_time, a12.court) == (neu, platz or None)


@pytest.mark.parametrize("mit", ["spiel-", "quatsch", "spiel-²", "selbst", "ohne-termin"])
def test_unsinniger_tauschpartner(plan, auth_client, mit):
    a12, b12 = plan["a12"], plan["b12"]
    b12.start_time = None
    db.session.commit()
    wert = {"selbst": f"spiel-{a12.id}", "ohne-termin": f"spiel-{b12.id}"}.get(mit, mit)
    assert auth_client.post(_pfad(a12), data={"mit": wert}).status_code == 302
    db.session.expire_all()
    assert a12.start_time == um(10)


def test_unbekannte_eintraege(plan, auth_client):
    assert auth_client.get("/termin/quatsch/1").status_code == 404
    assert auth_client.get("/termin/spiel/9999").status_code == 404
    assert auth_client.post(_pfad(plan["a12"]), data={"mit": "spiel-9999"}).status_code == 404


def test_spiel_mit_ergebnis_hat_keine_seite(plan, auth_client):
    _ergebnis(plan["a12"])
    assert auth_client.get(_pfad(plan["a12"])).status_code == 302


def test_knopf_an_jedem_offenen_spiel(plan, tournament, auth_client):
    _setze(swiss_enabled="true", freizeit_enabled="true")
    did, t = tournament["division_id"], tournament["teams"]
    swiss = SwissMatch(round_no=1, division_id=did, team1_id=t["A1"], team2_id=t["B1"])
    halb = Match(round_no=101, round_label="Halbfinale 1", is_ko=True, division_id=did, team1_id=t["A1"],
                 team2_id=t["B2"])
    slot = KoSlot(division_id=did, round_no=102, label="Finale", start_time=um(17), court="Platz 1")
    spieler = [db.session.get(Team, t[k]).player1_id for k in ("A1", "A2", "B1", "B2")]
    from tennis.models import FreizeitMatch
    frei = FreizeitMatch(round_no=1, division_id=did, team1_player1_id=spieler[0], team1_player2_id=spieler[1],
                         team2_player1_id=spieler[2], team2_player2_id=spieler[3])
    db.session.add_all([swiss, halb, slot, frei])
    db.session.commit()
    ziele = {"/schedule": f"/termin/spiel/{plan['a12'].id}?", "/swiss?round=1": f"/termin/swiss/{swiss.id}?",
             "/freizeit?round=1": f"/termin/freizeit/{frei.id}?"}
    for seite, link in ziele.items():
        assert link in auth_client.get(seite).get_data(as_text=True), seite
    ko = auth_client.get("/ko").get_data(as_text=True)
    assert f"/termin/spiel/{halb.id}?" in ko and f"/termin/reservierung/{slot.id}?" in ko
    for m in (plan["a12"], swiss, frei):
        _ergebnis(m)
    for seite, link in ziele.items():
        assert link not in auth_client.get(seite).get_data(as_text=True), seite
    auth_client.post("/logout")
    for seite in ("/schedule", "/swiss?round=1", "/ko"):
        assert "/termin/" not in auth_client.get(seite).get_data(as_text=True)


# --- Mit den folgenden Runden verschieben --------------------------------------------------------

@pytest.fixture
def endrunde(plan, tournament):
    """Viertelfinale 10 Uhr, danach zwei Halbfinals und das Finale, jeweils mit 15 Minuten Pause."""
    _setze(tournament_ko_pause="15")
    did, t = tournament["division_id"], tournament["teams"]
    for m in plan.values():
        db.session.delete(m)
    vf = Match(round_no=100, is_ko=True, division_id=did, team1_id=t["A1"], team2_id=t["B4"],
               round_label="Viertelfinale 1", start_time=um(10), court="Platz 1")

    def slot(runde, label, beginn, platz, *wartet_auf):
        s = KoSlot(division_id=did, round_no=runde, label=label, start_time=beginn, court=platz,
                   team1_hint=wartet_auf[0], team2_hint=wartet_auf[1])
        db.session.add(s)
        return s

    eintraege = {
        "vf": vf,
        "hf1": slot(101, "Halbfinale 1", um(11, 15), "Platz 1", "Sieger Viertelfinale 1", "1. Gruppe X"),
        "hf2": slot(101, "Halbfinale 2", um(11, 15), "Platz 2", "1. Gruppe Y", "2. Gruppe Y"),
        "finale": slot(102, "Finale", um(12, 30), "Platz 1", "Sieger Halbfinale 1", "Sieger Halbfinale 2"),
    }
    db.session.add(vf)
    db.session.commit()
    return eintraege


def _ketten(m, jetzt=JETZT):
    return Verschiebung(Plan(), m, jetzt).vorschlaege()


def test_folgespiele_ruecken_nach(endrunde):
    e = endrunde
    _kann(e["vf"], available_from=time(12, 0))
    assert e["vf"] not in [m for m, _platz in _frei(e["vf"])[0]] and _partner(e["vf"])[0] == []
    ketten, grund = _ketten(e["vf"])
    assert grund is None and len(ketten) == 3
    # Halbfinale 2 wartet nicht auf das Viertelfinale und bleibt.
    assert ketten[0] == {e["vf"]: (um(12), "Platz 1"), e["hf1"]: (um(13, 15), "Platz 1"),
                         e["finale"]: (um(14, 30), "Platz 1")}
    for kette in ketten:
        pruefung = Plan().pruefe(kette)
        assert pruefung.gesperrt == [] and pruefung.warnungen == []


def test_nur_betroffene_folgespiele_ruecken_nach(endrunde):
    """Vor dem Finale ist genug Luft: Es behält seinen Termin."""
    e = endrunde
    e["finale"].start_time = um(16)
    db.session.commit()
    _kann(e["vf"], available_from=time(12, 0))
    assert _ketten(e["vf"])[0][0] == {e["vf"]: (um(12), "Platz 1"), e["hf1"]: (um(13, 15), "Platz 1")}


def test_folgespiel_weicht_belegtem_platz_aus(endrunde, tournament):
    e, t = endrunde, tournament["teams"]
    _kann(e["vf"], available_from=time(12, 0))
    db.session.add(Match(round_no=1, division_id=tournament["division_id"], team1_id=t["A3"], team2_id=t["A4"],
                         start_time=um(13), court="Platz 1"))
    db.session.commit()
    assert _ketten(e["vf"])[0][0][e["hf1"]] == (um(13, 15), "Platz 2")


def test_angekuendigtes_finale_bleibt(endrunde, tournament):
    e = endrunde
    _kann(e["vf"], available_from=time(12, 0))
    db.session.get(Division, tournament["division_id"]).finale_start = um(12, 30)
    db.session.commit()
    ketten, grund = _ketten(e["vf"])
    assert ketten == [] and "Finales ist angekündigt" in grund


def test_verschieben_mit_folge_ueber_die_seite(endrunde, auth_client):
    e = endrunde
    _kann(e["vf"], available_from=time(12, 0))
    pfad = f"/termin/spiel/{e['vf'].id}"
    seite = auth_client.get(pfad).get_data(as_text=True)
    assert "Mit den folgenden Runden verschieben" in seite and "Dann Halbfinale 1" in seite
    daten = {"mit_folge": "1", "start_date": TAG.isoformat(), "start_time": "12:00", "court": "Platz 1"}
    seite = auth_client.post(pfad, data=daten).get_data(as_text=True)
    assert "So speichern?" in seite and "Finale" in seite and e["vf"].start_time == um(10)
    daten["bestaetigt"] = re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]

    # Inzwischen belegt jemand den Platz des Finales: erst wieder zeigen, nicht speichern.
    e["hf2"].start_time, e["hf2"].court = um(14, 30), "Platz 1"
    db.session.commit()
    seite = auth_client.post(pfad, data=daten).get_data(as_text=True)
    assert "Der Plan hat sich inzwischen geändert" in seite
    db.session.refresh(e["vf"])
    assert e["vf"].start_time == um(10)

    daten["bestaetigt"] = re.search(r'name="bestaetigt" value="(\w+)"', seite)[1]
    seite = auth_client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
    assert "3 Termine verschoben." in seite
    assert [e[k].start_time for k in ("vf", "hf1", "finale")] == [um(12), um(13, 15), um(15, 45)]


def test_unmoegliche_verschiebung_wird_nicht_gespeichert(endrunde, auth_client):
    e = endrunde
    _kann(e["vf"], available_from=time(12, 0))
    pfad = f"/termin/spiel/{e['vf'].id}"
    for uhrzeit in ("10:30", "08:00", "quatsch"):
        seite = auth_client.post(pfad, follow_redirects=True, data={
            "mit_folge": "1", "start_date": TAG.isoformat(), "start_time": uhrzeit, "court": "Platz 1"})
        assert "Nicht gespeichert" in seite.get_data(as_text=True) and e["vf"].start_time == um(10)


def test_gruppenspiel_bietet_keine_verschiebung_mit_folge(plan, auth_client):
    seite = auth_client.get(f"/termin/spiel/{plan['a12'].id}").get_data(as_text=True)
    assert "Mit den folgenden Runden" not in seite


@pytest.mark.parametrize("ohne_termin", ["vf", "hf1"])
def test_verschieben_mit_folge_ohne_bisherigen_termin(endrunde, auth_client, ohne_termin):
    e = endrunde
    e[ohne_termin].start_time = None
    db.session.commit()
    assert auth_client.get(f"/termin/spiel/{e['vf'].id}").status_code == 200
    for kette in _ketten(e["vf"])[0]:
        assert Plan().pruefe(kette).gesperrt == []
