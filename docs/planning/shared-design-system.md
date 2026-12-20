# Shared design system: one look for templates and islands

Status: direction adopted 2026-11-07. The binding rules live in `decisions.md` (Frontend
Rendering Decisions, SA241, rewritten), [design_system.md](../technical/design_system.md), and
[module_architecture.md](../technical/module_architecture.md#module-implementation-checklist);
this doc is the rationale, the implementation plan, and the open work. Scheduled in the
[roadmap](../technical/roadmap.md) (SA363–SA397; status in section 7, "Open"); steps 1–3, 9, M2
and M4 shipped, and M5 is next (the roadmap owns the next item). Written 2026-11-06 on `v90` at `d3a17a6b`,
restructured 2026-11-07 around a **templates-first base** after a read of the bap-web and
experto-ai-web sources; the earlier prerender-centric plan is in reserve (section 9).

In short: every page, public and logged-in, is a Django template on owned kit partials
(`quickscale_ui` kit, CSS component classes with shadcn's look, Tailwind 4), with htmx/Alpine for
interactivity and React + shadcn only inside custom-element islands. The SPA is retired in one
breaking release. All module logic lives in services; the API is an optional thin adapter. There
are two frontend options, `standard` (this doc) and `headless` (API only,
[headless-theme.md](headless-theme.md)). Section 7 lists every decision.

**How to read this doc:** sections 1–3 describe the problem. Section 4 is the base we iterate on,
and section 5 its implementation steps. Section 6 is the status of what the base solves, partly
solves, and does not solve: start there to keep refining. Section 7 is the decision log and the open questions, and
section 8 what changes for module authors. Reserve, rejected, and parked options are in
section 9.

## 1. Problem

The problem and inventory in sections 1–3 describe the pre-M2 baseline of 2026-11-06,
not a fresh project from the prepared v0.90.0 candidate. That candidate renders pages as
Django templates on the kit, with React limited to declared islands; the SPA is retired.

A generated project renders pages in two ways:

- the `showcase_react` SPA (React + shadcn/ui), and
- Django templates for module pages (blog, listings, auth, billing, crm) and the shared
  `base.html`.

Both must look like one product. In earlier QuickScale versions they did not: the Django pages
drifted from the React theme. The cause is structural, not a one-off styling bug, so it will recur
unless the design system has one source.

**Drift.** The module pages share the theme's colors through CSS variables, but their header,
cards, and buttons are rebuilt by hand: about 1,100 lines of module CSS plus an inline `<style>` in
`base.html`. When the React side changes, the Django side falls behind.

**SEO.** Downstream apps (bap-web, experto-ai-web) built on the React SPA look good but rank
poorly. The browser gets an almost empty HTML shell, and JavaScript builds the page. Google does
run JavaScript, but not right away and not reliably: it queues the page and renders it later,
sometimes days later, and the result can be incomplete. Other crawlers don't run JS at all: link
previews (WhatsApp, LinkedIn, X) and AI crawlers (ChatGPT, Perplexity) only see the empty shell.

**The two problems pull in opposite directions:**

| | Looks right (shadcn) | Good SEO (HTML on first response) |
|---|---|---|
| React SPA pages | yes | no |
| Django template pages (blog, listings) | drifts | yes |

The goal is **one design system whose public pages are real HTML on the first response, without
running Node on the server**. "One design system" means one set of tokens and one set of
component class strings that every renderer uses, guarded by a visual test; it does not require
that every component exists only once as code.

## 2. Constraints

- Django stays the only backend. **No Node (or other) server at runtime**: no SSR sidecar, no
  Next.js/Remix/Astro server.
- Node at **build time** is allowed. The theme already needs it for Vite.
- Everything else was open, including the router and the component library.

Theme facts that matter (from `themes/showcase_react/package.json.j2`): `react-router-dom` 7 in
library (SPA) mode, `tailwindcss` 4.3 through `@tailwindcss/vite`, Vite 8. Python is 3.14.

## 3. Historical baseline (2026-11-06)

> **Baseline note:** this inventory records the pre-M2 state that justified the plan; the
> option-1 design system steps have since replaced the duplicated CSS and markup it lists.

What is already shared:

- `themes/showcase_react/templates/base.html.j2:24-26` loads the SPA's compiled `index.css`, so
  the design tokens (`--background`, `--primary`, `--card`, `--radius`, …) from
  `design/tokens.css` reach Django pages.
- Module CSS uses those variables (e.g. `blog.css` uses `var(--radius)`).
- **Head and crawler summary (SA241 Decision 2).** For the public listing catalog and detail
  pages, Django already fills the SPA document's title, description, canonical, Open Graph, and a
  plain-HTML summary inside the React root, per request, plus `sitemap.xml` and `robots.txt` as
  Django views (`docs/technical/frontend.md`). bap-web's `properties/public_pages.py` is this
  mechanism. Other routes don't have it.
- **Django pages that mount React.** The social link tree and embeds are Django templates
  (`templates/social/link_tree.html.j2`, `embeds.html.j2`) that mount one React surface through
  `renderQuickScaleRoot(surface)`, outside the SPA router. `frontend.md` names this as the
  mechanism for any server-routed public React surface.

What is duplicated:

- **Layout and chrome.** `base.html.j2` rebuilds the header, main container, and alerts in an
  inline `<style>` (`.qs-topbar*`, `.qs-shell-main`, `.qs-shell-alert*`, renamed from
  `.qs-main`/`.qs-alert` when the kit stylesheet landed, SA367) instead of reusing the SPA's
  components. Any change to the React header leaves the Django header behind.
- **Components.** Module templates use their own classes (`.blog-nav`, `.listings-content`, …),
  not shadcn's Card, Button, Badge, or Pagination.
- **Hand-written module CSS**, about 1,100 lines in total: `auth.css` 366, `billing.css` 399,
  `crm.css` 115, `listings.css` 113, `blog.css` 109.
- **Tailwind in templates (resolved by step 2, SA365).** The theme now builds with Tailwind 4,
  and the managed `frontend/src/quickscaleSources.css` lists `templates/`, each embedded
  `modules/<name>/`, and `src/islands/`, so a utility written in a Django template is emitted.

Root cause: shadcn components exist **only as React code**, and templates have no shared
component layer of their own. Django templates can share the tokens but not the components.

### Recorded decisions this base changed

On 2026-11-07 the recorded decisions this base contradicted were rewritten to match it:
`decisions.md` (Frontend Rendering Decisions, the approved frontend stack, the blog scope
boundary), the SA154 roadmap row, and the `implementation_contract.md` theme row. The
contract's pins change in the migration release, since it describes what ships.

## 4. The base: templates first

Everything in this section applies to the `standard` frontend option. `headless` emits no pages
("Frontend options" below).

Every page starts at the bottom of a ladder and moves up only when the step below gets awkward:

| Step | Tool | Use it for |
|---|---|---|
| 1 | **Django template** + kit partials + Tailwind | Every public and content page by default |
| 2 | + **htmx** and/or **Alpine** | Partial updates (filters, pagination, inline forms); small client behavior (toggles, conditional fields, galleries) |
| 3 | + **island** (React + shadcn inside a custom element) | A widget beyond Alpine: map search, calculator, booking calendar, rich editor, chart |
| 4 | **Screen island** | A screen region that is an app (shared client state, many interacting widgets, e.g. a kanban board): one larger island owns the whole region, inside a normal template page |

**The logged-in area uses the same stack as public pages.** There is no SPA step. The
former SPA screens (`Dashboard`, `orgs/`, `ProfilePage`, `SettingsPage`, and the module pages
`BlogPage`, `CrmPage`, `ListingsPage`, `FormsPage`, `Social*PublicPage` under
`themes/showcase_react/src/pages/`) were rewritten as templates. The logged-in module pages that were
Django (billing dashboard and checkout results, CRM dashboard) stay templates and move onto
kit partials. Navigation between screens is ordinary full page loads; `hx-boost` is not used.

Consequences:

- One header, one layout, one component set for the whole product. shadcn React survives only
  inside islands, so most of the "components exist twice" cost disappears.
- The `showcase_react` theme becomes the `standard` frontend option: templates + islands. The
  other option, `headless`, has no pages at all (section 4, "Frontend options"). Rename: step 0.
- Sessions are plain Django sessions: no SPA login handoff, no client-side auth state.
- The module REST APIs lose their main consumer (section 4, "API layer").

### Layers

| Layer | Job | Choice |
|---|---|---|
| Tokens | Colors, radius, fonts, dark palette | Existing `design/tokens.css` names (`--background`, `--primary`, …), values converted from HSL triplets to `oklch()` |
| Component classes | Named classes per component and variant (`.qs-btn`, `.qs-btn-primary`, `.qs-card`, `.qs-badge`, `.qs-alert`, `.qs-input`, …) with shadcn's look | One CSS file built on the tokens; templates and island React components both use the class names |
| kit partials | The only component API module templates may use (`{% qs_button variant="primary" %}`, card, badge, alert, input, select, dialog, pagination, header, footer) | QuickScale-owned, outputting the component classes |
| Partial internals | Where the component classes and widget JS come from | Our own kit (section 4, "UI kit"); widgets in Alpine. Native `<dialog>`, `popover`, `<details>` where they suffice |
| Interactivity | Partial updates; small client behavior | **htmx** and **Alpine**, loaded only where a page needs them |
| Islands | Widgets beyond Alpine | Custom elements; React with the kit React components |
| App | Logged-in areas | Templates, same as public pages, `noindex` |
| CSS build | Utilities + component classes | **Tailwind 4**; project and embedded-module templates scanned through a generated `@source` list |

### Which page gets what

Two names used from here on: the **SEO head** is one `qs_head` partial through which Django
renders the page metadata (title, description, Open Graph, canonical, JSON-LD, `hreflang`), plus
sitemaps; the **shell head** is `qs_shell_head`, which emits the theme bootstrap and the kit
failure detector and is where the shell's per-page runtime metadata belongs; the **public entry**
is Django's URL resolver handling every request, with a real 404 for unmatched URLs (no SPA
catch-all). Both are built in step 5.

| Page | Examples | Head | Body |
|---|---|---|---|
| Public and content pages | landing, pricing, about, blog index/posts/tags, listings index and detail, docs, per-org public pages, social public pages (link tree, embeds), public forms (`/forms/:slug`), auth pages | SEO head | Templates + kit partials, htmx/Alpine as needed |
| Filtered, searched, page 2+ views | listings filters, search results, blog page 2+ | SEO head, `noindex` + canonical to the unfiltered page where the filter set should not be indexed | Same templates, htmx with `hx-push-url` (blog page 2+ loads natively since SA554: a partial swap cannot update the complete head; the htmx examples here are the listings pattern) |
| Rich widgets on those pages | map search, calculators | — | island; indexable text stays in the template |
| Drafts and previews | unpublished posts and listings | `noindex` | Same template view behind a permission check |
| Logged-in app | dashboard, orgs, profile, settings, billing dashboard and checkout results, CRM | — (`noindex`) | Templates on kit partials, htmx/Alpine; screen islands where a region is an app |
| Error pages | 404, 500 | — | Django templates on kit partials (the 500 page uses no database) |
| Emails | notifications, auth emails | — | Templates with tokens resolved to literal values (section 6) |

Guard on top of all of it: the **drift guard**, kit regression snapshots of every partial plus
partial-vs-island parity for components an island reuses (step 14).

Before M2 the social public pages mounted client-rendered React. The prepared v0.90.0 candidate
renders their content server-side in Django templates; any widget that needs React can be an island.

### Template pages: Django templates on kit partials

Rendering is standard Django Template Language (the `.j2` files are generator templates; the
generated project's templates are plain DTL).

#### Tokens and component classes

Three layers, each built on the one below:

1. **Tokens**: CSS variables holding design values, in `design/tokens.css`
   (`--primary: oklch(0.21 0.03 265)`, `--radius: 0.5rem`, a `.dark` block overriding them;
   converted from today's HSL triplets in the migration release).
2. **Tailwind utilities mapped to tokens**: through `@theme inline` (the JS preset today),
   `bg-primary` means `background: var(--primary)`. Changing a token changes every use.
3. **Component classes**: one CSS file with a named class per component and variant,
   carrying the strings shadcn keeps in `cva()` today:
   ```css
   @layer components {
     .qs-btn { @apply inline-flex items-center justify-center rounded-md text-sm font-medium …; }
     .qs-btn-primary { @apply bg-primary text-primary-foreground hover:bg-primary/90; }
     .qs-btn-outline { @apply border border-input bg-background hover:bg-accent; }
     .qs-btn-sm { @apply h-9 px-3; }
   }
   ```
   Templates write `class="qs-btn qs-btn-primary"` (through `{% qs_button %}`); island React components
   write the same class names instead of `cva` strings. Because the classes live in a layer, a
   utility added at the call site (`class="qs-btn qs-btn-primary w-full"`) wins without
   `tailwind-merge`.

Tokens keep colors in sync; component classes keep component shapes in sync. This is the model
Basecoat and daisyUI themselves use. (The JSON variants registry alternative is rejected, section 9.)

#### Partial syntax

A kit partial is a template file in the kit's template folder, which follows its label
(`qs_ui/button.html`, per [naming-conventions.md](naming-conventions.md)), called through **custom
template tags** (`simple_tag`, `inclusion_tag`, `simple_block_tag`) in the `qs_ui` library:
`{% qs_button variant="primary" %}Save{% endqs_button %}` (block tags close with Django's
`end<name>` form). The tags validate variant names and
fail loudly, and share one `attrs` pass-through for `hx-*` / `x-*`. Named slots (card
header/body/footer) are nested block tags. Django's template partials (`{% partialdef %}`,
`page.html#results`) render fragments for htmx responses; plain `{% include %}` is for leaf parts
only. Modules pin Django `>=6.0.8,<6.1`, so `simple_block_tag` (5.2) and `{% partialdef %}` (6.0)
are both available. Changing the syntax later rewrites call sites, not partials. Rejected
alternatives (django-cotton, django-components, Jinja2 macros) are in section 9.

#### UI kit inside the partials

The kit is **our own**, `quickscale_ui` (package in this monorepo, distribution `quickscale-ui`):
component classes copied from shadcn's `cva` strings (Basecoat's MIT CSS may seed them), widgets
in Alpine + native `<dialog>`/`popover`/`<details>`, and islands use the kit React components
(Radix primitives styled with the `quickscale_ui` component classes, seeded from shadcn, round 11). Binding rules: [design_system.md](../technical/design_system.md). The kit sits
behind the kit partials, so replacing it rewrites about 15 partials, never module templates.
The candidates compared, and the htmx/Alpine library checks, are in section 9.

**htmx + Alpine are the ladder step 2 tools.** Native HTML (`<dialog>`, `popover`, `<details>`,
GET forms) is used first where it suffices; no other step 2 library is considered.

**CSP: strict by default.** The standard Alpine build evaluates
expressions with `new Function`, which needs `'unsafe-eval'`. The kit ships the `@alpinejs/csp`
build instead, and generated projects send a strict Content Security Policy through Django 6.0's
built-in CSP support. The CSP build accepts only a restricted expression syntax, so component
logic lives in `Alpine.data()` components registered in JS files and attributes reference them
(`x-data="qsDropdown"`, `@click="toggle"`); htmx `hx-on` inline handlers are not used. The policy:

- `script-src 'self'` plus the **hash** of the one fixed inline script: the kit's pre-paint
  dark-mode bootstrap. `qs_head` emits it on SEO pages and `qs_shell_head` emits the same fixed
  text on pages without an SEO head, so one hash covers both. A hash, not a nonce: the script never
  changes, and a nonce baked into a cached page would be reused. Every other script (CSRF header
  setup, Alpine components, islands) is a static file.
- `style-src 'self' 'unsafe-inline'`: Radix (inside islands) injects `<style>` elements, and
  injected styles are a low risk. Templates still write no `style=""` attributes.
- Extra origins (analytics, CDN, Stripe) come from settings, not hand-edited headers.
- Violations go to a CSP `report-to` endpoint and the project's error tracker (round 12, P10).
- In development (`DEBUG`), the policy is report-only, because the Vite dev server's
  hot-reload preamble is an inline script.

### Islands: custom elements

Every island is a custom element, whatever renders inside it. This generalizes the former
social mechanism (`renderQuickScaleRoot(surface)` mounted from a Django template, section 3):
same idea, with a lifecycle that survives htmx swaps and one entry per island.

```ts
class MortgageCalculatorEl extends HTMLElement {
  root?: Root
  connectedCallback() {
    this.root = createRoot(this)
    this.root.render(<MortgageCalculator {...JSON.parse(this.dataset.qsProps!)} />)
  }
  disconnectedCallback() { this.root?.unmount() }
}
customElements.define('qs-mortgage-calculator', MortgageCalculatorEl)
```

- Templates use plain tags (`<qs-mortgage-calculator data-qs-props='…'>`), written through an
  `{% qs_island %}` tag; `django-vite` loads one Vite entry per island from `src/islands/`, so only
  pages with an island ship its JS.
- htmx swaps mount and unmount islands automatically through the custom-element lifecycle; bare
  React roots would need manual `htmx:load` / `htmx:beforeCleanupElement` handling.
- Islands run React with the kit React components (Radix primitives styled with the `quickscale_ui` component classes, seeded from shadcn),
  reusing the theme's existing Vite toolchain.

#### Light DOM, not shadow DOM

- **Light DOM:** the element's children are ordinary page HTML; page CSS applies and
  `document.querySelector` finds them. `createRoot(this)` above is light DOM.
- **Shadow DOM:** the element attaches an encapsulated subtree (`attachShadow()`); page CSS
  does not reach inside. Useful for widgets embedded on foreign sites, which is not our case.

Light DOM fits the rest of the base; shadow DOM would fight it:

| Concern | Light DOM | Shadow DOM |
|---|---|---|
| Tailwind utilities and component classes | Apply as on the page | Need the stylesheet injected into every shadow root |
| Tokens and the `.dark` class on `<html>` | Inherited | Variables inherit, but `dark:` utilities need the CSS inside |
| Events to Alpine and other islands | Bubble normally | Retargeted at the boundary; `composed: true` needed |
| Forms | Inputs submit with an enclosing `<form>` | Need `ElementInternals` to participate |
| Radix portals | Render into `<body>`, styled by page CSS | Escape the shadow root anyway, then lack its CSS |
| Cost | Page CSS can leak in: acceptable, it is the same design system | Isolation we don't need |

#### Where Radix fits

shadcn/ui is built on **Radix** primitives: shadcn's Dialog, DropdownMenu, Popover, Select, and
Tabs are Radix components with Tailwind classes. So Radix is in the stack wherever shadcn runs
(React islands only, now that the SPA is retired). It gives shadcn its focus handling, keyboard
navigation, and ARIA, and its portals are the exception noted in the one-owner rule.

The template kit only changes what renders *inside template partials*; islands keep shadcn and
therefore Radix. Removing Radix would mean replacing shadcn on the React side too:

| React-side choice | Radix | Effect |
|---|---|---|
| shadcn on Radix (today) | Kept | Strongest accessibility; template kit only has to *look* the same |
| shadcn on Base UI (verify current shadcn support before relying on it) | Replaced | Same shadcn look; different primitives, same role |
| React Aria / Ark UI components styled with the component classes | Replaced | Accessible primitives, but our own component code on the React side |
| Plain React + component classes + native elements (Pegasus-style daisyUI in React) | Removed | One simpler markup model on both sides; complex widgets lose Radix-grade accessibility |

shadcn on Radix stays; the other rows are only the exits if Radix ever has to go.

### Cross-cutting rules

- **One owner per DOM subtree.** A template region belongs to htmx/Alpine or to an island, never
  both; island containers carry `x-ignore`. Islands talk to Alpine and to each other only through
  bubbling DOM `CustomEvent`s. If islands start sharing state, merge them into one screen island
  that owns the whole region (ladder step 4). Exception: Radix portals (dialogs, popovers) render
  into `<body>`, outside the island element; that subtree still belongs to the island.
- **Islands render in light DOM.** No shadow DOM, so the page's Tailwind CSS and tokens apply
  and island shadcn components use the same component classes as template partials. Tailwind
  sources include `src/islands/`.
- **One data-shaping function per page.** A page's view context, an island's props and its
  island endpoint all use the same selector output (plain dicts), so data is shaped once. DRF
  serializers exist only in the opt-in API and wrap the same selector (round 10).
- **htmx setup lives in `base.html`.** A static kit script copies the page's
  `meta[name="csrf-token"]`, or the CSRF cookie when no meta is present, into the
  `X-CSRFToken` header of unsafe htmx requests. The shell emits the meta only where the public
  caching helper cannot serve the page, so a cached page carries no token; views that answer
  both full and partial requests branch on `HX-Request` and
  `HX-History-Restore-Request` and send
  `Vary: HX-Request, HX-History-Restore-Request`.
- **Strict CSP.** `@alpinejs/csp` build; the dark-mode bootstrap is allowed by hash; no `hx-on`
  inline handlers (see "CSP" under "UI kit inside the partials").
- **Cache-safe pages.** A page is cacheable only if it is the same for every anonymous visitor
  and makes only GET requests (filters, pagination, links). A page with a POST form (login,
  signup, contact, public forms) renders `{% csrf_token %}` as usual and is never cached; a page
  that shows the logged-in header or flash messages is never cached. See Caching.
- **Indexable content stays in the template.** Islands and Alpine add behavior; text that should
  rank is rendered by Django.
- **Server HTML is the page.** Public content, links, and filter and pagination URLs are in the
  server-rendered HTML; widgets have no no-JS fallback, and JS failures are detected instead
  (section 7, round 12, P10).
- **Components only through kit partials.** Module templates never use Basecoat, daisyUI, or
  ad-hoc component classes directly; Tailwind utilities for layout are fine.
- **Server-formatted display values.** Dates, numbers, currencies, and plurals are formatted by
  Django. Serializers send display strings next to raw values (`published_at` +
  `published_display`) so islands show the same text as templates.
- **One head partial.** `qs_head` is the only place that emits SEO meta tags and `hreflang`; the
  shell's fixed `csrf-token` meta is runtime wiring, not SEO metadata. It emits the fixed dark-mode
  bootstrap on SEO pages, and the shell repeats that same fixed script (never a different
  bootstrap) when no SEO head renders.
- **Django owns language.** Once i18n is scheduled, `i18n_patterns` and `LocaleMiddleware` decide
  the language (v1 is single-language and does not install `LocaleMiddleware`, round 11); UI strings
  for islands come from Django catalogs served by `JavaScriptCatalog` at runtime (a build-time
  export can't work: the Node stage runs before Python, step 2).
- **Default-language URLs carry no prefix.** Today's URLs (`/blog/post`) stay unchanged; when a second language is added, only it gets a prefix (`/es/…`,
  `prefix_default_language=False`). No public URL changes when i18n is scheduled.

### Caching

Rendering per request keeps content fresh; caching keeps it cheap.

**Pages are cache-safe from day one; caching ships off.** The release
renders every page fresh; `quickscale_ui.cache` ships the opt-in helper as `QS_PUBLIC_CACHING`
plus the `public_cache` decorator or `PublicCacheMixin`. `base.html` and module templates follow
the cache-safe rule (cross-cutting rules above), so caching can later be turned on without
template changes. When it is on (round 13):

- **Two switches, both required.** A project setting turns public caching on (off by default),
  and a view must also be marked public with the shared helper's decorator or mixin. An unmarked
  view never gets public cache headers. The helper sends `private, no-store` whenever the request
  has an authenticated user or the response sets a cookie, whatever the view says. A page with a
  CSRF-token form (login, signup, contact) cannot be marked public: it stays uncached or loads the
  form with htmx after the page. `/orgs/<slug>/` paths and the app area are never cached. A test
  fetches each step 5 public URL with caching on: anonymous gets the expected header and no
  `Set-Cookie`; logged in gets `private`.
- **Lifetime:** `max-age=300, stale-while-revalidate=86400`, so an edit takes up to 5 minutes to
  reach cached visitors. Projects that need instant edits purge their CDN themselves; purge is not
  built in until a module needs it.

- **Only anonymous visitors get cached pages.** A response is cacheable only when the request
  has no authenticated session and no pending messages, is not an htmx request (round 12), and
  the page has no POST form;
  logged-in visitors always get a fresh page with their own header. Anonymous visitors on a
  cached page may have no CSRF cookie yet, which is why cacheable pages make only GET requests.
  `cache_page` keys on the URL only and sessions add `Vary: Cookie`, so a small QuickScale cache
  middleware bypasses the cache for any request carrying a session cookie, and the docs give the
  matching CDN bypass rule; built when caching is turned on (round 11).
- **Anonymous public pages:** `Cache-Control: public, max-age=…` with `stale-while-revalidate`,
  `ConditionalGetMiddleware` (ETag / Last-Modified), through `cache_page`; no CDN by default.
  Invalidation is coarse: any publish, update, or delete bumps one site-wide cache version, so no
  per-object dependency tracking (index, tag pages, sitemap) is needed.
- **Fragment caching** (`{% cache %}`) for expensive parts: listings filter facets, tag clouds,
  and the anonymous navigation (a per-user part is never fragment-cached without the user in
  the key).
- **Logged-in and draft responses:** `private, no-store`.
- **Vary headers the base introduces:**
  - `Vary: HX-Request, HX-History-Restore-Request` on any view that returns a fragment to htmx
    and a full page otherwise; without them a CDN serves fragments as pages, and serves a cached
    fragment where a history restore needs the full page.
  - **Dark mode adds no Vary**: the preference lives in `localStorage`
    and an inline head script sets `<html class="dark">`, so every visitor gets the same cached
    page. No theme cookie, no `Vary: Cookie`.
  - Language: v1 does not install `LocaleMiddleware`, so no `Vary: Accept-Language` (it adds that
    header to every unprefixed default-language page). When i18n is scheduled, strip it for
    unprefixed paths or accept it (round 11).
- **Static assets:** hashed filenames from Vite's manifest (`django-vite`) and Django's
  `ManifestStaticFilesStorage`, served with long-lived immutable caching (WhiteNoise or CDN).

### Fit with the downstream apps

Sources read 2026-11-07.

- **experto-ai-web:** public routes are `/`, `/about`, `/services`, `/case-studies`,
  `/case-studies/:slug`, `/contact`, `/links` (about 900 lines of TSX). Content is static
  (`data/siteContent.ts`); the `motion` library is imported only by the authenticated
  `Dashboard.tsx`, so public pages use CSS transitions only; dark mode is a persisted zustand
  store (maps directly onto step 13's `localStorage` preference). Plain templates plus Alpine cover it. Its planned blog is the
  blog module's templates as they are; case studies can become blog posts or follow the same
  pattern.
- **bap-web:** public pages are home, property list with search, property detail with gallery,
  about, contact, privacy, social link tree and embeds. No maps; the only carousel-like part is
  `PropertyGallery.tsx` (an image index plus a Radix fullscreen dialog). The search bar and price
  slider become a GET form with `hx-get` + `hx-push-url`; the gallery becomes Alpine state plus a
  native `<dialog>` through the kit's dialog partial. The one large job is `pages/Contact.tsx` (1,894 lines): a
  relocation questionnaire with about 20 conditional option sets, which becomes a Django form with
  Alpine `x-show` branches or an htmx wizard. `properties/public_pages.py` (the SA241 Decision 2
  mechanism) already renders a per-request head and an HTML summary under the React shell; that
  summary becomes the page. Live
  checks showed a soft 404: `/propiedades` returns 200 with the title "bap-web". Its planned blog
  is the blog module; its listings are either the listings module or the existing `properties`
  app on the same partials (section 7). A future map search is the first natural island.
- **Future work, a third site: a browser-first PDF tools site** (iLovePDF model, ads-only side
  project; analysis in `~/anotaciones/ilovepdf-analysis.md` § 5o–5p). Not scheduled. Hundreds of
  anonymous tool pages (one per tool × language) are `standard` templates. Each tool is a
  client-only island running WASM (pdf-lib, pdf.js, qpdf-wasm), so files never reach the server.
  Ads load client-side and leave pages cache-safe. Goal: serve almost everything from a CDN so
  the backend is hit as little as possible. Server tools (Office→PDF, OCR) come later through the
  opt-in API or a separate `headless` service ([headless-theme.md](headless-theme.md)). Gaps it
  exposes, to consider when it is scheduled (none blocks this release):
  - **Static export (freeze).** A `manage.py freeze` (or `django-distill`) that renders every
    public URL to HTML for Cloudflare Pages or another static host, so no origin runs until a
    server tool exists. This differs from the reserved build-time prerender (section 9): plain
    templates with no per-user content need no hydration and read no listings data. A generic
    feature that any marketing site could use.
  - **CDN target.** Caching currently says "no CDN by default". The alternative to freezing is
    an origin behind a CDN, which needs a purge hook on the site-wide cache-version bump and a
    documented "cache everything for anonymous" rule (Cloudflare's free plan does not cache HTML
    otherwise).
  - **Pages × languages at scale.** `i18n_patterns` plus `hreflang` and a sitemap covering every
    tool × language; data-driven page generation from one template per tool.
  - **WASM islands.** Loading `.wasm` assets through Vite and `django-vite` with hashed names and
    immutable caching; large islands loaded only on their own page.
  - **Third-party ad and consent scripts.** CSP origins for Ad Manager or AdSense and a TCF v2
    consent banner, without breaking cache-safe pages (no Vary, no cookie-dependent HTML).
  - **Server tier (later).** A task queue (`headless-theme.md` phasing step 3), per-IP daily
    limits, Turnstile, and auto-deletion of uploaded files.

### API layer

Before SPA retirement the modules exposed REST endpoints (DRF serializers and views in billing, crm, orgs, forms,
blog, …) and the SPA was their main consumer: `src/pages/` called `/api/…` for billing balance and
subscription, org members, invitations, roles and settings, form submission, and the example
data. With every screen a template, **views call module services directly**, with no HTTP round
trip, and htmx requests hit ordinary Django views that return HTML fragments, not JSON.

What remains for the APIs:

| Consumer | Needs JSON? | Notes |
|---|---|---|
| Template pages and htmx | No | Views call services/selectors; forms are Django forms |
| Islands | Yes, a little | Props come from the template (`data-qs-props`); an island that loads or saves data later calls a small endpoint |
| Webhooks (Stripe, …) | Not this layer | Separate views, unchanged |
| External clients (mobile app, integrations, a separate front end on `headless`) | Yes | The only reason for a public API |

**The API is an optional thin adapter over services, off by default.**

```
module/
  services.py   ← all logic: create_invite(org, email, role), list_members(org), …
  views.py      ← template/htmx views: call services, render HTML
  api/          ← optional: input validation + a service call + output serialization, nothing else
```

- **Services hold every business rule.** Neither template views nor API views contain logic, so
  the API never drifts from the pages.
- **DRF stays the API framework in this release.** django-ninja is decided together with the
  `headless` work. Safeguard: the existing binding rule in
  [module_architecture.md](../technical/module_architecture.md#module-implementation-checklist)
  (API views and serializers only validate input, call a service, and render the result) is
  enforced in this release, closing its known gaps (step 9). With every endpoint a thin wrapper
  around a service call, a later move to ninja is mechanical.
- **Off by default on `standard`.** A project turns it on in `quickscale.yml` when it has an
  external client. On `headless` it is always on.
- **Island endpoints are not the public API.** An island that loads or saves data after render
  uses a small module-internal JSON view (session auth, CSRF), shipped with the island.
- Endpoints that only the SPA used are **kept** as thin adapters over services, off by default
  on `standard` like the rest of the API (round 8). `headless` needs exactly these endpoints, and
  after step 9 each one is a few lines over a service.

### Frontend options

| | `standard` | `headless` |
|---|---|---|
| Pages | Templates + kit partials + htmx/Alpine + islands, public and logged-in | None (Django admin, a small landing at `/`) |
| Module API | Off by default; opt-in | Always on |
| Node | Build time only (CSS, islands) | None |
| Typical project | bap-web, experto-ai-web, any SaaS | An Astro static site, a mobile app, or a job service behind a separate front end |

Pegasus makes the same split: Django-rendered pages by default, an optional API, and a separate
front end as an opt-in mode.

Other pieces the SPA brought that need a template-side answer:

- **The QuickScale seam** (`quickscaleSeam.*`, `renderQuickScaleRoot`): the SPA's extension
  points for downstream apps become template blocks, `{% include %}` slots, and template
  overriding.
- **Client stores** (`stores/themeStore.ts`): dark mode moves to `localStorage` and the inline
  head script (step 13); other client state lives in Alpine components or the URL.
- **Analytics** (`lib/analytics.ts`, PostHog): page views come from a static script loaded by
  `base.html` (no inline script, per the CSP);
  events from Alpine or island code.
- **SPA tests** (`e2e/`, Vitest): page tests become Django view tests plus Playwright against
  templates; Vitest stays for islands.

## 5. Implementation steps

### Migration: big bang

The whole change ships as **one breaking release**, built in verified phases: the kit spike
(step 1) runs first; the frontend work (steps 2–14) does not wait on the naming migration
(step 0). The environment-variable part of step 0 shipped first (SA372, SA373); the package,
label and folder renames follow as their own migration release, and they move the already
converted module templates in one mechanical pass (round 14, 2026-11-11).
Only two downstream sites exist (bap-web, experto-ai-web), both small, so a gradual path is not
worth its cost.

- No coexistence period: the SPA, its catch-all route, and the QuickScale seam are removed in
  the same release (the API endpoints the SPA used stay as thin adapters, section 4), not deprecated. No interim SPA routes in Django.
- No backward compatibility and no fallbacks. Anything that does not follow the new contract
  **fails hard**: generation, `quickscale check`, or the build stops with an error; nothing
  degrades silently. Third-party modules without a supported `ui_contract` fail generation
  (section 8).
- The two downstream sites migrate against the unpublished release candidate (step 15), each in
  one pass. Their accepted evidence gates publication.
- The release is tracked as milestones, each green on its own (round 9): **M0** spike (step 1,
  gates everything), **M1** naming (step 0), **M2** kit, base and module templates
  (steps 2–8 and 10), **M3** module logic into services (step 9), **M4** SPA retirement, islands, dark mode, drift guard (steps 11–14),
  **M5** downstream (step 15): a full quality check and a fresh base project, then the two
  website migrations as the last real-world check (SA394–SA396, 2026-11-12; replaces round 11's
  "follow-up after the release"). Users still see one breaking release. Emails and i18n are later
  work, outside the release (section 6).

### Steps

Step numbers are kept as labels because other docs cite them. Execution order: 1, then 2–14
with step 0's renames as a non-blocking parallel release, then 15 (rounds 11 and 14).

0. **Naming migration.** Apply [naming-conventions.md](naming-conventions.md) "Release work"
   without blocking the frontend steps (round 14): module packages and labels to `qs_<module>`
   (with table, migration-history, content-type, permission, and RLS migrations), settings and
   env vars to `QS_*`, repo tooling to `_QS_*` or make variables. The theme value
   `showcase_react` becomes `standard`, labeled "QuickScale UI" in `quickscale plan` (round 9).
1. **Spike: kit widgets. Runs first, before step 0** (round 8): it is the largest technical
   unknown and independent of the naming migration, so a failed exit bar changes the kit
   decision before the renames are paid for. Build button, card, badge, and an Alpine dropdown in our own kit;
   compare the look against shadcn and check axe and keyboard behavior. Widgets use native
   `<dialog>`, `popover`, and `<details>` first, then hand-written Alpine + `@alpinejs/focus`;
   Pines UI (MIT) may serve as reference code, rewritten to the kit classes. Widgets express
   state through Radix's attributes (`data-state="open"`, `aria-expanded`, …), never their own
   state classes (round 9). **Exit bar:** each widget passes its WAI-ARIA Authoring Practices
   keyboard pattern and axe at WCAG 2.2 AA (round 10), and its states are styled by the same selectors as the shadcn
   counterpart. Outcome: the widget pattern every other widget copies, and an effort estimate per
   remaining widget. The 2026-11-10 spike met this bar; the result, evidence and the
   per-widget estimate are in [ui-kit-spike.md](ui-kit-spike.md).
2. **CSS build and template scanning.** Add the project `templates/`, each embedded
   `modules/<name>/` folder, and `src/islands/` to Tailwind 4's `@source` list, written by the
   generator from the module list (relative paths; embedded modules are not pip packages).
   Verified 2026-11-07 with Tailwind 4.3.5 on a generated project: explicit `@source` paths are
   scanned even when gitignored or absolute, and `@layer components` classes are always emitted.
   Because the Dockerfile's Node stage runs before Python is installed, it can neither run
   `manage.py` nor read the installed `quickscale_ui` package. So kit partials use only kit
   component classes (never utilities) and the package is never scanned, and the kit CSS is a
   managed theme file in `frontend/`, rendered from `quickscale_ui` by `quickscale apply`/`update`
   under the managed-file hash guard
   ([generated_file_ownership.md](../technical/generated_file_ownership.md)). This step is also the Tailwind 4
   migration: `tailwind.preset.js` becomes CSS `@theme`, `tokens.css` values are converted to
   `oklch()` and mapped through `@theme inline`. `frontend/design/` is project-owned and no
   apply overwrites it, so this changes the shipped default for new projects; the two
   downstream sites convert their own tokens in step 15.
3. **Component classes.** Write the component class file from shadcn's `cva` strings (Basecoat's
   MIT CSS may seed it), in `@layer components`, on the tokens. State styles keep shadcn's
   attribute selectors (`data-[state=open]:`, `aria-*`), so Alpine widgets and Radix islands
   share them (round 9).
4. **kit partials and the new `base.html`.** Build the partials (button, badge, card, alert,
   input, select, textarea, checkbox, radio, dialog, dropdown, tabs, pagination, header, footer,
   flash messages, plus the app set the logged-in screens need: table, empty state, loading
   indicator (`htmx-indicator`), toast, avatar, breadcrumb; round 8) as custom template tags on the component classes; layout partials (header,
   footer, main) get their own component classes (`.qs-header`, …), since kit partials use no
   utilities. Write the new `base.html`
   with its named blocks and the project-owned nav, and no module slots (extension model,
   section 7), replacing
   the inline `<style>` in `base.html.j2` with the header, main, and alert partials. Add the form
   renderer (Django `FORM_RENDERER` with field templates built on the partials, so `{{ form }}`
   and `{{ field.as_field_group }}` come out styled, allauth included). Add the static kit
   script that copies the page's meta token or the CSRF cookie into htmx's `X-CSRFToken` header.
Ship `quickscale_ui` as a
   lockstep distribution that generated projects and kit-using modules declare (SA388). Turn on the strict CSP
   (section 4) and ship the `@alpinejs/csp` build. Add the `{% qs_icon %}` tag (Lucide SVGs
   vendored from `lucide-static` into `quickscale_ui`, inlined, `currentColor`; same set as
   island `lucide-react`). Implement the htmx rulebook (section 7, rule text final in round 12)
   on `django-htmx`: response helpers, the messages and login-redirect middleware, the
   `#qs-messages` out-of-band region, the fragment-URL redirect, the `responseHandling` config
   and one test helper. Add the variant sync test and `QS_UI_EXTRA_VARIANTS` (P7, P8). Add the
   P10 detection: the global htmx error handler, JS error and CSP violation reporting, island
   mount-failure state, the `data-qs-ready` marker, and the four Playwright checks (JS-off public
   URL list, JS-on errors, CSP violations, asset URLs return 200); each later module step adds
   its public URLs to the JS-off list.
5. **Head, sitemaps, and public entry (SEO head + public entry).** One `qs_head` partial in the
   new `base.html` fills `<title>`, meta description, Open Graph, canonical, and JSON-LD per route
   from module data. The SA241 Decision 2 head fill lives in the SPA document that the release
   deletes, so it is a reference, not a base to extend. Views pass the `seo` context object
   (section 7). Extend the existing listings `sitemap.xml` to the blog. Django's URL resolver
   handles every request and returns a real 404 for unmatched URLs, instead of the current 200
   from the SPA catch-all. Filtered and search views get `noindex` and a canonical to the
   unfiltered page where needed. Unpublished or deleted objects return 404 (or 410); renamed slugs
   get a 301. `quickscale check` fails when module-declared URL prefixes overlap.
6. **Blog.** Move the blog module's templates onto kit partials, delete `blog.css`, keep
   only prose styles (possibly `@tailwindcss/typography`). Pagination and tag filters through
   htmx (original step; superseded for blog by SA554: pagination and tag links are plain
   anchors because a partial swap cannot update the complete head). JSON-LD `BlogPosting`
   (allowed by the rewritten blog scope boundary, section 3).
7. **Listings.** Same for the listings module: index with htmx filters and `hx-push-url`, detail
   with JSON-LD, gallery through Alpine and `<dialog>`. Delete `listings.css`.
8. **Auth.** allauth's templates are the auth UI, moved onto kit partials; delete `auth.css`.
9. **Module logic into services** (crm, forms, orgs). Move the business rules that live in crm
   serializers, forms views, and orgs views into each module's `services.py`, so template views
   and the optional API are thin adapters (binding rule in `module_architecture.md`). Work, not
   a decision; prerequisite for steps 10–11.
10. **Remaining module templates** (billing pricing, dashboard and checkout results; CRM; forms
    `form_page.html`; error pages): onto kit partials; delete their CSS. Render the social link
    tree and embeds content in their templates instead of a React surface.
11. **Retire the SPA.** Rewrite the SPA screens (dashboard, orgs, profile, settings, and the
    module pages in `src/pages/`) as templates; replace the QuickScale seam with the `base.html`
    blocks, template overriding, and the project-owned nav; move analytics into `base.html`;
    remove the React Router shell and catch-all. Endpoints the SPA used are kept as thin
    adapters over services, off by default on `standard` (round 8; section 4, API layer).
12. **Island convention.** `src/islands/` entries for project islands; module islands declared
    in the manifest's `islands:` field (tag name + entry file under `modules/<name>/`), from which
    the generator writes the Vite entries and `@source` paths and `quickscale check` validates
    them (round 8). The custom-element wrapper, the `{% qs_island %}` tag, `django-vite` loading
    per page, the kit React components (managed theme files under
    the hash guard, round 8), and one documented example island.
13. **Dark mode.** Delivered (SA392): the tokens define a `.dark` palette, the theme stores the
    preference in `localStorage` (default: the OS setting), an inline head script allowed by its
    CSP hash sets `.dark` before first paint, and `{% qs_theme_toggle %}` is the Alpine toggle in
    the generated header. `{% qs_shell_head %}` and `{% qs_head %}` emit the same fixed bootstrap
    under one hash. No cookie, so caching is unaffected.
14. **Drift guard** (round 9). Two kinds of Playwright snapshot, with the component classes as
    the source of truth: kit regression snapshots of every partial (header, card, button set,
    alert, form fields, widgets in each state), and partial-vs-island parity only for components
    an island reuses, checking structure and states (`data-state`, `aria-*`), plus axe
    accessibility checks and keyboard-flow checks for dialog, dropdown, and tabs; a conventions
    check in `scripts/module_conventions/` against module CSS, direct kit class names in module
    templates, and a missing `ui_contract` declaration (section 8).
15. **Downstream adoption.** experto-ai-web first (smallest), then bap-web (search, gallery, then
    the contact questionnaire), including their logged-in screens. The website-migration tool
    refuses a donor design source that predates Tailwind 4 until the donor adopts step 2;
    converting donor designs automatically belongs to this step.

## 6. Status: what the base solves

The base solves the two main problems: real HTML on every page, and one design system (tokens +
component classes + kit partials, guarded by the drift guard). It is an architecture direction,
not a complete design.

### ✅ Addressed by the base

| Problem | Addressed by |
|---|---|
| Titles, meta tags, link previews, AI crawlers | SEO head |
| Body SEO for public pages (marketing, blog, listings, per-org, social, forms) | Template pages: full HTML per request |
| Fresh content without rebuilds | Template pages: rendered per request |
| Look drift between React and Django | One renderer for every page; component classes shared with islands |
| Hand-written module CSS | kit partials (steps 4–10) |
| Soft 404s, unpublished content, renamed slugs | Public entry + views: 404/410, 301 (step 5) |
| Route conflicts | Django's resolver plus `quickscale check` on module prefixes (step 5) |
| Multi-instance deploys | Nothing is generated at runtime; no shared storage needed |
| Hydration mismatches | None on template pages; islands render client-side only |
| Drafts and previews | Same template view behind a permission check, `noindex` |
| Auth pages | One template implementation (step 8) |
| Error pages | Django templates on kit partials |
| Rich widgets | Islands with real shadcn |
| Logged-in app | Templates, same stack as public pages (step 11) |

### DRY accounting

With the SPA retired, almost everything has one source. Only the shadcn components used inside
islands repeat a partial's markup, guarded by the drift guard. Pegasus makes a similar trade with
less shared.

| Thing | Sources | Notes |
|---|---|---|
| Tokens | 1 | `tokens.css` |
| Component looks | 1 | Component classes |
| Pages | 1 | Templates; `headless` has none |
| Header, footer, layout | 1 | Template partials |
| Head and SEO | 1 | `qs_head` |
| Display formatting (dates, money, plurals) | 1 | Django, sent as display strings |
| Auth UI | 1 | allauth templates |
| Data shaping and logic | 1 | Services; template views and the optional API are thin adapters over them |
| Component markup and behavior | **2, only for components used in islands** | kit partials and shadcn React; shared classes and state attributes, checked by the drift guard's parity snapshots |

### 🟡 Partly solved

| Area | What the base covers | What's missing |
|---|---|---|
| UI kit | Own kit, Tailwind 4, kit React components in islands | Kit partials, widgets and their variant sync test are built; the kit React components follow, with the per-widget estimate in [ui-kit-spike.md](ui-kit-spike.md) |
| Caching | Cache-safe pages, anonymous-only caching, coarse version-bump invalidation; ships off; lifetimes and the two-switch opt-in decided (round 13) | Helper built and shipped in this release (SA402, needed by the site migrations); CDN purge waits for a module that needs it |
| Forms | Django form renderer on the partials | Field template set written in step 4 |
| Accessibility | WCAG 2.2 AA with axe blocking CI on `serious`/`critical` (round 10); WAI-ARIA + axe bar per kit widget (step 1); the drift guard adds axe and keyboard checks | Not yet measured on real pages |
| API layer | Optional thin adapter over services, DRF kept with an enforced thin-adapter rule (section 4) | Thin-adapter rule enforced in step 9; ninja decided with `headless` |
| SPA retirement | Step 11 lists the pieces; the seam is replaced by `base.html` blocks, overriding, and the project-owned nav (section 7) | Effort not estimated; exact slot list not fixed |
| App-like screens | Screen island (ladder step 4) | Not tried yet; may turn out too large for an island |
| Islands | Convention, lifecycle, one-owner rule | Island bundle budget not set; island content is not indexable (by design) |
| Third-party modules | `ui_contract` declaration (missing or unsupported fails generation), conventions check and drift guard per module; embedded only, no pip-installed modules (round 10) | Conventions check severity per rule; Tailwind scanning for pip-installed modules |
| Downstream migration cost | experto-ai-web is small; bap-web's public pages map cleanly | Logged-in screens are rewritten too; bap-web's `Contact.tsx` questionnaire is a real rewrite; bap's `properties` app vs the listings module is undecided |

### Multi-language plan

Recorded 2026-12-14. Only the bullets marked "Decided" are decided (rounds 16 and 17); the rest is a
proposal to confirm on promotion. Nothing is scheduled: the trigger is in the
[roadmap](../technical/roadmap.md), "Deferred and monitored".

- **Decided: suggest, never redirect.** A page whose language differs from the visitor's browser
  language shows a dismissible banner linking to the same page in that language. The language is
  not chosen by IP geolocation and there is no automatic redirect: location misjudges people
  (an English speaker in Valencia), and Google
  [advises against automatic language redirects](https://developers.google.com/search/docs/specialty/international/managing-multi-regional-sites).
  Location may still drive currency, phone numbers or regional offers.
- **Banner behavior (proposed).** It runs in the browser, so cached and static pages stay identical
  for every visitor. It takes the first of `navigator.languages` that the page exists in, shows only
  when that is not the page's language, writes its text in the suggested language, and remembers a
  dismissal or choice in `localStorage` (no cookie, no `Vary`). A header language switcher is always
  available.
- **Ownership (proposed): core and kit, not a module.** Django already supplies the generic
  machinery, and the feature touches every page's head and header.
  - `quickscale_core`: an optional `alternates` field on `build_seo`.
  - `quickscale_ui`: `hreflang` and `og:locale` in `qs_head`, the switcher, and the banner.
  - Generator: `<html lang>` follows the active language.
  - Project: language list, `LocaleMiddleware`, `i18n_patterns` wiring, translations.
- **Gaps found in v0.90 (proposed).** From reading the packages for carau-web on 2026-12-14:
  - Public caching: `LocaleMiddleware` adds `Vary: Accept-Language` to every unprefixed page, which
    can split or bypass a CDN cache. `public_cache` does not handle it.
  - Kit text: default labels ("Close", "Dismiss", "Main", "Pagination", "Toggle dark mode") are
    English unless the caller passes one, and the failure message in `qs-errors.js` is fixed in
    English.
- **Consumers.** Existing public URLs stay unchanged on both live sites.
  - carau-web: English default at the root, set by the owner for this site only; Spanish second
    (recommended there). Built first, because nothing is live yet.
  - experto-ai-web: English default; Spanish at `/es/` (proposed).
  - bap-web: Spanish default; English at `/en/` (proposed). Its `LANGUAGE_CODE` is still `en-us`
    and must become Spanish first.
- **Decided: order.** Prove it in carau-web, on v0.90, with one tool in two languages. Then move the
  shared parts here, into v0.91 if it is still open, otherwise the next release. carau-web then
  upgrades and deletes its workarounds, including `hreflang` links in `head_extra`, a temporary
  exception to the `qs_head`-only rule. Adoption in experto-ai-web and bap-web after their 0.90
  cutovers is still proposed.
- **Open: database content.** Listings and blog posts have no design for storing translations.
  Start with fixed pages and leave that content in its original language.

### ❌ Not solved (direction recorded)

- **Emails.** Direction: Django email templates built on the same tokens resolved to literal
  hex values by Python at `quickscale apply`, or at runtime with caching, never in the Node stage
  (email clients don't support CSS variables or `oklch()`; round 11), with MJML if layouts need it.
- **i18n.** Direction: Django owns language (section 4); templates use Django's `trans`; island
  strings come from Django catalogs exported through `JavaScriptCatalog`; the SEO head emits
  `hreflang` and per-language sitemaps. Until this is scheduled, v1 is **explicitly
  single-language**. See "Multi-language plan" above.

## 7. Decisions and open questions

### Decision log

Rounds 1–10 decided 2026-11-07, round 11 on 2026-11-08, round 12 on 2026-11-09, round 13 on 2026-11-10, round 14 on 2026-11-10, round 15 on 2026-11-11, rounds 16 and 17 on 2026-12-14. Rounds are kept as labels because other docs cite them (e.g. "§ 7,
round 9"). Each decision is described once, where the "Details" column points.

| Round | Decision | Details |
|---|---|---|
| 1 | Direction: shadcn look, real HTML for SEO, no Node at runtime | Sections 1–4 |
| 1 | Shared style layer is CSS component classes, not a JSON registry | Section 4, "Tokens and component classes" |
| 1 | The logged-in area moves to templates; the SPA is retired | Section 4 |
| 1 | Two frontend options, `standard` and `headless`; the API is an optional thin adapter over services | Section 4, "API layer", "Frontend options" |
| 2 | Tailwind 4 | Step 2 |
| 2 | Islands run React | Section 4, "Islands" |
| 2 | Big-bang migration: one breaking release, fail hard | Section 5, "Migration" |
| 3 | Our own UI kit, `quickscale_ui`; islands use the kit React components (named in round 11) | Section 4, "UI kit"; [design_system.md](../technical/design_system.md) |
| 3 | All module logic lives in services | Section 4, "API layer"; [module_architecture.md](../technical/module_architecture.md#module-implementation-checklist) |
| 4 | Tailwind scanning through a generated `@source` list (verified with Tailwind 4.3.5) | Step 2 |
| 4 | `qs` naming for the whole product, shipped in the same release | [naming-conventions.md](naming-conventions.md); step 0 |
| 4 | SEO metadata through a `seo` view-context object | Below |
| 5 | Partial syntax: custom template tags, plus template partials for htmx fragments | Section 4, "Partial syntax" |
| 5 | Tokens in `oklch()` | Section 4, "Tokens and component classes" |
| 5 | Kit packaging: `quickscale_ui` for partials and tags; kit CSS as a managed file in `frontend/` | Step 2 |
| 5 | Extension model: `base.html` blocks, template overriding, nav/header slots (nav slots replaced in round 10) | Below |
| 5–6 | One release in verified phases (naming, then frontend; round 8 moved the kit spike ahead of naming); two releases weighed again in round 6 and rejected | Section 5, "Migration" |
| 6 | Kit widgets: native HTML first, then hand-written Alpine + `@alpinejs/focus`; WAI-ARIA + axe bar; Pines UI as reference only | Step 1 |
| 6 | Icons: `{% qs_icon %}` inlining vendored Lucide SVGs | Step 4 |
| 6 | Dark mode in `localStorage` with an inline head script, no cookie | Step 13; section 4, "Caching" |
| 6 | One htmx rulebook on `django-htmx` | Below |
| 7 | Cache-safe pages; anonymous-only caching, off at first | Section 4, "Caching" |
| 7 | No `hx-boost`: boost ignores the new page's `<head>`, so per-page island scripts and analytics page views would break; it can be added later without touching module templates | Section 4 |
| 7 | Strict CSP with the `@alpinejs/csp` build | Section 4, "CSP" |
| 7 | Forms through Django's `FORM_RENDERER` on the partials | Step 4 |
| 7 | No URL prefix for the default language | Section 4, "Cross-cutting rules" |
| 7 | DRF kept in this release, thin-adapter rule enforced; ninja decided with `headless` | Section 4, "API layer" |
| 8 | Endpoints the SPA used are kept as thin adapters, off by default on `standard` | Section 4, "API layer" |
| 8 | Module islands declared in a manifest `islands:` field | Step 12 |
| 8 | Kit customization: tokens, then a project CSS layer, then template overriding | Below |
| 8 | Kit React components in islands are managed theme files under the hash guard | Step 12 |
| 8 | Kit v1 includes the app set (table, empty state, loading indicator, toast, avatar, breadcrumb); the widget spike runs before step 0 | Steps 1 and 4 |
| 9 | Drift guard restated: kit regression snapshots of every partial, plus partial-vs-island parity only for components an island reuses; component classes are the source of truth | Step 14 |
| 9 | Component states use Radix's attribute vocabulary: Alpine widgets set the same `data-state` / `aria-*` attributes Radix sets, and component classes style only those | Steps 1 and 3 |
| 9 | Kit versioning: `quickscale_ui` ships in lockstep with the other QuickScale packages; `ui_contract: vN` is a separate integer bumped only by a breaking kit change, and each release supports exactly one; the managed kit CSS carries a version stamp that `quickscale check` compares with the installed package | Below |
| 9 | Theme value `showcase_react` is renamed `standard` in step 0; `quickscale plan` shows it as "QuickScale UI" (pages rendered by Django, with islands) next to "Headless" (`headless`, API only). The label names the option that renders pages with the `quickscale_ui` kit; the config value stays short and descriptive | Step 0 |
| 9 | One release tracked as milestones: M0 spike (step 1), M1 naming (step 0), M2 kit, base and module templates (steps 2–8 and 10; regrouped 2026-11-10 to match the roadmap), M3 module logic into services (step 9), M4 SPA retirement, islands, dark mode, drift guard (steps 11–14), M5 downstream (step 15); each milestone is green on its own | Section 5, "Migration" |
| 10 | Accessibility target: WCAG 2.2 AA; axe fails CI on `serious` and `critical` findings; the step 1 exit bar is final (P1) | Step 1; [design_system.md](../technical/design_system.md) |
| 10 | Tailwind scanning covers embedded modules only this release; a third-party module must be embedded to install; revisit when a real pip-installed module exists (P2) | Step 2 |
| 10 | Island data path: props and island endpoints use plain selector dicts; island endpoints validate input with Django forms and use no serializers; serializers stay in the opt-in API (P3) | Below |
| 10 | Navigation is a project-owned template changed by normal overriding; modules add no nav entries, and installing a module means adding its link by hand. Final, no revisit trigger (P4) | Below |
| 10 | `frontend_resources` (SA320) is deleted in this release; manifests that declare it fail hard; `headless` derives its API description from code through drf-spectacular (P5) | Step 0 |
| 11 | Anonymous-only caching uses a QuickScale cache middleware that bypasses requests carrying a session cookie, plus a documented CDN bypass rule; built when caching is turned on (P16) | Section 4, "Caching" |
| 11 | v1 does not install `LocaleMiddleware`, so no `Vary: Accept-Language`; revisit when i18n is scheduled (P17) | Section 4, "Caching" |
| 11 | Email colors: `oklch()` to hex in Python at `quickscale apply` or at runtime with caching, not in the Node stage (P18) | Section 6, "Not solved" |
| 11 | Step numbers stay as labels; a note gives the execution order (P19) | Section 5, "Steps" |
| 11 | M5 downstream adoption is a follow-up milestone after the release (P20) | Section 5, "Migration" |
| 11 | Island components are named **QuickScale UI React components** ("kit React components"): Radix primitives styled with the `quickscale_ui` component classes, seeded from shadcn. The React half of `quickscale_ui`, not a separate kit; we own the files, upgrade Radix through npm, and never pull shadcn updates or use the shadcn CLI (P21) | Section 4, "Islands"; [design_system.md](../technical/design_system.md) |
| 12 | The SEO head partial is `qs_head`; the shell head `qs_shell_head` emits the dark-mode bootstrap on non-SEO pages (P6; SA415) | Section 4, "Cross-cutting rules" |
| 12 | Variant sync test: `.qs-<component>-<variant>` selectors equal each tag's variants; size modifiers are a separate declared list (P7) | Below, "Variant sync" |
| 12 | Project variants through the `QS_UI_EXTRA_VARIANTS` setting, checked by the P7 test (P8) | Below, "Variant sync" |
| 12 | No `qs_slot`: modules document header markup the project adds by hand (P9) | Below, "Extension model" |
| 12 | Server HTML is the page: public content, links and filter/pagination URLs in server HTML; no widget fallbacks; JS failures detected in CI and production (P10) | Below |
| 12 | htmx rulebook text final: seven rules (submit, messages, 401/403, 422, errors, fragments, URLs) | Below |
| 13 | Test migration: one parity table per screen, filled in the commit that deletes the old test (P11) | Below, "Test migration" |
| 13 | `islands:` is a list of `{tag, entry}`; strict validation; props from `data-*` or a JSON child (P12) | Below, "Islands manifest" |
| 13 | Island budget: shared vendor chunk plus about 50 KB gzip per island through size-limit, warn then block (P13) | Below, "Island budget" |
| 13 | Drift snapshots: Chromium in the pinned Playwright Docker image, 0.1% tolerance (P14) | Below, "Drift snapshots" |
| 13 | Performance: blocking asset rule and query cap; Web Vitals and TTFB start as warnings (P15) | Below, "Performance budgets" |
| 13 | Caching: off by default; on needs the project setting and a per-view public marker; `max-age=300`, `stale-while-revalidate=86400` | Section 4, "Caching" |
| 14 | Naming renames (step 0 packages, labels, folders) block no frontend step; module templates move under current names and the rename moves them in one mechanical pass. Kit versioning checks (`ui_contract`, kit stylesheet stamp) ship in M2 as SA389 | Section 5, "Migration"; [roadmap](../technical/roadmap.md) |
| 15 | Steps 11–14 get coarse roadmap tickets now (SA390–SA393, M4), queued behind SA385 and filled out at M2 close | [roadmap](../technical/roadmap.md) |
| 15 | No effort estimate for the release or SPA retirement; finish M2 and look | Section 6 |
| 15 | Emails stay plain Django templates with inline CSS; no MJML | Section 6, "Not solved" |
| 15 | Single language stays, but template strings written or moved from M2 on are marked with `{% translate %}` / `{% blocktranslate %}`; `LocaleMiddleware` stays off (P17 unchanged) | Section 4, "Cross-cutting rules" |
| 15 | Pip-installed module CSS: P2 stands; nothing is designed until a real pip module exists | Step 2 |
| 15 | `headless`: DRF kept, theme switching refused permanently, parked until a real consumer (closes the round 7 ninja question) | [headless-theme.md](headless-theme.md) |
| 16 | Visitors get a browser-language suggestion banner; no IP geolocation and no automatic language redirect | Section 6, "Multi-language plan" |
| 17 | Multi-language support is proven in carau-web on v0.90 first, then its shared parts move here | Section 6, "Multi-language plan" |

Decisions not described elsewhere:

- **SEO metadata.** Views pass a `seo` object built by a helper; models with pages may offer
  `get_seo()`, used by both the view and the sitemap. Public pages without `seo` fail in debug
  and tests; logged-in pages get a default `noindex` object.
- **Extension model.** `base.html` exposes a fixed set of named blocks (`head_extra`, `header`,
  `nav`, `content`, `footer`, `scripts`); downstream projects customize through normal template
  overriding. Navigation is a project-owned template: the project edits it like any other
  template, and modules add no nav entries (round 10). There are no module slots: a module that
  wants a header action documents the markup the project adds by hand (round 12, P9).
- **Island data path.** Island props are plain dicts from the page's selector or service,
  embedded in `data-qs-props`. An island that loads or saves data after render calls a small
  module-internal endpoint on one of the two sanctioned JSON bases
  ([decisions.md](../technical/decisions.md#json-api-endpoint-base-contract): session auth,
  CSRF), validates input with a Django form, and returns the same selector output, with no
  serializer. It is not part of the opt-in API and ships with the island. DRF stays installed:
  the sanctioned bases and the webhook views are DRF views; only the public API and its
  serializers are opt-in (round 10).
- **htmx rulebook (round 12).** Helpers live in `quickscale_ui` on `django-htmx`, with one
  shared test helper; modules do not invent their own. Precedent: Hotwire/Turbo requires
  redirect-after-submit, 422 for invalid forms and full rendering of error responses.
  1. *Successful submit.* A submission that completes something (create, edit, checkout) answers
     with `HX-Redirect` to the next page (Post/Redirect/Get), never `HX-Location`. Inline actions
     (toggle, delete a row, like) return their fragment, plus out-of-band pieces when other parts
     of the page change.
  2. *Messages.* Django messages are swapped out-of-band into the single `#qs-messages` region in
     `base.html`, rendered with the kit alert partial. Middleware attaches them to every htmx
     response with pending messages, except a response carrying `HX-Redirect` or a bodyless
     response (`204`, `205`, `304`), where the messages wait for the next page; views never write
     the out-of-band markup. No `HX-Trigger` + JS toast mechanism.
  3. *Not logged in / 403.* Django answers an anonymous or expired session with a 302 to
     `LOGIN_URL` (not a 401), and htmx would follow it and swap the login page into the target.
     Kit middleware turns that redirect on an htmx request into `HX-Redirect` to login with
     `?next=` from the `HX-Current-URL` header (the page URL, never the fragment URL); a request
     without that header is refused. 403: the
     response sends `HX-Reswap: none` and `HX-Push-Url: false` and carries an out-of-band
     "You don't have permission" message for `#qs-messages`, so nothing swaps into the target,
     the denied URL is not pushed, and the kit response table ignores the denial page's
     title so the current page title stays unchanged. A logged-in user is never
     redirected to login.
  4. *Invalid form.* Re-render the form fragment with HTTP 422. The kit's htmx setup script sets
     `htmx.config.responseHandling = [{code: "204", swap: false}, {code: "[23]..", swap: true},
     {code: "422", swap: true}, {code: "403", swap: true, ignoreTitle: true},
     {code: "[45]..", swap: false, error: true}]`; the 403 entry lets its out-of-band message
     apply without merging the denial page's title or pushing its URL (rule 3). The P10 JS-on
     Playwright test covers "submit an invalid form → errors render".
  5. *Errors.* A page-targeted HTML 5xx replaces the whole body with the error page and
     reports the error; a fragment-targeted HTML 5xx keeps the page and its current results
     and shows the visible error message in place. Any other
     4xx on an htmx request shows the visible error message and reports it. A network
     failure (`htmx:sendError`) shows the visible "Something went wrong, reload" message and
     reports the error. All three go through the one global htmx error handler (P10); never a silent
     no-op. The handler also arms a once-only listener directly on the requesting element
     at `htmx:beforeRequest` time, so a failure that arrives after an overlapping swap
     detached that element is still reported and announced instead of being lost with it.
  6. *Serving fragments.* A fragment of the same page uses the same URL: a kit helper renders the
     `{% partialdef %}` partial when `request.htmx` is set and it is not a history-restore request
     (`request.htmx.history_restore_request`), and the full page otherwise. A history-restore
     request (Back after a pushed URL misses htmx's cache) always gets the full page; the P10
     JS-on test covers "filter, navigate away, Back, page intact". A fragment
     reused across pages or loaded lazily gets its own small URL, using the page's data-shaping
     function. No `hx-select` on heavy pages. Fragment responses are never page-cached: responses
     that vary on `HX-Request` and `HX-History-Restore-Request` send
     `Vary: HX-Request, HX-History-Restore-Request`, and the anonymous-page cache (P16) skips
     htmx requests.
  7. *URLs.* `hx-push-url="true"` for state a user would share or bookmark (filters, search,
     pagination, tabs that are real views); those URLs return the full page when loaded directly
     (P10). No push for actions or small updates (toggles, inline edits, lazy loads, polling);
     `hx-replace-url` only for live-typing inputs. Fragment URLs are normal resource sub-paths
     named for their content (`/tasks/list/`, `/orders/42/items/`), with no `_partials` prefix or
     `?fragment=` parameter; their URL names carry a `_fragment` suffix in the module namespace
     (`qs_tasks:list_fragment`). A non-htmx request to a fragment URL redirects to its parent
     page. Endpoint kinds stay separate: fragment URLs return HTML, island endpoints return JSON
     on the sanctioned JSON bases, the public API stays under `/api/`; htmx never calls JSON
     endpoints and islands never call fragment URLs.

  Helper code is written in step 4.
- **Server HTML is the page (round 12, P10).** No widget fallbacks; JS failures are loud and
  detected.
  - Public pages (hard rule): content, links, and the URLs for filters and pagination are in the
    server-rendered HTML, because crawlers and link previews read only HTML. This is not a
    fallback; GET forms enhanced with `hx-get` meet it at no extra cost.
  - No widget fallbacks anywhere (no carousel-as-list, dialog-as-link, tabs-as-`<details>`). A
    broken widget breaks visibly and is detected. Islands that need JS by nature (for example
    the WASM PDF tools) show only a one-line `<noscript>` message; the surrounding text and links
    still render on the server.
  - Logged-in pages: no JS-off rule; the same detection applies.
  - CI detection (Playwright): (1) JS-off test over a list of public URLs: key content, links and
    filter/pagination URLs present, and the filter form submits; (2) JS-on test fails on any
    uncaught exception or console error; (3) fails on any CSP violation
    (`securitypolicyviolation`); (4) every script and stylesheet URL in the rendered HTML returns
    200.
  - Production detection: JS error reporting (`window.onerror`, `unhandledrejection`) to the
    project's error tracker; a CSP `report-to` endpoint; one global `htmx:responseError` /
    `htmx:sendError` handler that reports and shows a visible "Something went wrong, reload"
    message; island elements report mount failures and render a visible error state; kit JS sets
    `data-qs-ready` on `<html>` after it initializes, so a synthetic check can alert on a page
    that never becomes ready.
- **Variant sync (round 12, P7, P8).** Variant classes are named `.qs-<component>-<variant>`;
  size modifiers (`.qs-btn-sm`) are a separately declared list per tag, not variants. A test
  checks that the variant selectors in the kit CSS equal each tag's allowed variants. Projects
  add variants through `QS_UI_EXTRA_VARIANTS = {"button": ["brand"]}`, and the same test checks
  them against the project CSS layer.
- **Kit customization.** A downstream project changes the look in this order: (1) tokens in its
  own `design/` files; (2) a project-owned CSS file in a later `@layer` that overrides or adds
  component classes, with `QS_UI_EXTRA_VARIANTS` so the `qs_ui` tags accept added variants;
  (3) Django template overriding of `qs_ui/<component>.html`. The managed kit CSS is never
  edited, so `quickscale update` never collides with project changes.
- **Kit versioning.** `quickscale_ui` is versioned in lockstep with the other QuickScale
  packages (0.90.x today), so its version number says nothing about compatibility. That is
  `ui_contract`'s job: an integer (`v1`, `v2`, …) bumped only when the kit removes or renames a
  component, variant, or tag argument. Adding one keeps the contract, so it is safe for every
  module. Each QuickScale release supports exactly one `ui_contract`; a module declaring another
  fails generation (hard break, section 8). The managed kit CSS starts with a stamp naming the
  package version that rendered it; `quickscale check` fails when the stamp differs from the
  installed package, so a stale CSS file never goes unnoticed.

- **Test migration (round 13, P11).** Before an `e2e/` scenario or Vitest page test is deleted,
  the same commit adds a row to that screen's parity table: old test → the Django view test or
  Playwright test that covers the same behavior. The tables together are the M4 exit evidence and
  are deleted when M4 closes; no separate tracking document. Django view tests (pytest +
  pytest-django) replace the ~21 Vitest page tests: status codes, template used, context, rendered
  content, form errors, and login and org access. Template tag tests check the kit's tag and CSS
  rules. Playwright keeps its config and the focused `make test-e2e` runner (part of
  `make check-release`), used only where a browser is needed: Alpine behavior, keyboard, axe,
  visual drift (step 14), and the JS-off and Back-button
  checks (step 5). Vitest stays only for islands. Moved scenarios find elements by role, label and
  text, never React test ids; today only `home.spec.ts.j2` already does.
#### M4 parity tables (SA390)

The tables record each deleted SPA screen test and the Django view test or Playwright check that
covers the same behavior. They are the M4 exit evidence and are deleted when M4 closes.

**Dashboard.**

| Deleted test | Replacement |
|---|---|
| `src/test/App.test.tsx` (dashboard heading) | `quickscale_core/tests/test_react_theme_integration.py::TestStarterThemeGeneration::test_theme_emits_server_rendered_pages`; generated `tests/test_example.py::TestProjectSurface::test_home_page_renders` |

**Profile.**

| Deleted test | Replacement |
|---|---|
| `src/test/AppRoutes.test.tsx` (profile route) | `TestStarterThemeGeneration::test_react_theme_django_templates_configured`; generated `test_profile_page_renders` |
| `src/test/ProfilePage` auth-link assertions | `TestStarterThemeAuthUrls` (all three cases) |

**Settings.**

| Deleted test | Replacement |
|---|---|
| `src/test/settingsPage.test.tsx` | `TestStarterThemeGeneration::test_theme_emits_server_rendered_pages`; generated `TestProjectSurface::test_settings_page_renders` |

**Organizations (list, create, dashboard, members, settings).**

| Deleted test | Replacement |
|---|---|
| `src/test/orgListPage.test.tsx`, `orgComponents.test.tsx`, `AppRoutes.test.tsx` (org routes) | `quickscale_modules/orgs/tests/test_views.py` (list, create, dashboard, members, settings) and `test_middleware.py` (org access); the module pages render on the kit |

**Blog.**

| Deleted test | Replacement |
|---|---|
| `src/test/App.test.tsx` (blog launcher route) | `quickscale_modules/blog/tests/` view tests; generated Playwright `public-pages.spec.ts` JS-off `/blog/` check |

**Listings.**

| Deleted test | Replacement |
|---|---|
| `src/test/App.test.tsx` (listings launcher route) | `quickscale_modules/listings/tests/` view tests; generated Playwright `/listings/` and filtered-page checks |

**CRM.**

| Deleted test | Replacement |
|---|---|
| `src/test/App.test.tsx` (CRM launcher route) | `quickscale_modules/crm/tests/` dashboard/API tests; `/crm/dashboard/` is the module page |

**Forms.**

| Deleted test | Replacement |
|---|---|
| `src/test/FormRenderer.test.tsx`, `formFields.test.tsx` | `quickscale_modules/forms/tests/test_views.py` server-page cases (render, 422, accepted submission) and `test_services.py` validation |

**Social public pages.**

| Deleted test | Replacement |
|---|---|
| `src/test/PublicSocialPages.test.tsx`, `socialLinkTreeStates.test.tsx` | `quickscale_modules/social/tests/` page tests; `TestStarterThemeModuleSurfaces::test_react_theme_renders_public_social_pages_server_side` and the two render cases |

**Root dispatch and seam.**

| Deleted test | Replacement |
|---|---|
| `src/test/RootDispatch.test.tsx`, `validateQuickScaleSeam.test.ts`, `useModules.test.tsx`, `analytics.test.ts`, `themeStore.test.ts` | `quickscale_core/tests/test_runtime_seam.py` (server module list); `TestStarterThemeGeneration::test_react_theme_analytics_support_stays_dormant_and_frontend_only` |

- **Islands manifest (round 13, P12).** `islands:` is a list of `{tag, entry}`, for example
  `{tag: qs-billing-plan-picker, entry: islands/plan_picker.tsx}`. `quickscale check` enforces: a
  valid custom-element name starting with `qs-<module>-`; `entry` resolves to a file inside the
  module; each tag is unique across all installed modules (checked at generation); unknown keys are
  an error, so a new field needs a deliberate schema change. Props come from the element's
  `data-*` attributes or a `<script type="application/json">` child, read by the shared mount
  helper; the manifest carries no per-island options.
- **Island budget (round 13, P13).** React and React DOM go in one shared vendor chunk, loaded
  once per page, with its own budget of about 50 KB gzip. Each island gets about 50 KB gzip on top.
  size-limit runs in CI over the islands the P12 manifest declares. It warns until the first two
  real islands ship; then each limit becomes the island's measured size plus about 20%, capped
  at 50 KB, and raising a limit takes a reviewed config change with a one-line reason. Public
  pages without islands request no island bundle, checked by the step 5 JS-off and public-page
  Playwright checks.
- **Drift snapshots (round 13, P14).** The official Playwright Docker image, pinned to the
  `@playwright/test` version; the two are bumped together in one commit that also regenerates the
  reference screenshots. Local kit fonts load before each capture (`document.fonts.ready`);
  animations are off (`animations: "disabled"`, `reducedMotion: "reduce"`); the viewport and device
  scale factor are fixed; light and dark mode are both captured. Tolerance starts at
  `maxDiffPixelRatio: 0.001`, is tuned once after the first real run, and is recorded with a
  one-line reason; loosening it later needs the same. `make ui-snapshots-update` is the only way to
  update references (the Docker image with `--update-snapshots`); host screenshots are never
  committed, and CI fails when a committed reference differs from what the pinned image produces.
  References are PNGs in git, reviewed in the PR diff; on failure CI uploads Playwright's HTML
  report. Keyboard, axe and behavior tests may also run in Firefox and WebKit when cheap;
  screenshot comparison is Chromium only.
  **Implementation note (2026-11-12).** The kit drift guard uses DOM/state, computed-style
  (light/dark) and head references in `quickscale_ui/tests`; the pinned-image PNG comparison
  moves to SA393 (c) by user decision. (c1) landed 2026-11-14: `make ui-snapshots` compares
  kit-partial PNGs in the pinned image, the pin tracks the Python `playwright` package, regeneration
  is `make ui-snapshots-update` (`--mode update`), and the lane writes its own HTML failure report.
  (c2) landed 2026-11-14 on the same lane: a scratch `showcase_react` project's dashboard, profile,
  settings and social pages, including the social fallback and enabled states, are rendered with
  fixed context and captured light/dark, and
  partial-vs-island parity server-renders the theme's kit React components from the spike's esbuild
  bundle and compares them semantically with the Django partials.
- **Performance budgets (round 13, P15).** (1) Asset rule, blocking from day one: a Playwright
  test loads each public page from the step 5 list and records every script and stylesheet. A page
  without islands may load only htmx, the Alpine CSP build, the kit script, and the kit and project
  CSS; anything else fails (island or vendor chunks, third-party scripts, a stray dev bundle). The
  roadmap's SA401 slice (a) implements (1) and (2) as generated pytest checks over each rendered
  page's HTML and SQL counts; the step-4 browser lane keeps its script and stylesheet return-200
  check.
  (2) Query cap, blocking: a pytest check per public page caps SQL queries with
  `django_assert_max_num_queries`. (3) Lighthouse CI on the same pages, median of 3 runs, as
  warnings: LCP ≤ 2.5 s, CLS ≤ 0.1, Total Blocking Time ≤ 200 ms as the lab stand-in for INP (the
  real INP target applies to field data), TTFB ≤ 800 ms. CLS blocks once the step 14 pages are
  stable; LCP and TBT block only if they prove stable on the CI runner, with budgets set from
  measured medians plus headroom, never looser than the "good" thresholds. FCP and Speed Index are
  reported, not budgeted. SA401 (b) landed 2026-11-14: the generated workflow audits the step-5
  public pages with Lighthouse CI, three runs per page, warning-only LCP ≤ 2.5 s, CLS ≤ 0.1,
  TBT ≤ 200 ms and TTFB ≤ 800 ms, and uploads every report; the lane follows the shell's enabled
  modules, so a page the project does not route is never requested.

### Open

Every open item below carries a **proposed** answer (written 2026-11-07, round 10 candidates).
A proposal is not a decision: it moves to the decision log only when approved, and the
alternatives then move to section 9. "Needed by" is the latest step that can start without it.

**Decide now:** P1–P5 decided in round 10, text corrections P16–P21 in round 11, P6–P10 and the
htmx rulebook in round 12, P11–P15 and cache lifetimes in round 13 (decision log).

**Later or elsewhere**

- bap-web listings: **decided 2026-11-12**: the `properties` app stays a project-level app on the
  kit partials, not moved into the listings module (SA396).
- Roadmap: scheduled 2026-11-07 as SA363 (spike), SA364 (module logic into services), SA365
  (Tailwind 4 and template scanning), SA366 (decision batch D1: P1–P5, P16–P21; closed 2026-11-08), SA367 (step 3),
  SA368 (decision batch D2: P6–P10, htmx rulebook; closed 2026-11-09), SA369 (step 0 decomposition). Steps 4–8 and 10 shipped as milestone M2 (SA375–SA385, SA388; closed 2026-11-13; steps 2–3 shipped as SA365 and SA367);
  batches D3–D5 (P11–P15) closed 2026-11-10 in round 13, so steps 11–14 are SA390–SA393 (round 15, 2026-11-11) and are M4. Added to M4 on 2026-11-14: SA401 (performance budgets, P15) and SA402 (public caching helper, section 4 "Caching").

## 8. Module contract changes

- Module templates may assume the theme's kit partials, Tailwind utilities, htmx, and Alpine
  exist; they use components only through kit partials, never kit class names directly.
- The generator derives each module's Tailwind `@source` path from its embedded folder
  (`modules/<name>/`); manifests declare nothing for this.
- Module manifests declare their reserved URL prefixes, which `quickscale check` uses for
  collision detection (public entry).
- All module pages, public and logged-in, are template views. Public ones return real 404s;
  logged-in ones are `noindex`.
- All module logic lives in services (binding rule in `module_architecture.md`). Template views
  call them directly; the optional API is a
  thin adapter over the same services (section 4, API layer).
- Rich widgets ship as custom-element islands, declared in the manifest's `islands:` field (tag
  name + entry file); the generator writes their Vite entries and `@source` paths.
- Serializers expose server-formatted display values for dates, numbers, and currencies
  (section 4).
- Module names follow [naming-conventions.md](naming-conventions.md): package and label
  `qs_<module>`, settings `QS_<MODULE>_*`, CSS `qs-<module>-*`; the conventions check fails
  otherwise.
- Public template views pass a `seo` context object (section 7); logged-in views get the default
  `noindex` one.
- Modules declare `ui_contract: v1`. A module without it, or with an unsupported version,
  **fails generation** (big bang, fail hard; section 5). A new `ui_contract` version is a hard
  break with no shims.
- Modules stop shipping general CSS; only content-specific styles are allowed.
- Modules render components through the kit's `qs_<component>` template tags, and add header
  no slots: a module documents any header markup the project adds by hand, and adds no nav
  entries (section 7, rounds 10 and 12).
- `headless` (see [headless-theme.md](headless-theme.md)): modules expose only their API; module
  templates are not emitted. A module with no API cannot be installed on `headless`.

## 9. Reserve, rejected, and parked options

Kept here so they are not re-proposed without new information. Rejections date from
2026-11-07 unless noted.

### Reserve: the prerender-centric plan

This was the plan until 2026-11-07. It keeps shadcn's React code as the only component source for
public pages and pays for it with build and serving machinery. **Revive it if** public pages turn
out to need Radix-grade UI throughout (not a few islands), or if keeping one component codebase
becomes a hard requirement.

| Name | Option | What it does | Why it is in reserve |
|---|---|---|---|
| Build-time prerender | **Build-time prerender of the React theme** (SA241 Decision 2 already rejected the Vite SSR variant for listings: no database at build, stale snapshot) | React Router 7 framework mode, `ssr: false`, `prerender()` reads slugs from Django at build time; static HTML served by Django; error pages prerendered into the template directory | Content is stale until rebuilt; needs a move from library mode to framework mode (or Vike/TanStack Start), hydration rules (no time, randomness, locale, or user at render; auth area as a placeholder), and a build that survives an unreachable database |
| Publish-time rebuild | **"ISR without Node"** | On publish, a background task rebuilds only that route into shared storage; the SPA shell + SEO head covers routes until rebuilt | Needs a task runner (the `tasks: none \| rq \| celery` setting in [headless-theme.md](headless-theme.md)), a worker with Node, shared storage, and dependency tracking (a new post also changes index, tag pages, and sitemaps) |
| JSX-to-template compiler | **React as a Django template compiler** | Route components with `<Dj.Var>`, `<Dj.For>`, `<Dj.If>` markers compiled into Django templates; data embedded with `json_script` for hydration; could also emit kit partials and email templates | Unproven; route components must use a template-safe subset; Radix parts become islands anyway. Not needed while templates are the base. No competitor does this, so it remains a possible differentiator |
| Public entry storage lookup | **Prerender-aware public entry** | Resolves Django route → prerendered file from shared storage → SPA shell, with a `routes.json` manifest checked by `quickscale check` | Only needed with build-time prerender |

### Rejected

| Name | Option | Why it doesn't work |
|---|---|---|
| shadcn template ports | **Django templates with shadcn ports** (Basecoat, `django-basecoat`, `shadcn-django`) as a fallback for dynamic pages | Absorbed into Template pages; the partials are built on our own kit (Basecoat CSS may only seed it) |
| `Vary: Cookie` page cache | Let `cache_page` and caches split entries by cookie | Analytics and other cookies make nearly every entry unique; CDNs often skip caching; session-bypass middleware instead (round 11, P16) |
| `LocaleMiddleware` in v1 | Install it now and strip or accept `Vary: Accept-Language` | Splits caches by browser language on a single-language product; deferred to i18n (round 11, P17) |
| Email hex from the Node build | Node writes a hex JSON that Python reads, or a hand-kept hex palette | Ties emails to the frontend build, or drifts from the tokens (round 11, P18) |
| Renumber steps | Renumber steps to execution order, or cite milestones only | Churns every step reference in roadmap and tickets for a label (round 11, P19) |
| M5 inside the release | Downstream adoption as release scope | Ties the release to paused downstream projects (round 11, P20) |
| "shadcn" island components | Keep calling island components shadcn, or give them a new kit name | Implies shadcn upstream updates; a new name adds a third meaning beside the package and the theme label (round 11, P21) |
| Inertia with SSR | Inertia **with SSR** | `inertia-django[ssr]` calls a separate render server: Node at runtime |
| Inertia without SSR | **Inertia.js without SSR** (`inertia-django` 2.0.0, Inertia v3) for the logged-in area | The logged-in area moved to templates (2026-11-07); Inertia would be a third rendering model |
| JSON variants registry | Component class strings in `variants.json`, read by Python template tags and React's `cva` (or a TS source generating it) | Replaced by CSS component classes (2026-11-07): needs a Python copy of `cva` and has no safe class merging in templates |
| SPA for logged-in screens | Keep the React SPA for the logged-in area, templates for public pages | Two stacks and two headers |
| Node SSR frameworks | Next.js, Remix, or Astro server output | Node render server at runtime |
| Bot prerendering | Dynamic rendering for bots (prerender.io, Rendertron) | Google calls it a workaround, and it adds an external service |
| Tailwind 3.4 | Stay on Tailwind 3.4 (`content` globs, JS preset) | Tailwind 4 for the long term; shadcn generates v4 code |
| Gradual migration | SPA and templates side by side, Django routes first, SPA catch-all last, deprecation windows | Big bang; only two small downstream sites |
| Scoped legacy module CSS | Modules without `ui_contract` load their CSS under a wrapper class with a warning | Fallback; replaced by fail-hard generation |
| Preact / Lit islands | Preact (`preact/compat`) or Lit (light DOM) as island runtimes | React only, one runtime |
| daisyUI 5 | daisyUI classes in templates and plain React in islands | Outside design language, needs token mapping, islands lose shadcn and Radix |
| daisyUI + untouched shadcn | Pegasus model: daisyUI templates, shadcn islands sharing only tokens | Breaks the shared component classes decision; drift never ends |
| Untouched shadcn in islands | Islands keep shadcn's `cva` strings, drift guard catches differences | Islands edit shadcn to the kit's classes |
| Logic in DRF views or serializers | Template views reuse DRF serializers, or logic stays in views | Services own all logic; serializers and forms only validate |
| Astro static site | Astro **static** build with shadcn React islands, next to the SPA | Works, but adds a second front-end app and router; templates + islands do the same with Django. (A separate `astro` theme that replaces the SPA is a different idea, listed as a later phase in [headless-theme.md](headless-theme.md)) |
| django-cotton, django-components, Jinja2 macros | Partial syntax alternatives | Django-cotton was discarded early; django-components is a second component framework beside React, with asset handling that overlaps Vite; Jinja2 moves off DTL, which allauth and module templates use; custom template tags need no dependency and validate variants |
| HSL or hex tokens | Keep HSL triplets, or plain hex/RGB | `oklch()`, matching shadcn on Tailwind 4 |
| Kit CSS via Docker reorder, npm package, or project-only kit | Node reads site-packages; a second npm package; no package | Managed theme file under the managed-file hash guard |
| Registry extension API | `register_nav_item()`-style hooks replacing the seam | Template blocks and overriding; no slots (round 12) |
| Two releases or interleaved work | Naming release first, frontend second; or both mixed | One release, verified phases (rounds 5 and 6; the spike-first order is round 8) |
| Widgets on Basecoat JS or React islands | Basecoat fully vendored (CSS + vanilla widget JS), or every dropdown/select/tabs as a Radix island | Basecoat JS is a third behavior tool beside htmx and Alpine (its CSS may still seed our kit); islands for common widgets put React on nearly every page |
| Pines UI as a dependency | Use an Alpine component collection as-is | Reference code only; its markup and accessibility need rewriting to the kit anyway |
| Icon sprite or icon font | Vite-built SVG sprite with `<use href>`; or an icon font | Inline SVG tag; sprite adds a build step and CDN/cross-origin issues, fonts have accessibility and rendering problems |
| Dark-mode cookie | Theme cookie read by Django (`Vary: Cookie`), or a cache key on the cookie value | `localStorage` + inline head script; a cookie breaks or complicates CDN caching for no gain |
| Per-module htmx handling | Each module picks its own redirect, messages, and error behavior | One rulebook on `django-htmx` |
| Cache everything, fill personal parts later | Cache pages for all visitors; header avatar, messages, and CSRF fetched by htmx/JS after load | Header flicker, extra request per page, more moving parts; anonymous-only caching instead |
| Per-object cache invalidation | Purge each object's page, index, tag pages, and sitemap on publish | Dependency tracking; a site-wide version bump instead |
| `hx-boost` navigation | Boosted links, with the htmx head-support extension or all scripts at the end of `<body>` | New `<head>` ignored, so island scripts and analytics break; subtle cleanup bugs |
| Standard Alpine, no CSP | Inline expressions in attributes; no CSP header (or CSP-style authoring without enforcement) | No protection, and a later move to CSP rewrites every widget; unenforced style erodes |
| Nonce for the dark-mode script | Per-request CSP nonce on the inline head script | A cached page would reuse one nonce; allowed by hash instead |
| crispy-forms, widget-tweaks | Third-party form rendering, or per-field classes in templates | A dependency and a second styling system; per-field classes bring drift back |
| Prefixed default-language URLs | `/en/…` on every URL from day one, or deciding later | Ugly for single-language sites, and deciding later risks changing every indexed URL |
| django-ninja in this release | Move module APIs off DRF in the big-bang release | Adds scope to the critical path; revisited with `headless`, made mechanical by the thin-adapter rule |
| Two API frameworks | DRF for modules, ninja only for `headless` | Breaks one framework for both options |
| Delete SPA-only endpoints | Remove endpoints only the SPA used; `headless` rebuilds them later, or drop the `headless` claim | `headless` needs them; after step 9 keeping them as thin adapters is cheap (round 8) |
| Island discovery by convention, or project-only islands | Any `modules/<name>/islands/*.tsx` becomes an entry; or modules ship no islands | Hidden magic with no declared tag name and nothing to fail hard on; project-only islands make every site rebuild module widgets (round 8) |
| Reuse `frontend_resources` for islands | Repurpose the SA320 field as the island declaration | It declares API subpaths and payload types; one field with two meanings (round 8) |
| Kit eject or tokens-only customization | Project copies and owns the kit; or only tokens may change | Eject ends updates and brings drift back; tokens-only is too rigid and invites hacks (round 8) |
| Project-owned island shadcn components | shadcn-style "you own the code" in the project | `shadcn add` overwrites the kit-class edits; islands drift from the kit (round 8) |
| Kit v1 without the app set; spike after step 0 | Only the ~15 public components, modules improvise tables and toasts; spike after the renames | Breaks "components only through partials" on day one; a failed spike after the renames wastes them (round 8) |
| Partial-vs-shadcn drift guard | Snapshot kit partials against shadcn components | Islands use the kit React components on the same classes, so it compares the same CSS with itself; replaced by kit regression + island parity (round 9) |
| Screenshot-free drift guard | Only axe and keyboard tests, no snapshots | Nothing catches visual regressions of the kit (round 9) |
| Own state classes | Alpine and edited islands toggle classes such as `.qs-open` | Two state systems; every shadcn island component needs extra edits (round 9) |
| Per-widget state handling | Each widget picks its own state mechanism | Guaranteed drift between template and island widgets (round 9) |
| Independent kit version axes | Its own semver for `quickscale_ui`, plus separate versions for `ui_contract` and the kit CSS, with a support range per release | Breaks the lockstep packaging; a compatibility matrix nobody maintains (round 9) |
| Unversioned kit | Always ship the latest kit CSS, no stamp or contract mapping | Third-party modules break silently; contradicts `ui_contract` (round 9) |
| `quickscale_ui_theme` as the theme value | Product-named config value matching the prompt label | Repeats "theme" in `theme:`, mismatches `headless`, and is one word from the `quickscale_ui` package; the prompt label carries the clarity instead (round 9) |
| Keep `showcase_react` or rename later | No rename, or a second breaking rename after this release | The name no longer describes the theme; a later rename is another breaking change (round 9) |
| Release without milestones | One story, no checkpoints | No visible progress; a frontend slip strands the rename work (round 9) |
| Component-to-partial compiler | Compile React components into Django **partials** at build time, as a separate tool | Presentational components only; superseded by the JSX-to-template compiler (now in reserve) |
| Report-only axe | AA as a goal, axe reports without failing CI | Regressions go unnoticed; contradicts fail-hard (round 10) |
| WCAG AAA | AAA as the accessibility target | Fights the shadcn palette; some criteria do not apply to a SaaS (round 10) |
| Pip-module class copies or prebuilt module CSS | `quickscale apply` copies pip modules' templates or class lists into `frontend/`; or pip modules ship prebuilt CSS | Stale managed files; module CSS returns. Deferred until a real pip module exists (round 10) |
| DRF serializers for islands | Islands always shaped by DRF serializers | Two or three data shapes for one page; logic drifts into serializers (round 10) |
| Islands on the public API | Islands call `/api/…` | Breaks when the API is off, the default (round 10) |
| Module nav slots or setting | Project nav from a setting plus module `qs_slot` nav entries; or manifest-declared nav written into a setting | Two mechanisms plus a hide mechanism; registry-like. Nav is a project template (round 10) |
| Keep `frontend_resources` | Keep it as the declared API list, or keep it unused | A hand-kept copy of the URL conf that drifts, or a dead field (round 10) |
| Keep `seo_head`, or split the head tag | Keep the SEO-only name; or `seo_head` plus a separate dark-mode tag | Breaks `qs` naming and hides the dark-mode script; two tags invite a missing one (round 12, P6) |
| Variants generated from CSS, or unchecked | Tags read their variant list from the kit CSS; or no sync test | CSS parsing at runtime is fragile and hides the list; without a test, drift ships (round 12, P7) |
| Free or override-only project variants | Tags accept any variant string; or projects override the partial to add a variant | A typo renders an unstyled component; whole-partial overrides go stale (round 12, P8) |
| `qs_slot` header slots | `header_actions` slot, or a broader set (`footer`, `user_menu`, `body_end`) | A permanent contract for few users; modules document markup instead, like nav (round 12, P9) |
| No-JS fallbacks, or a guideline | Every widget works without JS (public or everywhere); or progressive enhancement as an unchecked guideline | Per-widget fallback cost for little benefit; an unchecked guideline drifts. Detection instead (round 12, P10) |
| Test coverage percentage, or free rewrite | A coverage target for the SPA test move; or rewrite tests with no mapping | A percentage can't show which behavior was lost; a free rewrite loses behaviors silently (round 13, P11) |
| Rich or implicit `islands:` | Props schema, lazy loading and dependencies in the manifest; or islands found by folder convention | Guesses at needs no module has; a folder convention states no intent and finds collisions late (round 13, P12) |
| Fixed or no island budget | A hard limit before any island exists; or no budget | Blocks the first islands on an arbitrary figure; with none, pages grow heavier unnoticed (round 13, P13) |
| Three-browser or hosted snapshots | Snapshots in Chromium, Firefox and WebKit; or Chromatic/Percy | Triple the references and runtime, and Linux WebKit isn't Safari; a hosted service costs money, needs an account and Storybook or uploads (round 13, P14) |
| Asset rule only, or no performance budget | Only the asset list; or nothing | Misses slow responses and layout shift; with nothing, public pages get heavier unnoticed (round 13, P15) |
| Caching on by default, or none built in | Public caching on by default; or every project builds its own | One view missing `private` serves one user's page to another; per-project rebuilds get the guardrails wrong (round 13) |
| htmx variants | `HX-Location` after submit; `HX-Trigger` + JS toasts; 200 for invalid forms; redirect to login on 403; `_partials`/`?fragment=` URLs | Rulebook rules 1–7 (round 12) |

### Record: UI kit comparison (our own kit chosen)

Each candidate produces the same thing (a CSS file of `.qs-btn`-style classes on our tokens,
plus some JS for interactive widgets); they differ in who writes and maintains it. Flowbite,
Preline, and Tailwind Plus were also looked at and not chosen: each brings its own look and token
names, so it needs the same mapping work as daisyUI 5 with less adoption or a paid licence.

| | Basecoat (vendored) | daisyUI 5 | Our own kit |
|---|---|---|---|
| What we get | shadcn-look classes on shadcn's token names, plus small vanilla JS for dropdown, tabs, select, popover, toast | Mature classes and native-element widgets; its own token names and look | Classes written from shadcn's `cva` strings; widgets in Alpine + native `<dialog>`/`popover` |
| Look vs shadcn | Same | Needs a token mapping and tuning to look like shadcn | Same (copied strings) |
| Work up front | Copy files; adapt class names | Mapping file + theming | Write ~15 components and ~5 widgets |
| Long-term risk | Young, one main author; vendored, so a stall breaks nothing | Lowest | All maintenance ours; widget accessibility is ours to get right |
| Fit with "own the layer" | Medium: we vendor and then own it | Low: depends on an outside design language | High |

Static components (button, badge, card, alert, input, textarea, label, pagination, header,
footer) are the easy part for every candidate. The real difference is the interactive widgets
(dropdown, tabs, select, popover, toast, dialog) and their keyboard and focus handling. Our own
kit was chosen without a comparative spike; step 1 spikes only the own kit.

| Library | Age | Stars | State (checked 2026-11-07) | Use |
|---|---|---|---|---|
| Basecoat | since 2025-01 | 4.4k | active, 1.1.0; single main author (88% of commits) | candidate |
| daisyUI 5 | since 2020-11 | 42.8k | active, 5.7.x; widely adopted; also one main author, but a much larger user base | candidate |
| Flowbite | since 2021-07 | 9.4k | company-backed; large issue backlog; not shadcn look | not chosen |
| Franken UI | since 2024-03 | 2.6k | two contributors, quiet since 2026-06 | rejected |
| `shadcn-django` | since 2025-02 | 242 | last push 2026-01; one author | rejected |
| htmx | since 2020-04 | 49.6k | active, 2.x | step 2 tool |
| Alpine.js | since 2019-11 | 32.0k | active, 3.x | step 2 tool |

### Parked as research notes (not failed, not proven)

| Name | Option | What blocks it |
|---|---|---|
| Embedded V8 | Embedded V8 in Django (`mini-racer`) running `renderToString` | Last release 0.12.4 (2024-06), Python 3.8–3.12 only, looks unmaintained; V8 heap per worker; no Node APIs |
| WASM JS runtime | In-process JS through WASM (QuickJS/Javy + `wasmtime-py`, or `quickjs` bindings) | Needs a spike; QuickJS is slower than V8, so results need caching. Arguably within the constraint |

## 10. Background: prior art

### SaaS Pegasus

Checked 2026-11-06 against the Pegasus docs.

Pegasus renders every page with Django, mounts React only where a page needs it, and has **one
supported design system: Tailwind 4 + daisyUI 5**. Its other CSS themes (Bootstrap 5, Bootstrap
Material, Bulma) are deprecated. Its standalone React front end is still experimental ("not a
complete, production-ready app"), but since 2026.2 it is built on shadcn/ui, with colors mapped to
daisyUI theme variables, session auth through allauth's headless mode, and static hosting
(Cloudflare Pages, Netlify, S3) with `CORS_ALLOWED_ORIGINS`, `CSRF_COOKIE_DOMAIN`, and
`SESSION_COOKIE_DOMAIN` on the Django side. That is close to the
[headless theme](headless-theme.md) proposal.

| Version | Date | Change |
|---|---|---|
| 2025.3 | Mar 2025 | Tailwind 4 + daisyUI 5; shadcn theming moved to Tailwind `@theme`, components regenerated |
| 2025.10 | Oct 2025 | "Tailwind will be the primary CSS framework moving forwards." |
| 2026.2 | Feb 2026 | Standalone React front end redesigned with shadcn/ui; "Fixed shadcn/daisyUI CSS variable mappings" |
| 2026.3 | Mar 2026 | React auth pages use shadcn `Button`, `Input`, `Label` instead of daisyUI classes; `success`/`warning` tokens from daisyUI colors |
| 2026.4 | Apr 2026 | Django templates can output native daisyUI classes (`btn btn-primary`) instead of `pg-` helpers |

| Library | Renders in | Role in Pegasus |
|---|---|---|
| daisyUI | Django templates and React (CSS classes) | always on; the shared core |
| Flowbite | Django templates, htmx (vanilla JS) | optional, template-side interactivity |
| shadcn/ui | React only | optional demo dashboard; component library of the standalone React front end |
| Tailwind UI / Plus | anywhere | suggested only |

| Criterion | daisyUI | Flowbite | shadcn | Bootstrap / Bulma |
|---|---|---|---|---|
| Usable in Django templates | yes (classes) | yes (classes + JS) | no (React only) | yes |
| Usable in React | yes (classes) | via flowbite-react, outside Pegasus | yes (native) | yes |
| Interactive behavior | CSS-only or minimal; add Alpine/htmx | vanilla JS included | Radix (strongest) | Bootstrap JS |
| Accessibility of complex widgets | basic | medium | best | medium |
| Default visual polish | good, somewhat theme-like | good | best | dated |

**How Pegasus keeps one look:** templates use daisyUI, React uses shadcn, and **only tokens are
shared** (shadcn's CSS variables mapped onto daisyUI's). Components are implemented twice.

**Reading for QuickScale:** the templates-first base is structurally the Pegasus model (Django
renders, React where needed), and it shares the same cost: components exist twice. It goes
further in three ways: component classes are shared, not only tokens; module templates
reach components only through owned kit partials, so the kit underneath can change; and the
visual drift test (drift guard) has no Pegasus equivalent. Pegasus moved its React front end's auth pages
to shadcn (2026.3); this base keeps auth in templates instead, so `standard` has one auth
implementation (`headless` uses allauth's headless API and renders no auth pages).

### Other competitors, filtered by the constraint

- **Laravel and Rails React starter kits** (Laravel 13, React 19, Inertia v3, shadcn, Tailwind 4):
  one design system, but SEO through Inertia SSR, which needs Node at runtime (rejected: Inertia with SSR). Without SSR
  they have our SPA's problem.
- **Next.js SaaS kits** (ShipFast, Makerkit, Supastarter): SEO through a Node server. Excluded.
- **Rails 8 + Hotwire, Laravel Livewire, Phoenix LiveView, Django + htmx:** one renderer, so one
  design system, with JS added only where needed. Closest to this base; they give up Radix-level
  widgets unless they add islands, which islands do.
- **TanStack Start, Vike:** prerender at build time with no runtime server. Alternatives to build-time prerender
  (in reserve).
- **Shopify Hydrogen, Remix SaaS kits:** need a runtime server. Excluded.

Pattern: every competitor with **one** design system either has a JS server at runtime or drops
React for public pages. This base takes the second route and keeps React only for
islands. Competitor entries other than Pegasus have not been re-verified against current docs.

## Sources

Checked 2026-11-06:
[Choosing a CSS Theme](https://docs.saaspegasus.com/css/overview/) ·
[Tailwind CSS](https://docs.saaspegasus.com/css/tailwind/) ·
[Pegasus CSS](https://docs.saaspegasus.com/css/pegasus-css) ·
[Release notes](https://docs.saaspegasus.com/release-notes/) ·
[Standalone React front end](https://docs.saaspegasus.com/experimental/react-front-end/) ·
[inertia-django v2.0.0](https://github.com/inertiajs/inertia-django/releases/tag/v2.0.0) ·
[Inertia docs](https://inertiajs.com/docs) ·
[React Router pre-rendering](https://reactrouter.com/7.9.4/how-to/pre-rendering) ·
[django-basecoat](https://pypi.org/project/django-basecoat/) ·
[mini-racer](https://pypi.org/project/mini-racer/0.12.4) ·
[Launch starter kit (Laravel + Inertia SSR)](https://packagist.org/packages/nckrtl/launch-starter-kit)

Library stats checked 2026-11-07 through the GitHub API:
[Basecoat](https://github.com/hunvreus/basecoat) ·
[daisyUI](https://github.com/saadeghi/daisyui) ·
[Flowbite](https://github.com/themesberg/flowbite) ·
[Franken UI](https://github.com/franken-ui/ui) ·
[shadcn-django](https://github.com/SarthakJariwala/shadcn-django) ·
[htmx](https://github.com/bigskysoftware/htmx) ·
[Alpine.js](https://github.com/alpinejs/alpine) ·
[Lit](https://lit.dev) ·
[Preact](https://preactjs.com)
