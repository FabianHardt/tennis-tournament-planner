"""
Security-Hardening: HTTP-Header, Cookie-Flags, Flash-Message-Escaping.
"""
from tennis.extensions import db as _db
from tennis.models import Team


def test_security_headers_present(client):
    rv = client.get("/login")
    assert rv.headers.get("X-Content-Type-Options") == "nosniff"
    assert rv.headers.get("X-Frame-Options") == "DENY"
    assert rv.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in rv.headers.get("Permissions-Policy", "")
    csp = rv.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp


def test_session_cookie_is_httponly_and_samesite(app):
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_flash_message_is_escaped_not_rendered_as_html(auth_client, app, tournament):
    # Teamname mit HTML-Payload umbenennen; die Flash-Message darf das nicht
    # als rohes HTML ausgeben (frueher: {{ message|safe }} in layout.html).
    team_id = tournament["teams"]["A1"]
    payload = "<script>alert(1)</script>"
    rv = auth_client.post(
        f"/teams/rename/{team_id}",
        data={"team_name": payload},
        follow_redirects=True,
    )
    html = rv.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html

    with app.app_context():
        team = _db.session.get(Team, team_id)
        assert team.name == payload  # der Name selbst wird unveraendert gespeichert
