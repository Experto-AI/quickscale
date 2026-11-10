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

The component classes cover the kit v1 set — button, badge, card, alert, input, select,
textarea, checkbox, radio, dialog, dropdown, tabs, pagination, header, footer, flash messages,
table, empty state, loading indicator, toast, avatar and breadcrumb. They are emitted into a
generated project as the managed, version-stamped `frontend/src/quickscaleUi.css` (SA367) and
imported by the theme entry; no template uses them yet, because the generated shell keeps its
own classes until the base-template migration.

The `qs_ui` tag library renders the static components — button, badge, card, alert, input,
select, textarea, checkbox, radio, pagination, header, footer and the `qs_messages` region —
plus the spike's dropdown. The remaining interactive app widgets (dialog, tabs, toast, table,
empty state, loading indicator, avatar, breadcrumb) follow the same pattern in the next step.
The result, evidence and per-widget effort estimate are in
[ui-kit-spike.md](../docs/planning/ui-kit-spike.md).

## Tags

```django
{% load qs_ui %}
{% qs_alert variant="info" %}{% qs_alert_title %}Notice{% endqs_alert_title %}{% endqs_alert %}
{% qs_label for_id="id_email" %}Email{% endqs_label %}
{% qs_input id="id_email" name="email" type="email" %}
{% qs_checkbox name="terms" %}I agree{% endqs_checkbox %}
{% qs_radio_group legend="Plan" %}
  {% qs_radio name="plan" value="pro" %}Pro{% endqs_radio %}
{% endqs_radio_group %}
{% qs_pagination %}
  {% qs_pagination_link href="?page=2" %}2{% endqs_pagination_link %}
{% endqs_pagination %}
{% qs_header %}{% qs_header_brand href="/" %}Site{% endqs_header_brand %}{% endqs_header %}
{% qs_main %}Content{% endqs_main %}
{% qs_footer %}Site{% endqs_footer %}
{% qs_messages %}
```

Every partial writes only `qs-` classes. Card, alert, radio and layout parts are nested block
tags. Native checkbox and radio inputs carry their checked state through `:checked`; island
components express the same state through Radix's `data-state` and `aria-*` attributes.

## Variants

Tags reject an unknown variant. A project adds one by declaring it in `QS_UI_EXTRA_VARIANTS` and
styling the matching class in its own CSS layer:

```python
QS_UI_EXTRA_VARIANTS = {"button": ["brand"]}
```

```css
@layer components {
  .qs-btn-brand { @apply bg-primary text-primary-foreground; }
}
```

`qs_button` and the `qs_dropdown` trigger then accept `variant="brand"`. Size modifiers such as
`qs-btn-sm` are declared separately and are never variants. When the project runs the variant sync
check, set `QS_UI_PROJECT_CSS` to its own stylesheet path; the check reads that layer together with
the kit stylesheet, so an extra variant must appear in both the declaration and the project CSS,
and an undeclared project selector fails loudly.


## Tests

The default suite needs only Python:

```bash
poetry run pytest quickscale_ui/tests -q
```

The browser suite renders the comparison page and the static component page, and proves the
keyboard patterns, axe at WCAG 2.2 AA, and computed-style parity with shadcn. Build the scratch
assets first:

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
stylesheet carries the version stamp of the QuickScale release that rendered it. The
compatibility contract (`ui_contract`) is not declared yet; it arrives with the step-4
integration that installs the kit in generated projects.
