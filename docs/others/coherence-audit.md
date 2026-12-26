# Coherence Audit — Cross-Module Conformance

Audited: `7e89c9ce834b9793c0c585ed185c174fb369e0d9` (v91) · 2026-12-18 · working tree dirty · visibility unknown · prompt: deep-coherence-audit v5 · passes: 4 · stopping reason: source census, comparative probes, independent counterchecks and reconciliation reached the evidence and review budget · run: partial

**2 confirmed items need work.** Both concern adoption evidence. The scalar-reader item and guard 52 are resolved (QST92). [Ranked summary](#summary) · [Evidence](#evidence) · [Remaining work](#remaining) · [Reconciliation](#log)

## 1. Orientation and coverage

QuickScale 0.91.0 combines a Python 3.14 CLI and generator, Django 6 runtime, UI kit and twelve embedded modules. The comparison covers source and intended installed paths, native and Compose development, solo and SaaS, and the Railway/PostgreSQL 18 reference service. Django templates, htmx, Alpine and declared React islands coexist. Windows guidance uses WSL. External hosts own their copies. Accounts, contact data, form answers, event records, public media, deployment configuration and recovery archives have distinct consumers. No new retention obligation is assumed.

**Operating profile.** decisions.md 600–620 and roadmap.md D1–D15 specify one coordinated owner or small team, one lifecycle command per project and one web service. Simultaneous end users, provider retries, enabled automation and one interrupted operation count. Refusal with an actionable recovery instruction is sufficient. Revisit for a second replica or worker, outside operators or an incident that challenges these assumptions.

**Source basis.** 2,325 tracked paths. The 7e89c9ce roadmap update during review concerned QST30. Its in-progress IaC work is outside this checkout. The technical v10 and architectural v13 reports were dirty inputs, treated as leads only. The technical scratch orientation at 46c4ce7e had a different input set. No scratch orientation was reused. The earlier visibility claim was not independently verified. No project code, imports, tests, builds, generators, gates, migrations or services ran. Five independent inventories, a fresh verifier using the inherited model and lead review used tracked lists, source searches, isolated data parsing, history and source reopens.

The additional Compose change enables noninteractive install recovery, adds order 250, changes three fixture hashes and adds a source assertion and changelog note. Its declaration is included in the census. The manifest below uses SHA-256, two spaces, path and LF in the displayed order. Its digest is `35de76b58d7fd67de514e3b4c45e4215598035bb865b28c948bb0297c65fea42`. The audit output is excluded.

```text
b7bb1ab072933471628b5daccd184e156e12920035295af059f86d90ece5e098  CHANGELOG.md
4f8ee966011e941453789e71122ede31a12b5f47c89f62464993e22a2be65239  docs/others/arch-audit.md
8f561ea6452b08419a7e0de394f1fce08340dd74abb43f05ea5bb4382f10279e  docs/others/tech-audit.md
6002860036e9ac1164ea3daf60392b5de6cf7953a4c07c9a78f47dc350560b2e  quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml
8f4c051d4a2c91601030ddd50375581d70601d427a40384c58711c706330defd  quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2
e14b29ee9deb9a75f561948d83015663a07b815ef08b2f9c37a82013fca03306  quickscale_core/tests/fixtures/emission_manifests.json
d2e455c9c284292f6a232756be123d837b7c38c3c831373ddd161f04ff907559  quickscale_core/tests/test_module_page_style_contract.py
```

**Delta.** Against v4 at `90fb85ef`, 1,914 commits touched 1,251 distinct paths in the net committed diff, including 35 template paths. Conforming changes include shared verify jobs, admission checks, upgraded direct-load metadata, role-aware launchers, and split release declarations. Counterexamples include new implementation-text predicates after the ownership decision. Several rediscovered issues predate this delta. The snapshot was rechecked after concurrent edits settled.

Non-merge changed-path occurrences from 2025-12-18 through this snapshot, including bulk work, were 6,748 in modules, 5,417 core, 3,103 CLI, 2,464 scripts, 460 UI and 400 devtools. These measure churn only. Blog provides a copyable metadata example and Forms retention shows command-support transactions. Neither overrides decisions. The direct-upgrade floor is migrated 0.90.0. Naming changes, QST19 and a future second provider are explicit review points.

**Reading key.** C = `quickscale_core/src/quickscale_core`, CLI = `quickscale_cli/src/quickscale_cli`, K = CLI/commands, CT and KT = the respective package test roots, T = C/generator/templates, Theme = T/themes/showcase_react, U = `quickscale_ui/src/quickscale_ui`, S = scripts, W = .github/workflows. MC denotes module_conventions.md for rules and S/module_conventions for code. Unqualified guides live under docs/technical. Each module name denotes quickscale_modules/NAME for manifest, tests and README, src/quickscale_modules_NAME for code and templates/quickscale_NAME for module HTML. Django command filenames are quickscale_NAME_ACTION.py within management/commands.

### Population register

| Population | Discovery | Inspected / total | Context |
|---|---|---|---|
| modules | Shipped module manifests | 12/12 | Twelve module.yml files, Poetry paths and release catalog agree. Wheel copies are build products. |
| cli | Registered Click command tree | 22/22 | Root, deploy, dr and 19 registered leaves. |
| django-commands | Django management command subclasses | 19/19 | Public Command subclasses. Excludes support modules and Django built-ins. |
| http | Module HTTP and operation families | 12/12 | Shared module roster with 46 ordinary JSON identities, two signed ingress routes and one CSV. |
| ui | Shipped UI module declarations | 12/12 | 12 UI declarations and 83 module templates. Theme and kit are consumers. |
| generated | Tracked core generator template sources | 90/90 | Tracked template tree, including the excluded theme README. |
| deployment | Supported production cache contexts | 2/2 | Two production cache selections. |
| validation | Full validation execution contexts | 4/4 | Local serial and parallel, hosted branch and tag. 26 gates and 17 workspace members outside root. |
| release | Coordinated build entry points | 6/6 | Coordinated build stations. Two staging paths plus the production-only exception. |
| adoption | C/data/contract_steps/*.yml project steps by global order, four module vintages counted separately | 251/251 | Project declaration IDs. Four module vintages counted separately. |
| host-example | Reusable host extension example | 1/1 | Linked host registration example under an explicit contract. |

Rosters overlap. No discovered member was skipped at inventory level. External copies and retired SPA clients are outside current membership. Presence in a roster establishes identity only. Deployment settings, branch requirements, third-party outcomes and unexamined behavior remain unknown.

### Namespaces, authority and coverage

| Authority and scope | Identity, consumer and duration |
|---|---|
| MC 2, 7, 37 and 41, manifest loader | Distribution spelling folds case and separators. App labels, Python packages, setting names and route names are separate. Managed URL composition owns path order. Names persist in migrations, Django metadata and copied URLs. |
| Generated file ownership and module-extension.md | A lowercase Python package and scaffold share one project tree. Paths and case are compared as emitted, without assuming host filesystem folding. Module wiring and island shims regenerate, user files persist. |
| Implementation contract and MC 17 | Click paths include parent groups. Django discovery uses the public filename. Exit conventions and JSON statuses are consumed by automation per invocation. |
| Module model, webhook and event owners | Ordering keys are scoped to the effective queryset. Provider IDs are unique in their own receipt stores. Session identifiers are request context. No global cross-provider or cross-site key is inferred. |
| decisions-upgrades.md and D6 | Release/name and release/module/name identify obligations. Legacy IDs remain readable in stored state. Distribution filename, version and digest bind staged artifacts. Tags and published bytes constrain rollback. |
| Design system, validation_policy.md, release_gates_policy.md | Templates and kit own control semantics. Registry contexts and hand-owned exceptions define reviewed jobs. Docs and fixtures are witnesses. Decisions settle conflicts. |

The map retains the prior 50 units. Letters in the first three columns are active. Inert exceptions are explained in the index. Other combinations are outside these role-specific populations, for example HTTP work of the twelve modules is assigned to http. No unassessed unit or repeated sample was carried. All active units were revisited after the large delta. The formerly pending modules S comparison now has callback and scheduler evidence. Generated U moved from complete on an older artifact to blocked on this release.

| Population | Complete | Partial | Blocked | Inert |
|---|---|---|---|---|
| modules | A, L | B, C, D, G, M, O, R, S, T, V | — | — |
| cli | A | D, E, J, K, O, R, T | — | — |
| django-commands | — | J | — | — |
| http | — | E, F, H, I, K, S, T, V | — | — |
| ui | — | A, M, O, P, Q, R | — | — |
| generated | A | L, O, R | U | — |
| deployment | T | B | — | P |
| validation | — | M, N | — | — |
| release | — | U | — | Q |
| adoption | — | R | — | — |
| host-example | O | — | — | U |

## 2. Machine-readable index

JSON subset of YAML. Item checks describe the recommended guard for active items. Prior closed controls retain their historical evidence class. An observed check has no new execution result.

```yaml
{
  "schema": "coherence-audit/v3",
  "prompt": "deep-coherence-audit/v5",
  "run": "partial",
  "audited": "7e89c9ce834b9793c0c585ed185c174fb369e0d9",
  "snapshot_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9 v91 + SHA-256 manifest 35de76b58d7fd67de514e3b4c45e4215598035bb865b28c948bb0297c65fea42 (§1, excludes audit output)",
  "populations": [
    {"id": "modules", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped module manifests", "skipped": 0},
    {"id": "cli", "size": 22, "inspected": 22, "unknown": 0, "discovery": "Registered Click command tree", "skipped": 0},
    {"id": "django-commands", "size": 19, "inspected": 19, "unknown": 0, "discovery": "Django management command subclasses", "skipped": 0},
    {"id": "http", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Module HTTP and operation families", "skipped": 0},
    {"id": "ui", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped UI module declarations", "skipped": 0},
    {"id": "generated", "size": 90, "inspected": 90, "unknown": 0, "discovery": "Tracked core generator template sources", "skipped": 0},
    {"id": "deployment", "size": 2, "inspected": 2, "unknown": 0, "discovery": "Supported production cache contexts", "skipped": 0},
    {"id": "validation", "size": 4, "inspected": 4, "unknown": 0, "discovery": "Full validation execution contexts", "skipped": 0},
    {"id": "release", "size": 6, "inspected": 6, "unknown": 0, "discovery": "Coordinated build entry points", "skipped": 0},
    {"id": "adoption", "size": 251, "inspected": 251, "unknown": 0, "discovery": "C/data/contract_steps/*.yml project steps by global order, four module vintages counted separately", "skipped": 0},
    {"id": "host-example", "size": 1, "inspected": 1, "unknown": 0, "discovery": "Reusable host extension example", "skipped": 0}
  ],
  "historical_populations": ["authoring-guides", "cli-commands", "commands", "docs-content", "dr-backup-connection-consumers", "generator-templates", "inbound-webhooks", "json-collections", "kit-consuming-modules", "manifest-wiring-fields", "module-page-bases", "org-page-shells", "organization-creation-transports", "post-commit-senders", "project-contract-steps", "readonly-admin-classes", "retirement-surfaces", "saas-selection-ui", "scripts-gates", "template-declaring-modules", "tenant-admin-classes", "tenant-isolation-suites", "tenant-models", "test-settings", "theme"],
  "coverage": [
    {"population": "modules", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "modules", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Derived options and override/boot combinations."},
    {"population": "modules", "aspect": "C", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Dynamic imports, late host extensions and independent providers."},
    {"population": "modules", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Argument and failure compatibility for the remaining exported operations and external callers."},
    {"population": "modules", "aspect": "G", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Historical migrations, deletion and relationship invariants beyond user links."},
    {"population": "modules", "aspect": "L", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "modules", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Per-rule controls, actual database roles and mandatory branch settings."},
    {"population": "modules", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remaining prose, references and independent host prerequisites."},
    {"population": "modules", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Older package combinations, removal and retained data in actual sites."},
    {"population": "modules", "aspect": "S", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "External retries, interrupted callbacks, queued delivery and cancellation after commit."},
    {"population": "modules", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remaining resources, deadlines, shutdown and process recovery."},
    {"population": "modules", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Copies in exports, restores, clients and external providers."},
    {"population": "cli", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "cli", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Full report schemas, compatibility, backend combinations and streaming."},
    {"population": "cli", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Installed provider and operator-role matrix."},
    {"population": "cli", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Signals and untraced operational exits."},
    {"population": "cli", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remaining streams, provider logging and dashboard consumers."},
    {"population": "cli", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Unscanned generated and third-party examples. See modules O for add recipes."},
    {"population": "cli", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Old ledgers, all historical upgrades and full replay."},
    {"population": "cli", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Long-running child cleanup, deadline and cancellation matrix."},
    {"population": "django-commands", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Preview side effects and exceptional outcomes beyond the inspected paths."},
    {"population": "http", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Per-action effective permissions across host overrides."},
    {"population": "http", "aspect": "F", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Other write paths, rollback and lost acknowledgements."},
    {"population": "http", "aspect": "H", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remaining size, negotiation and error variants."},
    {"population": "http", "aspect": "I", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "SDK/proxy defaults, total budgets and external behavior."},
    {"population": "http", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Other event names, field meanings, production queries and alerting."},
    {"population": "http", "aspect": "S", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Real redelivery, late correlation and cross-event ordering."},
    {"population": "http", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Actual SDK timeouts, worker drain and overload."},
    {"population": "http", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Third-party deletion, exported data and recovery copies."},
    {"population": "ui", "aspect": "A", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "All third-party includes and custom overrides."},
    {"population": "ui", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "All data-backed routes, keyboard, focus and browser execution."},
    {"population": "ui", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Other UI instructions and old project copies."},
    {"population": "ui", "aspect": "P", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Complete assistive navigation, custom clients, stale responses and host templates."},
    {"population": "ui", "aspect": "Q", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Formatting matrix, locale overrides and future multilingual scope."},
    {"population": "ui", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Actual downstream versions, optional apps and copied template changes."},
    {"population": "generated", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "generated", "aspect": "L", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "All emitted combinations and historical outputs."},
    {"population": "generated", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remaining guide claims, links and copied instructions."},
    {"population": "generated", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Older consumers, locks and installed artifacts."},
    {"population": "generated", "aspect": "U", "activation": "active", "coverage": "blocked", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "No current wheel, installed candidate or output comparison supplied."},
    {"population": "deployment", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "External environment precedence, overrides and rollback."},
    {"population": "deployment", "aspect": "T", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "validation", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Hosted results, OS/tool matrix and full behavioral controls."},
    {"population": "validation", "aspect": "N", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Branch requirements, selected runs and exemptions outside the observed projection."},
    {"population": "release", "aspect": "U", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Remote approvals, produced distributions, index verification and promotion records."},
    {"population": "adoption", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Per-target semantic sufficiency and downstream state replay."},
    {"population": "host-example", "aspect": "O", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "note": "Bounded to the source contract in §4."},
    {"population": "host-example", "aspect": "U", "activation": "inert", "reason": "Example only, no release artifact.", "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "runs_sampled": 0},
    {"population": "deployment", "aspect": "P", "activation": "inert", "reason": "Cache choices expose no independent UI.", "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "runs_sampled": 0},
    {"population": "release", "aspect": "Q", "activation": "inert", "reason": "Build stations have no localized presentation contract.", "last_basis": "7e89c9ce834b9793c0c585ed185c174fb369e0d9", "runs_sampled": 0}
  ],
  "items": [
    {"id": "manual-testpypi-candidate", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["defect", "ambiguity"], "members_affected": ["manual test/full"], "rule_ref": "Roadmap D6, publish_procedure.md 132–163,905–911", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-19", "confidence": "high", "gap": 80},
    {"id": "railway-submission-outcome", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Roadmap D13, implementation_contract.md 159–164", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-19", "verification_basis": "QST35 makes a lost submission acknowledgement an unknown outcome on both Railway submitters: the standalone deploy fails before variable readback or any success summary, the apply step returns the same diagnostic while keeping its recorded submission marker, neither retries automatically, and an acknowledged detached submission still completes; controls in the CLI deployment tests and the core finalize-step tests", "confidence": "high", "gap": 81},
    {"id": "command-failure-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["defect", "ambiguity"], "members_affected": ["quickscale_backups_sync_media"], "rule_ref": "Module Conventions 17, user_manual.md 719", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-04", "last_verified": "2026-12-20", "verification_basis": "QST39 maps a non-dry-run partial media result to command failure on both operator entry points: the Django command emits its one JSON report, then raises CommandError naming the missing paths and the target destination to inspect for already copied files, and CLI execute exits nonzero after its one JSON report; complete copies and dry-run previews succeed; controls in backups test_dr_management_commands.py and CLI test_dr_commands.py feed the same missing-live-file result to both", "confidence": "high", "gap": 82},
    {"id": "orgs-manual-route-mount", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["collision", "defect"], "members_affected": ["auth README"], "rule_ref": "Module Conventions 7, lines 192–200", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST57 mounts orgs at orgs/ in the Auth manual example in both modes and the module-guide parity guard rejects a root orgs mount; hosts that copied the root mount move the prefix to orgs/ so the project home resolves at / and the organization index at /orgs/", "confidence": "high", "gap": 83},
    {"id": "blog-taxonomy-linkability", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["blog detail", "blog sitemap"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST44 renders blank-slug categories and tags as unlinked text on blog cards and detail pages and omits them, and blank-slug posts, from the sitemap, retaining every valid link; controls in blog test_views.py and test_sitemap.py exercise both label kinds with valid and blank slugs", "confidence": "high", "gap": 84},
    {"id": "forms-answerable-definitions", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["forms required select", "forms required radio", "forms required hidden"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST43 makes every active required field admit an answer on the stock page: the inline edits options, model validation refuses an active required select/radio (and a checkbox declaring option values) with no non-blank option value, and the stock editor refuses an active required hidden field while drafts, optional fields, boolean false and host-supplied hidden values stay valid; controls in test_admin.py TestFormFieldInlineAnswerability and test_scalar_field_contract.py TestAnswerableDefinitions/TestStockPageAnswerableTypes", "confidence": "high", "gap": 85},
    {"id": "forms-number-step", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": ["forms number"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST43 renders Forms number inputs with step=\"any\" only, leaving the Listings currency steps unchanged, so Chromium submits -3.5 and 2 from blank with no step mismatch and out-of-range fractions still fail the service bounds; controls in test_scalar_field_contract.py TestNumberStepRendering/TestBrowserNumberSubmission", "confidence": "high", "gap": 86},
    {"id": "railway-link-discovery", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "D", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": ["apply"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-21", "verification_basis": "QST52 makes apply read the same live provider status at the actual output path as standalone deploy, at intent binding, step-14 execution, ambiguous-submission recovery and partial-embed cleanup, separating a confirmed unlinked report from an unknown read; a stale marker alone never submits, and offline, changed-target and prior-ambiguous states stop without submitting, with simulated status-matrix controls in the railway utils, deploy-recovery and apply-command suites", "confidence": "high", "gap": 87},
    {"id": "module-plan-add-examples", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["defect", "ambiguity"], "members_affected": ["auth", "blog", "listings"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST57 corrects the Auth, Blog and Listings recipes to the in-project named positional and documents the bare picker, aligns decisions.md with the dual form, and extends the docs parity guard to tracked module recipes and inline examples, rejecting extra slugs and the equals form while accepting the picker and the fresh wizard slug", "confidence": "high", "gap": 88},
    {"id": "manual-release-test-environment", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["defect", "ambiguity"], "members_affected": ["quickscale_core", "quickscale_cli"], "rule_ref": "Root environment policy and workspace_packages.py 231–246", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-19", "confidence": "medium", "gap": 89},
    {"id": "adoption-embedded-source-checks", "kind": "rule-violation", "status": "decided", "verification": "confirmed", "aspect": "R", "population": "adoption", "cost": ["tax", "ambiguity"], "members_affected": ["social-public-page-metadata", "notifications-off-retains-provider-settings", "analytics-settings-snapshot-direct-reads", "backups-policy-snapshot-direct-reads", "billing-settings-snapshot-direct-reads", "notifications-settings-snapshot-direct-reads", "notifications-zero-send-is-delivery-failure", "analytics-dashboard-staff-only-access", "orgs-site-wide-paths-skip-tenant-resolution", "backups-catalog-maintenance-boundary", "backups-restore-claim-ownership-v2", "posthog-csp-from-configured-host", "backups-catalog-maintenance-retention", "blog-native-taxonomy-navigation", "forms-public-page-metadata", "forms-signed-time-token-screening"], "note": "Historical intake population as first seen 2026-12-18. Twelve listed members are retired by sealed successors delivered through QST95 (the Social, Notifications, Analytics, Orgs, Forms and Backups members); the current affected set is the four unsuperseded members billing-settings-snapshot-direct-reads, posthog-csp-from-configured-host, blog-native-taxonomy-navigation and forms-signed-time-token-screening, and the gap stays open.", "rule_ref": "decisions-upgrades.md 68–82", "check": {"kind": "conformance", "state": "proposed", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-12-18", "last_verified": "2026-12-26", "confidence": "high", "gap": 90},
    {"id": "release-browser-required", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "validation", "cost": ["ambiguity"], "members_affected": [], "rule_ref": "validation_policy.md 33,399–418,433–444", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-19", "verification_basis": "QST55 sets the required-browser flag on the shared verify.yml E2E step both hosted callers use, matching the local release wrapper, and removes the literal-tilde browsers-path override so both installs share Playwright's resolved default location; simulated launch failure after a successful install fails the runner before any lane, a working launch passes, and an optional local run still warns and continues; pin controls in scripts/test_ci_github.py trace both callers and the local wrapper", "confidence": "high", "gap": 91},
    {"id": "listings-filter-stale-head", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": ["listings"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST45 carries the listings head state (title, canonical, noindex) and filter values in the enhanced results fragment and the kit script applies them after a successful swap or history restore, so filtering, clearing and back/forward match a direct load without a reload while denied or failed requests leave URL, results, head and form untouched; controls in listings test_views.py, quickscale_ui test_htmx.py and the generated public-pages browser spec", "confidence": "high", "gap": 92},
    {"id": "listings-filter-domain", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["listings status"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST45 removes Sold from the public status choices so only All and Published are offered within the published-only base queryset, and an old ?status=sold URL answers empty; controls in listings test_views.py and the generated public-pages browser spec", "confidence": "high", "gap": 93},
    {"id": "adoption-project-policy-checks", "kind": "rule-violation", "status": "decided", "verification": "confirmed", "aspect": "R", "population": "adoption", "cost": ["tax", "ambiguity"], "members_affected": ["frontend-whole-output-copy", "posthog-csp-from-configured-host", "compose-frontend-confirm-modules-purge"], "rule_ref": "decisions-upgrades.md 68–76", "check": {"kind": "conformance", "state": "proposed", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-12-18", "last_verified": "2026-12-18", "confidence": "high", "gap": 94},
    {"id": "railway-domain-summary", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-19", "verification_basis": "QST35 conditions the public-domain summary bullet on the confirmed domain URL, reports an unavailable domain with manual generation guidance instead of a generated claim, and keeps the database-link bullet on its own result across all four combinations; controls in TestRemainingHelpers in the extended deployment tests", "confidence": "high", "gap": 95},
    {"id": "module-migration-guidance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["defect", "ambiguity"], "members_affected": ["auth troubleshooting", "blog troubleshooting"], "rule_ref": "decisions.md 455–498", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST57 gives Auth and Blog troubleshooting the scoped schema-role launcher form (cross-linked from Blog troubleshooting to the launcher contract) and the manual recipes in the five guides the launcher form; the parity guard rejects a bare manage.py migrate span in module guides", "confidence": "high", "gap": 96},
    {"id": "settings-reader-coercion-defaults", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["tax", "ambiguity"], "members_affected": [], "rule_ref": "Module Conventions 3, lines 87–105", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-18", "last_verified": "2026-12-25", "verification_basis": "QST92 removes the module allowlist; Rule 3 reports all 22 original wrappers on the audit basis and none on the current corpus, and rejects wrapped reads but accepts direct reads in a newly discovered module; tuple-copy and Rule 42 snapshot controls stay green", "confidence": "high", "gap": 52, "regressed": true},
    {"id": "manual-orgs-prerequisites", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["tax", "ambiguity"], "members_affected": ["crm", "forms"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST57 names quickscale_modules_orgs in the CRM and Forms manual INSTALLED_APPS recipes (Forms also names analytics and notifications) against each manifest's required_modules; the parity guard rejects a manual app list that omits a required app", "confidence": "high", "gap": 97},
    {"id": "module-discovery-count-consumers", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "modules", "cost": ["tax"], "members_affected": ["provision_ci_postgres.sh"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST56 removes the second twelve-module count from provision_ci_postgres.sh so provisioning follows the validated discovery roster (an approved extra member is accepted), gives version_tool.sh the same empty, unsafe, duplicate and unsorted rejection, and leaves missing-entry rejection with the discovery shim's catalog validation; controls in test_provision_ci_postgres.py and test_version_tool.py exercise the extra member and the malformed inventories", "confidence": "high", "gap": 98},
    {"id": "command-off-refusal-and-atomic", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["tax"], "members_affected": ["quickscale_storage_media_inventory"], "rule_ref": "Module Conventions 17, lines 473–481", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-10-16", "last_verified": "2026-12-24", "verification_basis": "QST60 moves the provider-present operator read scope into the storage command's sibling support module, which owns the transaction, and extends the rule 17 guard to scan the whole public command file, rejecting a hidden helper transaction while accepting the delegated scope; provider-absent reads, the exactly-one-provider refusal, switched-off and hook-less provider failures and the inventory output are unchanged, and the changed storage module carries a sealed-module adoption step; controls in storage test_media_inventory.py and scripts/tests_module_conventions/test_package.py", "confidence": "high", "gap": 99},
    {"id": "vintage-check-discovery", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax", "ambiguity"], "members_affected": ["scripts README", "validation policy"], "rule_ref": "Roadmap QST19, gate_registry.json 348–356", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-22", "verification_basis": "QST68 removes the hosted/total counts and the hosted vintage enumeration from both guides so membership links to the registry-generated roster; QST19 restores the hosted and publish contexts locally, with the hosted run record following the operator-gated push; controls in test_gate_parity.py derive membership from the registry and reject a hosted claim for a non-hosted gate, a stated job total, or a serial suite expansion while accepting the roster row as projected and the target link", "confidence": "high", "gap": 100},
    {"id": "hosted-harness-repeat", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax"], "members_affected": ["hosted branch", "tag publish"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST56 removes the two standalone harness steps from the hosted test job and their local-coverage mappings, so the three scripts harness suites run once through the check-gate-suites job the test job already needs in both hosted and publish contexts while the focused Make targets remain standalone entrypoints; controls in test_ci_github.py pin the needs membership and reject a second hosted collection", "confidence": "high", "gap": 101},
    {"id": "gate-suite-reproduction", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax", "ambiguity"], "members_affected": ["scripts README", "validation policy"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-20", "verification_basis": "QST68 replaces the exact serial expansions in both guides with the owning make check-gate-suites target, whose Makefile recipe owns the -n auto --dist loadfile arguments; controls in test_gate_parity.py reject a serial scripts-suite expansion lacking workers/loadfile and accept the target link or the flags-bearing expansion", "confidence": "high", "gap": 102},
    {"id": "cli-update-journal-check-at-operation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "cli", "cost": ["defect"], "rule_ref": "Plan/Apply Contract, update journal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-dr-execute-failure-exit", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": "Implementation Contract, exit status", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "forms-option-checkbox-single-value", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-local-schema-migration-role", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "tax"], "rule_ref": "Decisions, One-Shot Command-Env Contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "orgs-promotion-atomicity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["defect"], "rule_ref": "Module Conventions rule 17", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "production-readiness-predeploy-cache", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "deployment", "cost": ["defect", "ambiguity"], "rule_ref": "Generated Operations and Railway readiness wording", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "billing-dashboard-subscription-actions", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "starter-auth-links-by-route", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "tax"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "api-nested-note-object-validation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "billing-webhook-retry-error-class", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect", "ambiguity"], "rule_ref": "Module Conventions rule 26", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "coverage-policy-context-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect", "ambiguity"], "rule_ref": "Validation Policy, coverage thresholds", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "rendered-frontend-lint-publish-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect"], "rule_ref": "Release Gates Policy, full publish coverage", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "scoped-module-test-profile", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "validation", "cost": ["defect", "ambiguity"], "rule_ref": "Validation Policy module integration criteria", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-apply-docker-migration-phase", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": "Apply startup and migration step contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "dynamic-island-output-ownership", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "L", "population": "generated", "cost": ["defect", "ambiguity"], "rule_ref": "Generated File Ownership inventory", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "public-page-seo-head", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "rule_ref": "Design System, Pages and SEO", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "forms-configurable-fields-accessible-feedback", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": "Design System accessibility", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "blog-taxonomy-navigation-head", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "analytics-request-policy-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "http", "cost": ["defect"], "rule_ref": "Documented request analytics policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "extension-example-registration-idempotence", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "host-example", "cost": ["defect"], "rule_ref": "Project extension example registration instructions", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "auth-single-allauth-mount", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "ui", "cost": ["collision", "tax"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "release-testpypi-promotion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["ambiguity", "tax"], "rule_ref": "Publish Procedure phase 6", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "workspace-static-roster-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "rule_ref": "Gate registry and workspace package scope", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "core-module-name-references", "kind": "rule-violation", "status": "accepted", "verification": "confirmed", "aspect": "C", "population": "modules", "cost": ["ambiguity", "tax"], "rule_ref": "roadmap.md 130,139,507,539. Triggered watch including SA478.", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "first_seen": "2026-11-17", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "module-enabled-switch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["ambiguity"], "rule_ref": "Module Conventions rule 1", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": null, "last_verified": "2026-12-18", "reopened": true, "members_affected": [], "handoff": []},
    {"id": "cli-compose-target-identity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "module-json-action-input-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["ambiguity"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-development-child-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["ambiguity"], "rule_ref": "Implementation Contract, exit codes", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-container-failure-diagnostics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "cli", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "cli-remove-keep-data-option-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "cli", "cost": ["ambiguity", "tax"], "rule_ref": "Implementation Contract module removal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "starter-rendering-guides-current", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "ui", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "forms-required-control-semantics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "module-snapshot-scalar-coercion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["tax"], "rule_ref": "Module Conventions rules 3 and 42", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "coordinated-release-build-roster", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "rule_ref": "Gate registry coordinates membership and order", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "release-wheel-dependency-rewrite-parity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "generated-lockstep-floor-release-patch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "population": "generated", "cost": ["ambiguity", "tax"], "rule_ref": "Publish Procedure version integrity", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "root-poetry-venv-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "rule_ref": "Development guide root environment policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "orgs-view-as-kit-controls", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["tax"], "rule_ref": "Design System template and style policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "forms-admin-anonymous-status-documentation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["ambiguity", "tax"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "generated-package-tests-namespace", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "generated", "cost": ["collision", "defect"], "rule_ref": "Generator destination ownership and reserved stems", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": []},
    {"id": "user-manual-plan-section", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["defect", "ambiguity"], "population": "docs-content", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": null, "check": {"kind": "docs-parity", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "paged-collection-stable-order", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["defect"], "population": "json-collections", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": "module_conventions.md:244-256 (rule 9)", "check": {"kind": "structural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "post-redirect-get", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "modules", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": null, "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-page-main-landmark", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "open-world"}, "members_affected": [], "handoff": []},
    {"id": "kit-select-accessible-name", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "contract-step-class-runtime-only", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": "project_contract.yml header (class definitions and the runtime-adoption clause)", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "post-commit-send-failure-status", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "F", "cost": ["ambiguity"], "population": "post-commit-senders", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": "decisions.md:687-693 (post-commit sender failure policy and public forms exception)", "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "generator-shadowed-admin-templates", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "L", "cost": ["tax"], "population": "generator-templates", "first_seen": "2026-11-18", "last_verified": "2026-12-18", "rule_ref": null, "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "dr-backup-connection-guard-pairing", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "B", "cost": ["defect", "ambiguity"], "population": "dr-backup-connection-consumers", "first_seen": "2026-11-17", "last_verified": "2026-12-18", "rule_ref": "module_architecture.md:149-153 (capture and restore; the post-restore target reuses the guarded connection)", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-runtime-step-help-text", "kind": "rule-violation", "status": "superseded", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-19", "last_verified": "2026-12-18", "rule_ref": "project_contract.yml:102-117 (SA463 runtime-adoption clause, runtime_adoption_since 0.90.0)", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "scope_evidence": "SA468 predates SA463 activation", "members_affected": [], "handoff": []},
    {"id": "view-as-banner-coverage", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "E", "cost": ["defect", "ambiguity"], "population": "org-page-shells", "first_seen": "2026-11-15", "last_verified": "2026-12-18", "rule_ref": "decisions.md:807-811; organizations.md:667", "check": {"kind": "conformance", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "orgs-ui-kit-dependency", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "C", "cost": ["defect", "tax"], "population": "kit-consuming-modules", "first_seen": "2026-11-15", "last_verified": "2026-12-18", "rule_ref": "module_conventions.md:777-786; module_architecture.md:209", "check": {"kind": "dependency", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "manifest-declared-surface", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "L", "cost": ["tax", "ambiguity"], "population": "manifest-wiring-fields", "first_seen": "2026-10-13", "last_verified": "2026-11-17", "rule_ref": "module_architecture.md:376-385; module_conventions.md:818-820", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": null, "handoff": [], "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "spa-retirement-residue", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "retirement-surfaces", "first_seen": "2026-11-15", "last_verified": "2026-12-18", "rule_ref": "module-extension.md:764-771; module_conventions.md:818-820; module_architecture.md:376-385", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "notifications-template-extension-answer", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "template-declaring-modules", "first_seen": "2026-11-15", "last_verified": "2026-12-18", "rule_ref": "module_conventions.md:951-965; module-extension.md:498-500", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "deploy-cancellation-exit-code", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "cost": ["defect", "ambiguity"], "population": "cli-commands", "first_seen": "2026-11-03", "last_verified": "2026-12-18", "rule_ref": "commands/interaction.py:10-18; user_manual.md:567", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "publish-context-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "cost": ["tax", "ambiguity"], "population": "scripts-gates", "first_seen": "2026-11-04", "last_verified": "2026-12-18", "rule_ref": "release_gates_policy.md:101-115", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "http-api-shape", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["tax", "ambiguity"], "population": "json-collections", "first_seen": "2026-09-26", "last_verified": "2026-12-18", "rule_ref": "module_conventions.md rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "saas-workspace-selection-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["tax", "ambiguity"], "population": "saas-selection-ui", "first_seen": "2026-11-04", "last_verified": "2026-12-18", "rule_ref": "decisions.md:162-174,705", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "saas-organization-creation-cardinality", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "D", "cost": ["defect", "ambiguity"], "population": "organization-creation-transports", "first_seen": "2026-11-04", "last_verified": "2026-12-18", "rule_ref": "decisions.md:164; organizations.md:155", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-manifest-absence-guidance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "authoring-guides", "first_seen": "2026-11-04", "last_verified": "2026-12-18", "rule_ref": "module_architecture.md:214; module-extension.md:857-870", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "core-cli-module-knowledge", "kind": "drift", "status": "accepted", "verification": "confirmed", "aspect": "C", "cost": ["tax"], "population": "modules", "first_seen": "2026-10-08", "last_verified": "2026-12-18", "rule_ref": "2026-10-13 acceptance retained; current module_conventions.md rule 37", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "revisit_trigger": "thirteenth module or new module-named apply step", "members_affected": [], "handoff": []},
    {"id": "theme-retired-error-shapes", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-12-18", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "theme-request-paths", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-12-18", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "planning-naming-doc-unindexed", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "O", "cost": ["tax"], "population": "docs-content", "first_seen": "2026-11-03", "last_verified": "2026-11-04", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "generated-module-branches", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "L", "cost": ["tax", "ambiguity"], "population": "generator-templates", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "notifications-anymail-wiring-split", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "B", "cost": ["tax"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "billing-feature-gate", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "H", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "billing-admin-org-filter", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["tax"], "population": "tenant-admin-classes", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "forms-tenant-isolation-evidence", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "M", "cost": ["tax"], "population": "tenant-isolation-suites", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "tenant-suite-default-role", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "M", "cost": ["tax"], "population": "test-settings", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "crm-null-org-legacy", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "G", "cost": ["tax", "ambiguity"], "population": "tenant-models", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "public-read-marker-mixins", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "listings-publish-org-fallback", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "D", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "stale-isolation-narratives", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "O", "cost": ["tax"], "population": "tenant-isolation-suites", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "orgs-invitation-notification-failure", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "F", "cost": ["defect", "ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "readonly-admin-computed-fields", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["defect", "tax"], "population": "readonly-admin-classes", "first_seen": "2026-11-02", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "webhook-unmatched-event-policy", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "H", "cost": ["defect", "ambiguity"], "population": "inbound-webhooks", "first_seen": "2026-11-02", "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "cli-module-name-branches", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "startup-presence-guard-copies", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "throttle-rate-merge-copies", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "readme-flag-coverage", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-02", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "api-renderer-parser-pinning", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "superuser-escape-spelling", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "adapter-restates-manifest-validation", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "test-ticket-ids-in-identifiers", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "test-harness-parity", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-10-16", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "pyproject-residue", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "manifest-option-residue", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "structured-log-fields", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-10-16", "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "markdownx-shared-mount", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "tenant-authorization", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "option-schema-and-validation", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "unauthenticated-status-code", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "module-error-http-mapping", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "startup-checks-and-errors", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "upward-name-references", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "throttle-attachment", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "optional-sender-guard", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "module-dependency-direction", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "capability-collection", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "command-flag-conventions", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "dependency-spec-sources", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "secret-env-var-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "session-and-host-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "model-basics", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "template-folder-depth", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "test-file-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "ticket-ids-in-shipped-source", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "constraint-purpose-tokens", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "contract-vintage-identity", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."}
  ],
  "gaps": [
    {"id": 44, "state": "closed", "evidence": "observed-in-source", "linked_item": "manifest-declared-surface"},
    {"id": 47, "state": "closed", "evidence": "observed-in-source", "linked_item": "dr-backup-connection-guard-pairing"},
    {"id": 48, "state": "closed", "evidence": "observed-in-source", "linked_item": "core-module-name-references"},
    {"id": 49, "state": "closed", "evidence": "observed-in-source", "linked_item": null},
    {"id": 50, "state": "closed", "evidence": "observed-in-source", "linked_item": "core-module-name-references"},
    {"id": 51, "state": "closed", "evidence": "observed-in-source", "linked_item": "core-module-name-references"},
    {"id": 52, "state": "closed", "linked_item": "settings-reader-coercion-defaults", "title": "Apply the direct-read rule outside snapshot factories", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST92 runs the Rule 3 scalar check for every discovered module, with rejecting and accepting controls through the on-disk corpus loader"},
    {"id": 53, "state": "closed", "evidence": "observed-in-source", "linked_item": "post-commit-send-failure-status"},
    {"id": 54, "state": "closed", "evidence": "observed-in-source", "linked_item": "contract-step-class-runtime-only"},
    {"id": 55, "state": "closed", "evidence": "observed-in-source", "linked_item": "generator-shadowed-admin-templates"},
    {"id": 56, "state": "closed", "evidence": "observed-in-source", "linked_item": "kit-select-accessible-name"},
    {"id": 57, "state": "closed", "evidence": "observed-in-source", "linked_item": "user-manual-plan-section"},
    {"id": 58, "state": "closed", "evidence": "observed-in-source", "linked_item": "paged-collection-stable-order"},
    {"id": 59, "state": "closed", "evidence": "observed-in-source", "title": "Cross-module post-redirect-get discovery", "linked_item": "post-redirect-get"},
    {"id": 60, "state": "closed", "evidence": "observed-in-source", "linked_item": null},
    {"id": 61, "state": "closed", "evidence": "observed-in-source", "linked_item": "core-module-name-references"},
    {"id": 62, "state": "closed", "evidence": "observed-in-source", "linked_item": "coverage-policy-context-parity"},
    {"id": 63, "state": "closed", "evidence": "observed-in-source", "linked_item": "rendered-frontend-lint-publish-parity"},
    {"id": 64, "state": "closed", "evidence": "observed-in-source", "title": "Workspace static scope", "linked_item": "workspace-static-roster-scope"},
    {"id": 65, "state": "closed", "evidence": "observed-in-source", "linked_item": "coordinated-release-build-roster"},
    {"id": 66, "state": "closed", "evidence": "observed-in-source", "title": "Scoped module test profile", "linked_item": "scoped-module-test-profile"},
    {"id": 67, "state": "closed", "evidence": "observed-in-source", "title": "Off-switch profiles", "linked_item": "module-enabled-switch"},
    {"id": 68, "state": "closed", "evidence": "observed-in-source", "title": "Scalar settings snapshot conversions", "linked_item": "module-snapshot-scalar-coercion"},
    {"id": 69, "state": "closed", "evidence": "observed-in-source", "title": "Command rollback", "linked_item": "orgs-promotion-atomicity"},
    {"id": 70, "state": "closed", "evidence": "observed-in-source", "title": "Optional starter route availability", "linked_item": "starter-auth-links-by-route"},
    {"id": 71, "state": "closed", "evidence": "observed-in-source", "title": "Nested route ownership", "linked_item": "auth-single-allauth-mount"},
    {"id": 72, "state": "closed", "evidence": "observed-in-source", "title": "Public metadata presence", "linked_item": "public-page-seo-head"},
    {"id": 73, "state": "closed", "evidence": "observed-in-source", "title": "Visible field relationships", "linked_item": "forms-configurable-fields-accessible-feedback"},
    {"id": 74, "state": "closed", "evidence": "observed-in-source", "title": "Staged operational exit status", "linked_item": "cli-dr-execute-failure-exit"},
    {"id": 75, "state": "closed", "evidence": "observed-in-source", "title": "Update journal timing", "linked_item": "cli-update-journal-check-at-operation"},
    {"id": 76, "state": "closed", "evidence": "observed-in-source", "linked_item": "dynamic-island-output-ownership"},
    {"id": 77, "state": "closed", "evidence": "observed-in-source", "title": "Nested collection envelopes", "linked_item": "http-api-shape", "remedy": "implemented", "note": "QST61 discovers router GET actions in Rule 9 and rejects an unpaged one-list envelope independently of ordering while accepting the paginated CRM nested actions and the composite Orgs document; shape controls in test_router_get_action_collection_controls, ordering evidence in test_nested_action_paginated_ordering_is_accepted"},
    {"id": 78, "state": "closed", "evidence": "observed-in-source", "title": "Root-only environments", "linked_item": "root-poetry-venv-scope"},
    {"id": 79, "state": "closed", "evidence": "observed-in-source", "title": "Readiness and bootstrap parity", "linked_item": "production-readiness-predeploy-cache"},
    {"id": 80, "state": "closed", "linked_item": "manual-testpypi-candidate", "title": "Verify the staged bytes before promotion", "evidence": "observed-in-source"},
    {"id": 81, "state": "closed", "linked_item": "railway-submission-outcome", "title": "Treat lost submission acknowledgement as unresolved", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST35 fails both Railway submitters on a lost acknowledgement as an unknown outcome with dashboard-history guidance and no automatic retry, even when readback succeeds; the apply marker refusal is unchanged"},
    {"id": 82, "state": "closed", "linked_item": "command-failure-exit-contract", "title": "Propagate a partial media copy to the command exit", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST39 fails a non-dry-run partial media sync on both entry points after one parseable report with no success claim and names where to inspect copied files; complete copies and read-only previews succeed"},
    {"id": 83, "state": "closed", "linked_item": "orgs-manual-route-mount", "title": "Keep the project home reachable in the Auth example", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST57 mounts orgs at orgs/ in the Auth manual example and the parity guard rejects a root orgs mount, with a copied-host prefix remedy"},
    {"id": 84, "state": "closed", "linked_item": "blog-taxonomy-linkability", "title": "Handle labels without a routable slug consistently", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST44 shows blank-slug labels as text on cards and detail and omits their sitemap locations while valid links stay intact"},
    {"id": 85, "state": "closed", "linked_item": "forms-answerable-definitions", "title": "Require a usable answer for each required field", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST43 refuses unanswerable active required definitions at model and stock-editor level while preserving drafts, optional fields, boolean false and host-supplied hidden values"},
    {"id": 86, "state": "closed", "linked_item": "forms-number-step", "title": "Allow valid fractional answers through the browser", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST43 renders Forms number inputs with step=\"any\" only, so fractional and integer answers submit in Chromium while out-of-range values fail at the service and Listings currency steps stay unchanged"},
    {"id": 87, "state": "closed", "linked_item": "railway-link-discovery", "title": "Use the same project link evidence for apply and deploy", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST52 shares the live provider status read at the project path across apply intent, execution and recovery, separating confirmed absence from unknown and never treating a local marker as approval"},
    {"id": 88, "state": "closed", "linked_item": "module-plan-add-examples", "title": "Make the add command select the intended module", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST57 binds the named positional in the Auth, Blog and Listings recipes, documents the picker, and extends the parity guard to tracked module recipes and inline examples"},
    {"id": 89, "state": "closed", "linked_item": "manual-release-test-environment", "title": "Use the workspace test environment in fresh manual builds", "evidence": "observed-in-source"},
    {"id": 90, "state": "open", "linked_item": "adoption-embedded-source-checks", "title": "Prove embedded delivery without matching implementation text", "evidence": "observed-in-source", "remedy": "proposed"},
    {"id": 91, "state": "closed", "linked_item": "release-browser-required", "title": "Fail a required lifecycle test when Chromium cannot start", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST55 requires a launchable Chromium on the shared hosted E2E step and the local release wrapper, with both hosted callers traced to that step and the simulated launch-failure controls failing before any lane"},
    {"id": 92, "state": "closed", "linked_item": "listings-filter-stale-head", "title": "Keep document metadata aligned with the visible URL", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST45 syncs document metadata with the visible URL through the results fragment head state applied on successful swaps and history restores"},
    {"id": 93, "state": "closed", "linked_item": "listings-filter-domain", "title": "Offer only reachable public filter values", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST45 offers only All and Published public status choices within the published-only queryset; an old sold query answers empty"},
    {"id": 94, "state": "open", "linked_item": "adoption-project-policy-checks", "title": "Check project integration points independently of implementation spelling", "evidence": "observed-in-source", "remedy": "proposed"},
    {"id": 95, "state": "closed", "linked_item": "railway-domain-summary", "title": "Report the result of domain provisioning", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST35 renders the public-domain bullet only from the confirmed domain result and reports an unavailable domain with manual follow-up; all four domain/database-link combinations are exercised"},
    {"id": 96, "state": "closed", "linked_item": "module-migration-guidance", "title": "Give generated projects an executable migration remedy", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST57 puts Auth and Blog troubleshooting and the five guides' manual recipes on the schema-role launcher and the parity guard rejects bare migrate spans"},
    {"id": 97, "state": "closed", "linked_item": "manual-orgs-prerequisites", "title": "State the organization baseline before manual setup", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST57 names the orgs app in the CRM and Forms manual recipes and the parity guard rejects manual app lists omitting a manifest prerequisite"},
    {"id": 98, "state": "closed", "linked_item": "module-discovery-count-consumers", "title": "Avoid a second release count in provisioning", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST56 deletes the provisioning count recheck and gives version_tool.sh the same strict inventory rejection, so both shell consumers follow the validated roster"},
    {"id": 99, "state": "closed", "linked_item": "command-off-refusal-and-atomic", "title": "Keep transaction ownership in command support", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST60 moves the provider-present transaction into the storage command's sibling support module and extends the rule 17 guard to reject inline transactions anywhere in a public command file while accepting the delegated scope"},
    {"id": 100, "state": "closed", "linked_item": "vintage-check-discovery", "title": "Describe where the vintage check actually runs", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST68 omits the duplicated hosted/total counts and enumerations from both guides and links membership to the registry-generated roster; QST19 transitions the vintage membership to hosted and publish locally, and the parity controls reject hosted claims for non-hosted gates while accepting the roster row as projected"},
    {"id": 101, "state": "closed", "linked_item": "hosted-harness-repeat", "title": "Avoid repeating the same three script suites", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST56 removes the redundant hosted steps and mappings; suite membership expands through the check-gate-suites needs dependency and the focused targets remain"},
    {"id": 102, "state": "closed", "linked_item": "gate-suite-reproduction", "title": "Publish the actual suite invocation", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST68 links reproduction to the owning make check-gate-suites target in both guides; the parity controls reject a serial expansion lacking workers/loadfile and accept the target link or the flags-bearing expansion"}
  ],
  "counts": {"unique_confirmed_needing_work": 2, "cost_classes": {"defect": 0, "ambiguity": 2, "collision": 0, "tax": 2}, "prior_ids": 114, "prior_unverified": 48, "open_enforcement_gaps": 2, "coverage": {"complete": 6, "partial": 40, "blocked": 1, "inert": 3}}
}
```

<a id="summary"></a>

## 3. Summary table

**2 confirmed items need work** · 0 defect · 2 ambiguity · 0 collision · 2 tax. Costs overlap. 48 prior IDs retain unverified status. No unjudged item is included. 2 distinct open guard gaps.

| Rank and ID | Kind | Aspect / population | Cost | Affected / applicable | Status | Verification |
|---|---|---|---|---|---|---|
| 8 · [`railway-link-discovery`](#railway-link-discovery) | drift | [cli / D](#cli-d) | defect, ambiguity | 1/2 Railway submitters | resolved | confirmed / high |
| 11 · [`adoption-embedded-source-checks`](#adoption-embedded-source-checks) | rule-violation | [adoption / R](#adoption-r) | tax, ambiguity | 16/18 new manual steps | decided | confirmed / high |
| 15 · [`adoption-project-policy-checks`](#adoption-project-policy-checks) | rule-violation | [adoption / R](#adoption-r) | tax, ambiguity | 3/18 new manual steps | decided | confirmed / high |
| 18 · [`settings-reader-coercion-defaults`](#settings-reader-coercion-defaults) | rule-violation | [modules / B](#modules-b) | tax, ambiguity | 0/12 modules remain affected | resolved | confirmed / high |

Ranking gives priority to irreversible publication and misleading operational success, then reachable page, setup and validation failures, followed by recurring author work. Confidence describes the cited cases, independent of pair coverage.

<a id="evidence"></a>

## 4. Aspect sections

Each row below records a source observation. The member tables supply shared denominators. A dash in a source cell means absent in that column. Role exclusions are not applicable. Remaining evidence is unknown. All references are relative to the declared snapshot.

### Member evidence

Settings count mutable django_setting entries in module.yml. Registration and data columns give apps.py lines. Exports give services.py __all__ line and size. Models count effective concrete types from models.py. Extension surfaces exclude settings. Callback anchors are module Python files.

| Module | Settings / registration | Required modules | Exports line / size | Models | Other extensions | Data declaration / handler | on_commit |
|---|---|---|---|---|---|---|---|
| analytics | 7/62 | - | 338/11 | 0 | templates | -/- | - |
| auth | 4/167 | orgs | 30/2 | 1 | templates | 82/73 | - |
| backups | 13/77 | - | 148/44 | 3 | - | 22/- | _restore_dispatch:210 _admin_artifact:695 |
| billing | 8/413 | orgs | 157/32 | 7 | templates | 159/150 | - |
| blog | 8/183 | orgs storage | 56/4 | 5 | templates base_classes | 102/93 | _anonymization:51 |
| crm | 9/88 | orgs | 47/34 | 7 | templates base_classes | 28/- | receivers:29 |
| forms | 10/105 | analytics notifications orgs | 134/17 | 4 | templates | 28/- | services:529 _email:78 |
| listings | 3/79 | orgs storage | 45/3 | 1 | templates base_classes | 58/- | - |
| notifications | 12/179 | - | 64/22 | 4 | templates extension_class | 80/50 | services:147 |
| orgs | 5/324 | auth notifications | 753/38 | 6 | templates base_classes signals | -/248 | services:719 _purge_support:146 management/commands/quickscale_orgs_purge_organization:381 |
| social | 8/35 | orgs | 574/10 | 2 | - | -/- | models:161 |
| storage | 11/26 | - | 49/19 | 0 | - | -/- | - |

All 22 original scalar wrappers have been removed from shipped readers. This count excludes non-manifest values and sequence copies.

Rule 37 has **15 listed file/name pairs, 14 direct matches**. C/dr_engine/_lock.py 254, C/_purge_authority_journal.py 41 and C/purge_records.py 48 are the three approved state paths. Other Backups references are runtime/_env_retirement 65, contracts/module_options 264, dr_engine/_connection 56 and _source_history 31. Storage has _media_transfer 125, _metadata 205 and _sidecar 55. Orgs occurs in _purge_barrier 29 and U/templatetags/_shell 46. C/manifest/social_manifest 396,455–456 names Orgs and Social. The remaining _cross_database.py dependency imports the label at 45–46 and uses it at 383–389. Its docstring is excluded (MC/_identity_module_lists.py 158–209). MC/rules_identity.py 328–496,567–611 defines the exceptions. No new unlisted literal was established.

| Module | UI v1 manifest line | HTML | Role | Kit manifest line | Locale markers |
|---|---|---|---|---|---|
| analytics | 3 | 2 | own base+dashboard | no direct usage | absent |
| auth | 7 | 37 | own base, allauth overrides | 61 | password_reset_from_key.html:15,18 |
| backups | 3 | 4 | admin only | n/a | absent |
| billing | 3 | 10 | own base | 202 | absent |
| blog | 6 | 7 | own base + qs-blog-reading-progress :101–103 | 95 | absent |
| crm | 7 | 2 | own base | 99 | absent |
| forms | 7 | 4 | own base + email | 112 | absent |
| listings | 6 | 3 | own base | 56 | listing_detail.html:34 |
| notifications | 3 | 2 | email only | n/a | absent |
| orgs | 3 | 12 | own base+admin+email | 68 | absent |
| social | 3 | 0 | views.py:82–108 uses theme templates | 85 | n/a |
| storage | 3 | 0 | editor route only | n/a | n/a |

The seven direct-load metadata cases follow design_system.md 542–565 and U/templatetags/_shell.py 51–84. Landing, pricing and public Forms provide SEO (T/project_name/views.py.j2 22–36, Billing views.py 665–686, Forms 599,649). Social distinguishes active and paused (views.py 55–79). Auth utility pages explicitly use noindex (templatetags/quickscale_auth_metadata.py 22). Blog and Listings use compatibility SEO without explicit classification (views.py 302–314 and 223–232). Direct-load conformance leaves enhanced navigation separately testable.

| HTTP family | Ordinary JSON + special | Source policy | Collections | Module anchors |
|---|---|---|---|---|
| Billing | 9 + 1 signed | 8 owner, plans public | plans and transactions 2 | urls.py:48–92,143–147, views.py:224–290,420–433,774–795, adapter.py:38–54 |
| Blog | 2 | 2 member, media uses multipart | 0 | urls.py:31–32 views.py:147–206 |
| CRM | 21 = 7 list + 7 detail + root + stats + 2 notes + 3 bulk, suffixes aren't identities | viewer for reads, member writes, API switch | 7 lists + 2 nested GET | urls.py:31–91, views.py:180,227–311,313–571 |
| Forms | 5 + 1 CSV | 3 JSON plus CSV viewer reads, member PATCH, public schema/submit; both API gates opt-in | 2 admin lists | urls.py:29–54, views.py:75–130,178–193,249–397 |
| Listings | 1 | member | 0 | urls.py:36–40 views.py:56–74 |
| Orgs | 8 | session in SaaS only (1 self-scoped list/create, 1 viewer detail, 6 admin) | 1 list/create. Members response composite | urls.py:48–79, views.py:310–389, _api_views.py:64–145,222–406 |
| Notifications | 0 + 1 signed | signature only | 0 | urls.py:14–18 views.py:14–42 |
| Analytics, Auth, Social | 0 each | non-rule-9 HTML/account/managed | 0 | respective urls.py:10–14,24–26,19–20, auth/module.yml:108–110, social/module.yml:228–236 |
| Storage, Backups | 0 each | editor support, no public API | 0 | storage/module.yml:175 markdownx_urls.py:125–134 and absence of Backups route projections in backups/module.yml |

**Management command discovery.** Each entry is anchored at the named command’s add_arguments and handle. The JSON flag is absent from twelve, including the machine-only bridge. The nine without dry-run include an explicit default preview in reconcile_restore. Backups create and prune and Forms anonymize_submissions carry the scheduled trigger. Restore and purge require confirmation. Billing reconciliation and Orgs purge have organization selectors. These are capabilities, not requirements on every command.

| Module | Public command suffixes | JSON option | Preview flag |
|---|---|---|---|
| Backups | create, dr_adapter_call, pin, prune, record_verification, report, restore, sync_media, validate | create, pin, record_verification, report, sync_media | dr_adapter_call, pin, prune, restore, sync_media |
| Billing | reconcile_checkouts | — | reconcile_checkouts |
| Forms | anonymize_submissions, seed_presets | — | anonymize_submissions |
| Orgs | check_tenant_isolation, create_site_org, import_journal_history, promote_to_saas, purge_organization, reconcile_restore | check_tenant_isolation | import_journal_history, promote_to_saas, purge_organization |
| Storage | media_inventory | media_inventory | — |

**Adoption identity.** C/manifest/loader.py 372–402 loads the sibling release files in place of the earlier inline layout. All 251 project IDs have unique global orders 0–250. All 255 bare names including four module vintages are distinct. Neither file order nor the project completion scalar replaces proof.

| Minimum / context | Project | Manual | Package | Informational | Managed | Nested instructions | Module vintages |
|---|---|---|---|---|---|---|---|
| 0.87.0 | 0 | 0 | 0 | 0 | 0 | 0 | Backups, Social |
| 0.89.0 | 79 | 55 | 9 | 13 | 2 | 143 | Billing, Orgs |
| 0.90.0 | 119 | 90 | 16 | 12 | 1 | 226 | — |
| 0.91.0 | 53 | 45 | 5 | 3 | 0 | 67 | — |
| All | 251 | 190 | 30 | 28 | 3 | 436 | 4 |
| Active before site selection | 168 | 131 | 21 | 15 | 1 | 287 | Installed modules only |

There are no region-class declarations. The 0.90.0 floor retires 79 project steps and four more are superseded (0.91.0.yml 324,352,737). Module vintages survive the floor. Active manual targets split into 64 module-only, four mixed and 63 other. These are predicates, not site edits. Comparing the declaration at ownership decision b356a45ea with current releases yields 21 new IDs, orders 230–250. The first 20 are committed, including 17 manual, two package and one informational. History of the additions was checked across the split, including the original inline file. Order 250 is the additional Compose step. The two ownership rules overlap at 244. Settings files and the frontend portion of Compose are user-owned (generated_file_ownership.md 169,286–309). The Docker copy check compares literal alternatives, not an instruction-aware build result. The managed backend region does not include that frontend command. The prior 250-step companion count excludes this change. The release-file additions can be located by order even where the surrounding file was reorganized. A package step must still pass the effective lockstep proof (CT/test_contract_adoption_checks.py 1241–1331).

### A — Identity and shared namespaces

<a id="modules-a"></a>

#### modules / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | All 12 package, manifest and app identities agree with C/contracts/module_catalog.py 48–84 and module_discovery.py 390–466. Distribution quickscale-module-N, import quickscale_modules_N, label quickscale_N. No duplicates under distribution hyphen/underscore folding or literal Django naming. Renames need the N2–N8 plan. | None established in this comparison. | Bounded to the source contract in §4. |

<a id="cli-a"></a>

#### cli / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | 22 unique paths. Root leaves version, up, down, shell, manage, logs, ps, plan, apply, status, check, push, update, remove. Deploy adds railway and dr adds capture, plan, execute, report. Root and two groups count separately. CLI/main.py 26–63, K/deployment_commands.py 307–313, dr_commands.py 59–64,124,368,563. Six development wrappers share CLI/utils/_compose_identity.py 425 and project_manager.py 134–237. | None established in this comparison. | Bounded to the source contract in §4. |

<a id="ui-a"></a>

#### ui / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eight module bases extend the project shell. Social uses theme templates. Backups admin, Notifications email and Storage editor are other roles. Auth module.yml 100–110 and urls.py 19–26 split direct allauth and profile names under accounts/. Tests/test_routes.py 73–149 exercises enabled and disabled routes. | None established in this comparison. | All third-party includes and custom overrides. |

<a id="generated-a"></a>

#### generated / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | Plan, YAML and generator call C/utils/file_utils.py 81–142 via K/_plan_new_project.py 94–119, C/schema/config_schema.py 142–151 and generator/generator.py 213. Lowercase identifiers, hyphens normalized in inferred packages. Import and scaffold roots are reserved including tests and modules (emission_mapping.py 408–503). CT/test_file_utils.py 119–187 covers inferred and explicit names. | None established in this comparison. | Bounded to the source contract in §4. |

### B — Configuration and feature policy

<a id="modules-b"></a>

#### modules / B

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 98 mutable projections plus Auth's immutable authentication_method (module.yml 47–49). Twelve enabled flags and startup registrations, C/runtime/conventions.py 659–715. Five _settings.py snapshot producers (Analytics 30–44, Backups 18–37, Billing 109–121, Notifications 72–94, Social 30–47) read directly. Tuple copies retain validated values. Notifications adapter.py 61–98,152–195 preserves configured provider settings while off, with console selection and send refusal. CT/test_module_off_switch_parity.py 71–100 covers loss vs retention. | [`settings-reader-coercion-defaults`](#settings-reader-coercion-defaults) | Derived options and override/boot combinations. |

<a id="deployment-b"></a>

#### deployment / B

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two production contexts from T/project_name/settings/production.py.j2 284–306. A truthy Redis URL selects Redis, unset or empty selects database cache. Both use the same one-shot migration choice (decisions.md 455–498). Configuration is evaluated at startup. | None established in this comparison. | External environment precedence, overrides and rollback. |

### C — Dependencies and layering

<a id="modules-c"></a>

#### modules / C

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 13 direct required_modules edges across eight sources. Auth and Orgs close together (C/manifest/required_modules.py 70–84,130–169). No dependency inferred from spelling. Seven direct kit template consumers plus Social declare the kit. Rule 37 exceptions reconciled below. | None established in this comparison. | Dynamic imports, late host extensions and independent providers. |

### D — Public surface and semantics

<a id="modules-d"></a>

#### modules / D

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Twelve explicit services.__all__ lists total 236 entries. All export is_enabled. Listings services.py 199–249 takes organization explicitly. Compare public names within the module, not across unrelated operations. | None established in this comparison. | Argument and failure compatibility for the remaining exported operations and external callers. |

<a id="cli-d"></a>

#### cli / D

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Five JSON leaves (status and four DR), 14 other leaves and three groups. K/status_command.py 63–70,129 and dr_commands.py 84,148,419,555–560,579. Railway submission has two callers. Selection and acknowledgement are separate. | [`railway-link-discovery`](#railway-link-discovery) | Full report schemas, compatibility, backend combinations and streaming. |

### E — Authorization and trust

<a id="cli-e"></a>

#### cli / E

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Six terminal-decline workflows (plan, apply, update, remove, push, deploy railway) under K/interaction.py 45–103. Other 13 leaves outside that contract. Native schema child selects the one-shot role (K/_runtime.py 86–101, development_commands.py 653–659). Three groups route commands. | None established in this comparison. | Installed provider and operator-role matrix. |

<a id="http-e"></a>

#### http / E

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 46 ordinary identities, 43 authenticated and three public. 38 DRF baseline and eight Orgs initial checks. C/runtime/settings.py 295–325 and drf.py 146–158 establish session behavior. CSV and two signed routes separate. Middleware can redirect before the challenge (Forms README 267–272). | None established in this comparison. | Per-action effective permissions across host overrides. |

### F — Effects and transactions

<a id="http-f"></a>

#### http / F

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two declared consumer senders schedule after commit. Forms services.py 247–296 and _email.py 68–79,114–161 keep best effort. Orgs services.py 119–164,691–723 and views.py 397–423 expose invitation failure. Decisions 672–678, CT/test_post_commit_sender_contract.py 53–105,184–267. Notifications infrastructure and CRM seeds are separate. | None established in this comparison. | Other write paths, rollback and lost acknowledgements. |

### G — Data model basics

<a id="modules-g"></a>

#### modules / G

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Ten model families, two absent. 40 concrete models have display behavior and 36 have ordering. BackupPolicy, NotificationSettings, BillingCustomer and CreditBalance are exceptions (MC rule text 435–436). Inherited Listing and Social types included. Of 15 user links, 12 SET_NULL and three permitted CASCADE (Blog models.py 380, Orgs 122,388, MC 611–621). | None established in this comparison. | Historical migrations, deletion and relationship invariants beyond user links. |

### H — API and protocol shape

<a id="http-h"></a>

#### http / H

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 46 ordinary JSON, two signed and one CSV. Fourteen collections (12 class-backed, two nested CRM actions) with stable ordering, C/runtime/drf.py 34–136 and CT/test_collection_ordering_contract.py 404–548. CRM views.py 81–91,379–399,457–477 validates notes before merging. Orgs _api_views.py 140–220,332–403 accepts absent body and checks supplied JSON. Multipart Blog media is distinct. | None established in this comparison. | Remaining size, negotiation and error variants. |

### I — Outbound integrations

<a id="http-i"></a>

#### http / I

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Three vendor roles. Billing _checkout.py 202–210 and _stripe_client.py 420–500 classify checkout retries. Notifications adapter.py 91–96,151–190 and _delivery.py 110–123 distinguish live delivery from console and zero sends. Analytics services.py 127–180,281–329 handles best-effort capture. | None established in this comparison. | SDK/proxy defaults, total budgets and external behavior. |

### J — Commands and jobs

<a id="cli-j"></a>

#### cli / J

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four of six prompt leaves support noninteractive defaults (plan, apply, update, remove). Push and deploy railway remain interactive. Removal defaults to decline. KT/test_cli_terminal_cancellation.py 404–592 tracks prompt sites. Six development, four DR and three other leaves. DR execute reports partial failure then exits 1 (K/dr_commands.py 548–560). Compare Django J. | [`railway-submission-outcome`](#railway-submission-outcome) | Signals and untraced operational exits. |

<a id="django-commands-j"></a>

#### django-commands / J

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All 19 inherit BaseCommand. Seven --json, ten --dry-run, two --confirm, three --trigger with manual default and helper, two --organization-id. Flags overlap. No --format. Orgs promotion delegates the transaction to _promotion.py 145–180. MC/rules_package.py 252–264 discovers public command files. MC/_package_commands.py 131–250,559–594 checks flags and exceptions. | [`command-failure-exit-contract`](#command-failure-exit-contract), [`command-off-refusal-and-atomic`](#command-off-refusal-and-atomic) | Preview side effects and exceptional outcomes beyond the inspected paths. |

### K — Observability

<a id="cli-k"></a>

#### cli / K

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Up, shell and manage preserve classified or redacted diagnostics. The DR bridge withholds unmarked text. Streamed TTY output is not replayed (K/development_commands.py 558–570,654–666, _development_up_errors.py 48–129, _dr_adapter.py 45–119). Two conditional deploy outcomes checked separately. | [`railway-domain-summary`](#railway-domain-summary) | Remaining streams, provider logging and dashboard consumers. |

<a id="http-k"></a>

#### http / K

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Both Forms adapters use actor/session context (services.py 436–566, Analytics services.py 89–106,257–328). Staff and unresolved actors have explicit policy in Forms tests/test_analytics_request_policy.py 112–268. Billing services.py 124–143 separates version logging from acceptance. | None established in this comparison. | Other event names, field meanings, production queries and alerting. |

### L — Files, packaging and generation

<a id="modules-l"></a>

#### modules / L

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | All twelve have manifests, AppConfig, adapter, public services, py.typed, tests/settings.py and README extension guidance. Nine declare templates, Backups admin-only differs. Four declare base classes, Notifications an extension class, Orgs signals. MC/rules_extensions.py 153–216 checks declarations against source and guide paths. | None established in this comparison. | Bounded to the source contract in §4. |

<a id="generated-l"></a>

#### generated / L

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 90 tracked sources. 43 non-theme Jinja, 11 theme Jinja, 35 copied theme files and one excluded top-level theme README. Common admin pair, root error pair, no shadow. generator/emission_mapping.py 39–118,148–242,278–405 owns 89 template destinations plus lock and registry. Variable shim family separate. CT/generator/test_themes.py 408–467 and CT/test_generator/test_dynamic_emission_outputs.py 37–63. | None established in this comparison. | All emitted combinations and historical outputs. |

### M — Tests and conformance

<a id="modules-m"></a>

#### modules / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve have settings harnesses. Six TenantModel consumers have isolation suites using an explicit restricted default (Billing, Blog, CRM, Forms, Listings, Social). Analytics and Auth also set that default, four inherit. C/testing/settings.py 55–81 permits overrides. MC/registry.py and W/verify.yml 516–543 bind source checks. | None established in this comparison. | Per-rule controls, actual database roles and mandatory branch settings. |

<a id="ui-m"></a>

#### ui / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Theme/e2e/public-pages.ts 25–86 has seven paths (Social twice, Billing, Blog, Listings twice, Auth) plus home in the JS flow. public-pages.spec.ts 187,227,261,393,558 has five groups. Selection follows installed flags, adding a route needs a list edit. Forms requires data fixtures. Kit behavior and rendered lint answer different questions. | None established in this comparison. | All data-backed routes, keyboard, focus and browser execution. |

<a id="validation-m"></a>

#### validation / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four contexts share combined coverage including Backups. Three unit suites Core, CLI, UI, twelve module integration roots. Meta and devtools are outside the unit list. W/ci.yml 20–26 and publish.yml 57–63 call verify.yml 729–733,802–872. S/test_coverage_contexts.py 20–87 checks missing groups, 90% mean and 80% file floor. Release wrapper is an additional comparator for browser launch. | [`release-browser-required`](#release-browser-required) | Hosted results, OS/tool matrix and full behavioral controls. |

### N — Tooling and parity

<a id="validation-n"></a>

#### validation / N

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 26 gates. 20 all four, one local-only (quality), testimony hosted only, four publish bindings (frontend-proof, smoke-install, seals, UI snapshots). W/verify.yml runs the common jobs and three publication steps on both calls. Tag adds seals. S/_sync_ci_gate_catalog.py and gate_registry.json agree on 21 hosted plus 11 hand-owned. The full gate names and memberships are in validation_policy.md 299–329. S/check_workspace_environments.py covers 16 members with devtools explicitly isolated. | None established in this comparison. | Branch requirements, selected runs and exemptions outside the observed projection. |

### O — Documentation and governance

<a id="modules-o"></a>

#### modules / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 12/12 Operations and extension surfaces inspected for the scoped recipes. Forms README 259–270 now distinguishes anonymous challenge from insufficient permission (tests/test_views.py 1107,1994). Notifications README 142–153 answers template ownership. The installation subsets and negative cases closed with gaps 83, 88, 96 and 97 (QST57); tracked module recipes now scan in the docs parity guard. | None established in this comparison. | Remaining prose, references and independent host prerequisites. |

<a id="cli-o"></a>

#### cli / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 22 help paths with examples (CLI/cli_help.py 28–99, KT/test_help_tree.py 46–104). KT/test_docs_command_parity.py rejects retired flags, accepts --output, and checks module README argument semantics (gaps 83, 88, 96 and 97 closed, QST57). K/remove_command.py 586–619 and remove_output.py 46,99 explain retained data. | None established in this comparison. | Unscanned generated and third-party examples. See modules O for add recipes. |

<a id="ui-o"></a>

#### ui / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Five starter references describe Django with declared islands (frontend.md 21–28, implementation_contract.md 133, T/README.md.j2 197, Forms module.yml 8, CRM README 165–185). Nine ordinary shell families and three non-page roles. | None established in this comparison. | Other UI instructions and old project copies. |

<a id="generated-o"></a>

#### generated / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | T/README.md.j2 39–44,103–107,345–354 and OPERATIONS.md.j2 46–77,111–120,216–232 agree on migration and cache readiness. quickscale-operations.md.j2 is a managed module supplement. These three guides are the prose subset of the source roster. | None established in this comparison. | Remaining guide claims, links and copied instructions. |

<a id="host-example-o"></a>

#### host-example / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | One linked opt-in example. examples/client_extensions/README.md 5–19 and module-extension.md 47–64 lead to apps.py ready and backend_extensions.py 15–29. Stable dispatch_uid prevents double registration. CT/test_runtime_extensions.py 449–478 has a twice-register control. No automatic host scaffolding. | None established in this comparison. | Bounded to the source contract in §4. |

### P — Frontend and clients

<a id="ui-p"></a>

#### ui / P

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 83 module templates. The shell owns main and banner (Theme/templates/base.html.j2 47,59–63). Three select calls have labels or aria-label. Seven SEO families and eleven field kinds detailed below. Billing dashboard.html 105–110 now connects both actions to views.py 510–612. Profile links use effective reversals (C/runtime/urls.py 143–200). | [`blog-taxonomy-linkability`](#blog-taxonomy-linkability), [`listings-filter-stale-head`](#listings-filter-stale-head), [`listings-filter-domain`](#listings-filter-domain) | Complete assistive navigation, custom clients, stale responses and host templates. |

<a id="deployment-p"></a>

#### deployment / P

Inert. Cache choices expose no independent UI.

### Q — Locale and presentation

<a id="ui-q"></a>

#### ui / Q

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | T/project_name/settings/base.py.j2 239–245 defaults to en-us, UTC and timezone-aware localization. Two of 83 templates have translation markup (Auth password_reset_from_key.html 15,18, Listings listing_detail.html 34), 81 lack it. No tracked translation catalogs. | None established in this comparison. | Formatting matrix, locale overrides and future multilingual scope. |

<a id="release-q"></a>

#### release / Q

Inert. Build stations have no localized presentation contract.

### R — Compatibility and retirement

<a id="modules-r"></a>

#### modules / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve manifests and package versions match 0.91.0. C/manifest/loader.py 614–661 distinguishes an absent optional embedded directory from an incomplete present one. module-extension.md 870–883 describes removal. Four synthesized vintages remain separately applicable. | None established in this comparison. | Older package combinations, removal and retained data in actual sites. |

<a id="cli-r"></a>

#### cli / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four lifecycle entries share admission (K/_operation_admission.py 173–264). Apply, deploy and remove refuse pending update and update reads its own journal (K/_steps.py 100–118, deployment_commands.py 356–372, remove_command.py 684–725, _module_update_flow.py 483). Fifteen other leaves outside this comparison. | None established in this comparison. | Old ledgers, all historical upgrades and full replay. |

<a id="ui-r"></a>

#### ui / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve declare UI v1. Eight kit dependencies include all seven direct qs_ui template users plus Social. MC/_dependencies_manifests.py 24–34,112. The 0.90.0 steps at 737,767,1501,1552 cover retirement and starter changes. 0.91.0 orders 247–248 distinguish stock from override adoption. | None established in this comparison. | Actual downstream versions, optional apps and copied template changes. |

<a id="generated-r"></a>

#### generated / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Core and UI take the full version floor and next minor ceiling from generator/runtime_pins.py 43–55. CLI/utils/_dependency_write.py 581–598 and S/check_release_published.py 223–243 agree on the replacement range. At 0.91.0 the range is >=0.91.0,<0.92.0. Local wheels use separate evidence. | None established in this comparison. | Older consumers, locks and installed artifacts. |

<a id="adoption-r"></a>

#### adoption / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four release files under C/data/contract_steps. Project counts, aliases and floor treatment below. C/contracts/_adoption_derivation.py 92–147,236–286 resolves unique legacy aliases and applicable obligations. _package_proof.py 356–375,500–550 checks both declared, locked and installed distributions. A declared range alone is insufficient. | [`adoption-embedded-source-checks`](#adoption-embedded-source-checks), [`adoption-project-policy-checks`](#adoption-project-policy-checks) | Per-target semantic sufficiency and downstream state replay. |

### S — Asynchronous delivery

<a id="modules-s"></a>

#### modules / S

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eleven on_commit registrations across seven modules. Rollback controls present in Backups test_maintenance_boundary 1292, Blog test_anonymization 168, CRM test_services 231, Forms test_views 2980, Notifications test_services 339, Orgs test_views 727, Social test_services 586. CRM seeds stages, Social invalidates cache. Three scheduled entry points use a trigger and an off guard. No module scheduler assumed. | None established in this comparison. | External retries, interrupted callbacks, queued delivery and cancellation after commit. |

<a id="http-s"></a>

#### http / S

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two signed ingress paths. Billing services.py 102–153, _locks.py 62–79 and _webhooks.py 60–165 retry failed receipts and deduplicate processed IDs. Notifications services.py 289–352 and _webhooks.py 258–389 use provider ID and ordered transitions. An unmatched event is ignored without a row, while Billing can retain a receipt. Provider failures give 500, malformed Billing input 400 (tests/test_webhook_failure_classification.py 171–452). | None established in this comparison. | Real redelivery, late correlation and cross-event ordering. |

### T — Runtime lifetime and recovery

<a id="modules-t"></a>

#### modules / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Backups services.py 561–625,639–720 and _restore_dispatch.py 169–210 distinguish child launch from completion and release a failed launch claim. Analytics services.py 56–64,107–160 closes the prior client on change. Ten other modules outside this focused resource comparison. | None established in this comparison. | Remaining resources, deadlines, shutdown and process recovery. |

<a id="cli-t"></a>

#### cli / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Docker evidence precedes migration in apply (K/_steps_docker.py 380,473–511,646–727). Deployment releases its lock in finally (deployment_commands.py 554–572). Interrupted apply retains submission evidence. See J for the two response paths. | None established in this comparison. | Long-running child cleanup, deadline and cancellation matrix. |

<a id="http-t"></a>

#### http / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | For the three integrations, Billing _webhooks.py 126–156 separates provider reads from the transaction. Notifications services.py 185–237 materializes deliveries and calls the mailer in the operation. Analytics services.py 56–79,145–185 closes on change. Different outcomes justify different policies. | None established in this comparison. | Actual SDK timeouts, worker drain and overload. |

<a id="deployment-t"></a>

#### deployment / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | Both use predeploy.sh.j2 131–144, migrate then createcachetable. Redis requires no table. C/runtime/cache.py 20–61 tests the selected backend. T/project_name/urls.py.j2 35–71 returns 503 for DB failure, pending migrations or a missing selected table. Process liveness stays independent. C/data/project_contract.yml 188–195 and CT/test_generator/test_generated_production_contract.py 125–154,252–287,334 bind /ready/. No Redis availability assertion. | None established in this comparison. | Bounded to the source contract in §4. |

### U — Build, release and artifact trust

<a id="generated-u"></a>

#### generated / U

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| blocked | The source-only fixture CT/fixtures/emission_manifests.json has react_default 90, react_empty 90 and react_selected 91 entries. Only selected adds the Blog shim. No poetry.lock in these three fixture lists. The guarded Compose option is at T/docker-compose.yml.j2 57 and CT/test_module_page_style_contract.py. Historical 0.90 evidence is not current build evidence. | None established in this comparison. | No current wheel, installed candidate or output comparison supplied. |

<a id="release-u"></a>

#### release / U

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Six routes over Core, UI, CLI, meta, in that order. Makefile 1673–1686 builds source directly. Five staged routes use S/prepare_publish.py 78–95 via ci_build_candidate.sh 42–91, ci_docker_build_test.sh 55–90, install_global.sh 167–207, publish.sh 326–333 and _installed_wheel_venv.sh 420–422. W/verify.yml 1004–1084,1165ff. Separate production-only path under D6. | [`manual-testpypi-candidate`](#manual-testpypi-candidate), [`manual-release-test-environment`](#manual-release-test-environment) | Remote approvals, produced distributions, index verification and promotion records. |

<a id="host-example-u"></a>

#### host-example / U

Inert. Example only, no release artifact.

### V — Data lifecycle and sensitive copies

<a id="modules-v"></a>

#### modules / V

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eight local declarations and five handler registrations including the central Orgs owner, per apps.py. Orgs _checks_declarations.py 122 and tests/test_personal_data_inventory.py 78–179 distinguish central handling from local handlers. No undeclared retention period assumed. | None established in this comparison. | Copies in exports, restores, clients and external providers. |

<a id="http-v"></a>

#### http / V

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Both receipt stores declare account treatment. Billing _anonymization.py 31–67 separates payload and financial attribution. Notifications _anonymization.py 58–130 treats delivery payloads. Forms apps.py 28–57 and README 297–300,337–347 describe a stored retention window and operator schedule. | None established in this comparison. | Third-party deletion, exported data and recovery copies. |

### Change and failure probes

| Population and scenario | Observed comparison | Limit or consequence |
|---|---|---|
| Modules, adding a peer | Author module.yml, adapter, public services, tests and README. Update the release catalog and count, layer map and documented layer, regenerate bundled manifests, add env and shell entries when relevant (module-extension.md 767–803). | Provisioning consumes the validated roster with no second count. CT/test_module_off_switch_parity.py 67, test_manifest_option_validation.py 727, test_manifest_entry_point.py 1042, KT/test_manifest_entry_point_integration.py 48 and test_module_wiring_manager_manifest.py 487,576 also require review. Keep explicit independent release oracles. |
| CLI, UI and builds, adding one more | Registration adds a help path but needs an example. Page selection needs browser fixtures. A new island generates a managed shim. A package needs Poetry and registry entries before S/workspace_packages.mk projection. | Review Makefile 620–659 and S/check_fast.py 396–405 for named sections. Each mechanism has a different discovery boundary. |
| Removal, rename or rollback | Module removal retains data. Names persist in migration metadata, history and state. Pre-rename backup mapping and aliases require explicit proof (roadmap N2–N13). | No implicit downgrade promise. Keep old tokens readable. Return to the recorded baseline or use the documented intermediate upgrade. |
| Lost reply or interruption | See CLI J/T and HTTP S. Apply records dispatch before submission. Billing retries an unsuccessful receipt. Notifications orders updates. | Provider acceptance is unknown after a timeout. No blanket automatic retry. |
| Delayed work or cancellation | See modules S/T. Rollback suppresses on_commit work. Backups launch success and completed recovery are different. | Unverified callback delivery after process death. Operator schedules require suspension during restore under D5. |
| Configuration and dependency failure | See B, I and V. Disabled Notifications keeps a configured map. Analytics can close a prior client. Database-cache readiness depends on selected backend. | No inference about real rotation, throttling under load, Redis health or deleted copies. |

## 5. Coherence items

The table linked from each item defines its population and coverage. The narrower ratio is the applicable workflow. All current variants were verified in source. Guard changes below are proposals. Responsibility follows the cited maintainer surface, with individual assignment unassigned. For behavior changes record release notes, check downstream overrides and ship versioned adoption evidence where applicable. Documentation and check-only corrections require no persisted-data migration.

<a id="manual-testpypi-candidate"></a>

### Item 1 — Verify the staged bytes before promotion

`manual-testpypi-candidate` · rule-violation · resolved · [release / U](#release-u) · 1/2 staging routes · defect, ambiguity · high confidence · technical hand-off

Hosted verifies the staged manifest before PyPI (W/publish.yml 96–144). Manual test/full accepts already-present files, declares presence and offers promotion after a human prompt (S/publish.sh 573–614,1000–1017,1130–1144). A rebuilt file can have the same name but different bytes. Local smoke and the later production check cannot establish which bytes were staged.

**Authority** · Roadmap D6, publish_procedure.md 132–163,905–911

**Compliance** Every staged path must match every candidate filename and digest on TestPyPI before declaring success or offering promotion. Keep the approved production-only exception.

**Guard 80 and migration.** Use the existing manifest verifier in the manual staging function. Refuse missing or different bytes even after a skip, accept identical retries. Stop before the irreversible upload and document retry with the same candidate. **Resolved** (QST34, 2026-12-19): manual `test`/`full` staging reconciles the pinned candidate against TestPyPI through the hosted verifier before success or the production prompt; fake-index controls reject absent and changed bytes and accept identical retries.

<a id="railway-submission-outcome"></a>

### Item 2 — Treat lost submission acknowledgement as unresolved

`railway-submission-outcome` · rule-violation · resolved · [cli / J](#cli-j) · 1/2 Railway submitters at audit; 0/2 remain · defect, ambiguity · high confidence · technical hand-off

K/_finalize.py 507–563,603–689 and C/apply/steps/finalize.py 49–59 keep evidence and stop. K/_deploy_service_config.py 426–471,585–587 warns on the same timeout and returns. With successful variable readback K/deployment_commands.py 554–572 can finish successfully. Detachment excuses waiting for the build. It does not acknowledge the upload.

**Authority** · Roadmap D13, implementation_contract.md 159–164

**Compliance** A lost Railway submission reply must produce an unknown-outcome diagnostic, exit 1 and instructions to reconcile provider history before resubmission.

**Guard 81 and migration.** Cover both callers of CLI/utils/_railway_cli.py 376–440. Reject success after a timeout even when readback succeeds, accept an acknowledged detached submission. Update automation notes before changing the status. Do not retry automatically.

**Resolution.** QST35 makes a lost acknowledgement an unknown outcome on both submitters: the standalone deploy raises the failure before variable readback or the success summary, the apply step returns the same diagnostic while keeping its recorded submission marker, and neither retries automatically; an acknowledged detached submission still completes. The Railway deployment guide states the provider-history reconciliation rule for automation. Gap 81 is closed.

<a id="command-failure-exit-contract"></a>

### Item 3 — Propagate a partial media copy to the command exit

`command-failure-exit-contract` · rule-violation · resolved · [django-commands / J](#django-commands-j) · 1/2 operator entry points at audit; 0/2 remain · defect, ambiguity · high confidence · technical hand-off

C/dr_engine/_media.py 442–449,489–497,580–601 can return partial for a ready v1 manifest whose live file went missing. K/dr_commands.py 315–317,548–560 and K/_dr_report.py 180–190 fail the execution. Backups command sync_media 54–75 prints success or JSON and returns normally. This contradicts the all-command closure at b460a3247, item 2. Billing's original fix holds.

**Authority** · Module Conventions 17, user_manual.md 719

**Compliance** A mutating operator command must fail nonzero on partial execution, even when the adapter returned normally. Preserve its machine report. Preview, transport and manual follow-up are separate outcomes.

**Guard 82 and migration.** Pair Django and CLI controls against the same partial adapter result. Require one parseable report, no success claim and failure status. Accept complete copies and read-only previews. Document changed exit handling and check copied paths before retry.

**Resolution.** QST39 maps a non-dry-run partial media result to command failure on both entry points: the Django command emits its one JSON report, then raises `CommandError` naming the missing paths and the target destination to inspect for already copied files, and CLI execute exits nonzero after its one JSON report; complete copies and dry-run previews succeed. Controls in `quickscale_modules/backups/tests/test_dr_management_commands.py` and `quickscale_cli/tests/commands/test_dr_commands.py` feed the same missing-live-file result to both. Gap 82 is closed.

<a id="orgs-manual-route-mount"></a>

### Item 4 — Keep the project home reachable in the Auth example

`orgs-manual-route-mount` · rule-violation · resolved · [modules / O](#modules-o) · 1/2 manual includes · collision, defect · high confidence · technical hand-off

organizations.md 57–61 and orgs/module.yml 317–336 use orgs/ in both modes. Auth README 201–211 places an empty prefix before the host home in solo. Combined with orgs/urls.py 34–36 the index and home both resolve at /. OrgListView wins and the solo mixin raises 404 (_view_org_management.py 327, _view_context.py 26–38). This requires adding the home the instructions describe. T/project_name/urls.py.j2 80–86 is unaffected.

**Authority** · Module Conventions 7, lines 192–200

**Compliance** Manual URL examples must use the active manifest mount and leave the site root to the project in every mode.

**Guard 83 and migration.** Check maintained Markdown includes against both manifest branches, reject a root mount before home and accept orgs/ alongside home. Correct the example and publish a route migration note for hosts that copied it. A generic root redirect would steal home again.

**Resolution.** QST57 mounts orgs at `orgs/` in the Auth manual example in both modes, adds the copied-host prefix remedy, and extends the docs parity guard to reject a root orgs mount in tracked module guides while accepting the prefixed mount. Gap 83 is closed.

<a id="blog-taxonomy-linkability"></a>

### Item 5 — Handle labels without a routable slug consistently

`blog-taxonomy-linkability` · drift · resolved · [ui / P](#ui-p) · 2/3 taxonomy consumers at audit; 0/3 remain · defect · high confidence · technical hand-off

Blog _post_card.html 12–25 renders text if reversal fails. post_detail.html 16–22 reverses inline and _sitemap.py 39–43 calls get_seo on every label. models.py 291–369 and urls.py 34–38 admit an empty stored slug but require a nonempty route. The published fixture in tests/test_views.py 1207–1238 can render its card and fail detail and sitemap.

**Proposed rule** When a taxonomy label has no reversible public URL, display its text and omit its sitemap location. Retain all valid links.

**Guard 84 and migration.** Exercise both label kinds on a card, detail and sitemap with valid and blank slugs. Keep existing labels intact. Requiring slugs instead would need a collision-aware backfill and freeze new URL identities. Include overridden templates in adoption notes.

**Resolution.** QST44 renders a blank-slug category or tag as unlinked text on blog cards and the detail page and omits blank-slug labels and posts from the sitemap, while every valid link and URL stays intact; controls in `quickscale_modules/blog/tests/test_views.py` and `test_sitemap.py` exercise both label kinds with valid and blank slugs across card, detail and sitemap. Gap 84 is closed.

<a id="forms-answerable-definitions"></a>

### Item 6 — Require a usable answer for each required field

`forms-answerable-definitions` · drift · resolved · [ui / P](#ui-p) · 3/11 default field kinds at audit; 0/11 remain · defect · high confidence · technical hand-off

Forms models.py 191–276 and admin.py 20–24 permit required active fields with empty options and no initial value. form_page.html 29–77 offers no usable answer for an empty select or radio or an unpopulated hidden control. services.py 583–607,695–715 requires a value. Seven editable scalar types and the boolean checkbox can submit from these defaults.

**Proposed rule** An active required field offered on the stock page must admit an answer. Choice fields need usable options and required hidden fields need a supplied value. Preserve boolean false.

**Guard 85 and migration.** Check editor and model admission plus stock submission for all eleven types. Reject impossible active definitions, allow a populated choice and optional hidden. Either provide configuration in the inline or refuse activation until configured elsewhere. Review existing forms before enforcing this, preserve submitted snapshots and document API-only exceptions.

**Resolution.** QST43 provides the options configuration in the inline and refuses activation elsewhere until configured: model validation refuses an active required select/radio — and a checkbox that declares option values — with no non-blank option value, the stock editor refuses an active required hidden field, and drafts, optional fields, boolean `false` and host-supplied hidden values stay valid, with the Forms README recording detection and repair for existing definitions and all eleven types exercised on the stock page. Gap 85 is closed.

<a id="forms-number-step"></a>

### Item 7 — Allow valid fractional answers through the browser

`forms-number-step` · drift · resolved · [ui / P](#ui-p) · 1/3 numeric kit sites at audit; 0/3 remain in Forms (Listings currency steps unchanged) · defect, ambiguity · high confidence · technical hand-off

Listings listing_list.html 31,35 declares hundredths on both prices. Forms views.py 431–436,503 and form_page.html 77 pass no step. U/templatetags/_controls.py 207–248 and U/templates/qs_ui/input.html 1 omit it. From an empty input the browser defaults to an integer step while Forms services.py 633–654 accepts fractions. A direct POST test (Forms tests/test_scalar_field_contract.py 426) misses that difference.

**Proposed rule** A numeric control must allow the precision accepted by its field contract. Use an unrestricted step for unquantized answers and keep explicit currency increments.

**Guard 86 and migration.** Discover numeric kit calls including dynamic field types. Check a blank-start fractional answer through native submission and direct POST, reject out-of-range values at the service. Update Forms and copied overrides only. An integer-only service would change accepted answers.

**Resolution.** QST43 renders `step="any"` on Forms number rows only, leaving the two Listings currency controls at their explicit hundredths step: Chromium submits `-3.5` and `2` from blank with no step mismatch, direct POST stores both verbatim, and out-of-range fractions reach the service and fail its bounds; the Forms README tells override owners to carry the same `step="any"`. Gap 86 is closed.

<a id="railway-link-discovery"></a>

### Item 8 — Use the same project link evidence for apply and deploy

`railway-link-discovery` · drift · resolved · [cli / D](#cli-d) · 1/2 Railway submitters · defect, ambiguity · high confidence · technical hand-off

K/deployment_commands.py 470 and _deploy_steps.py 285–305 query status through CLI/utils/_railway_cli.py 237–301. It describes a supported link outside the checkout. K/_apply_intent.py 293 and _finalize.py 519,539–544,618–619 infer a link from a local directory. C/apply/steps/finalize.py 42–45 skips successfully even with an approved deployment on a markerless linked checkout (roadmap 606).

**Proposed rule** When deployment is requested, determine link state from the active provider project and environment. Distinguish confirmed absence from unknown and never equate a directory with approval.

**Guard 87 and migration.** Check planning, execution and recovery with a linked markerless checkout, a confirmed unlinked checkout and failed status. Preserve admission and pending submission evidence. Shared status lookup keeps automatic selection. Requiring explicit target confirmation adds a prompt but avoids surprising existing callers. Announce newly reachable deployments before rollout.

**Resolution.** QST52 implements the shared status lookup: apply intent, step-14 execution, ambiguous-submission recovery and partial-embed cleanup all read the live provider state at the actual output path, separating a confirmed unlinked report from an unknown read and never treating a local `.railway` marker as approval. A linked markerless project deploys after the existing destructive/remote confirmation (whose list now names the live-checked Railway deployment), bound to its proved project, environment and service IDs and submitted with those selectors, a stale marker submits nothing, and offline/unknown, changed-target and prior-ambiguous-submission states stop with guidance. Gap 87 is closed.

<a id="module-plan-add-examples"></a>

### Item 9 — Make the add command select the intended module

`module-plan-add-examples` · drift · resolved · [modules / O](#modules-o) · 3/7 README recipes · defect, ambiguity · high confidence · technical hand-off

**Snapshot evidence.** At the audited snapshot, Auth 177, Blog 141 and Listings 127 pass two positional arguments and CRM 147 passes one that binds to project_slug and is ignored; Forms 307, Backups 322 and Storage 166 use the picker. K/plan_command.py 65–140 defines a flag and one optional slug. K/_plan_reconfigure.py 243–301 reads the current project. CLI/cli_help.py 250–259 changes formatting only. decisions.md 73 and user_manual.md 844,869 also imply a named argument.

**Proposed rule** Published add examples must select the module through the supported interface. Show a new slug with the new-project wizard, run `plan --add <module>` inside an existing project, or name the picker choice in prose for bare `plan --add`.

**Guard 88 and migration (historical proposal, delivered by the resolution below).** Extend CLI tests/test_docs_command_parity.py 94–126,232–315 beyond option names and docs fences to tracked module recipes and inline examples. Reject extra or ignored slugs and accept the picker. The named-selector alternative is implemented (see Selector delivery); the remaining guard work is the parity extension to tracked module recipes. Correct the decision shorthand and manual together. Version pinning remains explicitly unshipped.

**Selector delivery.** QST69 implements the named selector: inside an existing project `quickscale plan --add <module>` binds one available module through the same dependency and configuration checks as the picker, bare `quickscale plan --add` keeps the picker, and unknown, extra or conflicting names fail before any write; the CRM recipe now selects its module as written. Remaining work then stayed with QST57: correct the slug-form recipes in the Auth, Blog and Listings READMEs and extend the docs parity guard to tracked module recipes. This item stayed open until that work landed.

**Resolution.** QST57 rewrites the Auth, Blog and Listings recipes as `plan --add <module>` inside an existing project, documents the bare picker and the fresh wizard slug in each guide, aligns decisions.md 73 to the dual form, and extends the parity guard to tracked module recipes and inline examples, rejecting extra and unknown slugs and the equals form. Gap 88 is closed.

<a id="manual-release-test-environment"></a>

### Item 10 — Use the workspace test environment in fresh manual builds

`manual-release-test-environment` · rule-violation · resolved · [release / U](#release-u) · 2/3 test roots · defect, ambiguity · medium confidence · technical hand-off

S/publish.sh 276–322,781–789,1091–1144 runs UI at root and Core and CLI from package directories. Their poetry.toml 5–6 disables local creation but does not choose the root interpreter. In a fresh shell with pytest only in the root environment (pyproject.toml 37), these invocations can fail or use different tools. Supplied candidates skip fresh tests. Actual Poetry selection is environment-dependent.

**Authority** · Root environment policy and workspace_packages.py 231–246

**Compliance** Every fresh release test dispatch must resolve the root test environment, preserving each suite's import paths and test configuration. Honor the roster exclusions.

**Guard 89 and migration.** Use a roster-driven control recording interpreter, directory and test target rather than merely stubbing pytest. Reject ambient resolution with no activated environment and accept an explicit root interpreter from a member directory. Keep supplied candidate checks separate. Update the maintainer procedure. **Resolved** (QST34, 2026-12-19): `run_tests` captures the root Poetry interpreter before entering members, a recording-interpreter control traces interpreter, directory and suite for Core, UI and CLI and refuses an unresolvable interpreter without ambient `poetry run pytest`, and the maintainer procedure states the root-environment rule.

<a id="adoption-embedded-source-checks"></a>

### Item 11 — Prove embedded delivery without matching implementation text

`adoption-embedded-source-checks` · rule-violation · decided · [adoption / R](#adoption-r) · 16/18 new manual steps · tax, ambiguity · high confidence · architectural hand-off

Orders 230–238, 241, 242, 244, 245 and 247–249 check text in embedded source. The other two, 240 and 250, have no embedded target. See 0.91.0.yml 550–861 and the ancestry comparison below. A helper rename can force another witness change and an unchanged marker can outlive the behavior. C/data/project_contract.yml 129–144 requires module evidence. S/_vintage_classes.py 460–484, 512–562 checks scope and a required path, allowing structured proof.

**Authority** · decisions-upgrades.md 68–82

**Compliance** New manual steps must not text-match embedded module implementations. Retain required evidence for each changed module and credit delivery at a supported structured boundary.

**Guard 90 and migration.** Make the local vintage check reject a fresh embedded text target and accept a scoped structured manifest witness that proves the change. Where no such witness exists, extend the proof model before removing existing coverage. Issue successor IDs, preserve legacy credits and test a stale embed versus a sealed update. Do not edit historical predicates in place.

**Progress.** QST63 delivered the sealed-delivery proof at update finalization for Forms: the final installed tree is compared with the re-resolved seal tag tree apart from the module pyproject lockstep-pin images, proven delivery settles the adopted Forms module failures at plain finalization (a confirming run still requires the declared witness), and divergence stays pending with upstream or override guidance; apply, deploy and status keep verifying the declared text witness until successors recast it. QST82 has delivered the journal-independent form of that proof: a core-owned seam derives its receipt from `ModuleState` version/commit/branch, applies only the closed enumerated module pyproject pin forms shared by writers and readers, proves a clean committed project after journal removal with no Git writes over LF and CRLF alike, with or without Git text normalization, rejects stale, edited and genuinely older seals, and leaves manual host actions as separate declared steps; a seal failure is never acknowledgement-bypassable. The Forms metadata successor is delivered in QST65; successor steps for the remaining module-only orders stay with the remaining successor slices. QST83 has delivered the declaration compatibility boundary: the index fixes the enumerated grandfathered unmarked ids and the marker introduction release, and the loader refuses an unmarked step outside that set at assembly while every shipped reading is unchanged; the new evidence kinds stay with QST84–QST88. QST84 has delivered the scoped sealed-module reader adapter: a modaless non-optional module target requiring exactly its module verifies through the journal-independent proof at or above the step minimum and fails closed without a provider, rejecting stale embeds, unknown pin forms and older intact seals while historical text readings are unchanged; QST85 has delivered consumer applicability unification: a well-formed sealed-module step for an absent module is inapplicable across pending derivation, admission and automatic/confirmed recording, an eligible installed vintage still records, and a later unproved embed becomes pending without lowering the persisted scalar. QST121 has delivered fresh-writer withholding: a fresh snapshot stamps no token for a well-formed sealed-module step and derives its completion scalar from the stamped set when an applicable sealed step is withheld (keeping the generation release otherwise), holding an applicable withheld step below its release while `project_contract` records the generation release and every other active step keeps fresh stamping. QST88 has delivered the gate-side shapes: the vintage gate recognizes the new modes and the modaless sealed form as one mode under the universal shape rule, carries the marker into semantic identity so `prose_only` cannot excuse a flip, validates the fixed grandfathered boundary against the assembled declaration, and the zone report classifies the new kinds as seams or managed regions. QST123 has delivered the unproved lifecycle proof: public apply fixtures show an absent module's sealed step inapplicable without holding the scalar, a later unproved embed pending with the persisted scalar unchanged and the refused post-write gate leaving the unfinished-apply ledger, and a fresh split-ref embed earning no sealed credit with the scalar below the successor release while `project_contract` records the generation release. QST64 has delivered activation: the vintage gate rejects fresh embedded text targets on marked manual steps and the runtime reader fails them identically, zero- or multiple-mode targets and malformed supersession refuse in gate, loader and reader alike, and the same-fixture parity corpus gives identical verdicts in staged and range modes; the remaining module successors stay with the remaining successor slices. QST126 has delivered CLI provider supply: core verification forwards the sealed-proof provider and every CLI admission, recording, recorded-evidence and status content check supplies the journal-independent installed proof, so an intact sealed embed at or above the step minimum records while edited, stale, unsealed and genuinely older embeds stay pending and an absent module stays inapplicable; the remaining module successors stay with the remaining successor slices. QST81 has delivered the proved-embed lifecycle proof: public apply and update fixtures carry each unproved end state to a proved embed through embed, retry and provenance-repair recovery, recording the sealed step and advancing the scalar on re-proof, while acknowledgement alone never proves a sealed embed. QST97 has delivered the Blog routable-slug successor: `blog-routable-slugs-sealed` (order 270) proves the installed Blog tree against its seal over the predecessor's three Blog paths and explicitly supersedes the historical order-253 AST witness, whose bare-filter snippet could never match the shipped chained return; an intact seal at or above 0.91.0 records while edited and genuinely older seals stay pending, recorded predecessor ids stay readable, and the gap stays open through the remaining successor slices. QST114 has delivered the managed analytics reader slice: the shipped reader emits as a hash-tracked managed implementation and declaration pair behind a managed shim with user-owned overrides, the marked manual successor (sole superseder of the informational order-246 step) checks the exact shipped shim bytes and the overrides export on a project-owned surface while unknown managed bytes refuse untouched and unrecorded, and the gap stays open through QST115, QST66 and the remaining successor slices. QST93 has delivered the Social and Notifications successors: five sealed steps (orders 290–294) supersede the historical text and AST witnesses over the same module paths, an intact seal at or above 0.91.0 records while edited and genuinely older seals stay pending and an absent module is inapplicable, recorded predecessor ids stay readable, and the gap stays open through the remaining successor slices (QST96, QST100, QST133). QST94 has delivered the Analytics and Orgs successors: four sealed steps (orders 296–299) supersede the historical text and AST witnesses over the same module paths, an intact seal at or above 0.91.0 records while edited and genuinely older seals stay pending and an absent module is inapplicable, recorded predecessor ids stay readable, and the gap stays open through the remaining successor slices (QST96, QST100, QST133). QST95 has delivered the Backups successors: six sealed steps (orders 301–306) supersede the historical text and AST witnesses over the same module paths, an intact seal at or above 0.91.0 records while edited and genuinely older seals stay pending and an absent module is inapplicable, recorded predecessor ids stay readable, and the gap stays open through the remaining successor slices (QST96, QST100, QST133).

**Forms metadata successor (QST65).** Order 248 remains readable as historical evidence. Its active successor checks the installed Forms seal, not source text or project templates; the migration probes use both site shapes and cover a renamed helper, a stale embed, absence, recovery and byte-identical repeat. Gap 90 remains open for its remaining module and mixed analytics slices.

<a id="release-browser-required"></a>

### Item 12 — Fail a required lifecycle test when Chromium cannot start

`release-browser-required` · rule-violation · resolved · [validation / M](#validation-m) · 2/3 release invocations at audit; 0/3 remain · ambiguity · high confidence · no companion action

S/ci_github.sh 234–237 sets the required-browser flag locally. Both W/verify.yml callers install Chromium but run the script without the flag (1135–1153). S/test_e2e.sh 1107–1129 and CT/test_e2e_full_workflow.py 285–312,601,630 allow a launch failure to skip two browser cases. A different smoke can still catch a persistent outage. A complete green run is not inferred.

**Authority** · validation_policy.md 33,399–418,433–444

**Compliance** Release E2E must fail if the required browser cannot launch. Keep optional developer probes separate.

**Guard 91 and migration.** Trace each reusable-workflow caller and the local release wrapper. Simulate successful install followed by launch failure and require failure in all three. Accept successful launch and optional local skips. Update runner fixtures before making the shared job strict.

**Resolution.** QST55 sets the required-browser flag on the shared `verify.yml` E2E step that both hosted callers (`ci.yml`, `publish.yml`) delegate to, matching the local release wrapper in `scripts/ci_github.sh`, and removes the literal-tilde browsers-path override so the workflow install and the runner install share Playwright's resolved default location. The simulated launch-failure controls fail before any lane under the flag, a working launch passes, and an optional local run still warns and continues; the pin controls in `scripts/test_ci_github.py` trace both callers, the shared step and the local wrapper. Gap 91 is closed.

<a id="listings-filter-stale-head"></a>

### Item 13 — Keep document metadata aligned with the visible URL

`listings-filter-stale-head` · drift · resolved · [ui / P](#ui-p) · 1/2 content lists at audit; 0/2 remain · defect, ambiguity · high confidence · technical hand-off

Blog views.py 317–335 and _pagination.html 7–17 navigate whole pages. Listings views.py 210–255 computes noindex for a nonempty filter, then listing_list.html 24–28,57–60 pushes the URL and swaps results alone. A direct load includes the head. No crawler outcome is claimed. Theme/e2e/public-pages.spec.ts 409–436 pins enhancement.

**Proposed rule** A list that changes the browser URL must expose the same head policy as a direct load, including back and forward. Preserve the required same-page filter interaction.

**Guard 92 and migration.** Compare both lists before and after filtering, clearing and history restore. Reject stale robots metadata and accept unchanged canonical URLs. Update metadata in the enhanced response. Full navigation would simplify head updates but requires revisiting the no-reload control. Notify template owners.

**Resolution.** QST45 carries the head state (title, canonical, noindex) and current filter values in the results fragment; the kit script applies them after a successful swap or history restore only, so filtering, clearing and back/forward match a direct load without a reload while denied or failed requests leave URL, results, head and form untouched. Controls in listings `test_views.py`, kit `test_htmx.py` and the generated public-pages browser spec. Gap 92 is closed.

<a id="listings-filter-domain"></a>

### Item 14 — Offer only reachable public filter values

`listings-filter-domain` · drift · resolved · [ui / P](#ui-p) · 1/4 controls at audit; 0/4 remain · defect · high confidence · technical hand-off

Listings listing_list.html 30–47 offers two bounds, location and status. Only status includes an impossible choice. Sold and published are distinct (models.py 101–104), and views.py 195–208 limits the queryset to published before filters.py 14–47 intersects it with sold. tests/test_views.py 74–130 covers published.

**Proposed rule** A selectable public filter value must be satisfiable within the base visibility policy. Preserve the published-only queryset.

**Guard 93 and migration.** Remove the impossible choice or remove the redundant status control. Exercise each offered value with a matching permitted fixture and confirm nonpublic records stay absent. Document existing query URL behavior before dropping any parameter.

**Resolution.** QST45 removes Sold from the public status choices so only All and Published are offered, each satisfiable within the published-only base queryset, while an old `?status=sold` URL answers empty and exposes nothing. Controls in listings `test_views.py` (rendered choices and the old sold query) and the public-pages browser spec (legacy sold back-restore). Gap 93 is closed.

<a id="adoption-project-policy-checks"></a>

### Item 15 — Check project integration points independently of implementation spelling

`adoption-project-policy-checks` · rule-violation · decided · [adoption / R](#adoption-r) · 3/18 new manual steps · tax, ambiguity · high confidence · architectural hand-off

Orders 240, 244 and 250 couple credit to Docker copy text, a settings statement sequence or a frontend install option (0.91.0.yml 682–695,751–775,852–861). The other 15 manual steps target modules alone. Order 244 also checks a legitimate kit invocation and overlaps gap 90. Neither an AST spelling nor a literal command is a managed boundary. Equivalent custom implementations can require operator overrides. The order 250 cited at the 2026-12-18 basis was a coherence working-tree Compose patch; in the merged 0.91.0 declaration, order 250 is `railway-python-service-settings` on `.railway/railway.py` and no step targets `docker-compose.yml`. The scheduled disposition is the [build-evidence plan](../planning/build-evidence-plan.md) and its QST112/QST113 build slices in the roadmap; QST113 is only the build-slice disposition, and this gap stays open through QST66 and any other required linked work until its last required slice passes.

**Authority** · decisions-upgrades.md 68–76

**Compliance** New checks in user-owned files must verify a declared package call, schema key, tracked file or managed region. A project may choose its implementation behind that boundary.

**Guard 94 and migration.** Classify each target, including alternatives. Reject command strings outside markers, accept a real kit invocation or marker pair. Move shared policy into an owned helper or region first, then add successor checks. Preserve edited files, prior identifiers and release-specific upgrade instructions.

**Progress.** QST82 has delivered the journal-independent installed proof, the proof its share of this gap depends on: closed enumerated managed exceptions shared by writers and readers, manual host actions kept as separate declared steps, and a recorded acknowledgement class (seal failures are never bypassable) with its operator recovery. The gap stays open through QST112/QST113, QST67, QST66 and the remaining linked slices. QST83 has delivered the declaration compatibility boundary under the same proof: the per-step marker and the fixed grandfathered set are validated at loader assembly with no shipped reading changed, and gate-side classification and activation remain with QST88 and QST64. QST84 has delivered the sealed-module reader adapter under the same proof, exercised synthetically only; QST85 has delivered consumer applicability unification under the same proof; gate classification and activation remain with QST88 and QST64. QST88 has delivered the gate mode shapes, marker identity and manifest boundary pass-through, with the new kinds classified as seams or managed regions; activation remains with QST64. QST64 has delivered that activation with the same-fixture parity corpus: marked embedded text evidence refuses in gate and reader alike, so the remaining slices classify and issue their successors under the active kinds; the gap stays open through QST112/QST113, QST67, QST66 and the remaining linked slices. QST112 has delivered the Dockerfile slice: the frontend install and whole-output copy sit in core-owned managed regions rendered from constant bodies, their marked successors check the regions as `managed_region` evidence with order 240 superseded but historically readable, and the gap stays open through QST113, QST67 and QST66. QST113 has delivered the Compose slice: the frontend install sits in a core-owned managed region rendered from a constant body, its marked successor checks the region as `managed_region` evidence with no predecessor retired and the 0.89.0 witness keeping its historical reading, and the gap stays open through QST67 and QST66. QST114 has delivered the managed-reader slice of the browser-evidence plan: the analytics pair and shim are hash-tracked managed destinations classified managed by the vintage classifier, the manual successor checks only the exact shipped shim bytes and the user-owned overrides export, and orders 203/206/244 prose sequences the hand-edits-first pre-run commit with predicates byte-identical; the gap stays open through QST115, QST67 and QST66. QST67 has delivered the combined build proof: the delivered regions are proved in a real image build with unattended install recovery and a nested public asset served through the production static path, and by real region sync on both migrated shapes preserving outside-marker bytes, and the gap stays open through QST66.

<a id="railway-domain-summary"></a>

### Item 16 — Report the result of domain provisioning

`railway-domain-summary` · drift · resolved · [cli / K](#cli-k) · 1/2 conditional outcomes at audit; 0/2 remain · defect, ambiguity · high confidence · technical hand-off

K/_deploy_steps.py 497–516 warns and returns no domain on a normal unsuccessful attempt. K/deployment_commands.py 518–531,567 passes that result through. K/_deploy_service_config.py 528–541 qualifies database linking and the URL but always lists domain creation as successful. This needs the remaining steps to reach the summary.

**Proposed rule** Summary claims for conditional setup steps must reflect their returned outcome. Keep optional failures distinct from required failures.

**Guard 95 and migration.** Exercise both bullets for all combinations, reject a generated-domain claim without a result and accept a manual follow-up. Omit the bullet or report unavailable. The latter preserves operator guidance. Update transcript fixtures and operator docs.

**Resolution.** QST35 conditions the public-domain summary bullet on the confirmed domain URL the domain step returned, reports an unavailable domain with the manual `railway domain` follow-up instead of a generated claim, and keeps the database-link bullet on its own result; the four domain/database combinations are exercised in the deployment summary controls. Gap 95 is closed.

<a id="module-migration-guidance"></a>

### Item 17 — Give generated projects an executable migration remedy

`module-migration-guidance` · rule-violation · resolved · [modules / O](#modules-o) · 2/3 generated-compatible examples · defect, ambiguity · high confidence · technical hand-off

Seven README invocations across five modules. Auth 218 selects the schema role. Auth 237 and Blog 220 prescribe bare migrate for missing tables. The ordinary split-role environment cannot perform DDL (C/runtime/privilege.py 155–199, T/project_name/settings/local.py.j2 156–157). Four manual host recipes (Blog 167, Listings 142, CRM 154, Forms 330) have unspecified role setup and are outside the failure count.

**Authority** · decisions.md 455–498

**Compliance** Every migration remedy applicable to generated projects must select the documented one-shot schema role or the supported launcher. Qualify independent host instructions by their own DDL setup.

**Guard 96 and migration.** Scan troubleshooting prose and fenced examples. Reject an unqualified bare command in split-role guidance. Accept the launcher or scoped one-shot prefix, never persistent settings. Cross-link the same remedy from both guides.

**Resolution.** QST57 puts the Auth and Blog troubleshooting remedies on the scoped schema-role launcher form (cross-linked from Blog troubleshooting to the launcher contract) and the manual migration recipes in the five guides on the launcher form, and the parity guard rejects a bare `manage.py migrate` span in module guides. Gap 96 is closed.

<a id="settings-reader-coercion-defaults"></a>

### Item 18 — Apply the direct-read rule outside snapshot factories

`settings-reader-coercion-defaults` · rule-violation · resolved · [modules / B](#modules-b) · 0/12 modules remain affected · tax, ambiguity · high confidence · no companion action

**Reconciliation.** Running Rule 3 over the module tree from `7e89c9ce834b9793c0c585ed185c174fb369e0d9` reports 22 scalar wrappers: Blog 5 (two enabled reads and three upload limits), Storage 5 (two enabled reads and three URL reads, including two reads of its declared `MEDIA_URL`), Backups and Billing 2 each, and Analytics, Auth, CRM, Forms, Listings, Notifications, Orgs and Social 1 each. The same check over the current module tree reports zero. The prior deliveries replace each offending wrapper with a direct read.

**Authority** · Module Conventions 3, lines 87–105

**Compliance** Read manifest-typed scalar settings without runtime conversion. Keep immutable copies of validated sequences, static annotations and operations on derived values outside this rule.

**Guard 52.** S/module_conventions/_settings_reads.py shares the scalar predicate with the snapshot guard. Rule 3 checks every discovered module without a name allowlist. It rejects bare single-argument `bool`, `float`, `int` and `str` wrappers over manifest-typed direct reads and supported same-scope aliases, while accepting direct values, derived operations and tuple copies. The on-disk new-module control fails with the former allowlist and passes without it; the shipped corpus and Rule 42 controls keep the existing Blog and Social behavior. Gap 52 is closed by QST92.

**QST75 partial closure.** The CRM and Forms services preserve both boolean values; the Rule 3 control accepts each shipped reader and rejects its rewrapped form. Each module has its own sealed adoption step.

**QST90 partial closure.** Listings and Notifications read their enabled flags directly, with rewrapping rejected by Rule 3. Notifications retains the configured provider settings while disabled. Both modules have separate sealed adoption steps.

**QST59 partial closure.** Orgs and Social read their enabled flags directly. Rule 3 accepts both shipped readers and rejects their rewrapped forms. Social keeps its direct URL reads and immutable provider allowlist snapshot. Each module has a separate sealed adoption step.

**QST91 partial closure.** Storage reads its manifest-typed flag and URLs directly, and Rule 3 rejects rewrapping them. Startup refusal, media URL suffix processing and inventory behavior are unchanged. The separate sealed Storage adoption step proves delivery without retiring the inventory step.

<a id="manual-orgs-prerequisites"></a>

### Item 19 — State the organization baseline before manual setup

`manual-orgs-prerequisites` · drift · resolved · [modules / O](#modules-o) · 2/5 recipes · tax, ambiguity · high confidence · no companion action

Seven manifests require Orgs directly. Among five explicit manual app recipes Auth 191–197, Blog 154–161 and Listings 135–141 name the baseline. CRM 151–157 and Forms 320–331 omit it despite imports in models.py 27 and 12 respectively. Mentioning tenant behavior elsewhere leaves the installer to reconstruct prerequisites. Billing and Social lack equivalent checklists.

**Proposed rule** A manual installation recipe must name its direct app prerequisites or link to a baseline that installs them. Generated dependency closure remains automatic.

**Guard 97 and migration.** Review all explicit app lists against required_modules and trace linked baselines. Reject an omitted required app and accept a shared prerequisite guide. Linking avoids duplicating setup. An inline list is easier to copy but needs synchronization on every manifest edit.

**Resolution.** QST57 names `quickscale_modules_orgs` in the CRM and Forms manual `INSTALLED_APPS` recipes (Forms also names analytics and notifications) from each manifest's `required_modules`, and the parity guard rejects a manual app list omitting a required app. Gap 97 is closed.

<a id="module-discovery-count-consumers"></a>

### Item 20 — Avoid a second release count in provisioning

`module-discovery-count-consumers` · drift · resolved · [modules / M](#modules-m) · 1/2 shell consumers · tax · high confidence · no companion action

S/version_tool.sh 28–58 follows the authoritative list. S/provision_ci_postgres.sh 78–95 rechecks exactly twelve after discovery already checks the release count and catalog (C/contracts/module_discovery.py 390–466,702–719). An approved thirteenth module still fails provisioning. The extension checklist at module-extension.md 767–803 does not enumerate that edit.

**Proposed rule** Consumers of validated discovery must follow the approved inventory. Preserve independently scoped release fixtures and validation for a copied standalone shim.

**Guard 98 and migration.** Use an approved extra-member fixture in both shell consumers. Accept a valid updated count and reject missing, duplicate or unsorted entries. Either consume the validated roster or explicitly publish a second versioned release inventory with its own owner. Prefer the first and revise generic count fixtures together.

**Resolution.** QST56 deletes the twelve-module recheck from provisioning so both shell consumers follow the validated discovery roster, and gives `version_tool.sh` the same empty, unsafe, duplicate and unsorted rejection provisioning already applied; missing entries stay rejected by the discovery shim's catalog validation, and the standalone-shim fallback is unchanged. Gap 98 is closed.

<a id="command-off-refusal-and-atomic"></a>

### Item 21 — Keep transaction ownership in command support

`command-off-refusal-and-atomic` · rule-violation · resolved · [django-commands / J](#django-commands-j) · 1/19 public commands at audit; 0/19 remain · tax · high confidence · no companion action

Storage media_inventory 115–146,251 opens atomic in a helper inside the command file. Eighteen others have no such call. Forms _retention.py 1–7,56 demonstrates the support boundary. Read-only scope requires a transaction but rule 17 explicitly governs placement. The later inventory path (3a762dae7) breaks the original placement rule at 74ce2db24 item 35. Scheduled refusal still conforms.

**Authority** · Module Conventions 17, lines 473–481

**Compliance** Keep the transaction around the operator read scope in a service or command-support module, including read-only operations. A public command file must not open it.

**Guard 99 and migration.** Extend MC/_package_commands.py 559–594 to inspect the whole public file. Reject an inline helper with atomic and accept a delegated context manager. Move the provider-present scope intact, preserving provider-absent behavior and command output.

**Resolution.** QST60 moves the provider-present scope intact into the storage command's sibling support module, which owns the transaction, and extends the rule 17 guard to scan the whole public command file: a hidden helper transaction is rejected by resolved import origin (aliases and unresolved calls included, dry-run commands included) while the delegated scope is accepted and private support modules stay outside the scan. Provider-absent reads stay outside any transaction, the exactly-one-provider and switched-off/hook-less provider refusals still fail before any report, and the inventory output is unchanged; the changed storage module carries a sealed-module adoption step that a stale embed does not satisfy. Controls in storage `test_media_inventory.py` and S/tests_module_conventions `test_package.py`. Gap 99 is closed.

<a id="vintage-check-discovery"></a>

### Item 22 — Describe where the vintage check actually runs

`vintage-check-discovery` · rule-violation · resolved · [validation / N](#validation-n) · 2/2 prose guides · tax, ambiguity · high confidence · no companion action

At the audited revision, S/README.md 112,116,128,132 counts 21 hosted bindings including vintage. validation_policy.md 309 correctly lists it as local but 339–342 repeats the 32-job total. The registry and W/verify.yml have 20 hosted plus 11 hand-owned jobs. An adoption author cannot rely on hosted CI to catch a missed local check. That observation is historical; the QST19 transition below supersedes it.

**Authority** · Roadmap QST19, gate_registry.json 348–356

**Compliance** Guide counts and scope claims must follow the registry plus explicit job exceptions. The vintage gate runs hosted and at publication since the QST19 local restoration; its hosted run record follows the operator-gated push.

**Guard 100 and migration.** Derive or omit duplicated counts. Extend S/_sync_ci_gate_docs.py beyond the marked table or link prose to it. Reject a hosted claim for a gate whose registry contexts omit hosted and accept claims that follow the current roster. QST19 changed the text and controls with the hosted transition.

**Resolution.** QST68 removes the duplicated hosted/total counts and the hosted vintage enumeration from both prose guides and links membership to the registry-generated roster. QST19 then restores the hosted and publish contexts locally (hosted order 8 with full history and a five-minute timeout, publish order 6); the parity controls derive membership from the registry, accept hosted vintage claims, and still reject a stated job total or a hosted claim for a still-local-only gate. Gap 100 is closed.

<a id="hosted-harness-repeat"></a>

### Item 23 — Avoid repeating the same three script suites

`hosted-harness-repeat` · drift · resolved · [validation / N](#validation-n) · 2/4 contexts · tax · high confidence · no companion action

Both local modes collect the harnesses once. W/verify.yml 316–342,733,843–849 runs the aggregate and then two standalone targets on the dependent job. Makefile 970–978,1258 maps them to test_integration_worker_pool.py, test_e2e_parallel.py and test_ci_local_parallel.py. Maintainers also map both extra steps in S/test_ci_github.py 64–65 (roadmap 630). No timing estimate is assumed.

**Proposed rule** Run each harness once per full validation context unless a named second configuration tests a distinct obligation. Retain focused commands.

**Guard 101 and migration.** Expand suite membership through job dependencies. Reject repeated collection without purpose and accept a deliberately different lane. Remove the two redundant steps and mapping entries or split out named serial coverage if scheduling differences are needed.

**Resolution.** QST56 removes the two standalone steps from the hosted `test` job and their coverage mappings in `test_ci_github.py`; the three harness suites run once inside `check-gate-suites`, whose job the `test` job already needs in both the hosted and publish contexts, and the focused Make targets stay standalone. Gap 101 is closed.

<a id="gate-suite-reproduction"></a>

### Item 24 — Publish the actual suite invocation

`gate-suite-reproduction` · drift · resolved · [validation / N](#validation-n) · 2/2 exact-command claims · tax, ambiguity · high confidence · no companion action

S/README.md 48,132 and validation_policy.md 331–336 omit the worker and distribution flags used in Makefile 1169–1176,1258. The advertised reproduction runs serially. A contributor investigating a scheduling failure must rediscover the actual worker policy.

**Proposed rule** A guide claiming exact reproduction must point to the owning Make target or retain its execution and scheduling arguments.

**Guard 102 and migration.** Prefer the target link. Generating the expanded recipe also works but adds a projection. Check both guides, rejecting an exact serial expansion and accepting the link or current loadfile recipe.

**Resolution.** QST68 replaces the exact serial expansions in both guides with the owning `make check-gate-suites` target, whose `Makefile` recipe owns the `-n auto --dist loadfile` arguments. The parity controls reject a serial scripts-suite expansion lacking workers/loadfile and accept the target link or the flags-bearing expansion. Gap 102 is closed.

## 6. Proposed rules

These are the unsettled decisions only. Items with an existing authority call for compliance, including reopened findings.

- None open: `railway-link-discovery` was implemented by QST52 (see item 8).

## 7. Enforcement gaps

**2 distinct open gaps (90 and 94).** Each ranked item has one separately numbered contract check with accepting and rejecting cases in §5. Gap 52 closed with QST92 (2026-12-25). Gaps 80 and 89 closed with QST34 (2026-12-19); gaps 81 and 95 closed with QST35; gap 91 closed with QST55; gaps 85 and 86 closed with QST43 (2026-12-20), gap 84 closed with QST44 (2026-12-20); gaps 83, 88, 96 and 97 closed with QST57 (2026-12-20); gap 82 closed with QST39 (2026-12-20); gaps 98 and 101 closed with QST56 (2026-12-20); gaps 100 and 102 closed with QST68 (2026-12-20); gap 77 closed with QST61 (2026-12-20); gaps 92 and 93 closed with QST45 (2026-12-20); gap 99 closed with QST60 (2026-12-24). Numbers reference the index, independent of rank. Existing mechanisms below are observed-in-source, with delivery controls recorded in linked items.

| Gap IDs | Observed check and reach | What remains |
|---|---|---|
| 52, 99 | Rule 3 checks for scalar wrappers in every discovered module (gap 52 closed by QST92). The Rule 17 guard scans the whole public command file and rejects an inline transaction while accepting a delegated scope (gap 99 closed by QST60). | None for these gaps. |
| 82, 87 | KT/commands/test_deployment_commands.py timeout, refusal, acknowledged-then-incomplete lifecycle and no-domain transcript controls, plus the extended summary and core finalize-step controls, now assert effect, exit and final message together for gaps 81 and 95 (closed by QST35). Backups test_dr_management_commands.py and CLI test_dr_commands.py now feed the same partial media result to both entry points and assert effect, exit and final message together (gap 82 closed by QST39). | Gap 87 closed by QST52: apply and deploy share the live provider link read at the project path, and the simulated status-matrix controls assert submitted/skipped/stopped effect together with exit and final message for marker/link disagreements, unknown status, changed target and prior ambiguous submission. |
| 83, 88, 96, 97 | KT/test_docs_command_parity.py now scans tracked module guides — inline and fenced recipes — for plan argument binding, bare migrate spans, root orgs mounts and omitted prerequisite apps, closing gaps 83, 88, 96 and 97 (QST57). MC/_routes_urls.py scans code mounts. | Human review still distinguishes manual host assumptions beyond the guide recipes. |
| 84, 92–93 | Blog card, detail and sitemap consumers now cover blank-slug labels (gap 84 closed by QST44). Forms test_scalar_field_contract.py checks submissions. Listings test_views.py and the Theme browser checks now cover reachable filter choices and head-aligned swaps (gaps 92–93 closed by QST45). Forms field-type, rendered-submission and Chromium controls now cover gaps 85 and 86 (closed by QST43). | Discover field types and public options. Compare rendering consumers and direct loads. Successful service calls cannot prove native browser validity. |
| 90, 94 | The vintage check requires module-scoped evidence. S/contract_step_zones.py 18–44,246–329 is advisory. C/contracts/_adoption_contains.py 86–134 accepts substrings. Staged pre-commit and local stage 6 apply. | Separate embedded-source and project-policy checks. Review whether a named integration actually proves delivery. Keep pre-decision history and versioned supersession. |
| 100, 102 | S/_gate_registry_schema.py validates context membership. S/test_ci_github.py maps jobs to local lanes. S/_sync_ci_gate_docs.py generates the marked table and its guide-prose controls reject hosted claims for non-hosted gates, stated totals, and serial expansions in S/README.md and validation_policy.md (closed by QST68; membership transitioned with QST19). | None for these gaps. No branch setting inferred. |

Dated gap closures remain historical. In particular rule 17 preview is implemented, gap 72 concerns direct public loads and is closed, gaps 81 and 95 are closed by the deployment timeout and summary controls, gap 91 is closed by the required-browser controls, gaps 83, 88, 96 and 97 are closed by the module-guide parity controls, gaps 98 and 101 are closed by the roster-following provisioner and the check-gate-suites dependency, gaps 100 and 102 are closed by the registry-derived guide-prose controls and the owning-target links, gap 99 is closed by the whole-file transaction-ownership controls, and gaps 60–61 have accepting and rejecting fixtures in S/tests_module_conventions/test_preview_and_path_segments.py. They are not pending as parts of the old narrative suggested.

## 8. Consistent by design

- Rule 37 and roadmap 130,139,507,539 explicitly retain scoped dependencies for an owner-operated site. The three DR state paths remain listed until SA478 with N5 or the Backups connection change. Require a versioned handoff, mixed-version refusal, adoption and rollback proof at that point. The broader watch also fires at an outside author, MIG or a second relevant provider. The prior summary counted zero unlisted sites as active work. The recorded watch now supports accepted status. This does not claim the migration happened.
- The Auth and Orgs installation cycle is supported. Import direction and registration requirements still apply. The 12-module acceptance at core-cli-module-knowledge is unchanged until module 13 or another named apply step. Both shell consumers now follow that validated roster with no second count.
- Analytics module.yml 34–42 has a blank host default and requires configuration while enabled. Tests/settings.py 69–72 and test_adapter.py 29–74 exercise the configured profile. D11 preserves the Notifications map even though sending is disabled.
- A write-free report is an approved preview (roadmap 138). A report describing a blocked restore can exit zero. An executed partial copy is different. Forms delivery remains best effort. Two HTML lists keep the recorded ordering exception until a seed or import produces equal timestamps (roadmap 137).
- Auth noindex is settled by D7. Rule 39 covers direct kit consumers. Admin, email and theme-owned views have different roles. Rendered lint and keyboard/browser checks protect different interactions. Legacy SPA clients are outside fresh generation.
- The vintage gate runs in the local, hosted and publish contexts since the QST19 local restoration; its hosted run record follows the operator-gated push. A supplied manifest skips fresh release tests. The production-only exception keeps exact-file verification and operator approval.

### Known limits under the declared profile

- Concurrent project lifecycle mutations are excluded by the one-command clause in decisions.md 600–620.
- Stale writers, surviving children and reordered replicas fall under the stale-writer exclusion.
- Interrupted recovery followed by another interruption and an older restore falls under the chained-failure exclusion.

## 9. Hand-offs

### To the technical audit

| Linked item with source anchors | Technical comparison or lead |
|---|---|
| [`manual-testpypi-candidate`](#manual-testpypi-candidate) | manual-testpypi-skipped-bytes |
| [`command-failure-exit-contract`](#command-failure-exit-contract) | Partial media command result |
| [`orgs-manual-route-mount`](#orgs-manual-route-mount) | Manual home collision |
| [`blog-taxonomy-linkability`](#blog-taxonomy-linkability) | blog-taxonomy-blank-links |
| [`forms-answerable-definitions`](#forms-answerable-definitions) | forms-required-field-no-answer |
| [`forms-number-step`](#forms-number-step) | forms-fractional-step |
| [`railway-link-discovery`](#railway-link-discovery) | apply-railway-marker-only |
| [`module-plan-add-examples`](#module-plan-add-examples) | README planner arguments |
| [`manual-release-test-environment`](#manual-release-test-environment) | manual-release-member-test-env |
| [`listings-filter-stale-head`](#listings-filter-stale-head) | listings-filter-stale-head |
| [`listings-filter-domain`](#listings-filter-domain) | listings-sold-filter |
| [`module-migration-guidance`](#module-migration-guidance) | Generated migration troubleshooting |

These are source traces. Existing companion names reference technical v10 on 46c4ce7e. No live provider, browser, shell environment or downstream host was observed. Standalone leads include DR readiness aggregation (K/_dr_report.py 40–60) and delivery before provider correlation (Notifications services.py 185–237,289–352). The expected treatment of a nested unavailable preview and real callback timing remain unverified.

### To the architectural audit

[`adoption-embedded-source-checks`](#adoption-embedded-source-checks) and [`adoption-project-policy-checks`](#adoption-project-policy-checks) refine architectural v13’s upgrade-path-manual-ledger. The proof owner spans the package, embedded tree, vintage gate and project-owned files. Preserve the delivery invariant before replacing any predicate. The module-name watch remains a recorded exception. Standalone leads are externally owned recovery copies and the ownership of a future second delivery provider. No supported failing Vite proxy route was established.

<a id="remaining"></a>

## 10. Catalogue additions and residual work

No new aspect. Four passes covered inventory and delta, sibling and failure comparisons, cold checks, then a final counterexample and reconciliation pass. The bounded review stopped with six complete, forty partial, one blocked and three inert units. No zero-finding inference extends to unread behavior. Complete the following units first, then re-evaluate historical acceptance evidence.

| Continuation unit | State | Evidence needed |
|---|---|---|
| [modules / B](#modules-b) | partial | Derived options and override/boot combinations. |
| [modules / C](#modules-c) | partial | Dynamic imports, late host extensions and independent providers. |
| [modules / D](#modules-d) | partial | Argument and failure compatibility for the remaining exported operations and external callers. |
| [modules / G](#modules-g) | partial | Historical migrations, deletion and relationship invariants beyond user links. |
| [modules / M](#modules-m) | partial | Per-rule controls, actual database roles and mandatory branch settings. |
| [modules / O](#modules-o) | partial | Remaining prose, references and independent host prerequisites. |
| [modules / R](#modules-r) | partial | Older package combinations, removal and retained data in actual sites. |
| [modules / S](#modules-s) | partial | External retries, interrupted callbacks, queued delivery and cancellation after commit. |
| [modules / T](#modules-t) | partial | Remaining resources, deadlines, shutdown and process recovery. |
| [modules / V](#modules-v) | partial | Copies in exports, restores, clients and external providers. |
| [cli / D](#cli-d) | partial | Full report schemas, compatibility, backend combinations and streaming. |
| [cli / E](#cli-e) | partial | Installed provider and operator-role matrix. |
| [cli / J](#cli-j) | partial | Signals and untraced operational exits. |
| [cli / K](#cli-k) | partial | Remaining streams, provider logging and dashboard consumers. |
| [cli / O](#cli-o) | partial | Unscanned generated and third-party examples. See modules O for add recipes. |
| [cli / R](#cli-r) | partial | Old ledgers, all historical upgrades and full replay. |
| [cli / T](#cli-t) | partial | Long-running child cleanup, deadline and cancellation matrix. |
| [django-commands / J](#django-commands-j) | partial | Preview side effects and exceptional outcomes beyond the inspected paths. |
| [http / E](#http-e) | partial | Per-action effective permissions across host overrides. |
| [http / F](#http-f) | partial | Other write paths, rollback and lost acknowledgements. |
| [http / H](#http-h) | partial | Remaining size, negotiation and error variants. |
| [http / I](#http-i) | partial | SDK/proxy defaults, total budgets and external behavior. |
| [http / K](#http-k) | partial | Other event names, field meanings, production queries and alerting. |
| [http / S](#http-s) | partial | Real redelivery, late correlation and cross-event ordering. |
| [http / T](#http-t) | partial | Actual SDK timeouts, worker drain and overload. |
| [http / V](#http-v) | partial | Third-party deletion, exported data and recovery copies. |
| [ui / A](#ui-a) | partial | All third-party includes and custom overrides. |
| [ui / M](#ui-m) | partial | All data-backed routes, keyboard, focus and browser execution. |
| [ui / O](#ui-o) | partial | Other UI instructions and old project copies. |
| [ui / P](#ui-p) | partial | Complete assistive navigation, custom clients, stale responses and host templates. |
| [ui / Q](#ui-q) | partial | Formatting matrix, locale overrides and future multilingual scope. |
| [ui / R](#ui-r) | partial | Actual downstream versions, optional apps and copied template changes. |
| [generated / L](#generated-l) | partial | All emitted combinations and historical outputs. |
| [generated / O](#generated-o) | partial | Remaining guide claims, links and copied instructions. |
| [generated / R](#generated-r) | partial | Older consumers, locks and installed artifacts. |
| [generated / U](#generated-u) | blocked | No current wheel, installed candidate or output comparison supplied. |
| [deployment / B](#deployment-b) | partial | External environment precedence, overrides and rollback. |
| [validation / M](#validation-m) | partial | Hosted results, OS/tool matrix and full behavioral controls. |
| [validation / N](#validation-n) | partial | Branch requirements, selected runs and exemptions outside the observed projection. |
| [release / U](#release-u) | partial | Remote approvals, produced distributions, index verification and promotion records. |
| [adoption / R](#adoption-r) | partial | Per-target semantic sufficiency and downstream state replay. |

**Pending leads outside the count.** The Vite proxy and Django-first inventories can legitimately differ. A supplied path requiring both would decide that comparison. External SDK timeout settings, account deletion across restores, production branch protections and a current candidate with installed output comparison remain unavailable. The companion logging-policy lead remains unassessed beyond the public operational comparisons. No security conclusion is drawn. No unjudged candidate was promoted.

## 11. Questions that would change a rule

1. For the six CLI confirmation workflows, is the current split of four noninteractive-capable and two interactive-only commands still intended? A caller must know which operations can run unattended.
2. Settled: the add syntax in decisions.md 73 requires selection by name — `quickscale plan --add <module>` inside an existing project, with bare `--add` as the picker. The module examples now bind the named positional or name the picker choice (QST57). This affected the migration for [`module-plan-add-examples`](#module-plan-add-examples).
3. For the three kit selects, should both accepted naming methods remain available? Two use a visible label and one uses an explicit accessible name. Authors must learn which surrounding controls supply the name.

<a id="log"></a>

## 12. Reconciliation log

The current index has 128 resolved items (80 confirmed, 48 unknown) after QST92. The closure totals below are historical.

The incoming summary reported 76 IDs. Its actual index contains 114. All 114 are reconciled below. Three return to open under the regression rule, including two earlier overbroad closures where recurrence does not establish a newly introduced code change. The old 49 unknowns fall to 48 after recovery of the original transaction rule. The current index has 135 IDs including 21 new ones. Of 106 resolved lifecycles at the December 18 baseline, 58 retain confirmed source and prior acceptance and 48 have unknown verification; the QST34 closures on 2026-12-19 brought the index to 108 resolved, 60 confirmed and 48 unknown, the QST35 and QST55 closures brought the index to 111 resolved, 63 confirmed and 48 unknown, the QST43 closures brought the index to 113 resolved, 65 confirmed and 48 unknown, the QST44 closure brought it to 114 resolved, 66 confirmed and 48 unknown, and the QST57 closures bring the index to 118 resolved, 70 confirmed and 48 unknown, the QST56 closures bring it to 120 resolved, 72 confirmed and 48 unknown, the QST68 closures bring it to 122 resolved, 74 confirmed and 48 unknown, and the QST39 closure brings the current index to 123 resolved, 75 confirmed and 48 unknown, and the QST45 closures bring the index to 125 resolved, 77 confirmed and 48 unknown, and the QST60 closure brings the index to 126 resolved, 78 confirmed and 48 unknown. Two accepted and three superseded dispositions are separate. No closure relies on an unrun proposed test.

For retained closures the dated prior line or indexed evidence is the original acceptance record. This pass rechecks source only. The previous report at `7e89c9ce:docs/others/coherence-audit.md` preserves the full supporting narrative and historical indices. Older undated or unbound proof stays unknown. The archived log below preserves earlier dispositions.

| Date and prior ID | Disposition | Source recheck or limitation |
|---|---|---|
| 2026-12-18 · `cli-update-journal-check-at-operation` | resolved | K/_operation_admission.py 173–264 and KT/commands/test_deploy_admission.py 90–192. |
| 2026-12-18 · `cli-dr-execute-failure-exit` | resolved | K/dr_commands.py 548–560, KT/commands/test_dr_commands.py 1370–1566. Django is separate. |
| 2026-12-18 · `forms-option-checkbox-single-value` | resolved | Forms form_page.html 31–43, test_scalar_field_contract.py 95–137,513–568. |
| 2026-12-18 · `cli-local-schema-migration-role` | resolved | K/_runtime.py 86–101, KT/test_native_schema_authority.py 38–105. |
| 2026-12-18 · `orgs-promotion-atomicity` | resolved | Orgs _promotion.py 145–180, test_management_commands.py 223–297. |
| 2026-12-18 · `production-readiness-predeploy-cache` | resolved | D8, CT/test_generator/test_generated_production_contract.py 252–334. |
| 2026-12-18 · `billing-dashboard-subscription-actions` | resolved | Billing tests/test_dashboard_actions.py 113–274,479–542 and views.py 510–612. |
| 2026-12-18 · `starter-auth-links-by-route` | resolved | Theme/templates/profile.html.j2 15–84, CT/test_react_theme_integration.py 1507–1533. |
| 2026-12-18 · `api-nested-note-object-validation` | resolved | CRM views.py 81–91,379–399,457–477 and tests/test_views.py 1080–1158. |
| 2026-12-18 · `billing-webhook-retry-error-class` | resolved | Billing test_webhook_failure_classification.py 171–452. Prior retry scenario corrected in HTTP S. |
| 2026-12-18 · `coverage-policy-context-parity` | resolved | S/test_coverage_contexts.py 20–87 and W/verify.yml 872. |
| 2026-12-18 · `rendered-frontend-lint-publish-parity` | resolved | W/verify.yml 69,817, S/gates.mk 64–66, S/test_frontend_lint_publish_parity.py 25–68. |
| 2026-12-18 · `scoped-module-test-profile` | resolved | Makefile 560–599,690–707, S/test_focused_test_targets.py 407–490. |
| 2026-12-18 · `cli-apply-docker-migration-phase` | resolved | K/_steps_docker.py 646–727, KT/test_apply_recovery_intent.py 1594–1684. |
| 2026-12-18 · `dynamic-island-output-ownership` | resolved | C/generator/emission_mapping.py 278–405, CT/test_generator/test_dynamic_emission_outputs.py 37–63. |
| 2026-12-18 · `public-page-seo-head` | resolved | D7, UI P seven direct families, Forms test_page_metadata.py 14–65. Old metadata question settled. |
| 2026-12-18 · `forms-configurable-fields-accessible-feedback` | resolved | Forms views.py 441–511, tests/test_field_feedback.py 177–376. |
| 2026-12-18 · `blog-taxonomy-navigation-head` | resolved | Blog _pagination.html, _post_card.html and tests/test_seo.py 156,206. Listings remains separate. |
| 2026-12-18 · `analytics-request-policy-conformance` | resolved | Forms tests/test_analytics_request_policy.py 112–268. |
| 2026-12-18 · `extension-example-registration-idempotence` | resolved | Host-example O, CT/test_runtime_extensions.py 449–478. |
| 2026-12-18 · `auth-single-allauth-mount` | resolved | Auth module.yml 100–110 and tests/test_routes.py 73–149. |
| 2026-12-18 · `release-testpypi-promotion` | resolved | Hosted order in W/publish.yml 96–144 and CT/test_publish_trigger.py 70–104. Manual byte identity separate. |
| 2026-12-18 · `workspace-static-roster-scope` | resolved | S/workspace_packages.py 267–376, S/test_workspace_packages.py 619–624,725–733. |
| 2026-12-18 · `core-module-name-references` | accepted | Roadmap 139,507,539, recorded owner-scale watch. See §8 for reason and triggers. |
| 2026-12-18 · `module-enabled-switch` | resolved | D11, Notifications adapter.py 61–98,152–195 and CT/test_module_off_switch_parity.py 83–100. |
| 2026-12-18 · `cli-compose-target-identity` | resolved | CLI/utils/_compose_identity.py 425 and KT/utils/test_stale_compose_volumes.py 972. |
| 2026-12-18 · `module-json-action-input-policy` | resolved | D12, Orgs _api_views.py 140–220 and tests/test_views.py 2757–3104. |
| 2026-12-18 · `cli-development-child-exit-contract` | resolved | D13, K/development_commands.py 558–570,654–666. |
| 2026-12-18 · `cli-container-failure-diagnostics` | resolved | KT/commands/test_development_commands_extended.py 3307–3450. |
| 2026-12-18 · `cli-remove-keep-data-option-contract` | resolved | K/remove_command.py 586–619 and KT/commands/test_remove_command_extended.py 487–520. |
| 2026-12-18 · `starter-rendering-guides-current` | resolved | UI O five starter references. |
| 2026-12-18 · `forms-required-control-semantics` | resolved | Forms form_page.html 29–81 and tests/test_scalar_field_contract.py 386–416, valid field markup only. |
| 2026-12-18 · `module-snapshot-scalar-coercion` | resolved | Modules B, MC/_settings_snapshots.py 175–200 and S/tests_module_conventions/test_settings.py 918–1020. |
| 2026-12-18 · `coordinated-release-build-roster` | resolved | Release U six routes and S/test_workspace_packages.py 743–780. |
| 2026-12-18 · `release-wheel-dependency-rewrite-parity` | resolved | S/_prepare_publish_toml.py 204–258 and S/test_workspace_packages.py 814–829. |
| 2026-12-18 · `generated-lockstep-floor-release-patch` | resolved | Generated R full floor and bounded next minor. |
| 2026-12-18 · `root-poetry-venv-scope` | resolved | S/check_workspace_environments.py 87–153, S/test_check_workspace_environments.py 47–124,212. Roster only. |
| 2026-12-18 · `orgs-view-as-kit-controls` | resolved | Orgs _debug_banner.html 4–11 and tests/test_debug.py 190,222–227. |
| 2026-12-18 · `forms-admin-anonymous-status-documentation` | resolved | Forms README 259–270, tests/test_views.py 1107,1994. |
| 2026-12-18 · `generated-package-tests-namespace` | resolved | Generated A, CT/test_file_utils.py 119–187. |
| 2026-12-18 · `user-manual-plan-section` | resolved | Original manual examples at user_manual.md 161,395,548–566,604–608,882–899. Add arguments outside that scope. |
| 2026-12-18 · `paged-collection-stable-order` | resolved | HTTP H, CT/test_collection_ordering_contract.py 404–548. |
| 2026-12-18 · `post-redirect-get` | resolved | MC/_routes_post_redirect.py rule 53 and S/tests_module_conventions/test_post_redirect_get.py. |
| 2026-12-18 · `module-page-main-landmark` | resolved | Theme/templates/base.html.j2 59–63, no second main across 83 templates. |
| 2026-12-18 · `kit-select-accessible-name` | resolved | Forms form_page 49–50, Listings listing_list 42–43, Orgs members 94. |
| 2026-12-18 · `contract-step-class-runtime-only` | resolved | S/_vintage_adoption.py 102–119 and _vintage_classes.py 540–586. Scope is runtime class, not target quality. |
| 2026-12-18 · `post-commit-send-failure-status` | resolved | HTTP F, CT/test_post_commit_sender_contract.py 184–267. |
| 2026-12-18 · `generator-shadowed-admin-templates` | resolved | CT/generator/test_themes.py 408–467 and the common admin pair. |
| 2026-12-18 · `settings-reader-coercion-defaults` | regressed | [`settings-reader-coercion-defaults`](#settings-reader-coercion-defaults) · ordinary casts missed by earlier comparison |
| 2026-12-25 · `settings-reader-coercion-defaults` | resolved (QST92) | The original 22 wrappers are accounted for in Item 18. The live guard checks every discovered module; a new-module fixture accepts a direct read and rejects all four scalar wrappers. Gap 52 is closed. |
| 2026-12-18 · `dr-backup-connection-guard-pairing` | resolved | C/dr_engine/_connection.py 358–390 covers six consumers, CT/test_dr_engine_connection_guards.py 65–120. |
| 2026-12-18 · `module-runtime-step-help-text` | superseded | 5253f791d precedes activation 0fe8823a2 by ancestry. S/_vintage_adoption.py 102–119 excludes it. |
| 2026-12-18 · `view-as-banner-coverage` | resolved | U/templatetags/_shell.py 173–194, Orgs tests/test_debug.py 1108. |
| 2026-12-18 · `orgs-ui-kit-dependency` | resolved | Orgs module.yml 68, UI R, MC/_dependencies_manifests.py 112. |
| 2026-12-18 · `manifest-declared-surface` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-17. |
| 2026-12-19 · `manual-testpypi-candidate` | resolved (QST34) | Manual `test`/`full` staging reconciles the pinned candidate against TestPyPI before success or the production prompt; fake-index controls reject absent/changed bytes and accept identical retries. |
| 2026-12-19 · `manual-release-test-environment` | resolved (QST34) | Fresh manual builds capture the root Poetry interpreter before entering members; the recording-interpreter control traces Core, UI and CLI and refuses ambient resolution. |
| 2026-12-20 · `forms-answerable-definitions` | resolved (QST43) | The inline edits options; model validation refuses an active required select/radio (and option-declaring checkbox) with no non-blank option value and the stock editor refuses an active required hidden field, while drafts, optional fields, boolean `false` and host-supplied hidden values stay valid. Controls in `TestFormFieldInlineAnswerability`, `TestAnswerableDefinitions` and `TestStockPageAnswerableTypes`. Gap 85 is closed. |
| 2026-12-20 · `forms-number-step` | resolved (QST43) | Forms number rows render `step="any"` only (Listings currency steps unchanged); Chromium submits `-3.5` and `2` from blank with no step mismatch and out-of-range fractions fail at the service. Controls in `TestNumberStepRendering` and `TestBrowserNumberSubmission`. Gap 86 is closed. |
| 2026-12-20 · `blog-taxonomy-linkability` | resolved (QST44) | Blank-slug categories and tags render as unlinked text on cards and detail and leave the sitemap (blank-slug posts leave it too), while valid links stay intact. Controls in `TestPostDetailView`, `TestBlogFullNavigation` and `TestBlogSitemap`. Gap 84 is closed. |
| 2026-12-20 · `listings-filter-stale-head` | resolved (QST45) | Enhanced responses carry head state and filter values; the kit script applies them only after a successful swap or history restore, so the head matches a direct load through filter, clear, back and forward while denied or failed requests leave URL, results, head and form untouched. Controls in listings `test_views.py`, kit `test_htmx.py` and the generated public-pages browser spec. Gap 92 is closed. |
| 2026-12-20 · `listings-filter-domain` | resolved (QST45) | Public status choices offer only All and Published within the published-only base queryset, and an old `?status=sold` URL answers empty. Controls in listings `test_views.py` and the public-pages browser spec. Gap 93 is closed. |
| 2026-12-20 · `command-failure-exit-contract` | resolved (QST39) | A non-dry-run partial media sync fails on both entry points after one parseable report with no success claim, naming the missing paths and where to inspect copied files; complete copies and read-only previews succeed. Controls in backups `test_dr_management_commands.py` and CLI `test_dr_commands.py`. Gap 82 is closed. |
| 2026-12-20 · `orgs-manual-route-mount` | resolved (QST57) | The Auth manual example mounts orgs at `orgs/` in both modes with a copied-host prefix remedy; the parity guard rejects a root orgs mount in tracked module guides. Gap 83 is closed. |
| 2026-12-20 · `module-plan-add-examples` | resolved (QST57) | Auth, Blog and Listings recipes bind `plan --add <module>` inside an existing project, each guide documents the bare picker and the fresh wizard slug, decisions.md 73 states the dual form, and the parity guard covers tracked module recipes and inline examples. Gap 88 is closed. |
| 2026-12-20 · `module-migration-guidance` | resolved (QST57) | Auth and Blog troubleshooting use the scoped schema-role launcher form (cross-linked from Blog troubleshooting) and the five guides' manual migration recipes use the launcher form; the parity guard rejects a bare `manage.py migrate` span in module guides. Gap 96 is closed. |
| 2026-12-20 · `manual-orgs-prerequisites` | resolved (QST57) | CRM and Forms manual recipes name `quickscale_modules_orgs` (Forms also analytics and notifications) from each manifest's `required_modules`; the parity guard rejects a manual app list omitting a required app. Gap 97 is closed. |
| 2026-12-20 · `vintage-check-discovery` | resolved (QST68) | Both prose guides omit the duplicated hosted/total counts and the hosted vintage enumeration and link membership to the registry-generated roster, with the vintage gate local-only until QST19; the parity controls reject a hosted vintage claim while accepting the local-only row. Gap 100 is closed. |
| 2026-12-22 · `vintage-check-discovery` | transition delivered locally (QST19) | The vintage gate declares hosted and publish contexts with the hosted job gating `test`; the parity controls accept hosted vintage claims and still reject hosted claims for still-local-only gates. The hosted run record follows the operator-gated push. Gap 100 stays closed. |
| 2026-12-24 · `command-off-refusal-and-atomic` | resolved (QST60) | The storage inventory provider-present scope lives in its sibling support module, which owns the transaction, and the rule 17 guard scans the whole public command file, rejecting a hidden helper transaction while accepting the delegated scope; provider-absent reads, provider refusals and inventory output are unchanged. Controls in storage `test_media_inventory.py` and S/tests_module_conventions `test_package.py`. Gap 99 is closed. |
| 2026-12-20 · `gate-suite-reproduction` | resolved (QST68) | Both guides name `make check-gate-suites` as the owning invocation instead of expanding its recipe serially, and the target's Makefile recipe owns the `-n auto --dist loadfile` arguments; the parity controls reject a serial expansion lacking workers/loadfile. Gap 102 is closed. |
| 2026-12-20 · `http-api-shape` | resolved (QST61) | Rule 9 discovers router GET actions: an ordered unpaged bare-list or one-list-key envelope fails even when the host view declares a paginator, while the paginated CRM nested notes actions and the multi-key Orgs members document pass unchanged. Shape controls in `test_router_get_action_collection_controls`; ordering evidence in `test_nested_action_paginated_ordering_is_accepted`. Gap 77 is closed. |
| 2026-12-18 · `spa-retirement-residue` | resolved | frontend.md 26–28 and the 0.90.0 retirement declarations. Older host copies excluded. |
| 2026-12-18 · `notifications-template-extension-answer` | resolved | Notifications README 142–153 and MC rule 52. |
| 2026-12-18 · `deploy-cancellation-exit-code` | resolved | K/interaction.py 45–103, KT/test_cli_terminal_cancellation.py 404–592. |
| 2026-12-18 · `command-failure-exit-contract` | regressed | [`command-failure-exit-contract`](#command-failure-exit-contract) · partial result missed by all-command claim |
| 2026-12-18 · `publish-context-conformance` | resolved | S/_gate_registry_schema.py 436–454 and S/test_gate_parity.py 1302–1331. |
| 2026-12-18 · `http-api-shape` | resolved | HTTP H, all fourteen effective collection shapes. Gap 77 concerns discovery. |
| 2026-12-18 · `saas-workspace-selection-policy` | resolved | Orgs org_list.html 17–25, _view_org_management.py 327–380,400–432. |
| 2026-12-18 · `saas-organization-creation-cardinality` | resolved | Orgs views.py 222–241,340–372 through forms.py 48–59 and services.py 238–281, both lock the user before checking membership. |
| 2026-12-18 · `module-manifest-absence-guidance` | resolved | C/manifest/loader.py 614–661, module-extension.md 870–883. |
| 2026-12-18 · `core-cli-module-knowledge` | accepted | Recorded 2026-10-13 acceptance. Still 12 and no added module-named apply step. Trigger in §8. |
| 2026-12-18 · `theme-retired-error-shapes` | superseded | SA390 retired the client error parser, frontend.md 26–28. |
| 2026-12-18 · `theme-request-paths` | superseded | SA390 retired the client page tree. T/project_name/urls.py.j2 80–86. |
| 2026-12-18 · `planning-naming-doc-unindexed` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-04. |
| 2026-12-18 · `generated-module-branches` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `notifications-anymail-wiring-split` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `billing-feature-gate` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `billing-admin-org-filter` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `forms-tenant-isolation-evidence` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `tenant-suite-default-role` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `crm-null-org-legacy` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `public-read-marker-mixins` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `listings-publish-org-fallback` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `stale-isolation-narratives` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `orgs-invitation-notification-failure` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `readonly-admin-computed-fields` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `webhook-unmatched-event-policy` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `cli-module-name-branches` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `startup-presence-guard-copies` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `throttle-rate-merge-copies` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `readme-flag-coverage` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-02. |
| 2026-12-18 · `api-renderer-parser-pinning` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `superuser-escape-spelling` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `adapter-restates-manifest-validation` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `command-off-refusal-and-atomic` | regressed | [`command-off-refusal-and-atomic`](#command-off-refusal-and-atomic) · inventory helper inside public command |
| 2026-12-18 · `test-ticket-ids-in-identifiers` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `test-harness-parity` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-10-16. |
| 2026-12-18 · `pyproject-residue` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `manifest-option-residue` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-12-18 · `structured-log-fields` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified 2026-10-16. |
| 2026-12-18 · `markdownx-shared-mount` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `tenant-authorization` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `option-schema-and-validation` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `unauthenticated-status-code` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `module-error-http-mapping` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `startup-checks-and-errors` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `upward-name-references` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `throttle-attachment` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `optional-sender-guard` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `module-dependency-direction` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `capability-collection` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `command-flag-conventions` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `dependency-spec-sources` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `secret-env-var-names` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `session-and-host-names` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `model-basics` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `template-folder-depth` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `test-file-names` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `ticket-ids-in-shipped-source` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `constraint-purpose-tokens` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |
| 2026-12-18 · `contract-vintage-identity` | unverified · resolved retained | Original acceptance or named review unavailable. Last verified unknown. |

<details>
<summary>Prior reconciliation through the pre-run 2026-12-18 decisions</summary>

Historical entries only. Dates, test claims, counts and anchors below retain their original scope. The current table controls.

| Date and prior ID | Disposition | Current evidence or limit |
| --- | --- | --- |
| 2026-12-19 · `railway-submission-outcome` | resolved in original scope | QST35 makes a lost Railway submission acknowledgement an unknown outcome on both submitters: the standalone deploy fails before variable readback or any success summary and the apply step returns the same diagnostic while keeping its recorded submission marker, neither retries automatically, and an acknowledged detached submission still completes; the Railway deployment guide states the dashboard-history reconciliation rule. Controls in `quickscale_cli/tests/commands/test_deployment_commands.py` and `test_deployment_commands_extended.py` and `quickscale_core/tests/test_apply_finalize_steps.py`. Gap 81 is closed. |
| 2026-12-19 · `railway-domain-summary` | resolved in original scope | QST35 conditions the public-domain summary bullet on the confirmed domain URL, reports an unavailable domain with the manual `railway domain` follow-up instead of a generated claim, and keeps the database-link bullet on its own result across all four domain/database combinations. The four combination controls live in `TestRemainingHelpers` in `quickscale_cli/tests/commands/test_deployment_commands_extended.py`. Gap 95 is closed. |
| 2026-12-19 · `release-browser-required` | resolved in original scope | QST55 sets the required-browser flag on the shared `verify.yml` E2E step both hosted callers delegate to, matching the local release wrapper, and removes the literal-tilde browsers-path override so both installs share Playwright's resolved default location. Simulated launch failure after a successful install fails before any lane, a working launch passes, and an optional local run still warns and continues; pin controls in `scripts/test_ci_github.py` trace both callers and the local wrapper. Gap 91 is closed. |
| 2026-12-18 · `public-page-seo-head` | resolved in original scope | SA576 classifies the public form page public and supplies its canonical `build_seo` object from the active form's title and description with an absolute request-path canonical (query string ignored): the pageload renders title, description and canonical with no robots noindex, suppressing `build_seo` raises the public-page template error, and missing, inactive and slugless forms return 404 with no canonical; pageload, query-string, missing-metadata and unavailable-state controls live in `quickscale_modules/forms/tests/test_page_metadata.py`, with the forms test shell mirroring the generated shell head. Every inspected public family has now adopted its classification; gap 72 is closed. |
| 2026-12-18 · `core-module-name-references` | decided; remainder moved to a watch | User decision (`decisions.md § Operating Scale`): the four remaining rule 37 retirements (storage media handle, orgs tombstone lookup, backups DR-policy connection, kit shell fragments) were cut from the schedule; the roadmap's module-names watch carries them with promotion triggers. No re-run; the listed exceptions stay valid. |
| 2026-12-18 · `blog-taxonomy-navigation-head` | resolved in original scope | SA554 makes blog taxonomy and pagination navigation ordinary full-page loads: card tag links and pagination links are plain anchors with no htmx swap or pushed URL, and the list, category and tag views no longer serve a results fragment, so JS-on, JS-off, history-restore and direct loads of a URL all render that URL's own complete head (title, canonical, description, robots, Open Graph). `TestBlogFullNavigation` in `quickscale_modules/blog/tests/test_views.py`, `TestEveryLoadPathReturnsTheFullPage` in `test_js_off.py` and `TestBlogRenderedHead` in `test_seo.py` pin the plain anchors, the full page on htmx-header and history-restore requests, and the rendered head. Hosted execution was not observed. |
| 2026-12-16 · `module-snapshot-scalar-coercion` | resolved in original scope | SA557 removes scalar constructors over manifest-declared settings from the analytics, backups, billing and notifications snapshot factories so each reads its manifest-validated settings directly; notifications keeps `str()` only for Django's unvalidated `EMAIL_BACKEND`, notifications and social keep `tuple()` immutable copies of validated list settings, backups keeps its free-function builder and the core-owned `BackupPolicySnapshot` port, and projected-secret accessors outside snapshot factories are unchanged. The rule 42 scanner now rejects `bool`/`float`/`int`/`str` wrapping of declared settings in snapshot factory arguments in `_settings.py` (including function builders and nested wraps) while accepting direct reads and sequence copies; `test_settings_snapshot_wrapped_read_controls` pins those controls, and each module suite pins direct typed reads, missing-setting `AttributeError` and wrong-typed values preserved without coercion, with startup validation unchanged. Gap 68 closes. Hosted execution and downstream sites were not observed. |
| 2026-12-16 · `module-enabled-switch` | resolved in original scope | SA569 decouples the notifications `ANYMAIL` emission from backend selection: a fully configured provider profile (sending domain plus manifest-validated sender and env-var options) emits the same map while off, `EMAIL_BACKEND` stays console while off, and an unconfigured profile gains no `ANYMAIL`. `test_configured_live_profile_off_surface_is_characterized` requires the exact on map in the off dict, `test_configured_notifications_profile_retains_anymail_while_off` expects no parity violations, the dropping-adapter control remains the rejecting case, and the configured-Resend service controls still prove off refuses without calling the mailer while `check_vendor_secrets` stays silent off. Gap 67 closes. Hosted execution and downstream sites were not observed. |
| 2026-12-15 · `billing-webhook-retry-error-class` | resolved in original scope | SA538 runs verified Stripe event dispatch through the Stripe client adapter's `_translate_stripe_errors` boundary inside the receipt's processing try, so a transient provider read failure becomes the module's base `BillingError` (`500` `billing_error`), the `WebhookEvent` receipt stays unprocessed with the stored processing error, and a later delivery of the same event id resumes processing and returns the non-duplicate acknowledgement while a following delivery is a duplicate. Malformed required-field payloads keep `BillingWebhookError` (`400` `webhook_payload_invalid`), signature handling is unchanged, and the webhook view renders the shared error shape; controls in `quickscale_modules/billing/tests/test_webhook_failure_classification.py` cover subscription and invoice provider failures, unavailable retrieval, malformed payload input, valid retry and deduplication, and the view's 500, 400 and signature responses. `quickscale_core/src/quickscale_core/data/project_contract.yml` declares the `billing-webhook-provider-failure-classification` manual adoption step and the CHANGELOG records the change. Total open **6** (S1 0 · S2 1 · S3 3 · S4 2); the watchlist stays **44**; accepted **1**. Hosted execution was not observed. |
| 2026-12-16 · `public-page-seo-head` | progress, still open | SA567 classifies both Social public pages from their payloads' enabled flags: enabled surfaces (including empty) are public with a canonical `build_seo` object, paused or errored surfaces are explicitly noindex with no `seo` object, and the inactive fallback pages render explicit noindex with no `seo` object; missing-metadata and both-mode rendered controls live in the social suite. The finding stays open for the forms page family, owned by SA576; gap 72 remains open for it. |
| 2026-12-15 · `public-page-seo-head` | progress, still open | SA536 classifies the anonymous Auth utility pages noindex while keeping their titles: the sign-in, sign-up and account-recovery routes resolved from the effective Auth resolver render their page titles with an explicit `robots` noindex tag and a `noindex` page classification through a template metadata adapter. The auth suite also checks the public landing metadata and the account navigation links. The finding stays open for the forms and social page families, owned by SA576 and SA567; gap 72 remains open for them. |
| 2026-12-15 · `billing-dashboard-subscription-actions` | resolved in original scope | SA537 wires the dashboard portal control to the owner-only `billing/dashboard/portal/` POST action, which calls the existing organization-scoped billing portal session service, stores the validated hosted URL in the session bound to the active organization, and redirects to the same-origin `billing/dashboard/portal/continue/` page whose explicit link opens the hosted portal under the generated CSP `form-action 'self'` policy; it wires the cancel control through the `billing/dashboard/cancel/` confirmation page whose CSRF-protected POST requires `confirm=cancel-subscription` when a cancellable current subscription exists before calling the existing cancellation service and redirecting to the dashboard, while missing or wrong confirmation answers `400` without a service call and a missing or non-cancellable subscription redirects to the dashboard. Both actions reuse the dashboard's login and owner-role guard with POST and CSRF enforcement and the shared `quickscale_billing_portal` throttle scope with `429` retry feedback, the existing JSON endpoints keep their contracts, and `quickscale_modules/billing/tests/test_dashboard_actions.py` covers the subscribed owner's same-origin portal continuation and confirmed cancellation, unusable provider URLs, confirmation refusal, denied roles, CSRF refusal, rendered-form CSRF submission, shared throttle budget, anonymous redirects, the unsubscribed view and service-error handling. Hosted execution was not observed. |
| 2026-12-15 · `auth-single-allauth-mount` | resolved in original scope | SA568 removes the nested allauth include from `quickscale_modules/auth/src/quickscale_modules_auth/urls.py`; the manifest mounts direct allauth first and the module URLconf second under `accounts/`, so direct allauth owns its account routes and the `quickscale_auth` namespace owns only `profile/`, `profile/edit/` and `account/delete/`. `quickscale_modules/auth/tests/test_routes.py` exercises the effective nested paths with Auth enabled and disabled and the global and namespaced reverse names. `scripts/module_conventions/_routes_urls.py` expands nested module URLconfs, discovers effective route paths and route names, and rejects duplicate paths and repeated target mounts while accepting distinct routes under a shared prefix; rejecting and accepting controls run in `scripts/tests_module_conventions/test_routes.py`. Gap 71 is closed; third-party include targets remain opaque beyond a repeated target mount, and hosted execution and downstream site repositories were not observed. |
| 2026-12-14 · `orgs-view-as-kit-controls` | resolved in original scope | SA555 converts the shell VIEW-AS banner to `qs_alert`, `qs_alert_title`, `qs_alert_description` and `qs_button` inside the existing CSRF-protected `POST` form to `quickscale_orgs:debug_exit_root`, decouples the admin change list onto a Django-admin warning plus admin button form sharing the warning text partial, declares the `orgs-view-as-kit-controls` manual adoption step for the shipped orgs templates, and keeps both surfaces gated by the superuser-only `debug_as_active` predicate. `quickscale_core/tests/test_module_page_style_contract.py` discovers shell-owned module templates from `_shell.py`, rejects inline style attributes and raw buttons in normal module UI templates while accepting admin, account and email exclusions, and `quickscale_modules/orgs/tests/test_debug.py` covers kit markup, native submit keyboard semantics, exit posting and role availability. Hosted execution was not observed. |
| 2026-12-13 · `public-page-seo-head` | progress, still open | SA535 classifies the billing pricing page public and supplies its canonical `build_seo` object: the pageload renders title, description and canonical with no robots noindex, and suppressing the SEO construction raises the public-page error. Forms, social and auth still adopt their public metadata in SA576, SA567 and SA536; gap 72 remains open for them. |
| 2026-12-13 · `api-nested-note-object-validation` | resolved in original scope | SA534 validates both parsed bodies are objects in the nested contact and deal note actions before merging the authoritative URL parent, so a structurally valid non-object JSON body returns the normal validation error before any write instead of an undeclared TypeError; the org-scoped parent lookup still runs first (a foreign parent stays 404) and a body-supplied parent key never overrides the URL parent or its organization. `TestNestedNoteObjectValidation` in `quickscale_modules/crm/tests/test_views.py` exercises array, string, number, boolean and null bodies on both routes, the URL-parent override and the foreign-parent 404; valid object creation is unchanged. Hosted execution was not observed. |
| 2026-12-13 · `analytics-request-policy-conformance` | resolved in original scope | SA533 snapshots only the policy inputs the analytics owner reads (actor, session) in the shared Forms submission service, resolving the session actor when an adapter presented an anonymous actor by capture time, so configured staff exclusion and signed-in identity apply on the public page and the JSON adapter alike with no authentication added to either public endpoint (JSON 201 AllowAny and HTML 303 semantics unchanged). The dual-route controls in `quickscale_modules/forms/tests/test_analytics_request_policy.py` exercise excluded-staff (opt-out), eligible signed-in and anonymous (opt-in) submission on both routes with real session login and only capture mocked; the four signed-in controls fail against the pre-fix service, the anonymous cases pass before and after. Hosted execution was not observed. |
| 2026-12-13 · `forms-configurable-fields-accessible-feedback`, `forms-required-control-semantics` | resolved in original scope | SA531 associates every visible field's help and errors with its control or named group using the kit renderer's stable ids (`aria-describedby` help-then-error, `aria-invalid` where applicable, radio help rendered, one `qs-alert-error` container per field) and exposes native `required` on select, textarea and every radio while the service keeps server enforcement; the optionless boolean checkbox keeps its valid unchecked `false` scalar with no native `required`. The rendered-DOM matrix in `quickscale_modules/forms/tests/test_field_feedback.py` exercises every visible kind with rejecting and accepting controls and closes gap 73; kit tag attributes are pinned in `quickscale_ui/tests/test_component_tags.py`. Hosted execution was not observed. |
| 2026-12-13 · `orgs-promotion-atomicity` | resolved in original scope | SA529 gives the pass to a called support operation (`management/commands/_promotion.py`) that owns one transaction over the used-slug snapshot and every personal-organization slug write; the command keeps its arguments and prints report lines only after that transaction commits, and `--dry-run` still reports without writing. The behavioral control interrupts the second slug write in a `transaction=True` PostgreSQL test and verifies both personal slugs keep their original values (red against the pre-fix autocommit loop); successful, idempotent and preview runs keep their pinned output. Gap 69 is closed on that behavioral control; the structural AST check still does not resolve called-support atomicity. |
| 2026-12-13 · `forms-option-checkbox-single-value` | resolved in original scope | SA530 renders an option-backed checkbox field as a radio group and rejects a submission carrying several values for a choice field on both entry points through the shared submission service, without writing a submission; the optionless boolean checkbox keeps its literal true/false payload and existing scalar records are unchanged. Focused integration tests in `quickscale_modules/forms/tests/test_scalar_field_contract.py` pin the exclusive rendering and both entry points' rejecting and accepting controls. Hosted execution was not observed. |
| 2026-12-05 · `workspace-static-roster-scope` | resolved in original scope | SA503 derives the lint, format and typing lanes from the roster's generated per-gate section lists and removes the hand-written full-context section flags; `WS_LINT_SECTIONS`/`WS_TYPECHECK_SECTIONS` feed `lint`, `lint-fix`, `typecheck`, `format` and the quiet check arm, focused selectors remain, and the fixture-distribution and fixture-exclusion tests run the real Make dry-run dispatch. Hosted workflows were not executed. Gap 64 is closed. |
| 2026-12-05 · `root-poetry-venv-scope` | resolved in original scope | SA503 adds `quickscale_ui/poetry.toml` and `scripts/check_workspace_environments.py`; the check discovers every eligible roster member plus the module workspace, refuses a nested `.venv` or a missing `[virtualenvs] create = false`, honors the devtools `environment` exception, and is called by the hosted step as `make check-workspace-environments`. The focused environment suite covers the root-only, nested, newly registered and named-exception controls; the hosted job was not executed. Gap 78 is closed. |
| 2026-12-05 · `scoped-module-test-profile` | resolved in original scope | SA504 delegates the `make test` module section to `make test-integration`, so `make test -- --modules` and `make MODULE=<name> test -- --modules` provision the owned restricted PostgreSQL profile and keep the integration runner's coverage policy. A focused `K=`/`ARGS=` run passes `--no-cov`, publishes no coverage report and requires a collected test (single-module `_QS_REQUIRE_TESTS`, all-module `_QS_REQUIRE_ANY_TESTS`), while pytest exit 5 remains a success only for a permitted subset run. The runner-control fixtures scrub inherited `SECTIONS`/`SECTION` and selector inputs; the focused dispatch, selector, empty-selection, retry-record and scrub controls pass (173 tests) and hosted workflows were not executed. Gap 66 is closed. |
| 2026-11-29 · `cli-update-journal-check-at-operation`, `cli-local-schema-migration-role`, `cli-apply-docker-migration-phase` | resolved status re-verified on the integrated migration candidate | SA476 re-ran the deploy/operation admission, native-schema and apply-recovery suites at `77bc3c0c7`: the deploy refusal for a pending apply recovery and the update journal is exercised before any remote step, both privileged child environments and the unchanged serving environment pass, and the effective-module-set, recovery-intent, embed-resume, provenance and checkpoint suites pass. Limits: the Railway remote phase is mocked; the live v90 drill at `61ddbe80a` and the CLI Docker E2E remain the real-daemon evidence and were not rerun; the hosted native migration was not executed. The commands, outcomes and per-seam limits are in the retired M5 merged-candidate record at `673dc14d6:docs/planning/migrations/v0.90-candidate.md` §Merged-candidate verification (git history), and the later stamp and release evidence are in the v0.90 candidate identity at `5faf619aa:docs/technical/roadmap.md` (git history). |
| 2026-11-29 · `module-runtime-step-help-text` | superseded, re-verified on the integrated migration candidate | SA476 confirmed at `77bc3c0c7` that `5253f791d` is an ancestor of `0fe8823a2` and earlier by committer time, and the four focused activation-boundary controls pass. Limits: the full vintage range gate did not run; QST13 retains the recorded release-tier vintage red. The commands and limits are in the retired M5 merged-candidate record at `673dc14d6:docs/planning/migrations/v0.90-candidate.md` §Merged-candidate verification (git history), and the later stamp and release evidence are in the v0.90 candidate identity at `5faf619aa:docs/technical/roadmap.md` (git history). |
| 2026-11-27 · `cli-apply-docker-migration-phase` | resolved in original scope | SA511(b) A1–A3 separates apply startup from the migration stage, the only apply schema owner, while standalone `quickscale up` still migrates. The v90 drill interrupted an apply during migration, settled the named marker, stopped and started the same containers, and the retry re-proved the recorded Compose, daemon, volume and database target before completing the migration (18 Django migrations) with the same container IDs and volume identity; the CLI Docker E2E file passed twice consecutively with no test-namespace owner record remaining. A startup-interrupted first provision still refuses a plain retry without saved evidence. |
| 2026-11-26 · `forms-admin-anonymous-status-documentation` | resolved in original scope on `v91` | SA556 corrects the Forms README using the shared session authenticator and existing Forms access tests; no runtime change. |
| 2026-11-26 · `release-wheel-dependency-rewrite-parity` | resolved in original scope | SA548 stages the E2E wheel build, the global-install station and the installed-wheel provisioner through `scripts/prepare_publish.py`, so one roster edit reaches every wheel consumer; the E2E workflow and global-install station restore through `restore --all --if-safe`, and the installed-wheel provisioner prepares its disposable stage. The focused controls cover the shared preparation, the real workflow step restoring staged metadata after a failure and a retry consuming retained state, and the safe-restore refusals. The hosted workflows were not executed. |
| 2026-11-25 · `starter-rendering-guides-current` | resolved in original scope | SA560 aligns current starter guidance and dates legacy React instructions; existing project-owned copies require owner review. |
| 2026-11-25 · `cli-apply-docker-migration-phase` | progress, still open | SA511(a) refuses Docker checkpoint recovery without dispatching later stages; (b) still makes the migration stage the only schema owner for apply. |
| 2026-11-25 · `extension-example-registration-idempotence` | resolved in original scope | SA550 connects a stable receiver with a dispatch UID; the focused regression calls registration twice and observes one delivery. The unused alternative config is removed; existing project-owned copies require manual adoption. |
| 2026-11-25 · `cli-apply-docker-migration-phase` | progress, still open | SA511(b) isolates apply startup from migrations, makes the migration stage the only schema owner, verifies the live Compose/daemon/volume/database target before the idempotent migration, and keeps standalone `quickscale up` migrating. |
| 2026-11-24 · `cli-local-schema-migration-role` | resolved in original scope | SA516 routes the native existing-project and `--no-docker` apply migration and cache-table children through `quickscale_core.runtime.privilege.privileged_command_environment`, so each child selects its sanctioned one-shot mode with `QS_RUNTIME_DB_URL` cleared and runs under the superuser `DATABASE_URL`, while the caller and ordinary serving keep the restricted runtime role; Django's `createcachetable` is a no-op for non-database caches. Focused CLI tests pin both privileged child environments, the unchanged serving environment, the migration-failure short circuit and the cache-table failure path; the generated README, production-settings cache example, .env.example runtime-role guidance, user manual, development guide, Docker workflow guide and the CLI's next-step examples show the same one-shot prefixes. The hosted native migration itself was not executed. |
| 2026-11-23 · `cli-compose-target-identity` | resolved in original scope | SA509 resolves the effective Compose identity through Compose's own config output and carries it through up, apply, down, logs, ps, shell and manage. Census resolution uses that model for the project name, service container names, fixed host ports and volume identities; child digest validation has the apply child up and the step-13 migration child refuse a mismatch before container lookup; the launch pins the checked project name with `--project-name` and replays the frozen config JSON on stdin with `-f -`, disabling dotenv and stripping orphan/env-file selectors; teardown, including the apply stale-volume preflight, requires the frozen model, stops only declared services, keeps its managed-network cleanup (external networks are retained) and fails closed when the model cannot be resolved. Focused tests cover renamed and same-slug checkouts, the digest handoff, unreadable image inputs, declared, empty and failed-model teardown and the `.env` `PORT` preflight. The hosted wrappers were not executed. |
| 2026-11-23 · `cli-update-journal-check-at-operation` | resolved in original scope | SA505 rechecks the update journal under the apply lock before adoption and both mutation entries; SA506 takes the shared lock before deploy's admission, re-reads the update journal and apply recovery ledger under it, binds the deployment inputs and state as its admitted snapshot, holds the acquisition through the adoption write and remote phase, and refuses a competing holder, an unreadable record or a changed admitted input or state before the first Railway call, before each mutating setup dispatch and before source submission, and its admission set covers the deployment files, declared contract-check witnesses, frontend package, workspace, lock and Vite metadata, desired YAML and state (not a whole-tree hash); its adoption write rechecks the admitted state bytes at its save boundary with only the exact payload it wrote advancing the expected snapshot. `quickscale_cli/tests/commands/test_deploy_admission.py` creates both records after the early check and proves refusal before any remote step, and `test_operation_admission.py` covers apply and update. Gap 75 is closed. |
| 2026-11-23 · `release-testpypi-promotion` | resolved in original scope | SA547 makes the tag workflow's TestPyPI upload blocking and adds an unprivileged `verify-testpypi` job that re-checks the downloaded candidate's checksum companion and exact inventory, then reconciles every candidate filename and SHA-256 against TestPyPI's JSON API with a bounded retry budget. `publish-pypi` needs `build`, `candidate-smoke` and `verify-testpypi`, so a failed staging upload, a changed file or missing index evidence stops production promotion before the PyPI environment approval. `quickscale_core/tests/test_publish_trigger.py` pins the job graph and `scripts/test_check_release_published.py` rejects a partial TestPyPI upload; the hosted jobs themselves were not executed. The manual `publish.sh prod` route keeps its verified-candidate exact-file check and operator approval, and Publish Procedure §§1.3/1.4 and phase 6 state the blocking order. No enforcement gap was linked to this item. |
| 2026-11-23 · `public-page-seo-head` | progress, still open | SA501 makes the generated shell call the kit-owned `{% qs_page_metadata %}` policy: a public-classified page must supply its `seo` object, a noindex or metadata-less page renders explicit noindex metadata, and a classification contradicting the object's `noindex` flag raises. A non-empty `seo` object without a classification keeps the existing public path for Blog and Listings. The starter landing page is public with `build_seo`; the profile and settings pages are noindex. The kit, core generator and generated-project tests cover the rejecting and accepting controls, including the actual `/` route with its SEO construction suppressed. Billing pricing, forms, social and auth still adopt their public metadata in SA535, SA576, SA567 and SA536; gap 72 remains open for them. |
| 2026-11-23 · `generated/U` and `release/U` | artifact coverage recorded on the 0.90.0 candidate | SA580 built one 0.90.0 candidate from `827de734a` and ran the source-unverified `packages/U` slice against it. The 8-file `release-candidate.json` (4 wheels and 4 sdists; manifest SHA-256 `590aab17…`) verified with `scripts/release_candidate.py verify --build-sdists`, and its `sha256sum -c` companion verified with `check-sums`; `scripts/check_core_wheel_manifests.py` found the core wheel's 12 bundled module manifests byte-identical to the module sources; `scripts/check_release_wheel_metadata.py` accepted every wheel's coordinated dependency ranges (the CLI wheel carries `quickscale-core >=0.90.0,<0.91.0`, and the metapackage carries CLI and core in the same range). Candidate-mode `scripts/smoke_install.sh` installed exactly those wheels and passed every probe (installed version 0.90.0). A generation from the installed candidate with all 12 modules and `QS_SKIP_POETRY_LOCK=1` emitted 91 files (tree SHA-256 `b13ad8d9…`) against the installed emission map's 91 entries (89 template-backed plus the `poetry.lock` and island-registry entries): the only absent expected output was the offline-probe-skipped `poetry.lock`, and the Blog island shim (`frontend/src/islands/quickscale/qs-blog-reading-progress.ts`) was the emitted dynamic-family output. The probe ran under a candidate venv (`python -m venv` plus `pip install dist/*.whl`) as `ProjectGenerator(theme="showcase_react", selected_modules=["analytics", "auth", "backups", "billing", "blog", "crm", "forms", "listings", "notifications", "orgs", "social", "storage"]).generate("probe", <out>)` with `QS_SKIP_POETRY_LOCK=1`, then compared the emitted files with `set(get_generator_emission_mapping(gen.template_dir, theme="showcase_react", package_name="probe", selected_modules=<the same list>))` and `dynamic_emission_owner(...)`; the `quickscale-core` and `quickscale-ui` pins were `>=0.90.0,<0.91.0`, the kit stylesheet carried the `v0.90.0` stamp, all five managed regions and the managed source/island/route files were present, and every emitted path belonged to the installed emission mapping or dynamic-output inventory. The verdict covers the emitted lockstep pin ranges, not a resolved lockfile. `generated/U` is complete on that contract; `release/U` keeps hosted approval and provenance (SA397) open, while SA547’s promotion gate is delivered and source- and fixture-verified with hosted execution unobserved and the closeout check is delivered and fixture-tested but has not run on the tag. || 2026-11-23 · `starter-auth-links-by-route` | resolved in original scope | SA497 resolves the starter Profile's six account destinations by their named routes through `quickscale_core.runtime.urls.installed_module_context`, gated on the Auth module's enabled setting and per-route reverse success; the Profile renders a card only while its link exists, so a project without Auth shows no `/accounts/` destinations. The resolver matrix covers enabled, disabled, absent and one unresolved route, and the rendered matrix, driven by the generated root URLconf and context processor, with the managed URLconf writer's output built from the Auth manifest's declared URL includes, covers all six links, no links, a switched-off module and one missing link; an enabled project without the managed include renders none. The pinned generated-page PNG lane passes. The user-owned Profile and the generated context-processor docstring adopt through the manual contract step `starter-account-links-by-route`; the package resolver ships with the lockstep pin. Gap 70 is closed. |
| 2026-11-23 · `cli-dr-execute-failure-exit` | resolved in original scope | SA520 makes `quickscale dr execute` store and print the same aggregated payload in human and `--json` modes, then return a failure status when a selected surface ends `failed` or `partial`; a failed receipt write also fails without printing the aggregated report. Completed surfaces and intentional skips keep their success status, and a `manual_required` surface remains a reported follow-up. Focused command tests cover one injected surface failure in human mode, the same persisted payload in JSON mode, a returned partial status with later work still attempted, an unavailable env-var surface, a receipt failure, a resumed completed surface preserved after an earlier hard failure and the existing success/skip controls. The hosted command was not executed. Gap 74 is closed. |
| 2026-11-22 · `production-readiness-predeploy-cache` | resolved in original scope | SA495 adds `quickscale_core.runtime.settings.database_cache_table_missing`, which reads the effective default `CACHES` entry and reports a missing table only for a `BaseDatabaseCache` subclass; the generated readiness view returns `503 NOT READY` while a migration is pending or that table is absent, and `predeploy.sh` runs Django's `createcachetable` unconditionally so the command creates the table for the database-backed cache and is a no-op for Redis. Focused runtime-facade and generator template controls pin missing, present and Redis selections, a missing `LOCATION` and an unimportable backend; a generated URLconf endpoint test exercises the HTTP statuses and a zero-query liveness check, and the generated-project start.sh smoke passes. The generated `README.md` and `OPERATIONS.md` state the expanded readiness contract. Gap 79 is closed. |
| 2026-11-22 · `rendered-frontend-lint-publish-parity` | resolved in original scope | SA565 makes the registered `frontend-proof` gate run `scripts/lint_frontend.sh`, the rendered ESLint and TypeScript proof behind branch CI's `make lint-frontend`, before `scripts/frontend_proof.sh` installs, type-checks and builds the generated project; the tag gate's `make frontend-proof` step therefore rejects a lint-only failure on both rendered variants while keeping the build check. The lint context now supplies the module-derived `dev_proxy_routes` the managed route template calls `.rstrip()` on, so the proof renders on `v90` instead of raising an undefined-variable error. `scripts/test_frontend_lint_publish_parity.py` derives the branch-CI script from the Makefile and pins the generated recipe and publish step; `scripts/test_render_j2_template.py` pins the dev-proxy context for both variants. A local lint-only probe failed at the lint phase while the clean social and no-social variants passed and the generated build proof passed; the hosted tag job itself was not executed. Gap 63 is closed. |
| 2026-11-22 · `coordinated-release-build-roster` | resolved in original scope | `scripts/workspace_packages.py` emits `WS_RELEASE_DIRS` in `release_packages()` order in the generated Make include, and `make build`/`make clean` dispatch over it with the core wheel on the shared core-build step; `scripts/test_workspace_packages.py` runs the real `make build` in a disposable tree, compares its ordered calls with `release_directories()`, adds a fixture distribution and removes the kit, reads the shell/JSON and isolated prepare-publish inputs, proves a dry run executes nothing and a failed release cleanup aborts both targets, and keeps a null-`release_order` package out. Gap 65 is closed. |
| <a id="coverage-policy-context-parity"></a>2026-11-21 · `coverage-policy-context-parity` | resolved in original scope | SA502 makes the shared combined coverage recipe the one required check in branch CI and tag publish, with the restricted profile's connection mapped into the recipe and the hosted unit lanes reduced to reports (`UNIT_COVERAGE_REPORT_ONLY=1`). `scripts/test_coverage_contexts.py` pins both workflow steps, their preceding provisioning step and the job failure settings, and runs the real `make test-cov REQUIRE_BACKUPS_COVERAGE=1` against a passing aggregate and a below-floor file in local serial, local parallel and both hosted contexts; the backups phase runs serially and passed under the restricted PostgreSQL 18 profile. The hosted job itself was not executed. Six pre-existing files remain below the 80% per-file floor on v90, owned by Track 3 deliveries; the 90/80 policy is unchanged. |
| <a id="dynamic-island-output-ownership"></a>2026-11-20 · `dynamic-island-output-ownership` | resolved in original scope | SA498 declares the lockfile, island registry and managed shim family in `quickscale_core/generator/emission_mapping.py`'s dynamic-output owner map; `dynamic_emission_owner`/`is_dynamic_emission_output` recognize the family, and `quickscale_devtools/website_migration/classification.py` consumes the map in both donor classification and the recipient-independent preflight, so a generated shim is `generated-untouched` or `generated-customized`, never `project-owned`. `quickscale_core/tests/test_generator/test_dynamic_emission_outputs.py` compares the actual generated tree with the mapping plus the family; `quickscale_cli/tests/test_website_migration_classification.py` covers untouched, customized, missing-counterpart and project-island controls; `quickscale_cli/tests/test_website_migration_ownership_conformance.py` requires the classifier to recognize every owner-map entry. Focused runs passed; the full task-tier gates are the closeout evidence. |
| 2026-11-20 · `generated-package-tests-namespace` | resolved in original scope | SA492 adds one `validate_package_name` rule in `quickscale_core/utils/file_utils.py`: lowercase identifier, existing reserved-import policy, the generated project's declared dependency import roots, the `quickscale_modules_*` namespace, and top-level scaffold destinations derived from `get_generator_emission_mapping`, the generated settings' `BASE_DIR` roots, the generated ignore roots and the CLI-owned `modules/` root; plan, YAML validation and direct generation all call it before writes. Rejecting controls cover `django`, `tests`, `frontend`, `staticfiles`, `modules`, `htmlcov`, case-equivalent `makefile`, standard-library names, dependency roots such as `asgiref`, `sqlparse`, `yaml` and `pytest_django`, and `quickscale_modules_orgs` at all three inputs; accepting controls generate a default package and a distinct explicit package and pass `manage.py check`. |
| 2026-11-20 · `user-manual-plan-section` | resolved in original scope | Resolved in original seven cells. user_manual.md:380–398 has real --output and interactive overwrite with noninteractive default No, 12-module list, 436–440 real backup commands, 700–711 required production runtime environment, 35/198/200/256/335 managed island registry and shims, 151/192 recovery journal guidance, module_architecture.md:515 12 adapters. Source guard test_docs_command_parity.py:33–56,94–114,232–256,259–315 remains. Guard checks tracked current docs and declared names/flags only. New local migration role mistake at user_manual.md:696 is a distinct existing migration policy across CLI, template and docs, covered by new cli-local-schema-migration-role without reopening these accepted cells. No affected source delta. |
| 2026-11-20 · `paged-collection-stable-order` | resolved in original scope | resolved, confirmed \| Runtime core runtime/drf.py:129-143 appends pk for alternate order; forms views.py:194-284 explicitly terminates in pk; seven CRM viewsets and two nested notes use stable ordering (crm/views.py:298-419,442-452,531-556); billing explicit plan/transaction order views.py:185-197,335-344; orgs services.py:293-301 terminates in organization_id within one user's memberships. Core tests/test_collection_ordering_contract.py:512-549,552-627,728-769 checks class-level declarations and direct paginate calls, including a rejecting unordered nested-note control. Actual census 14 routed collection GET identities, with 12 class-backed and 2 nested router actions. The previous inventory called the twelve “every”; each static baseline asserts a subset of names, and nested list ordering is covered independently by direct-call scan at :500-508. Historical supplied evidence says focused contract and CRM/forms PostgreSQL suites ran on 2026-11-19; no fresh execution. |
| 2026-11-20 · `post-redirect-get` | resolved in original scope | Keep resolved for the former Forms 200-on-success path. forms/views.py:555-575 re-renders invalid 422, returns configured redirect or 303 with distinct browser confirmation; forms/tests/test_views.py:69-117 checks both statuses, actual GET, one persisted submission, unchanged outbox and confirmation removal on repeated GET. :120-179 adds overlap coverage. Prior entry :264 and :1494-1500 record Forms PostgreSQL acceptance on SA467, around prior 2026-11-19 run. Shared discovery is delivered by SA564's rule 53 detector (auth, orgs, forms and billing handlers; same-module helpers and assigned-then-returned responses resolve, cross-module helpers and function-based views stay outside it); gap 59 is closed. |
| 2026-11-20 · `module-page-main-landmark` | resolved in original scope | Keep resolved. Current analytics/dashboard.html tabulates in a div, no other module HTML templates use a main or qs_main start tag in source scan, generated base's qs_main at :49 is the shell landmark. test_module_page_style_contract.py:310-322, :422-431 supply rejecting pre-fix analytics and accepting CRM markup plus discovered-module scan. Prior says SA461 source and run 2026-11-19, report :1696 and gap 56 row :1557. |
| 2026-11-20 · `kit-select-accessible-name` | resolved in original scope | Keep resolved for the prior missing name and stated module scan. orgs/members.html:83-101 names the visible select per member, _controls.py:277-304 and templates/qs_ui/select.html:1 propagate aria-label, orgs/tests/test_views.py:602-621 asserts it per rendered membership. test_module_page_style_contract.py:286-307, :323-419, :433-444 performs branch-aware name check and has both controls. Prior says SA461 source and run 2026-11-19, report :1696 and :1557. Field help/errors and required signaling are independent from the accessible-name scope; no new regression against the archived rule. |
| 2026-11-20 · `contract-step-class-runtime-only` | resolved in original scope | SA463 reissues the helper as the package step sa373b-scheduled-enabled-setting-v2 and adds four per-module manual steps (sa373b-scheduled-enabled-setting-{analytics,crm,forms,storage}-v2) plus the runtime-adoption clause: a new step for changed core or shipped-module runtime code cannot be informational; a core runtime change is package with its package_minimum or manual, while a shipped-module runtime change is manual and binds each changed module through a non-optional modules/<name>/ content target. The clause applies from runtime_adoption_since and rejects the pre-fix informational and core-pin-only module classifications. |
| 2026-11-20 · `post-commit-send-failure-status` | resolved in original scope | resolved, confirmed \| Settled exception docs/technical/decisions.md:687-693. Orgs raises unknown errors, catches NotificationsError or detects failed persisted delivery, reports status/warning (orgs/services.py:123-166, views.py:284-307,397-422). Forms keeps queued in both later failures and logs (forms/_email.py:43-79,114-161, forms/services.py:251-268). Public confirmation says submission was saved and no resend or email wait is needed (templates/quickscale_forms/form_page.html:16-19), README distinguishes public values and recipient role. Same two sender declarations. Guard core/tests/test_post_commit_sender_contract.py:57-98,184-243,246-267 covers decision binding, both declared workflows and an unregistered same-module workflow. Forms acceptance controls forms/tests/test_views.py:340-416; Orgs tests retain HTML/JSON paths. Historical supplied Forms/Core suite result 2026-11-19 with retained Orgs controls. Separate callback durability lead remains, with external delivery limits unknown. |
| 2026-11-20 · `generator-shadowed-admin-templates` | resolved in original scope | SA462 deletes the shadowed root templates/admin pair, keeps common/templates/admin as the shared fallback and the winning source when no theme override exists, points REACT_THEME_SHARED_DJANGO_TEMPLATES and test_themes.py at that source, and adds a structural scan that rejects a root template shadowed by a common/ copy; an intentional theme-specific override still takes precedence. |
| 2026-11-20 · `settings-reader-coercion-defaults` | resolved in original scope | The two historic ordinary-reader sites remain fixed. Snapshot casts are a distinct Rule 42 factory concern. |
| 2026-11-20 · `dr-backup-connection-guard-pairing` | resolved in original scope | All six discovered current calls remain guarded in source. The subsequent retry/finalization delta retains the shared boundary. |
| 2026-11-20 · `module-runtime-step-help-text` | superseded by scope evidence | SA468 (5253f791) is an ancestor of the exact SA463 activation commit (0fe8823a) and predates it by committer time. scripts/_vintage_adoption.py:102–119 deliberately exempts it. SA464 is similarly exempt. Governed SA467 and SA470 have scoped manual witnesses. The apparent runtime-adoption violation and possible gate bypass are withdrawn. SA475 may still align old help where useful. |
| 2026-11-20 · `core-module-name-references` | decided, changes remain | SA474 landed the path-segment detector and the three temporary `.quickscale/backups/` exceptions; gaps 60–61 close. The three current references survive until SA478's core-owned state directory. Roadmap lines 91, 418–440 and 547 record the interim detection and later migration. |
| 2026-11-20 · `view-as-banner-coverage` | resolved in original scope | Keep resolved for scoped behavior. Theme base.html.j2:37 renders qs_shell_banner once; quickscale_ui/templatetags/_shell.py:71-93 returns inert when orgs absent, with shared predicate in orgs/_debug_banner.html:1-3. No module page-base include remains; only admin/change_list.html:17 opts into same partial separately and has no standard shell. orgs/tests/test_debug.py:817-906 checks exactly once and resolver discovers its OrgRoleMixin route corpus; conditional, harness-limited. Prior report :414, :1707 attests Nov 17 focused orgs/kit suites. Keep distinct current VIEW-AS kit markup/styling card; its conditions can remain intact while style changes. |
| 2026-11-20 · `orgs-ui-kit-dependency` | resolved in original scope | **Still resolved.** Seven templates-loading consumers in census: auth, billing, blog, crm, forms, listings, orgs. All seven declare quickscale-ui in manifests and package metadata; orgs module.yml:68 and pyproject.toml:21. scripts/module_conventions/_dependencies_manifests.py:111–159 scans actual templates for qs_ui, then checks declaration and usable spec; scripts/tests_module_conventions/test_dependencies.py:107–136 reject missing and cover multiple libraries. Prior focused-suite/live-tree run 2026-11-17. The presence of quickscale-ui in social dependency metadata does not make social a qs_ui module-template loader. |
| 2026-11-20 · `manifest-declared-surface` | unverified, last-known lifecycle retained | Loader source and its unexecuted negative control still reject the retired declaration. Bound acceptance evidence remains unavailable. |
| 2026-11-20 · `spa-retirement-residue` | resolved in original scope | Keep resolved in historical exact identifier/reference scope. docs/module-extension.md:784, :839 uses current _TEMPLATE_MODULE_URLS and explicitly retires old seam; module_conventions.md:662-667 marks rule 31 retired; module_architecture.md:244 marks frontend_resources retired; five installed declarations remain compatibility-only; blog README and shipped theme omit live SPA references in the original bounded role. scripts/module_conventions/_docs_references.py:1-13, :25-36, :78-86 checks current authoritative documents for four exact identifiers and citations. scripts/tests_module_conventions/test_docs_references.py:54, :97, :128-146 includes reject/accept controls. Prior :460, :1798 attest Nov 17 focused suite/live-tree check. New docs finding concerns general current end-user/producer descriptions and an emitted README, outside the exact syntax rule and historical targets. However the authoritative implementation_contract contains related migration-state wording; cross-reference this overlap as an old-guard scope gap without reopening retired identifiers. |
| 2026-11-20 · `notifications-template-extension-answer` | resolved in original scope | **Still resolved.** Notifications README:142–153 identifies module override/presentation path, agreeing with notifications module.yml:5–8. scripts/module_conventions/rules_extensions.py:152–187 and tests/test_extension_surfaces.py:223–262 enforce an acceptable current path/phrase and reject sender-only wording or wrong module's path. Prior focused suite run 2026-11-17. |
| 2026-11-20 · `deploy-cancellation-exit-code` | resolved in original scope | Still resolved for operator declines of proceed gates. interaction.py:83–103 abort, _deploy_steps.py:28–31,66–69,92–109,165–168 and _module_push.py:116–121 route through it. Current source behavioral controls tests/test_cli_terminal_cancellation.py:485–602 cover six workflows including deploy. Prior dated focused-run evidence 2026-11-06 retained. Independent child-status and SIGINT findings cover different interactions. No CLI source delta. |
| 2026-11-20 · `command-failure-exit-contract` | resolved in original scope | resolved, confirmed \| Billing command accumulates provider/reconciliation errors, continues later rows/orgs, emits summary, then raises CommandError (billing/.../management/commands/quickscale_billing_reconcile_checkouts.py:68-101,122-176). Active/pending reservations without provider failure are reported blockers but successful command outcomes (same service; billing/tests/test_management_commands.py:189-221,262-298). Tests pin provider failure plus continued progress, dry-run failure and no-op accepted (test_management_commands.py:365-504,539-547). Authority module_conventions.md:453-480 and roadmap.md:72. Prior focused run 2026-11-06 retained. This item covers actual reconciliation failures. |
| 2026-11-20 · `publish-context-conformance` | resolved in original scope | All 20 registered local+hosted gates also include tag publish. Current source includes both original projected commands. New omitted controls are a separate scope. |
| 2026-11-20 · `http-api-shape` | resolved in original scope | Original orgs plain pagination still holds. The current route census adds two conforming nested collections to the 12 class-backed peers. Gap 77 records incomplete shape harness discovery. |
| 2026-11-20 · `saas-workspace-selection-policy` | resolved in original scope | resolved, confirmed for reviewed original ordinary selection \| orgs/_view_org_management.py:327-380,400-432 and templates/quickscale_orgs/org_list.html. No additional ordinary switcher. Membership list document navigation delegates to role-checked selection/dashboard and the session is the sole active-org authority before flat content. Controls core/tests/test_runtime_urls.py:152, orgs/tests/test_middleware.py:1273-1325,1354-1499. Prior 2026-11-06 evidence retained; other prior SPA entry points are retired. |
| 2026-11-20 · `saas-organization-creation-cardinality` | resolved in original scope | resolved, confirmed \| 2/2 ordinary creation transports orgs/views.py:222-241,340-372 route through orgs/forms.py:48-59 and orgs/services.py:238-281; common transaction locks the user row, checks existing membership, and creates org+owner together. Existing membership storage remains future-capable. Authorized invitation and admin additions are separate entry types. Authority decisions.md:172-188, organizations.md:145-155, roadmap.md:69. Controls orgs/tests/test_org_creation_policy.py:45-168,170-247, test_services.py:160-198 and test_views.py:39-68,2049-2093. Earlier focused run reported 2026-11-06. |
| 2026-11-20 · `module-manifest-absence-guidance` | resolved in original scope | **Still resolved.** docs/technical/module_architecture.md:241 describes mandatory file/adapter and only absent-directory fallback; docs/technical/module-extension.md:871–882 documents authorized four-case review plus malformed content. manifest/loader.py:577–624 distinguishes strict/non-strict absence and fails both modes if incomplete; old-content manifests opt out of the vintage-id requirement only. Core tests/test_manifest_loader.py:755–778 and tests/test_manifest_entry_point.py:1083–1120 are sourced controls. Prior 2026-11-06 doc acceptance and review record, implementation commit bde76937. |
| 2026-11-20 · `core-cli-module-knowledge` | accepted, revisit trigger unchanged | There are still 12 modules and no new module-named apply step. Recorded revisit trigger remains unchanged. |
| 2026-11-20 · `theme-retired-error-shapes` | superseded by scope evidence | Keep superseded by SA390. No generated useApi.ts, src/pages or shared React client-hook tree. Source theme/src registers per-page islands; source project/views.py.j2:13-18 serves TemplateView pages. Legacy donor migration that preserves an old user's project artifacts is separate supported scope, frontend.md:247-249. Prior first-source supersession 2026-11-15, no newer run reported. |
| 2026-11-20 · `theme-request-paths` | superseded by scope evidence | Keep superseded by SA390. Fresh project urls.py.j2:64-82 serves shell routes and includes the governed module URLconf, no wildcard SPA fallback; path probe in integration tests checks emitted view/route seam rather than retired client adapters. Compatibility parameters runtime/urls.py:93-116 explicitly allow an old generated URLconf import, excluded from fresh starter scope. Prior :1745 supersedes Nov 15, no new run reported. The separate current Profile item addresses hardcoded server template navigation and no-auth behavior. |
| 2026-11-20 · `planning-naming-doc-unindexed` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-04. |
| 2026-11-20 · `generated-module-branches` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `notifications-anymail-wiring-split` | unverified, last-known lifecycle retained | Notifications remains the sole projection owner. Conditional off-state retention was a separate issue at that basis; SA569 resolved it under `module-enabled-switch`. Bound run evidence unavailable. |
| 2026-11-20 · `billing-feature-gate` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `billing-admin-org-filter` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `forms-tenant-isolation-evidence` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `tenant-suite-default-role` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `crm-null-org-legacy` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `public-read-marker-mixins` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `listings-publish-org-fallback` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `stale-isolation-narratives` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `orgs-invitation-notification-failure` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `readonly-admin-computed-fields` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `webhook-unmatched-event-policy` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `cli-module-name-branches` | unverified, last-known lifecycle retained | Historical scoped fixes and generic hooks remain visible. Bound run evidence unavailable. |
| 2026-11-20 · `startup-presence-guard-copies` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `throttle-rate-merge-copies` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `readme-flag-coverage` | unverified, last-known lifecycle retained | Five command documentation groups, 19 public commands and 46 literal option declarations rechecked. Historical acceptance unavailable. |
| 2026-11-20 · `api-renderer-parser-pinning` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `superuser-escape-spelling` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `adapter-restates-manifest-validation` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `command-off-refusal-and-atomic` | unverified, last-known lifecycle retained | Historical scheduled and atomic placement fixes remain in source. Promotion lacked a containing transaction at the historical fix commit. No evidence of a new regression here. |
| 2026-11-20 · `test-ticket-ids-in-identifiers` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `test-harness-parity` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-10-16. |
| 2026-11-20 · `pyproject-residue` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `manifest-option-residue` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-11-03. |
| 2026-11-20 · `structured-log-fields` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified 2026-10-16. |
| 2026-11-20 · `module-enabled-switch` | reopened | Reopened after a supported provider-dependent settings case was inspected. The difference predates the older wiring move. Prior default-profile conformity holds in its original scope and there is no evidenced regression. |
| 2026-11-20 · `markdownx-shared-mount` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `tenant-authorization` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `option-schema-and-validation` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `unauthenticated-status-code` | unverified, last-known lifecycle retained | Forms and peer source retain the current shared challenge. See the separate [Forms documentation finding](#forms-admin-anonymous-status-documentation) for its resolution. Bound historical acceptance unavailable. |
| 2026-11-20 · `module-error-http-mapping` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `startup-checks-and-errors` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `upward-name-references` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `throttle-attachment` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `optional-sender-guard` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `module-dependency-direction` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `capability-collection` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `command-flag-conventions` | unverified, last-known lifecycle retained | All 19 public commands were read for flags. Seven use JSON, three choose manual trigger, and both original confirmation paths retain their selectors. Bound historical acceptance unavailable. |
| 2026-11-20 · `dependency-spec-sources` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `secret-env-var-names` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `session-and-host-names` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `model-basics` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `template-folder-depth` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `test-file-names` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `ticket-ids-in-shipped-source` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `constraint-purpose-tokens` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |
| 2026-11-20 · `contract-vintage-identity` | unverified, last-known lifecycle retained | Bound acceptance or named review unavailable. Last verified unknown. |

<details>
<summary>Earlier reconciliation entries through 2026-11-19</summary>

Historical record. Its dates, counts and interim classifications apply to the bases cited there. The current index and reconciliation above govern this run.

**2026-11-17 — current pass (basis `68d55acb`).** All 64 prior IDs are accounted for, and two new IDs were added (66 total).

**2026-11-17 — post-delivery SA435.** `dr-backup-connection-guard-pairing` is resolved: one guarded entry point supplies capture and restore, the post-restore migration reuses the restore's connection, and the AST check closes gap 47. Counts: one open item (`core-module-name-references`), twelve current items resolved and confirmed, three open enforcement gaps.

**2026-11-17 — post-delivery SA438.** The restore-gate contradiction in `core-module-name-references` is resolved: the gate is the explicit `allow_restore` request parameter, backups reads `QS_BACKUPS_ALLOW_RESTORE`, core no longer reads it, and `module_architecture.md` agrees with `decisions.md`. The item stays open for the purge predicate (SA439) and the open-world detector (SA440); counts are unchanged.

**2026-11-17 — post-delivery SA440.** Rule 37's detector now reads core and the kit for module package names, app labels, stem paths, `QS_<MODULE>_` names, and the literal arguments of `getattr`, `os.getenv`, `import_module` and `is_installed`. Every remaining site is listed with its reason, revisit trigger and conforming fix; gaps 48 and 50 are closed. `core-module-name-references` stays open for the purge predicate (SA439) and the listed site retirements (SA445–SA447), whose triggers are recorded in rule 37. Counts: one open item, one open enforcement gap.

**2026-11-17 — post-delivery SA432.** The log-redaction adoption step is reissued as `sa413-log-redaction-v2`, and its check now parses each generated settings file's module-level `LOGGING` blocks and requires every handler's `filters` list to name `redaction`; a value built outside a dict literal or extended after assignment fails closed. The generator test pins the same coverage, and the rejecting `mail_admins` control and accepting template control are recorded. Gap 49 is closed. Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA439.** The purge predicate is now a declared capability: orgs and an enabled backups app call `register_purge_authority_check()` from their `AppConfig.ready()`, the location check reports only after such a declaration, and `runtime/purge_authority.py` no longer reads `apps.is_installed("quickscale_modules_orgs")` or `QS_BACKUPS_ENABLED`. Rule 37's two temporary purge-predicate exceptions are removed and the detector passes. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447). Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA444b.** The file journal, its location check and `register_purge_authority_check()` are retired. An existing journal imports once through `quickscale_orgs_import_journal_history --directory`, and the database purge history is the sole authority for restore and media sync. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447). Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA456.** `dr_engine/_cross_database.py` → backups is listed with its reason, the SA446 trigger and the conforming policy fix; `_purge_barrier.py`'s orgs trigger now names SA457; and the backups README names both backups connection names. `poetry run python scripts/check_module_conventions.py` passes on the live tree, with the unlisted constant as the rejecting control and `_connection.py`'s listed site as the accepting control. Gap 51 is closed. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447) and the tombstone probe (SA457). Counts: one open item, no open enforcement gaps.

**2026-11-19 — post-delivery SA460.** `user-manual-plan-section` is resolved: the manual's overwrite workflow, twelve-module list, backups command names, production run environment, managed island files, interrupted-update recovery advice and `module_architecture.md`'s adapter census now match their authorities, and `quickscale_cli/tests/test_docs_command_parity.py` checks fenced `quickscale` flags and `manage.py` names against the Click tree and the shipped commands. Gap 57 is closed. Counts: nine items need work (seven open, two decided), thirteen current items resolved and confirmed, seven open enforcement gaps.

**2026-11-19 — post-delivery SA461.** `module-page-main-landmark` and `kit-select-accessible-name` are resolved: the analytics dashboard renders inside the shell's single `<main>`, each orgs member-row role selector carries a per-member `aria_label` through the kit's optional `qs_select` argument, and `quickscale_core/tests/test_module_page_style_contract.py` scans module templates for a nested `<main>` and for unnamed `qs_select`/`qs_input`/`qs_textarea` controls. Gap 56 is closed. Counts: six items need work (five open, one decided), sixteen current items resolved and confirmed, five open enforcement gaps.

**2026-11-19 — post-delivery SA462.** `generator-shadowed-admin-templates` is resolved: the root `templates/admin/{index,app_index}.html.j2` pair is deleted, `common/templates/admin/` is the shared fallback and the source when no theme override exists, and `test_themes.py` asserts the theme-then-common mapping and rejects a root template shadowed by a `common/` copy. Gap 55 is closed. Counts: five items need work (four open, one decided), seventeen current items resolved and confirmed, four open enforcement gaps.

**2026-11-19 — post-delivery SA466.** `post-commit-send-failure-status` is resolved: forms is the recorded exception, the public form page shows a fixed plain confirmation beside any configured success message, the notification email names its purpose and recipient role, and `quickscale_core/tests/test_post_commit_sender_contract.py` binds both declared notification workflows to the decision while the forms raised and persisted failure tests and the retained orgs HTML and JSON checks pin the two outcomes. Gap 53 is closed. Counts: three items need work (three open), nineteen current items resolved and confirmed, two open enforcement gaps.

**2026-11-19 — post-delivery SA463.** `contract-step-class-runtime-only` is resolved: the helper is reissued as the package step `sa373b-scheduled-enabled-setting-v2`, and the four manual steps `sa373b-scheduled-enabled-setting-{analytics,crm,forms,storage}-v2` are each scoped by `requires_modules` to a non-optional `modules/<module>/module.yml` block and the module service's `settings.QS_<MODULE>_ENABLED` read. The vintage gate refuses `informational` for core or shipped-module runtime changes and filters comment/docstring-only Python edits; the `runtime_adoption_since` boundary keeps historical commits exempt. Gap 54 is closed. Counts: two items need work (two open), twenty current items resolved and confirmed, one open enforcement gap.

| Date — prior ID | Current reconciliation / limitation |
|---|---|
| 2026-11-17 — `manifest-declared-surface` | resolved, `verification: unknown`. SA423 refuses `spa_routes` by name and removes it from the resolver, assembler, `ModuleWiringSpec` and seven adapters. The negative control is present but was not run, and no run evidence was supplied. `regressed: true` is retained as history |
| 2026-11-17 — `view-as-banner-coverage` | still resolved. The theme base calls `{% qs_shell_banner %}`, and no module page base includes `_debug_banner`. The only remaining include is orgs' own admin `change_list.html`, which does not extend the shell. Supplied focused-suite evidence from 2026-11-17 is retained |
| 2026-11-17 — `orgs-ui-kit-dependency` | still resolved. `orgs/module.yml:68` and `orgs/pyproject.toml:21` declare the kit, and seven consumers declare it |
| 2026-11-17 — `spa-retirement-residue` | still resolved. No `rule 31` citation remains in the two authoring guides |
| 2026-11-17 — `notifications-template-extension-answer` | still resolved. The README names `templates/quickscale_notifications/` (lines 72 and 153) |
| 2026-11-17 — `deploy-cancellation-exit-code`, `command-failure-exit-contract` | still resolved. `interaction.py` `cancelled`/`confirm_or_cancel` are unchanged; not re-run |
| 2026-11-17 — `publish-context-conformance` | still resolved. The local+hosted→publish implication was recomputed over 26 rows with 0 violations; not re-run |
| 2026-11-17 — `http-api-shape`, `saas-workspace-selection-policy`, `saas-organization-creation-cardinality`, `module-manifest-absence-guidance` | still resolved. The orgs paginator setting and the form→service save boundary are unchanged; the delta did not touch selection or the guides |
| 2026-11-17 — `core-cli-module-knowledge` | accepted. Still twelve modules and no new module-named apply step (`apply/steps/` unchanged in shape). The new unlisted sites are a separate open item and do not fire this trigger |
| 2026-11-17 — `theme-retired-error-shapes`, `theme-request-paths` | superseded (unchanged) |
| 2026-11-17 — 49 historical IDs | unverified. Prior `resolved` is retained with the original `last_verified` values. No delta file reopened any of them by source inspection; `upward-name-references` is related to, but distinct from, the new Item 2 |

**New IDs (2026-11-17 run):** `dr-backup-connection-guard-pairing`, `core-module-name-references`.

**2026-11-18 — continuation (basis `c0fbb0d5`).** Every prior ID is accounted for:
- `core-module-name-references`: still open. All ten sites are listed; SA445–SA447 and SA457 are scheduled (`roadmap.md:405-408`). SA456 is confirmed at source.
- `dr-backup-connection-guard-pairing` and the eleven other current resolved items: still resolved. The delta touched DR restore files but no guard; SA453's lock change keeps the guarded entry point.
- `core-cli-module-knowledge`: accepted; the trigger has not fired.
- The two superseded IDs and the 50 `verification: unknown` IDs: unchanged.

New IDs: `user-manual-plan-section`, `module-page-main-landmark`, `kit-select-accessible-name`, `contract-step-class-runtime-only`, `post-commit-send-failure-status`, `generator-shadowed-admin-templates`, `settings-reader-coercion-defaults`.

Population corrections: commands 17→18 and project-contract-steps 126→132. No prior ID was dropped.

**2026-11-18 — pass 4 (same basis `c0fbb0d5`).** Three workers closed five partial pairs, and a fresh cold verifier confirmed all seven pass-3 items. New IDs: `paged-collection-stable-order` and `post-redirect-get`. `user-manual-plan-section` widens to the restore runbook, the production example, managed-file lists, the recovery advice and `module_architecture.md`'s adapter list. Counts: ten items need work, eight open enforcement gaps.

**Retained history:** the 2026-11-15 entries below are preserved verbatim. Earlier history remains at commit `60e680ad`.

| Date — prior ID | Current reconciliation / limitation |
|---|---|
| 2026-11-15 — `deploy-cancellation-exit-code` | resolved — shared abort and six-workflow suite present; prior focused-suite evidence retained, not re-run; original last_verified "2026-11-06" |
| 2026-11-15 — `command-failure-exit-contract` | resolved — billing still raises `CommandError` after retained progress/summary; prior evidence retained, not re-run; original last_verified "2026-11-06" |
| 2026-11-15 — `publish-context-conformance` | resolved — 26-row registry keeps local+hosted→publish; new ui-snapshots is publish+e2e-only; prior evidence retained, not re-run; original last_verified "2026-11-06" |
| 2026-11-15 — `http-api-shape` | resolved — orgs paginator and twelve-collection detector unchanged; generated `useOrgs` hook retired, Django list consumes the page; original last_verified "2026-11-06" |
| 2026-11-15 — `saas-workspace-selection-policy` | resolved — Django org list/dashboard/select session behavior; React surfaces retired; prior evidence retained; original last_verified "2026-11-06" |
| 2026-11-15 — `saas-organization-creation-cardinality` | resolved — shared service guard and focused controls present; prior evidence retained, not re-run; original last_verified "2026-11-06" |
| 2026-11-15 — `module-manifest-absence-guidance` | resolved — mandatory manifest/no-fallback guides and admission review present; prior doc evidence retained; original last_verified "2026-11-06" |
| 2026-11-15 — `core-cli-module-knowledge` | accepted — twelve modules; rule 37 exceptions updated; no thirteenth module or new module-named apply step; original decision 2026-10-13 retained |
| 2026-11-15 — `theme-retired-error-shapes` | superseded — SA390 removed `useApi.ts` and the React page/client tree; no current client error parser |
| 2026-11-15 — `theme-request-paths` | superseded — SA390 removed the React pages/hooks/seam files and shell routes; module pages are templates |
| 2026-11-15 — `manifest-declared-surface` | regressed — reopened open; current parsed-but-unread field is `spa_routes`; prior closure covered a different inert switch; original last_verified unavailable |
| 2026-11-15 — `planning-naming-doc-unindexed` | unverified — prior resolved retained; naming doc appears in the current index; docs guard unrun; original last_verified "2026-11-04" |
| 2026-11-15 — `generated-module-branches` | unverified — prior resolved retained; current theme templates still carry the recorded social/test exceptions; emitted-output guard unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `notifications-anymail-wiring-split` | unverified — prior resolved retained; notifications adapter still owns `ANYMAIL`; prior last_verified "2026-11-03" |
| 2026-11-15 — `billing-feature-gate` | unverified — prior resolved retained; published `require_org_feature` remains; no HTTP acceptance run; original last_verified "2026-11-03" |
| 2026-11-15 — `billing-admin-org-filter` | unverified — prior resolved retained; four tenant admins expose organization; behavior tests unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `forms-tenant-isolation-evidence` | unverified — prior resolved retained; forms boundary source covers four models; database tests unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `tenant-suite-default-role` | unverified — prior resolved retained; restricted-role settings remain; deployment overrides/run unknown; original last_verified "2026-11-03" |
| 2026-11-15 — `crm-null-org-legacy` | unverified — prior resolved retained; non-null tenant model and migration remain; migration acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `public-read-marker-mixins` | unverified — prior resolved retained; public-read/presentation markers present; guard unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `listings-publish-org-fallback` | unverified — prior resolved retained; service still requires explicit organization; omission control unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `stale-isolation-narratives` | unverified — prior resolved retained; named review acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `orgs-invitation-notification-failure` | unverified — prior resolved retained; post-commit sender and failed status remain; sender tests unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `readonly-admin-computed-fields` | unverified — prior resolved retained; admin readonly union present; all-subscriber acceptance unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `webhook-unmatched-event-policy` | unverified — prior resolved retained; signed ignored-event controls present; webhook tests unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `cli-module-name-branches` | unverified — prior resolved retained; rule 37 exception table updated; execution unknown; original last_verified "2026-11-03" |
| 2026-11-15 — `startup-presence-guard-copies` | unverified — prior resolved retained; shared presence helper remains; guard unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `throttle-rate-merge-copies` | unverified — prior resolved retained; manifest `throttle_scopes` remains; full acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `readme-flag-coverage` | unverified — prior resolved retained; READMEs updated for new options; full flag prose/passed guard unavailable; original last_verified "2026-11-02" |
| 2026-11-15 — `api-renderer-parser-pinning` | unverified — prior resolved retained; composed defaults and documented exceptions remain; response runs unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `superuser-escape-spelling` | unverified — prior resolved retained; one platform-operator predicate remains; complete guard acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `adapter-restates-manifest-validation` | unverified — prior resolved retained; generic adapters remain; semantic closure unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `command-off-refusal-and-atomic` | unverified — prior resolved retained; scheduled helper paths remain; read-only scope applicability unresolved; original last_verified "2026-11-03" |
| 2026-11-15 — `test-ticket-ids-in-identifiers` | unverified — prior resolved retained; detector/source naming inspected; full detector unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `test-harness-parity` | unverified — prior resolved retained; historical contract acceptance evidence unavailable; last-known 2026-10-16 retained |
| 2026-11-15 — `pyproject-residue` | unverified — prior resolved retained; module pyprojects changed for the kit; checks unrun; original last_verified "2026-11-03" |
| 2026-11-15 — `manifest-option-residue` | unverified — prior resolved retained; new options added; full acceptance unavailable; original last_verified "2026-11-03" |
| 2026-11-15 — `structured-log-fields` | unverified — prior resolved retained; review-only event classification incomplete; original last_verified "2026-10-16" |
| 2026-11-15 — `module-enabled-switch` | unverified — prior resolved retained; off-switch parity source controls remain; all effective paths unrun; original last_verified unavailable |
| 2026-11-15 — `markdownx-shared-mount` | unverified — prior resolved retained; storage owns the mount/settings; resolver execution unrun; original last_verified unavailable |
| 2026-11-15 — `tenant-authorization` | unverified — prior resolved retained; admin bases and selected guards inspected; full prior path acceptance unavailable |
| 2026-11-15 — `option-schema-and-validation` | unverified — prior resolved retained; shared manifest/startup vocabulary; exhaustive override closure partial |
| 2026-11-15 — `unauthenticated-status-code` | unverified — prior resolved retained; shared auth/gate source; no HTTP acceptance run |
| 2026-11-15 — `module-error-http-mapping` | unverified — prior resolved retained; selected API errors mapped; service-only notification validation remains pending |
| 2026-11-15 — `startup-checks-and-errors` | unverified — prior resolved retained; twelve settings registrations; boot unrun |
| 2026-11-15 — `upward-name-references` | unverified — prior resolved retained; layer/reference source scan partial for dynamic strings; guard unrun |
| 2026-11-15 — `throttle-attachment` | unverified — prior resolved retained; manifest scopes and source classes inspected; effective all-endpoint acceptance unavailable |
| 2026-11-15 — `optional-sender-guard` | unverified — prior resolved retained; forms/orgs required notification guards; tests unrun |
| 2026-11-15 — `module-dependency-direction` | unverified — prior resolved retained; twelve requirements and public layering; dynamic closure/guard unrun |
| 2026-11-15 — `capability-collection` | unverified — prior resolved retained; closed core vocabulary; full collector guard unrun |
| 2026-11-15 — `command-flag-conventions` | unverified — prior resolved retained; seventeen public flag declarations; behavior acceptance unavailable |
| 2026-11-15 — `dependency-spec-sources` | unverified — prior resolved retained; original scope was cov targets; the new orgs kit omission is a separate open item, not a reopening of this ID |
| 2026-11-15 — `secret-env-var-names` | unverified — prior resolved retained; `QS_*` rename and refusal present; complete projection/rotation acceptance unknown |
| 2026-11-15 — `session-and-host-names` | unverified — prior resolved retained; selected stemmed session/cache keys; dynamic host-name closure incomplete |
| 2026-11-15 — `model-basics` | unverified — prior resolved retained; 38 concrete plus 3 abstract source classes; inherited-runtime/guard acceptance unavailable |
| 2026-11-15 — `template-folder-depth` | unverified — prior resolved retained; new module template trees follow rule 8; full effective loader check unrun |
| 2026-11-15 — `test-file-names` | unverified — prior resolved retained; required file census; complete allowed-name detector unrun |
| 2026-11-15 — `ticket-ids-in-shipped-source` | unverified — prior resolved retained; rule 29 source detector present; whole-language/source acceptance unavailable |
| 2026-11-15 — `constraint-purpose-tokens` | unverified — prior resolved retained; approved abstract/concrete naming and controls; all-name token recount unrun |
| 2026-11-15 — `contract-vintage-identity` | unverified — prior resolved retained; 119-step contract and module vintage IDs inspected; adoption/rollback unrun |
| 2026-11-17 — `orgs-ui-kit-dependency` | resolved — orgs declares `quickscale-ui` in `module.yml` and `pyproject.toml`; rule 39 scans a module's template tree for `{% load qs_ui %}` and requires the dependency; controls reject the old orgs shape and accept the six peers; focused suite and live-tree check ran 2026-11-17 |
| 2026-11-17 — `notifications-template-extension-answer` | resolved — notifications' answer names `templates/quickscale_notifications/`; rule 52 requires the module's project-override path or an explicit template-override/presentation-surface phrase; controls reject sender-only wording and another module's path; focused suite ran 2026-11-17 |
| 2026-11-17 — `spa-retirement-residue` | resolved — the authoring checklist names only `_TEMPLATE_MODULE_URLS`; rule 31 is a retired stub; the manifest comments describe `frontend_resources` as compatibility-only and the blog README lists only current managed files; the core/orgs docstrings and harness comments cite rule 41; the docs-reference guard resolves every rule citation in the **A** documents and refuses the retired identifiers; focused suite and live-tree check ran 2026-11-17 |

The 2026-11-15 rows above are preserved from the prior report. The 2026-11-17 resolution rows within them record supplied focused-suite evidence; this audit did not run those suites.

**2026-11-18 — continuation pass (basis `fbe6bda9`).** All 66 prior IDs are accounted for, and no new ID was added.
- `core-module-name-references`: still-open, and widened by one unlisted site (SA443b, `_cross_database.py`) and one listed site with no ticket (`_purge_barrier.py`). Gap 51 is opened.
- `dr-backup-connection-guard-pairing`: resolved, reverified at source (`resolve_guarded_backup_connection`; `test_dr_engine_connection_guards.py` observed, not run).
- `core-cli-module-knowledge`: accepted; the trigger has not fired.
- The other eleven current resolved items: carried at their last verification. The delta did not touch their anchors' membership, and they were not reopened individually.
- The 50 IDs at `verification: unknown`: unverified, with prior status retained.
- The two superseded IDs: unchanged.

Counts: one open item, one open enforcement gap, and 24 pairs at `runs_sampled: 3`.

**2026-11-19 — continuation pass (basis `f7b918cc`).** All 66 prior IDs are accounted for; one new ID was added (67 total).
- The implementing commits had written these resolutions into this report between runs. Each was reverified at source this pass:
  - `user-manual-plan-section`: resolved. Guard `test_docs_command_parity.py:259-301`; it scans tracked `docs/**/*.md` only, and module READMEs are clean today.
  - `paged-collection-stable-order`: resolved. Guard `test_collection_ordering_contract.py:512-547`; the population re-counted includes billing, which ends on a unique key.
  - `post-redirect-get`: resolved. No peer HTML POST success path renders a page; gap 59 stays open.
  - `module-page-main-landmark`: resolved. No `<main` remains in any module template.
  - `kit-select-accessible-name`: resolved. Multi-line kit calls were not grepped, but the scan covers them.
  - `contract-step-class-runtime-only`: resolved. Every `informational` step predates the clause.
  - `post-commit-send-failure-status`: resolved. crm's `on_commit` only seeds stages, so crm is not a sender.
  - `generator-shadowed-admin-templates`: resolved. Only the 404 and 500 pages remain at the root.
  - `settings-reader-coercion-defaults`: resolved. No peer coercion or copied default was found.
- `core-module-name-references`: still-open, widened by three unlisted path-segment sites; gap 61 opened.
- `module-runtime-step-help-text`: new, open (SA468).
- `dr-backup-connection-guard-pairing`: resolved, carried; the delta touched `dr_engine` (SA470) but not the resolver call sites' guard pairing, which was not re-censused this pass.
- `core-cli-module-knowledge`: accepted; the trigger has not fired.
- The 50 IDs at `verification: unknown`: unverified, prior status retained.
- The two superseded IDs: unchanged.

Counts: two open items, three open enforcement gaps (59–61), one partial pair (`packages/U`).

</details>

</details>
