"""Route tests for Step 4 — Profile page.

The page is still hardcoded at this step, so these tests fall into three
groups: the authentication guard, what the rendered page contains, and
whether the hardcoded figures agree with each other.

That last group matters more than it looks. Step 5 replaces every constant
in app.py with a query over the same seed data, so if the hardcoded total
does not already match the hardcoded rows, a correct Step 5 will look like
a regression.
"""

import io
import os
import re
from collections import defaultdict

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
DEMO_NAME = "Demo User"

TEMPLATE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "templates", "profile.html",
)


def login(client):
    """Log in through the real form, so the guard is tested end to end."""
    return client.post(
        "/login", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    )


def body_of(response):
    return response.get_data(as_text=True)


def template_source():
    return io.open(TEMPLATE, encoding="utf-8").read()


# ------------------------------------------------------------------ #
# Authentication guard                                                #
# ------------------------------------------------------------------ #

def test_logged_out_redirects_to_login(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_logged_out_leaks_nothing_from_the_page(client):
    assert "Recent transactions" not in body_of(client.get("/profile"))


def test_logged_in_returns_200(client):
    login(client)
    assert client.get("/profile").status_code == 200


def test_guard_keys_off_user_id(client):
    """The spec pins session.get("user_id") as the check."""
    with client.session_transaction() as sess:
        sess["user_id"] = 1
    assert client.get("/profile").status_code == 200


def test_logging_out_closes_the_page_again(client):
    login(client)
    client.get("/logout")
    assert client.get("/profile").status_code == 302


# ------------------------------------------------------------------ #
# User info card                                                      #
# ------------------------------------------------------------------ #

def test_card_shows_name_and_email(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert DEMO_NAME in page
    assert DEMO_EMAIL in page


def test_card_shows_avatar_initials(client):
    login(client)
    assert ">DU<" in body_of(client.get("/profile"))


def test_member_since_is_formatted_not_raw(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert "March 2026" in page
    assert "2026-03-18" not in page


# ------------------------------------------------------------------ #
# Summary stats                                                       #
# ------------------------------------------------------------------ #

def test_three_stats_are_shown(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert page.count('class="stat-card"') == 3
    for label in ("Total spent", "Transactions", "Top category"):
        assert label in page


def test_total_spent_is_rendered(client):
    login(client)
    assert "389.69" in body_of(client.get("/profile"))


# ------------------------------------------------------------------ #
# Transaction history                                                 #
# ------------------------------------------------------------------ #

def test_table_has_at_least_three_rows(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert page.count('class="txn-date"') >= 3


def test_table_shows_a_known_expense(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert "Weekly groceries" in page
    assert "78.90" in page


def test_transaction_dates_are_formatted_not_raw(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert "13 Nov 2026" in page
    assert "2026-11-13" not in page


def test_badges_use_a_class(client):
    login(client)
    assert 'class="badge badge--shopping"' in body_of(client.get("/profile"))


# ------------------------------------------------------------------ #
# Category breakdown                                                  #
# ------------------------------------------------------------------ #

def test_breakdown_lists_at_least_three_categories(client):
    login(client)
    assert body_of(client.get("/profile")).count('class="cat-row"') >= 3


def test_bar_width_is_a_class_not_a_style(client):
    login(client)
    assert "cat-bar--w100" in body_of(client.get("/profile"))


# ------------------------------------------------------------------ #
# The hardcoded figures must agree with each other                    #
# ------------------------------------------------------------------ #

def test_total_matches_the_listed_transactions(flask_app):
    total = sum(t["amount"] for t in flask_app.PROFILE_TRANSACTIONS)
    assert round(total, 2) == flask_app.PROFILE_STATS["total_spent"]


def test_count_matches_the_listed_transactions(flask_app):
    assert (len(flask_app.PROFILE_TRANSACTIONS)
            == flask_app.PROFILE_STATS["transaction_count"])


def test_category_totals_match_the_transactions(flask_app):
    sums = defaultdict(float)
    for txn in flask_app.PROFILE_TRANSACTIONS:
        sums[txn["category"]] += txn["amount"]
    listed = {c["category"]: c["total"] for c in flask_app.PROFILE_CATEGORIES}
    assert {k: round(v, 2) for k, v in sums.items()} == listed


def test_top_category_is_the_largest_one(flask_app):
    largest = max(flask_app.PROFILE_CATEGORIES, key=lambda c: c["total"])
    assert flask_app.PROFILE_STATS["top_category"] == largest["category"]


def test_every_category_is_a_seeded_one(flask_app):
    """A category with no CSS class would render an unstyled badge."""
    known = {name.lower() for name in dbmod.DEFAULT_CATEGORIES}
    used = {c["category"].lower() for c in flask_app.PROFILE_CATEGORIES}
    assert used <= known


def test_bar_widths_are_multiples_of_five(flask_app):
    """Each width needs a matching .cat-bar--wN rule to exist."""
    for cat in flask_app.PROFILE_CATEGORIES:
        assert cat["width"] % 5 == 0
        assert 0 <= cat["width"] <= 100


# ------------------------------------------------------------------ #
# Navbar                                                              #
# ------------------------------------------------------------------ #

def test_navbar_shows_the_logged_in_state(client):
    login(client)
    page = body_of(client.get("/profile"))
    assert '<a href="/profile">Demo User</a>' in page
    assert '<a href="/logout"' in page
    assert "Sign in" not in page


def test_navbar_shows_the_logged_out_state_to_guests(client):
    page = body_of(client.get("/login"))
    assert "Sign in" in page
    assert "Log out" not in page


# ------------------------------------------------------------------ #
# Template rules                                                      #
# ------------------------------------------------------------------ #

def test_template_extends_base():
    assert '{% extends "base.html" %}' in template_source()


def test_template_contains_no_hex_colours():
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", template_source()) == []


def test_template_has_no_inline_styles():
    assert "style=" not in template_source()
