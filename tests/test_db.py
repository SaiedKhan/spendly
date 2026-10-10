"""Data layer tests for Step 1 — Database Setup.

These import database.db only, never app. Importing app would run
init_db()/seed_db() at module import time against the real database, before
any fixture could redirect DB_PATH.

The 7 category names and the demo credentials are hardcoded here rather than
imported from database.db on purpose: importing them would make the tests
that pin spec 10 and spec 5C tautological, and unable to catch drift.
"""

import re
import sqlite3
from datetime import date, datetime

import pytest
from werkzeug.security import check_password_hash

import database.db as dbmod
from conftest import REAL_DB_PATH

SPEC_CATEGORIES = {
    "Food", "Transport", "Bills",
    "Health", "Entertainment", "Shopping", "Other",
}
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"


def counts(conn):
    return {
        table: conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
        for table in ("users", "categories", "expenses")
    }


# ------------------------------------------------------------------ #
# Safety net                                                          #
# ------------------------------------------------------------------ #

def test_tests_never_touch_the_real_database(db_path):
    assert str(db_path) != REAL_DB_PATH
    assert dbmod.DB_PATH == str(db_path)
    assert "spendly.db" not in dbmod.DB_PATH


# ------------------------------------------------------------------ #
# Connection                                                          #
# ------------------------------------------------------------------ #

def test_rows_are_dict_like(db):
    row = db.execute("SELECT name, email FROM users").fetchone()
    assert row["name"] == "Demo User"
    assert row["email"] == DEMO_EMAIL
    assert "email" in row.keys()


def test_foreign_keys_pragma_enabled(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


# ------------------------------------------------------------------ #
# Schema                                                             #
# ------------------------------------------------------------------ #

def test_init_db_creates_all_three_tables(empty_conn):
    tables = {
        row["name"]
        for row in empty_conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert {"users", "categories", "expenses"} <= tables


def test_init_db_creates_the_user_date_index(empty_conn):
    indexes = {
        row["name"]
        for row in empty_conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )
    }
    assert "idx_expenses_user_date" in indexes


def test_init_db_is_idempotent(db):
    before = counts(db)
    dbmod.init_db()
    dbmod.init_db()
    assert counts(db) == before


# ------------------------------------------------------------------ #
# Idempotency                                                         #
# ------------------------------------------------------------------ #

def test_seed_db_does_not_duplicate(db):
    for _ in range(3):
        dbmod.init_db()
        dbmod.seed_db()
    assert counts(db) == {"users": 1, "categories": 7, "expenses": 8}


def test_seed_db_skips_a_database_that_already_has_a_user(empty_conn):
    """Regression: a pre-existing account must not get a second demo user.

    Before the users-table guard, INSERT OR IGNORE keyed on email, so a
    database holding the old demo@spendly.test gained a *second* user plus
    its own 8 expenses.
    """
    with empty_conn:
        empty_conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Legacy User", "legacy@spendly.test", "x"),
        )

    dbmod.seed_db()

    assert counts(empty_conn)["users"] == 1
    assert counts(empty_conn)["expenses"] == 0
    assert empty_conn.execute("SELECT email FROM users").fetchone()["email"] == (
        "legacy@spendly.test"
    )


def test_seed_db_tops_up_a_missing_category(db):
    """Categories are seeded outside the guard, so a new one still arrives."""
    with db:
        db.execute(
            """DELETE FROM expenses WHERE category_id =
                   (SELECT id FROM categories WHERE name = 'Other')"""
        )
        db.execute("DELETE FROM categories WHERE name = 'Other'")
    assert counts(db)["categories"] == 6

    dbmod.seed_db()

    names = {row["name"] for row in db.execute("SELECT name FROM categories")}
    assert "Other" in names


# ------------------------------------------------------------------ #
# Constraints                                                         #
# ------------------------------------------------------------------ #
# sqlite3.IntegrityError covers UNIQUE, FOREIGN KEY and CHECK alike, so every
# one of these needs match= or a CHECK failure would satisfy an FK test.

def test_duplicate_email_rejected(db):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        db.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Impostor", DEMO_EMAIL, "x"),
        )


def test_duplicate_category_rejected(db):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        db.execute("INSERT INTO categories (name) VALUES (?)", ("Food",))


def test_expense_requires_valid_user(db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(
            """INSERT INTO expenses (user_id, category_id, amount, spent_on)
               VALUES (?, ?, ?, ?)""",
            (9999, 1, 10.0, date.today().isoformat()),
        )


def test_expense_requires_valid_category(db):
    user_id = db.execute("SELECT id FROM users").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(
            """INSERT INTO expenses (user_id, category_id, amount, spent_on)
               VALUES (?, ?, ?, ?)""",
            (user_id, 9999, 10.0, date.today().isoformat()),
        )


@pytest.mark.parametrize("amount", [0, -0.01, -5])
def test_expense_amount_must_be_positive(db, amount):
    user_id = db.execute("SELECT id FROM users").fetchone()["id"]
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute(
            """INSERT INTO expenses (user_id, category_id, amount, spent_on)
               VALUES (?, ?, ?, ?)""",
            (user_id, 1, amount, date.today().isoformat()),
        )


def test_deleting_a_user_cascades_to_their_expenses(db):
    """Proves PRAGMA foreign_keys does real work, not just reads back 1."""
    assert counts(db)["expenses"] == 8
    with db:
        db.execute("DELETE FROM users")
    assert counts(db)["expenses"] == 0


def test_category_in_use_cannot_be_deleted(db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM categories WHERE name = 'Food'")


# ------------------------------------------------------------------ #
# Seed data matches the spec                                          #
# ------------------------------------------------------------------ #

def test_categories_match_spec(db):
    seeded = {row["name"] for row in db.execute("SELECT name FROM categories")}
    assert seeded == SPEC_CATEGORIES


def test_eight_sample_expenses(db):
    assert counts(db)["expenses"] == 8


def test_every_category_has_an_expense(db):
    used = {
        row["name"]
        for row in db.execute(
            """SELECT c.name FROM expenses e
               JOIN categories c ON c.id = e.category_id"""
        )
    }
    assert SPEC_CATEGORIES - used == set()


def test_expenses_belong_to_the_demo_user(db):
    user_id = db.execute("SELECT id FROM users").fetchone()["id"]
    owners = {row["user_id"] for row in db.execute("SELECT user_id FROM expenses")}
    assert owners == {user_id}


def test_amounts_are_positive_floats(db):
    for row in db.execute("SELECT amount FROM expenses"):
        assert isinstance(row["amount"], float)
        assert row["amount"] > 0


# ------------------------------------------------------------------ #
# Dates                                                               #
# ------------------------------------------------------------------ #

def test_expense_dates_use_iso_format(db):
    for row in db.execute("SELECT spent_on FROM expenses"):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["spent_on"])
        datetime.strptime(row["spent_on"], "%Y-%m-%d")


def test_expense_dates_fall_in_the_current_month(db):
    prefix = date.today().strftime("%Y-%m")
    for row in db.execute("SELECT spent_on FROM expenses"):
        assert row["spent_on"].startswith(prefix)


def test_expense_dates_are_never_in_the_future(db):
    today = date.today()
    for row in db.execute("SELECT spent_on FROM expenses"):
        assert datetime.strptime(row["spent_on"], "%Y-%m-%d").date() <= today


def test_spread_dates_stays_inside_the_month():
    today = date.today()
    dates = dbmod._spread_dates(8)
    assert len(dates) == 8
    assert dates == sorted(dates)
    for value in dates:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
        assert (parsed.year, parsed.month) == (today.year, today.month)
        assert parsed <= today


# ------------------------------------------------------------------ #
# Password hashing                                                    #
# ------------------------------------------------------------------ #

def test_demo_password_is_hashed_and_verifies(db):
    stored = db.execute(
        "SELECT password_hash FROM users WHERE email = ?", (DEMO_EMAIL,)
    ).fetchone()["password_hash"]
    assert stored != DEMO_PASSWORD
    assert check_password_hash(stored, DEMO_PASSWORD)
    assert not check_password_hash(stored, "wrong-password")


def test_demo_password_is_not_the_old_one(db):
    """The credentials moved to the spec's values; pin that they moved."""
    stored = db.execute(
        "SELECT password_hash FROM users WHERE email = ?", (DEMO_EMAIL,)
    ).fetchone()["password_hash"]
    assert not check_password_hash(stored, "password123")
