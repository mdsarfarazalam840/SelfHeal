---
name: selfheal-design
description: Visual and interaction specification for the SelfHeal operations dashboard. Source of truth for frontend/index.html, frontend/app.css, and frontend/app.js.
license: MIT
version: "1.0.0"
owner: selfheal-platform
last_reviewed: "2026-12-07"
audience: frontend engineers, design reviewers
---

# SelfHeal Design Specification

An operations instrument, not a marketing page. It answers three questions in under
five seconds: how long repairs take, whether policy is holding, and what just
happened. Everything else is removed.

Implementation contract: `frontend/app.css` uses the tokens below verbatim. A value
that appears in CSS but not here is a defect in one of the two files.

## 1. Visual Theme & Atmosphere

Quiet precision. A calibrated measuring device in a dark control room: flat
surfaces, hairline separators, one accent hue, tabular numbers. No decoration that
does not carry information.

Atmosphere keywords: measured, industrial, nocturnal, exact.

- Dark theme only. No theme toggle in v1.
- Surfaces flat. Separation from 1px hairlines, never shadow.
- One accent hue (teal-cyan). Success, warning, danger appear only as status.
- Numbers are the loudest element. Chrome is the quietest.
- No imagery, no illustration, no icons in headings or KPIs.
- Density moderate: 24px panel padding, 44px table rows.
- Correct at 1280px, 1024px, 375px. No horizontal scroll at 375px.

## 2. Color

Authored in OKLch. Hex values are approximate fallbacks only.

| Token | OKLch | Hex fallback | Use |
|---|---|---|---|
| `--bg` | `oklch(0.145 0.008 250)` | `#0d0f12` | Page background |
| `--surface` | `oklch(0.175 0.010 250)` | `#14171b` | Panels, table body |
| `--surface-raised` | `oklch(0.205 0.011 250)` | `#1a1e23` | Header, hover row |
| `--hairline` | `oklch(0.280 0.012 250)` | `#2a2f36` | Dividers, table rows, panel border |
| `--hairline-strong` | `oklch(0.360 0.014 250)` | `#3a4048` | Focused panel, axis |
| `--text-primary` | `oklch(0.970 0.004 250)` | `#f2f4f6` | Headings, values |
| `--text-secondary` | `oklch(0.720 0.008 250)` | `#a8adb5` | Labels, body |
| `--text-tertiary` | `oklch(0.550 0.010 250)` | `#767c85` | Meta, axis labels |
| `--accent` | `oklch(0.800 0.130 178)` | `#3ad6c2` | Primary action, timeline active |
| `--accent-dim` | `oklch(0.550 0.090 178)` | `#2a8a80` | Accent fills, bars |
| `--success` | `oklch(0.780 0.150 152)` | `#4ade80` | Healthy status dot |
| `--warning` | `oklch(0.820 0.130 82)` | `#f5c451` | Degraded status dot |
| `--danger` | `oklch(0.680 0.190 25)` | `#e5645a` | Denials, failed status dot |
| `--focus` | `oklch(0.800 0.130 178)` | `#3ad6c2` | Focus ring |

Rules:

- Text contrast minimum 4.5:1 on its surface. `--text-tertiary` is for 12px meta only.
- Hue 178 is the only decorative hue. Hues 25, 82, 152 are status only.
- No purple, violet, magenta, or multi-stop gradients anywhere.
- No color as the only signal: pair status color with a text label.

## 3. Typography

Family: `Inter` for all text, loaded from Google Fonts with `display=swap`. Fallback
stack: `Inter, "Segoe UI", system-ui, -apple-system, sans-serif`. Numbers use
`font-variant-numeric: tabular-nums` everywhere.

| Token | Size / line-height | Weight | Tracking | Use |
|---|---|---|---|---|
| `--text-display` | 48px / 1.05 | 600 | -0.02em | MTTR value only |
| `--text-h1` | 28px / 1.15 | 600 | -0.01em | Page title |
| `--text-h2` | 20px / 1.25 | 550 | 0 | Section titles |
| `--text-body` | 14px / 1.5 | 400 | 0 | Body, table cells |
| `--text-label` | 12px / 1.4 | 500 | 0.06em uppercase | KPI labels, table headers |
| `--text-meta` | 12px / 1.4 | 400 | 0.01em | Timeline axis, timestamps |

- MTTR renders as bare 48px text. Not a card, not a ring, not an icon tile.
- Maximum two weights per block. Headings 600, labels 500, body 400.
- No serif display faces. No monospace except code spans inside runbook content.
- Line length capped at 72 characters for prose blocks.

## 4. Spacing & Grid

Base unit 4px. Allowed steps: 4, 8, 12, 16, 24, 32, 48, 64. No other values.

- Page max width 1280px, centered, 32px side padding (16px under 640px).
- 12-column grid, 24px gutter, aligned to the container.
- Panel padding 24px. Panel gap 24px.
- KPI row gap 48px on desktop, 24px stacked.
- Table row height 44px. Cell padding 12px vertical, 16px horizontal, first and last
  cell flush to panel padding.
- Timeline band height 128px, full content width.
- Section vertical rhythm: 48px between major sections, 24px between heading and body.

## 5. Layout & Composition

F-pattern, top to bottom:

1. **Top bar (full width):** wordmark `SelfHeal` at left; environment label; 8px status
   dot with the text `All systems operational` at right. 56px tall, bottom hairline.
2. **Timeline band (full width):** horizontal event-stream SVG directly under the top
   bar. Four stages left to right: Incident, Triage, Policy, Remediation. Hourly
   density ticks below the stage rail. This is the first content element.
3. **KPI row (full width):** four blocks separated by 1px vertical hairlines. MTTR is
   the first block and the only 48px value. Others are 28px. No icons, no cards.
4. **Pipelines panel (full width):** live GitHub Actions runs. Answers "what is
   running right now", which the Tinybird panels cannot: they hold domain events, not
   workflow runs. Sits above the two-column body because it is the only element that
   changes on a seconds timescale.
5. **Two-column body:** left column 8/12 for the remediation table, right column 4/12
   for the policy audit list. Under 1024px they stack, table first.
6. **Footer:** version, data source, last refresh. 12px, `--text-tertiary`.

Left-to-right scan must hit the loudest number first: MTTR sits at the left edge of
the KPI row, aligned to the page padding.

## 6. Components

### Card / panel

```
background: var(--surface);
border: 1px solid var(--hairline);
border-radius: 2px;
padding: 24px;
box-shadow: none;
```

Title 12px uppercase label in `--text-secondary`; optional count at right in
`--text-tertiary`. No gradient, no inner glow, no floating elevation.

### Button

```
height: 32px; padding: 0 12px;
background: transparent; color: var(--text-primary);
border: 1px solid var(--hairline-strong); border-radius: 2px;
font: 500 12px/1 Inter; letter-spacing: 0.04em; text-transform: uppercase;
transition: border-color 120ms ease-out, color 120ms ease-out;
```

Hover: `border-color: var(--accent); color: var(--accent)`. Focus-visible: 2px
`--focus` outline, 2px offset. Primary action variant: `border-color: var(--accent)`
and `color: var(--accent)`, same flat fill. No filled saturated buttons, no pills,
no rounded corners above 2px.

### Status dot

```
width: 8px; height: 8px; border-radius: 50%;
background: var(--success); /* or --warning, --danger */
display: inline-block; flex: 0 0 8px;
```

No ring, no halo, no pulse, no icon inside. Always accompanied by a text label at
12px, 8px to the right. Vertical alignment to the text baseline.

### Event-stream timeline

- Inline SVG, `viewBox="0 0 1200 128"`, `role="img"`, descriptive `<title>`.
- Baseline at y=48, 1px stroke `--hairline-strong`, inset 24px each side.
- Four stage nodes: 8px dots (r=4) on the baseline, evenly spaced; completed stages
  `--accent`, pending stages `--surface-raised` with 1px `--hairline-strong` stroke.
- Stage label at y=76, 12px uppercase `--text-secondary`.
- Stage count at y=96, 12px `--text-tertiary`, tabular.
- Hourly density bars between y=108 and y=124: width 12px, gap 4px, fill
  `--accent-dim` at 60% opacity, height proportional to remediation count.
- Hairline grid ticks every hour, 1px, `--hairline`.

### Range control and filter row

Both reuse the 32px flat button from above; no new button variant is introduced.
Selected state is `aria-pressed="true"`, which is the accent border and accent text
rule already in section 6. Never a filled chip, never a pill.

- **Range control** sits in the Event stream header: `24h`, `7d`, `30d`, `90d`. It
  filters the hourly buckets the pipe already returned, so switching range costs no
  request. The adjacent text names the window and the truth: `last 7 days · 3 of 3
  buckets, newest 12-08 07Z`. When a range holds no rows the text reads `no data`
  and the table shows its empty row; the range is never silently widened to look
  busier. When the retained history is shorter than the window asked for, the text
  adds `history begins <hour>` instead of implying the full window was observed.
  The `30d` and `90d` options only return more than seven days once
  `mttr_trend.pipe` is deployed with its raised `limit` default; the label reports
  what actually came back either way. The dashboard always asks for the widest
  window (`start_ms=0`, `limit=2160`) and ranges the result client-side, so the
  range control never spends a request. Tinybird ignores parameters a pipe does not
  declare yet, so the request is safe before and after that deploy.
- The four stage counts under the timeline come from `stage_counts`, which has no
  time dimension. They are **all time** while the KPIs and the throughput table
  follow the selected range, so the timeline footnote states `Stage counts are all
  time.` rather than letting the header imply otherwise.
- **Filter row** sits inside the Pipelines panel, directly above the table: a 12px
  `Status` label then `All`, `In progress`, `Failure`, `Success`. It wraps rather
  than scrolls at 375px. This filter is applied by the GitHub API, so the run total
  and the page count describe only matching runs.

### Sortable header

The `<th>` holds a `.sort` button that inherits the header typography: 12px
uppercase, 500 weight, `--text-secondary`. No padding, no border, no background.
The active column renders in `--accent`. Direction is carried by `aria-sort` on the
`<th>` and stated in words in the panel count (`3 rows · MTTR descending`), never by
an arrow or pictogram. Re-clicking the active column toggles direction; a new column
starts descending so the loudest numbers come first.

### Run link

The `Workflow` cell of a pipeline row is an anchor to the run on GitHub, opened in a
new tab with `rel="noopener noreferrer"`. Rest state is `--text-primary` with a
transparent bottom border; hover and focus give `--accent` text and an `--accent`
bottom border. It is a real link so it is keyboard reachable and behaves the way a
link is expected to.

### Pipeline run row

The Pipelines panel is a standard data table with four columns: `Workflow`,
`Status`, `Started`, `Duration`. No new component type is introduced.

- `Status` cell is an 8px status dot plus a 12px text label, never colour alone.
  `in_progress` and `queued` use `--warning`; `completed` + `success` uses `--success`;
  `completed` + `failure` uses `--danger`; cancelled and skipped use `--text-tertiary`.
- `Started` is `HH:MM:SSZ` for today and `MM-DD HH:MMZ` for earlier days, tabular.
- `Duration` is right-aligned, tabular, `42s` or `2m 10s`, `--` while queued.
- The panel head carries a right-aligned count of runs in flight, for example
  `2 running`. Empty state is one row: `No runs reported`.
- The panel foot states the data source and the polling budget in one sentence.
- Pagination sits below the table, above the foot: `Previous` button, `Page 3 of 100 ·
  2785 runs` centred and tabular, `Next` button. Both are 32px flat buttons per
  section 6. Disabled state uses `--text-tertiary` text with a `--hairline` border and
  the default cursor; disabled is never signalled by colour alone.
- Page size is 10. Pages are fetched on demand and cached, because each page is one
  request against the 60/hour GitHub budget. Only page 1 auto-refreshes; deeper pages
  are history and are left alone until the user moves. Re-viewing a cached page costs
  nothing.

### Data table

- No zebra stripes. Body rows separated by `1px solid var(--hairline)`.
- Header row 12px uppercase `--text-secondary`, single bottom hairline.
- Row height 44px. 14px `--text-primary` for the first cell, `--text-secondary` for
  meta cells.
- Numeric columns right-aligned with `font-variant-numeric: tabular-nums`. Header for
  a numeric column is right-aligned too.
- No vertical borders. No background fills on cells. Hover row uses `--surface-raised`.
- Empty state: one row, `--text-tertiary`, text `No data in range`.

### KPI block

```
border-left: 1px solid var(--hairline);  /* first block: none */
padding-left: 24px;
```

Label 12px uppercase `--text-secondary`; value 48px (MTTR) or 28px tabular
`--text-primary`; unit 12px `--text-tertiary` baseline-aligned after the value.
No icon, no sparkline, no colored value text except danger for a breached threshold.

## 7. Motion & Interaction

- Duration 120ms for hover and focus; 320ms for the timeline draw; nothing longer.
- Easing `cubic-bezier(0.2, 0, 0, 1)`. No bounce, no elastic, no spring.
- Allowed motion: timeline density bars growing from the baseline, row hover color,
  focus ring, status dot color change.
- Forbidden motion: parallax, animated counters, looping pulses, skeleton shimmer,
  marquees, auto-rotating carousels.
- `prefers-reduced-motion: reduce` disables the timeline draw and all transitions.
- Every interactive element is keyboard reachable with a visible focus ring.

### Refresh cadence

The dashboard polls three Tinybird pipes per cycle, and the free plan allows 1,000
requests per day for the whole organization. The cadence is therefore budgeted, not
fixed:

| State | Interval | Requests per hour (one tab) |
|---|---|---|
| Idle (default) | 120 s | 90 |
| Watching live | 5 s, for at most 120 s per activation | 1,440 while active |
| Tab hidden | paused | 0 |

Pipelines panel, a separate budget against a different limit:

| State | Interval | Requests per hour (one tab) |
|---|---|---|
| Idle or live | 300 s | 12 |
| Tab hidden | paused | 0 |

The GitHub REST API allows 60 unauthenticated requests per hour per IP, so this panel
polls on its own slow cadence and **ignores** the `Watch live` window; speeding it to
5 s would exhaust the limit in under five minutes. Background polling is deliberately
cheap (12/hour) so that interactive use — status filters and paging — always has budget
left. It uses no token: the repository is public, so the data is public and no
credential is shipped to the browser.

Budget exhaustion rules, learned the hard way:

- A low `X-RateLimit-Remaining` is a **warning, never a lock**. Only a real `403`/`429`
  starts the cool-off, and the next success clears it.
- The cool-off ends at `X-RateLimit-Reset`, not after an arbitrary fixed delay, and
  the note states that clock time.
- A cached page always wins over a network round trip when the click did not ask for
  fresh data, so a filter already visited stays usable while the budget recovers, and
  switching back to `All` is instant and free.
- If the requested filter has no cached page, the table reads `Runs unavailable until
  <time>` and the pager blanks. It never presents another filter's rows as matches.

- A `Watch live` button in the Event stream header starts the 5 s cadence. It is a
  32px flat button per section 6, `aria-pressed` reflects state, and the button
  reverts to `Watch live` automatically when the two-minute window expires.
- Hidden tabs stop polling entirely. Returning to the tab refreshes immediately.
- Updates happen in place with no spinner and no layout shift; the footer timestamp
  is the only loading signal.
- Never shorten the idle cadence to make the page feel faster. A demo needs the live
  window, not a permanently expensive page.

### View state

Range, sort, direction, status filter and page are held in the URL hash as
`#range=168&sort=hour&dir=desc&status=all&page=1`. The hash is written with
`history.replaceState` on every change and read on load and on `hashchange`, so a
view can be linked, bookmarked and restored after reload. All of it is client state;
nothing is persisted server-side.

Cost rules for the controls:

- Range and sort are pure client operations over data already fetched. They never
  issue a request.
- The status filter is a new query, so it forces a fetch and resets to page 1. Its
  results are cached per status and page, so flipping back and forth is free.
- A click that lands while a fetch is in flight is queued and served next, not
  dropped.

## 8. Voice & Brand

- Declarative, quiet, specific. Name the system, the number, and the time range.
- Sentence case for headings. Uppercase only for 12px labels and table headers.
- Units always explicit: `min`, `events`, `denials`, `%`.
- No exclamation marks. No first person. No "we are excited".
- Banned phrases: "AI-powered", "revolutionary", "next-generation", "seamless",
  "supercharged", "unleash", "effortless", "game-changing".
- No emoji, no emoticons, no unicode pictograms, no decorative arrows.
- Error copy states what failed and what to check next, in one sentence.

## 9. Anti-patterns

Forbidden. A review that finds any of these fails.

1. Purple, violet, or magenta gradients. Any multi-stop decorative gradient.
2. Emoji or unicode pictograms anywhere in UI, copy, or logs.
3. Icon inside a circle used as a KPI or status indicator.
4. Box shadows on cards, panels, KPI blocks, or the top bar.
5. Zebra-striped tables or alternating row backgrounds.
6. MTTR rendered as a card, gauge, ring, sparkline, or icon tile. It is 48px text.
7. Status dot larger than 8px, or a dot with a ring, halo, or pulse.
8. Shadows, glows, or blur used for hierarchy instead of hairlines.
9. Border radius above 2px on panels, buttons, or inputs.
10. More than one decorative accent hue.
11. Centered body text or centered tables.
12. Left-aligned numeric columns.
13. Animated counters or numbers that roll on load.
14. "AI-powered" and the banned phrase list in section 8.
15. Uppercase body copy outside 12px labels.
16. Tooltips as the only affordance for a value.
17. Skeleton shimmer, spinner-only loading states, or layout shift on refresh.
18. Horizontal scrolling at 375px.
19. Serif display faces.
20. Charts without axis labels or units.
