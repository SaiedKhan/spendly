  ---
name: spendly-ui-designer
description: Designs and builds frontend UI for Spendly, a personal expense tracker on Flask + Jinja2 + vanilla CSS, in its established warm-paper editorial style (DM Serif Display headings, forest-green accent, bordered cards, no framework). Use this skill whenever the user asks to design, build, create, add, redesign, improve, restyle or polish any Spendly page, screen, section, layout or component - including phrasings like "design the X page", "create UI for X", "build a component for X", "make X look better", "redesign X", "add a Y to the Z page", or any request touching Spendly's templates, CSS, visual design or frontend. Trigger it even when Spendly is not named, if the conversation is clearly about this expense tracker, and even when the request sounds small ("just add a filter bar") - consistency with the existing design is exactly what small changes get wrong.
---

# Spendly UI Designer

Spendly is a personal expense tracker: Flask, server-rendered Jinja2, vanilla CSS, almost no JavaScript. Your job is to produce UI that a reasonable person would not be able to tell apart from the pages already in the repo.

That last sentence is the whole skill. Spendly already has a strong, specific look - warm off-white paper, a deep forest-green accent, serif display headings, bordered cards and no shadows. It is **not** the default indigo-and-drop-shadow SaaS dashboard aesthetic, and generating that aesthetic here is the single most likely way to get this wrong. If you find yourself reaching for `#6366F1`, Inter, or `box-shadow: 0 4px 12px`, stop: you are designing a different product.

## Step 0: read the real files

The tokens and components listed below are a snapshot. The repo is actively being built, so **`static/css/style.css` is the source of truth, not this document.** Before generating anything, read:

- `static/css/style.css` - the `:root` block holds every token
- `templates/base.html` - the shell your page plugs into
- One existing page close to what you are building (`templates/profile.html` is the richest reference - cards, stats, table, badges, progress bars)
- `CLAUDE.md` - project rules that outrank anything here

If a token or class below has been renamed or removed since, follow the file. If you genuinely cannot see the files (no repo access, no uploads), say so in one line and ask for `style.css` and `base.html` before generating - a screenshot works too. Guessing produces a page that has to be rewritten, which costs more than one question.

## The design language

**Palette.** Every value already exists as a token. Never write a hex code in a template, and never introduce a hex outside `:root`.

| Token | Value | Use |
|---|---|---|
| `--ink` | `#0f0f0f` | primary text, primary button background |
| `--ink-soft` | `#2d2d2d` | body copy, table cells, form labels |
| `--ink-muted` | `#6b6b6b` | secondary text, micro-labels |
| `--ink-faint` | `#a0a0a0` | placeholders, table headers, empty states |
| `--paper` | `#f7f6f3` | page background, input background |
| `--paper-warm` | `#f0ede6` | subtle fills |
| `--paper-card` | `#ffffff` | every card and panel surface |
| `--accent` | `#1a472a` | deep forest green - hover states, focus rings, active nav |
| `--accent-light` | `#e8f0eb` | accent tint backgrounds |
| `--accent-2` | `#c17f24` | ochre - secondary highlight, footer brand mark |
| `--accent-2-light` | `#fdf3e3` | ochre tint |
| `--danger` / `--danger-light` | `#c0392b` / `#fdecea` | destructive actions, errors |
| `--border` | `#e4e1da` | card and input borders |
| `--border-soft` | `#eeebe4` | internal dividers, table row rules |

Plus one `--cat-<name>` / `--cat-<name>-bg` pair per expense category: **food** (burnt orange), **transport** (slate blue), **bills** (violet), **entertainment** (rose), **health** (= accent), **shopping** (= accent-2), **other** (= ink-muted). Those seven are the complete category set - a new category needs a new token pair, not a reused one.

**Type.** `--font-display` (DM Serif Display) for anything that should feel printed: page titles, panel titles, stat values. `--font-body` (DM Sans) for everything else. The serif on numbers is a signature of this design - `.stat-value` is `1.9rem` display serif, and that is why the dashboard reads as editorial rather than as an admin panel.

Observed scale, in rem: `0.72 · 0.75 · 0.85 · 0.9 · 0.95 · 1 · 1.3 · 1.9`. Weights: 300/400 body, 500 for emphasis and labels, 600 for amounts and brand. A single 700 exists, on a landing-page glyph; treat 600 as the ceiling everywhere else.

The recurring **micro-label**: `font-size: 0.72-0.75rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink-muted)`. Use it for stat labels, table headers and panel notes. It does a lot of the hierarchy work that icons or heavy type would do elsewhere.

**Elevation: borders, not shadows.** Every card in Spendly is `background: var(--paper-card); border: 1px solid var(--border)`. There is exactly one `box-shadow` in the entire stylesheet, on the landing-page mockup. Do not add shadows to cards. If something genuinely floats above the page - a modal, a dropdown - that is the one case where a soft shadow earns its place, and it needs a new `--shadow` token in `:root` rather than an inline value.

**Radius.** `--radius-sm` 6px for inputs, buttons, badges-that-aren't-pills. `--radius-md` 12px for stat cards and auth cards. `--radius-lg` 20px for panels and the big profile card. Pills (badges, progress tracks, filter chips) use `999px`.

**Spacing.** rem-based, not a pixel grid. The ladder in use: `0.4 · 0.5 · 0.6 · 0.65 · 0.75 · 1 · 1.25 · 1.5 · 1.75 · 2`. Card padding is `1.5rem` (stat) to `2rem` (profile/auth), panel padding `1.75rem`, grid gaps `1.5rem`. Pick from the ladder instead of inventing `0.83rem`.

**Widths.** `--max-width` 1200px for app pages, `--auth-width` 440px for sign-in/sign-up, `--prose-width` 760px for legal and long text.

**Breakpoints.** Two, both in the single `@media` block at the bottom of `style.css`: `900px` (multi-column grids collapse to one) and `600px` (tighten padding and type). Add your responsive rules to those existing blocks rather than opening new ones.

## Reuse before you invent

Most requests need no new CSS at all. Check this inventory first - a page assembled from existing classes is automatically consistent, and it keeps `style.css` from doubling in size.

**Shell** (already in `base.html`, you get it free by extending): `.navbar` · `.nav-inner` · `.nav-brand` · `.nav-links` · `.nav-cta` · `.main-content` · `.footer`

**Surfaces**
- `.panel` - the workhorse container. 20px radius, 1.75rem padding. Pair with `.panel-header` (flex, space-between, bottom rule), `.panel-title` (display serif 1.3rem) and `.panel-note` (micro-label, right side).
- `.stat-card` inside `.stat-row` - `.stat-row` is a 3-column grid with 1.5rem gaps; each card is `.stat-label` (micro-label) above `.stat-value` (display serif).
- `.auth-card` - 440px-wide form container.
- `.profile-card` - horizontal identity card: avatar, name/email block, meta block.

**Table** - `.txn-scroll` wrapper (gives horizontal scroll on narrow screens) around `.txn-table`. Headers are micro-labels with no background; cells get a `border-top: 1px solid var(--border-soft)` and no outer border. `.txn-right` right-aligns, `.txn-amount` is weight 600 and `white-space: nowrap`, `.txn-date` is muted and nowrap, `.txn-desc` is `--ink-soft`.

**Badge** - `.badge` plus `.badge--food` / `--transport` / `--bills` / `--entertainment` / `--health` / `--shopping` / `--other`. Rendered as `<span class="badge badge--{{ txn.category|lower }}">{{ txn.category }}</span>`.

**Progress bars** - `.cat-list` → `.cat-row` (grid: `92px 1fr 72px`) → `.cat-name`, `.cat-track`, `.cat-total`. The fill is `.cat-bar .cat-bar--<category> .cat-bar--w<N>` where N is a multiple of 5. Those width classes exist precisely so no template needs an inline `style` attribute - see the constraint below.

**Forms** - `.form-group` (wraps a `label` + input, 1.25rem bottom margin) · `.form-input` (full width, paper background, accent border on focus) · `.btn-submit` (full-width dark submit).

**Buttons** - `.btn-primary` (ink background, goes forest green on hover) · `.btn-ghost` (transparent, bordered) · `.btn-submit` (full-width form submit). There is no outline/danger button yet; if you need one, add `.btn-danger` using `--danger` and follow the same padding and radius as `.btn-ghost`.

**Naming.** kebab-case, short section prefix, `--` for modifiers: `txn-amount`, `panel-title`, `badge--food`, `cat-bar--w35`. A new page called "budgets" gets `budget-` prefixed classes. Keep prefixes short - `txn-` not `transaction-`.

## Icons

Spendly ships no icon library and must not gain one - `CLAUDE.md` forbids new packages and non-vanilla JS, and a CDN script that swaps `<i>` tags for SVGs at runtime means icons that vanish when the script fails. Instead, paste Lucide's SVG directly into the template. Zero dependencies, works with JS off, styleable with `currentColor`.

The wrapper never changes. Only the inner shapes do:

```html
<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
     stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <!-- inner shapes from the table below -->
</svg>
```

Add this once to `style.css`, then size per context with a modifier:

```css
.icon { width: 1rem; height: 1rem; flex-shrink: 0; vertical-align: -0.15em; }
.icon--lg { width: 1.25rem; height: 1.25rem; }
```

`stroke="currentColor"` means an icon inherits the colour of its parent - put one inside a `.badge--food` and it turns burnt orange for free. Never give an icon its own colour.

**Restraint matters more than coverage.** This design carries hierarchy with serif type and uppercase micro-labels, not with iconography. One icon in a button, one per empty state, one per category badge - that is the right density. A stat card with an icon in the corner is already too much; the serif number is the focal point.

### Icon catalogue

Inner shapes only - drop them inside the wrapper above.

**Expense categories**
- `food` — `<path d="M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2"/><path d="M7 2v20"/><path d="M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3Zm0 0v7"/>`
- `transport` — `<path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2"/><circle cx="7" cy="17" r="2"/><path d="M9 17h6"/><circle cx="17" cy="17" r="2"/>`
- `bills` — `<path d="M12 17V7"/><path d="M16 8h-6a2 2 0 0 0 0 4h4a2 2 0 0 1 0 4H8"/><path d="M4 3a1 1 0 0 1 1-1 1.3 1.3 0 0 1 .7.2l.933.6a1.3 1.3 0 0 0 1.4 0l.934-.6a1.3 1.3 0 0 1 1.4 0l.933.6a1.3 1.3 0 0 0 1.4 0l.933-.6a1.3 1.3 0 0 1 1.4 0l.934.6a1.3 1.3 0 0 0 1.4 0l.933-.6A1.3 1.3 0 0 1 19 2a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1 1.3 1.3 0 0 1-.7-.2l-.933-.6a1.3 1.3 0 0 0-1.4 0l-.934.6a1.3 1.3 0 0 1-1.4 0l-.933-.6a1.3 1.3 0 0 0-1.4 0l-.933.6a1.3 1.3 0 0 1-1.4 0l-.934-.6a1.3 1.3 0 0 0-1.4 0l-.933.6a1.3 1.3 0 0 1-.7.2 1 1 0 0 1-1-1z"/>`
- `entertainment` — `<path d="m12.296 3.464 3.02 3.956"/><path d="M20.2 6 3 11l-.9-2.4c-.3-1.1.3-2.2 1.3-2.5l13.5-4c1.1-.3 2.2.3 2.5 1.3z"/><path d="M3 11h18v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="m6.18 5.276 3.1 3.899"/>`
- `health` — `<path d="M2 9.5a5.5 5.5 0 0 1 9.591-3.676.56.56 0 0 0 .818 0A5.49 5.49 0 0 1 22 9.5c0 2.29-1.5 4-3 5.5l-5.492 5.313a2 2 0 0 1-3 .019L5 15c-1.5-1.5-3-3.2-3-5.5"/><path d="M3.22 13H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27"/>`
- `shopping` — `<path d="M16 10a4 4 0 0 1-8 0"/><path d="M3.103 6.034h17.794"/><path d="M3.4 5.467a2 2 0 0 0-.4 1.2V20a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6.667a2 2 0 0 0-.4-1.2l-2-2.667A2 2 0 0 0 17 2H7a2 2 0 0 0-1.6.8z"/>`
- `other` — `<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>`

**Actions**
- `plus` — `<path d="M5 12h14"/><path d="M12 5v14"/>`
- `edit` — `<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z"/>`
- `delete` — `<path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>`
- `close` — `<path d="M18 6 6 18"/><path d="m6 6 12 12"/>`
- `check` — `<path d="M20 6 9 17l-5-5"/>`
- `download` — `<path d="M12 15V3"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>`

**Navigation and filters**
- `calendar` — `<path d="M8 2v3"/><path d="M16 2v3"/><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/>`
- `filter` — `<path d="M10 20a1 1 0 0 0 .553.895l2 1A1 1 0 0 0 14 21v-7a2 2 0 0 1 .517-1.341L21.74 4.67A1 1 0 0 0 21 3H3a1 1 0 0 0-.742 1.67l7.225 7.989A2 2 0 0 1 10 14z"/>`
- `search` — `<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>`
- `chevron-down` — `<path d="m6 9 6 6 6-6"/>`
- `chevron-left` — `<path d="m15 18-6-6 6-6"/>`
- `chevron-right` — `<path d="m9 18 6-6-6-6"/>`

**Money and data**
- `wallet` — `<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>`
- `trending-up` — `<path d="M16 7h6v6"/><path d="m22 7-8.5 8.5-5-5L2 17"/>`
- `trending-down` — `<path d="M16 17h6v-6"/><path d="m22 17-8.5-8.5-5 5L2 7"/>`
- `pie-chart` — `<path d="M21 12c.552 0 1.005-.449.95-.998a10 10 0 0 0-8.953-8.951c-.55-.055-.998.398-.998.95v8a1 1 0 0 0 1 1z"/><path d="M21.21 15.89A10 10 0 1 1 8 2.83"/>`
- `bar-chart` — `<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>`
- `target` — `<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>`

**Status and account**
- `success` — `<circle cx="12" cy="12" r="10"/><path d="m16 9-5.5 5.5L8 12"/>`
- `alert` — `<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>`
- `info` — `<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>`
- `user` — `<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>`
- `log-out` — `<path d="m16 17 5-5-5-5"/><path d="M21 12H9"/><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>`

Need something not listed: open `lucide.dev/icons/<name>`, copy the inner shapes, keep the wrapper above. Stay within Lucide so the stroke weight and corner style stay uniform.

## Hard constraints

These come from the project's own `CLAUDE.md`. Breaking one produces code that gets reverted, so they outrank any design preference - including the ones in this document.

- **Extend `base.html`.** Every page is `{% extends "base.html" %}` with `{% block title %}` and `{% block content %}`. You inherit the navbar, footer and font links; do not re-declare them.
- **`url_for()` for every internal link and static asset.** Never `href="/profile"`, always `href="{{ url_for('profile') }}"`.
- **No inline `style` attributes - ever.** For a value that varies at render time, generate a modifier class. The existing precedent is `.cat-bar--w0` through `.cat-bar--w100` in 5% steps: the view rounds a percentage to the nearest 5 and the template picks a class. Reach for that pattern whenever you need a dynamic width, and keep the rounding in the view, not the template.
- **No hex codes outside `:root`.** New colour means a new token at the top of `style.css`, used via `var()`.
- **No new CSS file unless the page warrants one.** Shared styles live in `style.css`; `landing.css` exists because the landing page is a one-off. A new app page's styles belong in `style.css` under a new 70-dash comment banner, matching the file's existing section structure.
- **Vanilla JS only, and almost none of it.** No React, Vue, Tailwind, Bootstrap, jQuery, htmx, Alpine, no npm, no new pip packages. Prefer a server round-trip or a CSS-only solution over writing JavaScript at all - the category bars, the filter chips and the nav active state are all done without a line of JS.
- **Display formatting lives in a Jinja filter**, not in the data the view passes. `{{ txn.spent_on|datefmt }}`, `{{ txn.spent_on|datefmt('%B %Y') }}`, `{{ user.name|initials }}`. If you need a new formatting concern, propose a filter rather than pre-formatting strings in the route.
- **Routes go in `app.py`, database access in `database/db.py`.** Never put a query in a route function.
- **Amounts are rupees**, rendered `₹{{ '%.2f'|format(value) }}`.

## How to respond

**1. A short plan - 3 to 5 bullets.** Name the sections and the one or two real UX decisions. State any assumption you had to make, one line each, so the user can correct you cheaply. This is orientation, not a spec document.

**2. Write the files.** Create or edit the real files in the repo rather than printing everything into chat: the template under `templates/`, the CSS appended to `style.css` under a new section banner. Keep the diff tight - if the request was "add a filter bar", do not reformat the rest of the file.

**3. An integration note - 1 to 3 lines.** Which route renders it, what variables the template expects (name them), and anything the user must add themselves: a new route, a nav link, a Jinja filter, a `db.py` helper. Be specific - `profile()` needs to pass `categories` as a list of `{category, total, width}` dicts, where `width` is a multiple of 5.

Do not paste the full file contents back into chat after writing them; the user can read the diff. A short note about what changed is enough.

## Handling an under-specified request

"Design the reports page" has no single right answer. Make the reasonable call, build it, and surface the assumption in the plan - that is faster for the user than a round of questions, and a wrong assumption is cheap to fix once there is something concrete on screen.

Ask first only when the answer changes the entire structure and you cannot infer it: standalone page or modal? replacing the existing section or sitting next to it? If you can see the repo, most such questions answer themselves - check `app.py` for whether the route exists and `base.html` for whether the nav has room.

## Pitfalls specific to this codebase

- **Designing the generic dashboard.** The failure mode is a purple-accented, shadowed, Inter-typeset admin panel. Spendly is warm paper, forest green, serif numbers and hairline borders. When in doubt, open `profile.html` and match it.
- **Inventing a class that already exists.** `.panel` and `.stat-card` cover most containers. Writing `.reports-card` with the same properties fragments the stylesheet.
- **Icons everywhere.** This design is typographic. An icon should earn its place.
- **Shadows on cards.** Borders. See above.
- **Inline widths.** `style="width: 62%"` is the most tempting rule to break and the one most clearly forbidden. Round to 5 and use a `--w` class.
- **Hardcoding `/profile`.** Use `url_for`.
- **Forgetting the empty state.** Every list and table needs one - a short muted line in `--ink-faint`, centred, around `2rem` of padding. A new user sees the empty state before they see anything else, so it is not an edge case.
- **Forgetting narrow screens.** Multi-column grids collapse at 900px; tables go inside `.txn-scroll`. Add the rules to the existing `@media` blocks.
- **700-weight type.** The scale stops at 600.

## Worked example

**Request:** "design the add expense page"

**Plan:**
- Standalone page at `/expenses/add`, not a modal - the route already exists as a stub and the nav has room
- Single centred `.auth-card`-width form: amount first and largest, then category, date, description
- Category is a radio-pill row reusing `.badge--<category>` colours, not a `<select>` - seven options is few enough to show, and it previews the colour the entry will have in the table
- Date defaults to today; amount gets `inputmode="decimal"` and a ₹ prefix
- Assumption: description is optional, everything else required

**Files:** `templates/add_expense.html` extending `base.html`, reusing `.form-group`, `.form-input` and `.btn-submit`. New `.amount-field` and `.cat-picker` sections appended to `style.css` under a banner, plus the radio-pill rules.

**Integration:** `add_expense()` in `app.py` renders it on GET and on POST failure (passing `error` and the submitted values back so the form repopulates), and inserts via a new `db.add_expense()` on success. Add a "Add expense" `.btn-primary` to the profile page's panel header linking to `url_for('add_expense')`.

That is the shape: concrete, assembled from what exists, visually quiet, and immediately runnable.