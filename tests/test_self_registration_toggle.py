from tennis.extensions import db as _db
from tennis.models import Setting


def _set_self_registration(app, enabled):
    with app.app_context():
        s = Setting.query.filter_by(key="self_registration_enabled").first()
        if s:
            s.value = "true" if enabled else "false"
        else:
            s = Setting(key="self_registration_enabled", value="true" if enabled else "false")
            _db.session.add(s)
        _db.session.commit()


def test_register_disabled_by_default(client):
    assert client.get("/register").status_code == 302


def test_register_route_blocked_when_disabled(app, client):
    _set_self_registration(app, False)
    rv = client.get("/register", follow_redirects=True)
    assert rv.status_code == 200
    assert "deaktiviert" in rv.get_data(as_text=True)


def test_register_route_allowed_when_enabled(app, client):
    _set_self_registration(app, True)
    rv = client.get("/register")
    assert rv.status_code == 200


def test_register_link_hidden_on_login_page_when_disabled(app, client):
    _set_self_registration(app, False)
    rv = client.get("/login")
    assert "Jetzt registrieren" not in rv.get_data(as_text=True)


def test_register_link_shown_on_login_page_when_enabled(app, client):
    _set_self_registration(app, True)
    rv = client.get("/login")
    assert "Jetzt registrieren" in rv.get_data(as_text=True)


def test_config_toggle_persists_setting(auth_client, app):
    rv = auth_client.post(
        "/config",
        data={"self_registration_enabled": "on"},
        follow_redirects=True,
    )
    assert rv.status_code == 200
    with app.app_context():
        s = Setting.query.filter_by(key="self_registration_enabled").first()
        assert s.value == "true"

    rv = auth_client.post("/config", data={}, follow_redirects=True)
    assert rv.status_code == 200
    with app.app_context():
        s = Setting.query.filter_by(key="self_registration_enabled").first()
        assert s.value == "false"
