# CLAUDE.md

Spendly is a Flask + SQLite expense tracker built one step at a time. Every step
has a spec in `.claude/specs/` and lands on its own `feature/*` branch, merged to
`main` by PR.

## Commands

| Task | Command |
|---|---|
| Run the app | `python app.py` — serves on http://127.0.0.1:5001 (`debug=True`) |
| Run tests | `pytest` (from the project root, so root `conftest.py` is picked up) |
| Create / seed the database | `python -m database.db` — prints the path and accounts |

Seeded demo account: `demo@spendly.com` / `demo123`.

## Layout

```
app.py                  all routes; no blueprints
database/db.py          the entire data layer — connection, schema, seed, queries
templates/              base.html + one template per page
static/css/style.css    all shared styling; :root holds every design token
static/css/landing.css  landing-page-only styling
conftest.py             at the ROOT, not in tests/ — see its docstring for why
tests/                  test_db.py, test_register.py, test_login.py,
                        test_profile.py, test_date_filter.py,
                        test_add_expense.py
.claude/specs/          one spec per roadmap step
spendly.db              gitignored; recreated on boot
```

`app.py` calls `init_db()` and `seed_db()` at import time, inside
`app.app_context()`. Both are idempotent. This is why `conftest.py` must redirect
`DB_PATH` *before* importing `app`.

## Schema

Defined as one `SCHEMA` string in `database/db.py`:

- **users** — `id`, `name`, `email` (UNIQUE), `password_hash`, `created_at`
- **categories** — `id`, `name` (UNIQUE). Seeded with Food, Transport, Bills,
  Health, Entertainment, Shopping, Other.
- **expenses** — `id`, `user_id` → users ON DELETE CASCADE, `category_id` →
  categories ON DELETE RESTRICT, `amount` REAL CHECK (> 0), `spent_on` TEXT
  (ISO date), `description`, `created_at`
- **idx_expenses_user_date** on `expenses (user_id, spent_on)` — most queries
  filter one user over a date range.

`get_db()` sets `row_factory = sqlite3.Row` and runs `PRAGMA foreign_keys = ON`
on every connection; SQLite defaults foreign keys off, so skipping that silently
disables `ON DELETE CASCADE`.

## Roadmap

| Step | Feature | Spec | Status |
|---|---|---|---|
| 01 | Database setup | `01-database-setup.md` | **Complete** |
| 02 | Registration | `02-registration.md` | **Complete** |
| 03 | Login and logout | `03-login-and-logout.md` | **Complete** |
| 04 | Profile page (hardcoded UI) | `04-profile-page.md` | **Complete** |
| 05 | Wire the profile page to real queries | `05-profile-queries.md` | **Complete** |
| 06 | Backend routes for the profile page | `06-profile-routes.md` | **Complete** |
| 07 | Date filter for the profile page | `07-date-filter-profile-page.md` | **Complete** |
| 08 | Add expense | `08-add-expense.md` | **Complete** |
| 09 | Edit expense | — | Stub: `/expenses/<int:id>/edit` |
| 10 | Delete expense | — | Stub: `/expenses/<int:id>/delete` |

Placeholder routes live in their own commented section at the bottom of
`app.py`; move a route up into the Routes section when you implement it.

## Conventions

### Data layer
- Raw `sqlite3` only. **No SQLAlchemy, no ORM, no query builder.**
- **Parameterised queries only** — never f-strings or `%` formatting in SQL.
- Every query goes through `get_db()` in `try: ... finally: conn.close()`.
  Writes wrap in `with conn:` for the transaction.
- Queries belong in `database/db.py`, not inline in a route.
- Passwords hashed with `werkzeug.security.generate_password_hash` and verified
  with `check_password_hash`. Plaintext never leaves the function that hashes it.
- Emails normalised with `_normalise_email` (trim + lowercase) before storing or
  looking up — SQLite's UNIQUE is case-sensitive.
- Query functions return `sqlite3.Row` (or a list of them) and nothing else. A
  display-only field like the category bar's `width` is added by the view, not
  the query — `Row` is immutable, so the view builds dicts.
- Every expense query filters on `user_id`. Order by a unique tiebreaker as well
  as the sort column: `_spread_dates()` gives every seeded expense the same date
  on the first of a month, so `ORDER BY spent_on DESC` alone is
  non-deterministic under a `LIMIT`.
- The three expense queries take an optional inclusive `start` / `end` range,
  whose `WHERE` fragment comes from `_date_range_sql()`. That fragment is the
  one place SQL is concatenated, and it holds only fixed literals and `?`
  placeholders — the dates travel in the parameter tuple. A new expense query
  that needs a range reuses this helper and aliases its table `e`; it does not
  build its own fragment. The range is always an extra condition on top of
  `WHERE user_id = ?`, never a replacement for it.
- `get_categories()` is the one source of the category list: the add-expense
  `<select>` is built from it *and* the route checks the submitted
  `category_id` against it. `DEFAULT_CATEGORIES` lives in `database/db.py`,
  so a list of names written out in a template would be free to drift.
- `create_expense()` takes its `user_id` from `session`, never from the
  form. There is no `user_id` field and no hidden input on any write form —
  one that could name its own owner would be a way to write into another
  account. Edit and delete inherit this rule.
- A blank description is stored as `NULL`, not `""`. `get_recent_expenses()`
  already `COALESCE`s a missing one, and an empty string would quietly turn
  that into dead code that still looks alive.

### Routes
- Validate on the server even when HTML attributes already validate on the
  client; `required` and `minlength` are hints a client can skip.
- First failure wins: set one `error` string and re-render the template with the
  submitted values (never the password). See `register()` for the pattern.
- Redirect after a successful POST, so a refresh cannot resubmit.
- Sessions use `flask.session`, holding `session["user_id"]` (integer) and
  `session["user_name"]`. `app.secret_key` is read from `SECRET_KEY` in the
  environment, with a development-only default. Without a secret key Flask
  hands out a `NullSession` and every session write raises.
- `login()` calls `session.clear()` before setting anything, so nothing a
  previous visitor left in the browser survives into a new login.

### Templates
- Every template extends `base.html`.
- Display formatting belongs in a template filter, not in the view's data.
  `datefmt` renders a stored date (`{{ txn.spent_on|datefmt }}`, or with a
  pattern: `|datefmt('%B %Y')`) and `initials` renders an avatar. This keeps
  the dicts a view passes shaped like the database rows they will become.
- `url_for()` for every internal link and static asset — never a hardcoded path.
- Class names are kebab-case with a section prefix: `auth-card`, `hero-title`,
  `legal-section`.

### CSS
- **Every colour, font, width and radius comes from a `var()`** declared in
  `:root` at the top of `style.css`. Never write a hex value in a template.
- Tokens: `--ink`, `--ink-soft`, `--ink-muted`, `--ink-faint`, `--paper`,
  `--paper-warm`, `--paper-card`, `--accent`, `--accent-light`, `--accent-2`,
  `--accent-2-light`, `--danger`, `--danger-light`, `--border`, `--border-soft`,
  `--font-display`, `--font-body`, `--max-width`, `--auth-width`,
  `--prose-width`, `--radius-sm`, `--radius-md`, `--radius-lg`, and one
  `--cat-<name>` / `--cat-<name>-bg` pair per expense category.
  Need a new colour? Add a token, don't inline the hex.
- **No inline `style` attributes.** For a value that varies, use a modifier class
  — `.mock-bar-2` is the existing precedent.
- Sections are separated by the 70-dash comment banner used throughout the file.
  Responsive overrides go in the single `@media` block at the bottom.
- Known exception, do not copy: `.mock-bar-3` and `.mock-bar-4` hardcode hex
  outside `:root`.

### Tests
- Route tests reach the app through the `client` fixture; never import `app` at
  module scope — that would run `seed_db()` against the real `spendly.db` before
  a fixture could redirect it.
- Fixture chain in `conftest.py`: `db_path` → `empty_conn` / `db` /
  `flask_app` → `client`. `flask_app` drops `app` from `sys.modules` and
  re-imports it so each test gets a fresh app on its own temp database.
- Hardcode expected error strings in the test rather than importing them from
  `app.py` — importing makes the assertion tautological and blind to drift.
