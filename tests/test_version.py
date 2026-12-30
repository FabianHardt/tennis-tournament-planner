"""Die Fußzeile zeigt Admins, welche Version läuft."""


def test_nur_admins_sehen_die_version(app, auth_client):
    app.jinja_env.globals["app_version"] = "v9.8.7"
    assert "Version v9.8.7" in auth_client.get("/").text
    auth_client.post("/logout")
    assert "v9.8.7" not in auth_client.get("/").text
