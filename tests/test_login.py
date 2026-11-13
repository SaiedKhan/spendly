"""Route tests for Step 3 — Login and logout.

Every test reaches the app through the `client` fixture in conftest.py, which
imports app.py fresh against a throwaway database. Importing app at module
scope instead would run init_db()/seed_db() against the developer's real
spendly.db before any fixture could redirect DB_PATH.

The demo credentials below exist because importing app seeds the temp database
as a side effect. The error string is hardcoded rather than imported from
app.py on purpose: importing it would make the tests that pin the spec's
wording tautological, and unable to catch drift.
"""

import pytest

import database.db as dbmod
from conftest import REAL_DB_PATH

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
DEMO_NAME = "Demo User"

INVALID_ERROR = "Invalid email or password."


def post(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Submit the login form, overriding either field."""
    return client.post("/login", data={"email": email, "password": password})


def body_of(response):
    return response.get_data(as_text=True)


def demo_user_id():
    """Read through a connection of our own, not the app's."""
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT id FROM users WHERE email = ?", (DEMO_EMAIL,)
        ).fetchone()["id"]
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Safety net                                                          #
# ------------------------------------------------------------------ #

def test_route_tests_never_touch_the_real_database(client):
    assert dbmod.DB_PATH != REAL_DB_PATH
    assert "spendly.db" not in dbmod.DB_PATH


# ------------------------------------------------------------------ #
# GET                                                                 #
# ------------------------------------------------------------------ #

def test_get_renders_the_form(client):
    response = client.get("/login")
    assert response.status_code == 200
    page = body_of(response)
    assert 'name="email"' in page
    assert 'name="password"' in page


def test_get_posts_back_to_itself(client):
    assert 'action="/login"' in body_of(client.get("/login"))


def test_get_sets_no_cookie(client):
    """Rendering the form touches no session, so no cookie is issued."""
    assert "Set-Cookie" not in client.get("/login").headers


# ------------------------------------------------------------------ #
# Successful login                                                    #
# ------------------------------------------------------------------ #

def test_valid_credentials_set_the_session(client):
    post(client)
    with client.session_transaction() as sess:
        assert sess["user_id"] == demo_user_id()
        assert sess["user_name"] == DEMO_NAME


def test_valid_credentials_redirect_to_the_landing_page(client):
    response = post(client)
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_user_id_is_an_integer(client):
    """The spec pins the type; a str would break every `WHERE user_id = ?`."""
    post(client)
    with client.session_transaction() as sess:
        assert isinstance(sess["user_id"], int)


@pytest.mark.parametrize("email", [
    DEMO_EMAIL,
    "Demo@Spendly.com",          # stored lowercased, so the route must fold it
    "   demo@spendly.com   ",
])
def test_email_is_matched_case_and_whitespace_insensitively(client, email):
    assert post(client, email=email).status_code == 302


def test_session_does_not_carry_the_password(client):
    post(client)
    with client.session_transaction() as sess:
        assert DEMO_PASSWORD not in str(dict(sess))
        assert "password_hash" not in sess


# ------------------------------------------------------------------ #
# Failed login                                                        #
# ------------------------------------------------------------------ #

def test_wrong_password_is_rejected(client):
    response = post(client, password="not-the-password")
    assert response.status_code == 200
    assert INVALID_ERROR in body_of(response)


def test_unknown_email_is_rejected(client):
    response = post(client, email="nobody@example.com")
    assert response.status_code == 200
    assert INVALID_ERROR in body_of(response)


def test_the_two_failures_give_the_same_message(client):
    """Bodies differ only by the echoed email, so compare the message itself.

    A distinct 'no such account' reply would turn the form into a test for
    which addresses are registered.
    """
    unknown = body_of(post(client, email="nobody@example.com"))
    wrong = body_of(post(client, password="not-the-password"))
    assert INVALID_ERROR in unknown
    # Identical once the echoed email is removed — the only difference the
    # two responses are allowed to have.
    assert unknown.replace("nobody@example.com", "") == wrong.replace(DEMO_EMAIL, "")


def test_failed_login_sets_no_session(client):
    post(client, password="not-the-password")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_rejected_login_keeps_the_email(client):
    page = body_of(post(client, email="nobody@example.com", password="wrong"))
    assert 'value="nobody@example.com"' in page


def test_rejected_login_never_echoes_the_password(client):
    assert "hunter2-secret" not in body_of(post(client, password="hunter2-secret"))


@pytest.mark.parametrize("field", ["email", "password"])
def test_missing_field_is_rejected_without_raising(client, field):
    """HTML `required` is a hint a non-browser client can skip."""
    data = {"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    del data[field]
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert INVALID_ERROR in body_of(response)


# ------------------------------------------------------------------ #
# Logout                                                              #
# ------------------------------------------------------------------ #

def test_logout_clears_the_session(client):
    post(client)
    with client.session_transaction() as sess:
        assert "user_id" in sess
    client.get("/logout")
    with client.session_transaction() as sess:
        assert "user_id" not in sess
        assert "user_name" not in sess


def test_logout_redirects_to_the_landing_page(client):
    post(client)
    response = client.get("/logout")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_logout_no_longer_returns_the_stub(client):
    assert "coming in Step 3" not in body_of(client.get("/logout"))


def test_logout_is_safe_when_not_logged_in(client):
    """No login required to log out, so this must redirect, not raise."""
    assert client.get("/logout").status_code == 302
