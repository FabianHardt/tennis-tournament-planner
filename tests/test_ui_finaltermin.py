"""Der Finaltermin lässt sich über /divisions setzen und steht im KO-Zeitplankasten."""
from datetime import datetime

from tennis.extensions import db as _db
from tennis.models import Division


def test_divisions_zeigt_und_setzt_finaltermin(app, auth_client, tournament):
    html = auth_client.get("/divisions").data.decode("utf-8")
    assert "Finaltermin" in html and 'name="finale_date"' in html

    with app.app_context():
        div_ids = [d.id for d in Division.query.all()]

    for div_id in div_ids:
        auth_client.post(f"/divisions/{div_id}/finale-start",
                         data={"finale_date": "2026-08-15", "finale_time": "17:00"},
                         follow_redirects=True)
    with app.app_context():
        assert all(_db.session.get(Division, d).finale_start == datetime(2026, 8, 15, 17, 0)
                   for d in div_ids)

    # Der KO-Bereich zeigt den Termin und die daraus abgeleitete Halbfinal-Zeit an.
    html = auth_client.get("/ko").data.decode("utf-8")
    assert "15.08.2026 um 17:00" in html, "Finaltermin fehlt im KO-Zeitplankasten"

    for div_id in div_ids:
        auth_client.post(f"/divisions/{div_id}/finale-start",
                         data={"loeschen": "1", "finale_date": "2026-08-15",
                               "finale_time": "17:00"}, follow_redirects=True)
    with app.app_context():
        assert all(_db.session.get(Division, d).finale_start is None for d in div_ids)

    assert "kein fester Finaltermin" in auth_client.get("/ko").data.decode("utf-8")


def test_halb_ausgefuelltes_formular_loescht_nicht(app, auth_client, tournament):
    """Ein leeres Datums- oder Zeitfeld ist eine unfertige Eingabe, kein Löschbefehl."""
    with app.app_context():
        div_id = Division.query.first().id

    auth_client.post(f"/divisions/{div_id}/finale-start",
                     data={"finale_date": "2026-08-15", "finale_time": "17:00"},
                     follow_redirects=True)

    for unvollstaendig in ({"finale_date": "2026-08-16", "finale_time": ""},
                           {"finale_date": "", "finale_time": "18:00"}):
        antwort = auth_client.post(f"/divisions/{div_id}/finale-start",
                                   data=unvollstaendig, follow_redirects=True)
        text = antwort.data.decode("utf-8")
        assert "Bitte Datum und Uhrzeit" in text
        assert "entfernt" not in text
        with app.app_context():
            assert (_db.session.get(Division, div_id).finale_start
                    == datetime(2026, 8, 15, 17, 0)), "Termin wurde ungewollt verändert"


def test_ungueltiger_finaltermin_wird_abgewiesen(app, auth_client, tournament):
    with app.app_context():
        div_id = Division.query.first().id

    antwort = auth_client.post(f"/divisions/{div_id}/finale-start",
                               data={"finale_date": "kein-datum", "finale_time": "17:00"},
                               follow_redirects=True)
    assert "Ungültiges Datums-/Zeitformat" in antwort.data.decode("utf-8")
    with app.app_context():
        assert _db.session.get(Division, div_id).finale_start is None
