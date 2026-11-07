# Shared design system: one look for the React theme and Django-rendered pages

Status: proposal. Not on the roadmap and not authoritative; no story ID is assigned yet. Written
2026-11-06 on `v90` at `d3a17a6b` from a read of the `showcase_react` theme templates and the
module templates. Restructured 2026-11-07 around a **templates-first base** (Django templates by
default, htmx/Alpine when needed, React + shadcn only where a widget or area needs it), after a
read of the bap-web and experto-ai-web sources. The earlier prerender-centric plan (R1, R14, R11)
is kept in reserve in section 9. No runtime behavior or template was changed.

Adopting this base **supersedes recorded decisions**: the Frontend Rendering Decisions (SA241) and
the approved frontend stack in `docs/technical/decisions.md`, and the blog module's SEO scope
boundary. Section 3 lists them; nothing here takes effect until those entries are changed.

**How to read this doc:** sections 1–3 describe the problem. Section 4 is the base we iterate on,
and section 5 its implementation steps. Section 6 is the status of what the base solves, partly
solves, and does not solve: start there to keep refining. Section 7 lists open decisions, and
section 8 what changes for module authors. Reserve, rejected, and parked options are in
section 9.

## 1. Problem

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
- Everything else is open, including the router, the component library, and the Tailwind version.

Theme facts that matter (from `themes/showcase_react/package.json.j2`): `react-router-dom` 7 in
library (SPA) mode, `tailwindcss` 3.4, Vite 8. Python is 3.14.

## 3. Current state

What is already shared:

- `themes/showcase_react/templates/base.html.j2:24-26` loads the SPA's compiled `index.css`, so
  the design tokens (`--background`, `--primary`, `--card`, `--radius`, …) from
  `design/tokens.css` and `design/tailwind.preset.js` reach Django pages.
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
  inline `<style>` (`.qs-topbar`, `.qs-main`, `.qs-alert`; lines 28–103) instead of reusing the
  SPA's components. Any change to the React header leaves the Django header behind.
- **Components.** Module templates use their own classes (`.blog-nav`, `.listings-content`, …),
  not shadcn's Card, Button, Badge, or Pagination.
- **Hand-written module CSS**, about 1,100 lines in total: `auth.css` 366, `billing.css` 399,
  `crm.css` 115, `listings.css` 113, `blog.css` 109.
- **Tailwind cannot be used in templates.** `tailwind.config.js` scans only `./index.html` and
  `./src/**/*.{js,ts,jsx,tsx}`, so any Tailwind class written in a Django template is purged from
  `index.css`. That pushes templates toward hand-written CSS.

Root cause: shadcn components exist **only as React code**, and templates have no shared
component layer of their own. Django templates can share the tokens but not the components.

### Recorded decisions this proposal would change

| Decision (in `docs/technical/decisions.md`) | What it says today | What this base needs |
|---|---|---|
| Frontend Rendering Decisions, Decision 1 (SA241) | New application and public pages are React surfaces; module Django pages stay Django until an SA154 item promotes them to React; ❌ a second frontend stack or design source | New public and content pages start as templates; module pages move onto `ui/` partials instead of being promoted to React. "One design source" is redefined as tokens + R12 class strings (section 1) |
| Frontend Rendering Decisions, Decision 2 (SA241) | Public catalog and detail pages stay React; Django fills head + crawler summary; ❌ Django-rendered property pages that replace the React surface | Django-rendered catalog and detail pages replace the React surface; the summary becomes the page. Decision 2's rejection of build-time prerender (stale snapshot) still holds and matches R1 being in reserve |
| Approved frontend stack | React 19+, Vite, shadcn/ui, Tailwind, React Router 7, …; adding or swapping a frontend dependency needs a decision entry; pins in `implementation_contract.md` | Entries for htmx, Alpine.js, vendored Basecoat, `django-vite`, and the Tailwind 4 pin |
| Blog module scope boundary | Open Graph and JSON-LD are out of scope for the blog module | Blog SEO metadata through R2 (`seo_head`) and `BlogPosting` JSON-LD |
| SA154 roadmap item | Promote property/React pages only for a concrete consumer | The promotion direction reverses: pages move to templates, not to React |

Decisions that already agree with this base: `auth` and `billing` keep their Django pages
(Decision 1), and the rejection of Vite SSR prerender and runtime Node (Decision 2).

## 4. The base: templates first

Every page starts at the bottom of a ladder and moves up only when the step below gets awkward:

| Step | Tool | Use it for |
|---|---|---|
| 1 | **Django template** + `ui/` partials + Tailwind | Every public and content page by default |
| 2 | + **htmx** and/or **Alpine** | Partial updates (filters, pagination, inline forms); small client behavior (toggles, conditional fields, galleries) |
| 3 | + **R17 island** (React + shadcn inside a custom element) | A widget beyond Alpine: map search, calculator, booking calendar, rich editor, chart |
| 4 | **SPA route** | An area that is an app: shared client state across the screen, many interacting widgets |

The SPA's own logged-in screens (dashboard, orgs, profile, settings) are already at ladder step 4
and stay there; the base does not require rewriting them. The logged-in module pages that are
Django today (billing dashboard and checkout results, CRM dashboard) stay templates and move onto
`ui/` partials. Where new logged-in
screens start is an open decision (section 7).

### Layers

| Layer | Job | Choice |
|---|---|---|
| Tokens | Colors, radius, fonts, dark palette | Existing `design/tokens.css` (`--background`, `--primary`, …), unchanged |
| Variants registry (R12) | Component class strings (button, badge, card, alert, input, …) | One neutral file (TS/JSON) read by template tags and by React's `cva`; Tailwind scans it |
| `ui/` partials | The only component API module templates may use (`{% ui_button variant="primary" %}`, card, badge, alert, input, select, dialog, pagination, header, footer) | QuickScale-owned, built on R12 |
| Partial internals | shadcn look and widget behavior | **Basecoat**, vendored (copied into the theme, MIT), not a runtime dependency. Native `<dialog>`, `popover`, `<details>` where they suffice |
| Interactivity | Partial updates; small client behavior | **htmx** and **Alpine**, loaded only where a page needs them |
| Islands (R17) | Widgets beyond Alpine | Custom elements; React + shadcn inside by default |
| App | Logged-in areas | React SPA as today, `noindex` |
| CSS build | Utilities + component classes | Tailwind 4 (automatic template detection; required by Basecoat). Prebuilt `qs-modules.css` for `headless` |

### Which page gets what

| Page | Examples | Head | Body |
|---|---|---|---|
| Public and content pages | landing, pricing, about, blog index/posts/tags, listings index and detail, docs, per-org public pages, social public pages (link tree, embeds), public forms (`/forms/:slug`), auth pages | R2 | Templates + `ui/` partials, htmx/Alpine as needed |
| Filtered, searched, page 2+ views | listings filters, search results, blog page 2+ | R2, `noindex` + canonical to the unfiltered page where the filter set should not be indexed | Same templates, htmx with `hx-push-url` |
| Rich widgets on those pages | map search, calculators | — | R17 island; indexable text stays in the template |
| Drafts and previews | unpublished posts and listings | `noindex` | Same template view behind a permission check |
| Authenticated app | SPA screens: dashboard, orgs, profile, settings | — (`noindex`) | SPA as today |
| Logged-in module pages | billing dashboard and checkout results, CRM dashboard | — (`noindex`) | Templates on `ui/` partials, as today but without module CSS |
| Error pages | 404, 500 | — | Django templates on `ui/` partials (the 500 page uses no database) |
| Emails | notifications, auth emails | — | Templates with tokens resolved to literal values (section 6) |

Guard on top of all of it: **E**, visual snapshots comparing the `ui/` partials with their shadcn
counterparts.

The same templates serve both themes. On `showcase_react` the SPA shell answers only the app
routes; on `headless` ([headless-theme.md](headless-theme.md)) there is no SPA and the template
pages are all there is. Either way the template path runs on every project, so it cannot rot as a
rarely used fallback.

Today the social public pages are Django templates whose content is a client-rendered React
surface, so crawlers see no content; under this base their content moves into the template, and
any widget that needs React stays as an R17 island.

### Options in this base

| Order | # | Option | Pros | Cons | Status |
|---|---|---|---|---|---|
| 0 | — | **Measure**: Search Console coverage and URL Inspection rendered HTML on bap-web and experto-ai-web | Baseline to verify the change; costs an hour | None | **Do first** |
| 1 | R2 | **Django renders `<head>` for every route** (title, description, Open Graph, canonical, JSON-LD, `hreflang`, theme class) through one `seo_head` partial, plus sitemaps. Generalizes SA241 Decision 2's head fill from listings to every route | About a day, since the listings fill and sitemap exist; fixes link previews, AI crawlers, and titles at once; helps the SPA routes that remain | None for template pages; SPA routes still need JS for the body | **Do** |
| 1 | R15 | **One public entry.** Django resolves every request in a fixed order: Django route → SPA shell (app prefixes only) → real 404 | Route order lives in one place; no soft 404s | None notable | **Do** with R2 |
| 2 | R12 | **Shared variants registry.** Component class strings in one neutral file. Template tags output them; React's `cva` reads them; Tailwind scans the file | One source for class strings; removes most module CSS; bounds the class set so a prebuilt CSS file is possible | Markup structure still exists twice (partials and shadcn) | **Do** |
| 3 | R16 | **Server-rendered public pages**: templates on `ui/` partials (vendored Basecoat) + htmx/Alpine | Real HTML on every response; always fresh; no prerender, rebuild worker, or shared storage; one renderer for both themes | Components exist twice (partials and shadcn in the SPA); public JSX in downstream apps is rewritten | **Do**: the base |
| 4 | R17 | **Custom-element islands** for widgets beyond Alpine | Real shadcn where it matters; htmx-safe lifecycle; only pages with an island ship its JS | Node build stays (allowed); islands render client-side only | **Do** as the escape hatch |
| 5 | E | **Visual snapshot test**: `ui/` partial vs shadcn component must match | Catches remaining drift | Setup and threshold tuning | **Do** |

### R16: templates on vendored Basecoat

**Why vendor Basecoat and wrap it in `ui/` partials.** Basecoat is active (1.1.0, 2026-10-23,
about 4.4k stars) but young (created 2025-01) and mostly one author's work (88% of commits). Module
templates never use Basecoat class names directly, so if it stalls, only the partials' internals
change: to daisyUI 5 themed with our tokens (the durable alternative; Pegasus's default), to
Tailwind Plus markup, or to hand-written Tailwind. That is about 15 files, not every module
template. This is the same copy-and-own model shadcn uses.

| Library | Age | Stars | State (checked 2026-11-07) | Use |
|---|---|---|---|---|
| Basecoat | since 2025-01 | 4.4k | active, 1.1.0; single main author | **default internals**, vendored |
| daisyUI 5 | since 2020-11 | 42.8k | active, 5.7.x; widely adopted; also one main author, but a much larger user base | **swap-in** if Basecoat stalls or longevity matters more than exact shadcn look |
| Flowbite | since 2021-07 | 9.4k | company-backed; large issue backlog; not shadcn look | not chosen |
| Franken UI | since 2024-03 | 2.6k | two contributors, quiet since 2026-06 | rejected |
| `shadcn-django` | since 2025-02 | 242 | last push 2026-01; one author | rejected |
| `django-cotton` | since 2024-06 | 1.2k | active | optional partial syntax (open decision) |
| htmx | since 2020-04 | 49.6k | active, 2.x | interactivity, ladder step 2 |
| Alpine.js | since 2019-11 | 32.0k | active, 3.x | interactivity, ladder step 2 |

### R17: custom-element islands

Every island is a custom element, whatever renders inside it. This generalizes the existing
social mechanism (`renderQuickScaleRoot(surface)` mounted from a Django template, section 3):
same idea, with a lifecycle that survives htmx swaps and one entry per island.

```ts
class MortgageCalculatorEl extends HTMLElement {
  root?: Root
  connectedCallback() {
    this.root = createRoot(this)
    this.root.render(<MortgageCalculator {...JSON.parse(this.dataset.props!)} />)
  }
  disconnectedCallback() { this.root?.unmount() }
}
customElements.define('mortgage-calculator', MortgageCalculatorEl)
```

- Templates use plain tags (`<mortgage-calculator data-props='…'>`), written through an
  `{% island %}` tag; `django-vite` loads one Vite entry per island from `src/islands/`, so only
  pages with an island ship its JS.
- htmx swaps mount and unmount islands automatically through the custom-element lifecycle; bare
  React roots would need manual `htmx:load` / `htmx:beforeCleanupElement` handling.
- Default inside: **React + real shadcn**, reusing the SPA's toolchain and components. **Preact**
  (`preact/compat`, about 4 KB) where bundle size matters and the Radix parts used are tested.
  **Lit** (light DOM via `createRenderRoot() { return this }` so Tailwind applies) where a widget
  should outlive React.

### Cross-cutting rules

- **One owner per DOM subtree.** A template region belongs to htmx/Alpine or to an island, never
  both; island containers carry `x-ignore`. Islands talk to Alpine and to each other only through
  bubbling DOM `CustomEvent`s. If islands start sharing state, the area is an app and becomes a
  SPA route.
- **Indexable content stays in the template.** Islands and Alpine add behavior; text that should
  rank is rendered by Django.
- **Components only through `ui/` partials.** Module templates never use Basecoat, daisyUI, or
  ad-hoc component classes directly; Tailwind utilities for layout are fine.
- **Server-formatted display values.** Dates, numbers, currencies, and plurals are formatted by
  Django. Serializers send display strings next to raw values (`published_at` +
  `published_display`) so islands and the SPA show the same text as templates.
- **One head partial.** `seo_head` (R2) is the only place that emits meta tags, `hreflang`, and the
  dark-mode class or bootstrap script.
- **Django owns language.** `i18n_patterns` and `LocaleMiddleware` decide the language; UI strings
  for islands and the SPA come from Django catalogs exported to JSON at build time.

### Fit with the downstream apps

Sources read 2026-11-07.

- **experto-ai-web:** public routes are `/`, `/about`, `/services`, `/case-studies`,
  `/case-studies/:slug`, `/contact`, `/links` (about 900 lines of TSX). Content is static
  (`data/siteContent.ts`); the `motion` library is imported only by the authenticated
  `Dashboard.tsx`, so public pages use CSS transitions only; dark mode is a persisted zustand
  store (becomes the step 11 cookie). Plain templates plus Alpine cover it. Its planned blog is the
  blog module's templates as they are; case studies can become blog posts or follow the same
  pattern.
- **bap-web:** public pages are home, property list with search, property detail with gallery,
  about, contact, privacy, social link tree and embeds. No maps; the only carousel-like part is
  `PropertyGallery.tsx` (an image index plus a Radix fullscreen dialog). The search bar and price
  slider become a GET form with `hx-get` + `hx-push-url`; the gallery becomes Alpine state plus a
  Basecoat or native `<dialog>`. The one large job is `pages/Contact.tsx` (1,894 lines): a
  relocation questionnaire with about 20 conditional option sets, which becomes a Django form with
  Alpine `x-show` branches or an htmx wizard. `properties/public_pages.py` (the SA241 Decision 2
  mechanism) already renders a per-request head and an HTML summary under the React shell; that
  summary becomes the page. Live
  checks showed a soft 404: `/propiedades` returns 200 with the title "bap-web". Its planned blog
  is the blog module; its listings are either the listings module or the existing `properties`
  app on the same partials (section 7). A future map search is the first natural island.

### Viable, but later

| # | Option | Why later |
|---|---|---|
| R4 | **Inertia.js without SSR** (`inertia-django` 2.0.0, Inertia v3) | Could replace the SPA's separate API layer for logged-in areas (Django routing, props from views). Does not touch public pages, which are templates |

## 5. Implementation steps

Before any code change, record the decisions listed in section 3 (`decisions.md`,
`implementation_contract.md` pins, a roadmap note on SA154).

0. **Measure.** Search Console coverage and URL Inspection on bap-web and experto-ai-web, as the
   baseline to verify steps 1 and 5–6.
1. **Head, sitemaps, and public entry (R2 + R15).** One `seo_head` partial fills `<title>`, meta
   description, Open Graph, canonical, and JSON-LD per route from module data, for template pages
   and the remaining SPA routes, building on the SA241 Decision 2 head fill. Extend the existing
   listings `sitemap.xml` to the blog. Django resolves Django routes
   first, then serves the SPA shell only under app prefixes, and returns a real 404 otherwise,
   instead of the current 200 from the SPA catch-all. Filtered and search views get `noindex` and
   a canonical to the unfiltered page where needed. Unpublished or deleted objects return 404 (or
   410); renamed slugs get a 301. `quickscale check` fails when module-declared public prefixes
   overlap each other or the SPA's app prefixes.
2. **Tailwind 4 and template scanning.** Upgrade the theme to Tailwind 4 and add the project and
   installed-module template folders to its sources, generated from the module list.
3. **Variants registry (R12).** Move `cva` variants into one neutral file; React's `ui/`
   components read it; add `ui_*` template tags that output the same class strings; add the file
   to Tailwind sources.
4. **`ui/` partials on vendored Basecoat.** Copy Basecoat's CSS and JS into the theme; build the
   partials (button, badge, card, alert, input, select, textarea, checkbox, radio, dialog,
   dropdown, tabs, pagination, header, footer, flash messages) on R12. Replace the inline `<style>`
   in `base.html.j2` with the header, main, and alert partials. Decide partial syntax first
   (section 7).
5. **Blog.** Move the blog module's public templates onto `ui/` partials, delete `blog.css`, keep
   only prose styles (possibly `@tailwindcss/typography`). Pagination and tag filters through
   htmx. JSON-LD `BlogPosting` (needs the blog scope-boundary change, section 3).
6. **Listings.** Same for the listings module: index with htmx filters and `hx-push-url`, detail
   with JSON-LD, gallery through Alpine and `<dialog>`. Delete `listings.css`.
7. **Auth.** Keep allauth's templates as the auth UI on both themes, moved onto `ui/` partials;
   delete `auth.css`. One implementation and one set of email links on both themes. SPA routes
   redirect unauthenticated users to the Django login page and back.
8. **Remaining module templates** (billing pricing, dashboard and checkout results; CRM
   dashboard; forms `form_page.html`; error pages): onto `ui/` partials; delete their CSS. Render
   the social link tree and embeds content in their templates instead of a React surface.
9. **Island convention (R17).** `src/islands/` entries, the custom-element wrapper, the
   `{% island %}` tag, `django-vite` loading per page, and one documented example island.
10. **Prebuilt CSS for `headless`.** In the theme package's CI, build `qs-modules.css` from the
    R12 file, the vendored Basecoat CSS, and all module templates, so `headless` projects get
    styled module pages without a Tailwind build.
11. **Dark mode.** The tokens already define a `.dark` palette and the preset uses
    `darkMode: ["class"]`, but the theme has no toggle yet. Store the preference in a cookie;
    Django sets `<html class="dark">` server-side on every page through `seo_head`. A short inline
    script handles only the "follow system" preference, which the server cannot know. The toggle is
    an Alpine component in templates and reads the same cookie in the SPA.
12. **Drift guard (E).** Playwright snapshots of header, card, button set, alert, and form fields
    rendered by the partials and by shadcn, per module; a conventions check in
    `scripts/module_conventions/` against module CSS, direct Basecoat/daisyUI class names in module
    templates, and a missing `ui_contract` declaration (section 8).
13. **Downstream adoption.** experto-ai-web first (static pages, smallest), then bap-web (search,
    gallery, then the contact questionnaire). Compare against the step 0 baseline.
14. **Later: emails and i18n** (section 6).

## 6. Status: what the base solves

The base solves the two main problems: real HTML on every public page, and one design system
(tokens + R12 class strings + `ui/` partials, guarded by E). It is an architecture direction, not
a complete design.

### ✅ Solved

| Problem | Solved by |
|---|---|
| Titles, meta tags, link previews, AI crawlers | R2 |
| Body SEO for public pages (marketing, blog, listings, per-org, social, forms) | R16: full HTML per request |
| Fresh content without rebuilds | R16: rendered per request |
| Class drift between React and Django | R12 |
| Hand-written module CSS | `ui/` partials (steps 4–8) |
| Soft 404s, unpublished content, renamed slugs | R15 + views: 404/410, 301 (step 1) |
| Route conflicts | Django's resolver plus `quickscale check` on module prefixes and SPA app prefixes (step 1) |
| Multi-instance deploys | Nothing is generated at runtime; no shared storage needed |
| Hydration mismatches | None on template pages; islands render client-side only |
| Drafts and previews | Same template view behind a permission check, `noindex` |
| Auth pages | One template implementation on both themes (step 7) |
| Error pages | Django templates on `ui/` partials |
| `headless` theme CSS | Prebuilt `qs-modules.css` (step 10) |
| Rich widgets on public pages | R17 islands with real shadcn |
| Dark mode without a flash | Cookie + `seo_head` (step 11) |
| Logged-in app | Stays a SPA, `noindex` |

### 🟡 Partly solved

| Area | What the base covers | What's missing |
|---|---|---|
| Two component implementations | `ui/` partials and shadcn share tokens and R12 class strings; E snapshots catch drift | Markup structure and widget behavior exist twice; every new shadcn component used in templates needs a partial |
| Basecoat maturity | Vendored behind `ui/` partials; daisyUI 5 as the swap-in | A swap is still partial-internals work plus a re-run of E |
| SPA vs templates for new logged-in screens | The ladder says start low, move up when awkward | No rule yet for where a new screen starts; mixed areas risk two styles of the same feature |
| Islands | Convention, lifecycle, one-owner rule | Island bundle budget not set; island content is not indexable (by design); on `headless` (no Node) a module island works only if the theme package ships it prebuilt |
| Third-party modules | `ui_contract` declaration, scoped legacy CSS, conventions check and E per module | Compliance is visible, not enforced |
| Recorded decisions | Section 3 lists every entry to change | Not changed yet; until they are, this base contradicts `decisions.md` |
| Downstream migration cost | experto-ai-web is small; bap-web's pages map cleanly | bap-web's `Contact.tsx` questionnaire is a real rewrite; bap's `properties` app vs the listings module is undecided |

### ❌ Not solved (direction recorded)

- **Emails.** Direction: Django email templates built on the same tokens resolved to literal
  values at build time (email clients don't support CSS variables), with MJML if layouts need it.
- **i18n.** Direction: Django owns language (section 4); templates use Django's `trans`; island
  and SPA strings come from Django catalogs exported through `JavaScriptCatalog`; R2 emits
  `hreflang` and per-language sitemaps. Until this is scheduled, v1 is **explicitly
  single-language**.

## 7. Open decisions

- Whether to supersede SA241 Decisions 1–2 and the frontend stack entry (section 3); everything
  else depends on it.
- `ui/` partial internals: vendored Basecoat (default) or daisyUI 5.
- Partial syntax: `ui_*` template tags with `{% include %}`, or `django-cotton` (`<c-button>`).
- Default island runtime: React (default), Preact, or Lit, and an island bundle budget.
- Where new logged-in screens start: templates (ladder step 1) or the SPA.
- bap-web listings: migrate the `properties` app to the listings module, or keep it on the same
  partials as a project-level app.
- Whether to adopt Inertia without SSR (R4) for the logged-in area.
- Whether non-compliant third-party modules only warn, or fail generation.
- Visual diff threshold and which browsers to snapshot.
- When to lift the single-language limit; whether emails need MJML.
- Roadmap: whether to schedule this, and under which story ID.

## 8. Module contract changes

- Module templates may assume the theme's `ui/` partials, Tailwind utilities, htmx, and Alpine
  exist; they use components only through `ui/` partials, never Basecoat or daisyUI class names
  directly.
- Module manifests declare their template paths (or the generator derives them) so Tailwind
  scans them.
- Module manifests declare their reserved public URL prefixes, which `quickscale check` uses for
  collision detection (R15).
- Public module pages are template views that provide SEO metadata (R2) and return real 404s.
  Logged-in module UIs may be SPA routes (`noindex`).
- Rich widgets ship as R17 custom elements registered through the theme's island entries.
- Serializers expose server-formatted display values for dates, numbers, and currencies
  (section 4).
- Modules declare `ui_contract: r12`. A module without it still works, but its CSS is loaded
  scoped under a wrapper class and the generator warns.
- Modules stop shipping general CSS; only content-specific styles are allowed.
- `headless` theme (see [headless-theme.md](headless-theme.md)): there is no Tailwind build, so
  module templates are styled by the prebuilt `qs-modules.css` from the theme package (step 10).
  The templates are the same on both themes.

## 9. Reserve, rejected, and parked options

Kept here so they are not re-proposed without new information. Option numbers are stable.

### Reserve: the prerender-centric plan

This was the plan until 2026-11-07. It keeps shadcn's React code as the only component source for
public pages and pays for it with build and serving machinery. **Revive it if** public pages turn
out to need Radix-grade UI throughout (not a few islands), or if keeping one component codebase
becomes a hard requirement.

| # | Option | What it does | Why it is in reserve |
|---|---|---|---|
| R1 | **Build-time prerender of the React theme** (SA241 Decision 2 already rejected the Vite SSR variant for listings: no database at build, stale snapshot) | React Router 7 framework mode, `ssr: false`, `prerender()` reads slugs from Django at build time; static HTML served by Django; error pages prerendered into the template directory | Content is stale until rebuilt; needs a move from library mode to framework mode (or Vike/TanStack Start), hydration rules (no time, randomness, locale, or user at render; auth area as a placeholder), and a build that survives an unreachable database |
| R14 | **"ISR without Node"** | On publish, a background task rebuilds only that route into shared storage; the SPA shell + R2 head covers routes until rebuilt | Needs a task runner (the `tasks: none \| rq \| celery` setting in [headless-theme.md](headless-theme.md)), a worker with Node, shared storage, and dependency tracking (a new post also changes index, tag pages, and sitemaps) |
| R11 | **React as a Django template compiler** | Route components with `<Dj.Var>`, `<Dj.For>`, `<Dj.If>` markers compiled into Django templates; data embedded with `json_script` for hydration; could also emit `ui/` partials and email templates | Unproven; route components must use a template-safe subset; Radix parts become islands anyway. Not needed while templates are the base. No competitor does this, so it remains a possible differentiator |
| R15 storage lookup | Public entry resolving Django route → prerendered file from shared storage → SPA shell, with a `routes.json` manifest checked by `quickscale check` | Only needed with R1 |
| R3 | **Django templates with shadcn ports** (Basecoat, `django-basecoat`, `shadcn-django`) as a fallback for dynamic pages | Absorbed into R16, which makes vendored Basecoat behind `ui/` partials the base |

### Rejected

| # | Option | Why it doesn't work |
|---|---|---|
| R5 | Inertia **with SSR** | `inertia-django[ssr]` calls a separate render server: Node at runtime |
| R8 | Next.js, Remix, or Astro server output | Node render server at runtime |
| R10 | Dynamic rendering for bots (prerender.io, Rendertron) | Google calls it a workaround, and it adds an external service |
| R9 | Astro **static** build with shadcn React islands, next to the SPA | Works, but adds a second front-end app and router; templates + R17 islands do the same with Django. (A separate `astro` theme that replaces the SPA is a different idea, listed as a later phase in [headless-theme.md](headless-theme.md)) |
| R7 | Compile React components into Django **partials** at build time, as a separate tool | Presentational components only; superseded by R11 (now in reserve) |

### Parked as research notes (not failed, not proven)

| # | Option | What blocks it |
|---|---|---|
| R6 | Embedded V8 in Django (`mini-racer`) running `renderToString` | Last release 0.12.4 (2024-06), Python 3.8–3.12 only, looks unmaintained; V8 heap per worker; no Node APIs |
| R13 | In-process JS through WASM (QuickJS/Javy + `wasmtime-py`, or `quickjs` bindings) | Needs a spike; QuickJS is slower than V8, so results need caching. Arguably within the constraint |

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
further in three ways: class strings are shared through R12, not only tokens; module templates
reach components only through owned `ui/` partials, so the kit underneath can change; and the
visual drift test (E) has no Pegasus equivalent. Pegasus moved its React front end's auth pages
to shadcn (2026.3); this base keeps auth in templates instead, so both themes have one auth
implementation.

### Other competitors, filtered by the constraint

- **Laravel and Rails React starter kits** (Laravel 13, React 19, Inertia v3, shadcn, Tailwind 4):
  one design system, but SEO through Inertia SSR, which needs Node at runtime (R5). Without SSR
  they have our SPA's problem.
- **Next.js SaaS kits** (ShipFast, Makerkit, Supastarter): SEO through a Node server. Excluded.
- **Rails 8 + Hotwire, Laravel Livewire, Phoenix LiveView, Django + htmx:** one renderer, so one
  design system, with JS added only where needed. Closest to this base; they give up Radix-level
  widgets unless they add islands, which R17 does.
- **TanStack Start, Vike:** prerender at build time with no runtime server. Alternatives to R1
  (in reserve).
- **Shopify Hydrogen, Remix SaaS kits:** need a runtime server. Excluded.

Pattern: every competitor with **one** design system either has a JS server at runtime or drops
React for public pages. This base takes the second route and keeps React for the app and for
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
[django-cotton](https://github.com/wrabit/django-cotton) ·
[htmx](https://github.com/bigskysoftware/htmx) ·
[Alpine.js](https://github.com/alpinejs/alpine) ·
[Lit](https://lit.dev) ·
[Preact](https://preactjs.com)
