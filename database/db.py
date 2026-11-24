"""SQLite helpers for Spendly.

get_db()               — a connection with row_factory and foreign keys enabled
init_db()              — creates all tables
seed_db()              — inserts sample data for development
get_user_by_email()    — one account, or None
get_user_by_id()       — one account by id, or None
create_user()          — hashes the password and inserts an account
get_recent_expenses()  — one user's latest expenses, newest first
get_category_totals()  — one user's spend per category, largest first
get_expense_stats()    — total spent and transaction count for one user
get_categories()       — every expense category, ordered by name
create_expense()       — inserts one expense for one user

The three expense queries all take an optional inclusive `start` / `end`
date range. Leaving both out reads every expense the user has, which is
what the profile page does when no filter is applied.
"""

import os
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

# The database lives next to app.py, at the project root.
DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "spendly.db",
)


# ------------------------------------------------------------------ #
# Connection                                                          #
# ------------------------------------------------------------------ #

def get_db():
    """Return a SQLite connection whose rows behave like dicts.

    Foreign keys are off by default in SQLite, so enable them on every
    connection or ON DELETE CASCADE is silently ignored.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ------------------------------------------------------------------ #
# Schema                                                              #
# ------------------------------------------------------------------ #

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    amount      REAL NOT NULL CHECK (amount > 0),
    spent_on    TEXT NOT NULL,
    description TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)     REFERENCES users (id)      ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE RESTRICT
);

-- Most queries filter one user's expenses over a date range.
CREATE INDEX IF NOT EXISTS idx_expenses_user_date
    ON expenses (user_id, spent_on);
"""


def init_db():
    """Create every table. Safe to run on an existing database."""
    conn = get_db()
    try:
        with conn:
            conn.executescript(SCHEMA)
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Sample data                                                         #
# ------------------------------------------------------------------ #

DEFAULT_CATEGORIES = [
    "Food", "Transport", "Bills",
    "Health", "Entertainment", "Shopping", "Other",
]

# (category, amount, description) — every category appears at least once.
# Dates are generated per run, so the demo data never drifts out of the
# current month.
SAMPLE_EXPENSES = [
    ("Food",          12.50, "Lunch at the cafe"),
    ("Food",          78.90, "Weekly groceries"),
    ("Transport",     45.00, "Monthly metro pass"),
    ("Bills",         62.30, "Electricity bill"),
    ("Health",        30.00, "Pharmacy"),
    ("Entertainment", 15.99, "Streaming subscription"),
    ("Shopping",     120.00, "New running shoes"),
    ("Other",         25.00, "Gift for a friend"),
]


def _spread_dates(count):
    """`count` ISO dates spread across the current month, oldest first.

    Anchored to today so nothing is dated in the future; early in the month
    the dates bunch up rather than overshoot into next month.
    """
    today = date.today()
    if count == 1 or today.day == 1:
        return [today.isoformat()] * count
    return [
        today.replace(day=1 + round(i * (today.day - 1) / (count - 1))).isoformat()
        for i in range(count)
    ]


def seed_db():
    """Insert the default categories, a demo user and a few expenses.

    Categories are topped up on every run, so a newly added one reaches a
    database that already exists. The demo user and its expenses are only
    seeded into a database with no users at all, so repeat runs neither
    duplicate rows nor resurrect records someone deleted.
    """
    conn = get_db()
    try:
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO categories (name) VALUES (?)",
                [(name,) for name in DEFAULT_CATEGORIES],
            )

            # Any existing account means this database is not fresh.
            if conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]:
                return

            # Plain INSERT, not INSERT OR IGNORE: the guard above already
            # proved the table is empty, and lastrowid goes stale on a row
            # that was ignored, which would misattribute every expense below.
            user_id = conn.execute(
                """INSERT INTO users (name, email, password_hash)
                   VALUES (?, ?, ?)""",
                ("Demo User", "demo@spendly.com",
                 generate_password_hash("demo123")),
            ).lastrowid

            categories = {
                row["name"]: row["id"]
                for row in conn.execute("SELECT id, name FROM categories")
            }
            dates = _spread_dates(len(SAMPLE_EXPENSES))
            conn.executemany(
                """INSERT INTO expenses
                       (user_id, category_id, amount, spent_on, description)
                   VALUES (?, ?, ?, ?, ?)""",
                [
                    (user_id, categories[category], amount, spent_on, description)
                    for (category, amount, description), spent_on
                    in zip(SAMPLE_EXPENSES, dates)
                ],
            )
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Queries                                                             #
# ------------------------------------------------------------------ #

def _normalise_email(email):
    """Trim and lowercase, so one address has exactly one stored form.

    SQLite's UNIQUE is case-sensitive, so without this
    Demo@Spendly.com and demo@spendly.com would both register.
    """
    return (email or "").strip().lower()


def get_user_by_email(email):
    """Return the account with this email as a Row, or None."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (_normalise_email(email),),
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return the account with this id as a Row, or None.

    Selects explicit columns rather than *: the only caller hands this
    row straight to a template, and password_hash has no business in a
    template context.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert an account with a hashed password and return its id.

    The plaintext password never leaves this function. A duplicate email
    raises sqlite3.IntegrityError for the caller to present; created_at
    is left to its column default.
    """
    conn = get_db()
    try:
        with conn:
            return conn.execute(
                """INSERT INTO users (name, email, password_hash)
                   VALUES (?, ?, ?)""",
                (name.strip(), _normalise_email(email),
                 generate_password_hash(password)),
            ).lastrowid
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Expense queries                                                     #
# ------------------------------------------------------------------ #

def _date_range_sql(start, end):
    """Return an extra WHERE fragment for an optional date range, and its
    parameters.

    Both bounds are optional and inclusive; omitting one leaves that side
    open-ended. The fragment is assembled only from fixed literals holding
    `?` placeholders — the dates themselves travel in the returned tuple
    and never reach the SQL text, so a bound is a value and can never be
    syntax.

    Comparing spent_on with >= and <= works because it is stored as ISO
    "YYYY-MM-DD" TEXT, and ISO dates sort lexicographically: the string
    order and the date order are the same order.

    Every caller qualifies its expenses table as `e`, so the fragment can
    name `e.spent_on` and drop straight into any of them.
    """
    sql, params = "", []
    if start:
        sql += " AND e.spent_on >= ?"
        params.append(start)
    if end:
        sql += " AND e.spent_on <= ?"
        params.append(end)
    return sql, tuple(params)


def get_recent_expenses(user_id, limit=10, start=None, end=None):
    """Return one user's latest expenses as Rows, newest first.

    The column names are profile.html's contract: spent_on, description,
    category, amount. Ties on spent_on break by id so the order is stable
    under the LIMIT — _spread_dates() gives every expense the same date on
    the first of a month. description is nullable, and COALESCE stops a
    missing one rendering as the literal string "None".

    `limit` caps the rows returned, so a filtered range holding more than
    `limit` expenses still shows only the newest ones. The count on the
    profile page comes from get_expense_stats(), which does not cap.
    """
    date_sql, date_params = _date_range_sql(start, end)
    conn = get_db()
    try:
        return conn.execute(
            """SELECT e.spent_on,
                      COALESCE(e.description, '') AS description,
                      c.name                      AS category,
                      e.amount
                 FROM expenses e
                 JOIN categories c ON c.id = e.category_id
                WHERE e.user_id = ?""" + date_sql + """
                ORDER BY e.spent_on DESC, e.id DESC
                LIMIT ?""",
            (user_id, *date_params, limit),
        ).fetchall()
    finally:
        conn.close()


def get_category_totals(user_id, start=None, end=None):
    """Return one user's spend per category as Rows, largest first.

    Only categories the user has actually spent in appear; an unused one
    would render as a zero-length bar and read as a bug. Ties break on
    name so the bar order never shuffles between requests.

    Under a date range this means a category the user has spent in before,
    but not inside the range, drops out of the breakdown entirely rather
    than appearing at zero.
    """
    date_sql, date_params = _date_range_sql(start, end)
    conn = get_db()
    try:
        return conn.execute(
            """SELECT c.name        AS category,
                      SUM(e.amount) AS total
                 FROM expenses e
                 JOIN categories c ON c.id = e.category_id
                WHERE e.user_id = ?""" + date_sql + """
                GROUP BY c.id
                ORDER BY total DESC, c.name""",
            (user_id, *date_params),
        ).fetchall()
    finally:
        conn.close()


def get_expense_stats(user_id, start=None, end=None):
    """Return one user's total spent and transaction count as a Row.

    COALESCE is what keeps a user with no expenses off an error page:
    SUM() over no rows is NULL, and the template formats total_spent with
    '%.2f'. COUNT is already 0, and a bare aggregate always returns
    exactly one row, so this never returns None. An empty date range goes
    down the same path and reports 0.0 and 0 rather than raising.

    The count is every expense in the range, not the handful
    get_recent_expenses() shows, so the two deliberately disagree once a
    range passes the display limit.

    The table is aliased `e` only so _date_range_sql()'s fragment fits
    here unchanged, the same way it fits the other two queries.
    """
    date_sql, date_params = _date_range_sql(start, end)
    conn = get_db()
    try:
        return conn.execute(
            """SELECT COALESCE(SUM(e.amount), 0.0) AS total_spent,
                      COUNT(*)                     AS transaction_count
                 FROM expenses e
                WHERE e.user_id = ?""" + date_sql,
            (user_id, *date_params),
        ).fetchone()
    finally:
        conn.close()


def get_categories():
    """Return every category as Rows, ordered by name.

    Two callers, one query: the add-expense form builds its <select> from
    this, and the route checks a submitted category_id against these ids.
    DEFAULT_CATEGORIES lives in this module, so a second copy of the names
    in the markup would be free to drift away from the table.

    Ordered by name rather than by id, so the dropdown reads
    alphabetically instead of in whatever order the categories were seeded.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name FROM categories ORDER BY name"
        ).fetchall()
    finally:
        conn.close()


def create_expense(user_id, category_id, amount, spent_on, description=None):
    """Insert one expense and return its id.

    Every value is the caller's to validate; the column constraints are
    the backstop, not the rule. CHECK (amount > 0) and the two foreign
    keys raise sqlite3.IntegrityError for the caller to turn into a form
    error — which is why get_db()'s PRAGMA foreign_keys = ON matters here:
    without it a category_id naming nothing would insert quietly.

    `spent_on` arrives as an ISO "YYYY-MM-DD" string, the form the rest of
    the module compares against, and description is None rather than "" when
    the user left it blank. created_at is left to its column default.
    """
    conn = get_db()
    try:
        with conn:
            return conn.execute(
                """INSERT INTO expenses
                       (user_id, category_id, amount, spent_on, description)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, category_id, amount, spent_on, description),
            ).lastrowid
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    seed_db()
    conn = get_db()
    try:
        accounts = [row["email"] for row in conn.execute("SELECT email FROM users")]
    finally:
        conn.close()
    print(f"Database ready at {DB_PATH}")
    print(f"Accounts: {', '.join(accounts) or 'none'}")
