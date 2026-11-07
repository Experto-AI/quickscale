# Shared design system: one look for the React theme and Django-rendered pages

Status: proposal. Not on the roadmap and not authoritative; no story ID is assigned yet. Written
2026-11-06 on `v90` at `d3a17a6b` from a read of the `showcase_react` theme templates and the
module templates; reorganized 2026-11-07, and extended the same day with R15 and resolutions for
the partly solved and unsolved items. No runtime behavior or template was changed.

**How to read this doc:** sections 1–3 describe the problem. Section 4 is the plan (only options
we intend to use) and section 5 its implementation steps. Section 6 is the status of what the plan
solves, partly solves, and does not solve: start there to keep brainstorming. Section 8 lists what
changes for module authors. Rejected ideas are kept apart in section 9.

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

The goal is **one design source that can also produce real HTML, without running Node on the
server**. That last constraint is what makes it hard: Next.js or Inertia SSR would solve it right
away, but they need a JS server at runtime.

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

Root cause: shadcn components exist **only as React code**. Django templates can share the tokens
but not the components.

## 4. The plan (working solutions)

With no runtime Node, **no single technique covers every page**. Public pages are split by how
often their content changes, and each group gets the cheapest technique that keeps one design
source.

### Which page gets what

| Page | Examples | Head | Body | Design source |
|---|---|---|---|---|
| Marketing, slow-changing content | landing, pricing, about, blog posts, blog index/tag first pages, docs, listing detail pages, per-org public pages, social public pages (link tree, embeds), public form definitions (`/forms/:slug`), error pages (404/500) | R2 | R1 prerendered (+ R14 rebuild on write) | React/shadcn |
| Truly dynamic public content | whatever remains after the R11 scope reduction (step 5); possibly nothing | R2 | R11 (fallback R3) | React/shadcn (or Basecoat) |
| Filtered, searched, or paginated-beyond-first-page views | listings filters, search results, blog page 2+ | R2, `noindex` + canonical to the unfiltered page | SPA | React/shadcn |
| Authenticated app | dashboard, settings, billing, CRM, auth pages (login, signup, reset; `showcase_react` only), content previews | — (`noindex`) | SPA as today (auth through allauth headless) | React/shadcn |
| Remaining Django pages | module pages on the `headless` theme (blog, listings, auth), emails | R2 (`seo_head` partial; none for emails) | templates | R12 class strings + `ui/` partials |

Guard on top of all of it: **E**, visual snapshots comparing React and template output.

On `showcase_react`, every public request enters through the **R15** front door (the R2 view),
which decides which of these renderers answers. The `headless` theme has no SPA, no prerender, and
no catch-all ([headless-theme.md](headless-theme.md)); there, every module page is in the
"Remaining Django pages" group and gets R2 + R12 only.

Today the SPA's blog and listings routes are org-scoped management pages; the public blog and
listings pages are module Django templates. "Blog posts" and "listing detail pages" above mean
those public pages, whose body moves to R1. The social public pages already render in the SPA
(`renderQuickScaleRoot.tsx`) and have the SPA's SEO problem today.

### Chosen options, in priority order

| Order | # | Option | Pros | Cons | Status |
|---|---|---|---|---|---|
| 0 | — | **Measure**: Search Console coverage and URL Inspection rendered HTML on bap-web and experto-ai-web | Shows whether the gap is indexing or metadata; costs an hour | None | **Do first** |
| 1 | R2 | **Django renders `<head>` for every route** (title, description, Open Graph, canonical, JSON-LD, `hreflang`, theme class) and sitemaps, for SPA, prerendered, or template pages | About a day; fixes link previews, AI crawlers, and titles at once; works with every other option | Body still depends on Google running JS | **Do** |
| 1 | R15 | **One front door.** The R2 view is the catch-all for public routes and resolves them in one fixed order: Django route → prerendered file from shared storage → SPA shell. A build manifest plus `quickscale check` catches collisions | Route order lives in one place; works across instances; real 404s | Every public request passes through Django (cheap; cacheable) | **Do** with R2 |
| 2 | R12 | **Shared variants registry.** shadcn's `cva` variants (button, badge, card, alert, …) in one `ui-variants` file exported to JSON. React reads it through `cva`; template tags (`{% ui_button variant="primary" size="sm" %}`) output identical class strings; Tailwind scans the JSON | Days of work; one source for class strings; removes most module CSS; bounds the class set so a prebuilt CSS file is possible | Markup structure still written twice | **Do** in every case |
| 3 | R1 | **Build-time prerender of the React theme.** React Router 7 framework mode, `ssr: false`, `prerender()` reads slugs from Django at build time. Static HTML plus `__spa-fallback.html` for app routes, served by R15 | Real shadcn components on public pages; full HTML; no runtime Node | New content needs a rebuild; move from library mode to framework mode (or Vike/TanStack Start) | **Do** for landing, pricing, blog, docs, listing details, error pages |
| 4 | R14 | **"ISR without Node"**: on publish/save, a background task rebuilds only that route and writes it to shared storage; old HTML is served until the new one is ready. Until the rebuild lands, R15 serves the SPA shell + R2 head for routes with no file, so new content is never missing, only not yet prerendered | Makes R1 fit write-driven content (listing details, per-org and social pages) | Generated projects have no task runner today; depends on the `tasks: none \| rq \| celery` setting (headless-theme.md, phase 3). With `tasks: none`, the trigger is `quickscale rebuild-public` from CI or cron. The worker needs Node at build time | **Do** once R1 covers write-driven content |
| 5 | R11 | **React as a Django template compiler.** At build time render routes with marker components: `<Dj.Var name="post.title"/>` → `{{ post.title }}`, `<Dj.For>` → `{% for %}`, `<Dj.If>`. Django fills the template per request and embeds the data with `json_script` so the SPA can hydrate. The same compiler can emit `ui/` partials and email templates | One design source for dynamic pages, partials, and emails; fresh; can hydrate. No competitor does this | Unproven; route components must use a template-safe subset; Radix parts become client islands | **Spike on listings only if the scope reduction leaves work for it**; success = zero hydration diff |
| 6 | E | **Visual snapshot test**: same component rendered by React and by the template must match | Catches remaining drift | Setup and threshold tuning | **Do** wherever R12 templates exist (always) |
| 7 | R3 | **Django templates with shadcn ports**: Basecoat (Tailwind 4, vanilla JS, shadcn-theme compatible), `django-basecoat` (cotton over Basecoat, v0.2.0), or `shadcn-django` (cotton + Alpine, v0.24.x) | Fresh; full HTML; upstream maintains the components | Components exist twice; needs Tailwind 4 and template scanning; drift where the port differs | **Fallback** if the R11 spike fails |

Why this order: measuring decides whether R11/R12 are SEO fixes or only drift fixes (if content is
already indexed and the gap is titles/previews, R2 + R1 may be enough for SEO). R2 and R15 are
cheap and help the downstream apps at once. R12 removes class drift whatever is chosen later. R1
and R14 keep shadcn as the only component source for most public pages; the components themselves
don't change. R11 comes after a scope reduction because most "dynamic" public content turns out to
be write-driven, not request-driven.

### Cross-cutting rules

- **Server-formatted display values.** No renderer formats dates, numbers, currencies, or plurals
  during render. Serializers send display strings next to raw values (`published_at` +
  `published_display`), formatted by Django in the request or build language. Components render
  only display fields. `Dj.Var` refuses raw date and number fields at compile time. This one rule
  covers hydration for R1 and R11.
- **One head partial.** `seo_head` (R2) is the only place that emits meta tags, `hreflang`, and the
  dark-mode class or bootstrap script, for every renderer.
- **Django owns language.** `i18n_patterns` and `LocaleMiddleware` decide the language; UI strings
  come from Django catalogs exported to JSON at build time.

### Viable, but later

| # | Option | Why later |
|---|---|---|
| R4 | **Inertia.js without SSR** (`inertia-django` 2.0.0, Inertia v3) | Better architecture (Django routing, no API layer, R2 is easy) but does **not** fix SEO on its own |

## 5. Implementation steps

0. **Measure.** Search Console coverage and URL Inspection on bap-web and experto-ai-web. Record
   whether the gap is indexing or metadata; it sets how far steps 5–6 go.
1. **Head, sitemaps, and front door (R2 + R15).** A Django catch-all view serves public routes. It
   resolves in a fixed order: Django URL patterns first, then a prerendered file looked up in
   Django's default storage (S3 or a shared volume, so all instances see the same files), then the
   SPA's `index.html`. In every case it fills `<title>`, meta description, Open Graph, canonical,
   and JSON-LD per route from module data through the `seo_head` partial. Add sitemaps for blog
   and listings. Return a real 404 when the route's object does not exist, instead of the current
   200 from the SPA catch-all (soft 404s). WhiteNoise keeps serving only hashed build assets.
   Filtered and search views get `noindex` and a canonical to the unfiltered page.
2. **Prerender (R1).** Move the theme to React Router 7 framework mode with `ssr: false`. The
   `prerender()` function reads published slugs from a Django endpoint at build time and writes
   output plus a `routes.json` manifest to shared storage. Add a `quickscale rebuild-public`
   command or CI hook. Also:
   - **Hydration rules.** Prerendered components must not depend on time, randomness, locale, or
     the user at render time; values follow the server-formatted display rule (section 4).
     User-specific parts (header auth area) render a placeholder and fill in after hydration.
   - **Unpublish and redirects.** Unpublishing or deleting content removes its prerendered file;
     a renamed slug gets a 301 to the new URL.
   - **Build without a database.** If `prerender()` cannot reach Django, the build still
     succeeds with only the static routes, and content routes fall back to the SPA shell with
     the R2 head.
   - **Error pages.** Prerender `404.html` and `500.html` at image build time into the template
     directory, not into shared storage, so Django's handlers can serve the 500 page even when the
     database or storage is the failure.
   - **Collision check.** `quickscale check` compares `routes.json` and module-declared prefixes
     with Django's URL resolver and fails on overlaps.
3. **Template scanning.** Add the project and installed-module template folders to the Tailwind
   sources, generated from the module list. This works on Tailwind 3.4. Upgrading to Tailwind 4 is
   needed only if R3 is chosen in step 6, so it happens there.
4. **Variants registry (R12).** Extract `cva` variants to a shared file, add `ui_*` template tags,
   and add the file to Tailwind sources.
5. **Shrink the dynamic group.** Classify every public listings and blog route:
   - write-driven (detail pages, index first pages, per-org pages) → R1 + R14;
   - filtered/search/page 2+ → SPA with `noindex`;
   - anything that is still request-driven and must be indexed → R11 candidate.

   If the R11 list is empty, skip the spike in step 6 and record that R11 is not needed yet.
6. **Spikes, only on what step 5 left:** (a) Basecoat or `django-basecoat` (R3, with the
   Tailwind 4 upgrade); (b) React routes compiled into Django templates with `Dj.*` markers (R11).
   Keep whichever gives less drift for less code.
7. **Move auth into the SPA on `showcase_react`.** Auth pages use allauth's headless mode and
   become `noindex` app routes. The auth module keeps its allauth templates
   (`quickscale_modules/auth/.../templates/account/`) for `headless` projects, migrated to R12 in
   step 8, so `auth.css` (366 lines) still goes away. Email-confirmation and password-reset links
   must point to the SPA routes on `showcase_react` and to the template routes on `headless`.
8. **Migrate remaining module templates** (blog → listings → billing → crm) to `ui/` partials
   built on R12, delete hand-written module CSS (about 1,100 lines with auth), and keep only
   content styles (markdown prose, possibly via `@tailwindcss/typography`). If R11 was kept, its
   compiler emits the `ui/` partials from the React components.
9. **Prebuilt CSS for `headless`.** In the theme package's CI, build `qs-modules.css` from the R12
   JSON plus all module templates and ship it, so `headless` projects get styled module pages
   without a Tailwind build.
10. **Dark mode.** The tokens already define a `.dark` palette and the preset uses
    `darkMode: ["class"]`, but the theme has no toggle yet. Store the preference in a cookie.
    Because R15 serves every public page, including prerendered files, Django sets
    `<html class="dark">` server-side on all of them. A short inline script in `seo_head` handles
    only the "follow system" preference, which the server cannot know.
11. **Drift guard (E).** Playwright snapshots of header, card, button set, and alert rendered by
    both sides, per module, plus a conventions check in `scripts/module_conventions/` against new
    module CSS and a check for the module's `ui_contract` declaration (section 8).
12. **Later: emails and i18n** (see section 6).

## 6. Status: what the plan solves

The plan solves the two main problems (SEO on public pages, one design source for most of them).
It is an architecture direction, not a complete design.

### ✅ Solved

| Problem | Solved by |
|---|---|
| Titles, meta tags, link previews, AI crawlers | R2 |
| Class drift between React and Django | R12 |
| SEO for marketing pages, the blog, and listing details | R1 (+ R14) |
| Logged-in app | stays a SPA, `noindex` |
| Soft 404s | R15 view returns a real 404 (step 1) |
| Hydration mismatches on prerendered pages | hydration rules + auth placeholder (step 2) |
| Date and number formatting across renderers | server-formatted display values (section 4), enforced by `Dj.Var` |
| Unpublished content and renamed slugs | remove prerendered file; 301 (step 2) |
| Build when the database is unreachable | static routes only; SPA shell + R2 head (step 2) |
| Route conflicts | R15 fixed order + `quickscale check` against `routes.json` (steps 1–2) |
| Multi-instance deploys | prerendered output in shared storage, read by R15 (step 1) |
| Drafts and previews | authenticated SPA routes using the same route component; R14 on publish |
| Auth pages | SPA + allauth headless, `noindex` on `showcase_react`; R12 templates on `headless` (step 7) |
| Error pages | prerendered `404.html`/`500.html` (step 2) |
| Per-org and social public pages | R1 + R14 per org or profile |
| `headless` theme CSS and the blog | prebuilt `qs-modules.css` (step 9); blog keeps its R12 templates as the `headless` fallback |
| Dark mode without a flash | cookie + `seo_head` class/script (step 10) |

### 🟡 Partly solved

| Area | What the plan covers | What's missing |
|---|---|---|
| Truly dynamic public pages | Step 5 shrinks the group, maybe to nothing; R11, fallback R3 | If something remains, R11 is unproven, and R3 brings back two component implementations |
| Markup structure on remaining Django pages | R12 classes; `ui/` partials; E per module; R11 can generate partials | Without R11, partials are hand-written twice; the group is now small (fallbacks, emails) |
| Third-party modules | `ui_contract` declaration, scoped legacy CSS, conventions check and E per module | Compliance is visible, not enforced |
| R14 rebuild infrastructure | Task per route when `tasks` is set; CI/cron `rebuild-public` otherwise; SPA shell until rebuilt | No task runner exists yet; the worker needs Node at build time; deploy shape not designed |
| Auth on two renderers | SPA on `showcase_react`, R12 templates on `headless` | Email links differ per theme; flows are implemented twice |

### ❌ Not solved (direction recorded)

- **Emails.** Direction: React Email components compiled with the R11 `Dj.*` markers into Django
  email templates, with tokens resolved to literal values at build time (email clients don't
  support CSS variables). Fallback if R11 fails: MJML templates reading the same token JSON.
  Depends on the step 6 outcome.
- **i18n.** Direction: Django owns language (section 4); `prerender()` loops languages × slugs;
  UI strings come from Django catalogs exported through `JavaScriptCatalog`; R2 emits `hreflang`
  and per-language sitemaps. Until this is scheduled, v1 is **explicitly single-language**.

## 7. Open decisions

- Whether the SEO gap on bap-web and experto-ai-web is indexing or metadata (step 0).
- What remains in the truly dynamic group after step 5, and if anything, Basecoat port (R3) vs.
  compiled route templates (R11) after the step 6 spikes.
- R1 framework: React Router 7 framework mode vs. Vike or TanStack Start prerendering.
- Partial syntax for `ui/` partials: plain `{% include %}` or `django-cotton` (required by
  `django-basecoat` and `shadcn-django`).
- Rebuild trigger for prerendered pages: R14 on publish, on a schedule, or in CI only; and where
  the R14 worker gets its Node toolchain. Tied to the `tasks` setting in
  [headless-theme.md](headless-theme.md).
- Shared storage backend for prerendered output in the generated project's default deploy.
- Whether to adopt Inertia without SSR (R4) later, to remove the SPA's separate API layer.
- Whether non-compliant third-party modules only warn, or fail generation.
- Visual diff threshold and which browsers to snapshot.
- When to lift the single-language limit, and the email approach (after step 6).
- Roadmap: whether to schedule this, and under which story ID.

## 8. Module contract changes

- Module templates may assume the theme's `ui/` partials and Tailwind utilities exist.
- Module manifests declare their template paths (or the generator derives them) so Tailwind
  scans them.
- Module manifests declare their reserved public URL prefixes, which `quickscale check` uses for
  collision detection (R15).
- Modules declare which public routes are prerendered (R1, optionally rebuilt by R14), which are
  `noindex` SPA views, and which are template-rendered (R3 or R11), and provide SEO metadata for
  all of them (R2).
- Serializers expose server-formatted display values for dates, numbers, and currencies
  (section 4).
- Modules declare `ui_contract: r12`. A module without it still works, but its CSS is loaded
  scoped under a wrapper class and the generator warns.
- Modules stop shipping general CSS; only content-specific styles are allowed.
- `headless` theme (see [headless-theme.md](headless-theme.md)): there is no Tailwind build, so
  module templates are styled by the prebuilt `qs-modules.css` from the theme package (step 9).
  Modules whose public pages move to R1 keep their R12 templates as the `headless` fallback.

## 9. Rejected and parked options

Kept here so they are not re-proposed without new information. Option numbers are stable.

### Rejected

| # | Option | Why it doesn't work |
|---|---|---|
| R5 | Inertia **with SSR** | `inertia-django[ssr]` calls a separate render server: Node at runtime |
| R8 | Next.js, Remix, or Astro server output | Node render server at runtime |
| R10 | Dynamic rendering for bots (prerender.io, Rendertron) | Google calls it a workaround, and it adds an external service |
| R9 | Astro **static** build with shadcn React islands, next to the SPA | Works, but adds a second front-end app and router; R1 does the same inside the existing app. (A separate `astro` theme that replaces the SPA is a different idea, listed as a later phase in [headless-theme.md](headless-theme.md)) |
| R7 | Compile React components into Django **partials** at build time, as a separate tool | Presentational components only; superseded by R11, which compiles whole routes and can emit partials as a by-product |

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

**Reading for QuickScale:** Pegasus accepts the two-component-systems problem and shares tokens,
which is structurally what QuickScale does today. Token sharing prevents color drift but not drift
in shape, spacing, or layout, which is what QuickScale saw. R1, R3, R11, and R12 go further, and
the visual drift test (E) has no Pegasus equivalent. Pegasus's 2026.3 move of auth pages into
shadcn React matches step 7.

### Other competitors, filtered by the constraint

- **Laravel and Rails React starter kits** (Laravel 13, React 19, Inertia v3, shadcn, Tailwind 4):
  one design system, but SEO through Inertia SSR, which needs Node at runtime (R5). Without SSR
  they have our SPA's problem.
- **Next.js SaaS kits** (ShipFast, Makerkit, Supastarter): SEO through a Node server. Excluded.
- **Rails 8 + Hotwire, Laravel Livewire, Phoenix LiveView, Django + htmx:** no React on public
  pages; one renderer, so one design system. They give up Radix-level accessibility and polish
  comes from CSS work.
- **TanStack Start, Vike:** prerender at build time with no runtime server. Alternatives to R1;
  Vike is the lightest to add to an existing Vite SPA.
- **Shopify Hydrogen, Remix SaaS kits:** need a runtime server. Excluded.

Pattern: every competitor with **one** design system either has a JS server at runtime or drops
React for public pages. None renders React components from Django at request time without Node.
That gap is where QuickScale could stand out (R11). Competitor entries other than Pegasus have not
been re-verified against current docs.

## Sources (checked 2026-11-06)

[Choosing a CSS Theme](https://docs.saaspegasus.com/css/overview/) ·
[Tailwind CSS](https://docs.saaspegasus.com/css/tailwind/) ·
[Pegasus CSS](https://docs.saaspegasus.com/css/pegasus-css) ·
[Release notes](https://docs.saaspegasus.com/release-notes/) ·
[Standalone React front end](https://docs.saaspegasus.com/experimental/react-front-end/) ·
[inertia-django v2.0.0](https://github.com/inertiajs/inertia-django/releases/tag/v2.0.0) ·
[Inertia docs](https://inertiajs.com/docs) ·
[React Router pre-rendering](https://reactrouter.com/7.9.4/how-to/pre-rendering) ·
[Basecoat](https://github.com/hunvreus/basecoat) ·
[django-basecoat](https://pypi.org/project/django-basecoat/) ·
[shadcn-django](https://github.com/SarthakJariwala/shadcn-django) ·
[mini-racer](https://pypi.org/project/mini-racer/0.12.4) ·
[Launch starter kit (Laravel + Inertia SSR)](https://packagist.org/packages/nckrtl/launch-starter-kit)
