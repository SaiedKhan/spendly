"""Route tests for Step 5 — the profile page over real queries.

The page reads the database now, so every figure on it has to come from
the logged-in user's own rows. These tests fall into five groups: the
authentication guard, what the rendered page contains, whether the
figures agree with the database, whether one user can ever see another
user's data, and whether a user with nothing to show still gets a page.

The fourth group is the one that earns its keep. A query missing its
`WHERE user_id = ?` would satisfy every other test in this file, so the
isolation tests seed a second account on purpose and check it stays
invisible.

Nothing here hardcodes a date. Seed dates come from _spread_dates() at
seed time and created_at is CURRENT_TIMESTAMP, so expected dates are read
back out of the database rather than written down.
"""

import io
import os
import re
from collections import defaultdict
from datetime import datetime, timezone

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
DEMO_NAME = "Demo User"

OTHER_NAME = "Bea Other"
OTHER_EMAIL = "bea@example.com"
OTHER_PASSWORD = "secret123"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "profile.html")
STYLESHEET = os.path.join(ROOT, "static", "css", "style.css")

# Everything SAMPLE_EXPENSES seeds, as the page renders it.
SEEDED_TOTAL = "389.69"
SEEDED_COUNT = 8


def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Log in through the real form, so the guard is tested end to end."""
    return client.post("/login", data={"email": email, "password": password})


def body_of(response):
    return response.get_data(as_text=True)


def page_for(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Log in and return the rendered profile page."""
    login(client, email, password)
    return body_of(client.get("/profile"))


def template_source():
    return io.open(TEMPLATE, encoding="utf-8").read()


def stylesheet_source():
    return io.open(STYLESHEET, encoding="utf-8").read()


# ------------------------------------------------------------------ #
# Database helpers — each opens its own connection, like test_login    #
# ------------------------------------------------------------------ #

def user_id_for(email):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()["id"]
    finally:
        conn.close()


def created_at_for(email):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT created_at FROM users WHERE email = ?", (email,)
        ).fetchone()["created_at"]
    finally:
        conn.close()


def raw_expenses(email):
    """Every expense row for one account, straight out of the database."""
    conn = dbmod.get_db()
    try:
        return conn.execute(
            """SELECT c.name AS category, e.amount, e.spent_on
                 FROM expenses e
                 JOIN users u      ON u.id = e.user_id
                 JOIN categories c ON c.id = e.category_id
                WHERE u.email = ?""",
            (email,),
        ).fetchall()
    finally:
        conn.close()


def make_user(name, email, password):
    return dbmod.create_user(name, email, password)


def add_expense(user_id, category, amount, description, spent_on=None):
    """Insert one expense, looking the category up by name."""
    # UTC to match created_at, which SQLite fills from CURRENT_TIMESTAMP.
    spent_on = spent_on or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn = dbmod.get_db()
    try:
        with conn:
            category_id = conn.execute(
                "SELECT id FROM categories WHERE name = ?", (category,)
            ).fetchone()["id"]
            conn.execute(
                """INSERT INTO expenses
                       (user_id, category_id, amount, spent_on, description)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, category_id, amount, spent_on, description),
            )
    finally:
        conn.close()


def seed_other_user():
    """A second account with one expense larger than any of demo's.

    1000.00 of Transport beats every demo category total, so a query
    missing its WHERE shows up as a changed total, a changed top category
    or a changed longest bar rather than as a silent pass.
    """
    user_id = make_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(user_id, "Transport", 1000.00, "Bicycle for Bea")
    return user_id


def stat_value(label, page):
    """The rendered value of one stat card, found by its label."""
    match = re.search(
        r'<span class="stat-label">' + re.escape(label) + r"</span>\s*"
        r'<span class="stat-value">(.*?)</span>',
        page,
    )
    assert match, "no stat card labelled {!r}".format(label)
    return match.group(1)


def rendered_dates(page):
    return re.findall(r'<td class="txn-date">(.*?)</td>', page)


def member_since(page):
    """The rendered "Member since" value, on its own."""
    match = re.search(r'<span class="profile-since-value">(.*?)</span>', page)
    assert match, "no member-since value on the page"
    return match.group(1)


def rendered_widths(page):
    return [int(w) for w in re.findall(r"cat-bar--w(\d+)", page)]


def rendered_categories(page):
    return re.findall(r'<span class="cat-name">(.*?)</span>', page)


def rendered_cat_totals(page):
    return re.findall(r'<span class="cat-total">₹(.*?)</span>', page)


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
        sess["user_id"] = user_id_for(DEMO_EMAIL)
    assert client.get("/profile").status_code == 200


def test_logging_out_closes_the_page_again(client):
    login(client)
    client.get("/logout")
    assert client.get("/profile").status_code == 302


def test_stale_session_redirects_to_login(client):
    """A cookie naming an account that no longer exists must not crash."""
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_stale_session_is_cleared(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 99999
    client.get("/profile")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


# ------------------------------------------------------------------ #
# User info card                                                      #
# ------------------------------------------------------------------ #

def test_card_shows_name_and_email(client):
    page = page_for(client)
    assert DEMO_NAME in page
    assert DEMO_EMAIL in page


def test_card_shows_avatar_initials(client):
    assert ">DU<" in page_for(client)


def test_member_since_is_formatted_not_raw(client):
    """Read created_at back from the row rather than trusting the clock.

    created_at is CURRENT_TIMESTAMP, which is UTC, while date.today() is
    local — deriving the expected month from the clock would go flaky for
    hours either side of a month boundary.

    Scoped to the one span rather than the whole document: since Step 7 the
    page carries ISO dates on purpose, in the filter's preset links and in
    its type="date" inputs, both of which are defined to take YYYY-MM-DD.
    What this test is about is the value on display, so that is what it
    looks at.
    """
    page = page_for(client)
    raw = created_at_for(DEMO_EMAIL)
    pretty = datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%B %Y")
    assert pretty in member_since(page)
    assert raw[:10] not in member_since(page)


def test_the_password_hash_never_reaches_the_page(client):
    page = page_for(client)
    assert "password_hash" not in page
    assert "scrypt:" not in page
    assert "pbkdf2:" not in page


# ------------------------------------------------------------------ #
# Summary stats                                                       #
# ------------------------------------------------------------------ #

def test_three_stats_are_shown(client):
    page = page_for(client)
    assert page.count('class="stat-card"') == 3
    for label in ("Total spent", "Transactions", "Top category"):
        assert label in page


def test_total_spent_is_rendered(client):
    assert SEEDED_TOTAL in page_for(client)


# ------------------------------------------------------------------ #
# Transaction history                                                 #
# ------------------------------------------------------------------ #

def test_table_has_at_least_three_rows(client):
    assert page_for(client).count('class="txn-date"') >= 3


def test_table_shows_a_known_expense(client):
    page = page_for(client)
    assert "Weekly groceries" in page
    assert "78.90" in page


def test_transaction_dates_are_formatted_not_raw(client):
    """The expected date comes from MAX(spent_on), not from a literal.

    _spread_dates() anchors the seed to the day it ran, so any date
    written down here would only pass on one day of the month.

    Scoped to the table cells rather than the whole document, for the same
    reason as test_member_since_is_formatted_not_raw: since Step 7 the
    filter's preset links and date inputs carry ISO dates by design.
    """
    page = page_for(client)
    raw = max(row["spent_on"] for row in raw_expenses(DEMO_EMAIL))
    pretty = datetime.strptime(raw, "%Y-%m-%d").strftime("%d %b %Y")
    cells = rendered_dates(page)
    assert pretty in cells
    assert raw not in cells


def test_transactions_are_newest_first(client):
    dates = [
        datetime.strptime(d, "%d %b %Y")
        for d in rendered_dates(page_for(client))
    ]
    assert dates == sorted(dates, reverse=True)


def test_badges_use_a_class(client):
    assert 'class="badge badge--shopping"' in page_for(client)


def test_a_missing_description_does_not_render_as_none(client):
    """description is nullable, and Jinja would print the string "None"."""
    user_id = make_user("Nell Null", "nell@example.com", OTHER_PASSWORD)
    add_expense(user_id, "Food", 11.00, None)
    page = page_for(client, "nell@example.com", OTHER_PASSWORD)
    assert ">None<" not in page


# ------------------------------------------------------------------ #
# Category breakdown                                                  #
# ------------------------------------------------------------------ #

def test_breakdown_lists_at_least_three_categories(client):
    assert page_for(client).count('class="cat-row"') >= 3


def test_bar_width_is_a_class_not_a_style(client):
    assert "cat-bar--w100" in page_for(client)


def test_breakdown_is_largest_first(client):
    widths = rendered_widths(page_for(client))
    assert widths == sorted(widths, reverse=True)
    assert widths[0] == 100


def test_the_breakdown_note_says_all_time(client):
    """The totals are not month-scoped, so the panel must not claim they are."""
    page = page_for(client)
    assert "All time" in page
    assert "This month" not in page


# ------------------------------------------------------------------ #
# The figures come from the database                                  #
# ------------------------------------------------------------------ #

def test_total_matches_the_stored_transactions(client):
    rows = raw_expenses(DEMO_EMAIL)
    expected = round(sum(row["amount"] for row in rows), 2)
    assert stat_value("Total spent", page_for(client)) == "₹{:.2f}".format(expected)


def test_count_matches_the_stored_transactions(client):
    rows = raw_expenses(DEMO_EMAIL)
    assert stat_value("Transactions", page_for(client)) == str(len(rows))


def test_category_totals_match_the_stored_transactions(client):
    sums = defaultdict(float)
    for row in raw_expenses(DEMO_EMAIL):
        sums[row["category"]] += row["amount"]
    page = page_for(client)
    rendered = dict(zip(rendered_categories(page), rendered_cat_totals(page)))
    assert rendered == {k: "{:.2f}".format(v) for k, v in sums.items()}


def test_top_category_is_the_largest_one(client):
    """The stat card must name the longest bar, never disagree with it."""
    page = page_for(client)
    assert stat_value("Top category", page) == rendered_categories(page)[0]
    assert stat_value("Top category", page) == "Shopping"


def test_every_category_is_a_seeded_one(client):
    """A category with no CSS class would render an unstyled badge."""
    known = {name.lower() for name in dbmod.DEFAULT_CATEGORIES}
    used = set(re.findall(r"badge--(\w+)", page_for(client)))
    assert used <= known


def test_every_bar_width_has_a_css_rule(client):
    """A width with no .cat-bar--wN rule renders at zero and looks broken."""
    available = {
        int(w) for w in re.findall(r"\.cat-bar--w(\d+)", stylesheet_source())
    }
    used = set(rendered_widths(page_for(client)))
    assert used
    assert used <= available
    for width in used:
        assert width % 5 == 0
        assert 0 <= width <= 100


# ------------------------------------------------------------------ #
# One user never sees another user's data                             #
# ------------------------------------------------------------------ #

def test_profile_hides_another_users_transactions(client):
    seed_other_user()
    page = page_for(client)
    assert "Bicycle for Bea" not in page
    assert "1000.00" not in page


def test_total_excludes_another_user(client):
    seed_other_user()
    page = page_for(client)
    assert stat_value("Total spent", page) == "₹" + SEEDED_TOTAL
    assert stat_value("Transactions", page) == str(SEEDED_COUNT)


def test_top_category_is_per_user(client):
    """Catches a missing WHERE in the breakdown query alone.

    Bea's 1000.00 of Transport would outrank demo's Shopping if the
    category query leaked across accounts.
    """
    seed_other_user()
    assert stat_value("Top category", page_for(client)) == "Shopping"


def test_breakdown_excludes_another_user(client):
    seed_other_user()
    totals = rendered_cat_totals(page_for(client))
    assert "1045.00" not in totals
    assert "1000.00" not in totals


def test_the_other_user_sees_their_own_page(client):
    seed_other_user()
    page = page_for(client, OTHER_EMAIL, OTHER_PASSWORD)
    assert "Bicycle for Bea" in page
    assert "Weekly groceries" not in page
    assert stat_value("Top category", page) == "Transport"
    assert stat_value("Transactions", page) == "1"
    assert rendered_widths(page) == [100]


# ------------------------------------------------------------------ #
# A user with nothing to show still gets a page                       #
# ------------------------------------------------------------------ #

def empty_user_page(client):
    make_user("Zero Expense", "zero@example.com", OTHER_PASSWORD)
    return page_for(client, "zero@example.com", OTHER_PASSWORD)


def test_empty_profile_returns_200(client):
    make_user("Zero Expense", "zero@example.com", OTHER_PASSWORD)
    login(client, "zero@example.com", OTHER_PASSWORD)
    assert client.get("/profile").status_code == 200


def test_empty_profile_shows_a_zero_total(client):
    page = empty_user_page(client)
    assert stat_value("Total spent", page) == "₹0.00"
    assert stat_value("Transactions", page) == "0"


def test_empty_profile_shows_a_placeholder_top_category(client):
    assert stat_value("Top category", empty_user_page(client)) == "—"


def test_empty_profile_renders_no_transaction_rows(client):
    assert 'class="txn-date"' not in empty_user_page(client)


def test_empty_profile_explains_itself(client):
    page = empty_user_page(client)
    assert "No expenses yet." in page
    assert "Nothing to break down yet." in page


# ------------------------------------------------------------------ #
# Only the most recent transactions are listed                        #
# ------------------------------------------------------------------ #

def many_expenses_page(client, count=15):
    user_id = make_user("Manny Rows", "manny@example.com", OTHER_PASSWORD)
    for i in range(count):
        add_expense(
            user_id, "Food", 10.00 + i, "Expense {}".format(i),
            spent_on="2026-01-{:02d}".format(i + 1),
        )
    return page_for(client, "manny@example.com", OTHER_PASSWORD)


def test_only_ten_transactions_are_shown(client):
    page = many_expenses_page(client)
    assert page.count('class="txn-date"') == 10
    assert "10 shown" in page


def test_the_count_stat_is_the_true_total_not_the_rows_shown(client):
    """The stat card counts every expense, not the ten on screen."""
    assert stat_value("Transactions", many_expenses_page(client)) == "15"


# ------------------------------------------------------------------ #
# Step 5 really replaced the hardcoded data                           #
# ------------------------------------------------------------------ #

def test_the_hardcoded_constants_are_gone(flask_app):
    for name in ("PROFILE_USER", "PROFILE_STATS",
                 "PROFILE_TRANSACTIONS", "PROFILE_CATEGORIES"):
        assert not hasattr(flask_app, name), "{} still in app.py".format(name)


def test_the_route_contains_no_sql():
    """Queries belong in database/db.py, not inline in a route."""
    source = io.open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    assert "SELECT" not in source


# ------------------------------------------------------------------ #
# Navbar                                                              #
# ------------------------------------------------------------------ #

def test_navbar_shows_the_logged_in_state(client):
    page = page_for(client)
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
