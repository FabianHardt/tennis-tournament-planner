"""Vereine als eigene Tabelle: Zuordnung, Vorschläge und Übernahme der alten Schreibweisen."""
import json
import re

import pytest
from flask_migrate import downgrade, upgrade

from tennis import create_app, duplikate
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
        assert Verein.query.filter_by(geprueft=True).count() == 18
        db.session.remove()
        downgrade(revision="b5e82f1d6c37")
        alt = db.session.execute(db.text("SELECT club_name FROM players ORDER BY id")).scalars().all()
        assert alt[:3] == ["TFB Bielstein", "TFB Bielstein", "TC Blau-Gelb Nümbrecht"]
        db.session.remove()
        db.engine.dispose()
