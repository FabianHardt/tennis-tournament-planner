"""Datenbank sichern, alte Sicherungen löschen und wiederherstellen.

Läuft als eigener Dienst neben der App: `python -m tennis.sicherung dienst`. Die App selbst
liest nur die Statusdatei, damit sie auch ohne erreichbare NAS weiterläuft.
"""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql

ALLE_AUFHEBEN = timedelta(days=7)
TAEGLICHE_AUFHEBEN = timedelta(days=30)
TAEGLICH_UM = 3
#: Ab diesem Alter der letzten Sicherung warnt die App.
WARNUNG = timedelta(hours=26)
WARNUNG_IM_TURNIER = timedelta(hours=2)
NEUER_VERSUCH = 300

NAME = re.compile(r"tennis-(\d{8}-\d{6})\.dump")


class Fehler(Exception):
    """Sicherung oder Wiederherstellung ist gescheitert; der Text ist für Menschen."""


# --- Wann sichern, was löschen ---

def im_turnier(jetzt):
    from tennis.einstellungen import turniertage
    return jetzt.date() in turniertage()


def ist_faellig(jetzt, letzte, turnier):
    if letzte is None:
        return True
    if turnier:
        return jetzt - letzte >= timedelta(hours=1)
    heute = jetzt.replace(hour=TAEGLICH_UM, minute=0, second=0, microsecond=0)
    return letzte < (heute if jetzt >= heute else heute - timedelta(days=1))


def zu_loeschen(zeiten, jetzt):
    """Sieben Tage lang bleibt jede Sicherung, danach bis Tag 30 die letzte jedes Tages."""
    zeiten = sorted(zeiten)
    letzte_je_tag = {z.date(): z for z in zeiten}
    weg = []
    for z in zeiten[:-1]:  # die neueste bleibt immer
        alter = jetzt - z
        if alter > TAEGLICHE_AUFHEBEN or (alter > ALLE_AUFHEBEN and letzte_je_tag[z.date()] != z):
            weg.append(z)
    return weg


# --- Hinweis in der App ---

def warnung(jetzt=None):
    """Hinweistext für Admins, None ohne Problem oder ohne eingerichtete Sicherung."""
    datei = os.environ.get("SICHERUNG_STATUS")
    if not datei:
        return None
    jetzt = jetzt or datetime.now()
    try:
        letzte = datetime.fromisoformat(json.loads(Path(datei).read_text())["letzte"])
    except (OSError, ValueError, KeyError, TypeError):
        return "Es gibt noch keine Sicherung der Datenbank."
    alter = jetzt - letzte
    if alter > WARNUNG or (alter > WARNUNG_IM_TURNIER and im_turnier(jetzt)):
        return f"Die letzte Sicherung der Datenbank ist vom {letzte:%d.%m.%Y um %H:%M} Uhr."
    return None


# --- Dateien ---

def _ordner():
    return Path(os.environ.get("SICHERUNG_ORDNER", "/sicherungen"))


def _pfad(zeit):
    return _ordner() / f"tennis-{zeit:%Y%m%d-%H%M%S}.dump"


def vorhandene():
    """Zeitpunkte aller Sicherungen, die älteste zuerst."""
    treffer = (NAME.fullmatch(p.name) for p in _ordner().iterdir())
    return sorted(datetime.strptime(t[1], "%Y%m%d-%H%M%S") for t in treffer if t)


def _schreibe_status(letzte, fehler=None):
    datei = Path(os.environ["SICHERUNG_STATUS"])
    neu = datei.with_suffix(".neu")
    neu.write_text(json.dumps({"letzte": letzte.isoformat() if letzte else None, "fehler": fehler}))
    neu.chmod(0o644)
    neu.replace(datei)


@contextmanager
def _allein():
    """Der Dienst und ein Aufruf von Hand dürfen nicht gleichzeitig arbeiten."""
    with open(os.environ["SICHERUNG_STATUS"] + ".sperre", "w") as sperre:
        fcntl.flock(sperre, fcntl.LOCK_EX)
        yield


# --- Postgres ---

def _verbindung():
    from sqlalchemy.engine import make_url
    return make_url(os.environ["DATABASE_URL"])


def _postgres(programm, *argumente):
    url = _verbindung()
    umgebung = {**os.environ, "PGHOST": url.host or "", "PGPORT": str(url.port or 5432),
                "PGUSER": url.username or "", "PGPASSWORD": url.password or "", "PGCONNECT_TIMEOUT": "10"}
    try:
        subprocess.run([programm, *argumente], env=umgebung, check=True, timeout=900,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    except subprocess.CalledProcessError as e:
        raise Fehler(f"{programm}: {e.stderr.strip()[-500:]}") from e
    except (subprocess.TimeoutExpired, OSError) as e:
        raise Fehler(f"{programm}: {e}") from e


def _pruefe(datei):
    """Liest die Sicherung ganz durch, damit eine beschädigte Datei auffällt."""
    _postgres("pg_restore", "-f", os.devnull, str(datei))


def _sichere(jetzt):
    ziel = _pfad(jetzt)
    teil = ziel.with_suffix(".teil")
    try:
        for rest in _ordner().glob("tennis-*.teil"):
            rest.unlink()
        _postgres("pg_dump", "-Fc", "--no-owner", "--no-privileges", "-f", str(teil), _verbindung().database)
        teil.chmod(0o600)
        with open(teil, "rb") as f:
            os.fsync(f.fileno())
        _pruefe(teil)
        teil.replace(ziel)
    except OSError as e:
        raise Fehler(f"Sicherungsordner: {e}") from e
    finally:
        try:
            teil.unlink(missing_ok=True)
        except OSError:
            pass
    return ziel


def _raeume_auf(jetzt):
    weg = zu_loeschen(vorhandene(), jetzt)
    for zeit in weg:
        _pfad(zeit).unlink(missing_ok=True)
    return len(weg)


def sichere():
    """Sichern, prüfen und erst danach alte Sicherungen löschen."""
    with _allein():
        jetzt = datetime.now().replace(microsecond=0)
        try:
            ziel = _sichere(jetzt)
        except Fehler as e:
            _melde_fehler(e)
            raise
        _schreibe_status(jetzt)
        try:
            geloescht = _raeume_auf(jetzt)
        except OSError as e:
            raise Fehler(f"Gesichert als {ziel.name}, aber alte Sicherungen ließen sich nicht löschen: {e}") from e
    return ziel, geloescht


def _melde_fehler(fehler):
    try:
        zeiten = vorhandene()
    except OSError:
        return  # ohne NAS bleibt der letzte bekannte Stand stehen
    _schreibe_status(zeiten[-1] if zeiten else None, str(fehler))


def stelle_wieder_her(name):
    """Spielt die Sicherung in eine neue Datenbank ein und tauscht sie erst nach Erfolg aus."""
    if not NAME.fullmatch(name):
        raise Fehler(f"Kein Name einer Sicherung: {name}")
    quelle = _ordner() / name
    if not quelle.is_file():
        raise Fehler(f"Diese Sicherung gibt es nicht: {name}")
    url = _verbindung()
    jetzige, neue, alte = (sql.Identifier(url.database + anhang) for anhang in ("", "_neu", "_alt"))

    with _allein():
        _pruefe(quelle)
        vorher = _sichere(datetime.now().replace(microsecond=0))
        with psycopg.connect(host=url.host, port=url.port, user=url.username, password=url.password,
                             dbname="postgres", autocommit=True) as v:
            v.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(neue))
            v.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(neue))
            try:
                _postgres("pg_restore", "--exit-on-error", "--no-owner", "--no-privileges",
                          "-d", url.database + "_neu", str(quelle))
            except Fehler:
                v.execute(sql.SQL("DROP DATABASE {}").format(neue))
                raise
            v.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(jetzige))
            try:
                _trenne_alle(v, url.database)
                with v.transaction():
                    v.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(jetzige, alte))
                    v.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(neue, jetzige))
            except (Fehler, psycopg.Error) as e:
                v.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(jetzige))
                raise Fehler(f"Nichts geändert, der Austausch ist gescheitert: {e}") from e
            v.execute(sql.SQL("DROP DATABASE {}").format(alte))
        _schreibe_status(vorhandene()[-1])
    return vorher


def _trenne_alle(verbindung, datenbank):
    for _ in range(20):
        offen = verbindung.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                                   "WHERE datname = %s", (datenbank,)).fetchone()[0]
        if not offen:
            return
        time.sleep(0.5)
    raise Fehler("Es sind noch Verbindungen zur Datenbank offen.")


# --- Dienst und Kommandozeile ---

def _turnier_laeuft(app):
    """Im Zweifel ja: Lieber zu oft sichern als zu selten."""
    from tennis.extensions import db
    try:
        with app.app_context():
            try:
                return im_turnier(datetime.now())
            finally:
                db.session.remove()
                db.engine.dispose()
    except Exception as e:
        _log(f"Turnierzeitraum nicht lesbar: {str(e).splitlines()[0]}")
        return True


def _log(text):
    print(f"[sicherung] {datetime.now():%Y-%m-%d %H:%M:%S} {text}", flush=True)


def dienst():
    from tennis import create_app
    app = create_app()
    _log("Dienst gestartet")
    while True:
        warten = 60
        try:
            zeiten = vorhandene()
            letzte = zeiten[-1] if zeiten else None
            if ist_faellig(datetime.now(), letzte, _turnier_laeuft(app)):
                ziel, geloescht = sichere()
                _log(f"{ziel.name} gesichert und geprüft, {geloescht} alte gelöscht")
            else:
                _schreibe_status(letzte)
        except (Fehler, OSError) as e:
            _log(f"FEHLER {e}")
            warten = NEUER_VERSUCH
        time.sleep(warten)


def main(argumente=None):
    parser = argparse.ArgumentParser(prog="python -m tennis.sicherung")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    befehle.add_parser("dienst", help="laufend sichern")
    befehle.add_parser("jetzt", help="sofort sichern")
    befehle.add_parser("liste", help="vorhandene Sicherungen zeigen")
    befehle.add_parser("wiederherstellen", help="aktuelle Daten durch eine Sicherung ersetzen").add_argument("name")
    args = parser.parse_args(argumente)
    try:
        if args.befehl == "dienst":
            dienst()
        elif args.befehl == "jetzt":
            ziel, geloescht = sichere()
            print(f"{ziel.name} gesichert und geprüft, {geloescht} alte gelöscht")
        elif args.befehl == "liste":
            for zeit in vorhandene():
                pfad = _pfad(zeit)
                print(f"{pfad.name}  {zeit:%d.%m.%Y %H:%M} Uhr  {pfad.stat().st_size / 1024:.0f} KB")
        else:
            vorher = stelle_wieder_her(args.name)
            print(f"{args.name} ist eingespielt. Der Stand davor liegt in {vorher.name}")
    except (Fehler, OSError, psycopg.Error) as e:
        print(f"FEHLER {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
