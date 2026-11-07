# Headless theme: API-only generated projects

Status: proposal. Not on the roadmap and not authoritative; no story ID is assigned yet. Written
2026-11-06 on `v90`; aligned 2026-11-07 with [shared-design-system.md](shared-design-system.md),
which defines the other frontend option, `standard` ("QuickScale UI"). This option's theme value
is `headless`, shown as "Headless" in `quickscale plan` (names: that doc's § 7, round 9). No
runtime behavior or template has changed.

This work lands **after** the design-system release: the SPA, its catch-all route, and the
QuickScale seam are gone by then, all module logic lives in services, and the module API is an
optional thin adapter over them (off by default on `standard`, always on for `headless`).

## Motivation

Some projects want QuickScale only as the backend, with a separate frontend that QuickScale does
not own: an Astro static site for SEO pages, a mobile app, or a job API called from a static tool
site. For those projects the template pages, the Node build stage, and the frontend CI jobs are
dead weight.

## Baseline (after the design-system release)

Today the theme is `showcase_react`; step 0 of the design-system release renames it `standard`
everywhere below, so this work starts from:

- The frontend choice is the **theme** axis, with one accepted value: `VALID_THEMES`
  (`quickscale_core/schema/config_schema.py`), `SOLE_VALID_THEME`
  (`quickscale_core/utils/theme_validation.py`), and the `available_themes` lists in
  `quickscale_core/generator/generator.py`.
- Theme files live in `generator/templates/themes/standard/` and are emitted into `frontend/`
  through the theme emission map in `generator.py`.
- `Makefile.j2` already skips frontend targets when `frontend/package.json` is absent.
- Module routes are mounted by the managed `<package>/urls_modules.py` URLconf, which `apply`
  regenerates from the embedded module manifests; the project `urls.py` names no module and
  already serves `/healthcheck/` and `/ready/`.
- `plan` has no `--theme` flag: the theme comes from the interactive list (`AVAILABLE_THEMES` in
  `quickscale_cli/commands/plan_selection.py`) or from `project.theme` in `quickscale.yml`.
- The generated project has no CORS package; pages talk to Django on the same origin with session
  cookies and CSRF.

## Proposal

Add a second theme, `headless`, next to the existing one. The theme is the only switch; there is
no separate `--frontend` flag. `plan` gains `--theme` for non-interactive use, and the interactive
list gains `("headless", "API only: Django + module APIs, no pages")`:

```bash
quickscale plan myapi --theme headless
```

```yaml
# quickscale.yml
project:
  name: myapi
  theme: headless
```

The API needs no per-project switch here: it is always on for `headless`. Allowed origins are
deployment values, so they come from env vars, not `quickscale.yml`.

### What `headless` emits

| Area | `standard` (after the design-system release) | `headless` |
|---|---|---|
| `frontend/` | Tailwind build, kit CSS, React islands (Vite) | not emitted |
| `/` | template home page | small landing (name, version, link to the API docs) |
| `urls.py` | template views + modules (+ API when enabled) | API + admin + the existing `/healthcheck/` and `/ready/` |
| Module templates | emitted | not emitted |
| Auth | allauth templates | allauth headless API (`allauth.headless`), no auth pages |
| Dockerfile | Node build stage | Python stages only |
| CI (`ci.yml.j2`) | islands tests, Playwright, drift guard | backend jobs + OpenAPI schema check |
| Makefile | conditional on `frontend/package.json` | unchanged |
| Settings | same-origin session and CSRF, strict CSP | + `corsheaders`; allowed origins and cookie domain from env |
| Dependencies | DRF when the API is enabled | DRF + `drf-spectacular` (OpenAPI) + `django-cors-headers` |
| Django admin | yes | yes |

### Generated API skeleton

Shown with DRF, the framework the modules use and the design-system release keeps. Whether
`headless` moves to django-ninja is open (below).

```python
# <package>/api_urls.py, mounted at /api/ by the project urls.py
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

# Health stays at the project's existing /healthcheck/ and /ready/; no second endpoint here.
# collect_module_api_urls() stands for the module API mounts; the likely home is the managed
# urls_modules.py that apply already regenerates from manifests, reading each `api_urls`.
urlpatterns = [
    path("schema", SpectacularAPIView.as_view(), name="api-schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="api-schema")),
    *[path(prefix, include(urls)) for prefix, urls in collect_module_api_urls()],
]
```

```python
# settings/base.py, headless additions (env var names follow naming-conventions.md)
INSTALLED_APPS += ["corsheaders"]
MIDDLEWARE.insert(0, "corsheaders.middleware.CorsMiddleware")
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = env.bool("CORS_ALLOW_CREDENTIALS", default=False)
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS
SESSION_COOKIE_DOMAIN = env("SESSION_COOKIE_DOMAIN", default=None)
```

## Generator changes

1. **Schema and validation.** Extend `VALID_THEMES` to `{"standard", "headless"}`. Replace
   `SOLE_VALID_THEME` with a set; keep the recovery-ledger checks per theme.
2. **Template tree.** Add `themes/headless/` with Django-side overrides only (`urls.py.j2`,
   `api.py.j2`, settings fragment, landing view). Register it in the `generator.py` theme
   emission map with no `frontend` target.
3. **Shared templates.** Gate the Node stage in `Dockerfile.j2`, the frontend jobs in
   `ci.yml.j2`, and the frontend parts of `docker-compose.yml.j2` and `start.sh.j2` on a derived
   `has_frontend` context variable, not on the theme name, so later themes can reuse it.
4. **CLI.** Add `--theme` to `plan`; add `headless` to `AVAILABLE_THEMES`, shown with the label
   "Headless" next to "QuickScale UI" (`standard`); update `cli_help.py`
   and the `_plan_new_project.py` preflight.
5. **Reconfigure.** `_plan_reconfigure.py` refuses a theme switch on an existing project in the
   first version, with a clear message; the switch would create or delete user-owned files.

## Module contract

- **Same services, two adapters.** A module's logic lives in its services; `standard` reaches
  them through template views (and the opt-in API), `headless` through the API only. The API code
  is the same on both options.
- **New optional manifest key `api_urls`.** A module exposes its API URLconf, which the generated
  API mounts (for example `billing` at `/api/billing/`). Needed in the MVP: it is how
  `collect_module_api_urls()` finds module APIs.
- **Module pages are not emitted.** Templates, kit partials, htmx/Alpine, and islands are the
  `standard` option's concern. A module without `api_urls` has no API and is refused at plan time
  on `headless`; a manifest validation rule and a check in `scripts/module_conventions/` enforce
  it.
- **Typed clients.** External frontends get types from the OpenAPI schema
  (`openapi-typescript`). How this relates to the manifest's `frontend_resources` (SA320), whose
  only consumer today is the seam that the design-system release removes, is open (below).

## Tests and gates

- Generator test: a `headless` project has no `frontend/`, no Node or pnpm references, no module
  templates, and no catch-all route.
- Offline smoke (`QS_SKIP_POETRY_LOCK=1`): `manage.py check`, `/healthcheck/` returns 200, the
  OpenAPI schema is valid.
- Render both themes in the generated-workflow lint
  (`scripts/test_check_generated_workflow_lint.py`).
- Installing a module without an API on `headless` fails at plan time.

## Phasing

1. **MVP.** `headless` theme, API + CORS + allauth headless, no Node, CI and Docker gating,
   module `api_urls`. Modules without an API are refused.
2. The OpenAPI client export.
3. Optional `tasks: none | rq | celery` project setting, independent of the theme. A job API
   (upload → convert → download) needs it; a known future consumer is the server tier of the
   PDF tools site ("Fit with the downstream apps" in
   [shared-design-system.md](shared-design-system.md)).
4. Possibly an `astro` theme that reuses `has_frontend` and the OpenAPI client.

## Open decisions

- **API framework:** stay on DRF (the default: what the modules use, and what the design-system
  release keeps) or move to django-ninja (lighter, typed, built-in OpenAPI docs). One framework
  serves both `headless` and the opt-in API on `standard`, so a move to ninja migrates every
  module. The design-system release enforces the thin-adapter rule (validate, call a service,
  serialize), which keeps that move mechanical
  ([shared-design-system.md](shared-design-system.md) § 4, "API layer"). Move only if the headless work
  shows a concrete gain.
- **`frontend_resources`:** retire it in favor of the OpenAPI export, or keep it as the source
  the export is checked against. Its seam consumer goes away in the design-system release, which
  lands first, so the decision is made there ([shared-design-system.md](shared-design-system.md)
  § 7, "Open"); this work builds on the outcome.
- **Theme switching on existing projects:** refused in the MVP (Generator changes, item 5);
  whether to support it later.
- **Roadmap:** whether to schedule this, and under which story ID.
