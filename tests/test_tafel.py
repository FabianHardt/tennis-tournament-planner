"""Auswahl und Reihenfolge der Folien auf der Anzeigetafel."""
import re
from collections import Counter
from datetime import timedelta
from pathlib import Path

import pytest

from tennis.anzeige import tafel
from tennis.extensions import db as _db
from tennis.models import Division, KoSlot, Match, Setting


@pytest.fixture()
def spiel(tournament, mittag):
    def anlegen(a, b, minuten=None, score=None, **felder):
        felder = {"round_no": 1, "division_id": tournament["division_id"], **felder}
        m = Match(team1_id=tournament["teams"][a], team2_id=tournament["teams"][b],
                  start_time=None if minuten is None else mittag + timedelta(minutes=minuten), **felder)
        if score:
            m.satz1score1, m.satz1score2 = m.satz2score1, m.satz2score2 = score
            m.result_entered_at = mittag + timedelta(minutes=minuten or 0)
        _db.session.add(m)
        _db.session.commit()
        return m
    return anlegen


def _ko(runde, name, **felder):
    return {"round_no": runde, "is_ko": True, "round_label": name, **felder}


def _typen(**kwargs):
    return [f["typ"] for f in tafel.folien(**kwargs)]


def _zeilen(typ, **kwargs):
    return [z for f in tafel.folien(**kwargs) if f["typ"] == typ for z in f["zeilen"]]


def test_jetzt_und_gleich_kommt_nach_drei_anderen_folien_wieder(spiel):
    for i in range(5):
        spiel("A1", "A2", -60 - i, (6, i))
    spiel("A3", "A4", 30)
    # Zwei Folien Ergebnisse, zwei Gruppen, einmal Rund ums Turnier.
    assert _typen() == ["jetzt", "ergebnisse", "ergebnisse", "tabelle", "jetzt", "tabelle", "zahlen"]


def test_ohne_offene_spiele_laufen_die_uebrigen_folien(spiel):
    spiel("A1", "A2", -60, (6, 1))
    assert _typen() == ["ergebnisse", "tabelle", "tabelle", "zahlen"]


def test_fehlende_ergebnisse_fuellen_die_tafel_nicht(spiel):
    _db.session.add(Setting(key="tournament_courts", value="Platz 1, Platz 2"))
    for minuten in (-180, -120, -60, -10):
        spiel("A1", "A2", minuten)
    assert [z["zeit"] for z in _zeilen("jetzt")] == ["11:00", "11:50"]


def test_vergangener_spieltag_zeigt_kein_laufendes_spiel(spiel):
    spiel("A1", "A2", -3 * 24 * 60)
    assert "jetzt" not in _typen()


def test_jedes_ergebnis_steht_hoechstens_einmal_da(spiel):
    for nr, (a, b) in enumerate((("A1", "B2"), ("B1", "A2")), start=1):
        spiel(a, b, -120, (6, nr), **_ko(101, f"Halbfinale {nr}"))
    for i in range(8):
        spiel("A3", "A4", -100 + i, (7, 5))
    spiel("A1", "B1", -30, (6, 0), **_ko(102, "Finale"))
    spiel("A2", "B2", 60, **_ko(103, "Spiel um Platz 3"))
    for rund in range(4):
        ergebnisse = Counter(z["match"].id for f in tafel.folien(rund=rund) if f["typ"] in ("ergebnisse", "endrunde")
                             for z in f["zeilen"] if z["score"] and z.get("status") is None)
        assert ergebnisse and max(ergebnisse.values()) == 1
    finale, platz3 = _zeilen("endrunde")
    assert (finale["status"], finale["winner"]) == ("gespielt", "team1")
    assert platz3["status"] == "ca. 13:00 Uhr"


def test_aelteres_ergebnis_der_runde_steht_in_der_endrunde(spiel):
    spiel("A1", "B2", -120, (6, 1), **_ko(101, "Halbfinale 1"))
    spiel("B1", "A2", 60, **_ko(101, "Halbfinale 2"))
    for i in range(8):
        spiel("A3", "A4", -100 + i, (7, 5))
    assert _zeilen("endrunde")[0]["score"] == "6:1 / 6:1"
    assert _zeilen("endrunde")[0]["status"] is None


def test_endrunde_zeigt_nur_aktuelle_und_naechste_runde(vier_gruppen_division, mittag):
    division = vier_gruppen_division()
    finale = mittag + timedelta(days=1)
    _db.session.add(KoSlot(division_id=division.id, round_no=101, label="Halbfinale 1", start_time=finale))
    _db.session.commit()
    folien = [f for f in tafel.folien() if f["typ"] == "endrunde"]
    assert [f["titel"] for f in folien] == ["Viertelfinale", "Halbfinale"]
    erstes, zweites = folien[1]["zeilen"]
    assert erstes["team1"] == "Sieger Viertelfinale 1"
    assert erstes["status"].endswith(f"{finale:%d.%m.} ca. 12:00 Uhr")
    assert zweites["status"] == "Termin offen"


def test_rund_ums_turnier_wechselt_und_kommt_nur_einmal(spiel):
    _db.session.add(Setting(key="startseite_termine", value="Siegerehrung am Grill"))
    spiel("A1", "A2", -60, (6, 1))
    gesehen = []
    for rund in range(4):
        rundum = [f for f in tafel.folien(rund=rund) if f["typ"] in ("sieger", "termine", "zahlen")]
        assert len(rundum) == 1
        gesehen.append((rundum[0]["typ"], str(rundum[0]["zeilen"])))
    assert [typ for typ, _ in gesehen] == ["termine", "zahlen"] * 2
    assert gesehen[1] != gesehen[3], "Beim nächsten Mal kommen andere Zahlen"


@pytest.mark.parametrize("tage, erwartet", [(0, {"sieger"}), (1, {"sieger", "zahlen"})])
def test_nur_am_finaltag_haben_sieger_vorrang(spiel, tage, erwartet):
    spiel("A1", "B1", -60 - tage * 24 * 60, (6, 2), **_ko(102, "Finale"))
    spiel("A3", "A4", 30)
    assert {t for rund in range(4) for t in _typen(rund=rund)} & {"sieger", "termine", "zahlen"} == erwartet


def test_siegerfolie_nennt_kein_ergebnis(client, spiel):
    spiel("A1", "B1", -60, (6, 2), **_ko(102, "Finale"))
    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert 'data-slide-type="sieger"' in html
    assert html.count('<span class="satz gewonnen">6</span>') == 2, "Beide Sätze nur unter „Neue Ergebnisse“"


def test_finale_und_kampfloser_sieg_auf_der_karte(client, spiel):
    m = spiel("A1", "B1", -60, **_ko(102, "Finale"))
    m.result_type, m.result_entered_at = "walkover_team2", m.start_time
    _db.session.commit()
    html = client.get("/anzeigetafel").get_data(as_text=True)
    assert 'class="tafel fertig finale"' in html
    assert html.count('<span class="tafel-wort">kampflos</span>') == 1


def test_stand_des_tages_nennt_einen_anderen_tag(spiel):
    assert tafel.stand(tafel.tagesdaten()) is None
    spiel("A1", "A2", -60, (6, 1))
    spiel("A3", "A4", 30)
    assert tafel.stand(tafel.tagesdaten()) == "1 von 2 gespielt"
    for m in Match.query:
        m.start_time -= timedelta(days=3)
    _db.session.commit()
    assert tafel.stand(tafel.tagesdaten()).endswith(" · 1 von 2 gespielt")


def test_keine_festen_farben():
    paket = Path(tafel.__file__).parents[1]
    for datei in ("templates/anzeigetafel.html", "static/anzeigetafel.css"):
        ohne_weiss = re.sub(r"color: #fff;", "", (paket / datei).read_text(encoding="utf-8"))
        assert not re.findall(r"#[0-9a-fA-F]{3,8}\b(?=[;'\" )])|rgba?\(|hsla?\(", ohne_weiss), datei


def test_zahlen_stellen_niemanden_bloss(spiel):
    from tennis import kennzahlen
    spiel("A1", "A2", -60, (6, 0))
    assert "kurz" in {k["key"] for k in kennzahlen.kennzahlen()}
    gezeigt = {z["key"] for rund in range(20) for z in _zeilen("zahlen", rund=rund)}
    assert gezeigt and not gezeigt & tafel.NICHT_AUF_DER_TAFEL


def test_grosse_gruppe_wird_verteilt(tournament):
    from tennis.models import Group, Player, Team
    gruppe = Group.query.filter_by(name="Gruppe A").one()
    for i in range(3):
        paar = [Player(first_name=f"{n}{i}", last_name="Neu") for n in "ab"]
        _db.session.add_all(paar)
        _db.session.flush()
        _db.session.add(Team(name=f"Neu {i}", division_id=gruppe.division_id, group_id=gruppe.id,
                             player1_id=paar[0].id, player2_id=paar[1].id))
    _db.session.commit()
    seiten = [f for f in tafel.folien() if f["titel"] == "Gruppe A"]
    assert [(f["seite"], len(f["zeilen"])) for f in seiten] == [("1/2", 4), ("2/2", 3)]
    assert [z["platz"] for f in seiten for z in f["zeilen"]] == list(range(1, 8))


@pytest.mark.parametrize("rund", ["-1", "abc", "99999"])
def test_ungueltige_nummer_stoert_nicht(client, tournament, rund):
    assert client.get(f"/anzeigetafel?rund={rund}").status_code == 200


def test_leere_kategorie_hat_keine_folie(tournament):
    _db.session.add(Division(name="Leer"))
    _db.session.commit()
    assert "Leer" not in {f["kategorie"] for f in tafel.folien()}
