"""Vereine als eigene Tabelle: Zuordnung, Vorschläge und Übernahme der alten Schreibweisen."""
import json
import re

import pytest
from flask_migrate import downgrade, upgrade

from tennis import create_app, duplikate, vereine
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db
from tennis.models import Player, Verein
from tests.conftest import TEST_CONFIG


def _verein(name, geprueft=True, **angaben):
    verein = Verein(name=name, schluessel=name.casefold(), geprueft=geprueft, **angaben)
    db.session.add(verein)
    db.session.commit()
    return verein


def _vorschlaege(html):
    return [v["name"] for v in json.loads(re.search(r'id="vereine">(.*?)</script>', html, re.S).group(1))]


def test_gleicher_verein_trotz_gross_klein_und_leerzeichen(app):
    bekannt = _verein("TuS Übach")
    a, b, c = (Player(first_name=n, last_name="X", club_name=v)
               for n, v in (("A", "TUS  übach "), ("B", "TC Neu"), ("C", "tc neu")))
    db.session.add_all([a, b, c])
    db.session.commit()
    assert a.verein is bekannt and a.club_name == "TuS Übach"
    assert b.verein is c.verein and (b.verein.name, b.verein.geprueft) == ("TC Neu", False)
    a.club_name = "  "
    assert a.verein is None and a.club_name is None


def test_registrierung_nimmt_unbekannte_vereine_an_und_schlaegt_nur_gepruefte_vor(client):
    setze_einstellung("self_registration_enabled", "true")
    _verein("TC Muster", ort="Musterstadt")
    form = {"privacy_accepted": "on", "player1_mobile": "0170 1"}
    for nr in (1, 2):
        form |= {f"player{nr}_first_name": "Eva", f"player{nr}_last_name": f"Nr{nr}",
                 f"player{nr}_club": "TC Ganz Neu", f"player{nr}_birth_year": "1960"}
    client.post("/register", data=form)
    assert [p.club_name for p in Player.query] == ["TC Ganz Neu"] * 2
    assert Verein.query.count() == 2
    assert _vorschlaege(client.get("/register").get_data(as_text=True)) == ["TC Muster"]


@pytest.mark.parametrize("pfad", ["/players", "/anmeldungen/neu"])
def test_turnierleitung_bekommt_auch_ungepruefte_vorgeschlagen(auth_client, pfad):
    _verein("TC Muster")
    _verein("TC Frei", geprueft=False)
    assert _vorschlaege(auth_client.get(pfad).get_data(as_text=True)) == ["TC Frei", "TC Muster"]


def test_zusammenfuehren_uebernimmt_den_gewaehlten_verein(app):
    a = Player(first_name="Max", last_name="Meier", club_name="TC Eins")
    b = Player(first_name="Max", last_name="Meier", club_name="TC Zwei")
    db.session.add_all([a, b])
    db.session.commit()
    assert dict((f, w) for f, _b, w in duplikate.angaben(a, b))["verein"] == [(a.id, "TC Eins"), (b.id, "TC Zwei")]
    duplikate.fuehre_zusammen(a, b, {"verein": b.id})
    db.session.commit()
    assert Player.query.one().club_name == "TC Zwei"


@pytest.mark.parametrize("name, gemeint", [
    ("Tennisclub Blau-Weiß Musterdorf e.V.", "TC BW Musterdorf"),
    ("TC 77 Musterdorf", "TC BW Musterdorf"),
    ("TFB Seeblik", "TFB Seeblick"),
    ("TC Berg", None),
    ("TC Woanders", None)])
def test_aehnlicher_verein_wird_erkannt(app, name, gemeint):
    bekannte = [_verein(n) for n in ("TC BW Musterdorf", "TFB Seeblick", "TC Bergtal")]
    if name == "TC 77 Musterdorf":
        bekannte[0].name = "TC Musterdorf"
        gemeint = "TC Musterdorf"
    treffer = vereine.aehnlichster(_verein(name, geprueft=False), bekannte)
    assert (treffer and treffer.name) == gemeint


def test_liste_zeigt_ungepruefte_mit_vorschlag_und_bestaetigen_reicht(auth_client):
    db.session.add(Player(first_name="Eva", last_name="Neu", club_name="TC Muster 77"))
    _verein("TC Muster")
    html = auth_client.get("/vereine").get_data(as_text=True)
    assert "1 Spieler: Eva Neu" in html and "Vielleicht gemeint: <strong>TC Muster</strong>" in html
    neu = Verein.query.filter_by(geprueft=False).one()
    auth_client.post(f"/vereine/{neu.id}/geprueft")
    assert "Alle Vereine sind geprüft." in auth_client.get("/vereine").get_data(as_text=True)


def test_umbenennen_gilt_fuer_alle_spieler_und_doppelte_namen_werden_abgelehnt(auth_client):
    vorhanden = _verein("TC Muster")
    db.session.add(Player(first_name="Eva", last_name="Neu", club_name="TC Nue"))
    db.session.commit()
    pfad = f"/vereine/{Verein.query.filter_by(name='TC Nue').one().id}"
    for falsch, grund in (({"name": " "}, "Bitte einen Namen"), ({"name": "tc  MUSTER"}, "gibt es schon"),
                          ({"name": "x" * 201}, "zu lang")):
        assert grund in auth_client.post(pfad, data=falsch).get_data(as_text=True)
    assert Player.query.one().club_name == "TC Nue"
    auth_client.post(pfad, data={"name": " TC  Neu ", "ort": "Neustadt", "verband": "TVM", "nummer": "", "geprueft": "1"})
    verein = Player.query.one().verein
    assert (verein.name, verein.ort, verein.verband, verein.nummer, verein.geprueft) == (
        "TC Neu", "Neustadt", "TVM", None, True)
    assert vorhanden.name == "TC Muster" and Verein.mit_namen("tc neu") is verein


def test_vereine_zusammenfuehren_haengt_spieler_um(auth_client):
    ziel = _verein("TFB Seeblick", ort="Seestadt").id
    db.session.add_all([Player(first_name=n, last_name="X", club_name="TF Seeblick") for n in ("A", "B")])
    db.session.commit()
    alt = Verein.query.filter_by(name="TF Seeblick").one().id
    pfad = f"/vereine/{alt}/zusammenfuehren"
    html = auth_client.get(f"{pfad}?mit={ziel}").get_data(as_text=True)
    assert f'value="{ziel}" selected' in html and "2 Spieler wechseln" in html
    for falsch in ("", alt, 9999):
        auth_client.post(pfad, data={"mit": falsch})
    assert Verein.query.count() == 2
    auth_client.post(pfad, data={"mit": ziel})
    assert [p.club_name for p in Player.query] == ["TFB Seeblick"] * 2
    assert [v.id for v in Verein.query] == [ziel]
    assert auth_client.get(f"/vereine/{alt}", follow_redirects=True).get_data(as_text=True).count("gibt es nicht mehr") == 1


def test_loeschen_nur_ohne_spieler(auth_client):
    leer, benutzt = _verein("TC Leer", geprueft=False).id, _verein("TC Voll", geprueft=False).id
    db.session.add(Player(first_name="Eva", last_name="Neu", club_name="TC Voll"))
    db.session.commit()
    html = auth_client.get("/vereine").get_data(as_text=True)
    assert f"/vereine/{leer}/loeschen" in html and f"/vereine/{benutzt}/loeschen" not in html
    assert f"/vereine/{benutzt}/loeschen" not in auth_client.get(f"/vereine/{benutzt}").get_data(as_text=True)
    assert "gehören noch Spieler" in auth_client.post(
        f"/vereine/{benutzt}/loeschen", follow_redirects=True).get_data(as_text=True)
    auth_client.post(f"/vereine/{leer}/loeschen")
    assert [v.name for v in Verein.query] == ["TC Voll"] and Player.query.one().club_name == "TC Voll"


def test_migration_uebernimmt_schreibweisen_und_laesst_sich_zuruecknehmen(tmp_path):
    app = create_app({**TEST_CONFIG, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/alt.db"})
    with app.app_context():
        upgrade(revision="b5e82f1d6c37")
        namen = ["TF Bielstein", "tfb  bielstein", "TC BG Nümbrecht", "TC Fremd", "tc fremd ", " ", None]
        db.session.execute(db.text("INSERT INTO players (first_name, last_name, club_name, zuletzt_dabei) "
                                   "VALUES ('A', 'B', :verein, '2026-08-16')"), [{"verein": n} for n in namen])
        db.session.commit()
        upgrade()
        vereine = [p.verein for p in Player.query.order_by(Player.id)]
        assert [v and v.name for v in vereine] == ["TFB Bielstein", "TFB Bielstein", "TC Blau-Gelb Nümbrecht",
                                                   "TC Fremd", "TC Fremd", None, None]
        assert vereine[0].geprueft and not vereine[3].geprueft
        assert Verein.query.filter_by(geprueft=True).count() == 61
        db.session.remove()
        downgrade(revision="b5e82f1d6c37")
        alt = db.session.execute(db.text("SELECT club_name FROM players ORDER BY id")).scalars().all()
        assert alt[:3] == ["TFB Bielstein", "TFB Bielstein", "TC Blau-Gelb Nümbrecht"]
        db.session.remove()
        db.engine.dispose()
