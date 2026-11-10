# UI kit spike: result and effort estimate

Status: complete 2026-11-10 on `v90` (SA363, design-system milestone M0). No generated
project output and no generated theme changed.

The spike built the first four widgets in the new `quickscale_ui` package — button, card,
badge, and an Alpine dropdown — and met the exit bar in
[shared-design-system.md](shared-design-system.md) § 5 step 1: every widget passes its
WAI-ARIA Authoring Practices keyboard pattern and axe at WCAG 2.2 AA, and each widget's
states are styled through the same selectors as its shadcn counterpart. The kit decision
is not reopened.

## What was built

| Layer | Artifact |
|---|---|
| Package | `quickscale_ui/` (distribution `quickscale-ui`, app label `quickscale_ui`) |
| Component classes | `static/quickscale_ui/css/quickscale_ui.css`, in `@layer components`, on the tokens only |
| Template tags | `templatetags/qs_ui.py`, library `qs_ui`, partials under `templates/qs_ui/` |
| Widget script | `static/quickscale_ui/js/qs-ui.js`: the `qsDropdown` Alpine component |
| Comparison page | `spike/templates/spike/comparison.html`, kit column against shadcn's class strings |
| Scratch build | `spike/`: Tailwind 4.3.5, `@alpinejs/csp` 3.17.5, `@alpinejs/focus` 3.17.5, axe-core 4.14.0 |
| Tests | tag contract, CSS/state-selector contract, Playwright keyboard + axe + computed-style parity |

The tag API is `{% qs_button %}`, `{% qs_badge %}`, `{% qs_card %}` with nested
`qs_card_header` / `qs_card_title` / `qs_card_description` / `qs_card_content` /
`qs_card_footer`, `{% qs_dropdown %}` and `{% qs_dropdown_item %}`. Variant and size names
are validated and fail loudly. Variant names map shadcn's `default` to the kit's `primary`;
the other names are shadcn's.

The rest of the kit — dialog, tabs, toast, table, empty state, loading indicator, avatar and
breadcrumb — followed on the same pattern in SA375 (b); their tags, partials and Alpine
components ship in `quickscale_ui`, and no generated page uses them yet.

The dropdown follows the WAI-ARIA menu button pattern:

| Key | Result |
|---|---|
| Enter / Space | Opens the menu and focuses the first enabled item |
| Arrow Down / Arrow Up on the trigger | Opens and focuses the first / last enabled item |
| Arrow Down / Arrow Up in the menu | Moves focus, wrapping past the ends and skipping disabled items |
| Home / End | Focuses the first / last enabled item |
| Escape | Closes the menu and returns focus to the trigger |
| Tab | Closes the menu and lets focus continue in the page's tab order |

State is expressed only through Radix's attributes: `aria-expanded`, `aria-haspopup`,
`aria-controls`, `data-state="open|closed"`, `data-highlighted`, `data-disabled`, plus
`aria-disabled` on disabled items. There is no `.qs-open` or `.is-active` class.

## Evidence

Commands run in this spike (from the repository root):

```bash
cd quickscale_ui/spike && npm install && npm run build
cd ../.. && poetry run pytest quickscale_ui/tests -q
```

The browser tests are `-m browser` and need the built assets plus a Playwright Chromium
install. They render the comparison page, exercise the keyboard pattern, run axe with the
WCAG 2.0/2.1/2.2 A+AA tag set in light and dark mode, and compare computed styles for the
button (default and hover), disabled state, card, badge, open dropdown menu, focused menu
item, and the open trigger against shadcn's class strings. The scratch token set starts
from shadcn's Tailwind 4 `oklch()` values; the light destructive token is darkened one step
and dark destructive uses dark text, so static and hover states keep AA contrast.

The CSS contract test also proves the state utilities named in shadcn's `button.tsx`,
`badge.tsx` and `card.tsx` appear in the kit stylesheet, so the two cannot drift silently.

## Per-widget effort estimate for the remaining kit

Calibration from the spike: button 0.75 h, card 0.5 h, badge 0.25 h, dropdown 5 h
(including the keyboard/axe harness). Static widgets are dominated by the class and partial
work; interactive widgets by keyboard, focus and failure-path tests.

| Widget | Estimate | Notes |
|---|---:|---|
| Alert | 0.5 h | Static; variants only |
| Input | 0.5 h | Static; states from the shared focus/disabled selectors |
| Textarea | 0.5 h | Static |
| Checkbox | 1 h | Radix `data-state` values; native input first |
| Radio | 1 h | Group semantics and `data-state` |
| Select | 2 h | Native `<select>` first; custom listbox is a later escalation |
| Dialog | 4 h | Native `<dialog>` plus focus trap/return and `data-state` |
| Tabs | 3 h | APG tabs pattern; roving tabindex |
| Pagination | 1 h | Links plus `aria-current` |
| Header | 1.5 h | Layout class plus partial; project-owned nav content |
| Footer | 1 h | Layout class plus partial |
| Flash messages | 1 h | `#qs-messages` region and out-of-band shape |
| Table | 2 h | Wrapper, caption, empty state |
| Empty state | 0.5 h | Static |
| Loading indicator | 0.5 h | `htmx-indicator` integration |
| Toast | 3 h | Live region, timeouts, dismissal |
| Avatar | 0.5 h | Image fallback and initials |
| Breadcrumb | 0.5 h | `aria-current` and separators |
| **Remaining development** | **24 h** | |
| Integration, review, drift-guard fixtures | 6 h | Kit emission (step 2/3), managed-file stamp, variant sync test |
| **Total remaining kit** | **about 30 h (~4 working days)** | Excludes kit React components for islands (step 12) |

## Known limits and follow-ups

- The kit stylesheet is built by the scratch Tailwind 4 setup in this spike. It is now
  emitted as the managed, version-stamped `frontend/src/quickscaleUi.css` (SA367); this spike
  itself does not touch the generator or generated output.
- The dropdown chevron is inline SVG in the partial. `{% qs_icon %}` and the vendored
  Lucide set belong to step 4; the chevron is the one leaf icon this spike needed.
- `@alpinejs/focus` is loaded by the scratch bundle, but the dropdown uses direct focus
  management. The plugin will matter for dialog/tab focus traps; keep it in the kit bundle.
- Axe runs against the comparison page in Chromium only. A browser matrix and the drift
  guard's snapshots belong to step 14.
- The browser tests are opt-in (`-m browser`) because they need Node-built assets. The
  package's default pytest run covers tags, partial output and CSS contracts without Node.
- The package suite runs directly (`pytest quickscale_ui/tests`). It is not yet in the root
  Makefile section lists, the CI matrix, the root Poetry dependency graph, or the publish
  package list; the generated-theme emission step (2/3) should add those when the kit becomes a
  generated-project dependency.
- The shadcn reference column is static markup using shadcn's class strings, not a running
  React app. This is the same comparison the classes define; the island React components
  arrive in step 12.
