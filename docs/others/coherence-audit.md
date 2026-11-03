# Coherence Audit — Cross-Module Conformance

Audited: `9b337c332e0548509925ff3e37705691e1f09068` (v90) · 2026-11-03 · working tree dirty
(the audit-generated deliverables only: this file, `docs/others/arch-audit.md` sha256
`66898f4ff579ec5f2b68fc8f10c13382386a42c7c04154a769bbbcc8d1886d04`, and
`docs/others/tech-audit.md` sha256
`59ec995d81465e8319a8aba8d2dba65539d09d6070c2d2f20eeb26d4a71a7a6b`; all excluded from the source
basis) · visibility public · prompt: deep-coherence-audit v3 · passes: 3 · stopping reason: the
delta and counterevidence pass added one documentation-governance rule violation and three guard
gaps; no sibling-module divergence survived §0; theme execution, live deployment, and test/gate
execution remain unassessed.

Source snapshot: HEAD `9b337c33` (v90) with the source tree clean; the only working-tree changes are
audit-generated deliverables, excluded from the source basis. No staged or untracked source.
Generated artifacts (`.coverage`, `coverage.json`, `htmlcov/`, caches, per-module `.venv/`) are
excluded. The prior report at `1edc5293` was read for reconciliation; its header SHA is stale
relative to its own content because its 2026-11-02 resolutions were committed in `bbdd7b67` and
`d07a9718`, and its last content revision is `96421545`. The source delta `1edc5293..HEAD` is 28
commits (17 non-merge); the post-content delta `d07a9718..HEAD` is 11 commits (8 non-merge) and
`96421545..HEAD` is 8 commits. Cite items by slug, proposals as “coherence proposal N”, and
enforcement gaps as “coherence gap N”.

## 1. Orientation and coverage

QuickScale is a Python 3.14 / Django 6.0 project generator and first-party-module platform. The
comparable module population is **12 modules** under `quickscale_modules/`, which share one declared
extension, wiring, model, command, test, packaging, and documentation contract. Host code that names
or renders them — `quickscale_core`, `quickscale_cli`, `scripts/`, generator templates, and the theme
— is outside the module population but is in scope where it carries a member contract. Deployment
realities: generated Django projects on PostgreSQL 18 with FORCE RLS under a
`NOSUPERUSER`/`NOBYPASSRLS` runtime role; the maintainer monorepo and its gates; module standalone
test runs; and `showcase_react`. The delta adds two smaller populations worth a separate contract:
the **generated-project contract steps** in `project_contract.yml` and the **CLI command prompt/exit
surface** created by SA335. It also adds a tracked planning document, so the **documentation
navigation population** is in scope for the first time.

**Populations and discovery.**

| Population | Size | Members / discovery |
|---|---|---|
| `modules` | 12/12 inspected | analytics, auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social, storage; `quickscale_modules/*/module.yml` |
| `manifests` | 12/12 | same directories; bundled copies under `quickscale_core/src/quickscale_core/data/manifests/` diffed byte-for-byte |
| `adapters` | 12/12 | `src/quickscale_modules_<name>/adapter.py` |
| `service-surfaces` | 12/12 | `services.py` `__all__`, `is_enabled`, signatures |
| `service-exceptions` | 10/10 with an error surface | `exceptions.py`; analytics and forms carry none; backups re-exports the core `BackupError` |
| `module-readmes` | 12/12 | `quickscale_modules/*/README.md` |
| `commands` | 16/16 public + 2 private support | `*/management/commands/quickscale_*.py`; backups 9, billing 1, forms 2, orgs 4 |
| `tenant-models` | 22 declared, 20 registered admins | six tenant modules; `orgs/tests/_tenant_table_registry.py` |
| `tenant-admin-classes` | 20/20 | tenant-model admins; `*/admin.py` |
| `tenant-isolation-suites` | 6/6 | billing, blog, crm, forms, listings, social `tests/test_isolation.py` + `tests/test_rls_boundary.py` |
| `test-settings` | 12/12 | `tests/settings.py`; `BASE_TEST_SETTINGS_KEYS` |
| `contract-vintages` | 4/4 | backups, billing, orgs, social manifests |
| `readonly-admin-classes` | 8/8 | billing 5 + notifications 3 classes using `quickscale_core.runtime.ReadOnlyAdminMixin` |
| `inbound-webhooks` | 2/2 | billing `StripeWebhookView` and notifications `NotificationWebhookView` |
| `settings-snapshots` | 5/5 | analytics, backups, billing, notifications, social private `_settings.py` |
| `generator-templates` | 5/5 | core templates that emit project files; `project_blocks`, `frontend_resources`, `ci_env` rendered |
| `frontend-theme` | 1/1 | seam producer and module-surface tables read; TSX not executed |
| `scripts-gates` | 25/25 registered | `scripts/gate_registry.json`; metadata and projections read, not run |
| `project-contract-steps` | 72/72 | `quickscale_core/src/quickscale_core/data/project_contract.yml`; class, minimum, adoption steps, content check |
| `cli-commands` | 5/5 | `plan`, `apply`, `update`, `remove` (automated prompt surface) plus `deploy railway` (operator surface); source-read |
| `docs-content` | 40/40 | tracked Markdown under `docs/` excluding `docs/index.md`, `docs/adaptive.rules.md`, and `docs/releases/*` (covered by the index's `releases/` directory link) |

**Contexts and compatibility promises.** Supported runtime is Python 3.14 / Django 6.0.8 /
PostgreSQL 18. Modules promise coordinated 0.90.0 versions (`VERSION`, all 12 `module.yml`, all 12
package `__version__`, all 12 `pyproject.toml`, all three package `pyproject.toml`s). Module
migration history is frozen from 0.89.0; applied migration files are append-only. Generated projects
are user-owned after generation with a managed-file subset; the theme is user-owned. The contract
declaration now carries a per-step ownership class (`managed`, `region`, `manual`,
`informational`), a `step_classes_since` boundary, and an optional `content_check` for manual steps.
No rolling-deploy, downgrade, or permanent-backcompat promise is made beyond the declared contract
vintages and `project_contract.yml` steps. The CLI's automated surface promises one
`--yes`/`--non-interactive` flag and a 0/1/2 exit-code contract for `plan`, `apply`, `update`, and
`remove`; `deploy railway` remains operator-prompted.

**Shared namespaces swept.** Settings and environment names (`QUICKSCALE_<MODULE>_*`, vendor
defaults, `*_ENV_VAR`, `RUNTIME_*`, `QS_*`); app labels (`quickscale_<module>`); URL namespaces and
mount prefixes; template/static folders; email-template keys (`quickscale_<module>.<purpose>`);
cache/session keys; analytics events; removal-obligation names; DRF throttle scopes;
constraint/index names; reverse accessors; management command names; host route `home`; webhook event
ids; generated-template module branches; `project_blocks` marker regions; `ci_env` environments;
`frontend_resources` path/type names; contract-step ids and class names; managed-region state keys
(`path::title`); docs index links.

**Declared rules and enforcement.** `docs/technical/module_conventions.md` rules 1–50 (parsed by
`scripts/module_conventions/registry.py`; covered/open/delegated partition);
`module_architecture.md` §Module Wiring Authority; `module-extension.md` §Standard Documentation
Contract; `organizations.md` §Admin Panel Contract; `decisions.md` §Fail-Hard Principle,
§Multi-tenant SaaS Architecture, §Notifications Contract, §Backup Artifact Format, §Generated
Production Deployment Contract, §Disaster Recovery Engine Boundary Contract; `validation_policy.md`
§Testing Standards; `migration_upgrade_path.md` §Count to watch; `START_HERE.md` navigation
statement; `project_contract.yml`'s class/content-check contract. Checks were **inspected, not run
in the audit pass**: an inspected test is not a passed test. “Source-confirmed” below means the
cited source and its guard were re-read; no test, harness, build, or gate was executed by the audit.

**Reference members.** Blog and listings for public-read context; billing and notifications for
webhooks and vendor settings; CRM and forms for tenant isolation; backups and orgs for commands.
For the shared-admin item, notifications’ `NotificationSettingsAdmin` is the correct
`_extra_readonly_fields` reference and billing’s read-only admins are the no-computed-field
reference. For the CLI contract, `interaction.py` and the four automated commands are the reference;
`deploy` is the documented operator exception. Completeness or recency is not law.

**Delta and prior state.** `1edc5293..HEAD` contains 28 commits (17 non-merge): SA333 theme-advisory
refresh, SA334 post-cutover slices (request-only shell routes, read-only admin union, untracked
notification webhooks, generated error-mail fallbacks), SA335 non-interactive CLI, SA336 a/b contract
step classes and mechanical/region adoption, SA337 a/b hosted and publish automation-gate bindings,
SA277(b) source-window move, the new `docs/planning/naming-conventions.md`, and roadmap/docs commits.
Module source changes after `1edc5293` are notifications (`_webhooks.py`, `services.py`, `views.py`,
README, tests), orgs' admin default-org path (`admin.py` and tests), and social's admin docstring;
no other module source changed. Core changes are `runtime/admin.py`, `runtime/urls.py`,
`project_blocks.py`, `project_state_hashes.py`, state/manifest schema and loader, and the production
settings template; CLI changes are the interaction helper and the apply/plan/update/remove/contract/
status paths. No module model, tenant constraint, command flag, or public service name changed. The
prior report's 12-item index, its 25-ID 2026-10-13 reconciliation, and the 15 additional IDs
recovered from the 2026-10-16 census are reconciled in §12. The 2026-10-16 census claims 41 IDs; 40
are recoverable from the retained history and one is not itemized there.

**Aspect activation and coverage.**

| Population | Aspect | Activation | Coverage |
|---|---|---|---|
| modules | A identity/namespaces | active | complete |
| modules | B configuration/options/defaults | active | complete |
| modules | C dependencies/layering | active | complete |
| modules | D service/public surface | active | complete |
| modules | E authorization/trust | active | complete for declared paths |
| modules | F side effects/transactions | active | partial: senders and on-commit paths read |
| modules | G data model basics | active | complete for models/constraints/admin |
| modules | H API/protocol shape | active | complete for routed JSON and webhooks |
| modules | I outbound integrations | active | partial: client construction read; live behavior unknown |
| modules | J commands/jobs | active | complete |
| modules | K observability | active | partial: logger/event names sampled |
| modules | L files/packaging/generation | active | complete for module layout; generator partial |
| modules | M tests/conformance evidence | active | complete for file inventory; partial for test bodies |
| modules | N tooling/check parity | active | partial: harness scopes read, not run |
| modules | O documentation/governance | active | complete for READMEs/rule docs |
| modules | P frontend/client | active | partial: seam and surface tables; TSX not executed |
| modules | Q locale/presentation | inert | English-only policy; no module gettext |
| modules | R compatibility/rollout | active | partial: contract vintages and project steps read; migration freeze checked |
| modules | S asynchronous/delivery | active | partial: webhook and on-commit paths read |
| modules | T runtime lifetime/capacity | active | partial: no shared pool policy found |
| modules | U build/release/artifact trust | active | partial: versions/pyprojects read; build not run |
| modules | V data lifecycle/sensitive copies | active | partial: declarations/obligations read; restore not exercised |
| readonly-admin-classes | E admin read-only contract | active | complete |
| readonly-admin-classes | M admin test coverage | active | complete: change-view conformance tests present |
| inbound-webhooks | H signature/replay/response | active | complete for source paths |
| inbound-webhooks | S delivery/retry semantics | active | complete for source paths; live provider policy unknown |
| tenant-admin-classes | E operator authority | active | complete |
| settings-snapshots | B snapshot shape | active | complete |
| generator-templates | L/O generated output | active | partial: templates and manifest declarations read; output not regenerated |
| frontend-theme | P | active | partial: seam and hook consumers read; TSX not executed |
| project-contract-steps | R compatibility/rollout | active | partial: declaration, loader, and gate read; no migration exercise |
| project-contract-steps | L generated-file ownership | active | complete for class/destination mapping |
| project-contract-steps | N tooling/check parity | active | partial: gate source read, not run |
| cli-commands | J commands/jobs | active | complete for source; no invocation |
| cli-commands | N tooling/check parity | active | partial: AST guard and tests read, not run |
| docs-content | O documentation governance | active | complete for index reachability |

**Excluded / unknown.** The theme TSX was not read line by line; no live generated project was
inspected; no repository test, generator, build, linter, migration, or service was run. Deployment
configuration (production `WEB_CONCURRENCY`, actual env values, whether a live project uses any
module, whether the Resend account subscribes to account-wide or non-email events) is unknown.
Companion-audit contents are excluded from the source basis; their leads are dispositioned in §9.
The new `docs/planning/naming-conventions.md` is a draft and explicitly states that nothing in it is
decided; it is evidence of a naming census and open questions, not a declared rule.

## 2. Machine-readable index

```yaml
schema: coherence-audit/v2
prompt: deep-coherence-audit/v3
audited: "9b337c332e0548509925ff3e37705691e1f09068"
snapshot_basis: "HEAD 9b337c33 (v90) + dirty audit deliverables docs/others/coherence-audit.md, docs/others/arch-audit.md (66898f4f…), docs/others/tech-audit.md (59ec995d…), all excluded; no staged/untracked source; generated artifacts excluded"
visibility: public
populations:
  - {id: modules, size: 12, inspected: 12, unknown: 0, discovery: "quickscale_modules/*/module.yml"}
  - {id: manifests, size: 12, inspected: 12, unknown: 0, discovery: "module.yml + bundled data/manifests"}
  - {id: adapters, size: 12, inspected: 12, unknown: 0, discovery: "src/quickscale_modules_*/adapter.py"}
  - {id: service-surfaces, size: 12, inspected: 12, unknown: 0, discovery: "services.py __all__"}
  - {id: service-exceptions, size: 10, inspected: 10, unknown: 0, discovery: "exceptions.py with an error surface"}
  - {id: module-readmes, size: 12, inspected: 12, unknown: 0, discovery: "quickscale_modules/*/README.md"}
  - {id: commands, size: 16, inspected: 16, unknown: 0, discovery: "*/management/commands/quickscale_*.py"}
  - {id: tenant-models, size: 22, inspected: 22, unknown: 0, discovery: "enrolled tenant models; 20 registered admins"}
  - {id: tenant-admin-classes, size: 20, inspected: 20, unknown: 0, discovery: "tenant-model admins"}
  - {id: tenant-isolation-suites, size: 6, inspected: 6, unknown: 0, discovery: "tests/test_isolation.py + tests/test_rls_boundary.py"}
  - {id: test-settings, size: 12, inspected: 12, unknown: 0, discovery: "tests/settings.py"}
  - {id: contract-vintages, size: 4, inspected: 4, unknown: 0, discovery: "backups, billing, orgs, social module.yml"}
  - {id: readonly-admin-classes, size: 8, inspected: 8, unknown: 0, discovery: "ReadOnlyAdminMixin subscribers"}
  - {id: inbound-webhooks, size: 2, inspected: 2, unknown: 0, discovery: "signature-verified webhook views"}
  - {id: settings-snapshots, size: 5, inspected: 5, unknown: 0, discovery: "private _settings.py snapshots"}
  - {id: generator-templates, size: 5, inspected: 5, unknown: 0, discovery: "admin, CI, Makefile, compose, generated base settings"}
  - {id: frontend-theme, size: 1, inspected: 1, unknown: 1, discovery: "seam producer + module-surface tables; TSX not executed"}
  - {id: scripts-gates, size: 25, inspected: 25, unknown: 0, discovery: "scripts/gate_registry.json"}
  - {id: project-contract-steps, size: 72, inspected: 72, unknown: 0, discovery: "data/project_contract.yml steps"}
  - {id: cli-commands, size: 5, inspected: 5, unknown: 0, discovery: "plan/apply/update/remove + deploy railway"}
  - {id: docs-content, size: 40, inspected: 40, unknown: 0, discovery: "docs/**/*.md excluding index, adaptive.rules, releases/*"}
coverage:
  - {population: modules, aspect: A, activation: active, coverage: complete}
  - {population: modules, aspect: B, activation: active, coverage: complete}
  - {population: modules, aspect: C, activation: active, coverage: complete}
  - {population: modules, aspect: D, activation: active, coverage: complete}
  - {population: modules, aspect: E, activation: active, coverage: complete}
  - {population: modules, aspect: F, activation: active, coverage: partial}
  - {population: modules, aspect: G, activation: active, coverage: complete}
  - {population: modules, aspect: H, activation: active, coverage: complete}
  - {population: modules, aspect: I, activation: active, coverage: partial}
  - {population: modules, aspect: J, activation: active, coverage: complete}
  - {population: modules, aspect: K, activation: active, coverage: partial}
  - {population: modules, aspect: L, activation: active, coverage: complete}
  - {population: modules, aspect: M, activation: active, coverage: complete}
  - {population: modules, aspect: N, activation: active, coverage: partial}
  - {population: modules, aspect: O, activation: active, coverage: complete}
  - {population: frontend-theme, aspect: P, activation: active, coverage: partial}
  - {population: modules, aspect: Q, activation: inert, reason: "English-only module source; no locale surface"}
  - {population: modules, aspect: R, activation: active, coverage: partial}
  - {population: modules, aspect: S, activation: active, coverage: partial}
  - {population: modules, aspect: T, activation: active, coverage: partial}
  - {population: modules, aspect: U, activation: active, coverage: partial}
  - {population: modules, aspect: V, activation: active, coverage: partial}
  - {population: readonly-admin-classes, aspect: E, activation: active, coverage: complete}
  - {population: readonly-admin-classes, aspect: M, activation: active, coverage: complete}
  - {population: inbound-webhooks, aspect: H, activation: active, coverage: complete}
  - {population: inbound-webhooks, aspect: S, activation: active, coverage: complete}
  - {population: tenant-admin-classes, aspect: E, activation: active, coverage: complete}
  - {population: settings-snapshots, aspect: B, activation: active, coverage: complete}
  - {population: generator-templates, aspect: L, activation: active, coverage: partial}
  - {population: project-contract-steps, aspect: R, activation: active, coverage: partial}
  - {population: project-contract-steps, aspect: L, activation: active, coverage: complete}
  - {population: project-contract-steps, aspect: N, activation: active, coverage: partial}
  - {population: cli-commands, aspect: J, activation: active, coverage: complete}
  - {population: cli-commands, aspect: N, activation: active, coverage: partial}
  - {population: docs-content, aspect: O, activation: active, coverage: complete}
  - {population: scripts-gates, aspect: N, activation: active, coverage: partial}
  - {population: scripts-gates, aspect: U, activation: active, coverage: partial}
items:
  - id: planning-naming-doc-unindexed
    kind: rule-violation
    status: open
    verification: source-confirmed
    aspect: O
    cost: [tax]
    population: docs-content
    members_affected: [docs-planning-naming-conventions]
    rule_ref: "START_HERE.md:28 (every document is listed in docs/index.md)"
    check: {kind: structural, state: proposed, model: contract-based}
    handoff: []
    first_seen: "2026-11-03"
    last_verified: "2026-11-03"
  - id: generated-module-branches
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: L
    cost: [tax, ambiguity]
    population: generator-templates
    members_affected: [core-admin-templates, core-ci-makefile, core-compose, notifications]
    rule_ref: "module_conventions rule 37; module_architecture §Module Wiring Authority"
    check: {kind: structural, state: enforced, model: contract-based}
    handoff: [arch]
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: notifications-anymail-wiring-split
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: B
    cost: [tax]
    population: modules
    members_affected: [notifications]
    rule_ref: "module_conventions rule 30; module_architecture §Module Wiring Authority"
    check: {kind: structural, state: enforced, model: contract-based}
    handoff: [arch]
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: billing-feature-gate
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: H
    cost: [ambiguity]
    population: modules
    members_affected: [billing]
    rule_ref: "module_conventions rule 9; prior unauthenticated-status-code"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: [tech]
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: billing-admin-org-filter
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: E
    cost: [tax]
    population: tenant-admin-classes
    members_affected: [billing]
    rule_ref: "organizations.md §Admin Panel Contract"
    check: {kind: structural, state: enforced, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: forms-tenant-isolation-evidence
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: M
    cost: [tax]
    population: tenant-isolation-suites
    members_affected: [forms]
    rule_ref: "module_conventions rule 11; decisions.md §Multi-tenant SaaS Architecture"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: tenant-suite-default-role
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: M
    cost: [tax]
    population: test-settings
    members_affected: [forms, listings, social]
    rule_ref: "validation_policy.md §Testing Standards; decisions.md §Unit/Integration Gate Split"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: crm-null-org-legacy
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: G
    cost: [tax, ambiguity]
    population: tenant-models
    members_affected: [crm, orgs]
    rule_ref: "module_conventions rule 13; post-0006 CRM contract"
    check: {kind: review, state: review-only, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: public-read-marker-mixins
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: E
    cost: [ambiguity]
    population: modules
    members_affected: [billing, forms]
    rule_ref: "module_conventions rule 19"
    check: {kind: structural, state: enforced, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: listings-publish-org-fallback
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: D
    cost: [ambiguity]
    population: modules
    members_affected: [listings]
    rule_ref: "decisions.md §Multi-org membership; §Fail-Hard Principle"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: [tech]
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: stale-isolation-narratives
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: O
    cost: [tax]
    population: tenant-isolation-suites
    members_affected: [crm, social]
    rule_ref: "module_conventions rules 11 and 29; test evidence accuracy"
    check: {kind: review, state: review-only, model: contract-based}
    handoff: []
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: orgs-invitation-notification-failure
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: F
    cost: [defect, ambiguity]
    population: modules
    members_affected: [orgs]
    rule_ref: "module_conventions rules 20, 21, 43; decisions.md §Notifications Contract"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: [tech]
    first_seen: "2026-10-24"
    last_verified: "2026-11-03"
  - id: core-cli-module-knowledge
    kind: drift
    status: accepted
    verification: source-confirmed
    aspect: C
    cost: [tax]
    population: modules
    members_affected: null
    rule_ref: "accepted 2026-10-13; arch watchlist core-holds-module-vocabulary"
    check: {kind: structural, state: observed-in-source, model: open-world}
    handoff: [arch]
    first_seen: "2026-10-08"
    last_verified: "2026-11-03"
  - id: readonly-admin-computed-fields
    kind: rule-violation
    status: resolved
    verification: source-confirmed
    aspect: E
    cost: [defect, tax]
    population: readonly-admin-classes
    members_affected: [notification-message-admin]
    rule_ref: "module_conventions rule 13 (admin registration); runtime/admin.py:47-66"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: [tech]
    first_seen: "2026-11-02"
    last_verified: "2026-11-03"
  - id: webhook-unmatched-event-policy
    kind: drift
    status: resolved
    verification: source-confirmed
    aspect: H
    cost: [defect, ambiguity]
    population: inbound-webhooks
    members_affected: [notifications-resend-webhook]
    rule_ref: "module_conventions rule 26 (ignored-event clause)"
    check: {kind: conformance, state: enforced, model: contract-based}
    handoff: [tech]
    first_seen: "2026-11-02"
    last_verified: "2026-11-03"
prior_census:
  - {id: cli-module-name-branches, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: startup-presence-guard-copies, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: throttle-rate-merge-copies, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: readme-flag-coverage, status: resolved, verification: source-confirmed, last_verified: "2026-11-02"}
  - {id: api-renderer-parser-pinning, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: theme-retired-error-shapes, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: superuser-escape-spelling, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: adapter-restates-manifest-validation, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: command-off-refusal-and-atomic, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: theme-request-paths, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: test-ticket-ids-in-identifiers, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: test-harness-parity, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: pyproject-residue, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: manifest-option-residue, status: resolved, verification: source-confirmed, last_verified: "2026-11-03"}
  - {id: structured-log-fields, status: resolved, verification: unknown, last_verified: "2026-10-16"}
gaps:
  - {id: 21, rule: 17, state: closed, last_verified: "2026-10-25"}
  - {id: 22, rule: 37, state: closed, last_verified: "2026-10-26"}
  - {id: 23, rule: 19, state: closed, last_verified: "2026-10-29"}
  - {id: 25, rule: 9, state: closed, last_verified: "2026-10-26"}
  - {id: 26, rule: 30, state: closed, last_verified: "2026-10-26"}
  - {id: 28, rule: 11, state: closed, last_verified: "2026-10-29"}
  - {id: 29, rule: 23, state: closed, last_verified: "2026-10-29"}
  - {id: 30, rule: readonly-admin-computed-fields, state: closed, evidence: source-confirmed, last_verified: "2026-11-02"}
  - {id: 31, rule: webhook-unmatched-event-policy, state: closed, evidence: source-confirmed, last_verified: "2026-11-02"}
  - {id: 32, rule: cli-prompt-guard-hand-list, state: open, evidence: observed-in-source, last_verified: "2026-11-03"}
  - {id: 33, rule: contract-content-check-unread, state: open, evidence: observed-in-source, last_verified: "2026-11-03"}
  - {id: 34, rule: docs-index-coverage, state: open, evidence: observed-in-source, last_verified: "2026-11-03"}
```

`prior_census` is an additive v2 list for the 15 recovered 2026-10-16 IDs; it is separate from the
15 current `items`, and its `verification: unknown` entries are excluded from the current confirmed
counts.

## 3. Summary table

Current confirmed open items: **1** (`planning-naming-doc-unindexed`). Prior accepted: **1**
(`core-cli-module-knowledge`). Prior items source-confirmed resolved: **13**. Additional
2026-10-16 census IDs: **15** (13 source-confirmed; 2 retain last-known `resolved` with
`verification: unknown`). Pending candidates/leads: **11** (listed in §5.4); none is counted as an
item. Open enforcement gaps: **3** (32–34); prior gaps 21, 22, 23, 25, 26, 28, 29, 30, and 31 remain
closed. Cost-class totals for the open item: `tax` 1; unique confirmed open-item total: **1**.

| ID | Kind | Aspect / population | Cost | Affected / applicable | Status | Verification / confidence |
|---|---|---|---|---|---|---|
| `planning-naming-doc-unindexed` | rule-violation | O / `docs-content` | tax | 1 / 40 docs | open | source-confirmed · high |
| `webhook-unmatched-event-policy` | drift | H / `inbound-webhooks` | defect, ambiguity | notifications / 2 | resolved | source-confirmed · high |
| `readonly-admin-computed-fields` | rule-violation | E / `readonly-admin-classes` | defect, tax | notifications / 8 | resolved | source-confirmed · high |
| `generated-module-branches` | rule-violation | L / `generator-templates` | tax, ambiguity | 4 template groups / all generated projects | resolved | source-confirmed · high |
| `notifications-anymail-wiring-split` | rule-violation | B / `modules` | tax | 1/12 modules | resolved | source-confirmed · high |
| `billing-feature-gate` | rule-violation | H / `modules` | ambiguity | 1/12 modules | resolved | source-confirmed · medium-high |
| `billing-admin-org-filter` | drift | E / `tenant-admin-classes` | tax | 4/20 admin classes | resolved | source-confirmed · high |
| `forms-tenant-isolation-evidence` | drift | M / `tenant-isolation-suites` | tax | 1/6 suites | resolved | source-confirmed · high |
| `tenant-suite-default-role` | drift | M / `test-settings` | tax | 3/12 suites | resolved | source-confirmed · medium-high |
| `crm-null-org-legacy` | rule-violation | G / `tenant-models` | tax, ambiguity | CRM + orgs shared admin | resolved | source-confirmed · high |
| `public-read-marker-mixins` | rule-violation | E / `modules` | ambiguity | 2/4 public-read mixins | resolved | source-confirmed · high |
| `listings-publish-org-fallback` | drift | D / `modules` | ambiguity | 1/2 publish services | resolved | source-confirmed · high |
| `stale-isolation-narratives` | drift | O / `tenant-isolation-suites` | tax | 2/6 suites | resolved | source-confirmed · high |
| `orgs-invitation-notification-failure` | drift | F / `modules` | defect, ambiguity | 1/2 senders | resolved | source-confirmed · high |
| `core-cli-module-knowledge` | drift | C / `modules` | tax | 6/12 modules | accepted | source-confirmed · high |

**Leading item.** `planning-naming-doc-unindexed` is first because it is the only confirmed open
divergence in the current snapshot; it is a one-link fix, but it is the one place where the new
delta added a tracked document that the documented navigation cannot reach.

**Count boundary.** The 25-ID 2026-10-13 table in §12 is historical: its statuses are last-known and
are not counted among the 13 source-confirmed current items. One of the 2026-10-16 census's nominal
41 IDs is not itemized in the retained index and remains unverified; the 40 recovered IDs are
reconciled in §12.

## 4. Aspect sections

### A/B — Identity, configuration, defaults, manifests

**Table A/B.1 — default and option consumption (12 manifests).**

| Variant | Count / members | Effective value | Evidence | State |
|---|---|---|---|---|
| Manifest default is the only default | 12/12 modules | defaults live in `module.yml`; runtime reads settings directly; rule 3 rejects a repeated code default | `*/module.yml`; `*/_settings.py`; harness rule 3 | present |
| Immutable option read by adapter | auth (`authentication_method`) | adapter branches on it and builds login/signup composites | `auth/adapter.py:29-42` | present |
| Option validation vocabulary | 12/12 | `choices`, `min`/`max`, `pattern`, `not_empty`, cross-option keys | `*/module.yml`; `module_conventions.md:318-391` | present |
| `required_modules` / `dependencies` present | 12/12 | both keys present; Django excluded as baseline; `quickscale-core` present | `*/module.yml`; harness rule 39 | present |
| Bundled manifests equal source manifests | 12/12 | byte-identical | `cmp` over `data/manifests/*/module.yml` | present |
| Version 0.90.0 across `VERSION`, manifests, package `__version__`, pyproject | 12/12 + 3 packages | equal | `VERSION`; all `module.yml`; all `pyproject.toml`; all `__init__.py` | present |
| `project_blocks` / `ci_env` / `frontend_resources` declared only where used | 6 `project_blocks`, 3 `ci_env`, 5 `frontend_resources` | vendor/CI/React surfaces declare their own contract | `*/module.yml`; `generator/project_blocks.py`; `manifest/loader_frontend.py` | present |
| `QUICKSCALE_*` vs `QS_*` prefix boundary | census draft, not a rule | `QUICKSCALE_*` is the product surface and `QS_*` repo tooling in current usage; no document states it | `docs/planning/naming-conventions.md:7-76`; `generator/generator.py:723` | unknown / draft |
| Core-owned unprefixed environment names | `RUNTIME_DATABASE_URL`, `RUNTIME_DB_ROLE`, `RUNTIME_DB_PASSWORD` | generated at deploy time and reused; no declared core-owned exception list | `cli/.../_deploy_service_config.py`; `OPERATIONS.md.j2` | unknown / draft |
| `QUICKSCALE_BACKUP_DATABASE_URL` near family | 1 core-owned name | singular name differs by one letter from the `QUICKSCALE_BACKUPS_*` module stem; a typo falls through to `DATABASE_URL` | `dr_engine/_connection.py:35`; `docs/planning/naming-conventions.md:66-72` | candidate |

**Already consistent (keep):** 12/12 modules have `QUICKSCALE_<MODULE>_ENABLED`, a manifest default
for every mutable option, and a settings check registered from `ready()`. 12/12 adapters route
through `build_generic_manifest_spec`; no adapter carries an `apps` literal. 4/4 `contract_vintage`
declarations carry an `sa<NNN>-<slug>` id and a `minimum`; all four ids are unique against the 72
project-contract step ids. The bundled manifests match source byte-for-byte.

**Items:** `notifications-anymail-wiring-split` (resolved). No open item.

**Unknowns / exceptions:** A blank `MEDIA_URL` fails closed in the storage helper instead of falling
back to a code literal. `QUICKSCALE_BACKUPS_ALLOW_RESTORE` is a core-read backups-stemmed env gate;
its ownership is discussed in §9 (arch lead), not asserted as a module settings violation here.
The naming draft's `QS_`/`QUICKSCALE_` boundary, `RUNTIME_*` names, and the near-collision are
questions (§11), because the draft explicitly states that nothing in it is decided.

### C — Dependencies, layering, vocabulary ownership

**Table C.1 — cross-module imports and named references (12 modules).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Layer-respecting imports | 12/12 | no module imports a higher layer; same-layer direction acyclic | `quickscale_modules/*/src/**/*.py`; layer table `module_conventions.md:153-172` | present |
| Declared requirements cover imports | 12/12 | `required_modules` covers every imported first-party module | `*/module.yml`; import scan | present |
| Core/CLI module-specific vocabulary | 6/12 modules named | `contracts/module_options.py`, `manifest/social_manifest.py`, CLI next-steps/gitignore sites | rule 37's recorded exceptions; `AUTHORITATIVE_MODULE_COUNT = 12` | accepted exception |
| Private-name imports across modules | 0 shipped source | only public surfaces / capabilities | import scan; harness rule 4 | present |
| CLI module-name sites recorded in rule 37 | 5 next-step names + storage/auth/backups exceptions | each carries a written reason; harness scans equality, membership, and constants | `rules_identity.py` `RULE_37_ALLOWED_BRANCHES`; `cli-module-name-branches` census entry | source-confirmed |
| Core reads `QUICKSCALE_BACKUPS_ALLOW_RESTORE` | 1 core function | restore gate reads a backups-stemmed environment variable; `decisions.md` §Disaster Recovery Engine Boundary Contract says the gate becomes an explicit parameter on the restore request | `dr_engine/recovery.py:628-638`; `_restore.py:233-235`; `decisions.md:358-370` | arch lead |

**Already consistent (keep):** no shipped module source imports another module’s private name; layer
direction is one-way; `required_modules` includes every imported module. Docstring examples in orgs
name higher-layer modules but are not runtime references. The CRUD/CLI paths added by SA335/SA336
name no module outside the recorded rule 37 exceptions; the only added module-name alternation is
`runtime/urls.py`'s host route table, a recorded rule 41/37 exception.

**Items:** `generated-module-branches` (resolved), `notifications-anymail-wiring-split` (resolved).
Prior accepted `core-cli-module-knowledge`.

**Unknowns / exceptions:** `core-cli-module-knowledge` remains accepted under the 2026-10-13
decision; trigger is a 13th module or a new module-named apply step. `AUTHORITATIVE_MODULE_COUNT`
remains 12. The restore-gate coupling is a standalone architectural lead (§9), not a confirmed
coherence item: the decision is a boundary target and the code still reads the env gate, but no
sibling member diverges and the ownership answer needs an arch ruling.

### D — Public surface and semantic contracts

**Table D.1 — service surface (12 modules).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| `services.py` with `__all__` and `is_enabled` | 12/12 | public surface is the declared list; keyword-only functions after at most one subject | `*/services.py`; harness rules 4, 23 | present |
| Error base | 10 modules with an error surface | `<Module>Error` base; analytics/forms no errors; backups re-exports core `BackupError` | `*/exceptions.py`; `core/runtime` | present |
| Write service requires explicit organization | blog, listings | blog `create_published_post_from_payload(*, author, organization)`; listings `create_published_listing_from_payload(payload, *, organization)` with no fallback | `blog/services.py:362-367`; `listings/services.py:68-82` | present |
| Public validation error without status mapping | notifications | `NotificationValidationError` / `NotificationTemplateError` in `__all__`; no `status_code`/`default_code` (pending candidate) | `notifications/exceptions.py:45-51`; `services.py:68-69` | unknown |

**Already consistent (keep):** all 12 service surfaces define `__all__`; public functions take
keyword-only parameters after at most one leading subject; no inspected public service returns
`None`/`False` to signal failure. Billing’s public exception subclasses and the notifications
webhook/configuration classes declare `status_code`/`default_code`; blog/listings validation errors
are caught by their views and mapped to 400. The notifications validation/template subclasses do
not, which remains the pending candidate `notifications-validation-status`.

**Items:** none open — `listings-publish-org-fallback` resolved 2026-10-29. Pending candidate:
`notifications-validation-status`.

### E/H — Authorization, API shape, public read, admin

**Table E/H.1 — public-read declarations and tenant admin surfaces.**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Public-read mixin primes tenant context | blog, listings | `BlogPublicReadMixin(PublicSystemOrgReadMixin)`, `ListingsPublicReadMixin(PublicSystemOrgReadMixin)` | `blog/views.py:240`; `listings/views.py:109` | present |
| No-DB public-read marker | billing (6 pages), forms (1 page) | `BillingPublicReadMixin(PublicReadPresentationMixin)` and `FormPagePublicReadMixin(PublicReadPresentationMixin)` declare the no-tenant-read shape | `billing/views.py:430-440`; `forms/views.py:678-685`; `orgs/public_context.py` | present |
| Tenant admin uses `TenantModelAdmin` | 20/20 | all tenant-model admins | §G table; harness rule 13 | present |
| Tenant admin exposes organization list filter | 20/20 | every tenant admin lists it; forms uses `OrganizationListFilter`; billing’s four since SA314 (b) | `billing/admin.py:47-122`; `forms/admin.py:26-43`; `organizations.md:635` | present |
| Tenant admin organization immutable on change | billing read-only; blog/crm shared mixin; forms local override; listings/social editable leaves | see §8 | `orgs/admin.py:425-560`; `forms/admin.py:71-78,170-177` | consistent by design, trigger noted |
| Platform-operator default org | 20/20 tenant admins | `TenantModelAdmin` defaults a superuser with no resolved org to System, else the sole non-personal organization, with an "organization not selected" notice; non-operators fail closed | `orgs/admin.py:246-337`; `social/admin.py` shares `_org_db_context`; tests `orgs/tests/test_admin.py` | present |
| Public JSON error shape | billing/CRM/forms/blog/listings/orgs | one handler; module errors carry status/code where API-facing | `module_conventions.md:217-252` | present |
| Published gate decorator error shape | billing `require_org_feature`; orgs `require_org_role` is HTML-only | one declared-error shape (`401` anonymous, `402` `feature_not_available`); the HTML gate’s blank `403` is the recorded exception | `billing/_settings.py:217-270`; `orgs/permissions.py:76-98`; rule 9 harness | present |
| Inbound webhook throttle | billing, notifications | empty throttle classes; signature is authentication | `billing/views.py:543-560`; `notifications/views.py:14-31`; rule 26 | present |
| Read-only admin computed fields | billing (no computed fields), notifications `NotificationSettingsAdmin` (`_extra`), notifications `NotificationMessageAdmin` (class `readonly_fields`) | the mixin returns the union of model fields, declared `readonly_fields`, and `_extra_readonly_fields`; all 8 subscribers’ change views render | §E/H.2; `runtime/admin.py:47-66`; `notifications/tests/test_admin.py`; `billing/tests/test_admin.py` | resolved |
| Inbound webhook unmatched-event policy | billing ignores unknown event types; notifications acknowledges unmatched/non-email events with `200 {"status":"ignored"}` | both acknowledge a verified but untracked event with `2xx`; notifications writes no delivery/event state, billing persists its ignored `WebhookEvent` | §H.2; `billing/_webhooks.py:80-126`; `notifications/_webhooks.py`; `notifications/services.py`; `notifications/tests/test_views.py` | resolved |

**Table E/H.2 — read-only admin classes (8) and computed fields.**

| Member | Base | Computed field in fieldsets | Extension point | Effective read-only set includes it? |
|---|---|---|---|---|
| `CreditBalanceAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `CreditTransactionAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `SubscriptionAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `PurchaseCheckoutAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `WebhookEventAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | none | none | n/a |
| `NotificationSettingsAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | `authoritative_source_notice`, `secret_storage_notice`, `webhook_notice` | `_extra_readonly_fields` | yes |
| `NotificationMessageAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | `recipient_count` | class `readonly_fields` | yes |
| `NotificationDeliveryAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | none | class `readonly_fields` (all model fields) | yes by model fields |

The mixin merges the model fields, the superclass/declared `readonly_fields`, and
`_extra_readonly_fields`, deduplicated (`quickscale_core/src/quickscale_core/runtime/admin.py:47-66`).
For `NotificationMessageAdmin`, `recipient_count` is in `fieldsets` (`notifications/admin.py:206`)
and in the declared class `readonly_fields` (`:179-197`), so the change view renders it read-only.
The change-view conformance tests open all eight subscribers in the notifications and billing suites;
the independent technical audit records the same fix as `notifications-admin-recipient-count`, now
resolved.

**Table H.2 — inbound webhook policy (2).**

| Variant | Billing (Stripe) | Notifications (Resend) |
|---|---|---|
| Signature | Stripe SDK `construct_event` | Svix HMAC, timestamp window |
| Replay key | `WebhookEvent.stripe_event_id` | event idempotency key from Svix id + event fields |
| Accepted/duplicate response | `200 {"status":"accepted","duplicate":bool}` | same |
| Malformed payload | `400` `webhook_payload_invalid` | `400` `webhook_payload_invalid` |
| Correctly signed event with no local match | unknown event type → `processing_status = "ignored"`, persisted `processed=True`, `200` returned | non-`email.*` type or unknown `email_id` → `200 {"status":"ignored"}`, no delivery or event state |
| Consequence | provider sees success and stops retrying | provider sees success and stops retrying |

**Change and failure probes (source walkthroughs).**

| Population | Scenario / context | Peer outcomes | Rule / item / unknown |
|---|---|---|---|
| `inbound-webhooks` | provider delivers a correctly signed event with no local record | both acknowledge it with 2xx; notifications writes no state and billing records the ignored event | `webhook-unmatched-event-policy`; rule 26 ignored-event clause; live subscription set unknown |
| `inbound-webhooks` | provider redelivers a duplicate event | both answer 200 with `duplicate: true` from a unique replay key | rule 26; present |
| `inbound-webhooks` | signature or JSON is invalid | both answer 400 `webhook_signature_invalid`/`webhook_payload_invalid`; no write | rule 26; present |
| `readonly-admin-classes` | staff opens a change view with a computed field in `fieldsets` | every subscriber returns 200; `recipient_count` renders read-only | `readonly-admin-computed-fields`; resolved by the conformance tests |
| `tenant-admin-classes` | fresh superuser with no selected organization | all 20 default to System (or the sole non-personal organization) with a notice; non-operators stay fail-closed | technical `tenant-admin-default-org` fixed; not a sibling item |
| `settings-snapshots` | a new module needs one immutable settings view | four modules use a `from_settings()` classmethod; backups uses a private builder over the core-owned `BackupPolicySnapshot` | §8; no concrete tax, trigger recorded |
| `generator-templates` | a new module adds an admin shortcut or CI target | module declares `project_blocks`/its own template; core renders a generic region and names no module | `generated-module-branches` resolved; rule 37 harness |
| `modules` | add a new layer-3 module using the docs/templates | the inbound webhook policy is settled by rule 26's ignored-event clause; the read-only admin extension point is settled by rule 13 | §10 add-one-more probe |
| `cli-commands` | add one more prompt to an automated command | the shared `--yes`/default/exit contract is the reference; a direct Click prompt in a listed module fails the AST guard | §4 J; gap 32 for an unlisted module |
| `project-contract-steps` | add a new emitted-template contract change | the gate derives the acceptable class from the emission destination and requires a content check for a new manual step | §4 R; arch finding `generated-contract-adoption-unverified` |

**Already consistent (keep):** every module page/API declares a guard; `is_staff` appears only in
analytics’ traffic filter and orgs’ operator paths; org-role checks go through
`user_has_org_role`/`HasOrgRole`; webhooks are signature-verified and share the accepted/duplicate
body for tracked events, and notifications records no state for a verified untracked event. The
webhook empty throttle is consistent by design (rule 26). The billing/notifications signature and
replay contracts otherwise match. All 20 tenant admins share the platform-operator default and the
non-operator fail-closed path.

**Items:** `readonly-admin-computed-fields` and `webhook-unmatched-event-policy` (resolved);
`public-read-marker-mixins` and `billing-feature-gate` resolved.

### G — Data model basics and tenant contract

**Table G.1 — tenant model/admin/constraint census (22 models, 20 registered admins).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| `TenantModel` inheritance | 22/22 | direct or through `AbstractListing`/`BaseSocialItem`; `Meta` inherits base | `*/models.py`; harness rule 13 | present |
| `organization` NOT NULL `PROTECT` | 22/22 | `tenant_org_fk` null=False, PROTECT | `orgs/_tenancy_types.py:121-155` | present |
| Dead NULL-organization constraint | none | removed by `crm/migrations/0002_remove_crm_null_org_constraints.py`; organization-scoped constraints remain | `crm/models.py:44,152`; `crm/migrations/0002...` | resolved |
| NULL-organization compatibility branch | none | removed: a related row without the same organization is refused | `crm/serializers.py`; `orgs/admin.py:432-498,572-593` | resolved |
| User FK `SET_NULL` with listed CASCADE exceptions | 10 modules | 3 allowlisted CASCADE; no PROTECT | `orgs/tests/test_user_fk_conformance.py`; `decisions.md:693` | present |
| Constraint/index names | 28 constraints / 6 indexes | stemmed names; abstract `Index` exception | harness rule 25; `*/models.py` | present |
| `__str__` / `Meta.ordering` / choices | 12/12 | present or inherited; TextChoices used | harness rule 14 | present |
| Primary keys / `db_table` / `app_label` | 12/12 | BigAutoField default; no `db_table`/`app_label`; orgs UUID exception | harness rules 2, 14 | present |
| Tenant admin default org | 20/20 | shared `TenantModelAdmin` path; row count unchanged by the delta | `orgs/admin.py:246-337`; `social/admin.py`; `*/admin.py` | present |

**Already consistent (keep):** user-FK on_delete and tenant markers. Tenant-scoped relations are
NOT NULL with no compatibility branch.

**Items:** none open — `crm-null-org-legacy` resolved 2026-10-29.

### J — Commands and jobs, and the CLI prompt/exit surface

**Table J.1 — module command flag census (16 public commands).**

| Flag duty (rule 17) | Members | Evidence | State |
|---|---|---|---|
| Operator-scheduled → `--trigger` default `manual` | backups create/prune; forms anonymize | command `add_arguments`; README Operations | present |
| Deletes / anonymizes / overwrites → `--dry-run` | backups prune/restore/sync_media/pin/dr_adapter_call; billing reconcile; forms anonymize; orgs promote/purge | command flags | present |
| Cross-tenant delete → `--confirm` | backups restore; orgs purge | command flags | present |
| Org selector `--organization-id <uuid>` | billing reconcile; orgs purge (slug preflight beside it) | command flags | present |
| `--format` / `--org` / `--scheduled` spellings | 0 | flag census | present |
| Machine output `--json` | backups, billing, forms, orgs where machine output exists | command flags; README | present |
| Destructive operation chosen from a computed name | backups `pin` dispatches `ADAPTER_FUNCTIONS[operation]`; DR bridge same | gap 21 | present (computed dispatch requires `--dry-run`) |

**Already consistent (keep):** all commands subclass `BaseCommand`, use
`self.stdout`/`self.stderr`/`self.style`, raise `CommandError` for expected failure, and the
scheduled commands call `require_scheduled_module_enabled` before work. No `print`/`sys.exit` found.
The org selector spelling is uniform after the prior fix.

**Table J.2 — CLI prompt and exit surface (5 commands).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Shared `--yes`/`--non-interactive` option | plan, apply, update, remove | one `non_interactive_option` object; prompts go through `interaction.confirm`/`prompt_value`/`confirm_or_cancel`; cancellation raises `click.Abort` | `interaction.py`; `plan_command.py:99`; `apply_command.py:223`; `_module_update.py:1389`; `remove_command.py:582` | present |
| Manifest option prompts | all modules reached by plan | `module_config.configure_module_from_manifest` takes `non_interactive` and returns normalized manifest defaults without prompting; direct Click prompts stay inside that branch | `module_config.py:73-97,182-231`; `_plan_shared.py:119-162` | present |
| Operator `deploy railway` prompts | deploy | 7 direct `click.confirm` sites in `_deploy_steps.py`; no `--yes`; five cancellation paths return `sys.exit(0)` and the Railway-CLI-version path returns `sys.exit(1)` | `_deploy_steps.py:20-155`; `deployment_commands.py:63-133` | consistent by design / candidate |
| Exit-code contract | plan, apply, update, remove | 0 success, 1 aborted/failed, 2 usage; `apply` translates the no-change sentinel to 0 | `interaction.py:17-28,93-118`; `apply_command.py:359-385` | present |
| Prompt guard discovery | 15 hand-listed prompt-owning modules | AST scan rejects `click.confirm`/`click.prompt`/`input` only in the hand list; `module_config.py`, `_deploy_steps.py`, and `_module_push.py` are outside the list | `quickscale_cli/tests/test_cli_non_interactive.py:41-56,265-288` | gap 32 |

**Already consistent (keep):** the four automated commands share one flag, one default-returning
helper, and one cancellation path; `module_config` has an equivalent non-interactive branch; the
manifest owns the prompt set and defaults. `_module_push` is a maintainer-only command with no
automation consumer. `deploy` is documented as operator-prompted; the arch audit rejects binding it
to the automated surface until an unattended consumer exists.

**Items / gaps:** no new module-command item; gap 21 is closed. The CLI prompt-guard discovery gap
is gap 32; the deploy cancellation-code question is a candidate/lead (§5.4, §9), not a confirmed
item because `deploy` is outside the declared four-command prompt surface.

### L — Files, packaging, and generation

**Table L.1 — module packaging (12 modules).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Version 0.90.0 across `VERSION`, manifests, package `__version__`, pyproject | 12/12 | equal | `VERSION`; `*/module.yml`; `*/pyproject.toml`; `*/__init__.py` | present |
| pyproject template | 12/12 | same tables/literals; per-module slots only | `*/pyproject.toml`; `module-extension.md:480-540` | present |
| `--cov` target | 12/12 | `quickscale_modules_<name>` package, not `src/` path | `*/pyproject.toml` addopts | present |
| Bundled manifests | 12/12 | identical to source | `cmp` | present |
| One `0001_initial` per model-bearing module | 10/10 | auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social | `*/migrations/` | present |
| Module file names | 12/12 | only allowed names or private `_<name>.py` | harness rule 28 | present |
| Module-specific functional branches in generator templates | 0 unrecorded | admin shortcut through `quickscale_admin`; CI/Makefile/compose regions; notifications ANYMAIL in adapter | `templates/admin/index.html.j2:6`; `Makefile.j2:5-6`; `docker-compose.yml.j2:105-106`; `settings/base.py.j2:232`; `notifications/adapter.py:155` | resolved |
| Allowed generator exceptions | 404 diagnostics; theme module surfaces; seam tables; `.env.example` catalog; generated isolation test gate | rule 37/41 exceptions | `404.html.j2`; `runtime/seam.py`; `apply/steps/env_sync.py`; `rules_identity.py` | present |

**Already consistent (keep):** 12/12 module layouts, versions, pyprojects, bundled manifests, and
migration freeze. `quickscale_modules/*/` contains no placeholder directory without `module.yml`.
The four contract vintages all carry ids. The new `project_blocks` result type reports missing
markers instead of silently skipping them; the sync still leaves such a file untouched by design.

**Items:** `generated-module-branches` (resolved), `notifications-anymail-wiring-split` (resolved).

**Unknowns / exceptions:** `docker-compose.yml` is U1 with a managed `project_blocks` region; the
`sa320c-project-blocks` step covers existing projects. The admin index templates are U3 user-owned;
the CI/Makefile are U1 user-owned. The generated regions are the only managed portion.

### R — Generated-project contract steps (72)

**Table R.1 — step class and content-check census.**

| Variant | Count / members | Effective value | Evidence | State |
|---|---|---|---|---|
| Declared steps | 72/72 | 55 `manual`, 15 `informational`, 2 `managed`, 0 `region` | `project_contract.yml`; `CONTRACT_STEP_CLASSES` | present |
| Step ids unique in the adopted-step namespace | 72/72 | no duplicate; the four module `contract_vintage` ids are unique against all 72 | `project_contract.yml`; `*/module.yml`; `check_project_contract_vintage.py` | present |
| `content_check` declared | 0/72 | schema and loader parse it; the gate validates shape; no runtime/status/apply reader consumes it | `manifest/schema.py:134-189`; `loader_sections.py:596-651`; `check_project_contract_vintage.py:45-50`; `contract_vintage.py` | unread |
| New manual step requires a check | applies from `step_classes_since: 0.90.0` | the gate validates only newly declared steps; historical manual steps are exempt | `_vintage_classes.py:330-420`; `project_contract.yml` comment | present |
| Mechanical adoption | 2 managed + 0 region | `apply`/`update` record managed/region steps after the deterministic write; 70/72 still need the bulk confirmation | `contract_vintage.py:278-348`; arch finding `generated-contract-adoption-unverified` | partial |
| Region hashes in applied state | 5 region definitions | `managed_regions` records the body hash per `path::title`; absent/malformed markers are reported | `project_state_hashes.py:135-230`; `state_schema.py:352-368`; `_status_diagnostics.py` | present |

**Already consistent (keep):** every step carries a valid class; each class is one of the closed
four; the class names agree between the packaged schema and the gate's pinned literals; the
managed/region destination sets are pinned by tests; the step count in
`migration_upgrade_path.md` (72 steps / 135 sub-steps) matches the declaration.

**Items:** none. The arch finding `generated-contract-adoption-unverified` owns the non-mechanical
backlog and the unread `content_check`; this audit records gap 33 and does not duplicate the
finding.

**Unknowns:** no migration exercise; no real existing project with pending manual steps; no
`content_check` reader.

### M — Tests and conformance evidence

**Table M.1 — tenant isolation evidence (6 tenant modules).**

| Module | Required files | Tenant tables covered by RLS boundary | View-path regular-member test | Test settings default role | State |
|---|---|---|---|---|---|
| billing | present | 4/4 models | yes | `quickscale_test_role` | present |
| blog | present | 4/4 tables (cross-org 2) | yes | `quickscale_test_role` | present |
| crm | present | 7/7 tables | yes | `quickscale_test_role` | present |
| forms | present | 4/4 models | yes (`test_regular_member_sees_only_own_org_forms`) | `quickscale_test_role` | present |
| listings | present | 1/1 table | yes | `quickscale_test_role` | present |
| social | present | 2/2 models | yes | `quickscale_test_role` | present |

**Already consistent (keep):** 12/12 modules ship `test_apps.py`, `test_services.py`, and
`test_migrations.py` where they have models; 6/6 tenant modules ship `test_isolation.py` and
`test_rls_boundary.py`; conftest hooks come from `quickscale_core.testing.pytest_plugin`; test names
carry no ticket ids. The integration gate runs module suites through
`provision_ci_postgres.sh --profile restricted`.

**Items:** `forms-tenant-isolation-evidence`, `tenant-suite-default-role`,
`stale-isolation-narratives` all resolved.

**Unknowns:** test bodies were not run in the audit pass; the admin item's change-view conformance
tests and the webhook item's signed unmatched/non-email tests are recorded in the suites but were
not executed by this audit.

### O — Documentation and convention governance

**Table O.1 — README and rule-document conformance (12 READMEs).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Required headings in order | 12/12 | Overview, Configuration, Public surface, URLs, Management commands, Operations, Extending; backups carries extra topic headings before Configuration | `*/README.md`; harness rule 38 | present |
| Every option key / command / flag named | 12/12 | all found | README/options/commands census | present |
| Extending section covers the five standard items | 12/12 | each answers What QuickScale owns / What the project owns / Update-safe customizations / Structured extension points / Upgrade expectations as `###` subsections | `module-extension.md:356-380`; all `## Extending` sections; harness rule 38 | present |
| Release stamps in module error strings | 12/12 | none | `*/src/**/*.py`; harness rule 29 | present |
| Isolation-test narratives describe current state | 6/6 current | CRM and social describe the enforced isolation contract; the shared assertion helper names isolation, not a gap | `*/tests/test_isolation.py`; `tests_shared/isolation.py` | present |
| Docs links resolve | 12/12 module READMEs; docs tree | no broken link found in the inspected set | relative-link scan | present |
| Index reachability | 39/40 content docs | every content doc except `docs/planning/naming-conventions.md` is reachable from `docs/index.md`; release notes via the `releases/` directory link; `adaptive.rules.md` is an agent include | `START_HERE.md:28`; `docs/index.md`; `docs/planning/naming-conventions.md` | `planning-naming-doc-unindexed` |

**Already consistent (keep):** README outline, option/command coverage, no versioned headings, no
ticket ids in shipped source, and rule documents are discoverable from
`module-extension.md`/`START_HERE.md`. The new naming draft is discoverable by path but not through
the declared navigation artifact.

**Items:** `stale-isolation-narratives` resolved; `planning-naming-doc-unindexed` open.

### P — Frontend and client

**Table P.1 — module surfaces.**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Seam-generated module flags/paths | all shipped modules except orgs | generated from `MODULE_CATALOG`/seam tables; orgs reports mode separately | `runtime/seam.py:60-270`; `frontend.md:262-284` | present |
| Module-declared React shell routes | blog, crm, listings | `spa_routes` in manifest `derivation`; rendered by `apply`; all three are non-capturing | `*/module.yml`; rule 41; `test_runtime_urls.py:235-247` | present |
| Host-rendered reservations | orgs `/orgs*`; forms `/forms*`; social `/social*` | stated rule 41 exceptions | `runtime/urls.py:63-111`; `frontend.md` | present |
| `frontend_resources` declarations | billing, crm, forms, orgs, social | paths/payload types rendered into managed `quickscaleSeam.hooks.ts`; blog/listings are launcher pages without API resources | `*/module.yml`; `loader_frontend.py`; `runtime/seam.py:474-548` | present |
| Module-specific admin/CI branches in generated templates | none unrecorded | managed `project_blocks` regions; `quickscale_admin` tag; notifications adapter | generator templates | resolved |
| Shell-route capture policy | runtime shell table + manifest `spa_routes` | every shell regex is non-capturing; a request-only project view receives only the request | `runtime/urls.py:71-86`; `test_runtime_urls.py:235-247` | present |

**Already consistent (keep):** no module ships TSX; the theme owns presentation; the seam and
validator keys are generated from the shipped set; the 404 hint’s auth/billing path tests are
diagnostics allowed by rule 41. The theme TSX was not read line by line; this is partial coverage,
not a clean sweep.

**Unknowns:** Vite proxy duplication and the unhashed-filename convention are known frontend gaps
(`frontend.md:314-321`), not re-audited here.

### F/S — write effects and notification senders

**Table F/S.1 — senders through notifications (2 modules).**

| Sender | Effect timing | Failure handling | Result on failure | Evidence | State |
|---|---|---|---|---|---|
| forms submission notification | `transaction.on_commit` after the submission write | catches `NotificationsError`; logs warning; submission remains | non-fatal; submission status unchanged | `forms/_email.py:105-121` | present |
| orgs invitation notification | `transaction.on_commit` after the invitation write | catches `NotificationsError`; reads the dispatched message status; logs and surfaces | non-fatal; the invitation remains; status/warning reports the failure | `orgs/views.py:203,244-275,403-409,505-512` | present |
| billing vendor checkout creation | before the local reservation write (exempt from rule 21) | provider error mapped to a billing error | local state not committed as paid | `billing/_checkout.py`; rule 21 | present |
| social cache purge | `transaction.on_commit` after the model write | `delete_many`; no cross-module sender | cache invalidated after commit | `social/models.py:148-158` | present |

**Already consistent (keep):** forms, billing, CRM’s stage seeding, social cache invalidation, and
orgs’ invitation all schedule post-write effects with `transaction.on_commit`; every notification
sender follows one post-commit failure policy (`orgs-invitation-notification-failure`, resolved
2026-10-27).

### I/K/N/R/S/T/U/V — remaining aspects

**Table X.1 — sampled cross-cutting observations.**

| Aspect | Variant | Members / count | Evidence | State |
|---|---|---|---|---|
| I outbound integrations | vendor clients constructed locally; provider errors translated in-module | billing Stripe, notifications Anymail, analytics PostHog, storage boto3, backups boto3 (5 clients) | `*/services.py`, `_stripe_client.py`, `_delivery.py`, `storage/_helpers.py` | partial: no shared timeout/retry budget policy is declared |
| K observability | package-derived logger names; split files use the facade channel | 12/12; 5 split-file examples | `billing/services.py:89`; `_subscription_mutations.py:52`; `forms/_email.py:27`; `blog/_anonymization.py:26`; `notifications/_delivery.py:33` | present, sampled |
| N tooling | module pyprojects share template; root mypy sections; CLI inert override | 12/12 pyprojects; 12/12 mypy sections; 1 inert CLI override | `*/pyproject.toml`; `mypy.ini`; `quickscale_cli/pyproject.toml` | partial: harness not run; inert override is a pending candidate |
| N gates | 25 registered gates; hosted/publish projections agree | `gate_registry.json`; `gates.mk`; generated workflows; parity tests | `scripts/gate_registry.json`; `check_gate_parity.py`; `sync_ci_gate_jobs.py`; `test_gate_parity.py` | source-read, not run |
| R compatibility | contract-vintage ids; migration freeze; project steps; step classes | 4/4 vintages; 10/10 model-bearing module `0001_initial`; 72 steps; 55/15/2/0 classes | `*/module.yml`; `scripts/migration_hashes.json`; `data/project_contract.yml` | present; no mixed-version exercise |
| S asynchronous/delivery | webhook dedupe; on-commit effects | billing + notifications webhooks; 2 senders; social cache | §E/H.2, §F/S.1 | partial: ignored-event policy resolved; live delivery unassessed |
| T runtime lifetime | no shared pool/worker policy in module code | 12/12 | module source scan | unknown: deployment capacity not inspected |
| U build/release | versions/pyprojects aligned; no build run | 12/12 + 3 packages; 25 gates | `VERSION`; `*/pyproject.toml`; `gate_registry.json` | partial |
| V data lifecycle | personal-data declarations and removal obligations | auth, orgs, billing, blog, crm, forms, notifications, backups | `*/apps.py`; `orgs/_personal_data.py` | partial: restore/retention not exercised |

**Already consistent or inert (no qualifying item):**

- **K observability:** module loggers are package-derived; split files log on their facade channel
  (billing `services`, forms `views`, blog `apps`, notifications `services`, orgs `debug_views`). No
  equal-name/different-unit telemetry collision found. Sampled only.
- **N tooling:** module pyprojects share the template; root mypy sections exist for all 12;
  `quickscale_cli/pyproject.toml` still carries an inert `[[tool.mypy.overrides]]` (root `mypy.ini`
  wins) — `cli-inert-mypy-override`, a low-cost candidate, not counted as a confirmed item because
  no runtime/contract cost was demonstrated.
- **N gates:** the 25-gate registry carries the new generated-project automation gate in hosted CI
  and the publish preflight; the parity tests pin the projections. Not run.
- **R compatibility:** 4/4 contract vintages have ids; migration-freeze manifest matches shipped
  migrations; the project contract carries the SA320/SA321/SA327/SA318 steps and the SA334/SA336
  classes. Not exercised.
- **S asynchronous/delivery:** billing/notifications webhook dedupe paths are unique-key based;
  forms/orgs `on_commit` effects were traced; the ignored-event policy is recorded in rule 26. No
  broker/queue surface found.
- **T runtime lifetime:** no shared pool/worker policy in module code; not exercised. Unknown
  deployment capacity.
- **U build/release:** versions and package metadata are aligned; no build, wheel, publish, or
  provenance check was run. The prior release-gate/version watchlists remain outside this audit.
- **V data lifecycle:** personal-data declarations and removal obligations were read for auth, orgs,
  billing, blog, crm, forms, notifications, backups; no new missing declaration found. Backup/restore
  and live retention behavior were not exercised; the structural concern is on the arch watchlist
  (`tenant-removal-coverage`).

## 5. Coherence items

### 1. `planning-naming-doc-unindexed` — a new planning document is the one content doc the documented index cannot reach

- **ID / kind / status:** `planning-naming-doc-unindexed` · `rule-violation` · **open**.
- **Aspect / population / context:** O · `docs-content` · 40/40 inspected; 1 affected. Context: any
  contributor or auditor who follows the repository's documented navigation.
- **Table / evidence:** §4 O.1.
  - `START_HERE.md:28` states: “Every document is listed in [docs/index.md].”
  - `docs/index.md` lists 39 of the 40 content documents (release notes are reachable through the
    `releases/` directory link; `docs/adaptive.rules.md` is an agent include). It lists
    `planning/beta-site-migration.md` but has no link to `planning/naming-conventions.md`.
  - `docs/planning/naming-conventions.md` is tracked, 144 lines, and referenced nowhere else in the
    repository (`rg` finds it only at its own path).
- **Difference and cost:** **tax.** A contributor following the documented navigation never finds
  the naming census or its open decisions (prefix boundary, `RUNTIME_*` names, the
  `QUICKSCALE_BACKUP_DATABASE_URL` near-collision); the document is orphaned from the one index the
  team tells readers to use. The fix is one link; the cost is repeated discovery work and a stale
  navigation claim.
- **Declared rule:** `START_HERE.md:28`; `docs/index.md` is the navigation artifact. No approved
  exception for draft planning documents; `planning/beta-site-migration.md` is the indexed peer.
- **Options:** (1) add a `planning/naming-conventions.md` link under the Operations/Planning section
  (recommended; keeps the convention and the draft discoverable); (2) declare draft planning docs
  exempt and update `START_HERE.md` to say so (weakens the navigation guarantee and needs a
  decision). The first is a compliance choice under the existing rule, not a new convention.
- **Recommended rule:** every tracked document under `docs/` is reachable from `docs/index.md`
  directly or through a directory link; `docs/releases/*` are covered by the `releases/` directory
  link; `docs/index.md` itself and the agent include `docs/adaptive.rules.md` are the only
  exclusions. Draft status does not exempt a document.
- **Enforcement:** existing: none for index coverage; `test_doc_phrasing.py` checks only the
  **A**-marked authoritative docs, and `test_roadmap_consistency.py` only checks the roadmap link.
  Proposed: a `test_docs_index_coverage.py` (or an extension of `test_doc_phrasing.py`) discovers
  `docs/**/*.md`, resolves direct and directory links, and fails on an unreachable content doc.
  Rejecting control: a synthetic orphan doc fails; accepting controls: a release note behind the
  `releases/` directory link passes, and the `adaptive.rules.md` include is exempt. Evidence state:
  `proposed`; no check was added or run by this audit.
- **Migration / acceptance:** add the one link; the proposed check passes and the navigation claim is
  true. No data, compatibility, or consumer change. Responsibility: documentation maintainer
  (existing role); no new team.
- **Confidence / hand-off:** high (source-only; the exception list is explicit and the missing link
  is unambiguous). No companion hand-off.

### 2. Prior resolved items — source recheck

The prior 13 resolved items and the accepted item are retained. Each was re-read at the cited
anchors; none regressed. Full prior text is in git history. The compact table records the current
verification.

| Prior ID | Current status | Rechecked anchor(s) |
|---|---|---|
| `generated-module-branches` | resolved | generic `quickscale_admin` tag; `project_blocks` Make/CI/compose regions; `settings/base.py.j2:232`; `notifications/adapter.py:155` |
| `notifications-anymail-wiring-split` | resolved | same adapter; core base settings has only `globals().update(MODULE_SETTINGS)` |
| `billing-feature-gate` | resolved | `billing/_settings.py:217-270` raises `NotAuthenticated`/`OrgFeatureUnavailableError`; orgs HTML gate is the exception |
| `billing-admin-org-filter` | resolved | billing four admins list `organization` in `list_display`/`list_filter`; forms custom filter |
| `forms-tenant-isolation-evidence` | resolved | forms RLS boundary is parameterized over 4/4 models; regular-member view test present |
| `tenant-suite-default-role` | resolved | forms/listings/social test settings pass `user="quickscale_test_role"` |
| `crm-null-org-legacy` | resolved | CRM constraints use `organization__isnull=False`; `0002` removes null constraints; admin helper refuses a missing org |
| `public-read-marker-mixins` | resolved | billing/forms inherit `PublicReadPresentationMixin`; blog/listings inherit `PublicSystemOrgReadMixin` |
| `listings-publish-org-fallback` | resolved | required keyword-only `organization`; view passes `request.org` and refuses no org |
| `stale-isolation-narratives` | resolved | CRM/social narratives describe the enforced contract; no present-tense “leak”/“expected to fail” |
| `orgs-invitation-notification-failure` | resolved | orgs post-commit sender catches `NotificationsError`; status/warning surfaces |
| `readonly-admin-computed-fields` | resolved | mixin returns model fields + declared `readonly_fields` + `_extra`; all 8 subscribers’ change views covered |
| `webhook-unmatched-event-policy` | resolved | signed non-email and unknown-`email_id` view tests answer `200 {"status":"ignored"}` with no delivery/event state |
| `core-cli-module-knowledge` | accepted | `AUTHORITATIVE_MODULE_COUNT = 12`; rule 37 records the remaining CLI sites; no trigger fired |

### 3. Pending candidates and companion leads (not items)

| Candidate / lead | Why it is not a coherence item | Next check / owner |
|---|---|---|
| `notifications-validation-status` | `NotificationValidationError` still has no `status_code`/`default_code`; no shipped API lets it escape uncaught, and forms/orgs catch `NotificationsError` | Trace a reachable public API or add the two attributes as a preventive fix (notifications owner) |
| `backups-settings-snapshot-shape` | `build_policy_snapshot_from_settings()` is a private function over the core-owned `BackupPolicySnapshot`, not a module `from_settings()` classmethod; the rule’s intent is met; no concrete tax shown | If the snapshot type moves into backups or a second module copies the function, promote |
| `cli-inert-mypy-override` | root `mypy.ini` wins; no runtime or contract cost demonstrated | Remove with the next CLI pyproject cleanup, or prove the override is read |
| `seam-app-label-name` | `SeamModule.app_label` holds the package path `quickscale_modules_<name>`, not the Django app label; used internally to test installed apps | Rename to `package`/`module_package` when the seam type is next revised; no current cost |
| `tenant-admin-org-reassignment` | listings/social are leaf tenant models; the shared immutable-org behavior is used by parents | If a project-owned child model is attached to a leaf, use the shared mixin or make the parent org immutable |
| `notifications-pre-signature-db-read` | `ingest_webhook_event` calls `load_settings_snapshot()` before signature verification; the tech audit keeps it watchlisted, not a finding | Revisit if the endpoint is exposed without the provider throttle assumption, or if the read becomes more than one cheap query |
| `deploy-cancellation-exit-code` | `deploy railway` is outside the declared four-command prompt surface; five cancellation paths return `sys.exit(0)` and one returns `sys.exit(1)`, while the automated commands return 1 through `click.Abort`. The rule’s applicability to deploy is the open question, not the fact of the difference | Tech lead: decide whether deploy is inside the 0/1/2 contract; if yes, route cancellations through one exit path and add a control |
| `naming-prefix-boundary` | `docs/planning/naming-conventions.md` is a draft that says “nothing here is decided”; current usage is close to a clean `QUICKSCALE_*`/`QS_*` split, and no observed collision or cost is shown | Team decision on D1/G1; then add the rule and detector |
| `runtime-env-names` | `RUNTIME_DATABASE_URL`/`RUNTIME_DB_ROLE`/`RUNTIME_DB_PASSWORD` are generated deploy-time names with no declared core-owned exception; no observed collision | Team decision on D2/G4; if accepted, list them as core-owned exceptions |
| `backup-database-url-near-collision` | `QUICKSCALE_BACKUP_DATABASE_URL` differs by one letter from the `QUICKSCALE_BACKUPS_*` family; a typo falls through to `DATABASE_URL`, but no supported input has produced a wrong credential record | Team decision on D2/G3; rename or document the single name and check who sets it |
| `backups-restore-gate-env-coupling` | `decisions.md` §Disaster Recovery Engine Boundary Contract says the destructive-restore gate becomes an explicit parameter on the restore request; the core still reads `QUICKSCALE_BACKUPS_ALLOW_RESTORE`. The root is the arch boundary, not a sibling convention | Arch lead: implement the typed gate or record the env gate as an accepted exception; tech should verify the gate’s reachability in the same pass |

## 6. Proposed rules

These are paste-ready proposals. Proposals 1–17 from prior reports are settled in
`decisions.md`/`module_conventions.md` and are not re-proposed; proposal 16 is recorded in rule 26
(inbound webhooks) and proposal 17 in rule 13 (admin registration) on 2026-11-02.

**No new coherence proposal is required for `planning-naming-doc-unindexed`.** The navigation rule already exists:
*Every tracked document under `docs/` is reachable from `docs/index.md` directly or through a
directory link; `docs/releases/*` are covered by the `releases/` directory link; `docs/index.md`
itself and the agent include `docs/adaptive.rules.md` are the only exclusions.* The work is
compliance (add the link) plus the proposed coverage check in §4 O. This is an existing navigation
contract, not a new team rule.

**Settled rules retained (not re-litigated):** rule 9’s shaped gate and 401 anonymous outcome; rule
11’s complete tenant evidence and restricted test role; rule 13’s NOT NULL tenant relation, admin
organization filter, read-only union, and platform-operator default; rule 19’s two public-read
shapes; rule 23’s explicit organization; rule 26’s signature-first webhook, ignored-event clause,
and empty throttle; rule 30’s module-owned settings; rule 37’s template/CLI exceptions; rule 41’s
request-only shell routes; the notifications post-commit best-effort policy; and
`core-cli-module-knowledge`’s 2026-10-13 acceptance.

## 7. Enforcement gaps

**Gap 32 (open) — the prompt-owning module list is hand-maintained.** The non-interactive contract
says every prompt reached by `plan`, `apply`, `update`, and `remove` goes through
`interaction.py`; the AST guard in `quickscale_cli/tests/test_cli_non_interactive.py:41-56,265-288`
checks only a 15-name hand list. `module_config.py` has an equivalent non-interactive branch and
`_deploy_steps.py` is the operator exception, so the current code is not defective; a new prompt in
an unlisted module (or a new command module) would bypass the guard. Evidence state:
`observed-in-source`; linked to the arch watchlist `cli-prompt-guard-hand-list`, not a coherence
item.

**Gap 33 (open) — `content_check` is declared and shaped, but nothing verifies a manual step with
it.** The packaged loader parses `ContractContentCheck` (`manifest/schema.py:134-189`;
`loader_sections.py:596-651`), the vintage gate requires a new manual step to declare one
(`_vintage_classes.py:330-420`), and no runtime, status, or apply path reads it; 0/72 steps declare
one, and the historical steps are exempt from the new-step rule. Evidence state:
`observed-in-source`; linked to the arch finding `generated-contract-adoption-unverified` and the
tech watchlist `contract-content-check-unread`. Not a coherence item: the declaration is a new
structural contract, and the root fix is the arch/tech verification path.

**Gap 34 (open) — no check discovers documents missing from the index.**
`test_doc_phrasing.py` checks only the **A**-marked authoritative docs against `docs/index.md`;
`test_roadmap_consistency.py` checks only the roadmap link. A new content document can be tracked
without a failing test, which is how `docs/planning/naming-conventions.md` became orphaned.
Evidence state: `observed-in-source`; linked to `planning-naming-doc-unindexed`. Proposed control in §4 O.

**Prior gaps closed:** gap 21 (rule 17 computed dispatch) closed 2026-10-25; gap 22 (rule 37
template scan) closed 2026-10-26; gap 23 (rule 19 mixin shape) closed 2026-10-29; gap 25 (rule 9
published gates) closed 2026-10-26; gap 26 (rule 30 core templates) closed 2026-10-26; gap 28 (rule
11 evidence depth) closed 2026-10-29; gap 29 (rule 23 organization default) closed 2026-10-29; gap
30 (read-only admin computed fields) closed 2026-11-02; gap 31 (webhook unmatched events) closed
2026-11-02. No new bypass of a closed gap was found.

## 8. Consistent by design

- **`tenant-admin-authority` (technical/arch hand-off).** All 20 tenant-model admins use
  `TenantModelAdmin`; the explicit request selector is the documented per-org runtime-role admin
  contract (`organizations.md:204,631-637`). A platform operator with no resolved org now defaults
  to System (or the sole non-personal organization) and sees an "organization not selected" notice;
  non-operators stay fail-closed. The content-route session authority and the admin request/session
  selector are two documented operator/page contexts, not two implementations of one check.
  Trigger: a non-superuser staff account; then the operator-only premise fails and the arch
  watchlist item reopens.
- **`notifications-webhook-throttle` (technical hand-off).** Billing and notifications webhooks
  declare empty throttle classes; rule 26 says the provider retry burst must not be refused, and the
  signature is the authentication. The public forms/blog/listings endpoints have throttles because
  they are user-facing write surfaces. This is a declared difference, not drift; the unmatched-event
  policy is rule 26's ignored-event clause.
- **`deploy railway` operator surface.** The command keeps direct `click.confirm` prompts and no
  `--yes`; the shared automated prompt/exit contract is declared for `plan`, `apply`, `update`, and
  `remove`. The current arch disposition rejects binding deploy to the automated surface until a CI
  or release job runs it unattended. Trigger: an unattended deploy consumer; then the prompt and
  cancellation contract must be adopted. The cancellation-exit-code inconsistency is a separate
  candidate/lead, not a settled exception.
- **`module_config.py` direct prompts.** The manifest configurator takes an explicit
  `non_interactive` flag and returns the manifest's normalized defaults without reading stdin; it
  satisfies the same contract by a different mechanism. The enforcement gap is the hand list, not a
  current behavior divergence.
- **Auth’s `templates/quickscale_auth/account/*` pages.** The 12 top-level `templates/account/*.html`
  files are one-line allauth override shims; the real pages live under the module folder and the rule
  2/8 `account/` exception covers the vendor path.
- **Tenant admin organization immutability.** Billing is read-only; blog/CRM use
  `OrgAwareAdminMixin`; forms carries an equivalent local read-only override; listings/social are
  leaf models with no child rows, so operator reassignment is a supported correction. Trigger: a
  project-owned child model under a leaf base; then use the shared mixin or make the parent org
  immutable.
- **Composite-FK helper duplication in frozen migrations.** CRM/forms migrations carry a private
  `_add_composite_fk` with a `NOT VALID`/`VALIDATE` sequence while blog uses the shared
  `add_composite_child_fk`; the applied files are frozen from 0.89.0. New migrations must use the
  shared helper; a source check for a new private helper is a pending lead, not an active item.
- **Forms/orgs host-rendered reservations.** `/forms*` and `/orgs*` stay host-rendered under rule
  41; forms’ empty marker and the React reservation are a presentation/routing split, not a module
  contract difference.
- **Backups’ settings snapshot is a private builder over a core-owned type.** The module keeps one
  immutable view in `_settings.py`, reads every setting directly with no default, and exposes a
  private function because the snapshot type is `quickscale_core.runtime.BackupPolicySnapshot`, not a
  module-owned dataclass. Rule 42’s classmethod shape is not applicable without moving the type; no
  concrete tax was shown. Trigger: the type moves into the module or a second module copies the
  function.
- **`core-cli-module-knowledge`.** Accepted 2026-10-13; six modules are named in core/CLI
  vocabulary, and the 13th-module trigger has not fired. Rule 37’s CLI branch exceptions are
  recorded with reasons and scanned by the harness; not re-litigated. The core DR restore gate is a
  separate arch lead (§9), not a new branch of this accepted item.
- **The naming draft is not a rule.** `docs/planning/naming-conventions.md` explicitly says
  “Nothing here is decided.” Its G1–G7 observations are a census and open questions (§11), not a
  convention that members can violate.

## 9. Hand-offs

**To the technical audit (live defects or live-defect risk).**

- `readonly-admin-computed-fields` — resolved 2026-11-02 with the mixin union and the change-view
  conformance tests; linked to `notifications-admin-recipient-count`, also resolved. Source links in
  the prior-item table (§5.2).
- `webhook-unmatched-event-policy` — resolved 2026-11-02 with rule 26's ignored-event clause and the
  signed unmatched/non-email view tests; linked to `notifications-webhook-unmatched-event`, now
  fixed.
- `deploy-cancellation-exit-code` — **new standalone lead.** Five cancellation paths in
  `_deploy_steps.py:27-98` return `sys.exit(0)` and the Railway-CLI-version path at `:154-155`
  returns `sys.exit(1)`; the four automated commands return 1 through `click.Abort`. Operator
  context: a cancelled deploy can look like success, and deploy’s own paths disagree. Not a
  coherence item because deploy’s inclusion in the declared contract is open; tech should verify and
  fix or document the exception. Source: `interaction.py:17-28,93-118`;
  `_deploy_steps.py:20-155`.
- `notifications-pre-signature-db-read` — standalone watchlist lead; the pre-signature settings read
  remains a technical concern, not a confirmed coherence item.
- `notifications-validation-status` — pending candidate; no reachable shipped API lets the public
  validation error escape uncaught, so it is not a live defect on current evidence.
- `generated-email-fallback-domain` — fixed 2026-11-02 in generated production settings; no
  sibling-module rule is needed. The delta re-read the new `_configured_sender` path and found the
  fix intact.
- `tenant-admin-default-org` — fixed 2026-11-02; all 20 tenant admins share the default and the
  non-operator fail-closed path.

**To the architectural audit (structural roots).**

- `generated-contract-adoption-unverified` — the arch finding remains open at this snapshot; 70/72
  steps are non-mechanical, 0/72 declare a content check, and the new `content_check` declaration is
  shape-only. The tech finding `region-drift-hint-bulk-adopts-manual-steps` chains to it. This audit
  records gap 33 and does not duplicate the finding.
- `backups-restore-gate-env-coupling` — **new standalone lead.** `decisions.md` §Disaster Recovery
  Engine Boundary Contract says the destructive-restore gate becomes an explicit parameter on the
  restore request; `dr_engine/recovery.py:628-638` still reads the module-stemmed
  `QUICKSCALE_BACKUPS_ALLOW_RESTORE`, and `_restore.py:233-235` delegates to it. The persistence
  port and typed result types exist, so this is the remaining env coupling in the boundary. Not a
  coherence item: the root is the arch boundary and the decision is a target-state contract.
- `generated-module-branches` — linked to `generated-file-ownership-unmodeled`; resolved by
  module-declared `project_blocks` and the generic admin tag. Retained as the hand-off record.
- `notifications-anymail-wiring-split` — linked to the module-wiring-authority root; resolved.
  Retained.
- `core-cli-module-knowledge` — prior accepted; already on the watchlist
  `core-holds-module-vocabulary`.
- `readonly-admin-computed-fields` — resolved; the runtime facade’s `get_readonly_fields` now
  honors declared `readonly_fields`. Watchlist only.

**Companion lead dispositions.**

- `tenant-admin-org-selector` (tech) — consistent by design under the documented operator-only
  premise; trigger recorded in §8.
- `notifications-pre-signature-db-read` (tech) — throttle difference is consistent by design (rule
  26); the pre-signature read itself is retained as a technical watchlist lead.
- `admin-tenant-authority` (arch watchlist) — carried as the trigger on `tenant-admin-authority`; no
  new finding.
- `cli-prompt-guard-hand-list` (arch) — recorded as gap 32; current behavior conforms or is the
  documented operator exception.
- `contract-content-check-unread` (tech) — recorded as gap 33; linked to the arch finding.
- `region-drift-hint-bulk-adopts-manual-steps` (tech) — owned by the tech audit; not a sibling
  divergence and not duplicated here.
- `notifications-admin-recipient-count` and `notifications-webhook-unmatched-event` (tech) — both
  fixed; linked coherence items `readonly-admin-computed-fields` and
  `webhook-unmatched-event-policy` are resolved.

## 10. Catalogue additions and residual work

**Catalogue:** no new aspect letter. The pass used A–V; the new material fits L/R (contract steps),
J/N (CLI prompt/exit surface and its guard), and O (documentation navigation). The new populations
are recorded in §1 rather than as new aspects; a separate letter would duplicate J/L/N/O.

**Add-one-more probe (paper).** Add a layer-3 module with one routed JSON list, one publish API, one
webhook, one transactional email, one vendor secret, one scheduled command, and one tenant model.
The normal path requires a manifest (`config`, `required_modules`, `dependencies`, `derivation`,
`throttle_scopes`, and, where used, `project_blocks`/`frontend_resources`/`ci_env`), an adapter, a
package layout, a README with the five Extending subsections, `MODULE_CATALOG`/
`AUTHORITATIVE_MODULE_COUNT`, a mypy section, a `.env.example` catalog entry, and any seam/admin/CI
rows. Settled by SA320 (c): the admin/CI/compose hook is module-declared; nested vendor settings
live in the module adapter. Settled by SA324: public-read mixin shape, explicit organization,
complete RLS evidence, restricted test role. Settled by SA315/§Notifications Contract: the
post-commit sender policy. Settled by SA335: the four automated commands use the shared interaction
helper; a new prompt in one of them must be added to the guard's hand list or the list must be
replaced by discovery. Settled by SA336: a new emitted-template contract change declares its class
from the destination mapping; a new manual step from 0.90.0 must declare a content/hash check. The
remaining unresolved choice is documentation navigation: add the new module README to `docs/index.md`
only if the navigation rule is intended to cover module pages (it currently does not; module READMEs
are reached from the module table/extension guide). This is a question, not a finding, because the
population and rule differ from the `docs-content` item.

**Residual work and limits.**

- Theme TSX pages/hooks were not read line by line; the seam producer and surface tables were. A
  frontend-specific pass would be needed to close P.
- No repository test, harness, generator, build, linter, migration, or service was run. Every
  “present” in a test table is a source-inventory state, not a pass.
- The 2026-10-16 41-item census is recoverable in part from git history; 40 IDs are reconciled in
  §12 and one is not itemized in the retained index. The 25-ID 2026-10-13 table is retained below.
- Pending leads: `notifications-validation-status`; `backups-settings-snapshot-shape`;
  `cli-inert-mypy-override`; `SeamModule.app_label`; auth account-template nesting; leaf tenant admin
  org reassignment; `notifications-pre-signature-db-read`; `deploy-cancellation-exit-code`;
  `naming-prefix-boundary`; `runtime-env-names`; `backup-database-url-near-collision`;
  `backups-restore-gate-env-coupling`. None passes §0 as a confirmed item on current evidence.
- Deployment unknowns: whether any live project subscribes the Resend account to non-email/account-
  wide events; whether a non-superuser staff account exists; whether direct tenant-suite runs use
  `postgres`; whether `ADMIN_EMAIL` is set in every generated production project; whether a live
  project has a missing managed-region marker; whether a CI/release job ever runs `deploy railway`
  unattended.

## 11. Questions that would change a rule

1. **Is `quickscale deploy railway` inside the shared 0/1/2 exit-code contract, or explicitly
   exempt?** Ties to `deploy-cancellation-exit-code` and §4 J.2. If inside, route the five
   `sys.exit(0)` cancellations through one abort path and add a control; if exempt, document the
   exception so operators do not read a cancelled deploy as success.
2. **Should draft planning documents be exempt from the “every document is listed” navigation
   claim?** Ties to `planning-naming-doc-unindexed` and O.1. If not exempt, add the link; if exempt,
   update `START_HERE.md` and the check’s exclusion list.
3. **Should `QUICKSCALE_BACKUPS_ALLOW_RESTORE` become the typed restore parameter described in
   `decisions.md`, or be recorded as an accepted core env gate?** Ties to
   `backups-restore-gate-env-coupling` and C.1. Either answer is decidable; the current state is a
   target/implementation mismatch.
4. **Should `QUICKSCALE_BACKUP_DATABASE_URL` be renamed or documented as a single core-owned name,
   and are `RUNTIME_DATABASE_URL`/`RUNTIME_DB_ROLE`/`RUNTIME_DB_PASSWORD` accepted core-owned
   exceptions?** Ties to the naming draft G3/G4 and A/B.1. These are operator-facing persisted
   names, so a rename needs a migration/release note.
5. **Should the new `content_check` be consumed by status/apply now, or is declaration-only
   accepted for 0.90.0?** Ties to gap 33 and the arch finding. The answer decides whether the
   `manual` class can be verified or remains a bulk-confirm path.

## 12. Reconciliation log

**Snapshot:** `9b337c33` (v90), 2026-11-03; dirty audit deliverables excluded; prior report
`1edc5293` (last content `96421545`) read for reconciliation. No source input changed during the
audit.

**Prior index (14 IDs from the 2026-11-02 report).**

| Prior ID | 2026-11-03 entry |
|---|---|
| `generated-module-branches` | still resolved — generic admin tag, `project_blocks` regions, adapter-owned ANYMAIL re-read; no regression |
| `notifications-anymail-wiring-split` | still resolved — core base settings has only `MODULE_SETTINGS`; adapter writes `ANYMAIL` |
| `billing-feature-gate` | still resolved — shaped 401/402; prior `regressed` flag stays false |
| `billing-admin-org-filter` | still resolved — 4/4 billing tenant admins expose organization |
| `forms-tenant-isolation-evidence` | still resolved — 4/4 forms tables and member view path |
| `tenant-suite-default-role` | still resolved — forms/listings/social restrict by default |
| `crm-null-org-legacy` | still resolved — `0002` and non-null constraints; no NULL branch |
| `public-read-marker-mixins` | still resolved — two declared shapes |
| `listings-publish-org-fallback` | still resolved — required keyword-only organization |
| `stale-isolation-narratives` | still resolved — current-contract prose |
| `orgs-invitation-notification-failure` | still resolved — best-effort post-commit sender |
| `readonly-admin-computed-fields` | still resolved — mixin union plus all-8 change-view tests re-read |
| `webhook-unmatched-event-policy` | still resolved — signed ignored-event view tests re-read; rule 26 clause intact |
| `core-cli-module-knowledge` | still accepted — 12 modules; trigger not fired; rule 37 records CLI sites |

**Additional 2026-10-16 census IDs (15 recovered from git history).**

| Prior ID | 2026-11-03 entry |
|---|---|
| `cli-module-name-branches` | resolved — rule 37 records each CLI branch with a reason; harness scans membership/constants (`rules_identity.py`) |
| `startup-presence-guard-copies` | resolved — `module_settings_are_supplied()` is the one presence guard in analytics/billing/notifications/storage (re-read) |
| `throttle-rate-merge-copies` | resolved — manifest `throttle_scopes`; adapters no longer hand-merge `DEFAULT_THROTTLE_RATES` (re-read) |
| `readme-flag-coverage` | last-known resolved (2026-11-02); options present in all 12 READMEs re-checked; command/flag census not re-run |
| `api-renderer-parser-pinning` | resolved — only the blog upload view pins multipart parsers; no other module view pins renderers/parsers (source recheck) |
| `theme-retired-error-shapes` | resolved — `useApi.ts` parses only the current error shape and treats retired shapes as unshaped (source recheck) |
| `superuser-escape-spelling` | resolved — orgs’ `permissions.py` is the one predicate; module call sites go through `is_platform_operator`/`operator_access` (source recheck) |
| `adapter-restates-manifest-validation` | resolved — no `re.compile` in adapters; validation stays in the manifest engine (source recheck) |
| `command-off-refusal-and-atomic` | resolved — scheduled commands call `require_scheduled_module_enabled`; destructive flags and transaction ownership re-read |
| `theme-request-paths` | resolved — module paths come from the seam; `/orgs` literals are the documented host-rendered exception (sampled) |
| `test-ticket-ids-in-identifiers` | resolved — no SA/AF/CR ticket ids in module tests or shipped source found by the recheck |
| `test-harness-parity` | last-known resolved; not reverified (`verification: unknown`) |
| `pyproject-residue` | resolved — no module carries `[tool.mypy]`; 12/12 `--cov` targets name packages (source recheck) |
| `manifest-option-residue` | resolved — no `implies` key; retired options/settings remain declared where present (source recheck) |
| `structured-log-fields` | last-known resolved; not reverified (`verification: unknown`; review rule, sampled only) |

**Prior 2026-10-13 25-ID index (retained from the prior report; statuses are last-known).** Every
row is `verification: unknown` and excluded from current confirmed counts except
`core-cli-module-knowledge`, which was re-read and is `source-confirmed`.

| Prior ID | Status | 2026-11-03 entry |
|---|---|---|
| `module-enabled-switch` | resolved (prior; off parity still checked); no regression found | unverified (prior status retained) |
| `markdownx-shared-mount` | resolved (storage owns the shared mount) | unverified (prior status retained) |
| `tenant-authorization` | resolved (20/20 tenant admins use `TenantModelAdmin`; guards present) | unverified (prior status retained) |
| `option-schema-and-validation` | resolved (manifest schema/validation remains; the storage switch is retired) | unverified (prior status retained) |
| `unauthenticated-status-code` | resolved (was regressed; SA314 (b) makes the gate answer 401 for anonymous) | unverified (prior status retained) |
| `module-error-http-mapping` | resolved for module errors; `notifications-validation-status` remains a pending candidate | unverified (prior status retained) |
| `startup-checks-and-errors` | resolved (no literal setting-list in `checks.py`; rule 6 allows prose) | unverified (prior status retained) |
| `upward-name-references` | resolved (no runtime higher-layer references; docstring examples excluded) | unverified (prior status retained) |
| `core-cli-module-knowledge` | accepted (decision 2026-10-13; trigger not fired) | accepted (re-read; source-confirmed) |
| `manifest-declared-surface` | resolved (regression closed; the inert switch is retired) | unverified (prior status retained) |
| `http-api-shape` | resolved (billing per-page options; shared paginator) | unverified (prior status retained) |
| `throttle-attachment` | resolved (manifest `throttle_scopes`; scoped class) | unverified (prior status retained) |
| `optional-sender-guard` | resolved (forms/orgs guard per `required_modules`) | unverified (prior status retained) |
| `module-dependency-direction` | resolved (no private cross-module imports) | unverified (prior status retained) |
| `capability-collection` | resolved (`collect_capabilities`; declared hook names) | unverified (prior status retained) |
| `command-flag-conventions` | resolved (all selectors `--organization-id`) | unverified (prior status retained) |
| `dependency-spec-sources` | resolved (12/12 `--cov` package names) | unverified (prior status retained) |
| `secret-env-var-names` | resolved (vendor defaults/module stems) | unverified (prior status retained) |
| `session-and-host-names` | resolved (session keys stemmed) | unverified (prior status retained) |
| `model-basics` | resolved (harness rule 14 coverage) | unverified (prior status retained) |
| `template-folder-depth` | resolved (auth account shims are consistent by design) | unverified (prior status retained) |
| `test-file-names` | resolved (no ticket ids; `test_<subject>.py`) | unverified (prior status retained) |
| `ticket-ids-in-shipped-source` | resolved (0 found) | unverified (prior status retained) |
| `constraint-purpose-tokens` | resolved (28 constraints / 6 indexes stemmed) | unverified (prior status retained) |
| `contract-vintage-identity` | resolved (4/4 ids) | unverified (prior status retained) |

**New IDs first seen 2026-11-03:** `planning-naming-doc-unindexed`.

**Gap reconciliation:** 21, 22, 23, 25, 26, 28, 29, 30, 31 remain closed; 32–34 are new open guard
gaps. No resolved item regressed. The prior report's header SHA is stale relative to its own content
(it names `1edc5293` but its resolutions were committed in `bbdd7b67`/`d07a9718`); this report uses
`9b337c33` and records the content revision in the source basis.
