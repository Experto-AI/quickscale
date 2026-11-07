# Headless theme: API-only generated projects

Status: proposal. Not on the roadmap and not authoritative; no story ID is assigned yet. Written
2026-11-06 on `v90` from a read of the generator and one generated project. No runtime behavior or
template was changed. Updated 2026-11-07 after decisions in
[shared-design-system.md](shared-design-system.md): there are two frontend options, `standard`
(today's `showcase_react` theme, becoming templates + islands, with the module API off by
default) and `headless` (API only). The API is an optional thin adapter over module services.

## Motivation

A generated project today always ships the `showcase_react` SPA, served by Django at `/`. Some
projects want QuickScale only as the backend, with a separate frontend that QuickScale does not
own: an Astro static site for SEO pages, a mobile app, or a job API called from a static tool
site. For those projects the SPA, the Node build stage, and the frontend CI jobs are dead weight.

## Current state

- The frontend choice already exists as the **theme** axis, but only one value is accepted:
  `VALID_THEMES = {"showcase_react"}` (`quickscale_core/schema/config_schema.py:85`),
  `SOLE_VALID_THEME` (`quickscale_core/utils/theme_validation.py:60`), and the
  `available_themes` lists in `quickscale_core/generator/generator.py:381,489`.
- Theme files live in `generator/templates/themes/showcase_react/` and are emitted into
  `frontend/` (`generator.py:56`).
- `Makefile.j2` already skips frontend targets when `frontend/package.json` is absent.
- The generated project has no API framework and no CORS package; the SPA talks to Django on the
  same origin with session cookies and CSRF.
- Modules may declare `frontend_resources` (SA320), which generate
  `frontend/src/quickscaleSeam.hooks.ts`.

## Proposal

Add a second theme, `headless`, next to the existing `showcase_react`. There is no separate
`--frontend` flag or alias; the theme is the only switch.

Today `plan` has no `--theme` flag: the theme is picked from the interactive list
(`AVAILABLE_THEMES` in `quickscale_cli/commands/plan_selection.py:14`) or read from
`project.theme` in `quickscale.yml`. This proposal adds `--theme` for non-interactive use:

```bash
quickscale plan myapi --theme headless         # new
quickscale plan myapi --theme showcase_react   # existing default, now also selectable by flag
```

The interactive list gains a second entry:
`("headless", "API only: Django + django-ninja, no frontend")`.

```yaml
# quickscale.yml
project:
  name: myapi
  theme: headless          # showcase_react | headless
  api:
    framework: ninja       # ninja (default) | none
    cors_origins: ["https://example.com", "http://localhost:4321"]
```

### What `headless` emits

| Area | `standard` (today `showcase_react`) | `headless` |
|---|---|---|
| `frontend/` | Vite + React + shadcn | not emitted |
| `templates/index.html` | SPA shell at `/` | not emitted; `/` returns a small landing (name, version, link to `/api/docs`) |
| `urls.py` | SPA catch-all + modules | `api/` (ninja) + modules + admin + healthcheck; no catch-all |
| Dockerfile | `node:24-slim` builder stage | Python stages only |
| CI (`ci.yml.j2`) | frontend lint, test, e2e jobs | backend jobs + OpenAPI schema check |
| Makefile | conditional on `frontend/package.json` | unchanged |
| Settings | same-origin session and CSRF | + `corsheaders`; `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `SESSION_COOKIE_DOMAIN` from env |
| Dependencies | — | + `django-ninja`, `django-cors-headers` |
| Django admin | yes | yes |

### Generated API skeleton

```python
# <package>/api.py
from ninja import NinjaAPI

api = NinjaAPI(title="<project>", version="1", docs_url="/docs")

@api.get("/health")
def health(request):
    return {"ok": True}

for router_path, router in collect_module_api_routers():
    api.add_router(router_path, router)
```

```python
# settings/base.py, headless additions
INSTALLED_APPS += ["corsheaders"]
MIDDLEWARE.insert(0, "corsheaders.middleware.CorsMiddleware")
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = env.bool("CORS_ALLOW_CREDENTIALS", default=False)
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS
SESSION_COOKIE_DOMAIN = env("SESSION_COOKIE_DOMAIN", default=None)
```

## Generator changes

1. **Schema and validation.** Extend `VALID_THEMES` to `{"showcase_react", "headless"}` and add
   the `api` block. Replace `SOLE_VALID_THEME` with a set; keep the recovery-ledger checks per
   theme.
2. **Template tree.** Add `themes/headless/` with Django-side overrides only (`urls.py.j2`,
   `api.py.j2`, settings fragment, landing view). Register it in the `generator.py:56` emission
   map with no `frontend` target.
3. **Shared templates.** Gate the Node stage in `Dockerfile.j2`, the frontend jobs in
   `ci.yml.j2`, and the frontend parts of `docker-compose.yml.j2` and `start.sh.j2` on a derived
   `has_frontend` context variable, not on the theme name, so later themes can reuse it.
4. **CLI.** Add `--theme {showcase_react,headless}` to `plan`; add `headless` to
   `AVAILABLE_THEMES`; update `cli_help.py` and the `_plan_new_project.py` preflight.
5. **Reconfigure.** `_plan_reconfigure.py` refuses a theme switch on an existing project in the
   first version, with a clear message; the switch would create or delete user-owned files.

## Module contract

- **`frontend_resources`.** On `headless`, skip `quickscaleSeam.hooks.ts`. Later, export the same
  contract as OpenAPI so external frontends get typed clients (`openapi-typescript`).
- **Module UIs.** Not emitted. `headless` has no pages, so module templates, `ui/` partials,
  htmx/Alpine, and islands do not apply; the design system in
  [shared-design-system.md](shared-design-system.md) is the `standard` option's concern. A module
  with no API (pages only) declares so in its manifest and is refused at plan time on `headless`.
- **Same services, two adapters.** A module's logic lives in its services; `standard` reaches
  them through template views (and an opt-in API), `headless` through the API only. The API code
  is the same on both options.
- **New optional manifest key `api_routers`.** A module exposes a ninja `Router` that the
  generated `api.py` mounts (for example `billing` at `/api/billing/`).
- Add a manifest validation rule and a check in `scripts/module_conventions/` for theme
  compatibility.

## Tests and gates

- Generator test: a `headless` project has no `frontend/`, no Node or pnpm references, and no
  catch-all route.
- Offline smoke (`QS_SKIP_POETRY_LOCK=1`): `manage.py check`, `/api/health` returns 200,
  `/api/openapi.json` is valid.
- Render both themes in the generated-workflow lint
  (`scripts/test_check_generated_workflow_lint.py`).
- Installing a React-only module on `headless` fails at plan time.

## Phasing

1. **MVP.** `headless` theme, ninja + CORS, no Node, CI and Docker gating. React-only modules are
   refused.
2. Module `api_routers` and the OpenAPI export of `frontend_resources`.
3. Optional `tasks: none | rq | celery` project setting. It is independent of the theme; a job API
   (upload → convert → download) needs it. Per-route prerender rebuilding ("Publish-time rebuild" in
   [shared-design-system.md](shared-design-system.md)) would too, but it is in reserve there.
   A known future consumer is the server tier of the PDF tools site ("Fit with the downstream
   apps" in [shared-design-system.md](shared-design-system.md)): Office→PDF and OCR jobs behind
   per-IP limits and Turnstile.
4. Possibly an `astro` theme that reuses `has_frontend` and the OpenAPI client.

## Open decisions

- **Name:** `headless` or `api`; and whether `showcase_react` is renamed `standard`.
- **API framework:** django-ninja (lighter, typed, built-in OpenAPI docs) or DRF (larger
  ecosystem; what the modules use today: billing, crm, forms, orgs, blog, listings). The same
  framework serves `headless` and the opt-in API on `standard`, so this is one choice, not one
  per option. Recommended: ninja for new code, but a module migration off DRF is real work.
  Update 2026-11-07: the design-system release keeps DRF and enforces the thin-adapter rule
  (validate, call a service, serialize), so this choice is made with the `headless` work and a
  move to ninja then is mechanical ([shared-design-system.md](shared-design-system.md) § 7).
- **Theme switching on existing projects:** refused in the MVP, or supported.
- **Roadmap:** whether to schedule this, and under which story ID.
