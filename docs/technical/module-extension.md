# Module Extension Contract

> **Related docs**: [Decisions](decisions.md) | [User Manual](user_manual.md) | [Frontend Architecture](frontend.md)

## Goal

Define a standard, Django-native way for QuickScale modules to be extended in generated projects while preserving QuickScale's core product promise:

- QuickScale provides reusable backend modules plus a showcase theme.
- The user customizes the frontend freely.
- The user can extend the backend for project-specific behavior.
- Installed modules MUST keep receiving upstream updates.
- User-owned extension code MUST stay isolated, so a module update is adoptable, never destructive.

## Decision

This contract covers how a **project** extends a module. How one module uses another — public
surfaces, signals, `AppConfig` capabilities, and dependency layers — is governed by
[module_conventions.md](module_conventions.md#module-conventions).

QuickScale standardizes on a **four-surface Django-native extension contract**, with signals
as the event companion. Each module declares the subset it supports in its `module.yml`
`extension_surfaces` list, and Module Conventions rule 52 keeps the declaration, the module's
README and the files the module ships in agreement.

| Surface | `extension_surfaces` value | What it is |
| --- | --- | --- |
| Settings | `settings` | Flat `QS_<MODULE>_*` options for runtime behavior, providers and configuration |
| Templates | `templates` | Project overrides of `templates/<app label>/...` for HTML, email and presentation |
| Base classes | `base_classes` | Abstract models and admin/API base classes a project subclasses |
| Extension class | `extension_class` | One `<Module>Extension` class selected by `QS_<MODULE>_EXTENSION` |
| Signals | `signals` | Past-tense events a project receiver reacts to; the event companion |

The four surfaces are settings, templates, base classes and the extension class. Signals are the
event companion to the extension class, not a fifth behavior mechanism: a receiver reacts but
cannot change the outcome. `settings` is present in every module; a module declares the other
surfaces only when it ships them.

**Public API, not extension surface.** A module's `services.py` is its public API — what a project
calls. Managed integration files are QuickScale-owned generated wiring: never user-edited, never
an extension surface.

### What That Means In Practice

#### Project-Owned Extension App

A project-owned extension app remains the place for project glue that must survive module
updates:

- signal receivers
- admin customization
- orchestration across modules
- project-only service wrappers
- optional integrations

QuickScale does not require every module or milestone to generate or depend on it.

Analytics is the current example of the narrower service-style contract:
- QuickScale owns flat `QS_ANALYTICS_*` settings and analytics service APIs
- forms integration imports the required analytics service directly and asks `is_enabled()` rather than using generated extension-app glue
- social click tracking is limited to QuickScale-owned generated public pages/templates
- existing user-owned frontend files adopt additional analytics wiring manually

See [examples/client_extensions/README.md](../../examples/client_extensions/README.md).

#### Settings

Every module declares `settings`. Options are flat `QS_<MODULE>_*` names declared in `module.yml`
with their type, default and description; `quickscale apply` writes the mutable ones to the
project's settings. A project changes behavior by changing option values in `quickscale.yml`,
never by editing module code.

#### Templates

A module that ships templates under `templates/<app label>/...` declares `templates`. A project
overrides a module template by placing its own file at the same path under the project's
`templates/` directory; Django's loader resolves the project copy first, and an update never
rewrites it. A template override stops receiving the module's later fixes to that template; see
[user_manual.md: What `quickscale update` changes, and what stays yours](./user_manual.md#what-quickscale-update-changes-and-what-stays-yours).

#### Base Classes

A module that owns a reusable data shape or admin/API base declares `base_classes`. The project
subclasses the abstract model or base class in its own app. This is the only surface that changes
database shape; a project-owned model that subclasses a module's tenant base participates in the
same tenant isolation checks as a shipped model (see [Project-Owned Tenant Models](#project-owned-tenant-models)).
Only modules explicitly designed for subclassing declare `base_classes`.

#### Extension Class

A module whose behavior decisions are project-specific ships `extension.py` with a
`<Module>Extension` class and declares `extension_class`. Its `module.yml` declares the extension
option:

```yaml
extension:
  type: string
  default: "<package>.extension.<Module>Extension"
  django_setting: QS_<MODULE>_EXTENSION
  description: "Behavior extension class; subclass it to change behavior."
  validation:
    not_empty: true
```

The module resolves the class through `quickscale_core.runtime.get_extension("<module>")` and
never imports a project class. `get_extension()` reads `settings.QS_<MODULE>_EXTENSION`, imports
the configured dotted path, requires it to subclass the manifest-declared default class, and
caches one instance per module; the cache clears on Django's `setting_changed` signal. A module
that ships an extension calls `register_extension_check(self)` from its `ready()`, so an
unimportable path or a non-subclass fails a system check and refuses startup.

The class's public methods are the behavior contract: the module calls every extension method
through the class, and a project overrides only the methods it needs. Adding a method is a minor
release; removing or changing a signature is a breaking change. A provider swap is a
`get_backend()` method on the class, not a separate setting.

**Worked example: notifications.** Notifications ships `NotificationsExtension` with
`get_backend()` as the provider-swap point. A project subclasses it and names the subclass in
`QS_NOTIFICATIONS_EXTENSION`:

```python
# myproject/notifications.py
from quickscale_modules_notifications.extension import NotificationsExtension

class ProjectNotificationsExtension(NotificationsExtension):
    def get_backend(self):
        return send_through_my_provider
```

```python
# myproject/settings/local.py
QS_NOTIFICATIONS_EXTENSION = "myproject.notifications.ProjectNotificationsExtension"
```

The default class keeps sending through Django's configured email backend. The module's delivery
path always calls `get_extension("notifications")` and asks the returned instance for the backend;
it never imports the project class.

#### Signals (the Event Companion)

A module that announces events ships `signals.py` and declares `signals`:

- File: `src/<package>/signals.py`. A signal name is past tense, `<noun>_<verb_past>` — for
  example `organization_created` (orgs) or `payment_succeeded`.
- A new signal fires after the transaction commits, through `transaction.on_commit`, so a
  receiver never observes uncommitted state. The shipped `organization_created` signal dispatches
  synchronously at its creation call site and can run inside the creating transaction; a receiver
  that acts on it defers its own effects with `transaction.on_commit`, as CRM's default-stage
  receiver does.
- Keyword-only arguments are documented in the module's README.
- Receivers react only. A decision that changes an outcome belongs on the extension class, not in
  a receiver.

#### Public API and Managed Files

- A module's `services.py` is its public API: functions a project calls, with typed keyword-only
  parameters after at most one subject. A public service API is a compatibility promise, not an
  extension surface.
- Managed integration files are QuickScale-owned generated wiring. A project never edits them;
  `quickscale apply` and `quickscale update` regenerate them.

### Project-Owned Tenant Models

A generated project may add tenant-scoped models in its own Django app without
editing a vendored QuickScale module or adding an entry to the test-owned
`TENANT_TABLE_REGISTRY`. Runtime classification is marker-derived: a concrete
model is enrolled when it inherits the tenant contract (`TenantModel` directly
or through a module's abstract base), while an explicit reason string on
`tenant_excluded` wins over any inherited signal. A `TenantManager` on a model
that does not inherit `TenantModel` fails startup through orgs' system check
([module_conventions.md](module_conventions.md#module-conventions) rule 13).
An implicit ManyToMany between two tenant models is recognized from its
endpoints as a deferred gap: the conformance gate accepts a tenant-to-tenant
through table only while it is a reviewed deferral, and fails a new one until
the relation carries an organization-scoped through model or a same-org
constraint.

For example, a project-owned model extending the listings abstract base needs
no manager declarations — the base owns the contract:

```python
from quickscale_modules_listings.models import AbstractListing

class ProjectListing(AbstractListing):
    class Meta(AbstractListing.Meta):
        abstract = False
```

The project app must be installed and its initial migration must create the
concrete table and call `apply_force_rls()` to install the exact two-policy
contract: one tenant-only `FOR ALL` base policy with identical current-org
`USING` and `WITH CHECK` predicates, plus one `<base>_select` operator-read
`FOR SELECT` policy with the rendered current-org-or-operator `USING` predicate
and no `WITH CHECK`. Both policies are permissive and apply to `PUBLIC`; extra
policies are rejected. The base policy's actual name is owned by the migration,
not inferred by runtime code. Keep that base name to at most 56 UTF-8 bytes so
the `_select` suffix fits PostgreSQL's 63-byte identifier limit;
`apply_force_rls()` rejects longer names before issuing DDL. FORCE-RLS refresh
discovers that unique base policy for each existing marker-derived table from
PostgreSQL `pg_policies` before changing any RLS state and fails closed when
policy metadata is absent or ambiguous.

The resulting project-owned model participates in the same W003/W004 system
check and `check_tenant_isolation` command as shipped module models. Their
human-readable output and JSON results include the model. While the model's
migration or table is not applied yet, the W004 and W007 system checks skip it,
because `migrate` runs Django's checks before it applies migrations; both warn
again once the migrated table still misses the contract. The shipped
module registry is a test-owned CI parity oracle for shipped modules only; it
is not an enrollment API for project-owned extensions.

A project-owned model also classifies each of its non-relational `*_id` fields
as provider-backed or not, from its own code:

```python
class ProjectListing(AbstractListing):
    mls_id = models.CharField(max_length=64, blank=True, default="")

    provider_id_classification = {
        "mls_id": "provider-backed",
    }
```

The orgs provider-ID system check walks the marker-derived tenant models and
fails as an error — `manage.py check` and `migrate` refuse — on any
non-relational `*_id` field that neither a declared refuse-or-reconcile
obligation nor a `provider_id_classification` entry covers. `provider-backed`
marks an identifier of state held by an external provider:
`purge_organization` refuses while any row of the organization carries a value,
naming the field, until that value is cleared or reconciled.
`not-provider-backed` marks a project-internal identifier that the purge
deletes with its row. The two values are exported as `PROVIDER_BACKED` and
`NOT_PROVIDER_BACKED` from `quickscale_modules_orgs.removal`; the literal
strings are equivalent. Shipped module models declare their provider fields
from their own app configuration and need no model attribute.

Every foreign key between tenant models — shipped or project-owned — is
checked by the `quickscale_orgs.W007` system check: it derives the reference
set from model metadata and warns when a reference has neither a composite
`(fk_column, organization_id)` constraint to the parent's
`(pk_column, organization_id)` pair nor a reasoned
`tenant_reference_exemptions` entry on the child model. Add the pair from the
child's own migration through `quickscale_modules_orgs.tenancy`: the parent
needs a UNIQUE `(id, organization_id)` constraint — declare it as a `Meta`
`UniqueConstraint` or call `add_parent_unique_constraint()` — and the child
needs `add_composite_child_fk()`:

```python
def forward(apps, schema_editor):
    add_parent_unique_constraint(
        schema_editor, "properties_property", "property_id_org_unique",
    )
    add_composite_child_fk(
        schema_editor,
        child_table="properties_propertyinquiry",
        constraint_name="property_inquiry_property_org_fk",
        child_fk_column="property_id",
        parent_table="properties_property",
        on_delete="CASCADE",
    )
```

The composite constraint mirrors the relation's `on_delete`: `CASCADE`,
`RESTRICT` for `PROTECT`, or `SET NULL (child_fk_column)` for a nullable
`SET_NULL` relation, which clears only the local key and skips enforcement
for its NULL rows while leaving `organization_id` intact. When the equality
is deliberately not storage-enforced, record the reason on the child model
instead:

```python
class PropertyInquiry(TenantModel):
    ...
    tenant_reference_exemptions = {
        "property": "Reviewed: rows are imported by the project's own "
        "importer, which enforces the organization pair.",
    }
```

A project app also declares the removal obligations it owns on its own
`AppConfig`; `orgs` discovers them, and the aggregate names no module's labels
or fields (an app may still declare provider state stored on another installed
model):

```python
from django.apps import AppConfig

from quickscale_modules_orgs.removal import (
    OrganizationRemovalObligation,
    RemovalAction,
)

class PropertiesConfig(AppConfig):
    name = "properties"

    def removal_obligations(self):
        return (
            OrganizationRemovalObligation(
                name="property-listing-state",
                purge_action=RemovalAction.DELETE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason=(
                    "Account removal retains the organization's listings."
                ),
            ),
        )
```

Both removal boundaries discharge the discovered set through one shared
coordinator. `purge_organization` discharges one stage at a time — its refusal
guards (`REFUSE`), the marker-derived row deletion (`DELETE`), each declaring
module's file deletion (`DELETE_FILE`), the purge tombstone (`RECORD`), and
organization-scoped cache invalidation (`INVALIDATE`) — while the anonymize
boundary discharges provider reconciliation
(`RECONCILE`) and runs each installed app's account anonymization
(`ANONYMIZE`); `SKIP` records an obligation a boundary deliberately does not
execute. A declared provider field refuses the purge while it carries a value;
a module whose own guard decides provider liveness marks the field
`boundary_guarded=True` and declares the `BoundaryGuardedHooks` its guarded
fields run: a `guard` hook the purge boundary calls inside its transaction
(returning an empty string to allow removal, else the refusal message), an
optional `reconcile` hook that runs before the transaction and returns a
provider-confirmed expired checkout id, and an optional `mutation_lock` hook
whose context manager the boundary holds across both. The app-owned stages name
their executor: an
`INVALIDATE` declaration needs the declaring app's
`invalidate_organization_cache` hook declared through the
`organization_cache_invalidation_hooks` capability the purge collects; a
`RECONCILE` declaration needs its `reconcile_account_deletion_provider_state`
hook, an `ANONYMIZE` declaration needs its `anonymize_account` hook, and a
`DELETE_FILE` declaration carries the declaring app's
`delete_organization_media` callable in the obligation's `purge_executor`
field, so the boundary runs the declaring app's own work instead of marking a
declaration discharged for nothing. The purge runs `DELETE_FILE` executors
after the row transaction commits, so a failed object delete fails the command
and a re-run repeats it through the tombstone. An `ANONYMIZE` declaration must also declare the `anonymize_handlers`
capability (a method returning `(self,)`, the app's own config) so auth's
anonymize boundary runs that executor; the boundary fails the deletion
closed when a declared obligation's owner contributes no handler. A module may
also declare `removal_label_prefix` to name how its
models appear in the purge summary, and each removal boundary's owner declares
where its implementation lives through `removal_boundary_implementations`, so
the check follows the owner's declaration instead of a hardcoded table and
refuses a declaration whose shipping app is not installed. A
removal that finishes while a declared obligation was not discharged
fails closed, and the orgs system check (`quickscale_modules_orgs.E002`) fails
a declaration whose action no boundary performs, a declaration without its
executor (a hook or the `purge_executor` callable), a boundary that stops
routing its stages through the coordinator, and reconciliation at the anonymize boundary of provider fields no
boundary guard covers — so `manage.py check` and `migrate` refuse them.

The purge records approved deletion intent in the project's append-only
`.quickscale/backups/purge-authority/` journal (or the declared
`QS_PURGE_AUTHORITY_DIRECTORY`) before any row is deleted, then
appends its deferred-file-effects completion and marks it terminal, so a database restore cannot erase
the fact that the organization was purged and a failed write refuses the purge
before deletion. A destructive purge must be a top-level transaction; a
caller-owned outer transaction or disabled autocommit is refused before any
provider or destructive work. Existing `.quickscale/backups/purge-records/`
entries remain readable as legacy terminal history.

The same transaction also writes the organization UUID, purge ID and
completion time to a database purge-history table. The owning module registers
that table through `register_purge_history_table`, and the DR engine excludes
every registered table from a database dump, so a restore of an older recovery
point does not overwrite the live history. The same registration carries the
owner's history reader and re-applier; before an in-place restore the DR engine
reads the target's recorded purges, and after `pg_restore` it re-applies every
one of them through the owner's re-applier inside the same target-database advisory lock. A
registered table without a reader, or a complete purge with no database
history, refuses the restore. Because the table is preserved while the archive's
migration recorder is restored, the owner also registers a pre-migration
reconciliation hook that records the table's migrations as applied before the
forward migration runs.

The shared core also exposes the module-neutral purge-authority port
(`quickscale_core.runtime.PurgeAuthorityPort`) and its append-only filesystem
journal under `.quickscale/backups/purge-authority/`. The journal records
approved intent, pending and terminal outcomes, and retries without rewriting
prior events; writes for one organization are serialized by an advisory
filesystem lock, and the existing `.quickscale/backups/purge-records/` records
remain readable as legacy terminal history. The port is the module-neutral path for
recording approved deletion intent without naming a `dr_engine` internal, and
an unavailable or malformed journal fails closed. Before a destructive restore
or media sync, the DR preflight reads that journal and both legacy readers; it
refuses an unreconciled recovery point, and a media sync also requires a durable
file-effects completion before the recovery point. The refusal lists the affected
organization prefixes and discovered `DELETE_FILE` obligations without executing
a deletion in production; isolated acceptance fixtures drive the same app-owned
idempotent executors through the port.

A project app (or a module) also declares the personal-data treatment of each of
its own user-linked fields, beside its anonymization handler where it has one,
through the `personal_data_declarations` capability
([module_conventions.md](module_conventions.md#module-conventions) rule 49).
Each entry is a `PersonalDataField` or `PersonalDataExclusion` record from
`quickscale_core.runtime`. `orgs` collects the declarations and its
`quickscale_orgs.W006` system check warns about a project-owned model whose
candidate field — a relation to the user model, an email, an IP address, a file
field, or free text on a user-referencing model — has no declared treatment or
reasoned exclusion, and about a declared treatment whose app contributes no
handler, so the project's own fields are reported where the project's models are
installed:

```python
from django.apps import AppConfig

from quickscale_core.runtime import PersonalDataField, PersonalDataTreatment

class PropertiesConfig(AppConfig):
    name = "properties"

    def personal_data_declarations(self):
        return (
            # A treatment other than KEEP_LINK needs this app's own
            # anonymize_account executor and anonymize_handlers capability.
            PersonalDataField(
                app_label="properties",
                model_name="PropertyInquiry",
                field_name="contact_email",
                treatment=PersonalDataTreatment.SCRUB,
                note="Inquiry address cleared by the project's own handler.",
            ),
        )
```

A declared treatment other than `KEEP_LINK` needs the declaring app's own
`anonymize_account` executor and `anonymize_handlers` capability, as above; the
executor receives the pre-scrub identity (address, full name, username) and an
`email_verified` keyword stating whether allauth holds a verified login address
for that account, and it may run an address-based selector only when the keyword
is true — the address a self-registered account typed is otherwise unproven and
may belong to someone else. A `PersonalDataExclusion` records a candidate field confirmed not to hold personal
data, with its reason. `orgs` keeps only the rows no installed module declares
for itself (its own, Django contrib's, and the installed third-party rows).

A project app (or a module) that sends email through notifications'
`send_notification` also declares whom the message is about through the
required `about_users` keyword — the saved users it is about, an explicit
empty sequence when it is about no platform user. Notifications stores the
link on the message, where account anonymization selects it, so a sender
cannot omit it silently; Module Conventions rule 50 reserves the retired
`actor_user_id` spelling — the harness fails any module source that writes it
as a mapping key, a subscript key, or a call keyword — and a project app
MUST pass the keyword the same way:

```python
from quickscale_modules_notifications.services import send_notification

send_notification(
    template_key="quickscale_notifications.generic",
    recipients=["person@example.com"],
    context={"headline": "Hello", "body": "Your update is ready."},
    about_users=[request.user],
)
```

Messages already stored with the pre-keyword `actor_user_id` context key, or
whose context carries the person's complete address, stay selectable through
those fallbacks; new sends use the keyword.

## Module Categories

| Module category | Extension model | Example modules |
| --- | --- | --- |
| Foundation/auth | Project-owned user-related models plus settings and templates | `auth` |
| Domain/content | Base classes, templates, settings, documented public APIs | `listings`, parts of `blog`, future vertical modules |
| Data-driven | Settings, templates, documented public APIs, selected signals | `forms`, parts of `crm` |
| Integration/service | Settings plus public service APIs, and an extension class where behavior is project-specific | `storage`, `notifications`, `analytics` |
| Operational | Settings, commands, public service APIs, admin actions | `backups` |
| Theme/frontend | User-owned generated code | showcase themes |

Some modules also ship QuickScale-owned routed surfaces as part of their
documented contract. Current shipped examples include blog and listings public
pages plus publish/media endpoints, the CRM dashboard and API router, forms
public/admin endpoints, and the notifications webhook endpoint. These are
narrow, module-owned surfaces wired by QuickScale, not a blanket allowance for
arbitrary new module HTTP APIs.

## Two Support Tiers

| Tier | Meaning | Upgrade expectation |
| --- | --- | --- |
| Tier 1: Stable | Project-owned app when adopted, settings, template overrides, the extension class and its documented methods, documented public service APIs, documented signals | Survives normal module updates with little or no merge work |
| Tier 2: Structured | Module-specific subclassing such as abstract models or admin/API base classes | Survives minor updates while the contract is documented and versioned |

Any direct edit to files under `modules/<name>/` is outside the supported extension contract. `quickscale update` compares the embedded tree with the split commit recorded in `.quickscale/state.yml`, refuses to pull a detected edit while listing the changed paths (or when that recorded tree cannot be read), and accepts `--allow-local-changes` to proceed; users who override accept responsibility for manual reconciliation.

A template override survives updates because updates never touch it, which also means it stops receiving the module's later fixes to that template. See [user_manual.md: What `quickscale update` changes, and what stays yours](./user_manual.md#what-quickscale-update-changes-and-what-stays-yours) for override placement, drift, and the post-update checklist.

## Special Case: Auth

The auth module owns the user model (`AUTH_USER_MODEL = "quickscale_auth.User"`), so this
foundational model lives in updateable module code.

- Editing `modules/auth/models.py` directly is outside the supported extension contract.
- Project-specific user data goes in project-owned models related to the user, wired with
  project-level signals.
- Module code refers to the user model only through `settings.AUTH_USER_MODEL`.

## Standard Documentation Contract for Every Module

[Module Conventions rule 11](module_conventions.md#module-conventions) owns the README outline:
Overview, Configuration (every manifest option), Public surface, URLs, Management commands,
Operations, Extending — in that order, with no versions in headings. Rule 38 adds that the
Configuration heading names every manifest option key and the Management commands heading
names every command the module ships and every flag those commands declare.

The extension contract belongs inside the README's Extending section: the five answers below are
mandatory and appear as level-three (`###`) subsections, in this order, each with a non-blank
answer. Module Conventions rule 38's conformance test checks them.

1. **What QuickScale owns**
2. **What the project owns**
3. **Update-safe customizations**
4. **Structured extension points**
5. **Upgrade expectations**

The `### Structured extension points` answer names each surface the manifest declares. For
`templates`, it names the project override path (`templates/<app label>/`) or an explicit
template-override/presentation-surface phrase; a sender's "template key" names a different
mechanism. Module Conventions rule 52 checks that answer against `extension_surfaces`, and rule
38 keeps the five `###` headings fixed.

Suggested supporting material for those answers (not separately checked):

| Section | Purpose |
| --- | --- |
| Supported extension surfaces | Names the module's declared `extension_surfaces` mechanisms |
| Update-safe examples | Shows the normal path for project developers |
| Managed files | Lists files regenerated by QuickScale |
| Compatibility notes | Identifies stable APIs versus internal implementation details |

## Compatibility and Update Policy

1. **Tier 1 surfaces are stable across minor releases** unless explicitly deprecated.
2. **Tier 2 surfaces may evolve, but changes must be called out in release notes.**
3. **Extension-class methods follow the tier their module declares.** Adding a method is a minor
   release; removing a method or changing its signature is a breaking change.
4. **Managed files are never user-editable, may be regenerated at any time, and are not an
   extension surface.**
5. **Themes remain user-owned frontend code and do not participate in the module update guarantee.**

## Final Rule

> Extend QuickScale only through a module's **declared extension surfaces** — settings, template overrides, base classes where the module offers them, and its extension class — and connect a documented signal to react to events. Service APIs are the module's public API. Embedded module source MUST NOT be edited directly.

## Building a Module (Authoring Checklist) {#building-a-module-authoring-checklist}

> **Conventions.** Names, file set, URLs, templates, APIs, checks, and tests follow
> [module_conventions.md](module_conventions.md#module-conventions), enforced by its conformance
> test. SA215 renamed the app label from `quickscale_modules_<name>` to `quickscale_<name>`
> (templates and static files already used it); the Python package path stays
> `quickscale_modules_<name>`.

Mechanics for creating a new `quickscale_modules/<name>` package. The *rules* this
checklist serves are authoritative elsewhere and this document does not restate them:

- **What a module must be** — concrete models, initial migrations, PostgreSQL-only test
  settings, coverage minimums, and the service-style exception:
  [module_architecture.md §Module Implementation Requirements](module_architecture.md#module-implementation-checklist).
- **What a module may own, and what core and the CLI may not** — the app/wiring split,
  single app-declaration authority, and the no-fallback rule:
  [module_architecture.md §Module Wiring Authority](module_architecture.md#module-wiring-authority).

**The short version:** a module is a standard Django app that additionally declares its
own wiring in its own `module.yml` and executes it through its own `adapter.py`. Adding a
module edits `quickscale_core` only in the places section 4 lists; every other core or CLI
file derives what it needs from discovery.

**1. Package Structure:**
- [ ] `quickscale_modules/<name>/pyproject.toml` — Package config (see template below)
- [ ] `quickscale_modules/<name>/README.md` — Installation, configuration, and usage guide
- [ ] `quickscale_modules/<name>/src/quickscale_modules_<name>/` — Source code (src/ layout)
- [ ] `quickscale_modules/<name>/tests/` — Test suite (outside src/)
- [ ] `quickscale_modules/<name>/tests/__init__.py` — Tests package init
- [ ] `quickscale_modules/<name>/tests/settings.py` — Django test settings
- [ ] `quickscale_modules/<name>/tests/conftest.py` — pytest fixtures

**1.1. Module pyproject.toml Template:**
```toml
[project]
name = "quickscale-module-<name>"
version = "0.XX.0"
description = "QuickScale <name> module - brief description"
requires-python = ">=3.14,<3.15"
readme = "README.md"
license = "Apache-2.0"
authors = [{name = "Experto AI", email = "victor@experto.ai"}]
dynamic = ["dependencies"]

[tool.poetry]
packages = [{include = "quickscale_modules_<name>", from = "src"}]

[tool.poetry.dependencies]
python = ">=3.14,<3.15"
Django = ">=6.0.8,<6.1.0"
# Add module-specific runtime dependencies here (e.g., django-allauth, Pillow).
# Every module declares the lockstep core dependency last (module.yml lists
# the bare name `quickscale-core`; this path spec installs it in the monorepo).
quickscale-core = {path = "../../quickscale_core", develop = true}

[tool.poetry.group.dev.dependencies]
# Dev-group specs take the caret form; the shared tooling comes from the
# root development environment in the monorepo.
pytest-django = "^4.11.1"

[build-system]
requires = ["poetry-core>=2.0,<3.0"]
build-backend = "poetry.core.masonry.api"

# Required. Any [tool.ruff.*] table makes this file Ruff's config root for the
# module, so the repo-root ruff.toml no longer applies here and these values
# have to be restated. Without the explicit `select`, the module falls back to
# whatever Ruff's built-in defaults happen to be in the installed version, and
# a release that widens them breaks `make lint`. Keep these in step with the
# other modules — see the runtime-pin inventory in implementation_contract.md.
[tool.ruff]
target-version = "py314"

[tool.ruff.lint]
select = ["E4", "E7", "E9", "F", "S"]

# The S (flake8-bandit) rules govern shipped package source. The Bandit
# static-security gate already scopes its scan to maintained source roots,
# excluding test trees; this table keeps the Ruff selection in step.
[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S"]

[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "tests.settings"
# The module dir, its src tree, and the workspace root that carries the
# shared test helpers (tests_shared/ in the monorepo, the project root when
# the module is embedded).
pythonpath = [".", "src", "../.."]
python_files = ["test_*.py"]
testpaths = ["tests"]
addopts = "-v --cov=quickscale_modules_<name> --cov-report=html --cov-report=term-missing --cov-fail-under=90"
# The marker block every module declares, the union of the markers the
# suites use: a suite that adds one of these behaviours needs no pyproject
# edit, and no suite can use a marker it never declared.
markers = [
    "bypass_rls: test requires BYPASSRLS database privilege (superuser / migration DDL). Deselected unless QS_ALLOW_BYPASSRLS is exactly 1.",
    "e2e: End-to-end integration tests that exercise the full user workflow",
    "isolation: cross-tenant isolation tests (roadmap Finding 14 / F11 rollout)",
]

[tool.coverage.report]
fail_under = 90

[tool.django-stubs]
django_settings_module = "tests.settings"
```

One template, checked by the conformance harness (rule 18): every module's file carries these
tables in this order and these literal values. The per-module slots are the project name and
description, the package include, the module's own runtime and dev dependency names, and its
extras. Two values sit outside the diff by design: of `addopts` only the `--cov` target is
compared, and `version` is kept equal to the repository `VERSION` by `make version-check`.
Anything else is a diff the harness fails.

**1.2. Register Module in Root pyproject.toml:**
Add the module to root `pyproject.toml` for centralized testing:
```toml
[tool.poetry.dependencies]
quickscale-module-<name> = {path = "./quickscale_modules/<name>", develop = true}
```

**1.3. Register Module in Root mypy.ini:**
Add mypy overrides for the module (Django models need relaxed type checking). This root section is
the module's only type-check configuration; it may relax at most these options and no
`[tool.mypy]` goes in the module's `pyproject.toml` (Module Conventions rule 36):
```ini
[mypy-quickscale_modules_<name>.*]
disallow_untyped_defs = False
warn_return_any = False
warn_unused_ignores = False
disable_error_code = var-annotated
```

**2. Source Code (src/quickscale_modules_<name>/):**
- [ ] `__init__.py` — Module version (e.g., `__version__ = "0.67.0"`)
- [ ] `apps.py` — Django AppConfig with proper `name` and `label`
- [ ] `models.py` — **Concrete model(s)** for immediate use (required for domain modules; not required for explicitly approved service-style/integration-only modules)
- [ ] `views.py` — Views with `model` attribute set (required when the module ships routed views)
- [ ] `urls.py` — URL patterns with `app_name` for namespacing, no path prefix, snake_case route names (required when the module ships routed views); the mount is set only in `module.yml`'s `url_includes`
- [ ] `admin.py` — Admin registration for concrete models or operational surfaces (required only when the module ships an admin surface)
- [ ] `migrations/0001_initial.py` — **Initial migration for concrete models** (not required for explicitly approved service-style/integration-only modules)
- [ ] `migrations/__init__.py` — Migrations package init (only when migrations exist)
- [ ] `adapter.py` — **Required.** Exposes `get_manifest_adapter()`, which core's
  `refresh_managed_adapters()` discovers by importing
  `quickscale_modules_<name>.adapter`. It delegates to
  `build_generic_manifest_spec()` so wiring is read from `module.yml` rather than
  written in Python. Hand-build a `ResolverResult` only when the module needs a custom
  post-hook — and even then, source `apps` from the manifest, never as a literal.
  A missing or unimportable adapter raises `ImproperlyConfigured`; there is no fallback.
- [ ] `services.py` — **Required.** The module's public surface for other modules, including `is_enabled()`; `__all__` lists it, public functions take keyword-only parameters after at most one subject, and failures raise the module's `<Name>Error` (Module Conventions rule 23)
- [ ] `extension.py` — **Required when the module declares `extension_class`.** Defines the module's `<Name>Extension` behavior class; `module.yml` declares the `QS_<MODULE>_EXTENSION` option whose default is this class, and the module resolves it through `get_extension("<name>")` (rule 52 checks the file and class)
- [ ] `signals.py` — **Required when the module declares `signals`.** Holds only the module's outgoing signals, named past tense, and receivers live in `receivers.py` (rules 15–16); every newly authored signal fires after commit through `transaction.on_commit`
- [ ] `py.typed` — **Required** (rule 24)
- [ ] `checks.py` — configuration and invariant checks, run from `ready()` through the core helper (when the module has checks)
- [ ] `exceptions.py` — one `<Name>Error` base for the module's own errors (when it raises any)
- [ ] `poetry.toml` and `README.md` — README headings as listed in Module Conventions rule 11

**2.1. module.yml Wiring Block:**

`module.yml` is where the module declares what it contributes to the generated project.
The `apps` projection is what puts the module into `INSTALLED_APPS` — a module that ships
models or a migration and does not declare one is a defect, and a conformance gate fails
on it.

```yaml
# Django apps this module contributes to INSTALLED_APPS.
# This block is the single authority; do not duplicate it in core or the CLI.
derivation:
  wiring_projections:
    - wiring_field: apps
      derivation_type: static
      expression:
        value:
          - quickscale_modules_<name>      # the module's own app package (label quickscale_<name>)
          # plus any third-party apps it requires, e.g. rest_framework
      description: "<name> Django app label"
```

`middleware` follows the same rule: it is declared in `wiring_projections` (with
`wiring_field: middleware`) and read through the adapter, never written as an adapter literal.
The manifest also always carries `required_modules` and `dependencies`: `required_modules`
lists bare first-party module names (or `[]`), and `dependencies` lists bare package names —
one per runtime package in the module's `pyproject.toml`, which carries the specs, including
the lockstep `quickscale-core` dependency every module declares.

`extension_surfaces` declares the module's subset of `settings`, `templates`, `base_classes`,
`extension_class` and `signals`; `settings` is always present. Rule 52 keeps the declaration in
agreement with the README's `### Structured extension points` answer and the module's
`extension.py`, `signals.py` and `templates/<app label>/` tree:

```yaml
extension_surfaces:
  - settings
  - templates
  - extension_class
```

A module whose startup check reads a vendor credential in CI declares the non-live CI
placeholders in a top-level `ci_env` section: each key names one of its declared string
`*_env_var` options (whose resolved value is the environment variable the check reads) and
each value is the placeholder. The generated managed `.github/quickscale-ci-env` renders
those declarations under the resolved names, and the generated workflow loads the file in one
step, so the user-owned workflow names no module value and a renamed option reaches CI through
`quickscale apply`/`quickscale update` alone.

A module whose operators must follow vendor-specific guidance declares an `operations`
section: `title` names the section, `text` is the module-owned Markdown body, and `values`
maps each module-owned value name to its text (a string, or a list of strings rendered
comma-separated with each entry guarded on its own). The text references a value as
`{name}`; a declared option name and a core contract token
(`quickscale_core.contracts.module_options.ADOPTION_STEP_TOKENS`) resolve the same way when
the page renders, so a renamed `*_env_var` follows the project's configuration. The generated
managed `quickscale-operations.md` renders each installed module's section under its title,
and the generated `OPERATIONS.md` links that page once, so the user-owned guide names no
module value and a module release that changes a version, an event list, or an endpoint
regenerates only the managed page.

**3. Templates (if applicable):**
- [ ] `templates/quickscale_<name>/` — Zero-style semantic HTML templates, with one flat `base.html` that the pages extend (emails under `email/`)
- [ ] Static files under `static/quickscale_<name>/{css,js,img}/`; template-tag library named `quickscale_<name>`
- [ ] Templates must work immediately after embed (no user customization required)

**4. Discovery and CLI Integration (quickscale_cli):**

Adding a module edits `quickscale_core` in exactly these places and no others (Module
Conventions rule 37):

- [ ] `quickscale_core/contracts/module_catalog.py` — add the module to `MODULE_CATALOG`, and
      `quickscale_core/contracts/module_discovery.py` — bump `AUTHORITATIVE_MODULE_COUNT`. These
      are the declared release inventory and its count: the consistency test keeps the catalogue
      equal to discovery, and discovery fails hard on a count mismatch until this edit lands
      deliberately
- [ ] `quickscale_core/apply/steps/env_sync.py` — add the module's `EnvExampleModuleSpec` when
      the module contributes a managed `.env.example` block: its title, prose, and `_ENV_VAR`
      option names. The block catalog is presentation data pinned by the env-example
      conformance suite
- [ ] `make manifest-sync` — materialize the bundled manifests under
      `quickscale_core/src/quickscale_core/data/manifests/` from the new module's root
      `module.yml`; the wheel build derives them from the module manifests
- [ ] `quickscale_core/src/quickscale_core/runtime/urls.py` — add the module's
      `_TEMPLATE_MODULE_URLS` row when the Django-rendered shell links the module's named routes
      (rule 41)

Every other per-module constant or module-name branch in core or the CLI is rejected by the
conformance harness; the recorded exceptions are each listed with their reason in
[module_conventions.md](module_conventions.md#module-conventions) (rule 37). The CLI needs
no edit for a new module: `AVAILABLE_MODULES` is discovery-derived and every wiring decision
comes from the module's own `module.yml` and `adapter.py`.

The module's rule 5 layer is recorded in two places: the layer table in
[module_conventions.md](module_conventions.md#module-conventions) and the `MODULE_LAYERS`
mapping in `scripts/module_conventions/core.py`. The conformance check fails when the two
disagree, and when a shipped module carries no entry in one of them.

- [ ] Confirm the module resolves end to end: `refresh_managed_adapters()` registers it,
      and its adapter returns a `ModuleWiringSpec` whose `apps` matches the manifest
- [ ] Interactive plan-time prompts, when the module needs them, live in
      `quickscale_cli/.../commands/module_config.py`. These collect **desired
      configuration only** — they must not decide what the module wires

**Host contracts.** A module depends only on the host project's documented surface. One such
dependency exists today: auth's account-removal view redirects to the host route named `home`
(`reverse_lazy("home")`), so a project must define a URL pattern named `home`. A module that
needs a new project route name records it here as a host contract.

> **Superseded.** Earlier revisions of this checklist instructed authors to write
> `configure_<name>_module()` / `apply_<name>_configuration()` pairs, add the module to a
> `MODULE_CONFIGURATORS` dictionary, edit `INSTALLED_APPS` in the generated `settings.py`
> directly, and update the `embed` command's docstring. That flow described the
> pre-plan/apply `embed` command, removed in **v0.72.0**; `MODULE_CONFIGURATORS` no longer
> exists. Wiring is declared in `module.yml` and executed by the module's `adapter.py`.
> The per-module `apply_<name>_configuration()` functions formerly present in
> `module_config.py` are absent from the settled product bytes and remain a pattern not to copy.
> The former CLI wiring deviation is retired: the desired-configuration-only boundary is
> implemented and accepted through phase E at E0 tip
> `bd2c291ba2d40494970464741ac51bfd45445a19`. **`SA167d`** completion-grade Phase C is a
> conditional post-integration candidate; exact-tip integration remains pending. Current acceptance
> and dependencies live in the [roadmap](roadmap.md#scheduling-table). This is a closeout candidate,
> not an exact-tip integration claim.

The companion declaration-gate work was completed under **`SA167c`** at merge #21. Phases A-E were
accepted on retained product object `91fd3bb6e6b638735361b511c1515cddccce5d15`; the sole
authorized Phase-F verdict under `EV-7` exited 0 on frozen base
`21a33fbf22b033cab07ba63b592e21b999667fb2`, with all twelve CI stages, both E2E lanes, and
exact-scope cleanup green. Closure evidence is archived in [CHANGELOG.md](../../CHANGELOG.md),
and merge position #21 is retired. SA166's subsequent testimony gate is also complete, merge
position #24 is retired, and SA164's fail-loud migration-guardrail repair is complete with merge
position #25 retired. The [roadmap](roadmap.md#scheduling-table) owns subsequent work and scheduling.
This does not alter the module-extension contract or authorize edits to the settled manifest implementation.

SA170's final ordered serial and concurrent campaigns passed against retained product object
`dcfb136f5980195afd69c2c168afc81e02e118c7` plus the reviewed local corrections. SA170 and TA70 are
closed; their final and retained-partial evidence is archived in [CHANGELOG.md](../../CHANGELOG.md).

**5. Template Integration (showcase_react theme):**
- [ ] A module page is its own server-rendered Django template extending `base.html` through one flat module base; its view calls the module's services and its URL include is manifest-declared. The theme carries no per-module page or client seam; the retired React SPA's `quickscaleSeam.*` files are gone.
- [ ] The module's enabled setting follows the manifest; the generated `enabled_modules` context value lists installed-and-enabled modules, so the module needs no hand-written flag in a theme template.
- [ ] A module that contributes to the generated project's user-owned root files declares it in `project_blocks` (Make targets and test environment, CI environment/steps/jobs, or Compose credential pass-through); core renders each declaration into its managed region and names no module (Module Conventions rule 37). A module with an admin shortcut ships `templates/admin/<app_label>/quickscale_shortcut.html`; the generated admin templates call the generic `quickscale_admin` tag.

**6. Testing:**
- [ ] Unit tests for the shipped module contract (models/views/admin for domain modules; services and lifecycle helpers for service-style modules)
- [ ] The module declares the treatment of its own user-linked personal-data fields on its `AppConfig` through `personal_data_declarations` (records from `quickscale_core.runtime`), and its anonymization test asserts the declared treatments on a populated user (rule 49)
- [ ] A personal-data field the module declares that the candidate walk cannot see (an identity name, a JSON payload, rendered text) is pinned in the module's own tests, not in orgs' central inventory test (rule 49)
- [ ] 90% overall mean + 80% per file minimum coverage (CI enforced)
- [ ] Tests use concrete models (not abstract stubs)
- [ ] Required test files: `test_apps.py`, `test_services.py`, `test_migrations.py` (with models), and `test_isolation.py` plus `test_rls_boundary.py` (with tenant models); the boundary queries every tenant table under matching, non-matching and unset context, the isolation suite exercises a non-operator path, and `tests/settings.py` defaults to the restricted role
- [ ] Every `module.yml` option has `type`, `default`, `description`, and its own `validation` block where invalid values exist, each validation key matching the option's type; a mutable option also has `django_setting`; checks spanning options use rule 12's declarative keys (`required_when`, `any_of`, `subset_of`, `excludes`, `intersects`); core and the CLI hold no code for the module's options (Module Conventions rule 12)
- [ ] A module that declares `extension_class` tests a subclass that overrides each documented method, and proves the module resolves it through `get_extension()`
- [ ] Tenant models subclass `TenantModel` (directly or through a module base) with a `Meta` that inherits the base's — the only tenant marker; relations to other modules' models use a `quickscale_<module>_<name>` `related_name` (plural, or singular for a one-to-one); concrete models define `__str__` and `Meta.ordering` (rules 13–14)
- [ ] `__init__.py` holds only `__version__` and `__all__ = ["__version__"]`; `signals.py` holds only sent signals and receivers live in `receivers.py` (rules 15–16)
- [ ] Commands raise `CommandError` on expected failure (no `print()` or `sys.exit()`); data-destroying commands take `--dry-run` (rule 17)
- [ ] Views managing tenant data check the org role through orgs' `permissions` (`require_org_role`, `OrgRoleMixin`, `HasOrgRole`), never `is_staff` / `is_superuser` / `IsAdminUser` (rule 19)
- [ ] Email goes through notifications' `send_notification` with `notifications` in `required_modules` (rule 20), and every person the message is about is declared through the required `about_users` keyword (rule 50); emails, analytics events, vendor calls, and cache purges caused by a write run in `transaction.on_commit`, with a test that rolls the write back and sees no effect (rule 21)
- [ ] Analytics events are named `quickscale_<module>_<event>` in the module's own `services.py` and sent with analytics' `capture_event` (rule 22); cache keys are `quickscale_<module>:<name>` and the current time is `timezone.now()` (rule 24)
- [ ] Constraints and indexes are named `quickscale_<module>_…` / `qs_<module>_…_idx`, no `unique_together` (rule 25); a webhook is a DRF `APIView` without authentication, permission, or throttle classes that hands the body to `services.py`, answers `200`/`400`/`404`, and deduplicates provider events (rule 26)
- [ ] `on_delete` on `User` is `SET_NULL` (never `PROTECT`), `CASCADE` only on the listed fields (rule 27; the user-FK conformance gate); package files use the allowed names or a private `_<name>.py` (rule 28); test files are `test_<subject>.py`, with no ticket number in the name, docstrings, comments, identifiers, or string literals, and a manifest description carries no ticket number or release stamp (rule 29)
- [ ] Wiring writes a Django or third-party setting another module also writes only with the same value, or `apply` fails (rule 30); throttle scopes are `quickscale_<module>_<purpose>` with the rate from a `_RATE_LIMIT` option (rule 32); every name in a namespace shared with the project carries the `quickscale_<module>` stem (rule 33)
- [ ] The module names no higher-layer module anywhere in its source — by import, app label, `get_model`, or `is_installed` (rule 34); secrets arrive as settings rendered by `apply` from the `_ENV_VAR` option, never through `os.getenv`, and `checks.py` fails startup when a needed secret is empty (rule 35)
- [ ] The README names every option key under Configuration, every command and flag under Management commands, and answers the five Extending questions as `###` subsections (rule 38); `required_modules` lists bare names, with no version floor and no `implies` (rule 39)
- [ ] `tests/settings.py` uses `django.db.backends.postgresql` only — SQLite in test settings is prohibited per Database Policy

**7. Split Branch Publishing:**
- [ ] Run `make publish-module MODULE=<name> EXPECTED_REMOTE_SHA=<40-hex-remote-sha>` after implementation. Supply the exact 40-hex SHA expected on the remote split branch; an absent remote branch is not authorization.
- [ ] Verify split branch exists: `splits/<name>-module`
- [ ] At release time this branch is published and sealed as part of the ordered release sequence in
      [publish_procedure.md](publish_procedure.md); do not seal or publish a module on its own.

**8. Module Admission Contract Review (required for a module-contract change):**

A change to this checklist, [module_architecture.md §Module Manifest Architecture](module_architecture.md#module-manifest-architecture), or a module's admission behavior is reviewed against the supported loader before merge. Walk the linked architecture guide and this checklist together and record these four admission cases:

| Case | Physical shape | Required outcome |
|---|---|---|
| **Valid-present** | module directory with a valid `module.yml` | Admitted; `adapter.py` exposes `get_manifest_adapter()` and `refresh_managed_adapters()` imports it |
| **Incomplete-present** | module directory without `module.yml` | Fails hard before adapter import; no fallback and no all-immutable interpretation |
| **Absent-directory** | no module directory | Legitimate subset; non-strict inspection returns no module, and strict inspection raises |
| **Historical-content** | embedded manifest from an older release | Read with the vintage-id requirement opted out; a missing manifest file is still an error |

A present but malformed `module.yml` is a separate fail-hard case: presence discovery sees the file and classifies the directory ACTIVE, so the adapter import may succeed before the manifest loader refuses the malformed content when it reads it. No fallback applies.

The review confirms that both guides state the same mandatory manifest and adapter rules and that neither promises manifest-less compatibility. Record the review with the change; a string scan alone cannot establish semantic consistency.

## References

### Internal QuickScale References

- [docs/technical/decisions.md](decisions.md)
- [docs/technical/generated_project_structure.md](generated_project_structure.md)
- [docs/technical/user_manual.md](user_manual.md)
- [examples/client_extensions/README.md](../../examples/client_extensions/README.md)
- [quickscale_core/src/quickscale_core/module_wiring.py](../../quickscale_core/src/quickscale_core/module_wiring.py)
