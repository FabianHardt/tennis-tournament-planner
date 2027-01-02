"""Rollen und Rechte: jede Route ist zugeordnet, und jede Rolle darf genau das Vorgesehene."""
import re
from datetime import datetime, timedelta

import pytest
import sqlalchemy as sa
from flask import render_template_string

from tennis import zugriff
from tennis.extensions import db
from tennis.models import Division, FreizeitMatch, Match, Player, Setting, Team, User, Verein
from tests.conftest import plaetze_fuer_teilnehmer
from tests.test_nur_admins import ROUTEN

#: Ohne Login erreichbar. Wer hier etwas ergänzt, macht eine Seite für alle sichtbar.
OEFFENTLICH = {
    "anmeldungen.manifest", "auth.login", "auth.logout", "auth.register", "divisions.division_select",
    "export_images.division_png", "export_images.division_txt", "groups.groups",
    "durchsage.aktuell", "handbuch.handbuch_root", "handbuch.spieler", "ko.ko_view",
    "main.datenschutz", "main.impressum", "main.index", "main.startseite_heute",
    "schedule.my_schedule", "schedule.my_schedule_ics", "schedule.participants_list_legacy",
    "schedule.participants_list_pdf_legacy", "schedule.schedule", "schedule.schedule_board",
    "schedule.standings", "swiss.swiss",
}

#: Was der Anmeldezugang neben den öffentlichen Seiten erreicht.
ANMELDUNG = {
    "anmeldungen.liste", "anmeldungen.neu", "anmeldungen.bearbeiten", "anmeldungen.fertig",
    "anmeldungen.abmelden", "anmeldungen.wieder_anmelden", "anmeldungen.spieler_suche",
    "handbuch.turnierleitung",
}


#: Was die übrigen Rollen neben den öffentlichen Seiten erreichen.
SPIELBETRIEB = {
    "schedule.match_edit", "ko.ko_edit_results", "ko.plate34_edit_results", "ko.plate913_edit_results",
    "freizeit.freizeit", "platzvergabe.plaetze", "platzvergabe.auswahl", "platzvergabe.aufrufen",
    "platzvergabe.beginn", "platzvergabe.zuruecknehmen", "handbuch.turnierleitung",
}
ANZEIGE = {"schedule.anzeigetafel", "groups.auslosung_live", "handbuch.turnierleitung"}

#: Nur für Admins, die Turnierleitung darf alles andere.
NUR_ADMIN = {"config", "konten", "turniere"}


def _endpunkte(app):
    return {name: view for name, view in app.view_functions.items() if name != "static"}


def _anmelden(client, rolle):
    client.post("/logout")
    konto = User(username=f"konto-{rolle}", rolle=rolle)
    konto.set_password("geheim")
    db.session.add(konto)
    db.session.commit()
    return client.post("/login", data={"username": konto.username, "password": "geheim"})


def test_jede_route_ist_oeffentlich_oder_nennt_ihr_recht(app):
    ohne = [name for name, view in _endpunkte(app).items() if not hasattr(view, "zugriff")]
    assert not ohne, f"@braucht oder @oeffentlich fehlt: {ohne}"
    assert {name for name, view in _endpunkte(app).items() if view.zugriff is None} == OEFFENTLICH


def test_route_ohne_angabe_bleibt_gesperrt(app, auth_client):
    app.view_functions["main.impressum"] = lambda: "vergessen"
    assert auth_client.get("/impressum").status_code == 403


def _erlaubt(app, rolle):
    """Die nicht öffentlichen Routen, die diese Rolle erreichen soll."""
    if rolle in ("admin", "turnierleitung"):
        gesperrt = NUR_ADMIN if rolle == "turnierleitung" else set()
        return {name for name in _endpunkte(app) if name.split(".")[0] not in gesperrt} - OEFFENTLICH
    return {"spielbetrieb": SPIELBETRIEB, "anmeldung": ANMELDUNG, "anzeige": ANZEIGE}[rolle]


@pytest.mark.parametrize("rolle", zugriff.ROLLEN)
def test_jede_rolle_erreicht_genau_ihre_routen(app, rolle):
    rechte = zugriff.ROLLEN[rolle].rechte
    assert {name for name, view in _endpunkte(app).items() if view.zugriff in rechte} == _erlaubt(app, rolle)


@pytest.mark.parametrize("rolle", ["turnierleitung", "spielbetrieb", "anzeige"])
def test_gesperrte_routen_aendern_nichts_und_erlaubte_seiten_oeffnen(app, client, tournament, rolle):
    db.session.add_all([Setting(key="freizeit_enabled", value="true"),
                        Setting(key="ruhmeshalle_enabled", value="true"),
                        Setting(key="nuliga_enabled", value="true"),
                        Verein(name="TC Muster", schluessel="tc muster"), Match(
        round_no=1, division_id=tournament["division_id"],
        team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"])])
    db.session.commit()
    _anmelden(client, rolle)
    adapter, erlaubt = app.url_map.bind("localhost"), _erlaubt(app, rolle)
    vorher = _bestand()
    for methode, pfad in map(str.split, ROUTEN):
        endpunkt = adapter.match(pfad, method=methode)[0]
        if endpunkt in erlaubt:
            if methode == "GET" and "/1/2" not in pfad and "auswahl" not in pfad \
                    and pfad not in ("/aenderungen/1", "/export/urkunden.pdf", "/groups/auslosen"):
                assert client.get(pfad).status_code in (200, 404), pfad
        elif endpunkt not in OEFFENTLICH:
            assert client.open(pfad, method=methode, data={"name": "x"}).status_code == 302, pfad
    assert _bestand() == vorher


def _bestand():
    return [sorted(db.session.execute(sa.select(tabelle.c.id)).scalars()) for tabelle in
            (User.__table__, Player.__table__, Team.__table__, Match.__table__, Division.__table__)]


def test_spielbetrieb_traegt_ergebnisse_ein_aber_lost_nicht_aus(app, client, tournament):
    teams = tournament["teams"]
    db.session.add_all([Setting(key="freizeit_enabled", value="true"), Setting(key="swiss_enabled", value="true")])
    spiel = Match(round_no=1, division_id=tournament["division_id"], team1_id=teams["A1"], team2_id=teams["A2"])
    db.session.add(spiel)
    db.session.commit()
    assert _anmelden(client, "spielbetrieb").location == "/plaetze"
    client.post(f"/match/{spiel.id}", data={"result_type": "normal", "satz1score1": "9", "satz1score2": "4"})
    db.session.refresh(spiel)
    assert (spiel.satz1score1, spiel.satz1score2) == (9, 4)

    for pfad, daten in (("/freizeit", {"draw_teams": "1"}), ("/freizeit", {"set_freizeit_schedule": "1"}),
                        ("/swiss", {"set_swiss_schedule": "1"}), ("/groups", {"name": "Neu"})):
        antwort = client.post(pfad, data=daten, follow_redirects=True).get_data(as_text=True)
        assert "Nur die Turnierleitung" in antwort, (pfad, daten)
    assert FreizeitMatch.query.count() == 0
    freizeit = client.get("/freizeit").get_data(as_text=True)
    assert "Ergebnisse speichern" in freizeit
    assert "draw_teams" not in freizeit and "set_freizeit_schedule" not in freizeit


def test_spielbetrieb_sieht_keine_handynummern(app, client, tournament):
    for spieler in Player.query:
        spieler.mobile_phone = "0170 5550123"
    db.session.add_all([Setting(key="freizeit_enabled", value="true"), Setting(key="swiss_enabled", value="true")])
    db.session.commit()
    _anmelden(client, "spielbetrieb")
    for pfad in ("/", "/plaetze", "/schedule", "/schedule/board", "/groups", "/ko", "/swiss", "/freizeit",
                 "/mein-spielplan"):
        antwort = client.get(pfad)
        assert antwort.status_code == 200, pfad
        assert "0170" not in antwort.get_data(as_text=True), pfad


@pytest.mark.parametrize("rolle", zugriff.ROLLEN)
def test_verlinkte_seiten_darf_jede_rolle_auch_oeffnen(app, client, tournament, rolle):
    """Kein Menüpunkt, Knopf oder Hinweis führt auf eine Seite, die das Konto abweist."""
    db.session.add_all([Setting(key="freizeit_enabled", value="true"), Setting(key="swiss_enabled", value="true")])
    db.session.add(Match(round_no=1, division_id=tournament["division_id"],
                         team1_id=tournament["teams"]["A1"], team2_id=tournament["teams"]["A2"]))
    db.session.commit()
    _anmelden(client, rolle)
    adapter = app.url_map.bind("localhost")
    rechte = zugriff.ROLLEN[rolle].rechte
    offen, gesehen = {"/", "/plaetze", "/schedule", "/ko", "/swiss", "/freizeit", "/groups"}, set()
    while offen:
        pfad = offen.pop()
        gesehen.add(pfad)
        view = app.view_functions[adapter.match(pfad, method="GET")[0]]
        if view.zugriff is not None and view.zugriff not in rechte:
            continue
        antwort = client.get(pfad)
        if antwort.mimetype != "text/html":
            continue
        html = antwort.get_data(as_text=True)
        for methode, ziel in [("GET", z) for z in re.findall(r'href="(/[^"#?]*)', html)] + [
                ("POST", z) for z in re.findall(r'action="(/[^"#?]*)', html)]:
            if ziel.startswith(("/static", "/handbuch")):
                continue
            if methode not in adapter.allowed_methods(ziel):
                methode = "GET"  # Suchformulare
            recht = app.view_functions[adapter.match(ziel, method=methode)[0]].zugriff
            assert recht is None or recht in rechte, f"{pfad} verlinkt {ziel}"
            if methode == "GET" and ziel not in gesehen and not re.search(r"\d|export|\.", ziel):
                offen.add(ziel)


def test_admin_darf_alles():
    assert zugriff.ROLLEN["admin"].rechte == set(zugriff.RECHTE)


def test_jede_gesperrte_route_wird_in_test_nur_admins_aufgerufen(app):
    adapter = app.url_map.bind("localhost")
    geprueft = {adapter.match(pfad, method=methode)[0] for methode, pfad in map(str.split, ROUTEN)}
    gesperrt = set(_endpunkte(app)) - OEFFENTLICH - ANMELDUNG
    assert gesperrt <= geprueft, sorted(gesperrt - geprueft)


def test_ohne_login_fuehrt_jede_geschuetzte_seite_zur_anmeldung(app, client):
    for methode, pfad in map(str.split, ROUTEN):
        if (methode, pfad) == ("POST", "/groups") or pfad == "/swiss":
            continue  # öffentliche Seiten, die das Speichern selbst prüfen
        antwort = client.open(pfad, method=methode)
        assert antwort.status_code == 302 and "/login" in antwort.location, pfad


def test_unbekannte_rolle_darf_nichts(app, client):
    _anmelden(client, "gibtsnicht")
    assert client.get("/anmeldungen").status_code == 302
    assert client.get("/config").status_code == 302


def test_unbekanntes_recht_faellt_sofort_auf(app):
    with pytest.raises(ValueError):
        zugriff.braucht("ergebnise")
    with app.test_request_context(), pytest.raises(ValueError):
        render_template_string('{{ darf("ergebnise") }}')


@pytest.mark.parametrize("rolle, dauer", [
    ("admin", None), ("turnierleitung", None), ("spielbetrieb", 3), ("anmeldung", 365), ("anzeige", 30)])
def test_dauer_der_anmeldung(app, client, rolle, dauer):
    antwort = _anmelden(client, rolle)
    # Nur im Ablaufdatum suchen: Die Signatur davor enthält manchmal zufällig „1970“.
    merker = [c for c in antwort.headers.getlist("Set-Cookie") if c.startswith("remember_token=") and "Expires=" in c
              and "1970" not in c.split("Expires=")[1]]
    if dauer is None:
        assert not merker
    else:
        ablauf = datetime.strptime(merker[0].split("Expires=")[1].split(";")[0], "%a, %d %b %Y %H:%M:%S GMT")
        assert abs(ablauf - datetime.now() - timedelta(days=dauer)) < timedelta(days=1)


@pytest.mark.vor_dem_turnier
@pytest.mark.parametrize("rolle, sieht", [
    (None, False), ("admin", True), ("turnierleitung", True), ("spielbetrieb", True), ("anmeldung", True),
    ("anzeige", False)])
def test_sicht_auf_namen_und_plaetze(app, client, tournament, rolle, sieht):
    client.post("/logout")
    db.session.add(Setting(key="tournament_start_date", value=f"{datetime.now() + timedelta(days=60):%Y-%m-%d}"))
    db.session.commit()
    plaetze_fuer_teilnehmer("nie")
    if rolle:
        _anmelden(client, rolle)
    assert client.get("/schedule").status_code == (200 if sieht else 403)
    with client:
        client.get("/")
        assert zugriff.darf("plaetze_immer") is sieht
