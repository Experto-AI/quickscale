# quickscale-ui

The QuickScale UI kit: the templates-first component layer shared by Django templates and
React islands.

The kit has three layers, each built on the project design tokens:

1. **Component classes** — `static/quickscale_ui/css/quickscale_ui.css`, in
   `@layer components`. Classes are named `qs-<component>[-<variant>]` and carry shadcn's
   look. The stylesheet declares no colours or radii of its own.
2. **Template tags and partials** — the `qs_ui` tag library renders the partials under
   `templates/qs_ui/`. Templates never write kit class names directly; a tag validates the
   variant and size and fails loudly on a typo.
3. **Widget behavior** — Alpine components in `static/quickscale_ui/js/qs-ui.js`, written
   for the `@alpinejs/csp` build. State is expressed through Radix's attributes
   (`data-state`, `data-highlighted`, `data-disabled`, `aria-*`), never kit-specific state
   classes.

## Current scope

The component classes now cover the kit v1 set — button, badge, card, alert, input, select,
textarea, checkbox, radio, dialog, dropdown, tabs, pagination, header, footer, flash messages,
table, empty state, loading indicator, toast, avatar and breadcrumb. They are emitted into a
generated project as the managed, version-stamped `frontend/src/quickscaleUi.css` (SA367) and
imported by the theme entry; no template uses them yet, because the generated shell keeps its
own classes until the base-template migration. The template tags, partials and widgets remain
the spike delivery for design-system milestone M0, and the remaining kit follows the same
pattern in step 4. The result, evidence and
per-widget effort estimate are in [ui-kit-spike.md](../docs/planning/ui-kit-spike.md).

## Tests

The default suite needs only Python:

```bash
poetry run pytest quickscale_ui/tests -q
```

The browser suite renders the comparison page and proves the keyboard pattern, axe at
WCAG 2.2 AA, and computed-style parity with shadcn. Build the scratch assets first:

```bash
cd quickscale_ui/spike
npm install
npm run build
cd ../..
poetry run pytest quickscale_ui/tests -m browser -q
```

To view the comparison page manually:

```bash
PYTHONPATH=quickscale_ui/src:quickscale_ui poetry run python -m django runserver --settings=spike.settings
```

The page is served at `/` and uses the built assets in `spike/dist/`.

## Versioning

`quickscale_ui` is versioned in lockstep with the other QuickScale packages. The managed
stylesheet carries the version stamp of the QuickScale release that rendered it; the
compatibility contract (`ui_contract`) arrives with the kit partials in step 4.
