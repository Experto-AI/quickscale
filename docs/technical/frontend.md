# Frontend Architecture

> **Related docs**: [Decisions](decisions.md) | [Module Extension Contract](module-extension.md) | [Generated Project Structure](generated_project_structure.md) | [Generated File Ownership](generated_file_ownership.md) | [Organizations](organizations.md)

<!--
frontend.md - Frontend Architecture Reference

PURPOSE: Define the Django/frontend boundary in generated projects: what is
rendered server-side, what the build-time asset layer produces, and who owns
each surface.

CONTENT GUIDELINES:
- Describe the contracts, not component-level implementation detail
- Every claim should be traceable to a file in the generator templates or a module
- Record current state honestly
- decisions.md stays authoritative for technical rules
-->

## Scope

This document covers the **frontend of a generated project**: the `showcase_react` theme's
Django templates, the module-owned server-rendered surfaces, and the build-time asset pipeline
that serves both. It does not cover the QuickScale CLI or the generator internals except where
they determine emitted frontend paths.

**Shipped state.** The React single-page application is retired. Every page, public and
logged-in, is a Django template on the QuickScale UI kit; React remains only for declared
islands, loaded per page through django-vite. There is no client-side router and no SPA
catch-all.

---

## The one-sentence architecture

**A generated QuickScale project is a Django application that renders every page as a template
on the `quickscale_ui` kit, builds the shared stylesheet, Alpine runtime and analytics
module with Vite, and mounts declared React islands only on the pages that request them.**

## Where the frontend lives

Frontend source lives in the generator as a **theme** and is emitted into the generated project.
There is currently exactly one theme, `showcase_react`.

| Repository path | Emitted project path |
| --- | --- |
| `themes/showcase_react/src/` | `frontend/src/` |
| `themes/showcase_react/public/` | `frontend/public/` |
| `themes/showcase_react/e2e/` | `frontend/e2e/` |
| `themes/showcase_react/templates/` | `templates/` (**project template root, not `frontend/`**) |
| `themes/showcase_react/static/` | `static/` |
| `themes/showcase_react/<root files>` | `frontend/` |

This routing is authoritative in `_THEME_DEST_MAP` and `_THEME_SUBDIR_MAP`
(`quickscale_core/src/quickscale_core/generator/emission_mapping.py`) and is consumed by the
conformance gate. The theme's `templates/` subdirectory is deliberately re-homed to the
project template root — the Django template loader must find `base.html`, `dashboard.html`,
`profile.html` and `settings.html` as top-level templates.

Theme files are emitted whether or not the theme is "selected"; frontend-source emission is not
gated by theme selection.

---

## Server-rendered pages

The generated project's own pages are Django views rendering theme templates:

| Route | View | Template |
| --- | --- | --- |
| `/` | `views.home_view` | `dashboard.html` |
| `/profile/` | `views.profile_view` | `profile.html` |
| `/settings/` | `views.settings_view` | `settings.html` |
| `/orgs*` | the orgs module's views | `quickscale_orgs/*.html` |
| `/forms*` | the forms module's `FormPageView` | `quickscale_forms/form_page.html` |
| module pages | each module's own views | module templates |

`base.html` is the shared shell: it applies the page metadata classification policy, renders the
project-owned navigation, the `qs_ui` header, the main region, flash messages, the footer, the
kit's widget runtime, the static analytics module (initialized from the server-rendered
`quickscale-analytics` JSON config block the kit shell renders while analytics is
installed) and the enabled-module list as a `qs-modules`
meta value. The landing page is classified public and builds its `seo` object with `build_seo`;
the profile and settings pages are explicitly noindex. A module page without usable metadata
remains noindex until its own adoption; Blog and Listings already supply indexable SEO. Modules
extend `base.html` through a flat module base and fill their own content block; there are no
module slots.

## URL ownership

The user-owned `<package>/urls.py` declares `healthcheck/`, `ready/`, the kit's report view,
`admin/`, the theme's home/profile/settings routes, and one `include()` line pointing at the
managed `<package>/urls_modules.py`. The managed URLconf composes, in order:

1. `PRE_HOME_MODULE_URLPATTERNS` — orgs' solo-mode `/orgs*` mount and social's server-rendered
   page mount while installed and enabled
2. Public social fallbacks — the theme's inactive `social/` and `social/embeds/` templates
3. `POST_HOME_MODULE_URLPATTERNS` — every other installed and enabled module include

There are no host-rendered shell reservations and no manifest-declared SPA routes. A module's
server-rendered index keeps its own path; an undelivered path reaches Django's real 404
(`handler404` in production). The Vite dev proxy follows the same manifest: the managed
`frontend/src/quickscaleRoutes.ts` lists every installed module's declared mount, so a new
server-rendered module prefix works under `pnpm dev` without a proxy edit.

---

## The static pipeline

```
development: frontend/src/index.css ──Vite :5173──▶ /static/frontend/src/index.css

production:  frontend/ ──vite build──▶ static/frontend/assets/{index.css,alpine.js,analytics.js,island-<tag>.js}
                                           │  + static/frontend/.vite/manifest.json
                                 STATICFILES_DIRS = [BASE_DIR / "static"]
                                           │
                                    collectstatic ──▶ staticfiles/
                                           │
                      {% static 'frontend/assets/...' %} in templates
                      {% vite_asset "src/islands/quickscale/<tag>.ts" %} on an island page
```

Contract points, all of which must move together:

- `vite.config.ts` sets `base: '/static/frontend/'` and `outDir: '../static/frontend'` — matching
  `STATIC_URL = "/static/"` and `STATICFILES_DIRS = [BASE_DIR / "static"]` in the generated
  `settings/base.py`.
- `entryFileNames` / `chunkFileNames` / `assetFileNames` are pinned to **unhashed, stable names**,
  so Django templates can hard-reference them. Do not enable content hashing without first
  switching the templates to a manifest-driven tag.
- Vite inputs are the stylesheet (`src/index.css` → `assets/index.css`), the Alpine runtime
  (`src/alpine.ts` → `assets/alpine.js`), and the analytics shim
  (`src/analytics.ts` → `assets/analytics.js`, re-exporting the managed reader in
  `src/quickscaleAnalytics.ts` with the user-owned `src/analyticsOverrides.ts` options,
  initialized from the server-rendered config block in `base.html`, with no build-time
  PostHog variables), and one entry per declared module or project island. There is no
  `index.html` input.
- `manifest: true` is consumed by django-vite for island entries: a page's `{% vite_asset %}`
  resolves its built filename, and the production Dockerfile copies
  `static/frontend/.vite/manifest.json` beside the assets.
- Vite copies `frontend/public/` into the build output root, and the production Dockerfile
  copies that whole output directory in one step, so public files (for example under
  `frontend/public/images/`) reach `collectstatic` without a per-folder COPY list.
- There is no Node runtime in production. Only the Docker build stage runs pnpm.

In development, Vite listens on `:5173`, serves the stylesheet entry at
`/static/frontend/src/index.css` under its configured base path, and proxies the Django-owned
prefixes to `:8000`: the generated `frontend/src/quickscaleRoutes.ts` names every installed
module's manifest-declared mount, and `vite.config.ts` adds the project-owned core prefixes
(`/admin`, `/healthcheck`, `/_quickscale`, Django-owned `/static` paths outside
`/static/frontend/`). `QS_FRONTEND_HOST_PORT` and `QS_FRONTEND_ORIGIN` follow the same rules Vite
and Django use; `strictPort` is on, and the exact-Host guard rejects a mismatched Host.

---

## Templates: four distinct jobs

| # | Job | Source | Notes |
| --- | --- | --- | --- |
| 1 | **Server shell** | theme `templates/base.html.j2` → `templates/base.html` | The full standalone page shell; applies the page metadata classification through the kit's `{% qs_page_metadata %}` policy hook, then renders the header, main region, flash messages and footer through the `qs_ui` kit tags. |
| 2 | **Theme pages** | theme `templates/{dashboard,profile,settings}.html.j2` | The logged-in launcher pages on the kit; the profile page renders an account card only while the Auth module is enabled and its named account route resolves. |
| 3 | **Project chrome** | generator `templates/`, `common/templates/` | `404.html` and `500.html` render through the `qs_ui` kit partials; Django admin overrides. |
| 4 | **Module surfaces** | `quickscale_modules/<name>/.../templates/` | Server-rendered module UI and notification email bodies. Found via `APP_DIRS: True`. |

Populations 1 and 2 are **generated project files the user owns** and may edit freely.
Population 4 is module-owned and updateable; users customise it by template override, which
means the override stops receiving upstream fixes.

Context processors `project_settings` and `installed_modules` expose `settings`, the resolved
`modules.billing.url`, the resolved `modules.auth` account destinations (null while Auth is
absent, switched off or a named route does not resolve), and the enabled module name list every
page reads. The list is server-rendered data, not a generated client bundle.

---

## Styling ownership

There is one project-owned token source. The project-owned design layer at
`frontend/design/tokens.css` is the Tailwind 4 entry: it holds `oklch()` custom properties on
`:root` and `.dark`, maps them to utilities through `@theme inline`, and carries the
class-based dark variant. The stylesheet entry `frontend/src/index.css` imports that file, the
managed `frontend/src/quickscaleSources.css` `@source` list, and the managed
`frontend/src/quickscaleUi.css` kit component classes; `@tailwindcss/vite` compiles them.

The generated shell renders through the `qs_ui` partials on those classes, the generated 404
and 500 pages render through the kit's card, alert and button partials, and every migrated
module surface — auth, billing, CRM, listings, forms, the blog and orgs — renders through them
too. The layer also holds `fonts/` and `brand/` for project-owned webfonts and brand assets,
and no upgrade or `quickscale apply` run overwrites it.

---

## Module frontend surfaces

Modules are server-rendered first. A module page is its own Django template extending
`base.html` through one flat module base; it owns its view, URL include and template. The
retired React page set (`src/pages/`) and the client seam are gone, so a module adds no theme
source file to ship a page.

The module-specific states and exceptions:

| Module | Surface |
| --- | --- |
| `auth` | allauth and its account pages, server-rendered on the kit |
| `billing` | Django dashboard, pricing, checkout-result and portal-return pages |
| `blog` | Django index, detail, category, tag, sitemap and feed |
| `listings` | Django index and detail, htmx filters, gallery dialog |
| `crm` | Django dashboard plus the optional JSON API |
| `orgs` | Django list/create/dashboard/members/settings pages on the kit |
| `forms` | Django `FormPageView` validates through the module service, re-renders invalid submissions with 422, and redirects after success; the JSON API stays a thin adapter |
| `social` | Django `/social/` and `/social/embeds/` pages with the inactive fallback |
| `analytics` | Django dashboard |
| islands | Declared per module or project page; the entry loads only on that page and the kit React components live in `frontend/src/components/kit/` |

The module JSON APIs the SPA used stay thin adapters over services. CRM and forms expose an
`api_enabled` manifest option that now defaults off, so a standard project opts in before those
endpoints mount; the orgs and billing APIs that also serve operator and webhook flows remain
mounted. The API is never a page's rendering path.

---

## Testing

| Layer | Tool | Location |
| --- | --- | --- |
| Django view and service behavior | pytest + pytest-django | package and module `tests/` |
| Browser behavior | Playwright | `frontend/e2e/` |
| Island unit/component | Vitest + Testing Library | `frontend/src/islands/`, `frontend/src/test/` |

The generated Playwright suite covers the server-rendered pages: JS-off public content and
links, JS-on errors/CSP/assets/readiness, the listings htmx Back path and gallery keyboard/axe
checks, and both JavaScript modes for the allauth flows. The generated workflow also audits the
same public pages with Lighthouse CI, three runs per URL, reporting LCP, CLS, total blocking time
and TTFB as warnings and uploading the reports as an artifact. `scripts/lint_frontend.sh` and
`scripts/frontend_proof.sh` drive the repository-side checks against rendered theme output.
`make frontend-proof` runs the rendered lint proof used by branch CI before the generated
project's install, type-check and build, and the tag gate invokes the same target.

---

## Rules of thumb

1. **Django owns data and authorization.** A new page is a Django template view calling module
   services; no business rule lives in JavaScript.
2. **The server is the page.** Public content, links and filter/pagination URLs render in the
   first response; JavaScript failure is detected, not papered over with a fallback.
3. **A new URL prefix is a three-place change**: the module URL wiring (the manifest), the
   template or view, and this document. The Vite dev proxy reads the manifest-derived
   `frontend/src/quickscaleRoutes.ts`, so it needs no edit.
4. **A new server-rendered module surface extends `base.html` through one flat
   `templates/quickscale_<module>/base.html`.**
5. **New UI is a template on `quickscale_ui`.** No new SPA pages, no ad-hoc CSS.
6. **Do not hash Vite output filenames** unless templates switch to the manifest first.
7. **React only inside islands.** An island gets its props from `data-qs-props` or a JSON child
   and declares its entry in the module manifest's `islands:` field; the page opts in with
   `{% vite_asset %}`.

---

## Known gaps

- **Website migration carries legacy donor SPA pages.** As of 2026-11-25, the migration tool copies a legacy
  donor's `App.tsx` and custom pages when it finds them, because there is no automatic React-to-
  template conversion. The site migrations must move those pages onto templates.
