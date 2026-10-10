## 1. Overview

Replace the stub in `database/db.py` with a working SQLite implementation.

This step establishes the **data layer foundation** for the Spendly application.

All future features (authentication, profile, expense tracking) depend on this being correctly implemented.

---

## 2. Depends on

Nothing — this is the first step.

---

## 3. Routes

- No new routes
- Existing placeholder routes in `app.py` remain unchanged

---

## 4. Database Schema

Categories are normalised into their own lookup table rather than repeated as
free text on every expense row, so a category name is spelled once and
renaming one does not mean rewriting every expense that uses it.

---

### A. users

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | Primary key, autoincrement |
| name | TEXT | Not null |
| email | TEXT | Unique, not null |
| password_hash | TEXT | Not null |
| created_at | TEXT | Default CURRENT_TIMESTAMP |

---

### B. categories

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | Primary key, autoincrement |
| name | TEXT | Unique, not null |

Contents are the fixed list in §10.

---

### C. expenses

| Column | Type | Constraints |
| --- | --- | --- |
| id | INTEGER | Primary key, autoincrement |
| user_id | INTEGER | Foreign key → users.id, not null, ON DELETE CASCADE |
| category_id | INTEGER | Foreign key → categories.id, not null, ON DELETE RESTRICT |
| amount | REAL | Not null, CHECK (amount > 0) |
| spent_on | TEXT | Not null (YYYY-MM-DD format) |
| description | TEXT | Nullable |
| created_at | TEXT | Default CURRENT_TIMESTAMP |

Two consequences for later steps:

- `category_id` and `spent_on` are the column names every future query and
  form must use — not `category` and `date`.
- `CHECK (amount > 0)` means the Step 7 add-expense form must reject `0` and
  negatives itself, or catch the resulting `IntegrityError`.

---

### D. Indexes

- `idx_expenses_user_date ON expenses (user_id, spent_on)` — every dashboard
  and report query filters one user across a date range.

---

## 5. Functions to Implement (`database/db.py`)

---

### A. `get_db()`

- Opens connection to `spendly.db` in the project root
- Sets:
    - `row_factory = sqlite3.Row`
    - `PRAGMA foreign_keys = ON`
- Returns the connection

---

### B. `init_db()`

- Creates all three tables using `CREATE TABLE IF NOT EXISTS`, plus the §4D index
- Safe to call multiple times
- Ensures schema is ready before app usage

---

### C. `seed_db()`

- Inserts the §10 categories with `INSERT OR IGNORE` on every run, *outside*
  the guard below, so a newly added category still reaches a database that
  already exists
- Checks if `users` table already contains data
    - If yes → return early (no duplication)
    - Guarding on the table, not on one email, means a database holding an
      older demo account never gains a second one. It also means a user who
      deletes all their own expenses does not get the samples re-inserted on
      the next restart.
- Inserts one demo user:
    - name: Demo User
    - email: demo@spendly.com
    - password: demo123 (hashed using `werkzeug`)
- Inserts **8 sample expenses**:
    - All linked to demo user
    - Cover multiple categories
    - At least one expense per category
    - Dates are generated for the month in which seeding runs, so the demo
      data is always "this month" and is never dated in the future

---

## 6. Changes to `app.py`

- Import:
    - `get_db`
    - `init_db`
    - `seed_db`
- Call `init_db()` and `seed_db()` inside `app.app_context()` on startup
- Ensure DB is ready before routes are used

---

## 7. Files to Change

- `database/db.py` → implement all functions
- `app.py` → add imports and startup calls
- `.gitignore` → ignore `.pytest_cache/`

---

## 8. Files to Create

- `conftest.py` → pytest fixtures that point the data layer at a throwaway
  database. At the project root so `import database.db` resolves under both
  `pytest` and `python -m pytest`
- `tests/test_db.py` → data-layer test suite

A deliberate deviation from the original "None": §12 and §13 define behaviour
(idempotency, UNIQUE, foreign keys) that is only credibly verifiable by
automated tests, and `pytest` / `pytest-flask` are already pinned in
`requirements.txt`, so this adds no dependency.

---

## 9. Dependencies

- No new pip packages
- Use:
    - `sqlite3` (standard library)
    - `werkzeug.security` (already installed)

---

## 10. Categories (Fixed List)

Use exactly these values:

- Food
- Transport
- Bills
- Health
- Entertainment
- Shopping
- Other

These are the only values. They live in `DEFAULT_CATEGORIES` in
`database/db.py` and are stored as rows in the `categories` table; expenses
reference them by `category_id`.

---

## 11. Rules for Implementation

- No ORMs (no SQLAlchemy)
- Use **parameterized queries only**
- Never use string formatting in SQL
- Enable `PRAGMA foreign_keys = ON` on every connection
- Store `amount` as REAL (float), not INTEGER
- Hash passwords using:
    
    ```python
    from werkzeug.security import generate_password_hash
    ```
    
- `seed_db()` must prevent duplicate inserts
- Dates must follow **YYYY-MM-DD format consistently**

---

## 12. Expected Behavior

- `get_db()` returns a working connection with:
    - dictionary-like row access
    - foreign key enforcement enabled
- `init_db()`:
    - creates tables safely
    - does not fail on repeated runs
- `seed_db()`:
    - inserts demo data only once
    - does not duplicate records on multiple runs
- Database enforces:
    - unique email constraint
    - valid foreign key relationships

---

## 13. Error Handling Expectations

- Inserting duplicate email → should fail (UNIQUE constraint)
- Inserting expense with invalid `user_id` → should fail (foreign key constraint)
- Invalid queries → should raise clear errors for debugging

---

## 14. Definition of Done

- [x]  Database file is created on app startup
- [x]  All three tables exist with correct schema and constraints
- [x]  Demo user exists with hashed password
- [x]  8 sample expenses exist across categories
- [x]  No duplicate seed data on repeated runs
- [x]  App starts without errors
- [x]  Foreign key enforcement works
- [x]  All queries use parameterized SQL

Verified by `tests/test_db.py` (29 tests) plus a manual app-startup and
route check.

---

## 15. Resetting your local database

`spendly.db` is gitignored, generated data — there are no migrations.

If you had a database before this step was finished, it still holds the old
demo account (`demo@spendly.test`) and the retired `Housing` / `Utilities`
categories: the seed guard will not touch a database that already has a user,
and a category that has expenses cannot be deleted. Delete the file and let
the app rebuild it:

```bash
rm spendly.db
python database/db.py      # prints the path and which accounts exist
```