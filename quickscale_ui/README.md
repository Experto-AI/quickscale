# quickscale-ui

The QuickScale UI kit: the templates-first component layer shared by Django templates and
React islands.

The kit has three layers, each built on the project design tokens:

1. **Component classes** — `static/quickscale_ui/css/quickscale_ui.css`, in
   `@layer components`. Classes are named `qs-<component>[-<variant>]` and carry shadcn's
   look. The stylesheet declares no colours or radii of its own.
2. **Template tags and partials** — the `qs_ui` tag library renders the partials under
   `templates/qs_ui/`, and the form renderer templates under `templates/django/forms/` render
   Django forms on the same classes. Templates never write kit class names directly; a tag
   validates the variant and size and fails loudly on a typo.
3. **Widget behavior** — Alpine components in `static/quickscale_ui/js/qs-ui.js` and the theme
   preference in `static/quickscale_ui/js/qs-theme.js`, written
   for the `@alpinejs/csp` build. State is expressed through Radix's attributes
   (`data-state`, `data-highlighted`, `data-disabled`, `aria-*`), never kit-specific state
   classes.

## Current scope

The component classes cover the kit v1 set — button, badge, card, alert, input, select,
textarea, checkbox, radio, dialog, dropdown, tabs, pagination, header, footer, flash messages,
table, empty state, loading indicator, toast, avatar and breadcrumb. They are emitted into a
generated project as the managed, version-stamped `frontend/src/quickscaleUi.css` (SA367) and
imported by the theme entry. The form renderer templates and the `qs_ui` partials use them; the
generated shell renders its header, main region, flash messages and footer through those partials.

The `qs_ui` tag library renders the kit v1 set. The static components cover button, badge, card,
alert, input, select, textarea, checkbox, radio, pagination, header, footer and the
`qs_messages` region; the interactive widgets cover dialog, dropdown, tabs and toast; the app set
covers table, empty state, loading indicator, avatar and breadcrumb. The generated shell and every
migrated module page use them, and an existing project adopts the kit shell through the
`sa376b-kit-base-shell-form-renderer` contract step. The result, evidence and per-widget effort
estimate are in [ui-kit-spike.md](../docs/planning/ui-kit-spike.md).

## Tags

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

Every partial writes only `qs-` classes. Card, alert, radio, dialog, tabs, table, empty-state and
layout parts are nested block tags. Native checkbox and radio inputs carry their checked state
through `:checked`; island components express the same state through Radix's `data-state` and
`aria-*` attributes.

`qs_head` renders the document head from the page's `seo` context object, built by
`quickscale_core.runtime.seo.build_seo`: title, description, canonical link, Open Graph tags, an
optional JSON-LD block and a noindex flag. The shell's `qs_shell_head` renders the pre-paint
dark-mode bootstrap on pages without an SEO head; `qs_head` emits the same fixed script on SEO
pages. A public page without the object is a template error; a noindex page may omit the title.
SEO meta tags are emitted nowhere else; the shell's `csrf-token` meta is runtime wiring.
`qs_shell_scripts` renders the kit's module scripts in their required order, and `qs_shell_head`
also loads the kit failure detector on every page. `qs_shell_banner` renders the orgs module's
VIEW-AS warning once at the top of the body while a superuser debug session is active; it emits
nothing and imports nothing from orgs when that module is not installed.

The generated shell calls `qs_page_metadata` before the title/SEO branch. It is the
page-classification policy: a page classified with `PublicPageMixin` (or a
`page_classification: "public"` context value) must pass a `seo` object; a page classified with
`NoIndexPageMixin`, or one with no usable `seo` object, renders
`<meta name="robots" content="noindex">` instead of an accidentally indexable title-only
document; and a classification that contradicts the object's own `noindex` flag is a template
error. A non-empty `seo` object without a classification keeps the existing public behavior, so
the Blog and Listings views remain indexable until they adopt a classification. The starter
landing page is public, the starter profile and settings pages are noindex, and a module page
without usable metadata remains noindex until its own adoption; Blog and Listings already supply
indexable SEO. Project-owned pages classify themselves the same way:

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

## Widgets

- `qs_dialog` renders a native `<dialog>` and its trigger. `showModal()` supplies the focus trap;
  the trigger's `aria-expanded` and both elements' `data-state` follow the open state, and closing
  returns focus to the trigger. The title and description render inside the dialog so its
  `aria-labelledby` and `aria-describedby` always resolve.
- `qs_tabs` renders the WAI-ARIA tabs pattern. One trigger and its panel pass `selected=True`; the
  `qsTabs` component then owns the roving tabindex, Arrow Left/Right, Home and End, and the
  active/inactive `data-state` on the trigger and panel.
- `qs_toast` renders a dismissible live-region toast. `duration` is the timeout in milliseconds
  (`0` keeps it until dismissed); the countdown pauses while the toast has pointer or keyboard
  focus. `qs_toast_region` is the fixed region the toasts stack in.
- `qs_loading` opts into htmx with `htmx=True`, which adds the `htmx-indicator` hook the kit
  stylesheet reveals while its requesting element carries `htmx-request`.
- `qs_avatar` shows an image and keeps initials for the fallback; `qsAvatar` switches to the
  fallback when the image fails. A source image needs `alt` or `label`, and the avatar element
  carries that name in both states, so the fallback does not lose it.
- `qs_dropdown` is the spike's Alpine menu-button pattern; `qs_breadcrumb` renders the current page
  with `aria-current="page"` and hides its separators from assistive technology.
- `qs_theme_toggle` renders the light/dark toggle. Its `qsThemeToggle` component writes the chosen
  mode to `localStorage` and flips the `dark` class on `<html>`; see [Dark mode](#dark-mode).

## Dark mode

The design tokens already carry a `.dark` palette, and Tailwind's class strategy reads the `dark`
class on `<html>`. The preference is stored under the `qs-theme` key as an explicit `"light"` or
`"dark"`; an absent or malformed value follows the OS setting (`prefers-color-scheme`). No cookie
is set, so pages stay cache-safe.

`{% qs_head %}` on SEO pages and `{% qs_shell_head %}` on pages without an SEO head emit the one
permitted inline script: a synchronous bootstrap that applies the stored or OS preference and sets
`color-scheme` before first paint. The generated `showcase_react` shell renders
`{% qs_shell_head %}` and `{% qs_shell_scripts %}` and `{% qs_theme_toggle %}` in its header, so
one CSP hash covers every generated page. The script's hash is exposed for the project's policy:

```python
from django.utils.csp import CSP
from quickscale_ui.settings import kit_csp_script_sources

SECURE_CSP = {
    "script-src": [CSP.SELF, *kit_csp_script_sources()],
    # …
}
```

`theme_bootstrap_hash()` returns the bare `sha256-…` value, `theme_bootstrap_csp_sources()` the
quoted CSP source, and `THEME_BOOTSTRAP_SCRIPT` is the exact script text. Do not edit the script or
the key by hand: the kit's test pins the hash, so a changed script fails until the hash and every
project policy move with it. Projects load the kit's Alpine bundle so `{% qs_theme_toggle %}` can
initialize.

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

## Forms

A fresh generated project points Django's form renderer at the kit in `settings/base.py`; an
existing project adds the same line, and every form rendered through Django's form API comes out
on the kit classes:

```python
FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"
```

`{{ form }}` and `{{ form.as_p }}` render labels, help text, errors, text inputs, password and
email inputs, textareas, selects, checkboxes, radio groups and file inputs with the kit classes.
The renderer owns its template engine: it resolves the kit templates first and Django's built-in
templates second, so it needs no project `TEMPLATES` configuration. Allauth's login and signup
forms render through the same path because allauth renders its fields with `as_p`.

A field widget keeps a caller-supplied `class` after the kit class (for example
`forms.TextInput(attrs={"class": "tracking-wide"})` renders `class="qs-input tracking-wide"`).
Hidden inputs render without a kit control. `{{ field }}` alone renders just the widget and keeps
the same classes.

## Icons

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

## htmx

The kit implements the design-system htmx rulebook on `django-htmx`. A fresh generated project
declares `django-htmx` and spreads `KIT_MIDDLEWARE` from `quickscale_ui.settings` into
`MIDDLEWARE`, which keeps `django_htmx.middleware.HtmxMiddleware` directly before
`quickscale_ui.middleware.QuickScaleHtmxMiddleware` and after the session, authentication and
messages middleware. An existing project adopts the same pair (the
`sa378b-htmx-middleware-v2` contract step). The kit middleware swaps
pending messages out-of-band into `#qs-messages`, turns a login redirect on an htmx request
into `HX-Redirect` with `?next=` from `HX-Current-URL`, and turns a 403 into `HX-Reswap: none`
plus an out-of-band permission message. A login redirect without `HX-Current-URL` is refused
with 400 rather than guessing a target, and a bodyless response keeps its messages for the next
page.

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
the fragment, and a history-restore request gets the full page. `static/quickscale_ui/js/qs-htmx.js`
sets htmx's `responseHandling` table, and `quickscale_ui.testing.htmx_request` sends the headers
a browser's htmx sends from tests.

A generated project's `templates/base.html` loads the Django-shipped htmx build, the theme's
`assets/alpine.js` entry, and the kit's `qs-htmx.js`, `qs-ui.js` and `qs-boot.js` modules in that
order. `django_htmx` must be in `INSTALLED_APPS` so staticfiles serves the htmx build; `qs-ui.js`
registers the kit's Alpine components against the global the theme entry exposes, and `qs-boot.js`
starts Alpine after that registration. A project that loads the components without the boot module
renders the widget markup but never initializes it.

`static/quickscale_ui/js/qs-csrf.js` fills htmx's `X-CSRFToken` header from the page's
`meta[name="csrf-token"]` tag or, when it is absent, the `csrftoken` cookie. `{% qs_shell_head %}`
renders that meta on pages the public caching helper cannot serve, so a cached page carries no
token while an ordinary page still works with `CSRF_COOKIE_HTTPONLY = True`; the script skips safe
methods and keeps a caller-supplied header. Load it after htmx on pages that make non-GET htmx
requests; the browser suite proves that a POST carrying its header passes Django's CSRF check and
that the same POST without the header is rejected.

## Public caching

`quickscale_ui.cache` implements the design system's two-switch public caching. The project
setting `QS_PUBLIC_CACHING` is off by default; when it is on, a view must also carry the marker:

```python
from quickscale_ui.cache import PublicCacheMixin, public_cache

@public_cache
def blog_index(request):
    ...

class SocialPage(PublicCacheMixin, TemplateView):
    ...
```

A marked view sends `Cache-Control: public, max-age=300, stale-while-revalidate=86400` only to a
200 `GET`/`HEAD` response for an anonymous request with no session cookie, no pending messages,
no htmx request, no CSRF-token use and no cookie set by the response. Every other response
receives `Cache-Control: private, no-store`, and paths under the org, account, admin, dashboard,
profile and settings prefixes are never public. Mark only pages whose HTML is the same for every
anonymous visitor and which make only GET requests; a page with a CSRF-token form is never
marked.

## Failure detection

`static/quickscale_ui/js/qs-errors.js` is the kit's P10 detection script. Load it as a module on
every page. It reports uncaught errors, unhandled rejections, `securitypolicyviolation` events
and htmx `responseError`/`sendError` failures to the project's report endpoint, shows the
visible "Something went wrong, reload the page and try again." alert on htmx failures, gives
islands a visible mount-failure state and sets `data-qs-ready` on `<html>` once the handlers are
installed, so a synthetic check can alert on a page that never becomes ready. Each report carries
a token-stripped path, never the full URL.

Mount the report view and point the document at it:

```python
# urls.py
path("", include("quickscale_ui.urls")),
```

```django
<html data-qs-report-url="{% url 'quickscale_ui:csp_report' %}">
```

The endpoint accepts the kit's JSON reports, the legacy CSP `application/csp-report` format and
the Reporting API `application/reports+json` format, rejects the wrong method, content type,
shape, an unknown kit field or an oversized body, and logs each report to the
`quickscale_ui.reporting` logger; connect that logger to the project's error tracker. Reports
carry an allowlisted payload with bounded text and a token-stripped path — never the full URL,
query string or an email address — one request logs at most ten entries, and a cache-backed
per-IP (or per-user) throttle answers `429` past 60 reports a minute. The generated project's
JSON log formatter applies the same token and email redaction to every record. A `report-to`
directive in `SECURE_CSP` also needs the project's `Reporting-Endpoints` header (for example
`qs-csp="/csp-report/"`); the legacy `report-uri` directive needs no extra header.

Islands call `islandFailed(element, error)` from their mount helper when mounting throws; the
element gets `data-state="error"` and a visible kit alert. htmx failures replace the page with
the server's error page on a 5xx and show the alert on any other failure.

## Islands

A module declares each custom-element island in its manifest as a `{tag, entry}` pair:

```yaml
islands:
  - tag: qs-blog-plan-picker
    entry: islands/plan_picker.tsx
```

The tag must be a lowercase custom-element name carrying the module's
`qs-<module>-` stem, and `entry` is the module-relative file that registers the
element. `quickscale check` refuses a malformed tag, a tag another installed
module already declares, and an entry that does not resolve to a file inside
the module.

Render the element from a template and pass its props as a mapping:

```django
{% load qs_ui %}
{% qs_island tag="qs-blog-plan-picker" props=plan_picker_props %}
```

The tag writes the custom element with the JSON `data-qs-props` payload and
`x-ignore`, so Alpine leaves the island's subtree to React. When the island's
mount throws, call `islandFailed(element, error)`; the element gets
`data-state="error"` and the visible kit alert.

## Tests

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

## Versioning

`quickscale_ui` ships as the `quickscale-ui` distribution, versioned in lockstep with the other
QuickScale packages. Generated projects declare the bounded `quickscale-ui` pin and install
`quickscale_ui` in `INSTALLED_APPS`; every module whose templates load `qs_ui` declares the kit as a
dependency. The managed stylesheet carries the version stamp of the QuickScale release that
rendered it. Every module manifest declares the compatibility contract `ui_contract: v1`; a module
that omits it or names another contract fails generation, and `quickscale check` fails while the
managed stylesheet's stamp differs from the installed `quickscale-ui` version.
