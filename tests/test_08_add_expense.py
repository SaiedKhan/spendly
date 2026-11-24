"""Route tests for Step 08 -- add expense (GET/POST /expenses/add).

Written from the spec's stated behaviour only. The spec does not fix error
wording, so rejection cases assert on behaviour instead of text: the response
is a 200 re-render, exactly one error container is on the page, no row was
written, and the submitted values are still in the form.

The app is reached only through the `client` fixture; `app` is never imported
at module scope.
"""

import html
import re
from datetime import date, timedelta
from urllib.parse import urlparse

import pytest

import database.db as dbmod

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"

OTHER_NAME = "Bea Other"
OTHER_EMAIL = "bea@example.com"
OTHER_PASSWORD = "secret123"

SEEDED_CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]
SEEDED_COUNT = 8
SEEDED_TOTAL = 389.69

ADD_PATH = "/expenses/add"
DESC_CAP = 120


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def body_of(response):
    return response.get_data(as_text=True)


def today():
    return date.today()


def count_expenses():
    conn = dbmod.get_db()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM expenses").fetchone()["n"]
    finally:
        conn.close()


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


def newest_expense():
    """The most recently inserted expense row (highest id)."""
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT * FROM expenses ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()


def total_for(user_id):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS t FROM expenses WHERE user_id = ?",
            (user_id,),
        ).fetchone()["t"]
    finally:
        conn.close()


def count_for(user_id):
    conn = dbmod.get_db()
    try:
        return conn.execute(
            "SELECT COUNT(*) AS n FROM expenses WHERE user_id = ?", (user_id,)
        ).fetchone()["n"]
    finally:
        conn.close()


def form(category="Food", amount="10.00", spent_on=None, description="Lunch"):
    """A valid form payload; override any field to break it."""
    return {
        "category_id": str(category_id_for(category)) if category else "",
        "amount": amount,
        "spent_on": spent_on if spent_on is not None else today().isoformat(),
        "description": description,
    }


def error_count(markup):
    """Number of elements carrying the .auth-error class."""
    return len(re.findall(r'class="[^"]*\bauth-error\b[^"]*"', markup))


def tag_for(markup, tag, name):
    """The opening <tag ... name="name" ...> string, or None."""
    for match in re.finditer(r"<%s\b[^>]*>" % tag, markup):
        if re.search(r'\bname="%s"' % re.escape(name), match.group(0)):
            return match.group(0)
    return None


def attr_of(tag_markup, attr):
    match = re.search(r'\b%s="([^"]*)"' % attr, tag_markup)
    return html.unescape(match.group(1)) if match else None


def selected_category_ids(markup):
    ids = []
    for match in re.finditer(r"<option\b[^>]*>", markup):
        opt = match.group(0)
        if re.search(r"\bselected\b", opt):
            ids.append(attr_of(opt, "value"))
    return ids


def assert_rejected(client, data, check_category=True):
    """Post `data` and assert the behaviour the spec pins down for any error."""
    login(client)
    before = count_expenses()
    resp = client.post(ADD_PATH, data=data)
    markup = body_of(resp)
    assert resp.status_code == 200, "a rejection must re-render, not redirect"
    assert error_count(markup) == 1, (
        "expected exactly one error container, got %d" % error_count(markup)
    )
    assert count_expenses() == before, "a rejected submission must not write a row"

    amount_tag = tag_for(markup, "input", "amount")
    date_tag = tag_for(markup, "input", "spent_on")
    desc_tag = tag_for(markup, "input", "description")
    assert amount_tag is not None and date_tag is not None and desc_tag is not None
    assert attr_of(amount_tag, "value") == data["amount"], "amount not kept"
    assert attr_of(date_tag, "value") == data["spent_on"], "date not kept"
    assert attr_of(desc_tag, "value") == data["description"], "description not kept"
    if check_category:
        assert selected_category_ids(markup) == [data["category_id"]], (
            "submitted category not re-selected"
        )
    return resp


# ------------------------------------------------------------------ #
# Auth guard                                                           #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_logged_out_redirects_to_login(self, client):
        resp = client.get(ADD_PATH)
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == "/login"

    def test_post_logged_out_redirects_to_login_and_writes_nothing(self, client):
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form())
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == "/login"
        assert count_expenses() == before, "logged-out POST wrote a row"

    def test_get_stale_session_clears_session_and_redirects(self, client):
        with client.session_transaction() as sess:
            sess["user_id"] = 99999
            sess["user_name"] = "Ghost"
        resp = client.get(ADD_PATH)
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == "/login"
        with client.session_transaction() as sess:
            assert "user_id" not in sess, "stale session should be cleared"

    def test_post_stale_session_writes_nothing(self, client):
        with client.session_transaction() as sess:
            sess["user_id"] = 99999
            sess["user_name"] = "Ghost"
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form())
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == "/login"
        assert count_expenses() == before
        with client.session_transaction() as sess:
            assert "user_id" not in sess

    def test_deleted_account_behind_cookie_is_treated_as_stale(self, client):
        login(client)
        conn = dbmod.get_db()
        try:
            with conn:
                conn.execute(
                    "DELETE FROM users WHERE email = ?", (DEMO_EMAIL,)
                )
        finally:
            conn.close()
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form())
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == "/login"
        assert count_expenses() == before


# ------------------------------------------------------------------ #
# GET: the rendered form                                               #
# ------------------------------------------------------------------ #

class TestForm:
    def test_get_logged_in_returns_200(self, client):
        login(client)
        assert client.get(ADD_PATH).status_code == 200

    def test_category_dropdown_holds_all_seven_seeded_categories(self, client):
        login(client)
        markup = body_of(client.get(ADD_PATH))
        select = tag_for(markup, "select", "category_id")
        assert select is not None, "expected <select name=category_id>"
        for name in SEEDED_CATEGORIES:
            assert name in markup, "missing category %s" % name
            cid = category_id_for(name)
            assert re.search(r'<option\b[^>]*value="%d"' % cid, markup), (
                "no option for %s" % name
            )

    def test_amount_input_attributes(self, client):
        login(client)
        tag = tag_for(body_of(client.get(ADD_PATH)), "input", "amount")
        assert tag is not None
        assert attr_of(tag, "type") == "number"
        assert attr_of(tag, "step") == "0.01"
        assert attr_of(tag, "min") == "0.01"

    def test_date_input_prefilled_with_today_and_max_today(self, client):
        login(client)
        tag = tag_for(body_of(client.get(ADD_PATH)), "input", "spent_on")
        assert tag is not None
        assert attr_of(tag, "type") == "date"
        assert attr_of(tag, "value") == today().isoformat()
        assert attr_of(tag, "max") == today().isoformat()

    def test_description_input_is_text_with_maxlength(self, client):
        login(client)
        tag = tag_for(body_of(client.get(ADD_PATH)), "input", "description")
        assert tag is not None
        assert attr_of(tag, "type") == "text"
        assert attr_of(tag, "maxlength") == str(DESC_CAP)
        assert "required" not in tag, "description is optional"

    def test_no_user_id_field_in_form(self, client):
        login(client)
        markup = body_of(client.get(ADD_PATH))
        assert 'name="user_id"' not in markup

    def test_form_has_submit_button_and_cancel_link_to_profile(self, client):
        login(client)
        markup = body_of(client.get(ADD_PATH))
        assert re.search(r'<button\b[^>]*type="submit"|<input\b[^>]*type="submit"', markup)
        assert re.search(r'<a\b[^>]*href="/profile"', markup), "no cancel link"

    def test_get_renders_no_error(self, client):
        login(client)
        assert error_count(body_of(client.get(ADD_PATH))) == 0

    def test_profile_page_links_to_add_form(self, client):
        login(client)
        markup = body_of(client.get("/profile"))
        assert re.search(r'<a\b[^>]*href="%s"' % re.escape(ADD_PATH), markup)
        assert "Add expense" in markup


# ------------------------------------------------------------------ #
# Happy path                                                           #
# ------------------------------------------------------------------ #

class TestHappyPath:
    def test_valid_post_redirects_to_plain_profile(self, client):
        login(client)
        resp = client.post(ADD_PATH, data=form())
        assert resp.status_code == 302
        parsed = urlparse(resp.headers["Location"])
        assert parsed.path == "/profile"
        assert parsed.query == "", "filter params must not be carried through"

    def test_valid_post_writes_exactly_one_row_with_given_values(self, client):
        login(client)
        uid = user_id_for(DEMO_EMAIL)
        before = count_expenses()
        client.post(
            ADD_PATH,
            data=form(category="Transport", amount="42.50",
                      spent_on="2025-03-14", description="Train ticket"),
        )
        assert count_expenses() == before + 1
        row = newest_expense()
        assert row["user_id"] == uid
        assert row["category_id"] == category_id_for("Transport")
        assert row["amount"] == pytest.approx(42.50)
        assert row["spent_on"] == "2025-03-14"
        assert row["description"] == "Train ticket"

    def test_date_with_no_lower_bound_is_accepted(self, client):
        login(client)
        before = count_expenses()
        client.post(ADD_PATH, data=form(spent_on="1999-01-01"))
        assert count_expenses() == before + 1
        assert newest_expense()["spent_on"] == "1999-01-01"

    def test_today_is_accepted_as_upper_bound(self, client):
        login(client)
        before = count_expenses()
        client.post(ADD_PATH, data=form(spent_on=today().isoformat()))
        assert count_expenses() == before + 1

    def test_profile_total_rises_by_exactly_the_amount(self, client):
        login(client)
        uid = user_id_for(DEMO_EMAIL)
        assert total_for(uid) == pytest.approx(SEEDED_TOTAL)
        client.post(ADD_PATH, data=form(amount="10.01"))
        assert total_for(uid) == pytest.approx(SEEDED_TOTAL + 10.01)
        assert count_for(uid) == SEEDED_COUNT + 1
        markup = body_of(client.get("/profile"))
        assert "%.2f" % (SEEDED_TOTAL + 10.01) in markup, "new total not shown"
        assert "%.2f" % SEEDED_TOTAL not in markup, "old total still shown"

    def test_new_row_is_visible_on_redirected_profile(self, client):
        login(client)
        resp = client.post(
            ADD_PATH, data=form(description="Unique-marker-xyz"), follow_redirects=True
        )
        assert resp.status_code == 200
        assert "Unique-marker-xyz" in body_of(resp)

    def test_new_row_appears_before_older_rows(self, client):
        login(client)
        client.post(ADD_PATH, data=form(description="Unique-marker-top"))
        markup = body_of(client.get("/profile"))
        pos = markup.find("Unique-marker-top")
        assert pos != -1
        # Every seeded description must come after the newest (today) row
        # unless it shares today's date; just check it is in the first rows.
        assert markup.count("<tr") >= 1
        first_row_start = markup.find("<tbody")
        assert first_row_start != -1
        assert pos - first_row_start < 1500, "new row is not at the top of the table"

    def test_refreshing_profile_after_redirect_does_not_add_a_row(self, client):
        login(client)
        before = count_expenses()
        client.post(ADD_PATH, data=form(), follow_redirects=True)
        after_first = count_expenses()
        client.get("/profile")
        client.get("/profile")
        assert after_first == before + 1
        assert count_expenses() == after_first

    def test_month_to_date_filter_includes_new_row(self, client):
        login(client)
        t = today()
        client.post(ADD_PATH, data=form(description="Unique-marker-mtd", spent_on=t.isoformat()))
        resp = client.get(
            "/profile",
            query_string={"from": t.replace(day=1).isoformat(), "to": t.isoformat()},
        )
        assert resp.status_code == 200
        assert "Unique-marker-mtd" in body_of(resp)

    def test_owner_comes_from_session_not_form(self, client):
        login(client)
        demo_id = user_id_for(DEMO_EMAIL)
        other_id = dbmod.create_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
        other_id = user_id_for(OTHER_EMAIL)
        data = form()
        data["user_id"] = str(other_id)
        client.post(ADD_PATH, data=data)
        assert newest_expense()["user_id"] == demo_id
        assert count_for(other_id) == 0


# ------------------------------------------------------------------ #
# Amount validation                                                    #
# ------------------------------------------------------------------ #

class TestAmountValidation:
    @pytest.mark.parametrize(
        "amount",
        ["0", "0.00", "-5", "-0.01", "abc", "", "1,000", "nan", "NaN", "inf",
         "-inf", "Infinity", "1e15", "1e308", "99999999999999999"],
    )
    def test_bad_amount_is_rejected_with_one_error_and_no_row(self, client, amount):
        assert_rejected(client, form(amount=amount))

    def test_missing_amount_field_is_rejected_and_writes_nothing(self, client):
        login(client)
        data = form()
        del data["amount"]
        before = count_expenses()
        resp = client.post(ADD_PATH, data=data)
        assert resp.status_code == 200
        assert error_count(body_of(resp)) == 1
        assert count_expenses() == before

    @pytest.mark.parametrize(
        "amount, expected",
        [("12.345", (12.34, 12.35)), ("0.01", (0.01,)), ("7", (7.0,)),
         ("19.999", (20.0,)), ("5.1", (5.1,))],
    )
    def test_amount_is_rounded_to_two_places(self, client, amount, expected):
        login(client)
        client.post(ADD_PATH, data=form(amount=amount))
        stored = newest_expense()["amount"]
        assert any(stored == pytest.approx(e, abs=1e-9) for e in expected), (
            "stored %r not in %r" % (stored, expected)
        )
        assert round(stored, 2) == pytest.approx(stored, abs=1e-9), "not 2dp"

    def test_rounded_amount_agrees_between_table_and_stat_card(self, client):
        login(client)
        client.post(ADD_PATH, data=form(amount="12.345", description="Round-marker"))
        stored = newest_expense()["amount"]
        markup = body_of(client.get("/profile"))
        assert "%.2f" % stored in markup
        assert "%.2f" % (SEEDED_TOTAL + stored) in markup


# ------------------------------------------------------------------ #
# Date validation                                                      #
# ------------------------------------------------------------------ #

class TestDateValidation:
    @pytest.mark.parametrize(
        "value",
        ["2026-02-30", "2025-02-29", "2025-13-01", "not-a-date", "", "14/03/2025",
         "2025-3-4x", "20250314"],
    )
    def test_bad_date_is_rejected_with_one_error_and_no_row(self, client, value):
        assert_rejected(client, form(spent_on=value))

    def test_tomorrow_is_rejected(self, client):
        assert_rejected(client, form(spent_on=(today() + timedelta(days=1)).isoformat()))

    def test_far_future_is_rejected(self, client):
        assert_rejected(client, form(spent_on=(today() + timedelta(days=3650)).isoformat()))

    def test_missing_date_field_is_rejected_and_writes_nothing(self, client):
        login(client)
        data = form()
        del data["spent_on"]
        before = count_expenses()
        resp = client.post(ADD_PATH, data=data)
        assert resp.status_code == 200
        assert error_count(body_of(resp)) == 1
        assert count_expenses() == before


# ------------------------------------------------------------------ #
# Category validation                                                  #
# ------------------------------------------------------------------ #

class TestCategoryValidation:
    @pytest.mark.parametrize("value", ["abc", "", "9999", "0", "-1", "1.5", "1; DROP"])
    def test_bad_category_is_rejected_with_one_error_and_no_row(self, client, value):
        data = form()
        data["category_id"] = value
        assert_rejected(client, data, check_category=False)

    def test_missing_category_field_is_rejected_and_writes_nothing(self, client):
        login(client)
        data = form()
        del data["category_id"]
        before = count_expenses()
        resp = client.post(ADD_PATH, data=data)
        assert resp.status_code == 200
        assert error_count(body_of(resp)) == 1
        assert count_expenses() == before

    @pytest.mark.parametrize("name", SEEDED_CATEGORIES)
    def test_every_seeded_category_is_accepted(self, client, name):
        login(client)
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form(category=name))
        assert resp.status_code == 302
        assert count_expenses() == before + 1
        assert newest_expense()["category_id"] == category_id_for(name)


# ------------------------------------------------------------------ #
# Description handling                                                 #
# ------------------------------------------------------------------ #

class TestDescription:
    @pytest.mark.parametrize("blank", ["", "   ", "\t "])
    def test_blank_description_is_accepted_and_stored_as_null(self, client, blank):
        login(client)
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form(description=blank))
        assert resp.status_code == 302
        assert count_expenses() == before + 1
        assert newest_expense()["description"] is None, "blank must be NULL, not ''"

    def test_missing_description_field_is_accepted_as_null(self, client):
        login(client)
        data = form()
        del data["description"]
        before = count_expenses()
        resp = client.post(ADD_PATH, data=data)
        assert resp.status_code == 302
        assert count_expenses() == before + 1
        assert newest_expense()["description"] is None

    def test_profile_never_shows_literal_none_for_blank_description(self, client):
        login(client)
        client.post(ADD_PATH, data=form(description=""))
        markup = body_of(client.get("/profile"))
        assert "None" not in markup

    def test_description_is_trimmed(self, client):
        login(client)
        client.post(ADD_PATH, data=form(description="   Coffee   "))
        assert newest_expense()["description"] == "Coffee"

    def test_description_at_cap_is_accepted_in_full(self, client):
        login(client)
        text = "a" * DESC_CAP
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form(description=text))
        assert resp.status_code == 302
        assert count_expenses() == before + 1
        assert newest_expense()["description"] == text

    def test_description_over_cap_is_rejected_with_one_error_and_no_row(self, client):
        assert_rejected(client, form(description="a" * (DESC_CAP + 1)))

    def test_description_far_over_cap_is_rejected(self, client):
        assert_rejected(client, form(description="b" * 5000))

    def test_sql_fragment_in_description_is_stored_as_literal_text(self, client):
        login(client)
        evil = "x'); DROP TABLE expenses; --"
        before = count_expenses()
        resp = client.post(ADD_PATH, data=form(description=evil))
        assert resp.status_code == 302
        assert count_expenses() == before + 1, "table damaged or extra rows written"
        assert newest_expense()["description"] == evil
        page = html.unescape(body_of(client.get("/profile")))
        assert evil in page, "fragment should display as literal text"

    def test_html_in_description_is_escaped_on_profile(self, client):
        login(client)
        client.post(ADD_PATH, data=form(description="<b>bold</b>"))
        markup = body_of(client.get("/profile"))
        assert "<b>bold</b>" not in markup, "description rendered unescaped"


# ------------------------------------------------------------------ #
# Error-path details                                                   #
# ------------------------------------------------------------------ #

class TestFirstFailureWins:
    def test_multiple_bad_fields_still_render_exactly_one_error(self, client):
        data = form(amount="abc", spent_on="2026-02-30", description="a" * 500)
        data["category_id"] = "9999"
        assert_rejected(client, data, check_category=False)

    def test_rejection_keeps_valid_fields_so_entry_can_be_corrected(self, client):
        data = form(category="Health", amount="0", spent_on="2025-06-01",
                    description="Pharmacy run")
        assert_rejected(client, data)

    def test_rejection_after_valid_row_leaves_only_that_row(self, client):
        login(client)
        before = count_expenses()
        client.post(ADD_PATH, data=form(description="good-row"))
        client.post(ADD_PATH, data=form(amount="-1", description="bad-row"))
        assert count_expenses() == before + 1


# ------------------------------------------------------------------ #
# Account isolation                                                    #
# ------------------------------------------------------------------ #

class TestIsolation:
    def test_second_users_expense_is_invisible_to_demo(self, client):
        dbmod.create_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
        other_id = user_id_for(OTHER_EMAIL)
        demo_id = user_id_for(DEMO_EMAIL)

        login(client, OTHER_EMAIL, OTHER_PASSWORD)
        resp = client.post(
            ADD_PATH, data=form(amount="77.77", description="Bea-private-marker")
        )
        assert resp.status_code == 302
        assert count_for(other_id) == 1
        assert newest_expense()["user_id"] == other_id

        client.get("/logout")
        login(client)
        markup = body_of(client.get("/profile"))
        assert "Bea-private-marker" not in markup
        assert "77.77" not in markup
        assert count_for(demo_id) == SEEDED_COUNT
        assert total_for(demo_id) == pytest.approx(SEEDED_TOTAL)
        assert "%.2f" % SEEDED_TOTAL in markup

    def test_second_user_sees_own_expense_on_profile(self, client):
        dbmod.create_user(OTHER_NAME, OTHER_EMAIL, OTHER_PASSWORD)
        login(client, OTHER_EMAIL, OTHER_PASSWORD)
        client.post(ADD_PATH, data=form(amount="5.00", description="Bea-own-marker"))
        assert "Bea-own-marker" in body_of(client.get("/profile"))
