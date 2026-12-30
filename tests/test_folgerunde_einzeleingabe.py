"""Auch ein einzeln eingetragenes Ergebnis legt die nächste Runde an."""
from tennis.extensions import db as _db
from tennis.models import Match, Team


def _trage_ein(client, division_id, runde, ausser=0):
    with client.session_transaction() as sess:
        sess["division_id"] = division_id
    ids = [m.id for m in Match.query.filter_by(division_id=division_id, round_no=runde)]
    ids = ids[ausser:]
    antworten = [client.post(f"/match/{mid}", data={
        "result_type": "normal", "satz1score1": "6", "satz1score2": "1",
        "satz2score1": "6", "satz2score2": "2", "next": "/ko"}) for mid in ids]
    assert ids and all(a.status_code == 302 for a in antworten)


def test_endrunde_laeuft_ueber_einzeleingaben_bis_zum_finale(auth_client, achtelfinale):
    def anzahl(runde):
        return Match.query.filter_by(division_id=achtelfinale, round_no=runde).count()

    _trage_ein(auth_client, achtelfinale, 99)
    assert (anzahl(100), anzahl(108)) == (4, 1)
    _trage_ein(auth_client, achtelfinale, 100)
    assert (anzahl(101), anzahl(106)) == (2, 1)
    _trage_ein(auth_client, achtelfinale, 101)
    assert (anzahl(102), anzahl(103)) == (1, 1)


def test_naechste_runde_entsteht_erst_nach_dem_letzten_spiel(auth_client, achtelfinale):
    _trage_ein(auth_client, achtelfinale, 99, ausser=1)
    assert Match.query.filter_by(division_id=achtelfinale, round_no=100).count() == 0


def test_trostrunde_bekommt_ihr_finale(auth_client, achtelfinale):
    teams = Team.query.filter_by(division_id=achtelfinale).limit(4).all()
    for nr, (a, b) in enumerate((teams[:2], teams[2:]), 1):
        _db.session.add(Match(round_no=201, is_ko=False, division_id=achtelfinale,
                              round_label=f"Platzierung R1 – {nr}", team1_id=a.id, team2_id=b.id))
    _db.session.commit()
    _trage_ein(auth_client, achtelfinale, 201)
    assert Match.query.filter_by(division_id=achtelfinale, round_no=202).count() == 2
