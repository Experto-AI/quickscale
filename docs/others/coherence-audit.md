# Coherence Audit — Cross-Module Conformance

Audited: `1edc52934fa89f4b43e7b85325f4417cab7fc951` (v90) · 2026-11-02 · working tree dirty (the audit-generated deliverable `docs/others/coherence-audit.md` plus the companion deliverables `docs/others/arch-audit.md`, sha256 `686168f2271c7cb126daa10fb547dbd0a9f7b90d6b7aeb9af18626c95782cb14`, and `docs/others/tech-audit.md`, sha256 `5b7075568e4b74f95496b1af4b1bf68ce9608f9b22d65eba9dfb960d8d49f2c1`; all excluded from the source basis) · visibility public · prompt: deep-coherence-audit v3 · passes: 3 · stopping reason: the counterevidence and gap pass added no new supported item or aspect beyond the two shared-contract items; theme execution, live deployment, and test/gate execution remain unassessed.

Source snapshot: source HEAD `1edc5293` (v90) with the source tree clean; the only working-tree changes are this audit-generated deliverable and the two companion deliverables above, excluded from the source basis. No staged or untracked source. Generated artifacts (`.coverage`, `coverage.json`, `htmlcov/`, caches, per-module `.venv/`) are excluded. The prior coherence report at `82ff3e7d` was read for reconciliation; its last content revision is `cd22d5de` (2026-10-29), so its header SHA is stale relative to its own resolutions. The delta `82ff3e7d..HEAD` is 192 commits (153 non-merge); `cd22d5de..HEAD` is 132 commits. Cite items by slug, proposals as “coherence proposal N”, and enforcement gaps as “coherence gap N”.

## 1. Orientation and coverage

QuickScale is a Python 3.14 / Django 6.0 project generator and first-party-module platform. The comparable population is **12 modules** under `quickscale_modules/`, which share one declared extension, wiring, model, command, test, packaging, and documentation contract. Host code that names or renders them — `quickscale_core`, `quickscale_cli`, `scripts/`, generator templates, and the theme — is outside the module population but is in scope where it carries a member contract. Deployment realities: generated Django projects on PostgreSQL 18 with FORCE RLS under a `NOSUPERUSER`/`NOBYPASSRLS` runtime role; the maintainer monorepo and its gates; module standalone test runs; and `showcase_react`.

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
| `generator-templates` | active, partial | core templates that emit project files; `project_blocks`, `frontend_resources`, `ci_env` rendered |
| `frontend-theme` | active, partial | seam producer and module-surface tables read; TSX not executed |
| `scripts-gates` | active, sampled | module-conventions, isolation, integration, coverage, migration-freeze, publish helpers |

**Contexts and compatibility promises.** Supported runtime is Python 3.14 / Django 6.0.8 / PostgreSQL 18. Modules promise coordinated 0.90.0 versions (`VERSION`, all 12 `module.yml`, all 12 package `__version__`, all 12 `pyproject.toml`, all three package `pyproject.toml`s). Module migration history is frozen from 0.89.0; applied migration files are append-only. Generated projects are user-owned after generation with a managed-file subset; the theme is user-owned. No rolling-deploy, downgrade, or permanent-backcompat promise is made beyond the declared contract vintages and `project_contract.yml` steps.

**Shared namespaces swept.** Settings and environment names (`QUICKSCALE_<MODULE>_*`, vendor defaults, `*_ENV_VAR`); app labels (`quickscale_<module>`); URL namespaces and mount prefixes; template/static folders; email-template keys (`quickscale_<module>.<purpose>`); cache/session keys; analytics events; removal-obligation names; DRF throttle scopes; constraint/index names; reverse accessors; management command names; host route `home`; webhook event ids; generated-template module branches; `project_blocks` marker regions; `ci_env` environments; `frontend_resources` path/type names.

**Declared rules and enforcement.** `docs/technical/module_conventions.md` rules 1–50 (parsed by `scripts/module_conventions/registry.py`; covered/open/delegated partition); `module_architecture.md` §Module Wiring Authority; `module-extension.md` §Standard Documentation Contract; `organizations.md` §Admin Panel Contract; `decisions.md` §Fail-Hard Principle, §Multi-tenant SaaS Architecture, §Notifications Contract, §Backup Artifact Format, §Generated Production Deployment Contract; `validation_policy.md` §Testing Standards; `migration_upgrade_path.md` §Count to watch. Checks were **inspected, not run**: an inspected test is not a passed test, and every check state below is `observed-in-source` or `proposed`. “Source-confirmed” below means the cited source and its guard were re-read in this pass; no test, harness, build, or gate was executed.

**Reference members.** Blog and listings for public-read context; billing and notifications for webhooks and vendor settings; CRM and forms for tenant isolation; backups and orgs for commands. For the new shared-admin item, notifications’ `NotificationSettingsAdmin` is the correct `_extra_readonly_fields` reference and billing’s read-only admins are the no-computed-field reference. Completeness or recency is not law.

**Delta and prior state.** `82ff3e7d..HEAD` contains 192 commits (153 non-merge). The source delta after the prior report’s last content revision `cd22d5de` is largely the 0.90.0 version bump plus the website-migration rename, the orgs manifest version, generated CI/test templates, `project_contract.yml` steps, and `development_commands.py`; no module model/view/service semantics changed after `cd22d5de`. The prior report’s 12-item index, its 25-ID 2026-10-13 reconciliation, and the 15 additional IDs recovered from the 2026-10-16 census are reconciled in §12. The 2026-10-16 census claims 41 IDs; 40 are recoverable from the retained history and one is not itemized there.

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
| readonly-admin-classes | M admin test coverage | active | partial: source inventory; change-view tests not run |
| inbound-webhooks | H signature/replay/response | active | complete for source paths |
| inbound-webhooks | S delivery/retry semantics | active | complete for source paths; live provider policy unknown |
| tenant-admin-classes | E operator authority | active | complete |
| settings-snapshots | B snapshot shape | active | complete |
| generator-templates | L/O generated output | active | partial: templates and manifest declarations read; output not regenerated |
| frontend-theme | P | active | partial: seam and hook consumers read; TSX not executed |

**Excluded / unknown.** The theme TSX was not read line by line; no live generated project was inspected; no repository test, generator, build, linter, migration, or service was run. Deployment configuration (production `WEB_CONCURRENCY`, actual env values, whether a live project uses any module, whether the Resend account subscribes to account-wide or non-email events) is unknown. Companion-audit contents are excluded from the source basis; their leads are dispositioned in §9.

## 2. Machine-readable index

```yaml
schema: coherence-audit/v2
prompt: deep-coherence-audit/v3
audited: "1edc52934fa89f4b43e7b85325f4417cab7fc951"
snapshot_basis: "HEAD 1edc5293 (v90) + dirty companion docs/others/arch-audit.md (686168f2…) and docs/others/tech-audit.md (5b707556…), excluded; no staged/untracked source; generated artifacts excluded"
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
  - {population: readonly-admin-classes, aspect: M, activation: active, coverage: partial}
  - {population: inbound-webhooks, aspect: H, activation: active, coverage: complete}
  - {population: inbound-webhooks, aspect: S, activation: active, coverage: complete}
  - {population: tenant-admin-classes, aspect: E, activation: active, coverage: complete}
  - {population: settings-snapshots, aspect: B, activation: active, coverage: complete}
  - {population: generator-templates, aspect: L, activation: active, coverage: partial}
items:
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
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
    last_verified: "2026-11-02"
  - id: readonly-admin-computed-fields
    kind: rule-violation
    status: open
    verification: confirmed
    aspect: E
    cost: [defect, tax]
    population: readonly-admin-classes
    members_affected: [notification-message-admin]
    rule_ref: "ReadOnlyAdminMixin contract (runtime/admin.py:20-54); Django admin readonly_fields convention"
    check: {kind: conformance, state: proposed, model: contract-based}
    handoff: [tech]
    first_seen: "2026-11-02"
    last_verified: "2026-11-02"
  - id: webhook-unmatched-event-policy
    kind: drift
    status: open
    verification: confirmed
    aspect: H
    cost: [defect, ambiguity]
    population: inbound-webhooks
    members_affected: [notifications-resend-webhook]
    rule_ref: "module_conventions rule 26; proposed ignored-event clause"
    check: {kind: conformance, state: proposed, model: contract-based}
    handoff: [tech]
    first_seen: "2026-11-02"
    last_verified: "2026-11-02"
prior_census:
  - {id: cli-module-name-branches, status: resolved, verification: source-confirmed, last_verified: "2026-11-02"}
  - {id: startup-presence-guard-copies, status: resolved, verification: source-confirmed, last_verified: "2026-11-02"}
  - {id: throttle-rate-merge-copies, status: resolved, verification: source-confirmed, last_verified: "2026-11-02"}
  - {id: readme-flag-coverage, status: resolved, verification: source-confirmed, last_verified: "2026-11-02"}
  - {id: api-renderer-parser-pinning, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: theme-retired-error-shapes, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: superuser-escape-spelling, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: adapter-restates-manifest-validation, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: command-off-refusal-and-atomic, status: resolved, verification: unknown, last_verified: "2026-10-17"}
  - {id: theme-request-paths, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: test-ticket-ids-in-identifiers, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: test-harness-parity, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: pyproject-residue, status: resolved, verification: unknown, last_verified: "2026-10-16"}
  - {id: manifest-option-residue, status: resolved, verification: unknown, last_verified: "2026-10-17"}
  - {id: structured-log-fields, status: resolved, verification: unknown, last_verified: "2026-10-16"}
gaps:
  - {id: 21, rule: 17, state: closed, last_verified: "2026-10-25"}
  - {id: 22, rule: 37, state: closed, last_verified: "2026-10-26"}
  - {id: 23, rule: 19, state: closed, last_verified: "2026-10-29"}
  - {id: 25, rule: 9, state: closed, last_verified: "2026-10-26"}
  - {id: 26, rule: 30, state: closed, last_verified: "2026-10-26"}
  - {id: 28, rule: 11, state: closed, last_verified: "2026-10-29"}
  - {id: 29, rule: 23, state: closed, last_verified: "2026-10-29"}
  - {id: 30, rule: readonly-admin-computed-fields, state: open, evidence: observed-in-source, last_verified: "2026-11-02"}
  - {id: 31, rule: webhook-unmatched-event-policy, state: open, evidence: observed-in-source, last_verified: "2026-11-02"}
```

`prior_census` is an additive v2 list for the 15 recovered 2026-10-16 IDs; it is separate from the 14 current `items`, and its `verification: unknown` entries are excluded from the current confirmed counts.

## 3. Summary table

Current confirmed open items: **2** (`readonly-admin-computed-fields`, `webhook-unmatched-event-policy`). Prior accepted: **1** (`core-cli-module-knowledge`). Prior items source-confirmed resolved: **11**. Additional 2026-10-16 census IDs: **15** (4 source-confirmed; 11 retain last-known `resolved` with `verification: unknown`). Pending candidates/questions: **8 candidates and 3 questions** (listed in §5.4 and §11); none is counted as an item. Open enforcement gaps: **2** (gaps 30–31); prior gaps 21, 22, 23, 25, 26, 28, and 29 remain closed. Cost-class totals for the 2 open items (overlapping): defect 2, ambiguity 1, tax 1, collision 0; unique confirmed open-item total: **2**.

| ID | Kind | Aspect / population | Cost | Affected / applicable | Status | Verification / confidence |
|---|---|---|---|---|---|---|
| `webhook-unmatched-event-policy` | drift | H / `inbound-webhooks` | defect, ambiguity | notifications / 2 | open | confirmed · high (source); exposure medium |
| `readonly-admin-computed-fields` | rule-violation | E / `readonly-admin-classes` | defect, tax | notifications / 8 | open | confirmed · high |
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

**Leading item.** `webhook-unmatched-event-policy` leads because a correctly signed but locally unmatched provider event can be retried until the provider disables the endpoint, which would stop all delivery-status tracking; the admin defect is equally real but affects one operator page.

**Count boundary.** The 25-ID 2026-10-13 table in §12 is historical: its statuses are last-known and are not counted among the 11 source-confirmed current items. One of the 2026-10-16 census’s nominal 41 IDs is not itemized in the retained index and remains unverified; the 40 recovered IDs are reconciled in §12.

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

**Already consistent (keep):** 12/12 modules have `QUICKSCALE_<MODULE>_ENABLED`, a manifest default for every mutable option, and a settings check registered from `ready()`. 12/12 adapters route through `build_generic_manifest_spec`; no adapter carries an `apps` literal. 4/4 `contract_vintage` declarations carry an `sa<NNN>-<slug>` id and a `minimum`. The bundled manifests match source byte-for-byte.

**Items:** `notifications-anymail-wiring-split` (resolved). No open item.

**Unknowns / exceptions:** A blank `MEDIA_URL` fails closed in the storage helper instead of falling back to a code literal. The `settings-snapshots` shape is discussed in §8.

### C — Dependencies, layering, vocabulary ownership

**Table C.1 — cross-module imports and named references (12 modules).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Layer-respecting imports | 12/12 | no module imports a higher layer; same-layer direction acyclic | `quickscale_modules/*/src/**/*.py`; layer table `module_conventions.md:153-172` | present |
| Declared requirements cover imports | 12/12 | `required_modules` covers every imported first-party module | `*/module.yml`; import scan | present |
| Core/CLI module-specific vocabulary | 6/12 modules named | `contracts/module_options.py`, `manifest/social_manifest.py`, CLI next-steps/gitignore sites | rule 37's recorded exceptions; `AUTHORITATIVE_MODULE_COUNT = 12` | accepted exception |
| Private-name imports across modules | 0 shipped source | only public surfaces / capabilities | import scan; harness rule 4 | present |
| CLI module-name sites recorded in rule 37 | 5 next-step names + storage/auth/backups exceptions | each carries a written reason; harness scans equality, membership, and constants | `rules_identity.py` `RULE_37_ALLOWED_BRANCHES`; `cli-module-name-branches` census entry | source-confirmed |

**Already consistent (keep):** no shipped module source imports another module’s private name; layer direction is one-way; `required_modules` includes every imported module. Docstring examples in orgs name higher-layer modules but are not runtime references.

**Items:** `generated-module-branches` (resolved), `notifications-anymail-wiring-split` (resolved). Prior accepted `core-cli-module-knowledge`.

**Unknowns / exceptions:** `core-cli-module-knowledge` remains accepted under the 2026-10-13 decision; trigger is a 13th module or a new module-named apply step. `AUTHORITATIVE_MODULE_COUNT` remains 12 and `social_manifest.py` remains 512 lines.

### D — Public surface and semantic contracts

**Table D.1 — service surface (12 modules).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| `services.py` with `__all__` and `is_enabled` | 12/12 | public surface is the declared list; keyword-only functions after at most one subject | `*/services.py`; harness rules 4, 23 | present |
| Error base | 10 modules with an error surface | `<Module>Error` base; analytics/forms no errors; backups re-exports core `BackupError` | `*/exceptions.py`; `core/runtime` | present |
| Write service requires explicit organization | blog, listings | blog `create_published_post_from_payload(*, author, organization)`; listings `create_published_listing_from_payload(payload, *, organization)` with no fallback | `blog/services.py:362-367`; `listings/services.py:68-82` | present |
| Public validation error without status mapping | notifications | `NotificationValidationError` / `NotificationTemplateError` in `__all__`; no `status_code`/`default_code` (pending candidate) | `notifications/exceptions.py:45-51`; `services.py:68-69` | unknown |

**Already consistent (keep):** all 12 service surfaces define `__all__`; public functions take keyword-only parameters after at most one leading subject; no inspected public service returns `None`/`False` to signal failure. Billing’s public exception subclasses and the notifications webhook/configuration classes declare `status_code`/`default_code`; blog/listings validation errors are caught by their views and mapped to 400. The notifications validation/template subclasses do not, which is the pending candidate above.

**Items:** none open — `listings-publish-org-fallback` resolved 2026-10-29. Pending candidate: `notifications-validation-status`.

### E/H — Authorization, API shape, public read, admin

**Table E/H.1 — public-read declarations and tenant admin surfaces.**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Public-read mixin primes tenant context | blog, listings | `BlogPublicReadMixin(PublicSystemOrgReadMixin)`, `ListingsPublicReadMixin(PublicSystemOrgReadMixin)` | `blog/views.py:240`; `listings/views.py:109` | present |
| No-DB public-read marker | billing (6 pages), forms (1 page) | `BillingPublicReadMixin(PublicReadPresentationMixin)` and `FormPagePublicReadMixin(PublicReadPresentationMixin)` declare the no-tenant-read shape | `billing/views.py:430-440`; `forms/views.py:678-685`; `orgs/public_context.py` | present |
| Tenant admin uses `TenantModelAdmin` | 20/20 | all tenant-model admins | §G table; harness rule 13 | present |
| Tenant admin exposes organization list filter | 20/20 | every tenant admin lists it; forms uses `OrganizationListFilter`; billing’s four since SA314 (b) | `billing/admin.py:47-122`; `forms/admin.py:26-43`; `organizations.md:635` | present |
| Tenant admin organization immutable on change | billing read-only; blog/crm shared mixin; forms local override; listings/social editable leaves | see §8 | `orgs/admin.py:425-560`; `forms/admin.py:71-78,170-177` | consistent by design, trigger noted |
| Public JSON error shape | billing/CRM/forms/blog/listings/orgs | one handler; module errors carry status/code where API-facing | `module_conventions.md:217-252` | present |
| Published gate decorator error shape | billing `require_org_feature`; orgs `require_org_role` is HTML-only | one declared-error shape (`401` anonymous, `402` `feature_not_available`); the HTML gate’s blank `403` is the recorded exception | `billing/_settings.py:217-270`; `orgs/permissions.py:76-98`; rule 9 harness | present |
| Inbound webhook throttle | billing, notifications | empty throttle classes; signature is authentication | `billing/views.py:543-560`; `notifications/views.py:14-31`; rule 26 | present |
| Read-only admin computed fields | billing (no computed fields), notifications `NotificationSettingsAdmin` (`_extra`), notifications `NotificationMessageAdmin` (class `readonly_fields`) | one of three shapes uses the mixin’s extension point; `recipient_count` is ignored by `get_readonly_fields` | §E/H.2; `runtime/admin.py:47-54`; `notifications/admin.py:161-236` | **open** |
| Inbound webhook unmatched-event policy | billing ignores unknown event types; notifications raises 400 for unmatched/non-email events | two policies for the same “verified but not locally actionable” state | §H.2; `billing/_webhooks.py:80-126`; `notifications/_webhooks.py:176-223`; `notifications/services.py:287-312` | **open** |

**Table E/H.2 — read-only admin classes (8) and computed fields.**

| Member | Base | Computed field in fieldsets | Extension point | Effective read-only set includes it? |
|---|---|---|---|---|
| `CreditBalanceAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `CreditTransactionAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `SubscriptionAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `PurchaseCheckoutAdmin` | `ReadOnlyAdminMixin, TenantModelAdmin` | none | none | n/a |
| `WebhookEventAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | none | none | n/a |
| `NotificationSettingsAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | `authoritative_source_notice`, `secret_storage_notice`, `webhook_notice` | `_extra_readonly_fields` | yes |
| `NotificationMessageAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | `recipient_count` | class `readonly_fields` | **no** |
| `NotificationDeliveryAdmin` | `ReadOnlyAdminMixin, ModelAdmin` | none | class `readonly_fields` (all model fields) | yes by model fields |

The mixin returns `[*model_fields, *_extra_readonly_fields]` and ignores the class’s `readonly_fields` (`quickscale_core/src/quickscale_core/runtime/admin.py:47-54`). For `NotificationMessageAdmin`, `recipient_count` is in `fieldsets` (`notifications/admin.py:206`) and in the declared class `readonly_fields` (`:179-197`), but not in the returned set; Django builds an editable form field for it and the change view raises `FieldError: Unknown field(s) (recipient_count)`. The independent technical audit records the same defect as `notifications-admin-recipient-count`; this audit keeps the shared-contract rule because the mixin is the population’s one extension point.

**Table H.2 — inbound webhook policy (2).**

| Variant | Billing (Stripe) | Notifications (Resend) |
|---|---|---|
| Signature | Stripe SDK `construct_event` | Svix HMAC, timestamp window |
| Replay key | `WebhookEvent.stripe_event_id` | event idempotency key from Svix id + event fields |
| Accepted/duplicate response | `200 {"status":"accepted","duplicate":bool}` | same |
| Malformed payload | `400` `webhook_payload_invalid` | `400` `webhook_payload_invalid` |
| Correctly signed event with no local match | unknown event type → `processing_status = "ignored"`, persisted `processed=True`, `200` returned | missing `email_id`/recipient or no matching `NotificationDelivery` → `NotificationWebhookError` → `400` |
| Consequence | provider sees success and stops retrying | provider retries; repeated non-2xx can disable the endpoint |

**Change and failure probes (source walkthroughs).**

| Population | Scenario / context | Peer outcomes | Rule / item / unknown |
|---|---|---|---|
| `inbound-webhooks` | provider delivers a correctly signed event with no local record | billing ignores an unknown type and answers 200; notifications raises 400 (`email_id`/delivery mismatch) | item 1; rule 26 extension; live subscription set unknown |
| `inbound-webhooks` | provider redelivers a duplicate event | both answer 200 with `duplicate: true` from a unique replay key | rule 26; present |
| `inbound-webhooks` | signature or JSON is invalid | both answer 400 `webhook_signature_invalid`/`webhook_payload_invalid`; no write | rule 26; present |
| `readonly-admin-classes` | staff opens a change view with a computed field in `fieldsets` | `NotificationSettingsAdmin` returns 200; `NotificationMessageAdmin` raises `FieldError` for `recipient_count` | item 2; no run, source + Django behavior |
| `tenant-admin-classes` | fresh superuser with no selected organization | all 20 return an empty changelist (fail-closed) | technical `tenant-admin-default-org`; not a sibling item |
| `settings-snapshots` | a new module needs one immutable settings view | four modules use a `from_settings()` classmethod; backups uses a private builder over the core-owned `BackupPolicySnapshot` | §8; no concrete tax, trigger recorded |
| `generator-templates` | a new module adds an admin shortcut or CI target | module declares `project_blocks`/its own template; core renders a generic region and names no module | `generated-module-branches` resolved; rule 37 harness |
| `modules` | add a new layer-3 module using the docs/templates | open decisions reduce to the webhook unmatched policy and the read-only admin extension point | §10 add-one-more probe |

**Already consistent (keep):** every module page/API declares a guard; `is_staff` appears only in analytics’ traffic filter and orgs’ operator paths; org-role checks go through `user_has_org_role`/`HasOrgRole`; webhooks are signature-verified and share the accepted/duplicate body. The webhook empty throttle is consistent by design (rule 26). The billing/notifications signature and replay contracts otherwise match.

**Items:** `readonly-admin-computed-fields` (open), `webhook-unmatched-event-policy` (open); `public-read-marker-mixins` and `billing-feature-gate` resolved.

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

**Already consistent (keep):** user-FK on_delete and tenant markers. Tenant-scoped relations are NOT NULL with no compatibility branch.

**Items:** none open — `crm-null-org-legacy` resolved 2026-10-29.

### J — Commands and jobs

**Table J.1 — flag census (16 public commands).**

| Flag duty (rule 17) | Members | Evidence | State |
|---|---|---|---|
| Operator-scheduled → `--trigger` default `manual` | backups create/prune; forms anonymize | command `add_arguments`; README Operations | present |
| Deletes / anonymizes / overwrites → `--dry-run` | backups prune/restore/sync_media/pin/dr_adapter_call; billing reconcile; forms anonymize; orgs promote/purge | command flags | present |
| Cross-tenant delete → `--confirm` | backups restore; orgs purge | command flags | present |
| Org selector `--organization-id <uuid>` | billing reconcile; orgs purge (slug preflight beside it) | command flags | present |
| `--format` / `--org` / `--scheduled` spellings | 0 | flag census | present |
| Machine output `--json` | backups, billing, forms, orgs where machine output exists | command flags; README | present |
| Destructive operation chosen from a computed name | backups `pin` dispatches `ADAPTER_FUNCTIONS[operation]`; DR bridge same | gap 21 | present (computed dispatch requires `--dry-run`) |

**Already consistent (keep):** all commands subclass `BaseCommand`, use `self.stdout`/`self.stderr`/`self.style`, raise `CommandError` for expected failure, and the scheduled commands call `require_scheduled_module_enabled` before work. No `print`/`sys.exit` found. The org selector spelling is uniform after the prior fix.

**Items / gaps:** gap 21 is closed; no new command item.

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

**Already consistent (keep):** 12/12 module layouts, versions, pyprojects, bundled manifests, and migration freeze. `quickscale_modules/*/` contains no placeholder directory without `module.yml`. The four contract vintages all carry ids.

**Items:** `generated-module-branches` (resolved), `notifications-anymail-wiring-split` (resolved).

**Unknowns / exceptions:** `docker-compose.yml` is U1 with a managed `project_blocks` region; the `sa320c-project-blocks` step covers existing projects. The admin index templates are U3 user-owned; the CI/Makefile are U1 user-owned. The generated regions are the only managed portion.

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

**Already consistent (keep):** 12/12 modules ship `test_apps.py`, `test_services.py`, and `test_migrations.py` where they have models; 6/6 tenant modules ship `test_isolation.py` and `test_rls_boundary.py`; conftest hooks come from `quickscale_core.testing.pytest_plugin`; test names carry no ticket ids. The integration gate runs module suites through `provision_ci_postgres.sh --profile restricted`.

**Items:** `forms-tenant-isolation-evidence`, `tenant-suite-default-role`, `stale-isolation-narratives` all resolved.

**Unknowns:** test bodies were not run; the coverage claim is a source inventory, not a pass. The new admin item has no change-view test; the new webhook item has no signed unmatched-event test. Both are recorded as gaps 30–31.

### O — Documentation and convention governance

**Table O.1 — README and rule-document conformance (12 READMEs).**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Required headings in order | 12/12 | Overview, Configuration, Public surface, URLs, Management commands, Operations, Extending | `*/README.md`; harness rule 38 | present |
| Every option key / command / flag named | 12/12 | all found | README/options/commands census | present |
| Extending section covers the five standard items | 12/12 | each answers What QuickScale owns / What the project owns / Update-safe customizations / Structured extension points / Upgrade expectations as `###` subsections | `module-extension.md:356-380`; all `## Extending` sections; harness rule 38 | present |
| Release stamps in module error strings | 12/12 | none | `*/src/**/*.py`; harness rule 29 | present |
| Isolation-test narratives describe current state | 6/6 current | CRM and social describe the enforced isolation contract; the shared assertion helper names isolation, not a gap | `*/tests/test_isolation.py`; `tests_shared/isolation.py` | present |
| Docs links resolve | 12/12 module READMEs; docs tree | no broken link found in the inspected set | relative-link scan | present |

**Already consistent (keep):** README outline, option/command coverage, no versioned headings, no ticket ids in shipped source, and rule documents are discoverable from `module-extension.md`/`START_HERE.md`.

**Items:** `stale-isolation-narratives` resolved.

### P — Frontend and client

**Table P.1 — module surfaces.**

| Variant | Members | Effective value | Evidence | State |
|---|---|---|---|---|
| Seam-generated module flags/paths | all shipped modules except orgs | generated from `MODULE_CATALOG`/seam tables; orgs reports mode separately | `runtime/seam.py:60-270`; `frontend.md:262-284` | present |
| Module-declared React shell routes | blog, crm, listings | `spa_routes` in manifest `derivation`; rendered by `apply` | `*/module.yml`; rule 41 | present |
| Host-rendered reservations | orgs `/orgs*`; forms `/forms*`; social `/social*` | stated rule 41 exceptions | `runtime/urls.py:63-111`; `frontend.md` | present |
| `frontend_resources` declarations | billing, crm, forms, orgs, social | paths/payload types rendered into managed `quickscaleSeam.hooks.ts`; blog/listings are launcher pages without API resources | `*/module.yml`; `loader_frontend.py`; `runtime/seam.py:474-548` | present |
| Module-specific admin/CI branches in generated templates | none unrecorded | managed `project_blocks` regions; `quickscale_admin` tag; notifications adapter | generator templates | resolved |

**Already consistent (keep):** no module ships TSX; the theme owns presentation; the seam and validator keys are generated from the shipped set; the 404 hint’s auth/billing path tests are diagnostics allowed by rule 41. The theme TSX was not read line by line; this is partial coverage, not a clean sweep.

**Unknowns:** Vite proxy duplication and the unhashed-filename convention are known frontend gaps (`frontend.md:314-321`), not re-audited here.

### F/S — write effects and notification senders

**Table F/S.1 — senders through notifications (2 modules).**

| Sender | Effect timing | Failure handling | Result on failure | Evidence | State |
|---|---|---|---|---|---|
| forms submission notification | `transaction.on_commit` after the submission write | catches `NotificationsError`; logs warning; submission remains | non-fatal; submission status unchanged | `forms/_email.py:105-121` | present |
| orgs invitation notification | `transaction.on_commit` after the invitation write | catches `NotificationsError`; reads the dispatched message status; logs and surfaces | non-fatal; the invitation remains; status/warning reports the failure | `orgs/views.py:203,244-275,403-409,505-512` | present |
| billing vendor checkout creation | before the local reservation write (exempt from rule 21) | provider error mapped to a billing error | local state not committed as paid | `billing/_checkout.py`; rule 21 | present |
| social cache purge | `transaction.on_commit` after the model write | `delete_many`; no cross-module sender | cache invalidated after commit | `social/models.py:148-158` | present |

**Already consistent (keep):** forms, billing, CRM’s stage seeding, social cache invalidation, and orgs’ invitation all schedule post-write effects with `transaction.on_commit`; every notification sender now follows one post-commit failure policy (item 15, resolved 2026-10-27).

### I/K/N/R/S/T/U/V — remaining aspects

**Table X.1 — sampled cross-cutting observations.**

| Aspect | Variant | Members / count | Evidence | State |
|---|---|---|---|---|
| I outbound integrations | vendor clients constructed locally; provider errors translated in-module | billing Stripe, notifications Anymail, analytics PostHog, storage boto3, backups boto3 (5 clients) | `*/services.py`, `_stripe_client.py`, `_delivery.py`, `storage/_helpers.py` | partial: no shared timeout/retry budget policy is declared |
| K observability | package-derived logger names; split files use the facade channel | 12/12; 5 split-file examples | `billing/services.py:89`; `_subscription_mutations.py:52`; `forms/_email.py:27`; `blog/_anonymization.py:26`; `notifications/_delivery.py:33` | present, sampled |
| N tooling | module pyprojects share template; root mypy sections; CLI inert override | 12/12 pyprojects; 12/12 mypy sections; 1 inert CLI override | `*/pyproject.toml`; `mypy.ini`; `quickscale_cli/pyproject.toml` | partial: harness not run; inert override is a pending lead |
| R compatibility | contract-vintage ids; migration freeze; project steps | 4/4 vintages; 10/10 model-bearing module `0001_initial`; `project_contract.yml` | `*/module.yml`; `scripts/migration_hashes.json`; `data/project_contract.yml` | present; no mixed-version exercise |
| S asynchronous/delivery | webhook dedupe; on-commit effects | billing + notifications webhooks; 2 senders; social cache | §E/H.2, §F/S.1 | partial: unmatched-event policy is item 2; live delivery unassessed |
| T runtime lifetime | no shared pool/worker policy in module code | 12/12 | module source scan | unknown: deployment capacity not inspected |
| U build/release | versions/pyprojects aligned; no build run | 12/12 + 3 packages | `VERSION`; `*/pyproject.toml` | partial |
| V data lifecycle | personal-data declarations and removal obligations | auth, orgs, billing, blog, crm, forms, notifications, backups | `*/apps.py`; `orgs/_personal_data.py` | partial: restore/retention not exercised |

**Already consistent or inert (no qualifying item):**

- **K observability:** module loggers are package-derived; split files log on their facade channel (billing `services`, forms `views`, blog `apps`, notifications `services`, orgs `debug_views`). No equal-name/different-unit telemetry collision found. Sampled only.
- **N tooling:** module pyprojects share the template; root mypy sections exist for all 12; `quickscale_cli/pyproject.toml` still carries an inert `[[tool.mypy.overrides]]` (root `mypy.ini` wins) — a low-cost candidate, not counted as a confirmed item because no runtime/contract cost was demonstrated.
- **R compatibility:** 4/4 contract vintages have ids; migration-freeze manifest matches shipped migrations; the project contract carries the SA320/SA321/SA327/SA318 steps. Not exercised.
- **S asynchronous/delivery:** billing/notifications webhook dedupe paths are unique-key based; forms/orgs `on_commit` effects were traced; the unmatched-event policy is item 2. No broker/queue surface found.
- **T runtime lifetime:** no shared pool/worker policy in module code; not exercised. Unknown deployment capacity.
- **U build/release:** versions and package metadata are aligned; no build, wheel, publish, or provenance check was run. The prior release-gate/version watchlists remain outside this audit.
- **V data lifecycle:** personal-data declarations and removal obligations were read for auth, orgs, billing, blog, crm, forms, notifications, backups; no new missing declaration found. Backup/restore and live retention behavior were not exercised; the structural concern is on the arch watchlist (`tenant-removal-coverage`).

## 5. Coherence items

### 1. `webhook-unmatched-event-policy` — two verified webhooks disagree on locally unmatched events

- **ID / kind / status:** `webhook-unmatched-event-policy` · `drift` · `open`.
- **Aspect / population / context:** H (secondary S) · `inbound-webhooks` · 2/2 inspected; supported context is a provider account that sends events the module does not own (account-wide email events, non-email events, or an event for a deleted delivery).
- **Table / evidence:** §H.2.
  - Billing’s `_process_verified_stripe_event` initializes `processing_status = "ignored"`, routes an unknown `event_type` to the `else` branch (`billing/_webhooks.py:80,125-126`), persists `processed=True`, and returns `StripeWebhookResult`; the view answers `200 {"status": "accepted", "duplicate": false}` (`billing/views.py:543-560`).
  - Notifications’ `_extract_webhook_event_fields` raises `NotificationWebhookError` when `data.email_id` or a recipient is absent (`notifications/_webhooks.py:176-203`); `_resolve_webhook_delivery` raises the same error when no `NotificationDelivery` matches (`:206-223`); `ingest_webhook_event` does not catch it (`services.py:311-312`); the view lets the one handler render `400 webhook_payload_invalid` (`views.py:28-36`).
  - Rule 26 declares the accepted/duplicate and `webhook_payload_invalid` responses but does not say which side of that line a correctly signed, well-formed event with no local record belongs on (`module_conventions.md:590-602`).
- **Difference and cost:** **defect / ambiguity.** A Resend account-wide or non-email event is acknowledged by billing’s pattern but refused by notifications; Resend retries the refusal and can eventually disable the endpoint, losing all delivery-status tracking. A project author copying one webhook as the reference learns the opposite policy from the other.
- **Declared rule:** rule 26’s signature/replay/response contract; no declared unmatched-event clause. The technical audit’s `notifications-webhook-unmatched-event` records the live defect; this item records the sibling divergence and the missing rule.
- **Options:** (a) Notifications acknowledges a verified, well-formed event with no local record as `200 {"status":"ignored"}` and records no delivery event (billing’s outcome, different body); (b) use the shared `{"status":"accepted","duplicate":false}` body and record an ignored provider event; (c) keep `400` and document that the Resend account must subscribe only to module-sent `email.*` events (rejected: provider retries and account-wide mail are supported).
- **Recommended rule:** *coherence proposal 16* — After signature verification, an inbound webhook acknowledges a well-formed event it does not locally track with `2xx` and a stable ignored/accepted body; it must not retry-refuse it. `400` remains for a bad signature, malformed payload, or a missing required field of an event the module claims to track. A module may record the ignored event, but must not invent a delivery or other local state for it.
- **Enforcement:** proposed conformance test for every `inbound-webhooks` member: a signed unmatched event and a signed non-email event answer `2xx` with no delivery side effect; a bad signature and a malformed tracked event stay `400`. Existing accepted/duplicate tests are the positive controls; the current notifications behavior is the rejecting control. Evidence state: `proposed`.
- **Migration / acceptance:** notifications only; no schema change if ignored events are not recorded; if an ignored-event row is added, it is additive. Rollback by restoring the prior branch. Acceptance: a signed `contact.created` and a signed `email.*` with an unknown id both answer `2xx`; a bad signature stays `400`. Responsibility: notifications owner; no new role.
- **Confidence / hand-off:** high on code and the sibling difference; medium on live exposure because the Resend subscription set is a deployment value. Hand-off: tech (`notifications-webhook-unmatched-event`).

### 2. `readonly-admin-computed-fields` — one read-only admin uses the extension point the shared mixin ignores

- **ID / kind / status:** `readonly-admin-computed-fields` · `rule-violation` · `open`.
- **Aspect / population / context:** E (secondary M) · `readonly-admin-classes` · 8/8 inspected; 1 affected. Context: any staff operator opening the notifications message change view.
- **Table / evidence:** §E/H.2.
  - The shared mixin’s contract says “every model field is shown read-only (plus the subclass’s `_extra_readonly_fields`)” and its `get_readonly_fields` returns `[*model_fields, *self._extra_readonly_fields]` (`quickscale_core/src/quickscale_core/runtime/admin.py:20-54`).
  - `NotificationSettingsAdmin` follows it: the three notice callables are in `_extra_readonly_fields` (`notifications/admin.py:62-70`).
  - `NotificationMessageAdmin` declares `recipient_count` in class `readonly_fields` (`:179-197`) and `fieldsets` (`:206`), but has no `_extra_readonly_fields`. The mixin returns only model fields; Django builds an editable form field for `recipient_count` and raises `FieldError: Unknown field(s) (recipient_count)` on the change view. The technical audit independently records this as `notifications-admin-recipient-count`.
  - `NotificationDeliveryAdmin`’s class `readonly_fields` contains only model fields, so it is accidentally equivalent.
- **Difference and cost:** **defect / tax.** The notifications message change view is broken for every staff operator; the failure is masked by the list view (which calls `recipient_count` directly) and by the core mixin test, which only exercises `_extra_readonly_fields`. A new `ReadOnlyAdminMixin` author must know that class `readonly_fields` is ignored, even though Django’s admin convention says otherwise.
- **Declared rule:** the shared `ReadOnlyAdminMixin` contract and implementation; Django’s `readonly_fields` convention. No module-conventions rule currently names the mixin.
- **Options:** (a) add `recipient_count` to `NotificationMessageAdmin._extra_readonly_fields` (smallest; preserves the current mixin contract); (b) make `ReadOnlyAdminMixin.get_readonly_fields` merge `super().get_readonly_fields(request, obj)` with `_extra_readonly_fields` (honors Django’s declared `readonly_fields`; audit every subscriber); (c) validate every fieldset field at admin startup and fail a non-model field not in the read-only set (strongest; larger).
- **Recommended rule:** *coherence proposal 17* — Every field a `ReadOnlyAdminMixin` admin exposes in `fieldsets` is a model field, a declared class `readonly_fields` entry, or an `_extra_readonly_fields` entry. The shared mixin returns the union of model fields, `_extra_readonly_fields`, and any superclass/declared read-only fields; a computed field in a fieldset is always read-only. A subscriber with no non-model fields may keep the empty extension list.
- **Enforcement:** proposed admin conformance test that instantiates every `ReadOnlyAdminMixin` admin and calls `get_readonly_fields` for every fieldset field, plus an admin site `check`; control: a computed field in `fieldsets` not in the returned set fails, and the notifications settings admin passes. Evidence state: `proposed`; the current source is the rejecting control.
- **Migration / acceptance:** notifications change only; no data migration; if the mixin is changed, re-run every subscriber’s admin change-view test. Rollback by restoring the class attribute. Acceptance: the notifications message change view returns `200` and renders `recipient_count` read-only; every other subscriber’s change view is unchanged. Responsibility: notifications owner for (a), core runtime owner for (b)/(c); no new role.
- **Confidence / hand-off:** high (source + Django admin internals + independent technical finding) · tech (`notifications-admin-recipient-count`).

### 3. Prior resolved items — source recheck

The prior 12-item index is retained. Each was re-read at the cited anchors; none regressed. Full prior text is in git history. The compact table records the current verification.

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
| `core-cli-module-knowledge` | accepted | `AUTHORITATIVE_MODULE_COUNT = 12`; rule 37 records the remaining CLI sites; no trigger fired |

### 4. Pending candidates (not items)

| Candidate | Why it is not an item | Next check |
|---|---|---|
| `notifications-validation-status` | `NotificationValidationError` still has no `status_code`/`default_code`; no shipped API lets it escape uncaught, and forms/orgs catch `NotificationsError` | Trace a reachable public API or add the two attributes as a preventive fix |
| `backups-settings-snapshot-shape` | `build_policy_snapshot_from_settings()` is a private function over the core-owned `BackupPolicySnapshot`, not a module `from_settings()` classmethod; the rule’s intent (one immutable view in `_settings.py`, no defaults) is met; no concrete tax shown | If the snapshot type moves into backups or a second module copies the function, promote |
| `cli-inert-mypy-override` | root `mypy.ini` wins; no runtime or contract cost demonstrated | Remove with the next CLI pyproject cleanup, or prove the override is read |
| `seam-app-label-name` | `SeamModule.app_label` holds the package path `quickscale_modules_<name>`, not the Django app label; used internally to test installed apps | Rename to `package`/`module_package` when the seam type is next revised; no current cost |
| `tenant-admin-org-reassignment` | listings/social are leaf tenant models; the shared immutable-org behavior is used by parents (billing read-only, blog/CRM mixin, forms override) | If a project-owned child model is attached to a leaf, use the shared mixin or make the parent org immutable |
| `notifications-pre-signature-db-read` | `ingest_webhook_event` calls `load_settings_snapshot()` (an `exists()` plus possible sync) before signature verification; the tech audit keeps it watchlisted, not a finding | Revisit if the endpoint is exposed without the provider throttle assumption, or if the read becomes more than one cheap query |
| `generated-email-fallback-domain` | generated production settings invent `noreply@/server@/admin@<project>.com` when the corresponding env vars are unset; the tech audit owns the live defect | Tech fix; no sibling-module rule is needed |
| `tenant-admin-default-org` | all 20 tenant admins share the fail-closed empty changelist; it is a uniform UX defect, not sibling drift | Tech fix; acceptance question in the tech audit |

## 6. Proposed rules

These are paste-ready proposals. Proposals 1–15 from the prior report are settled in `decisions.md`/`module_conventions.md` and are not re-proposed; the two below are new and unsettled.

**Coherence proposal 16 — Verified but untracked webhook events are acknowledged, not retried.** After signature verification, an inbound webhook must answer a well-formed event it does not locally track — including a non-email event type — with a `2xx` and a stable accepted/ignored body; it must not answer `400` merely because no local record matches. `400` remains for a bad signature, malformed payload, or a required field missing from an event the module claims to track. A module may record the ignored event but must not create a delivery or other local state for it. This is a proposal, not a recorded decision.

**Coherence proposal 17 — A read-only admin’s fieldsets are consistent with its read-only extension point.** Every field a `ReadOnlyAdminMixin` admin exposes in `fieldsets` is a model field, a declared class `readonly_fields` entry, or an `_extra_readonly_fields` entry. The shared mixin returns the union of model fields, `_extra_readonly_fields`, and any superclass/declared read-only fields, so a computed field in a fieldset is always read-only. A subscriber with no non-model fields may keep the empty extension list. This is a proposal, not a recorded decision.

**Settled rules retained (not re-litigated):** rule 9’s shaped gate and 401 anonymous outcome; rule 11’s complete tenant evidence and restricted test role; rule 13’s NOT NULL tenant relation and admin organization filter; rule 19’s two public-read shapes; rule 23’s explicit organization; rule 26’s signature-first webhook and empty throttle; rule 30’s module-owned settings; rule 37’s template/CLI exceptions; the notifications post-commit best-effort policy; and `core-cli-module-knowledge`’s 2026-10-13 acceptance.

## 7. Enforcement gaps

**Gap 30 (open, observed-in-source) — no admin change-view test for computed fields.** The core runtime test exercises `_extra_readonly_fields` but not a class `readonly_fields` computed method or a real admin change view (`quickscale_core/tests/test_runtime_admin.py:43-84`); the notifications admin test calls `recipient_count` directly and never opens the change view (`notifications/tests/test_admin.py:94-105`). Proposed control: instantiate every `ReadOnlyAdminMixin` admin, assert every fieldset field is returned by `get_readonly_fields`, and open each registered change view. Linked item 2; evidence state `observed-in-source`/`proposed`.

**Gap 31 (open, observed-in-source) — rule 26 does not name the unmatched-event case and no test covers it.** The rule lists accepted/duplicate and `webhook_payload_invalid` responses but not a verified event with no local record; the notifications tests cover accepted, duplicate, signature, and malformed cases, not a signed `contact.created` or an unknown `email_id`. Proposed control from item 1. Linked item 1; evidence state `observed-in-source`/`proposed`.

**Prior gaps closed:** gap 21 (rule 17 computed dispatch) closed 2026-10-25; gap 22 (rule 37 template scan) closed 2026-10-26; gap 23 (rule 19 mixin shape) closed 2026-10-29; gap 25 (rule 9 published gates) closed 2026-10-26; gap 26 (rule 30 core templates) closed 2026-10-26; gap 28 (rule 11 evidence depth) closed 2026-10-29; gap 29 (rule 23 organization default) closed 2026-10-29. No new bypass of a closed gap was found.

## 8. Consistent by design

- **`tenant-admin-authority` (technical/arch hand-off).** All 20 tenant-model admins use `TenantModelAdmin`; the explicit request selector is the documented per-org runtime-role admin contract (`organizations.md:204,631-637`). The content-route session authority and the admin request/session selector are two documented operator/page contexts, not two implementations of one check. Trigger: a non-superuser staff account; then the operator-only premise fails and the arch watchlist item reopens.
- **`notifications-webhook-throttle` (technical hand-off).** Billing and notifications webhooks declare empty throttle classes; rule 26 says the provider retry burst must not be refused, and the signature is the authentication. The public forms/blog/listings endpoints have throttles because they are user-facing write surfaces. This is a declared difference, not drift. The unmatched-event policy is the distinct item 1.
- **Auth’s `templates/quickscale_auth/account/*` pages.** The 12 top-level `templates/account/*.html` files are one-line allauth override shims; the real pages live under the module folder and the rule 2/8 `account/` exception covers the vendor path.
- **Tenant admin organization immutability.** Billing is read-only; blog/CRM use `OrgAwareAdminMixin`; forms carries an equivalent local read-only override; listings/social are leaf models with no child rows, so operator reassignment is a supported correction. Trigger: a project-owned child model under a leaf base; then use the shared mixin or make the parent org immutable.
- **Composite-FK helper duplication in frozen migrations.** CRM/forms migrations carry a private `_add_composite_fk` with a `NOT VALID`/`VALIDATE` sequence while blog uses the shared `add_composite_child_fk`; the applied files are frozen from 0.89.0. New migrations must use the shared helper; a source check for a new private helper is a pending lead, not an active item.
- **Forms/orgs host-rendered reservations.** `/forms*` and `/orgs*` stay host-rendered under rule 41; forms’ empty marker and the React reservation are a presentation/routing split, not a module contract difference.
- **Backups’ settings snapshot is a private builder over a core-owned type.** The module keeps one immutable view in `_settings.py`, reads every setting directly with no default, and exposes a private function because the snapshot type is `quickscale_core.runtime.BackupPolicySnapshot`, not a module-owned dataclass. Rule 42’s classmethod shape is not applicable without moving the type; no concrete tax was shown. Trigger: the type moves into the module or a second module copies the function.
- **`core-cli-module-knowledge`.** Accepted 2026-10-13; six modules are named in core/CLI vocabulary, and the 13th-module trigger has not fired. Rule 37’s CLI branch exceptions are recorded with reasons and scanned by the harness; not re-litigated.

## 9. Hand-offs

**To the technical audit (live defects or live-defect risk).**

- `readonly-admin-computed-fields` — linked to `notifications-admin-recipient-count`; the notifications message change view 500s. Source links in item 2. **Linked coherence item.**
- `webhook-unmatched-event-policy` — linked to `notifications-webhook-unmatched-event`; a verified unmatched/non-email Resend event is retried and can disable the endpoint. Source links in item 1. **Linked coherence item.**
- `notifications-pre-signature-db-read` — standalone watchlist lead; the pre-signature settings read remains a technical concern, not a confirmed coherence item.
- `generated-email-fallback-domain` — standalone lead; generated error-mail addresses can use an undelegated `<project>.com` when `ADMIN_EMAIL`/`DEFAULT_FROM_EMAIL`/`SERVER_EMAIL` are unset; technical audit owns the live defect.
- `tenant-admin-default-org` — standalone lead; a fresh superuser tenant changelist is silently empty. Uniform across the 20 admins, so not a sibling item.

**To the architectural audit (structural roots).**

- `generated-module-branches` — linked to `generated-file-ownership-unmodeled`; resolved by module-declared `project_blocks` and the generic admin tag. Retained as the hand-off record.
- `notifications-anymail-wiring-split` — linked to the module-wiring-authority root; resolved. Retained.
- `core-cli-module-knowledge` — prior accepted; already on the watchlist `core-holds-module-vocabulary`.
- `readonly-admin-computed-fields` — the shared admin mixin is a runtime-facade contract; if the fix changes the facade’s `get_readonly_fields` semantics, the arch audit should note the versioned-runtime change. Watchlist only.

**Companion lead dispositions.**

- `tenant-admin-org-selector` (tech) — consistent by design under the documented operator-only premise; trigger recorded above.
- `notifications-pre-signature-db-read` (tech) — throttle difference is consistent by design (rule 26); the pre-signature read itself is retained as a technical watchlist lead.
- `admin-tenant-authority` (arch watchlist) — carried as the trigger on `tenant-admin-authority`; no new finding.
- `notifications-admin-recipient-count` and `notifications-webhook-unmatched-event` (tech) — promoted to linked coherence items 2 and 1; the tech IDs remain the defect record.

## 10. Catalogue additions and residual work

**Catalogue:** no new aspect letter. The pass used A–V; the new items fit E/M (admin read-only contract) and H/S (webhook response policy). No new aspect is warranted without a population the current catalogue cannot express.

**Add-one-more probe (paper).** Add a layer-3 module with one routed JSON list, one publish API, one webhook, one transactional email, one vendor secret, one scheduled command, and one tenant model. The normal path requires a manifest (`config`, `required_modules`, `dependencies`, `derivation`, `throttle_scopes`, and, where used, `project_blocks`/`frontend_resources`/`ci_env`), an adapter, a package layout, a README with the five Extending subsections, `MODULE_CATALOG`/`AUTHORITATIVE_MODULE_COUNT`, a mypy section, a `.env.example` catalog entry, and any seam/admin/CI rows. Settled by SA320 (c): the admin/CI/compose hook is module-declared; nested vendor settings live in the module adapter. Settled by SA324: public-read mixin shape, explicit organization, complete RLS evidence, restricted test role. Settled by SA315/§Notifications Contract: the post-commit sender policy. Open choices the current contract does not settle: (a) an inbound webhook’s policy for a verified event with no local record (item 1); (b) a read-only admin’s computed field extension point (item 2). Each is a forced decision, not a copy-source choice.

**Residual work and limits.**

- Theme TSX pages/hooks were not read line by line; the seam producer and surface tables were. A frontend-specific pass would be needed to close P.
- No repository test, harness, generator, build, linter, migration, or service was run. Every “present” in a test table is a source-inventory state, not a pass.
- The 2026-10-16 41-item census is recoverable in part from git history; 40 IDs are reconciled in §12 and one is not itemized in the retained index. The 25-ID 2026-10-13 table is retained below.
- Pending leads: `notifications-validation-status`; `backups-settings-snapshot-shape`; `cli-inert-mypy-override`; `SeamModule.app_label`; auth account-template nesting; leaf tenant admin org reassignment; `notifications-pre-signature-db-read`; generated-email fallback; tenant-admin default org. None passes §0 as a confirmed item on current evidence.
- Deployment unknowns: whether any live project subscribes the Resend account to non-email/account-wide events; whether a non-superuser staff account exists; whether direct tenant-suite runs use `postgres`; whether `ADMIN_EMAIL` is set in every generated production project.

## 11. Questions that would change a rule

1. **Should the shared `ReadOnlyAdminMixin` honor declared `readonly_fields`, or should every subscriber use `_extra_readonly_fields`?** This decides whether item 2 is a one-class fix or a shared-runtime semantic change; it affects every future read-only admin.
2. **Does the Resend account in production subscribe to account-wide or non-email events?** Yes keeps item 1 at high exposure; no narrows it to a future-proofing rule. The technical audit records yes on `bap-web`; this audit treats the live subscription set as a deployment unknown.
3. **Should a verified, untracked webhook event be recorded as an ignored event row, or only acknowledged?** This decides whether item 1’s fix is stateless or adds a small audit surface; both satisfy the “no retry-refusal” rule.

## 12. Reconciliation log

**Snapshot:** `1edc5293` (v90), 2026-11-02; dirty companion docs excluded; prior report `82ff3e7d` (last content `cd22d5de`) read for reconciliation.

**Prior index (12 IDs from the 2026-10-24 report).**

| Prior ID | 2026-11-02 entry |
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
| `core-cli-module-knowledge` | still accepted — 12 modules; trigger not fired; rule 37 records CLI sites |

**Additional 2026-10-16 census IDs (15 recovered from git history).**

| Prior ID | 2026-11-02 entry |
|---|---|
| `cli-module-name-branches` | resolved — rule 37 now records each CLI branch with a reason; harness scans membership/constants (`rules_identity.py`) |
| `startup-presence-guard-copies` | resolved — `module_settings_are_supplied()` is the one presence guard in analytics/billing/notifications/storage |
| `throttle-rate-merge-copies` | resolved — manifest `throttle_scopes`; adapters no longer hand-merge `DEFAULT_THROTTLE_RATES` |
| `readme-flag-coverage` | resolved — every command flag appears in its README (census script, 16/16 commands) |
| `api-renderer-parser-pinning` | last-known resolved; not reverified (`verification: unknown`) |
| `theme-retired-error-shapes` | last-known resolved; not reverified (`verification: unknown`) |
| `superuser-escape-spelling` | last-known resolved; not reverified (`verification: unknown`) |
| `adapter-restates-manifest-validation` | last-known resolved; not reverified (`verification: unknown`) |
| `command-off-refusal-and-atomic` | last-known resolved; not reverified (`verification: unknown`) |
| `theme-request-paths` | last-known resolved; not reverified (`verification: unknown`) |
| `test-ticket-ids-in-identifiers` | last-known resolved; not reverified (`verification: unknown`) |
| `test-harness-parity` | last-known resolved; not reverified (`verification: unknown`) |
| `pyproject-residue` | last-known resolved; not reverified (`verification: unknown`) |
| `manifest-option-residue` | last-known resolved; not reverified (`verification: unknown`) |
| `structured-log-fields` | last-known resolved; not reverified (`verification: unknown`) |

**Prior 2026-10-13 25-ID index (retained from the prior report; statuses are last-known).** Every row is `verification: unknown` and excluded from current confirmed counts except `core-cli-module-knowledge`, which was re-read and is `source-confirmed`.

| Prior ID | Status |
|---|---|
| `module-enabled-switch` | resolved (prior; off parity still checked); no regression found |
| `markdownx-shared-mount` | resolved (storage owns the shared mount) |
| `tenant-authorization` | resolved (20/20 tenant admins use `TenantModelAdmin`; guards present) |
| `option-schema-and-validation` | resolved (manifest schema/validation remains; the storage switch is retired) |
| `unauthenticated-status-code` | resolved (was regressed; SA314 (b) makes the gate answer 401 for anonymous) |
| `module-error-http-mapping` | resolved for module errors; `notifications-validation-status` remains a pending candidate |
| `startup-checks-and-errors` | resolved (no literal setting-list in `checks.py`; rule 6 allows prose) |
| `upward-name-references` | resolved (no runtime higher-layer references; docstring examples excluded) |
| `core-cli-module-knowledge` | accepted (decision 2026-10-13; trigger not fired) |
| `manifest-declared-surface` | resolved (regression closed; the inert switch is retired) |
| `http-api-shape` | resolved (billing per-page options; shared paginator) |
| `throttle-attachment` | resolved (manifest `throttle_scopes`; scoped class) |
| `optional-sender-guard` | resolved (forms/orgs guard per `required_modules`) |
| `module-dependency-direction` | resolved (no private cross-module imports) |
| `capability-collection` | resolved (`collect_capabilities`; declared hook names) |
| `command-flag-conventions` | resolved (all selectors `--organization-id`) |
| `dependency-spec-sources` | resolved (12/12 `--cov` package names) |
| `secret-env-var-names` | resolved (vendor defaults/module stems) |
| `session-and-host-names` | resolved (session keys stemmed) |
| `model-basics` | resolved (harness rule 14 coverage) |
| `template-folder-depth` | resolved (auth account shims are consistent by design) |
| `test-file-names` | resolved (no ticket ids; `test_<subject>.py`) |
| `ticket-ids-in-shipped-source` | resolved (0 found) |
| `constraint-purpose-tokens` | resolved (28 constraints / 6 indexes stemmed) |
| `contract-vintage-identity` | resolved (4/4 ids) |

**New IDs first seen 2026-11-02:** `webhook-unmatched-event-policy`, `readonly-admin-computed-fields`.
