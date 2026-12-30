"""Bremse gegen Massenanmeldungen, auch hinter dem Reverse Proxy je Besucher."""
import pytest

from tennis import create_app
from tennis.extensions import db, limiter


@pytest.fixture()
def besucher(monkeypatch):
    def bauen(proxys):
        monkeypatch.setenv("TRUSTED_PROXIES", str(proxys))
        app = create_app({"TESTING": True, "SECRET_KEY": "test", "WTF_CSRF_ENABLED": False,
                          "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
        with app.app_context():
            db.create_all()
        limiter.reset()

        def sende(pfad, ip):
            return app.test_client().post(pfad, data={}, headers={"X-Forwarded-For": ip})
        return sende
    vorher = limiter.enabled
    limiter.enabled = True
    yield bauen
    limiter.reset()
    limiter.enabled = vorher


def test_registrierung_wird_gebremst(besucher):
    sende = besucher(1)
    antworten = [sende("/register", "10.0.0.1") for _ in range(21)]
    assert [a.status_code for a in antworten] == [302] * 20 + [429]
    assert "Bitte warten Sie etwas" in antworten[-1].get_data(as_text=True)


def test_hinter_dem_proxy_zaehlt_jeder_besucher_einzeln(besucher):
    sende = besucher(1)
    assert [sende("/login", "10.0.0.1").status_code for _ in range(11)][-1] == 429
    assert sende("/login", "10.0.0.2").status_code == 302


def test_ohne_proxy_laesst_sich_die_ip_nicht_vortaeuschen(besucher):
    sende = besucher(0)
    assert [sende("/login", f"10.0.0.{i}").status_code for i in range(11)][-1] == 429

