# Beta Site Migration Playbook

> **Superseded as a guide.** Every migration follows the generic
> [project migration procedure](../technical/project_migration_procedure.md). This file keeps
> the v0.90 migration records until they move to `docs/planning/migrations/`; its guide sections
> are retired then.

A guide for keeping `bap-web` current with new QuickScale releases.

Trigger prompt for the maintainer command or report-assisted recovery:
> "I have a new quickscale project at `/tmp/xxxx`, incorporate the current web at `$HOME/current-web` — follow `docs/planning/beta-site-migration.md`"

## Maintainer automation surface

This playbook documents the beta-site-only maintainer workflow for `bap-web`.

```bash
make website-migrate-fresh DONOR=/abs/path/to/existing-beta-site RECIPIENT=/abs/path/to/fresh-scaffold
make website-migrate-iterate DONOR=/abs/path/to/existing-beta-site RECIPIENT=/abs/path/to/throwaway-recipient
```

Rules for the current maintainer tool:
- `make website-migrate-fresh` runs deterministic file mutation on the throwaway recipient and executes the local verification stack by default; add `DRY_RUN=1` to emit the plan/report without mutating files
- before any mutation every donor file is classified — generated-untouched, generated-customized, project-owned, module-edited, or build artifact — and a donor file that matches no class blocks the run and is named in the report
- project-owned Django apps beside `manage.py` are detected, copied without their donor migrations, registered in the recipient's user-owned `settings/base.py`, URL-mounted through the recipient's user-owned `urls.py`, and their model state is regenerated against the current released models before `migrate` runs; a donor migration operation the autodetector cannot reproduce (for example a FORCE-RLS `RunSQL` or a data `RunPython`) is carried into an appended migration after the regenerated initial state, and an operation that cannot be carried safely (unresolved reference, dynamic `operations` declaration, or another app's migration in its dependencies) blocks the run and is named instead of being dropped silently; donor-added frontend dependencies are merged into the recipient's `frontend/package.json`, keeping the recipient's version and reporting every conflict
- a recognized pre-facade donor `settings/production.py` is not refused and not copied raw: the tool rewrites its inline database/command-selection block onto `quickscale_core.runtime.settings.resolve_runtime_database_url`, replaces the literal media read in the production media guard with `allow_local_media(config)`, and adds a project-level decouple priming read, reusing the donor's canonical read names; it carries every other donor setting unchanged, naming the rewritten line span and each carried setting in the report; unrecognized shapes and extra direct `DATABASE_URL` reads are still refused before mutation
- `make website-migrate-iterate` runs one migration iteration: it reads slug, package, theme, and modules from the donor's `quickscale.yml`, regenerates the throwaway recipient through a staging directory and `quickscale apply --split-refs-from-branches`, then runs the fresh-first workflow against it; `DRY_RUN=1` plans the regeneration only
- implemented in `quickscale_devtools.website_migration`; `scripts/website_migrate.py` is only the thin maintainer wrapper, not a QuickScale module or public `quickscale` CLI command
- reports which project's `settings/production.py`, `start.sh`, `predeploy.sh`, and `Dockerfile` form the effective runtime, rejects unresolved command settings or launcher/package skew before mutation, and keeps fresh-first `.quickscale/state.yml` identity metadata aligned with the reconciled scaffold
- a run that completes its verification stack writes `MIGRATION_PROMPT.md` into the recipient — the prompt's format version, what was migrated, every remaining manual action with its paths and governing rule, the hard constraints, and the done criteria — for a coding assistant to complete the remainder; dry runs and runs blocked before or during execution write no prompt
- the completed prompt names every unresolved gap the run recorded, in the remaining-work form the prompt-driven port reads: the recorded pre-port surfaces and the donor's module divergences — stale copies the current module content supersedes, and real local edits to upstream or re-express — each with its paths and governing rule; the [gap ledger](#gap-ledger) row vocabulary stays maintainer-side
- the tool starts the recipient's database service from a clean state under a unique run-owned Compose project with a reserved loopback publication before the database-backed verification command and stops that project from its resolved model after the verification stack even when a command fails, removing only volumes whose Compose labels prove the run created them plus image-declared volumes the run-owned database container mounted outside that model, and keeping its run marker plus a reported cleanup action when a run-owned network, named volume or image-declared volume remains; the migration runs in the recipient's own Poetry environment as the sanctioned privileged command because the generated production image compiles the pre-port frontend sources in its build, and the database service is the project's own Compose definition; host-run `poetry run pytest` reads the recipient `.env`, needs the operator's PostgreSQL 18 service, and runs with the generated `make test-backend` allowance (`QS_ALLOW_BYPASSRLS=1`)
- **The verification run owns the database startup shape.** It replaces the recipient's database port publications with one reserved loopback binding, verifies that binding in the database URL it passes to the migration, keeps only the generated init-script file mount on the `db` service, and refuses a persistent database bind mount or a declared anonymous database volume before starting the database, so the run cannot write into or collide with another checkout's database; a volume the database image declares itself is removed from the run-owned container's mount evidence after the stack stops; when that mount evidence cannot be read, the run deliberately leaves the run-owned project and its database container plus the marker in place and points the operator to the report's recovery action. The port override uses Compose's `!override` tag, so this path requires Docker Compose 2.24.4 or later; check `docker compose version` before a real migration.
- the verification environment inherits the project's own declarations — the non-live credential placeholders (the managed `.github/quickscale-ci-env` file the current workflow loads, or an older project's CI test job) and the `.env.example` restricted runtime-role URL — with the operator's environment winning; a copied donor Django file keeps its own symbols and receives every generated top-level symbol it lacks plus the imports those symbols need; donor package-root modules the recipient lacks are copied in and never overwrite a module the recipient owns
- the verification contract records pre-port manual-port surfaces instead of blocking: a non-zero exit from `pnpm build`, `poetry run pytest`, or `pnpm test` is recorded as a failed result plus a remaining manual action carrying the command and its captured output, and the stack continues; `poetry lock`, `poetry install`, `pnpm install`, `makemigrations`, and `poetry run python manage.py migrate` stay blocking, and a timeout or launch failure blocks regardless; `pnpm install` purges a stale `node_modules` tree non-interactively because the verification stack has no TTY, and a completed run writes the handoff prompt naming each recorded surface
- `DONOR` and `RECIPIENT` are the only required operator inputs and must be provided explicitly on every run
- prefer deterministic Python transforms over bash-heavy pipelines
- if a step cannot be resolved safely, stop and emit a partial report with `completed_steps`, `skipped_steps`, `changed_files`, and `pending_manual_actions` for a maintainer or AI coding assistant to continue
- the tool owns the fresh-first phases end to end; the remaining operator actions are local smoke testing and the repository/release handoff

## Supported source versions

The migration path supports donors generated by the running release and the two preceding minor
releases — `>=0.88.0,<0.91.0` at 0.90.0. The declaration lives in
`quickscale_devtools/src/quickscale_devtools/website_migration/source_versions.py`, and
`make check-website-migration-smoke` generates a donor at every declared release and runs a
fresh-first execution against a current recipient: older releases from their release tags, the
running release from the checked-out generator. A donor whose design source predates Tailwind 4
is generated and then refused before mutation with the design-layer adoption step; adopt that
step in the donor before migrating. Projects older than the window use the prompt-driven port.
The recorded `bap-web` revision is inside the window at 0.89.0 but has not passed preflight: its
Tailwind 3 design must adopt the design-layer step, and its four retired runtime environment names
and package-owned settings reads must adopt the environment-rename steps, before the tool will
mutate it; `experto-ai-web` predates the window and uses the prompt-driven port. Each release bump extends the declaration, drops
the oldest minor, and lets the smoke gate prove the new release before it ships.

## Working documents

The emitted `MIGRATION_PROMPT.md` and `CUTOVER.md` live in the recipient repository; the
repository keeps no recipient copies. The prompt is rendered from versioned source:
`quickscale_devtools/.../handoff_prompt.py` owns `HANDOFF_PROMPT_VERSION`, and
`quickscale_cli/tests/fixtures/handoff_prompt.md` is its golden snapshot. `CUTOVER.md` is the
port's own document. The two-stage upgrade path is binding in the
[project migration procedure](../technical/project_migration_procedure.md#1-binding-rules).
SA299 deletes and regenerates `bap-web-new`; the earlier port's prompt, `CUTOVER.md`, run report,
and history are preserved in `~/code/bap-web-new-salvage/` outside every repository.

## M5 intake: local checkout observations

These are preflight observations, not evidence of deployed state or permission to mutate a
site. Recheck each revision, working tree, overrides and effective module set before building a
fixture. SA579's candidate fixtures and workflow rehearsal are recorded below; the placement
decisions are recorded in the roadmap's [Decisions locked](../technical/roadmap.md#decisions-locked).
Never copy secrets or an unfinished recovery ledger into a fixture.

| Site | Revision and state | Desired and applied shape | Owned and managed boundaries |
|---|---|---|---|
| experto-ai-web | `develop` `fec3fac2973b2123cdd37bb01355262bb0a1bdae`; modified `.env.example`, `experto_ai_web/settings/modules.py`, `experto_ai_web/urls_modules.py`, untracked `.quickscale/apply-recovery.yml` | `quickscale.yml` selects auth, forms, blog and analytics. `pyproject.toml` and `poetry.lock` list only auth, forms and blog; `state.yml` has those three with null versions. The recovery ledger is not applied-state proof. Reconcile the unfinished apply before relying on its output. | Project `templates/base.html`, `index.html`, error pages, `experto_ai_web/urls.py` and React SPA routes are user-owned. Settings and URL module wiring are generated; their dirty bytes are not revision evidence. |
| bap-web | `main` `2735f0ac4e7ba868abfec97326237ccb1551b820`, clean local checkout; `docs/sa330-cutover.md` records a different production revision | `quickscale.yml` and `.quickscale/state.yml` name auth, listings, forms, analytics, notifications, orgs and storage at 0.89.0. `pyproject.toml` pins a local 0.89.0 core wheel and seven module paths. | State records managed module settings, URL wiring, seam files, CI environment and operations guide. `properties/`, `client_extensions/`, project templates, settings and launchers are project-owned; forms email and admin templates override packaged templates. |

The older experto checkout has no declared `quickscale-core` or `quickscale-ui` pin in its
`pyproject.toml`; its Python constraint is `^3.12`. bap-web uses Python `>=3.14,<3.15` and
the local wheel path. Both use `showcase_react`. Site `quickscale.yml`, `pyproject.toml`,
`poetry.lock`, `.quickscale/state.yml` and the project template and settings trees are the
sources for these observations. Do not interpret a local checkout as proof of a running service.
At experto's recorded commit the analytics module tree is embedded, but applied state and
dependency declarations omit it; only the dirty settings wiring adds it to installed apps. A
fixture representing the committed baseline must preserve that distinction; a fully applied
analytics fixture is a separate future state, not a copy of the unfinished ledger.

**Ownership detail at those revisions.** In experto, `settings/modules.py` and
`urls_modules.py` are generated wiring, and the dirty `.env.example` contains an Analytics
managed block. Its old `state.yml` has no managed-file or region hashes. `templates/base.html`,
`index.html`, `404.html`, `500.html`, `experto_ai_web/{urls,views,middleware,sitemaps}.py`,
settings, the React `frontend/`, `Makefile`, CI, Compose, Dockerfile and `start.sh` are site
surfaces. There is no active project Blog template override in the local `templates/` tree.
The old frontend uses Tailwind 3 and an explicit proxy list; `start.sh` runs migrations at boot,
`railway.json` uses `/healthcheck/`, and the checkout has no `predeploy.sh` or
`gunicorn.conf.py`. Embedded manifest versions are auth 0.71.0, blog 0.73.0, forms 0.75.0
and analytics 0.80.0; legacy `config.yml`, the pending recovery and applied state disagree.
Do not treat any one of these as a verified completed apply.
The committed `poetry.lock` resolves Auth 0.63.0, Blog 0.66.0 and Forms 0.75.0, not the
manifest versions above; it has no Analytics distribution. Applied state records null versions.

In bap-web, the seven hash-recorded managed files are `bap_web/settings/modules.py`,
`bap_web/urls_modules.py`, the three `frontend/src/quickscaleSeam.*` files,
`.github/quickscale-ci-env` and `quickscale-operations.md`; marker regions exist in `Makefile`,
CI and Compose, but the recorded state has no region hashes. The user-owned `properties/`
app carries its data and RLS migrations; `client_extensions/` carries form seeding and import
commands. Project overrides include `templates/quickscale_forms/email/`, `templates/admin/`,
`templates/social/`, the shell and error templates. Its SPA, Tailwind 3 design layer, Vite
configuration, Python settings, launchers, Dockerfile, CI outside markers, and dependency
files remain site-owned. `start.sh` provisions the runtime role and seeds forms at boot;
`predeploy.sh` runs migrations, and `railway.json` selects `/ready/`. The recorded 0.89.0
wheel and old environment names require explicit adoption review, not a presumed package-only
upgrade. `MIGRATION_PROMPT.md` is historical and is not a current completion oracle.

### Workflow preflight

- Apply regenerates managed wiring from the [applied-set wiring rule](../technical/module_architecture.md#idempotency-requirements);
  first preserve and investigate experto's pending recovery and dirty files. Because the analytics
  tree is embedded on disk but absent from applied state, an apply with embedding skipped refuses
  until that set is reconciled. Do not discard or resume the ledger as an inventory action.
- Update consumes the applied module set and sealed module releases; compare managed drift and
  the embedded module migration identities first. Remove changes wiring and dependencies but
  retains data; inspect the affected state and recovery requirements before an operator acts.
- Restore is an operator-gated operation, not a fixture setup shortcut. Follow the
  [exclusive-maintenance runbook](../deployment/railway-operations.md#m5-exclusive-maintenance-restore-runbook),
  preserve a verified recovery point, drain writers and prove the target before a restore.
- Record the current site-owned launchers, Dockerfile, Vite configuration, settings, routes,
  templates and project apps against the regenerated fixture; these are not silently replaced by
  a sealed module update. Verify the actual apply, update, remove and restore flows on disposable
  fixtures before relying on the D1 delivery assumption.

| Site | Apply | Update | Remove | Restore |
|---|---|---|---|---|
| experto | Stop on the dirty wiring and pending apply ledger; preserve evidence and reconcile the interrupted operation before a new apply. | Stop until apply recovery is resolved and installed state and immutable module refs are verified. | Stop until recovery and the affected module's ownership and retained data are understood. | Backups is not selected; stop as described below before any restore. |
| bap-web | Start from its clean recorded checkout, inspect state and adoption prerequisites before applying; project-owned files are not silently replaced. | Verify the installed wheel and sealed refs, module migration identities and managed drift before updating. | Verify the target module and retained schema/data and preserve a recovery point before removal. | Backups is not selected; stop as described below before any restore. |

These are preflight routes and stops, not proof that a command was executed or a recovery path
is compatible. The candidate rehearsal above covers the platform boundaries on disposable
fixtures; SA395 and SA396 rehearse each site's overlays on its migrated fixture, and the maintainer
owns actual restore.
The shipped routed `quickscale dr execute` database restore also invokes the Backups Django
adapter, so it is not an alternative on either recorded module shape. bap-web's
`docs/sa330-cutover.md` records an earlier operator `pg_restore` procedure, not proof that it
works for the candidate. SA395 and SA396 must carry an explicit stop until the operator chooses a
supported route or approves a Backups-enabled shape, and the artifact and target are proved
compatible.

### Deferred delivery seams to verify

These are intended delivery boundaries, not proof that either site's overrides permit them.
An uninstalled module has no active module behavior, but may have a site fallback. SA476 recorded
the candidate-side comparison in the [merged-candidate verification](#merged-candidate-verification-sa476);
each site port compares its row on the migrated fixture.

| Slices | Intended seam | Potential masking owner |
|---|---|---|
| SA530–SA531, SA533, SA576 | Forms module views, adapters and templates via sealed update | experto `frontend/src/pages/Contact.tsx` posts to `/api/forms/contact/submit/`; bap-web's `frontend/src/pages/Contact.tsx` posts to `/forms/api/<slug>/submit/`. Both are API consumers, not packaged HTML or metadata-hook proof. bap-web `start.sh` invokes `client_extensions`' `forms_seed_presets`, which changes field definitions; email templates are overridden. Inspect existing choices and reserved names before SA530 to avoid losing submissions |
| SA532 | Forms retention management command and helper via sealed update | Check the site's actual command invocation and scheduling boundary, not just web overrides |
| SA535, SA537–SA538 | Billing module views and templates via sealed update | Project billing routes and template overrides; neither listed selection includes billing |
| SA539, SA554 | Blog service, routes and templates via sealed update | Expert site's SPA routes and project template overrides; bap-web does not select blog |
| SA540, SA567 | SA540 ships in the embedded Social module; SA567 covers active module views and inactive core runtime routes with scaffold/project templates | Neither selection includes social; core/kit upgrade and adoption of site-owned fallback templates, not a Social update, govern inactive `/social/` and `/social/embeds/`. Check bap-web's `templates/social/` and both fixture routes |
| SA527, SA536, SA568 | Auth module and managed URL wiring | Both sites mount direct allauth before QuickScale Auth; bap-web's embedded Auth URLconf also nests allauth, while experto's committed Auth URLconf does not. The first direct include owns overlapping paths today; upgrading can change resolution. Verify effective routes and rendered metadata on both fixtures, not only the module view |
| SA555 | Orgs fragment and UI kit package | Site shell and banner override; experto does not select orgs |
| SA541, SA569, SA574 | Notifications configured-profile proof, module adapter disable behavior and delivery-result handling, respectively | bap-web selects notifications; its project settings and extensions may mask adapter behavior and must be checked on the fixture |
| SA551–SA553 | UI kit package helpers and browser script | Site shell, cache decorators and scripts that do not call the kit |
| SA488, SA570–SA571 | Core package adoption checks and contract ledger | Older pin, project-owned manual targets and overridden wiring |
| SA549 | Generator's shared Core and UI lockstep dependency floor on fresh output | Existing `pyproject.toml` and lockfile remain project-owned |
| SA528, SA529, SA566 | Orgs invitation, promotion command and JSON action parser in the embedded module | bap-web selects orgs; site routes, clients and scheduled promotion invocation can bypass or mask the changed seam; experto does not select orgs |
| SA489 | Orgs middleware and readiness behavior via module update | bap-web's middleware list, site routes and health probes must adopt it; M5 uses traffic isolation, not this deferred protection |
| SA507, SA508, SA514, SA559 | Installed CLI remove, update and apply recovery and help | Both sites' state, journals and operator scripts determine the actual invocation; experto's unfinished apply must be reconciled first |
| SA519, SA521–SA525 | Core DR and Backups module capture, media, restore, maintenance and reporting | Neither recorded module set includes Backups; core CLI workflows and operator scheduling still require examination before relying on them. Storage is selected by bap-web |
| SA491, SA518, SA578 | Core DR writer-authority proofs and isolated maintenance integration | Operator entry point, target identity and traffic-drain procedures; no production activation follows from a package update alone |
| SA534 | CRM module nested-note actions | Neither recorded site selects CRM; a future installation or project-owned equivalent must be checked separately |
| SA564, SA557 | SA564 is a module-convention verification control, not a downstream payload; SA557 changes module snapshot reads | Project-owned handlers and overrides may bypass module paths; test actual routes and settings on each fixture |
| SA550 | Documented extension registration example | Project-owned receiver registration is not rewritten by a package update; inspect existing receivers before adopting the example |
| SA556, SA560, SA561 | Forms documentation, starter guidance and CLI plan copy | Documentation or copied project guidance can stay stale; these do not themselves update existing site files |

The candidate Forms route is `/forms/api/contact/submit/`; experto's custom client must adopt it
manually or provide explicitly verified compatibility routing. SA395 must exercise the contact
POST on the migrated experto fixture; the clean candidate fixture carries no site client.
bap-web's `forms_seed_presets` upserts declared preset fields and deletes
undeclared field definitions (existing values retain their `SET_NULL` behavior); check effective
definitions after seeding before comparing the new field validation.
For SA533, experto's committed baseline has Analytics absent from applied state and the lock,
so a passing form POST there does not exercise its Analytics policy. bap-web's managed settings
enable Analytics, exclude debug and do not exclude staff. After settings adoption SA396 must
verify the effective enabled, debug and staff exclusion inputs and compare eligible and excluded
requests on the migrated bap-web fixture. SA395 must run the equivalent check on the
Forms-retaining experto port — Analytics joins the applied set even when PostHog tracking stays
off — and record the effective enabled, debug and staff inputs and the eligible/excluded request
comparison for the tracking-off configuration, plus the tracking-on configuration if it enables
tracking.

The inventory does not assert whether a deferred fix is safe for a one-time migration operation;
the seven recorded hazards keep the placements settled below, while a newly discovered hazard and
its proposed avoiding workflow become a new roadmap task and stay out of the settled table until
decided.
The privilege-mode serving and local-media watches also require a per-site operator recheck:
checkout launcher and storage settings cannot establish which credentials or assets a live service uses.

### Candidate fixture rehearsal (v0.90)

The 2026-11-29 intake rendered one disposable fixture per site shape from the integrated
candidate at `6e0df455b6367c3488fc12be284d60caeeb3ce27` — the `v90` head this dispatch started
from — and rehearsed the ownership boundary and the four workflow boundaries on it. The fixtures
used the candidate's generator and `quickscale apply` with the site module sets; module content
came from the candidate's own module trees through disposable split branches, and the unpublished
0.90.0 pins resolved to the candidate's local wheelhouse. No site content, secret or recovery
ledger was copied. Environment: Docker 29.1.3, Docker Compose 2.40.3, Python 3.14.6, Poetry 2.4.1.
The stamped candidate and the site ports repeat the affected checks; this record binds only the
revision above.

| Fixture | Site shape | Desired modules (site config) | Normalized modules (candidate) | Rendered result |
|---|---|---|---|---|
| experto fixture | experto-ai-web: pre-facade, Tailwind 3, Python `^3.12`, no core/UI pin | auth, forms, blog, analytics | auth, forms, blog, analytics, orgs, notifications, storage | Apply complete; contract 178/178; 9 managed files; 5 managed regions; one island shim (`qs-blog-reading-progress`) |
| bap-web fixture | bap-web: 0.89.0, Python `>=3.14,<3.15`, notifications options | auth, listings, forms, analytics, notifications, orgs, storage | auth, listings, forms, analytics, notifications, orgs, storage | Apply complete; contract 178/178; 8 managed files; 5 managed regions; no island shim |

The routes differ: bap-web's 0.89.0 donor is inside the declared window but has not passed
preflight — its Tailwind 3 design, four retired runtime environment names and package-owned
settings reads must adopt their steps first — so the migration tool admits it only after those
site-owned edits; experto predates the window and uses the prompt-driven port.
The candidate resolves required modules: `auth` requires `orgs`; `orgs` requires `notifications`;
`forms` requires `analytics`, `notifications` and `orgs`; `blog` and `listings` require `orgs` and
`storage`; and `analytics` requires `orgs` (plus the `posthog` package). experto's committed
`quickscale.yml` therefore gains `orgs`, `notifications` and `storage` on its next apply at this
candidate, while its committed `pyproject.toml`, `poetry.lock` and applied state still name auth,
forms and blog only (analytics is embedded but not applied). The fixture's local wheel pins under
`.quickscale/wheels/` are pre-publication artifacts; the M5 handoff's sealed or published pins
replace them.

**Ownership boundary.** The candidate records these as managed: `{package}/settings/modules.py`,
`{package}/urls_modules.py`, `.github/quickscale-ci-env`, `quickscale-operations.md`,
`frontend/src/quickscaleSources.css`, `frontend/src/quickscaleUi.css`,
`frontend/src/quickscaleIslands.ts`, `frontend/src/quickscaleRoutes.ts`, and each installed
island's shim under `frontend/src/islands/quickscale/`; it hashes five regions (`Makefile` module
make targets; the CI environment, steps and jobs regions; the Compose module environment). At
0.89.0 bap-web records seven managed files including the three retired
`frontend/src/quickscaleSeam.*` files and no region hashes; experto records no managed-file or
region hashes. The candidate retires the seam files and adds the sources, UI, island and route
outputs, so both sites gain managed files and region hashes on adoption. User-owned content is
preserved: on the fixtures, an edit to the managed `quickscaleSources.css` was reported as
managed-file drift while an edit to `templates/base.html` stayed clean, and an edit inside the
`Makefile` managed region was reported while an edit outside it stayed clean. A project without
region markers is left untouched and reported as missing the marker pair, so the region contract
is a contract-step adoption, not an apply side effect.

**Workflow rehearsal.** Commands ran in the track worktree on the revision above.

| Boundary | Command | Result |
|---|---|---|
| Compose isolation | `make check-website-migration-smoke` | Make exit 2. The executed fresh-first case passed its run-owned-Compose assertions first: one `qs-website-verify-<32 hex>` project, `config --format json` identity, `up -d db`, frozen-model `-f - down`, no `--volumes`, and the recipient's `poetry run python manage.py migrate` / `poetry run pytest`. The gate then failed the later `.dockerignore` scaffold-identity check, a pre-existing v0.90 red fixed in QST13 (a3c9da5f0), reproduced by the same command on the clean base checkout at the same revision; the fresh-first identity plan now includes `.dockerignore`, so a rerun no longer leaves the scaffold name in the build-context ignore file. |
| Publication recovery | `poetry run pytest quickscale_cli/tests/test_website_migration_iterate.py -q -o addopts= --no-cov -p no:cacheprovider` | 255 passed, 1 skipped (197 s), including interrupted promotion, retained-tree recovery and case-aliased report refusals. |
| Deploy admission | `poetry run pytest quickscale_cli/tests/commands/test_deploy_admission.py -q -o addopts= --no-cov -p no:cacheprovider` | 61 passed. On a fixture with a pending apply recovery, `quickscale deploy railway` refused with "An interrupted apply is pending…" before any remote step. |
| Interrupted apply | `poetry run pytest quickscale_cli/tests/test_apply_embed_resume.py -q -o addopts= --no-cov -p no:cacheprovider` | 18 passed. On a disposable copy whose baseline was committed after the candidate apply, with `listings` added to `quickscale.yml` and a disposable local split-repository URL rewrite, the first run `PATH=/usr/bin:/bin quickscale apply --split-refs-from-branches --no-docker --yes` stopped at the post-generation dependency step (Poetry reported `Unable to create package with no name`) and wrote `apply-recovery.yml` with a resume checkpoint. The retry used the same invocation with the normal `PATH`, the same flags and intent: it skipped the completed embed and completed `poetry lock`/`poetry install`, then stopped at the database step before connecting: `manage.py migrate` refused at Django startup because `QS_NOTIFICATIONS_WEBHOOK_SECRET` was empty. The run proved dependency-step resume, not a successful schema bootstrap. Removing the added module from `quickscale.yml` on that recovery refused partial removal and named `quickscale remove`. A module-adding apply also refused unrelated staged, unstaged or untracked changes before embedding. |

These are the recorded commands and results. The smoke harness substitutes shims for Docker,
Poetry, pnpm, pytest and the CLI, so it proves the tool's command and lifecycle model rather than
a real daemon lifecycle. The iterate suite's one skip is its case-insensitive-volume control
(`a case-insensitive volume is required for this control`), not a publication-recovery failure.

**Records recheck against the merged behavior.** Both recorded checkouts still match QST10:
experto is `develop` `fec3fac2…` with the same three modified files and untracked recovery ledger;
bap-web is `main` `2735f0ac…` and clean. SA500's promotion recovery is journal-backed: the prior
recipient is staged beside the recipient, published with one no-replace rename, and restored or
retained for recovery; the iterate suite above exercises those branches. SA506's deploy admission
holds the project lock through the remote phase and refuses a pending apply recovery or update
journal before dispatch; the fixture refusal above observes it. SA513 reconciles an apply restart:
a ledger with a matching intent resumes at its checkpoint; a changed intent or an unproved prefix
refuses before mutation. Experto's legacy ledger has no intent, so a plain apply refuses it before
the refresh and leaves `state.yml` byte-identical; `--discard-recovery` is the separately reviewed
fresh-plan path that retains the compatibility snapshot migration but rolls back no effect and
reuses no unproved scaffold. Preserve the ledger and reconcile it through that reviewed path, not
as an inventory shortcut. `quickscale status` reports the applied state as clean
while a recovery ledger is pending; `quickscale apply` and `quickscale deploy railway` are the
detecting boundaries, so a site check must run one of them, not status alone, before declaring an
interrupted operation settled.

**Not proved on these fixtures.** The fixtures are clean candidate scaffolds with each site's
desired module set, not site overlays: they carry no site templates, clients, settings overrides,
seeded form definitions or deployment credentials, and their apply ran without a database
migration path. SA476 recorded the [deferred seam](#deferred-delivery-seams-to-verify) rows'
candidate-side routes, templates and settings in the [merged-candidate
verification](#merged-candidate-verification-sa476) before SA448; SA395 must exercise experto's
contact POST and, because retaining Forms pulls in Analytics, its exclusion inputs on the migrated
fixture — the tracking-off configuration is mandatory, and the tracking-on configuration is
required if tracking is enabled; SA396 must exercise bap-web's seeded form definitions, Analytics exclusions, Auth routes,
project apps and overrides on its migrated fixture. Each check's pass/fail record belongs to the owning ticket
before its deploy; SA395 and SA396 run before SA397.

<a id="merged-candidate-verification-sa476"></a>
### Merged-candidate verification (v0.90)

The verification candidate is `77bc3c0c793870d2e524fd5330fa2b2291f46f50` on `v90`, clean tree.
Every named migration-bound slice is an ancestor of it: SA511(b) A1–A3 `0f0f2cad9` and slice C
`4696f7473`, SA512 `64eefc866`, SA513 slice (a) `5d7ae739a` and slice (b) `88da29166`, SA516
`655965120` and `b89989fd8`, SA506 `d4a566233`, and the SA468/SA463 contract pair `5253f791d` /
`0fe8823a2`. Commands ran in `quickscale-wt-track1` on that revision.

**Verified seams.** The named audit entry is the claim under test; the command outcome is the
candidate evidence, and the limit names what the command does not prove.

| Seam | Audit entry | Commands | Outcome | Limit |
|---|---|---|---|---|
| Generated ownership: managed files and the five managed regions | arch `upgrade-path-manual-ledger` (open residual) | C1 | 325 passed | Source and test evidence. The [candidate fixture](#candidate-fixture-rehearsal-v090) renders the ownership boundary at `6e0df455b`, and no generator, ownership or manifest file changed between that revision and this one. Site-owned overrides stay SA395/SA396 checks. |
| Generated launchers: `start.sh`, `predeploy.sh`, `gunicorn.conf.py` | arch `privilege-mode-multi-decider` (open residual) | C2 | 41 passed | Rendering and command assertions. A real boot is the generated-project lane SA448 runs; the per-site serving recheck stays the watch. |
| Deployment admission (SA506) | coherence `cli-update-journal-check-at-operation`; tech `apply-update-journal-recheck` | C3 | 183 passed | The Railway remote phase is mocked; the fixture refusal is recorded at `6e0df455b`. |
| Native schema authority (SA516) | tech and coherence `cli-local-schema-migration-role` | C4 | 33 passed | The child environments are asserted; no hosted native migration ran, so the audit's recorded limit stands. |
| Docker apply recovery and provenance (SA511b, SA512, SA513) | tech `apply-resume-skips-fresh-volume-guard`, `cli-apply-docker-migration-phase`, `apply-no-modules-wires-desired-set`, `apply-commits-transient-recovery-ledger`, `apply-drops-partial-embed-provenance`; arch `apply-step-ids-persisted-positional` | C5, C6, C7 | 171 passed; 21 passed; 5 passed | Docker start and evidence calls are patched in the unit lane, and the checkpoint tests use disposable repositories. The recorded live-daemon evidence remains the v90 drill at `61ddbe80a` and the twice-passing CLI Docker E2E; neither was rerun here. The arch finding stays open for SA514; SA507 and SA508 stay open. |
| Restore reconciliation | tech `restore-retry-cannot-clear-after-unresolved-attempt` (open); arch `restore-source-evidence-unbound` (open) | C8, C9, C10, C10b | 40 passed; 1492 passed, 12 deselected, make exit 0 (93.20% module coverage; coverage-mean gate skipped for the single-module run); 397 passed, 3 deselected and 3 integration passed | No live restore ran. The unresolved-attempt finding keeps its roadmap watch and M5 traffic isolation; the saved-report binding stays a watch. |
| Historical backups help exemption | coherence `module-runtime-step-help-text` (superseded) | C11 and the ancestry check | 4 passed; `5253f791d` is an ancestor of and earlier than `0fe8823a2` | The full vintage range gate did not run here; QST13 owns the recorded vintage red. |

Every focused pytest command below also carries
`--tb=short -o addopts= --no-cov -p no:cacheprovider -q`; the `-m` filter is `not e2e` unless the
command states its own. C8 and C9 ran through `make test-integration` and exited 0; the
single-module run skips the coverage-mean gate while recording the module's coverage.

```bash
C1  poetry run pytest quickscale_core/tests/test_project_blocks.py \
      quickscale_core/tests/test_project_state.py \
      quickscale_core/tests/test_manifest_schema.py \
      quickscale_cli/tests/test_module_wiring_manager_manifest.py \
      quickscale_cli/tests/test_manifest_entry_point_integration.py
C2  poetry run pytest quickscale_core/tests/test_generator/test_start_sh_template.py \
      quickscale_core/tests/test_generator/test_generated_production_contract.py \
      quickscale_core/tests/test_generator/test_generated_gunicorn_logging.py
C3  poetry run pytest quickscale_cli/tests/commands/test_deploy_admission.py \
      quickscale_cli/tests/commands/test_operation_admission.py
C4  poetry run pytest quickscale_cli/tests/test_native_schema_authority.py \
      quickscale_core/tests/test_runtime_privilege.py
C5  poetry run pytest quickscale_cli/tests/test_apply_recovery_intent.py \
      quickscale_cli/tests/test_apply_embed_resume.py \
      quickscale_cli/tests/utils/test_module_provenance.py \
      quickscale_cli/tests/test_apply_effective_module_set.py
C6  poetry run pytest quickscale_cli/tests/test_apply_command_extended.py::TestModuleCheckpointStaging \
      quickscale_cli/tests/test_apply_command_extended.py::TestCheckpointGitFailurePaths
C7  poetry run pytest quickscale_cli/tests/test_apply_command_extended.py -k 'record_provenance or successful_embed_reports_checkpoint_commit_failure or failed_embed_reports_partial_checkpoint_commit_failure or failed_second_embed_forwards_the_first_provenance'
C8  make test-integration MODULE=orgs K=restore_reconciliation
C9  make test-integration MODULE=orgs
C10 poetry run pytest quickscale_core/tests/test_dr_engine_forward_restore_target.py \
      quickscale_core/tests/test_dr_engine_restore_purge_replay.py \
      quickscale_core/tests/test_dr_engine_restore_catalog_identity.py \
      quickscale_core/tests/test_dr_engine_recovery.py \
      quickscale_core/tests/test_dr_engine_adapter.py \
      quickscale_core/tests/test_dr_engine_purge_barrier.py \
      quickscale_core/tests/test_dr_engine_cross_database.py \
      quickscale_core/tests/test_dr_engine_connection.py -m "not integration and not e2e"
C10b poetry run pytest quickscale_core/tests/test_dr_engine_forward_restore_target.py::test_real_forward_restore_inventory_refuses_a_target_only_object \
      quickscale_core/tests/test_dr_engine_restore_catalog_identity.py::test_real_archive_catalog_rows_are_read_and_checked \
      quickscale_core/tests/test_dr_engine_restore_catalog_identity.py::test_a_truncated_archive_cannot_prove_catalog_identity -m integration
C11 poetry run pytest scripts/test_check_project_contract_vintage.py -k 'runtime_adoption_exempts_an_earlier_sibling_commit or runtime_adoption_checks_a_later_sibling_commit or runtime_adoption_activation_commit_is_checked or staged_activation_commit_is_checked'
```

**Deferred delivery seams on the candidate.** The [seam table](#deferred-delivery-seams-to-verify)
names the intended boundary; this table records what the candidate actually ships at
`77bc3c0c7`. The site port compares its row on the migrated fixture before its own deploy, against
this current candidate shape; when a deferred slice lands after release, the slice's owner
re-verifies the changed seam on the migrated vintages (with SA573's post-release pass), so no site
port waits for a post-release slice. "Neither site" means neither recorded site selection.

| Seam rows | Candidate actual | Site-port comparison |
|---|---|---|
| SA530–SA531, SA533, SA576 | Forms mounts `forms/`; public page `<slug>/`; JSON schema `forms/api/<slug>/` and submit `forms/api/<slug>/submit/`; templates `quickscale_forms/form_page.html`, `base.html` and the email templates; settings `QS_FORMS_*`. The public JSON adapters are opt-in: `QS_FORMS_API_ENABLED` defaults false and the schema/submit views return 404 while it is off. The candidate carries no site client. | Experto must adopt the contact submit path and confirm the effective API setting; bap-web must inspect effective field definitions and reserved names after `forms_seed_presets`. |
| SA532 | Forms command `quickscale_forms_anonymize_submissions` with the `_retention.py` helper; `quickscale_forms_seed_presets` covers the seed boundary. | Each site's actual invocation and scheduling boundary. |
| SA535, SA537–SA538 | Billing mounts `billing/`; dashboard, pricing, portal-return and checkout-result templates; settings `QS_BILLING_*`. Neither site selects billing. | A site that adds billing must check its project routes and template overrides. |
| SA539, SA554 | Blog mounts `blog/`; post list and detail, category, tag and pagination templates; settings `QS_BLOG_*`; the feed route when enabled. Experto has SPA routes and overrides; bap-web does not select blog. | Verify the routes and template overrides on the experto fixture. |
| SA540, SA567 | An installed Social module mounts its public pages at `social/` through the pre-home include, with its managed transport at `_quickscale/social/`; the core runtime keeps the theme fallback routes `/social/` and `/social/embeds/` when the module is absent or switched off; generated `templates/social/{link_tree,embeds}.html`; settings `QS_SOCIAL_*`. Neither site selects social. | Check the public `/social/` and `/social/embeds/` pages, not the transport mount; core/kit adoption and the site's own `templates/social/` govern the inactive pages; check both fixtures. |
| SA527, SA536, SA568 | Auth mounts `accounts/` with `allauth.urls` then `quickscale_modules_auth.urls`; account templates; `QS_AUTH_*` and account settings. Both sites mount direct allauth before the managed include. | Compare effective routes and rendered metadata on each fixture; the first include owns overlaps. |
| SA555 | Orgs templates `_debug_banner.html`, `base.html` and `org_dashboard.html`; kit partials; `QS_ORGS_*`. Experto's committed configuration does not select orgs, but the candidate's required-module resolution adds it to the normalized fixture set. | Site shell and banner override; check both fixtures. |
| SA541, SA569, SA574 | Notifications mounts `notifications/`; email templates; `QS_NOTIFICATIONS_*` and the provider settings. bap-web selects it. | Check the site's project settings and extensions on the fixture; the candidate proves neither site's adapter behavior. |
| SA551–SA553 | UI kit `qs_ui` tags and partials plus the `qs-*.js` browser scripts. | Site shell, cache decorators and scripts that bypass the kit. |
| SA488, SA570–SA571 | Core adoption checks in `quickscale_core/contracts/adoption_checks.py` and `project_contract.yml`. | Older pin, project-owned manual targets and overridden wiring. |
| SA549 | Generated `pyproject.toml` pins `quickscale-core` and `quickscale-ui` from the lockstep floor. | The site's existing `pyproject.toml` and lockfile remain project-owned. |
| SA528, SA529, SA566 | Orgs invitation views and API, `quickscale_orgs_promote_to_saas` and the JSON action parser; `QS_ORGS_*`. bap-web selects orgs. | Site routes, clients and the scheduled promotion invocation; experto does not select orgs. |
| SA489 | Orgs middleware and readiness checks; M5 uses traffic isolation. | bap-web's middleware list, site routes and health probes. |
| SA507, SA508, SA514, SA559 | CLI remove, update and apply recovery; `_apply_intent.py`, `_apply_evidence.py`, `_module_update_*.py` and `remove_command.py` carry the recorded state and help. | Each site's state, journals and operator scripts; experto's unfinished apply first. |
| SA519, SA521–SA525 | Core DR under `quickscale_core/dr_engine/` and the Backups commands (`quickscale_backups_*`); neither site selects Backups and bap-web selects storage. | Operator entry, target identity and scheduling before relying on them. |
| SA491, SA518, SA578 | DR writer authority in `_restore_lease.py`, `_lock.py` and `_purge_replay.py`, with the maintenance boundaries. | Operator entry, target identity and traffic drain; no production activation follows a package update. |
| SA534 | CRM mounts `crm/` with the dashboard and nested note actions. Neither site selects CRM. | A future installation or project-owned equivalent. |
| SA564, SA557 | Module-convention verification controls and the orgs snapshot reads. | Project-owned handlers and overrides; test actual routes and settings on each fixture. |
| SA550 | The documented extension example under `examples/client_extensions/`. | Project-owned receiver registration; inspect existing receivers. |
| SA556, SA560, SA561 | Forms documentation, starter guidance and CLI plan copy. | Copied project guidance can stay stale; these do not update site files. |

**Findings placement.** No newly reproduced migration or release blocker was found, so no new
required task is opened. No newly required generated-file or one-time migration work was found
either: the managed outputs, the five managed regions and the launchers are unchanged since the
SA579 fixture. The remaining residuals keep the owners and evidence triggers already on the
board: the recorded release-tier reds stay with QST13; the arch
`apply-step-ids-persisted-positional` descriptor work stays with SA514;
`project-recovery-admission-procedural` stays with SA507/SA508; `upgrade-path-manual-ledger` stays
with SA488/SA570 and the post-release vintage work; and the restore and lifecycle watches keep
their recorded triggers. The update cutoff leaves those package-deliverable residuals after
release under D1; none requires a migration-time site file edit. No historical failure changes
status: every audit entry verified here is already recorded resolved or at its stated partial
state, and the QST13 reds were not reproduced.

<a id="deferred-protection-placements"></a>
**Deferred-protection placements (settled 2026-11-29).** The recorded decision keeps every
deferred slice after release; each site migration uses the avoiding workflow below for its hazard,
and no slice moves before migration.

| Hazard | Deferred slice | Avoiding workflow |
|---|---|---|
| The next apply at this candidate expands experto's applied module set from three modules to seven; the site's URL wiring, settings, migrations and dependency set change in one operation. | none (current required-module resolution) | Reconcile the desired state and regenerate wiring on the site fixture first; verify the new modules' routes and migrations before the migration apply; do not delete or discard the pending recovery to force it. |
| Both sites mount direct allauth around the module's own URLconf; upgrading can change which include owns a path. | SA568, SA527, SA536 | Verify the effective routes and rendered metadata on the migrated fixture; keep the site's direct mount until the owner lands; escalate any alias the canonical resolver cannot support. |
| A one-time restore drill would use a shipped path whose maintenance-mode and backup-maintenance protections are deferred. | SA489, SA519–SA525 | M5 drains ordinary traffic and uses exclusive maintenance; do not run a live restore without a supported route and proved artifact and target. |
| An interrupted update or removal on a site has no durable effect record beyond the current journal. | SA507, SA508, SA514, SA559 | Use apply or update with a clean, committed checkout; avoid removal in the one-time migration; a pending journal or recovery blocks deploy and must be settled, not discarded. Do not rely on `quickscale status` to prove a clean state: it reports a pending apply recovery as clean (lead found in SA579); use `quickscale apply`/`quickscale deploy railway` refusal or the recovery record as the check. |
| bap-web's `forms_seed_presets` changes field definitions, and both sites' forms adapters keep their own submission routes. | SA530, SA531 | Inspect effective field definitions and reserved names after seeding before changing presets; adopt `/forms/api/contact/submit/` explicitly and exercise the contact POST. |
| A package-only update may surface stale adoption witnesses or package proof on the 0.89.0 pin. | SA570, SA571 | Verify the adopted steps and package proof at the owning seam before relying on D1 delivery; record any stale witness rather than accepting it. |
| A restore through the shipped routed `quickscale dr execute` invokes the Backups adapter, which neither recorded selection includes. | SA519–SA525 | Treat restore as an operator-gated step with a chosen supported route and a proved artifact/target; do not use the routed command as a fixture shortcut. |

**Site-owned edits and operator evidence.** These hand off to SA395 and SA396.

| Site | Required site-owned edits | Operator evidence still needed |
|---|---|---|
| experto-ai-web | Preserve the legacy recovery ledger; a plain apply refuses it, so reconcile it through the reviewed compatibility path before any migration; raise Python from `^3.12` to `>=3.14,<3.15`; adopt the Tailwind 4 design layer; add the required orgs, notifications and storage modules to the desired state; replace boot-time migrations with the recipient `predeploy.sh`/`start.sh` split, `/ready/` and `gunicorn.conf.py`; update the contact client to `/forms/api/contact/submit/`; keep the embedded-but-unapplied Analytics state as a historical observation only — retaining Forms at this candidate requires Analytics in the applied set — and decide separately whether to enable PostHog tracking; verify effective Auth routes. | Served anonymous, member and owner pages; login; the contact POST; the tested revert; the deployed revision; the pending-recovery reconciliation record. Maintainer-owned. |
| bap-web | Confirm the deployed revision (`docs/sa330-cutover.md` differs from the local `2735f0ac…`); replace the local 0.89.0 wheel path and seven develop path dependencies with the sealed or published pins and adopt the package-owned settings reads plus the four retired environment names (`RUNTIME_DATABASE_URL`, `QUICKSCALE_PRIVILEGED_COMMAND`, `QUICKSCALE_NON_DB_COMMAND`, `QUICKSCALE_ALLOW_BYPASSRLS`) in `settings/production.py` and the deploy environment names in `predeploy.sh`; adopt the five managed regions and the new managed outputs; preserve `properties/`, `client_extensions/` and the forms/admin/social/shell/error overrides; re-express `forms_seed_presets` where the recipient launcher no longer carries it; verify effective Auth routes (the embedded Auth URLconf nests allauth). | Local checks green; served pages and login; the tested revert; module migration identities and managed drift before updating; the candidate and seal refs stored in the handoff; the 12 demo-listing identifiers and cascade review for SA396(c). Maintainer-owned. |
| Both | Use the stamped v90 revision, its core/UI/CLI wheels and approved sealed module refs; record commit and wheel hashes, module seal SHAs, donor revision and route; verify installed versions and wheel provenance before traffic. | A pass/fail record per site; the tested data recovery point; owner-only administration and public-assets policy confirmed. |

**Not established here.** Deployed state, the site ports and deploys, live restores, publication,
and the final stamped candidate. Those stay with SA395, SA396, SA448, SA397 and the maintainer.

<a id="m5-quality-check-and-fix-iteration-v090"></a>
### M5 quality check and fix iteration (v0.90)

The generated-project lane ran on the `e52853cea` candidate (the `0.90.0` tag at that time), after
the release-state commit `fad2af115` (six refreshed action pins in four files plus the new
`release-2026-11-30-action-pins` contract step) and the test-fix commit `e16399d05`. The original
restore drills also ran there. The three disposable drill rows below come from the instrumented
reruns run from the working tree at `ea400aeab` plus the uncommitted `test_restore_drill.py`
instrumentation later committed at `bf8945856`; the reflog and capture timestamps place the reruns
between `ea400aeab` and `bf8945856`, and the exact dirty-tree bytes are not fingerprinted. The
matching commands are `make test-integration MODULE=backups K=maintenance_drill ARGS='-s'` and
`K=empty_target ARGS='-s'`, and the run logs were retained at
`/tmp/opencode/m5-verification/restore-maintenance-s.log` and
`/tmp/opencode/m5-verification/restore-empty-s.log`. The review corrections `37ca5699d`,
`ea400aeab`, `bf8945856` and the post-triage fixes follow. At this record the local `0.90.0` tag
was at the `577bd443f` pre-dispatch checkpoint; that tag and its pending restamp were superseded
on 2026-12-02 (see the Phase 3 + Phase 4a record below). Commands ran in
`quickscale-wt-track1` with Docker 29.1.3, Docker Compose v2, Python 3.14.6, Poetry 2.4.1,
PostgreSQL 18.6 clients, Node 24.22.1 and pnpm 11.18.0.

**Gate reds fixed.** The two recorded base-tree failures pass:
`quickscale_cli/tests/commands/test_development_commands_extended.py::TestUpCommandExtended::test_up_resolves_the_effective_compose_identity_once`
now asserts the observed `pending_claim=(True, None)` call, and
`quickscale_core/tests/test_manifest_loader.py::TestLoadProjectContractVintage::test_packaged_declaration_loads`
now expects the `dr-primitives-defining-module` and `quality-refactor-core-runtime` package steps.
The generated-project lane exposed a third installed-wheel blocker: importing the bundled manifest
package creates `data/manifests/__pycache__`, which `discover_module_presence` reported as an
incomplete module, so generation failed. The scan now ignores the runtime `__pycache__` directory,
with a regression test in `quickscale_core/tests/test_module_discovery.py`.

**Generated-project lane.** The operator-gated Phase 3 split-branch push was not run at this
record (it ran on 2026-12-02; see the Phase 3 + Phase 4a record below). The lane used
the installed-wheel E2E's local artifact-remote technique: the twelve current module trees were
staged under `e2e/current/<module>` in a local Git repository and the canonical remote was
redirected to it. `quickscale plan` selected all twelve shipped modules; `quickscale apply
--split-ref <module>=e2e/current/<module> --yes` completed, started the Compose stack and ran
migrations. The stack reported healthy; `/healthcheck/` and `/ready/` returned 200. The generated
Playwright suite ran with `pnpm test:e2e --project=chromium`: **68 passed, 5 skipped, 0 unexpected**
(32 s); its five skips were four minted account-link checks (no seeded links) and the listing
gallery (no featured image). The gallery skip exposed the local Compose media-volume ownership
defect: the volume was owned by the image's `django` user while the backend runs as the host
UID/GID, so the host user could not write `/app/media`. The generated Dockerfile now chowns
`/app/media` to the `DOCKER_UID`/`DOCKER_GID` build args Compose passes, the template test and
exact-manifest fixture pin the behavior, and a fresh all-module stack's gallery check passes
(**1 expected, 0 skipped**, targeted run after the fix); the full suite was not rerun after the
fix. A seeded `island-check` post ran the reading-progress island check; the public blog and
listing detail pages rendered.

**Route and role matrix.** Effective resolver result on the fresh all-module project, read with
Django's test client; it is an HTTP status matrix, not the browser proof. The generated Playwright
suite covers the anonymous public pages with JavaScript off and on (`public-pages.spec.ts` and
`island.spec.ts`). A supplemental browser walk covered the member and owner journeys with
JavaScript off and on: member `/accounts/profile/`, `/crm/dashboard/`, `/analytics/` and
`/billing/dashboard/`; owner `/admin/`, `/billing/dashboard/` and `/crm/dashboard/`; all returned
200 and rendered their shell or admin content (4 passed). `/forms/` is the module index and answers
404 without a form slug; `/orgs/` and `/orgs/new/` are SaaS-only and answer 404 in the default
`solo` mode. `markdownx` is a staff POST/AJAX upload surface, not a page; its vendor
GET/invalid-form path raises `AttributeError`, while the valid AJAX upload path is covered by the
module tests.

**Browser coverage.** The generated public-page suite and the supplemental role walk cover these
cells; a cell the suite does not exercise is marked pending and is not claimed as browser proof.

| Browser cell | JavaScript off | JavaScript on | Source |
|---|---|---|---|
| Anonymous `/` | not exercised | 200 (status) + title/heading | `public-pages.spec.ts`, `home.spec.ts` |
| Anonymous `/blog/`, `/listings/`, `/listings/?status=published`, `/social/`, `/social/embeds/`, `/billing/pricing/`, `/accounts/login/` | 200 | 200 | `public-pages.spec.ts` |
| Blog detail `/blog/post/island-check/` | not exercised | 200 + reading-progress island | `island.spec.ts` |
| Listing detail (a seeded published listing; slug not pinned) | not exercised | visited through the suite's dynamic detail link; gallery passes after the local-media ownership fix (targeted run) | `public-pages.spec.ts` (runs 2–3, gallery rerun) |
| Member `/accounts/profile/`, `/crm/dashboard/`, `/analytics/`, `/billing/dashboard/` | 200 | 200 | supplemental role walk |
| Owner `/admin/`, `/billing/dashboard/`, `/crm/dashboard/` | 200 | 200 | supplemental role walk |
| Member `/admin/` denial | pending (HTTP 302 only) | pending (HTTP 302 only) | matrix |
| Anonymous login-required redirects | pending (HTTP 302 only) | pending (HTTP 302 only) | matrix |

| Route | Anonymous | Member | Owner | Notes |
|---|---|---|---|---|
| `/` | 200 | 200 | 200 | Public home |
| `/blog/` | 200 | 200 | 200 | Public list; seeded post visible |
| `/blog/post/island-check/` | 200 (anonymous JS-on browser; probe omitted the route) | not probed | not probed | Reading-progress island mounts |
| `/listings/` | 200 | 200 | 200 | Public list |
| `/listings/m5-verification-listing/` | not probed (anonymous JS-on browser navigated a dynamic detail link without asserting a status; exact slug not pinned) | not probed | not probed | Public detail |
| `/social/`, `/social/embeds/` | 200 | 200 | 200 | Module-owned public pages |
| `/forms/` | 404 | 404 | 404 | No slug; published forms are `/forms/<slug>/` |
| `/accounts/login/`, `/accounts/signup/` | 200 | 302 → profile | 302 → profile | Allauth |
| `/accounts/profile/`, `/accounts/profile/edit/` | 302 → login | 200 | 200 | Login-required |
| `/crm/dashboard/`, `/analytics/` | 302 → login | 200 | 200 | Login plus org role |
| `/billing/dashboard/` | 302 → login | 200 | 200 | A `solo` member owns the personal org |
| `/billing/pricing/` | 200 | 200 | 200 | Public |
| `/orgs/`, `/orgs/new/` | 404 | 404 | 404 | SaaS-only; `solo` default |
| `/admin/` | 302 → admin login | 302 → admin login | 200 | Staff/superuser |
| `/healthcheck/`, `/ready/` | 200 | 200 | not probed | Liveness and readiness |
| `/billing/api/plans/` | 200 | 200 | not probed | Public JSON |
| `/notifications/webhooks/resend/` | 405 | 405 | not probed | POST-only webhook |

Cells marked `not probed` were not requested by the retained Django client probe: the probe omits
the two detail routes, and its owner loop stops at the vendor Markdownx upload path before health,
readiness, the plans API and the webhook. The browser evidence named in the table is anonymous and
JavaScript-on for the detail pages; it is not evidence for the member or owner cells.

**Restore drills.** The three disposable drills below ran with `-s` and printed their per-run
records; the cross-database row is the hermetic proof and the candidate dry-run row is the
generated project's artifact validation, each with its own provenance below.

| Drill | Artifact / snapshot | SHA-256 | Target | Migration state | Outcome / rollback |
|---|---|---|---|---|---|
| In-place maintenance | artifact `1`, snapshot `2f2b978a779d4b1c8b12661cd32c8601`, `db-maintenance-project-local-20261130T154121Z-b5980ca6.dump` | `08d4f2eb600664eebd4baa2047e26d6c4d3ca31b258861ee543ee3edba821a0a` | `localhost:33299/qs_maintenance_drill_c6e3a5068317` | backups `0001` `bd19bde8c370fa2f4b1091efbd47aadd1c03e835feee587ed31f4afdd838114a`; orgs `0001`–`0005` `51c177084474a255aace2c95c1ad8214138f3e8ddf43c75bd65fed4c6b79296c`, `e7765541cefe2eb88dd047e58537e392cfbc0056c1c12e86903a7cb244f71090`, `ab01c0900cfea8cec69e60f3122d627e149bf8b7eaca78c991776bd65f900491`, `611046dc10b409cab9171826d8ff6617445a749e838f021124ef45f5b417bfd4`, `fd562f9000d5523b67a81d06a1ef3d438163208ec8aee187082e9fc59d33805e` | Finalized; `Replay marker: none`; attempts retired; `check` passed |
| In-place rollback | artifact `1`, snapshot `85aacf17595549018bc9822c369340f1`, `db-maintenance-project-local-20261130T154125Z-470d9f11.dump` | `c81b61d5ba82096c723117ab904e85b941e78a1472bb22ae020bf6a6a987c58f` | `localhost:33299/qs_maintenance_drill_379829cb2370` | same backups/orgs set as the in-place row | `rolled_back` attempt; commit probe present; `Safe to clear: yes`; clear command named |
| Source-lost empty target | artifact `1`, snapshot `4f9fa6d865be498db5f83074a5700621`, `db-replacement-project-local-20261130T154144Z-49a2b995.dump` | `b821c0b63a591e7b2c8ab1b855619b2a85639e5ec372f0f6a26e5e9f76a645f5` | source `qs_replacement_source_2f1c70cb1071`; target `localhost:33300/qs_replacement_target_2f1c70cb1071` (migrated, catalog-empty) | backups `0001` `bd19bde8c370fa2f4b1091efbd47aadd1c03e835feee587ed31f4afdd838114a` | Completed; `source_lost_purges_not_reapplied`, `window_basis=restored_capture`; restored catalog and note; rollback N/A |
| Cross-database | hermetic fixtures | N/A | N/A | N/A | 72 + 34 passed; live rehearsal operator-gated |
| Candidate-bound dry run | artifact `1`, `db-app-local-20261130T152638Z-26a5e3bc.dump` | `d54300b525bbf73803d0e473eeae67f5b3424ec4974ae54602bc3a7c8ef8b390` | `db:5432/m5app` (configured fixture endpoint; actual dry-run target unverified; Compose container `m5app_db`) | module migration hashes in the snapshot manifest | `Restore validation completed successfully` (dry run) |

The three disposable rows come from the `-s` reruns described above; the cross-database row is the
hermetic proof (`quickscale_core/tests/test_dr_engine_cross_database.py` 72 passed and
`make test-integration MODULE=backups K=purge_barrier` 34 passed; logs `crossdb-core.log` and
`restore-barrier.log`); the candidate dry-run row is the generated project's artifact validation
(`backup-create.json` and `restore-dryrun.log`). The dry-run row names the generated project's
configured PostgreSQL endpoint `db:5432/m5app` from the artifact's recorded source in
`backup-create.json` and the project Compose configuration; the dry-run log records the validation
result without repeating the target, so the actual dry-run target is unverified, and the container
name `m5app_db` is not the database identity.

The replacement target is a freshly created database with no application data; its schema is
prepared before the restore. The backups adapter reads its retained-report catalog ahead of the
engine's empty-target preflight, so a caller that reads its catalog must prepare it first. A
genuinely schema-empty target is rejected with no public relations left behind
(`test_source_lost_restore_refuses_a_genuinely_schema_empty_target`); the source order places that
retained-report read before the engine's target preflight and `pg_restore`, and the test records
the observable rejection with raw diagnostics withheld. Supporting a successful
restore into such a target would change the purge-history union contract and is a separate
decision; the 2026-11-30 user decision accepts the prepared-target drill for SA448 and records
successful schema-empty support as a Track 3 follow-up whose queue placement is deferred to the
Track 3 owner on v91 (the v0.91 board is edited on v91), and the live operator rehearsal for that
case remains operator-gated.

Observed: the in-place finalize cleared the marker and retired the attempts; the in-place rollback
recorded one `rolled_back` attempt with a surviving commit probe and a `Safe to clear` answer; the
source-lost restore completed with the restored-capture window and restored the catalog and note.
Expected policy, not re-observed: account data restores as captured and post-capture deletions are
not replayed; organization purges replay from the target, artifact, retained-report and
reachable-source histories. The live artifact/target/digest for the operator rehearsal, the live
cross-database rehearsal and the Phase 5 seal remain operator-gated.

**Operator-gated remainder.** Phase 5's seal and override-free apply, and the live cross-database
rehearsal remain; the sealed-ref SA395 handoff follows them. Phase 4b passed after the
service-settings environment correction; its automated IaC path is SA596. The split branches are
published but mutable until Phase 5 seals them.

**Phase 3 + Phase 4a rerun (2026-12-02).** The reviewed 0.90.0 candidate was restamped to the
local tag at `f8a332724`, merged into `v90` as `429afe187`, and `make ci-e2e` plus
`make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` passed on those bytes. Phase 3 then published
all twelve split branches from rejoin HEAD `feeeb6212`: the local `0.90.0` tag was re-pointed to
it, `make publish-module-status` reports every branch up to date (unsealed), and the remote tips
are analytics `265904c953eb`, auth `f2a9796f602e`, backups `75943d83780b`, billing `73690598fad6`,
blog `853b0d630f20`, crm `22e328aeb5e5`, forms `f4e8b4e93184`, listings `77a3cd2a5f40`,
notifications `1974c79f2d62`, orgs `7f6d23533ba6`, social `e65356cca808` and storage
`553622115530`. Phase 4a reran against those refs: `quickscale apply --split-refs-from-branches
--yes` embedded all twelve modules (the applied state records each published split SHA), the
Compose stack reported healthy, `/healthcheck/` and `/ready/` returned 200, the generated
Playwright suite passed 67 with 6 skips and 0 failures, the supplemental role walk passed 4, and
the route/role probe matched every shared matrix cell above and added owner `/healthcheck/` 200,
`/ready/` 200, `/billing/api/plans/` 200 and `/notifications/webhooks/resend/` 405 (the Markdownx
GET path keeps its vendor `AttributeError`). Phase 4b was the next operator-gated step; Phase 5
and the live cross-database rehearsal remain operator-gated.

**Phase 4b deploy (2026-12-02).** The Phase 4a project at `/tmp/opencode/sa448b/work/m5bapp`
(all twelve modules; split refs from `feeeb6212`) was deployed to Railway project `m5bapp`
(`d69fb963-9175-4866-926c-4bdd78fb3fc8`) at `https://m5bapp-production.up.railway.app`. The first
deployment crashed: the new service carried no `preDeployCommand`, `healthcheckPath` or
`startCommand`, so `predeploy.sh` never ran, the `quickscale_runtime` role was absent, and the app
logged `password authentication failed for user "quickscale_runtime"`; the edge answered 502 and
the healthcheck was not a gate. Railway's public API refused `railwayConfigFile` on the new service
with "Config as Code (railway.json / railway.toml) is deprecated. Use Infrastructure as Code
(.railway/railway.ts) instead." The environment was corrected by setting the service instance's
`startCommand` to `./start.sh`, `preDeployCommand` to `["./predeploy.sh"]`, `healthcheckPath` to
`/ready/`, `healthcheckTimeout` to `100` and the restart policy through the Railway public API
(`serviceInstanceUpdate`); a fresh `railway up` recorded that manifest (`89b949e1`). The pre-deploy
then created `quickscale_runtime` (NOSUPERUSER/NOBYPASSRLS), ran the migrations and the cache table,
and Gunicorn booted. `/healthcheck/` and `/ready/` returned 200; anonymous `/`, `/blog/`,
`/listings/`, `/social/`, `/social/embeds/`, `/accounts/login/` and `/billing/pricing/` returned
200; `/forms/` and `/orgs/` returned 404 (no slug / solo mode); `/admin/` returned 302 to login. With
the test superuser, `/admin/`, `/accounts/profile/`, `/accounts/profile/edit/`, `/crm/dashboard/`,
`/billing/dashboard/`, `/analytics/` and `/settings/` returned 200. Test-only variables were
`QS_ALLOW_LOCAL_MEDIA=1`, the Phase 4a vendor placeholders and `DJANGO_SUPERUSER_*`. The HTTP
matrix above is the session's probe output, not a retained log; the retained deployment log
(`/tmp/opencode/sa448c-deploy-logs4.txt`) records the Gunicorn boot and the pre-deploy, and the
service answered 404 after the deletion request. SA596 now applies these settings through the
Railway API before the upload; the retry was SA448 (c2), operator-gated (recorded below). The
project deletion was requested (scheduled) the same day.

<a id="phase-4b-api-settings-retry"></a>
**Phase 4b API-settings retry (2026-12-03).** SA448 (c2) reran the release gates on the
`c34c186a7` `v90` tip after the SA596 merge `f0d922c00` (the local `0.90.0` tag was restamped to
it), then ran the initial deploy of a fresh all-module Phase 4a project with `quickscale deploy
railway` alone, with no service setting applied by hand. The aggregate `_QS_E2E_INTEGRATION_REF=v90
make ci-e2e` exited nonzero: its static, unit, integration, coverage and CLI lanes passed, but
three core E2E tests failed on concurrent `poetry lock`/`install` inside generated projects
(`test_complete_project_lifecycle` in both workflow classes and
`test_all_module_initial_migrations_apply_from_embedded_sources`); the same node ids passed
serially (`3 passed in 91.00s`), so the red is recorded as a flaky harness failure, not a
candidate defect. Because that aggregate exited before its dedicated lane, `make test-bypassrls`
did not run inside it; the lane was run separately under `setsid -w` after its direct invocation
was refused by the provision script's process-group guard, and it exited 0. The `make release-gate
SKIP_STEPS_COVERED_BY_CI_E2E=1` invocation was then interrupted during its UI-snapshot step (the
Playwright base-image pull exceeded that run's time limit); its module-seal, 43
migration-topology and generated-project-smoke checks passed in that run, and the UI-snapshot
step re-ran green separately, matching 52 kit and 14 generated-page references plus 24 guard
tests. The aggregate is not recorded as a green release-tier run: every check is green across the
named runs, with the flaky trio and the separate BYPASSRLS and snapshot runs called out.

The fresh project at `/tmp/opencode/sa448c2/work/m5c2app` embedded all twelve published split
branches and pinned core/UI from the local 0.90.0 wheelhouse; `quickscale apply
--split-refs-from-branches --yes` completed, and the local probe
(`/tmp/opencode/sa448c2-local-probes.txt`) recorded a healthy Compose stack with `/healthcheck/`,
`/ready/`, `/`, `/blog/`, `/listings/`, `/social/` and `/social/embeds/` 200. The initial deploy
created Railway project `gleaming-perfection` (`a6f0eb89-24f3-4851-b7db-6afbdfa460d4`), environment
`production` (`b0b9cf0c-ae3a-4ae9-bcc8-01e4526d0559`), service `m5c2app`
(`6e88a53e-f598-486d-a000-261b51d04bb9`) and instance
`12d9c985-d30e-44a3-89c4-c9d51ce8c679`, serving
`https://m5c2app-production.up.railway.app`. The API settings write and readback recorded
`ConfigFile=None · healthcheckType=HTTP · startCommand='./start.sh' ·
preDeployCommand=['./predeploy.sh'] · healthcheckPath='/ready/' · healthcheckTimeout=100 ·
restartPolicyType='ON_FAILURE' · restartPolicyMaxRetries=10`, with builder `RAILPACK` and root
`Dockerfile` detection; no service setting was applied by hand.

The first pre-deploy stopped on the documented vendor-credential gap
(`quickscale_analytics.E003: POSTHOG_API_KEY … is empty`), not on the SA596 deploy path. The
session then set the Phase 4a test-only variables, `QS_ALLOW_LOCAL_MEDIA=1` and the
`DJANGO_SUPERUSER_*` values and ran `railway redeploy --service m5c2app --yes`; those recovery
commands are session-reported, while the retained run log records the resulting boot. The
pre-deploy created/updated `quickscale_runtime` (NOSUPERUSER/NOBYPASSRLS), applied the migrations
and the cache table, then Gunicorn booted and `/ready/` returned 200. The live probe returned
`/healthcheck/` 200, `/ready/` 200, anonymous `/`, `/blog/`, `/listings/`, `/social/`,
`/social/embeds/`, `/billing/pricing/`, `/accounts/login/`, `/accounts/signup/`, `/settings/` and
`/billing/api/plans/` 200, `/forms/` and `/orgs/` 404, `/admin/`, `/accounts/profile/` and the
other login-required pages 302, and `/notifications/webhooks/resend/` 405; the signed-in
superuser saw `/admin/`, `/accounts/profile/`, `/accounts/profile/edit/`, `/crm/dashboard/`,
`/billing/dashboard/`, `/analytics/` and `/settings/` 200; the vendor `/markdownx/upload/` GET
surface returned 500 (it is not a page, and no traceback was retained for this deploy). Logs are
retained at `/tmp/opencode/sa448c2-{ci-e2e,retry1,release-gate,ui-snapshots}.log` and
`/tmp/opencode/sa448c2-{deploy,build-logs,run-logs,http-probes,local-probes,bypassrls2,delete,delete-status}.{log,txt}`.
The `railway delete --project a6f0eb89-24f3-4851-b7db-6afbdfa460d4 --yes` request exited 0, and
`railway status` in the project directory then reported `Project is deleted`.

**Review state (2026-11-30, post-triage).** The user triage kept closure criteria (3)–(5) and
deferred (1) and (2) to v91 as pending leads. One post-triage Adaptive-mini cycle fixed (3)–(5)
and reviewed the whole delivery as one delta; the review stopped clean. Closeout completed on
2026-12-02: the reviewed revision was restamped to the local `0.90.0` tag, the release gate
commands (`make ci-e2e`; `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1`) ran on that restamped
candidate before the merge, and the merge commit records the actual revision and results. Phase 3
published the split branches the same day; Phase 4b passed after the service-settings correction
(SA596 owns the automated IaC path); Phase 5 and the live cross-database rehearsal remain.

<a id="sa395-handoff-record"></a>

**Phase 5 seal, cross-database rehearsal and SA395 handoff (2026-12-04).** This closes SA448 and
hands the candidate to SA395.

- **Stamped revision.** `0.90.0` = `ed98fbd28025593f3e78c5df25b752d79eae0010` on `v90` (local
  annotated tag; not pushed). Release tier: SA597 run 5's unscoped `make ci-e2e` on `7a3010c74`
  (docs-only diff to the tip) and `make release-gate SKIP_STEPS_COVERED_BY_CI_E2E=1` on
  `ed98fbd28` (`~/qs-evidence/sa448d/release-gate.log`, exit 0).
- **Wheels** (`make install` from a clean `ed98fbd28` checkout; a rebuild reproduced the same
  hashes, `~/qs-evidence/sa448d/wheels-ed98fbd28.sha256`):

  | Wheel | SHA-256 |
  |---|---|
  | `quickscale-0.90.0-py3-none-any.whl` | `a2993396266c5b478ef77c28f8a25dba0cfc2ce5536d8efcc105df60de2c9a41` |
  | `quickscale_cli-0.90.0-py3-none-any.whl` | `97b72951aa7d1e1271c2d33f1611ad6e15e09727edb49a4102a07c33a3267d31` |
  | `quickscale_core-0.90.0-py3-none-any.whl` | `e1d3fe2deaf75fbb12b9e23fafe0c04aa3c0d77372636ad46eb642f09f4d996a` |
  | `quickscale_ui-0.90.0-py3-none-any.whl` | `930f00b88090a259cf8d4b8f0756234cc711b953c5783da6d743b75fad379691` |

- **Sealed module refs** (`splits/<module>-module/0.90.0` on `origin`; tag object → commit):

  | Module | Tag object | Sealed commit |
  |---|---|---|
  | analytics | `33c3fa43ad00` | `265904c953ebf35dd94343f0f96d4c2a9ede37bf` |
  | auth | `6c3d9659e1e6` | `f2a9796f602eb6f3e7e47dd6cbb9c43165dc6fb2` |
  | backups | `4a18b2e66ff1` | `75943d83780be9790da93a8d1c054bb4b566433e` |
  | billing | `2932f1ad7c30` | `73690598fad6d8e6050ec41989320208cfcf9a08` |
  | blog | `7595de97ca37` | `853b0d630f2081547be12d0f732a714e1b8ec79c` |
  | crm | `8de5d643c5d7` | `22e328aeb5e50ad0520f7470dedacac84aa7d247` |
  | forms | `4b58caad8da5` | `f4e8b4e93184f279d8392b71dcfb903b55881b4b` |
  | listings | `17b7252b32d2` | `77a3cd2a5f400799602be43eb909f5ff09505bdc` |
  | notifications | `be60ae2bcadc` | `1974c79f2d62f8ebff09d4b2200eb179a6725748` |
  | orgs | `ff0c4912b26e` | `7f6d23533ba6789db7e65de23fb5cbbd890684af` |
  | social | `8189730e36eb` | `e65356cca8080c8dc0ff242602d3bc4260f9909e` |
  | storage | `c5be22963843` | `553622115530fe5bae809ff99a3b5d696abc74a0` |

- **Seal and override-free apply.** `make seal-modules VERSION=0.90.0` (operator) sealed 12 of 12
  and its trailing status reported every module `sealed@0.90.0 up to date`. A fresh all-module
  project completed `quickscale apply --yes` with no split-ref flag; each embedded commit equals
  its sealed commit above (`~/qs-evidence/sa448d/seal-vs-embed.txt`), and `/healthcheck/`,
  `/ready/`, `/`, `/blog/`, `/listings/` and `/social/` returned 200.
- **Live cross-database rehearsal.** On that project's local PostgreSQL, a capture of `m5dapp`
  restored into a fresh, migrated `m5dapp_xdb` through the DR adapter (`execute_database_restore`)
  with the source history read over `QS_BACKUPS_SOURCE_DB_URL`. A purge made on the source after
  the capture was re-applied (`purge_history_reapplied`); captured accounts and listing survived,
  the purged organization and a post-capture listing were absent, no replay marker or attempt
  remained, and the source kept serving. Same-server only. Evidence: `~/qs-evidence/sa448e/`.
- **For SA395.** Build the site from the wheels and sealed refs above and verify the installed
  versions, wheel hashes and module refs before starting traffic. Donor revision and migration
  route are recorded by SA395. If the candidate code, wheels or seals change, repeat the affected
  checks before authorizing publication.

**SA395 (a1) state reconciliation and seven-module apply (2026-12-04).** Work ran in the
`experto-ai-web` checkout on local branch `migrate/v0.90.0`, cut from donor `develop`
`fec3fac2973b2123cdd37bb01355262bb0a1bdae`; the route is the prompt-driven port. Site commits:
`e9a3c8e` (inventory reset), `ddfcbc6` (lock ignore and state reconcile), `32ebf80` (dependency
floors), the apply's seven `Add module:` checkpoints, and `5154d6d` (applied state).

- **Recovery reconciliation.** The legacy `.quickscale/apply-recovery.yml` (2026-05-23) carried a
  pre-SA317 applied-state snapshot with no apply intent and none of the current ledger's
  `git_index_checkpoint`; the original is preserved byte-for-byte at
  `~/qs-evidence/sa395/apply-recovery.legacy-2026-05-23.yml`. The reviewed `--discard-recovery`
  path requires a loadable ledger, so a compatibility copy carrying `git_index_checkpoint: pending`
  was reconciled through that path: it rebound a fresh intent and replaced the pointer, rolling
  back no effect. The interrupted analytics 0.80.0 tree (embedded but never applied) is preserved
  at `~/qs-evidence/sa395/modules-analytics-0.80.0.tar.gz` and in the site history; it was removed
  so the candidate apply could re-embed analytics from its sealed tag, because the ledger is not
  applied-state proof.
- **Site module divergence.** The old embedded auth/blog/forms trees carried site-local edits
  (auth 32, blog 21 and forms 23 files changed versus the candidate); the candidate content
  supersedes the stale copies. The divergence inventory is
  `~/qs-evidence/sa395/module-divergence-summary.txt` plus `divergence-auth.diff` and
  `divergence-forms.diff`; slice (a2) re-expresses the real site behavior that survives the port.
- **Applied state and identities.** The candidate apply needed these corrections, in order. The
  first `--discard-recovery` invocation was refused before embedding because the live
  `.quickscale/state.lock` was untracked and the pre-candidate `.gitignore` lacked the generated
  `.quickscale/*.lock` ignore. With that ignore adopted, the next invocation passed the sealed tags
  through `--split-ref`; that override resolves remote branches only, so it was refused before
  embedding. The corrected default sealed-tag invocation embedded all seven modules and stopped at
  `poetry lock` on the site's pre-candidate dependency floors. After those floors were adopted, the
  resume (`quickscale apply --confirm-contract-adoption --yes`, reusing the recorded intent and
  completed embeds) completed with exit 0. A later `quickscale apply --confirm-contract-adoption
  --yes` returned "Nothing else to do. Configuration matches applied state." (exit 0), and no
  `apply-recovery.yml` remains. An unflagged `quickscale apply` is refused at the generated-project
  contract-vintage gate (93/186 steps satisfied) before any mutation, with no recovery ledger on
  disk; slice (a2) adopts the remaining steps and closes that gate. `quickscale status` reports all
  seven modules at v0.90.0 with clean module-content and version drift. The installed
  `quickscale_core` and `quickscale_ui` are 0.90.0 from the local wheels whose SHA-256 values equal
  the handoff table. The applied module commits equal the seal table: analytics `265904c953eb…`,
  auth `f2a9796f602e…`, blog `853b0d630f20…`, forms `f4e8b4e93184…`, notifications
  `1974c79f2d62…`, orgs `7f6d23533ba6…`, storage `553622115530…`.
- **Fixture checks.** Fresh local PostgreSQL 18.7 database `experto_ai_web_a1`: `manage.py migrate`
  exit 0 (quickscale_auth, blog, forms, notifications and orgs `0001`–`0005` applied);
  `migrate --check` exit 0; `manage.py check` exit 0 (one expected `quickscale_orgs.W008`
  tenant-M2M warning covered by the deferred MIG decision). The commands ran with `DATABASE_URL`
  set to that fresh database, a non-live `QS_NOTIFICATIONS_WEBHOOK_SECRET` (`whsec_` plus base64;
  no live secret is recorded here), and the generated non-serving `QS_ALLOW_BYPASSRLS=1`
  allowance for the local superuser role. The checked-in `.env.example` keeps the signing secret
  blank and deployment supplies the live value. New-module routes resolve and answer as documented
  for solo/local mode: `/analytics/` 302 (login), `/orgs/` 404 (solo),
  `/notifications/webhooks/resend/` 405 (POST-only), `/markdownx/upload/` and
  `/markdownx/markdownify/` 302. The site test suite reports 28 passed, 7 errors because the
  pre-candidate SQLite test settings cannot run the candidate modules' PostgreSQL migration SQL;
  slice (a2) adopts the candidate PostgreSQL test settings. Existing auth/blog page rendering still
  needs the a2 kit shell adoption (`qs_ui`, `django_htmx`, form renderer); the outstanding contract
  steps recorded in state are the a2 port work.
- **Environment and artifacts.** Docker 29.1.3, Compose 2.40.3, Python 3.14.6, Poetry 2.4.1,
  PostgreSQL 18.7 (Compose), Node 24.22.1, pnpm 11.18.0. Local apply evidence:
  `~/qs-evidence/sa395/apply-a1*.log`, `migrate-a1.log`, `migrate-check-a1.log`,
  `django-check-a1.log`, `route-probe-a1.log`, `new-module-routes-a1.log`, `site-tests-a1.log` and
  `installed-versions-a1.log`.
- **No QuickScale code change.** The candidate CLI's `--split-ref` override resolves remote
  branches only, so the sealed tags are consumed by the default 0.90.0 path. Two site-owned edits
  were needed for the candidate wiring to start: `.gitignore` gained the generated
  `.quickscale/*.lock` ignore, and user-owned `settings/base.py` imports `MODULE_SETTINGS_SCHEMA`
  (read by the managed module settings check).

<a id="sa395-a2-local-port"></a>
**SA395 (a2) local port (2026-12-04).** The prompt-driven port ran in the `experto-ai-web`
checkout on `migrate/v0.90.0` from the a1 state (`5154d6d`), donor `develop`
`fec3fac2973b2123cdd37bb01355262bb0a1bdae`; the port commits are `de836e5`, `e0076a6`, `2e43c60`, `6ad630b`, `4db2ac8`, `4780bf0`, `37969fd`, `60962ec`, `e4041fc`, `dcb1983`, `764e9ab`, `ecf793e`, `4653887` and `5534542`.

- **Generated-project contract.** `.quickscale/state.yml` records 186/186 steps and `quickscale
  status` reports no managed-file, region or module drift. On a fresh `experto_ai_web_a2` PostgreSQL
  18.7 database, `quickscale apply --confirm-contract-adoption --yes --no-docker` regenerated the
  managed wiring and recorded every step; a subsequent unflagged `quickscale apply --yes
  --no-docker` exits 0 with "Nothing else to do. Configuration matches applied state." The
  `sa214-design-layer` token import stays double-quoted after Prettier.
- **Site port.** The site settings, URLconf, views, context processors, sitemaps, Makefile/CI/Compose
  managed regions, Dockerfile, `.env.example`, ignore files, `OPERATIONS.md`, `gunicorn.conf.py`,
  `predeploy.sh`/`start.sh` and tests are on the 0.90 shapes; `railway.json` is removed. The starter
  templates-first shell and the dashboard/profile/settings/social/error pages are added. The
  project-owned marketing SPA is kept on the Tailwind 4 design layer
  (`frontend/design/tokens.css`, `@tailwindcss/vite`, `templates/spa.html`); dormant scaffold pages
  and stale tracked coverage/build artifacts are removed. The two candidate wheels
  (`quickscale_core`/`quickscale_ui` 0.90.0, SHA-256 equal to the handoff table) are committed so a
  clean checkout and CI install the exact candidate. Vite serves the SPA from `/` in development,
  proxies the backend through `QS_BACKEND_DEV_ORIGIN` (Compose sets `http://backend:8000`), aliases
  the django-vite prefix for DEBUG islands, and supplies the React Refresh preamble for the
  Django-origin SPA. Playwright owns server startup in CI; the Django-origin and unmocked contact
  submit browser checks pass. The retained `postgres_data` bootstrap is documented and verified by
  applying `db/init.sql` to the existing volume. The Compose stack also ran with
  `PORT=8001`/`QS_FRONTEND_HOST_PORT=5174`: its `predeploy.sh` migrated the
  retained database, the Vite proxy returned 201 for a real contact POST, and
  `/dashboard/` and the shell's `alpine.js` answered through the proxy. The Vite
  browser origin is a trusted CSRF origin; a seeded member logs in through the
  host and the remapped Compose origin. The host make targets load the project
  `.env`, the backend test target clears the serving runtime URL, and
  `make test-e2e` builds, migrates and seeds before running Chromium. Backup
  output is excluded from the Docker context.
- **Forms, Analytics and Auth.** `quickscale.yml` sets `forms.api_enabled: true`; the contact client
  posts to `/forms/api/contact/submit/`. The migrated `contact` preset answers 201 for the site
  payload; an unknown field answers 400 in the composed error shape. Analytics tracking-off is the
  configured local debug exclusion (`QS_ANALYTICS_ENABLED=True`, `QS_ANALYTICS_EXCLUDE_DEBUG=True`,
  `DEBUG=True`): the resolved page config is `enabled=false` with a blank key/host. Because Forms
  requires Analytics enabled at this candidate, the production fixture used a non-live
  `POSTHOG_API_KEY`; production serving needs a non-empty key unless the Forms/Analytics coupling is
  relaxed later. Tracking-on eligibility and the staff exclusion are also asserted at the page
  boundary. Effective Auth routes are login/signup/password-reset 200 and profile 302, with rendered
  noindex metadata on the anonymous pages and the authenticated profile; direct allauth owns login
  and the auth module owns profile.
- **Evidence.** Fresh `experto_ai_web_a2`: `migrate --noinput` 0, `migrate --check` 0, `manage.py
  check` 0 (expected `quickscale_orgs.W008`). Site `make check` 0: ruff/format/mypy, ESLint/Prettier/
  TypeScript, 63 backend tests passed with the tenant-isolation suite deselected, 35 frontend tests
  at 99.53% statements; the same gate passed with `QS_FRONTEND_HOST_PORT=5174`. `pnpm build` 0.
  `make test-e2e` in CI mode passed 55 Chromium tests against the disposable `experto_ai_web_e2e`
  database; the retained `experto_ai_web` fixture counts stayed 1/1, the E2E database held 1/1, a
  direct seed without `_QS_E2E_FIXTURE=1` or with a non-`_e2e` database was refused, and
  A malformed `E2E_DB=experto_ai_web#_e2e` also exited 2 before any migration or seed write. The E2E target pins the fixture frontend to 5173 and the backend to 8000, honors `QS_DB_HOST_PORT` through creation, migration, seed and serving, and a direct `pnpm test:e2e` without the fixture guard is refused; the 55-test run with an inherited remapped proxy override left the retained database at 1/1. The Medium importer previews before creating taxonomy rows, with a dry-run regression. The host-origin and
  Compose-origin login POSTs returned 302 to `/accounts/profile/` and the profile 200. The Compose
  contact POST returned 201. A `backups/sentinel.txt` was absent from the image built with the
  current context. Production-shaped launcher fixture `experto_ai_web_serve`: `./predeploy.sh` 0
  (runtime role, migrations and cache table), then `./start.sh` served `/ready/` 200 and
  `/healthcheck/` 200 through the restricted `QS_RUNTIME_DB_URL` with the JSON access log;
  `QS_ALLOW_LOCAL_MEDIA=1` was the test-deployment media allowance. Contract 186/186 and the
  unflagged `quickscale apply --yes --no-docker` 0. The retained-volume bootstrap and the Compose db
  healthcheck were verified. `bash -n`, the `gunicorn.conf.py` import, `launcher-env
  start`/`predeploy`, `runtime-url-name`, `docker compose config -q`, and the production
  `collectstatic --dry-run` (`QS_NON_DB_COMMAND=collectstatic`, `QS_SKIP_MODULE_CHECKS=all`) all
  exit 0. Roadmap check, sync-check and audit links pass; the roadmap tests pass. Logs are
  `/tmp/opencode/a2-*` and `c2-*`.
- **Remaining.** Slice (b) is the maintainer-gated deploy. The maintained Railway environment must
  set `QS_RUNTIME_DB_PASSWORD`/`QS_RUNTIME_DB_URL`, a non-empty PostHog key while Forms is enabled,
  the durable storage backend or the approved local-media allowance, remove any retired
  `QUICKSCALE_*` names, and apply the service settings through `quickscale deploy railway`; the live
  form definitions are operator-verified then. No QuickScale product-code change was needed.

**Review state (2026-12-04, post-triage; clean).** The user triage kept (1), (3) and (4) and
deferred (2) to v91 as the pending lead recorded in the roadmap. The post-triage cycle fixed the
three kept criteria on the site branch: Playwright's Django child blanks an inherited
`QS_RUNTIME_DB_URL`, uses the verified `*_e2e` `DATABASE_URL` and pins the fixture's non-serving
bypass allowance; the hosted CI Playwright step sets `_QS_E2E_FIXTURE=1`; and one shared
`e2e-fixture` target plus run environment backs `make test-e2e` and the four scoped
`make test-e2e-*` targets, including recovery from an interrupted first database initialization
and from an interrupted migration schema commit. The site delta `5154d6d..5534542` re-reviewed
clean; the site Gate is green on the delivered tree: `make check` (63 backend/35 frontend),
`make test-e2e` (55 Chromium) and the four scoped targets (5 links, 10 journeys, 20 forms,
9 responsive) all ran through the shared fixture. The 63 backend/35 frontend and 55 Chromium
results above were the `ecf793e` checkpoint. Slice (b) stays with the maintainer.

---

## Running a migration iteration

One iteration regenerates the recipient from scratch, migrates the donor into it, checks the
result, and records every gap in the [gap ledger](#gap-ledger). The recipient is never hand-edited
between iterations; a gap is fixed in QuickScale and the next iteration picks the fix up.

### Before a release is published

Build the recipient from the unreleased checkout. Run every command from the QuickScale repo root
unless a step says otherwise.

```bash
make install                   # CLI + local quickscale-core wheelhouse at the checkout's VERSION
git tag X.Y.Z -m "vX.Y.Z: QuickScale X.Y.Z"  # local only — NEVER push: a pushed version tag starts PyPI publication
make publish-modules           # push current module code to the splits/<module>-module branches and every branch reports up to date
```

`make publish-modules` refuses to run unless `HEAD` carries the local `X.Y.Z` tag matching
`VERSION`, and it needs a clean working tree: commit or stash first. Each published module adds a
`--rejoin` merge commit, so afterwards re-point the tag with
`git tag -f X.Y.Z -m "vX.Y.Z: QuickScale X.Y.Z"`. Split tags are not sealed;
`apply --split-refs-from-branches` embeds from the branches.

### One iteration

`make website-migrate-iterate DONOR=/abs/path/to/existing-beta-site RECIPIENT=/abs/path/to/throwaway-recipient`
is the one non-interactive iteration procedure. It reads slug, package, theme, and modules from the
donor's `quickscale.yml`, regenerates the throwaway recipient through a staging directory and
`quickscale apply --split-refs-from-branches`, then runs the fresh-first workflow against it.
`DRY_RUN=1` plans the regeneration only. The recipient is never hand-edited between iterations.

`BASELINE=1` (`--existing-recipient`) skips the regeneration and migrates an existing recipient in
place. The recipient must be an applied project created with `quickscale plan` and
`quickscale apply` — no hand edits, no donor content — whose slug, package, theme, and module set
match the donor's after required-module resolution; otherwise the run blocks. A recipient that is
a Git repository must also have a clean tracked working tree: uncommitted tracked changes block
the run before any mutation so the migration stays a reviewable diff on the baseline commit.
Untracked files are allowed. Nothing is removed, so the recipient's `.git` keeps the clean
baseline commit and the migration lands as a reviewable diff on top of it. Without `BASELINE=1`,
the promotion journal is written beside the destination before the applied project exists, and
the journal advances through its initializing, applying, prepared, published and discarding
phases. The applied project is built in `.<recipient>.stage`, the previous recipient is moved
aside to `.<recipient>.previous`, and the staged project is published into the recipient path.
That second move is the commit point: before it, a failed or interrupted iteration restores the
previous recipient; after it, the iteration never rolls back and the next run finishes the
retained cleanup instead. When the final move and the restore both fail, or recovery cannot
prove the recorded identities, the tool refuses to guess: the previous recipient may remain only
in `.<recipient>.previous` while the recipient pathname is absent, and the retained tree, staged
tree and journal are preserved until you reconcile the evidence and rerun. The previous recipient
stays in `.<recipient>.previous` until the
publish commits, with `.qs-retained-owner` as its ownership marker; the published recipient
carries `.qs-published-owner` while the retained tree and the journal exist. The staged apply
runs inside the journal-recorded `run` directory, whose `.qs-stage-owner` marker carries the
run token. A staging directory without a promotion journal, empty or not, is never deleted; inspect it
and remove it yourself. Keep the staging, run, retained, journal and all three ownership markers
(the run's `.qs-stage-owner`, the retained `.qs-retained-owner` and the published
`.qs-published-owner`) in place when a run blocks, and rerun the same command to recover; inspect
the journal before removing any of them. Rerunning `make website-migrate-iterate` recovers a
journal-backed interruption first: the tool resolves the recorded phase before it regenerates,
restoring the previous recipient before the commit point or finishing the recorded cleanup after
it. A `fresh-first` run has no promotion journal and no such recovery state; resume it from its
report and `MIGRATION_PROMPT.md` continuation instead of expecting an automatic retry. The
recipient's `.git` is replaced only when the new project is published.

The iteration runs under the repository's Poetry environment, whose `quickscale` shadows the
installed CLI, so an unreleased target version resolves its lockstep `quickscale-core` pin only
through the wheelhouse `make install` staged:

```bash
export QS_LOCAL_WHEELHOUSE="$(readlink -f ~/.local/share/quickscale/current)/quickscale_wheels"
```

The tool starts the recipient's Compose database service under a unique run-owned Compose project
for the database-backed verification command and runs the stack in the recipient's own Poetry
environment. Host-run `poetry run pytest`
still reads the recipient `.env`, needs a PostgreSQL 18 service on `localhost:5432`, and runs with
the generated `make test-backend` allowance (`QS_ALLOW_BYPASSRLS=1`). Its test-database
creation needs a role allowed to create databases; when `.env.example` declares the restricted
runtime role, export `QS_RUNTIME_DB_URL=` so the command falls back to the superuser
`DATABASE_URL`.

Check the iteration by the run report, the remaining items in `$RECIPIENT/MIGRATION_PROMPT.md`,
and the donor's pytest and Vitest suites run in the recipient. A recorded pre-port surface — a
failed `pnpm build`, `poetry run pytest`, or `pnpm test` that belongs to the donor's manual-port
work — appears as a failed verification result and a remaining action, not a blocker. Live-site
Playwright and screenshot parity against the live site are manual maintainer work in the final
iteration only; agent-run browser checks stay on local fixtures.

Write a persistent JSON report with `--report-path`. The destination must be outside the
recipient and the promotion paths; use a sibling or temporary path such as
`../migration-report.json` or `/tmp/migration-report.json`, not `$RECIPIENT/run.json`. The
command refuses a destination that names or walks through a promotion-owned path before it
mutates anything, and it publishes to the resolved destination it admitted rather than
re-resolving a link that changed during the run.

### After a fix

| Fix lands in | Before the next iteration |
|---|---|
| migration tool, generator, theme, CLI | `make install` |
| a module under `quickscale_modules/` | `make install`, commit, `git tag -f X.Y.Z -m "vX.Y.Z: QuickScale X.Y.Z"`, `make publish-modules` |
| playbook only | nothing |

### After sealing and after publication

For the M5 cutover the split tags are sealed before PyPI publication: drop
`--split-refs-from-branches` and the local tag steps, and pin the recipient to the sealed refs and
local wheels named in the [M5 handoff](#m5-candidate-and-operator-handoff). After publication the
published CLI resolves the same sealed tags; repin the recipient to the released packages.

## Gap ledger

Every gap an iteration finds gets one row, and a row is closed only by the evidence it names.
The final iteration runs with every row closed. A completed run emits its unresolved gaps in
the recipient prompt's remaining-work form; the maintainer lifts the rows the iteration leaves
open into this table.

Open rows go in this table; closed rows are deleted (their evidence lives in git history). No row is open.

| ID | Found in iteration | Gap | Kind | Resolution | Evidence | Status |
|---|---|---|---|---|---|---|

- **ID** — `G-NNN`, never reused.
- **Kind** — `tool fix`, `playbook step`, `project decision`, or `upstream to module`.
- **Evidence** — a test name, commit, or iteration whose check shows the gap gone. A masked
  screenshot region or an adapted or excluded donor test is a `project decision` row that says why.
- **Status** — `open` or `closed`.

---

## One approach for a major catch-up

| Approach | Working directory | What gets copied | Use when |
|----------|------------------|-----------------|----------|
| **Fresh-first** | Fresh scaffold at `/tmp/xxxx` | Custom content from existing project → fresh scaffold | You want a clean starting point; infrastructure is correct from the start |

Fresh-first executes through local verification on a throwaway recipient. The fresh scaffold
already has a correct, up-to-date `Dockerfile`, `start.sh`, `pyproject.toml`, and frontend build
config with no merges required.

After the initial catch-up, use **ongoing maintenance** for all future updates.

## Deterministic automation boundary

- **Fresh-first** is the deterministic automation target. The shipped target mutates the throwaway recipient and runs local verification by default; final repo replacement, push, deploy, secret setup, and smoke approval remain explicit operator steps.
- The workflow must avoid copying `.git`, `media/`, `.env`, or `poetry.lock` between projects. Generate derived artifacts only in the active working tree when the workflow explicitly reaches that step.

The compatibility preflight uses these effective runtime sources while preserving donor precedence:

| Mode | `settings/production.py` | `start.sh` | `Dockerfile` |
|---|---|---|---|
| Fresh-first | donor | recipient | recipient |

The effective `settings/production.py` must select its database through the versioned QuickScale
runtime settings facade (`from quickscale_core.runtime.settings import resolve_runtime_database_url`);
the facade declares the command allowlists once. The current shape reads the runtime inputs through
`quickscale_core.runtime.env` (`runtime_database_url(config)`, `privileged_command()`,
`non_db_command()`, `allow_local_media(config)`) and the bypass flag through
`quickscale_core.runtime.privilege.bypass_rls_enabled()`, and `DATABASES["default"]` parses the
facade call's result with no later statement superseding it. A recognized pre-facade file has
its inline database/command-selection block rewritten onto the facade by the migration, plus the
literal media read in the production media guard replaced with the package-owned
`allow_local_media(config)` helper and a project-level decouple priming read added; every other
donor setting is carried unchanged and the migration reports that `production.py` edit in its
changed-file diff. A facade-shaped file that still reads the literals is refused before mutation
with the SA486 adoption steps. The preflight refuses an inline copy the rewrite does
not recognize.
Every use of `QS_PRIVILEGED_COMMAND` or `QS_NON_DB_COMMAND` in the effective
launchers must use a supported static assignment form. The generated `predeploy.sh` derives the
runtime URL's name from `python -m quickscale_core.runtime.env runtime-url-name` and clears it only
through that alias; an unproven alias is refused. Computed, continued, concatenated, unknown, or
otherwise unresolved values, persistent Docker `ENV` assignments, mismatched `manage.py` arguments,
and privileged commands that do not clear the runtime URL block the workflow before any project
file changes. Unguarded `manage.py` invocations of commands covered by those allowlists also block;
the generated required command set must remain complete, and the effective Dockerfile must retain
exactly one canonical `CMD ["./start.sh"]` runtime entrypoint.

---

## Fresh-first workflow — owned by the tool

`make website-migrate-fresh` is the sole executable mutation workflow; the tool performs the
fresh-first phases end to end and writes `MIGRATION_PROMPT.md` with every remaining manual action.
Do not re-derive its phases by hand. If a run stops partial, resume from the report's last
completed deterministic step (`completed_steps`, `skipped_steps`, `changed_files`,
`verification_results`) instead of rerunning earlier file mutations. The two operator actions
below remain after a successful run.

### Step 9 — Smoke-test locally

```bash
cd "$RECIPIENT"
quickscale up
# http://localhost:8000/                — existing project home page renders
# http://localhost:8000/admin/          — Django admin loads
# http://localhost:8000/social          — if social module present: link tree page
# http://localhost:8000/social/embeds   — if social module present: embeds page
# All custom routes from App.tsx work (About, Services, Properties, etc.)
# Django admin → all new module admin sections visible
```

---

### Step 10 — Push to the production git repo

The result is in the RECIPIENT directory (`/tmp/xxxx`). Railway is watching the existing project's
git repo. Copy the result there to deploy.

```bash
EXISTING_REPO="$HOME/Code/bap-web"   # the repo Railway is connected to

cd "$EXISTING_REPO"
git status   # stash or commit any pending work
git checkout -b migrate/fresh-scaffold

# Replace all tracked files with the fresh result (preserves git history)
rsync -a --delete \
    --exclude='.git' \
    --exclude='media/' \
    --exclude='.env' \
    --exclude='poetry.lock' \
    "$RECIPIENT/" ./

# Re-generate the lockfile in the existing repo context
poetry lock

git add -A
git commit -m "chore: rebuild on fresh qs scaffold ($(basename $RECIPIENT))"

# Push and open the PR. Do not let the merge trigger the first migrated
# deployment: Railway watches this repo, and an auto-deploy does not apply the
# API service settings. Disable the service's auto-deploy (or keep the merged
# commit un-deployed), then run the operator-gated
# `quickscale deploy railway` from the merged checkout. It applies the
# contract's settings, reads them back, clears any legacy Config File path,
# and only then deploys.
git push origin migrate/fresh-scaffold
```

---

## File classification reference

What happens to each file during the fresh-first workflow.

| File / directory | Disposition (DONOR=existing project) |
|-----------------|--------------------------------------|
| `Dockerfile` | keep RECIPIENT's (already correct) |
| `start.sh` | keep RECIPIENT's, fixing package refs during identity reconciliation; it strips the superuser and dedicated backup database URLs and runs no schema work |
| `predeploy.sh` | keep RECIPIENT's; it provisions the runtime role and owns migrations and the cache table as Railway's pre-deploy command |
| `docker-compose.yml` | keep RECIPIENT's |
| `.pre-commit-config.yaml` | keep RECIPIENT's |
| `frontend/vite.config.ts`, `tsconfig*.json` | keep RECIPIENT's |
| `frontend/src/hooks/useModules.ts` | keep RECIPIENT's — project-agnostic per SA106 (no baked identity; runtime from `window.__QUICKSCALE__`) |
| `frontend/src/main.tsx` | keep RECIPIENT's (byte-identical only among projects from the same theme version; legacy pre-SA107 or customized recipients must compare/review for boot-validation and public-surface-handoff parity — parity is not proven) |
| `pyproject.toml` | keep RECIPIENT's; add any missing path deps from donor |
| `frontend/package.json` | keep RECIPIENT's identity and scripts; merge donor-only `dependencies`/`devDependencies` and report every version conflict, keeping the recipient's version |
| `quickscale.yml` | keep RECIPIENT's (already has target modules) |
| `.quickscale/state.yml` | keep RECIPIENT's authoritative state; reconcile project identity and package-prefixed managed-file keys under the state lock |
| `<pkg>/settings/modules.py` | auto-generated — keep RECIPIENT's |
| `<pkg>/urls_modules.py` | auto-generated — keep RECIPIENT's |
| `railway.json` / `railway.toml` | delete from RECIPIENT — Railway no longer reads Config as Code; `quickscale deploy railway` applies the contract's settings through the API and clears the Config File path |
| `modules/` | already embedded in RECIPIENT — keep |
| `frontend/src/App.tsx` | copy from donor (custom routing); shipped gated routes (React.lazy via SA105) guaranteed only for **fresh current-theme recipients**; legacy/customized recipients must review/reconcile App.tsx |
| `frontend/src/pages/` (custom) | copy pages only in DONOR (Home, About, etc.) |
| `frontend/src/pages/` (scaffold) | keep RECIPIENT's (fresher; all module pages already present as dormant files per SA105) |
| `frontend/src/components/` (custom) | copy from donor (home/, layout/, shared/, seo/, properties/) |
| `frontend/src/components/ui/` | keep RECIPIENT's (fresh shadcn) |
| `frontend/src/components/` (new modules) | keep RECIPIENT's (social/, forms/ — present as SA105 dormant files in fresh scaffold) |
| `frontend/src/assets/`, `data/`, `types/`, `stores/` | copy from donor |
| `<pkg>/urls.py`, `views.py`, `middleware.py`, `sitemaps.py`, `context_processors.py` | copy from donor |
| `<pkg>/settings/production.py` | copy from donor |
| `<pkg>/settings/base.py`, `local.py` | keep RECIPIENT's |
| `<project app>/` (beside `manage.py`) | detect, copy from donor without `migrations/`, register in `<pkg>/settings/base.py`, mount its `urls.py` in `<pkg>/urls.py`, regenerate migrations before `migrate` |
| `media/`, `.env`, `poetry.lock` | never copy; the throwaway recipient's `.env` receives identity-only reconciliation for local verification and remains excluded from repo replacement |

---

## Strategy 2: Ongoing maintenance

Use this after the initial catch-up. The beta site is current — just keeping it there.

### 2a — Update existing module code

```bash
cd ~/Code/bap-web
git checkout -b update/qs-v<version>
quickscale update              # pulls latest for all installed modules via git subtree
git diff HEAD                  # review changes to managed files
quickscale manage migrate      # apply any new migrations
pytest
cd frontend && pnpm test && cd ..
git add -A && git commit -m "chore: update quickscale modules to v<version>"
```

### 2b — Add a single new module

```bash
cd ~/Code/bap-web
git checkout -b feat/add-<module>

# 1. Add module to quickscale.yml under modules:
#    <module>: null
#    (or with config options — see module.yml in reference project)

quickscale apply               # embeds module, regenerates wiring
quickscale manage migrate

# 2. Fresh current-theme generations ship every module surface as dormant files (SA105) — no manual copy needed. If surfaces are missing, do not assume they exist; stop and handle manually first.
# 3. Add route in App.tsx if it's a dashboard page (not needed for public-surface pages; renderQuickScaleRoot() dispatches public-social surfaces after validateQuickScaleConfig() validates the seam)

pytest && cd frontend && pnpm test && cd ..
git add -A && git commit -m "feat: add <module> module"
```

## Module-specific environment variables

Set in Railway dashboard before deploying. Required only for the listed modules.

### `storage`

See [railway.md § Minimum environment variable contract](../deployment/railway-operations.md#media-storage-on-railway) for the canonical env var list (S3 and R2 variants).

### `notifications`

The module reads its vendor values from the environment: `RESEND_API_KEY` and
`QS_NOTIFICATIONS_WEBHOOK_SECRET` (the Resend endpoint's signing secret, one per
environment). Sender and Resend domain come from `quickscale.yml` through `quickscale apply`.
Delete any old `EMAIL_*` and `DEFAULT_FROM_EMAIL` variables: the module owns mail settings. A
Resend account sends every event to every endpoint, so remove a rehearsal environment's
endpoint once the production one is live.

### `backups`

No env vars for local backups. For remote S3/R2 backups, configure via BackupPolicy admin.

### `social`

No env vars. Configure links and embeds via Django admin after migration.

---

## Railway deployment

Proven on the `bap-web` cutover (an in-place replacement on Railway). The recipient's
`CUTOVER.md` holds the full procedure and its run record. Rehearse on a non-production
environment first, then repeat on production as a separate step.

---

## M5 candidate and operator handoff

Use the version-stamped `v90` revision, local core/UI/CLI wheels from that revision, and its
approved sealed module refs. Follow the unpublished wheelhouse procedure in
[versioning](../technical/versioning.md) and Phases 1–5 of the
[publish procedure](../technical/publish_procedure.md). Record the commit and wheel hashes,
module seal SHAs, donor revision, and the supported tool or prompt-driven migration route.
Provide the wheels through the maintainer's site build inputs and verify the installed
versions, resolved wheel provenance, and module refs before starting traffic. Public PyPI
publication follows both sites' accepted evidence.

Both site ports apply the [settled deferred-protection placements](#deferred-protection-placements):
SA395 and SA396 verify the workflow each recorded hazard requires on their migrated fixture, record
that check with the site's pass/fail evidence, and do not move any slice before migration.

The local port records the exact validation commands, results, ownership changes, required
environment variable names, release candidate identity, and rollback drill. Keep live evidence
in the site maintainer's `CUTOVER.md`. The maintainer executes the gated deployment, records the deploy's pre-clear output (the non-null
Config File path and verified project/environment/service IDs) before authorizing the clear,
confirms the same-instance cleared path and settings after the readback, confirms the running revision, verifies the agreed
anonymous and authenticated journeys, and records the revert rehearsal and data recovery point. Record that owner-only administration and
public-assets policy hold. Give the release operator the resulting revision and pass/fail
record for each site. If the candidate code, runtime artifacts, or seals change, repeat the
affected checks on both shapes before authorizing publication.

For the `bap-web` demo cleanup, record the exact approved listing IDs and expected cascades,
the recovery artifact and disposable recovery drill, and confirmation that the same unrelated
listing IDs remain after the deletion. Record the served sitemap check with the live acceptance.

---

## Checklists

### Initial catch-up checklist

```
[ ] DONOR and RECIPIENT paths confirmed
[ ] Fresh-first throwaway recipient prepared
[ ] Local smoke-test completed — existing pages intact and new module pages work
[ ] Result committed or staged in the target repo
[ ] Module env vars set in Railway (storage, notifications if added)
[ ] Recorded the deploy's pre-clear output (the non-null Config File path and verified project/environment/service IDs) before authorizing the clear
[ ] Merged to main with auto-deploy disabled; the first migrated deployment ran through the operator-gated `quickscale deploy railway` and was confirmed
[ ] Recorded the same-instance cleared path and verified settings after the deploy readback
[ ] Migrations visible in Railway logs
[ ] Production smoke-test passed
```

### Manual maintainer check (outside repo automation)

Per `decisions.md §Beta-Site External Verification Scope`, verifying and
patching the *live* deployed state of `bap-web` is out of
scope for repo automation and any coding-agent session. A local checkout can be
inspected read-only for migration planning, but does not prove deployed state. This is a
manual maintainer action, not a roadmap.md checklist item:

```
[ ] bap-web: diff deployed start.sh + settings/production.py against
    current templates; record Redis presence for deployment history and reconcile
    SA63/SA68's complete env-pair bridge before invoking the current maintainer tool
[ ] Record the outcome here (date, Redis state, whether a patch was needed)
```

*(Not yet performed — no entry below. Add one after the next manual check.)*

### Ongoing maintenance checklist

```
[ ] Branch created
[ ] quickscale update ran (for module code updates)
[ ] quickscale apply ran (for new module additions)
[ ] quickscale manage migrate ran
[ ] Blog/crm/listings/forms/social dormant surfaces present (fresh current-theme generation ships them as SA105 dormant files); if any are missing, confirm/reconcile them before proceeding
[ ] pytest passes; pnpm test passes
[ ] Env vars set in Railway for any new modules
[ ] Merged to main; Railway deployment confirmed
```

## Pre-facade donor settings

The tool requires the effective `settings/production.py` to select its database through
`quickscale_core.runtime.settings.resolve_runtime_database_url`. A recognized pre-facade block
(including the old `"migrate" in sys.argv` branch) is rewritten onto the facade together with the
media guard's literal read and a project-level decouple priming read, and the rest of the donor
configuration is carried unchanged. An unrecognized shape, or any extra direct `DATABASE_URL`
read outside the serving-gated selection, is refused before mutation.
Redis presence never justifies a launcher-first run.

## AI assistant continuation guide

Use this when the maintainer tool is only partially implemented or stops before local verification completes.

1. Read this playbook, the current [v0.89.0 release note](../releases/release-v0.89.0.md), and the historical [v0.81.0 tooling note](../releases/release-v0.81.0.md) before changing the automation behavior.
2. Treat the provided `DONOR` and `RECIPIENT` values as authoritative rather than inferring roles from directory names.
3. For an iterate run that stopped with a promotion journal (the report's regeneration phase failed, or its pending action is `rerun-to-recover-promotion`), rerun the same iterate command first. Journal recovery restores the previous recipient before the commit point or finishes the recorded cleanup after it, and only then does regeneration begin. Resume from the last completed deterministic step in the tool's report — and from `MIGRATION_PROMPT.md` in the recipient after a completed run — for a fresh-first run, or for an iterate run already past the promotion boundary with no journal, instead of rerunning earlier destructive steps.
4. The tool owns the fresh-first phase order; resume from its report instead of re-deriving the phases, after any journal-backed iterate retry has completed.
5. If a step would require guessing about module adoption, deploy timing, or secrets, stop, record the skipped work in `skipped_steps`, and leave the operator follow-up in `pending_manual_actions`.
6. The minimum handoff payload for partial automation is `mode`, `completed_steps`, `skipped_steps`, `changed_files`, and `pending_manual_actions`.

---

## Troubleshooting

### `quickscale apply` reports "module already embedded"

The module directory exists in `modules/` but was missing from `quickscale.yml`. Add it and
re-run apply — it skips re-embedding and only updates the wiring files.

### `quickscale update` reports merge conflicts in `modules/<name>/`

Local edits exist in a module directory. Stash or commit first. To contribute the edits upstream:
`quickscale push --module <name>`.

### Frontend build fails after the fresh-first file-copy steps

A copied file imports something not yet present in the recipient. Read the build error message,
find the missing import in the donor's `frontend/src/`, and copy only that file.

### `tomli_w` not installed

```bash
pip install tomli-w
```

Or run the pyproject.toml path-dependency sync manually: add every donor
`path` dependency that is missing from the recipient and whose target already
exists inside the recipient, keep the recipient's fresher non-path dependency
versions, and leave the recipient's `[tool.pytest.ini_options]` block unchanged.

### Social pages return 404 on production

`quickscale apply` generates the Django URL for `/social` in `urls_modules.py`. Confirm it ran
and that `urls_modules.py` includes the social patterns. Redeploy after running apply.

### New module admin section missing after deployment

Migrations did not run. Check Railway deployment logs. Run manually if needed:

```bash
railway run --service <slug> python manage.py migrate
```

### Dockerfile build fails (PostgreSQL 18 client step)

Requires `python:3.14-slim-bookworm` (explicit Debian variant), not `python:3.14-slim`.
Verify the fresh scaffold still uses `python:3.14-slim-bookworm` before continuing.

### `django-markdownx` import error at startup

The blog module requires `django-markdownx`. Confirm the fresh scaffold already includes it before rerunning `poetry lock && poetry install`.
