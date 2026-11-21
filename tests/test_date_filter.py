"""Tests for Step 7 — the date filter on the profile page.

The page can now be asked about a window rather than only about all time,
which splits these tests into two halves. The route half checks that a
range reaches all four panels and that a range nobody can honour is
rejected rather than guessed at. The query half checks the three functions
in database/db.py directly, because a range that silently drops its
`WHERE user_id = ?` would still render a plausible-looking page.

Two habits carried over from test_profile.py. No test writes down a seeded
date: _spread_dates() anchors the seed to the day it runs, so expected
dates are read back out of the database. And expected error strings are
hardcoded here rather than imported from app.py — importing them would
make the assertion tautological and blind to a reworded message.
"""

import io
import os
import re
from datetime import date, datetime, timedelta

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"

OTHER_NAME = "Bea Other"
OTHER_EMAIL = "bea@example.com"
OTHER_PASSWORD = "secret123"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "profile.html")

# Hardcoded on purpose — see the module docstring.
INVALID_DATE = "Please enter dates as YYYY-MM-DD."
BACKWARDS_RANGE = "The start date must come before the end date."

# Comfortably before any seeded expense, so it stands for "no rows here".
EMPTY_RANGE = {"from": "2020-01-01", "to": "2020-12-31"}


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def page_for(client, query=None, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    """Log in and return the profile page, optionally filtered."""
    login(client, email, password)
    return client.get("/profile", query_string=query or {}).get_data(as_text=True)


def stat_value(label, page):
    match = re.search(
        r'<span class="stat-label">' + re.escape(label) + r"</span>\s*"
        r'<span class="stat-value">(.*?)</span>',
        page,
    )
    assert match, "no stat card labelled {!r}".format(label)
    return match.group(1)


def panel_note(page):
    """The second panel note — the one naming the window."""
    return re.findall(r'<span class="panel-note">(.*?)</span>', page)[-1]


def rendered_dates(page):
    return re.findall(r'<td class="txn-date">(.*?)</td>', page)


def rendered_cat_totals(page):
    return re.findall(r'<span class="cat-total">₹(.*?)</span>', page)


# Anchored on the opening <a, because the container's class is
# "filter-presets" and a looser pattern swallows it as a prefix match.
PRESET_RE = re.compile(
    r'<a class="(filter-preset[^"]*)"\s+href="([^"]*)">(.*?)</a>', re.S
)


def presets(page):
    """Every preset link, as {classes, href, label}, in document order."""
    return [
        {"classes": classes, "href": href, "label": label.strip()}
        for classes, href, label in PRESET_RE.findall(page)
    ]


def preset_labels(page):
    return [preset["label"] for preset in presets(page)]


def active_presets(page):
    """The labels of every preset currently marked as the active one."""
    return [
        preset["label"]
        for preset in presets(page)
        if "filter-preset--on" in preset["classes"]
    ]


def href_for(label, page):
    for preset in presets(page):
        if preset["label"] == label:
            return preset["href"]
    raise AssertionError("no preset labelled {!r}".format(label))


def input_value(name, page):
    match = re.search(
        r'name="' + name + r'" value="(.*?)"', page
    )
    assert match, "no input named {!r}".format(name)
    return match.group(1)


def demo_id():
    return dbmod.get_user_by_email(DEMO_EMAIL)["id"]


def spent_on_dates():
    """Every seeded spent_on for the demo user, oldest first."""
    conn = dbmod.get_db()
    try:
        return [
            row["spent_on"]
            for row in conn.execute(
                """SELECT e.spent_on FROM expenses e
                     JOIN users u ON u.id = e.user_id
                    WHERE u.email = ?
                    ORDER BY e.spent_on""",
                (DEMO_EMAIL,),
            )
        ]
    finally:
        conn.close()


def pretty(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")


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


def seed_other_user():
    """A second account whose one expense outranks every demo category."""
    user_id = dbmod.create_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
    add_expense(
        user_id, "Transport", 1000.00, "Bicycle for Bea",
        spent_on=spent_on_dates()[0],
    )
    return user_id


# ------------------------------------------------------------------ #
# The unfiltered page is unchanged                                    #
# ------------------------------------------------------------------ #

def test_no_query_string_still_shows_everything(client):
    page = page_for(client)
    assert len(rendered_dates(page)) == len(spent_on_dates())
    assert panel_note(page) == "All time"


def test_all_time_is_the_active_preset_by_default(client):
    assert active_presets(page_for(client)) == ["All time"]


def test_the_date_inputs_start_empty(client):
    page = page_for(client)
    assert input_value("from", page) == ""
    assert input_value("to", page) == ""


def test_no_error_is_shown_unprompted(client):
    assert "filter-error" not in page_for(client)


# ------------------------------------------------------------------ #
# The presets                                                         #
# ------------------------------------------------------------------ #

def test_all_four_presets_are_offered(client):
    assert preset_labels(page_for(client)) == [
        "Month to date", "Last 30 days", "This year", "All time",
    ]


def test_all_time_links_to_the_bare_route(client):
    """No parameters at all, so it is the way back to the default page."""
    assert href_for("All time", page_for(client)) == "/profile"


def test_each_dated_preset_carries_both_bounds(client):
    page = page_for(client)
    dated = [p for p in presets(page) if p["label"] != "All time"]
    assert len(dated) == 3
    for preset in dated:
        assert "from=" in preset["href"] and "to=" in preset["href"]


def test_month_to_date_runs_from_the_first_to_today(client):
    today = date.today()
    page = page_for(client)
    assert "from={}&amp;to={}".format(
        today.replace(day=1).isoformat(), today.isoformat()
    ) in page


def test_last_30_days_spans_30_days_inclusive(client):
    today = date.today()
    assert "from={}&amp;to={}".format(
        (today - timedelta(days=29)).isoformat(), today.isoformat()
    ) in page_for(client)


def test_this_year_runs_from_january(client):
    today = date.today()
    assert "from={}&amp;to={}".format(
        today.replace(month=1, day=1).isoformat(), today.isoformat()
    ) in page_for(client)


def test_a_matching_range_lights_up_its_preset(client):
    today = date.today()
    page = page_for(client, {
        "from": today.replace(day=1).isoformat(),
        "to": today.isoformat(),
    })
    assert active_presets(page) == ["Month to date"]


def test_an_arbitrary_range_lights_up_nothing(client):
    page = page_for(client, {"from": "2021-03-04", "to": "2021-05-06"})
    assert active_presets(page) == []


# ------------------------------------------------------------------ #
# A range reaches every panel                                         #
# ------------------------------------------------------------------ #

def test_a_range_covering_everything_matches_the_unfiltered_page(client):
    dates = spent_on_dates()
    filtered = page_for(client, {"from": dates[0], "to": dates[-1]})
    unfiltered = page_for(client)
    assert stat_value("Total spent", filtered) == stat_value("Total spent", unfiltered)
    assert stat_value("Transactions", filtered) == stat_value("Transactions", unfiltered)
    assert rendered_cat_totals(filtered) == rendered_cat_totals(unfiltered)


def test_an_empty_range_zeroes_the_stats(client):
    page = page_for(client, EMPTY_RANGE)
    assert stat_value("Total spent", page) == "₹0.00"
    assert stat_value("Transactions", page) == "0"
    assert stat_value("Top category", page) == "—"


def test_an_empty_range_renders_no_rows_or_bars(client):
    page = page_for(client, EMPTY_RANGE)
    assert rendered_dates(page) == []
    assert "cat-bar--w" not in page


def test_an_empty_range_says_so_rather_than_claiming_an_empty_account(client):
    page = page_for(client, EMPTY_RANGE)
    assert "No expenses in this range." in page
    assert "Nothing in this range to break down." in page
    assert "No expenses yet." not in page
    assert "Nothing to break down yet." not in page


def test_an_empty_range_still_returns_200(client):
    login(client)
    assert client.get("/profile", query_string=EMPTY_RANGE).status_code == 200


def test_the_note_names_the_active_range(client):
    dates = spent_on_dates()
    note = panel_note(page_for(client, {"from": dates[0], "to": dates[-1]}))
    assert note != "All time"
    # Same year, so the opening bound drops its year to stay short.
    assert note == "{} – {}".format(
        datetime.strptime(dates[0], "%Y-%m-%d").strftime("%d %b"),
        pretty(dates[-1]),
    )


def test_the_note_names_an_open_ended_range(client):
    dates = spent_on_dates()
    assert panel_note(page_for(client, {"from": dates[0]})) == "Since " + pretty(dates[0])
    assert panel_note(page_for(client, {"to": dates[-1]})) == "Up to " + pretty(dates[-1])


def test_the_submitted_range_comes_back_in_the_inputs(client):
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[0], "to": dates[-1]})
    assert input_value("from", page) == dates[0]
    assert input_value("to", page) == dates[-1]


# ------------------------------------------------------------------ #
# Both bounds are inclusive                                           #
# ------------------------------------------------------------------ #

def test_a_single_day_range_returns_that_day(client):
    day = spent_on_dates()[0]
    expected = sum(1 for d in spent_on_dates() if d == day)
    page = page_for(client, {"from": day, "to": day})
    assert rendered_dates(page) == [pretty(day)] * expected


def test_the_opening_bound_is_included(client):
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[0]})
    assert pretty(dates[0]) in rendered_dates(page)


def test_the_closing_bound_is_included(client):
    dates = spent_on_dates()
    page = page_for(client, {"to": dates[0]})
    assert pretty(dates[0]) in rendered_dates(page)


# ------------------------------------------------------------------ #
# One bound filters one side only                                     #
# ------------------------------------------------------------------ #

def test_from_alone_drops_everything_earlier(client):
    dates = spent_on_dates()
    cutoff = dates[len(dates) // 2]
    page = page_for(client, {"from": cutoff})
    assert stat_value("Transactions", page) == str(
        sum(1 for d in dates if d >= cutoff)
    )


def test_to_alone_drops_everything_later(client):
    dates = spent_on_dates()
    cutoff = dates[len(dates) // 2]
    page = page_for(client, {"to": cutoff})
    assert stat_value("Transactions", page) == str(
        sum(1 for d in dates if d <= cutoff)
    )


def test_an_empty_bound_is_the_same_as_no_bound(client):
    """A submitted-but-blank input must not filter anything out."""
    page = page_for(client, {"from": "", "to": ""})
    assert panel_note(page) == "All time"
    assert len(rendered_dates(page)) == len(spent_on_dates())


# ------------------------------------------------------------------ #
# Bad input is refused, not guessed at                                #
# ------------------------------------------------------------------ #

def test_a_malformed_date_is_rejected(client):
    page = page_for(client, {"from": "not-a-date"})
    assert INVALID_DATE in page


def test_a_date_that_is_not_on_the_calendar_is_rejected(client):
    """A regex shaped like the format would wave 30 February through."""
    assert INVALID_DATE in page_for(client, {"from": "2026-02-30"})


def test_a_reversed_range_is_an_error_not_an_empty_table(client):
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[-1], "to": dates[0]}) \
        if dates[0] != dates[-1] else page_for(client, {
            "from": "2026-11-30", "to": "2026-11-01"})
    assert BACKWARDS_RANGE in page
    assert "No expenses in this range." not in page


def test_only_one_error_is_shown(client):
    page = page_for(client, {"from": "nonsense", "to": "also-nonsense"})
    assert page.count("filter-error") == 1
    assert BACKWARDS_RANGE not in page


def test_a_rejected_range_falls_back_to_all_time(client):
    page = page_for(client, {"from": "not-a-date"})
    assert panel_note(page) == "All time"
    assert len(rendered_dates(page)) == len(spent_on_dates())


def test_a_rejected_range_is_echoed_back_not_swallowed(client):
    """The server hands back what it was given rather than blanking it.

    Only the server's half is testable here. A browser renders an empty
    control anyway, because type="date" refuses a value that is not a real
    calendar date — which is why the error message, not the field, is what
    tells the visitor what went wrong.
    """
    assert input_value("from", page_for(client, {"from": "not-a-date"})) == "not-a-date"


def test_a_rejected_range_highlights_no_preset(client):
    assert active_presets(page_for(client, {"from": "not-a-date"})) == []


def test_a_quoted_sql_fragment_is_just_an_invalid_date(client):
    page = page_for(client, {"from": "2026-01-01' OR '1'='1"})
    assert INVALID_DATE in page
    assert len(rendered_dates(page)) == len(spent_on_dates())


def test_a_bad_date_does_not_drop_the_expenses_table(client):
    """A bound reaching the SQL text could end the statement early."""
    page = page_for(client, {"to": "2026-01-01'; DROP TABLE expenses; --"})
    assert INVALID_DATE in page
    assert spent_on_dates() != []


# ------------------------------------------------------------------ #
# A range is never a way around the user guard                        #
# ------------------------------------------------------------------ #

def test_a_filtered_url_still_redirects_a_guest(client):
    response = client.get("/profile", query_string=EMPTY_RANGE)
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_a_range_does_not_reveal_another_users_expenses(client):
    seed_other_user()
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[0], "to": dates[-1]})
    assert "Bicycle for Bea" not in page
    assert "1000.00" not in page


def test_a_range_does_not_let_another_user_top_the_breakdown(client):
    seed_other_user()
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[0], "to": dates[-1]})
    assert stat_value("Top category", page) == "Shopping"


# ------------------------------------------------------------------ #
# The panels agree with each other                                    #
# ------------------------------------------------------------------ #

def test_the_total_matches_the_rows_in_range(client):
    dates = spent_on_dates()
    cutoff = dates[len(dates) // 2]
    conn = dbmod.get_db()
    try:
        expected = conn.execute(
            """SELECT COALESCE(SUM(e.amount), 0.0) AS total FROM expenses e
                 JOIN users u ON u.id = e.user_id
                WHERE u.email = ? AND e.spent_on >= ?""",
            (DEMO_EMAIL, cutoff),
        ).fetchone()["total"]
    finally:
        conn.close()
    page = page_for(client, {"from": cutoff})
    assert stat_value("Total spent", page) == "₹{:.2f}".format(round(expected, 2))


def test_the_longest_bar_is_still_full_width_within_a_range(client):
    """The bars rescale to the filtered totals, not the all-time ones."""
    dates = spent_on_dates()
    page = page_for(client, {"from": dates[len(dates) // 2]})
    widths = [int(w) for w in re.findall(r"cat-bar--w(\d+)", page)]
    assert widths
    assert widths[0] == 100
    assert widths == sorted(widths, reverse=True)


def test_the_count_is_the_range_total_not_the_rows_shown(client):
    """A range holding more than the display limit still counts them all."""
    user_id = dbmod.create_user("Manny Rows", "manny@example.com", OTHER_PASSWORD)
    for i in range(15):
        add_expense(
            user_id, "Food", 10.00 + i, "Expense {}".format(i),
            spent_on="2026-01-{:02d}".format(i + 1),
        )
    page = page_for(
        client, {"from": "2026-01-01", "to": "2026-01-31"},
        email="manny@example.com", password=OTHER_PASSWORD,
    )
    assert len(rendered_dates(page)) == 10
    assert "10 shown" in page
    assert stat_value("Transactions", page) == "15"


# ------------------------------------------------------------------ #
# The query layer, on its own                                         #
# ------------------------------------------------------------------ #

def test_stats_without_a_range_count_everything(db):
    stats = dbmod.get_expense_stats(demo_id())
    assert stats["transaction_count"] == len(spent_on_dates())


def test_stats_respect_both_bounds(db):
    day = spent_on_dates()[0]
    expected = sum(1 for d in spent_on_dates() if d == day)
    stats = dbmod.get_expense_stats(demo_id(), start=day, end=day)
    assert stats["transaction_count"] == expected


def test_stats_over_an_empty_range_are_zero_not_null(db):
    """SUM() over no rows is NULL, which the template would fail to format."""
    stats = dbmod.get_expense_stats(demo_id(), start="2020-01-01", end="2020-12-31")
    assert stats["total_spent"] == 0.0
    assert stats["transaction_count"] == 0


def test_expenses_respect_both_bounds(db):
    dates = spent_on_dates()
    cutoff = dates[len(dates) // 2]
    rows = dbmod.get_recent_expenses(demo_id(), start=cutoff)
    assert rows
    assert all(row["spent_on"] >= cutoff for row in rows)


def test_expenses_over_an_empty_range_are_empty(db):
    assert dbmod.get_recent_expenses(
        demo_id(), start="2020-01-01", end="2020-12-31") == []


def test_expenses_keep_their_limit_under_a_range(db):
    user_id = dbmod.create_user("Manny Rows", "manny@example.com", OTHER_PASSWORD)
    for i in range(15):
        add_expense(user_id, "Food", 10.00 + i, "Expense {}".format(i),
                    spent_on="2026-01-{:02d}".format(i + 1))
    rows = dbmod.get_recent_expenses(
        user_id, start="2026-01-01", end="2026-01-31")
    assert len(rows) == 10
    assert rows[0]["spent_on"] == "2026-01-15"


def test_category_totals_respect_both_bounds(db):
    day = spent_on_dates()[0]
    scoped = dbmod.get_category_totals(demo_id(), start=day, end=day)
    everything = dbmod.get_category_totals(demo_id())
    assert scoped
    assert len(scoped) <= len(everything)
    assert sum(row["total"] for row in scoped) <= sum(
        row["total"] for row in everything)


def test_category_totals_over_an_empty_range_are_empty(db):
    """A category with no spend in range drops out rather than showing zero."""
    assert dbmod.get_category_totals(
        demo_id(), start="2020-01-01", end="2020-12-31") == []


def test_a_range_never_widens_past_one_user(db):
    """The date range is an extra condition, never a replacement for the user."""
    other_id = seed_other_user()
    dates = spent_on_dates()
    rows = dbmod.get_recent_expenses(
        demo_id(), start=dates[0], end=dates[-1], limit=100)
    assert rows
    assert "Bicycle for Bea" not in [row["description"] for row in rows]
    other = dbmod.get_expense_stats(other_id, start=dates[0], end=dates[-1])
    assert other["transaction_count"] == 1


# ------------------------------------------------------------------ #
# Template rules                                                      #
# ------------------------------------------------------------------ #

def template_source():
    return io.open(TEMPLATE, encoding="utf-8").read()


def test_the_filter_form_is_a_get(client):
    assert 'method="get"' in page_for(client)
    assert 'method="post"' not in page_for(client)


def test_the_filter_markup_has_no_inline_styles():
    assert "style=" not in template_source()


def test_the_filter_markup_has_no_hex_colours():
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", template_source()) == []


def test_internal_links_go_through_url_for():
    """A hardcoded /profile would survive a route rename; url_for would not."""
    assert 'action="{{ url_for(\'profile\') }}"' in template_source()
