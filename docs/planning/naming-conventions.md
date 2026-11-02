# Naming Conventions: Current State and Open Decisions

Status: draft for iteration. Nothing here is decided. Census taken 2026-11-02 on branch `v90`, tracked files only.

## Summary

Modules have a formal, machine-checked naming convention. Core, the CLI, and repo tooling do not have an equivalent. The main gap is that `QUICKSCALE_` and `QS_` are both in use with no documented boundary, although actual usage is already close to a clean split.

## Current convention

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
| Static files | `static/quickscale_<module>/` | `static/quickscale_auth/css/` |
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

`QS_APP_PREFIX` in orgs' `tenancy.py` did not match a whole-word search, so it is part of a longer identifier and not an env read. Confirm this when writing the detector.

So `QS_SKIP_POETRY_LOCK` is the only `QS_` env read found in shipped source. The search covered direct `os.environ` and `os.getenv` forms.

### Direct `QUICKSCALE_` env reads in shipped source

`QUICKSCALE_ALLOW_BYPASSRLS`, `QUICKSCALE_NON_DB_COMMAND`, `QUICKSCALE_PRIVILEGED_COMMAND` (generated production settings), `QUICKSCALE_DEBUG` (CLI), `QUICKSCALE_ENVIRONMENT` and `QUICKSCALE_BACKUPS_ALLOW_RESTORE` (`dr_engine`), `QUICKSCALE_SIMULATE_MISSING_DEPS` (generated `manage.py`).

`QUICKSCALE_BACKUP_DATABASE_URL` is also read by `dr_engine/_connection.py`, through a constant.

## Gaps

### G1. No documented boundary between `QUICKSCALE_` and `QS_` (medium)

Usage looks like: `QUICKSCALE_*` is the product surface and `QS_*` is repo tooling. No doc states this. `QS_SKIP_POETRY_LOCK` is the one real exception, and it sits next to `QUICKSCALE_SKIP_MODULE_CHECKS` and `QUICKSCALE_SKIP_DEPENDENCY_CHECKS`.

### G2. No closed list of core and CLI names (medium)

Rule 33 names only `QUICKSCALE_ALLOW_BYPASSRLS` and `QUICKSCALE_PRIVILEGED_COMMAND` as core-owned. The names above show that the real set is larger.

### G3. `QUICKSCALE_BACKUP_DATABASE_URL` near-collision (medium)

It differs by one letter from the `QUICKSCALE_BACKUPS_*` family. It is an optional dedicated backup role, so a misspelling would silently fall through to `DATABASE_URL` and still work under different credentials. It appears in 11 tracked files.

### G4. Unprefixed QuickScale-defined variables (medium)

`RUNTIME_DATABASE_URL`, `RUNTIME_DB_ROLE`, and `RUNTIME_DB_PASSWORD`. The CLI's `_deploy_service_config.py` generates them at deploy time and reuses existing values on re-deploy, so they live in deployed environments. They appear in 60 tracked files. A rename needs a migration for existing deployments, and rule 6 forbids a fallback read.

### G5. CSS classes are not a listed namespace (low to medium)

Rule 33 does not list CSS classes. Module stylesheets use generic names such as `.alert`, and a rough count finds 32 `qs-*` or `quickscale-*` class uses across 82 HTML templates. Clashes with project styles are possible. This count is approximate and needs a proper pass before any decision.

### G6. Three spellings of each module (low)

`quickscale-module-auth` (distribution), `quickscale_modules_auth` (package), `quickscale_auth` (label). Singular and plural differ between the first two. Renaming published distributions or packages has a high cost for little benefit.

### G7. Ticket numbers in names (low)

`QS_SA142_TIMING_ACCEPTANCE` and the `make sa117-*` targets. The conventions ban ticket numbers in module test names, but that does not cover these.

### To check: core reads a module-named variable

`dr_engine/recovery.py` reads `QUICKSCALE_BACKUPS_ALLOW_RESTORE`, while rule 5 says core never names a module's settings. It may be a permitted env gate rather than a setting. It has not been assessed.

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

## Open decisions

### D1. Keep two prefixes or merge them?

- **Recommended: keep both and define them.** `QUICKSCALE_*` is the product contract. `QS_*` is repo tooling that shipped code never reads. This needs one rename (`QS_SKIP_POETRY_LOCK`), and the prefix then shows whether users can rely on a name.
- Alternative: merge into `QUICKSCALE_*`. One rule, but long tooling names and churn across about 90 tokens with no user benefit.

### D2. How to handle G3 and G4?

- **Recommended for G3: rename**, to a name that does not read as a typo of the `BACKUPS` family, with a release note. Check first who sets it. Also decide whether it belongs to core or to the module.
- **Recommended for G4: list as core-owned exceptions.** A rename means migrating deployed environments for a cosmetic gain.

### D3. Add a CSS rule?

- **Recommended: `qs-<module>-*` for new classes only**, migrating existing classes when they are touched.
- Open: use `qs-` or `quickscale-`? `qs-` is shorter and already in use, but it would be another short-form exception.

### D4. Document only, or also enforce?

- **Recommended: add one detector for G1**, failing on a `QS_` env read in shipped `src/`, with a control case. Recent commit history already shows process outweighing delivery, so nothing further unless a real problem appears.

### D5. Explain the module spellings (G6)?

- **Recommended: add a short table to `module_conventions.md` and rename nothing.**

## Candidate work, if the recommendations are accepted

1. Extend rule 33 with the prefix boundary and a closed list of core and CLI names.
2. Rename `QS_SKIP_POETRY_LOCK` to `QUICKSCALE_SKIP_POETRY_LOCK`, and update its references.
3. Add the G1 detector and control case.
4. Resolve `QUICKSCALE_BACKUP_DATABASE_URL`.
5. List `RUNTIME_*` as exceptions.
6. Add the CSS rule and the spellings table.
7. Remove the ticket number from `QS_SA142_TIMING_ACCEPTANCE`.
