"""Sicherung der Datenbank: Zeitpunkte, Aufräumen, Hinweis und Fehlerfälle."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tennis import sicherung
from tennis.einstellungen import setze_einstellung
from tennis.extensions import db

JETZT = datetime(2026, 8, 15, 14, 0)
WURZEL = Path(__file__).parent.parent


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    ziel = tmp_path / "nas"
    ziel.mkdir()
    monkeypatch.setenv("SICHERUNG_ORDNER", str(ziel))
    monkeypatch.setenv("SICHERUNG_STATUS", str(tmp_path / "stand.json"))
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:geheim@db:5432/tennis")
    return ziel


@pytest.fixture
def postgres(monkeypatch):
    """Ersetzt pg_dump und pg_restore; `kaputt` nennt das Programm, das scheitern soll."""
    class Postgres:
        kaputt = None

        def __call__(self, programm, *argumente):
            if programm == "pg_dump":
                Path(argumente[argumente.index("-f") + 1]).write_text("inhalt")
            if programm == self.kaputt:
                raise sicherung.Fehler(f"{programm}: kaputt")

    ersatz = Postgres()
    monkeypatch.setattr(sicherung, "_postgres", ersatz)
    return ersatz


def _lege_an(zeit):
    sicherung._pfad(zeit).write_text("alt")
    return sicherung._pfad(zeit)


def _status(monkeypatch, tmp_path, inhalt):
    datei = tmp_path / "stand.json"
    if inhalt is not None:
        datei.write_text(inhalt)
    monkeypatch.setenv("SICHERUNG_STATUS", str(datei))


@pytest.mark.parametrize("letzte, jetzt, turnier, erwartet", [
    (None, JETZT, False, True),
    (JETZT - timedelta(minutes=59), JETZT, True, False),
    (JETZT - timedelta(hours=1), JETZT, True, True),
    (datetime(2026, 8, 15, 3, 0), JETZT, False, False),
    (datetime(2026, 8, 15, 2, 59), JETZT, False, True),
    (datetime(2026, 8, 14, 3, 0), datetime(2026, 8, 15, 2, 0), False, False),
    (datetime(2026, 8, 13, 3, 0), datetime(2026, 8, 15, 2, 0), False, True),
])
def test_wann_gesichert_wird(letzte, jetzt, turnier, erwartet):
    assert sicherung.ist_faellig(jetzt, letzte, turnier) is erwartet


def test_aufraeumen_behaelt_sieben_tage_alles_und_dreissig_tage_eine_je_tag():
    stuendlich = [JETZT - timedelta(hours=h) for h in range(24 * 40)]
    bleibt = set(stuendlich) - set(sicherung.zu_loeschen(stuendlich, JETZT))
    assert {z for z in stuendlich if JETZT - z <= timedelta(days=7)} <= bleibt
    aeltere = [z for z in bleibt if JETZT - z > timedelta(days=7)]
    assert len({z.date() for z in aeltere}) == len(aeltere) >= 22
    assert all(z.hour == 23 for z in aeltere if z.date() != (JETZT - timedelta(days=7)).date())
    assert min(bleibt) >= JETZT - timedelta(days=30)


def test_taegliches_aufraeumen_ueber_monate_haelt_die_grenzen_ein():
    vorhanden = []
    for tag in range(120):
        jetzt = datetime(2026, 1, 1, 3) + timedelta(days=tag)
        vorhanden.append(jetzt)
        vorhanden = [z for z in vorhanden if z not in sicherung.zu_loeschen(vorhanden, jetzt)]
    assert len(vorhanden) == 31


def test_die_neueste_sicherung_bleibt_auch_wenn_sie_uralt_ist():
    alt = [JETZT - timedelta(days=200), JETZT - timedelta(days=100)]
    assert sicherung.zu_loeschen(alt, JETZT) == alt[:1]


def test_sichern_raeumt_erst_nach_erfolg_auf_und_laesst_fremde_dateien_liegen(ordner, postgres):
    uralt = _lege_an(datetime.now().replace(microsecond=0) - timedelta(days=40))
    fremd = ordner / "urlaub.jpg"
    fremd.write_text("x")
    rest = ordner / "tennis-20260101-030000.teil"
    rest.write_text("abgebrochen")

    ziel, geloescht = sicherung.sichere()

    assert geloescht == 1 and not uralt.exists() and not rest.exists()
    assert fremd.exists() and ziel.stat().st_mode & 0o777 == 0o600
    assert sicherung.warnung() is None


@pytest.mark.parametrize("programm", ["pg_dump", "pg_restore"])
def test_gescheiterte_sicherung_loescht_nichts(ordner, postgres, programm):
    zeiten = [datetime.now().replace(microsecond=0) - timedelta(days=t) for t in (40, 35)]
    for zeit in zeiten:
        _lege_an(zeit)
    postgres.kaputt = programm
    with pytest.raises(sicherung.Fehler):
        sicherung.sichere()
    assert sorted(p.name for p in ordner.iterdir()) == sorted(sicherung._pfad(z).name for z in zeiten)
    assert "letzte Sicherung" in sicherung.warnung()


def test_fehlende_nas_ist_ein_fehler_und_behaelt_den_letzten_stand(ordner, postgres, capsys):
    sicherung.sichere()
    vorher = Path(sicherung.os.environ["SICHERUNG_STATUS"]).read_text()
    for datei in ordner.iterdir():
        datei.unlink()
    ordner.rmdir()
    postgres.kaputt = "pg_dump"
    sicherung.os.environ["SICHERUNG_ORDNER"] = str(ordner / "weg")
    assert sicherung.main(["liste"]) == 1
    assert "FEHLER" in capsys.readouterr().err
    assert Path(sicherung.os.environ["SICHERUNG_STATUS"]).read_text() == vorher


@pytest.mark.parametrize("name", ["../../etc/passwd", "tennis-20260815-140000.dump/..", "tennis-20260101-030000.dump"])
def test_wiederherstellen_nimmt_nur_vorhandene_sicherungen(ordner, postgres, name):
    with pytest.raises(sicherung.Fehler):
        sicherung.stelle_wieder_her(name)


def test_kein_passwort_in_der_befehlszeile(ordner, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(sicherung.subprocess, "run", lambda befehl, **k: aufrufe.append((befehl, k["env"])))
    sicherung._postgres("pg_dump", "tennis")
    befehl, umgebung = aufrufe[0]
    assert "geheim" not in " ".join(befehl) and umgebung["PGPASSWORD"] == "geheim"


# --- Dienst und Kommandozeile ---

class Schluss(Exception):
    """Beendet die Endlosschleife des Dienstes."""


@pytest.fixture
def dienst(app, ordner, postgres, monkeypatch):
    """Lässt den Dienst `runden` Mal laufen und liefert, wie lange er jeweils gewartet hat."""
    monkeypatch.setattr("tennis.create_app", lambda: app)
    monkeypatch.setattr(sicherung, "im_turnier", lambda jetzt: False)

    def starte(runden, nach_runde=lambda: None):
        gewartet = []

        def warte(sekunden):
            gewartet.append(sekunden)
            nach_runde()
            if len(gewartet) == runden:
                raise Schluss

        monkeypatch.setattr(sicherung.time, "sleep", warte)
        with pytest.raises(Schluss):
            sicherung.dienst()
        return gewartet

    return starte


def test_dienst_sichert_nur_wenn_faellig(dienst, capsys):
    assert dienst(3) == [60, 60, 60]
    assert len(sicherung.vorhandene()) == 1
    assert capsys.readouterr().out.count("gesichert und geprüft") == 1


def test_dienst_meldet_beim_start_die_vorhandene_sicherung(dienst):
    letzte = datetime.now().replace(microsecond=0)
    _lege_an(letzte)
    dienst(1)
    assert sicherung.vorhandene() == [letzte]
    assert sicherung.warnung() is None


def test_dienst_laeuft_nach_einem_fehler_weiter(dienst, postgres, capsys):
    postgres.kaputt = "pg_dump"

    def repariere():
        postgres.kaputt = None

    assert dienst(2, nach_runde=repariere) == [sicherung.NEUER_VERSUCH, 60]
    assert "FEHLER pg_dump: kaputt" in capsys.readouterr().out
    assert len(sicherung.vorhandene()) == 1


def test_dienst_ueberlebt_eine_fehlende_nas(dienst, ordner):
    ordner.rmdir()
    assert dienst(2) == [sicherung.NEUER_VERSUCH] * 2


@pytest.mark.parametrize("turnier, anzahl", [(False, 1), (True, 2), (None, 2)])
def test_dienst_sichert_im_turnier_stuendlich_und_im_zweifel_auch(dienst, monkeypatch, turnier, anzahl):
    def im_turnier(jetzt):
        if turnier is None:
            raise RuntimeError("Datenbank nicht erreichbar")
        return turnier

    # Die Uhrzeit darf nicht mitentscheiden, ob die tägliche Sicherung fällig ist.
    jetzt = datetime.now().replace(hour=14, minute=0, second=0, microsecond=0)

    class Uhr(datetime):
        @classmethod
        def now(cls, tz=None):
            return jetzt

    monkeypatch.setattr(sicherung, "datetime", Uhr)
    monkeypatch.setattr(sicherung, "im_turnier", im_turnier)
    _lege_an(jetzt - timedelta(hours=2))
    dienst(1)
    assert len(sicherung.vorhandene()) == anzahl


def test_befehle_jetzt_und_liste(ordner, postgres, capsys):
    assert sicherung.main(["jetzt"]) == 0
    name = sicherung._pfad(sicherung.vorhandene()[0]).name
    assert f"{name} gesichert und geprüft, 0 alte gelöscht" in capsys.readouterr().out
    assert sicherung.main(["liste"]) == 0
    assert name in capsys.readouterr().out


def test_befehl_dienst_startet_den_dienst(monkeypatch):
    gestartet = []
    monkeypatch.setattr(sicherung, "dienst", lambda: gestartet.append(True))
    assert sicherung.main(["dienst"]) == 0 and gestartet


def test_befehl_wiederherstellen_nennt_den_stand_davor(monkeypatch, capsys):
    monkeypatch.setattr(sicherung, "stelle_wieder_her", lambda name: Path("tennis-20260815-140000.dump"))
    assert sicherung.main(["wiederherstellen", "tennis-20260814-140000.dump"]) == 0
    ausgabe = capsys.readouterr().out
    assert "tennis-20260814-140000.dump ist eingespielt" in ausgabe
    assert "liegt in tennis-20260815-140000.dump" in ausgabe


@pytest.mark.parametrize("fehler", [
    sicherung.Fehler("kaputt"), OSError("kaputt"), sicherung.psycopg.OperationalError("kaputt")])
def test_befehle_melden_fehler_mit_rueckgabewert_1(monkeypatch, capsys, fehler):
    def scheitert(name):
        raise fehler

    monkeypatch.setattr(sicherung, "stelle_wieder_her", scheitert)
    assert sicherung.main(["wiederherstellen", "x"]) == 1
    ausgabe = capsys.readouterr()
    assert "FEHLER kaputt" in ausgabe.err and not ausgabe.out


# --- Hinweis in der App ---

def test_ohne_eingerichtete_sicherung_kein_hinweis(app, monkeypatch):
    monkeypatch.delenv("SICHERUNG_STATUS", raising=False)
    assert sicherung.warnung() is None


@pytest.mark.parametrize("inhalt", [None, "", "{}", '{"letzte": null}', "[]"])
def test_ohne_lesbaren_stand_gibt_es_noch_keine_sicherung(app, monkeypatch, tmp_path, inhalt):
    _status(monkeypatch, tmp_path, inhalt)
    assert "noch keine Sicherung" in sicherung.warnung()


@pytest.mark.parametrize("stunden, turnier, warnt", [
    (25, False, False), (27, False, True), (1, True, False), (3, True, True)])
def test_im_turnier_wird_frueher_gewarnt(app, monkeypatch, tmp_path, stunden, turnier, warnt):
    if turnier:
        setze_einstellung("tournament_start_date", "2026-08-14")
        setze_einstellung("tournament_end_date", "2026-08-16")
        db.session.commit()
    _status(monkeypatch, tmp_path, json.dumps({"letzte": (JETZT - timedelta(hours=stunden)).isoformat()}))
    assert bool(sicherung.warnung(JETZT)) is warnt


def test_hinweis_nur_fuer_admins_und_nicht_auf_der_anzeigetafel(auth_client, monkeypatch, tmp_path):
    _status(monkeypatch, tmp_path, None)
    assert "noch keine Sicherung" in auth_client.get("/").text
    assert "noch keine Sicherung" not in auth_client.get("/anzeigetafel").text
    auth_client.post("/logout")
    assert "noch keine Sicherung" not in auth_client.get("/").text


def test_pg_dump_passt_zum_server():
    muster = r"postgres:(\d+\.\d+)-"
    versionen = {re.search(muster, (WURZEL / datei).read_text())[1] for datei in
                 ("Dockerfile", "deploy/docker-compose.yml", "deploy/docker-compose.prod.yml")}
    assert len(versionen) == 1
