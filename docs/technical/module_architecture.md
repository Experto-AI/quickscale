# Module Architecture (Authoritative)

Owns plan/apply state rules, module configuration, the module manifest, derivation, wiring
authority, implementation requirements, bundled inventory and presence states. Per-module naming
and coupling rules: [module_conventions.md](module_conventions.md). Repository-wide tie-breakers:
[decisions.md](decisions.md).

## Plan/Apply Architecture {#planapply-architecture}

**Architectural Decision:** QuickScale uses **Terraform-style declarative configuration** with distinct desired state and applied state tracking.

### **Core Decision**

Projects are managed through two configuration files with clear separation of concerns:

| File | Purpose | Role |
|------|---------|------|
| `quickscale.yml` | Declared desired configuration | Input (what user wants) |
| `.quickscale/state.yml` | Applied state after execution | Sole authoritative applied-state store (output — what was actually done) |
| `.quickscale/config.yml` | Legacy module metadata | Compatibility input only (read-through imported when `state.yml` lacks consolidated sections; ignored when consolidated sections are present) |

### **Desired State Schema** (`quickscale.yml`)

User-editable configuration file. See [plan-apply-system.md § Schema Definitions](./plan-apply-system.md#quickscaleyml-desired-state) for the canonical shape.

**Constraints**:
- ✅ Version-controllable (stored in git)
- ✅ `version` is the plan/apply schema version and is currently the string `"1"`
- ✅ User-editable and reviewable
- ✅ One file per project
- ✅ `project.slug` is the filesystem/service identity
- ✅ `project.package` is the Python import/package identity and MUST NOT be inferred from the project directory name
- ✅ Location: Project root

### **Applied State Schema** (`.quickscale/state.yml`)

System-managed; the sole authoritative applied-state store. Canonical shape, including per-module tracking fields (`prefix`, `branch`, `installed_at`) and managed-file/region hash records (`managed_files`, `managed_regions`): [plan-apply-system.md § Schema Definitions](./plan-apply-system.md#quickscalestateyml-applied-state--sole-authoritative-store).

Legacy `config.yml` and `file_hashes.yml` are compatibility inputs only: read-through imported when `state.yml` lacks the consolidated sections, ignored otherwise. Leftover legacy files are ignored debris.

**Constraints**:
- ✅ Auto-generated and auto-updated by `quickscale apply` and `quickscale update`
- ✅ Do NOT edit manually (system will overwrite)
- ✅ Uses the same schema version string `"1"`; installed module versions stay as per-module metadata inside state
- ✅ One file per project
- ✅ Preserve explicit `project.slug` and `project.package` identity in state
- ✅ Location: `.quickscale/state.yml`

### **Installed Module Version Source**

- ✅ The installed version recorded for an embedded module MUST come from that module's embedded `modules/<name>/module.yml` `version` field
- ✅ `.quickscale/state.yml` stores that canonical manifest version for each installed module
- ✅ Package `pyproject.toml` version fields and any exported module `__version__` string MUST match `module.yml` when they exist
- ✅ Legacy `v`-prefixed stored versions normalize to the manifest form without the prefix

### **Idempotency Requirements**

- ❌ NEVER re-execute already-applied modules
- ✅ Skip modules that are already embedded
- ✅ Only embed modules that appear in desired state but not in applied state
- ✅ Managed wiring is generated from the module set recorded in applied state, so a module present only in desired state while embedding is skipped (`--no-modules`) stays pending and does not reach generated settings, URLs, or project generation output; the later `.env.example` sync still follows desired configuration
- ✅ Remove modules that were applied but no longer appear in desired state

### **State Integrity**

- ✅ Write state file atomically (no partial writes)
- ✅ Include timestamps plus canonical installed module version/commit metadata for auditing
- ✅ Never repair state from manual edits — reject an invalid format outright
- ✅ Hold an advisory lock (`.quickscale/<name>.lock`, exclusive-create, fail-fast)
  around every `state.yml` read/modify/write so concurrent apply, update and
  remove operations fail closed instead of racing
- ✅ Recovery state is separate: `.quickscale/apply-recovery.yml` holds recovery
  metadata as defined by the [Plan/Apply Contract](implementation_contract.md#planapply-architecture), and
  `.quickscale/update-journal.yml` holds only an interrupted update's pre-pull
  commit, module targets, phase and the intended then recorded images of the
  tracking files and module trees it writes; the next update resumes that set,
  refusing a commit, a `committed` record whose proof fails, a foreign staged
  entry or an unrecorded change it would restore over, and applied state stays in
  `.quickscale/state.yml`. Pre-publication stages are transaction-owned under
  `.quickscale/update-staging/<transaction id>/`.
  `quickscale apply`, `quickscale deploy railway` and `quickscale remove` refuse
  while the journal is pending; apply and deploy recheck it under the operation
  lock before any state write or remote dispatch, deploy also refuses a pending
  apply recovery ledger there, and `quickscale update` refuses under that lock
  while a pending apply recovery ledger exists.
  `.quickscale/remove-recovery/record.yml` holds only an interrupted removal's
  module, phase, preimage digests and recorded outputs; the module tree moves
  into the store until the record commits or rolls back. `quickscale apply`,
  `quickscale update` and `quickscale deploy railway` refuse while that record
  is pending, and `quickscale remove` refuses a pending update journal or apply
  ledger and another module's removal record. A retry continues the recorded
  removal when every live path is a preimage or a recorded output, and otherwise
  refuses without restoring ambiguous bytes.
- ✅ Resume progress is bound to intent: `quickscale apply` records the canonical
  desired/execution digest before step 1, refuses a changed, legacy, or
  newer-format recovery before any effect, and offers `--discard-recovery` as
  the explicit reviewed fresh-plan path that rolls back no local or remote effect

The apply execution sequence, the delta computation, and the declarative/
idempotent/incremental/traceable/recoverable properties they produce are described
in [plan-apply-system.md §Execution Order](./plan-apply-system.md#execution-order)
and [§State Management](./plan-apply-system.md#state-management). Workflow examples:
[user_manual.md §4.3](./user_manual.md#43-planapply-commands).
Generated layout: [generated_project_structure.md](./generated_project_structure.md#state-and-module-metadata).


## Module Configuration Strategy {#module-configuration-strategy}

**Rule:** Module configuration is declarative. `quickscale plan` selects modules
and writes `quickscale.yml`; module-specific values are set in `quickscale.yml`
(optionally captured interactively via `quickscale plan --configure-modules`);
`quickscale apply` materializes them.

- ✅ Plan/apply is the primary workflow — desired config lives in
  `quickscale.yml`, applied config is tracked in `.quickscale/state.yml`
- ✅ Apply owns the wiring: `INSTALLED_APPS`, module-specific settings,
  module URLs, and the initial migration
- ❌ The user never hand-edits `settings.py`, `urls.py`, or `INSTALLED_APPS` to
  install a module

Schema and worked examples:
[plan-apply-system.md §Schema Definitions](./plan-apply-system.md#schema-definitions) and
[user_manual.md §4.3](./user_manual.md#43-planapply-commands).

### Per-module desired-config contracts

**Auth desired-config validation rule:** `quickscale.yml` is
validated against the canonical auth desired-config contract before
sanitize/post-init normalization runs. Legacy desired-config keys such as
`modules.auth.allow_registration` and `modules.auth.social_providers`, plus any
other non-canonical auth keys, are rejected at the `quickscale.yml` boundary.
The accepted desired-config contract is:

- `modules.auth.registration_enabled: true|false`
- `modules.auth.email_verification: none|optional|mandatory`
- `modules.auth.authentication_method: email|username|both`
- `modules.auth.session_cookie_age: <positive integer seconds>` (optional)

Retired keys fail hard in `.quickscale/state.yml` as well
([module_conventions.md](module_conventions.md#module-conventions) rule 6).

**Storage URL rule:** `modules.storage.public_base_url` is the sole
public media URL setting for storage-backed assets. Helper-built blog/storage
URLs must use `public_base_url` when configured and fall back to Django's
effective `MEDIA_URL` path with the authored query/fragment suffix in local
development when it is blank, and it is required for the `s3` and `r2`
backends. `custom_domain` is not part of the
supported storage contract. The storage adapter projects the configured
`public_base_url` (when set) as the neutral `PUBLIC_MEDIA_URL` setting for the
generated enforcing CSP image policy; its own `MEDIA_URL` projection carries
the slash-terminated path and the neutral `MEDIA_URL_SUFFIX` carries the
authored query and fragment. Both are derived read-only settings, not operator
settings.

**Backups contract rule:** `modules.backups` artifacts are private operational
files.

- ✅ Native PostgreSQL 18 custom dumps are the real disaster-recovery path for
  generated PostgreSQL projects, on both local Docker and Railway
- ✅ JSON artifacts are **export-only** — acceptable for non-PostgreSQL
  development/test fixture export and operator inspection
- ✅ Destructive restore is guarded on both supported surfaces: BackupPolicy-admin
  restore requires exact filename confirmation plus the explicit `allow_restore`
  request parameter the backups module fills from `QS_BACKUPS_ALLOW_RESTORE`; CLI
  restore keeps its existing syntax under the same guardrails
- ✅ Scheduled execution is command-driven only (`manage.py quickscale_backups_create
  --trigger scheduled`, or an equivalent platform cron job)
- ✅ Dump and restore run under a privileged PostgreSQL connection —
  `QS_BACKUPS_DB_URL` when a dedicated backup role is configured,
  otherwise `DATABASE_URL` — never the restricted runtime role; the engine refuses
  a `NOBYPASSRLS` role
- ✅ Capture and restore MUST use a privileged connection that names the same
  database as the default connection; a different NAME refuses, and a different
  HOST or PORT refuses unless `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` declares a
  documented proxy alias. The post-restore migration reuses the restore's guarded
  connection; it MUST NOT resolve the target again
- ✅ Capture MUST refuse while the database has an unapplied migration, so the
  recorded module and project migration identity describes the dumped schema
- ✅ A destructive restore MUST read the target's database purge history before it
  overwrites the database, MUST read the restored artifact's captured history
  when it records one, MUST read every retained snapshot report whose recorded
  source identity matches the artifact and include that report's captured
  history, and, for an artifact captured from a different database, MUST read
  the source database's current history over the operator-declared read-only
  `QS_BACKUPS_SOURCE_DB_URL` connection, MUST apply the union before replay,
  MUST reconcile a preserved history table with the restored migration state
  before any forward migration, and MUST re-apply every recorded purge inside
  the same guarded operation; it MUST refuse when that history or a matching
  retained report is unreadable, when a cross-database source history is
  unreachable, or when it records no database history for a purge, unless the
  request explicitly acknowledges that the recorded source database is lost by
  typing that database's name. That acknowledgement MUST skip the source read,
  MUST ignore any declared `QS_BACKUPS_SOURCE_DB_URL`, MUST apply the target's,
  the retained reports' and the artifact's history, and MUST record the window
  it cannot cover: the newest readable same-source retained capture when that
  capture is strictly later than the restored recovery point, otherwise the
  restored capture; it MUST NOT be implied by another flag
- ✅ Prune, pin/unpin, restore-source use and direct artifact deletion MUST acquire the same
  catalog-database lifecycle advisory lock as purge and media sync; the canonical non-secret
  catalog identity (default connection engine, lowercased host, defaulted port and database name)
  is the boundary key, a cross-target restore with a reachable declared source also holds that
  source catalog's boundary, and a missing or ambiguous identity, a malformed or partial recorded
  source identity, or a mismatched declaration or lost-source acknowledgement MUST refuse before destructive work, and direct artifact deletion MUST refuse a foreign-owned artifact (recorded source catalog differs) before any tombstone, audit entry or storage effect
- ✅ Private-remote credentials are referenced by environment-variable **name**
  only
- ✅ When `modules.backups.local_directory` is repo-relative, `quickscale apply`
  MUST add that directory to `.gitignore` without hiding `.quickscale/state.yml`
- ❌ Backup artifacts MUST NOT use `public_base_url`, public media URLs, or
  template-visible asset helpers
- ❌ JSON artifacts are NOT a supported restore surface for generated PostgreSQL
  projects
- ❌ No standalone admin upload/offload action, and no admin materialization path
  for remote-only artifacts — the admin restore surface covers row-backed local
  artifacts already on disk; admin download and validate stay local-file-only
- ❌ Raw credential values MUST NOT be persisted in `quickscale.yml`,
  `.quickscale/state.yml`, or `BackupArtifact` rows

`quickscale apply` MAY update managed backend/runtime wiring, the
marker-paired module regions a manifest's `project_blocks` declaration owns in
`Makefile`, `.github/workflows/ci.yml`, and `docker-compose.yml`, and the
core-owned Dockerfile and Compose frontend regions; it does NOT
rewrite the user-owned content around those regions in already-generated
projects ([generated_file_ownership.md](generated_file_ownership.md#managed-module-regions-in-user-owned-root-files)).
When the PostgreSQL 18 backups contract requires new image packages or runner
tooling outside a region, existing generated projects adopt those changes
manually; fresh generations pick them up from the updated templates.

Engine boundary: §[DR Engine Boundary Contract](decisions-recovery.md#disaster-recovery-engine-boundary-contract-f5--m10).


## Module Manifest Architecture {#module-manifest-architecture}

**Architectural Decision:** Each module includes `module.yml` declaring configuration options as mutable or immutable.

**Manifest Schema:** See [plan-apply-system.md § Module Manifest](./plan-apply-system.md#module-manifest-moduleyml) for the canonical shape.

**Configuration Rules:**

| Aspect | Mutable | Immutable |
|--------|---------|-----------|
| **Definition** | Runtime-changeable via `quickscale apply` | Embed-time-only, locked after |
| **Storage** | Django `settings.py` | `.quickscale/state.yml` |
| **Changes** | Auto-update settings.py on apply | Reject with error guidance |
| **Code** | Read from settings (no hardcoding) | Configured at embed time |
| **Example** | `ACCOUNT_ALLOW_REGISTRATION` | `authentication_method` |

**Apply Behavior** (extends Plan/Apply):
1. Load module manifest from embedded module
2. Compare desired config (`quickscale.yml`) vs applied state (`.quickscale/state.yml`)
3. For mutable changes: update `settings.py` automatically
4. For immutable changes: error with guidance ("To change X, run `quickscale remove <module>` then re-embed")
5. Update `.quickscale/state.yml` with new config values

**Constraints:**
- ✅ Every module MUST have `module.yml` at package root
- ✅ `module.yml` `version` is the canonical installed-version source after embed
- ✅ Every shipped `module.yml` declares `ui_contract: v1`, the kit compatibility contract this
  release supports; generation refuses a manifest that omits it or names another contract, while an
  embedded historical copy stays readable so an older project can be inspected and upgraded
- ✅ Every shipped `module.yml` declares `extension_surfaces` from the closed vocabulary (`settings`
  required, plus `templates`, `base_classes`, `extension_class`, and `signals`); it is declaration
  metadata with no runtime wiring, and the Module Conventions conformance check (rule 52) keeps it
  in agreement with the README's Structured extension points and the module's `extension.py`,
  `signals.py`, and template folder
- ✅ `module.yml` `dependencies` names MUST match the non-baseline runtime package names declared in the module `pyproject.toml`, listing the bare name only; `module.yml` defines the required package set and `pyproject.toml` carries the Poetry specs. Every module declares `quickscale-core`
- ✅ Mutable options MUST specify `django_setting` key
- ✅ Immutable options MUST NOT have `django_setting`
- ✅ Package `pyproject.toml` version metadata and exported `__version__` values MUST match `module.yml` when present
- ✅ Module code MUST read configurable values from settings (not hardcoded)
- ✅ A present module directory MUST have a valid `module.yml` and its required adapter. A directory without a manifest is INCOMPLETE and fails hard, with no fallback and no all-immutable interpretation; a present module whose adapter is missing or unimportable fails hard at adapter import. Only an absent directory is a legitimate subset: non-strict inspection returns no module and strict inspection raises. Historical manifest-content exceptions do not permit a missing manifest file; `compute_delta`'s missing-map default is not an admission exception
- ✅ Options that would require rewriting generated theme-owned frontend routes, navigation, or page registries are not valid mutable plan/apply config; use fixed built-in routes or treat the frontend change as fresh-generation/manual-adoption work
- ✅ A module page is a server-rendered Django template that calls the module's services; the
  retired SPA's `frontend_resources` hook file is no longer emitted. A template passes the
  service's display data straight into the page instead of fetching a JSON endpoint.
- ✅ A module that ships a custom-element island declares it in `islands` as a `{tag, entry}`
  pair: the tag is a `qs-<module>-` custom-element name and the entry is a module-relative
  file. The loader refuses a malformed tag, a non-module-relative entry or a repeated tag;
  `quickscale check` refuses a duplicate tag across installed modules and an entry that does
  not resolve to a file inside its module
- ✅ A module that contributes to the generated project's user-owned root files declares it in
  `project_blocks`: `make_targets` and `make_test_env` render into the `Makefile` region,
  `ci_steps` and `ci_jobs` into the CI workflow's two regions, and `compose_env` names the
  credential options whose resolved environment-variable names the Compose backend service passes
  through. `serving_strip_env` names the privileged maintenance credentials the generated
  `start.sh` removes before any Django import; it is a generation-time declaration, so `apply`
  does not rewrite an existing launcher. Core renders each managed region and the launcher strip
  block generically and names no module (Module Conventions rule 37)
- ✅ Every shipped `contract_vintage` carries an `sa<NNN>-<slug>` `id`, its identity in the adopted
  legacy-id namespace (module vintages are `module_steps` entries in the release files and keep
  their legacy ids; project steps are release-keyed under [§ Contract Step Identity](decisions-upgrades.md#contract-step-identity)):
  the loader refuses a vintage without one, and the CLI satisfies a
  declared vintage while the project records its release-keyed version key or
  a legacy id unique across the declaration — adoption is the one mechanism,
  and a version comparison never stands in for a recorded token
- ✅ A generated project's embedded manifest is a historical copy: it is read through an explicit
  opt-out of the id requirement so a project installed before the requirement stays upgradable,
  while shipped manifests are read strictly and synthesize their vintage from the release-file
  entry for their module when one exists
- ✅ Contract-vintage adoption-step prose references a shared core contract value as a declared
  `{name}` token (for example `{stripe_api_version}`) that the loader resolves when it reads the
  manifest or the module's release-file entry, so the value is authored once in
  `quickscale_core.contracts.module_options` and reaches module code through the
  `quickscale_core.runtime.manifest` facade instead of being hand-copied into the declaration;
  a changed step text takes a new step id as usual
- ❌ A shipped vintage without an id — a manifest block or a release-file module entry — or a
  version comparison standing in for a recorded token

**Tie-Breaker:** For config option disputes, default to **immutable** (safer) unless explicit `django_setting` mapping exists.


## Module Derivation Schema {#module-derivation-schema}

**Rule:** Declarative derivation is the **single source** of per-module
normalisation and validation knowledge. `module.yml` — not imperative helpers —
is authoritative for how a configuration option normalises, validates, and
projects into a Django setting.

**Option checks** ([module_conventions.md](module_conventions.md#module-conventions) rule 12): within
`module.yml`, an option's checks are written in its own `validation` block under
`config`, and the option-validation engine reads that block directly — one
engine, authored next to the option; `derivation.option_derivations.<option>.validation_rules`
and `legacy_aliases` are refused at load, as are the top-level
`derivation.validation_rules` and `derivation.legacy_aliases` lists (rule 6
forbids aliases). A direct one-to-one projection is the option's `django_setting`
alone; `derived_settings` is only for a setting computed from several options or
transformed, and carries no default (the option's `default` is the only one). The
derivation section keeps normalisation, those computed settings, and wiring.

**Option pipeline.** The generic boundary owns the whole option pipeline:
`module.yml` declares each option's default, normalization rules, and checks,
the shared normalization engine canonicalizes every resolved value before any
post-resolution hook runs, and a hook contributes only what the declarative
resolver cannot express (a composite setting, a runtime selection, an
off-switch transformation, or managed rendering). A hook never re-validates,
re-coerces, re-normalizes, or manufactures a fallback for an option value the
boundary already handled, and no hook or rendering runs for a supplied value
the manifest's checks refuse. Raw supplied values are judged before any lossy
conversion: the declared type is checked against the supplied shape (`None`,
containers, and integer booleans are refused), a declared normalization rule's
conversion is the only way a string spelling satisfies the declared type, and
hooks consume the canonical value.

**Hook boundary.** The hook boundary is structural: a post-resolution hook
receives a frozen, typed resolved-options object — one read-only attribute per
declared option, no mapping interface — so a hook that reads a raw option fails
with a type or attribute error, and no detector polices the hook bodies.

`path_or_absolute_url` is the parameter-free normalization kind for a
relative-or-absolute path URL such as `MEDIA_URL`: strip whitespace; a blank
result substitutes the owning option's declared string default and strips its
whitespace through the same transformation; prepend `/` unless the value
already starts with `/` or the literal `http`; append `/` to the path when
absent, before any query or fragment, so their text is preserved unchanged; and
preserve every other byte — repeated slashes, query/fragment text, and case
included. It is distinct from `url`, which prepends `https://` to a scheme-less
value and strips a trailing path slash before any query or fragment, and it
never lowercases or collapses a path.
The default comes from the option's own declaration through shared
normalization; no core or adapter constant supplies a media default, and a
low-level normalization call with no declared default available must not invent
one. A mapped `_ENV_VAR` option keeps its name setting and gains the
suffix-stripped secret setting: the deferred `__QS_ENV__:<name>` reference for a
nonblank validated name, and the literal empty string for a blank one. Plan and
apply never read or persist credential material; the generated
`settings/modules.py` resolves the reference through
`os.environ.get("<name>", "")` at runtime.

Computed derived settings may declare presence in their expression with
`when: {<scalar-option>: [<typed-value>, ...]}` (every entry must match) and
`omit_if_blank: [<string-option>, ...]` (any canonical empty string omits the
setting). These guards are only for computed settings, never wiring projections;
the loader refuses unknown options, wrong types, or empty guard declarations.
An omitted derivation contributes no setting and does not remove a direct
baseline setting. A cloud-only deferred scalar alias belongs here, not in a
post-hook: storage declares both `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`
with backend and blank-name presence guards. No guard reads secret material.

**Constraints:**
- ✅ Derivation types are frozen dataclasses and all field types are YAML-safe
  (scalars, lists, dicts), so `module.yml` `derivation:` sections round-trip
  through `yaml.safe_load` without custom codecs
- ✅ `ModuleDerivationSchema` is a **companion** to `ModuleManifest` — it does not
  extend, subclass, or alter `ModuleManifest` or `ConfigOption`
- ✅ Runtime derivation execution runs through the manifest engine for every module; the
  per-module option code is gone, and a module's adapter contributes only what the declarative
  resolver cannot express
- ❌ No new imperative `normalize_*` / `validate_*` contract logic, and no
  hand-written CLI contract files — an imperative-freeze guardrail enforces this

Type reference:
[implementation_contract.md §Manifest Adapter Architecture](./implementation_contract.md#manifest-adapter-architecture).


## Module Wiring Authority {#module-wiring-authority}

**Rule:** A QuickScale module is a **standard Django app** plus **one declarative
wiring block in its own `module.yml`**. The module owns both. Neither
`quickscale_core` nor `quickscale_cli` may hold per-module wiring knowledge.

The **adapter** is the machine-readable form of Django's "add this app to
`INSTALLED_APPS`" README step; it is the only QuickScale-specific concept in module wiring.

**The two layers, kept separate:**

| Layer | What it is | Standard? |
|---|---|---|
| **The Django app** | `apps.py` with an `AppConfig`, concrete models, `0001_initial`, optional `admin.py`/`urls.py`/`views.py` | Ordinary Django. No QuickScale divergence. |
| **The wiring** | `derivation.wiring_projections` in the module's `module.yml`, executed by the module's own `adapter.py` | QuickScale-specific, because Django never automated this step. |

**Constraints:**

- ✅ Every module MUST be a standard Django app: `apps.py` declaring an `AppConfig`
  with explicit `name` and `label`, plus concrete models and a `0001_initial`
  migration for domain modules (see
  [§Module Implementation Requirements](#module-implementation-checklist) for the
  service-style exception)
- ✅ Every module MUST own its adapter at
  `quickscale_modules/<name>/src/quickscale_modules_<name>/adapter.py`, exposing the
  `get_manifest_adapter()` sentinel that `refresh_managed_adapters()` discovers
- ✅ Every module MUST declare the Django apps it contributes **exactly once**, in the
  `derivation.wiring_projections` entry with `wiring_field: apps` in **its own**
  `module.yml`. That block is the sole authority for `INSTALLED_APPS` membership
- ✅ Every module MUST declare the middleware it contributes **exactly once**, in the
  `derivation.wiring_projections` entry with `wiring_field: middleware` in **its own**
  `module.yml`. That block is the sole authority for `MIDDLEWARE` membership; an adapter never
  writes a middleware literal
- ✅ A module that ships models or a migration MUST declare at least one Django app.
  This is enforced by a conformance gate, not by review
- ✅ Adapters MUST route through `build_generic_manifest_spec()` so `apps` is read
  from the manifest. A hand-built `ResolverResult` is permitted only for a
  module needing a custom post-hook, and MUST still source `apps` from the manifest —
  never as a Python literal in the adapter
- ❌ **No per-module wiring blocks in `quickscale_core`.** Core discovers and executes
  adapters; it does not contain them, and does not enumerate its modules
- ❌ **No per-module wiring logic in `quickscale_cli`.** The CLI collects desired
  configuration; it does not decide what a module wires
- ❌ **No compatibility-fallback adapters, and no bundled/installed fallback wiring
  path.** A managed module whose manifest is present but whose adapter is not
  importable raises `ImproperlyConfigured` — see
  [§Bundled Module Inventory and Source-Required Paths](#bundled-module-inventory-and-source-required-paths)
  guard **G4** and the [§Fail-Hard Principle](decisions.md#fail-hard-principle). Bundled manifests
  are inventory metadata, never a second wiring authority
- ❌ **No parsed-but-unread declarative surface.** A key accepted by the manifest
  loader MUST have a live consumer — a wiring projection, a runtime/CLI read path, or a
  repository conformance gate that fails when it is absent or disagrees with the shipped
  files — or MUST be removed from the schema. A `QUICKSCALE_`-named derived setting MUST be
  read by module source or rendered/read by core, CLI, or script source; an option with no
  consumer is removed or refused by name with a "not supported" message. A key that looks
  authoritative and is inert is a false-green. The one declaration-only key is
  `extension_surfaces` (Module Conventions rule 52): it is deliberately not projected into
  wiring, and `make check-module-conventions` is its live consumer, refusing an unknown
  value or a declaration that disagrees with the README and the module's files. The loader's
  top-level key set is closed: a key outside the parsed set is refused at load, so a stray or
  misspelled top-level section fails hard instead of loading silently

**Tie-breaker:** When two places state which apps a module contributes, the module's
own `module.yml` wins and the other copy is deleted, not reconciled.

Type reference:
[implementation_contract.md §Manifest Adapter Architecture](./implementation_contract.md#manifest-adapter-architecture).
Authoring mechanics:
[module-extension.md §Building a Module](./module-extension.md#building-a-module-authoring-checklist).


## Module Implementation Requirements {#module-implementation-checklist}

**Rule:** Every QuickScale module must be complete, embeddable, and usable
immediately after `quickscale apply`. A module that requires the user to write
code before it works is not shippable.

**Constraints:**

- ✅ `src/` layout, with `tests/` outside `src/`, and a `module.yml` at package root
- ✅ Domain modules MUST ship **concrete** models plus a `0001_initial` migration
  — abstract-only modules force user implementation and produce "missing
  QuerySet" errors at runtime
- ✅ `quickscale_modules/*` MUST have a `README.md` (they are distributed standalone)
- ✅ Templates, settings wiring, URLs, and migrations must work immediately after
  embed, with no user customization required
- ✅ `tests/settings.py` uses `django.db.backends.postgresql` only — SQLite in any
  test settings file is a Database Policy violation
- ✅ 90% overall mean + 80% per-file minimum coverage (CI enforced)
- ✅ Module code MUST read configurable values from settings, never hardcode them
- ✅ Settings, identity names, module-to-module use, URLs, templates, APIs, checks, errors,
  package files, required tests, README outline, option schema, tenant models, model basics,
  package root, signals, management commands, package tooling, authorization, email, write effects,
  analytics events, the service surface, constraint names, webhooks, `on_delete`, file names,
  test names, shared settings, module UI paths, throttles, shared-name stems, references by name,
  secrets, type checking, module lists, README content, and dependencies follow
  §[Module Conventions](module_conventions.md#module-conventions)
- ✅ A module's server-rendered templates **extend the project's `base.html`** and
  never emit their own `<html>` document. Child templates fill a module-named
  block (`<module>_content`); the module base owns `{% block content %}`. A module
  stylesheet carries **content styling only** — the page shell belongs to
  `base.html`. See [frontend.md § Styling ownership](./frontend.md#styling-ownership).
- ✅ Module templates use **only the blocks `base.html` already defines**
  (`title`, `extra_css`, `content`, `extra_js`). `templates/base.html` is
  user-owned category U3 (see
  [generated_file_ownership.md](./generated_file_ownership.md)) and is never
  rewritten by `quickscale update`, so a module template that depends on a *new*
  block renders empty in every already-generated project — Django ignores a child
  block the parent does not define.
- ✅ **Business logic lives in services** (decided 2026-11-07). Every write, transaction,
  permission-dependent decision, and side effect (email, analytics, vendor call) lives in the
  module's `services.py` or in private `_`-prefixed modules it delegates to. Template views,
  htmx views, API views, serializers, and forms only validate input, call a service, and render
  or serialize the result, so the pages and the API cannot drift apart.
- ❌ `objects.create`, `.save()`, `.delete()`, `.update()` on a queryset, or
  `transaction.atomic()` in a module's views, API views, serializers, or forms; a serializer or
  form `create()`/`update()`/`save()` that does more than call a service.
- ❌ Do not hand-edit `AVAILABLE_MODULES` — CLI module discovery is
  discovery-derived (`get_discovered_module_names()`); a module only needs to be
  discoverable

**Service-style exception (integration-only modules):** a module whose approved
contract is settings plus helper/service APIs only MAY omit `models.py`,
`views.py`, `urls.py`, `admin.py`, and migrations. The exception MUST be recorded
explicitly in this file or in the active roadmap milestone **before**
implementation starts — it is prior approval, not a post-hoc justification.
Service-style modules still require package metadata, documented public APIs,
lifecycle wiring where needed, and tests for the shipped contract.

**Authoring guide** — package layout, the `pyproject.toml` and `mypy.ini`
templates, registration steps, and the per-component checklist are in
[module-extension.md § Building a Module](./module-extension.md#building-a-module-authoring-checklist).


<a id="bundled-module-inventory-and-source-required-paths"></a>
## Bundled Module Inventory and Source-Required Paths

**Rule:** Distinguish authoritative bundled manifest inventory
from real module source. The installed-wheel context uses synchronized bundled manifests
for inventory and discovery; source-required paths remain fail-hard.

The ``quickscale_core`` package ships a synchronized manifest snapshot at
``quickscale_core/data/manifests/*/module.yml`` for every shipped module. Bundled
manifests are inventory metadata, **not** module source trees.

**Resolution precedence** (``get_discovered_module_names``):
1. **Source inventory** — ``quickscale_modules/*/module.yml`` via ``discover_shipped_module_names()``
2. **Bundled inventory** — ``quickscale_core/data/manifests/*/module.yml`` via ``discover_bundled_module_names()``
3. **Fail-hard** — ``ImproperlyConfigured`` if neither source nor bundled inventory is available

**Observable provenance:** The :class:`ModuleResolutionSource` enum in
``module_discovery.py`` exposes which source is currently active (``OVERRIDE``,
``MONOREPO``, ``BUNDLED``). Callers can query ``get_resolution_source()`` to adapt
behaviour or diagnostics to the current context.

**G1–G4 Guardrails:**

| Guard | Mechanism | Scope | Fail behaviour |
|-------|-----------|-------|----------------|
| **G1 — Source inventory** | ``discover_shipped_module_names()`` scans ``*/module.yml`` at the configured base path | Monorepo dev / runtime override | Returns empty list (no manifests found) |
| **G2 — Bundled inventory** | ``discover_bundled_module_names()`` reads ``importlib.resources:quickscale_core/data/manifests/`` | Installed wheel / editable install | ``ImproperlyConfigured`` if manifests dir absent or empty |
| **G3 — Source-required path** | ``get_modules_base_path()`` resolves the monorepo path or override | Any operation needing real module source trees | ``ImproperlyConfigured`` — no fallback to bundled (bundled manifests are not source trees) |
| **G4 — Managed adapter import** | ``refresh_managed_adapters()`` imports ``quickscale_modules_{name}.adapter`` | Wiring-spec assembly for the current managed modules (analytics, auth, backups, billing, blog, CRM, forms, listings, notifications, orgs, social, and storage) | ``ImproperlyConfigured`` if adapter package not importable |

**Source-required operations (G3):** ``get_modules_base_path()``,
``discover_shipped_module_paths()``, ``load_module_manifest()``, and
``refresh_managed_adapters()`` all require a resolvable modules base path. They fail hard
(``ImproperlyConfigured``) in the ``BUNDLED`` provenance state. Only
``discover_bundled_module_names()``, ``get_discovered_module_names()``,
``get_resolution_source()``, and ``resolve_required_modules()`` (with the bundled
fallback) work from bundled data alone. ``resolve_required_modules()`` applies a
fail-hard boundary in the bundled fallback path: missing selected or required module
manifests raise ``ImproperlyConfigured`` rather than being silently skipped. This preserves
the fail-hard intent where it is genuinely load-bearing — generation needs real module
source — while allowing the shipped module universe to be read from the bundled snapshot.

❌ **No import-time filesystem discovery.** Module discovery must be lazy —
resolved on first use (config validation, CLI argument parsing), never at module
import. An eager `AVAILABLE_MODULES = set(get_discovered_module_names())` or a
static `click.Choice` evaluated at load time makes the installed wheel crash on
import in the ``BUNDLED`` context.

**Cross-reference:** This decision is a specific expression of the
`Fail-Hard Principle <#fail-hard-principle>`_: source-required operations fail immediately
with a descriptive ``ImproperlyConfigured`` rather than silently falling back to
incomplete data. The bundled inventory path is not a fail-hard exception — it is a
distinct data source that carries synchronized manifest metadata, not module source trees.
The ``ImproperlyConfigured`` identity rules in
`§ImproperlyConfigured Exception Identity <#improperlyconfigured-exception-identity>`_
apply: contracts-layer catchers import the contracts-layer exception; Django-runtime
catchers import Django's.


## Module Presence States {#module-presence-states}

**Architectural Decision:** Module discovery
reports **what it observed**, and each consumer applies its own policy. Presence is a
three-state fact, not a count.

**The three states.** A directory under the active modules base path is exactly one of:

| State | Physical shape | Meaning |
|---|---|---|
| **ABSENT** | no directory | Legitimate subset — a generated project selected fewer modules |
| **ACTIVE** | directory + valid ``module.yml`` | A shipped module available for wiring |
| **INCOMPLETE** | directory present, **no** ``module.yml`` | Ambiguous on its face: placeholder scaffolding, or a corrupt/partial install |

**Why:** collapsing ABSENT and INCOMPLETE forced consumers to reconstruct state by counting against `AUTHORITATIVE_MODULE_COUNT` and hardcoding placeholder names.

**The rule.**

1. Discovery **must** report INCOMPLETE distinctly. It may not silently exclude a
   manifest-less directory, except the runtime ``__pycache__`` bytecode cache directory, which
   is not a module directory and is ignored.
2. Consumers own their policy over the three states, and the policies differ legitimately:
   - **Adapter loading** (``refresh_managed_adapters``) — ABSENT is fine (subset projects are
     the normal case); INCOMPLETE is **fail-hard**.
   - **Release inventory** (``authoritative_module_names``) — the shipped count is authoritative;
     a project subset is not a release inventory and must not be answered with one.
3. The subset-validity rule has **one** implementation. No consumer may hand-copy it or its
   diagnostic text.
4. A placeholder was an INCOMPLETE directory that is **declared** as such, not a name matched
   against a literal set.  The catalog no longer declares any: every directory under
   ``quickscale_modules/`` carries a ``module.yml``, and an incomplete directory fails closed
   (Module Conventions rule 18).
5. No consumer may classify module presence by string-matching an exception message.

**Cross-reference.** This is a direct application of the
`Fail-Hard Principle <#fail-hard-principle>`_. The prior shape carried three silent
fallbacks in one path: discovery silently excluding manifest-less directories, the CLI
silently skipping on a ``"Manifest file not found"`` substring, and
``authoritative_module_names`` silently substituting the bundled inventory under an override.
Reporting the observed state removes all three. It refines, and does not replace,
[§Bundled Module Inventory and Source-Required Paths](#bundled-module-inventory-and-source-required-paths):
the OVERRIDE / MONOREPO / BUNDLED precedence answers *where inventory came from*; these states
answer *what was found there*.
