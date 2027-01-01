"""
Smoke tests: every main authenticated page must render without a 500 error.

These are deliberately shallow — they only assert the page does not blow up.
They catch import-shadowing / NameError-style regressions (e.g. a function-local
`from tennis.models import Setting` that turns the module-level `Setting` into an
unbound local and crashes the whole view) that unit tests on the happy path miss.
"""
import pytest


# GET pages that require an active division + login.
AUTHENTICATED_PAGES = [
    "/players",
    "/teams",
    "/vereine",
    "/groups",
    "/schedule",
    "/swiss",
    "/ko",
    "/freizeit",
    "/divisions",
    "/export/teilnehmerliste",
    "/export/bilder",
    "/",
]


@pytest.mark.parametrize("path", AUTHENTICATED_PAGES)
def test_page_renders_without_server_error(auth_client, tournament, path):
    rv = auth_client.get(path)
    assert rv.status_code != 500, (
        f"GET {path} returned 500. Body:\n{rv.data.decode(errors='replace')[:800]}"
    )
    # A redirect (302) to login or dashboard is acceptable; a hard error is not.
    assert rv.status_code in (200, 302), f"GET {path} unexpected status {rv.status_code}"


# Public legal pages: must render without login, for any visitor.
PUBLIC_PAGES = [
    "/impressum",
    "/datenschutz",
]


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_page_renders_without_login(client, path):
    rv = client.get(path)
    assert rv.status_code == 200, (
        f"GET {path} returned {rv.status_code}. Body:\n{rv.data.decode(errors='replace')[:800]}"
    )
