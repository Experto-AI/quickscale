# Generated Project Structure (Authoritative)

> **Related docs**: [Implementation Contract](implementation_contract.md) | [Validation Policy](validation_policy.md)

This companion owns the current generated-project layout, starter-theme output, generated artifact placement, and generation guardrails. [decisions.md](./decisions.md) remains the tie-breaker for policy disputes.

<a id="mvp-structure"></a>
## Current Generated Structure

QuickScale currently generates a standalone Django project with production foundations, a starter theme, and optional embedded modules.

Key rules:
- The generated project is user-owned code.
- `showcase_react` is the sole starter theme; no server-rendered HTML theme is offered.
- Fresh generations include a root `Makefile` with generic `setup`, `lint`, `format`, `test`, `check`, and `ci` entrypoints; frontend-only targets guard on `frontend/package.json`.
- Fresh generations with `orgs` include a `tenant-isolation` CI lane that migrates once, creates a `NOSUPERUSER NOBYPASSRLS` test role, and runs the two-organization `tests/test_tenant_isolation.py` suite; production settings refuse `QS_ALLOW_BYPASSRLS=1` while serving.
- Fresh generations also ship `scripts/lint.sh` as the shared helper surface behind `make lint` and `make check`.
- Fresh `showcase_react` generations auto-scaffold Django-owned public `/social` and `/social/embeds` pages.
- Generated starter output surfaces billing through its module-owned Django pages; the retired starter SPA no longer carries billing dashboard cards, sidebar entries, org-dashboard cards/links or full-document links into billing pages. Teams placeholder routes, navigation, cards, and flags remain excluded.
- Modules embed into the generated project and can later be updated through the documented git-subtree workflow.
- QuickScale does not generate a maintainer-style `quickscale_modules/` workspace inside client projects.

### Base Generated Project

```
myapp/
├── manage.py
├── quickscale.yml
├── Makefile
├── gunicorn.conf.py
├── start.sh
├── predeploy.sh
├── myapp/
│   ├── __init__.py
│   ├── settings/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── local.py
│   │   └── production.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── frontend/                  # Default for showcase_react
│   ├── src/                   # Theme sources, including the managed route list
│   ├── design/                # Project-owned Tailwind 4 entry and tokens
│   ├── components.json
│   ├── package.json
│   └── vite.config.ts
├── templates/
├── scripts/
│   └── lint.sh
├── .railway/
│   └── railway.py
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── poetry.lock
├── .env.example
├── .gitignore
└── README.md
```

Notes:
- `quickscale.yml` is created during planning and remains the user-owned desired-state file.
- `.quickscale/state.yml` is the sole authoritative applied-state store after apply writes state. It carries consolidated sub-sections for module-tracking metadata and managed-file drift records. Legacy `.quickscale/config.yml` and `.quickscale/file_hashes.yml` are compatibility inputs only (read-through imported when `state.yml` lacks consolidated sections; ignored when consolidated sections are present). Leftover legacy files may remain on disk as ignored compatibility debris after a successful authoritative save.
- `.quickscale/<name>.lock` advisory lock files serialize concurrent project operations (`apply`, `update`, `remove` and deploy's admission through its remote phase).
- `.quickscale/remove-recovery/` is a transient removal store, created only while an interrupted `quickscale remove` is unfinished. Its `record.yml` names the module, phase, preimage digests and recorded outputs; the store is owner-only, self-ignoring, and excluded by the generated `.dockerignore`. A pending record blocks `apply`, `update`, `deploy` and another module's removal until the recorded removal commits, rolls back or is reconciled manually.
- `Makefile` is always generated at the project root and is the local entrypoint for setup, lint, format, test, check, and ci workflows.
- `scripts/lint.sh` is generated alongside the root `Makefile` and backs the shared `make lint` and `make check` workflows.
- `gunicorn.conf.py` is generated at the project root and loaded by `start.sh`; it binds Gunicorn
  access output to the shared JSON formatter and redaction policy that application logging uses.
- Frontend-specific Makefile targets run only when `frontend/package.json` exists.
- The root `Makefile`, `.github/workflows/ci.yml`, and `docker-compose.yml` carry marker-paired
  managed regions rendered from each installed module's `project_blocks` declaration. The `Dockerfile`
  carries two core-owned marker-paired managed regions (the frontend install and the frontend build
  output) and `docker-compose.yml` carries one core-owned marker-paired managed region (the frontend
  install), each rendered from constant bodies in `quickscale_core.generator.project_blocks` with the
  current command text verbatim. The user
  owns the lines outside the markers; `quickscale apply`, `quickscale update`, and
  `quickscale remove` refresh the regions, so a module's make targets, CI environment/steps/jobs, and Compose
  credential pass-through change with no core edit.

### Generated Project with Embedded Modules

```
myapp/
├── .quickscale/
│   ├── state.yml
│   └── config.yml
├── quickscale.yml
├── Makefile
├── modules/
│   ├── auth/
│   ├── listings/
│   └── social/
├── manage.py
├── myapp/
│   ├── settings/
│   │   └── base.py
│   └── urls.py
└── ...
```

Notes:
- Embedded modules are runtime dependencies that land in `modules/`.
- `quickscale apply` owns the managed backend and runtime wiring for installed modules.
- Module-declared managed outputs land in `<package>/quickscale_managed/`. The directory is regenerated wholesale and its files are hash-tracked with the other managed files, so a local edit appears as managed-file drift in `quickscale status`.
- `myapp/settings/base.py` imports the first-position `ClientIdentityMiddleware` from the versioned `quickscale_core.runtime.settings` facade, establishing the fail-closed client-identity boundary shared by canonical module consumers and ordinary DRF throttles before module middleware or views run. The generated settings keep only user configuration; the contract itself ships with `quickscale-core` under the lockstep pin.
- `myapp/settings/base.py` assigns `QS_SITE_BASE_URL = site_base_url(config)` immediately after `ALLOWED_HOSTS` and places `quickscale_core.runtime.settings.CanonicalHostMiddleware` immediately after `SecurityMiddleware` and before the CSP middleware and WhiteNoise; `.env.example` carries the blank-by-default `QS_SITE_BASE_URL=` entry. The generated home view builds its canonical through `absolute_public_url`, exported from `quickscale_core.runtime`. The setting and redirect rules are in [decisions.md §Runtime Settings Facade](./decisions.md#runtime-settings-facade).
- The managed social backend transport remains theme-agnostic, but only fresh `showcase_react` starters auto-scaffold the public `/social` and `/social/embeds` pages; the module's page views pass the curated payload those theme templates render server-side on the kit, and an absent or switched-off module keeps the theme's inactive fallback.
- Existing projects keep ownership of user-edited theme routes, navigation, and page files unless documentation for a specific release explicitly says otherwise.

### Current Simplifications

The generated project intentionally does not include:
- additional `config/` package trees or schema registries beyond the shipped plan/apply files
- automatic `backend_extensions.py` generation
- automatic settings inheritance from `quickscale_core`
- maintainer-side package workspaces such as `quickscale_modules/` or `quickscale_themes/`

<a id="mvp-prohibitions"></a>
### Current Generation Guardrails

When generating or editing a QuickScale-managed project structure, do not introduce:
- `requirements.txt` or `setup.py` in place of Poetry metadata
- a generated `quickscale_modules/` maintainer workspace inside client projects
- untracked config loaders or alternate desired-state files beyond `quickscale.yml`
- automatic rewrites of user-owned frontend routes or page files in older generated projects unless a specific released contract requires it
- unsupported CLI surfaces such as `quickscale validate` or `quickscale generate`
- automatic settings inheritance from `quickscale_core`

<a id="generated-project-output"></a>
<a id="5-generated-project-output"></a>
## Generated Project Output

This section is the detailed reference for what QuickScale currently materializes into a user project.

### React Starter Output

`showcase_react` remains the default starter theme.

```
myapp/
├── manage.py
├── quickscale.yml
├── Makefile
├── gunicorn.conf.py
├── start.sh
├── predeploy.sh
├── myapp/
│   ├── __init__.py
│   ├── settings/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── local.py
│   │   └── production.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── frontend/
│   ├── src/
│   │   ├── islands/                # Project islands (empty until a project adds one)
│   │   ├── alpine.ts               # Alpine CSP runtime entry
│   │   ├── analytics.ts            # Managed PostHog shim (Vite entry)
│   │   ├── analyticsOverrides.ts   # User-owned PostHog init overrides
│   │   ├── index.css               # Stylesheet entry
│   │   ├── posthog-js.d.ts         # Managed PostHog declaration pair
│   │   ├── quickscaleAnalytics.ts  # Managed PostHog reader implementation
│   │   ├── quickscaleRoutes.ts     # Managed Vite dev-proxy route list
│   │   ├── quickscaleSources.css   # Managed Tailwind 4 @source list
│   │   └── quickscaleUi.css        # Managed UI kit component classes
│   ├── public/
│   │   └── favicon.svg
│   ├── design/
│   │   ├── tokens.css
│   │   ├── fonts/
│   │   └── brand/
│   ├── components.json
│   ├── package.json
│   └── vite.config.ts
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── profile.html
│   ├── settings.html
│   └── social/
│       ├── embeds.html
│       └── link_tree.html
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── poetry.lock
├── .env.example
├── .gitignore
└── README.md
```

Notes:
- Fresh generated projects declare bounded `quickscale-core` and `quickscale-ui` lockstep pins in `pyproject.toml` and install `quickscale_ui` in `INSTALLED_APPS`; a module whose templates load the `qs_ui` tag library declares the kit dependency, so the kit resolves from the project's declared dependencies rather than an implicit maintainer install.
- Fresh `showcase_react` generations emit the managed PostHog reader assets: `frontend/src/quickscaleAnalytics.ts` (the shipped implementation, rendered from its theme template source) with `frontend/src/posthog-js.d.ts` as its managed declaration pair, behind the managed shim at `frontend/src/analytics.ts` that the Vite `analytics` entry resolves and that passes the user-owned `frontend/src/analyticsOverrides.ts` init options to the implementation. The implementation reads the server-rendered `quickscale-analytics` JSON config block rendered into `templates/base.html` by the kit shell's public-config tag while analytics is installed (the block carries the configured `posthog_host` and runtime key, with debug/staff exclusion applied per request), and `templates/base.html` loads its built `frontend/assets/analytics.js` file. No build-time PostHog variables are used, and the JSON block is data, not executable inline script. `quickscale apply`/`quickscale update`/`quickscale remove` regenerate the pair and shim under the managed-file hash guard — replacing the declaration only from a known shipped form and refusing unknown bytes untouched and unrecorded — and create the overrides file only when absent; removing analytics leaves the inert pair tracked and built.
- Fresh `showcase_react` generations render the dashboard, profile and settings pages, and every module page, as Django templates on the `qs_ui` kit. The React shell, the client seam (`quickscaleSeam.*`), the SPA pages and their tests are retired; the server-rendered enabled-module list replaces the client flag object.
- Fresh `showcase_react` generations ship the project-owned design layer at `frontend/design/`: `tokens.css` holds the Tailwind 4 entry, the `@theme inline` mapping, and the `oklch()` design tokens the stylesheet entry imports; `fonts/` and `brand/` hold project-owned webfonts and brand assets. The Django-rendered shell resolves the same tokens through the entry stylesheet, and no upgrade or `quickscale apply` run overwrites the layer.
- Fresh `showcase_react` generations emit the managed `frontend/src/quickscaleSources.css`, the Tailwind 4 `@source` list for project `templates/`, every embedded `modules/<name>/` folder, and `src/islands/`; `quickscale apply` and `quickscale update` regenerate it from the embedded module set, and a local edit is reported as managed-file drift.
- Fresh `showcase_react` generations emit the managed `frontend/src/quickscaleIslands.ts` and one Vite shim per island declared in an installed module's `islands:` manifest section under `frontend/src/islands/quickscale/`; `vite.config.ts` builds one entry per shim, the page loads it through django-vite, and `quickscale apply`/`quickscale update` regenerate the registry and shims. The production Dockerfile copies the built `static/frontend/.vite/manifest.json` beside the assets, because django-vite resolves each island entry from it at render time.
- Fresh `showcase_react` generations emit the managed `frontend/src/quickscaleRoutes.ts`, the Vite dev-proxy route list derived from each installed module's manifest-declared URL mount; the user-owned `frontend/vite.config.ts` imports it for the module prefixes and keeps only the project-owned core prefixes (`/admin`, `/healthcheck`, `/_quickscale`, the Django `/static` exception) beside it. `quickscale apply`/`quickscale update` regenerate the list, so a module that joins or leaves the project needs no proxy edit.
- Fresh `showcase_react` generations also emit the managed `frontend/src/quickscaleUi.css`, the QuickScale UI kit's `@layer components` classes on the design tokens, stamped with the QuickScale version that rendered it; the user-owned `frontend/src/index.css` imports it after the source list and `quickscale apply`/`quickscale update` regenerate it under the managed-file hash guard. The generated `templates/base.html` renders its header, main region, flash messages and footer through the kit's `qs_ui` partials with a project-owned navigation and no module slot, and generated `settings/base.py` sets `FORM_RENDERER` to the kit's renderer so `{{ form }}` and allauth forms render on the kit field templates; migrated module templates use the same partials.
- Fresh `showcase_react` generations load the kit's `qs-errors.js` failure-detection module on every page, mount `quickscale_ui.urls` so JavaScript and CSP reports reach `/csp-report/`, and mark `<html data-qs-ready>` once the handlers are installed; the generated Playwright suite waits for that marker and fails on a CSP violation outside the development asset server's origins. Reports carry an allowlisted payload with a token-stripped path rather than the full URL, the endpoint logs a bounded entry count behind a per-client throttle (per user when signed in, per IP when anonymous), and the generated JSON log formatter redacts token and email shapes before any handler writes them. The shell also loads the Django-shipped htmx build and the theme's `assets/alpine.js` entry with the kit's `qs-htmx.js`, `qs-ui.js` and `qs-boot.js` modules, and `django_htmx` joins `INSTALLED_APPS` to serve its static build, so htmx filters push history and the kit's Alpine widgets initialize on server-rendered pages.
- Fresh `showcase_react` generations keep the Django `templates/social/*.html` pages under Django ownership; they render the social module's curated links and embeds server-side on the `qs_ui` kit, the module mounts the page views through its manifest, and an absent or switched-off module keeps the theme's inactive fallback.
- Fresh `showcase_react` generations surface billing through its module-owned Django pages. There is no starter-owned `BillingPage.tsx` and no client-side billing route.
- The theme pages are fresh-generation-only; existing projects adopt them through the `sa390-spa-retirement` contract step.

### HTML Starter Output (Removed)

`showcase_react` is the sole supported theme; no server-rendered HTML + CSS theme is offered. Existing generated projects keep their user-owned files — apply performs no automatic rewrite. Any desired/state/recovery reference to `showcase_html` fails closed before operational side effects.

### State and Module Metadata

When modules are embedded or applies are recorded, QuickScale writes:

```
.quickscale/
├── state.yml        # Sole authoritative applied-state store
├── <name>.lock      # Advisory lock for project-operation serialization
└── remove-recovery/ # Transient preimages + phase record for an interrupted remove
```

Rules:
- `quickscale.yml` is user-edited desired state.
- `.quickscale/state.yml` is the sole authoritative applied-state store (system-managed). It carries consolidated sub-sections for module-tracking metadata (`prefix`, `branch`, `installed_at`), managed-file drift records (`managed_files`), and marker-paired region body hashes (`managed_regions`).
- Legacy `.quickscale/config.yml` and `.quickscale/file_hashes.yml` are compatibility inputs only: read-through imported when `state.yml` lacks consolidated sections, ignored when consolidated sections are present. Leftover legacy files may remain on disk as ignored compatibility debris.
- `.quickscale/remove-recovery/` is transient recovery state, never applied state. It exists only while an interrupted removal is unfinished, is owner-only and self-ignoring, and its `record.yml` stores the removal phase, preimages and recorded outputs. A pending record blocks apply, update, deploy and another module's removal; a retry for the recorded module continues, rolls back or refuses ambiguous bytes.
- Generated projects remain standalone even when modules are embedded.

### Optional Manual Inheritance / Extraction Notes

Some advanced users manually embed shared code or keep a personal monorepo. That is separate from the default generated-project contract.

If you intentionally adopt a manual inheritance or extraction pattern:
- keep the generated project usable as standard Django first
- document the git-subtree workflow clearly
- avoid introducing extra generated wrapper commands unless they are actually shipped and documented

### Production Deployment Contract {#generated-production-deployment-contract}

Railway is the sole supported production path until an operator decision recorded in
[decisions.md](./decisions.md#generated-production-deployment-contract) replaces it. The generated
artifact carries:

- The project contract's typed `railway` values — the one source of the service instance's start
  command (`./start.sh`), pre-deploy command (`["./predeploy.sh"]`), readiness path (`/ready/`)
  and timeout (`100` seconds), and restart policy (`ON_FAILURE`, 10 retries). Fresh generations
  render them into `.railway/railway.py`, the generated project's user-owned Python IaC file,
  which declares the one app service under a named partial with variables unmanaged (the deploy
  writes variables imperatively, and applies the IaC only after the variable writes and the
  bootability refusal, because an IaC apply that changes deploy settings can itself trigger a
  deployment). `quickscale deploy railway` proves the linked project,
  environment and service IDs, runs `railway config plan`, refuses any plan that destroys a
  resource (including a variable or volume the file does not declare), runs
  `railway config apply --yes`, and only then uploads with the verified IDs. No
  `railway.json`/`railway.toml` is generated: Railway deprecated Config as Code and stops
  reading it on 2027-01-01, and a root legacy file refuses before any settings write or upload.
- Existing projects adopt `railway-python-service-settings`: delete any root
  `railway.json`/`railway.toml`, adopt `.railway/railway.py` declaring the values above, clear a
  stored Config File path through the guarded cutover in the deployment guide when one is set, then run
  `quickscale update`, `quickscale apply`, or the deploy's adoption confirmation. The deploy
  proves the remote settings by reading the live service settings back on the same proved
  project, environment and service IDs and matching them against the contract's typed
  `railway` values. Its `railway config plan`/`apply` output is apply evidence only and
  does not prove the settings are live.
- `predeploy.sh` — the privileged pre-deploy bootstrap: it creates or updates the restricted
  runtime role from `QS_RUNTIME_DB_PASSWORD`, then runs `migrate` and `createcachetable` under
  `QS_PRIVILEGED_COMMAND` with `QS_RUNTIME_DB_URL=""`. Schema work never runs at container boot;
  a failed pre-deploy step aborts the deployment before it replaces the running one.
- `start.sh` — strips `DATABASE_URL`, `DATABASE_PUBLIC_URL`, `QS_BACKUPS_DB_URL` and
  `QS_BACKUPS_SOURCE_DB_URL` from the environment, exports `QS_SERVING_PROCESS=1` and execs Gunicorn
  under the restricted `QS_RUNTIME_DB_URL`; it runs no schema work and holds no superuser or
  dedicated backup credential. Configure those backup URLs only on a separate maintenance job. The serving process also refuses to resolve a
  maintenance credential for the DR engine or the backups admin create/restore dispatch, and a
  separate operator job runs outside that process.
- `gunicorn.conf.py` — the launcher passes it with `--config ./gunicorn.conf.py`; it binds every
  Gunicorn access handler to the shared `quickscale_core.runtime.settings.JsonFormatter` and
  declares the bounded access format (method, path without its query string, status, bytes sent,
  request time and client address). The raw request line, query string, referrer and user agent
  are not emitted, and the shared policy redacts full UUIDs, token-shaped path segments and email
  addresses.
- `start.sh` refuses a service-level `GUNICORN_CMD_ARGS` override of `--access-logformat`,
  `--logger-class` or `--log-config` (including unambiguous abbreviations) at a token boundary.
  The refusal is a conservative text check over the raw variable: a quoted value that Gunicorn's
  parser would turn into one of those options can bypass it, and an unrelated quoted value that
  contains whitespace followed by the same text can be refused. Remove such overrides rather than
  relying on quoting; the generated config remains the authoritative policy. Adoption order:
  (1) in a local or staging run with the production settings, confirm the config loads and one JSON
  access event is emitted; (2) record the contract step from a clean tree; (3) run the plain CLI
  deploy, which refuses until the step is recorded; (4) confirm one live event after promotion.
- `/healthcheck/` — DB-free liveness. `/ready/` — readiness: the database is reachable, no
  migration is pending, and, when the database-backed cache is selected, its cache table exists;
  Railway gates the deployment on it.
- The runtime image copies the built `static/frontend/.vite/manifest.json` beside the Vite
  assets; django-vite reads it to resolve each page's island entry, so an image built without it
  fails an island page in production.
- Production serving refuses `django.core.files.storage.FileSystemStorage` uploads unless
  `QS_ALLOW_LOCAL_MEDIA=1` marks a development or test deployment; bootstrap command modes
  are exempt. `docker-compose.yml` remains local development only.
- A project with the backups or orgs module records each completed purge in a database history
  table that every QuickScale dump excludes. A restore re-applies the recorded history of every
  retained report of the same source and a media sync refuses a recovery point at or before a
  completed purge. Fresh projects declare neither
  `QS_PURGE_AUTHORITY_DIRECTORY` nor `QS_ALLOW_LOCAL_PURGE_AUTHORITY`; both names are refused at
  startup, and an existing file journal imports once with
  `quickscale_orgs_import_journal_history --directory <journal path>` after the retired names are
  removed from the environment.

## Crosswalk: Requirement to Artifact

| Requirement | Artifact |
|---|---|
| Desired state | `quickscale.yml` |
| Local developer workflow entrypoints | `Makefile` |
| Lint/check helper surface | `scripts/lint.sh` |
| Applied state | `.quickscale/state.yml` (sole authoritative store; consolidated sub-sections for module tracking and managed-file drift) |
| Advisory lock | `.quickscale/<name>.lock` (project-operation serialization) |
| Legacy compatibility inputs | `.quickscale/config.yml`, `.quickscale/file_hashes.yml` (read-through imported when `state.yml` lacks consolidated sections; ignored when present) |
| Project generation | `quickscale_core/generator/` templates and generator logic |
| Production deployment | Project contract `railway` settings declared in `.railway/railway.py` and applied with `railway config plan`/`apply`, `predeploy.sh`, `gunicorn.conf.py`, `start.sh` |
| Probes | `/healthcheck/` (liveness), `/ready/` (readiness) |
| Canonical public origin | `QS_SITE_BASE_URL` assignment and `CanonicalHostMiddleware` placement in `settings/base.py`; blank-by-default entry in `.env.example` |
| Embedded modules | `modules/<name>/` inside the generated project |
| Starter theme assets | project `frontend/` and `templates/` directories |
