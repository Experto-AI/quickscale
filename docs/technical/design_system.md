# Design System {#design-system}

> **Related docs**: [decisions.md](decisions.md) | [frontend.md](frontend.md) |
> [module_architecture.md](module_architecture.md) |
> [shared-design-system.md](../planning/shared-design-system.md) (proposal and rationale)

**Purpose:** the binding rules for how QuickScale renders components in Django templates and in
React islands. The proposal that led here, the options weighed, and the open work live in the
planning doc; this file holds only rules someone can violate.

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
- ✅ A model with public pages MAY offer `get_seo()`; the view and the sitemap both call it, so
  page and sitemap data come from one place.
- ✅ A view classifies its page through the kit's `PublicPageMixin` (public), `NoIndexPageMixin`
  (deliberately excluded), or a `page_classification` context value; project-owned pages classify
  themselves the same way.
- ✅ Logged-in views are noindex: they use `NoIndexPageMixin`, or pass a `default_seo` object.
- ❌ A page classified public rendered without `seo`: the shell's package-owned
  `{% qs_page_metadata %}` policy raises instead of rendering a title-only document.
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
  allowlisted payload with a token-stripped path, the endpoint logs a bounded entry count behind a
  per-IP throttle, and the generated JSON log formatter redacts token and email shapes before any
  handler writes them.
- ❌ A silent no-op on an htmx error.
- ✅ htmx responses use the `quickscale_ui` helpers on `django-htmx`: `HX-Redirect` after a
  completing submit; fragments for inline actions; messages out-of-band into `#qs-messages` via
  middleware, held back on an `HX-Redirect` or a bodyless response; a login redirect on an htmx
  request becomes `HX-Redirect` to login with `?next=` from `HX-Current-URL`, refused when that
  header is missing; 403 sends `HX-Reswap: none` and an
  out-of-band permission message; invalid forms re-render with 422; 5xx replaces the body; other
  4xx show the visible error message. A fresh generated project declares `django-htmx`, installs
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
