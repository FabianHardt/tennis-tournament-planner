"""
Die Anzahl Swiss-Runden (`swiss_rounds`) soll auch mitten im laufenden
Turnier erhöht werden können, ohne bereits eingetragene Ergebnisse
zurückzusetzen. Die Rundenzahl wird bei jedem Aufruf frisch aus der
Konfiguration gelesen - es gibt bewusst kein 'Turnier beendet'-Flag,
das eine spätere Erhöhung blockieren würde.
"""
from tennis.extensions import db as _db
from tennis.models import Setting, SwissMatch


def _enter_results(auth_client, app, round_no):
    with app.app_context():
        matches = SwissMatch.query.filter_by(round_no=round_no).all()
        form = {"csrf_token": "x"}
        for m in matches:
            form[f"satz1score1_{m.id}"] = "6"
            form[f"satz1score2_{m.id}"] = "3"
            form[f"match_{m.id}"] = "1"
    auth_client.post(f"/swiss?round={round_no}", data=form)


def test_increasing_swiss_rounds_mid_tournament_keeps_existing_results(auth_client, app, tournament):
    with app.app_context():
        _db.session.add(Setting(key="swiss_rounds", value="2"))
        _db.session.commit()

    auth_client.post("/swiss/generate", data={"round": 1})
    _enter_results(auth_client, app, 1)
    auth_client.post("/swiss/generate", data={"round": 2})
    _enter_results(auth_client, app, 2)

    # Nach Runde 2 (= konfiguriertes Maximum) zeigt die Seite die finale Tabelle.
    rv = auth_client.get("/swiss?round=2")
    html = rv.get_data(as_text=True)
    assert "Finale Runde" in html or "Finaler Punktestand" in html

    with app.app_context():
        round1_before = {
            m.id: (m.satz1score1, m.satz1score2)
            for m in SwissMatch.query.filter_by(round_no=1).all()
        }

    # Admin erhöht die Rundenzahl nachträglich.
    with app.app_context():
        s = Setting.query.filter_by(key="swiss_rounds").first()
        s.value = "3"
        _db.session.commit()

    rv = auth_client.get("/swiss?round=2")
    assert 'round=3' in rv.get_data(as_text=True), "Link zur neuen Runde 3 sollte jetzt erscheinen"

    # Runde 3 muss jetzt ausdrücklich erzeugt werden – ein Seitenaufruf legt nichts mehr an.
    rv = auth_client.post("/swiss/generate", data={"round": 3}, follow_redirects=True)
    assert rv.status_code == 200

    with app.app_context():
        round3_matches = SwissMatch.query.filter_by(round_no=3).all()
        assert len(round3_matches) > 0, "Runde 3 sollte nach dem Erzeugen existieren"

        round1_after = {
            m.id: (m.satz1score1, m.satz1score2)
            for m in SwissMatch.query.filter_by(round_no=1).all()
        }
        assert round1_after == round1_before, "Ergebnisse aus Runde 1 dürfen nicht zurückgesetzt werden"
