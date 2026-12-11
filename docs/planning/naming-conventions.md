# Naming Conventions: Current State and Decisions

Status: decided 2026-11-07 (sections marked "decided"); takes effect in the migration release
([shared-design-system.md](shared-design-system.md) § 5), one breaking release with no aliases;
environment variables shipped first (SA372, SA373), and the frontend work does not wait on it. Until then the current convention below is what
`scripts/check_module_conventions.py` enforces, and
[module_conventions.md](../technical/module_conventions.md) rule 33 points here. Census taken
2026-11-02 (prefixes) and 2026-11-07 (labels, paths) on branch `v90`, tracked files only.

**Decided, in one paragraph:** everything QuickScale names uses `qs`. Browser names use `qs-`
(`.qs-btn`, `<qs-map-search>`); labels, tables, URL namespaces, template and static folders, and
commands use `qs_<module>`; settings and env vars use `QS_<MODULE>_`; module Python packages
become `qs_<module>`; repo-internal env vars use `_QS_`. Product packages (`quickscale`,
`quickscale_cli`, `quickscale_core`, `quickscale_devtools`, `quickscale_ui`), distribution names,
the `quickscale` CLI, `quickscale.yml`, `quickscale-operations.md`, and the repo's
`quickscale_modules/` workspace keep their names.

## Summary (state before the decisions)

Modules have a formal, machine-checked naming convention. Core, the CLI, and repo tooling do not have an equivalent. The main gap is that `QUICKSCALE_` and `QS_` are both in use with no documented boundary, although actual usage is already close to a clean split.

## Current convention (until the migration release)

Source: `docs/technical/module_conventions.md` rules 1, 25, and 33. Enforcement: `scripts/check_module_conventions.py`.

| Surface | Pattern | Example |
|---|---|---|
| Settings and module env vars | `QUICKSCALE_<MODULE>_<NAME>` | `QUICKSCALE_BLOG_POSTS_PER_PAGE` |
| Manifest option key | setting suffix, lower case | `api_enabled` for `QUICKSCALE_CRM_API_ENABLED` |
| Setting suffixes | fixed meaning and type | `_ENABLED` is boolean; `_ENV_VAR` holds a variable name |
| App labels, URL namespaces, template folders | `quickscale_<module>` | `quickscale_billing` |
| Management commands | `quickscale_<module>_<verb>` | `quickscale_backups_create` |
| Constraints | `quickscale_<module>_<model>_<purpose>` | uniqueness ends in `_unique` |
| Indexes | `qs_<module>_<model>_<field>_idx` | `qs_blog_post_slug_idx` (Django's 30-character limit) |
| Static files | `static/quickscale_<module>/` | `static/quickscale_auth/js/` |
| Third-party names | keep their own name, as listed exceptions | `ACCOUNT_*`, `AWS_*`, `MEDIA_URL` |

Rule 33 also covers cache keys, session keys, reverse accessors, analytics events, throttle scopes, removal-obligation names, database functions, and advisory-lock keys. Rule 6 forbids aliases: a rename lands in one release, with no fallback read.

Python functions and classes have no `qs` prefix. The package path already namespaces them, so this is not a gap.

## Census

- `QUICKSCALE_*`: 197 unique tokens.
- `QS_*`: 94 unique tokens.
- Both counts include Python constants, placeholders, and test fixtures, so they overstate the number of real env vars.

`QS_*` families: `QS_E2E_*`, `QS_DRILL_*`, `QS_PROVISION_*`, `QS_SMOKE_*`, `QS_<MODULE>_DB_*`, `QS_PYLINT_*`, `QS_RADON_*`, `QS_VULTURE_*`, `QS_JOBS`, `QS_CI_PARALLEL`.

### `QS_` in shipped source

| Name | Location | What it is |
|---|---|---|
| `QS_SKIP_POETRY_LOCK` | `quickscale_core/.../generator/generator.py:723` | Real env read |
| `QS_SECRET_KEY`, `QS_SUBSTITUTION` | `quickscale_devtools/.../website_migration/dockerfile.py` | Placeholder text, not an env var |
| `QS_REDIRECT` | `quickscale_devtools/.../website_migration/start_sh.py` | Placeholder text, not an env var |
| `__QS_ENV__` | core deferred-reference marker | Internal marker, not an env var |

Orgs' `tenancy.py` app-label prefix constant was renamed from `QS_APP_PREFIX` to `MODULE_APP_LABEL_PREFIX` so it no longer looks like a setting or env var.

After SA372(a) the core, CLI and deploy reads in the next section use `QS_*`; `QS_SKIP_POETRY_LOCK` remains the generator's own product read.

### Direct `QS_` env reads in shipped source

`QS_ALLOW_BYPASSRLS`, `QS_NON_DB_COMMAND`, `QS_PRIVILEGED_COMMAND` (generated production settings and `quickscale_core.runtime.privilege`), `QS_DEBUG` (CLI), `QS_ENVIRONMENT`, `QS_RUNTIME_DB_URL` and `QS_BACKUPS_ALLOW_RESTORE` (`quickscale_modules_backups`), and `QS_SIMULATE_MISSING_DEPS` (generated `manage.py`).

`dr_engine/_connection.py` also reads `QS_BACKUPS_DB_URL` through a constant and refuses the retired `QUICKSCALE_BACKUP_DATABASE_URL` name.

## Gaps

### G1. No documented boundary between `QUICKSCALE_` and `QS_` (resolved)

The boundary is now documented and enforced: the product uses `QS_*`, repo tooling uses `_QS_*` or no env var, and SA372(a) moved the core, CLI and deploy names.

### G2. No closed list of core and CLI names (resolved)

SA372(a) declares the core, CLI and deploy names in `project_contract.yml`; SA372(c) makes the
conventions checker enforce rules 1-4 with `DATABASE_URL` as the only exception.

### G3. `QUICKSCALE_BACKUP_DATABASE_URL` near-collision (resolved)

It differed by one letter from the `QUICKSCALE_BACKUPS_*` family. It is an optional dedicated backup role, so a misspelling would silently fall through to `DATABASE_URL` and still work under different credentials. SA372(b) merges it and `QS_BACKUP_DATABASE_URL` into `QS_BACKUPS_DB_URL` and refuses both retired names rather than reading them.

### G4. Unprefixed QuickScale-defined variables (resolved)

SA372(a) renames `RUNTIME_DATABASE_URL`, `RUNTIME_DB_ROLE` and `RUNTIME_DB_PASSWORD` to `QS_RUNTIME_DB_URL`, `QS_RUNTIME_DB_ROLE` and `QS_RUNTIME_DB_PASSWORD`. The CLI's `_deploy_service_config.py` writes the new names and reuses existing values on re-deploy; every deployed environment re-sets them from the per-environment list in `docs/deployment/railway.md`, and rule 6 forbids a fallback read.

### G5. CSS classes are not a listed namespace (low to medium)

Rule 33 does not list CSS classes. Module stylesheets use generic names such as `.alert`, and a rough count finds 32 `qs-*` or `quickscale-*` class uses across 82 HTML templates. Clashes with project styles are possible. This count is approximate and needs a proper pass before any decision.

### G6. Three spellings of each module (low)

`quickscale-module-auth` (distribution), `quickscale_modules_auth` (package), `quickscale_auth` (label). Singular and plural differ between the first two. Renaming published distributions or packages has a high cost for little benefit. (Superseded 2026-11-07 for module packages: they become `qs_<module>`.)

### G7. Ticket numbers in names (low)

`QS_SA142_TIMING_ACCEPTANCE` and the `make sa117-*` targets. The conventions ban ticket numbers in module test names, but that does not cover these.

### To check: core reads a module-named variable (resolved 2026-11-17)

`dr_engine/recovery.py` no longer reads `QS_BACKUPS_ALLOW_RESTORE`; the backups module reads it and
passes `allow_restore` on the restore request. The remaining core and kit module-name sites are
listed in `module_conventions.md` rule 37 with their revisit triggers and conforming fixes.

### Not gaps

- `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `DATABASE_URL`, `EMAIL_*`, `DJANGO_SUPERUSER_*`: standard or read by Django.
- `STRIPE_*`, `POSTHOG_*`, `RESEND_API_KEY`: defaults for `*_env_var` options, which projects can repoint.
- The `qs_` index prefix: a documented exception for the length limit.
- Script names: no hyphenated `.py` or `.sh` names in `scripts/`.

## What other projects do

From general knowledge, not checked against current docs. Verify before citing.

| Project | Approach | Takeaway |
|---|---|---|
| Terraform | `TF_*`, `TF_VAR_*` for user input | One prefix, with sub-prefixes for roles |
| Vite, Next.js | `VITE_*`, `NEXT_PUBLIC_*` | The prefix carries a security meaning: exposed to the browser |
| OpenTelemetry | `OTEL_*` and a written spec | Naming as a published contract |
| Spring Boot | `server.port` maps to `SERVER_PORT` | Env names are derived, so they cannot drift |
| Celery, DRF, allauth | `CELERY_*`, `REST_FRAMEWORK`, `ACCOUNT_*` | Each Django library owns a settings namespace |
| Wagtail | `WAGTAIL_*`, `wagtailadmin` labels | Closest match to QuickScale's module approach |
| Bootstrap, Tailwind | `--bs-*`, optional `tw-` | CSS prefixes are the usual fix for clashes |

## Frontend namespace (decided 2026-11-07)

Decided with the templates-first design system ([shared-design-system.md](shared-design-system.md)).
Supersedes D3 below. The backend follows the same prefix (next section).

| Surface | Pattern | Example |
|---|---|---|
| CSS kit components | `qs-<component>[-<variant>]` | `.qs-btn .qs-btn-primary` |
| CSS module-specific | `qs-<module>-<thing>` | `.qs-blog-prose` |
| CSS tokens | shadcn names, unprefixed (listed exception) | `--primary`, `--radius` |
| CSS tokens QuickScale adds | `--qs-<name>` | `--qs-header-height` |
| Custom elements | `qs-<name>` | `<qs-map-search>` |
| Template tag library / tags | `qs_ui` / `qs_<component>` (package stays `quickscale_ui`); Django does not namespace tag names by library, so the prefix is on each tag | `{% load qs_ui %}{% qs_button %}` |
| DOM events | `qs:<module>:<event>` | `qs:listings:filtered` |
| Data attributes | `data-qs-<name>` | `data-qs-props` |
| Alpine components | `qs<Name>` | `x-data="qsDropdown"` |
| JS global | one object, `window.QuickScale` | `QuickScale.islands` |

Existing `qs-topbar`, `qs-alert`, `qs-main` already fit. The `window.__QUICKSCALE__` global and
`quickscaleSeam` go away with the SPA.

## Backend moves to `qs` too (decided 2026-11-07)

Decided: the whole product uses `qs`, frontend and backend, in the big-bang release of the
templates-first design system (no aliases, no fallback reads, rule 6). Module Python packages
are renamed to match their label (`quickscale_modules_blog` → `qs_blog`; see "Package and folder
names" below); distribution names, the product packages (`quickscale`, `quickscale_cli`,
`quickscale_core`, `quickscale_devtools`), and the `quickscale` CLI do not change. Census on `v90`: 200 unique `QUICKSCALE_*` tokens in 398 tracked files;
module labels in 288 files; 12 app labels.

| Surface | Today | After |
|---|---|---|
| Env vars and settings | `QUICKSCALE_BLOG_API_RATE_LIMIT` | `QS_BLOG_API_RATE_LIMIT` |
| Core env vars | `QS_ALLOW_BYPASSRLS` | `QS_ALLOW_BYPASSRLS` |
| Repo tooling env vars (before N10, `QS_*`) | `QS_E2E_*`, `QS_JOBS` | `_QS_*` or no env var (see Tooling below) |
| Database tables | `quickscale_blog_post` | `qs_blog_post` (follows the label) |
| Index names | `qs_blog_post_slug_idx` | unchanged |
| Constraints | `quickscale_<module>_<model>_<purpose>` | `qs_<module>_<model>_<purpose>` |

What the release must migrate, because these are persisted or deployed:

- **Tables, migration history, content types, permissions:** a migration per module renames
  each table and rewrites the `app_label` in `django_migrations`, `django_content_type`, and
  `auth_permission`; generic foreign keys follow the content type rows.
- **Orgs RLS policies and tenancy references** that name tables.
- **Deployed environments** (bap-web, experto-ai-web): every `QUICKSCALE_*` variable renamed in
  Railway/Compose at deploy time; the release fails hard on a leftover `QUICKSCALE_*` variable.
- **Backups:** archives taken before the release carry old table names; restore must map them or
  refuse them (decide with the backups module).

**Open conflict with the migration freeze.** `decisions.md` § Clean-Break Migration History
freezes module migration files from `0.89.0` (hashes in `scripts/migration_hashes.json`; an
applied file is never rewritten). A label rename changes the `app_label` that every migration's
`dependencies` names, so it cannot ship as a new numbered migration alone. Decided 2026-11-10:
re-freeze at the migration release (new `0001_initial` per module under `qs_` labels, existing
sites moved by a tested one-off operator script or backup and restore); no edits to frozen files.

This crosses the roadmap rule that no slice migrates durable records. Accepted 2026-11-07: only
two small downstream sites exist, and both are migrated in the release (no compatibility path).

### Tooling: `_QS_*` plus fewer env vars (decided 2026-11-07)

Problem: once the product uses `QS_*`, the ~90 repo-tooling names (about 25 families) share its
namespace and collide with module settings (`QS_BACKUPS_DB_HOST` was a test database knob until
N10 moved the tooling read to `_QS_BACKUPS_DB_HOST`, while `QS_BACKUPS_*` becomes the backups
module's product settings).

1. **Remove what does not need an env var.** Make and linter knobs become make variables or
   `pyproject.toml` settings without a prefix: `QS_JOBS`, `QS_CI_PARALLEL`, `QS_PYLINT_*`,
   `QS_RADON_*`, `QS_VULTURE_*` (for example `make test JOBS=8`).
2. **Prefix the rest with `_QS_`**, the leading underscore marking "internal, not product":
   `_QS_E2E_BASE_URL`, `_QS_BACKUPS_DB_HOST`, `_QS_DRILL_*`, `_QS_SMOKE_*`.
3. **Guard (enforced 2026-11-11, SA372 (c)):** `scripts/check_module_conventions.py` fails on a
   `_QS_` environment read in shipped `src/` and on a `QS_` read in repo tooling that is not a
   product variable, so a dropped underscore is caught. It also refuses the retired
   `QUICKSCALE_*`/`RUNTIME_*` reads, a `_DATABASE_` database name, and another module's variable
   read from a module; `DATABASE_URL` is the only platform-provided exception. The guard's
   accept/reject controls live in `scripts/tests_module_conventions/test_env_names.py`.

Rejected: `QS_DEV_*` (long, still reads as product), `QSX_*`/`QSDEV_*` (arbitrary tag), tool
names without a prefix (`E2E_*`, `PYLINT_*`: clash with other tools).

### Label spelling: `qs_<module>` (decided 2026-11-07, option L1)

The label drives tables, URL namespaces, template and static folders, and management commands.
Example for the blog module:

| Surface | Today | Option L1: `qs_<module>` | Option L2: `qs<module>` |
|---|---|---|---|
| App label | `quickscale_blog` | `qs_blog` | `qsblog` |
| Table | `quickscale_blog_post` | `qs_blog_post` | `qsblog_post` |
| URL namespace | `{% url 'quickscale_blog:post_detail' %}` | `'qs_blog:post_detail'` | `'qsblog:post_detail'` |
| Template folder | `templates/quickscale_blog/post_detail.html` | `templates/qs_blog/…` | `templates/qsblog/…` |
| Static folder | `static/quickscale_blog/css/` | `static/qs_blog/…` | `static/qsblog/…` |
| Management command | `quickscale_backups_create` | `qs_backups_create` | `qsbackups_create` |
| Settings / env | `QUICKSCALE_BLOG_*` | `QS_BLOG_*` | `QS_BLOG_*` |
| Lookup in code | `apps.get_model("quickscale_blog", "Post")` | `("qs_blog", "Post")` | `("qsblog", "Post")` |

Chosen: L1. It matches the table example given (`qs_blog_post`), the existing `qs_` index prefix, and the
env split (`QS_BLOG_`). L2 is Django's own default style (`auth_user`, `django_content_type`
have no separator after the app part) but makes the table read `qsblog_post`.

### Directory and file names (decided 2026-11-07)

| Surface | Example today | Rename? | Analysis |
|---|---|---|---|
| Template folders | `templates/quickscale_blog/` | **Follow the label** | Django convention is template folder = app label; it is also what downstream projects override, so it must match the namespace they see |
| Static folders | `static/quickscale_blog/` | **Follow the label** | Same convention; collected paths change, hashed names regenerate anyway |
| Management command files | `quickscale_backups_create.py` | **Follow the label** | The file name is the command name |
| Template tag libraries | `quickscale_orgs_debug`; the kit's library (new) | Follow the label (`qs_orgs_debug`, `qs_ui`) | The library name is typed in `{% load %}` in every template |
| Embedded module folders | `modules/blog/` | No | Already unprefixed |
| Module package folders | `quickscale_modules_blog/` | **Yes**, to `qs_blog/` | Package name = label (decided 2026-11-07, see below) |
| Product packages and their project folders | `quickscale/`, `quickscale_cli/`, `quickscale_core/`, `quickscale_devtools/`, `quickscale_ui/` (new) | No | Product-named; core, kit and CLI are published on PyPI |
| Repo module workspace | `quickscale_modules/` | No | Not a package; keeps the same `quickscale_` form as its sibling folders |
| Generated docs and config | `quickscale-operations.md`, `quickscale.yml` | No (decided 2026-11-07) | User-facing product name; kept |
| Repo docs and scripts | `scripts/module_conventions/` | No | Not shipped |

Full paths that change. Two parts change: the package folder (`quickscale_modules_<m>` → `qs_<m>`)
and the label part (`quickscale_<m>` → `qs_<m>`); the workspace folder `quickscale_modules/` stays.

Template folders:

```
quickscale_modules/analytics/src/quickscale_modules_analytics/templates/quickscale_analytics/
→ quickscale_modules/analytics/src/qs_analytics/templates/qs_analytics/
```

```
quickscale_modules/auth/src/quickscale_modules_auth/templates/quickscale_auth/
→ quickscale_modules/auth/src/qs_auth/templates/qs_auth/
```

```
quickscale_modules/billing/src/quickscale_modules_billing/templates/quickscale_billing/
→ quickscale_modules/billing/src/qs_billing/templates/qs_billing/
```

```
quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/
→ quickscale_modules/blog/src/qs_blog/templates/qs_blog/
```

```
quickscale_modules/crm/src/quickscale_modules_crm/templates/quickscale_crm/
→ quickscale_modules/crm/src/qs_crm/templates/qs_crm/
```

```
quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/
→ quickscale_modules/forms/src/qs_forms/templates/qs_forms/
```

```
quickscale_modules/listings/src/quickscale_modules_listings/templates/quickscale_listings/
→ quickscale_modules/listings/src/qs_listings/templates/qs_listings/
```

```
quickscale_modules/notifications/src/quickscale_modules_notifications/templates/quickscale_notifications/
→ quickscale_modules/notifications/src/qs_notifications/templates/qs_notifications/
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/templates/quickscale_orgs/
→ quickscale_modules/orgs/src/qs_orgs/templates/qs_orgs/
```

Admin template folders:

```
quickscale_modules/backups/src/quickscale_modules_backups/templates/admin/quickscale_backups/
→ quickscale_modules/backups/src/qs_backups/templates/admin/qs_backups/
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/templates/admin/quickscale_orgs/
→ quickscale_modules/orgs/src/qs_orgs/templates/admin/qs_orgs/
```

Static folders:

```
quickscale_modules/auth/src/quickscale_modules_auth/static/quickscale_auth/
→ quickscale_modules/auth/src/qs_auth/static/qs_auth/
```

```
quickscale_modules/billing/src/quickscale_modules_billing/static/quickscale_billing/
→ quickscale_modules/billing/src/qs_billing/static/qs_billing/
```

```
quickscale_modules/blog/src/quickscale_modules_blog/static/quickscale_blog/
→ quickscale_modules/blog/src/qs_blog/static/qs_blog/
```

```
quickscale_modules/crm/src/quickscale_modules_crm/static/quickscale_crm/
→ quickscale_modules/crm/src/qs_crm/static/qs_crm/
```

```
quickscale_modules/listings/src/quickscale_modules_listings/static/quickscale_listings/
→ quickscale_modules/listings/src/qs_listings/static/qs_listings/
```

Template tag files:

```
quickscale_modules/analytics/src/quickscale_modules_analytics/templatetags/quickscale_analytics.py
→ quickscale_modules/analytics/src/qs_analytics/templatetags/qs_analytics.py
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/templatetags/quickscale_orgs_debug.py
→ quickscale_modules/orgs/src/qs_orgs/templatetags/qs_orgs_debug.py
```

Management commands:

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_create.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_create.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_dr_adapter_call.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_dr_adapter_call.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_pin.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_pin.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_prune.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_prune.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_record_verification.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_record_verification.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_report.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_report.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_restore.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_sync_media.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_sync_media.py
```

```
quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_validate.py
→ quickscale_modules/backups/src/qs_backups/management/commands/qs_backups_validate.py
```

```
quickscale_modules/billing/src/quickscale_modules_billing/management/commands/quickscale_billing_reconcile_checkouts.py
→ quickscale_modules/billing/src/qs_billing/management/commands/qs_billing_reconcile_checkouts.py
```

```
quickscale_modules/forms/src/quickscale_modules_forms/management/commands/quickscale_forms_anonymize_submissions.py
→ quickscale_modules/forms/src/qs_forms/management/commands/qs_forms_anonymize_submissions.py
```

```
quickscale_modules/forms/src/quickscale_modules_forms/management/commands/quickscale_forms_seed_presets.py
→ quickscale_modules/forms/src/qs_forms/management/commands/qs_forms_seed_presets.py
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_check_tenant_isolation.py
→ quickscale_modules/orgs/src/qs_orgs/management/commands/qs_orgs_check_tenant_isolation.py
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_create_site_org.py
→ quickscale_modules/orgs/src/qs_orgs/management/commands/qs_orgs_create_site_org.py
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_promote_to_saas.py
→ quickscale_modules/orgs/src/qs_orgs/management/commands/qs_orgs_promote_to_saas.py
```

```
quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_purge_organization.py
→ quickscale_modules/orgs/src/qs_orgs/management/commands/qs_orgs_purge_organization.py
```

```
quickscale_modules/storage/src/quickscale_modules_storage/management/commands/quickscale_storage_media_inventory.py
→ quickscale_modules/storage/src/qs_storage/management/commands/qs_storage_media_inventory.py
```

In generated projects the same folders sit under `modules/<m>/…`.

### Package and folder names (decided 2026-11-07)

- **Module packages take the label name (option 2B):** `quickscale_modules_blog` → `qs_blog`, so
  a module has one name for its import, Django label, tables, template folder, and URL namespace
  (`from qs_blog.services import …`). Modules are not on PyPI (they ship by git subtree), so no
  published install breaks; about 528 files with `quickscale_modules_*` imports, the subtree
  split branches, generated `INSTALLED_APPS`, and the two downstream sites change in the
  release. Distribution names (`quickscale-module-blog`) stay.
- **Product packages keep their names:** `quickscale`, `quickscale_cli`, `quickscale_core`,
  `quickscale_devtools`, and the new kit `quickscale_ui` (core and CLI are on PyPI; the product
  name is user-facing). Their Django labels and tag libraries still follow `qs_` (`qs_ui`).
- **The repo workspace stays `quickscale_modules/` (option 1A):** it sits beside the product
  package folders, which keep `quickscale_`. Rejected: `qs_modules/` (mixed prefixes at the top
  level) and `modules/`.
- Example: `quickscale_modules/blog/src/qs_blog/templates/qs_blog/`.

Everything Django derives from the label follows the label; embedded folders and product-named
files (`quickscale.yml`, `quickscale-operations.md`) keep their names.

## Earlier open decisions (2026-11-02), resolved

- **D1. Two prefixes or one?** Superseded: the product uses `QS_`; repo tooling uses `_QS_` or
  no env var. `QS_SKIP_POETRY_LOCK` is read by the shipped generator, so it is a product name
  and keeps `QS_`.
- **D2. G3 and G4.** Decided 2026-11-10: every QuickScale-defined variable uses `QS_`; database
  names use `_DB_` (URLs `*_DB_URL`); module variables are `QS_<MODULE>_*`; only `DATABASE_URL`
  is exempt. `QS_BACKUP_DATABASE_URL` and `QUICKSCALE_BACKUP_DATABASE_URL` merge into
  `QS_BACKUPS_DB_URL`; `RUNTIME_*` become `QS_RUNTIME_DB_URL`, `QS_RUNTIME_DB_ROLE`,
  `QS_RUNTIME_DB_PASSWORD`. No fallback reads.
- **D3. CSS rule.** Superseded by "Frontend namespace".
- **D4. Enforcement.** Superseded by the tooling guard (no `_QS_` read in shipped `src/`, no
  `QS_` read in repo tooling) plus the existing conventions check updated to the `qs_` stems.
- **D5. Module spellings.** Now distribution `quickscale-module-blog`, package `qs_blog`, label
  `qs_blog`: add this short table to `module_conventions.md` in the release.

## Release work (templates-first migration release)

1. Rule 33, rule 1, and rule 25 in `module_conventions.md`, and the naming matrix in
   `repository_layout.md`, rewritten to the `qs` stems; the conventions check updated.
2. Module packages renamed to `qs_<module>`; imports, subtree split branches, generated
   `INSTALLED_APPS`, and module manifests updated.
3. Labels renamed to `qs_<module>` with a migration per module (tables, `django_migrations`,
   content types, permissions) plus orgs RLS policies and tenancy references; template, static,
   command, and tag-library names follow.
4. `QUICKSCALE_*` settings and env vars renamed to `QS_*`; generated `.env` templates, docs, and
   both downstream deployments updated; generation and startup fail on a leftover
   `QUICKSCALE_*` variable.
5. Tooling env vars: make and linter knobs out of env vars; the rest to `_QS_*`; the tooling
   guard added with a control case.
6. Backups: restore maps or refuses archives taken before the rename.
7. Remove the ticket number from `QS_SA142_TIMING_ACCEPTANCE` (G7) while renaming.
8. Theme value `showcase_react` renamed `standard` (schema, validation, generator template tree,
   `plan` choices labeled "QuickScale UI", docs); generation fails on a leftover
   `showcase_react` ([shared-design-system.md](shared-design-system.md) § 7, round 9).
