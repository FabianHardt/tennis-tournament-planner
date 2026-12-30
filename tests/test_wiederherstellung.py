"""Sichern und Wiederherstellen gegen echtes Postgres, mit eigener Datenbank je Test."""
import os
from datetime import datetime, timedelta

import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url

from tennis import sicherung

SERVER = os.environ.get("TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(not SERVER.startswith("postgresql"), reason="braucht Postgres (TEST_DATABASE_URL)")


def _verbinde(datenbank):
    url = make_url(SERVER)
    return psycopg.connect(host=url.host, port=url.port, user=url.username, password=url.password,
                           dbname=datenbank, autocommit=True, connect_timeout=10)


class Datenbank:
    def __init__(self, name):
        self.name = name

    def stand(self):
        with _verbinde(self.name) as v:
            return v.execute("SELECT text FROM stand").fetchone()[0]

    def setze(self, text):
        with _verbinde(self.name) as v:
            v.execute("UPDATE stand SET text = %s", (text,))

    def alle(self):
        with _verbinde("postgres") as v:
            return {name for name, in v.execute(
                "SELECT datname FROM pg_database WHERE starts_with(datname, %s)", (self.name,))}


@pytest.fixture
def datenbank(tmp_path, monkeypatch):
    name = f"sicherung_{os.environ.get('PYTEST_XDIST_WORKER', 'allein')}"
    namen = [sql.Identifier(name + anhang) for anhang in ("", "_neu", "_alt")]

    def raeume_auf():
        with _verbinde("postgres") as v:
            for n in namen:
                v.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(n))

    raeume_auf()
    with _verbinde("postgres") as v:
        v.execute(sql.SQL("CREATE DATABASE {}").format(namen[0]))
    with _verbinde(name) as v:
        v.execute("CREATE TABLE stand (text text)")
        v.execute("INSERT INTO stand VALUES ('alt')")

    ordner = tmp_path / "nas"
    ordner.mkdir()
    monkeypatch.setenv("SICHERUNG_ORDNER", str(ordner))
    monkeypatch.setenv("SICHERUNG_STATUS", str(tmp_path / "stand.json"))
    monkeypatch.setenv("DATABASE_URL",
                       make_url(SERVER).set(database=name).render_as_string(hide_password=False))
    yield Datenbank(name)
    raeume_auf()


@pytest.fixture
def gesichert(datenbank):
    """Name einer Sicherung mit dem Stand „alt“; in der Datenbank steht danach „neu“."""
    ziel, _ = sicherung.sichere()
    # Sicherungen heißen nach der Sekunde. Eine Stunde früher, damit die nächste sie nicht überschreibt.
    frueher = sicherung._pfad(datetime.now() - timedelta(hours=1))
    ziel.rename(frueher)
    datenbank.setze("neu")
    return frueher.name


def _unveraendert(datenbank):
    return datenbank.stand() == "neu" and datenbank.name + "_neu" not in datenbank.alle()


def test_wiederherstellen_bringt_den_alten_stand_und_sichert_den_jetzigen(datenbank, gesichert):
    vorher = sicherung.stelle_wieder_her(gesichert)

    assert datenbank.stand() == "alt"
    assert datenbank.alle() == {datenbank.name}
    assert vorher.name != gesichert and sicherung.warnung() is None

    # Der Stand davor muss sich ebenso wieder einspielen lassen.
    zurueck = vorher.rename(sicherung._pfad(datetime.now() - timedelta(minutes=30)))
    sicherung.stelle_wieder_her(zurueck.name)
    assert datenbank.stand() == "neu"


def test_offene_verbindungen_halten_den_austausch_nicht_auf(datenbank, gesichert):
    offen = _verbinde(datenbank.name)
    try:
        sicherung.stelle_wieder_her(gesichert)
        with pytest.raises(psycopg.OperationalError):
            offen.execute("SELECT 1")
    finally:
        offen.close()
    assert datenbank.stand() == "alt"


def test_beschaedigte_sicherung_aendert_nichts(datenbank, gesichert):
    datei = sicherung._ordner() / gesichert
    datei.write_bytes(datei.read_bytes()[:-200])
    with pytest.raises(sicherung.Fehler, match="pg_restore"):
        sicherung.stelle_wieder_her(gesichert)
    assert _unveraendert(datenbank)
    assert len(sicherung.vorhandene()) == 1, "die Prüfung kommt vor allem anderen"


def test_scheitert_das_einspielen_bleibt_die_datenbank_unveraendert(datenbank, gesichert, monkeypatch):
    echt = sicherung._postgres
    eingespielt = []

    def scheitert_am_ende(programm, *argumente):
        echt(programm, *argumente)
        if programm == "pg_restore" and "-d" in argumente:
            eingespielt.append(datenbank.alle())
            raise sicherung.Fehler("pg_restore: kaputt")

    monkeypatch.setattr(sicherung, "_postgres", scheitert_am_ende)
    with pytest.raises(sicherung.Fehler, match="kaputt"):
        sicherung.stelle_wieder_her(gesichert)
    assert datenbank.name + "_neu" in eingespielt[0]
    assert _unveraendert(datenbank)


def test_nach_gescheitertem_austausch_nimmt_die_datenbank_wieder_verbindungen_an(datenbank, gesichert):
    # Ein Rest mit dem Namen der alten Datenbank lässt das Umbenennen scheitern.
    rest = sql.Identifier(datenbank.name + "_alt")
    with _verbinde("postgres") as v:
        v.execute(sql.SQL("CREATE DATABASE {}").format(rest))
    with pytest.raises(sicherung.Fehler, match="Nichts geändert"):
        sicherung.stelle_wieder_her(gesichert)
    assert datenbank.stand() == "neu"

    with _verbinde("postgres") as v:
        v.execute(sql.SQL("DROP DATABASE {}").format(rest))
    sicherung.stelle_wieder_her(gesichert)
    assert datenbank.stand() == "alt"


def test_nicht_trennbare_verbindungen_brechen_den_austausch_ab(datenbank, gesichert, monkeypatch):
    def noch_offen(verbindung, name):
        raise sicherung.Fehler("Es sind noch Verbindungen zur Datenbank offen.")

    monkeypatch.setattr(sicherung, "_trenne_alle", noch_offen)
    with pytest.raises(sicherung.Fehler, match="noch Verbindungen"):
        sicherung.stelle_wieder_her(gesichert)
    assert datenbank.stand() == "neu"
