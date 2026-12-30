"""
Page-object style helpers for the tennis tournament browser tests.

Every function drives the real UI (clicks, form fills, navigation) exactly
the way a human admin would. Selectors are derived from the actual templates
so a template change that breaks the flow will break these tests.
"""
from playwright.sync_api import Page, expect


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
def login(page: Page, username: str = "admin", password: str = "admin") -> None:
    page.goto("/login")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("button:has-text('Anmelden')")
    # After a successful login we are redirected away from /login.
    page.wait_for_url(lambda url: "/login" not in url)


# --------------------------------------------------------------------------- #
# Divisions / Kategorien
# --------------------------------------------------------------------------- #
def create_division(page: Page, name: str) -> None:
    page.goto("/divisions")
    page.fill("input[name='name']", name)
    page.click("button:has-text('Anlegen')")
    expect(page.get_by_text(name).first).to_be_visible()


def select_division(page: Page, name: str) -> None:
    """Click the division tab in the navbar to make it the active division."""
    tab = page.locator("button.division-tab", has_text=name).first
    tab.click()
    page.wait_for_load_state("networkidle")


def set_division_discipline(page: Page, division_name: str, discipline_value: str) -> None:
    """
    Set a division's discipline (e.g. 'Mixed') via the discipline dropdown on
    the /divisions page. The dropdown auto-submits on change.
    """
    page.goto("/divisions")
    row = page.locator("article.kategorie", has=page.locator("h2", has_text=division_name)).first
    row.locator("select[name='discipline']").select_option(discipline_value)
    page.wait_for_load_state("networkidle")


# --------------------------------------------------------------------------- #
# Players
# --------------------------------------------------------------------------- #
def add_player(page: Page, first_name: str, last_name: str, gender: str | None = None) -> None:
    page.goto("/players")
    page.fill("#player-first-name", first_name)
    page.fill("#player-last-name", last_name)
    if gender:
        page.select_option("#player-gender", gender)
    page.click("form.planung button:has-text('Hinzufügen')")
    page.wait_for_load_state("networkidle")


def assign_player_to_division(page: Page, player_name: str, division_name: str) -> None:
    """Assign a pool player to a division via the inline row form."""
    page.goto("/players")
    row = page.locator("tr.pool-row", has_text=player_name).first
    row.locator("select[name='division_id']").select_option(label=division_name)
    row.locator("button:has-text('Zuordnen')").click()
    page.wait_for_load_state("networkidle")


def create_and_assign_player(
    page: Page, first_name: str, last_name: str, division_name: str, gender: str | None = None
) -> None:
    add_player(page, first_name, last_name, gender)
    assign_player_to_division(page, f"{first_name} {last_name}", division_name)


# --------------------------------------------------------------------------- #
# Teams / Paarungen
# --------------------------------------------------------------------------- #
def create_team_manually(page: Page, player1: str, player2: str, team_name: str | None = None) -> None:
    page.goto("/teams")
    page.select_option("#player1", label=player1)
    page.select_option("#player2", label=player2)
    if team_name:
        page.fill("#team-name", team_name)
    page.click("button:has-text('Team anlegen')")
    page.wait_for_load_state("networkidle")


def auto_draw_teams(page: Page) -> None:
    """The 'Losung' — randomly pair all assigned players into teams."""
    page.goto("/teams")
    page.click("button:has-text('automatisch losen')")
    page.wait_for_load_state("networkidle")


def team_count(page: Page) -> int:
    page.goto("/teams")
    # Team rows carry a delete form; count the delete buttons instead of guessing.
    return page.locator("form[action*='/teams/delete/']").count()


# --------------------------------------------------------------------------- #
# Groups
# --------------------------------------------------------------------------- #
def create_group(page: Page, name: str) -> None:
    page.goto("/groups")
    form = page.locator("form[action$='/groups']")
    form.locator("input[name='group_name']").fill(name)
    form.locator("button[type='submit']").click()
    page.wait_for_load_state("networkidle")


def distribute_teams_to_groups(page: Page, group_names: list[str]) -> None:
    """Round-robin assign every team across the given groups."""
    page.goto("/groups")
    team_row_ids = page.locator("tr[id^='team-']").evaluate_all(
        "rows => rows.map(r => r.id)"
    )
    for idx, row_id in enumerate(team_row_ids):
        group = group_names[idx % len(group_names)]
        page.goto("/groups")
        row = page.locator(f"tr#{row_id}")
        # Die Auswahl schickt das Formular per onchange ab — ein zusätzlicher Klick
        # auf „Zuweisen“ liefe ins Leere, weil die Seite dann schon neu lädt.
        row.locator("select[name='group_id']").select_option(label=group)
        page.wait_for_load_state("networkidle")


# --------------------------------------------------------------------------- #
# Schedule / round-robin
# --------------------------------------------------------------------------- #
def generate_schedule(page: Page) -> None:
    page.goto("/schedule")
    page.click("button:has-text('Spielplan erzeugen')")
    page.wait_for_load_state("networkidle")


def enter_all_round_robin_results(page: Page, s1: int = 6, s2: int = 0) -> int:
    """
    Visit every 'Ergebnis eintragen' match-edit page and record team1 winning
    s1:s2. Returns the number of matches whose result was entered.
    """
    page.goto("/schedule")
    hrefs = page.locator("a:has-text('Ergebnis eintragen'):visible").evaluate_all(
        "els => els.map(e => e.getAttribute('href'))"
    )
    for href in hrefs:
        page.goto(href)
        page.fill("input[name='satz1score1']", str(s1))
        page.fill("input[name='satz1score2']", str(s2))
        page.click("button:has-text('Speichern')")
        page.wait_for_load_state("networkidle")
    return len(hrefs)


def open_matches_count(page: Page) -> int:
    page.goto("/schedule")
    # Match status is rendered as <span class="muted">offen</span>. Scope to that
    # exact span so we don't accidentally match e.g. a division tab named "Offen".
    return page.locator("span.muted").get_by_text("offen", exact=True).count()


# --------------------------------------------------------------------------- #
# KO phase
# --------------------------------------------------------------------------- #
def generate_ko(page: Page) -> None:
    """Nur die Paarungen erzeugen – der Einzelschritt liegt unter "Erweitert"."""
    page.goto("/ko")
    # Der Bereich ist eingeklappt; ein zusammengeklapptes <details> versteckt den Knopf.
    details = page.locator("details", has=page.locator("button:has-text('KO-Spiele erzeugen')"))
    if details.count() and not details.last.evaluate("el => el.open"):
        details.last.locator("summary").click()
    page.click("button:has-text('KO-Spiele erzeugen')")
    page.wait_for_load_state("networkidle")


def _ko_form(page: Page):
    return page.locator("form[action='/ko/edit']")


def enter_all_ko_results(page: Page, s1: int = 6, s2: int = 0, max_rounds: int = 6) -> int:
    """
    Fill in the main KO bracket round by round. After each save the app
    auto-creates the next round (HF -> Finale + Platz3), so we loop until no
    empty score fields remain. Returns the number of save submissions.
    """
    submissions = 0
    for _ in range(max_rounds):
        page.goto("/ko")
        form = _ko_form(page)
        if form.count() == 0:
            break
        left = form.locator("input[name^='s1_'][name$='_1']")
        right = form.locator("input[name^='s1_'][name$='_2']")

        filled_any = False
        for i in range(left.count()):
            field = left.nth(i)
            if (field.input_value() or "").strip() == "":
                field.fill(str(s1))
                filled_any = True
        for i in range(right.count()):
            field = right.nth(i)
            if (field.input_value() or "").strip() == "":
                field.fill(str(s2))

        if not filled_any:
            break

        form.locator("button:has-text('Ergebnisse speichern')").click()
        page.wait_for_load_state("networkidle")
        submissions += 1
    return submissions
