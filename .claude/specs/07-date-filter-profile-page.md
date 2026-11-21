# Spec: Date Filter for Profile Page

## Overview
The profile page currently reports one fixed window: all time. Every figure on
it — total spent, transaction count, top category, the recent-transactions
table, the category bars — is computed over every expense the user has ever
recorded, which answers "what have I spent, ever" and nothing narrower. This
step adds a date range filter to `/profile` so a user can ask the same four
questions of a chosen window: this month, last 30 days, this year, or two dates
they type themselves. The filter is driven entirely by query string parameters
on the existing `GET /profile`, so a filtered view is bookmarkable, shareable
and survives a refresh with no POST and no JavaScript. It lands before
add/edit/delete expense because those steps will each redirect back to
`/profile`, and a filter already in place means they can redirect back into the
range the user was looking at rather than resetting them to all time.

Note on numbering: `CLAUDE.md` currently lists Step 07 as "Add expense" and
Step 06 as unassigned, while `.claude/specs/` already holds a Step 06 spec for
the profile routes merged in PR #4. This spec takes Step 07, which pushes add,
edit and delete expense to Steps 08, 09 and 10. The roadmap table and the
"coming in Step 7" string in the `/expenses/add` placeholder must be updated to
match.

## Depends on
- **Step 01 — Database setup.** `get_db()`, the `expenses` table, and the
  `idx_expenses_user_date` index on `expenses (user_id, spent_on)`, which is
  exactly the index a user-plus-date-range filter needs.
- **Step 03 — Login and logout.** The filter reads `session["user_id"]`; the
  existing guard on `/profile` is what keeps one user's range off another
  user's rows.
- **Step 05 — Profile page over real queries.** `get_recent_expenses()`,
  `get_category_totals()` and `get_expense_stats()` already exist and already
  filter on `user_id`. This step extends those three functions rather than
  adding parallel ones.

## Routes
No new routes.

- `GET /profile` — modified — logged-in only. Accepts two optional query
  string parameters:
  - `from` — inclusive start of the range, ISO `YYYY-MM-DD`
  - `to` — inclusive end of the range, ISO `YYYY-MM-DD`

  Both absent means all time, which is the behaviour the page has today. One
  present and the other absent is valid and means open-ended on the missing
  side. The four presets are ordinary links to this same route with `from` and
  `to` filled in, so there is nothing to POST.

## Database changes
No database changes. `expenses.spent_on` is already `TEXT NOT NULL` holding
ISO `YYYY-MM-DD`, which compares correctly with `>=` and `<=` as a string
because ISO dates sort lexicographically. `idx_expenses_user_date` already
covers `(user_id, spent_on)`, so no new index is needed either.

## Templates
- **Create:** none.
- **Modify:** `templates/profile.html`
  - Add a filter bar between the summary stats (`.stat-row`) and
    `.profile-panels`: four preset links, two `<input type="date">` fields
    named `from` and `to` inside a `method="get"` form pointed at
    `url_for('profile')`, and a submit button. The active preset carries a
    modifier class so the current range is visible.
  - Render the filter error, when there is one, in the same single-`error`
    style `register.html` and `login.html` use.
  - Replace the hardcoded `All time` in the "By category" `.panel-note` with
    the active range's label, so the breakdown never claims a window it did
    not compute.
  - The empty states ("No expenses yet.", "Nothing to break down yet.") must
    read differently when a filter is active — an empty range is a filter
    result, not an empty account.

## Files to change
- `database/db.py` — add an optional `start` / `end` date range to
  `get_recent_expenses()`, `get_category_totals()` and `get_expense_stats()`,
  plus one private helper that builds the shared `WHERE` fragment and its
  parameter tuple. Update the module docstring's function list.
- `app.py` — parse and validate `from` / `to` in `profile()`, resolve the
  preset into a range, pass the range and its label to the template, and
  thread the range through all three query calls. Update the "coming in Step 7"
  text in the `/expenses/add` placeholder to its new step number.
- `templates/profile.html` — the filter bar, the error slot, the range label,
  and the filter-aware empty states described above.
- `static/css/style.css` — one new section for the filter bar, and any
  responsive rules it needs in the single `@media` block at the bottom.
- `CLAUDE.md` — mark Step 06 as complete (it is, via PR #4), record this step
  as Step 07, and renumber add / edit / delete expense to 08 / 09 / 10.

## Files to create
- `tests/test_date_filter.py` — tests for the new behaviour, using the
  existing `client` and `db` fixtures from the root `conftest.py`.

## New dependencies
No new dependencies. `datetime` from the standard library is already imported
in both `app.py` and `database/db.py`.

## Rules for implementation

### Carried from CLAUDE.md
- No SQLAlchemy, no ORM, no query builder — raw `sqlite3` only.
- **Parameterised queries only.** The date range makes this the sharpest rule
  in the step: the `WHERE` fragment may be assembled from fixed string
  literals holding `?` placeholders, but a date value must never reach the SQL
  text. No f-strings, no `%` formatting, no `.format()` anywhere near a query.
- Passwords stay hashed with `werkzeug.security`; this step does not touch
  authentication.
- Every colour, width and radius comes from a `var()` declared in `:root`.
  Never a hex value in a template or outside `:root`.
- **No inline `style` attributes.** A value that varies needs a modifier class.
- All templates extend `base.html`.
- `url_for()` for every internal link and static asset.
- Class names kebab-case with a section prefix — `filter-bar`, `filter-preset`,
  `filter-field`.
- New CSS goes in its own section behind the 70-dash comment banner;
  responsive overrides go in the single `@media` block at the bottom.
- Queries live in `database/db.py`, not inline in the route. Each goes through
  `get_db()` inside `try: ... finally: conn.close()`.
- Query functions return `sqlite3.Row` or a list of them and nothing else. The
  range label is display text, so the view builds it, not the query.
- Validate on the server. `<input type="date">` restricts a browser and
  nothing else, so every rule is re-checked in the route.
- First failure wins: set one `error` string and re-render, following the
  pattern in `register()`.
- Tests reach the app through the `client` fixture and never import `app` at
  module scope. Expected error strings are hardcoded in the test, not imported
  from `app.py`.

### Specific to this step
- Every expense query keeps its `WHERE e.user_id = ?`. The date range is an
  additional condition, never a replacement — a range must not become a way to
  read another user's rows.
- The three queries must take the same range and apply it identically.
  A stat card that disagrees with the table below it is the failure mode this
  step is most likely to produce.
- `get_recent_expenses()` keeps its `LIMIT` and its
  `ORDER BY e.spent_on DESC, e.id DESC` tiebreaker. The count card still counts
  every expense in the range, so the two deliberately disagree once a range
  holds more than the display limit — the panel note already says "N shown".
- Both bounds are inclusive. `from=2026-11-01&to=2026-11-30` includes an
  expense dated `2026-11-30`.
- Defaults are the current behaviour: no `from` and no `to` means no date
  condition at all, and the page renders exactly as it does today.
- A missing bound is open-ended, not an error. `from` alone means "that date
  onwards"; `to` alone means "up to that date".
- Dates are validated by parsing, not by regex:
  `datetime.strptime(value, "%Y-%m-%d")`. `2026-02-30` must be rejected as a
  real date, and a rejected value must not reach the query layer.
- `from` later than `to` is one error, not an empty result — an empty table
  would read as "you spent nothing" rather than "you asked for nothing".
- On a validation error, re-render the page with the submitted range still in
  the inputs so the user can correct it, and show the all-time figures rather
  than a half-filtered set.
- Preset ranges are computed from `date.today()`, never hardcoded, so they
  stay correct tomorrow. "This month" is the first of the current month to
  today; "Last 30 days" is 29 days before today to today, inclusive, so the
  range spans 30 days; "This year" is 1 January to today; "All time" is the
  no-parameter link.
- The range label the template shows must be derived from the same resolved
  range the queries used, from one place in the view — not written twice.
- The filter form is `method="get"`. No POST, no redirect-after-POST, because
  nothing is being written.

## Definition of done

Run the app with `python app.py` and log in as `demo@spendly.com` / `demo123`.

- [ ] `/profile` with no query string renders exactly as it does today: all
      seeded expenses in the table, the all-time total in the stat card, and
      every seeded category in the breakdown.
- [ ] A filter bar appears between the summary stats and the two panels, with
      four presets — This month, Last 30 days, This year, All time — and two
      date inputs with a submit button.
- [ ] Clicking "This month" puts a `from` and `to` in the address bar, and the
      page still shows every seeded expense, because `_spread_dates()` seeds
      them inside the current month.
- [ ] Submitting a range that ends before the seeded dates — for example
      `from=2020-01-01&to=2020-12-31` — shows ₹0.00 total, 0 transactions, a
      `—` top category, and a filter-aware empty message in both panels. No
      traceback.
- [ ] Submitting `from` alone shows every expense on or after that date;
      submitting `to` alone shows every expense on or before it.
- [ ] A range that includes a seeded expense's exact `spent_on` date as the
      `from` value, and another as the `to` value, includes both of those
      expenses — the bounds are inclusive.
- [ ] Total spent, transaction count, top category and the category bars all
      agree with the rows the table shows for the same range.
- [ ] The "By category" panel note shows the active range, not the hardcoded
      "All time", and the breakdown's bars are scaled within the filtered
      totals.
- [ ] `/profile?from=not-a-date` renders one error message, keeps the submitted
      value in the input, and shows the unfiltered figures. Same for
      `/profile?from=2026-02-30`.
- [ ] `/profile?from=2026-11-30&to=2026-11-01` renders one error about the
      order of the dates, not an empty table.
- [ ] The filtered URL can be copied into a new tab and reproduces the same
      page; refreshing it re-renders without any resubmission prompt.
- [ ] A `from` value carrying a quote and a trailing SQL fragment is rejected
      as an invalid date and changes nothing about what the page shows.
- [ ] Logging in as a second registered account and applying the same range
      shows only that account's expenses.
- [ ] Visiting any filtered `/profile` URL while logged out redirects to
      `/login`.
- [ ] `grep -n "style=" templates/profile.html` returns nothing, and no hex
      value appears in the template or outside `:root` in `style.css`.
- [ ] The page holds its layout at 600px and 900px wide — the filter bar wraps
      rather than overflowing.
- [ ] `pytest` passes from the project root, including the new
      `tests/test_date_filter.py`, with no changes needed to the existing
      `tests/test_profile.py`.
