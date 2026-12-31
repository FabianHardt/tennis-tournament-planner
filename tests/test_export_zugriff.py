"""Zugriff auf den Export-Bereich: Seiten nur für Admins, Bild-/Text-URLs offen.

Die reinen PNG-/TXT-Dateien bleiben absichtlich ohne Login abrufbar, damit per
"Bild-Link kopieren" weitergegebene Links bei den Empfängern funktionieren.
"""
import pytest

from tennis.extensions import db as _db
from tennis.models import User

EXPORT_SEITEN = [
    "/export/",
    "/export/bilder",
    "/export/teilnehmerliste",
    "/export/teilnehmerliste/pdf",
    "/export/siegerehrung",
    "/export/siegerehrung.pdf",
    "/export/urkunden",
    "/export/aushang.pdf",
    "/spielleiterplan/pdf",
]


@pytest.fixture()
def anon_client(auth_client, tournament):
    """Abgemeldeter Besucher — siehe tests/test_public_courts.py zur g-Cache-Falle."""
    auth_client.post("/logout", follow_redirects=True)
    return auth_client


@pytest.fixture()
def helfer_client(app, auth_client, tournament):
    """Angemeldeter Nutzer ohne Admin-Rechte."""
    with app.app_context():
        helfer = User(username="helfer", rolle="anmeldung")
        helfer.set_password("helfer")
        _db.session.add(helfer)
        _db.session.commit()

    auth_client.post("/logout", follow_redirects=True)
    rv = auth_client.post("/login", data={"username": "helfer", "password": "helfer"})
    assert rv.status_code in (200, 302)
    with auth_client.session_transaction() as sess:
        sess["division_id"] = tournament["division_id"]
    return auth_client


@pytest.mark.parametrize("path", EXPORT_SEITEN)
def test_admin_reaches_every_export(auth_client, tournament, path):
    assert auth_client.get(path).status_code == 200


@pytest.mark.parametrize("path", EXPORT_SEITEN)
def test_anonymous_visitor_is_redirected(anon_client, path):
    rv = anon_client.get(path)
    assert rv.status_code == 302
    assert "/login" in rv.headers["Location"]


@pytest.mark.parametrize("path", EXPORT_SEITEN)
def test_non_admin_is_redirected_to_start(helfer_client, path):
    rv = helfer_client.get(path)
    assert rv.status_code == 302
    assert "/login" not in rv.headers["Location"]


def test_image_and_text_urls_stay_public(anon_client, tournament):
    div_id = tournament["division_id"]
    assert anon_client.get(f"/export/division/{div_id}.png").status_code == 200
    assert anon_client.get(f"/export/division/{div_id}.txt").status_code == 200


def test_export_overview_links_to_all_three_exports(auth_client, tournament):
    html = auth_client.get("/export/").get_data(as_text=True)
    assert "/spielleiterplan/pdf" in html
    assert "/export/teilnehmerliste" in html
    assert "/export/bilder" in html


@pytest.mark.parametrize("alt,neu", [
    ("/participants_list", "/export/teilnehmerliste"),
    ("/participants_list/pdf", "/export/teilnehmerliste/pdf"),
])
def test_old_participants_list_urls_redirect(anon_client, alt, neu):
    """Gespeicherte Links auf die alte Adresse müssen weiter ans Ziel führen."""
    rv = anon_client.get(alt)
    assert rv.status_code == 301
    assert rv.headers["Location"].endswith(neu)
