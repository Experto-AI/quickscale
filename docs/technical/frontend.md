# Frontend Architecture

> **Related docs**: [Decisions](decisions.md) | [Module Extension Contract](module-extension.md) | [Generated Project Structure](generated_project_structure.md) | [Generated File Ownership](generated_file_ownership.md) | [Organizations](organizations.md)

<!--
frontend.md - Frontend Architecture Reference

PURPOSE: Define the Django/React boundary in generated projects: what crosses it,
who owns which surface, and how the static pipeline is wired.

CONTENT GUIDELINES:
- Describe the seam and the contracts, not component-level implementation detail
- Every claim should be traceable to a file in the generator templates or a module
- Record current state honestly, including surfaces that are inconsistent
- decisions.md stays authoritative for technical rules; this document is the
  frontend-specific expansion of them

TARGET AUDIENCE: Contributors changing the theme, the generator's frontend
emission, or a module's user-facing surface
-->

## Scope

This document covers the **frontend of a generated project**: the `showcase_react` theme, the Django templates that host it, module-owned server-rendered surfaces, and the static-asset pipeline that joins them.

It does not cover the QuickScale CLI or the generator's internals except where they determine emitted frontend paths.

> **Shipped state, pre-migration.** This document describes the React SPA as it ships today.
> The 2026-11-07 [Frontend Rendering Decisions](decisions.md#frontend-rendering-decisions-sa241)
> and [design_system.md](design_system.md) replace it with Django templates on `quickscale_ui`
> plus React islands in one migration release. New work follows those rules, not the rules of
> thumb below where they differ; this document is rewritten in that release.

---

## The one-sentence architecture

**A generated QuickScale project is a Django application that serves one React SPA at the site root, plus a set of module-owned server-rendered Django surfaces at fixed URL prefixes and declared React islands on individual pages. The SPA's only configuration channel is a single injected object; an island receives its own props on its element's `data-qs-props` attribute.**

Everything below is an expansion of that sentence.

**Which pages are React.** React is the standard frontend for new application
and public pages. `auth` and `billing`, and the module-shipped blog, listings,
and CRM pages, stay Django-rendered on the shared design until an SA154 item
promotes a React replacement; a module's shipped Django page is not rewritten as
React outside such a promotion. Django admin stays as shipped. Public catalog
and detail pages stay the React surface: Django serves their SPA document with
the page's head (title, description, canonical link, and Open Graph tags) and a
plain-HTML crawler summary filled per request from published listings, and a
browser mounts React as usual. This is the
shipped SPA design. The rewritten
[decisions.md § Frontend Rendering Decisions](decisions.md#frontend-rendering-decisions-sa241)
(2026-11-07, templates first) retires it in the migration release; until then it is a known gap.
A server-rendered page may also mount one declared module or project island, which adds behavior
without taking the page over; the page requests no island bundle unless its template renders the
island and its `{% vite_asset %}` entry.

---

## Where the frontend lives

Frontend source lives in the generator as a **theme** and is emitted into the generated project. There is currently exactly one theme, `showcase_react`.

| Repository path | Emitted project path |
| --- | --- |
| `themes/showcase_react/src/` | `frontend/src/` |
| `themes/showcase_react/public/` | `frontend/public/` |
| `themes/showcase_react/e2e/` | `frontend/e2e/` |
| `themes/showcase_react/templates/` | `templates/` (**project template root, not `frontend/`**) |
| `themes/showcase_react/static/` | `static/` |
| `themes/showcase_react/<root files>` | `frontend/` |

This routing is authoritative in `_THEME_DEST_MAP` and `_THEME_SUBDIR_MAP` (`quickscale_core/src/quickscale_core/generator/emission_mapping.py`), and is consumed by the SA66 conformance gate. **The theme's `templates/` subdirectory is deliberately re-homed to the project template root** — the Django template loader must find `index.html` and `base.html` as top-level templates, so they cannot sit under `frontend/`.

Theme files are emitted whether or not the theme is "selected"; frontend source emission is no longer gated by theme selection (SA105).

---

## The Django → React seam

### `window.__QUICKSCALE__`

**`window.__QUICKSCALE__` is the only sanctioned channel from Django to React.** React must not learn about server state any other way — no data attributes on `#root`, no additional inline executable scripts, no second global.

This rule is owned by [decisions.md § Frontend Theme Source De-Specialization](decisions.md#frontend-theme-despecialization-dormant-files), which is authoritative: `frontend/src` stays project-agnostic and byte-identical across projects on a theme version, and there is **no second injection mechanism**. The sections below describe how that rule is implemented, not a separate policy.

`templates/index.html.j2` renders it as one non-executable `<script type="application/json" id="quickscale-config">` data block through `{% seam_config_json %}`, and one static reader, `frontend/src/lib/quickScaleConfig.ts`, parses that block into `window.__QUICKSCALE__` before validation runs. The data block is safe under `script-src 'self'` because the browser never executes it; no dynamic inline script is emitted. It carries:

| Field | Meaning |
| --- | --- |
| `projectName` | Display name |
| `modules` | Boolean flag per module: `true` only when the module is installed and its manifest-declared enabled setting is on |
| `modulePaths` | Server-resolved base paths for `blog`, `listings`, `crm`, `social`, `analytics` |
| `moduleApiPaths` | Server-resolved module API bases for `orgs`, `billing`, `crm`, `forms`; the theme's API clients read these instead of writing `/<mount>/api` (rule 41) |
| `moduleDocumentPaths` | Server-resolved module document paths for `blogIndex`, `blogFeed`, `listingsIndex`, and `crmDashboard`; the theme's launcher pages read these instead of writing the module's document paths (rule 31) |

[module_conventions.md](module_conventions.md#module-conventions) rule 31 (SA219) fixes how the
producer fills `modules` and `modulePaths`: the `quickscale_seam` runtime template tag that ships
in `quickscale_core.runtime` resolves them from the shipped module inventory and the live settings
into the shell's JSON data block, so `modules` carries a key for every shipped module — `true` only
while the module is installed and its manifest-declared enabled setting is on, `false` when the module
is absent — and every `modulePaths` entry reverses a named route (`blog` and `listings` through
their manifest-declared `quickscale_blog_shell`/`quickscale_listings_shell` routes rendered in
`<package>/urls_modules.py`, `crm` through
the manifest-declared `quickscale_crm_shell` route rendered in `<package>/urls_modules.py`,
`social` through `social-link-tree`/`social-embeds`, `analytics` through
`quickscale_analytics:dashboard`), never a
literal. The theme's SPA routes and navigation read those paths instead of writing them. The
same three-place rule covers `moduleDocumentPaths` (blog's index and feed, listings' index, and
the CRM dashboard), each resolved from the document's named route through
`quickscale_seam`'s sibling tag, so the document links follow a module's own URL names. `moduleApiPaths` resolves the same way (rule 41): each entry reverses a named route inside
the module's `<mount>api/` subtree and is cut at that `api/` boundary, and a module that is absent
or switched off resolves the always-present `home` route, so every field stays a non-empty string
for the validator. The public social pages render their curated content server-side from the
social module's page views (§ Public non-SPA social surfaces); the shell's navigation is
project-owned, so a project adds its social links by hand. The seam's `publicPage` field has
no producer now; the dormant React social surfaces remain shipped state until the migration
release. The three-place rule below is unchanged.
| `owner.mode` | `"solo"` or `"saas"` — see [organizations.md](organizations.md) |
| `owner.currentOrgSlug` | Current org slug, or `null` |
| `publicPage` | Optional; validated strictly when present. No template produces it since the public social pages moved server-side; older generated projects keep their React surface until they adopt the template change. |

### The validator is the contract

`frontend/src/lib/validateQuickScaleSeam.ts` validates the seam and **throws on anything missing or malformed** rather than defaulting. Every load-bearing read goes through it, so a broken seam produces one diagnostic error instead of a silently blank or half-disabled UI.

**Rules for changing the seam:**

1. A new field is added in **three** places together: the seam tables in `quickscale_core.runtime.seam` and their `index.html.j2` producer (producer), the generated `frontend/src/quickscaleSeam.d.ts` (type) and `frontend/src/quickscaleSeam.keys.ts` (runtime key manifest), and `lib/validateQuickScaleSeam.ts` (validator). A field added to fewer than all three is a defect. The generated files render from the same seam tables (SA276), so the type place is generated, never hand-typed in a user-owned file.
2. Required fields fail hard. The validator requires every key of the generated key manifest: an own boolean per module flag, a non-empty string per path and API base. Optional fields are validated strictly *when present* (see `publicPage`).
3. `modules` must carry each required flag as an **own** boolean property, so a prototype-inherited or string-typed value is rejected, not coerced.
4. Do not read `window.__QUICKSCALE__` directly. Go through `useProjectConfig()` / `useModules()` / `useOwnerMode()` / `useCurrentOrgSlug()`.
5. A module's API resource subpaths and payload types are not seam fields and are generated separately: the module declares them in its manifest's `frontend_resources` section, the managed `frontend/src/quickscaleSeam.hooks.ts` renders each module's declaration, and a page imports the generated constant, builder, or type instead of restating a subpath or response interface (SA320). A path with a `{parameter}` segment renders a typed builder; a payload type may declare optional (`?`) fields, arrays, declared-type references, `| null`, or a union alias. The closed-world emission test rejects a user-owned file that names a declared resource subpath or builder path, or declares a declared payload type; the managed hook is the passing control.

### React → Django

The return path is same-origin DRF endpoints through one client, `apiRequest` in `hooks/useApi.ts` (TanStack Query for caching, `ApiError` for typed failures, `getApiFieldErrors` for DRF validation payloads); every hook request goes through it — the theme's ESLint configuration fails a raw `fetch(` in `src/hooks` outside that one file — so transport, CSRF, and error handling have one owner. CSRF is read from the `<meta name="csrf-token">` tag emitted by `index.html.j2` and attached as `X-CSRFToken` on every non-GET/HEAD request (`lib/csrf.ts`).

There is no token auth and no separate API origin. Session cookies plus CSRF is the whole authentication story for the SPA.

---

## URL ownership

URL inclusion runs through managed URLconfs only. The user-owned `<package>/urls.py` holds the
fixed project routes and one `include()` line; it ships no SPA catch-all, so Django's URL
resolver answers every request. The managed `<package>/urls_modules.py` that `quickscale apply`
regenerates carries the module-derived includes and composes every declared shell and
module-facing route through
`quickscale_core.runtime.urls.compose_managed_urlpatterns`. Order matters and is the actual
specification of who owns what:

1. `healthcheck/`, `admin/` — user-owned `urls.py`
2. **Managed URLconf** — `path("", include("<package>.urls_modules"))`, composed in the runtime's fixed order:
   1. **Shell reservations** — `/`, the reserved `^orgs...` routes (served by `orgs_react_shell_view`, `@login_required`), `^(?:profile|settings)/?$`, and `^forms/?$` / `^forms/<slug>/?$`
   2. `PRE_HOME_MODULE_URLPATTERNS` — orgs' solo-mode `/orgs*` mount and, while social is installed and enabled, its server-rendered `social/` page mount
   3. Public social surfaces — the theme's inactive fallback for `^social/?$` and `^social/embeds/?$`, used while social is absent or switched off
   4. `POST_HOME_MODULE_URLPATTERNS`
   5. **Module React shell routes** (`SPA_MODULE_URLPATTERNS`) — each installed and enabled module's manifest-declared `spa_routes`, rendered after the module's own includes
3. **No SPA catch-all** — an unmatched URL reaches Django's 404 handling (`handler404` in production) instead of returning the SPA document with `200`

Consequences worth internalising:

- A module's server-rendered index keeps its path: `^blog/?$` and `^listings/?$` are no longer reserved ahead of the module mounts, so `/blog/` resolves to `post_list` and `/listings/` to `listing_list`. The `^crm/?$` React shell route is CRM's manifest-declared `spa_routes` entry, rendered after the CRM include at step 2.5, and reverses as `quickscale_crm_shell`.
- The React pages and the server-rendered indexes can coexist: `/blog` (no trailing slash) reaches the module's manifest-declared React shell route (`quickscale_blog_shell`), while `/blog/` serves the module index. They are different URLs, by design.
- With no catch-all, **an unmatched path never renders the SPA**: it reaches Django's 404 handling, and `custom_404_view` serves the project's 404 page in production. A new React screen therefore declares its server-side route in its module manifest's `spa_routes` or in the theme's shell table, instead of relying on a fallback.
- **`PRE_HOME` vs `POST_HOME` is how a module takes a URL away from the shell.** Modules declare this through `pre_home_url_includes` / `url_includes` on their wiring spec (`quickscale_core/src/quickscale_core/module_wiring.py`). The current users are `orgs` — in **solo** mode it registers pre-home so Django owns `/orgs*`; in **saas** mode it registers post-home so the React org pages win (`quickscale_modules/orgs/module.yml`) — and `social`, whose server-rendered `/social` and `/social/embeds` page views register pre-home so they win over the theme's inactive fallback while the module is installed and enabled.
- The `^orgs*` shell reservations stay host-rendered because the tenancy mode decides which side owns the path (Module Conventions rule 41's stated exception). Forms' shallow reservations stay host-rendered for the same rule because the module's server entrypoint (`FormPageView`) renders a server-side mount-point card with no bundle or seam; `/blog/`, `/listings/`, and `/crm/` do not need that protection. Both ship in the versioned runtime URLconf, so a reservation change reaches a project without a hand edit.
- `/orgs*` shell routes are served by `orgs_react_shell_view`, which is `@login_required`. Anonymous users are redirected by Django rather than hydrating an SPA that would immediately fail. The module's `/orgs/<slug>/select/` path is deliberately outside the shell reservations: it records the session's active organization and redirects, so the generated theme can change organizations through a document navigation instead of a client-side route change with a stale server session.
- `SPA_MODULE_URLPATTERNS` is regenerated by `quickscale apply` from the embedded modules' manifests; a module that is absent or switched off contributes no shell route. Existing projects adopt the managed URLconf by replacing their project-owned `<package>/urls.py` route block with the one `include()` line, as the release notes describe.

---

## The static pipeline

This chain is load-bearing and is currently held together by convention:

```
development: frontend/src/index.css ──Vite :5173──▶ /static/frontend/src/index.css

production:  frontend/ ──vite build──▶ static/frontend/assets/{index.js,index.css,island-<tag>.js}
                                           │  + static/frontend/.vite/manifest.json
                                 STATICFILES_DIRS = [BASE_DIR / "static"]
                                           │
                                    collectstatic ──▶ staticfiles/
                                           │
                      {% static 'frontend/assets/index.{js,css}' %} in templates
                      {% vite_asset "src/islands/quickscale/<tag>.ts" %} on an island page
```

Contract points, all of which must move together:

- `vite.config.ts` sets `base: '/static/frontend/'` and `outDir: '../static/frontend'` — matching `STATIC_URL = "/static/"` and `STATICFILES_DIRS = [BASE_DIR / "static"]` in the generated `settings/base.py`.
- `entryFileNames` / `chunkFileNames` / `assetFileNames` are pinned to **unhashed, stable names** (`assets/[name].js`) for the shell and the Alpine entry, which Django templates reference directly. In non-DEBUG deployments, the React host and `base.html` load compiled `index.css`; in DEBUG both load `/static/frontend/src/index.css` directly from Vite so one token edit reaches both rendering systems. `index.html` continues to load the compiled JavaScript entry in both modes. `manifest: true` is emitted and **django-vite consumes it** for module and project islands: a page's `{% vite_asset %}` resolves its entry to the built filename, and the production Dockerfile copies `static/frontend/.vite/manifest.json` beside the assets so the loader finds it at startup.
- **Therefore: do not enable content hashing for the shell's output without first switching the templates to a manifest-driven tag.** Hashed filenames silently break the `{% static %}` references; island entries already resolve through the manifest and follow its filenames.
- `manualChunks` splits vendor code into `analytics` / `router` / `ui` / `data` / `react-vendor` / `vendor`. Chunks are lazily fetched by the browser; only the entry names are referenced from Django.

In development, Vite listens on `:5173`, serves the stylesheet entry at `/static/frontend/src/index.css` (which imports the design layer's `tokens.css`) under its configured base path, and proxies the Django-owned prefixes (`/admin`, `/accounts`, `/blog`, `/listings`, `/crm`, `/social`, Django-owned `/static` paths outside `/static/frontend/`, `/healthcheck`, `/markdownx`, `/_quickscale`) to `:8000`. Native Vite startup uses `strictPort`, so an occupied port 5173 fails explicitly rather than silently moving away from Django's stylesheet URL. Compose can publish that internal Vite port on a different browser-facing port through `QS_FRONTEND_HOST_PORT`, which must be a canonical decimal from 1 through 65535; `QS_FRONTEND_ORIGIN` supplies a canonical full browser-visible origin for remote hosts or HTTPS tunnels. When the full origin is blank, Django and Vite both derive `http://localhost:<QS_FRONTEND_HOST_PORT>`. The server always rejects a missing Host, and a pre-internal Vite guard rejects HTTP and WebSocket requests whose Host differs from that effective origin's exact host, including localhost and IP values that Vite otherwise permits automatically. Compose passes both values to Vite and Django and sends the effective Host in its health check so every DEBUG host renders and accepts the same URL. Run `pnpm dev` alongside the DEBUG Django server; open the application through Django because the standalone Vite HTML does not carry the Django-injected runtime seam. A built stylesheet is not used in DEBUG. **This proxy list is a duplicate of the URL-ownership table above** — a new server-rendered module prefix must be added here too, or it will 404 under `pnpm dev` while working in production.

---

## Templates: four distinct jobs

`templates/` in a generated project is not one thing. Four populations coexist, and conflating them is the most common source of confusion:

| # | Job | Source | Notes |
| --- | --- | --- | --- |
| 1 | **SPA host** | theme `templates/index.html.j2` → `templates/index.html` | Injects the seam; serves `#root`. Contains no application markup. |
| 2 | **Server-rendered shell** | theme `templates/base.html.j2` → `templates/base.html` | A full standalone page shell that renders its header, main region, flash messages and footer through the `qs_ui` kit tags and consumes the Vite-served token source in DEBUG and compiled React tokens otherwise. Used by modules that extend it. Not used by the SPA. |
| 3 | **Project chrome** | generator `templates/`, `common/templates/` | `404.html` and `500.html` render through the `qs_ui` kit partials; Django admin overrides. |
| 4 | **Module surfaces** | `quickscale_modules/<name>/.../templates/` | Server-rendered module UI and notification email bodies. Found via `APP_DIRS: True`. |

Populations 1 and 2 are **generated project files the user owns** and may edit freely ([generated_file_ownership.md](generated_file_ownership.md)). Population 4 is module-owned and updateable; users customise it by template override, which means the override stops receiving upstream fixes ([module-extension.md](module-extension.md)).

Context processors `project_settings` and `installed_modules` expose `settings` and a resolved `modules.billing.url` to every template; `base.html.j2` keeps its navigation project-owned and carries no module slot, so a project that wants a Social or Embeds link adds it by hand. The `window.__QUICKSCALE__` module flags and paths resolve at request time through the `quickscale_seam` runtime template tag that `TEMPLATES` options register into the shell's JSON data block, not from generated per-module lines in the user-owned templates.

---

## Styling ownership

There is one project-owned token source with two rendering systems. The project-owned design layer at `frontend/design/tokens.css` is the Tailwind 4 entry: it holds `oklch()` custom properties on `:root` and `.dark` (`--background`, `--primary`, `--border`, `--radius`, chart and sidebar ramps), maps them to utilities through `@theme inline`, and carries the class-based dark variant. The React entry `frontend/src/index.css` imports that file, the managed `frontend/src/quickscaleSources.css` `@source` list, and the managed `frontend/src/quickscaleUi.css` kit component classes (SA367); `@tailwindcss/vite` compiles them, so there is no `tailwind.config.js` or PostCSS config. The generated shell renders through the `qs_ui` partials — header, main region, flash messages and footer — on those classes (SA376), the generated 404 and 500 pages render through the kit's card, alert and button partials, and migrated module surfaces — auth, billing, CRM, listings, forms and the blog — render through them too. The layer also holds `fonts/` and `brand/` for project-owned webfonts and brand assets, and no upgrade or `quickscale apply` run overwrites it. The generated React host and `base.html` both load the entry (and so the same tokens) from Vite while DEBUG is enabled and load compiled `static/frontend/assets/index.css` otherwise. React consumes the properties through the generated utilities; module styles consume them as `var(--token)` values. Dark mode remains class-based, with `base.html` restoring React's persisted light/dark class before either stylesheet loads. React primitives live in `src/components/ui/`; the kit React components an island renders live in `src/components/kit/`, and Django modules provide ordinary CSS components, and Tailwind scans project and embedded-module templates through the managed `@source` list so utilities written there are emitted.

Current server-rendered surfaces:

| Surface | Styling |
| --- | --- |
| `auth` | Extends `base.html` through `quickscale_auth/base.html`; the login, signup, logout, password and profile pages render through the `qs_ui` kit partials with Tailwind layout utilities, allauth's forms render through the QuickScale form renderer, and the module ships no stylesheet |
| `billing` | Extends `base.html` through `quickscale_billing/base.html`; all pricing, dashboard, checkout-return, and portal-return pages render through the `qs_ui` kit partials with Tailwind layout utilities and ship no module stylesheet |
| `blog` | Extends `base.html` through `quickscale_blog/base.html`; the index, category, tag and detail pages render through the `qs_ui` kit partials with Tailwind layout utilities, and a content-only `quickscale_blog/css/prose.css` styles rendered Markdown |
| `listings` | Extends `base.html` through `quickscale_listings/base.html`; the index and detail pages render through the `qs_ui` kit partials with Tailwind layout utilities and ship no module stylesheet |
| `crm` | Extends `base.html` through `quickscale_crm/base.html`; the dashboard renders through the `qs_ui` kit partials with Tailwind layout utilities and ships no module stylesheet |
| `orgs` | Extends `base.html` through `quickscale_orgs/base.html`; children fill `{% block orgs_content %}` |
| `analytics` | Extends `base.html` through `quickscale_analytics/base.html`; children fill `{% block analytics_content %}` |
| `forms` | Extends `base.html` through `quickscale_forms/base.html`; the public form page renders through the `qs_ui` kit partials with Tailwind layout utilities and hosts the project-owned form renderer's mount point |
| `backups` | Operator pages use the Django admin shell and the `admin/` template exception; outside the module page contract |
| `notifications` | Email bodies under `templates/quickscale_notifications/email/` — intentionally self-contained; email clients require inlined styles |

**Every module page — auth, billing, blog, listings, CRM, orgs, analytics, and forms — extends
`base.html` through one flat module base.** The shell — header, `<main>`, messages, footer, and the
token-backed base typography — is defined once for those surfaces and never restated by them.
Admin-owned backups pages follow the Django admin shell and the `admin/` template exception
instead.

The migrated surfaces — `auth`, `billing`, `crm`, `listings`, `forms` and the blog — keep the
same `{% block content %}` and `<module>_content` contract, drop the module's own page
stylesheet, and render through `qs_ui` tags inside a Tailwind layout container. `orgs` and
`analytics` still wrap their child block in a `<name>-content` div; the blog's base is the only
migrated one that still loads a stylesheet, and it is content-only prose styling for rendered
Markdown.

Three constraints make this work:

1. **The module base occupies `{% block content %}`, so child templates fill a module-specific block** (`auth_content`, `billing_content`, `blog_content`, `listings_content`, `crm_content`, `orgs_content`, `analytics_content`, `forms_content`) rather than `content`.
2. **Only blocks that `base.html` already defines may be used** — `title`, `extra_css`, `content`, `extra_js`. `templates/base.html` is user-owned **category U3** ([generated_file_ownership.md](generated_file_ownership.md)) and is never rewritten by `quickscale update` ([user_manual.md](user_manual.md#what-quickscale-update-changes-and-what-stays-yours)), so a module template that depends on a *new* block would silently render nothing on any already-generated project — Django ignores a child block the parent does not define. The generated-file ownership rules therefore require the existing block contract rather than a new frozen project-file dependency.
3. **A module base wraps the child block in a layout wrapper.** The design layer imports Tailwind's preflight reset, so module content written as plain semantic HTML (`<article>`, `<h1>`, `<p>`) has **no default spacing**. The migrated surfaces use a Tailwind layout wrapper; `orgs` and `analytics` still use their `<name>-content` wrapper. The wrapper and the kit components restore the page's vertical rhythm, and the blog's content wrapper also scopes its unlayered prose stylesheet.

A module stylesheet therefore contains **content styling only** and reads the project tokens instead of declaring colors or radii. If a rule would style the page shell, it belongs in `base.html`, not in the module. This is the split [user_manual.md](user_manual.md#what-quickscale-update-changes-and-what-stays-yours) already promises project owners: *change the look — colors, fonts, header — through the project token source and `base.html`, and leave each page's own styling to the module so updates keep delivering it.*

The authoritative statement of both rules is [module_architecture.md §Module Implementation Requirements](module_architecture.md#module-implementation-checklist).

---

## Module frontend surfaces

Modules are pluggable on the backend and **hard-wired on the frontend** for the SPA. A module may ship one declared island entry under its manifest's `islands:` section (SA391): the generator writes the managed shim and Vite entry for it, and the page loads only that entry through django-vite. An island page emits `{% vite_react_refresh %}` before `{% vite_asset %}`; the preamble is required while the Vite dev server transforms the entry and renders nothing in production. All SPA pages for module surfaces still live in the theme (`src/pages/BlogPage.tsx`, `CrmPage.tsx`, `ListingsPage.tsx`, `FormsPage.tsx`, `src/pages/orgs/*`), and the module name list lives in the generated managed `frontend/src/quickscaleSeam.d.ts`, whose types the theme's hooks import (SA276); the validator requires its keys from the generated `frontend/src/quickscaleSeam.keys.ts`. The producer reuses the same seam tables: `templates/index.html.j2` renders the runtime seam tag (rule 31) as the shell's JSON data block, which carries a key for every shipped module. A module page's API resource subpaths (with a typed builder for a `{parameter}` segment) and response types come from the managed `frontend/src/quickscaleSeam.hooks.ts`, rendered from the manifest's `frontend_resources` section (SA320).

Adding a module with a React surface therefore touches the theme. That is the current design, consistent with [module-extension.md](module-extension.md)'s "Theme/frontend → user-owned generated code" classification: modules own backend contracts and their declared island entries, the theme owns the SPA presentation and the kit React components the islands render.

SPA module pages are marked `// DORMANT:` at the top of the file and are inert unless their `modules.<name>` flag is true. They are `React.lazy`-loaded and tree-shaken when unused, so a dormant page costs nothing in a project that does not install that module. Keep the marker comment when adding one.

Each module surface is in one of three states, and **this is the most important thing to know before working on a module's UI**:

| State | Meaning | Examples |
| --- | --- | --- |
| **API-backed SPA** | React page reads the module's DRF endpoints and renders the real UI | `crm` (`/crm/api/` via `useApiData`), `forms` (`/forms/api/<slug>/`), `orgs` (saas mode) |
| **Launcher** | React page is a description and a set of links out to the server-rendered surface and Django admin | `blog`, `listings` |
| **Server-only** | No SPA page; Django templates are the whole UI | `billing`, `auth`, `orgs` (solo mode), `backups` |

`blog` and `listings` consequently have two user-facing presentations for different jobs, while both now read the same project design tokens.

### Public non-SPA social surfaces

`social` is the one public surface mounted **outside** the SPA document, and it is now
server-rendered. `templates/social/link_tree.html.j2` and `templates/social/embeds.html.j2` are
Django-rendered pages on the `qs_ui` kit; the social module's page views resolve the public
tenant context, call the module's payload services, and pass the payload the templates render in
the first response. The module declares the `social/` page mount in its manifest and the
versioned runtime URLconf keeps the theme's inactive fallback for an absent or switched-off
module. The theme's `Social*PublicPage.tsx`, `usePublicSocialSurface.ts` and
`renderQuickScaleRoot.tsx` files remain dormant shipped state and are removed in the migration
release; no template mounts them.

Public pages that must reach crawlers running no JavaScript stay the React surface: SA153's property catalog and detail pages are served by Django, which fills the SPA document's title, description, canonical link, Open Graph tags, and a plain-HTML summary of the content per request from the same published, organization-scoped listing data the JSON read API serves. A client that runs no JavaScript receives that content; a browser mounts React as usual — `createRoot`, with no hydration and no dehydrated state — which replaces the summary and fetches from the API. The mechanism adds no build step, no new frontend dependency, and no seam change. It is shipped behavior that the rewritten [decisions.md § Frontend Rendering Decisions](decisions.md#frontend-rendering-decisions-sa241) replaces with full Django-rendered pages in the migration release.

---

## Testing

| Layer | Tool | Location |
| --- | --- | --- |
| Unit / component | Vitest + Testing Library | `frontend/src/test/` |
| Seam contract | Vitest | `src/test/validateQuickScaleSeam.test.ts` |
| Root dispatch | Vitest | `src/test/RootDispatch.test.tsx` |
| Browser E2E | Playwright | `frontend/e2e/` |
| Lint / types | ESLint + `tsc --noEmit` | `pnpm lint:all` |

`scripts/lint_frontend.sh` and `scripts/frontend_proof.sh` drive the repository-side checks against rendered theme output. The open browser-coverage gap is tracked in [roadmap.md § Deferred](roadmap.md#deferred-constraints-and-references).

---

## Rules of thumb

1. **Django owns data and authorization.** No business rule lives only in TypeScript; module logic lives in services ([module_architecture.md](module_architecture.md#module-implementation-checklist)).
2. **One seam (shipped SPA).** Server state reaches the SPA through `window.__QUICKSCALE__`, validated, or through a DRF endpoint. Islands receive theirs through the `data-qs-props` JSON attribute.
3. **A new URL prefix is a four-place change**: the module's URL wiring, the Vite dev proxy, the shell-pattern list if the SPA should own it, and this document.
4. **A new server-rendered module surface extends `base.html` through one flat `templates/quickscale_<module>/base.html`.** Do not emit a standalone document or fill the project's `content` block directly.
5. **New UI is a template on `quickscale_ui`** ([design_system.md](design_system.md)); no new SPA pages. Do not add ad-hoc CSS anywhere.
6. **Do not hash the shell's Vite output filenames** unless the Django templates are switched to the manifest first. Island entries already resolve through the manifest and follow its filenames.
7. **Module pages are module templates.** The theme's `DORMANT` React module pages are shipped state and are removed in the migration release.

---

## Known gaps

Recorded so they are not rediscovered as surprises. None of these are settled decisions; they are the current state.

- **Two presentations for one module.** `blog` and `listings` have both a React launcher page and a server-rendered UI, even though they now share design tokens.
- **Vite dev proxy duplicates the URL-ownership table** with no gate binding them together.
- **The shell uses unhashed Vite filenames while islands are manifest-driven.** `manifest: true` now serves `{% vite_asset %}` for islands, but the shell's `{% static 'frontend/assets/...' %}` references depend on the stable `entryFileNames` convention, so enabling content hashing for the shell still breaks it.
- **Theme frontend internals are explicitly out of scope** for [arch-audit.md](../others/arch-audit.md), so none of the above appears in the structural findings.
