# Coherence Audit — Cross-Module Conformance

Audited: `6d6f1f868d8c23de7a90d5e61b242bd4093e9ca3` (v90) · 2026-11-04 · working tree dirty · visibility unknown · prompt: deep-coherence-audit v3 · passes: 5 · stopping reason: fresh census, candidate follow-up, cold verification, historical reconciliation, and final counterevidence pass completed; no further qualifying item in the inspected scope. Deep runtime, deployment, and frontend coverage remains partial.

Source basis: the initial `e885a1077edcad4d4b931eca9f422d1fdddd8f0e` checkout plus twelve fingerprinted source/doc/test edits became commit `6d6f1f86` during inspection. Every initial changed-file fingerprint matched after the commit; this was a change of VCS identity, not inspected content. At final inspection the only dirty inputs besides this deliverable were the companion audit reports, excluded from product evidence. No relevant untracked source was read. Initial/final status, twelve source fingerprints, and the prior report copy are in `/tmp/quickscale-coherence-v3-20261104/`; the source fingerprint list is `dirty-sha256-before.txt`, rechecked in `dirty-sha256-now.txt`. Commit `6d6f1f86` now supplies those product bytes without a dirty-source dependency. Prior coherence report pre-write SHA-256: `9052b9d92bff00debb6fb5a4c699d7db4388d3ded7d35ed24d3f6e491c36dcde`.

The review started from scratch. Neither previous coherence findings nor companion reports guided the fresh pass. They were opened only after three primary evidence receipts and the root fresh ledger were frozen. Independent workers gathered evidence; fresh verifiers rechecked the seven final claims. Main judgment owns membership, costs, ranking, and lifecycle. No repository code, test, check, generator, build, linter, hook, migration, installation, or service ran. Read-only shell/git inspection and isolated standard-library text readers were used; scratch files stayed outside the repository. The sandbox failed to initialize; approved read-only shell inspection supplied the same evidence without running repository configuration. This file is the audit's only repository write.

Visibility is **unknown**: the previous reports claim public hosting, but this audit did not independently verify hosting metadata. Public/unknown disclosure applies. Identifying security leads remain in the private scratch companion; the shareable findings below concern ordinary contract conformance.

## 1. Orientation and coverage

QuickScale is a Python 3.14/Django 6 generator, CLI, runtime library, and first-party Django-module workspace. Supported source contexts include the maintainer monorepo, installed core/CLI with embedded module sources, standalone module tests, generated Docker development projects, and generated Railway/PostgreSQL 18 applications with a React/TypeScript showcase theme. Solo/SaaS mode, module enabled flags, local/cloud storage, provider integrations, and restricted/operator database roles affect applicability. Actual deployments, installed versions, credentials, retention obligations, and branch-protection requirements are unknown.

All modules share the explicit extension contract, not merely a directory. `docs/technical/module_conventions.md` rules 1–50, `module-extension.md`, `module_architecture.md`, and `decisions.md` settle their conventions. Rule 40's registry separates syntactic detectors, delegated guards, and review obligations. Release policy separately binds gate contexts. Modules are lockstep 0.90.0; migration history is frozen from 0.89.0. A clean break does not authorize rewriting frozen applied migrations or user-owned generated frontend files. No rolling-deploy or downgrade guarantee was invented.

### Population register

`M` below expands to analytics, auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social, storage. `P(m)` means `quickscale_modules/<m>/src/quickscale_modules_<m>/`. Source anchors using this expansion identify each member's file, not an inferred unread value.

| ID | Membership / discovery | Total / inspected / skipped | Bounds |
|---|---|---:|---|
| modules | Real directories with `quickscale_modules/*/module.yml`; reconciled with `contracts/module_catalog.py:52`, `module_discovery.py:43`, root editable dependencies | 12 / 12 / 0 | Complete baseline manifest/package/AppConfig census; deep semantics partial |
| packages | Four workspace distributions plus M; common VERSION-derived stamp | 16 / 16 / 0 | Metadata complete; artifact execution unassessed |
| commands | Public `quickscale_*.py` command modules in five module packages | 17 / 17 / 0 | Backups 9, orgs 4, forms 2, billing 1, storage 1; excludes two forms `_` support files. Error-path closure complete for the named command paths |
| cli-commands | Terminal proceed/save/cancel workflows registered in CLI | 6 / 6 / 0 | plan, apply, update, remove, push, deploy railway; only four promise `--yes` |
| json-collections | First-class routed GET resource collections, rather than every document containing an array | 12 / 12 / 0 | CRM 7, forms 2, billing 2, orgs 1; composite/detail/schema arrays excluded |
| scripts-gates | Every row of `scripts/gate_registry.json` | 25 / 25 / 0 | Local-and-hosted applicability subgroup 20; publish execution unknown |
| models | Classes in module `models.py`, tracing approved abstract tenant bases | 38 concrete + 3 abstract / all enumerated / 0 | 22 concrete tenant classes across six modules; deep field/migration behavior partial |
| authoring-guides | Linked instructions defining manifest admission in the add-one-more workflow | 2 / 2 / 0 | `module_architecture.md` and `module-extension.md` |
| saas-selection-ui | Shipped ordinary-user workspace selection surfaces under one reusable SaaS decision | 2 / 2 / 0 | OrgSwitcher and OrgListPage; operator VIEW-AS is outside this role |
| organization-creation-transports | HTML and JSON new-organization creation routes | 2 / 2 / 0 | Both traced through shared form, model/manager hooks and signals; invitation/join paths outside this creation subgroup |
| project-contract-steps | Top-level `id` entries in `data/project_contract.yml` | 75 / 75 / 0 | 138 nested adoption instructions; source class/check census complete, execution partial |
| docs-content | Tracked content Markdown under docs, excluding index, agent include, and release notes reached via directory link | 40 / 40 / 0 | Current index links inspected; semantic document review partial |

Source module discovery admits all twelve names; no placeholder or retired directory was silently included. Bundled manifests are inventory metadata rather than a second runtime wiring authority. Packaging copies/build materialization were not generated or established byte-identical by this run. Project-owned extension apps are governed by reusable marker/capability contracts, but arbitrary external applications were not enumerated.

### Namespaces, references, and authoring context

| Namespace / scope | Allocator → consumer / effective convention | Coverage |
|---|---|---|
| Django registry, URL namespaces, tables, template/static paths | Each module manifest/AppConfig → Django/host wiring; `quickscale_<module>` versus Python `quickscale_modules_<module>` | Twelve identities verified; namespace consumers sampled; no collision proved |
| Settings and environment names, project lifetime | Module options → apply projection → `MODULE_SETTINGS_SCHEMA` → startup/runtime readers; module stems and listed vendor exceptions | Twelve declarations/startup registrations; exhaustive option override paths partial |
| Dependencies and capability vocabulary | Manifests + core `CAPABILITIES` → resolver/installed apps; closed capability names, iterable/single shapes | All requirements enumerated; dynamic references partial |
| Commands and process exit | Command registrations → operator/shell callers; terminal failure/cancellation must be nonzero | Tables J.1/J.2; independent rules, items below |
| API response/resource vocabulary | Module `frontend_resources` and views → generated hooks and theme clients | Twelve collection endpoints; shared error client inspected; all client interactions partial |
| Constraints/indexes | Module model/migration declarations → shared PostgreSQL namespace; declared stems and length limits | Concrete/abstract model census; no supported collision established |
| Release gates, global station IDs | Registry → local/hosted/publish projections | All 25 rows, policy implication and consumers read |
| Adopted steps and managed-region keys | Contract declaration → loader/checks → state/status, `path::title` hashes | 75 IDs, five ownership classes; no duplicate step ID observed; actual adoption unrun |

Settings/route/event renames are consumer changes. Rule 6 rejects retired names rather than retaining arbitrary aliases; migration/release sequencing follows the decided naming plan. Naming variety alone was never called a collision. The naming questions are settled: every QuickScale-defined variable uses `QS_`; the retired `QUICKSCALE_*` environment names are no longer read; retired module settings and the retired `QUICKSCALE_BACKUP_DATABASE_URL`/`QS_BACKUP_DATABASE_URL` spellings are refused; and the package/label slices remain unscheduled, so the conformance check accepts both package spellings until they land.

Reference members: CRM/forms illustrate paged collections and tenant tests; billing/notifications illustrate vendor/webhook boundaries; backups/orgs illustrate operator commands; blog/listings illustrate public-read context and tenant extension bases. The extension guide sends authors to architecture and convention rules. References were compared to decisions rather than used as majority law. The 12-month history exists, but bulk/subtree sweeps were not sufficiently normalized for a reliable churn ranking; no quantitative churn ranking is used.

### Delta after the independent review

The prior header names `9b337c33`, while its content already includes later 2026-11-04 resolutions. The current-state comparison and actual `git diff 9b337c33..6d6f1f86` were inspected rather than treating the old header as a complete source manifest. Fourteen non-merge commits fall in that range. Classification: convention-applying changes include generic read-scope capability wiring, owner-scoped media support/removal, additional manifest assertions, managed/verified contract adoption, status diagnostics, and the documentation-index repair. Related model migrations and storage command additions change population membership. Roadmap/changelog closeout is unrelated to conformance evidence. No claimed seven-item divergence depends on a commit message or a newly introduced source regression. The current source, including formerly dirty edits, is authoritative for this report.

Corrections to the previous report: the public command population is now 17, not 16; CLI terminal-cancellation population includes push as well as deploy. Registry/projection agreement does not prove publish-policy coverage. The previous `http-api-shape` closure omitted orgs. Provider failures were flattened into success before SA350 (b); four modules have no local `logging.getLogger` declaration, and logger absence is not itself drift. Current adoption census is 75/138 (55 manual, 13 informational, 5 package, 2 managed, 0 region); historical 72/135 prose is not a current-total claim. English-only module policy is explicit at convention rule 14, so absence of gettext is not used to invent a translation requirement.

### Aspect × population activation / coverage

Complete means the **named source census**, never runtime success. Unlisted populations are subgroups/consumers of the named rows, not an uninspected project-wide Cartesian product.

| Population | Aspect(s) | Activation / coverage | Evidence bounds |
|---|---|---|---|
| modules | A | active / complete for package/app identities; partial namespace consumers | All 12 identity cells; no whole database-name proof |
| modules | B, C, D, E, F, G | active / partial each | Twelve baseline declarations; bounded runtime/import/service/authorization/effect/model paths |
| modules | H | active / partial | Routed endpoint-type census; collection subgroup below complete |
| modules | I | active / partial | Five direct-provider/DR roles; SDK defaults unknown |
| commands | J | active / partial | All 17 flags; expected-error paths 17 inspected, no helper path unknown |
| cli-commands | J | active / complete for terminal cancellation | Six effective terminal-decline paths and wrappers |
| modules | K | active / partial | Logger/event examples, no full audit-event review |
| modules | L | active / complete for required module files | Generation/package output remains partial under packages/U |
| modules | M | active / partial | Required files discovered for all 12; selected contract controls read |
| packages | N | active / complete for declared tooling | Effective CI execution/required statuses unknown |
| scripts-gates | N, U | active / complete for declared context implication and workflow calls | All 25 rows; 20 applicable to publish implication; no gate run |
| modules, authoring-guides, docs-content | O | active / partial semantics; complete headings/admission/index subcensuses | Tables O.1/O.2; not all prose verified |
| modules | P | inert / module-owned TSX | Theme owns client source; this does not make theme P inert |
| saas-selection-ui / theme | P | active / complete for two policy surfaces; partial remaining interactions | Shared client/list/error paths selected, not all TSX/accessibility |
| modules | Q | inert / translation policy | Explicit English-only decision; translation requires separate decision |
| theme | Q | active / partial | Browser dates versus Django presentation, no uniform locale obligation found |
| modules, project-contract-steps | R | active / partial | Lockstep/declaration census complete; evolution/adoption/rollback unrun |
| modules | S, T, V | active / partial each | Delivery/lifetime/declaration paths selected; deployment/recovery/copy closure unknown |
| packages | U | active / partial | Source versions/release classes; actual artifacts not built |
| organization-creation-transports | D | active / complete for ordinary SaaS creation | Two routes/shared form plus model/manager/signal counterevidence; other acquisition roles unknown |
| json-collections | H | active / complete for response/pagination source contract | Twelve named endpoints, inherited helper and theme consumers |

Full source-cell receipts: `/tmp/quickscale-coherence-fresh-{structure,contracts,tooling}.md`. Cold receipts: `/tmp/quickscale-coherence-{cli,release-api,command-docs,membership}-verification.md`. They are local scratch evidence, not dependencies a future run may assume exist.

## 2. Machine-readable index

```yaml
schema: coherence-audit/v2
prompt: deep-coherence-audit/v3
audited: "6d6f1f868d8c23de7a90d5e61b242bd4093e9ca3"
snapshot_basis: "6d6f1f86 source bytes equal initial e885a107 plus fingerprinted twelve edits; audit outputs excluded"
visibility: unknown
populations:
  - {id: modules, size: 12, inspected: 12, unknown: 0, discovery: "module.yml, catalog, root editable dependencies"}
  - {id: packages, size: 16, inspected: 16, unknown: 0, discovery: "four workspace package manifests plus twelve modules"}
  - {id: commands, size: 17, inspected: 17, unknown: 0, discovery: "public quickscale_*.py command files"}
  - {id: cli-commands, size: 6, inspected: 6, unknown: 0, discovery: "registered terminal-cancellation workflows"}
  - {id: json-collections, size: 12, inspected: 12, unknown: 0, discovery: "routed first-class resource GET collections"}
  - {id: scripts-gates, size: 25, inspected: 25, unknown: 0, discovery: "gate_registry.json"}
  - {id: models, size: 41, inspected: 41, unknown: 0, discovery: "38 concrete plus 3 approved abstract classes"}
  - {id: authoring-guides, size: 2, inspected: 2, unknown: 0, discovery: "linked manifest-admission workflow"}
  - {id: saas-selection-ui, size: 2, inspected: 2, unknown: 0, discovery: "ordinary SaaS organization chooser widgets"}
  - {id: project-contract-steps, size: 75, inspected: 75, unknown: 0, discovery: "project_contract.yml top-level ids"}
  - {id: docs-content, size: 40, inspected: 40, unknown: 0, discovery: "tracked docs content plus directory-link policy"}
  - {id: theme, size: 1, inspected: 1, unknown: 0, discovery: "showcase_react under reusable frontend extension contract"}
  - {id: organization-creation-transports, size: 2, inspected: 2, unknown: 0, discovery: "orgs HTML and JSON creation routes; other acquisition paths excluded"}
# unknown above is membership/declaration inventory only; deep behavior bounds are in coverage.
coverage:
  - {population: modules, aspect: A, activation: active, coverage: complete}
  - {population: modules, aspect: B, activation: active, coverage: partial}
  - {population: modules, aspect: C, activation: active, coverage: partial}
  - {population: modules, aspect: D, activation: active, coverage: partial}
  - {population: modules, aspect: E, activation: active, coverage: partial}
  - {population: modules, aspect: F, activation: active, coverage: partial}
  - {population: modules, aspect: G, activation: active, coverage: partial}
  - {population: modules, aspect: H, activation: active, coverage: partial}
  - {population: modules, aspect: I, activation: active, coverage: partial}
  - {population: commands, aspect: J, activation: active, coverage: partial}
  - {population: modules, aspect: K, activation: active, coverage: partial}
  - {population: modules, aspect: L, activation: active, coverage: complete}
  - {population: modules, aspect: M, activation: active, coverage: partial}
  - {population: packages, aspect: N, activation: active, coverage: complete}
  - {population: modules, aspect: O, activation: active, coverage: partial}
  - {population: modules, aspect: P, activation: inert, reason: "theme owns client source"}
  - {population: modules, aspect: Q, activation: inert, reason: "explicit English-only translation policy"}
  - {population: modules, aspect: R, activation: active, coverage: partial}
  - {population: modules, aspect: S, activation: active, coverage: partial}
  - {population: modules, aspect: T, activation: active, coverage: partial}
  - {population: packages, aspect: U, activation: active, coverage: partial}
  - {population: modules, aspect: V, activation: active, coverage: partial}
  - {population: cli-commands, aspect: J, activation: active, coverage: complete}
  - {population: json-collections, aspect: H, activation: active, coverage: complete}
  - {population: scripts-gates, aspect: N, activation: active, coverage: complete}
  - {population: scripts-gates, aspect: U, activation: active, coverage: complete}
  - {population: authoring-guides, aspect: O, activation: active, coverage: complete}
  - {population: docs-content, aspect: O, activation: active, coverage: partial}
  - {population: saas-selection-ui, aspect: P, activation: active, coverage: complete}
  - {population: project-contract-steps, aspect: R, activation: active, coverage: partial}
  - {population: project-contract-steps, aspect: L, activation: active, coverage: complete}
  - {population: theme, aspect: P, activation: active, coverage: partial}
  - {population: theme, aspect: Q, activation: active, coverage: partial}
  - {population: organization-creation-transports, aspect: D, activation: active, coverage: complete}
items:
  - id: deploy-cancellation-exit-code
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: J
    cost: ["defect", "ambiguity"]
    population: cli-commands
    members_affected: null
    rule_ref: "commands/interaction.py:10-18; user_manual.md:567"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-03"
    last_verified: "2026-11-06"
    resolution: "SA350 (a) routes the push and deploy railway declines through the shared abort and adds the reviewed six-workflow terminal-cancellation suite; the focused CLI controls pass."
  - id: command-failure-exit-contract
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: J
    cost: ["defect", "ambiguity"]
    population: commands
    members_affected: null
    rule_ref: "module_conventions.md rule 17"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-06"
    resolution: "SA350 (b) keeps later organization progress and the summary, then raises CommandError after actual provider or reconciliation errors; live and pending reservations remain successful outcomes. The forms helper boundaries were inspected and have no expected-failure normal return."
  - id: publish-context-conformance
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: U
    cost: ["tax", "ambiguity"]
    population: scripts-gates
    members_affected: ["check-module-app-declaration", "check-gate-suites"]
    rule_ref: "release_gates_policy.md:101-115"
    first_seen: "2026-11-04"
    last_verified: "2026-11-06"
    resolution: "SA351 added both publish memberships and metadata, and the registry schema rejects local+hosted without publish before projection; implication and projection controls pass."
  - id: http-api-shape
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: H
    cost: ["tax", "ambiguity"]
    population: json-collections
    members_affected: null
    rule_ref: "module_conventions.md rule 9"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-09-26"
    last_verified: "2026-11-06"
    regressed: true
    reopening_basis: "prior closure missed orgs; no new source regression asserted"
    resolution: "OrgApiListCreateView returns a bare page sized by QS_ORGS_ORGANIZATIONS_PER_PAGE with a deterministic order and an empty past-end page; the generated useOrgs hook follows pages and both consumers read the array. The module-convention detector now discovers collection routes before validating declarations and closes gap 37."
  - id: saas-workspace-selection-policy
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: P
    cost: ["tax", "ambiguity"]
    population: saas-selection-ui
    members_affected: null
    rule_ref: "decisions.md:162-174,705"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-06"
    resolution: "The ordinary sidebar selector and second-create action are gone; first onboarding, operator selection and retained legacy memberships use the orgs module's document selection route before flat content."
  - id: saas-organization-creation-cardinality
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: D
    cost: ["defect", "ambiguity"]
    population: organization-creation-transports
    members_affected: null
    rule_ref: "decisions.md:164; organizations.md:155"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-06"
    resolution: "The shared creation guard and its two-transport, concurrency, invitation and operator controls passed the full orgs integration suite on 2026-11-06."
  - id: module-manifest-absence-guidance
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: O
    cost: ["tax", "ambiguity"]
    population: authoring-guides
    members_affected: null
    rule_ref: "module_architecture.md:192,206; module-extension.md:540-546"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-06"
    resolution: "SA358 corrects the obsolete manifest-less compatibility promise and adds the named admission-contract review to module-extension.md; the review covers valid-present, incomplete-present, absent-directory and historical-content cases against the loader and the extension checklist, and the doc checks pass."
  - id: core-cli-module-knowledge
    kind: drift
    status: accepted
    verification: confirmed
    aspect: C
    cost: [tax]
    population: modules
    members_affected: null
    rule_ref: "2026-10-13 acceptance retained; current module_conventions.md rule 37"
    check: {kind: structural, state: observed-in-source, model: open-world}
    handoff: [arch]
    first_seen: "2026-10-08"
    last_verified: "2026-11-04"
    revisit_trigger: "thirteenth module or new module-named apply step"
  - id: planning-naming-doc-unindexed
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-04"
    kind: rule-violation
    aspect: O
    population: docs-content
    cost: [tax]
    first_seen: "2026-11-03"
    rule_ref: "START_HERE.md:28 (every document is listed in docs/index.md)"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: generated-module-branches
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: L
    population: generator-templates
    cost: [tax, ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 37; module_architecture §Module Wiring Authority"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: notifications-anymail-wiring-split
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: B
    population: modules
    cost: [tax]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 30; module_architecture §Module Wiring Authority"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: billing-feature-gate
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: H
    population: modules
    cost: [ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 9; prior unauthenticated-status-code"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: billing-admin-org-filter
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: E
    population: tenant-admin-classes
    cost: [tax]
    first_seen: "2026-10-24"
    rule_ref: "organizations.md §Admin Panel Contract"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: forms-tenant-isolation-evidence
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: M
    population: tenant-isolation-suites
    cost: [tax]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 11; decisions.md §Multi-tenant SaaS Architecture"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: tenant-suite-default-role
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: M
    population: test-settings
    cost: [tax]
    first_seen: "2026-10-24"
    rule_ref: "validation_policy.md §Testing Standards; decisions.md §Unit/Integration Gate Split"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: crm-null-org-legacy
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: G
    population: tenant-models
    cost: [tax, ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 13; post-0006 CRM contract"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: public-read-marker-mixins
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: E
    population: modules
    cost: [ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rule 19"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: listings-publish-org-fallback
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: D
    population: modules
    cost: [ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "decisions.md §Multi-org membership; §Fail-Hard Principle"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: stale-isolation-narratives
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: O
    population: tenant-isolation-suites
    cost: [tax]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rules 11 and 29; test evidence accuracy"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: orgs-invitation-notification-failure
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: F
    population: modules
    cost: [defect, ambiguity]
    first_seen: "2026-10-24"
    rule_ref: "module_conventions rules 20, 21, 43; decisions.md §Notifications Contract"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: readonly-admin-computed-fields
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: rule-violation
    aspect: E
    population: readonly-admin-classes
    cost: [defect, tax]
    first_seen: "2026-11-02"
    rule_ref: "module_conventions rule 13 (admin registration); runtime/admin.py:47-66"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: webhook-unmatched-event-policy
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    kind: drift
    aspect: H
    population: inbound-webhooks
    cost: [defect, ambiguity]
    first_seen: "2026-11-02"
    rule_ref: "module_conventions rule 26 (ignored-event clause)"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: cli-module-name-branches
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: startup-presence-guard-copies
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: throttle-rate-merge-copies
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: readme-flag-coverage
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-02"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: api-renderer-parser-pinning
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: theme-retired-error-shapes
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: superuser-escape-spelling
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: adapter-restates-manifest-validation
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: command-off-refusal-and-atomic
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: theme-request-paths
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: test-ticket-ids-in-identifiers
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: test-harness-parity
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-10-16"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: pyproject-residue
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: manifest-option-residue
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-11-03"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: structured-log-fields
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: "2026-10-16"
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: module-enabled-switch
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: markdownx-shared-mount
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: tenant-authorization
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: option-schema-and-validation
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: unauthenticated-status-code
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: module-error-http-mapping
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: startup-checks-and-errors
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: upward-name-references
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: manifest-declared-surface
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: throttle-attachment
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: optional-sender-guard
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: module-dependency-direction
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: capability-collection
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: command-flag-conventions
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: dependency-spec-sources
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: secret-env-var-names
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: session-and-host-names
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: model-basics
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: template-folder-depth
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: test-file-names
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: ticket-ids-in-shipped-source
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: constraint-purpose-tokens
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
  - id: contract-vintage-identity
    status: resolved
    verification: unknown
    members_affected: null
    last_verified: null
    verification_limit: "last-known lifecycle retained; full bound guard/acceptance or named review unavailable"
gaps:
  - {id: 32, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 34, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 37, state: closed, evidence: observed-in-source, remedy: implemented}
counts:
  confirmed_open: 0
  prior_accepted_confirmed: 1
  prior_resolved_unverified: 52
  open_enforcement_gaps: 0
  collisions: 0
```

`verification: unknown` on a historical resolution preserves its lifecycle without pretending the declared guard passed. Current source observations and acceptance are separate. The v2 index now includes recovered historical IDs directly in items instead of a separate prior_census list; their original meanings and dates are preserved, and consumers must respect verification before counting them. No historical resolution is newly certified by reading an unrun test. No confirmed open item remains; the accepted item is excluded from open cost totals.

## 3. Summary table

**No unique confirmed open item**; overlapping cost totals: **defect 0, collision 0, tax 0, ambiguity 0**. One prior accepted item remains accepted. Fifty-two other prior IDs retain last-known `resolved` with `verification: unknown`; they are excluded from current confirmed totals. No enforcement gap remains open. Pending candidates and companion-only leads are separate.

| Priority / ID | Kind | Aspect / population | Cost | Affected / applicable | Status / confidence |
|---|---|---|---:|---|
| prior `core-cli-module-knowledge` | drift | C / modules | tax | accepted scope; change set not prescribed | accepted / source-confirmed |

The organization collection contract is resolved: the API returns a bare page, the generated theme follows every page, and the module-convention detector discovers collection roles before validating declarations. Organization selection policy, terminal cancellation, failed provider reconciliation, publish-context coverage, first-organization creation and module admission guidance were already resolved (SA348 c, SA350, SA351, SA348 b, SA358). No numerical severity or blast-radius estimate is invented.

## 4. Aspect sections

### A — Identity and shared namespaces

| Effective value / state | Members / count | Source |
|---|---|---|
| present: manifest/package 0.90.0; package `quickscale_modules_<m>`; label `quickscale_<m>` | M / 12 | Every `module.yml`, `pyproject.toml`, `P(m)/apps.py` |
| present: matching URL app namespace | analytics, auth, billing, blog, crm, forms, listings, notifications, orgs / 9 | Respective `urls.py:app_name` |
| not-applicable: no owned public module URLconf in this census | backups, social, storage / 3 | Adapter/manifest routes; social transport is host generated |

**Already consistent (keep):** distinguish developer package identity from Django/public stems. **Items:** none. **Unknowns / exceptions:** database truncation/dynamic identifier lifetime was not exhaustively traced; vendor account/admin template folders are explicit exceptions. No collision was established.

### B — Configuration and feature policy

| Effective value / state | Members / count | Source |
|---|---|---|
| present: generic settings registration from ready; own `is_enabled` exported | M / 12 | `P(m)/apps.py:ready`, `services.py:__all__`; core `runtime/conventions.py:503` |
| present: local private frozen snapshot/from_settings | analytics, billing, notifications, social / 4 | Each `_settings.py`; social shape rechecked after prior review |
| present: private builder over core-owned snapshot type | backups / 1 | `_settings.py:18`; core `BackupPolicySnapshot` |
| unknown/not required by demonstrated caller: multi-setting snapshot | auth, blog, crm, forms, listings, orgs, storage / 7 | Direct settings access does not require a snapshot |

**Already consistent:** all twelve manifest/registration cells; no runtime fallback inferred from a mapping accessor. **Items:** none. **Exceptions:** backups' type ownership explains the different builder shape. **Unknowns:** every projected default, override, secret rotation/reload path and actual deployment usage; no claim that all runtime setting readers were proved conforming.

### C — Dependencies and layering

| Required module value / state | Members / count | Manifest anchor |
|---|---|---|
| present `[]` | backups, notifications, storage / 3 | `module.yml:133,124,95` respectively |
| present `[orgs]` | analytics, auth, billing, crm, social / 5 | `module.yml:85,68,188,85,76` |
| present `[orgs,storage]` | blog, listings / 2 | `module.yml:80,40` |
| present `[analytics,notifications,orgs]` | forms / 1 | `module.yml:74` |
| present `[auth,notifications]` | orgs / 1 | `module.yml:45` |

**Already consistent:** all twelve carry bare `dependencies` including core; explicit layer table governs imports, capability names come from core. An auth/orgs selection dependency cycle is not evidence of an import cycle. **Accepted:** `core-cli-module-knowledge`, rule 37's reasoned exceptions; trigger remains a thirteenth module or new module-named apply step. **Unknowns:** dynamic imports/reference closure and inverse runtime-package equality enforcement; see residual work, not a confirmed item.

### D — Public service semantics

| Value / state | Members / count | Source |
|---|---|---|
| present `services.__all__` and own enabled question | M / 12 | Every `P(m)/services.py`; `_package_services.py:94` resolves exported definitions |
| selected refusal raises module error | blog, crm, listings, storage, billing / 5 | Services mutators; billing `_stripe_client.py:465` |
| deliberate result/completion variants | analytics best-effort capture; notifications durable logical message plus delivery status; backups recovery/launch APIs / 3 | `decisions.md:674`; analytics `services.py:241`; notifications `services.py:88`; backups `services.py` |
| unknown: full exported semantics | auth, forms, orgs, social / 4 | Export census is not every-path proof |

**Already consistent:** explicit service publication and role-sensitive completion boundaries. **Items:** none. **Exceptions:** analytics' best-effort result and notification logical acceptance differ in purpose. **Unknowns:** notification validation/template errors remain service-only in traced callers; exported classes alone do not prove a reachable unmapped API failure.

### D — Organization creation cardinality: Table D.2

| Effective ordinary SaaS creation / state | Members / count | Source |
|---|---|---|
| present: first creation creates an owner membership; an existing ordinary member is refused at the shared boundary | HTML OrgCreateView, JSON OrgApiListCreateView.post / 2 | `orgs/forms.py:123-132`; `orgs/views.py:332-338,451-458`; `orgs/tests/test_org_creation_policy.py` |
| present: pair uniqueness is per user/organization; ordinary creation additionally refuses any existing membership | Applies to both / 2 | `orgs/models.py:153-159`; `orgs/forms.py:131-132` |

**Already consistent:** both transports share the same creation form, transactional persistence and first-organization-only guard. **Items:** none. **Exceptions / unknowns:** future-capable multi-membership storage is explicit; do not impose global database user uniqueness. First-organization onboarding is valid. Invitation acceptance, admin membership add and signup remain separate sanctioned acquisition paths.

**Probe — add another organization after onboarding:** authenticated ordinary SaaS user already belongs to one organization, submits a distinct valid creation name through either transport, and the shared form refuses the request without adding a row; a membership-free user's first create still succeeds. Source and focused controls establish the outcome; no request was sent.

### E — Authorization and trust

| Inspected role / state | Members / count | Source |
|---|---|---|
| present public system-org read mixin | blog, listings / 2 | `views.py` public mixins; core public-context base |
| present no-tenant-read presentation marker | billing, forms / 2 | `views.py` public marker classes; rule 19 |
| unknown: complete view/permission/override census | remaining M / 8 | Partial source walkthrough, no absence/conformance inference |
| present shared tenant-admin contract / selected class review | 20 tenant-model admins | Shared orgs admin bases and prior-ID source rechecks; acceptance unknown |

**Already consistent:** these two public-read roles are different contracts; operator admin and ordinary content requests have documented authority differences. **Items:** no new security-conformance claim. **Unknowns:** full host/custom view overrides and deployed staff/operator assumptions. Necessary companion security evidence is private; this table does not certify security.

### F — Effects and transactions

| Effective selected path / state | Members / count | Source |
|---|---|---|
| present on_commit for inspected post-write effects | notifications, forms, orgs, social, blog, crm / 6 | notifications services:145; forms `_email.py:67`; orgs views:203 and `_purge_support.py:134`; social models:149; blog `_anonymization.py:51`; crm receivers:29 |
| explicit vendor-before-write prerequisite exception | billing / 1 | Rule 21; checkout/reservation services |
| unknown: full effect closure | analytics, auth, backups, listings, storage / 5 | Unread paths not called absent |

**Already consistent:** effect owner schedules inspected callbacks. **Items:** none. **Unknowns:** not all rollback negatives read; no tests passed. Notifications/forms/social/CRM source tests include rollback controls, while a blog commit-deletion test alone is not proof of its rollback guard. Read-only command scope transactions are not promoted solely for file placement.

### G — Model basics and extensions

| Source value / state | Members / count | Source |
|---|---|---|
| concrete tenant inheritance / approved Meta inheritance | billing 4, blog 4, CRM 7, forms 4, listings 1, social 2 / 22 | Each `models.py`; approved TenantModel/AbstractListing/BaseSocialItem bases |
| other concrete model roles | auth 1, backups 3, billing 3, blog 1, notifications 4, orgs 4 / 16 | Each `models.py`; account/global/provider/configuration contexts |
| no concrete models | analytics, storage / 2 modules | Source file census |
| explicit abstract extension bases | orgs TenantModel, listings AbstractListing, social BaseSocialItem / 3 | orgs models:521; listings models:140; social models:31 |

**Already consistent:** 38 concrete/3 abstract classes enumerated; tenant markers preserve extension invariants; settings mirror and provider inbox rows differ in purpose. **Items:** none. **Exceptions:** singleton ordering and unnamed indexes on approved abstract models are recorded exceptions; concrete subclasses own index names. **Unknowns:** full field semantics, storage constraints, migration sequencing and rollback were not executed.

### H — API/protocol shape: Table H.1

| Effective collection value / state | Members / count | Source / consumer |
|---|---|---|
| present bare paged arrays via setting-owned core paginator | CRM Tag, Company, Contact, Stage, Deal, ContactNote, DealNote / 7 | `crm/views.py:212-251` and pagination assignments; router registrations |
| same | forms AdminFormListAPIView, AdminSubmissionListAPIView / 2 | `forms/views.py:223-232,394-445` |
| same | billing PlanListView, CreditTransactionListView / 2 | `billing/views.py:115-124,175-196,328-343` |
| same | orgs OrgApiListCreateView / 1 | `orgs/views.py`; `module.yml`; theme `useOrgs.ts`, `OrgListPage.tsx`, `OrgSwitcher.tsx` |

Denominator 12, values 12 paged / 0 unpaged / 0 unknown **for this aspect**. Core `runtime/drf.py:32-110` supplies the bare list and empty-past-end invariant; `OrgApiListCreateView` declares the manifest-owned core paginator and orders by organization name then id. All twelve module endpoint roles were classified to reconcile discovery: notifications is webhook-only; social is a host-generated snapshot contract; other modules' upload/detail/page/redirect endpoints do not add collection members.

**Already consistent:** twelve first-class collections share the effective contract. **Items:** none. **Exceptions / unknowns:** OrgApiMembersView is a composite document with organization, actor, members, invitations, and choices; its arrays are not automatically first-class collections. Provider-signature webhooks and upload parser exceptions remain purposeful.

**Probe — collection growth/page iteration:** over an unchanged, deterministically ordered fixture dataset, the focused orgs suite requests page 1, page 2, page 3 and page 4 and requires bounded, disjoint pages, a name-then-id tiebreak, and an empty past-end page; the module-convention detector independently classifies the twelve shipped collections and rejects an omitted paginator. This is not a concurrency or cursor-stability guarantee. **Probe — upgrade:** changing the org collection requires coordinated module response/type/hook/list/switcher adoption and complete page retrieval; the project contract and release note carry that adoption step.

### I — Outbound integrations

| Client role / state | Members / count | Source |
|---|---|---|
| present module provider client | analytics PostHog, billing Stripe, notifications Anymail/Resend, storage S3 / 4 | analytics services:102; billing `_stripe_client.py:46`; notifications `_delivery.py:83`; storage `_helpers.py:157` |
| present policy passed to core DR engine | backups / 1 | `_settings.py:18`, services and persistence port |
| not-applicable to this direct-client subgroup | auth, blog, crm, forms, listings, orgs, social / 7 | Delegation/framework paths; no assertion of zero framework network use |

**Already consistent:** module credentials/client responsibilities follow purpose; email senders delegate. **Items:** none. **Unknowns:** SDK/proxy effective timeout and retry defaults, total deadlines and provider runtime behavior. Different numeric budgets were not treated as drift without a shared requirement.

### J — Commands and jobs: Table J.1

Public command membership is explicit: backups create, dr_adapter_call, pin, prune, record_verification, report, restore, sync_media, validate (9); orgs check_tenant_isolation, create_site_org, promote_to_saas, purge_organization (4); forms seed_presets, anonymize_submissions (2); billing reconcile_checkouts (1); storage media_inventory (1).

| Named aspect / value | Members / count | Source |
|---|---|---|
| present trigger manual by default; shared scheduled-off helper first | backups create/prune, forms anonymize_submissions / 3 | Command files:78,36,39; `runtime/_scheduled_off.py` |
| not-applicable scheduled promise | Remaining public commands / 14 | Flag census; operator/manual roles |
| present expected-error translation in inspected paths | Backups 9, orgs 4, storage 1 / 14 | Commands, e.g. backups validate:21-25; orgs isolation:382-386; storage inventory:254-255 |
| present caught provider errors then CommandError after the summary | billing reconcile_checkouts / 1 | Command:68-176 |
| not-applicable deeper expected-error translation | forms two commands / 2 | Private `_presets`/`_retention` helpers have no expected-failure branch; unexpected database errors propagate with a nonzero exit |

**Already consistent:** all 17 command flags censused, seven explicit `--json` commands, no `--format`/retired selector spellings found. Always-JSON DR bridge is a transport role, not a conflicting flag. **Resolved:** `command-failure-exit-contract` (SA350 b). **Unknowns / exceptions:** the error table certifies only named paths. A successful reconciliation that finds a live/pending reservation is not itself failure. Scheduled-off applies to scheduled provenance, not manual/admin use.

**Probe (historical) — provider fails mid-batch:** before SA350 (b), billing retained later progress but ended normally after a provider lookup error. It now prints the summary and raises `CommandError`; validating a backup reports expected failure as `CommandError`. Keeping useful progress and signaling an aggregate failure are compatible.

### J — CLI terminal cancellation: Table J.2

| Effective terminal decline / state | Members / count | Source |
|---|---|---|
| present abort / exit 1 | plan, apply, update, remove, push, deploy railway / 6 | `_plan_new_project.py:159,255`; `apply_support.py:206`; `_context.py:218`; `_module_update.py:1445,1472`; `remove_command.py:682`; `_module_push.py:117`; `_deploy_steps.py:28,66,92,99,106,165`; `interaction.py:83` |

**Already consistent:** the shared abort covers every terminal decline, and noninteractive flags deliberately cover four workflows. **Resolved:** `deploy-cancellation-exit-code` (SA350 a). **Exceptions:** completed idempotent no-op apply is success, and declining an optional feature while continuing is not terminal cancellation; the reviewed suite classifies those separately. No blanket operator exception to cancellation meaning was found.

**Probe (historical) — incomplete prerequisite and decline:** before SA350 (a), dirty-tree, dependency and lockfile preflight branches could terminate deploy successfully without deployment, and CLI tests pinned some cancellations to zero. The reviewed suite now rejects a zero terminal exit and accepts optional/no-op success.

### K — Observability semantics

| Source value / state | Members / count | Source |
|---|---|---|
| present local logger; inspected splits preserve facade channels | analytics, auth, billing, blog, forms, listings, notifications, orgs / 8 | services; auth `_logging.py`; billing `_subscription_mutations.py:52`; forms `_email.py:27`; notifications `_delivery.py:33`; orgs `_debug.py:23` |
| local getLogger absent in source search | backups, CRM, social, storage / 4 | `P(m)` source search; core/caller logging may apply |

**Already consistent:** no equal telemetry name with demonstrated differing unit or meaning found. **Items:** none. **Unknowns:** complete security/audit event `extra=` classification, dashboards and redaction review; local logger absence imposes no demonstrated cost. Historical `structured-log-fields` remains unverified.

### L — Files, packaging, generation

| Effective required files / state | Members / count | Source |
|---|---|---|
| present manifest, adapter, services, apps, py.typed, poetry.toml, pyproject, README | M / 12 | Each module root/P(m); `_core_corpus.py:185` discovers source |
| present own public URL/templates only as applicable | Purpose-dependent M / 12 classified | Manifests and module files; rules 7/8/11/18 |
| unknown emitted package/bundled-output parity | M plus workspace packages | No builds or generation performed |

**Already consistent:** no placeholder module directories, one module-owned adapter source. **Items:** guide conflict under O rather than another runtime L item. **Unknowns:** current generated outputs/wheels, user-owned files in external projects. Frozen migration helper copies are historical artifacts, not a demand to rewrite applied files.

### M — Tests and conformance evidence

| Evidence state / value | Members / count | Source |
|---|---|---|
| present test_apps and test_services | M / 12 | Module tests directories |
| present test_migrations | Model-owning modules / 10 | Same; analytics/storage no models |
| present isolation and RLS-boundary files | billing, blog, CRM, forms, listings, social / 6 | Respective test files; tenant count 4/4/7/4/1/2 |
| present shared collection hooks | M / 12 | conftest imports; notifications wraps shared hook at conftest:126 |
| supplied-run-evidence | none / 0 | Historical narrative/source tests do not supply bound run results |

**Already consistent:** automatic file discovery and purpose-based suite membership. **Items:** no new M item. **Unknowns:** all tests remain unrun; file presence does not establish full behavioral inclusion or closure of prior resolutions. Positive/negative controls for each new item are proposed in §5.

### N/U — Tooling, gate parity, release trust: Table U.1

| Declared effective contexts | Named gates / count | Source |
|---|---|---|
| local serial+parallel, hosted, publish | core-compat, module-core-imports, module-app-declaration, org-context-primitives, csrf-exempt, project-contract-vintage, gate-suites, dependency-vulnerabilities, security-static-analysis, website-migration-smoke, generated-deploy-posture, generated-project-automation, workflow-security, secret-scanning, module-conventions, split-facade-imports, migration-freeze, security-negative-probes, generated-workflow-lint, migration-hashes / 20 | `scripts/gate_registry.json`, names prefixed `check-`; publish workflow gate region |
| hosted only | check-commit-testimony / 1 | Registry |
| local only | quality / 1 | Registry, recorded policy distinction |
| publish + e2e-trigger | frontend-proof, smoke-install / 2 | Registry |
| publish only | check-module-seals / 1 | Registry; release policy:118-124 |

All 25 partition 20+1+1+2+1. **Already consistent:** generated projections follow declared membership, and the schema now rejects any local+hosted omission before projection. **Resolved:** `publish-context-conformance` (SA351). **Exceptions:** local-only quality, hosted-only testimony and publish-only seals have different contexts. **Unknowns:** actual CI runs/branch protection; no bad release established.

**Tooling/package source table:** all 16 version/Python constraints align at 0.90.0/Python 3.14; all 12 modules use their fixed pytest/coverage template and root mypy sections. Fifteen package pyprojects explicitly use the narrower recorded Ruff selection; the convenience `quickscale` package inherits root Ruff. This variation is explicitly documented in `implementation_contract.md:487`, not an audit preference. Backups keeps stricter mypy; allowed relaxations govern other modules. **Release classes:** core/CLI/convenience package (3) use coordinated public wheel publication; devtools (1) is maintainer-only; modules (12) use immutable split tags/embed. Capability/trust classes justify distinct artifact paths. Actual built artifact binding is unknown.

**Probe (historical) — add gate and release:** before SA351, a registry-only omission of publish could be faithfully generated into every station. The schema now rejects the omission before projection, and both formerly affected gates run on the publication path; local preflight is no longer asked to compensate.

### O — Documentation/governance: Tables O.1/O.2

| Effective source value / state | Members / count | Source |
|---|---|---|
| present required README headings and five Extending subsections | M READMEs / 12 | Every README; `_docs_readme.py`; rule 38 |
| present current doc-index link | docs-content / 40 | `docs/index.md`; naming-conventions link present; `START_HERE.md:28` |
| present mandatory manifest and no-fallback admission rule | architecture guide / 1 | `module_architecture.md:192,206,353-358` |
| manifest/adapter required, no fallback | extension checklist / 1 | `module-extension.md:540-546`, linked architecture rule owner at :409 |

**Already consistent:** required outlines, indexed naming plan, generic loader admission, and the architecture guide's mandatory manifest rule. **Resolved:** `module-manifest-absence-guidance` (SA358). **Unknowns:** full README option/flag prose and every relative-link consumer were not revalidated by a run. Historical navigation repair stays source-observed; the index guard is now implemented and its focused suite passes, while the historical item's verification is unchanged. No team decision is changed by this audit.

**Probe (historical) — add a peer / inspect an incomplete embed:** before SA358, an author following the checklist reached an authoritative page promising all-immutable behavior without a manifest, while the supported loader always errors for a present directory missing its manifest. The corrected guide and the named admission-contract review now hold the four cases; an absent directory with non-strict inspection and a historical manifest lacking a vintage ID remain explicitly different contexts.

### P/Q — Frontend policy and presentation: Table P.1

| Effective ordinary SaaS selection surface / state | Members / count | Source |
|---|---|---|
| present: active organization shown without a selector or New action | OrgSwitcher / 1 | Theme `components/orgs/OrgSwitcher.tsx`; mounted `components/layout/Sidebar.tsx` |
| present: workspace opening through the document select route; no ordinary create action | OrgListPage / 1 | Theme `pages/orgs/OrgListPage.tsx`; orgs `orgs/<slug>/select/` view |
| authoritative reusable policy: one ordinary-user org, no switcher | Applies to both / 2 | `decisions.md:162-174,705`; `organizations.md:155,581,687` |

**Already consistent:** selected client calls share `useApi.ts` JSON/error/CSRF handling; loading/error/empty/success were read on org list. **Items:** none. **Exceptions:** solo hides these surfaces; operator VIEW-AS is separately sanctioned, not an exception for ordinary SaaS users; a legacy multi-membership account retains the organizations page's document-navigation selection. **Unknowns:** whole theme accessibility, stale/account races, all mutation states and custom project themes. No security behavior is asserted here.

**Q:** module translation is inert under explicit English-only rule 14. Theme browser locale dates and Django-rendered dates are different presentation contexts; no common mandatory formatting rule was found. Frontend Q remains partial, not silently inert.

### R — Compatibility, rollout, retirement

| Effective declaration / state | Members / count | Source |
|---|---|---|
| present manual class, content_check declared | 55 contract IDs | `project_contract.yml:94-802`; full member receipt in reconcile-tooling ledger |
| present informational class | 13 IDs | Same declaration; changes with no project runtime behavior |
| present package class | sa334a, sa334b, sa339a, sa339b, sa339b-surface / 5 | Declaration:794,812,820,828,836 |
| present managed class | sa276-managed-seam-types, sa276-seam-manifest-rendering / 2 | Declaration:510,527 |
| region class | absent / 0 | Closed class vocabulary permits it; no current step uses it |

Denominator 75 IDs, 138 nested adoption instructions; no extrapolation from indentation grep. **Already consistent:** five-class vocabulary agrees across loader/gate; all 55 manual steps declare a check, consumed by `adoption_verification.py:197,237` and CLI preflight/recording. Module manifests/pyprojects share release stamp. **Items:** none; the SA349 adoption step carries the organization-list migration and no invented mixed-version promise. **Unknowns:** whether each contains/hash predicate fully proves all prose obligations, actual adoption, downgrade/restore results. Former unread-check gap 33 has a consumed source path; this does not prove its execution passed.

### S — Asynchronous work and delivery

| Effective role / state | Members / count | Source |
|---|---|---|
| incoming provider event dedupe/ordering path present | billing, notifications / 2 | Billing services:94-154/locks:63; notification `_webhooks.py:267-359` |
| post-commit senders | forms, orgs / 2 | F table paths |
| background operation launch | backups / 1 | services:483-647 |
| best-effort SDK queue | analytics / 1 | services:130,241 |
| not-applicable to named delivery subgroup | auth, blog, CRM, listings, social, storage / 6 | Only selected local synchronous effect paths; framework async unknown |

**Already consistent:** notification logical acceptance is not provider delivery; incoming dedupe does not promise exactly-once outgoing effects. **Items:** none. **Unknowns:** reply-lost sends, replay windows and recovery; no uniform safeguard invented solely from missing evidence.

### T — Lifetime, capacity, recovery

| Effective role / state | Members / count | Source |
|---|---|---|
| cached client replacement/shutdown path | analytics / 1 | services:45-72,102-162 |
| operation/framework client ownership | billing, notifications, storage / 3 | I table paths |
| background child ownership/recovery | backups / 1 | services:483-672 |
| unknown broader member lifetime | auth, blog, CRM, forms, listings, orgs, social / 7 | No common numerical policy inferred |

**Already consistent:** workload-specific ownership can differ. **Items:** none. **Unknowns:** total SDK deadlines/cleanup, fleet capacity and restored deployment behavior. Analytics failed initialization caches a disabled client until settings/process changes; without an eventual-retry promise this is a residual question, not confirmed drift.

### V — Data lifecycle and sensitive copies

| Declaration role / state | Members / count | Source |
|---|---|---|
| present module-owned personal-data declarations | auth, backups, billing, blog, CRM, forms, listings, notifications / 8 | Respective AppConfig `personal_data_declarations` |
| central own/contrib/third-party declarations | orgs / 1 | `_personal_data.py:241,297`; own boundary/capability |
| no module model declarations | analytics, storage / 2 | No models |
| declarations absent; no user-linked fields established in census | social / 1 | AppConfig/models; no claim about every possible sensitive copy |

**Already consistent:** KEEP_LINK, reasoned exclusions and anonymization execution depend on data subject/role; non-user contacts and organization content are not automatically account-erasure fields. **Items:** no new lifecycle conformance claim. **Unknowns:** complete store/cache/log/artifact copies, project custom models, retention and restore treatment. Companion structural concerns remain separate and private where necessary.

## 5. Coherence items

### Item 1: J — terminal cancellation must not report success

**ID / kind / status:** `deploy-cancellation-exit-code` · rule-violation · resolved 2026-11-06. Promoted the previous standalone lead and includes the additional push workflow. **Population/context:** six CLI terminal-cancellation workflows, Table J.2; two were affected, four conformed, zero unknown for this named path.

**Post-snapshot resolution.** SA350 (a) routes the push confirmation and every deploy-railway terminal preflight through the shared abort, so a decline exits 1 with the command's cancellation message. `test_cli_terminal_cancellation.py` adds the reviewed six-workflow contract: it discovers every command-package confirm/input call site, requires a reviewed terminal/optional/action semantic case for each, proves the six workflows are registered commands, and exercises a terminal decline plus the optional/no-op distinctions; the focused CLI suite passes.

**Difference and cost — defect, ambiguity (historical).** A declined push returned normally; five declined deployment preflights exited zero. Shell callers using process status or `&&` could continue as though the requested operation completed. The recorded mapping is global in [user_manual.md:567](../technical/user_manual.md#43-planapply-commands) and `commands/interaction.py:10-18`; tests pinning zero did not establish a policy exception. No remote mutation was needed to reach these branches. `--yes` remains explicitly limited to four commands.

**Declared/recommended rule (existing):** Every terminal operator cancellation of a QuickScale CLI operation exits 1. Completed idempotent no-ops exit 0; declining an optional feature while continuing is not terminal cancellation. Usage errors retain 2. No alternative convention is proposed for this settled meaning.

**Enforcement:** `test_cli_terminal_cancellation.py` requires every prompt call site to carry a reviewed semantic case and exercises each of the six terminal declines; the behavioural cases assert the aborted exit, while completed/no-op 0 and usage error 2 keep their existing controls. Command discovery alone cannot infer the semantic difference between optional choices and cancellation, so the reviewed registry holds that classification. State observed-in-source; gap 35 closed.

**Migration / acceptance:** the CLI owner changed both callbacks to the shared abort, replaced the contradictory zero-exit tests, and documented the scripting change in the user manual and changelog. No name/data migration; successful no-op handling is unchanged. Acceptance: the six terminal cases plus positive exceptions produce the stated codes; the focused CLI suite supplied that evidence on 2026-11-06. **Confidence:** high; independently verified callbacks, catches, callers, tests, and declared scope. **Hand-off:** none — resolved.

### Item 2: J — failed provider reconciliation needs a failed final status

**ID / kind / status:** `command-failure-exit-contract` · rule-violation · resolved 2026-11-06. **Population/context:** all 17 first-party commands under rule 17; Table J.1. One was affected; fourteen commands translated selected expected failures to `CommandError`, and the two forms helpers have no expected-failure branch. All seventeen conform.

**Post-snapshot resolution.** SA350 (b) separates informational refusals from operational errors in `quickscale_billing_reconcile_checkouts`. The purchase pass returns its provider errors instead of flattening them into refusals, pending customer-resolution states are classified as refusals, and the command keeps processing later organizations, prints the summary, then raises one `CommandError` when any actual provider lookup, malformed response, configuration or reconciliation error occurred. `billing/tests/test_management_commands.py` exercises provider failure followed by later organization progress, a dry-run lookup failure, a malformed provider status, and the no-work, live/pending, successful-reconciliation and successful-dry-run positive controls.

**Difference and cost — defect, ambiguity (historical).** [Billing reconciliation](../../quickscale_modules/billing/src/quickscale_modules_billing/management/commands/quickscale_billing_reconcile_checkouts.py#L68) caught actual provider `BillingError` at :133/:140, flattened it into refusal text, then ended normally after the :87 summary. Cron/shell or pre-removal orchestration could not carry the promised nonzero expected-failure meaning. Test `billing/tests/test_management_commands.py:345-382` demonstrated this supported failure input in source; it was not run. Continuing later organizations is useful and need not imply a successful final exit.

**Declared/recommended rule (existing):** Under convention rule 17 (:444-447,:470), a command that encounters an actual operational failure reports it by `CommandError` and nonzero completion. A batch may retain independent successful progress and report aggregate failure after its summary. A successful provider inspection finding a live/pending reservation is a valid business outcome, not automatically a failed command.

**Enforcement:** `_package_commands.py:_raise_findings` checks raised exception types; it does not prove caught failures eventually affect completion, so the behavioural control lives in `billing/tests/test_management_commands.py`: it injects a provider failure followed by a successful organization, asserts later progress remains, then expects final `CommandError`; it accepts no outstanding work, successfully reconciled results, legitimate live-session reports, and successful dry-run, while a dry-run lookup error is still failure. State observed-in-source; gap 38 closed.

**Migration / acceptance:** the billing/command maintainer role separated actual errors from informational refusals, preserved partial progress, and updated the source test and README completion semantics. No rollback of previously successful organizations merely to change status; no schema/identity migration. Release notes explain newly visible failures to automation. Acceptance: the focused billing command suite passed on 2026-11-06. **Confidence:** high for the provider-error path; broad unknown paths remain explicit. **Hand-off:** none — resolved.

### Item 3: U — publish membership must follow the full-coverage policy

**ID / kind / status:** `publish-context-conformance` · rule-violation · resolved 2026-11-06. **Population/context:** 20 registry gates required locally and hosted, within 25 total; Table U.1. Two were affected, eighteen conformed, zero unknown declaration values.

**Post-snapshot resolution.** SA351 added the publish context and metadata to `check-module-app-declaration` and `check-gate-suites`, and the registry schema now rejects any local+hosted gate that omits publish before projection generation. Controls cover the rejection, the projection-regeneration case, all-four membership, the valid single-context gates, and both commands in the publish workflow; `make check-gate-suites`, `make check-gate-parity`, and `make check-ci-gate-generation` pass.

**Difference and cost — tax, ambiguity (historical).** Registry rows for app declaration and gate suites omitted publish, and the full publish workflow invoked neither indirectly nor directly. Release authors had to independently establish verdicts that the stated full-coverage tag run appeared to supply. This was a supported policy/guard hazard, not proof a failing artifact shipped. Local preflight was real counterevidence, but [release policy:101-115](../technical/release_gates_policy.md#publish-path-gate-coverage) explicitly requires publish re-verification instead of trusting upstream.

**Declared/recommended rule (existing):** Every conformance gate required in local and hosted contexts also belongs to publish and is projected into that workflow. Exceptions require recorded capability-specific policy and metadata; redundancy/cost cannot waive publish. Publish-only seals and separately scoped quality/testimony remain valid variants.

**Enforcement:** `_gate_registry_schema.py` now validates the implication directly: a gate declaring local and hosted contexts without publish fails before projection, even when a regenerated workflow would agree with the omission. Accepting controls cover all-four membership and the valid single-context gates; projection controls assert both commands on the publication path. No new station was added merely to check the existing registry. State observed-in-source; gap 36 closed.

**Migration / acceptance:** the release/gate maintainer role added both publish context/metadata rows and regenerated the established projections; no second hand-maintained list was introduced. No runtime API or persisted-name migration. Acceptance: implication controls pass and the exact tagged-commit publish path executes both commands; the schema, projection, gate-suite, and roadmap controls supply that evidence. **Confidence:** high, cold-verified all rows and full workflow. **Hand-off:** no live technical defect asserted; release-contract remediation is complete.

### Item 4: H — the organization collection satisfies the shared list contract

**ID / kind / status:** `http-api-shape` · rule-violation · resolved (2026-11-06) · `regressed: true`. Stable historical ID, first seen 2026-09-26; `regressed` records the missed-member closure, not a claim a new commit caused the behavior. **Population/context:** twelve first-class JSON collections; Table H.1.

**Current state — resolved.** `OrgApiListCreateView` returns one bare page sized by `QS_ORGS_ORGANIZATIONS_PER_PAGE`, ordered by organization name then id, and answers `[]` past the end. The generated `useOrgs` hook follows pages until the empty page, and `OrgListPage`/`OrgSwitcher` read the bare array, so no organization is silently dropped. The manifest no longer declares the envelope type; a user-owned page that imported `OrgListResponse` adopts `OrgSummary[]` through the project-contract step and release note.

**Declared/recommended rule (existing):** Every first-class resource collection GET uses a module paginator subclassing core's `PlainListPagination`, naming its manifest-owned page-size setting: bare page arrays and empty results beyond the end. Detail/composite/schema documents are outside this collection role; embedded arrays alone do not classify an endpoint.

**Enforcement:** the module-convention detector now discovers first-class collections from mounted `api/` routes and router registrations before validating declarations: a DRF list view or viewset list route, a bare-list GET, or a one-list-key GET body is a collection, while a detail route, a composite document, a POST-only action and an upload endpoint are accepted. A discovered collection must declare a `pagination_class`; the separate declaration check still grades whether that class subclasses core's paginator and names its page-size setting. Synthetic controls reject an unpaginated plain API list, an unpaginated DRF `ListAPIView` and an unpaginated router list, and accept a composite document, a scalar document and a multipart upload; a shipped-corpus control pins the twelve view classes. The focused orgs suite exercises bounded, disjoint pages and empty termination over a fixture dataset. Gap 37 is closed.

**Migration / acceptance:** the orgs/API/theme maintainer roles shipped the manifest setting/paginator, the `frontend_resources` change, the managed hook output and the `useOrgs` consumers together. `useOrgs` follows pages to the empty page; `OrgListPage` and `OrgSwitcher` read the array. The user-owned theme adoption is a manual project-contract step and a release-note upgrade step; modules change together, and no alias was added under rule 6. The focused orgs tests and the generated-theme Vitest suite supply the paging and consumer evidence; a live deployment is not claimed. **Confidence:** high; response, manifest, consumers, generated hook and the discovery check were re-read, and the shipped-corpus control passes. **Hand-off:** none — resolved. The original 2026-11-04 observation and `last_verified` remain in the reconciliation log.

### Item 5: P — ordinary SaaS selection UI must conform to the recorded membership decision

**ID / kind / status:** `saas-workspace-selection-policy` · rule-violation · resolved (2026-11-06). **Population/context:** two ordinary-user SaaS selection surfaces under one explicit reusable decision; Table P.1. Both surfaces originally violated the rule; the generated theme now follows the session-authority contract.

**Current state — resolved.** The sidebar's `OrgSwitcher` shows the active organization's name and offers no selector, no workspace list, and no second-organization create action; its only create link appears while the account has no membership (first onboarding). `OrgListPage` no longer offers a create action for a member account and opens each workspace through a full document navigation to `/orgs/<slug>/select/`, which the orgs module handles with its membership-scoped `OrgSelectView`: it records `ACTIVE_ORG_SESSION_KEY` and redirects to the organization page, so flat blog, listings, and CRM content resolve the selected organization. A legacy multi-membership account keeps that document path for each retained membership; no membership row is created, rewritten, or deleted.

**Declared/recommended rule (existing):** Ordinary-user generated SaaS UI follows the recorded single-organization/session-authority policy and exposes no organization switcher. Operator VIEW-AS stays a separately sanctioned operator context. Enabling multi-organization UX requires an explicit replacement decision and its full contract; the audit does not make that decision or accept the divergence.

**Enforcement:** `orgComponents.test.tsx` asserts the sidebar renders no combobox, New action, or create link for a member account and shows the active organization; `orgListPage.test.tsx` asserts the organizations page has no member-account create action and its workspace links target the document select route; `test_react_theme_integration.py` pins the generated components. `test_middleware.py` exercises first selection without a session, retained A→B selection, flat blog/listings/CRM content after each selection, non-member/unknown-slug refusal with an unchanged session, solo-mode hiding and the superuser operator path. The focused orgs integration suite and the generated theme's Vitest suite passed on 2026-11-06; the full release gate is not claimed here. Gap 40 is closed.

**Migration / acceptance:** theme/orgs contract maintainer roles aligned both surfaces and retained legitimate initial onboarding. Existing user-owned themes keep their files until they adopt the current theme components and the orgs module route; the release note carries that step. No persisted memberships were reinterpreted. **Confidence:** high for the two UI surfaces, the document route and the session/flat-content behavior; no deployment assertion. **Hand-off:** none — resolved. The original 2026-11-04 observation and its `last_verified` remain in the reconciliation log.

### Item 6: D — ordinary-user organization creation must preserve the membership policy

**ID / kind / status:** `saas-organization-creation-cardinality` · rule-violation · resolved (2026-11-06). **Population/context:** two public creation transports in ordinary authenticated SaaS context; Table D.2. Both affected at the original audit, zero unknown for this bounded path. This is the membership invariant, independent of Item 5's presentation rule: hiding a picker does not prevent another membership.

**Current state — resolved.** Both `OrgCreateView.form_valid` and `OrgApiListCreateView.post` call the shared `OrgCreateForm.save`, which locks the acting user row inside its transaction, rechecks the membership set, and raises a validation refusal when the user already belongs to an organization. The HTML view re-renders the form with a non-field error; the JSON view returns a 400 field map. The refusal creates no organization or membership row and leaves the active-organization session unchanged. The guard is exercised for both transports, for two concurrent first creations, and alongside unchanged invitation acceptance and operator membership add. `decisions.md:164` remains the rule.

**Declared/recommended rule (existing):** Ordinary-user SaaS organization-creation entry points must allow first-organization onboarding and must not add another organization membership to an already-member user. Apply this invariant at the shared mutation boundary, including concurrent attempts. Platform/operator membership rules and future-capable storage remain separate; no global single-column user uniqueness constraint is prescribed.

**Enforcement:** `quickscale_modules/orgs/tests/test_org_creation_policy.py` covers the accepting first create, both transports' rejecting second create, the per-user concurrency case, cross-organization invitation acceptance and admin membership add. Pair uniqueness remains `(user, organization)`; no global user-membership constraint is added. Acceptance is the full owning orgs integration suite, which passed with these controls on 2026-11-06.

**Hand-off:** none — resolved. The original 2026-11-04 observation and its `last_verified` remain in the reconciliation log. **Confidence:** high; source, focused controls and independent review inspected.

### Item 7: O — module admission guidance must not promise manifest-less compatibility

**ID / kind / status:** `module-manifest-absence-guidance` · rule-violation · resolved 2026-11-06. **Population/context:** two linked module-authoring guides; Table O.2. The architecture guide conflicted, the extension checklist conformed, and all twelve modules contain manifests.

**Post-snapshot resolution.** SA358 replaces the obsolete all-immutable promise with the presence-state admission rule and adds the named §8 Module Admission Contract Review to `module-extension.md`. The review records the valid-present, incomplete-present, absent-directory and historical-content cases against the supported loader and the extension checklist; the doc checks pass and the existing loader negative controls support the rule.

**Difference and cost — tax, ambiguity (historical).** The former `module_architecture.md:206` promised modules without manifests were all-immutable directly beside its mandatory-manifest constraint at :192; the extension checklist requires manifest-derived adapters with no fallback (:540-546). Authors following that checklist were sent to contradictory authoritative instructions. The supported embedded loader (`manifest/loader.py:513-545`) always errors for a present module directory lacking its manifest; a low-level delta helper's missing-map behavior is not an admission exception.

**Declared/recommended rule (existing):** Every present managed first-party/embedded module requires a valid `module.yml` and its required adapter; missing manifest is an explicit error. Non-strict inspection may return no module for an absent directory. Historical manifest-content exceptions, such as a missing vintage ID, do not permit a missing manifest file.

**Enforcement:** actual admission/negative source tests enforce missing-file refusal, and the corrected architecture bullet now agrees with them. The named §8 Module Admission Contract Review in `module-extension.md` walks the linked add-one-more guide against the supported admission contract for valid-present, incomplete-present, absent-directory and historical-content cases; the review holds the meaning, because a string scan alone cannot establish semantic consistency. State observed-in-source; gap 39 closed.

**Migration / acceptance:** the module-authoring documentation maintainer role corrected the obsolete architecture bullet, rechecked linked guidance, and recorded the review of valid-present, incomplete-present, absent-directory and historical-content examples. No runtime compatibility, data or identity migration was needed; no fallback was added. Acceptance: the evidenced review under the named module-contract review step, with the doc checks and the existing loader negative controls supplying supporting evidence. **Confidence:** high, cold-verified against exception/caller searches. **Hand-off:** none — resolved.

## 6. Proposed rules

No new behavioral convention is proposed: no confirmed open item remains and the queue audits existing recorded rules. The paste-ready statements in §5 restate applicability and explicit exceptions for compliance. The former proposed collection-discovery policy — discover/classify first-class collection GETs and verify paging outcomes rather than validating only declarations that happen to exist — is now implemented in the module-convention detector and recorded under §4's H table; it is no longer a proposal.

## 7. Enforcement gaps

**No unique open rule/check gap remains**, no multiplication by affected member. Gap 32 is closed by the automated-prompt discovery controls, gap 34 by the tracked-document discovery suite, and gap 37 by the discovered collection suite and its shipped-corpus control. Gap 35 is closed with the reviewed terminal-cancellation suite, gap 36 with passing schema and projection controls, gap 38 with the billing command behavioural controls, gap 39 with the corrected guide and named admission-contract review, gap 40 with the policy-aligned theme tests and document selection route, and gap 41 with the shared creation guard and its focused controls. Existing rule 40 partition coverage is not proof every semantic clause is held.

| Gap ID | State / scope | Evidence and proposed control | Linked item |
|---|---|---|---|
| 32 | closed | The non-interactive prompt scan derives the plan/apply/update/remove call trees and rejects a direct prompt unless it routes through the shared helper or a reviewed manifest-default owner; accepting controls cover manifest defaults and separately scoped operator commands | Standalone enforcement weakness |
| 34 | closed | The documentation suite discovers every tracked content doc under `docs/`, accepts the releases directory link and the documented agent include, and rejects an orphan without editing an index list; the authority-language checks stay limited to the **A** documents | Historical planning-naming-doc-unindexed |
| 35 | closed | The reviewed six-workflow contract discovers every prompt call site and requires a terminal/optional/action semantic case. It rejects an unclassified prompt, an unregistered workflow and a zero terminal exit, while accepting optional declines/no-op success | deploy-cancellation-exit-code |
| 36 | closed | The registry schema rejects a local+hosted omission before projection; accepting controls cover all-four membership and valid single-context gates, and both formerly omitted commands run in the publish workflow | publish-context-conformance |
| 37 | closed | The detector discovers mounted API collections (router list routes, DRF list views, bare-list or one-list-key GET bodies), rejects an omitted paginator, and accepts detail routes, composite documents, POST-only actions and multipart uploads; the shipped-corpus control pins the twelve collections, and the focused orgs suite covers bounded disjoint pages and empty termination | http-api-shape |
| 38 | closed | The billing command returns operational errors after the retained progress and summary, while live/pending refusals stay successful; the command suite covers provider failure followed by later progress, dry-run failure and the positive controls | command-failure-exit-contract |
| 40 | closed | The generated theme tests require the active organization without a selector, no member-account create action, and document selection; the orgs controls cover onboarding, legacy A→B, flat content, refusal and the operator path | saas-workspace-selection-policy |

Historical closed gaps 21,22,23,25,26,28,29,30,31 retain last-known closure with current acceptance unknown; source rechecks are recorded in scratch/history. Gaps 32, 34, 35, 36, 37, 38, 39 and 40 closed on 2026-11-06 with passing focused controls. Gap 41 closes with the 2026-11-06 shared creation guard and its focused controls; its full-suite acceptance is recorded in the reconciliation log. Duplicate old gap 30 is one gap, not two. Gap 33's former unread-content-check claim is no longer true: `adoption_checks.py:192-220`, `adoption_verification.py:197,237`, and CLI recorder/preflight/confirmation/postwrite consumers hold that source path; retain closure without claiming a run. New gaps 37/38 were different clauses from historical published-gate/computed-dispatch gaps 25/21; both are closed.

Controls reach `.github/workflows/ci.yml:541-567` through `make check-module-conventions`; the aggregate lists that job. Registry stations generate local/hosted/publish projections. Actual required branch statuses are unknown. No broad waiver or ignored run is inferred merely because this audit did not execute a station. The runtime-package equality detector's possible inverse-set omission is pending wider guard tracing and is not counted among any open gap.

## 8. Consistent by design

- Foundations publish approved extension bases; features consume services/capabilities. Required-module selection cycles and Python import cycles have different meanings.
- Analytics capture is explicitly best effort. Notifications accepts a logical durable message and tracks recipient delivery separately; forms/orgs nonfatal post-commit sender behavior follows the recorded Notifications Contract. Billing's failed-lookup exit is a separate, resolved command-outcome rule.
- Backups' private snapshot builder constructs a core-owned immutable policy; other modules own local dataclass snapshots. Revisit if ownership changes or another module copies it with actual contributor cost.
- Only scheduled provenance is refused when a module is off; manual/admin command use differs deliberately. Three commands claim scheduling, not seventeen.
- A deploy/push operator workflow may remain prompted without `--yes`. This does **not** waive the global terminal-cancellation exit meaning; the previous report conflated these scopes.
- Admin operator selection and ordinary content authority are distinct recorded contexts. Revisit operator-only assumptions if delegated/non-operator admin access is introduced; no new security decision is made here.
- Composite API documents, upload/parser exceptions and provider webhook authentication/throttle rules differ by role. A composite payload is not paginated merely because it contains an array.
- Abstract model index naming and frozen migration helper copies have explicit extension/history exceptions. New migrations should follow current shared helpers without editing frozen applied files.
- Core/CLI's listed vocabulary exceptions remain accepted under `core-cli-module-knowledge`, original decision 2026-10-13 and current rule 37. Thirteenth module/new module-named apply step remains the review trigger; neither fired in this population.
- Module English-only policy, root-only module mypy configuration, stricter backups typing, recorded narrower Ruff selection, and different release paths for different artifact classes are settled variations.
- Naming conventions are decided (2026-11-07): product names use `qs`, every QuickScale-defined variable uses `QS_`, and the package/label rename slices remain unscheduled; the conformance check accepts both package spellings until those slices land. The former undecided-draft questions are settled, not carried.

## 9. Hand-offs

### To the technical audit — linked live defects

No live technical defect is handed off: `command-failure-exit-contract` is resolved by SA350 (b), and Table J.1 and Item 2 carry the evidence.

`http-api-shape` is resolved: the organization list answers a bare page, the generated theme follows every page, and the module-convention detector discovers collection roles before validating declarations. Publish-context coverage, terminal cancellation, failed provider reconciliation and module admission guidance were policy/latent guard hazards, not demonstrated bad artifacts, and SA351, SA350 and SA358 now close them. No current item is presented as a reproduced technical incident.

### To the architectural audit — structural roots / standalone leads

- **core-cli-module-knowledge:** accepted/watchlist correspondence retained; no trigger fired and no replacement design prescribed.
- **backups-restore-gate-env-coupling:** previous structural lead remains a recorded target/implementation question; the current architecture report declines a new finding because both adapters consistently share the same fail-closed gate and no second host demonstrates compounding cost. Do not turn it into a sibling finding.
- **Generated contract adoption:** source class/check/consumer paths re-read; 75 top-level steps / 138 nested instructions are the current denominators after the new package capability steps. Actual replay/adoption is unrun. This count correction is not another structural finding.

### Incoming companion leads and privacy

Both companions were read only after the fresh review. The membership lead also led to a separately cold-verified creation-cardinality rule (Item 6). The prompt/exit lead independently survives as Item 1; the ordinary-user selection-policy lead independently survives as Item 5. Their related technical behavior remains the technical audit's responsibility. Admin context differences retain their explicit premise rather than becoming a fabricated structural root. Sensitive unfixed technical/lifecycle leads, including prior security watch questions, are high-level here; identifying evidence/dispositions are outside the repository at `/tmp/quickscale-coherence-v3-20261104/private-companion.md`. They were not independently confirmed by this conformance audit and are not counted as coherence items.

## 10. Catalogue additions and residual work

No new aspect letter: all findings fit A–V. New populations make CLI terminal outcomes, first-class collections and publication gates explicit rather than hiding them inside the twelve-module table.

**Add-one-more probe (paper):** a module author follows the fixed manifest/package/adapter/service/README contract, registers root editable dependency and mypy section, and deliberately updates release inventory/count plus applicable presentation catalogs. Those inventory edits are a recorded closed-release contract, not automatically a tax finding. The formerly conflicting no-manifest instruction is Item 7, now corrected and covered by the named admission-contract review. A new first-class list needs the shared paginator and role classification (Item 4); a new local+hosted gate needs publish membership enforced by implication (Item 3). New prompts must distinguish optional continuation from cancellation and join the correct command coverage. No generators were run.

**Failure/change probes beyond the attached tables:** add/disable/remove was traced through manifest discovery, settings registration, scheduled-off and command capability source. Upgrade/rollback was reviewed through lockstep, retired-name refusal, frozen migration constraints and manual/package adoption, with execution unknown. Lost reply/ack and duplicate/reordered provider events were source-walked in billing/notifications; outbound exactly-once behavior was not inferred. Permission/config/secret changes were reviewed through role/own-setting/snapshot responsibilities, with deployment rotation/revocation behavior unknown. Delayed/cancelled operations were compared in the terminal CLI and provider batch; background recovery/deadlines/capacity remain partial. No fault injection ran.

**Pending candidates/questions, excluded from totals:**

| Lead | Disposition / evidence needed |
|---|---|
| notifications-validation-status | Exported service validation/template errors still lack explicit HTTP mapping, but no shipped uncaught API path established. Trace a real consumer before promotion |
| cli-inert-mypy-override | Root mypy ignores the CLI-local override; module-only prohibition does not govern CLI. No concrete cost established |
| SeamModule.app_label / auth account-template nesting | Context/exemption evidence, no demonstrated independent cost; external consumers/full template workflow not closed |
| leaf tenant-admin organization reassignment | Existing operator/leaf context can justify variation; project-owned child references change applicability and need a new review |
| naming-prefix-boundary / runtime-env-names / backup-database-url-near-collision | Settled 2026-11-07: every QuickScale-defined variable uses `QS_`, `QUICKSCALE_*` is retired, and the retired backup URL spelling is refused; package/label slices remain unscheduled. No namespace collision is inferred from similar spelling |
| runtime dependency set equality | One detector checks declared→runtime names; inverse guard coverage not fully traced. Search other gates/consumers and model a missing manifest dependency before claiming an unguarded rule |
| analytics initialization recovery | Same-settings initialization failure caches disabled client. Intended process-lifetime recovery promise unknown; standalone question, not sibling drift |
| command transaction placement | Storage read-scope helper opens atomic in a command module; literal rule wording is broad, but distinct purpose and no concrete additional cost prevented a fresh item. Clarify applicability during rule review; prior off/atomic ID remains unverified |

The final adjacent membership follow-up added Item 6; a subsequent model/manager/signal/caller counterevidence pass added no further independently decidable rule. Fresh notification acceptance-versus-delivery candidate was killed after the recorded Notifications Contract was read; stale Ruff narration was killed for insufficient concrete cost. Historic resolutions were not accepted anew. Deep SDK defaults, full dynamic dependency graph, every exported service path, every test body, all theme/accessibility/account-transition behavior, current artifacts, external project adoption, retention/restore and production assumptions remain explicitly partial/unknown. A complete check run, generated-output census, and deployed-state evidence require a separately authorized execution task; this read-only audit intentionally supplies no such verdict.

## 11. Questions that would change a rule

1. Has the single-organization/no-user-switcher decision been intentionally replaced outside the inspected sources? Items 5 and 6 follow the existing decision until a replacement is recorded; working UI and tests are not authority to waive it.
2. Are composite endpoints such as the members dashboard explicitly outside rule 9's list role? Item 4 needs no such exception, but an explicit classification prevents future over-refusal of valid composite documents.
3. Is analytics initialization failure intentionally process-lifetime disabling, or should unchanged settings retry after recovery? This affects the residual T lead, not an invented common retry policy.
4. Which historical resolutions still lack bound acceptance evidence? The named admission-contract review now exists for module-contract changes (SA358), but it does not cover other review-only or proposed-guard obligations.

## 12. Reconciliation log

The archived report's voice/ordering and stable IDs are retained in this structure. Original historical log follows the current entries; its statuses are historical, never current confirmed counts. No prior ID was dropped. The nominal historical 41-item census still has one unrecoverable, unitemized ID; no synthetic ID was invented for it.

**Lifecycle correction:** the previous report called many items resolved from source inspection while their checks were merely present or proposed. This audit preserves each last-known lifecycle, retains its original `last_verified`, and sets current resolution verification unknown when a bound guard/acceptance result or named review is unavailable. This is neither a new defect in each member nor a false reopening. Current source rechecks appear below and in receipts. Only `http-api-shape` was reopened on a directly verified qualifying violation; `regressed: true` is the lifecycle flag, with a missed-member correction rather than an alleged new code regression.

| Date — prior ID | Current reconciliation / limitation |
|---|---|
| 2026-11-06 — `http-api-shape` | resolved — `OrgApiListCreateView` returns one bare page sized by `QUICKSCALE_ORGS_ORGANIZATIONS_PER_PAGE`, ordered by organization name then id, with an empty past-end page; `useOrgs` follows pages and both theme consumers read the array; the module-convention detector discovers the twelve shipped collections, rejects an omitted paginator and accepts composite/upload/detail routes; focused orgs pagination controls and the generated-theme Vitest suite cover the migration; original last_verified "2026-11-04" |
| 2026-11-06 — `saas-workspace-selection-policy` | resolved — the generated SaaS sidebar shows the active organization without a selector or New action, `OrgListPage` removes the member-account create action and opens workspaces through the orgs module's `/orgs/<slug>/select/` document route, which records the session before flat content; first onboarding, legacy A→B, non-member refusal, solo hiding and the superuser path are covered by the focused orgs integration and generated-theme Vitest suites; original last_verified "2026-11-04" |
| 2026-11-06 — `saas-organization-creation-cardinality` | resolved — shared `OrgCreateForm.save` locks the acting user row, rechecks membership and refuses an existing member; both transports map the refusal; first-create, second-create/concurrency, invitation and admin controls landed; the full orgs integration suite passed on 2026-11-06; original last_verified "2026-11-04" |
| 2026-11-06 — `module-manifest-absence-guidance` | resolved — SA358 corrected the obsolete manifest-less compatibility promise and added the named admission-contract review; the review covers valid-present, incomplete-present, absent-directory and historical-content cases against `manifest/loader.py:513-545` and the extension checklist; doc checks pass; original last_verified "2026-11-04" |
| 2026-11-04 — `planning-naming-doc-unindexed` | unverified — prior resolved retained; docs/index.md:48 link present; gap 34 proposed guard unrun; original last_verified "2026-11-04" |
| 2026-11-04 — `generated-module-branches` | unverified — prior resolved retained; generic admin tag, module project_blocks, base settings MODULE_SETTINGS; emitted-output guard unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `notifications-anymail-wiring-split` | unverified — prior resolved retained; notifications adapter:117-155 owns ANYMAIL; base template:232 generic; guard unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `billing-feature-gate` | unverified — prior resolved retained; billing _settings.py feature gate; API exception mapping source, runtime acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `billing-admin-org-filter` | unverified — prior resolved retained; billing admin.py four tenant classes expose organization; behavior tests unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `forms-tenant-isolation-evidence` | unverified — prior resolved retained; forms boundary source covers four models and member view; database tests unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `tenant-suite-default-role` | unverified — prior resolved retained; forms/listings/social settings use restricted role; deployment overrides and run unknown; original last_verified "2026-11-03" |
| 2026-11-04 — `crm-null-org-legacy` | unverified — prior resolved retained; current non-null tenant model and append-only 0002; migration acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `public-read-marker-mixins` | unverified — prior resolved retained; billing/forms presentation markers, blog/listings system-org read mixins; guard unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `listings-publish-org-fallback` | unverified — prior resolved retained; services.py:68 explicit organization, no default; omission control unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `stale-isolation-narratives` | unverified — prior resolved retained; CRM/social inspected current isolation prose; named review acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `orgs-invitation-notification-failure` | unverified — prior resolved retained; postcommit sender catches NotificationsError and reads failed status; sender tests unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `core-cli-module-knowledge` | accepted — original 2026-10-13 decision/current rule 37; twelve modules, no trigger observed; source/decision reverified |
| 2026-11-04 — `readonly-admin-computed-fields` | unverified — prior resolved retained; runtime/admin.py:47 unions declared readonly fields; all-subscriber acceptance unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `webhook-unmatched-event-policy` | unverified — prior resolved retained; notification views.py ignored result and signed source controls; webhook tests unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `cli-module-name-branches` | unverified — prior resolved retained; rule 37 listed CLI exceptions and source detector; execution unknown; original last_verified "2026-11-03" |
| 2026-11-04 — `startup-presence-guard-copies` | unverified — prior resolved retained; four provider checks use shared module_settings_are_supplied; guard unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `throttle-rate-merge-copies` | unverified — prior resolved retained; manifest throttle_scopes and shared projection; full acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `readme-flag-coverage` | unverified — prior resolved retained; twelve heading census; full flag prose and passed guard unavailable; original last_verified "2026-11-02" |
| 2026-11-04 — `api-renderer-parser-pinning` | unverified — prior resolved retained; composed defaults; documented webhook/upload exceptions; response runs unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `theme-retired-error-shapes` | unverified — prior resolved retained; useApi.ts:65-116 current error parser; client test runs unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `superuser-escape-spelling` | unverified — prior resolved retained; public operator predicate/source call sites; complete guard acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `adapter-restates-manifest-validation` | unverified — prior resolved retained; all twelve generic adapters; no adapter regex found; semantic closure unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `command-off-refusal-and-atomic` | unverified — prior resolved retained; three scheduled helper paths; destructive support code inspected; read-only scope applicability unresolved; original last_verified "2026-11-03" |
| 2026-11-04 — `theme-request-paths` | unverified — prior resolved retained; selected seam consumers and documented host reservations; whole-theme census partial; original last_verified "2026-11-03" |
| 2026-11-04 — `test-ticket-ids-in-identifiers` | unverified — prior resolved retained; rule 29 detector/source naming inspected; full detector unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `test-harness-parity` | unverified — prior resolved retained; historical contract acceptance evidence unavailable; last_known 2026-10-16 retained; original last_verified "2026-10-16" |
| 2026-11-04 — `pyproject-residue` | unverified — prior resolved retained; all twelve package cov targets/root-only mypy; checks unrun; original last_verified "2026-11-03" |
| 2026-11-04 — `manifest-option-residue` | unverified — prior resolved retained; all twelve no implies; retirement declarations source; full acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-04 — `structured-log-fields` | unverified — prior resolved retained; review-only event classification incomplete; original 2026-10-16 retained; original last_verified "2026-10-16" |
| 2026-11-04 — `module-enabled-switch` | unverified — prior resolved retained; off-switch parity source controls; all effective URL/runtime paths unrun; original last_verified unavailable |
| 2026-11-04 — `markdownx-shared-mount` | unverified — prior resolved retained; storage owns manifest mount/settings; resolver execution unrun; original last_verified unavailable |
| 2026-11-04 — `tenant-authorization` | unverified — prior resolved retained; admin bases and selected guards inspected; full prior path acceptance unavailable; original last_verified unavailable |
| 2026-11-04 — `option-schema-and-validation` | unverified — prior resolved retained; shared manifest/startup vocabulary; exhaustive override/consumer closure partial; original last_verified unavailable |
| 2026-11-04 — `unauthenticated-status-code` | unverified — prior resolved retained; shared auth/gate source; no HTTP acceptance run; original last_verified unavailable |
| 2026-11-04 — `module-error-http-mapping` | unverified — prior resolved retained; mapped selected API errors; service-only notification validation remains pending; original last_verified unavailable |
| 2026-11-04 — `startup-checks-and-errors` | unverified — prior resolved retained; twelve settings registrations; selected invariant/retired checks; boot unrun; original last_verified unavailable |
| 2026-11-04 — `upward-name-references` | unverified — prior resolved retained; layer/reference source scan partial for dynamic strings; guard unrun; original last_verified unavailable |
| 2026-11-04 — `manifest-declared-surface` | unverified — prior resolved retained; twelve manifests/adapters; exhaustive option live-consumer closure unavailable; original last_verified unavailable |
| 2026-11-04 — `http-api-shape` | regressed — reopened, confirmed; historical list-pagination rule verified; prior closure missed orgs, not a newly introduced code regression |
| 2026-11-04 — `throttle-attachment` | unverified — prior resolved retained; manifest scopes and source classes inspected; effective all-endpoint acceptance unavailable; original last_verified unavailable |
| 2026-11-04 — `optional-sender-guard` | unverified — prior resolved retained; forms/orgs required notification guards; tests unrun; original last_verified unavailable |
| 2026-11-04 — `module-dependency-direction` | unverified — prior resolved retained; twelve requirements and public layering; dynamic closure/guard unrun; original last_verified unavailable |
| 2026-11-04 — `capability-collection` | unverified — prior resolved retained; closed core vocabulary, new listed read-scope capability; full collector guard unrun; original last_verified unavailable |
| 2026-11-04 — `command-flag-conventions` | unverified — prior resolved retained; all seventeen public flag declarations; no retired spellings; behavior acceptance unavailable; original last_verified unavailable |
| 2026-11-04 — `dependency-spec-sources` | unverified — prior resolved retained; historical description concerned cov targets; original broader meaning/acceptance not reconstructed; original last_verified unavailable |
| 2026-11-04 — `secret-env-var-names` | unverified — prior resolved retained; manifest defaults and listed vendor exceptions; complete projection/rotation acceptance unknown; original last_verified unavailable |
| 2026-11-04 — `session-and-host-names` | unverified — prior resolved retained; selected stemmed session/cache keys; dynamic host-name closure incomplete; original last_verified unavailable |
| 2026-11-04 — `model-basics` | unverified — prior resolved retained; 38 concrete plus 3 abstract source classes; inherited-runtime/guard acceptance unavailable; original last_verified unavailable |
| 2026-11-04 — `template-folder-depth` | unverified — prior resolved retained; allauth shim exception source; full effective loader check unrun; original last_verified unavailable |
| 2026-11-04 — `test-file-names` | unverified — prior resolved retained; required file census; complete allowed-name detector unrun; original last_verified unavailable |
| 2026-11-04 — `ticket-ids-in-shipped-source` | unverified — prior resolved retained; rule 29 source detector; whole-language/source acceptance unavailable; original last_verified unavailable |
| 2026-11-04 — `constraint-purpose-tokens` | unverified — prior resolved retained; approved abstract/concrete naming and controls; all-name token recount unrun; original last_verified unavailable |
| 2026-11-04 — `contract-vintage-identity` | unverified — prior resolved retained; four module vintage IDs and 73-step namespace inspected; adoption/rollback unrun; original last_verified unavailable |
| 2026-11-06 — `deploy-cancellation-exit-code` | resolved — push and deploy railway terminal declines use the shared abort; the reviewed six-workflow suite and focused CLI controls pass; original last_verified "2026-11-04" |
| 2026-11-06 — `publish-context-conformance` | resolved — SA351 added both publish memberships and metadata; the schema implication, projection currency, gate-suite, and roadmap controls pass; both commands are in the tagged publish path |
| 2026-11-06 — `command-failure-exit-contract` | resolved — billing keeps later organization progress and the summary, then raises `CommandError` for provider lookup failures, malformed provider responses and other actual errors; live/pending reservations and successful dry-run remain successful outcomes; the focused command suite passes |

New item/lead promotions this run: `deploy-cancellation-exit-code` (prior standalone lead); `command-failure-exit-contract`, `publish-context-conformance`, `saas-workspace-selection-policy`, `module-manifest-absence-guidance`, `saas-organization-creation-cardinality`. No new item was marked accepted or resolved during the 2026-11-04 audit run; the 2026-11-06 resolutions of `deploy-cancellation-exit-code`, `publish-context-conformance`, `command-failure-exit-contract`, `saas-organization-creation-cardinality`, `saas-workspace-selection-policy`, `module-manifest-absence-guidance` and `http-api-shape` are recorded in §12.

**2026-11-06 — gaps 32 and 34:** closed with the discovered command-tree prompt scan and the tracked-doc index check; the focused CLI and documentation suites pass, with rejecting orphan/unreviewed-prompt fixtures and accepting manifest-default, operator-command, release-archive and agent-include controls.

**2026-11-11 — v0.90 release reconciliation:** the decided ENV rules replace the undecided-draft prose in §1 and §8, the current org collection resolution names `QS_ORGS_ORGANIZATIONS_PER_PAGE`, and the retired `QUICKSCALE_BACKUP_DATABASE_URL` spelling is recorded as refused. No item or gap status changed; original `last_verified` values are retained.

### Retained historical reconciliation (verbatim archival context)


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

**Resolved in this delta (2026-11-04):** `planning-naming-doc-unindexed` — `docs/index.md` links
`planning/naming-conventions.md` beside `planning/beta-site-migration.md`; the navigation claim is
true. No index-coverage check was added in that pass; the tracked-document discovery suite closed
coherence gap 34 on 2026-11-06.

**Companion finding resolved (2026-11-04, outside this audit's source basis):**
`generated-contract-adoption-unverified` (arch) — the SA336 (d) acceptance probe records the
package-only step from the pin and serves the request-only shell routes with no hand edit; the
coherence table R.1 and §9 hand-off record the closure. Live two-version update remains unassessed.

**Gap reconciliation:** 21, 22, 23, 25, 26, 28, 29, 30, 31, 33 are closed; 32, 34, 35, 36, 37, 38,
39, 40 and 41 closed on 2026-11-06 with passing focused controls. No open enforcement gap remains.
No resolved item regressed. The prior report's header SHA is stale relative to its own content
(it names `1edc5293` but its resolutions were committed in `bbdd7b67`/`d07a9718`); this report uses
`9b337c33` and records the content revision in the source basis.
