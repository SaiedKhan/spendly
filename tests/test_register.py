"""Route tests for Step 2 — Registration.

Every test reaches the app through the `client` fixture in conftest.py, which
imports app.py fresh against a throwaway database. Importing app at module
scope instead would run init_db()/seed_db() against the developer's real
spendly.db before any fixture could redirect DB_PATH — the same hazard the
docstring at the top of test_db.py warns about.

The error strings and the demo credentials are hardcoded here rather than
imported from app.py on purpose: importing them would make the tests that pin
the spec's wording tautological, and unable to catch drift.
"""

import pytest
from werkzeug.security import check_password_hash

import database.db as dbmod
from conftest import REAL_DB_PATH

DEMO_EMAIL = "demo@spendly.com"

NAME_ERROR = "Please enter your name."
EMAIL_ERROR = "Please enter a valid email address."
PASSWORD_ERROR = "Password must be at least 8 characters."
DUPLICATE_ERROR = "An account with that email already exists."

VALID = {
    "name": "Nitish Kumar",
    "email": "nitish@example.com",
    "password": "correct-horse",
}


def post(client, **overrides):
    """Submit the registration form, overriding individual fields."""
    return client.post("/register", data={**VALID, **overrides})


def query_one(sql, params=()):
    """Read through a connection of our own, not the app's."""
    conn = dbmod.get_db()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def count_users():
    return query_one("SELECT COUNT(*) AS n FROM users")["n"]


def user_row(email):
    return query_one("SELECT * FROM users WHERE email = ?", (email,))


def body_of(response):
    return response.get_data(as_text=True)


# ------------------------------------------------------------------ #
# Safety net                                                          #
# ------------------------------------------------------------------ #

def test_route_tests_never_touch_the_real_database(client):
    assert dbmod.DB_PATH != REAL_DB_PATH
    assert "spendly.db" not in dbmod.DB_PATH


def test_the_seeded_demo_user_is_the_only_account(client):
    assert count_users() == 1
    assert user_row(DEMO_EMAIL) is not None


# ------------------------------------------------------------------ #
# GET                                                                 #
# ------------------------------------------------------------------ #

def test_get_renders_the_form(client):
    response = client.get("/register")
    assert response.status_code == 200
    page = body_of(response)
    assert 'name="name"' in page
    assert 'name="email"' in page
    assert 'name="password"' in page


def test_get_posts_back_to_itself(client):
    assert 'action="/register"' in body_of(client.get("/register"))


def test_get_sets_no_cookie(client):
    assert "Set-Cookie" not in client.get("/register").headers


# ------------------------------------------------------------------ #
# Successful registration                                             #
# ------------------------------------------------------------------ #

def test_valid_submission_creates_exactly_one_account(client):
    assert count_users() == 1
    post(client)
    assert count_users() == 2
    assert user_row(VALID["email"])["name"] == VALID["name"]


def test_valid_submission_redirects_to_login(client):
    response = post(client)
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_password_is_hashed(client):
    post(client)
    stored = user_row(VALID["email"])["password_hash"]
    assert stored != VALID["password"]
    assert VALID["password"] not in stored
    assert check_password_hash(stored, VALID["password"])


def test_email_is_stored_lowercased(client):
    post(client, email="Nitish.Kumar@Example.COM")
    assert user_row("nitish.kumar@example.com") is not None


def test_name_is_stored_stripped(client):
    post(client, name="   Nitish Kumar   ")
    assert user_row(VALID["email"])["name"] == "Nitish Kumar"


def test_created_at_is_populated(client):
    post(client)
    assert user_row(VALID["email"])["created_at"]


def test_registering_does_not_log_the_user_in(client):
    """Registration never touches the session, so no cookie is issued."""
    assert "Set-Cookie" not in post(client).headers


# ------------------------------------------------------------------ #
# Duplicate email                                                     #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("email", [
    DEMO_EMAIL,
    "Demo@Spendly.com",          # UNIQUE is case-sensitive; the route is not
    "   demo@spendly.com   ",
])
def test_duplicate_email_rejected(client, email):
    response = post(client, email=email)
    assert response.status_code == 200
    assert DUPLICATE_ERROR in body_of(response)
    assert count_users() == 1


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("name", ["", "   "])
def test_missing_name_rejected(client, name):
    response = post(client, name=name)
    assert response.status_code == 200
    assert NAME_ERROR in body_of(response)
    assert count_users() == 1


@pytest.mark.parametrize("email", [
    "",
    "nitish",                    # no @
    "nitish@example",            # no dot in the domain
    "nitish@.com",               # empty domain label
    "nitish@example.",           # trailing dot
    "nit ish@example.com",       # whitespace
    "@example.com",              # no local part
    "a@b@example.com",           # two @
])
def test_malformed_email_rejected(client, email):
    response = post(client, email=email)
    assert response.status_code == 200
    assert EMAIL_ERROR in body_of(response)
    assert count_users() == 1


@pytest.mark.parametrize("password", ["", "sekrit", "1234567"])
def test_short_password_rejected(client, password):
    response = post(client, password=password)
    assert response.status_code == 200
    assert PASSWORD_ERROR in body_of(response)
    assert count_users() == 1


def test_first_failure_wins(client):
    """Name is checked before email, so only one message shows."""
    page = body_of(post(client, name="", email="nonsense"))
    assert NAME_ERROR in page
    assert EMAIL_ERROR not in page


# ------------------------------------------------------------------ #
# Re-displaying a rejected form                                       #
# ------------------------------------------------------------------ #

def test_rejected_submission_keeps_what_was_typed(client):
    page = body_of(post(client, password="sekrit"))
    assert 'value="Nitish Kumar"' in page
    assert 'value="nitish@example.com"' in page


def test_rejected_submission_never_echoes_the_password(client):
    assert "sekrit" not in body_of(post(client, password="sekrit"))
