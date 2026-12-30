"""
End-to-end browser tests covering the core tournament workflow through the UI:

    Spieler anlegen  ->  Paarungen/Auslosung  ->  Spielplan/Losung
    ->  Ergebniseingabe  ->  KO-Phase bis Endplatzierung

Each test runs against a fresh app + SQLite DB (see conftest.live_server) and
drives a headless Chromium browser via Playwright.
"""
import pytest
from playwright.sync_api import Page, expect

from . import pages

pytestmark = pytest.mark.browser


def test_login_as_admin(page: Page, live_server):
    """The admin can log in and reach an admin-only page."""
    pages.login(page)
    page.goto("/divisions")
    # /divisions is admin-only; a non-admin would be redirected away.
    expect(page.get_by_role("heading", name="Kategorien", exact=True)).to_be_visible()


def test_create_player_and_manual_pairing(page: Page, live_server):
    """
    Anlage der Spieler + Paarungen (manuell):
    create a division, add two players, assign them, then build a team by hand.
    """
    pages.login(page)
    pages.create_division(page, "Manuelltest")
    pages.select_division(page, "Manuelltest")

    pages.create_and_assign_player(page, "Roger", "Federer", "Manuelltest")
    pages.create_and_assign_player(page, "Rafael", "Nadal", "Manuelltest")

    pages.create_team_manually(page, "Roger Federer", "Rafael Nadal", team_name="Team GOAT")

    page.goto("/teams")
    # Als Admin auf einer Nicht-Einzel-Kategorie steht der Teamname im
    # Inline-Umbenennen-Feld (<input value=…>), nicht als Textknoten – daher
    # den Input-Wert prüfen statt get_by_text().
    expect(page.locator("table input[name='team_name']").first).to_have_value("Team GOAT")
    assert pages.team_count(page) == 1


def test_auto_draw_creates_pairings(page: Page, live_server):
    """Losung: the auto-draw pairs all assigned players into teams."""
    pages.login(page)
    pages.create_division(page, "Losungstest")
    pages.select_division(page, "Losungstest")

    for i in range(1, 5):  # 4 players -> 2 teams
        pages.create_and_assign_player(page, f"Spieler{i}", f"Nach{i}", "Losungstest")

    pages.auto_draw_teams(page)
    assert pages.team_count(page) == 2


def test_full_tournament_flow_to_ko(page: Page, live_server):
    """
    Vollständiger Durchlauf:
      12 Spieler -> Losung (6 Teams) -> 2 Gruppen -> Spielplan
      -> Ergebniseingabe (Vorrunde) -> KO-Phase -> Finale -> Endplatzierung
    """
    pages.login(page)
    pages.create_division(page, "E2E Cup")
    pages.select_division(page, "E2E Cup")

    # --- Spieler anlegen & zuordnen (12 Spieler) ---
    for i in range(1, 13):
        pages.create_and_assign_player(page, f"P{i:02d}", f"Test{i:02d}", "E2E Cup")

    # --- Losung: Teams automatisch bilden (6 Teams) ---
    pages.auto_draw_teams(page)
    assert pages.team_count(page) == 6

    # --- Zwei Gruppen anlegen & Teams verteilen (3 + 3) ---
    pages.create_group(page, "Gruppe A")
    pages.create_group(page, "Gruppe B")
    pages.distribute_teams_to_groups(page, ["Gruppe A", "Gruppe B"])

    # --- Spielplan erzeugen (Jeder-gegen-Jeden je Gruppe) ---
    pages.generate_schedule(page)
    page.goto("/schedule")
    match_links = page.locator("a:has-text('Ergebnis eintragen'):visible")
    # 2 Gruppen à 3 Teams = 2 * C(3,2) = 6 Vorrundenspiele
    expect(match_links).to_have_count(6)

    # --- Ergebniseingabe Vorrunde ---
    entered = pages.enter_all_round_robin_results(page, s1=6, s2=0)
    assert entered == 6
    # Nach Eingabe aller Ergebnisse gibt es keine offenen Spiele mehr.
    assert pages.open_matches_count(page) == 0

    # --- KO-Phase erzeugen ---
    pages.generate_ko(page)
    page.goto("/ko")
    # ko_per_group=2, 2 Gruppen -> 2 Halbfinale in der Haupt-Runde.
    ko_form = page.locator("form[action='/ko/edit']")
    expect(ko_form).to_be_visible()
    expect(ko_form.locator("input[name^='s1_'][name$='_1']")).to_have_count(2)

    # --- KO-Ergebnisse erfassen (HF -> Finale + Platz3 -> ...) ---
    submissions = pages.enter_all_ko_results(page, s1=6, s2=0)
    # Mindestens zwei Speichervorgänge: Halbfinale, dann Finale/Platz3.
    assert submissions >= 2

    # --- Endplatzierung prüfen ---
    page.goto("/ko")
    expect(page.get_by_text("Endgültige Platzierungen")).to_be_visible()
    lagen = page.locator(".ko-round-title:visible").evaluate_all(
        "ts => ts.map(t => { const r = t.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)].join(); })")
    assert lagen and len(set(lagen)) == len(lagen), "Überschriften im Turnierbaum liegen übereinander"
    # Das Finale darf nicht mehr als "noch nicht erstellt" (TBD) dastehen.
    assert page.get_by_text("TBD – Sieger HF 1").count() == 0
    # Es wurden KO-Ergebnisse gespeichert (mind. eine 6 im Bracket sichtbar).
    body = page.locator("body").inner_text()
    assert "6" in body


def test_mixed_tournament_flow_to_ko(page: Page, live_server):
    """
    Mixed-Turnier: eigene Disziplin-Regel (Team = 1 Mann + 1 Frau).
      4 Männer + 4 Frauen -> Losung (4 Mixed-Teams) -> 2 Gruppen -> Spielplan
      -> Ergebniseingabe -> KO-Phase -> Finale -> Endplatzierung
    """
    pages.login(page)
    pages.create_division(page, "Mixed Cup")
    # Aktiv setzen VOR dem Setzen der Disziplin: sobald eine Disziplin gesetzt
    # ist, zeigt der Navbar-Tab die Disziplin ("Mixed") statt des Namens an.
    pages.select_division(page, "Mixed Cup")
    pages.set_division_discipline(page, "Mixed Cup", "Mixed")

    # --- Spieler anlegen & zuordnen: 4 Männer + 4 Frauen ---
    for i in range(1, 5):
        pages.create_and_assign_player(page, f"Herr{i:02d}", "Mann", "Mixed Cup", gender="Mann")
        pages.create_and_assign_player(page, f"Frau{i:02d}", "Frau", "Mixed Cup", gender="Frau")

    # Auf der Teams-Seite muss das Mixed-Formular erscheinen (getrennt nach Geschlecht).
    page.goto("/teams")
    expect(page.get_by_text("Spieler 1 – Mann")).to_be_visible()
    expect(page.get_by_text("Spieler 2 – Frau")).to_be_visible()

    # --- Losung: Mixed-Teams (je 1 Mann + 1 Frau) ---
    pages.auto_draw_teams(page)
    assert pages.team_count(page) == 4

    # --- Zwei Gruppen anlegen & Teams verteilen (2 + 2) ---
    pages.create_group(page, "Gruppe A")
    pages.create_group(page, "Gruppe B")
    pages.distribute_teams_to_groups(page, ["Gruppe A", "Gruppe B"])

    # --- Spielplan erzeugen ---
    pages.generate_schedule(page)
    page.goto("/schedule")
    # 2 Gruppen à 2 Teams = 2 * C(2,2) = 2 Vorrundenspiele
    expect(page.locator("a:has-text('Ergebnis eintragen'):visible")).to_have_count(2)

    # --- Ergebniseingabe Vorrunde ---
    entered = pages.enter_all_round_robin_results(page, s1=6, s2=0)
    assert entered == 2
    assert pages.open_matches_count(page) == 0

    # --- KO-Phase erzeugen ---
    pages.generate_ko(page)
    page.goto("/ko")
    ko_form = page.locator("form[action='/ko/edit']")
    expect(ko_form).to_be_visible()
    # ko_per_group=2, 2 Gruppen -> 2 Halbfinale.
    expect(ko_form.locator("input[name^='s1_'][name$='_1']")).to_have_count(2)

    # --- KO-Ergebnisse erfassen (HF -> Finale + Platz3) ---
    submissions = pages.enter_all_ko_results(page, s1=6, s2=0)
    assert submissions >= 2

    # --- Endplatzierung prüfen ---
    page.goto("/ko")
    expect(page.get_by_text("Endgültige Platzierungen")).to_be_visible()
    assert page.get_by_text("TBD – Sieger HF 1").count() == 0
