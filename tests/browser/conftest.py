"""
Fixtures for Playwright browser (end-to-end) tests.

These tests drive the real application through a headless Chromium browser,
exercising the actual HTML forms, JavaScript and redirects — not just the
HTTP layer (that is what tests/test_tournament_flow.py already covers).

A fresh Flask app backed by a throw-away SQLite file is started in a
background thread for every test, so tests are fully isolated from each
other and from the developer's real database.

Run only the browser tests:

    ./venv/bin/pytest tests/browser -m browser

The Chromium binary must be installed once:

    ./venv/bin/playwright install chromium
"""
import contextlib
import os
import socket
import tempfile
import threading
import time
import urllib.request

import pytest
from werkzeug.serving import make_server

from tennis import create_app
from tennis.extensions import db as _db
from tennis.models import Division, Group, Match, Player, Team, User


ADMIN_USER = "admin"
ADMIN_PASS = "admin"


@pytest.hookimpl(trylast=True)  # erst nachdem `-m` die Browsertests aussortiert hat
def pytest_collection_modifyitems(config, items):
    """Ohne installiertes Chromium überspringen statt kryptisch zu scheitern, außer in der CI."""
    if not any("browser" in item.keywords for item in items):
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        grund = "playwright ist nicht installiert"
    else:
        try:
            with sync_playwright() as p:
                p.chromium.launch().close()
            return
        except Exception:
            grund = "Chromium fehlt — einmalig: ./venv/bin/playwright install chromium"
    if os.environ.get("CI"):
        raise pytest.UsageError(grund)
    ueberspringen = pytest.mark.skip(reason=grund)
    for item in items:
        if "browser" in item.keywords:
            item.add_marker(ueberspringen)


def _free_port() -> int:
    """Grab an unused TCP port on localhost."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _ServerThread(threading.Thread):
    """Runs a werkzeug WSGI server until shutdown() is called."""

    def __init__(self, app, port):
        super().__init__(daemon=True)
        # threaded=True so redirects / concurrent asset requests don't deadlock
        self._server = make_server("127.0.0.1", port, app, threaded=True)

    def run(self):
        self._server.serve_forever()

    def shutdown(self):
        self._server.shutdown()


@pytest.fixture()
def live_server():
    """
    Boot the app on a random port against a fresh SQLite file with a seeded
    admin user. Yields the base URL (e.g. http://127.0.0.1:54321).
    """
    db_fd, db_path = tempfile.mkstemp(suffix=".db", prefix="tennis_e2e_")
    os.close(db_fd)

    config = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
        # Keep CSRF ON — real forms carry the token, so this is realistic and
        # ensures our tests submit the actual rendered forms rather than
        # bypassing protection.
        "WTF_CSRF_ENABLED": True,
        "SECRET_KEY": "browser-test-secret",
    }
    app = create_app(config)

    with app.app_context():
        _db.create_all()
        if not User.query.filter_by(username=ADMIN_USER).first():
            admin = User(username=ADMIN_USER, rolle="admin")
            admin.set_password(ADMIN_PASS)
            _db.session.add(admin)
            _db.session.commit()

    port = _free_port()
    server = _ServerThread(app, port)
    server.start()
    base_url = f"http://127.0.0.1:{port}"

    # Wait until the server answers.
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            urllib.request.urlopen(base_url + "/login", timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    else:
        server.shutdown()
        os.unlink(db_path)
        raise RuntimeError("live_server did not start in time")

    yield base_url

    server.shutdown()
    server.join(timeout=5)
    try:
        os.unlink(db_path)
    except OSError:
        pass


#: Namen in der Länge, die im echten Turnier vorkommt (26–60 Zeichen je Team).
#: Mit "Alpha"/"Bravo" wäre jede Breitenmessung wertlos.
#:
#: Umfang bewusst wie die größte echte Kategorie: zwei Gruppen à vier Teams, also
#: zwölf Partien. Mit einer kleineren Aufstellung bliebe die Höhenprüfung zahnlos —
#: sie soll ja gerade merken, wenn Umbruch die Seite in die Länge zieht.
_PAARUNGEN = [
    [("Kerstin", "Bergfeld"), ("Saskia", "Möller-Lindemann"), ("Regina", "Dornbach")],
    [("Johann", "Kowalik"), ("Reinhard", "Kramer"), ("Bernd", "Vossler")],
    [("Thomas", "Hasselbrink"), ("Theo", "Langenaue")],
    [("Wolfgang", "Mühlenkamp"), ("Walter", "Reber"), ("Frank", "Falkhorn")],
    [("Gerd", "Brückenschmied"), ("Michael", "Kramer"), ("Fabian", "Lorenz")],
    [("Harald", "Mertin"), ("Andreas", "Alfers")],
    [("Dieter", "Tannhofer"), ("Gerd", "Eschenfeld"), ("Günther", "Reber")],
    [("Lothar", "Bachmann"), ("Klaus", "Hollmer")],
]


def _turnier_anlegen(app):
    """Eine Kategorie mit vier Teams, einer Gruppe und vollem Rundenplan.

    Bewusst mit Ergebnissen und Terminen: leere Zellen sind schmal, gemessen werden
    soll aber der reale Fall.
    """
    from datetime import datetime, timedelta

    with app.app_context():
        division = Division(name="Herren Doppel", scoring_format="best_of_3",
                            color="#00B050", discipline="Herren Doppel")
        _db.session.add(division)
        _db.session.flush()
        gruppen = []
        for name in ("Gruppe A", "Gruppe B"):
            g = Group(name=name, division_id=division.id)
            _db.session.add(g)
            gruppen.append(g)
        _db.session.flush()

        je_gruppe = {g.id: [] for g in gruppen}
        for nr, paarung in enumerate(_PAARUNGEN):
            gruppe = gruppen[nr // 4]
            spieler = []
            for vorname, nachname in paarung:
                p = Player(first_name=vorname, last_name=nachname,
                           division_id=division.id, club_name="TC Wiehltal")
                _db.session.add(p)
                spieler.append(p)
            _db.session.flush()
            team = Team(name=" & ".join(p.name for p in spieler),
                        division_id=division.id, group_id=gruppe.id,
                        player1_id=spieler[0].id, player2_id=spieler[1].id,
                        player3_id=spieler[2].id if len(spieler) > 2 else None)
            _db.session.add(team)
            _db.session.flush()
            je_gruppe[gruppe.id].append(team)

        beginn = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
        nr = 0
        for gruppe in gruppen:
            teams = je_gruppe[gruppe.id]
            for i in range(len(teams)):
                for j in range(i + 1, len(teams)):
                    m = Match(round_no=nr % 3 + 1, division_id=division.id, is_ko=False,
                              team1_id=teams[i].id, team2_id=teams[j].id,
                              round_label=f"{gruppe.name}, Runde {nr % 3 + 1}",
                              start_time=beginn + timedelta(minutes=75 * nr),
                              court=f"Platz {nr % 3 + 1}")
                    # Zwei Partien bleiben offen – "noch offen" muss auch passen.
                    if nr < 10:
                        m.satz1score1, m.satz1score2 = 6, 4
                        m.satz2score1, m.satz2score2 = 7, 5
                        m.result_entered_at = beginn + timedelta(minutes=75 * nr + 60)
                    _db.session.add(m)
                    nr += 1
        _db.session.commit()
        return division.id


@contextlib.contextmanager
def befuellter_server(befuellen):
    """Bootet die App auf einem freien Port; `befuellen(app)` legt vorher die Daten an.

    Liefert die Adresse und das, was `befuellen` zurückgibt.
    """
    db_fd, db_path = tempfile.mkstemp(suffix=".db", prefix="tennis_mobil_")
    os.close(db_fd)
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
        "WTF_CSRF_ENABLED": True,
        "SECRET_KEY": "mobil-test-secret",
    })
    with app.app_context():
        _db.create_all()
        admin = User(username=ADMIN_USER, rolle="admin")
        admin.set_password(ADMIN_PASS)
        _db.session.add(admin)
        _db.session.commit()
    ergebnis = befuellen(app)

    port = _free_port()
    server = _ServerThread(app, port)
    server.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            urllib.request.urlopen(base_url + "/login", timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    else:
        server.shutdown()
        os.unlink(db_path)
        raise RuntimeError("Server ist nicht rechtzeitig gestartet")

    try:
        yield base_url, ergebnis
    finally:
        server.shutdown()
        server.join(timeout=5)
        try:
            os.unlink(db_path)
        except OSError:
            pass


@pytest.fixture(scope="module")
def mobil_server():
    """Ein einmal je Modul gebooteter Server mit befülltem Turnier.

    Modul-scoped, weil ein Boot je Seite die Layouttests unnötig langsam macht.
    """
    with befuellter_server(_turnier_anlegen) as (url, division_id):
        yield {"url": url, "division_id": division_id}


@pytest.fixture()
def browser_context_args(browser_context_args, live_server):
    """Point the browser context at our live server so page.goto('/path') works."""
    return {**browser_context_args, "base_url": live_server}


@pytest.fixture()
def page(page):
    """Give every browser action a generous default timeout."""
    page.set_default_timeout(15000)
    return page
