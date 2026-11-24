"""Route tests for Step 8 — adding an expense.

This is the first route in the app that writes a row a user controls, so
the tests fall into six groups: the authentication guard, what the empty
form renders, the happy path, validation, what a rejected submission
leaves behind, and whether one account can write into another.

The fourth and fifth groups carry most of the weight. A route that
validates but writes anyway, or that writes the right row but reports the
wrong one, passes every "does the page render" test there is — so every
rejection here asserts the row count is unchanged, not merely that an
error appeared. `count_expenses()` reads the table directly rather than
counting rows on the profile page, because the page caps its table at ten
and a count taken from it would stop being the truth on the eleventh
expense.

Nothing here hardcodes today's date: the route compares against
date.today(), so the tests do too.
"""

import io
import os
import re
from datetime import date, timedelta

import pytest

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"

OTHER_NAME = "Bea Other"
OTHER_EMAIL = "bea@example.com"
OTHER_PASSWORD = "secret123"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "add_expense.html")
STYLESHEET = os.path.join(ROOT, "static", "css", "style.css")

# Hardcoded rather than imported from app.py: importing them would make
# every assertion below tautological and blind to the strings drifting.
INVALID_CATEGORY = "Please choose a category from the list."
INVALID_AMOUNT = "Please enter an amount as a number, like 12.50."
AMOUNT_TOO_SMALL = "The amount must be more than zero."
AMOUNT_TOO_LARGE = "The amount must be at most 1,000,000."
INVALID_DATE = "Please enter dates as YYYY-MM-DD."
FUTURE_DATE = "The date cannot be in the future."
DESCRIPTION_TOO_LONG = "The description must be at most 120 characters."

MAX_AMOUNT = 1_000_000.0
MAX_DESCRIPTION_LENGTH = 120

# Everything seed_db() inserts, as a starting point for the count checks.
SEEDED_COUNT = 8

# The seven categories seed_db() guarantees.
SEEDED_CATEGORIES = [
    "Bills", "Entertainment", "Food", "Health", "Other", "Shopping", "Transport",
]


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Log in through the real form, so the guard is tested end to end."""
    return client.post("/login", data={"email": email, "password": password})


def body_of(response):
    return response.get_data(as_text=True)


def template_source():
    return io.open(TEMPLATE, encoding="utf-8").read()


def stylesheet_source():
    return io.open(STYLESHEET, encoding="utf-8").read()


def today():
    return date.today().isoformat()


def form(**overrides):
    """A valid submission, with any field replaced for the test at hand."""
    data = {
        "category_id": str(category_id_for("Food")),
        "amount": "42.50",
        "spent_on": today(),
        "description": "Dinner out",
    }
    data.update(overrides)
    return data


def submit(client, **overrides):
    return client.post("/expenses/add", data=form(**overrides))


# ------------------------------------------------------------------ #
# Database helpers — each opens its own connection, like test_profile  #
# ------------------------------------------------------------------ #

def user_id_for(email):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()["id"]
    finally:
        conn.close()


def category_id_for(name):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT id FROM categories WHERE name = ?", (name,)
        ).fetchone()["id"]
    finally:
        conn.close()


def count_expenses():
    """Every expense row in the database, for every account."""
    conn = dbmod.get_db()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM expenses").fetchone()["n"]
    finally:
        conn.close()


def newest_expense():
    """The row most recently inserted, whoever owns it."""
    conn = dbmod.get_db()
    try:
        return conn.execute(
            """SELECT e.id, e.user_id, e.amount, e.spent_on, e.description,
                      c.name AS category
                 FROM expenses e
                 JOIN categories c ON c.id = e.category_id
                ORDER BY e.id DESC
                LIMIT 1"""
        ).fetchone()
    finally:
        conn.close()


def make_user(name, email, password):
    return dbmod.create_user(name, email, password)


def stat_value(label, page):
    """The rendered value of one stat card on the profile page."""
    match = re.search(
        r'<span class="stat-label">' + re.escape(label) + r"</span>\s*"
        r'<span class="stat-value">(.*?)</span>',
        page,
    )
    assert match, "no stat card labelled {!r}".format(label)
    return match.group(1)


def errors_on(page):
    return re.findall(r'<div class="auth-error">(.*?)</div>', page, re.S)


def input_value(name, page):
    """The value attribute of one named input, as rendered."""
    match = re.search(
        r'name="' + re.escape(name) + r'"[^>]*?value="([^"]*)"', page, re.S
    )
    if match:
        return match.group(1)
    # Attribute order is not fixed, so try the other way round too.
    match = re.search(
        r'value="([^"]*)"[^>]*?name="' + re.escape(name) + r'"', page, re.S
    )
    assert match, "no input named {!r} with a value".format(name)
    return match.group(1)


def selected_option(page):
    """The value of the selected <option>, or None if none is."""
    match = re.search(r'<option value="(\d*)"\s*selected', page)
    return match.group(1) if match else None


def profile_page(client):
    return body_of(client.get("/profile"))


# ------------------------------------------------------------------ #
# Authentication guard                                                #
# ------------------------------------------------------------------ #

def test_get_redirects_to_login_when_logged_out(client):
    response = client.get("/expenses/add")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_post_redirects_to_login_when_logged_out(client):
    response = client.post("/expenses/add", data=form())
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_logged_out_post_writes_nothing(client):
    before = count_expenses()
    client.post("/expenses/add", data=form())
    assert count_expenses() == before


def test_logged_in_get_returns_200(client):
    login(client)
    assert client.get("/expenses/add").status_code == 200


def test_guard_keys_off_user_id(client):
    """A session without user_id is not logged in, whatever else it holds."""
    with client.session_transaction() as sess:
        sess["user_name"] = "Someone"
    assert client.get("/expenses/add").status_code == 302


def test_stale_session_redirects_to_login(client):
    """A cookie for an account that no longer exists cannot reach the form."""
    with client.session_transaction() as sess:
        sess["user_id"] = 9999
        sess["user_name"] = "Ghost"
    response = client.get("/expenses/add")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_stale_session_post_writes_nothing(client):
    """The guard has to hold on the method that writes, not just on GET."""
    before = count_expenses()
    with client.session_transaction() as sess:
        sess["user_id"] = 9999
        sess["user_name"] = "Ghost"
    response = client.post("/expenses/add", data=form())
    assert response.status_code == 302
    assert count_expenses() == before


def test_stale_session_is_cleared(client):
    with client.session_transaction() as sess:
        sess["user_id"] = 9999
    client.get("/expenses/add")
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_logging_out_closes_the_form_again(client):
    login(client)
    client.get("/logout")
    assert client.get("/expenses/add").status_code == 302


# ------------------------------------------------------------------ #
# The rendered form                                                   #
# ------------------------------------------------------------------ #

def test_form_offers_every_seeded_category(client):
    login(client)
    page = body_of(client.get("/expenses/add"))
    for name in SEEDED_CATEGORIES:
        assert name in page


def test_category_options_carry_real_ids(client):
    """The ids in the dropdown are the ids in the table, not positions."""
    login(client)
    page = body_of(client.get("/expenses/add"))
    rendered = {int(v) for v in re.findall(r'<option value="(\d+)"', page)}
    assert rendered == {category_id_for(n) for n in SEEDED_CATEGORIES}


def test_form_has_the_four_fields(client):
    login(client)
    page = body_of(client.get("/expenses/add"))
    for name in ("category_id", "amount", "spent_on", "description"):
        assert 'name="{}"'.format(name) in page


def test_date_defaults_to_today(client):
    login(client)
    assert input_value("spent_on", body_of(client.get("/expenses/add"))) == today()


def test_date_input_refuses_the_future_in_the_browser_too(client):
    login(client)
    assert 'max="{}"'.format(today()) in body_of(client.get("/expenses/add"))


def test_amount_and_description_start_empty(client):
    login(client)
    page = body_of(client.get("/expenses/add"))
    assert input_value("amount", page) == ""
    assert input_value("description", page) == ""


def test_no_category_is_preselected(client):
    login(client)
    assert selected_option(body_of(client.get("/expenses/add"))) is None


def test_no_error_is_shown_unprompted(client):
    login(client)
    assert errors_on(body_of(client.get("/expenses/add"))) == []


def test_form_has_a_cancel_link_back_to_profile(client):
    login(client)
    assert '/profile"' in body_of(client.get("/expenses/add"))


def test_profile_links_to_the_form(client):
    login(client)
    page = profile_page(client)
    assert 'class="panel-action"' in page
    assert "/expenses/add" in page


def test_the_profile_panel_notes_keep_their_order(client):
    """The new link must not become a third panel-note.

    tests/test_date_filter.py reads the category label as the *last*
    panel-note on the page and test_07_date_filter_profile.py as the
    second, so adding one here would break both suites.
    """
    login(client)
    notes = re.findall(r'<span class="panel-note">(.*?)</span>', profile_page(client))
    assert len(notes) == 2
    assert "shown" in notes[0]


# ------------------------------------------------------------------ #
# The happy path                                                      #
# ------------------------------------------------------------------ #

def test_valid_submission_redirects_to_profile(client):
    login(client)
    response = submit(client)
    assert response.status_code == 302
    assert "/profile" in response.headers["Location"]


def test_the_redirect_carries_no_date_filter(client):
    """A range from the page they came from could hide the new row."""
    login(client)
    location = submit(client).headers["Location"]
    assert "from=" not in location
    assert "to=" not in location


def test_valid_submission_writes_exactly_one_row(client):
    login(client)
    before = count_expenses()
    submit(client)
    assert count_expenses() == before + 1


def test_the_stored_row_holds_what_was_submitted(client):
    login(client)
    submit(client, amount="42.50", description="Dinner out")
    row = newest_expense()
    assert row["category"] == "Food"
    assert row["amount"] == pytest.approx(42.50)
    assert row["spent_on"] == today()
    assert row["description"] == "Dinner out"


def test_the_row_belongs_to_the_logged_in_user(client):
    login(client)
    submit(client)
    assert newest_expense()["user_id"] == user_id_for(DEMO_EMAIL)


def test_the_form_cannot_name_its_own_owner(client):
    """A user_id in the body is ignored; the session decides."""
    login(client)
    other_id = make_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
    client.post(
        "/expenses/add",
        data=dict(form(), user_id=str(other_id)),
    )
    assert newest_expense()["user_id"] == user_id_for(DEMO_EMAIL)


def test_the_new_row_appears_on_the_profile_page(client):
    login(client)
    submit(client, amount="42.50", description="Unmistakable lunch")
    assert "Unmistakable lunch" in profile_page(client)


def test_the_total_rises_by_exactly_the_amount(client):
    login(client)
    before = float(stat_value("Total spent", profile_page(client)).lstrip("₹"))
    submit(client, amount="42.50")
    after = float(stat_value("Total spent", profile_page(client)).lstrip("₹"))
    assert after == pytest.approx(before + 42.50)


def test_the_count_rises_by_exactly_one(client):
    login(client)
    before = int(stat_value("Transactions", profile_page(client)))
    submit(client)
    assert int(stat_value("Transactions", profile_page(client))) == before + 1


def test_a_blank_description_is_stored_as_null(client):
    login(client)
    submit(client, description="")
    assert newest_expense()["description"] is None


def test_a_blank_description_does_not_render_as_none(client):
    login(client)
    submit(client, description="")
    page = profile_page(client)
    assert ">None<" not in page


def test_an_amount_is_rounded_to_two_places(client):
    login(client)
    submit(client, amount="12.345")
    assert newest_expense()["amount"] == pytest.approx(12.35)


def test_the_cap_itself_is_accepted(client):
    """The bound is inclusive: at most MAX_AMOUNT, not less than it."""
    login(client)
    before = count_expenses()
    submit(client, amount=str(MAX_AMOUNT))
    assert count_expenses() == before + 1


def test_a_past_date_is_accepted(client):
    login(client)
    long_ago = (date.today() - timedelta(days=400)).isoformat()
    submit(client, spent_on=long_ago)
    assert newest_expense()["spent_on"] == long_ago


def test_today_is_accepted(client):
    """The future check is exclusive of today, not inclusive."""
    login(client)
    before = count_expenses()
    submit(client, spent_on=today())
    assert count_expenses() == before + 1


def test_a_description_at_the_cap_is_accepted(client):
    login(client)
    at_cap = "x" * MAX_DESCRIPTION_LENGTH
    submit(client, description=at_cap)
    assert newest_expense()["description"] == at_cap


# ------------------------------------------------------------------ #
# Validation — amount                                                 #
# ------------------------------------------------------------------ #

BAD_AMOUNTS = [
    ("0", AMOUNT_TOO_SMALL),
    ("0.00", AMOUNT_TOO_SMALL),
    ("-5", AMOUNT_TOO_SMALL),
    ("-0.01", AMOUNT_TOO_SMALL),
    ("abc", INVALID_AMOUNT),
    ("", INVALID_AMOUNT),
    ("1,000", INVALID_AMOUNT),
    ("12.50rupees", INVALID_AMOUNT),
    # float() takes both of these, and nan compares False against every
    # bound, so it would slip past a rejection written the other way round.
    ("nan", INVALID_AMOUNT),
    ("inf", INVALID_AMOUNT),
    ("-inf", INVALID_AMOUNT),
    (str(MAX_AMOUNT + 1), AMOUNT_TOO_LARGE),
    ("99999999999", AMOUNT_TOO_LARGE),
]


@pytest.mark.parametrize("amount,message", BAD_AMOUNTS)
def test_a_bad_amount_is_one_error(client, amount, message):
    login(client)
    page = body_of(submit(client, amount=amount))
    assert errors_on(page) == [message]


@pytest.mark.parametrize("amount,_message", BAD_AMOUNTS)
def test_a_bad_amount_writes_nothing(client, amount, _message):
    login(client)
    before = count_expenses()
    submit(client, amount=amount)
    assert count_expenses() == before


@pytest.mark.parametrize("amount,_message", BAD_AMOUNTS)
def test_a_bad_amount_re_renders_rather_than_redirecting(client, amount, _message):
    login(client)
    assert submit(client, amount=amount).status_code == 200


# ------------------------------------------------------------------ #
# Validation — date                                                   #
# ------------------------------------------------------------------ #

def bad_dates():
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    next_year = (date.today() + timedelta(days=365)).isoformat()
    return [
        # A real-looking date that the calendar does not have. A regex
        # shaped like \d{4}-\d{2}-\d{2} would wave this through.
        ("2026-02-30", INVALID_DATE),
        ("2026-13-01", INVALID_DATE),
        ("not-a-date", INVALID_DATE),
        ("", INVALID_DATE),
        ("01-01-2026", INVALID_DATE),
        ("2026/01/01", INVALID_DATE),
        (tomorrow, FUTURE_DATE),
        (next_year, FUTURE_DATE),
    ]


@pytest.mark.parametrize("spent_on,message", bad_dates())
def test_a_bad_date_is_one_error(client, spent_on, message):
    login(client)
    page = body_of(submit(client, spent_on=spent_on))
    assert errors_on(page) == [message]


@pytest.mark.parametrize("spent_on,_message", bad_dates())
def test_a_bad_date_writes_nothing(client, spent_on, _message):
    login(client)
    before = count_expenses()
    submit(client, spent_on=spent_on)
    assert count_expenses() == before


# ------------------------------------------------------------------ #
# Validation — category                                               #
# ------------------------------------------------------------------ #

BAD_CATEGORIES = ["", "abc", "9999", "-1", "1.5", "0", "Food", "1 OR 1=1"]


@pytest.mark.parametrize("category_id", BAD_CATEGORIES)
def test_a_bad_category_is_one_error(client, category_id):
    login(client)
    page = body_of(submit(client, category_id=category_id))
    assert errors_on(page) == [INVALID_CATEGORY]


@pytest.mark.parametrize("category_id", BAD_CATEGORIES)
def test_a_bad_category_writes_nothing(client, category_id):
    """An unknown id is a form error, not an IntegrityError traceback."""
    login(client)
    before = count_expenses()
    assert submit(client, category_id=category_id).status_code == 200
    assert count_expenses() == before


# ------------------------------------------------------------------ #
# Validation — description                                            #
# ------------------------------------------------------------------ #

def test_a_description_over_the_cap_is_one_error(client):
    login(client)
    page = body_of(submit(client, description="x" * (MAX_DESCRIPTION_LENGTH + 1)))
    assert errors_on(page) == [DESCRIPTION_TOO_LONG]


def test_a_description_over_the_cap_writes_nothing(client):
    login(client)
    before = count_expenses()
    submit(client, description="x" * (MAX_DESCRIPTION_LENGTH + 1))
    assert count_expenses() == before


def test_the_template_caps_the_description_in_the_browser_too(client):
    login(client)
    assert 'maxlength="{}"'.format(MAX_DESCRIPTION_LENGTH) in body_of(
        client.get("/expenses/add")
    )


# ------------------------------------------------------------------ #
# What a rejection leaves behind                                      #
# ------------------------------------------------------------------ #

def test_only_one_error_is_shown_when_everything_is_wrong(client):
    """First failure wins: three bad fields still produce one message."""
    login(client)
    page = body_of(
        submit(client, category_id="9999", amount="-5", spent_on="2026-02-30")
    )
    assert len(errors_on(page)) == 1


def test_the_first_failure_is_the_one_reported(client):
    """Category is checked before amount, so the category error wins."""
    login(client)
    page = body_of(submit(client, category_id="9999", amount="-5"))
    assert errors_on(page) == [INVALID_CATEGORY]


def test_a_rejection_keeps_the_amount_in_the_field(client):
    login(client)
    page = body_of(submit(client, spent_on="2026-02-30", amount="42.50"))
    assert input_value("amount", page) == "42.50"


def test_a_rejection_keeps_the_description_in_the_field(client):
    login(client)
    page = body_of(submit(client, amount="-5", description="Dinner out"))
    assert input_value("description", page) == "Dinner out"


def test_a_rejection_keeps_the_date_in_the_field(client):
    login(client)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    page = body_of(submit(client, amount="-5", spent_on=yesterday))
    assert input_value("spent_on", page) == yesterday


def test_a_rejection_keeps_the_category_selected(client):
    login(client)
    food = str(category_id_for("Food"))
    page = body_of(submit(client, amount="-5", category_id=food))
    assert selected_option(page) == food


def test_a_rejection_does_not_change_the_profile_figures(client):
    login(client)
    before = stat_value("Total spent", profile_page(client))
    submit(client, amount="-5")
    assert stat_value("Total spent", profile_page(client)) == before


# ------------------------------------------------------------------ #
# Injection and escaping                                              #
# ------------------------------------------------------------------ #

def test_a_quoted_sql_fragment_in_the_description_is_just_text(client):
    login(client)
    payload = "Lunch'); DROP TABLE expenses;--"
    before = count_expenses()
    submit(client, description=payload)
    assert count_expenses() == before + 1
    assert newest_expense()["description"] == payload


def test_the_expenses_table_survives_a_dropped_table_attempt(client):
    login(client)
    submit(client, description="x'); DROP TABLE expenses;--")
    # Still queryable, and still holding everything it held before.
    assert count_expenses() == SEEDED_COUNT + 1


def test_a_description_with_html_is_escaped_on_the_profile_page(client):
    login(client)
    submit(client, description="<script>alert(1)</script>")
    page = profile_page(client)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_an_injected_amount_does_not_reach_the_query(client):
    login(client)
    before = count_expenses()
    page = body_of(submit(client, amount="1); DROP TABLE expenses;--"))
    assert errors_on(page) == [INVALID_AMOUNT]
    assert count_expenses() == before


# ------------------------------------------------------------------ #
# Account isolation                                                   #
# ------------------------------------------------------------------ #

def test_one_account_cannot_see_the_others_new_expense(client):
    login(client)
    demo_before = stat_value("Total spent", profile_page(client))
    client.get("/logout")

    make_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
    login(client, OTHER_EMAIL, OTHER_PASSWORD)
    submit(client, amount="1000.00", description="Bicycle for Bea")
    client.get("/logout")

    login(client)
    page = profile_page(client)
    assert stat_value("Total spent", page) == demo_before
    assert "Bicycle for Bea" not in page


def test_a_new_account_can_add_its_first_expense(client):
    """An empty account is the case the seeded demo data hides."""
    make_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
    login(client, OTHER_EMAIL, OTHER_PASSWORD)
    submit(client, amount="7.25", description="First ever")
    page = profile_page(client)
    assert "First ever" in page
    assert stat_value("Transactions", page) == "1"


# ------------------------------------------------------------------ #
# The date filter still agrees with the new row                       #
# ------------------------------------------------------------------ #

def test_a_new_expense_falls_inside_the_month_to_date_range(client):
    login(client)
    submit(client, amount="42.50", description="Added today")
    first_of_month = date.today().replace(day=1).isoformat()
    page = body_of(
        client.get("/profile?from={}&to={}".format(first_of_month, today()))
    )
    assert "Added today" in page


def test_a_new_expense_is_excluded_by_a_range_that_predates_it(client):
    login(client)
    submit(client, description="Added today")
    page = body_of(client.get("/profile?from=2020-01-01&to=2020-12-31"))
    assert "Added today" not in page


# ------------------------------------------------------------------ #
# Template and stylesheet hygiene                                     #
# ------------------------------------------------------------------ #

def test_the_template_extends_base(client):
    assert '{% extends "base.html" %}' in template_source()


def test_the_template_has_no_inline_styles(client):
    assert "style=" not in template_source()


def test_the_template_hardcodes_no_urls(client):
    source = template_source()
    assert 'action="/expenses' not in source
    assert 'href="/profile"' not in source
    assert "url_for('add_expense')" in source
    assert "url_for('profile')" in source


def test_the_template_hardcodes_no_category_names(client):
    """The dropdown is built from the table, not written out here."""
    source = template_source()
    for name in SEEDED_CATEGORIES:
        assert name not in source


def test_the_new_css_uses_tokens_not_hex(client):
    """Every colour in the new rules comes from :root."""
    source = stylesheet_source()
    root = source[source.index(":root {"):source.index("}", source.index(":root {"))]
    for rule in (".panel-action", ".panel-tools", ".form-select", ".form-optional"):
        start = source.index(rule + " ")
        block = source[start:source.index("}", start)]
        assert "#" not in block, "{} hardcodes a colour".format(rule)
    # The tokens the new rules lean on really are declared.
    for token in ("--accent", "--accent-light", "--border", "--radius-sm"):
        assert token + ":" in root
