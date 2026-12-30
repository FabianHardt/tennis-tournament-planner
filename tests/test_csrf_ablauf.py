"""Ein abgelaufenes CSRF-Token wirft niemanden auf eine nackte Fehlerseite.

Im Turnierbetrieb lag ein Eingabeformular oft länger offen, als das Token gültig war –
das Absenden endete dann in "Bad Request: The CSRF token has expired", und die getippten
Ergebnisse waren weg. Das Token gilt jetzt so lange wie die Sitzung; falls es doch
einmal fehlschlägt (etwa nach einem Serverneustart), führt der Weg zurück zum Formular.
"""
import pytest
from flask_wtf.csrf import CSRFError

from tennis import create_app
from tests.conftest import TEST_CONFIG


@pytest.fixture()
def csrf_app():
    """Eigene App mit aktivem CSRF-Schutz – die Testkonfiguration schaltet ihn sonst ab."""
    config = dict(TEST_CONFIG)
    config["WTF_CSRF_ENABLED"] = True
    application = create_app(config)
    from tennis.extensions import db as _db
    with application.app_context():
        _db.create_all()
    yield application
    with application.app_context():
        _db.session.remove()
        _db.drop_all()


def test_token_gilt_so_lange_wie_die_sitzung(app):
    assert app.config["WTF_CSRF_TIME_LIMIT"] is None, (
        "Ein Zeitlimit lässt Formulare ablaufen, die nur lange offen lagen")


def test_abgelaufenes_token_fuehrt_zurueck_zum_formular(csrf_app):
    """Kein 400 mit nackter Fehlerseite, sondern Umleitung mit Hinweis."""
    client = csrf_app.test_client()
    antwort = client.post("/ko/edit", data={}, follow_redirects=False)
    # Ohne Token greift der CSRF-Schutz; erwartet wird eine Umleitung, keine 400.
    assert antwort.status_code == 302, f"Erwartet 302, war {antwort.status_code}"
    # Nicht die Anmeldeseite – dann käme die Umleitung von @login_required und der
    # Test würde am CSRF-Pfad vorbeilaufen.
    assert "/login" not in antwort.headers["Location"], antwort.headers["Location"]


def test_umleitung_geht_zurueck_zum_eigenen_formular(csrf_app):
    client = csrf_app.test_client()
    antwort = client.post("/ko/edit", data={},
                          headers={"Referer": "http://localhost/ko"},
                          follow_redirects=False)
    assert antwort.status_code == 302
    assert antwort.headers["Location"].endswith("/ko"), antwort.headers["Location"]


def test_umleitung_bleibt_auf_dieser_anwendung(csrf_app):
    """Ein fremder Referrer darf nicht zum Weiterleitungsziel werden."""
    client = csrf_app.test_client()
    antwort = client.post("/ko/edit", data={},
                          headers={"Referer": "https://beispiel.invalid/phishing"},
                          follow_redirects=False)
    assert antwort.status_code == 302
    ziel = antwort.headers["Location"]
    assert "beispiel.invalid" not in ziel, f"Offene Weiterleitung nach {ziel}"
