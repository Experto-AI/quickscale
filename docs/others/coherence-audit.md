# Coherence Audit — Cross-Module Conformance

Audited: `cfdabc79eec80fff55a4337c2942df6d6b80bca3` (v91) · 2026-12-28 · working tree clean (audit output excluded) · visibility unknown · prompt: deep-coherence-audit v5 · passes: 4 · stopping reason: source and counterexample review complete within this run’s evidence budget; historical, deployment and artifact evidence outstanding · run: partial

**Three items need work.** Among active manual steps added after the ownership decision (orders 230–313), eight of 52 that check embedded modules still depend on implementation text. One of those also prescribes the host settings code. The maintainer layout omits two shipped modules. These are contributor costs and ambiguities, not three runtime failures. [Ranked summary](#summary) · [Evidence](#evidence) · [Remaining work](#remaining) · [Reconciliation](#log)

## 1. Orientation and coverage

QuickScale 0.91.0 combines a Python 3.14 CLI and generator, Django 6 runtime, UI kit and twelve embedded modules. The comparison covers source and intended installed paths, native and Compose development, solo and SaaS, and the Railway/PostgreSQL 18 reference service. Django templates, htmx, Alpine and declared React islands coexist. Windows guidance uses WSL. External hosts own their copies. Accounts, contact data, form answers, event records, public media, deployment configuration and recovery archives have distinct consumers. No new retention obligation is assumed.

**Operating profile.** decisions.md:626–645 and roadmap.md D1–D20: one coordinated team, one lifecycle command per project, one web service. Simultaneous users, provider retries, enabled schedules and one interrupted operation count. Refusal with a specific recovery step suffices. Revisit for additional replicas, workers, outside operators or an incident. D10 limits the two current sites to public assets; external retention and deployment settings remain unknown.

**Basis.** 2,398 tracked paths including the prior report; exclude this output from the source under test. No other checkout, dirty file or reusable scratch orientation contributed evidence. Prior basis: `7e89c9ce834b9793c0c585ed185c174fb369e0d9 v91 + SHA-256 manifest 35de76b58d7fd67de514e3b4c45e4215598035bb865b28c948bb0297c65fea42 (§1, excludes audit output)`. The seven prior fingerprints remain in `git show e9038358140a74d2e0f020b5f93919831a1c67c3:docs/others/coherence-audit.md` §1. The pre-merge Compose draft there matters: it is **not** the committed declaration at order 250. Historical companion edits and fixture hashes are not current run results. The partial technical v10 (1e19ee17) and architectural v13 (450391d4) hand-offs were checked as leads, not imported conclusions.

**Change since 7e89c9ce.** 553 commits, 489 net paths including 16 generator templates. Non-merge path touches over that range (bulk edits included): CLI 433, Core 295, modules 153, scripts 136, devtools 9, UI 7. These count edits, not impact. Applying the contract: new seal proofs, three managed build checks, Blog import under the shared API base, shared public URL construction, and mandatory browser launch on both hosted calls. Breaking the intended evidence convention before its guard activated: additional grandfathered Forms and Listings predicates. The ten-entry maintainer layout predates this delta. Administrative changes unrelated to member behavior do not establish drift. Root dependency and lock changes do not prove an installed version.

**Final input check.** The checkout advanced from `e90383581` during review. All 12 QST71 paths were compared: the workflow, Makefile, two unit-runner files, six CLI test files, publication guide and changelog. Validation M/N, release U and adoption R were refreshed at `cfdabc79e`; the other 46 units retain their unchanged comparison basis in the index. No product, roster, predicate or prior report changed. The six test edits add timeout markers, not new acceptance results. The release guide now distinguishes a provisioned root interpreter from an environment missing smoke dependencies (publish_procedure.md:930–935).

**Method.** `git ls-files`, source searches, isolated syntax and safe data parsing, `git show` and committed diffs; no repository code, tests, builds, hooks, migrations, services or generators executed. Four parallel inventories (modules/HTTP, commands, UI, validation/release), then four fresh checks (adoption, layout, earlier CLI and UI evidence). Read-only workers returned inline receipts; the lead retained the scratch ledgers and judged the cards. Default worker routing; exact reasoning-effort parity not independently observable. No external search. Source references below identify intended behavior, not a passed run.

Blog is a useful copy source for authenticated publication and import; Forms retention for scheduled commands. Neither defines the policy. Python 3.14 only (`pyproject.toml:6`); the generated runtime pins are in C/generator/runtime_pins.py. Direct upgrades start at migrated 0.90.0 (D14); D19 defers the remaining upgrade findings, not the compatibility obligation. D20 adds the optional canonical origin. The next module, N5 rename and second provider are review triggers.

**Reading key.** C = `quickscale_core/src/quickscale_core`, CLI = `quickscale_cli/src/quickscale_cli`, K = CLI/commands, CT and KT = the respective package test roots, T = C/generator/templates, Theme = T/themes/showcase_react, U = `quickscale_ui/src/quickscale_ui`, S = scripts, W = .github/workflows. MC denotes module_conventions.md for rules and S/module_conventions for code. Unqualified guides live under docs/technical. Each module name denotes quickscale_modules/NAME for manifest, tests and README, src/quickscale_modules_NAME for code and templates/quickscale_NAME for module HTML. Django command filenames are quickscale_NAME_ACTION.py within management/commands. V = C/data/contract_steps/0.91.0.yml. A number prefixed with “order” is a declaration order, not a line.

### Population register

| Population | Discovery | Inspected / total | Context |
|---|---|---|---|
| modules | Shipped module manifests | 12/12 | Twelve module.yml files, Poetry paths and release catalog agree. Wheel copies are build products. |
| cli | Registered Click command tree | 22/22 | Root, deploy, dr and 19 registered leaves. |
| django-commands | Django management command subclasses | 19/19 | Public Command subclasses. Excludes support modules and Django built-ins. |
| http | Module HTTP and operation families | 12/12 | Shared module roster with 47 ordinary JSON identities, two signed ingress routes and one CSV. |
| ui | Shipped UI module declarations | 12/12 | 12 UI declarations and 83 module templates. Theme and kit are consumers. |
| generated | Tracked core generator template sources | 93/93 | Tracked template tree, including the excluded theme README. |
| deployment | Supported production cache contexts | 2/2 | Two production cache selections. |
| validation | Full validation execution contexts | 4/4 | Local serial and parallel, hosted branch and tag. 26 gates and 17 workspace members outside root. |
| release | Coordinated build entry points | 6/6 | Coordinated build stations. Two staging paths plus the production-only exception. |
| adoption | C/data/contract_steps/*.yml project steps by global order, four module vintages counted separately | 314/314 | Project declaration IDs. Four module vintages counted separately. |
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

The 50 prior units below cover A–V by role, not a Cartesian product. A letter in the first three state columns is active. Unlisted pairs belong to other roles, e.g. module endpoints are under HTTP, not a second API inventory under modules. No unassessed or repeat-sampled unit. Changed comparisons were reopened; even the unchanged host example and inert scopes were checked again this run. **Six complete, 40 partial, one blocked, three inert.** Inspection counts mean roster coverage; the last column of each evidence table and §10 bound behavior. A partial run is not a clean bill of health.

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

One JSON-compatible YAML mapping. Historical member lists and older rule coordinates describe original intake; `members_affected` is the current migration set. `confirmed` on a retained closure means prior acceptance plus a current source check, not a fresh execution. Proposed guards have not run. `coverage` is the continuation queue.

```yaml
{
  "schema": "coherence-audit/v3",
  "prompt": "deep-coherence-audit/v5",
  "run": "partial",
  "audited": "cfdabc79eec80fff55a4337c2942df6d6b80bca3",
  "snapshot_basis": "cfdabc79eec80fff55a4337c2942df6d6b80bca3 v91 clean tracked source, report excluded; QST71 delta from e90383581 and prior dirty inputs described in §1",
  "populations": [
    {"id": "modules", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped module manifests", "skipped": 0},
    {"id": "cli", "size": 22, "inspected": 22, "unknown": 0, "discovery": "Registered Click command tree", "skipped": 0},
    {"id": "django-commands", "size": 19, "inspected": 19, "unknown": 0, "discovery": "Django management command subclasses", "skipped": 0},
    {"id": "http", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Module HTTP and operation families", "skipped": 0},
    {"id": "ui", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped UI module declarations", "skipped": 0},
    {"id": "generated", "size": 93, "inspected": 93, "unknown": 0, "discovery": "Tracked core generator template sources", "skipped": 0},
    {"id": "deployment", "size": 2, "inspected": 2, "unknown": 0, "discovery": "Supported production cache contexts", "skipped": 0},
    {"id": "validation", "size": 4, "inspected": 4, "unknown": 0, "discovery": "Full validation execution contexts", "skipped": 0},
    {"id": "release", "size": 6, "inspected": 6, "unknown": 0, "discovery": "Coordinated build entry points", "skipped": 0},
    {"id": "adoption", "size": 314, "inspected": 314, "unknown": 0, "discovery": "C/data/contract_steps/*.yml project steps by global order, four module vintages counted separately", "skipped": 0},
    {"id": "host-example", "size": 1, "inspected": 1, "unknown": 0, "discovery": "Reusable host extension example", "skipped": 0}
  ],
  "historical_populations": ["authoring-guides", "cli-commands", "commands", "docs-content", "dr-backup-connection-consumers", "generator-templates", "inbound-webhooks", "json-collections", "kit-consuming-modules", "manifest-wiring-fields", "module-page-bases", "org-page-shells", "organization-creation-transports", "post-commit-senders", "project-contract-steps", "readonly-admin-classes", "retirement-surfaces", "saas-selection-ui", "scripts-gates", "template-declaring-modules", "tenant-admin-classes", "tenant-isolation-suites", "tenant-models", "test-settings", "theme"],
  "coverage": [
    {"population": "modules", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "modules", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Derived options and override/boot combinations."},
    {"population": "modules", "aspect": "C", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Dynamic imports, late host extensions and independent providers."},
    {"population": "modules", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Argument and failure compatibility for the remaining exported operations and external callers."},
    {"population": "modules", "aspect": "G", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Historical migrations, deletion and relationship invariants beyond user links."},
    {"population": "modules", "aspect": "L", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "modules", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Per-rule controls, actual database roles and mandatory branch settings."},
    {"population": "modules", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Remaining prose, references and independent host prerequisites."},
    {"population": "modules", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Older package combinations, removal and retained data in actual sites."},
    {"population": "modules", "aspect": "S", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "External retries, interrupted callbacks, queued delivery and cancellation after commit."},
    {"population": "modules", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Remaining resources, deadlines, shutdown and process recovery."},
    {"population": "modules", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Copies in exports, restores, clients and external providers."},
    {"population": "cli", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "cli", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Full report schemas, compatibility, backend combinations and streaming."},
    {"population": "cli", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Installed provider and operator-role matrix."},
    {"population": "cli", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Signals and untraced operational exits."},
    {"population": "cli", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Remaining streams, provider logging and dashboard consumers."},
    {"population": "cli", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Unscanned generated and third-party examples. See modules O for add recipes."},
    {"population": "cli", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Old ledgers, all historical upgrades and full replay."},
    {"population": "cli", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Long-running child cleanup, deadline and cancellation matrix."},
    {"population": "django-commands", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Preview side effects and exceptional outcomes beyond the inspected paths."},
    {"population": "http", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Per-action effective permissions across host overrides."},
    {"population": "http", "aspect": "F", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Other write paths, rollback and lost acknowledgements."},
    {"population": "http", "aspect": "H", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Remaining size, negotiation and error variants."},
    {"population": "http", "aspect": "I", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "SDK/proxy defaults, total budgets and external behavior."},
    {"population": "http", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Other event names, field meanings, production queries and alerting."},
    {"population": "http", "aspect": "S", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Real redelivery, late correlation and cross-event ordering."},
    {"population": "http", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Actual SDK timeouts, worker drain and overload."},
    {"population": "http", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Third-party deletion, exported data and recovery copies."},
    {"population": "ui", "aspect": "A", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "All third-party includes and custom overrides."},
    {"population": "ui", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "All data-backed routes, keyboard, focus and browser execution."},
    {"population": "ui", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Other UI instructions and old project copies."},
    {"population": "ui", "aspect": "P", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Complete assistive navigation, custom clients, stale responses and host templates."},
    {"population": "ui", "aspect": "Q", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Formatting matrix, locale overrides and future multilingual scope."},
    {"population": "ui", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Actual downstream versions, optional apps and copied template changes."},
    {"population": "generated", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "generated", "aspect": "L", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "All emitted combinations and historical outputs."},
    {"population": "generated", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Remaining guide claims, links and copied instructions."},
    {"population": "generated", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Older consumers, locks and installed artifacts."},
    {"population": "generated", "aspect": "U", "activation": "active", "coverage": "blocked", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Need same-revision 0.91 wheel inventory, install evidence and output comparison; 0.90 distributions excluded."},
    {"population": "deployment", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "External environment precedence, overrides and rollback."},
    {"population": "deployment", "aspect": "T", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "validation", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "cfdabc79eec80fff55a4337c2942df6d6b80bca3", "note": "Hosted results, OS/tool matrix and full behavioral controls."},
    {"population": "validation", "aspect": "N", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "cfdabc79eec80fff55a4337c2942df6d6b80bca3", "note": "Branch requirements, selected runs and exemptions outside the observed projection."},
    {"population": "release", "aspect": "U", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "cfdabc79eec80fff55a4337c2942df6d6b80bca3", "note": "Remote approvals, produced distributions, index verification and promotion records."},
    {"population": "adoption", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "cfdabc79eec80fff55a4337c2942df6d6b80bca3", "note": "Per-target semantic sufficiency and downstream state replay."},
    {"population": "host-example", "aspect": "O", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "note": "Bounded to the source contract in §4."},
    {"population": "host-example", "aspect": "U", "activation": "inert", "reason": "Example only, no release artifact.", "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "runs_sampled": 0},
    {"population": "deployment", "aspect": "P", "activation": "inert", "reason": "Cache choices expose no independent UI.", "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "runs_sampled": 0},
    {"population": "release", "aspect": "Q", "activation": "inert", "reason": "Build stations have no localized presentation contract.", "last_basis": "e9038358140a74d2e0f020b5f93919831a1c67c3", "runs_sampled": 0}
  ],
  "items": [
    {"id": "manual-testpypi-candidate", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Roadmap D6, publish_procedure.md 132–163,905–911", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "confidence": "high", "gap": 80, "historical_members": ["manual test/full"]},
    {"id": "railway-submission-outcome", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Roadmap D13, implementation_contract.md 159–164", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST35 makes a lost submission acknowledgement an unknown outcome on both Railway submitters: the standalone deploy fails before variable readback or any success summary, the apply step returns the same diagnostic while keeping its recorded submission marker, neither retries automatically, and an acknowledged detached submission still completes; controls in the CLI deployment tests and the core finalize-step tests", "confidence": "high", "gap": 81},
    {"id": "command-failure-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Module Conventions 17, user_manual.md 719", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-04", "last_verified": "2026-12-28", "verification_basis": "QST39 maps a non-dry-run partial media result to command failure on both operator entry points: the Django command emits its one JSON report, then raises CommandError naming the missing paths and the target destination to inspect for already copied files, and CLI execute exits nonzero after its one JSON report; complete copies and dry-run previews succeed; controls in backups test_dr_management_commands.py and CLI test_dr_commands.py feed the same missing-live-file result to both", "confidence": "high", "gap": 82, "historical_members": ["quickscale_backups_sync_media"]},
    {"id": "orgs-manual-route-mount", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["collision", "defect"], "members_affected": [], "rule_ref": "Module Conventions 7, lines 192–200", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST57 mounts orgs at orgs/ in the Auth manual example in both modes and the module-guide parity guard rejects a root orgs mount; hosts that copied the root mount move the prefix to orgs/ so the project home resolves at / and the organization index at /orgs/", "confidence": "high", "gap": 83, "historical_members": ["auth README"]},
    {"id": "blog-taxonomy-linkability", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST44 renders blank-slug categories and tags as unlinked text on blog cards and detail pages and omits them, and blank-slug posts, from the sitemap, retaining every valid link; controls in blog test_views.py and test_sitemap.py exercise both label kinds with valid and blank slugs", "confidence": "high", "gap": 84, "historical_members": ["blog detail", "blog sitemap"]},
    {"id": "forms-answerable-definitions", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST43 makes every active required field admit an answer on the stock page: the inline edits options, model validation refuses an active required select/radio (and a checkbox declaring option values) with no non-blank option value, and the stock editor refuses an active required hidden field while drafts, optional fields, boolean false and host-supplied hidden values stay valid; controls in test_admin.py TestFormFieldInlineAnswerability and test_scalar_field_contract.py TestAnswerableDefinitions/TestStockPageAnswerableTypes", "confidence": "high", "gap": 85, "historical_members": ["forms required select", "forms required radio", "forms required hidden"]},
    {"id": "forms-number-step", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST43 renders Forms number inputs with step=\"any\" only, leaving the Listings currency steps unchanged, so Chromium submits -3.5 and 2 from blank with no step mismatch and out-of-range fractions still fail the service bounds; controls in test_scalar_field_contract.py TestNumberStepRendering/TestBrowserNumberSubmission", "confidence": "high", "gap": 86, "historical_members": ["forms number"]},
    {"id": "railway-link-discovery", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "D", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST52 makes apply read the same live provider status at the actual output path as standalone deploy, at intent binding, step-14 execution, ambiguous-submission recovery and partial-embed cleanup, separating a confirmed unlinked report from an unknown read; a stale marker alone never submits, and offline, changed-target and prior-ambiguous states stop without submitting, with simulated status-matrix controls in the railway utils, deploy-recovery and apply-command suites", "confidence": "high", "gap": 87, "historical_members": ["apply"]},
    {"id": "module-plan-add-examples", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST57 corrects the Auth, Blog and Listings recipes to the in-project named positional and documents the bare picker, aligns decisions.md with the dual form, and extends the docs parity guard to tracked module recipes and inline examples, rejecting extra slugs and the equals form while accepting the picker and the fresh wizard slug", "confidence": "high", "gap": 88, "historical_members": ["auth", "blog", "listings"]},
    {"id": "manual-release-test-environment", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Root environment policy and workspace_packages.py 231–246", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "confidence": "medium", "gap": 89, "historical_members": ["quickscale_core", "quickscale_cli"]},
    {"id": "adoption-embedded-source-checks", "kind": "rule-violation", "status": "decided", "verification": "confirmed", "aspect": "R", "population": "adoption", "cost": ["tax", "ambiguity"], "members_affected": ["billing-settings-snapshot-direct-reads", "posthog-csp-from-configured-host", "blog-native-taxonomy-navigation", "forms-signed-time-token-screening", "forms-answerable-fields", "listings-routable-slugs-filter-head", "listings-clear-controls-kit-rendered", "listings-clear-controls-quote-safe"], "note": "Orders 234,244,247,249,252,255,258,259. Marked-target refusal exists. Historical set is intake only, not the current denominator.", "rule_ref": "decisions-upgrades.md:68–82; roadmap.md D19, 469–473,523", "check": {"kind": "successor-acceptance", "state": "proposed", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "confidence": "high", "gap": 90, "historical_members": ["social-public-page-metadata", "notifications-off-retains-provider-settings", "analytics-settings-snapshot-direct-reads", "backups-policy-snapshot-direct-reads", "billing-settings-snapshot-direct-reads", "notifications-settings-snapshot-direct-reads", "notifications-zero-send-is-delivery-failure", "analytics-dashboard-staff-only-access", "orgs-site-wide-paths-skip-tenant-resolution", "backups-catalog-maintenance-boundary", "backups-restore-claim-ownership-v2", "posthog-csp-from-configured-host", "backups-catalog-maintenance-retention", "blog-native-taxonomy-navigation", "forms-public-page-metadata", "forms-signed-time-token-screening"]},
    {"id": "release-browser-required", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "validation", "cost": ["ambiguity"], "members_affected": [], "rule_ref": "validation_policy.md 33,399–418,433–444", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST55 sets the required-browser flag on the shared verify.yml E2E step both hosted callers use, matching the local release wrapper, and removes the literal-tilde browsers-path override so both installs share Playwright's resolved default location; simulated launch failure after a successful install fails the runner before any lane, a working launch passes, and an optional local run still warns and continues; pin controls in scripts/test_ci_github.py trace both callers and the local wrapper", "confidence": "high", "gap": 91},
    {"id": "listings-filter-stale-head", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST45 carries the listings head state (title, canonical, noindex) and filter values in the enhanced results fragment and the kit script applies them after a successful swap or history restore, so filtering, clearing and back/forward match a direct load without a reload while denied or failed requests leave URL, results, head and form untouched; controls in listings test_views.py, quickscale_ui test_htmx.py and the generated public-pages browser spec", "confidence": "high", "gap": 92, "historical_members": ["listings"]},
    {"id": "listings-filter-domain", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST45 removes Sold from the public status choices so only All and Published are offered within the published-only base queryset, and an old ?status=sold URL answers empty; controls in listings test_views.py and the generated public-pages browser spec", "confidence": "high", "gap": 93, "historical_members": ["listings status"]},
    {"id": "adoption-project-policy-checks", "kind": "rule-violation", "status": "decided", "verification": "confirmed", "aspect": "R", "population": "adoption", "cost": ["tax", "ambiguity"], "members_affected": ["posthog-csp-from-configured-host"], "rule_ref": "decisions-upgrades.md:68–82; roadmap.md D19, 469–473,523", "check": {"kind": "successor-acceptance", "state": "proposed", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "confidence": "high", "gap": 94, "historical_members": ["frontend-whole-output-copy", "posthog-csp-from-configured-host", "compose-frontend-confirm-modules-purge"], "note": "Order 244 only. Order 240 superseded; the old dirty Compose draft was not shipped. Host interface markers are distinguished from policy statements."},
    {"id": "railway-domain-summary", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST35 conditions the public-domain summary bullet on the confirmed domain URL, reports an unavailable domain with manual generation guidance instead of a generated claim, and keeps the database-link bullet on its own result across all four combinations; controls in TestRemainingHelpers in the extended deployment tests", "confidence": "high", "gap": 95},
    {"id": "module-migration-guidance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "decisions.md 455–498", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST57 gives Auth and Blog troubleshooting the scoped schema-role launcher form (cross-linked from Blog troubleshooting to the launcher contract) and the manual recipes in the five guides the launcher form; the parity guard rejects a bare manage.py migrate span in module guides", "confidence": "high", "gap": 96, "historical_members": ["auth troubleshooting", "blog troubleshooting"]},
    {"id": "settings-reader-coercion-defaults", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["tax", "ambiguity"], "members_affected": [], "rule_ref": "Module Conventions 3, lines 87–105", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-18", "last_verified": "2026-12-28", "verification_basis": "QST92 removes the module allowlist; Rule 3 reports all 22 original wrappers on the audit basis and none on the current corpus, and rejects wrapped reads but accepts direct reads in a newly discovered module; tuple-copy and Rule 42 snapshot controls stay green", "confidence": "high", "gap": 52, "regressed": true},
    {"id": "manual-orgs-prerequisites", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["tax", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST57 names quickscale_modules_orgs in the CRM and Forms manual INSTALLED_APPS recipes (Forms also names analytics and notifications) against each manifest's required_modules; the parity guard rejects a manual app list that omits a required app", "confidence": "high", "gap": 97, "historical_members": ["crm", "forms"]},
    {"id": "module-discovery-count-consumers", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "modules", "cost": ["tax"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST56 removes the second twelve-module count from provision_ci_postgres.sh so provisioning follows the validated discovery roster (an approved extra member is accepted), gives version_tool.sh the same empty, unsafe, duplicate and unsorted rejection, and leaves missing-entry rejection with the discovery shim's catalog validation; controls in test_provision_ci_postgres.py and test_version_tool.py exercise the extra member and the malformed inventories", "confidence": "high", "gap": 98, "historical_members": ["provision_ci_postgres.sh"]},
    {"id": "command-off-refusal-and-atomic", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["tax"], "members_affected": [], "rule_ref": "Module Conventions 17, lines 473–481", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-10-16", "last_verified": "2026-12-28", "verification_basis": "QST60 moves the provider-present operator read scope into the storage command's sibling support module, which owns the transaction, and extends the rule 17 guard to scan the whole public command file, rejecting a hidden helper transaction while accepting the delegated scope; provider-absent reads, the exactly-one-provider refusal, switched-off and hook-less provider failures and the inventory output are unchanged, and the changed storage module carries a sealed-module adoption step; controls in storage test_media_inventory.py and scripts/tests_module_conventions/test_package.py", "confidence": "high", "gap": 99, "historical_members": ["quickscale_storage_media_inventory"]},
    {"id": "vintage-check-discovery", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax", "ambiguity"], "members_affected": [], "rule_ref": "Roadmap QST19, gate_registry.json 348–356", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST68 removes the hosted/total counts and the hosted vintage enumeration from both guides so membership links to the registry-generated roster; QST19 restores the hosted and publish contexts locally, with the hosted run record following the operator-gated push; controls in test_gate_parity.py derive membership from the registry and reject a hosted claim for a non-hosted gate, a stated job total, or a serial suite expansion while accepting the roster row as projected and the target link", "confidence": "high", "gap": 100, "historical_members": ["scripts README", "validation policy"]},
    {"id": "hosted-harness-repeat", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST56 removes the two standalone harness steps from the hosted test job and their local-coverage mappings, so the three scripts harness suites run once through the check-gate-suites job the test job already needs in both hosted and publish contexts while the focused Make targets remain standalone entrypoints; controls in test_ci_github.py pin the needs membership and reject a second hosted collection", "confidence": "high", "gap": 101, "historical_members": ["hosted branch", "tag publish"]},
    {"id": "gate-suite-reproduction", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["tax", "ambiguity"], "members_affected": [], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-18", "last_verified": "2026-12-28", "verification_basis": "QST68 replaces the exact serial expansions in both guides with the owning make check-gate-suites target, whose Makefile recipe owns the -n auto --dist loadfile arguments; controls in test_gate_parity.py reject a serial scripts-suite expansion lacking workers/loadfile and accept the target link or the flags-bearing expansion", "confidence": "high", "gap": 102, "historical_members": ["scripts README", "validation policy"]},
    {"id": "cli-update-journal-check-at-operation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "cli", "cost": ["defect"], "rule_ref": "Plan/Apply Contract, update journal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-dr-execute-failure-exit", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": "Implementation Contract, exit status", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "forms-option-checkbox-single-value", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-local-schema-migration-role", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "tax"], "rule_ref": "Decisions, One-Shot Command-Env Contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "orgs-promotion-atomicity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["defect"], "rule_ref": "Module Conventions rule 17", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "production-readiness-predeploy-cache", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "deployment", "cost": ["defect", "ambiguity"], "rule_ref": "Generated Operations and Railway readiness wording", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "billing-dashboard-subscription-actions", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "starter-auth-links-by-route", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "tax"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "api-nested-note-object-validation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "billing-webhook-retry-error-class", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect", "ambiguity"], "rule_ref": "Module Conventions rule 26", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "coverage-policy-context-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect", "ambiguity"], "rule_ref": "Validation Policy, coverage thresholds", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "rendered-frontend-lint-publish-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect"], "rule_ref": "Release Gates Policy, full publish coverage", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "scoped-module-test-profile", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "validation", "cost": ["defect", "ambiguity"], "rule_ref": "Validation Policy module integration criteria", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-apply-docker-migration-phase", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": "Apply startup and migration step contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "dynamic-island-output-ownership", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "L", "population": "generated", "cost": ["defect", "ambiguity"], "rule_ref": "Generated File Ownership inventory", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "public-page-seo-head", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "rule_ref": "Design System, Pages and SEO", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "forms-configurable-fields-accessible-feedback", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "rule_ref": "Design System accessibility", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "blog-taxonomy-navigation-head", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "analytics-request-policy-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "http", "cost": ["defect"], "rule_ref": "Documented request analytics policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "extension-example-registration-idempotence", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "host-example", "cost": ["defect"], "rule_ref": "Project extension example registration instructions", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "auth-single-allauth-mount", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "ui", "cost": ["collision", "tax"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "release-testpypi-promotion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["ambiguity", "tax"], "rule_ref": "Publish Procedure phase 6", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "workspace-static-roster-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "rule_ref": "Gate registry and workspace package scope", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "core-module-name-references", "kind": "rule-violation", "status": "accepted", "verification": "confirmed", "aspect": "C", "population": "modules", "cost": ["ambiguity", "tax"], "rule_ref": "MC 37; roadmap.md:143,459,505 (SA478)", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "first_seen": "2026-11-17", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "module-enabled-switch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["ambiguity"], "rule_ref": "Module Conventions rule 1", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": null, "last_verified": "2026-12-28", "reopened": true, "members_affected": [], "handoff": []},
    {"id": "cli-compose-target-identity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "cli", "cost": ["defect", "ambiguity"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "module-json-action-input-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["ambiguity"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-development-child-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["ambiguity"], "rule_ref": "Implementation Contract, exit codes", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-container-failure-diagnostics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "cli", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "cli-remove-keep-data-option-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "cli", "cost": ["ambiguity", "tax"], "rule_ref": "Implementation Contract module removal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "starter-rendering-guides-current", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "O", "population": "ui", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-18", "members_affected": [], "handoff": [], "verification_limit": "Current prose agrees; no bound guide-parity control or named review evidence recovered. SA560 disposition retained."},
    {"id": "forms-required-control-semantics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["ambiguity", "tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "module-snapshot-scalar-coercion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["tax"], "rule_ref": "Module Conventions rules 3 and 42", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "coordinated-release-build-roster", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "rule_ref": "Gate registry coordinates membership and order", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "release-wheel-dependency-rewrite-parity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "generated-lockstep-floor-release-patch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "population": "generated", "cost": ["ambiguity", "tax"], "rule_ref": "Publish Procedure version integrity", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "root-poetry-venv-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "rule_ref": "Development guide root environment policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "orgs-view-as-kit-controls", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["tax"], "rule_ref": "Design System template and style policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "forms-admin-anonymous-status-documentation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["ambiguity", "tax"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "generated-package-tests-namespace", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "generated", "cost": ["collision", "defect"], "rule_ref": "Generator destination ownership and reserved stems", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "first_seen": "2026-11-20", "last_verified": "2026-12-28", "members_affected": [], "handoff": []},
    {"id": "user-manual-plan-section", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["defect", "ambiguity"], "population": "docs-content", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": null, "check": {"kind": "docs-parity", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "paged-collection-stable-order", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["defect"], "population": "json-collections", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": "module_conventions.md:244-256 (rule 9)", "check": {"kind": "structural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "post-redirect-get", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "modules", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": null, "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-page-main-landmark", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "open-world"}, "members_affected": [], "handoff": []},
    {"id": "kit-select-accessible-name", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "contract-step-class-runtime-only", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": "project_contract.yml header (class definitions and the runtime-adoption clause)", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "post-commit-send-failure-status", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "F", "cost": ["ambiguity"], "population": "post-commit-senders", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": "decisions.md:687-693 (post-commit sender failure policy and public forms exception)", "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "generator-shadowed-admin-templates", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "L", "cost": ["tax"], "population": "generator-templates", "first_seen": "2026-11-18", "last_verified": "2026-12-28", "rule_ref": null, "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "dr-backup-connection-guard-pairing", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "B", "cost": ["defect", "ambiguity"], "population": "dr-backup-connection-consumers", "first_seen": "2026-11-17", "last_verified": "2026-12-28", "rule_ref": "module_architecture.md:149-153 (capture and restore; the post-restore target reuses the guarded connection)", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-runtime-step-help-text", "kind": "rule-violation", "status": "superseded", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-19", "last_verified": "2026-12-28", "rule_ref": "project_contract.yml:219; scripts/_vintage_classes.py runtime_adoption_since", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "scope_evidence": "SA468 predates SA463 activation", "members_affected": [], "handoff": []},
    {"id": "view-as-banner-coverage", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "E", "cost": ["defect", "ambiguity"], "population": "org-page-shells", "first_seen": "2026-11-15", "last_verified": "2026-12-28", "rule_ref": "decisions.md:807-811; organizations.md:667", "check": {"kind": "conformance", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "orgs-ui-kit-dependency", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "C", "cost": ["defect", "tax"], "population": "kit-consuming-modules", "first_seen": "2026-11-15", "last_verified": "2026-12-28", "rule_ref": "module_conventions.md:777-786; module_architecture.md:209", "check": {"kind": "dependency", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "manifest-declared-surface", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "L", "cost": ["tax", "ambiguity"], "population": "manifest-wiring-fields", "first_seen": "2026-10-13", "last_verified": "2026-11-17", "rule_ref": "module_architecture.md:376-385; module_conventions.md:818-820", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": null, "handoff": [], "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "spa-retirement-residue", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "retirement-surfaces", "first_seen": "2026-11-15", "last_verified": "2026-12-28", "rule_ref": "module-extension.md:764-771; module_conventions.md:818-820; module_architecture.md:376-385", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "notifications-template-extension-answer", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "template-declaring-modules", "first_seen": "2026-11-15", "last_verified": "2026-12-28", "rule_ref": "module_conventions.md:951-965; module-extension.md:498-500", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "deploy-cancellation-exit-code", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "cost": ["defect", "ambiguity"], "population": "cli-commands", "first_seen": "2026-11-03", "last_verified": "2026-12-28", "rule_ref": "commands/interaction.py:10-18; user_manual.md:567", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "publish-context-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "cost": ["tax", "ambiguity"], "population": "scripts-gates", "first_seen": "2026-11-04", "last_verified": "2026-12-28", "rule_ref": "release_gates_policy.md:101-115", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "http-api-shape", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["tax", "ambiguity"], "population": "json-collections", "first_seen": "2026-09-26", "last_verified": "2026-12-28", "rule_ref": "module_conventions.md rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "saas-workspace-selection-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["tax", "ambiguity"], "population": "saas-selection-ui", "first_seen": "2026-11-04", "last_verified": "2026-12-28", "rule_ref": "decisions.md:162-174,705", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "saas-organization-creation-cardinality", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "D", "cost": ["defect", "ambiguity"], "population": "organization-creation-transports", "first_seen": "2026-11-04", "last_verified": "2026-12-28", "rule_ref": "decisions.md:164; organizations.md:155", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "module-manifest-absence-guidance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "authoring-guides", "first_seen": "2026-11-04", "last_verified": "2026-12-28", "rule_ref": "module_architecture.md:214; module-extension.md:857-870", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "members_affected": [], "handoff": []},
    {"id": "core-cli-module-knowledge", "kind": "drift", "status": "accepted", "verification": "confirmed", "aspect": "C", "cost": ["tax"], "population": "modules", "first_seen": "2026-10-08", "last_verified": "2026-12-28", "rule_ref": "2026-10-13 acceptance retained; current module_conventions.md rule 37", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "revisit_trigger": "thirteenth module or new module-named apply step", "members_affected": [], "handoff": []},
    {"id": "theme-retired-error-shapes", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-12-28", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
    {"id": "theme-request-paths", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-12-28", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "members_affected": [], "handoff": []},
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
    {"id": "contract-vintage-identity", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "members_affected": null, "handoff": [], "check": {"kind": "historical", "state": "unknown", "model": "unknown"}, "rule_ref": null, "verification_limit": "Historical acceptance evidence unbound. See §12."},
    {"id": "maintainer-module-roster", "kind": "drift", "status": "open", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["tax", "ambiguity"], "members_affected": ["billing", "orgs"], "rule_ref": null, "check": {"kind": "guide-parity", "state": "proposed", "model": "contract-based"}, "handoff": [], "first_seen": "2026-12-28", "last_verified": "2026-12-28", "confidence": "high", "gap": 103}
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
    {"id": 102, "state": "closed", "linked_item": "gate-suite-reproduction", "title": "Publish the actual suite invocation", "evidence": "observed-in-source", "remedy": "implemented", "note": "QST68 links reproduction to the owning make check-gate-suites target in both guides; the parity controls reject a serial expansion lacking workers/loadfile and accept the target link or the flags-bearing expansion"},
    {"id": 103, "state": "open", "linked_item": "maintainer-module-roster", "title": "Keep current layout inventory aligned with discovery", "evidence": "observed-in-source", "remedy": "proposed"}
  ],
  "counts": {"unique_confirmed_needing_work": 3, "cost_classes": {"defect": 0, "ambiguity": 3, "collision": 0, "tax": 3}, "prior_ids": 135, "prior_unverified": 49, "open_enforcement_gaps": 3, "coverage": {"complete": 6, "partial": 40, "blocked": 1, "inert": 3}}
}
```

<a id="summary"></a>

## 3. Summary table

**3 unique confirmed items needing work** · 3 tax · 3 ambiguity · 0 defect · 0 collision. Classes overlap. Three open enforcement gaps. No unjudged card counted. Of 135 prior IDs, 49 retain resolved status with unknown verification; 79 other resolutions, two acceptances and three supersessions are separate from the two continuing decisions.

| Rank and ID | Kind | Aspect / population | Cost | Affected / applicable | Status | Verification / coverage |
|---|---|---|---|---|---|---|
| 1 · [adoption-embedded-source-checks](#adoption-embedded-source-checks) | rule-violation | [R / adoption](#adoption-r) | tax, ambiguity | 8/52 embed checks | decided | confirmed high / partial |
| 2 · [adoption-project-policy-checks](#adoption-project-policy-checks) | rule-violation | [R / adoption](#adoption-r) | tax, ambiguity | 1/7 host checks | decided | confirmed high / partial |
| 3 · [maintainer-module-roster](#maintainer-module-roster) | drift | [O / modules](#modules-o) | tax, ambiguity | 2/12 module entries | open | confirmed high / partial |

The first rule affects five module families across eight independently recorded obligations, compared with one settings integration and a guide lookup. It ranks first for recurring release and upgrade work, not an assumed outage. The two adoption sets intersect at order 244. No observed deadline or additional pending finding changes that ordering.

<a id="evidence"></a>

## 4. Aspect sections

Each row below records a source observation. The member tables supply shared denominators. A dash in a source cell means absent in that column. Role exclusions are not applicable. Remaining evidence is unknown. All references are relative to the declared snapshot.

### Member evidence

Settings count mutable django_setting entries in module.yml. Registration and data columns give apps.py lines. Exports give services.py __all__ line and size. Models count effective concrete types from models.py. Extension surfaces exclude settings. Callback anchors are module Python files.

| Module | Settings / registration | Required modules | Exports line / size | Models | Other extensions | Data declaration / handler | on_commit |
|---|---|---|---|---|---|---|---|
| analytics | 7/62 | - | 338/11 | 0 | templates | -/- | - |
| auth | 4/167 | orgs | 30/2 | 1 | templates | 82/73 | - |
| backups | 13/77 | - | 149/44 | 3 | - | 22/- | _restore_dispatch:210 _admin_artifact:695 |
| billing | 8/413 | orgs | 157/32 | 7 | templates | 159/150 | - |
| blog | 8/183 | orgs storage | 60/4 | 5 | templates base_classes | 102/93 | _anonymization:51 |
| crm | 9/88 | orgs | 48/34 | 7 | templates base_classes | 28/- | receivers:29 |
| forms | 10/105 | analytics notifications orgs | 135/17 | 4 | templates | 28/- | services:530 _email:78 |
| listings | 3/79 | orgs storage | 45/3 | 1 | templates base_classes | 58/- | - |
| notifications | 12/179 | - | 64/22 | 4 | templates extension_class | 80/50 | services:147 |
| orgs | 5/324 | auth notifications | 753/38 | 6 | templates base_classes signals | -/248 | services:719 _purge_support:146 management/commands/quickscale_orgs_purge_organization:381 |
| social | 8/35 | orgs | 583/10 | 2 | - | -/- | models:161 |
| storage | 11/26 | - | 49/19 | 0 | - | -/- | - |

The service lists contain 236 names in total, including the twelve `is_enabled` projections. They are module-scoped. The second Billing capability, `account_deletion_handlers` (apps.py:325), is not a sixth `anonymize_handlers` registration.

Rule 37: MC/rules_identity.py:332–501 declares 15 string-site exceptions (three Backups state paths plus twelve explicit file/name pairs). These are permissions, **not** a count of current matches. The allowed state paths are `dr_engine/_lock.py`, `_purge_authority_journal.py` and `purge_records.py`. See §8 for their retirement conditions.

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

Seven direct-load examples: project home (T/project_name/views.py.j2:31), Billing pricing and Forms public page (views.py:666 and :607,658 respectively), Social active/paused and Auth utility pages (respective tests/test_page_metadata.py), Blog and Listings list SEO (views.py:327–334 and :218–239). U/templatetags/_shell.py:51–84 consumes the metadata. These sources do not prove enhanced navigation.

| HTTP family | Ordinary JSON + special | Source policy | Collections | Module anchors |
|---|---|---|---|---|
| Billing | 9 + 1 signed | 8 owner, plans public | plans and transactions 2 | urls.py:48–92,143–147, views.py:225–282,421–437, adapter.py:38–54 |
| Blog | 3 | 3 member, media uses multipart | 0 | urls.py:31–33 views.py:158–267 |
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

**Adoption identity.** C/manifest/loader.py:372–420 and loader_contract_steps.py:141ff assemble split release files. All 314 project orders are unique and contiguous (0–313); all 318 bare names including four module vintages are distinct. Project identity is release/name, module identity release/module/name. A scalar is not delivery evidence.

| Minimum / context | Project | Manual | Package | Informational | Managed | Nested instructions | Module vintages |
|---|---|---|---|---|---|---|---|
| 0.87.0 | 0 | 0 | 0 | 0 | 0 | 0 | Backups, Social |
| 0.89.0 | 79 | 55 | 9 | 13 | 2 | 143 | Billing, Orgs |
| 0.90.0 | 119 | 90 | 16 | 12 | 1 | 226 | — |
| 0.91.0 | 116 | 103 | 5 | 7 | 1 | 143 | — |
| All | 314 | 248 | 30 | 32 | 4 | 512 | 4 |
| Active before site selection | 211 | 170 | 21 | 18 | 2 | 339 | Installed modules only |

Read `steps` in all four files; count `adoption_steps` separately. Starting with 314, drop 79 below the recorded 0.90 floor, then 24 superseded in-window IDs (K/_contract_vintage_support.py:131–160). No region-class step; a managed-region **target** is not a class. A below-floor display or missing completion record is not equivalent to this window (:163–203). Module vintages are separate. C/data/project_contract.yml:216–486 lists 264 grandfathered project names; the other 50 are marked, including one managed step.

**170 active manual steps by evidence.** Of 100 embedded-only steps, 44 check seals and 56 include implementation text. Four of those 56 also check `manifest_enabled_setting` (0.90.0.yml orders 93, 94, 96, 97). Four steps mix embedded and host targets: three mixed text/host (112, 113, 244) and one mixed metadata/host (222). Order 222 parses `manifest_dependency` and `toml_dependency` on the embedded side; its settings AST is on the host side (V:349–443; C/contracts/adoption_checks.py:363–368,418–423). The other 66 are host-only: 61 unmarked and five marked. Thus 59 steps include embedded text across the full window, not all of them subject to the later ownership decision.

**Comparable cohort.** `git show b356a45ea:quickscale_core/src/quickscale_core/data/project_contract.yml` has exactly the IDs at orders 0–229 today. Compare new obligations since that ownership decision, not a blanket retroactive ban on older evidence. Of the 170 manual steps, 112 predate this cohort. Among them 49 are embedded-only, two mix embedded text with host targets, one mixes embedded metadata with host targets and 60 are host-only. Retain their readings; semantic adequacy of the entire older set is unknown.

| Active manual orders 230–313 | Steps | Effective check | Source |
|---|---:|---|---|
| 234, 247, 249, 252, 255, 258, 259 | 7 | Embedded implementation text or AST only: Billing, Blog, Forms ×2, Listings ×3 | V:607–618,805–820,837–851,883–912,959–977,995–1021 |
| 244 | 1 | Embedded Analytics text **and** host settings AST plus kit tag | V:752–776 |
| 266–268, 270–272, 275–307, 309–313 | 44 | Structured module seal, no implementation predicate | V:1162–1266,1294–1759,1772ff |
| 250, 273 | 2 | Railway import marker; analytics shim hash plus overrides export | V:853–865,1268–1284 |
| 264, 265, 269 | 3 | Dockerfile output/install and Compose install region bodies | V:1113–1161,1203–1216 |
| 308 | 1 | Live settings facade call | V:1760–1770 |

Thus 58 unique manual steps = 52 touching embedded modules + seven touching the host − one mixed. Counts are steps, not files or installed projects. Of the original 16 embedded cases, twelve have successors (289–293, 296–298, 301–304); four survive and four later cases join. The old 16/18 and 3/18 figures are not current. Order 240 yielded to 264; the uncommitted Compose draft has no shipped legacy credit. Order 250 is Railway; **269** checks Compose. See [R](#adoption-r).

### A — Identity and shared namespaces

<a id="modules-a"></a>

#### modules / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | All twelve: quickscale-module-N (case and separator folding), quickscale_modules_N import and quickscale_N Django label; distinct after normalization in each namespace. See pyproject.toml:22–33, each apps.py and C/contracts/module_catalog.py:48–61, module_discovery.py:326–468. Count and catalog are release constraints; an allowed subset is not a rename. | None established in this comparison. | Bounded to the source contract in §4. |

<a id="cli-a"></a>

#### cli / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | 22 unique paths: root plus deploy and dr groups; root leaves version, up, down, shell, manage, logs, ps, plan, apply, status, check, push, update, remove. Deploy adds railway; dr adds capture, plan, execute, report. CLI/main.py:26–63, K/deployment_commands.py:493ff, dr_commands.py:56–518. Parent path distinguishes both plans. | None established in this comparison. | Bounded to the source contract in §4. |

<a id="ui-a"></a>

#### ui / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eight module bases extend the project shell. Social uses theme templates; Backups admin, Notifications email and Storage editor are other roles. Auth module.yml:104–110 and urls.py:19–26 split allauth and profile names under accounts/. All 18 account/*.html wrappers include namespaced bodies; not two independently maintained trees. Auth tests/test_routes.py. | None established in this comparison. | All third-party includes and custom overrides. |

<a id="generated-a"></a>

#### generated / A

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | Plan, YAML and generator call C/utils/file_utils.py:81–145 via K/_plan_new_project.py:82–120, C/schema/config_schema.py:142–151,207–223 and generator/generator.py:219–229. Lowercase package identifiers; inferred hyphens become underscores. Import and scaffold roots including tests and modules reserved by emission_mapping.py:422–485 and validation. CT/test_file_utils.py:119–187 covers inferred and explicit names. | None established in this comparison. | Bounded to the source contract in §4. |

### B — Configuration and feature policy

<a id="modules-b"></a>

#### modules / B

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 98 mutable projections plus Auth’s immutable authentication_method (module.yml:47–54). All twelve register enabled settings (apps.py; C/runtime/conventions.py:538,659ff). Five _settings.py snapshot producers (Analytics, Backups, Billing, Notifications, Social) read validated scalars directly. Sequence copies are not scalar coercions. Off preserves configured Notifications provider settings, not live sending (adapter.py, CT/test_module_off_switch_parity.py:71–100). | None established in this comparison. | Derived options and override/boot combinations. |

<a id="deployment-b"></a>

#### deployment / B

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | T/project_name/settings/production.py.j2:292ff reads REDIS_URL at startup. Truthy selects Redis with a required client; absent or empty selects database cache. Both use the same privileged one-shot migration choice. Independent origin setting defaults empty and is validated by C/runtime/_public_url.py:76–126; it is not a cache switch. | None established in this comparison. | External environment precedence, overrides and rollback. |

### C — Dependencies and layering

<a id="modules-c"></a>

#### modules / C

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 13 required_modules edges from eight sources (member table). Auth and Orgs close together (C/manifest/required_modules.py). The other four have no outgoing requirement. Seven direct kit consumers plus Social declare the kit. Rule 37 exceptions above concern cross-layer vocabulary, not runtime installation order. | None established in this comparison. | Dynamic imports, late host extensions and independent providers. |

### D — Public surface and semantics

<a id="modules-d"></a>

#### modules / D

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Twelve explicit `services.__all__` lists total 236 entries; all export `is_enabled`. Identity is module-qualified. Blog’s import view calls `_import.import_post` directly (views.py:45,254–267, _import.py:406ff); this is not an additional `services` export. Names alone do not prove substitutable signatures. | None established in this comparison. | Argument and failure compatibility for the remaining exported operations and external callers. |

<a id="cli-d"></a>

#### cli / D

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Five JSON leaves (status and four DR), 14 other leaves and three groups. K/status_command.py, dr_commands.py:82–191,445–518. Apply intent and finalization and standalone deployment distinguish confirmed linkage, absence and unknown status at the project path (CLI/utils/_railway_cli.py:238–368, K/_apply_intent.py:499–511, _finalize_railway.py:175–234). | None established in this comparison. | Full report schemas, compatibility, backend combinations and streaming. |

### E — Authorization and trust

<a id="cli-e"></a>

#### cli / E

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Six terminal-decline workflows (plan, apply, update, remove, push, deploy railway) under K/interaction.py:45–103. Other 13 leaves outside that contract; three groups route commands. K/_runtime.py:78–101 selects a one-shot schema role for migrate and createcachetable, not serving. KT/test_native_schema_authority.py. | None established in this comparison. | Installed provider and operator-role matrix. |

<a id="http-e"></a>

#### http / E

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 47 ordinary route identities: 44 authenticated, three public (Billing plans, Forms schema and submit). 39 outside the eight Orgs initial checks. Session challenge in C/runtime/drf.py:146–158; middleware can redirect first (Forms README:358–360). CSV and signed routes counted separately. Blog import inherits BlogApiBaseView like its two peers. | None established in this comparison. | Per-action effective permissions across host overrides. |

### F — Effects and transactions

<a id="http-f"></a>

#### http / F

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two post-commit sender workflows: Forms _email.py:68–79 and services.py preserve submission on delivery failure; Orgs services.py:691–723 reports invitation outcome. CT/test_post_commit_sender_contract.py:184–246 checks the declared workflows. Blog import uses its own transactional boundary (_import.py:411ff; tests/test_import_api.py:335–376). Other callbacks are not all senders. | None established in this comparison. | Other write paths, rollback and lost acknowledgements. |

### G — Data model basics

<a id="modules-g"></a>

#### modules / G

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Ten model families, two absent. 40 concrete types; 36 ordered plus BackupPolicy, NotificationSettings, BillingCustomer and CreditBalance (MC 14; MC/_models_basics.py:34,467–486). Of 15 direct AUTH_USER_MODEL links in models.py, 12 SET_NULL, three CASCADE (Blog:388, Orgs:123,389). Blog’s external key is conditional on source_id, scoped by organization and source (models.py:525–527). | None established in this comparison. | Historical migrations, deletion and relationship invariants beyond user links. |

### H — API and protocol shape

<a id="http-h"></a>

#### http / H

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 47 ordinary JSON, two signed and one CSV. Fourteen paged collections (12 class-backed, two nested CRM actions), C/runtime/drf.py:34–136 and CT/test_collection_ordering_contract.py:514–630. CRM notes validate before merge (views.py:379,457); Orgs _api_views.py checks supplied data on bodyless actions. Blog import adds a JSON POST, not a list. Media input is multipart. | None established in this comparison. | Remaining size, negotiation and error variants. |

### I — Outbound integrations

<a id="http-i"></a>

#### http / I

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Three vendor roles inspected, nine families outside this comparison. Billing _stripe_client.py:420–500 translates checkout errors; Notifications adapter.py and _delivery.py distinguish live delivery from console and zero sends. Analytics services.py:107–180 handles best-effort capture. Different retry obligations, not a shared numeric timeout. | None established in this comparison. | SDK/proxy defaults, total budgets and external behavior. |

### J — Commands and jobs

<a id="cli-j"></a>

#### cli / J

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four of six prompt workflows offer unattended defaults (plan, apply, update, remove). Push and deploy railway remain interactive. Removal defaults to decline. KT/test_cli_terminal_cancellation.py:448–587. Six development, four DR and three other leaves. K/dr_commands.py:108–118,181–191,431–471 distinguishes preview recording from an attempted recovery. See probes. | None established in this comparison. | Signals and untraced operational exits. |

<a id="django-commands-j"></a>

#### django-commands / J

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 19 BaseCommand classes, seven --json, ten --dry-run, two --confirm, three --trigger with manual default, two --organization-id; flags overlap. No --format. Orgs _promotion.py:168 and Storage _media_inventory.py:56 own delegated transactions. MC 17 and MC/_package_commands.py cover public files. Billing README:279–282 distinguishes normal blocked results from failed lookup. | None established in this comparison. | Preview side effects and exceptional outcomes beyond the inspected paths. |

### K — Observability

<a id="cli-k"></a>

#### cli / K

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Shell and manage send captured failure output once to diagnostics, retaining child status but returning 1 (K/_development_up_errors.py:48–98, development_commands.py:527–569,618–666). Do not extend that assurance to other paths. K/_deploy_execution.py:405–467 reports domain and database outcomes independently. On record failure DR execute still exposes the report (implementation_contract.md:207). | None established in this comparison. | Remaining streams, provider logging and dashboard consumers. |

<a id="http-k"></a>

#### http / K

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Forms HTML and JSON use the same actor/session context (services.py:450–530, tests/test_analytics_request_policy.py:113ff). Excluding a staff actor is a policy choice, not a missing event. Billing services.py separates webhook version logging from acceptance. No claim about the other ten families’ event streams. | None established in this comparison. | Other event names, field meanings, production queries and alerting. |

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
| partial | 93 sources: 44 non-theme Jinja, 12 theme Jinja, 36 theme copies and one excluded root theme README (nested design READMEs distinct). Common admin pair, no root shadow. C/generator/emission_mapping.py:58–242,275–405 separates dynamic lock, registry and island shim family. New .railway/railway.py and analytics assets appear in fixtures; see U. | None established in this comparison. | All emitted combinations and historical outputs. |

### M — Tests and conformance

<a id="modules-m"></a>

#### modules / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve have settings harnesses. Billing, Blog, CRM, Forms, Listings and Social have isolation suites; those six plus Analytics and Auth choose the restricted role explicitly. Backups, Notifications, Orgs and Storage inherit suite_database’s default unless overridden (C/testing/settings.py:55–81). A comment is not a role. MC/registry.py and W/verify.yml:573. | None established in this comparison. | Per-rule controls, actual database roles and mandatory branch settings. |

<a id="ui-m"></a>

#### ui / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Theme/e2e/public-pages.ts:25–86 lists seven paths (Social twice, Billing, Blog, Listings twice, Auth), plus home in the JS flow. public-pages.spec.ts:206,246,280,412,1035 has five describe groups. Selection follows installed flags, a route needs a list edit. Forms requires data fixtures. Browser behavior and rendered lint answer different questions. | None established in this comparison. | All data-backed routes, keyboard, focus and browser execution. |

<a id="validation-m"></a>

#### validation / M

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four contexts share combined coverage including Backups. Three unit roots Core, CLI, UI; twelve module integration roots. Meta and devtools are not unit roots. W/ci.yml:24 and publish.yml:60 call verify.yml:765,881–896,1179. S/test_coverage_contexts.py:21–85 checks missing groups, 90% mean and 80% file floor. Hosted browser requirement matches local release. | None established in this comparison. | Hosted results, OS/tool matrix and full behavioral controls. |

### N — Tooling and parity

QST71: the unit default is 120 seconds using signals (Makefile:150–158,637–663; S/run_unit_sections.sh:68–69). Six subprocess-heavy suites now use 600 seconds: KT/commands/test_post_release_migrated_shapes_update.py and test_update_journal.py, KT/test_analytics_adoption_boundaries.py and the three KT/test_contract_successors_* suites. The shared hosted test job has its own 180-minute limit (W/verify.yml:760–763). Job and per-test limits cover different scopes; neither proves execution completed.

<a id="validation-n"></a>

#### validation / N

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 26 gates in S/gate_registry.json: 20 all four, quality local pair, testimony hosted only, frontend-proof/smoke-install/check-module-seals/ui-snapshots publish only. Required memberships 21/21/21/24; actual shared verify also runs frontend proof on branch. S/_sync_ci_gate_catalog.py:48–156 lists eleven hand-owned verify jobs. S/check_workspace_environments.py:117–152 covers 16 members with devtools explicitly isolated. | None established in this comparison. | Branch requirements, selected runs and exemptions outside the observed projection. |

### O — Documentation and governance

<a id="modules-o"></a>

#### modules / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 12/12 Operations sections. Manual recipes in Auth, Blog, CRM, Forms and Listings use the schema launcher. KT/test_docs_command_parity.py:240–292,574–724 reaches module guides. In contrast repository_layout.md:8–35 shows only Analytics, Auth, Backups, Blog, CRM, Forms, Listings, Notifications, Social, Storage. Billing and Orgs are absent there but present in quickscale_modules/README.md:13,19, root pyproject.toml:23–24 and C/contracts/module_catalog.py:59–60. | [maintainer-module-roster](#maintainer-module-roster) | Remaining prose, references and independent host prerequisites. |

<a id="cli-o"></a>

#### cli / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | 22 paths including groups; CLI/cli_help.py:28ff supplies examples. KT/test_help_tree.py:30–67 walks Click recursively. KT/test_docs_command_parity.py:500,574–724 covers the manual and module README argument forms. K/remove_command.py:591,624,680,712 explains the retained data reminder. | None established in this comparison. | Unscanned generated and third-party examples. See modules O for add recipes. |

<a id="ui-o"></a>

#### ui / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Theme/README.md:7–22, frontend.md:26–37 and T/README.md.j2 describe Django with declared islands. Nine ordinary page families including Social and three non-page roles. Current prose is not proof of a complete guide guard or of downstream edits. | None established in this comparison. | Other UI instructions and old project copies. |

<a id="generated-o"></a>

#### generated / O

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Three non-theme Markdown templates: T/README.md.j2:44,107,346–349 and OPERATIONS.md.j2:151–158,240–270 agree on migration and cache readiness. quickscale-operations.md.j2 is a managed module supplement. The Railway service definition is now Python (V:853–865), not a root legacy configuration file. | None established in this comparison. | Remaining guide claims, links and copied instructions. |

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
| partial | 83 templates. Theme/templates/base.html.j2:47,59–63 owns banner and main. Three kit selects have labels or aria-label. Forms form_page.html:31–79 distinguishes exclusive options from boolean false and supplies feedback. Billing dashboard.html:105ff wires portal and cancellation. U/static/quickscale_ui/js/qs-htmx.js:35–128 synchronizes Listings form and head after success/history. Blog uses ordinary navigation. | None established in this comparison. | Complete assistive navigation, custom clients, stale responses and host templates. |

<a id="deployment-p"></a>

#### deployment / P

Inert. Cache choices expose no independent UI.

### Q — Locale and presentation

<a id="ui-q"></a>

#### ui / Q

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | T/project_name/settings/base.py.j2:248–254 sets en-us, UTC and timezone-aware handling. Two of 83 templates have translation markers (Auth password_reset_from_key.html:15,18, Listings listing_detail.html:34); 81 do not. No shared obligation to translate every label inferred. | None established in this comparison. | Formatting matrix, locale overrides and future multilingual scope. |

<a id="release-q"></a>

#### release / Q

Inert. Build stations have no localized presentation contract.

### R — Compatibility and retirement

<a id="modules-r"></a>

#### modules / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve manifests and package versions match 0.91.0. C/manifest/loader.py:617ff distinguishes an absent optional directory from an incomplete present one. module-extension.md:876–881 records the rule. Four synthesized vintages apply separately. Blog import adds migration 0004_post_import_source and sealed order 275; older clients must not infer the new endpoint from any Blog install. | None established in this comparison. | Older package combinations, removal and retained data in actual sites. |

<a id="cli-r"></a>

#### cli / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four lifecycle entries share admission (K/_operation_admission.py:65–97,173–264). Apply, deploy and remove refuse pending update and update checks its own journal (K/_steps_lock.py:364, deployment_commands.py:561, _module_update_flow.py:603). Fifteen other leaves outside this comparison. Existing credits are not rewritten to new orders. | None established in this comparison. | Old ledgers, all historical upgrades and full replay. |

<a id="ui-r"></a>

#### ui / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | All twelve declare UI v1. Eight kit dependencies include all seven direct kit template users plus Social. MC/_dependencies_manifests.py. V orders 247 and 248 illustrate different outcomes: Blog still checks source, Forms has successor 289. D20 public URLs use C/runtime/_public_url.py; V orders 309–313 cover Social, Forms, Billing, Blog and Listings. | None established in this comparison. | Actual downstream versions, optional apps and copied template changes. |

<a id="generated-r"></a>

#### generated / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Core and UI take the full version floor and next minor ceiling from C/generator/runtime_pins.py:42–56, currently >=0.91.0,<0.92.0. Dependency writers and seal readers share LOCKSTEP_DISTRIBUTIONS. C/generator/analytics_assets.py:102–194 separates known reader bytes from user overrides. That is not proof that a deployed browser consumed them. | None established in this comparison. | Older consumers, locks and installed artifacts. |

<a id="adoption-r"></a>

#### adoption / R

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Four release files and 314 project declarations. See member table above. K/_contract_vintage_support.py:131–203 selects active steps before module applicability. C/contracts/adoption_checks.py:396–410,524,669 and _adoption_modes.py:650–693 distinguish matching text, AST and actual seal evidence. A declared range alone is insufficient. | [Embedded](#adoption-embedded-source-checks) and [host](#adoption-project-policy-checks) | Per-target semantic sufficiency and downstream state replay. |

### S — Asynchronous delivery

<a id="modules-s"></a>

#### modules / S

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eleven on_commit registrations across seven modules (member evidence); five modules have none. CRM seeds stages, Social invalidates cache, Forms and Orgs schedule notifications with different delivery policies. Three scheduled entry points use a trigger and an off guard. Registration proves neither delivery nor a running scheduler. | None established in this comparison. | External retries, interrupted callbacks, queued delivery and cancellation after commit. |

<a id="http-s"></a>

#### http / S

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two signed ingress paths. Billing _webhooks.py:61–165 retries failed receipts and deduplicates processed IDs. Notifications services.py:289ff, _webhooks.py:243–389 use provider correlation and ordered transitions. An unmatched event is not a Billing receipt. See tests/test_webhook_failure_classification.py:171–452 and Notifications tests/test_services.py:958–1141. | None established in this comparison. | Real redelivery, late correlation and cross-event ordering. |

### T — Runtime lifetime and recovery

<a id="modules-t"></a>

#### modules / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Backups services.py:534–673 and _restore_dispatch.py:210 distinguish child launch from completion. Analytics services.py:56–74,107–165 closes the prior client on change. Ten other modules outside this focused resource comparison. | None established in this comparison. | Remaining resources, deadlines, shutdown and process recovery. |

<a id="cli-t"></a>

#### cli / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Docker target evidence precedes migration in apply (K/_steps_docker.py:373–382,473–529,577–727). K/_deploy_execution.py:122–203,258ff and _finalize_railway.py:333ff handle uncertain submission. Interrupted work must resolve or refuse before resubmission. Child deadline behavior outside these workflows is unknown. | None established in this comparison. | Long-running child cleanup, deadline and cancellation matrix. |

<a id="http-t"></a>

#### http / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | For the three integrations, Billing _webhooks.py 126–156 separates provider reads from the transaction. Notifications services.py 185–237 materializes deliveries and calls the mailer in the operation. Analytics services.py 56–79,145–185 closes on change. Different outcomes justify different policies. | None established in this comparison. | Actual SDK timeouts, worker drain and overload. |

<a id="deployment-t"></a>

#### deployment / T

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| complete | Both contexts use T/predeploy.sh.j2:131–143, migrate then createcachetable. Redis requires no table. C/runtime/cache.py:20–61 tests the selected backend. T/project_name/urls.py.j2:35–71 returns 503 for DB failure, pending migrations or missing selected table. Process liveness stays independent. CT/test_generator/test_generated_production_contract.py:296,423–505. Not a Redis availability assertion. | None established in this comparison. | Bounded to the source contract in §4. |

### U — Build, release and artifact trust

<a id="generated-u"></a>

#### generated / U

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| blocked | CT/fixtures/emission_manifests.json: react_default and react_empty have the same 93 path names. react_selected adds only the Blog reading-progress shim (94). All include .railway/railway.py and analytics assets; none lists poetry.lock. quickscale_core/pyproject.toml:25–36 declares template and release data. No matching 0.91 installed artifact supplied. | None established in this comparison. | Need same-revision 0.91 wheel inventory, install evidence and output comparison; 0.90 distributions excluded. |

<a id="release-u"></a>

#### release / U

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Six routes over Core, UI, CLI, meta, in that order. Makefile:1666–1687 builds from source. Five use S/prepare_publish.py via ci_build_candidate.sh:54, ci_docker_build_test.sh:64, install_global.sh:189, publish.sh:367 and _installed_wheel_venv.sh:420. W/publish.yml:64–143 and S/publish.sh:1036–1056 stage and check bytes. Production-only exception under D6. | None established in this comparison. | Remote approvals, produced distributions, index verification and promotion records. |

<a id="host-example-u"></a>

#### host-example / U

Inert. Example only, no release artifact.

### V — Data lifecycle and sensitive copies

<a id="modules-v"></a>

#### modules / V

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Eight local declarations and five anonymization-handler registrations including central Orgs, per apps.py. Orgs tests/test_personal_data_inventory.py:78–179 distinguishes central handling from local handlers. Billing’s account-deletion capability is separate. No undeclared retention period assumed. | None established in this comparison. | Copies in exports, restores, clients and external providers. |

<a id="http-v"></a>

#### http / V

| Source coverage | Already consistent or scoped comparison | Drift / rule violations | Unknowns and exceptions |
|---|---|---|---|
| partial | Two receipt stores: Billing _anonymization.py:31–67 separates payload and financial attribution; Notifications _anonymization.py:58–130 treats delivery payloads. Forms apps.py and management/commands/_retention.py:18–79 distinguish configured expiry from zero retention days (keep forever). No claim about provider copies. | None established in this comparison. | Third-party deletion, exported data and recovery copies. |


### Change and failure probes

| Population and scenario | Peer outcomes and consumer | Disposition |
|---|---|---|
| Modules A/C/L/M/O, add one more | Follow module-extension.md:551–573,661,679–702,770–790: add manifest, source, adapter, public API, tests, guide, Poetry path, release catalog and count. Review the layer map and env-example options; bundled copies derive from manifests. Compare Blog and Forms. | A missing catalog entry is observable independently of the layout. No corresponding layout update appears in that checklist. [Item 3](#maintainer-module-roster). |
| CLI, UI, release, add one more | Click help walks registrations but examples need an edit. A new public page needs browser fixtures; islands add a managed shim. A publishable package needs a roster order before S/workspace_packages.mk projection. | Closed release inventory, extensible command tree, hand-selected browser paths. No evidence that every package must publish. |
| Adoption R, upgrade or roll back | In a migrated site with Billing, 234 checks an assignment even alongside sealed order 267. With no Billing the scoped requirement drops. Compare Backups 301–306 and KT/test_contract_successors_backups.py:343–417,506–622. | A different seal check does not supersede 234. Credit only by declared succession; no rollback by renumbering. [Item 1](#adoption-embedded-source-checks). |
| CLI R and modules B, disable, remove, rename | D11 preserves Notifications settings when off. Remove retains data; `--keep-data` only hides the reminder. Names persist in credits, migrations and URLs. | D14 requires an intermediate path below 0.90. No downgrade guarantee. Rehearse N5 before retiring old state paths. |
| HTTP F/S, lost acknowledgement | Blog import looks up organization/source/source_id and handles a first-insert race (_import.py:411–447, models.py:525–527). Publish is not an import replay contract. Billing distinguishes retry after failure from duplicate success; Notifications prevents late state regression. | Same identity is not a request-wide exactly-once promise. Provider timing and repeated external effects remain unknown. |
| CLI J/K/T, record lost or interrupted | DR plan records before printing (K/dr_commands.py:181–191, _dr_adapter.py:301–316). Execute preserves the report on receipt failure (:431–471). Deploy and apply treat an unacknowledged submission as unknown. | implementation_contract.md:206–207 gives execution special handling after effects. No equivalent plan guarantee established. Inspect before retry, not an automatic replay. |
| Modules S/T, delayed work | Transaction rollback suppresses commit callbacks. A launched restore is not a completed restore. Forms retention batches records; suspend scheduled retention during restore (D5). | Neither a durable queue nor an unconditional delivery guarantee. Process death after commit remains unverified. |
| UI P/Q, configuration changes | Listings updates results, form and head on successful swap or history restore; Blog navigates normally. Public canonical URLs use the configured origin while functional links have a different role (decisions.md:564ff, roadmap.md D20). | No focus equivalence inferred from `aria-live`. Check keyboard focus on Apply, Clear and history restore. |
| Deployment B/T, dependency failure | Empty Redis selection requires database cache provisioning. Redis selection bypasses that table, not database readiness. Analytics can replace its client. | Startup refusal differs from a health signal. No measured latency, actual capacity, recovery time or vendor response claimed. |

## 5. Coherence items

<a id="adoption-embedded-source-checks"></a>

### Item 1 — Prove embedded delivery without matching implementation text

`adoption-embedded-source-checks` · rule-violation · decided · [adoption / R](#adoption-r), secondary D/M · 8/52 embed-touching steps in the 58-step cohort · tax, ambiguity · high confidence · architectural hand-off

Billing 234, Analytics 244, Blog 247, Forms 249/252 and Listings 255/258/259 still ask whether particular code or template expressions exist. The other 44 use seal evidence. Renaming a helper or changing equivalent markup can strand an otherwise current installation; leaving the old fragment in place cannot establish what ran. The later ordinary-reader proofs do not cancel earlier obligations unless they explicitly supersede them.

**Settled rule.** decisions-upgrades.md:68–82; roadmap D19 and :469–473,523. New manual module evidence must prove delivery of the installed tree at or above the step minimum without reading implementation text. Keep existing unmarked readings until an explicit successor replaces them; host actions require their own evidence. The eight are grandfathered migration work, **not** eight new failures of the marked-step guard.

**Guard 90.** Observed in source: C/manifest/loader_contract_steps.py:141ff enforces the marker boundary. S/_vintage_check_modes.py:381–410 and C/contracts/_adoption_contains.py:392–426 refuse marked embedded text; C/contracts/_adoption_modes.py:650–693 calls the proof provider. S/test_structured_evidence_parity.py:162,916 supplies accept/refuse controls. The remaining gap is coverage of active legacy obligations, not absence of prospective enforcement. Proposed: derive the affected cohort from loaded orders and supersession, reject a surviving implementation predicate when its replacement is required, accept a scoped seal and an inapplicable absent module. Never authorize a different module’s receipt.

**Migration and acceptance.** Roadmap Track 1: QST96, QST100, QST133, then the mixed proof via QST115/QST66. Append successor IDs, keep legacy aliases and prior credits readable, update CT/test_structured_evidence_declaration.py:66ff and migration notes. Check both migrated site shapes: an approved rename with a current seal succeeds, stale or edited code stays pending, an absent module stays inapplicable, a repaired repeat leaves state unchanged. Do not edit historical checks in place or roll back by reassigning an ID. Actual downstream adoption is unknown.

<a id="adoption-project-policy-checks"></a>

### Item 2 — Check the host integration, not the settings implementation

`adoption-project-policy-checks` · rule-violation · decided · [adoption / R](#adoption-r), secondary B/L · 1/7 host-touching steps · tax, ambiguity · high confidence for the predicate · architectural hand-off

Order 244 requires a particular settings statement sequence (V:759–765). Equivalent project code can therefore fail adoption. The embedded helper belongs to item 1; the template tag is a legitimate integration point. Of six peers, three verify marked build regions, one a live package call, and two rely at least partly on interface markers. Those last two do **not** prove behavior: 250 names an SDK import and 273 checks the overrides export alongside a managed hash. Neither prescribes the policy body. The broader heuristic in S/contract_step_zones.py:243–312 can flag all three as project-owned; it is not the comparison rule here. Order 308 likewise does not verify every prose instruction.

**Settled rule.** decisions-upgrades.md:68–76 and generated_file_ownership.md:174,293–347. Check a package call, validated schema key, tracked file or managed region at the host boundary. Do not require the policy implementation in project-owned settings. Preserve legacy readings until superseded; never rewrite user-owned code to satisfy the check.

**Guard 94.** Observed: C/contracts/adoption_checks.py:396–410 honors the declared AST predicate. CT/test_contract_adoption_checks.py:1575,1660–1776,1988–2015,2192ff distinguishes executable statements, live calls, tags and managed regions. Neither marker activation nor a seal enforces the whole host rule. Proposed: inspect every new host target and alternative at vintage review; refuse a raw settings sequence or an outside-marker command as policy evidence, accept a live composer plus independent tag and seal witnesses. Review interface-only exports against the owner contract rather than treating every string as policy.

**Migration and acceptance.** Track 1, QST115 then QST66 (browser-evidence-plan.md:43–55,186–189,313ff). Ship the composer before requiring it. Document the one-time site edit, issue successor credit without altering 244 and retain the prior package/settings combination for recovery. A commented call, missing tag, stale module or stale browser pair must fail independently; a live call with custom surrounding settings and a working browser under the enforced policy must pass. Until then verify the browser manually after upgrades. No site or browser result supplied.

<a id="maintainer-module-roster"></a>

### Item 3 — Make the maintainer layout agree with module discovery

`maintainer-module-roster` · drift · open · [modules / O](#modules-o), secondary L · 2/12 · tax, ambiguity · high confidence

The current maintainer tree omits Billing and Orgs. The other ten agree with all four comparison sources. An author looking for the organization baseline or the billing example must cross-check discovery before deciding whether either is shipped. This is not a runtime omission: both are ready in the catalog. decisions.md:364–371 assigns the layout and inventory separate owners; repository_layout.md:8–35 describes today’s maintainer tree, not the optional extraction example or the future naming summary. No rule explicitly chooses a complete tree over an illustrative one.

**Options.** Maintain a complete, checked list (direct lookup, another synchronized edit) or label the tree illustrative and link to the discovered roster (one extra navigation step, no second list to maintain). Prefer the latter. No historical names, public URLs or data need migration.

**Guard 103 and acceptance.** CT/test_module_discovery.py:472ff checks the runtime inventory, not this guide. Proposed contract-based guide check: discover the current module names, reject an unqualified list missing a shipped peer, accept a complete inventory or a clearly scoped example with a resolving inventory link, and repeat with a synthetic additional member. Apply only to the current maintainer section. Documentation responsibility unassigned; no runtime release note. Reconcile the layout and authoring links together; reversal is a documentation edit.

## 6. Proposed rules

**[Maintainer roster](#maintainer-module-roster) — proposal only.** A guide presenting the current first-party module tree must match shipped discovery or explicitly identify the list as illustrative and link to the maintained inventory. Personal extraction examples and future rename maps are exempt when labeled as such.

Items 1 and 2 require compliance with existing decisions, not a vote on new rules.

## 7. Enforcement gaps

**Three distinct outstanding checks** (90, 94, 103), one per ranked rule. A closed gap in the index records prior disposition, not blanket certification. All existing mechanisms here are `observed-in-source`; additions are `proposed`. Branch protection, actual approvals and run results are unknown.

| Entry and reach | Model and controls | Boundary or gap |
|---|---|---|
| [90](#adoption-embedded-source-checks) · staged and retained vintage check, W/verify.yml:345, runtime reader | Closed marker set plus contract-based evidence. Marked text rejected, scoped seal accepted. | Discovery follows declarations but CT/test_structured_evidence_declaration.py also pins exact names. Grandfathered steps still need successors. |
| [94](#adoption-project-policy-checks) · S/contract_step_zones.py and adoption reader | Advisory classifier plus mode-specific checks; live call versus raw statement. | Classifying an import or export does not prove consumer behavior. Inspect project ownership and alternatives in review. |
| [103](#maintainer-module-roster) · catalog and docs parity | Closed release count, extensible guide comparison proposed. KT/test_docs_command_parity.py:574–724 rejects wrong recipes and accepts picker or named selection. | Module README scan does not cover the separate maintainer tree. No matching layout-to-discovery check located. |
| MC/registry.py:93–176, W/verify.yml:573 | 53 rules: 46 registered, two open (21,27), five delegated (31,40,41,46,49). Rule 3 checks a new module’s scalar wrapper vs direct read (S/tests_module_conventions/test_settings.py:701). Rule 9 includes nested collections; order by two names vs unique key in CT/test_collection_ordering_contract.py:554–630. | Registry categories are not additional independently evidenced divergence items. Static checks do not replace behavioral controls. |
| CLI, pages and workflows | KT/test_help_tree.py walks registrations; browser pages are listed explicitly. S/test_gate_parity.py:1317,1706ff checks registry projection and rejects stale totals or serial reproductions. | Targeted runs do not establish full parity. Missing browser launch is mandatory on hosted runs, not every optional local invocation. |

## 8. Consistent by design

- Rule 37 and roadmap.md:143,459,505 retain limited vocabulary, including three Backups state paths pending SA478. Revisit at N5, an outside author, MIG or the relevant second provider. Preserve mixed-version refusal, adoption and rollback proof. Auth and Orgs can close together. The separate 12-module knowledge acceptance ends at a thirteenth module or new module-named apply step.
- Analytics module.yml:34–43 defaults to a blank host; `test_adapter_settings_byte_identity.py:39` supplies its own configured profile. A fixture is not a second default. D11 preserves Notifications configuration while disabled.
- A read-only default preview satisfies MC 17 (roadmap.md:142). A blocked Billing reservation can be a successful lookup; an executed partial media copy is not success. Scheduled-off refusal comes from C/runtime/_scheduled_off.py:48. No expected failure escaping that contract was established.
- Auth noindex is settled by D7. Admin, email and theme views have different roles. Reusable Listings choices are not a promise to expose every status publicly. Rendering a visible label and supplying an accessible name are distinct supported mechanisms.
- The production-only release exception under D6 retains exact-file verification and approval. The manual-only bypass-role workflow is not another automatically scheduled validation context. Maintainer-internal devtools (decisions.md:407) is not a thirteenth module.

### Known limits under the declared profile

- Concurrent lifecycle writers · decisions.md:635–639 excludes two operators or commands on one project.
- Resumed stale writers, surviving children and reordered replicas · stale-writer exclusion, :637.
- A second interruption during incomplete cleanup followed by an older restore · chained-failure exclusion, :639.

## 9. Hand-offs

### To the technical audit

No confirmed live defect or collision in this comparison. **Standalone follow-up**, not a defect: verify provider timing for unmatched notifications (Notifications services.py:289ff, _webhooks.py:243ff). The old aggregate-status lead has a separate treatment in tech-audit.md:252–253. Its :330–334 leads were checked: `ListingFilter` (filters.py:29–33) exposes model choices, while listing_list.html:42–45 offers only reachable public choices; tests/test_views.py:146 covers old Sold URLs. No failing stock generic-choice consumer or second head-fragment producer was found.

### To the architectural audit

[Item 1](#adoption-embedded-source-checks) and [item 2](#adoption-project-policy-checks) refine `upgrade-path-manual-ledger` (arch-audit.md:225–253,272–298). Keep one proof of installed delivery distinct from host wiring and browser consumption. The canonical-origin step’s prose-only middleware and home edits (V:1770) and repeated proof acquisition are structural questions, not additional confirmed policy-body findings. No new standalone structural claim.

Arch-audit.md:413–416 leads: fixture defaults explained above; Blog navigation and Listings swaps do not promise identical focus movement. Client reporting and final formatting are different stages; generated settings install final processing in all three profiles. No shared output violation inferred from intermediate differences. Custom handlers and actual assistive-technology behavior are unobserved.

<a id="remaining"></a>

## 10. Catalogue additions and residual work

No new aspect. Four passes: inventory and delta; comparisons and temporal probes; independent verification; counterexamples and reconciliation. The evidence budget ends with 40 partial and one blocked unit. No pending card is counted as a finding. Reopen changed inputs first, obtain the current wheel and installation comparison, then bind the 49 historical verification gaps to original acceptance or a named review. No sampled unit needs promotion.

**Pending lead outside the count — Vite proxy versus Django-first routing (generated L/O, UI A).** `frontend.md:101–103` promises proxy coverage of installed module mounts via the managed `quickscaleRoutes.ts`. Theme/vite.config.ts:119–127,257 consumes the development proxy list. Django also serves host-owned paths (T/project_name/urls.py.j2:35–71). Different inventories alone do not contradict that promise. No supported failing path requiring both was established. Obtain a project configuration and a route expected to work through both origins, then compare its declared mount, managed entry, proxy selection and Django resolution.

**Intake boundary.** The roadmap records the December 18 intake, not this run. Its deferred row covers 90 and 94. The new `maintainer-module-roster` ID and gap 103 still need roadmap intake: `scripts/_roadmap_audits.py:234–265` expects a backticked citation in open work or the deferred table (or an applicable upstream). Without that citation `scripts/test_roadmap_tool.py:141–142` and `check-audits` would reject the local pairing. No roadmap or checker was changed or run by this report-only audit.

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
| [generated / U](#generated-u) | blocked | Need same-revision 0.91 wheel inventory, install evidence and output comparison; 0.90 distributions excluded. |
| [deployment / B](#deployment-b) | partial | External environment precedence, overrides and rollback. |
| [validation / M](#validation-m) | partial | Hosted results, OS/tool matrix and full behavioral controls. |
| [validation / N](#validation-n) | partial | Branch requirements, selected runs and exemptions outside the observed projection. |
| [release / U](#release-u) | partial | Remote approvals, produced distributions, index verification and promotion records. |
| [adoption / R](#adoption-r) | partial | Per-target semantic sufficiency and downstream state replay. |

## 11. Questions that would change a rule

1. Is the split between four unattended-capable and two interactive-only confirmation workflows still intentional? Automation authors have to discover which commands can run unattended.
2. Should all three kit selects continue to support both naming methods? Two use a visible label and one an explicit accessible name; a contributor must check the surrounding control before copying the example.

<a id="log"></a>

## 12. Reconciliation log

**2026-12-28 · 135 incoming IDs.** The index at e90383581, not its older headline or intake table, defines this run’s incoming set. No prior ID was dropped or newly closed by an unrun guard. The original 48 unbound records remain unknown; one more lacks current acceptance evidence. The new guide finding is not a prior ID. Older counts, claims and source coordinates below the archive boundary apply only to their original dates.

- 2026-12-28 — `manual-testpypi-candidate`: resolved — S/publish.sh:1036–1056 verifies before promotion; D6.
- 2026-12-28 — `railway-submission-outcome`: resolved — K/_deploy_execution.py:56–67,295–315 and _finalize_railway.py:333ff; QST35.
- 2026-12-28 — `command-failure-exit-contract`: resolved — Backups sync_media:68–93, K/dr_commands.py:445–471; QST39. <a id="command-failure-exit-contract"></a>
- 2026-12-28 — `orgs-manual-route-mount`: resolved — Auth README:236; KT/test_docs_command_parity.py:608ff.
- 2026-12-28 — `blog-taxonomy-linkability`: resolved — Blog _post_card.html:14,25, post_detail.html and tests/test_sitemap.py:90ff.
- 2026-12-28 — `forms-answerable-definitions`: resolved — Forms models.py:270–328, admin.py:58–78, tests/test_scalar_field_contract.py:811–960.
- 2026-12-28 — `forms-number-step`: resolved — Forms views.py:509–511; tests/test_scalar_field_contract.py:961,1058.
- 2026-12-28 — `railway-link-discovery`: resolved — CLI/utils/_railway_cli.py:238–368 and KT/test_apply_command_extended.py:7148,7224.
- 2026-12-28 — `module-plan-add-examples`: resolved — Auth, Blog and Listings README add examples; KT/test_docs_command_parity.py:574–686.
- 2026-12-28 — `manual-release-test-environment`: resolved — S/publish.sh:275–301,328 selects the root interpreter; QST34.
- 2026-12-28 — `adoption-embedded-source-checks`: decided — decisions-upgrades.md:68–82; eight remaining checks in §5 item 1, D19.
- 2026-12-28 — `release-browser-required`: resolved — W/verify.yml:1179 required on both calls; S/test_ci_github.py, QST55.
- 2026-12-28 — `listings-filter-stale-head`: resolved — Listings listing_list.html:58, qs-htmx.js:119–128; tests/test_views.py:317,358.
- 2026-12-28 — `listings-filter-domain`: resolved — Listings listing_list.html:42–45; tests/test_views.py:146.
- 2026-12-28 — `adoption-project-policy-checks`: decided — decisions-upgrades.md:68–76; order 244, §5 item 2, D19.
- 2026-12-28 — `railway-domain-summary`: resolved — K/_deploy_execution.py:405–467; KT/commands/test_deployment_commands_extended.py:900–1042.
- 2026-12-28 — `module-migration-guidance`: resolved — Auth and Blog README launcher examples; KT/test_docs_command_parity.py:686.
- 2026-12-28 — `settings-reader-coercion-defaults`: resolved — MC/_settings_reads.py:458–538; S/tests_module_conventions/test_settings.py:701, QST92. <a id="settings-reader-coercion-defaults"></a>
- 2026-12-28 — `manual-orgs-prerequisites`: resolved — CRM and Forms README manual apps; KT/test_docs_command_parity.py:608,724.
- 2026-12-28 — `module-discovery-count-consumers`: resolved — S/provision_ci_postgres.sh follows discovery; S/version_tool.sh:39–74, QST56.
- 2026-12-28 — `command-off-refusal-and-atomic`: resolved — Storage _media_inventory.py:38–58; MC 17 public command scan, QST60. <a id="command-off-refusal-and-atomic"></a>
- 2026-12-28 — `vintage-check-discovery`: resolved — S/gate_registry.json:348–355; S/test_gate_parity.py:1706ff, QST68.
- 2026-12-28 — `hosted-harness-repeat`: resolved — W/verify.yml:347–373,765; check-gate-suites dependency, QST56.
- 2026-12-28 — `gate-suite-reproduction`: resolved — validation_policy.md:337–340 and S/README.md:131; S/test_gate_parity.py:1737.
- 2026-12-28 — `cli-update-journal-check-at-operation`: resolved — K/_operation_admission.py:65–97,173–264; KT/commands/test_deploy_admission.py:114.
- 2026-12-28 — `cli-dr-execute-failure-exit`: resolved — K/dr_commands.py:445–471; KT/commands/test_dr_commands.py:1065ff.
- 2026-12-28 — `forms-option-checkbox-single-value`: resolved — Forms form_page.html:31–43 and tests/test_scalar_field_contract.py:109,555.
- 2026-12-28 — `cli-local-schema-migration-role`: resolved — K/_runtime.py:78–101; KT/test_native_schema_authority.py:38–105.
- 2026-12-28 — `orgs-promotion-atomicity`: resolved — Orgs promote_to_saas delegates; _promotion.py:168 owns atomic.
- 2026-12-28 — `production-readiness-predeploy-cache`: resolved — T/predeploy.sh.j2:131–143; CT/test_generator/test_generated_production_contract.py:439–505.
- 2026-12-28 — `billing-dashboard-subscription-actions`: resolved — Billing dashboard.html:105ff and tests/test_dashboard_actions.py:113ff.
- 2026-12-28 — `starter-auth-links-by-route`: resolved — C/runtime/urls.py:145–180; CT/test_runtime_urls.py:323–391.
- 2026-12-28 — `api-nested-note-object-validation`: resolved — CRM views.py:379–399,457–477; MC 9 action controls.
- 2026-12-28 — `billing-webhook-retry-error-class`: resolved — Billing _webhooks.py:61–165; tests/test_webhook_failure_classification.py:171–452.
- 2026-12-28 — `coverage-policy-context-parity`: resolved — W/verify.yml:881–896; S/test_coverage_contexts.py:21–85.
- 2026-12-28 — `rendered-frontend-lint-publish-parity`: resolved — W/verify.yml:849; S/gate_registry.json:390–408.
- 2026-12-28 — `scoped-module-test-profile`: resolved — Makefile:558–600 routes module work to integration.
- 2026-12-28 — `cli-apply-docker-migration-phase`: resolved — K/_steps_docker.py:373–382,473–529; KT/test_apply_recovery_intent.py:3996ff.
- 2026-12-28 — `dynamic-island-output-ownership`: resolved — C/generator/emission_mapping.py:275–308; CT/test_generator/test_dynamic_emission_outputs.py:37–63.
- 2026-12-28 — `public-page-seo-head`: resolved — U/templatetags/_shell.py:51–84; quickscale_ui/tests/test_shell.py:52ff and page metadata tests.
- 2026-12-28 — `forms-configurable-fields-accessible-feedback`: resolved — Forms views.py:442–502, tests/test_field_feedback.py:156–323.
- 2026-12-28 — `blog-taxonomy-navigation-head`: resolved — Blog _post_card.html, _pagination.html and tests/test_views.py TestBlogFullNavigation.
- 2026-12-28 — `analytics-request-policy-conformance`: resolved — Forms services.py:450–530, tests/test_analytics_request_policy.py:113ff.
- 2026-12-28 — `extension-example-registration-idempotence`: resolved — examples/client_extensions/backend_extensions.py:26; CT/test_runtime_extensions.py:474–475.
- 2026-12-28 — `auth-single-allauth-mount`: resolved — Auth module.yml:104–110 and urls.py:19–26; tests/test_routes.py.
- 2026-12-28 — `release-testpypi-promotion`: resolved — W/publish.yml:64–143; D6 verification dependency.
- 2026-12-28 — `workspace-static-roster-scope`: resolved — S/workspace_packages.py:192–218 and S/gate_registry.json:10–77.
- 2026-12-28 — `core-module-name-references`: accepted — MC 37 and roadmap.md:143,459,505; SA478 at N5 or connection change.
- 2026-12-28 — `module-enabled-switch`: resolved — All twelve enabled switches; CT/test_module_off_switch_parity.py:65–100.
- 2026-12-28 — `cli-compose-target-identity`: resolved — CLI/utils/_compose_identity.py:425–480; KT/utils/test_docker_utils.py:1371ff.
- 2026-12-28 — `module-json-action-input-policy`: resolved — MC 9; Orgs _api_views.py body checks and S/tests_module_conventions/test_routes.py.
- 2026-12-28 — `cli-development-child-exit-contract`: resolved — K/development_commands.py:527–569,618–666; KT/commands/test_development_commands_extended.py:3392.
- 2026-12-28 — `cli-container-failure-diagnostics`: resolved — SA558 scope at 4402477b4: noninteractive shell/manage only; KT/commands/test_development_commands_extended.py:3307–3450.
- 2026-12-28 — `cli-remove-keep-data-option-contract`: resolved — K/remove_command.py:591,624,680,712 and implementation_contract.md:217.
- 2026-12-28 — `starter-rendering-guides-current`: unverified (resolved retained) — Current prose agrees; no bound guide-parity control or named review evidence recovered. SA560 disposition retained. Last verified: 2026-12-18.
- 2026-12-28 — `forms-required-control-semantics`: resolved — Forms form_page.html:31–79; tests/test_field_feedback.py:213–226,326–327.
- 2026-12-28 — `module-snapshot-scalar-coercion`: resolved — Five snapshot producers; MC/_settings_snapshots.py and settings controls.
- 2026-12-28 — `coordinated-release-build-roster`: resolved — S/gate_registry.json release_order; S/workspace_packages.py:192–213.
- 2026-12-28 — `release-wheel-dependency-rewrite-parity`: resolved — Five preparation consumers in release U; S/prepare_publish.py.
- 2026-12-28 — `generated-lockstep-floor-release-patch`: resolved — C/generator/runtime_pins.py:42–56, full floor and next minor; CT/test_runtime_lockstep_pin.py:15.
- 2026-12-28 — `root-poetry-venv-scope`: resolved — S/check_workspace_environments.py:117–152; roster exception retained.
- 2026-12-28 — `orgs-view-as-kit-controls`: resolved — Orgs _debug_banner.html:4–11 and tests/test_debug.py:190,222–227.
- 2026-12-28 — `forms-admin-anonymous-status-documentation`: resolved — Forms README:358–360 and tests/test_views.py, challenge vs permission. <a id="forms-admin-anonymous-status-documentation"></a>
- 2026-12-28 — `generated-package-tests-namespace`: resolved — C/utils/file_utils.py:81ff; CT/test_file_utils.py:119–187.
- 2026-12-28 — `user-manual-plan-section`: resolved — user_manual.md §4.3; KT/test_docs_command_parity.py:500.
- 2026-12-28 — `paged-collection-stable-order`: resolved — CT/test_collection_ordering_contract.py:514–630; 14 collections.
- 2026-12-28 — `post-redirect-get`: resolved — MC 53; S/tests_module_conventions/test_post_redirect_get.py:21–47.
- 2026-12-28 — `module-page-main-landmark`: resolved — Theme/templates/base.html.j2:59–63 and CT/test_module_page_style_contract.py.
- 2026-12-28 — `kit-select-accessible-name`: resolved — U/templatetags/_controls.py:310–331 and CT/test_module_page_style_contract.py:427ff.
- 2026-12-28 — `contract-step-class-runtime-only`: resolved — S/_vintage_classes.py:464–487,516–617; runtime class, not adequacy of the predicate.
- 2026-12-28 — `post-commit-send-failure-status`: resolved — CT/test_post_commit_sender_contract.py:184–246; Forms and Orgs roles.
- 2026-12-28 — `generator-shadowed-admin-templates`: resolved — Common admin template pair; CT/generator/test_themes.py.
- 2026-12-28 — `dr-backup-connection-guard-pairing`: resolved — C/dr_engine/_connection.py:358–390 and CT/test_dr_engine_connection_guards.py:65–139.
- 2026-12-28 — `module-runtime-step-help-text`: superseded — 5253f791d precedes 0fe8823a2 by ancestry; runtime_adoption_since boundary.
- 2026-12-28 — `view-as-banner-coverage`: resolved — U/templatetags/_shell.py:173–190; Orgs tests/test_debug.py:985ff.
- 2026-12-28 — `orgs-ui-kit-dependency`: resolved — Orgs module.yml:68, MC/_dependencies_manifests.py.
- 2026-12-28 — `manifest-declared-surface`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-17.
- 2026-12-28 — `spa-retirement-residue`: resolved — frontend.md:26–37,99; no declared SPA route population.
- 2026-12-28 — `notifications-template-extension-answer`: resolved — Notifications README:72–75,142ff; MC 52.
- 2026-12-28 — `deploy-cancellation-exit-code`: resolved — K/interaction.py:83–103; KT/test_cli_terminal_cancellation.py:561–587.
- 2026-12-28 — `publish-context-conformance`: resolved — S/_gate_registry_schema.py:447–452; S/test_gate_parity.py:1317.
- 2026-12-28 — `http-api-shape`: resolved — MC 9; S/tests_module_conventions/test_routes.py:1967,2456 and CT/test_collection_ordering_contract.py:630.
- 2026-12-28 — `saas-workspace-selection-policy`: resolved — Orgs org_list.html:17–25 and _view_org_management.py:400ff.
- 2026-12-28 — `saas-organization-creation-cardinality`: resolved — Orgs forms.py:48–59, services.py:238–281; tests/test_org_creation_policy.py:45–108.
- 2026-12-28 — `module-manifest-absence-guidance`: resolved — C/manifest/loader.py:617ff and module-extension.md:876–881.
- 2026-12-28 — `core-cli-module-knowledge`: accepted — 2026-10-13 decision and MC 37; revisit at module 13 or another named apply step.
- 2026-12-28 — `theme-retired-error-shapes`: superseded — SA390 retired the SPA parser; frontend.md:26–37.
- 2026-12-28 — `theme-request-paths`: superseded — SA390 retired the SPA page tree; frontend.md:26–37.
- 2026-12-28 — `planning-naming-doc-unindexed`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-04.
- 2026-12-28 — `generated-module-branches`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `notifications-anymail-wiring-split`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `billing-feature-gate`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `billing-admin-org-filter`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `forms-tenant-isolation-evidence`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `tenant-suite-default-role`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `crm-null-org-legacy`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `public-read-marker-mixins`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `listings-publish-org-fallback`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `stale-isolation-narratives`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `orgs-invitation-notification-failure`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `readonly-admin-computed-fields`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `webhook-unmatched-event-policy`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `cli-module-name-branches`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `startup-presence-guard-copies`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `throttle-rate-merge-copies`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `readme-flag-coverage`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-02.
- 2026-12-28 — `api-renderer-parser-pinning`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `superuser-escape-spelling`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `adapter-restates-manifest-validation`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `test-ticket-ids-in-identifiers`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `test-harness-parity`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-10-16.
- 2026-12-28 — `pyproject-residue`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `manifest-option-residue`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-11-03.
- 2026-12-28 — `structured-log-fields`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: 2026-10-16.
- 2026-12-28 — `markdownx-shared-mount`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `tenant-authorization`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `option-schema-and-validation`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `unauthenticated-status-code`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `module-error-http-mapping`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `startup-checks-and-errors`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `upward-name-references`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `throttle-attachment`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `optional-sender-guard`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `module-dependency-direction`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `capability-collection`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `command-flag-conventions`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `dependency-spec-sources`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `secret-env-var-names`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `session-and-host-names`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `model-basics`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `template-folder-depth`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `test-file-names`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `ticket-ids-in-shipped-source`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `constraint-purpose-tokens`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.
- 2026-12-28 — `contract-vintage-identity`: unverified (resolved retained) — Historical acceptance evidence unbound. See §12. Last verified: not recorded.

<details>
<summary>Earlier reconciliation and intervening maintenance (historical, not current totals)</summary>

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

</details>
