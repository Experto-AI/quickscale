# Generated-File Ownership Categories (Website-Migration Taxonomy)

> **Related docs**: [Generated Project Structure](generated_project_structure.md) | [Project migration procedure](project_migration_procedure.md)

**Purpose:** Rules for generated-file ownership during website migration, and the inventory of the `INTENTIONALLY_UNMANAGED` categories carried by `quickscale_devtools/website_migration/`. Existing files in these categories are never structurally replaced or merged; a path may still take part in copy-if-missing adoption or the fresh scaffold's one-time identity reconciliation, neither of which overwrites user-owned contents.

## Rules

**Rule:** The website-migration maintainer tooling
(``quickscale_devtools/website_migration/``) carries a file taxonomy that
classifies every generator-emitted file by its migration path. The taxonomy
combines explicit path tuples with operation-derived directory selectors; a conformance gate
(``test_website_migration_ownership_conformance.py``) derives the expected file
inventory from the template tree (``quickscale_core/generator/templates/``)
and asserts every emitted file is classified.

**Key policy rules:**

1. **``settings/production.py`` is donor-owned; the tool owns rewriting a
   recognized pre-facade database-selection block onto the facade.** The
   fresh-first migration path copies the **donor's**
   ``settings/production.py`` onto the fresh recipient (via
   ``FRESH_FIRST_REQUIRED_DONOR_PACKAGE_FILES`` and
   ``FRESH_FIRST_DONOR_DJANGO_FILES``).  The donor's production settings carry
   the real deploy-time configuration and must not be replaced by the fresh
   scaffold's defaults.  The effective file must call the versioned
   ``quickscale_core.runtime.settings`` facade.  When the donor file predates
   the facade, the migration rewrites only its inline database/command-selection
   block onto ``resolve_runtime_database_url`` (reusing the donor's canonical
   read names) and carries every other donor setting unchanged, naming the
   rewritten line span and each carried setting in the report; it never asks
   the read-only donor repository to adopt the facade.  Shapes the rewrite does
   not recognize, and rewritten files whose database selection still does not
   resolve through the facade, are refused before any mutation.  Ownership of
   the site customizations therefore stays donor-side, while ownership of the
   database-selection contract moves to the tool, which re-expresses it
   versioned rather than copying it forward.

2. **``start.sh``, ``predeploy.sh``, ``gunicorn.conf.py`` and
   ``.railway/railway.py`` follow the recipient scaffold's identity.** The
   fresh scaffold's launchers, its Gunicorn configuration and its generated
   Railway Python IaC file are the effective copies and are reconciled in
   place: their embedded slug/package references follow the reconciled
   identity, so the createcachetable env-pair fix, the pre-deploy schema split,
   the shared access-log policy and the declared service name and ``PARTIAL``
   reach the migrated project through the fresh-first path. Classified under
   ``FRESH_FIRST_IDENTITY_ROOT_FILES``; the privileged command contract is
   read from ``predeploy.sh``, and the Gunicorn config carries no
   identity-bearing value for the rewrite to change. A donor's Railway
   definition is never copied over the recipient's IaC file: identity
   reconciliation rewrites only its declared identity tokens (the
   ``project(...)`` name, the service name and ``PARTIAL``) in the recipient copy.

3. **``INTENTIONALLY_UNMANAGED`` is an explicit-only replacement/merge
   ownership class.** Existing files listed there are deliberately outside
   structural replacement and merge paths. A listed path may be created only
   by an explicit copy-if-missing adoption rule, which never overwrites an
   existing user-owned file. The tuple must be empty unless a current template has a
   documented exemption rationale in
   § Inventory below. A
   listed file may also receive fresh-first identity-only reconciliation when
   it contains scaffold-derived slug, package, database-role, or frontend
   package values; that bounded rewrite does not transfer file ownership. No
   implicit fallback — every emitted file must be explicitly accounted for.

4. **The conformance gate fails on unclassified files.**  When a new template
   is added or an existing template is renamed without updating the taxonomy,
   the gate surfaces the gap as a test failure listing every unclassified
   emitted path.  This is the systematic prevention for the class of defect
   where a new or renamed template file is silently missed by the migration
   path (e.g. ``start.sh``/``production.py``).  Data-driven outputs join the
   same inventory through the generator's dynamic-output owner map, which the
   migration classifier consumes, so the family of managed island shims is
   covered without enumerating its file names.

5. **Every ``INTENTIONALLY_UNMANAGED`` entry carries an explicit category and
   rationale.** No entry may be added without stating why that generated file is
   deliberately outside replacement and merge paths. The inventory itself
   (categories U1–U13, § Inventory) is data the
   conformance gate cross-checks, not policy.

6. **Directory-level classification support.** The conformance gate
   (``_classify_emitted_path``) checks whether any parent directory of an
   emitted path appears in the classified map as a directory entry (path
   ending in ``/``).  This allows grouping many files under a common
   directory without enumerating every path individually. The conflict gate
   derives replacement, merge, and copy-if-missing dispositions from the same
   constants used by the executor. It prevents a path from being both
   structurally replaced/merged and ``INTENTIONALLY_UNMANAGED``; identity-only
   reconciliation and copy-if-missing adoption are the permitted overlaps
   because neither overwrites user-owned contents.

7. **``MODE_REQUIRED_SPECS`` entries are classification sources, not mutation
   authority.**
   The website-migration preflight validation specs
   (``COMMON_REQUIRED_SPECS`` and ``MODE_REQUIRED_SPECS`` in the
   ``quickscale_devtools.website_migration`` package) define files and directories that must exist
   before a migration step can proceed. Some specs independently appear in an
   executor-owned replacement or merge disposition, but merely being required
   does not make a path structurally managed. The conformance test includes
   all ``MODE_REQUIRED_SPECS`` entries as classification sources. The
   operation-derived disposition model, not this preflight list, decides
   whether overlap with ``INTENTIONALLY_UNMANAGED`` is a conflict.

8. **Fresh-first identity reconciliation covers the complete generated
   identity seam.** The recipient is a newly generated scaffold,
   so changing its identity must reconcile every generated occurrence of the
   old slug/package, including derived database role/password values and the
   frontend package name. Reconciliation is field-aware when the source slug
   and package share one token, token-boundary-aware for underscore-bearing
   slugs, and non-cascading. A file can remain user-owned and structurally
   unmanaged while participating in this one-time identity rewrite.

9. **Every structural executor path has an operation-derived disposition.**
   The conformance gate models direct file replacement, directory replacement,
   donor-authoritative merge, and copy-if-missing adoption from the executor's
   constants and selectors. This includes fresh-first component and utility
   directory replacement; a path
   cannot remain ``INTENTIONALLY_UNMANAGED`` merely because the mutation is
   implemented by a directory walk or a dedicated merge helper rather than a
   named copy tuple.

10. **The project-owned design layer is never overwritten.** The
    ``showcase_react`` theme ships ``frontend/design/`` as one folder holding
    the Tailwind 4 entry and token stylesheet, fonts, and brand assets
    (``INTENTIONALLY_UNMANAGED`` directory entry). No QuickScale upgrade or
    ``quickscale apply`` run replaces or merges its files. The website-migration
    tool ports the donor's design into it once (the ``port-donor-design``
    step): every file of a donor that carries its own design layer, or the
    legacy ``frontend/src/index.css`` and ``frontend/tailwind.config.js``
    sources for a donor generated before the layer existed. A donor whose
    design entry predates Tailwind 4 is refused before mutation with the
    ``sa365-tailwind4-theme`` adoption step; the tool does not convert a
    Tailwind 3 design. The React entry ``frontend/src/index.css`` imports the
    layer, and the Django-rendered shell resolves the same tokens through that
    entry, so React and Django share one design source.

11. **Project-owned app migrations: donor files carry byte for byte,
    ``makemigrations`` adds only a delta.** The fresh-first migration copies a
    donor project-owned app with its migration files byte for byte (names,
    dependencies, operations) when the donor app declares migrations, and
    ``makemigrations`` then adds only a delta migration for model changes,
    chained from the carried leaf. A database that applied the donor's files
    follows the same graph, and carried data operations never re-run under a
    renamed file. Apps without donor migrations keep recipient-local
    regeneration of their initial migration. The tool fails closed before
    ``migrate``, naming the file and construct, when a donor migration cannot
    be carried safely (uncompilable or unparseable file, a dependency form
    outside the classified literal and swappable forms, a model-less app
    declaring migrations) or when a donor edge does not resolve in the
    recipient migration inventory after copy and registration; a delta needing
    a manual decision (rename, non-null field without a default) fails closed
    through the fail-closed ``makemigrations`` instead of consuming terminal
    input or writing a guessed delta. Cross-app dependencies in donor
    migrations carry as written when they resolve in the recipient inventory.
    The report, the planned action, and the handoff prompt name every carried
    donor migration file and the regeneration disposition of apps without
    donor migrations. The tool does not statically prove a carried callback is
    compatible with the delta model state; a callback that depends on state a
    later donor migration removed fails at the recipient's ``migrate`` before
    any deploy, and the named carry inventory is what the handoff review
    checks.

## Inventory

Entries are organized by category. Add new entries to the appropriate category;
add a new category only when the existing ones do not fit, with rationale. Every
generator-emitted file must be explicitly accounted for — the conformance gate
(`test_website_migration_ownership_conformance.py`) derives the expected inventory
from the template tree and fails on any unclassified path.

### Settings files and the runtime facade

``{package}/settings/base.py``, ``production.py``, ``local.py`` and ``modules.py`` are user-owned
and not ``INTENTIONALLY_UNMANAGED``: ``production.py`` is donor-owned (rule 1), the others are
recipient-owned fresh-first requirements. All import their runtime contracts from
``quickscale_core.runtime.settings``.

### Gunicorn access-log configuration

``gunicorn.conf.py`` is the generated project root's Gunicorn configuration.  It binds Gunicorn's
access handlers to ``quickscale_core.runtime.settings.JsonFormatter`` and declares the bounded
access format, and the generated ``start.sh`` passes it with
``--config ./gunicorn.conf.py``.  It is classified under
``FRESH_FIRST_IDENTITY_ROOT_FILES``: the fresh scaffold's copy is effective, and the file carries
no project identity value for the one-time rewrite to change.  The project owns the file after
generation; later changes arrive as the ``sa493-gunicorn-access-log-policy`` adoption step.

### Managed Tailwind source list

``frontend/src/quickscaleSources.css`` is the generated project's managed
Tailwind 4 ``@source`` list.  It names the project's ``templates/``, every
embedded ``modules/<name>/`` folder, and ``src/islands/`` so a utility written
only in a Django template is emitted; the theme's user-owned
``frontend/src/index.css`` imports it once.  It is classified as a
recipient-managed protected root file
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copy and never writes donor content over it, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate it
from the embedded module set under the managed-file hash guard, so a module
that joins or leaves the project changes only this managed file.

### Managed island registry and Vite shims

``frontend/src/quickscaleIslands.ts`` is the generated project's managed island
registry and ``frontend/src/islands/quickscale/`` holds the managed Vite
shims: one ``.ts`` entry per island declared in an installed module's manifest
``islands:`` section.  ``quickscale apply``, ``quickscale update`` and
``quickscale remove`` regenerate both from the embedded module set, and the
shim directory is managed wholesale — a ``.ts`` file no current declaration
names is stale output and is deleted.  The generator's dynamic-output owner
map declares both paths, and the migration classifier consumes that map: a
donor's generated shim is compared with the recipient's generated copy and
classified ``generated-untouched`` or ``generated-customized``, never
``project-owned``, and donor shim content is never written over the
recipient's managed copy.  A project's own island under
``frontend/src/islands/`` (for example ``PropertyMap.tsx``) names no owner
entry and stays project-owned.

### Managed dev-proxy route list

``frontend/src/quickscaleRoutes.ts`` is the generated project's managed Vite
dev-proxy route list.  It names every installed module's manifest-declared URL
mount (``url_includes`` and ``pre_home_url_includes``, normalized to one
leading slash and no trailing slash), and the user-owned
``frontend/vite.config.ts`` imports ``QS_DEV_PROXY_ROUTES`` and spreads it
into ``server.proxy``; the config keeps only the project-owned core prefixes
(``/admin``, ``/healthcheck``, ``/_quickscale`` and the Django ``/static``
exception).  Rule 7 rejects a module mount written as a proxy literal in the
theme config.  It is classified as a recipient-managed protected root file
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copy and never writes donor content over it, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate it
from the embedded module set under the managed-file hash guard, so a module
that joins or leaves the project changes only this managed file.

### Managed UI kit stylesheet

``frontend/src/quickscaleUi.css`` is the generated project's managed QuickScale
UI kit stylesheet: the ``@layer components`` component classes (``.qs-btn``,
``.qs-card``, ``.qs-input`` and the rest of the kit v1 set) on the project
design tokens, with each widget state expressed through Radix's attributes
(``data-state``, ``aria-*``).  Its first line stamps the QuickScale version
that rendered it.  The theme's user-owned ``frontend/src/index.css`` imports
it once after the managed ``@source`` list so Tailwind compiles the classes;
the generated ``templates/base.html`` renders its header, main region, flash
messages and footer through the ``qs_ui`` partials, so the kit classes reach
the server-rendered shell without a hand-written stylesheet block.
It is classified as a recipient-managed protected root file
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copy and never writes donor content over it, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate it
from the installed QuickScale version under the managed-file hash guard, so a
local edit is reported as drift and a kit release changes only this managed
file plus its import adoption step.

### Managed CI environment file

``.github/quickscale-ci-env`` is the generated project's managed CI
environment file: it carries each installed module's declared non-live CI
placeholders (the manifest's ``ci_env`` section, keyed by the declaring
option so a renamed ``*_env_var`` follows the project's configuration) as one
``NAME=value`` line per entry.  The generated ``.github/workflows/ci.yml``
stays user-owned and names no module value: it appends this file to GitHub
Actions' ``$GITHUB_ENV`` in one load step, because a workflow has no include
directive.  It is classified as a recipient-managed protected root file
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copy and never writes donor content over it, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate it
under the managed-file hash guard, so a local edit is reported as drift and a
module release that changes a placeholder changes only this managed file.

### Managed operations page

``quickscale-operations.md`` is the generated project's managed operations
page: it renders each installed module's declared operations text (the
manifest's ``operations`` section) — vendor versions, webhook events, and
endpoints, with the module's declared values, core contract tokens, and
configured options resolved — and the user-owned ``OPERATIONS.md`` links it
once, because Markdown has no include directive.  It is classified as a
recipient-managed protected root file
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copy and never writes donor content over it, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate it
under the managed-file hash guard, so a local edit is reported as drift and a
module release that changes its operations text changes only this managed
file.

### Managed analytics reader assets

``frontend/src/quickscaleAnalytics.ts`` is the generated project's managed
PostHog reader implementation and ``frontend/src/posthog-js.d.ts`` is its
managed ambient declaration pair; ``frontend/src/analytics.ts`` is the
managed thin shim the Vite ``analytics`` entry resolves, re-exporting the
implementation through the user-owned
``frontend/src/analyticsOverrides.ts`` options surface. The pair and the shim
are classified as recipient-managed protected root files
(``FRESH_FIRST_PROTECTED_ROOT_FILES``): the migration preserves the
recipient's copies and never writes donor content over them, and
``quickscale apply``/``quickscale update``/``quickscale remove`` regenerate
them from the shipped theme template sources under the managed-file hash
guard. The writer replaces a managed
path only from a known shipped form (the candidate bytes, and for the
declaration the shipped v0.90 form); unknown bytes at the implementation,
the declaration, or the shim refuse untouched and unrecorded — capture
excludes the refused path and pops any record for it, so refused bytes
never gain a hash entry or a drift baseline. Removing the analytics module
leaves the inert pair tracked and built through the same shim entry.
``frontend/src/analyticsOverrides.ts`` joins neither managed set: it is a
Category U7 user-owned file that regeneration creates only when absent and
never overwrites.

### Managed module regions in user-owned root files

``Makefile``, ``.github/workflows/ci.yml``, ``docker-compose.yml``, and
``Dockerfile`` stay
user-owned, but each carries marker-paired managed regions rendered from the
installed modules' manifest ``project_blocks`` declarations, except the
Dockerfile regions and the Compose frontend install region, which render
core-owned constant bodies:

- ``Makefile``: ``# QuickScale module make targets (managed)`` —
  ``make_targets`` render their names, help text, and recipes, and
  ``make_test_env`` renders ``QS_TEST_ENV``.  The generic
  ``test-backend`` recipe reads that variable, so a module
  that needs a test-only environment value adds it with no core edit.
- ``.github/workflows/ci.yml``: ``# QuickScale module CI environment (managed)``
  inside the test job's ``env``, ``# QuickScale module CI steps (managed)``
  inside its ``steps``, and ``# QuickScale module CI jobs (managed)`` inside
  ``jobs`` — a module declares its own test environment, steps, and jobs.
- ``docker-compose.yml``: ``# QuickScale frontend install (managed)`` around
  the frontend service rationale comments and install ``command:`` line —
  the body is a core constant carrying the current command text verbatim,
  and the surrounding service lines stay outside the region. The same file
  also carries ``# QuickScale module environment (managed)``
  inside the backend service's ``environment`` — each ``compose_env`` option
  resolves to the environment-variable name the service passes through from
  the host.
- ``Dockerfile``: ``# QuickScale frontend install (managed)`` around the
  frontend-builder dependency COPY and install RUN, and
  ``# QuickScale frontend build output (managed)`` around the whole-output
  COPY of the built frontend output — both bodies are core constants carrying
  the current command text verbatim, and the generic whole-context COPY and
  frontend build lines stay outside the regions.

``quickscale apply``, ``quickscale update``, and ``quickscale remove`` refresh
every region from the same manifests or, for the Dockerfile and Compose
frontend regions, the same core constants, preserving the user-authored lines
around them.  Each region's body is hash-tracked in ``state.yml`` under
``managed_regions``, so ``quickscale status`` reports a local edit inside a
region as region drift while an edit to the surrounding user-owned lines stays
clean.  A project generated before the region contract has no markers; the
recorded contract step documents the one-time adoption, the sync leaves such a
file untouched, and both the sync result and ``quickscale status`` report the
missing marker pair.  A file carrying only one marker of a pair fails
explicitly instead of leaving a half-written region.

## Categories

### Category U1 — Project-level user-owned files (root-level generated config/docs)
 ``Makefile``, ``README.md``, ``.gitignore``, ``.dockerignore``, ``.editorconfig``,
 ``.pre-commit-config.yaml``,
 ``.env.example``, ``.env``, ``scripts/lint.sh``, ``.github/workflows/ci.yml``,
 ``poetry.lock``, ``db/init.sql``, ``OPERATIONS.md``.
 Rationale: One-time scaffold that the user tailors to their deployment,
 CI, and documentation needs.  ``poetry.lock`` is a dynamically generated
 artifact created by ``_generate_poetry_lock()`` after all templates are
 rendered; it is regenerated by the verification stack (``poetry lock``)
 and is not a structural migration target. Identity-bearing text in the fresh
 scaffold is reconciled in place before handoff; no donor file replaces it.
 The generated ``.gitignore`` and ``.dockerignore`` exclude the transient
 ``.quickscale/remove-recovery/`` store; ``quickscale remove`` refuses to stage
 preimages while the root ``.dockerignore`` lacks that line, because a preimage
 can hold local secrets. Existing projects adopt the line with the fresh
 scaffold's ignore entries.

 **Managed module credential blocks.** ``.env.example`` also carries one managed block per
 enabled credential-bearing module.  ``quickscale apply`` renders each block from that module's
 declared ``*_env_var`` options under the existing ``# QuickScale <Module> (managed)`` /
 ``# End QuickScale <Module>`` markers and never rewrites user-authored lines outside them.
 Enabling ``storage`` or ``backups`` on an existing project therefore adds their credential
 placeholders on the next ``apply`` — a deliberate behavior change for existing projects,
 recorded with the credential-contract derivation.

 **Managed module regions.** The same files also carry the regions described under
 [Managed module regions in user-owned root files](#managed-module-regions-in-user-owned-root-files);
 only the marker-paired region is managed, and the rest of each file remains the user's.

### Category U2 — Package ``__init__`` markers
``{package}/__init__.py``, ``{package}/settings/__init__.py``.
Rationale: These remain recipient-owned package markers. The fresh-first path
renames the package directory and rewrites their generated project-slug
docstrings as an identity-only operation; it does not replace their contents
from the donor.

### Category U3 — Django HTML templates
``templates/404.html``, ``templates/500.html``, ``templates/base.html``,
``templates/dashboard.html``, ``templates/profile.html``,
``templates/settings.html``, ``templates/admin/index.html``,
``templates/admin/app_index.html``,
``templates/social/link_tree.html``, ``templates/social/embeds.html``.
Rationale: User-editable Django templates.  Unlike infrastructure files
(``Dockerfile``, ``start.sh``), they are not copy targets during migration.
Fresh-first preserves the recipient's templates structurally while
reconciling generated project-name text; the workflow otherwise does not touch them.
Theme-specific template overrides (social) are
user-owned once generated.  ``templates/components/navigation.html`` is not a
copy target — ``showcase_react`` does not emit a
``templates/components/navigation.html`` template.

 The admin index templates render a module-owned
 ``templates/admin/<app_label>/quickscale_shortcut.html`` through the generic
 ``quickscale_admin`` runtime tag, so the user-owned template itself names no
 module and a module adds or changes its shortcut in its own package.

### Category U4 — Static assets
``frontend/public/favicon.svg``.
Rationale: User-owned static file.  Generated once; not a migration target.
``static/css/style.css`` and ``static/images/favicon.svg`` are not copy
targets — ``showcase_react`` does not emit them.

### Category U5 — Test scaffolding
``tests/__init__.py``, ``tests/conftest.py``, ``tests/test_example.py``,
``tests/test_tenant_isolation.py``, ``tests/test_performance_budgets.py``,
``tests/test_public_caching.py``.
Rationale: One-time generated test scaffold that users customize. Fresh-first
reconciles only its generated project-name docstrings. The performance-budget
suite is emitted with the shell's own public-page asset allowlist and SQL query
caps, and the public-caching suite pins the marked pages' headers with caching
on and off; a project that changes those pages owns the resulting edits.

### Category U6 — Frontend build settings (user-owned after generation)
``frontend/vite.config.ts``, ``frontend/tsconfig.json``,
``frontend/eslint.config.js``,
``frontend/pnpm-workspace.yaml``, ``frontend/pnpm-lock.yaml``,
``frontend/.prettierignore``, ``frontend/.prettierrc``,
``frontend/vitest.config.ts``, ``frontend/playwright.config.ts``,
``frontend/components.json``.
Rationale: Generated once, user-editable, and not migration targets — the
workflow keeps the recipient's copies exactly as generated. The generated
``frontend/pnpm-lock.yaml`` pins the image build's frontend dependencies; the
project refreshes it with its own ``pnpm install`` and the image fails closed
without it. ``frontend/package.json``
is not in this category: it is part of the fresh-first identity seam and is
classified through ``FRESH_FIRST_IDENTITY_ROOT_FILES`` instead. The generated
``frontend/vite.config.ts`` imports the managed
``frontend/src/quickscaleRoutes.ts`` for its module proxy prefixes; only the
core prefixes stay in the user-owned config.

### Category U7 — Frontend user-owned source files
 ``frontend/src/index.css``,
 ``frontend/src/vite-env.d.ts``,
 ``frontend/src/alpine.ts``, ``frontend/src/analyticsOverrides.ts``,
 ``frontend/src/test/analytics.test.ts``,
 ``frontend/e2e/home.spec.ts``, ``frontend/e2e/public-pages.ts``,
 ``frontend/e2e/public-pages.spec.ts``, ``frontend/e2e/auth-flows.spec.ts``,
 ``frontend/e2e/lighthouse-pages.mjs``, ``frontend/e2e/lighthouserc.cjs``,
 ``frontend/e2e/lighthouse-ttfb.cjs``.
 Rationale: User-editable stylesheet entry, type declarations, build-time
 runtime modules and browser checks. They are not structural migration targets;
 generated identity text in ``frontend/e2e/home.spec.ts`` is reconciled on the
 fresh scaffold. The Lighthouse page list imports the theme's public-page list,
 the config keeps every P15 budget a warning, and the TTFB check reads the raw
 reports, so a project edits all three like its browser checks. The retired SPA source, seam files, page tests, components,
 pages and hooks are gone; a legacy donor's copies are carried by the
 copy-custom-router-and-pages step until the site migration replaces them with
 Django templates.

### Category U13 — Project-owned design layer (never overwritten)
``frontend/design/`` — the directory entry covers every file the layer ships or
later holds: ``tokens.css`` (the Tailwind 4 entry, the ``@theme inline``
mapping, and the ``oklch()`` design-token stylesheet the stylesheet entry imports),
``fonts/`` (project-owned webfonts), and ``brand/`` (project-owned brand assets
imported by components or the stylesheet).
Rationale: One folder the project owns outright. No QuickScale upgrade or
``quickscale apply`` run replaces or merges its files; the website-migration tool
copies the donor's design into it once during migration when the
donor carries a Tailwind 4 entry, refusing a pre-Tailwind-4 design with the
``sa365-tailwind4-theme`` adoption step, and every edit afterwards belongs to
the project. ``frontend/src/index.css``
remains the React entry that imports the layer, and the Django-rendered shell
resolves the same tokens through that entry (or its production build). The
served favicon stays at ``frontend/public/favicon.svg`` instead of moving into
``brand/`` so the generated ``{% static 'frontend/favicon.svg' %}`` links keep
working.

### Category U6/U7 update (design consumer files)
``frontend/src/index.css`` (U7) stays user-owned, but it
is also the design layer's consumer: the entry imports ``design/tokens.css``
and the managed ``quickscaleSources.css`` source list. It remains a
non-migration target; the layer above is where design values live. Since the
UI kit emission it also imports the managed ``quickscaleUi.css`` component
classes; a project that predates that emission adds the import as the
``sa367-kit-component-classes`` adoption step.
