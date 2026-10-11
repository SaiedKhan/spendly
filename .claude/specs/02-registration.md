# Spec: Registration

## Overview

Turn the existing `/register` page into a working account-creation flow. The
template and all of its CSS already ship, and the form already `POST`s to
`/register` — but the route is registered `GET`-only, so submitting it today
returns `405 Method Not Allowed` and no account is ever created. This step adds
`POST` handling, server-side validation, two query helpers in `database/db.py`,
and a redirect to `/login` on success. It sits at Step 2 because every feature
after it — login, profile, expenses — needs real accounts rather than the single
seeded `demo@spendly.com` user.

## Depends on

- **Step 1 — Database Setup** (complete, see `.claude/specs/01-database-setup.md`).
  This step relies on the `users` table (`name`, `email UNIQUE`, `password_hash`,
  `created_at`), on `get_db()` returning `sqlite3.Row` rows with
  `PRAGMA foreign_keys = ON`, and on `werkzeug` already being a dependency.

No other step is required. Login, logout and sessions are **Step 3** and are
explicitly out of scope here.

## Routes

No new route *paths* — both already exist in `app.py`, but `/register` must be
widened from `GET` to `GET, POST`:

- `GET /register` — render the empty registration form — **public**
- `POST /register` — validate input, create the account, redirect to `/login`
  on success; re-render the form with an error message on failure — **public**

Success is a `302` to `url_for('login')` (Post/Redirect/Get), so refreshing
after signup cannot resubmit the form. Failure re-renders the form with
HTTP `200` and the error visible.

## Database changes

**No schema changes.** Verified against `database/db.py`: the `users` table
already has `name`, `email TEXT NOT NULL UNIQUE`, `password_hash TEXT NOT NULL`
and `created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP`. No new tables,
columns, constraints or indexes are needed.

Two new query helpers are added to `database/db.py` (functions, not schema):

- `get_user_by_email(email)` — returns a `sqlite3.Row` or `None`
- `create_user(name, email, password)` — hashes `password` with
  `generate_password_hash` internally (same as `seed_db()` does), inserts the
  row, returns the new `id`

## Templates

- **Create:** none. `templates/register.html` already exists, extends
  `base.html`, and already renders `{% if error %}<div class="auth-error">`.
- **Modify:** `templates/register.html`
  - Repopulate `name` and `email` with `value="{{ name or '' }}"` /
    `value="{{ email or '' }}"` so a rejected submit does not wipe what the
    user typed. Never repopulate the password field.
  - Add `minlength="8"` to the password input so the browser hint matches the
    server rule the placeholder already advertises ("Min. 8 characters").
  - Change `action="/register"` to `action="{{ url_for('register') }}"` to match
    how every other link in `base.html` is built.

No CSS changes. `.auth-error`, `.form-group`, `.form-input` and `.btn-submit`
are already defined in `static/css/style.css`.

## Files to change

- `app.py` — `@app.route("/register", methods=["GET", "POST"])`, the validation
  logic, the import of the two new db helpers, and `import sqlite3` for the
  `IntegrityError` backstop
- `conftest.py` — add a `client` fixture. Route tests need one and none exists:
  `pytest-flask` only supplies `client` if the project defines an `app` fixture.
  See the note under *Files to create*.
- `database/db.py` — add `get_user_by_email()` and `create_user()`
- `templates/register.html` — field repopulation, `minlength`, `url_for` action

## Files to create

- `tests/test_register.py` — route-level tests for the flow (valid signup,
  duplicate email, case-variant duplicate, each validation failure, hash
  correctness, no session set). Follows the Step 1 precedent of covering
  behaviour with `pytest`; `pytest` and `pytest-flask` are already pinned.

Builds on the existing `db_path` fixture in `conftest.py`, via the new `client`
fixture above. Importing `app` runs `init_db()` / `seed_db()` at module import
time, so `DB_PATH` must be redirected *before* `app` is imported, and the module
must be dropped from `sys.modules` between tests so a cached one does not hold an
earlier test's temp path. See the docstring warning at the top of
`tests/test_db.py`.

Not done here: refactoring `app.py` into a `create_app()` factory. Spec 01 §6
pins the startup calls to module scope, and a factory would ripple into Steps
3–9. Revisit if route tests become painful.

## New dependencies

No new dependencies. Uses `sqlite3` and `werkzeug.security`, both already in use.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only — never string formatting or f-strings in SQL
- Passwords hashed with `werkzeug.security.generate_password_hash`; never store,
  log, echo or repopulate a plaintext password
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- **Do not create a session or log the user in.** There is no `secret_key` in
  `app.py` yet; sessions are Step 3. Registration ends at a redirect to `/login`.
- Validate on the server. HTML `required` / `minlength` are hints a client can
  skip, not enforcement.
- Store email stripped and lowercased. SQLite's `UNIQUE` is case-sensitive, so
  without this `Demo@Spendly.com` and `demo@spendly.com` both register.
- Wrap the `INSERT` in `try/except sqlite3.IntegrityError` as a backstop for the
  gap between the duplicate check and the insert; surface it as the same
  "email already registered" error rather than a 500.
- Keep the template variable named `error` (singular string) — the template
  already uses it. Do not introduce `flash()` or new CSS for this step.
- Strip `name` and reject empty-after-strip; minimum password length is 8.

## Definition of done

- [x] `GET /register` returns `200` and renders the form
- [x] Submitting valid details creates exactly one new `users` row, and
      redirects (`302`) to `/login`
- [x] `check_password_hash(row["password_hash"], password)` is true for the new
      account, and `password_hash` is not equal to the plaintext
- [x] Registering `demo@spendly.com` again is rejected, shows the error, and
      adds no row
- [x] Registering `Demo@Spendly.com` is also rejected as a duplicate
- [x] Blank name, malformed email, and a 7-character password are each rejected
      with a visible error and create no row
- [x] After a rejected submit, the form still shows the name and email that
      were typed, and the password box is empty
- [x] No session cookie is set by registering (verify `Set-Cookie` is absent
      from the success response)
- [x] The new account can be found from the shell:
      `python -c "from database.db import get_user_by_email as g; print(g('<email>')['name'])"`
- [x] `python app.py` starts with no errors and `/register` works end to end
- [x] `pytest` passes, including the existing 29 Step 1 tests

Verified by `tests/test_register.py` (31 tests) alongside the 29 from Step 1 —
60 passing — plus a manual run of `app.py` exercising GET, a successful signup
(`302` to `/login`, no `Set-Cookie`), a duplicate email, and a 7-character
password submitted with the browser hint bypassed via `curl`.
