"""Tests for Step 7 - the date filter on the profile page.

This is the spec-derived set, written against
`.claude/specs/07-date-filter-profile-page.md` on its own. `test_date_filter.py`
covers the same feature alongside it, so the two overlap heavily; they are kept
apart on purpose rather than merged.

`GET /profile` takes two optional inclusive ISO dates, `from` and `to`. The
range has to reach every part of the page the same way: the three stat cards,
the transactions table, the category bars and the label naming the window.
The groups below are: the auth guard, the filter bar itself, the default
(unfiltered) page, ranges and their bounds, the four parts agreeing with
each other, validation, user isolation, and the query layer on its own.

Dates. The demo account is seeded by _spread_dates() relative to the day the
test runs, so nothing here hardcodes a seeded date: expected values are read
back out of the database. Where a test needs known, distinct dates it builds
its own account ("Ranger") with expenses in 2019 -- dates that belong to the
test, not to the seed, and are far from anything the seed can produce.

Expected strings are hardcoded here, never imported from app.py.
"""

import html
import re
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"

RANGER_EMAIL = "ranger@example.com"
RANGER_PASSWORD = "secret123"

OTHER_EMAIL = "bea@example.com"
OTHER_PASSWORD = "secret123"

SEEDED_TOTAL = "389.69"
SEEDED_COUNT = 8

# Ranger's expenses: (spent_on, category, amount, description). The dates sit
# on month boundaries on purpose, to catch an off-by-one at either bound.
RANGER_EXPENSES = [
    ("2019-01-31", "Food",      10.00, "Ranger jan end"),
    ("2019-02-01", "Transport", 20.00, "Ranger feb start"),
    ("2019-02-15", "Food",      30.00, "Ranger feb mid"),
    ("2019-02-28", "Bills",     40.00, "Ranger feb end"),
    ("2019-03-01", "Bills",     50.00, "Ranger mar start"),
]

# Far from any seeded date, so always an empty range for the demo account.
EMPTY_QUERY = "?from=2000-01-01&to=2000-12-31"


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def body_of(response):
    return response.get_data(as_text=True)


def get_page(client, query="", email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Log in, then GET /profile with a raw query string (e.g. "?from=...")."""
    login(client, email, password)
    response = client.get("/profile" + query)
    assert response.status_code == 200, "profile returned {} for {!r}".format(
        response.status_code, query
    )
    return body_of(response)


def qs(start=None, end=None):
    """Build a query string; None omits the key, "" sends it blank."""
    parts = []
    if start is not None:
        parts.append("from=" + start)
    if end is not None:
        parts.append("to=" + end)
    return ("?" + "&".join(parts)) if parts else ""


def stat_value(label, page):
    match = re.search(
        r'<span class="stat-label">' + re.escape(label) + r"</span>\s*"
        r'<span class="stat-value">(.*?)</span>',
        page,
    )
    assert match, "no stat card labelled {!r}".format(label)
    return match.group(1)


def table_dates(page):
    return re.findall(r'<td class="txn-date">(.*?)</td>', page)


def table_descriptions(page):
    return [d.strip() for d in re.findall(r'<td class="txn-desc">(.*?)</td>', page)
            if "range" not in d and "No expenses" not in d]


def table_amounts(page):
    return [float(a) for a in
            re.findall(r'<td class="txn-right txn-amount">₹(.*?)</td>', page)]


def bar_categories(page):
    return re.findall(r'<span class="cat-name">(.*?)</span>', page)


def bar_totals(page):
    return [float(t) for t in re.findall(r'<span class="cat-total">₹(.*?)</span>', page)]


def bar_widths(page):
    return [int(w) for w in re.findall(r"cat-bar--w(\d+)", page)]


def panel_notes(page):
    return re.findall(r'<span class="panel-note">(.*?)</span>', page)


def category_note(page):
    """The 'By category' panel note: the second panel-note on the page."""
    notes = panel_notes(page)
    assert len(notes) == 2, "expected two panel notes, got {!r}".format(notes)
    return notes[1].strip()


def filter_errors(page):
    return re.findall(r'<p class="filter-error">(.*?)</p>', page, re.S)


def input_value(page, name):
    """The value attribute of the filter input with this name, unescaped."""
    tag = re.search(r'<input[^>]*name="{}"[^>]*>'.format(name), page)
    assert tag, "no input named {!r}".format(name)
    value = re.search(r'value="(.*?)"', tag.group(0), re.S)
    return html.unescape(value.group(1)) if value else ""


def presets(page):
    """Preset links as {label: href}, in page order."""
    found = re.findall(
        r'<a[^>]*class="filter-preset[^"]*"[^>]*href="([^"]*)"[^>]*>\s*(.*?)\s*</a>',
        page, re.S,
    )
    return {label: html.unescape(href) for href, label in found}


def preset_params(href):
    query = parse_qs(urlparse(href).query)
    return {k: v[0] for k, v in query.items()}


def make_user(name, email, password):
    return dbmod.create_user(name, email, password)


def add_expense(user_id, category, amount, description, spent_on):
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


def seed_ranger():
    user_id = make_user("Ray Ranger", RANGER_EMAIL, RANGER_PASSWORD)
    for spent_on, category, amount, description in RANGER_EXPENSES:
        add_expense(user_id, category, amount, description, spent_on)
    return user_id


def ranger_page(client, query=""):
    seed_ranger()
    return get_page(client, query, RANGER_EMAIL, RANGER_PASSWORD)


def demo_id():
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT id FROM users WHERE email = ?", (DEMO_EMAIL,)
        ).fetchone()["id"]
    finally:
        conn.close()


def demo_date_bounds():
    """(earliest, latest) spent_on of the demo account, read from the DB."""
    conn = dbmod.get_db()
    try:
        row = conn.execute(
            "SELECT MIN(spent_on) AS lo, MAX(spent_on) AS hi "
            "FROM expenses WHERE user_id = ?", (demo_id(),)
        ).fetchone()
        return row["lo"], row["hi"]
    finally:
        conn.close()


def count_expenses():
    conn = dbmod.get_db()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM expenses").fetchone()["n"]
    finally:
        conn.close()


def pretty(iso):
    """A stored date as the table renders it (see test_profile)."""
    return date.fromisoformat(iso).strftime("%d %b %Y")


def assert_all_time_demo(page):
    assert stat_value("Total spent", page) == "₹" + SEEDED_TOTAL
    assert stat_value("Transactions", page) == str(SEEDED_COUNT)
    assert len(table_dates(page)) == SEEDED_COUNT


# ------------------------------------------------------------------ #
# Authentication guard                                                #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("query", [
    "?from=2026-01-01",
    "?to=2026-12-31",
    "?from=2026-01-01&to=2026-12-31",
    "?from=not-a-date",
    "?from=2026-11-30&to=2026-11-01",
    "?from=2020-01-01'%20OR%20'1'='1",
])
def test_logged_out_filtered_profile_redirects_to_login(client, query):
    response = client.get("/profile" + query)
    assert response.status_code == 302, "expected a redirect for " + query
    assert response.headers["Location"] == "/login"


def test_logged_out_filtered_profile_leaks_nothing(client):
    page = body_of(client.get("/profile" + EMPTY_QUERY))
    assert "Recent transactions" not in page
    assert "filter-bar" not in page


# ------------------------------------------------------------------ #
# No query string: the page is unchanged                              #
# ------------------------------------------------------------------ #

def test_unfiltered_page_shows_every_seeded_expense(client):
    page = get_page(client)
    assert_all_time_demo(page)
    assert "Weekly groceries" in page


def test_unfiltered_page_lists_every_seeded_category(client):
    page = get_page(client)
    assert set(bar_categories(page)) == {
        "Food", "Transport", "Bills", "Health",
        "Entertainment", "Shopping", "Other",
    }


def test_unfiltered_page_labels_the_breakdown_all_time(client):
    assert "All time" in category_note(get_page(client))


def test_unfiltered_page_has_no_error(client):
    assert filter_errors(get_page(client)) == []


def test_blank_from_and_to_behave_like_no_filter(client):
    """A browser submits blank date inputs as `from=&to=`."""
    page = get_page(client, "?from=&to=")
    assert filter_errors(page) == []
    assert_all_time_demo(page)


# ------------------------------------------------------------------ #
# The filter bar                                                      #
# ------------------------------------------------------------------ #

def test_filter_bar_sits_between_stats_and_panels(client):
    page = get_page(client)
    assert 'class="filter-bar"' in page
    assert page.index("stat-row") < page.index("filter-bar") < page.index("profile-panels")


def test_filter_bar_has_the_four_presets(client):
    found = presets(get_page(client))
    assert list(found) == ["This month", "Last 30 days", "This year", "All time"]


def test_filter_form_is_a_get_form_with_two_date_inputs(client):
    page = get_page(client)
    form = re.search(r'<form[^>]*class="filter-form"[^>]*>(.*?)</form>', page, re.S)
    assert form, "no filter form"
    assert 'method="get"' in form.group(0)
    assert 'action="/profile"' in form.group(0)
    for name in ("from", "to"):
        tag = re.search(r'<input[^>]*name="{}"[^>]*>'.format(name), form.group(1))
        assert tag, "no input named " + name
        assert 'type="date"' in tag.group(0)
    assert 'type="submit"' in form.group(1)


def test_profile_does_not_accept_post(client):
    login(client)
    assert client.post("/profile", data={"from": "2020-01-01"}).status_code == 405


def test_this_month_preset_runs_first_of_month_to_today(client):
    today = date.today()
    params = preset_params(presets(get_page(client))["This month"])
    assert params == {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}


def test_last_30_days_preset_spans_thirty_days_inclusive(client):
    today = date.today()
    params = preset_params(presets(get_page(client))["Last 30 days"])
    assert params == {"from": (today - timedelta(days=29)).isoformat(),
                      "to": today.isoformat()}


def test_this_year_preset_runs_from_january_first_to_today(client):
    today = date.today()
    params = preset_params(presets(get_page(client))["This year"])
    assert params == {"from": date(today.year, 1, 1).isoformat(), "to": today.isoformat()}


def test_all_time_preset_carries_no_range(client):
    assert preset_params(presets(get_page(client))["All time"]) == {}


def test_presets_point_at_the_profile_route(client):
    for label, href in presets(get_page(client)).items():
        assert urlparse(href).path == "/profile", label


def test_this_month_preset_still_shows_every_seeded_expense(client):
    """_spread_dates() seeds inside the current month, up to today."""
    login(client)
    href = presets(body_of(client.get("/profile")))["This month"]
    page = body_of(client.get(href))
    assert filter_errors(page) == []
    assert_all_time_demo(page)


@pytest.mark.parametrize("label", ["This month", "Last 30 days", "This year", "All time"])
def test_every_preset_link_renders_without_error(client, label):
    login(client)
    href = presets(body_of(client.get("/profile")))[label]
    response = client.get(href)
    assert response.status_code == 200
    assert filter_errors(body_of(response)) == []


def test_following_a_preset_marks_one_as_active(client):
    login(client)
    href = presets(body_of(client.get("/profile")))["This year"]
    page = body_of(client.get(href))
    assert page.count("filter-preset--on") >= 1, "no active preset marked"


def test_submitted_range_is_kept_in_the_inputs(client):
    page = get_page(client, qs("2019-02-01", "2019-02-28"))
    assert input_value(page, "from") == "2019-02-01"
    assert input_value(page, "to") == "2019-02-28"


def test_unfiltered_inputs_are_blank(client):
    page = get_page(client)
    assert input_value(page, "from") == ""
    assert input_value(page, "to") == ""


# ------------------------------------------------------------------ #
# Ranges and their bounds                                             #
# ------------------------------------------------------------------ #

def test_empty_range_shows_zero_figures(client):
    page = get_page(client, EMPTY_QUERY)
    assert stat_value("Total spent", page) == "₹0.00"
    assert stat_value("Transactions", page) == "0"
    assert stat_value("Top category", page) == "—"


def test_empty_range_renders_no_rows_and_no_bars(client):
    page = get_page(client, EMPTY_QUERY)
    assert table_dates(page) == []
    assert 'class="cat-row"' not in page


def test_empty_range_is_not_an_error(client):
    assert filter_errors(get_page(client, EMPTY_QUERY)) == []


def test_empty_range_empty_states_differ_from_an_empty_account(client):
    """An empty range is a filter result, not an empty account."""
    page = get_page(client, EMPTY_QUERY)
    assert "No expenses yet." not in page
    assert "Nothing to break down yet." not in page
    assert 'class="txn-desc" colspan' in page, "table has no empty-state row"


def test_empty_range_does_not_claim_all_time(client):
    assert "All time" not in category_note(get_page(client, EMPTY_QUERY))


def test_empty_account_without_a_filter_keeps_its_old_wording(client):
    make_user("Zero Expense", "zero@example.com", OTHER_PASSWORD)
    page = get_page(client, "", "zero@example.com", OTHER_PASSWORD)
    assert "No expenses yet." in page
    assert "Nothing to break down yet." in page


def test_from_alone_includes_everything_on_or_after(client):
    page = ranger_page(client, qs(start="2019-02-15"))
    assert table_descriptions(page) == [
        "Ranger mar start", "Ranger feb end", "Ranger feb mid",
    ]


def test_to_alone_includes_everything_on_or_before(client):
    page = ranger_page(client, qs(end="2019-02-01"))
    assert table_descriptions(page) == ["Ranger feb start", "Ranger jan end"]


def test_to_with_blank_from_is_open_ended(client):
    page = ranger_page(client, qs("", "2019-02-01"))
    assert filter_errors(page) == []
    assert table_descriptions(page) == ["Ranger feb start", "Ranger jan end"]


def test_from_with_blank_to_is_open_ended(client):
    page = ranger_page(client, qs("2019-02-28", ""))
    assert filter_errors(page) == []
    assert table_descriptions(page) == ["Ranger mar start", "Ranger feb end"]


def test_both_bounds_are_inclusive(client):
    page = ranger_page(client, qs("2019-02-01", "2019-02-28"))
    assert table_descriptions(page) == [
        "Ranger feb end", "Ranger feb mid", "Ranger feb start",
    ]
    assert "Ranger jan end" not in page
    assert "Ranger mar start" not in page


def test_a_single_day_range_returns_that_day(client):
    page = ranger_page(client, qs("2019-02-15", "2019-02-15"))
    assert filter_errors(page) == []
    assert table_descriptions(page) == ["Ranger feb mid"]
    assert stat_value("Transactions", page) == "1"


def test_to_date_equal_to_last_day_is_included(client):
    page = ranger_page(client, qs(end="2019-03-01"))
    assert "Ranger mar start" in page
    assert stat_value("Transactions", page) == "5"


def test_from_date_equal_to_first_day_is_included(client):
    page = ranger_page(client, qs(start="2019-01-31"))
    assert "Ranger jan end" in page
    assert stat_value("Transactions", page) == "5"


def test_range_bounds_use_exact_seeded_dates(client):
    """Earliest seeded date as `from`, latest as `to`: both included."""
    lo, hi = demo_date_bounds()
    page = get_page(client, qs(lo, hi))
    assert filter_errors(page) == []
    assert_all_time_demo(page)


def test_range_one_day_before_the_seeded_window_excludes_it(client):
    lo, _ = demo_date_bounds()
    day_before = (date.fromisoformat(lo) - timedelta(days=1)).isoformat()
    page = get_page(client, qs(end=day_before))
    assert stat_value("Transactions", page) == "0"


def test_range_one_day_after_the_seeded_window_excludes_it(client):
    _, hi = demo_date_bounds()
    day_after = (date.fromisoformat(hi) + timedelta(days=1)).isoformat()
    page = get_page(client, qs(start=day_after))
    assert stat_value("Transactions", page) == "0"


def test_a_leap_day_is_a_valid_date(client):
    page = get_page(client, qs("2024-02-29", "2024-02-29"))
    assert filter_errors(page) == []


def test_table_is_still_newest_first_under_a_range(client):
    page = ranger_page(client, qs("2019-01-01", "2019-12-31"))
    dates = [datetime.strptime(c, "%d %b %Y") for c in table_dates(page)]
    assert dates == sorted(dates, reverse=True)
    assert len(dates) == 5


def test_range_label_names_the_active_window(client):
    """The label changes with the range and never says All time when filtered."""
    seed_ranger()
    feb = category_note(get_page(client, qs("2019-02-01", "2019-02-28"),
                                 RANGER_EMAIL, RANGER_PASSWORD))
    mar = category_note(get_page(client, qs("2019-03-01", "2019-03-31"),
                                 RANGER_EMAIL, RANGER_PASSWORD))
    assert feb and mar
    assert "All time" not in feb
    assert "All time" not in mar
    assert feb != mar, "label did not change with the range"


def test_one_sided_ranges_do_not_claim_all_time(client):
    seed_ranger()
    for query in (qs(start="2019-02-01"), qs(end="2019-02-28")):
        note = category_note(get_page(client, query, RANGER_EMAIL, RANGER_PASSWORD))
        assert "All time" not in note, query


# ------------------------------------------------------------------ #
# Stats, table and bars agree with each other                         #
# ------------------------------------------------------------------ #

RANGER_RANGES = [
    qs("2019-02-01", "2019-02-28"),
    qs(start="2019-02-15"),
    qs(end="2019-02-01"),
    qs("2019-01-31", "2019-03-01"),
    qs("2019-02-15", "2019-02-15"),
    "",
]


@pytest.mark.parametrize("query", RANGER_RANGES)
def test_total_and_count_match_the_table_rows(client, query):
    page = ranger_page(client, query)
    amounts = table_amounts(page)
    assert stat_value("Total spent", page) == "₹{:.2f}".format(sum(amounts))
    assert stat_value("Transactions", page) == str(len(amounts))


@pytest.mark.parametrize("query", RANGER_RANGES)
def test_bars_match_the_table_rows(client, query):
    page = ranger_page(client, query)
    assert round(sum(bar_totals(page)), 2) == round(sum(table_amounts(page)), 2)


@pytest.mark.parametrize("query", RANGER_RANGES)
def test_top_category_is_the_first_bar(client, query):
    page = ranger_page(client, query)
    assert stat_value("Top category", page) == bar_categories(page)[0]


def test_expected_figures_for_a_known_range(client):
    """Feb 2019: Transport 20 + Food 30 + Bills 40."""
    page = ranger_page(client, qs("2019-02-01", "2019-02-28"))
    assert stat_value("Total spent", page) == "₹90.00"
    assert stat_value("Transactions", page) == "3"
    assert stat_value("Top category", page) == "Bills"
    assert bar_categories(page) == ["Bills", "Food", "Transport"]
    assert bar_totals(page) == [40.0, 30.0, 20.0]


def test_bars_are_scaled_within_the_filtered_totals(client):
    """The longest bar in the range is full width, the rest scale from it."""
    page = ranger_page(client, qs("2019-02-01", "2019-02-28"))
    assert bar_widths(page) == [100, 75, 50]


def test_a_category_outside_the_range_drops_out_of_the_breakdown(client):
    page = ranger_page(client, qs("2019-01-31", "2019-01-31"))
    assert bar_categories(page) == ["Food"]
    assert bar_widths(page) == [100]


def test_the_range_changes_the_top_category(client):
    """All time Bills (90) wins; January alone is Food."""
    seed_ranger()
    all_time = get_page(client, "", RANGER_EMAIL, RANGER_PASSWORD)
    january = get_page(client, qs("2019-01-01", "2019-01-31"),
                       RANGER_EMAIL, RANGER_PASSWORD)
    assert stat_value("Top category", all_time) == "Bills"
    assert stat_value("Top category", january) == "Food"


def test_the_count_card_counts_the_whole_range_not_the_rows_shown(client):
    user_id = make_user("Manny Rows", "manny@example.com", OTHER_PASSWORD)
    for day in range(1, 16):
        add_expense(user_id, "Food", 10.00, "In range {}".format(day),
                    "2018-03-{:02d}".format(day))
    add_expense(user_id, "Food", 99.00, "Before range", "2018-02-28")
    add_expense(user_id, "Food", 99.00, "After range", "2018-04-01")
    page = get_page(client, qs("2018-03-01", "2018-03-31"),
                    "manny@example.com", OTHER_PASSWORD)
    assert stat_value("Transactions", page) == "15"
    assert stat_value("Total spent", page) == "₹150.00"
    assert len(table_dates(page)) == 10
    assert "10 shown" in page
    assert table_dates(page)[0] == "15 Mar 2018", "newest in range should lead"
    assert "Before range" not in page and "After range" not in page


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

BAD_DATES = [
    "not-a-date",
    "2026-02-30",
    "2026-13-01",
    "2026-00-10",
    "2023-02-29",
    "01/02/2026",
    "2026/01/02",
    "20260102",
    "tomorrow",
    "2026-01-01'%20OR%20'1'='1",
    "2026-01-01';%20DROP%20TABLE%20expenses;--",
]


@pytest.mark.parametrize("bad", BAD_DATES)
def test_invalid_from_renders_one_error(client, bad):
    page = get_page(client, "?from=" + bad)
    assert len(filter_errors(page)) == 1, "expected exactly one error for " + bad
    assert filter_errors(page)[0].strip() != ""


@pytest.mark.parametrize("bad", BAD_DATES)
def test_invalid_to_renders_one_error(client, bad):
    page = get_page(client, "?to=" + bad)
    assert len(filter_errors(page)) == 1, "expected exactly one error for " + bad


@pytest.mark.parametrize("bad", BAD_DATES)
def test_invalid_date_shows_the_unfiltered_figures(client, bad):
    """A rejected value changes nothing about what the page shows."""
    assert_all_time_demo(get_page(client, "?from=" + bad))


@pytest.mark.parametrize("bad", BAD_DATES)
def test_invalid_date_labels_the_breakdown_all_time(client, bad):
    """The figures shown are all-time, so the label must say so."""
    assert "All time" in category_note(get_page(client, "?from=" + bad))


@pytest.mark.parametrize("bad", ["not-a-date", "2026-02-30"])
def test_invalid_value_stays_in_the_input(client, bad):
    page = get_page(client, "?from=" + bad)
    assert input_value(page, "from") == bad


def test_invalid_from_keeps_a_valid_to_in_its_input(client):
    page = get_page(client, qs("not-a-date", "2019-02-28"))
    assert len(filter_errors(page)) == 1
    assert input_value(page, "from") == "not-a-date"
    assert input_value(page, "to") == "2019-02-28"
    assert_all_time_demo(page)


def test_two_invalid_dates_still_render_one_error(client):
    """First failure wins."""
    page = get_page(client, qs("not-a-date", "2026-02-30"))
    assert len(filter_errors(page)) == 1


def test_a_quote_and_sql_fragment_is_rejected_and_the_data_survives(client):
    before = count_expenses()
    page = get_page(client, "?from=2026-01-01'%3B%20DELETE%20FROM%20expenses%3B--")
    assert len(filter_errors(page)) == 1
    assert_all_time_demo(page)
    assert count_expenses() == before


def test_an_injected_value_is_escaped_in_the_page(client):
    page = get_page(client, "?from=%3Cscript%3Ealert(1)%3C/script%3E")
    assert "<script>alert(1)</script>" not in page
    assert len(filter_errors(page)) == 1


def test_reversed_range_renders_one_error(client):
    page = get_page(client, qs("2026-11-30", "2026-11-01"))
    assert len(filter_errors(page)) == 1


def test_reversed_range_is_not_an_empty_result(client):
    page = get_page(client, qs("2026-11-30", "2026-11-01"))
    assert_all_time_demo(page)
    assert "No expenses yet." not in page


def test_reversed_range_error_is_about_the_order(client):
    reversed_error = filter_errors(get_page(client, qs("2026-11-30", "2026-11-01")))[0]
    invalid_error = filter_errors(get_page(client, "?from=not-a-date"))[0]
    assert reversed_error.strip() != invalid_error.strip(), \
        "reversed range reused the invalid-date message"
    assert re.search(r"before|after|earlier|later|order", reversed_error, re.I), \
        "error does not talk about the order of the dates: " + reversed_error


def test_reversed_range_keeps_both_values_in_the_inputs(client):
    page = get_page(client, qs("2026-11-30", "2026-11-01"))
    assert input_value(page, "from") == "2026-11-30"
    assert input_value(page, "to") == "2026-11-01"


def test_reversed_range_against_a_user_with_data_shows_everything(client):
    page = ranger_page(client, qs("2019-03-01", "2019-02-01"))
    assert len(filter_errors(page)) == 1
    assert stat_value("Transactions", page) == "5"


def test_equal_from_and_to_is_not_a_reversed_range(client):
    assert filter_errors(get_page(client, qs("2019-02-15", "2019-02-15"))) == []


def test_a_valid_filter_after_an_invalid_one_clears_the_error(client):
    login(client)
    assert len(filter_errors(body_of(client.get("/profile?from=not-a-date")))) == 1
    assert filter_errors(body_of(client.get("/profile" + EMPTY_QUERY))) == []


# ------------------------------------------------------------------ #
# Bookmarkable, refresh-safe                                          #
# ------------------------------------------------------------------ #

def test_the_same_filtered_url_reproduces_the_same_page(client):
    page_one = ranger_page(client, qs("2019-02-01", "2019-02-28"))
    page_two = body_of(client.get("/profile" + qs("2019-02-01", "2019-02-28")))
    assert page_one == page_two


def test_a_filtered_url_works_in_a_fresh_session(client, flask_app):
    seed_ranger()
    url = "/profile" + qs("2019-02-01", "2019-02-28")
    login(client, RANGER_EMAIL, RANGER_PASSWORD)
    first = body_of(client.get(url))
    other_tab = flask_app.app.test_client()
    login(other_tab, RANGER_EMAIL, RANGER_PASSWORD)
    assert body_of(other_tab.get(url)) == first


def test_filtering_does_not_write_to_the_database(client):
    before = count_expenses()
    get_page(client, qs("2019-02-01", "2019-02-28"))
    get_page(client, "?from=not-a-date")
    assert count_expenses() == before


# ------------------------------------------------------------------ #
# One user never sees another user's data under a range               #
# ------------------------------------------------------------------ #

def test_filtered_page_hides_another_users_expense_in_the_same_range(client):
    seed_ranger()
    bea = make_user("Bea Other", OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(bea, "Transport", 1000.00, "Bicycle for Bea", "2019-02-15")
    page = get_page(client, qs("2019-02-01", "2019-02-28"),
                    RANGER_EMAIL, RANGER_PASSWORD)
    assert "Bicycle for Bea" not in page
    assert stat_value("Total spent", page) == "₹90.00"
    assert stat_value("Transactions", page) == "3"
    assert stat_value("Top category", page) == "Bills"
    assert 1000.0 not in bar_totals(page)


def test_the_other_user_sees_only_their_own_expense_in_the_same_range(client):
    seed_ranger()
    bea = make_user("Bea Other", OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(bea, "Transport", 1000.00, "Bicycle for Bea", "2019-02-15")
    page = get_page(client, qs("2019-02-01", "2019-02-28"),
                    OTHER_EMAIL, OTHER_PASSWORD)
    assert table_descriptions(page) == ["Bicycle for Bea"]
    assert stat_value("Total spent", page) == "₹1000.00"
    assert stat_value("Transactions", page) == "1"
    assert stat_value("Top category", page) == "Transport"
    assert "Ranger feb mid" not in page


def test_demo_range_around_its_own_dates_excludes_another_users_expense(client):
    """Bea's expense falls inside demo's exact range and must stay hidden."""
    lo, hi = demo_date_bounds()
    bea = make_user("Bea Other", OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(bea, "Transport", 1000.00, "Bicycle for Bea", hi)
    page = get_page(client, qs(lo, hi))
    assert "Bicycle for Bea" not in page
    assert_all_time_demo(page)
    assert stat_value("Top category", page) == "Shopping"


def test_an_open_ended_range_does_not_widen_to_other_users(client):
    seed_ranger()
    page = get_page(client, qs(start="2000-01-01"))
    assert "Ranger" not in page
    assert_all_time_demo(page)


# ------------------------------------------------------------------ #
# Query layer: the optional start / end range                         #
# ------------------------------------------------------------------ #

@pytest.fixture
def ranger(db):
    """Ranger's user id, on top of the seeded database."""
    return seed_ranger()


def descriptions(rows):
    return [r["description"] for r in rows]


def test_queries_without_a_range_ignore_dates(db):
    uid = demo_id()
    assert len(dbmod.get_recent_expenses(uid, limit=100)) == SEEDED_COUNT
    assert dbmod.get_expense_stats(uid)["transaction_count"] == SEEDED_COUNT


def test_explicit_none_bounds_equal_no_bounds(db):
    uid = demo_id()
    assert [tuple(r) for r in dbmod.get_recent_expenses(uid, start=None, end=None)] == \
           [tuple(r) for r in dbmod.get_recent_expenses(uid)]
    assert [tuple(r) for r in dbmod.get_category_totals(uid, start=None, end=None)] == \
           [tuple(r) for r in dbmod.get_category_totals(uid)]
    assert tuple(dbmod.get_expense_stats(uid, start=None, end=None)) == \
           tuple(dbmod.get_expense_stats(uid))


def test_recent_expenses_bounds_are_inclusive(ranger):
    rows = dbmod.get_recent_expenses(ranger, start="2019-02-01", end="2019-02-28")
    assert descriptions(rows) == ["Ranger feb end", "Ranger feb mid", "Ranger feb start"]


def test_recent_expenses_start_only(ranger):
    rows = dbmod.get_recent_expenses(ranger, start="2019-02-28")
    assert descriptions(rows) == ["Ranger mar start", "Ranger feb end"]


def test_recent_expenses_end_only(ranger):
    rows = dbmod.get_recent_expenses(ranger, end="2019-01-31")
    assert descriptions(rows) == ["Ranger jan end"]


def test_recent_expenses_empty_range_returns_an_empty_list(ranger):
    rows = dbmod.get_recent_expenses(ranger, start="2000-01-01", end="2000-12-31")
    assert list(rows) == []


def test_recent_expenses_keep_the_limit_under_a_range(ranger):
    rows = dbmod.get_recent_expenses(ranger, limit=2, start="2019-01-01", end="2019-12-31")
    assert descriptions(rows) == ["Ranger mar start", "Ranger feb end"]


def test_recent_expenses_order_by_id_within_one_date(db):
    uid = make_user("Tie Break", "tie@example.com", OTHER_PASSWORD)
    add_expense(uid, "Food", 1.00, "first", "2019-05-05")
    add_expense(uid, "Food", 2.00, "second", "2019-05-05")
    add_expense(uid, "Food", 3.00, "third", "2019-05-05")
    rows = dbmod.get_recent_expenses(uid, start="2019-05-05", end="2019-05-05")
    assert descriptions(rows) == ["third", "second", "first"]


def test_category_totals_under_a_range(ranger):
    rows = dbmod.get_category_totals(ranger, start="2019-02-01", end="2019-02-28")
    assert [(r["category"], r["total"]) for r in rows] == [
        ("Bills", 40.0), ("Food", 30.0), ("Transport", 20.0),
    ]


def test_category_totals_drop_categories_outside_the_range(ranger):
    rows = dbmod.get_category_totals(ranger, start="2019-01-31", end="2019-01-31")
    assert [r["category"] for r in rows] == ["Food"]


def test_category_totals_start_only_and_end_only(ranger):
    after = dbmod.get_category_totals(ranger, start="2019-03-01")
    before = dbmod.get_category_totals(ranger, end="2019-01-31")
    assert [(r["category"], r["total"]) for r in after] == [("Bills", 50.0)]
    assert [(r["category"], r["total"]) for r in before] == [("Food", 10.0)]


def test_category_totals_empty_range_returns_an_empty_list(ranger):
    assert list(dbmod.get_category_totals(ranger, start="2000-01-01", end="2000-12-31")) == []


def test_stats_under_a_range(ranger):
    stats = dbmod.get_expense_stats(ranger, start="2019-02-01", end="2019-02-28")
    assert stats["total_spent"] == pytest.approx(90.0)
    assert stats["transaction_count"] == 3


def test_stats_bounds_are_inclusive(ranger):
    stats = dbmod.get_expense_stats(ranger, start="2019-01-31", end="2019-03-01")
    assert stats["transaction_count"] == 5
    assert stats["total_spent"] == pytest.approx(150.0)


def test_stats_empty_range_returns_zeros_not_none(ranger):
    stats = dbmod.get_expense_stats(ranger, start="2000-01-01", end="2000-12-31")
    assert stats is not None
    assert stats["total_spent"] == 0
    assert stats["transaction_count"] == 0


def test_stats_count_ignores_the_display_limit(db):
    uid = make_user("Many Rows", "many@example.com", OTHER_PASSWORD)
    for day in range(1, 16):
        add_expense(uid, "Food", 1.00, "row", "2019-06-{:02d}".format(day))
    stats = dbmod.get_expense_stats(uid, start="2019-06-01", end="2019-06-30")
    rows = dbmod.get_recent_expenses(uid, start="2019-06-01", end="2019-06-30")
    assert stats["transaction_count"] == 15
    assert len(rows) == 10


@pytest.mark.parametrize("start,end", [
    ("2019-02-01", "2019-02-28"),
    ("2019-02-15", None),
    (None, "2019-02-01"),
    ("2019-02-15", "2019-02-15"),
    ("2000-01-01", "2000-12-31"),
    (None, None),
])
def test_the_three_queries_apply_a_range_identically(ranger, start, end):
    rows = dbmod.get_recent_expenses(ranger, limit=100, start=start, end=end)
    totals = dbmod.get_category_totals(ranger, start=start, end=end)
    stats = dbmod.get_expense_stats(ranger, start=start, end=end)
    assert stats["transaction_count"] == len(rows)
    assert stats["total_spent"] == pytest.approx(sum(r["amount"] for r in rows))
    assert sum(t["total"] for t in totals) == pytest.approx(stats["total_spent"])


def test_a_range_never_reads_another_users_rows(ranger):
    bea = make_user("Bea Other", OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(bea, "Transport", 1000.00, "Bicycle for Bea", "2019-02-15")
    start, end = "2019-02-01", "2019-02-28"
    assert "Bicycle for Bea" not in descriptions(
        dbmod.get_recent_expenses(ranger, start=start, end=end))
    totals = {r["category"]: r["total"] for r in
              dbmod.get_category_totals(ranger, start=start, end=end)}
    assert totals["Transport"] == 20.0, "Bea's 1000.00 leaked into the breakdown"
    assert dbmod.get_expense_stats(ranger, start=start, end=end)["total_spent"] \
        == pytest.approx(90.0)
    assert dbmod.get_expense_stats(bea, start=start, end=end)["transaction_count"] == 1


def test_a_range_on_an_unknown_user_returns_nothing(db):
    assert list(dbmod.get_recent_expenses(99999, start="2000-01-01")) == []
    assert dbmod.get_expense_stats(99999, start="2000-01-01")["transaction_count"] == 0


@pytest.mark.parametrize("hostile", [
    "2019-01-01' OR '1'='1",
    "2019-01-01'; DROP TABLE expenses; --",
    "' OR 1=1 --",
])
def test_a_hostile_date_is_treated_as_data_by_every_query(ranger, hostile):
    """Parameterised: the value is compared as text, never run as SQL."""
    before = count_expenses()
    for kwargs in ({"start": hostile}, {"end": hostile}):
        dbmod.get_recent_expenses(ranger, **kwargs)
        dbmod.get_category_totals(ranger, **kwargs)
        dbmod.get_expense_stats(ranger, **kwargs)
    assert count_expenses() == before, "a hostile date changed the expenses table"


def test_a_hostile_date_cannot_reach_another_users_rows(ranger):
    bea = make_user("Bea Other", OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(bea, "Transport", 1000.00, "Bicycle for Bea", "2019-02-15")
    rows = dbmod.get_recent_expenses(ranger, limit=100, start="' OR 1=1 --")
    assert "Bicycle for Bea" not in descriptions(rows)
