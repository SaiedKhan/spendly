# Spec: Add Expense

## Overview
Spendly can read expenses but not record them. Every row the profile page
reports on was put there by `seed_db()`, which means the app is a viewer for
demo data rather than a tracker — a new account registers, logs in, and lands
on a profile page that will stay empty forever. This step adds the first write
path a user controls: a form at `/expenses/add` that takes a category, an
amount, a date and an optional description, validates all four on the server,
inserts one row into `expenses`, and redirects back to `/profile` where the
stat cards, the transaction table and the category bars built in Steps 05–07
immediately account for it. It lands before edit and delete because both of
those operate on a row this step is the only way to create, and because the
validation rules written here — what a valid amount is, what a valid date is,
which categories exist — are the rules Steps 09 and 10 will reuse rather than
restate.

## Depends on
- **Step 01 — Database setup.** The `expenses` table with its
  `CHECK (amount > 0)` constraint and its two foreign keys, the `categories`
  table seeded with the seven default names, and `get_db()` with
  `PRAGMA foreign_keys = ON` — without that pragma a bad `category_id` would
  insert silently instead of raising.
- **Step 02 — Registration.** The first-failure-wins validation pattern in
  `register()`: one `error` string, re-render with the submitted values, which
  this step follows exactly.
- **Step 03 — Login and logout.** The form writes `session["user_id"]` into
  `expenses.user_id`. The logged-in guard is what makes the row belong to
  somebody.
- **Step 05 — Profile page over real queries.** `get_recent_expenses()`,
  `get_category_totals()` and `get_expense_stats()` are what make a newly
  inserted row visible; this step adds no reporting of its own.
- **Step 07 — Date filter.** `DATE_FORMAT` and the parse-not-regex date
  validation already in `app.py` are reused here rather than written twice.

## Routes
- `GET /expenses/add` — render the add-expense form with the category list and
  today's date pre-filled — **logged-in only**
- `POST /expenses/add` — validate the four fields, insert one expense, redirect
  to `/profile` — **logged-in only**

Both methods live on the existing `/expenses/add` placeholder path, so the
route moves out of the "Placeholder routes" section at the bottom of `app.py`
and up into the Routes section, as `CLAUDE.md` requires.

Logged-out access to either method redirects to `/login`, matching the guard
already in `profile()`. A missing or deleted account behind the cookie clears
the session and redirects to `/login`, also matching `profile()` — a POST must
not be able to insert a row owned by a user that no longer exists.

## Database changes
No schema changes. `expenses` already holds every column this form writes:
`user_id`, `category_id`, `amount`, `spent_on`, `description`. `created_at` is
left to its column default. `CHECK (amount > 0)` and the two foreign keys
already enforce at the database level what the route validates at the form
level, and `idx_expenses_user_date` needs no change because this step only
inserts.

Two new query functions go in `database/db.py`:

- `get_categories()` — every category as Rows, ordered by `name`, for the
  `<select>` and for validating the submitted id.
- `create_expense(user_id, category_id, amount, spent_on, description)` —
  inserts one row inside `with conn:` and returns its `lastrowid`.

## Templates
- **Create:** `templates/add_expense.html` — extends `base.html`. Reuses the
  existing `.auth-section` / `.auth-card` / `.form-group` / `.form-input` /
  `.btn-submit` furniture so the page matches register and login, plus one new
  class for the `<select>`. Holds:
  - the single `error` slot in the `.auth-error` style `register.html` uses
  - a `<select name="category_id">` built from the category list, with the
    submitted value re-selected
  - `<input type="number" name="amount" step="0.01" min="0.01">`
  - `<input type="date" name="spent_on">`, defaulting to today, with `max` set
    to today
  - `<input type="text" name="description" maxlength="120">`, optional
  - a cancel link back to `url_for('profile')`
- **Modify:** `templates/profile.html` — add an "Add expense" action link to
  the "Recent transactions" `.panel-header`, beside the "N shown" note, so the
  only page a logged-in user lands on has a way to reach the form.
- **Not modified:** `templates/base.html`. The navbar stays as it is; the
  profile page is the hub and a second entry point would be two places to keep
  in step.

## Files to change
- `database/db.py` — add `get_categories()` and `create_expense()`, and add
  both to the module docstring's function list.
- `app.py` — import the two new functions, add the amount/date/category
  validation constants and their messages, replace the `/expenses/add`
  placeholder with the real `GET`/`POST` route, and move it up into the Routes
  section.
- `templates/profile.html` — the "Add expense" action link in the Recent
  transactions panel header.
- `static/css/style.css` — one new section behind the 70-dash banner for the
  `<select>`, the form actions row and the `.panel-action` link, plus any
  responsive rules in the single `@media` block at the bottom.
- `CLAUDE.md` — mark Step 08 complete in the roadmap table and add
  `get_categories()` / `create_expense()` to the data-layer notes.

## Files to create
- `templates/add_expense.html`
- `tests/test_add_expense.py` — uses the existing `client` and `db` fixtures
  from the root `conftest.py`.

## New dependencies
No new dependencies. `datetime` and `date` are already imported in `app.py`,
and `sqlite3` is already imported there for the `IntegrityError` path.

## Rules for implementation

### Carried from CLAUDE.md
- No SQLAlchemy, no ORM, no query builder — raw `sqlite3` only.
- **Parameterised queries only.** The `INSERT` takes five `?` placeholders. No
  f-string, no `%`, no `.format()` anywhere near the SQL.
- Both new queries go through `get_db()` inside `try: ... finally:
  conn.close()`. `create_expense()` is a write, so it wraps in `with conn:`.
- Queries live in `database/db.py`, never inline in the route.
- Query functions return `sqlite3.Row` (or a list of them) or an id, and
  nothing else. The form's re-selected option and the formatted amount are
  display concerns the template handles.
- Passwords stay hashed with `werkzeug.security`; this step does not touch
  authentication.
- Validate on the server. `required`, `min`, `step`, `max` and `maxlength` are
  hints a client can skip, so every rule is re-checked in the route.
- First failure wins: set one `error` string and re-render the template with
  the submitted values. See `register()` for the pattern.
- Redirect after a successful POST, so a refresh cannot resubmit.
- All templates extend `base.html`, and `url_for()` is used for every internal
  link and static asset.
- **Every colour, font, width and radius comes from a `var()` in `:root`.**
  Never a hex value in a template or outside `:root` in `style.css`. If the
  new form needs a border colour the tokens do not cover, add a token — do not
  copy the hardcoded `#f5c6c2` in `.auth-error`, which is an existing wart and
  not a precedent.
- **No inline `style` attributes.** A value that varies needs a modifier class.
- Class names kebab-case with a section prefix — `form-select`,
  `form-actions`, `panel-action`.
- New CSS in its own section behind the 70-dash comment banner; responsive
  overrides in the single `@media` block at the bottom.
- Tests reach the app through the `client` fixture and never import `app` at
  module scope. Expected error strings are hardcoded in the test, not imported
  from `app.py`.

### Specific to this step
- **The row's owner comes from the session, never from the form.** There is no
  `user_id` input and no hidden field. A POST that could name its own
  `user_id` would be a way to write into another account.
- **The category is validated against the database, not trusted.** The POST
  branch needs the category list anyway to re-render on error, so fetch it
  once with `get_categories()` and check the submitted `category_id` against
  those ids. A value that is not an integer, or is an integer naming no
  category, is one error — not an `IntegrityError` traceback.
- `sqlite3.IntegrityError` is still caught around the insert as a backstop and
  turned into the same one-error re-render, the way `register()` handles an
  email taken between its check and its insert.
- **Amount rules**, in this order, first failure winning:
  - present, and parses as a number — `float()` inside `try/except
    ValueError`, so `"abc"`, `""` and `"1,000"` are rejected as one message
  - strictly greater than zero, matching `CHECK (amount > 0)`; `0` and
    negatives are rejected by the route before SQLite ever sees them
  - not above a `MAX_AMOUNT` constant, so one fat-fingered entry cannot
    stretch every category bar to nothing
  - rejected before rounding; the value stored is rounded to 2 decimal places,
    because the column is REAL and the template formats with `'%.2f'`
  - `float('nan')` and `float('inf')` parse successfully and must be rejected —
    the "greater than zero" and "at most MAX_AMOUNT" checks have to be written
    so that `nan` fails them rather than slipping through a negated comparison.
- **Date rules:**
  - validated by parsing with `datetime.strptime(value, DATE_FORMAT)`, reusing
    the existing constant — never a regex, so `2026-02-30` is rejected as a
    date that does not exist
  - not in the future. `seed_db()` is anchored to today so nothing is dated
    ahead of it; an expense you have not spent yet is not an expense, and a
    future row would sit above every real one in a table ordered
    `spent_on DESC`
  - no lower bound beyond being a parseable date
  - stored as the ISO string the rest of the app compares against, so
    `_date_range_sql()` keeps working on it unchanged
- **Description is optional.** Trimmed, capped at a `MAX_DESCRIPTION_LENGTH`
  constant matching the template's `maxlength`, and stored as `NULL` when
  empty rather than as `""` — `get_recent_expenses()` already `COALESCE`s a
  missing one, and an empty string would make that COALESCE dead code that
  looks alive.
- **The successful redirect goes to plain `url_for('profile')`, with no `from`
  or `to`.** Step 07's filter is deliberately *not* carried through: a new
  expense dated outside the range the user was filtering on would vanish on
  arrival, and a form that appears to have done nothing is worse than a reset
  filter. The new row must be visible on the page the redirect lands on.
- On a validation error the form re-renders with the submitted category,
  amount, date and description still in the fields, so a rejected entry is
  corrected rather than retyped. Nothing is written on any error path.
- `GET` pre-fills the date input with `date.today().isoformat()` and sets its
  `max` to the same value, so the common case is one click and the client
  agrees with the server rule.
- The category `<select>` is built from `get_categories()`, never from a
  hardcoded list in the template — `DEFAULT_CATEGORIES` lives in
  `database/db.py` and a second copy in the markup would drift.
- The amount input stays `type="number"` with `step="0.01"`. The route must
  still accept and reject on its own terms, because a non-browser client sends
  whatever it likes.

## Definition of done

Run the app with `python app.py` and log in as `demo@spendly.com` / `demo123`.

- [ ] `/expenses/add` renders a form with a category dropdown holding all
      seven seeded categories, an amount field, a date field pre-filled with
      today, an optional description field, a submit button and a cancel link
      back to `/profile`.
- [ ] The "Recent transactions" panel on `/profile` carries an "Add expense"
      link that reaches the form.
- [ ] Submitting a valid expense redirects to `/profile`, and the new row
      appears at the top of the transaction table, the total spent rises by
      exactly that amount, the transaction count rises by one, and the
      category's bar in the breakdown grows.
- [ ] Refreshing `/profile` after that redirect does not insert a second row
      and shows no resubmission prompt.
- [ ] Submitting with the description left blank succeeds, and the table shows
      an empty description cell rather than the literal text `None`.
- [ ] Submitting an amount of `0`, `-5`, `abc` or an empty value re-renders the
      form with one error message, keeps the other three fields filled in, and
      adds no row — the transaction count on `/profile` is unchanged.
- [ ] Submitting an amount above the `MAX_AMOUNT` cap is rejected with one
      error and adds no row.
- [ ] Submitting `12.345` as the amount stores `12.35` (or `12.34`), and the
      table and stat card agree with each other to the paisa.
- [ ] Submitting `spent_on=2026-02-30` is rejected with one error, not a
      traceback, and adds no row.
- [ ] Submitting a date after today is rejected with one error and adds no row.
- [ ] Submitting a `category_id` that is not an integer, or an integer naming
      no category (for example `9999`), is rejected with one error and adds no
      row — no `IntegrityError` page.
- [ ] A description longer than the cap is rejected with one error, or is
      refused by the input's `maxlength`; either way nothing over the cap is
      stored.
- [ ] A description carrying a quote and a trailing SQL fragment is stored and
      displayed as literal text, and the `expenses` table still holds exactly
      one new row.
- [ ] `GET /expenses/add` and `POST /expenses/add` both redirect to `/login`
      while logged out, and the logged-out POST adds no row.
- [ ] Registering a second account, adding an expense as that account, then
      logging back in as `demo@spendly.com` shows the demo account's figures
      unchanged — the new row is not visible to it.
- [ ] Adding an expense dated inside the current month and then clicking the
      "Month to date" preset on `/profile` includes the new row in every
      figure on the page.
- [ ] `grep -n "style=" templates/add_expense.html templates/profile.html`
      returns nothing, and no hex value appears in either template or outside
      `:root` in `style.css`.
- [ ] The form holds its layout at 600px and 900px wide, and the new panel
      header link wraps rather than overflowing.
- [ ] `pytest` passes from the project root, including the new
      `tests/test_add_expense.py`, with no changes needed to the existing
      `tests/test_profile.py`, `tests/test_date_filter.py` or
      `tests/test_db.py`.
