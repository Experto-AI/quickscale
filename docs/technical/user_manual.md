# QuickScale — User Manual (CLI)

How to use the `quickscale` CLI with worked examples. Installation: [README.md](../../README.md#installation).
Repository commands for contributors (bootstrap, tests, lint, E2E, Poetry): [development.md](development.md).
The authoritative command list is [implementation_contract.md § CLI Commands](implementation_contract.md#cli-command-matrix).

## QuickScale CLI

The CLI entry point is `quickscale`. After you install the package (via Poetry or an editable install), the following commands are available:

```bash
# Show general help and version
quickscale --help
quickscale --version

# Create a project configuration (interactive wizard)
quickscale plan <project_slug>
# Optional explicit Python package name
quickscale plan <project_slug> --package <python_package>

# Execute the configuration to generate a project
quickscale apply
```

An explicit package name must be a lowercase Python identifier and must not shadow a reserved
import or a generated scaffold path: names such as `django`, `tests` or `frontend` are refused
before any project file is written. The same check applies to the package inferred from the slug,
so `quickscale plan frontend` is refused when the prompt's default package is accepted; use
`quickscale plan frontend --package backend_app` to keep the slug and choose a distinct package.
See the [desired-state schema](plan-apply-system.md#schema-definitions) for the `project.package`
contract.

**Theme Selection**:

QuickScale's sole theme, `showcase_react`, renders pages as Django templates and uses React only for declared islands. The former `showcase_html` (pure HTML + CSS) secondary option has been removed. Plans created before the removal that specified `showcase_html` will fail closed on apply; switch to `showcase_react` or create a fresh configuration.

```bash
# Create configuration - theme is always showcase_react
quickscale plan myapp
# → Generates quickscale.yml with theme: showcase_react
```

**Important**: Theme selection is one-time during project generation. Generated code is yours to own and customize - no updates or tracking after initialization, except the QuickScale-managed files (`<package>/settings/modules.py`, `<package>/urls_modules.py`, `<package>/quickscale_managed/`, `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`, the generated `frontend/src/islands/quickscale/` Vite shims, `.github/quickscale-ci-env`, and `quickscale-operations.md`), which apply, update, and remove regenerate; a local edit to any of them is reported as managed-file drift by `quickscale status`. The backend-managed social transport remains theme-agnostic, but only fresh `showcase_react` auto-generates the public page files; existing projects must adopt those public pages manually if they want them.

**Typical flow** to create and run a generated project:

```bash
quickscale plan myapp
cd myapp             # Enter the created directory
quickscale apply     # Apply from within the project directory
poetry install
# Schema work selects the one-shot privileged mode and clears the runtime URL;
# the restricted runtime role cannot run DDL.
QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate
poetry run python manage.py runserver
```

The generated project is meant to be fully owned by the user — templates and guidance are in `generated_project_structure.md` and generated README files.

### 4.1) Development Commands

> **Status**: ✅ Available
>
> The following commands simplify Docker and Django operations, eliminating the need to remember complex `docker compose` and `docker exec` syntax.

Generated projects keep the `docker-compose.yml` file name, but QuickScale and this repo's guidance use the Docker Compose v2 plugin command syntax: `docker compose`.

**Docker Service Management**:
```bash
# Start Docker services
quickscale up
# Equivalent to: docker compose up -d

# Stop Docker services
quickscale down
# Equivalent to: docker compose down

# View service logs
quickscale logs           # All services
quickscale logs backend       # Backend service only
quickscale logs db        # Database only
# Equivalent to: docker compose logs [service]

# Check service status
quickscale ps
# Equivalent to: docker compose ps
```

**Development Tools**:
```bash
# Interactive bash shell in backend container
quickscale shell
# Equivalent to: docker exec -it <container> /bin/bash

# Run Django management commands
quickscale manage migrate
quickscale manage createsuperuser
quickscale manage collectstatic
# Equivalent to: docker exec <container> python manage.py <command>
```

`quickscale shell` and `quickscale manage` report a failed command inside the
container as a command failure with the child's original status in the redacted
diagnostic, keep QuickScale usage errors distinct, and show captured child
output once. The [CLI command contract](implementation_contract.md#cli-command-matrix)
owns the full exit behavior.

**Typical Development Workflow**:
```bash
# Create new project
quickscale plan myapp
cd myapp
quickscale apply
# ↑ If docker.start: true (the default) and you did not pass --no-docker,
#   apply runs Docker startup here

# Services already running - check status:
quickscale ps                    # Check services
quickscale logs backend              # View logs

# OR if you need to start manually:
# (e.g., after 'quickscale down', on a fresh project with docker.start: false,
#  or after --no-docker)
quickscale up
# ↑ Use this when Docker was not auto-started or needs a restart

# If apply did not already run migrations for your path:
quickscale manage migrate

# Development
quickscale manage createsuperuser  # Create admin user
quickscale shell                 # Access container shell
quickscale manage test           # Run tests

# Shutdown
quickscale down                  # Stop services
```

**Note on Docker auto-start:**
- With `docker.start: true` and no `--no-docker` flag, apply follows the [Docker startup admission rules](docker_workflows.md#auto-start-behavior) before starting services and running container migrations.
- Existing-project `quickscale apply` with `docker.start: false` → QuickScale skips Docker startup but still runs local migrations after dependency refresh
- Fresh-project `quickscale apply` with `docker.start: false`, and any `quickscale apply --no-docker` run, leave startup as a manual step
- After `quickscale down`, services stay stopped until you run `quickscale up` or another qualifying `quickscale apply`

See [roadmap.md](./roadmap.md) for historical implementation context and follow-on enhancements.

### 4.2) Module Management Commands

> **Status**: ✅ Available — `quickscale update`, `quickscale push --module <name>`, `quickscale status`, and `quickscale remove <module>`
>
> These commands manage installed modules; they wrap the git-subtree mechanics, and running `git subtree` by hand is unsupported for module management.

```bash
# Check installed modules and project status
quickscale status

# Update installed modules
quickscale update

# Remove an installed module
quickscale remove blog

# Push improvements for a specific module back upstream
quickscale push --module blog
```

**Note**: Initial module embedding is handled by running `quickscale plan`, entering the generated directory, and then running `quickscale apply`. If an update is interrupted, rerun `quickscale update`; it resumes the journaled transaction. Manual `git subtree` commands are unsupported for module management.

See [decisions.md: CLI Command Matrix](./implementation_contract.md#cli-command-matrix) for the authoritative command list.

#### What `quickscale update` changes, and what stays yours

`quickscale update` pulls module code into `modules/<name>/` through `git subtree` and regenerates
the QuickScale-managed files. It never rewrites the rest of what generation copied into your
project. Before pulling, it compares each `modules/<name>/` tree with the split commit recorded in
`.quickscale/state.yml` (the `pyproject.toml` dependency rewrite the embed path applies is
allowed). If a file was added, changed, or removed, the update stops before any pull and lists the
changed paths; restore the recorded content by reverting the edit before a normal update, or pass
`--allow-local-changes` to proceed. A change you want to keep must be published upstream and
brought in by that allowed update, since upstreaming alone does not move the recorded baseline.
`quickscale status` reports the same drift. The check needs the recorded split commit in the
project's history; when it is
unavailable, status reports the check as unverifiable rather than clean and the update refuses the
module unless `--allow-local-changes` is passed. An update also refuses to replace an applied
migration file while the module's version label is unchanged, and on every pull once the project's
applied vintage is at or after the migration-freeze release: from that release on, the applied
migration files are the database's schema identity, so replacing one would leave it unidentified
and an update refuses to proceed while that identity cannot be established from the embedded
module. A refused update keeps the transaction recorded and the next `quickscale update` re-checks
the applied migration identity, so reconcile the module content before retrying; a migration file
the pull adds is applied forward on the next `migrate`.

Before the first pull, the update also resolves each module's immutable
`splits/<module>-module/<version>` tag for the running QuickScale version and requires the split
branch tip to carry the same tree. A missing tag or a branch that moved after sealing stops the
update before any module is touched, so a fixed version label cannot silently change content. After
the pulls, it refreshes `poetry.lock` once for the whole updated set.

An update journals the whole set before the first pull: `.quickscale/update-journal.yml` records
the pre-update commit, every module's target, the transaction's phase (`prepared`, `mutating`,
`finishing`, `committed`), the intended image of each tracking file and module tree before that
replacement publishes, and the state writer's exact published state bytes as its state intent
before the atomic rename; after it publishes, the output digest is recorded too. The update writes
`.quickscale/state.yml` once and commits the set once, then clears the journal only after that
commit, a no-op finalize or a resumed complete proof. If the process is killed mid-set, the next
`quickscale update` restores the transaction's tracking files to the recorded baseline, keeps any
module already at its target, pulls the rest, and finalizes the set; it never re-pulls an already
merged split commit. The resume refuses a commit, a `committed` record whose proof fails, a foreign
staging entry or an unrecorded change to a file it would restore, so later operator work is never
overwritten. Pre-publication stages live under `.quickscale/update-staging/<transaction id>/`; the
next update removes only its own recorded root and refuses another transaction's entry or
ambiguous bytes. A journal from an older QuickScale (versions 1 and 2) stays readable with no phase
or intended images, and an older QuickScale reader refuses a version 3 journal rather than guess.
When a resume refuses, reconcile the named paths and then remove the journal only after you have
verified the tree; no automatic restore touches ambiguous bytes. Clear a stale
`.quickscale/state.lock` first, as for any interrupted QuickScale command. While the journal exists, `quickscale apply`,
`quickscale deploy railway` and `quickscale remove` refuse and ask you to update first. `quickscale
apply` and `quickscale deploy railway` repeat that check under the project lock before any write or
remote dispatch, and deploy also refuses a pending apply recovery ledger there. A pending apply
recovery ledger similarly makes `quickscale update` refuse until `quickscale apply` resumes or clears
it. A pending removal record
(`.quickscale/remove-recovery/record.yml`) makes `quickscale apply`, `quickscale update` and
`quickscale deploy railway` refuse until the recorded removal finishes, rolls back or is reconciled;
`quickscale remove` refuses a pending update journal or apply recovery ledger, and another module's
record. The generated `.dockerignore` excludes the removal store; if an older project lacks the
`.quickscale/remove-recovery/` line, remove refuses before staging a preimage and names the line to add.

| Project part | Changed by `quickscale update`? | Notes |
| --- | --- | --- |
| `modules/<name>/` — module code, including its Django templates and static files | Yes | Local edits are unsupported; `quickscale update` refuses and lists them unless `--allow-local-changes` is passed. |
| Managed wiring and generated pages — `<package>/settings/modules.py`, `<package>/urls_modules.py`, `<package>/quickscale_managed/`, `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts`, `frontend/src/islands/quickscale/`, `.github/quickscale-ci-env`, and `quickscale-operations.md` | Yes | QuickScale-owned; never edit them. `quickscale status` reports a local edit as managed-file drift. |
| Marker-paired managed regions inside `Makefile`, `.github/workflows/ci.yml`, and `docker-compose.yml` | The region body only | The surrounding lines stay yours. `quickscale status` reports a missing marker pair or a modified region body as region drift. |
| `frontend/` — the build-time asset layer | Never, except the managed `frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts` and `frontend/src/islands/quickscale/` above | Copied once at generation. New theme features reach existing projects only by manual adoption or migration. |
| `templates/` — generated `base.html`, error pages, and any overrides of module templates | Never | Module pages extend your `base.html`, which loads the token source from Vite in DEBUG and the compiled stylesheet otherwise; shell changes in new releases arrive as manual adoption steps. An override hides every later change to the module template it replaces. |
| Other generated files (`settings/base.py`, `Dockerfile`, `start.sh`, `predeploy.sh`, `gunicorn.conf.py`, CI) | Never | Changes arrive as documented adoption steps; `quickscale status` reports contract-vintage gaps. |
| Project-owned apps (for example a `properties` app) | Never | Yours entirely. |

**Contract-vintage enforcement.** Before `quickscale update`, an existing-project `quickscale
apply`, or `quickscale deploy railway` can combine current code with generated files, QuickScale
compares the adopted contract steps recorded in `.quickscale/state.yml` with the current
generated-project declaration and each installed module's declared step id. An old or
unknown legacy project stops before mutation and names each outstanding generated-project step and
each incompatible module or command, with its minimum and manual adoption steps. Fresh projects
without state keep the normal generation flow. A step classified `managed` or `region` does not
stop `quickscale apply` or `quickscale update`: the command rewrites that managed file or
marker-paired region and records the step itself. A `package` step does not stop a command whose
project carries it: its change ships entirely inside `quickscale-core`, so the project's declared
lockstep pin is its proof. `quickscale apply` or `quickscale update` records it with no flag once
the pin's floor reaches the step's `package_minimum` release; an older or unreadable pin leaves it
outstanding and the refusal names the required `quickscale-core` version. An `informational` step
changes no generated-project runtime behavior and records with no flag, and a `manual` step records
with no flag when every applicable target of its declared content/hash check verifies. An
unsatisfied `package` step, or a manual check that still fails and that the command cannot write,
blocks a plain run and names the step and each failing file.

`quickscale apply` and `quickscale update` record the steps they can prove in the same run: the
verified manual steps, the informational steps, any package step the installed pin proves, and the
managed/region steps the command wrote. The plain run advances `project_contract` when every
declared project step is recorded. `quickscale deploy railway --confirm-contract-adoption` records
the verified manual steps, the informational steps, and any package step the pin proves; deploy
writes no managed file or region, so those steps stay outstanding for the next apply or update.

`--confirm-contract-adoption` lets a command proceed for that invocation while a manual check still
fails: it records only the steps whose check passes, leaves every failing step unrecorded, and names
each failing target. `--acknowledge-contract-vintage` also proceeds for that invocation, but it
asserts nothing about the ledger: the command still records only the steps its automatic path can
prove. Neither flag records a step the project does not carry. A check may name several targets,
and the step passes only while every target verifies. A check that declares `requires_modules` applies only
while every named module is installed and is re-verified even after its step is recorded; the
`sa486-tenant-isolation-lane-v3` step names `orgs`, so a project with orgs must carry the whole generated tenant-isolation
lane — `tests/conftest.py`, `tests/test_tenant_isolation.py`, the `Makefile`
`test-tenant-isolation` target, the `.github/workflows/ci.yml` tenant-isolation job, and the
production serving contract in `<package>/settings/production.py` — before it is recorded and on
every later contract check. The `sa320c-project-blocks` step names `orgs` too and requires the generated CI job.
A manual step that names an embedded module's own source is verified after `quickscale update`
pulls the module, so the update can install the implementation and records the step only once
the new source is in place. `quickscale status` lists any recorded step whose declared targets no
longer verify under `Recorded steps failing their content check`, so a target edited after
adoption stays visible. A step that changes a project-owned file (CI,
tests, docs, or a lockfile) can never be classified `package`: the pin proves a version, not those
files, so it is `informational` when it changes no runtime behavior or `manual` with a check when
it does.

Neither flag rewrites the
user-owned generated files an adoption step names, but for `quickscale update` and `quickscale
apply` the automatic and confirming paths regenerate the QuickScale-managed files (`<package>/settings/modules.py`,
`<package>/urls_modules.py`, `<package>/quickscale_managed/`,
`frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`,
`frontend/src/quickscaleIslands.ts`, the generated `frontend/src/islands/quickscale/` Vite shims,
`.github/quickscale-ci-env`, and `quickscale-operations.md`)
from the installed modules — which is how an adoption step whose
deliverable is managed wiring, such as the generated settings schema, completes. Such a step therefore
runs in this order: make and commit the manual edit (`quickscale update` refuses a dirty tree),
then run the command; `quickscale update` updates the embedded modules,
regenerates the wiring, and records the adoption; a no-delta `quickscale apply` also
regenerates the wiring when a managed, region, informational, or verified manual step is pending,
or a present managed region's body drifted, with no flag.

For older projects adopting the shared-design step alongside the templates-first transition
(prepared v0.90.0 candidate, 2026-11-11), follow `sa390-spa-retirement` for the retired SPA
and adopt all of the following
project-owned generated-file changes before recording adoption or using
`--acknowledge-contract-vintage`:

1. Compare and adopt the current `templates/base.html` and generated
   `templates/social/*.html` files. The retired SPA's `templates/index.html` is not part of this
   templates-first path; follow the SPA-retirement step for legacy project-owned content. These templates select the live DEBUG Vite token source or the
   production `frontend/assets/index.css` build without letting a child host override the shell's
   choice; `base.html` also restores the persisted theme before paint.
2. Compare and adopt the current `frontend/vite.config.ts` static proxy and exact-Host rules. Vite
   must serve `/static/frontend/` itself while forwarding other Django-owned `/static` paths to
   Django. It derives `http://localhost:<QS_FRONTEND_HOST_PORT>` when the full origin is
   blank, rejects a missing Host, and rejects every differing HTTP/WebSocket Host, including Vite's
   normal localhost and IP exceptions.
3. Compare and adopt the current `<package>/settings/local.py` definitions of
   `QS_FRONTEND_HOST_PORT` and `QS_FRONTEND_ORIGIN`. Django uses the full
    browser-visible Vite origin when it renders the DEBUG stylesheet URL for both theme and module
   pages, and rejects a non-canonical value instead of rendering a broken URL.
4. Compare and adopt the current `docker-compose.yml` frontend workflow. It runs `pnpm build`
   before `pnpm dev`, publishes `${QS_FRONTEND_HOST_PORT:-5173}:5173`, passes the port and
   optional full origin to Vite and Django, probes Vite with the effective origin's Host, and waits
   for the Vite-served stylesheet before the backend starts.
5. With DEBUG enabled, run `pnpm dev` in `frontend/`. For non-DEBUG deployments, run `pnpm build`
   so `static/frontend/assets/index.css` exists.

For the Tailwind 4 design-layer steps declared in the project-level contract, adopt all of the
following project-owned changes before recording adoption or using
`--acknowledge-contract-vintage`:

1. Keep `frontend/design/tokens.css` as the one design source: it carries the Tailwind 4 entry
   (`@import "tailwindcss";`), the `@theme inline` mapping, and the `oklch()` `:root`/`.dark`
   custom properties. Add `fonts/` for project webfonts and `brand/` for brand assets when you
   need them.
2. Reduce `frontend/src/index.css` to imports of `../design/tokens.css`,
   `./quickscaleSources.css`, and `./quickscaleUi.css`, then add `@tailwindcss/vite` to the dev dependencies and to
   `frontend/vite.config.ts`'s `plugins`, and remove the old `tailwind.config.js` and
   `postcss.config.js`; Tailwind 4 reads neither.
3. Adopt the current `Dockerfile` frontend-builder stage: install with the working directory at
   `frontend/` so Corepack reads the pinned `packageManager`, then copy the whole project context
   to `/app` before `pnpm run build`, so Tailwind's managed `@source` paths for `templates/` and
   each embedded `modules/<name>/` exist in the production image build. `quickscale update` never
   rewrites the Dockerfile.
4. Preserve relative references while moving the design. A `url()` or `@import` target that was
   relative to `frontend/src/` resolves one directory off after the move, so rebase it to the
   equivalent `../src/...` path (or move the referenced file into `frontend/design/`). The
   maintainer migration blocks and names any reference it cannot preserve instead of silently
   dropping a design resource.
5. Keep future color, radius, font, and brand changes in `frontend/design/`: nothing overwrites
   that folder on an upgrade or `quickscale apply` run, so it is the one design source for the
    Django-rendered shell and declared islands.
6. Do not edit `frontend/src/quickscaleSources.css` or `frontend/src/quickscaleUi.css` by hand.
   `quickscale apply` and `quickscale update` regenerate them from the embedded module set and
   the installed QuickScale version. The kit classes are compiled into the theme entry, and the
   generated `templates/base.html` renders its header, main region, flash messages and footer
   through the `qs_ui` partials; an existing project adopts that shell and the kit
   `FORM_RENDERER` through the `sa376b-kit-base-shell-form-renderer` contract step.

Both stylesheet paths originate from the project-owned `frontend/design/tokens.css`: change colors and
radii there once, then keep Vite running for local development or rebuild for deployment. Module
styles consume those variables; Tailwind scans project and embedded-module templates through the
generated `@source` list, so a utility written there is emitted. The default
browser-facing Vite port remains 5173; set `QS_FRONTEND_HOST_PORT` to a canonical decimal
from 1 through 65535 when Docker must publish a different host port. With a blank
`QS_FRONTEND_ORIGIN`, both servers derive
`http://localhost:<QS_FRONTEND_HOST_PORT>` and accept only that exact Host. Set the full
origin when the browser reaches Vite through another hostname or an HTTPS development tunnel. Use
a canonical HTTP(S) origin with no path, query, fragment, or user information.

**Keeping the frontend separate from updates.** It already is: `frontend/` is your code and no
QuickScale command rewrites it, except the managed `frontend/src/quickscaleSources.css`,
`frontend/src/quickscaleUi.css`, `frontend/src/quickscaleIslands.ts` and
`frontend/src/islands/quickscale/` that apply, update, and remove regenerate. What can still
change under it is the backend it calls — module services and the optional JSON APIs. Keep the frontend in the same
repository and deploy: the Dockerfile builds it into `static/frontend/` and Django serves it on the
same domain, so session cookies and CSRF work without configuration. Moving it to a separate
repository or host adds CORS, cookie-domain, and `CSRF_TRUSTED_ORIGINS` configuration and a second
deploy to coordinate, and it does not remove the dependency on module APIs.

**Customizing a module template.** Prefer module settings and documented extension surfaces first
(see [module-extension.md](./module-extension.md)). When you do need a template override, copy the
module template into the project's `templates/` directory at the same relative path — for example,
`modules/auth/.../templates/account/login.html` becomes `templates/account/login.html`. Django
searches `templates/` before module templates, so your copy wins. The cost is drift: your copy no
longer receives the module's fixes to that template, including security and accessibility fixes,
and nothing warns you. Override as few templates as possible, keep a list of them, and do not
override a template only to restyle it. Module pages extend your `base.html`, so change shared
colors and radii in `frontend/design/tokens.css`, change shell structure in `base.html`, run `pnpm dev`
for DEBUG development or rebuild for deployment, and leave each page's own styling to the module
so updates keep delivering it.

When you override a module *page* template, copy its block structure exactly. A module page fills a
module-named block — `auth_content`, `billing_content`, `blog_content`, `listings_content`,
`crm_content`, `orgs_content`, `analytics_content`, or `forms_content` — not `content`, which the
module's own base template occupies. An override left on `{% block content %}` parses without error
and renders nothing.

**After every update:**

1. Run the project's test suite, including frontend tests.
2. Exercise the Django and module pages and any project-owned clients that call module APIs.
3. For each overridden template, compare your copy with the updated module version
   (`git diff <commit-before-update> -- modules/<name>/templates/` shows what changed) and port
   relevant changes.
4. Check `quickscale status` for contract-vintage warnings and follow any adoption steps it names.

### 4.3) Plan/Apply Commands

> **Status**: ✅ Available
>
> These commands provide a Terraform-style declarative workflow for project generation, replacing the imperative `init` command.

**The `plan` command** creates a `quickscale.yml` configuration file through an interactive wizard:

```bash
# Create configuration interactively
quickscale plan myapp

# Take the wizard defaults without prompting
quickscale plan myapp --yes

# Save to custom location
quickscale plan myapp --output ./configs/myapp.yml

# Overwrite existing config: rerun the wizard and answer the "Overwrite?" prompt
quickscale plan myapp
```

`quickscale plan` asks before replacing an existing `quickscale.yml`. `--yes` takes each
prompt's declared default, and the overwrite prompt's default is No, so an unattended run
cancels instead of overwriting the file.

The wizard guides you through:
1. **Theme selection**: The sole theme is `showcase_react` (the former `showcase_html` option has been removed). Fresh `showcase_react` generations scaffold Django-owned public `/social` and `/social/embeds` pages.
2. **Module selection**: Select optional modules to include. In the current implementation line, implemented first-party modules include analytics, auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social, and storage. Billing participates in `quickscale plan`, `quickscale.yml`, and `quickscale apply`, and supplies Django-owned `/billing/pricing/` (public) and `/billing/dashboard/` (active organization owner only) pages. Fresh starter navigation does not link them: add desired links to your project-owned navigation. `quickscale apply` requires `auth` whenever billing is selected.
3. **Docker configuration**: Configure Docker build/start options and optional first-start superuser creation

**Generated `quickscale.yml` example**:
```yaml
version: "1"
project:
  slug: myapp
  package: myapp
  theme: showcase_react
modules:
  blog: {}
  listings: {}
docker:
  build: true
  start: true
  create_superuser: false
```

`version` is the plan/apply schema version string, not the CLI release number.
Use `"1"` in `quickscale.yml`.

For `auth`, `quickscale.yml` accepts only the canonical desired-config keys
`registration_enabled`, `email_verification`, `authentication_method`, and
optional `session_cookie_age`. Legacy keys such as `allow_registration` and
`social_providers` are rejected during desired-config validation.

For `notifications`, local development keeps the default placeholder sender
`noreply@example.com` on the console email backend. If you set
`modules.notifications.resend_domain`, also set a real sender email plus the
API-key env-var reference before re-running `quickscale apply`; otherwise apply
stops instead of leaving a live-delivery target on the console backend.

In the current release line, `backups` is the admin/ops-first safety option in that set: private local artifacts are the default, optional private remote offload is supported, and generated local Docker and Railway PostgreSQL projects use PostgreSQL 18 custom dumps as the real backup/restore path. JSON artifacts are export-only rather than restore inputs, admin download and validate stay local-file-only in v1, and the BackupPolicy admin page exposes a guarded restore action only for row-backed local artifacts already present on disk when the process is not the serving web worker. Exact filename confirmation and the existing environment gate remain required, admin restore never materializes remote-only artifacts, and CLI restore keeps its existing syntax. Capture refuses while the database has an unapplied migration, so the recorded identity always describes the dump; run `quickscale manage migrate` locally or `./predeploy.sh` on a deployment, then capture again. Restore compatibility uses the recorded migration content identity, not a version label: every capture records the hashes of each installed module's applied migration files, a recorded artifact whose migration file is missing or has changed content — or that records no identity — is refused before `pg_restore` runs, and a backup that is behind the installed modules restores and migrates forward through the DR snapshot route because the direct restore surfaces do not run migrations; that forward migration runs in a fresh privileged command bound to the restored target, and the post-restore system check still runs under the restricted serving role. Before an in-place forward restore, the engine also compares the target's schema objects with the archive's definitions: a target table, view, sequence or enum/domain type the archive does not define — ignoring the tables every capture excludes — refuses the restore before `pg_restore` because it would survive the restore and make the migration that recreates it fail, so back up and remove those target-only objects and their migration-recorder rows after review, then retry — the forward migration recreates them; a target whose objects are all in the archive keeps working. Backup and restore connect under the selected privileged connection's TLS settings — `sslmode`, `sslrootcert`, `sslcert`, `sslkey`, and `connect_timeout` reach `pg_dump` and `pg_restore` as libpq environment variables — so a deployment that requires verified TLS fails its backup instead of silently completing it in plaintext. That connection is `QS_BACKUPS_DB_URL` when a dedicated backup role is configured, otherwise the superuser `DATABASE_URL`; TLS parameters must be carried on that URL rather than only on `QS_RUNTIME_DB_URL`. On a CLI-managed Railway service the selected URL must be re-checked after `quickscale deploy railway`, which rewrites it without query parameters. A capture or restore refuses when the backup URL names a different database than the running project, or reaches the same name through a different host or port; set `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` only when that host and port are documented proxy aliases of the same database, because the database name must still match, and the post-restore migration reuses the restore's guarded connection. A malformed backup URL reports only the variable name and the parse-error class and reason, never the URL or its credentials. The organization purge, a database restore and media sync take one PostgreSQL session advisory lock on the target database over the direct backup connection — `QS_BACKUPS_DB_URL` when set, otherwise `DATABASE_URL` — so those operations never overlap across hosts and two host spellings of one database contend for the same lock; that connection must be a direct session, not a transaction-mode pooler. A routed media sync uses the target service's `QS_BACKUPS_DB_URL`, `DATABASE_PUBLIC_URL` or `DATABASE_URL` for that lock when the target runtime supplies one, so the destination database excludes the copy; a target database that is reachable only on a private network refuses the sync rather than locking the source database. A lease file from an earlier release still blocks during the transition, and a refused operation reports that another lifecycle operation is running and asks the operator to wait.

If you enable `backups` in a generated PostgreSQL project, a local or otherwise non-serving instance can restore a row-backed local artifact from the BackupPolicy admin page under those same confirmation and environment guards; a deployed serving instance refuses admin create/restore dispatch, so use the CLI from a separate one-off operator job when you need a stored artifact id restore:

```bash
poetry run python manage.py quickscale_backups_create
poetry run python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump --dry-run

export QS_BACKUPS_ALLOW_RESTORE=true
poetry run python manage.py quickscale_backups_restore 12 --confirm BACKUP_FILENAME.dump
```

The generated `start.sh` declares the web process as the serving service
(`QS_SERVING_PROCESS=1`), so backup capture and the admin create/restore dispatch refuse to
resolve a maintenance credential there; that path never reads an inherited `DATABASE_URL` or a
project `.env`. Run the CLI commands from a separate one-off operator job; the management
commands and the DR adapter bridge label that job with `QS_MAINTENANCE_JOB`, but the serving
declaration always wins.

JSON artifacts remain export-only, not restore inputs. Existing generated projects must manually adopt later Docker/CI/E2E PostgreSQL 18 tooling updates because `quickscale apply` does not rewrite those user-owned files.

An M5 restore runs under confirmed exclusive maintenance with a named and validated rollback point, drained serving writers, suspended retention and a retry only after the earlier writer is proved stopped. The end-to-end operator procedure, including the resume criteria and the disposable-target rehearsal, is the [M5 exclusive-maintenance restore runbook](../deployment/railway-operations.md#m5-exclusive-maintenance-restore-runbook).

### 4.4) Disaster Recovery and Environment Promotion Commands

> **Status**: ✅ Available
>
> QuickScale uses one `quickscale dr` command group for two related but separate operator jobs:
> - **Environment promotion** moves a validated source environment forward, such as local → Railway develop or Railway develop → Railway production.
> - **Disaster recovery / rehearsal** restores a stored snapshot into a recovery target, such as Railway production → Railway develop.
>
> In both cases, QuickScale keeps `database`, `media`, and `env_vars` as separate operational surfaces instead of one opaque full-environment action.

QuickScale exposes one top-level DR group:

```bash
quickscale dr --help
```

Supported route labels are fixed:

```text
local-to-railway-develop
railway-develop-to-railway-production
railway-production-to-railway-develop
```

For Railway-backed routes, pass explicit service names instead of relying on guessed naming:

```bash
# Capture a local source snapshot for later promotion into Railway develop
quickscale dr capture \
  --route local-to-railway-develop

# Capture from a Railway source service
quickscale dr capture \
  --route railway-develop-to-railway-production \
  --source-service myapp-develop

# Resume an interrupted capture on the same stored snapshot
quickscale dr capture \
  --route railway-develop-to-railway-production \
  --source-service myapp-develop \
  --resume <snapshot_id>
```

A resume continues a snapshot whose authoritative dump artifact was already recorded; a dump left by an interrupted pre-artifact capture is refused, so start a new capture.

Build and persist a dry-run plan for a stored snapshot:

```bash
quickscale dr plan \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production
```

`quickscale dr plan` evaluates three separate operational surfaces:

- `env_vars`: only a conservative allowlist of portable variables is eligible for automatic sync
- `database`: validates the stored authoritative dump against the target environment through the guarded restore dry run (the DR adapter invokes it directly; the standalone `quickscale_backups_restore` command also requires `--confirm`)
- `media`: validates source-side media sync using the stored media manifest and target runtime overrides

Provider-owned, secret, storage, host, and other environment-specific variables are surfaced as manual actions instead of being copied automatically.

Execute one or more surfaces explicitly:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --database \
  --media \
  --env-vars \
  --rollback-pin-hours 24 \
  --rollback-pin-reason "pre-production cutover"
```

Resume the latest partial execute record for the same route and snapshot:

```bash
quickscale dr execute \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop \
  --target-service myapp-production \
  --resume
```

Execution rules to remember:

- Choose at least one surface: `--database`, `--media`, or `--env-vars`, unless you use `--resume`, which retries only the surfaces from the latest execute record that still need follow-up
- Routes that involve Railway production require both `--rollback-pin-hours` and `--rollback-pin-reason` before first execution
- `snapshot_id` is the public stored-snapshot locator for DR workflows
- Database restore and media sync remain separate operational surfaces
- Media sync is source-side rather than a second restore path
- `quickscale dr execute --resume` uses stored verification records to skip completed work and retry only incomplete, failed, partial, or manual-required surfaces
- A selected surface that ends `failed` or `partial` makes `quickscale dr execute` report failure after it stores and prints the same human or JSON report; a completed surface and an intentional skip (not selected, or already completed during `--resume`) keep their success status, and a `manual_required` surface stays a reported follow-up rather than a command failure; if the verification report cannot be recorded, the command reports failure without printing the aggregated report, and the [CLI command contract](implementation_contract.md#cli-command-matrix) owns this exit behavior
- Railway-target `--media` requires the `storage` module backed by external object storage; Railway container disk is not a durable media target
- Raw secret values are never persisted into snapshot sidecars

Review the latest stored plan and execute records for one route:

```bash
quickscale dr report \
  --route railway-develop-to-railway-production \
  --snapshot-id <snapshot_id> \
  --source-service myapp-develop
```

Use `--json` on `capture`, `plan`, `execute`, and `report` when you need structured output for automation.

**The `apply` command** executes a configuration file to generate the project:

```bash
# Apply configuration (looks for quickscale.yml in current directory)
quickscale apply

# Apply specific configuration file
quickscale apply myconfig.yml

# Skip Docker operations
quickscale apply --no-docker

# Skip module embedding
quickscale apply --no-modules

# Replace a non-empty project directory after staging the new generation
quickscale apply --force

# Continue an existing project after manually adopting every named contract step
quickscale apply --acknowledge-contract-vintage

# Proceed past an unfinished manual check, recording only the verified steps
quickscale apply --confirm-contract-adoption

# Run without prompts, accepting each prompt's declared default
quickscale apply --yes
```

`--no-modules` skips embedding without claiming the skipped modules are installed: managed
wiring is regenerated from the modules recorded in `.quickscale/state.yml`, and a module listed
only in `quickscale.yml` stays pending in `quickscale status` until a later apply embeds it.

`plan`, `apply`, `update`, and `remove` accept `--yes` (alias
`--non-interactive`). A prompt's declared default is used, so a new prompt with
a default cannot change an unattended run. `remove`'s deletion confirmation
declares "no", so unattended removal still requires `--force`. The CLI exits `0`
on success, `1` when a prompt is cancelled or the command fails, and `2` on a
usage error. The cancellation status covers terminal prompts in every command,
including `quickscale push` and `quickscale deploy railway`; declining an
optional choice that lets the command continue is not a cancellation.

**Apply execution order**:
1. Validate configuration file
2. Generate project from theme
3. Initialize git repository
4. Create initial commit
5. Auto-commit pending `quickscale.yml` / `.quickscale/` changes in existing projects so git subtree embed runs from a clean tree
6. Embed selected modules (via git subtree)
7. Refresh the Poetry lockfile and install dependencies
8. If this is an existing project and Docker will not serve it (`docker.start: false` or `--no-docker`), run local migrations and the cache-table bootstrap under the one-shot privileged command mode after the dependency refresh (these commands use `DATABASE_URL`; ordinary serving keeps `QS_RUNTIME_DB_URL`)
9. If Docker auto-start is enabled, follow the [Docker startup admission rules](docker_workflows.md#auto-start-behavior) before starting services and running container migrations
10. Otherwise leave startup as a manual next step; a fresh project without Docker auto-start, and `--no-docker` on a fresh project, also keep migrations as operator-managed steps (use the privileged prefix shown above)

For existing projects, that pre-embed auto-commit is limited to QuickScale-managed config/state files. User-owned code changes are not swept into the commit.

**Installed module version tracking**:
- After embedding, QuickScale reads each installed module version from the embedded `modules/<name>/module.yml` file.
- `.quickscale/state.yml` records that canonical manifest version, and `.quickscale/config.yml` mirrors the same normalized value for legacy update/push compatibility.
- If a packaged module also exposes a package version string, treat `module.yml` as authoritative and expect the package metadata to match it.

**Typical Plan/Apply Workflow**:
```bash
# Step 1: Create configuration
quickscale plan myapp
# → Interactive wizard runs
# → Creates myapp/ directory with quickscale.yml inside

# Step 2: Enter project directory
cd myapp

# Step 3: Review configuration (optional)
cat quickscale.yml

# Step 4: Apply configuration
quickscale apply

# Step 5: Start development
quickscale ps                    # If Docker auto-start was enabled
quickscale manage createsuperuser

# If Docker auto-start was disabled on a fresh project, or you used --no-docker
# on a fresh project:
quickscale up
quickscale manage migrate
# or: QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" poetry run python manage.py migrate

# Existing-project apply with docker.start: false or --no-docker already ran
# the privileged local schema bootstrap (migrations and cache table) against
# DATABASE_URL; the server keeps QS_RUNTIME_DB_URL.
# use quickscale up only if you want Docker services running afterward.
```

**Benefits over `init`**:
- ✅ Declarative: Configuration is version-controllable
- ✅ Reproducible: Same config produces same project
- ✅ Reviewable: Preview before execution
- ✅ Modular: Includes module embedding in one step

### 4.5) Module Reconfiguration Lifecycle (Remove → Re-add)

Use this workflow when you need to change immutable module options or fully refresh a module embed.

**Step-by-step runbook**:

```bash
# 1) Remove module from current project
quickscale remove <module>

# 2) Re-add module through plan wizard (can update options)
quickscale plan --add <module>

# 3) Re-apply desired state (re-embeds module and reconciles state/wiring)
quickscale apply
```

**Do you need `quickscale apply` after remove?**
- **Yes** when you re-add a module or want QuickScale to reconcile desired/applied state and managed wiring.
- **Recommended** even after remove-only operations to ensure no config drift remains.

**Do you need `quickscale down` / `quickscale up`?**
- Existing-project `quickscale apply` follows the [Docker startup admission rules](docker_workflows.md#auto-start-behavior). With `docker.start: false` or `--no-docker`, it runs the privileged local schema bootstrap (migrations and cache table) instead.
- Use `quickscale down` + `quickscale up` only if:
  - you already stopped services,
  - you changed Docker/runtime settings and want a clean restart,
  - or you need to verify startup from a clean container state.

**Database note**:
- `quickscale remove <module>` accepts only a bare module slug whose directory resolves inside `modules/`; `.`, `..`, path separators, and symlinks escaping that directory are rejected before any state read or deletion.
- `quickscale remove` removes the module code, state references and regenerated managed wiring (the settings and URL registries no longer load the module), but it never runs database migrations or drops module tables. The module's tables, their rows and its migration records remain, and removal deletes the module's migration files with its code, so, if the module has Django migrations, run its reverse migrations before removing it when you need the data gone: `QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate quickscale_<module> zero`. Inspect the full plan first by appending `--plan` to that command: Django also reverses migrations in other apps that depend on the module, so confirm the target database and every affected app, and take a backup before executing. Re-adding the module later reuses the retained tables and data.
- `--keep-data` only hides the retained-data warning and next-step reminder; it does not change what removal does.
- It also removes the module's managed `pyproject.toml` path dependency and refreshes `poetry.lock` in an isolated copy. Before its first write, removal stages verified preimages under `.quickscale/remove-recovery/` and records its phase; an ordinary failure or Ctrl-C restores every preimage (Ctrl-C exits 130), and a later `quickscale remove <module>` continues a safe interrupted removal or refuses for manual reconciliation when a path holds unrecorded bytes. A pending removal record blocks `apply`, `update`, `deploy` and another module's removal. Add `.quickscale/remove-recovery/` to the project's `.dockerignore` if it is missing; removal refuses to stage preimages without it. A same-named user replacement that points somewhere else is left untouched.

**Quick decision guide**:
- Change mutable options only → `quickscale plan --reconfigure` + `quickscale apply`
- Change immutable options → `quickscale remove <module>` + `quickscale plan --add <module>` + `quickscale apply`
- Update embedded module code from upstream split branch → `quickscale update`

### Docker deployment

Generated projects include Docker support for both development and production. After generating a project:

```bash
# Development with Docker Compose v2
cd myapp
# The generator wrote .env with your host UID/GID. A fresh clone has none,
# so create it from .env.example and set DOCKER_UID/DOCKER_GID to your host IDs.
docker compose up --build
docker compose exec -e QS_PRIVILEGED_COMMAND=migrate -e QS_RUNTIME_DB_URL= backend python manage.py migrate

# Production Docker build
docker build -t myapp:latest .
docker run -p 8000:8000 \
  -e SECRET_KEY=your-secret \
  -e ALLOWED_HOSTS=yourdomain.com \
  -e DATABASE_URL=postgresql://user:pass@host:5432/db \
  -e QS_RUNTIME_DB_URL=postgresql://runtime_user:pass@host:5432/db \
  myapp:latest
```

`QS_RUNTIME_DB_URL` is required for runtime serving, and the app fails closed when it is unset;
`DATABASE_URL` remains the privileged connection for migrations and one-shot commands. Before the
serving container starts, provision the restricted `NOSUPERUSER`/`NOBYPASSRLS` role named in
`QS_RUNTIME_DB_URL` and run `./predeploy.sh` against the target database, because the serving
container never applies migrations. Configure the storage module for uploads, or set
`QS_ALLOW_LOCAL_MEDIA=1` for a development or test deployment that accepts container-local media
loss.

The `Dockerfile` uses multi-stage builds (builder + runtime) for production efficiency. The generated project keeps the `docker-compose.yml` file name, and that file includes PostgreSQL for local development.

## Commands quick reference

**CLI Commands (Current)**:
- CLI help: `quickscale --help` (the full command tree, with every option and argument)
- Create config: `quickscale plan <project-slug>`; use `--yes` to take the wizard defaults without prompting
- Apply config: `quickscale apply [config.yml]`; use `--yes` for unattended runs

**CLI Commands (Development)**:
- Start services: `quickscale up`
- Stop services: `quickscale down`
- View logs: `quickscale logs [service]`
- Service status: `quickscale ps`
- Container shell: `quickscale shell`
- Django commands: `quickscale manage <cmd>`; `quickscale manage --help` lists them by app
- Logs: `quickscale logs [service]`, where `service` is declared in `docker-compose.yml`

**CLI Commands (Modules)**:
- Update installed modules: `quickscale update`; `--yes` accepts the continue prompt's declared default
- Push module changes: `quickscale push --module <name>`
- Remove module: `quickscale remove <module>`; `--force` skips the removal confirmation and `--keep-data` hides the retained-data reminder (removal never drops tables)
- Project status: `quickscale status`

**CLI Commands (Disaster Recovery & Promotion)**:
- Capture a route source snapshot: `quickscale dr capture --route <label> [--resume <snapshot_id>]`
- Build a DR plan: `quickscale dr plan --route <label> --snapshot-id <snapshot_id>`
- Execute selected or retryable DR surfaces: `quickscale dr execute --route <label> --snapshot-id <snapshot_id> [--database] [--media] [--env-vars] [--resume]`
- Review stored route reports: `quickscale dr report --route <label> --snapshot-id <snapshot_id>`

## Git subtree

`quickscale plan`/`apply`, `quickscale update` and `quickscale push --module <name>` wrap the git-subtree mechanics; running `git subtree` by hand is unsupported for module management. Distribution model: [decisions.md § Module & Theme Architecture](decisions.md#module-theme-architecture).

## Where to find more information

- Technical decisions and authoritative feature scope: [decisions.md](./decisions.md)
- Scaffolding and generated project structure: [generated_project_structure.md](./generated_project_structure.md)
- Roadmap and release milestones: [roadmap.md](./roadmap.md)
- Generator templates (look under `quickscale_core/src/quickscale_core/generator/templates/`)
- Top-level README for newcomer guidance: [README.md](../../README.md)
