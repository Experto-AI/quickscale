# Design System {#design-system}

> **Related docs**: [decisions.md](decisions.md) | [frontend.md](frontend.md) |
> [module_architecture.md](module_architecture.md) |
> [shared-design-system.md](../planning/shared-design-system.md) (proposal and rationale)

**Purpose:** the binding rules for how QuickScale renders components in Django templates and in
React islands. The proposal that led here, the options weighed, and the open work live in the
planning doc; this file holds only rules someone can violate, plus the Kit reference subsection
under [The QuickScale UI kit](#the-quickscale-ui-kit-ui-kit), which records the shipped names, examples and commands
those rules govern.

**Scope:** these rules bind every Django template and island a change adds or edits. The kit
and SPA retirement are present in the prepared v0.90.0 candidate; existing project-owned files
require manual adoption. The rules about behavior libraries, island runtime, and module
stylesheets bind from 2026-11-07. See the
§[Frontend Rendering Decisions](decisions.md#frontend-rendering-decisions).

## The QuickScale UI kit {#ui-kit}

**Decision (2026-11-07):** QuickScale writes and owns its UI kit, `quickscale_ui`: a package in
this monorepo (distribution name `quickscale-ui`, Django app label `quickscale_ui`; template tag
library `qs_ui` and tags `qs_<component>`, per
[naming-conventions.md](../planning/naming-conventions.md)). Modules that render templates depend on it.

- ✅ The kit is three layers on the design tokens in `design/tokens.css`: component classes
  (`.qs-btn`, `.qs-btn-primary`, `.qs-card`, …) in one stylesheet inside `@layer components`;
  template partials in the kit's `qs_ui/` template folder, exposed as custom template tags; and
  widget behavior written in Alpine.js and native HTML (`<dialog>`, `popover`, `<details>`).
- ✅ Component classes reproduce shadcn/ui's look: their class strings come from shadcn's
  component source, and Basecoat's MIT-licensed CSS MAY be copied as a starting point.
- ✅ The CSS build is Tailwind 4. Kit partials use only kit component classes, never Tailwind
  utilities, so the build never scans the installed kit package.
- ✅ The build scans the project's `templates/`, each embedded `modules/<name>/` and
  `src/islands/` through a generated `@source` list. A pip-installed module is not scanned; it
  must be embedded to install (round 10).
- ✅ Every kit component and page meets WCAG 2.2 AA: axe runs in CI and fails it on `serious`
  or `critical` findings, and every interactive widget passes its WAI-ARIA Authoring Practices
  keyboard pattern (round 10).
- ✅ Design tokens in `design/tokens.css` hold `oklch()` values under shadcn's token names,
  matching shadcn on Tailwind 4 (decided 2026-11-07). Emails resolve them to hex in Python at
  `quickscale apply` or at runtime with caching, never in the Node stage (round 11).
- ✅ `quickscale_ui` ships the kit partials and template tags. The kit stylesheet is the managed
  theme file `frontend/src/quickscaleUi.css`, rendered by `quickscale apply`/`update` under the
  managed-file hash guard ([generated_file_ownership.md](generated_file_ownership.md)) and
  imported by the theme entry; the generated shell renders its header, main region, flash
  messages and footer through the kit partials, module templates moved onto the kit (billing,
  CRM, listings, forms, auth and the blog) use them too, and the generated 404 and 500 pages
  render through the kit's card, alert and button partials.
- ✅ Layout partials (header, footer, main) style themselves with their own component classes
  (`.qs-header`, …), like every other kit partial.
- ❌ HSL-triplet or hex values in `design/tokens.css`; a hand edit to the managed kit stylesheet.
- ✅ Component states are expressed with Radix's attributes (`data-state="open"`,
  `aria-expanded`, `aria-selected`, `data-disabled`, …): Alpine widgets set the same attributes
  Radix sets in islands, and component classes style states only through those selectors
  (decided 2026-11-07, round 9).
- ❌ Kit-specific state classes (`.qs-open`, `.is-active`) or a widget that invents its own state
  mechanism.
- ✅ `quickscale_ui` is versioned in lockstep with the other QuickScale packages. Compatibility
  is `ui_contract: vN`, bumped only when the kit removes or renames a component, variant, or tag
  argument; each release supports exactly one. The managed kit stylesheet carries the version
  stamp of the package that rendered it, and `quickscale check` fails on a mismatch (round 9).
- ✅ The kit's and the generated pages' light/dark PNG references are compared only in the
  Playwright image pinned in `quickscale_ui/tests/visual/pinned_image.txt`. The image tag and the
  repository's `playwright` version are bumped together with regenerated references,
  `make ui-snapshots` is the comparison command, and `make ui-snapshots-update` is the only
  regeneration path. Hosted CI and the publish workflow run the comparison and upload the failure
  report. The generated-page lane renders a scratch project's dashboard, profile, settings and
  social pages with fixed context, including the social pages' inactive fallback and enabled
  module-backed states.
- ✅ Partial-vs-island parity covers exactly the kit React components an island reuses (currently
  `Badge` and `Button`), comparing tag, stable class set, attributes (`type` included) and text
  against the Django partials; a seeded class or state drift fails.
- ❌ A PNG reference generated or rewritten by a host browser, a pinned-image bump without
  regenerated references, or a kit React component that drifts from its partial.
- ✅ Every name the kit or a module puts in the browser carries the `qs` prefix: classes
  `qs-<component>[-<variant>]` and `qs-<module>-<thing>`, custom elements `qs-<name>`, data
  attributes `data-qs-<name>`, events `qs:<module>:<event>`, Alpine components `qs<Name>`, one
  global `window.QuickScale`. shadcn token names (`--primary`, `--radius`, …) stay unprefixed.
- ❌ daisyUI, Flowbite, Preline, Franken UI, Basecoat's JavaScript, or any other component
  library as a runtime dependency of templates.
- ❌ A second behavior library beside htmx and Alpine.js (jQuery, Basecoat JS, Flowbite JS,
  hand-rolled widget scripts).

### Kit reference

Reference, not rules: the shipped component names, tag and API surface, examples and commands
the rules above and in [Templates](#templates-templates), [Islands](#islands-islands),
[Pages and SEO](#pages-and-seo-pages-and-seo), [Behavior, forms, and caching](#behavior-forms-and-caching-behavior) and
[JavaScript failure and htmx responses](#javascript-failure-and-htmx-responses-htmx) govern. The `quickscale-ui` distribution README
is a short landing page; this subsection is the contributor reference it replaced.

#### Components and layers

The kit has three layers, each built on the project design tokens:

1. **Component classes** — `static/quickscale_ui/css/quickscale_ui.css`, in `@layer components`.
   Classes are named `qs-<component>[-<variant>]`, carry shadcn's look, and declare no colours
   or radii of their own.
2. **Template tags and partials** — the `qs_ui` tag library renders the partials under
   `templates/qs_ui/`, and the form-renderer templates under `templates/django/forms/` render
   Django forms on the same classes. Templates never write kit class names directly; a tag
   validates the variant and size and fails loudly on a typo.
3. **Widget behavior** — Alpine components in `static/quickscale_ui/js/qs-ui.js` and the theme
   preference in `static/quickscale_ui/js/qs-theme.js`, written for the `@alpinejs/csp` build.
   State is expressed through Radix's attributes (`data-state`, `data-highlighted`,
   `data-disabled`, `aria-*`), never kit-specific state classes.

The component classes cover the kit v1 set — button, badge, card, alert, input, select,
textarea, checkbox, radio, dialog, dropdown, tabs, pagination, header, footer, flash messages,
table, empty state, loading indicator, toast, avatar and breadcrumb. They are emitted into a
generated project as the managed, version-stamped `frontend/src/quickscaleUi.css` and imported
by the theme entry. The form-renderer templates and the `qs_ui` partials use them; the
generated shell renders its header, main region, flash messages and footer through those
partials, and an existing project adopts the kit shell through a project-contract step. The
result, evidence and per-widget effort estimate are in
[ui-kit-spike.md](../planning/ui-kit-spike.md).

#### Tags

```django
{% load qs_ui %}
{% qs_head %}
{% qs_page_metadata %}
{% qs_shell_head %}
{% qs_shell_scripts %}
{% qs_shell_banner %}
{% qs_icon "check" size=16 %}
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
{% qs_theme_toggle %}

{% qs_dialog trigger="Invite" title="Invite a teammate" %}
  {% qs_dialog_body %}Choose a role.{% endqs_dialog_body %}
  {% qs_dialog_footer %}{% qs_button %}Send{% endqs_button %}{% endqs_dialog_footer %}
{% endqs_dialog %}
{% qs_tabs id="settings" %}
  {% qs_tabs_list label="Settings" %}
    {% qs_tabs_trigger for_id="settings" target="general" selected=True %}General{% endqs_tabs_trigger %}
    {% qs_tabs_trigger for_id="settings" target="billing" %}Billing{% endqs_tabs_trigger %}
  {% endqs_tabs_list %}
  {% qs_tabs_content for_id="settings" target="general" selected=True %}General panel{% endqs_tabs_content %}
  {% qs_tabs_content for_id="settings" target="billing" %}Billing panel{% endqs_tabs_content %}
{% endqs_tabs %}
{% qs_toast_region %}
  {% qs_toast title="Saved" description="Your changes are live." duration=0 %}{% endqs_toast %}
{% endqs_toast_region %}
{% qs_table caption="Invoices" %}
  {% qs_table_header %}{% qs_table_row %}{% qs_table_head %}Invoice{% endqs_table_head %}{% endqs_table_row %}{% endqs_table_header %}
  {% qs_table_body %}{% qs_table_row selected=True %}{% qs_table_cell %}INV-1{% endqs_table_cell %}{% endqs_table_row %}{% endqs_table_body %}
{% endqs_table %}
{% qs_empty %}{% qs_empty_title %}No projects yet{% endqs_empty_title %}{% endqs_empty %}
{% qs_loading htmx=True %}
{% qs_avatar initials="AL" %}
{% qs_breadcrumb %}
  {% qs_breadcrumb_link href="/" %}Home{% endqs_breadcrumb_link %}
  {% qs_breadcrumb_separator %}
  {% qs_breadcrumb_page %}Settings{% endqs_breadcrumb_page %}
{% endqs_breadcrumb %}
```

Every partial writes only `qs-` classes. Card, alert, radio, dialog, tabs, table, empty-state
and layout parts are nested block tags. Native checkbox and radio inputs carry their checked
state through `:checked`; island components express the same state through Radix's `data-state`
and `aria-*` attributes.

`qs_head` renders the document head from the page's `seo` context object, built by
`quickscale_core.runtime.seo.build_seo`: title, description, canonical link, Open Graph tags, an
optional JSON-LD block and a noindex flag. The shell's `qs_shell_head` renders the pre-paint
dark-mode bootstrap on pages without an SEO head; `qs_head` emits the same fixed script on SEO
pages. `qs_shell_scripts` renders the kit's module scripts in their required order, and
`qs_shell_head` also loads the kit failure detector on every page. `qs_shell_banner` renders
the orgs module's VIEW-AS warning once at the top of the body while a superuser debug session
is active; it emits nothing and imports nothing from orgs when that module is not installed.

The generated shell calls `qs_page_metadata` before the title/SEO branch; [Pages and
SEO](#pages-and-seo-pages-and-seo) owns the classification policy it applies. Project-owned
pages classify themselves the same way:

```python
from django.views.generic import TemplateView

from quickscale_core.runtime import build_seo
from quickscale_ui.pages import PublicPageMixin


class LandingPage(PublicPageMixin, TemplateView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["seo"] = build_seo("Welcome", description="What this site offers")
        return context
```

#### Widgets

- `qs_dialog` renders a native `<dialog>` and its trigger. `showModal()` supplies the focus
  trap; the trigger's `aria-expanded` and both elements' `data-state` follow the open state,
  and closing returns focus to the trigger. The title and description render inside the dialog
  so its `aria-labelledby` and `aria-describedby` always resolve.
- `qs_tabs` renders the WAI-ARIA tabs pattern. One trigger and its panel pass `selected=True`;
  the `qsTabs` component then owns the roving tabindex, Arrow Left/Right, Home and End, and the
  active/inactive `data-state` on the trigger and panel.
- `qs_toast` renders a dismissible live-region toast. `duration` is the timeout in milliseconds
  (`0` keeps it until dismissed); the countdown pauses while the toast has pointer or keyboard
  focus. `qs_toast_region` is the fixed region the toasts stack in.
- `qs_loading` opts into htmx with `htmx=True`, which adds the `htmx-indicator` hook the kit
  stylesheet reveals while its requesting element carries `htmx-request`.
- `qs_avatar` shows an image and keeps initials for the fallback; `qsAvatar` switches to the
  fallback when the image fails. A source image needs `alt` or `label`, and the avatar element
  carries that name in both states, so the fallback does not lose it.
- `qs_dropdown` is the Alpine menu-button pattern; `qs_breadcrumb` renders the current page
  with `aria-current="page"` and hides its separators from assistive technology.
- `qs_theme_toggle` renders the light/dark toggle. Its `qsThemeToggle` component writes the
  chosen mode to `localStorage` and flips the `dark` class on `<html>` (see Dark mode below).

#### Dark mode

The design tokens already carry a `.dark` palette, and Tailwind's class strategy reads the
`dark` class on `<html>`. The preference is stored under the `qs-theme` key as an explicit
`"light"` or `"dark"`; an absent or malformed value follows the OS setting
(`prefers-color-scheme`). No cookie is set, so pages stay cache-safe.

`{% qs_head %}` on SEO pages and `{% qs_shell_head %}` on pages without an SEO head emit the
one permitted inline script: a synchronous bootstrap that applies the stored or OS preference
and sets `color-scheme` before first paint. The generated `showcase_react` shell renders
`{% qs_shell_head %}` and `{% qs_shell_scripts %}` and `{% qs_theme_toggle %}` in its header,
so one CSP hash covers every generated page. The script's hash is exposed for the project's
policy:

```python
from django.utils.csp import CSP
from quickscale_ui.settings import kit_csp_script_sources

SECURE_CSP = {
    "script-src": [CSP.SELF, *kit_csp_script_sources()],
    # …
}
```

`theme_bootstrap_hash()` returns the bare `sha256-…` value,
`theme_bootstrap_csp_sources()` the quoted CSP source, and `THEME_BOOTSTRAP_SCRIPT` is the
exact script text. Do not edit the script or the key by hand: the kit's test pins the hash, so
a changed script fails until the hash and every project policy move with it. Projects load the
kit's Alpine bundle so `{% qs_theme_toggle %}` can initialize.

#### Variants

Tags reject an unknown variant. A project adds one by declaring it in `QS_UI_EXTRA_VARIANTS`
and styling the matching class in its own CSS layer:

```python
QS_UI_EXTRA_VARIANTS = {"button": ["brand"]}
```

```css
@layer components {
  .qs-btn-brand { @apply bg-primary text-primary-foreground; }
}
```

`qs_button` and the `qs_dropdown` trigger then accept `variant="brand"`. Size modifiers such
as `qs-btn-sm` are declared separately and are never variants. When the project runs the
variant sync check, set `QS_UI_PROJECT_CSS` to its own stylesheet path; the check reads that
layer together with the kit stylesheet, so an extra variant must appear in both the declaration
and the project CSS, and an undeclared project selector fails loudly.

#### Forms

A fresh generated project points Django's form renderer at the kit in `settings/base.py`; an
existing project adds the same line, and every form rendered through Django's form API comes
out on the kit classes:

```python
FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"
```

`{{ form }}` and `{{ form.as_p }}` render labels, help text, errors, text inputs, password and
email inputs, textareas, selects, checkboxes, radio groups and file inputs with the kit
classes. The renderer owns its template engine: it resolves the kit templates first and
Django's built-in templates second, so it needs no project `TEMPLATES` configuration. Allauth's
login and signup forms render through the same path because allauth renders its fields with
`as_p`.

A field widget keeps a caller-supplied `class` after the kit class (for example
`forms.TextInput(attrs={"class": "tracking-wide"})` renders
`class="qs-input tracking-wide"`). Hidden inputs render without a kit control. `{{ field }}`
alone renders just the widget and keeps the same classes.

#### Icons

`{% qs_icon %}` inlines a vendored Lucide SVG on `currentColor`:

```django
{% qs_icon "check" %}
{% qs_icon "user" size=20 label="Account" %}
```

`size` sets the width and height (24 by default) and `stroke_width` the line weight (2 by
default). Without `label` the icon is decorative and hidden from assistive technology; with it
the icon is a named image. An unknown name raises a template error; the set is the icons the
starter theme imports from `lucide-react`, vendored under `src/quickscale_ui/icons/` from
`lucide-static` 0.563.0.

#### htmx wiring

The kit implements the design-system htmx rulebook on `django-htmx`. A fresh generated project
declares `django-htmx` and spreads `KIT_MIDDLEWARE` from `quickscale_ui.settings` into
`MIDDLEWARE`, which keeps `django_htmx.middleware.HtmxMiddleware` directly before
`quickscale_ui.middleware.QuickScaleHtmxMiddleware` and after the session, authentication and
messages middleware. An existing project adopts the same pair through a project-contract step.
The kit middleware's response handling (pending messages, login redirects, 403s) is ruled in
[JavaScript failure and htmx responses](#javascript-failure-and-htmx-responses-htmx).

```python
from quickscale_ui.htmx import fragment_response, htmx_redirect, invalid_form_response

def page(request):
    return fragment_response(request, "app/page.html", partial="results", context={...})

def save(request):
    ...
    return htmx_redirect("/app/page/")

def invalid(request):
    return invalid_form_response(request, "app/page.html", partial="form", context={...})
```

A fragment URL passes `parent_url=...`: a non-htmx request then redirects to the page that owns
the fragment, and a history-restore request gets the full page.
`static/quickscale_ui/js/qs-htmx.js` sets htmx's `responseHandling` table, and
`quickscale_ui.testing.htmx_request` sends the headers a browser's htmx sends from tests.

A generated project's `templates/base.html` loads the Django-shipped htmx build, the theme's
`assets/alpine.js` entry, and the kit's `qs-htmx.js`, `qs-ui.js` and `qs-boot.js` modules in
that order. `django_htmx` must be in `INSTALLED_APPS` so staticfiles serves the htmx build;
`qs-ui.js` registers the kit's Alpine components against the global the theme entry exposes,
and `qs-boot.js` starts Alpine after that registration. A project that loads the components
without the boot module renders the widget markup but never initializes it.

`static/quickscale_ui/js/qs-csrf.js` fills htmx's `X-CSRFToken` header from the page's
`meta[name="csrf-token"]` tag or, when it is absent, the `csrftoken` cookie.
`{% qs_shell_head %}` renders that meta on pages the public caching helper cannot serve, so a
cached page carries no token while an ordinary page still works with
`CSRF_COOKIE_HTTPONLY = True`; the script skips safe methods and keeps a caller-supplied
header. Load it after htmx on pages that make non-GET htmx requests; the browser suite proves
that a POST carrying its header passes Django's CSRF check and that the same POST without the
header is rejected.

#### Public caching (reference)

`quickscale_ui.cache` implements the two-switch public caching ruled in
[Behavior, forms, and caching](#behavior-forms-and-caching-behavior), which owns the header semantics:

```python
from quickscale_ui.cache import PublicCacheMixin, public_cache

@public_cache
def blog_index(request):
    ...

class SocialPage(PublicCacheMixin, TemplateView):
    ...
```

#### Failure detection (reference)

`static/quickscale_ui/js/qs-errors.js` is the kit's failure-detection script. Load it as a
module on every page. It reports uncaught errors, unhandled rejections,
`securitypolicyviolation` events and htmx `responseError`/`sendError` failures to the project's
report endpoint and sets `data-qs-ready` on `<html>` once the handlers are installed, so a
synthetic check can alert on a page that never becomes ready. The failure policy is ruled in
[JavaScript failure and htmx responses](#javascript-failure-and-htmx-responses-htmx).

Mount the report view and point the document at it:

```python
# urls.py
path("", include("quickscale_ui.urls")),
```

```django
<html data-qs-report-url="{% url 'quickscale_ui:csp_report' %}">
```

The endpoint accepts the kit's JSON reports, the legacy CSP `application/csp-report` format and
the Reporting API `application/reports+json` format; the rule in [JavaScript failure and htmx
responses](#javascript-failure-and-htmx-responses-htmx) owns the accepted envelopes, the
16-container-level depth bound, the field policy and the decoder's accepted nonstandard numeric
extensions. It rejects the wrong method, content type, shape, an unknown kit field or an
oversized body, and logs each report to the `quickscale_ui.reporting` logger; connect that logger
to the project's error tracker. Reports carry an allowlisted payload with bounded text and a
token-stripped path — never the full URL, query string or an email address — and one request logs
at most ten entries. Every Reporting API entry is shape-validated first, but only the ten logged
entries are normalized; excess entries are counted for the dropped-report summary without being
sanitized. The fixed-window throttle counts one request per budget slot regardless of
how many entries the body carries: signed-in requests share a budget per user and anonymous
requests one per client IP, and the 61st request in a 60-second window answers `429` with
`Retry-After`. The throttle counts the budget atomically on Django's Redis cache; without Redis
it keeps the per-client budget in the kit's migrated `ClientReportBudget` table with one atomic
update, so concurrent workers cannot overshoot it and cache pressure cannot evict an active
budget. The kit migration creates that table, so the project's normal `migrate` applies it. The
generated project's JSON log formatter applies the same token and email redaction to every
record. A `report-to` directive in `SECURE_CSP` also needs the project's `Reporting-Endpoints`
header (for example `qs-csp="/csp-report/"`); the legacy `report-uri` directive needs no extra
header.

Islands call `islandFailed(element, error)` from their mount helper when mounting throws; the
element gets `data-state="error"` and a visible kit alert. htmx failures replace the page with
the server's error page only when a page-targeted request answers HTML 5xx; a
fragment-targeted HTML 5xx keeps the page and shows the alert in place, and any other
failure shows the alert. A request whose element an overlapping swap detaches before its
failure arrives still reports through a listener armed on that element at request time.

#### Islands (reference example)

A module declares each custom-element island in its manifest as a `{tag, entry}` pair (the
declaration rules are in [Islands](#islands-islands)):

```yaml
islands:
  - tag: qs-blog-plan-picker
    entry: islands/plan_picker.tsx
```

Render the element from a template and pass its props as a mapping:

```django
{% load qs_ui %}
{% qs_island tag="qs-blog-plan-picker" props=plan_picker_props %}
```

The tag writes the custom element with the JSON `data-qs-props` payload and `x-ignore`, so
Alpine leaves the island's subtree to React. Mount-failure handling is in Failure detection
(reference) above.

#### Tests and versioning (reference)

The default suite needs only Python:

```bash
poetry run pytest quickscale_ui/tests -q
```

The browser suite renders the comparison page and the component page, and proves the keyboard
patterns, axe at WCAG 2.2 AA, and computed-style parity with shadcn. Build the scratch assets
first:

```bash
cd quickscale_ui/spike
npm install
npm run build
cd ../..
poetry run pytest quickscale_ui/tests -m browser -q
```

The failure-detection checks load `qs-errors.js` directly and need no scratch build:

```bash
poetry run pytest quickscale_ui/tests/test_error_detection_browser.py -m browser -q
```

To view the comparison page manually:

```bash
PYTHONPATH=quickscale_ui/src:quickscale_ui poetry run python -m django runserver --settings=spike.settings
```

The page is served at `/` and uses the built assets in `spike/dist/`.

Generated projects declare the bounded `quickscale-ui` pin and install `quickscale_ui` in
`INSTALLED_APPS`; every module whose templates load `qs_ui` declares the kit as a dependency.
Every module manifest declares the compatibility contract `ui_contract: v1` (the lockstep rule
above owns bumps); a module that omits it or names another contract fails generation.

## Templates {#templates}

- ✅ A module or theme template renders a component (button, card, badge, alert, form field,
  dialog, dropdown, tabs, pagination, header, footer, flash message) only through the kit's
  `qs_<component>` template tags.
- ✅ Kit components are custom template tags in the kit's tag library, named `qs_<component>`
  (`{% qs_button %}…{% endqs_button %}`, `{% qs_icon %}`, `{% qs_island %}`): Django does not
  namespace tag names by library, so the prefix is on each tag. They validate variant
  names and fail loudly, and pass `hx-*`/`x-*` attributes through one shared `attrs` argument.
  Django template partials (`{% partialdef %}`) render htmx fragments; plain `{% include %}` is
  used only for leaf parts (icons).
- ✅ Downstream projects customize pages through `base.html`'s named blocks and normal template
  overriding. Navigation is a project-owned template; installing a module means adding its link
  by hand. A module that wants a header action documents the markup the project adds by hand
  (round 12).
- ❌ A module that adds nav entries or header markup (through a slot, a setting, or its manifest);
  a `qs_slot` tag.
- ✅ Variant classes are named `.qs-<component>-<variant>`; size modifiers (`.qs-btn-sm`) are a
  separately declared list per tag. A test checks that the kit CSS variant selectors equal each
  tag's allowed variants, project variants included (round 12).
- ✅ A project adds variants only through `QS_UI_EXTRA_VARIANTS = {"button": ["brand"]}` plus the
  classes in its own CSS layer (round 12).
- ❌ A tag that accepts an undeclared variant; a project override of a kit partial only to add a
  variant.
- ❌ django-cotton, django-components, Jinja2 macros, or a registry API for extending pages.
- ✅ Tailwind utilities MAY be used in templates for layout and spacing.
- ✅ A module stylesheet carries content styling only (for example the blog's rendered-Markdown prose).
- ❌ A component class name (`.qs-btn`, `.qs-card`, …) or a third-party kit class written directly in a
  module template.
- ❌ A module stylesheet that styles buttons, cards, forms, alerts, navigation, or page chrome.

## Islands {#islands}

- ✅ A module declares each island in its manifest's `islands:` field (a `qs-<module>-`
  custom-element tag plus its module-relative entry file) and renders it through
  `{% qs_island tag=... props=... %}`; `quickscale check` refuses a duplicate tag across
  installed modules and an entry file that does not resolve inside its module.
- ✅ The generator writes the managed `frontend/src/quickscaleIslands.ts` registry and one Vite
  shim per declared island; a page loads only its own island entry through `django-vite`, so a
  page without an island requests no island bundle.
- ✅ A widget beyond what Alpine.js covers ships as an island: a custom element, rendering in
  light DOM, with React inside.
- ✅ Island components are the **QuickScale UI React components** ("kit React components"):
  Radix primitives styled with the `quickscale_ui` component classes, seeded from shadcn. They are
  the React half of `quickscale_ui`, not a separate kit, so templates and islands share one set of
  classes. We own these files; Radix is upgraded through npm (round 11).
- ❌ Pulling shadcn upstream updates or using the shadcn CLI on kit React components.
- ✅ Indexable text is rendered by the template, never only by an island.
- ✅ Island props are plain dicts from the page's selector or service. An island that loads or
  saves data after render calls a module-internal endpoint on a sanctioned JSON base
  ([decisions.md](decisions.md#json-api-endpoint-base-contract)) that validates input with a
  Django form and returns the same selector output (round 10).
- ❌ A DRF serializer or the opt-in public API as an island's data source.
- ❌ Shadow DOM for islands.
- ❌ Preact, Lit, or another island runtime beside React.
- ❌ An island component that keeps shadcn's own `cva` class strings for a component the kit
  defines.

## Pages and SEO {#pages-and-seo}

- ✅ A public view passes a `seo` context object (title, description, canonical, image,
  JSON-LD), built by one core helper; the head partial reads only that object.
- ✅ A public canonical is built through `absolute_public_url` from
  `quickscale_core.runtime` with a relative location: with `QS_SITE_BASE_URL`
  set, the configured origin wins on every host, and an already-absolute URL
  stays unchanged, so a request-built absolute canonical still names the
  request host. Without the setting, the request builds the absolute URL,
  and a location without a request stays unchanged. The setting, validation,
  and redirect rules are in [decisions.md §Runtime Settings Facade](./decisions.md#runtime-settings-facade).
- ✅ A model with public pages MAY offer `get_seo()`; the view and the sitemap both call it, so
  page and sitemap data come from one place.
- ✅ A view classifies its page through the kit's `PublicPageMixin` (public), `NoIndexPageMixin`
  (deliberately excluded), or a `page_classification` context value; project-owned pages classify
  themselves the same way.
- ✅ Logged-in views are noindex: they use `NoIndexPageMixin`, or pass a `default_seo` object.
- ❌ A page classified public rendered without `seo`: the shell's package-owned
  `{% qs_page_metadata %}` policy raises instead of rendering a title-only document. A
  classification that contradicts the `seo` object's own `noindex` flag is likewise a template
  error.
- ✅ A page with neither a classification nor a usable `seo` object renders explicit noindex
  metadata until its owner classifies it; a module page that lacks usable metadata adopts its
  own classification in its module's task. A non-empty `seo` object without a classification is
  the existing public compatibility path, so the Blog and Listings views remain indexable until
  they adopt one.
- ✅ The SEO head partial is the `{% qs_head %}` tag; the shell applies the classification policy
  through `{% qs_page_metadata %}` before that branch. `qs_head` emits the dark-mode bootstrap on
  SEO pages, and `{% qs_shell_head %}` emits the same fixed bootstrap on pages without an SEO
  head (round 12).
- ❌ SEO meta tags, `hreflang`, or JSON-LD emitted anywhere but `{% qs_head %}`; the shell-owned
  `csrf-token` meta and the policy hook's `robots` classification tag are runtime wiring, not
  per-page SEO metadata.
- ✅ URLs in the default language carry no language prefix; when a second language is added,
  only it gets one (`i18n_patterns` with `prefix_default_language=False`).
- ❌ A change that moves an existing public URL without a 301 from the old one.

## Behavior, forms, and caching {#behavior}

Decided 2026-11-07 (seventh round); rationale in
[shared-design-system.md](../planning/shared-design-system.md) § 4, indexed by the § 7 decision
log.

- ✅ Navigation between pages is an ordinary page load; htmx is used for partial updates.
- ❌ `hx-boost`: it keeps the old `<head>`, so per-page island scripts and analytics page views
  do not run.
- ✅ Generated projects send a strict Content Security Policy through Django's built-in CSP
  support: `script-src 'self'` plus the hash of the dark-mode bootstrap script; `style-src`
  allows `'unsafe-inline'` (Radix injects `<style>` inside islands); extra origins come from
  settings; `img-src` adds the exact origin of the effective public media base (the storage
  adapter projects the cloud `public_base_url` as the neutral `PUBLIC_MEDIA_URL` setting, and an
  absolute `MEDIA_URL` is the local fallback) beside `'self'` and `data:`, and a bracketed IPv6
  public media host or an invalid port is refused because a browser cannot express it as a CSP
  host source; under `DEBUG` the policy is report-only.
- ✅ Alpine.js is the `@alpinejs/csp` build. Component logic lives in `Alpine.data()` components
  in JS files; attributes reference them by name.
- ❌ Inline `<script>` other than the dark-mode bootstrap; `hx-on` handlers; JS expressions in
  Alpine attributes beyond what the CSP build accepts; `style=""` attributes in templates.
- ✅ Django forms render through the project `FORM_RENDERER`, whose field templates are built on
  the kit's partials, so `{{ form }}` and allauth forms come out styled.
- ❌ django-crispy-forms, django-widget-tweaks, or per-field classes written in templates.
- ✅ Pages are cache-safe: a page is cacheable only if it is the same for every anonymous
  visitor and makes only GET requests. htmx requests are never served from the page cache. A page with a POST form, the logged-in header, or flash
  messages is never cached. The shell renders a `meta[name="csrf-token"]` on pages the public
  caching helper cannot serve, so a cached page carries no token; a static kit script copies
  that meta token, or the CSRF cookie when no meta is present, into htmx's `X-CSRFToken` header.
- ✅ Public caching is off by default. `QS_PUBLIC_CACHING` turns it on, and a view is public only
  when it also carries the kit's marker (`quickscale_ui.cache.public_cache` or
  `PublicCacheMixin`). A marked view sends `Cache-Control: public, max-age=300,
  stale-while-revalidate=86400` only to a 200 GET or HEAD response for an anonymous request with
  no session cookie, no pending messages, no htmx request, no CSRF-token use, no cookie set by
  the response, and a path outside `/orgs/` and the app area (`/accounts/`, `/admin/`,
  `/dashboard/`, `/profile/`, `/settings/`); every other response sends `private, no-store`,
  including a response that carries an explicit `no-cache`, `private` or `no-store` header of
  its own.
- ❌ A CSRF-form page marked public, or per-user content (user menu, messages, CSRF token) in a
  response marked cacheable.

## JavaScript failure and htmx responses {#htmx}

Decided 2026-11-09 (round 12); full rule text in
[shared-design-system.md](../planning/shared-design-system.md) § 7, "htmx rulebook" and "Server
HTML is the page".

- ✅ Public pages carry their content, links, and filter and pagination URLs in the
  server-rendered HTML; filters are GET forms enhanced with `hx-get`.
- ❌ Widget fallbacks (carousel-as-list, dialog-as-link, tabs-as-`<details>`). An island that
  needs JS by nature shows only a one-line `<noscript>` message.
- ✅ JS failures are detected: CI runs a JS-off test over public URLs, a JS-on test that fails on
  uncaught exceptions, console errors and CSP violations, and a check that every script and
  stylesheet URL returns 200. Production reports JS errors and CSP violations, one global htmx
  error handler reports and shows "Something went wrong, reload", islands show a visible error
  state on mount failure, and kit JS sets `data-qs-ready` on `<html>`. Fresh generated projects
  load the kit script as a module on every page, mount the kit's `/csp-report/` view, prove both
  with the browser checks, and keep the report-only policy in development. Reports carry an
  allowlisted payload with a token-stripped path, the endpoint accepts only UTF-8 JSON nested at
  most 16 container levels in one of three envelopes — the kit JSON object with a string `kind`
  and allowlisted scalar fields, the legacy CSP object whose `csp-report` value is an object, or
  a non-empty Reporting API array of objects each carrying a `body` object — validates scalar
  values in its known fields (malformed JSON, deeper input, an unknown kit field or a structured
  validated field is a bad request; unknown browser extension fields are dropped), accepts the standard-library
  decoder's `NaN`, `Infinity` and `-Infinity` numeric extensions and bounds them to `0` in integer
  fields, validates every Reporting API entry before normalizing and logging a bounded entry count
  behind a per-client budget counted atomically on each shipped
  cache selection (one request per budget slot regardless of batch size; per user when signed in,
  per client IP when anonymous), and the generated JSON log formatter redacts token and email
  shapes before any handler writes them.
- ❌ A silent no-op on an htmx error.
- ✅ htmx responses use the `quickscale_ui` helpers on `django-htmx`: `HX-Redirect` after a
  completing submit; fragments for inline actions; messages out-of-band into `#qs-messages` via
  middleware, held back on an `HX-Redirect` or a bodyless response; a login redirect on an htmx
  request becomes `HX-Redirect` to login with `?next=` from `HX-Current-URL`, refused with 400
  when that header is missing; 403 sends `HX-Reswap: none` and `HX-Push-Url: false` with an
  out-of-band permission message, and the kit response table ignores a 403 response's title
  so a denial never replaces the page title or pushes its URL; invalid forms re-render with
  422; a page-targeted HTML 5xx replaces the body while a fragment-targeted HTML 5xx keeps
  the page and shows the visible error message, as other 4xx do. A fresh generated project declares `django-htmx`, installs
  `HtmxMiddleware` followed by the kit middleware after the session, authentication and messages
  middleware, and renders the shell's single `#qs-messages` region.
- ✅ Same-page fragments use the page URL and a `{% partialdef %}`; shared or lazy fragments get
  their own sub-path URL named `qs_<module>:<thing>_fragment`, which redirects non-htmx requests to
  its parent page. History-restore requests (`HX-History-Restore-Request`) always get the full
  page. A fragment response is never public-cached: it sends
  `Vary: HX-Request, HX-History-Restore-Request` — every request field that selects between the
  fragment and the full page — and the public caching helper keeps every htmx request
  `private, no-store`. A full-page response from the same helper sends the same header; its
  non-htmx response carries the public header when the view is marked and the response is
  eligible under the caching rule above (an explicit `no-cache` response stays
  `private, no-store`). A caller that renders its own plain branch keeps `Vary: HX-Request` on
  that branch alone: a history-restore request is an htmx request, so it reaches the fragment
  helper and receives both fields.
- ✅ `hx-push-url="true"` only for shareable state (filters, search, pagination, real tabs), whose
  URLs return the full page when loaded directly; `hx-replace-url` only for live-typing inputs.
- ❌ `HX-Location`; `HX-Trigger` + JS toasts for messages; redirecting a logged-in user to login
  on 403; `_partials` URL prefixes or `?fragment=` parameters; `hx-select` on heavy pages; htmx
  calling JSON endpoints or islands calling fragment URLs; per-module htmx conventions.
