import math
import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    create_expense,
    create_user,
    get_categories,
    get_category_totals,
    get_expense_stats,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)

# Sessions are signed with this key; without one Flask hands out a
# NullSession and every write to session raises. The default is for local
# development only and is overridden from the environment anywhere else.
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-before-deploy")


# ------------------------------------------------------------------ #
# Startup                                                             #
# ------------------------------------------------------------------ #

# The schema and demo data must exist before the first request runs.
# Both calls are safe to repeat, so this is fine on every boot.
with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Form validation                                                     #
# ------------------------------------------------------------------ #

MIN_PASSWORD_LENGTH = 8

# Used for both the pre-check and the IntegrityError below, so the two
# paths cannot drift apart.
EMAIL_TAKEN = "An account with that email already exists."

# One message for both failures. Saying "no such account" would turn the
# login form into a test for which emails are registered.
INVALID_CREDENTIALS = "Invalid email or password."

# How ?from= and ?to= arrive, and how spent_on is stored.
DATE_FORMAT = "%Y-%m-%d"

INVALID_DATE = "Please enter dates as YYYY-MM-DD."

# An empty table would read as "you spent nothing" rather than "you asked
# for nothing", so a reversed range is an error and not a result.
BACKWARDS_RANGE = "The start date must come before the end date."

# One expense, not a lifetime of them. A cap keeps a slipped decimal point
# from flattening every other category's bar to nothing on the profile page.
MAX_AMOUNT = 1_000_000.0

# Matches the maxlength the form sends, which is why the template reads this
# constant rather than writing the number down a second time.
MAX_DESCRIPTION_LENGTH = 120

INVALID_CATEGORY = "Please choose a category from the list."
INVALID_AMOUNT = "Please enter an amount as a number, like 12.50."
AMOUNT_TOO_SMALL = "The amount must be more than zero."
AMOUNT_TOO_LARGE = f"The amount must be at most {MAX_AMOUNT:,.0f}."
FUTURE_DATE = "The date cannot be in the future."
DESCRIPTION_TOO_LONG = (
    f"The description must be at most {MAX_DESCRIPTION_LENGTH} characters."
)


def _email_looks_valid(email):
    """A structural check, not a deliverability one.

    type="email" screens the browser; this screens everything that is not
    a browser. Deliberately not a regex: one @, a non-empty name before
    it, and a dotted domain is the whole rule.
    """
    if not email or any(char.isspace() for char in email):
        return False
    local, _, domain = email.partition("@")
    if not local or "@" in domain or "." not in domain:
        return False
    return all(domain.split("."))


def _parse_amount(raw):
    """Resolve a submitted amount into a rounded float. Returns (amount, error).

    float() is more permissive than it looks: it accepts "nan" and "inf"
    as readily as "12.50". Both have to be refused explicitly, because nan
    compares False against everything — written the other way round, as a
    `raw > MAX_AMOUNT` rejection, nan would fall through every guard and
    reach a column whose CHECK (amount > 0) it also satisfies vacuously.

    Rounding happens last, on a value already known to be in range, so the
    cap is tested against what the user typed rather than against a figure
    rounding produced.
    """
    try:
        amount = float(raw)
    except ValueError:
        return None, INVALID_AMOUNT
    if not math.isfinite(amount):
        return None, INVALID_AMOUNT
    if amount <= 0:
        return None, AMOUNT_TOO_SMALL
    if amount > MAX_AMOUNT:
        return None, AMOUNT_TOO_LARGE
    # REAL column, and the templates format with '%.2f'; storing more
    # precision than that would show up as a total nobody can reproduce
    # by adding up the rows.
    return round(amount, 2), None


def _parse_spent_on(raw):
    """Resolve a submitted expense date into a date. Returns (date, error).

    A parse rather than a pattern match, for the reason given in
    _parse_date_range(): strptime consults the calendar, so 2026-02-30 is
    refused where a regex shaped like \\d{4}-\\d{2}-\\d{2} would allow it.

    Future dates are refused too. seed_db() anchors its dates to today for
    the same reason: an expense you have not spent yet is not an expense,
    and under ORDER BY spent_on DESC a future row would sit above every
    real one at the top of the table for as long as it took to notice.
    """
    if not raw:
        return None, INVALID_DATE
    try:
        spent_on = datetime.strptime(raw, DATE_FORMAT).date()
    except ValueError:
        return None, INVALID_DATE
    if spent_on > date.today():
        return None, FUTURE_DATE
    return spent_on, None


# ------------------------------------------------------------------ #
# Template filters                                                    #
# ------------------------------------------------------------------ #

@app.template_filter("datefmt")
def datefmt(value, pattern="%d %b %Y"):
    """Format a stored date for display.

    Dates are TEXT in SQLite: spent_on is "YYYY-MM-DD" and created_at is
    "YYYY-MM-DD HH:MM:SS", so the first ten characters are the date in
    both cases.
    """
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime(pattern)


@app.template_filter("initials")
def initials(name):
    """One or two letters for the avatar. Never more, whatever the name."""
    parts = (name or "").split()
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:1].upper()
    return (parts[0][:1] + parts[-1][:1]).upper()


# ------------------------------------------------------------------ #
# Profile page data                                                   #
# ------------------------------------------------------------------ #

def _with_bar_widths(rows):
    """Add each category's bar length to its row, as a class suffix.

    The length is a share of the largest category rounded to the nearest
    5, matching the .cat-bar--w0 … .cat-bar--w100 rules in style.css. It
    is a class rather than an inline style because the spec forbids
    those, which is also why the number has to exist before the template
    runs — a filter could not see the whole list to find the largest.

    sqlite3.Row is immutable, so these come back as plain dicts. The
    largest total is never zero: amount is CHECK (amount > 0), so every
    category present has a positive sum.
    """
    if not rows:
        return []
    largest = max(row["total"] for row in rows)
    return [
        dict(row, width=round(row["total"] / largest * 20) * 5)
        for row in rows
    ]


# ------------------------------------------------------------------ #
# Profile date filter                                                 #
# ------------------------------------------------------------------ #

def _parse_date_range(args):
    """Resolve ?from= and ?to= into two dates. Returns (start, end, error).

    Either bound may be None, which leaves that side open-ended; both None
    is the unfiltered page. On any failure both bounds come back None, so
    the page falls back to all-time figures rather than showing a window
    nobody asked for.

    Validation is a parse rather than a pattern match: strptime consults
    the calendar, so it rejects 2026-02-30, which a regex shaped like
    \\d{4}-\\d{2}-\\d{2} would wave through. type="date" screens a browser;
    this screens everything that is not one.
    """
    bounds = []
    for field in ("from", "to"):
        raw = args.get(field, "").strip()
        if not raw:
            bounds.append(None)
            continue
        try:
            bounds.append(datetime.strptime(raw, DATE_FORMAT).date())
        except ValueError:
            return None, None, INVALID_DATE

    start, end = bounds
    # First failure wins, as in register(): one error, one message.
    if start and end and start > end:
        return None, None, BACKWARDS_RANGE
    return start, end, None


def _range_label(start, end):
    """Name the active window, for the panel that reports on it.

    Built here rather than in a filter because the shape depends on which
    bounds are present, and because the label and the queries have to come
    from one resolved range — a label assembled separately in the template
    could drift from the figures beneath it.

    The year is dropped from the start of a same-year range to keep this
    short: it lands in .panel-note, which is uppercased and nowrap.
    """
    if start is None and end is None:
        return "All time"
    if end is None:
        return "Since " + start.strftime("%d %b %Y")
    if start is None:
        return "Up to " + end.strftime("%d %b %Y")
    opening = "%d %b" if start.year == end.year else "%d %b %Y"
    return start.strftime(opening) + " – " + end.strftime("%d %b %Y")


def _preset_args(start, end):
    """The query string for one preset, as url_for keyword arguments.

    A dict rather than keyword arguments written out at the call site
    because `from` is a reserved word in both Python and Jinja, so
    url_for(..., from=x) cannot be written in either. Building the href in
    the view is what keeps it a url_for() call at all.
    """
    if start is None and end is None:
        return {}
    return {"from": start.isoformat(), "to": end.isoformat()}


def _presets(start, end, error=None):
    """The four one-click ranges, with the active one marked.

    Every range is measured from today rather than written down, so they
    stay correct tomorrow. "Last 30 days" counts back 29 days because both
    bounds are inclusive, which makes the span 30 days and not 31.

    Nothing is marked while an error stands. A rejected range falls back to
    all-time figures, but highlighting "All time" would claim the visitor
    picked it — the error message is what explains the page instead.
    """
    today = date.today()
    ranges = (
        ("Month to date", today.replace(day=1), today),
        ("Last 30 days", today - timedelta(days=29), today),
        ("This year", today.replace(month=1, day=1), today),
        ("All time", None, None),
    )
    return [
        {
            "label": label,
            "href": url_for("profile", **_preset_args(from_date, to_date)),
            "active": error is None and (from_date, to_date) == (start, end),
        }
        for label, from_date, to_date in ranges
    ]


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # HTML required/minlength are hints a client can skip, so every rule
    # is re-checked here. First failure wins: the template renders one error.
    error = None
    if not name:
        error = "Please enter your name."
    elif not _email_looks_valid(email):
        error = "Please enter a valid email address."
    elif len(password) < MIN_PASSWORD_LENGTH:
        error = f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    elif get_user_by_email(email):
        error = EMAIL_TAKEN

    if error is None:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            # Taken between the check above and this insert.
            error = EMAIL_TAKEN
        else:
            # Redirect rather than render, so a refresh cannot resubmit.
            # No session is created here — logging in is Step 3.
            return redirect(url_for("login"))

    # Hand back what they typed, never the password.
    return render_template("register.html", error=error, name=name, email=email)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    user = get_user_by_email(email)
    # Both conditions produce the same message, so an unknown email and a
    # wrong password are indistinguishable from the outside.
    if user is None or not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error=INVALID_CREDENTIALS, email=email)

    # Start from an empty session, so nothing a previous visitor left in
    # this browser survives into the new login.
    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("landing"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        # The account behind this cookie is gone — a deleted user, or a
        # session left over from another database. Clearing it stops the
        # navbar greeting someone who no longer exists and stops datefmt
        # raising on a created_at that was never read.
        session.clear()
        return redirect(url_for("login"))

    start, end, error = _parse_date_range(request.args)

    # One resolved range feeds all three queries and the label, so a stat
    # card can never disagree with the window the panel claims. The data
    # layer compares against stored ISO text, so the dates go in as ISO
    # strings.
    date_range = {
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
    }

    totals = get_category_totals(user["id"], **date_range)
    stats = get_expense_stats(user["id"], **date_range)

    return render_template(
        "profile.html",
        user=user,
        error=error,
        stats={
            "total_spent": stats["total_spent"],
            "transaction_count": stats["transaction_count"],
            # The largest category is the first row of the breakdown, so
            # the stat card can never disagree with the longest bar.
            "top_category": totals[0]["category"] if totals else None,
        },
        transactions=get_recent_expenses(user["id"], **date_range),
        categories=_with_bar_widths(totals),
        presets=_presets(start, end, error),
        range_label=_range_label(start, end),
        # An empty range is a filter result, not an empty account, and the
        # two need different wording.
        filtered=start is not None or end is not None,
        # What they typed goes back into the inputs, so a rejected range
        # can be corrected instead of retyped. Keyed start/end, not
        # from/to, because `from` cannot be read as an attribute in Jinja.
        submitted={
            "start": request.args.get("from", "").strip(),
            "end": request.args.get("to", "").strip(),
        },
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    # The same stale-cookie guard profile() uses, and it earns more here:
    # this route writes. A POST behind a cookie for a deleted account would
    # otherwise insert a row owned by nobody — exactly the orphan that
    # ON DELETE CASCADE exists to prevent.
    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    # Read once and used three ways: to build the dropdown, to check what
    # came back from it, and to rebuild it on an error re-render.
    categories = get_categories()
    today = date.today().isoformat()

    if request.method == "GET":
        return render_template(
            "add_expense.html",
            categories=categories,
            today=today,
            max_description=MAX_DESCRIPTION_LENGTH,
            # Today is the overwhelmingly common answer, so it is the one
            # already filled in.
            submitted={"category_id": "", "amount": "",
                       "spent_on": today, "description": ""},
        )

    submitted = {
        "category_id": request.form.get("category_id", "").strip(),
        "amount": request.form.get("amount", "").strip(),
        "spent_on": request.form.get("spent_on", "").strip(),
        "description": request.form.get("description", "").strip(),
    }

    # First failure wins, as in register(): one error, one message, and the
    # later rules never run on a value an earlier one already rejected.
    error = None
    amount = spent_on = category_id = None

    # The dropdown is a suggestion, not a guarantee — the id is checked
    # against the categories actually in the table. Anything else is a form
    # error here rather than an IntegrityError traceback below.
    try:
        category_id = int(submitted["category_id"])
    except ValueError:
        error = INVALID_CATEGORY
    else:
        if category_id not in {row["id"] for row in categories}:
            error = INVALID_CATEGORY

    if error is None:
        amount, error = _parse_amount(submitted["amount"])
    if error is None:
        spent_on, error = _parse_spent_on(submitted["spent_on"])
    if error is None and len(submitted["description"]) > MAX_DESCRIPTION_LENGTH:
        error = DESCRIPTION_TOO_LONG

    if error is None:
        try:
            create_expense(
                # The owner comes from the session. There is no user_id
                # field and no hidden input, so the form cannot name an
                # account to write into.
                user_id,
                category_id,
                amount,
                spent_on.isoformat(),
                # NULL, not "": get_recent_expenses() already COALESCEs a
                # missing description, and an empty string would quietly
                # turn that into dead code that still looks alive.
                submitted["description"] or None,
            )
        except sqlite3.IntegrityError:
            # A category deleted between the check above and this insert —
            # the same race register() covers for an email taken mid-flight.
            error = INVALID_CATEGORY
        else:
            # Redirect, so a refresh cannot resubmit. Deliberately bare: a
            # date filter carried over from the page they came from could
            # exclude the very row they just added, and a form that appears
            # to have done nothing is worse than a reset filter.
            return redirect(url_for("profile"))

    # Hand back all four fields, so a rejected entry is corrected rather
    # than retyped. Nothing was written on any path that reaches here.
    return render_template(
        "add_expense.html",
        categories=categories,
        today=today,
        max_description=MAX_DESCRIPTION_LENGTH,
        error=error,
        submitted=submitted,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 9"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 10"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
