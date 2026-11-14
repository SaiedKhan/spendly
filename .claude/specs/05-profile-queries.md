# Spec: Wire The Profile Page To Real Queries

## Overview

Step 4 built the profile page's complete UI against four hardcoded constants in
`app.py`, deliberately: the 04 spec wanted the layout settled "before any real
database queries are wired up in Step 5". This step inverts the one rule that
spec imposed — "All data passed to the template must be hardcoded Python
dicts/lists in `app.py`" — and replaces those constants with parameterised
queries keyed on `session["user_id"]`. The groundwork was laid in step 4: the
constants' keys were named after the columns these queries return, so the data
contract `profile.html` consumes does not change. After this step the page shows
the logged-in user's own spending, a user with no expenses gets an explained
empty page instead of a `TypeError`, and no account can see another's rows.

## Depends on

- **Step 01 — Database setup.** `users`, `categories`, `expenses` and
  `idx_expenses_user_date`.
- **Step 02 — Registration.** `create_user`, and the reason a zero-expense user
  is reachable at all.
- **Step 03 — Login and logout.** `session["user_id"]`, which every query here
  keys on.
- **Step 04 — Profile page.** The template, the CSS, and the `datefmt` /
  `initials` filters.

## Routes

No new routes. `GET /profile` (logged-in) keeps its path, its inline
`session.get("user_id")` guard and the same four template context keys — only
the data source changes. It gains one behaviour: a session naming an account
that no longer exists is cleared and redirected to `/login` rather than
rendering.

## Database changes

No database changes. The schema in `database/db.py` already carries everything
needed, including `idx_expenses_user_date` on `expenses (user_id, spent_on)`,
which is exactly the filter these queries use. This step adds query functions,
not columns.

## Templates

- **Create:** none.
- **Modify:** `templates/profile.html` — four edits, all additive for any user
  who has expenses:
  - the breakdown panel note changes from "This month" to "All time", because
    the totals are not month-scoped (on a real database it was wrong by seven
    months)
  - the Top-category stat falls back to an em dash when there is no category
  - the transaction loop gains an `{% else %}` row reading "No expenses yet."
  - the breakdown loop gains an `{% else %}` line reading "Nothing to break down
    yet."

## Files to change

- `database/db.py` — four new query functions and the docstring index re-padded
  to keep the dashes aligned.
- `app.py` — delete the hardcoded block, add `_with_bar_widths`, rewrite
  `profile()`, drop the unused `get_db` import and add the four new names.
- `templates/profile.html` — the four edits above.
- `tests/test_profile.py` — rewritten for step 5 (see Definition of done).
- `CLAUDE.md` — roadmap row 05 and one new data-layer convention.

## Files to create

- `.claude/specs/05-profile-queries.md` — this file.

No new source files. `static/css/style.css` needs **no** change: every class the
template emits already exists, including all 21 `.cat-bar--w*` buckets, and the
empty states reuse `.txn-desc` and `.cat-name`.

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs — raw `sqlite3` only.
- Parameterised queries only; never f-strings or `%` formatting in SQL.
- Passwords hashed with werkzeug. `get_user_by_id` selects explicit columns
  rather than `*`, so `password_hash` never reaches a template context.
- Use CSS variables — never hardcode hex values.
- All templates extend `base.html`.
- No inline `style` attributes; the bar length stays a class suffix.
- Every query goes through `get_db()` inside `try: … finally: conn.close()`, and
  lives in `database/db.py` — never inline in a route.
- Keep the inline `session.get("user_id")` guard. Do **not** introduce a
  `@login_required` decorator; the 04 spec pins this form.
- Every expense query must filter on `user_id`.
- Order by a unique tiebreaker, not just `spent_on` — `_spread_dates()` gives
  every seeded expense the same date on the first of a month, so
  `ORDER BY spent_on DESC` alone is non-deterministic under a `LIMIT`.
- Derive expected dates in tests from the stored row, never from `date.today()`:
  `created_at` is `CURRENT_TIMESTAMP` (UTC) and the clock is local.

## Definition of done

- [x] `pytest` is green from the project root (131 passed).
- [x] `/profile` logged out still redirects to `/login`; logging out closes it
      again.
- [x] A session naming a deleted account redirects to `/login` and is cleared,
      rather than raising.
- [x] On a pristine database the page is identical to step 4: `₹389.69`, 8
      transactions, top category Shopping, and all seven bars at
      100/75/50/40/25/20/15 against the same totals. Verified by moving
      `spendly.db` aside and re-seeding.
- [x] On the development database the page shows the real figures —
      `₹47644.61`, 58 transactions, Shopping, member since October 2026 — and
      the note reads "10 shown".
- [x] The transaction list caps at 10 rows while the Transactions stat card
      still reports the true total.
- [x] A registered account with no expenses returns HTTP 200 showing `₹0.00`,
      `0`, an em dash, and both empty-state messages. This was a live 500
      before this step, for six accounts in the development database.
- [x] An expense with a NULL description does not render the string "None".
- [x] No account sees another's data: totals, count, top category, breakdown and
      transaction rows are all per-user. Verified by mutation — neutralising the
      `WHERE` clauses fails 9 tests.
- [x] `app.py` contains no `PROFILE_*` constant and no SQL; a test asserts both.
- [x] `templates/profile.html` still extends `base.html`, contains no hex colour
      and no `style=` attribute.
