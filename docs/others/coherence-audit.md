# Coherence Audit — Cross-Module Conformance

Audited: `90fb85ef98f6159b0ba2729963b44a95ae33d25c` (v90) · 2026-11-20 · working tree clean at inspection · visibility public (carried from prior verified hosting metadata) · prompt: deep-coherence-audit v4 · passes: 4 · stopping reason: independent inventory, comparative probes, source counterchecks and prior-ID reconciliation finished for the stated scopes. External artifacts and broader source obligations remain · run: partial

Reconciled: 2026-12-18 · no re-run · user decision `decisions.md § Operating Scale` applied as the declared operating profile of deep-coherence-audit v5 · `core-module-name-references` remainder moved to the roadmap module-names watch (see the dated disposition table).

Source basis is the clean tracked tree of 2,030 paths. This report's earlier version and the companion reports were opened after the independent checkpoint. Six parallel reviews collected the initial evidence, followed by distinct cold verification on high-impact cards. The lead auditor applied the finding gates and reviewed the merged evidence. Check references are source observations or prior dated evidence. No project tests, gates, generators, builds or services ran.

## 1. Orientation and coverage

QuickScale is a Python 3.14 CLI and generator, Django 6 runtime, published UI kit and workspace of twelve embedded modules. Supported settings include the monorepo, installed core/CLI/kit, standalone distributions, native and Docker development, and Railway/PostgreSQL production. Fresh starter projects use Django templates, htmx, Alpine CSP and declared React islands. User-owned copies adopt applicable changes separately.

Decisions is the tie-breaker. Module Conventions, the extension contract, design system, validation and release policies own their specific rules. Forms retention and purge-history import illustrate comparable database-operation boundaries. Blog and Listings illustrate kit page metadata. The gate catalog and distributed package catalog serve different discovery scopes. Actual deployment settings, required branch protections, third-party behavior, project-owned bytes and build output were unavailable.

The earlier source basis was `f7b918cc6044433d9b2f0a047e52aea3971a802a`. The delta contains 17 commits including one merge, with 25 files changed outside audit reports. SA473 and SA479 change restore retry/finalization and their declared proof. Nine commits changing orgs source add orgs-bound manual evidence. Roadmap rebalances and recorded decisions change governance, not runtime. The earlier SA468 adoption claim was corrected after ancestry and timestamp checks.

From 2025-11-20 through the audited branch, non-merge changed-path occurrences included 4,539 in core, 2,205 in CLI, 1,392 in orgs and 680 in billing. These counts include bulk work and only inform scope.

### Population register

| Population | Membership | Inspected / total | Context and limits |
| --- | --- | ---: | --- |
| modules | Shipped module manifests | 12/12 | analytics, auth, backups, billing, blog, crm, forms, listings, notifications, orgs, social, storage. Manifest directories, workspace paths and core catalog agree. |
| cli | Registered Click command tree | 22/22 | Root, deploy and DR groups. Nineteen command leaves. Django commands are counted separately. |
| django-commands | Django management command subclasses | 19/19 | Backups 9, billing 1, forms 2, orgs 6, storage 1. Django builtins and underscore support files are outside this roster. |
| http | Module HTTP and operation families | 12/12 | Six ordinary JSON module families, two signed webhook adapters, one CSV path and 14 first-class paginated collections. Module roles overlap. |
| ui | Shipped UI module declarations | 12/12 | Nine ordinary shell page families and three supporting/admin/email roles. Starter Profile, SEO and form field populations have separate denominators. |
| generated | Tracked core generator template sources | 88/88 | 87 mapped sources and one intentional theme README exclusion. Three dynamic output classes compared separately. |
| deployment | Supported production cache contexts | 2/2 | Railway with Redis or with the database cache. Native Poetry and Docker launchers are development and verification contexts. |
| validation | Full validation execution contexts | 4/4 | Local serial, local parallel, hosted branch CI and tag publish. 26 registered gates and 17 member package manifests, excluding the root orchestration manifest. |
| release | Coordinated build entry points | 6/6 | Make, hosted tag, hosted E2E, manual publish, global install, installed-wheel smoke. Four public distributions, five prep routes and two staged publication paths. |
| adoption | Generated project contract declaration identities | 150/150 | 107 manual, 19 package, 21 informational, 3 managed. 282 nested entries. Per-entry adoption behavior remains partial. |
| host-example | Reusable host extension example | 1/1 | The linked copyable project-owned extension example. Downstream projects are external. |

### Namespaces and vocabulary

| Scope | Allocator and consumer | Effective comparison |
|---|---|---|
| Module and package identity | Manifests, package metadata, catalog, runtime composition | App labels, distributions, import names and env names are separately governed. Approved stem migrations have bounded exceptions. |
| Generated paths | Emission mapper, selected manifests, filesystem, migration classifier | Fixed scaffold roots and normalized Python package names share one output scope; the package-name rule refuses a name that matches a scaffold root. Dynamic outputs have three observed classes. |
| Command namespace | Click registrations and Django discovery | 22 Click help nodes and 19 module commands are scoped independently. No duplicate name found. |
| Route and role semantics | Managed URLconfs, Django reverse, canonical org-role helper, shared JSON handler | Compare route paths apart from reverse names and role vocabulary apart from endpoint capability. |
| Adopted state | Project and module declarations, CLI state and vintage gate | Adoption IDs persist. Applicability is commit-bound and the evidence class changes the proof needed. |

### Aspect activation and coverage

Source-observed cells are labeled with their coverage. A completed pair is bounded by the named contract. Population discovery does not establish behavior beyond that pair.

| Population | Aspect | Activation | Coverage |
| --- | --- | --- | --- |
| modules | [A](#modules-a) | active | complete |
| modules | [B](#modules-b) | active | partial |
| modules | [C](#modules-c) | active | partial |
| modules | [D](#modules-d) | active | partial |
| modules | [G](#modules-g) | active | partial |
| modules | [L](#modules-l) | active | complete |
| modules | [M](#modules-m) | active | partial |
| modules | [O](#modules-o) | active | partial |
| modules | [R](#modules-r) | active | partial |
| modules | [S](#modules-s) | active | pending |
| modules | [T](#modules-t) | active | partial |
| modules | [V](#modules-v) | active | partial |
| cli | [A](#cli-a) | active | complete |
| cli | [D](#cli-d) | active | partial |
| cli | [E](#cli-e) | active | partial |
| cli | [J](#cli-j) | active | partial |
| cli | [K](#cli-k) | active | partial |
| cli | [O](#cli-o) | active | partial |
| cli | [R](#cli-r) | active | partial |
| cli | [T](#cli-t) | active | partial |
| django-commands | [J](#django-commands-j) | active | partial |
| http | [E](#http-e) | active | partial |
| http | [F](#http-f) | active | partial |
| http | [H](#http-h) | active | partial |
| http | [I](#http-i) | active | partial |
| http | [K](#http-k) | active | partial |
| http | [S](#http-s) | active | partial |
| http | [T](#http-t) | active | partial |
| http | [V](#http-v) | active | partial |
| ui | [A](#ui-a) | active | partial |
| ui | [M](#ui-m) | active | partial |
| ui | [O](#ui-o) | active | partial |
| ui | [P](#ui-p) | active | partial |
| ui | [Q](#ui-q) | active | partial |
| ui | [R](#ui-r) | active | partial |
| generated | [A](#generated-a) | active | complete |
| generated | [L](#generated-l) | active | partial |
| generated | [O](#generated-o) | active | partial |
| generated | [R](#generated-r) | active | partial |
| generated | [U](#generated-u) | active | complete |
| deployment | [B](#deployment-b) | active | partial |
| deployment | [T](#deployment-t) | active | complete |
| validation | [M](#validation-m) | active | partial |
| validation | [N](#validation-n) | active | partial |
| release | [U](#release-u) | active | partial |
| adoption | [R](#adoption-r) | active | partial |
| host-example | [O](#host-example-o) | active | complete |
| host-example | [U](#host-example-u) | inert | — |
| deployment | [P](#deployment-p) | inert | — |
| release | [Q](#release-q) | inert | — |

## 2. Machine-readable index

The fenced JSON uses the JSON subset of YAML. Older population identifiers retain their historical scope.

```yaml
{
  "schema": "coherence-audit/v3",
  "prompt": "deep-coherence-audit/v4",
  "run": "partial",
  "audited": "90fb85ef98f6159b0ba2729963b44a95ae33d25c",
  "snapshot_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c on v90, clean before audit output, 2030 tracked paths",
  "populations": [
    {"id": "modules", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped module manifests"},
    {"id": "cli", "size": 22, "inspected": 22, "unknown": 0, "discovery": "Registered Click command tree"},
    {"id": "django-commands", "size": 19, "inspected": 19, "unknown": 0, "discovery": "Django management command subclasses"},
    {"id": "http", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Module HTTP and operation families"},
    {"id": "ui", "size": 12, "inspected": 12, "unknown": 0, "discovery": "Shipped UI module declarations"},
    {"id": "generated", "size": 88, "inspected": 88, "unknown": 0, "discovery": "Tracked core generator template sources"},
    {"id": "deployment", "size": 2, "inspected": 2, "unknown": 0, "discovery": "Supported production cache contexts"},
    {"id": "validation", "size": 4, "inspected": 4, "unknown": 0, "discovery": "Full validation execution contexts"},
    {"id": "release", "size": 6, "inspected": 6, "unknown": 0, "discovery": "Coordinated build entry points"},
    {"id": "adoption", "size": 150, "inspected": 150, "unknown": 0, "discovery": "Generated project contract declaration identities"},
    {"id": "host-example", "size": 1, "inspected": 1, "unknown": 0, "discovery": "Reusable host extension example"}
  ],
  "historical_populations": ["authoring-guides", "cli-commands", "commands", "docs-content", "dr-backup-connection-consumers", "generator-templates", "inbound-webhooks", "json-collections", "kit-consuming-modules", "manifest-wiring-fields", "module-page-bases", "org-page-shells", "organization-creation-transports", "post-commit-senders", "project-contract-steps", "readonly-admin-classes", "retirement-surfaces", "saas-selection-ui", "scripts-gates", "template-declaring-modules", "tenant-admin-classes", "tenant-isolation-suites", "tenant-models", "test-settings", "theme"],
  "coverage": [
    {"population": "modules", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Scope is declared module identities and the reopened rule 37 sites."},
    {"population": "modules", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full derived-option, override and runtime boot matrix pending."},
    {"population": "modules", "aspect": "C", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full dynamic reference and extension dependency census pending."},
    {"population": "modules", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full downstream distribution and failure cases pending."},
    {"population": "modules", "aspect": "G", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete relationship and migration semantics remain."},
    {"population": "modules", "aspect": "L", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Source layout only. Built contents covered in U."},
    {"population": "modules", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full rule-by-rule control acceptance and branch requirement evidence remain."},
    {"population": "modules", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full authoring and maintained prose claims remain."},
    {"population": "modules", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full installation/version/removal matrix remains."},
    {"population": "modules", "aspect": "S", "activation": "active", "coverage": "pending", "runs_sampled": 0, "last_basis": null, "note": "Review effective retries, queues and cancellation."},
    {"population": "modules", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete client and process lifetime census remains."},
    {"population": "modules", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Derived copies, restore, export and downstream policy remain."},
    {"population": "cli", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Scope is CLI path and backend target selection."},
    {"population": "cli", "aspect": "D", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full schema, subprocess stream and long-running failures remain."},
    {"population": "cli", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full vendor trust and operator privilege contexts remain."},
    {"population": "cli", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Remaining exceptional exits and cancellation/signal handling."},
    {"population": "cli", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Broader vendor and log consumers remain."},
    {"population": "cli", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Emitted and maintained docs beyond verified examples remain."},
    {"population": "cli", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete prior-project recovery matrix remains."},
    {"population": "cli", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full timeout, overlap and historical checkpoint behavior remains."},
    {"population": "django-commands", "aspect": "J", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full error and dry-run effects across the broader set remain."},
    {"population": "http", "aspect": "E", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full role/path matrix, downstream overrides and sensitive policy leads remain."},
    {"population": "http", "aspect": "F", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full rollback/failure evidence pending."},
    {"population": "http", "aspect": "H", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full protocol/version/error matrix remains."},
    {"population": "http", "aspect": "I", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete budget and actual upstream delivery behavior remain."},
    {"population": "http", "aspect": "K", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full log fields, label and redaction coverage remain."},
    {"population": "http", "aspect": "S", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Real provider redelivery and ordering remain unknown."},
    {"population": "http", "aspect": "T", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete capacity, deadlines and callback recovery remain."},
    {"population": "http", "aspect": "V", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full lifecycle across stores, restore and provider copies remains."},
    {"population": "ui", "aspect": "A", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Downstream reverse use and whole generated resolver remain."},
    {"population": "ui", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Actual browser checks and future usage discovery remain."},
    {"population": "ui", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "All historical/downstream copies remain."},
    {"population": "ui", "aspect": "P", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Exhaustive routes, noindex and browser/assistive evidence remain."},
    {"population": "ui", "aspect": "Q", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Complete locale and page format census remains."},
    {"population": "ui", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Donor and mixed-release behavior remains."},
    {"population": "generated", "aspect": "A", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Scope is package versus scaffold root collisions."},
    {"population": "generated", "aspect": "L", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Emitted combinations and historical actual output remain."},
    {"population": "generated", "aspect": "O", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Remaining instructions and adopters."},
    {"population": "generated", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Older consumers and lockfile combinations pending."},
    {"population": "generated", "aspect": "U", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "827de734a150ffeb413b0029a9845ec977ec1951", "note": "Built 0.90.0 candidate: a 12-module generation emitted 91 files against the 91 mapped outputs (89 template-backed plus the lock and registry entries), with only the offline-probe-skipped poetry.lock absent and the Blog island shim present; lockstep pins >=0.90.0,<0.91.0, five managed regions and 12 byte-identical core manifests."},
    {"population": "deployment", "aspect": "B", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Full deployment overrides and rollback remain."},
    {"population": "deployment", "aspect": "T", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Scoped bootstrap contract only. No deployed outcome verified."},
    {"population": "validation", "aspect": "M", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Effective execution and full policy controls unavailable."},
    {"population": "validation", "aspect": "N", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Actual required checks and undeclared control discovery remain."},
    {"population": "release", "aspect": "U", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "827de734a150ffeb413b0029a9845ec977ec1951", "note": "0.90.0 candidate artifacts verified (8-file manifest, 4 wheels and 4 sdists, coordinated dependency ranges and installed smoke); the TestPyPI promotion gate is source- and fixture-verified with hosted execution unobserved; the closeout check is delivered and fixture-tested, and has not run on the tag; remote approval and provenance remain (SA397)."},
    {"population": "adoption", "aspect": "R", "activation": "active", "coverage": "partial", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Individual manual acceptance and old project state replay remain."},
    {"population": "host-example", "aspect": "O", "activation": "active", "coverage": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "External copies remain beyond repository visibility."},
    {"population": "host-example", "aspect": "U", "activation": "inert", "reason": "This sample is copied into a host project and is not independently built or published."},
    {"population": "deployment", "aspect": "P", "activation": "inert", "reason": "Production cache configurations concern service initialization. The generated frontend has its own population."},
    {"population": "release", "aspect": "Q", "activation": "inert", "reason": "Build stations allocate package and artifact identity. Locale presentation is not part of their shared contract."}
  ],
  "items": [
    {"id": "cli-update-journal-check-at-operation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "cli", "cost": ["defect"], "members_affected": ["apply", "deploy railway"], "rule_ref": "Plan/Apply Contract, update journal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical", "architectural"], "first_seen": "2026-11-20", "last_verified": "2026-11-29", "verification_basis": "SA505 rechecks the update journal under the apply lock before adoption and both mutation entries; SA506 takes the shared lock before deploy's admission, re-reads the update journal and the apply recovery ledger under it, binds the deployment files, declared contract-check witnesses, frontend package, workspace, lock and Vite metadata, desired YAML and state as the admitted snapshot, holds the acquisition through the adoption write and remote phase, and refuses a competing holder, a changed admitted input or a changed state before the first Railway call, before each mutating setup dispatch and before source submission; the adoption write rechecks the admitted state bytes at its save boundary and only the exact payload it wrote advances the expected snapshot; remove already rechecks under its lock. quickscale_cli/tests/commands/test_deploy_admission.py creates a journal and a ledger after the early check and proves both refusals before any remote step, and test_operation_admission.py covers apply and update", "confidence": "high for apply, medium for deploy"},
    {"id": "cli-dr-execute-failure-exit", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": ["dr execute"], "rule_ref": "Implementation Contract, exit status", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-23", "verification_basis": "SA520 makes quickscale dr execute record and print the same human/JSON payload and return failure when a selected surface ends failed or partial; a failed receipt write also fails without printing the aggregated report; completed surfaces and intentional skips stay successful, and manual_required stays a reported follow-up; focused command tests cover human failure, the persisted JSON payload, a returned partial status with later work still attempted, an unavailable env-var surface, a receipt failure, a resumed completed surface preserved after an earlier hard failure and the existing success/skip controls", "confidence": "high"},
    {"id": "forms-option-checkbox-single-value", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["option-backed checkbox"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA530 renders an option-backed checkbox field as a radio group on the form page and rejects a submission carrying several values for a choice field with a field error on both the form page and the JSON API; the optionless boolean checkbox keeps its literal true/false payload and existing scalar records are unchanged. Focused integration tests in quickscale_modules/forms/tests/test_scalar_field_contract.py pin the exclusive rendering, the repeated-parameter and JSON-list rejections without writes, and the single-value acceptances through both entry points", "confidence": "high"},
    {"id": "cli-local-schema-migration-role", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "tax"], "members_affected": ["native existing-project apply", "current native examples"], "rule_ref": "Decisions, One-Shot Command-Env Contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-29", "verification_basis": "SA516 routes the native existing-project and --no-docker apply migration and cache-table children through quickscale_core.runtime.privilege.privileged_command_environment, so each child selects its sanctioned one-shot mode with QS_RUNTIME_DB_URL cleared while the caller and ordinary serving keep the restricted runtime role; createcachetable is a no-op for non-database caches. Focused CLI tests pin both privileged child environments, the unchanged serving environment, the migration-failure short circuit and the cache-table failure path, and the generated README, production-settings cache example, .env.example runtime-role guidance, user, development and Docker-workflow guidance show the same one-shot prefixes", "confidence": "high"},
    {"id": "orgs-promotion-atomicity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "django-commands", "cost": ["defect"], "members_affected": ["orgs SaaS promotion"], "rule_ref": "Module Conventions rule 17", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA529 gives the promotion pass to a called support operation (management/commands/_promotion.py) that owns one transaction.atomic() over the used-slug snapshot and every personal-organization slug write; the command keeps its arguments and prints the returned report lines only after that transaction commits, and --dry-run computes the same candidates without writing. The behavioral control interrupts the second Organization.save in a transaction=True PostgreSQL test and verifies both personal slugs keep their original values with no updated summary printed (red against the pre-fix autocommit loop); successful, idempotent and preview runs keep their pinned output", "confidence": "high"},
    {"id": "production-readiness-predeploy-cache", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "T", "population": "deployment", "cost": ["defect", "ambiguity"], "members_affected": ["database cache configuration"], "rule_ref": "Generated Operations and Railway readiness wording", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-22", "verification_basis": "SA495 adds quickscale_core.runtime.settings.database_cache_table_missing and generated readiness answers 503 while the selected BaseDatabaseCache table is absent; predeploy.sh runs createcachetable unconditionally so Django's command creates the table from CACHES and is a no-op for Redis; focused runtime-facade and generator template tests pin missing, present and Redis selections", "confidence": "high"},
    {"id": "billing-dashboard-subscription-actions", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["portal control", "cancel control"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-15", "verification_basis": "SA537 renders the dashboard portal control as a CSRF-protected POST form to the owner-only billing/dashboard/portal/ action, which calls the existing organization-scoped billing portal session service, stores the validated hosted URL in the session bound to the active organization, and redirects to the same-origin billing/dashboard/portal/continue/ page whose explicit link opens the hosted portal under the generated CSP form-action 'self' policy, while Stripe enforces the hosted session's own expiry. It links the cancel control to the billing/dashboard/cancel/ confirmation page whose POST requires the explicit confirmation value when a cancellable current subscription exists before calling the existing cancellation service and redirecting to the dashboard; missing or wrong confirmation answers 400 without a service call and a missing or non-cancellable subscription redirects to the dashboard. Both actions reuse the dashboard's login and owner-role guard with POST and CSRF enforcement and the quickscale_billing_portal throttle scope shared with the JSON endpoints (429 retry feedback); the existing JSON endpoints keep their contracts, and quickscale_modules/billing/tests/test_dashboard_actions.py covers the subscribed owner's same-origin portal continuation and confirmed cancellation, unusable provider URLs, confirmation refusal, denied non-owner roles, CSRF refusal, rendered-form submission with CSRF enforcement, shared throttle budget and 429 feedback, anonymous login redirects, the unsubscribed view and service-error handling", "confidence": "high"},
    {"id": "starter-auth-links-by-route", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "tax"], "members_affected": ["profile auth links"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-23", "verification_basis": "SA497 resolves the starter Profile's six account destinations by their named routes through quickscale_core.runtime.urls.installed_module_context, gated on the Auth module's enabled setting and per-route reverse success; the resolver matrix covers enabled, disabled, absent and one unresolved route, and the rendered Profile matrix, driven by the generated root URLconf and context processor, with the managed URLconf writer's output built from the Auth manifest's declared URL includes, covers all six links, no links, a switched-off Auth module and one missing link; an enabled project without the managed include renders none. The pinned generated-page PNG lane passes with the snapshot fixture supplying the six links. The profile template carries no /accounts/ literal, and the user-owned adoption is recorded as the manual contract step starter-account-links-by-route", "confidence": "high"},
    {"id": "api-nested-note-object-validation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect"], "members_affected": ["contact nested note POST", "deal nested note POST"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA534 validates both parsed bodies are objects in the nested contact and deal note actions before merging the authoritative URL parent, reporting a non-object body through the normal validation error before any write; the org-scoped parent lookup still runs first (a foreign parent stays 404) and a body-supplied parent key never overrides the URL parent or its organization. Parametrized array/string/number/boolean/null, URL-parent-override and foreign-parent controls live in quickscale_modules/crm/tests/test_views.py (TestNestedNoteObjectValidation)", "confidence": "high"},
    {"id": "billing-webhook-retry-error-class", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["defect", "ambiguity"], "members_affected": ["billing signed webhook"], "rule_ref": "Module Conventions rule 26", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-15", "verification_basis": "SA538 runs verified event dispatch through the Stripe client adapter's error boundary inside the receipt's processing try: a transient provider failure becomes the module's base BillingError (500 billing_error), the WebhookEvent receipt keeps processed=False with the processing error, a later delivery of the same event resumes processing and returns the non-duplicate acknowledgement while a following delivery is a duplicate, and malformed payloads and missing required fields keep BillingWebhookError (400 webhook_payload_invalid) while signature errors keep 400 webhook_signature_invalid. Controls in quickscale_modules/billing/tests/test_webhook_failure_classification.py cover subscription and invoice provider outages, unavailable retrieval, malformed payload input, valid retry and deduplication, and the webhook view's responses", "confidence": "high"},
    {"id": "coverage-policy-context-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect", "ambiguity"], "members_affected": ["hosted CI", "tag publish"], "rule_ref": "Validation Policy, coverage thresholds", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-21", "verification_basis": "branch CI and tag publish run make test-cov REQUIRE_BACKUPS_COVERAGE=1 after provisioning the restricted profile and mapping its exported QS_BACKUPS_DB_* names to the recipe; hosted unit lanes report with UNIT_COVERAGE_REPORT_ONLY=1; scripts/test_coverage_contexts.py pins both steps and their preceding setup, and runs the real recipe against a passing aggregate and a below-floor file in local serial, local parallel and both hosted contexts; the restricted backups phase passes serially; hosted execution itself is unobserved, and six pre-existing files remain below the 80% per-file floor on v90, owned by Track 3 deliveries", "confidence": "high"},
    {"id": "rendered-frontend-lint-publish-parity", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["defect"], "members_affected": ["tag publish"], "rule_ref": "Release Gates Policy, full publish coverage", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-22", "verification_basis": "the registered frontend-proof gate runs scripts/lint_frontend.sh, the rendered ESLint and TypeScript proof behind branch CI's make lint-frontend, before scripts/frontend_proof.sh installs, type-checks and builds the generated project; scripts/test_frontend_lint_publish_parity.py derives the branch-CI script from the Makefile and pins the generated recipe and publish step; a lint-only probe failed at the lint phase while the clean proof passed locally", "confidence": "high"},
    {"id": "scoped-module-test-profile", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "M", "population": "validation", "cost": ["defect", "ambiguity"], "members_affected": ["scoped make test"], "rule_ref": "Validation Policy module integration criteria", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-05", "verification_basis": "SA504 delegates the make test module section to make test-integration, so make test -- --modules and make MODULE=<name> test -- --modules provision the owned restricted PostgreSQL profile and keep the integration runner's coverage policy; a focused K=/ARGS= run passes --no-cov, publishes no coverage report and requires a collected test (single-module _QS_REQUIRE_TESTS, all-module _QS_REQUIRE_ANY_TESTS), and pytest exit 5 succeeds only for a permitted subset. The focused dispatch, selector, empty-selection, retry-record and inherited-selector scrub controls pass (173 tests); hosted workflows were not executed.", "confidence": "high source; medium outcomes"},
    {"id": "cli-apply-docker-migration-phase", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": ["Docker apply"], "rule_ref": "Apply startup and migration step contract", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical", "architectural"], "first_seen": "2026-11-20", "last_verified": "2026-11-29", "verification_basis": "The merged SA511(b) A1–A3 delivery separates apply startup (skip_migrations=True) from the migration stage, which is the only apply schema owner while standalone up still migrates. The v90 drill observed the migration stage once after startup, and the verified retry re-proved the recorded Compose, daemon, volume and database target before completing it; the CLI Docker E2E file passed twice consecutively (21 passed, 8 deselected each) and left no test-namespace .owner record.", "confidence": "high"},
    {"id": "dynamic-island-output-ownership", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "L", "population": "generated", "cost": ["defect", "ambiguity"], "members_affected": ["generated island shim"], "rule_ref": "Generated File Ownership inventory", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical", "architectural"], "first_seen": "2026-11-20", "last_verified": "2026-11-20", "verification_basis": "the emitter's dynamic-output owner map, the actual generated tree and the migration classification controls ran on 2026-11-20", "confidence": "high"},
    {"id": "public-page-seo-head", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": [], "rule_ref": "Design System, Pages and SEO", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-18", "verification_basis": "SA501 classifies the generated starter home, SA535 the billing pricing page, SA536 the anonymous auth utility pages, SA567 the Social public pages and SA576 the public forms: FormPageView is classified public and supplies a canonical build_seo object (absolute request-path canonical, query string ignored) from the active form title and description, suppressing build_seo raises the public-page template error, and missing, inactive and slugless forms return 404 with no canonical; controls in quickscale_modules/forms/tests/test_page_metadata.py with the forms test shell mirroring the generated shell head", "confidence": "high scoped"},
    {"id": "forms-configurable-fields-accessible-feedback", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect"], "members_affected": ["visible form fields"], "rule_ref": "Design System accessibility", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA531 associates every visible field's help and errors with its control or named group: _field_rows computes the kit renderer's {id}_helptext/{id}_error ids (normal-case ids; a numeric suffix is allocated when a control id already owns the normal-case id) and aria-describedby (help then error) once per row, the kit tags render describedby/invalid on scalar controls and the boolean checkbox and describedby on radio-group fieldsets with invalid on each radio, radio help text renders, and errors render as one qs-alert-error container per field. The rendered-DOM matrix in quickscale_modules/forms/tests/test_field_feedback.py rejects a visual-only error and accepts named group-level descriptions across every visible kind; hidden fields are excluded", "confidence": "high"},
    {"id": "blog-taxonomy-navigation-head", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["defect", "ambiguity"], "members_affected": ["htmx tag link"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-18", "confidence": "high source", "verification_basis": "SA554 makes blog taxonomy and pagination navigation ordinary full-page loads: card tag links and pagination links are plain anchors with no htmx swap or pushed URL, and the list, category and tag views no longer serve a results fragment, so JS-on, JS-off, history-restore and direct loads of a URL all render that URL's own complete head. Controls in quickscale_modules/blog/tests/test_views.py (TestBlogFullNavigation), test_js_off.py (TestEveryLoadPathReturnsTheFullPage) and test_seo.py (TestBlogRenderedHead) pin the plain anchors, the full page on htmx-header and history-restore requests, and the rendered title/canonical/robots head. Hosted browser execution was not observed."},
    {"id": "analytics-request-policy-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "http", "cost": ["defect"], "members_affected": null, "rule_ref": "Documented request analytics policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA533 preserves only the context the analytics policy reads (actor, session) in the shared Forms submission service, resolving the session actor when an adapter presented an anonymous actor by capture time, so staff exclusion and signed-in identity apply on the public page and the JSON adapter alike with no authentication added to either public endpoint; excluded, eligible and anonymous controls on both routes live in quickscale_modules/forms/tests/test_analytics_request_policy.py", "confidence": "medium"},
    {"id": "extension-example-registration-idempotence", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "host-example", "cost": ["defect"], "members_affected": ["client extensions example"], "rule_ref": "Project extension example registration instructions", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-25", "verification_basis": "SA550 uses a stable receiver and dispatch UID; the focused regression calls registration twice and observes one delivery; existing copied code requires manual adoption", "confidence": "high"},
    {"id": "auth-single-allauth-mount", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "ui", "cost": ["collision", "tax"], "members_affected": ["nested auth mount"], "rule_ref": "Module Conventions rule 41", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-15", "verification_basis": "SA568 removes the nested allauth include from the Auth URLconf so direct allauth owns the account routes under accounts/ and the module URLconf owns only its profile routes under quickscale_auth; the manifest keeps direct allauth first and the module URLconf second under the shared prefix. quickscale_modules/auth/tests/test_routes.py exercises effective nested paths with Auth enabled and disabled plus the global and namespaced reverse names, while scripts/module_conventions/_routes_urls.py expands nested module URLconfs and rejects duplicate paths and repeated target mounts while accepting distinct routes under a shared prefix; rejecting and accepting controls run in scripts/tests_module_conventions/test_routes.py", "confidence": "high core, unknown downstream use"},
    {"id": "release-testpypi-promotion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["ambiguity", "tax"], "members_affected": ["tag publish"], "rule_ref": "Publish Procedure phase 6", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-11-20", "last_verified": "2026-11-23", "verification_basis": "SA547 makes the tag workflow's TestPyPI upload blocking and adds an unprivileged verify-testpypi job that re-checks the downloaded candidate's checksum companion and exact inventory, then reconciles every candidate filename and SHA-256 against TestPyPI's JSON API with a bounded retry budget; publish-pypi needs build, candidate-smoke and verify-testpypi, so a failed staging upload, changed file or missing index evidence stops production promotion before the PyPI environment approval; quickscale_core/tests/test_publish_trigger.py pins the job graph and scripts/test_check_release_published.py rejects a partial TestPyPI upload; the hosted jobs themselves were not executed; the manual publish.sh prod route keeps its verified-candidate exact-file check and operator approval", "confidence": "high"},
    {"id": "workspace-static-roster-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "members_affected": ["local serial", "local parallel", "tag publish", "Make dispatch"], "rule_ref": "Gate registry and workspace package scope", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-11-20", "last_verified": "2026-12-05", "verification_basis": "SA503 derives the lint, format and typing lanes from the roster's generated per-gate section lists and removes the hand-written full-context section flags; the roster check reconciles the root Poetry dependency name and path and each member manifest's normalized distribution against the roster; a fixture distribution reaches the dry-run dispatch, a fixture exclusion removes only its gate, and the quiet make check lists derive from the same roster", "confidence": "high"},
    {"id": "core-module-name-references", "kind": "rule-violation", "status": "decided", "verification": "confirmed", "aspect": "C", "population": "modules", "cost": ["ambiguity", "tax"], "members_affected": ["core lifecycle fallback", "legacy records reader", "retained journal default"], "rule_ref": "Module Conventions rule 37 and roadmap decision", "check": {"kind": "conformance", "state": "proposed", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-11-17", "last_verified": "2026-11-20", "confidence": "high"},
    {"id": "module-enabled-switch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["ambiguity"], "members_affected": ["Notifications configured provider profile"], "rule_ref": "Module Conventions rule 1", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": null, "last_verified": "2026-12-16", "verification_basis": "SA569 retains the configured ANYMAIL map while off: the adapter emits the provider map from the configured-profile predicate while backend selection stays enabled-gated, so the off state keeps the console EMAIL_BACKEND. test_configured_live_profile_off_surface_is_characterized requires the exact on-state ANYMAIL map in the off dict; test_configured_notifications_profile_retains_anymail_while_off expects no parity violations under the configured profile, and the dropping-adapter control still rejects an off branch that drops settings; the service refusal controls hold the live backend constant in both states", "confidence": "high", "reopened": true, "regressed": false},
    {"id": "cli-compose-target-identity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "cli", "cost": ["defect", "ambiguity"], "members_affected": ["direct Compose with a renamed checkout"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-23", "verification_basis": "SA509 resolves the effective Compose identity through Compose's own config output and uses it for up, apply, down, logs, ps, shell and manage. Census resolution: the resolved model supplies the project name, service container names, fixed host ports and volume identities; the volume census, ownership validation, port probe and teardown consume it, and only matching project/logical/physical volumes are removed. Child digest validation: the apply child up and the step-13 migration child validate the parent's resolved digest before container lookup and refuse a mismatch. Launch name pin: up passes the checked project name with --project-name and replays the frozen config JSON on stdin with -f -, disabling dotenv and stripping orphan/env-file selectors. Teardown, including the apply stale-volume preflight, requires the frozen model, stops only declared services and keeps its managed-network cleanup (external networks are retained), and fails closed when the model cannot be resolved. Focused CLI, Docker-utility and Compose-replay tests cover renamed and same-slug checkouts, the digest handoff, unreadable image inputs, declared/empty/failed-model teardown and the PORT preflight; hosted wrappers were not executed", "confidence": "high"},
    {"id": "module-json-action-input-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "population": "http", "cost": ["ambiguity"], "members_affected": ["two orgs JSON actions"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-26", "verification_basis": "SA566 routes both bodyless orgs JSON actions through the shared OrgApiBaseView JSON policy before mutation: an empty byte body is valid, a nonempty unsupported media type answers 415, malformed JSON answers 400, an oversized JSON body answers the shared 413 error, and decoded null, arrays and scalars answer the shared object-shape 400; the supplied bytes are read from the effective request boundary, including a terminated WSGI stream without a Content-Length, so a supplied body is not mistaken for an absent one, and the role denial answers before the handler body check under CSRF enforcement while payload-consuming org actions keep the parser answer. The orgs-scoped manual contract step sa566-bodyless-json-input-policy-v2 records the embedded-module adoption. Focused tests cover both actions, each refusal without mutation, the terminated-WSGI-body cases, the oversized-body and media-precedence cases, the anonymous 401 challenge and the CSRF-enforced 403 precedence", "confidence": "high"},
    {"id": "cli-development-child-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "population": "cli", "cost": ["ambiguity"], "members_affected": ["shell", "manage"], "rule_ref": "Implementation Contract, exit codes", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-28", "verification_basis": "SA558 makes the shell and manage failure paths return 1 for a child failure with the original status in the redacted diagnostics, keeps wrapper usage errors at 2, and records the status matrix for automation; focused CLI tests cover success, child status 2, usage status 2, launch failure and the supported interactive interrupts.", "confidence": "high"},
    {"id": "cli-container-failure-diagnostics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "K", "population": "cli", "cost": ["ambiguity", "tax"], "members_affected": ["noninteractive shell", "noninteractive manage"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-28", "verification_basis": "SA558 replays captured child stdout and stderr once on stderr through the shared redaction policy, never repeats already streamed TTY output, and preserves the original failure status; the nested apply and CLI diagnostics tests cover both streams, redaction, encoding and the settlement guidance.", "confidence": "high"},
    {"id": "cli-remove-keep-data-option-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "cli", "cost": ["ambiguity", "tax"], "members_affected": ["remove keep-data option help"], "rule_ref": "Implementation Contract module removal", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-01", "verification_basis": "SA559 aligns the remove option help, long help, runtime warning, Implementation Contract and user manual: removal never runs reverse migrations or drops tables, the module's tables, rows and migration records remain, where the module has Django migrations reverse migrations run before removal after the full --plan is inspected, its target database and affected apps are confirmed, and a backup is taken because Django also reverses dependent apps' migrations, the post-removal note says compatible module code must be restored before a reverse plan can be reviewed, --keep-data only hides the retained-data guidance, and the warning names the quickscale_<module> app label; focused help and output tests pin the wording", "confidence": "high"},
    {"id": "starter-rendering-guides-current", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "ui", "cost": ["ambiguity", "tax"], "members_affected": ["implementation matrix", "user manual", "generated README", "Forms manifest", "CRM readme"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-25", "verification_basis": "SA560 aligns current starter guidance with Django templates and declared islands, dates legacy React guidance, and records informational README adoption; existing project-owned copies remain outside automatic update", "confidence": "high"},
    {"id": "forms-required-control-semantics", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["ambiguity", "tax"], "members_affected": ["select", "radio", "textarea"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-13", "verification_basis": "SA531 exposes required at the browser on every equivalent scalar control: select, textarea and each radio (including the option-backed checkbox radio group) now render required=row.field.required like the text-like inputs, while the service keeps enforcing required on both entry points. The optionless boolean checkbox deliberately carries no native required because unchecked submits the valid scalar false. The rendered-DOM matrix in quickscale_modules/forms/tests/test_field_feedback.py rejects text/select inconsistency across dynamic types and accepts optional controls and boolean semantics; no stored-data change", "confidence": "high"},
    {"id": "module-snapshot-scalar-coercion", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "population": "modules", "cost": ["tax"], "members_affected": ["analytics", "backups", "billing", "notifications"], "rule_ref": "Module Conventions rules 3 and 42", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-16", "verification_basis": "SA557 removes scalar constructors over manifest-declared settings from the analytics, backups, billing and notifications snapshot factories so each reads its manifest-validated settings directly; notifications keeps str() only for Django's unvalidated EMAIL_BACKEND (not manifest-declared, pinned at its startup boundary), notifications and social keep tuple() immutable copies of validated list settings, backups keeps its free-function builder returning the core-owned BackupPolicySnapshot port, and projected-secret accessors outside snapshot factories are unchanged. The rule 42 scanner in scripts/module_conventions/_settings_snapshots.py now rejects bool/float/int/str wrappers over manifest-declared settings in snapshot factory arguments in _settings.py while accepting direct reads and tuple/list sequence copies; keyword and qualified wrapper spellings are outside the detector (no shipped factory uses them); test_settings_snapshot_wrapped_read_controls pins the rejecting, nested, function-builder and accepting controls, and each module suite pins direct typed reads, missing-setting AttributeError and wrong-typed values preserved without coercion with startup validation unchanged", "confidence": "high"},
    {"id": "coordinated-release-build-roster", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "members_affected": ["Make full build"], "rule_ref": "Gate registry coordinates membership and order", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-22", "verification_basis": "the generated workspace include carries WS_RELEASE_DIRS in release_packages() order, and make build/make clean dispatch over it with the core wheel on the shared build_core_wheel.sh step; scripts/test_workspace_packages.py runs the real make build in a disposable tree, compares its ordered build calls with release_directories(), reads the same fixture registry through the shell/JSON export and, in an isolated process, scripts/prepare_publish.py's import-time package list, adds a fixture distribution and removes the kit, proves a dry run executes nothing and a failed release cleanup aborts both targets without building, and keeps a null-release_order package out; the five peer build-loop sources are inspected, not executed; the focused workspace-package suite ran 2026-11-22", "confidence": "high"},
    {"id": "release-wheel-dependency-rewrite-parity", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "U", "population": "release", "cost": ["tax"], "members_affected": ["five wheel preparation stations"], "rule_ref": null, "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["architectural"], "first_seen": "2026-11-20", "last_verified": "2026-11-26", "verification_basis": "SA548 stages the E2E wheel build, the global-install station and the installed-wheel provisioner through scripts/prepare_publish.py, so one roster edit reaches every wheel consumer; the E2E workflow and global-install station restore through restore --all --if-safe and the installed-wheel provisioner applies the same preparation to its disposable stage. coordinated_packages() rewrites a roster sibling path dependency to the caret pin and refuses a mismatched name; check_release_wheel_metadata.py keeps the artifact-side invariant; focused controls cover the shared preparation, the real workflow step restore after a failure and a retry over retained state, and the safe-restore refusals", "confidence": "high"},
    {"id": "generated-lockstep-floor-release-patch", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "population": "generated", "cost": ["ambiguity", "tax"], "members_affected": ["nonzero patch generation"], "rule_ref": "Publish Procedure version integrity", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-25", "verification_basis": "SA549 gives generated Core and UI and CLI path replacements the same full release floor; scaffold and CLI tests cover zero and nonzero patch floors, rejection of an earlier wheel patch, and a valid offline Poetry lock kept byte-identical after deploy preflight", "confidence": "high scoped"},
    {"id": "root-poetry-venv-scope", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "N", "population": "validation", "cost": ["ambiguity", "tax"], "members_affected": ["UI", "devtools"], "rule_ref": "Development guide root environment policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-05", "confidence": "high source, medium cost", "verification_basis": "SA503 adds quickscale_ui/poetry.toml and derives scripts/check_workspace_environments.py from the roster: eligible members are scanned for nested .venv directories and a root-only poetry.toml control, the devtools environment exclusion is honored, and focused fixtures cover the root-only state, a nested member, a newly registered package and the named exception"},
    {"id": "orgs-view-as-kit-controls", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "population": "ui", "cost": ["tax"], "members_affected": ["orgs VIEW-AS partial"], "rule_ref": "Design System template and style policy", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-12-14", "verification_basis": "SA555 renders the orgs shell VIEW-AS banner through qs_alert, qs_alert_title, qs_alert_description and qs_button inside the same CSRF-protected POST form to quickscale_orgs:debug_exit_root, shares the warning message partial with the admin change list's Django-admin messagelist warning and admin button form, declares the orgs-view-as-kit-controls manual adoption step for the shipped orgs templates, and keeps both predicates superuser-only through debug_as_active; quickscale_modules/orgs/tests/test_debug.py covers kit markup, native submit keyboard semantics, exit posting and role availability, while quickscale_core/tests/test_module_page_style_contract.py discovers shell-owned module templates from _shell.py, rejects inline style attributes and raw buttons in normal module UI templates and excludes admin, account and email trees; live tests ran locally in the focused suites", "confidence": "high"},
    {"id": "forms-admin-anonymous-status-documentation", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "population": "modules", "cost": ["ambiguity", "tax"], "members_affected": ["Forms README"], "rule_ref": "Module Conventions rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "first_seen": "2026-11-20", "last_verified": "2026-11-26", "verification_basis": "SA556 aligns the Forms README with the shared session challenge used by the admin views; the existing Forms access tests distinguish anonymous 401, insufficient-role 403, disabled API 404 and permitted access", "confidence": "high"},
    {"id": "generated-package-tests-namespace", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "A", "population": "generated", "cost": ["collision", "defect"], "members_affected": ["explicit plan package", "explicit YAML package"], "rule_ref": "Generator destination ownership and reserved stems", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["technical"], "first_seen": "2026-11-20", "last_verified": "2026-11-20", "confidence": "high", "verification_basis": "file_utils.validate_package_name is the one rule for plan, YAML validation and direct generation; plan, YAML and generator rejecting controls cover django, tests and frontend; accepting controls generate a default and a distinct explicit package and pass manage.py check"},
    {"id": "user-manual-plan-section", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["defect", "ambiguity"], "population": "docs-content", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": null, "check": {"kind": "docs-parity", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["tech"], "members_affected": null},
    {"id": "paged-collection-stable-order", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["defect"], "population": "json-collections", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md:244-256 (rule 9)", "check": {"kind": "structural", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "the collection ordering contract test and the CRM/forms PostgreSQL integration suites ran 2026-11-19", "members_affected": ["crm-companies", "crm-contacts", "crm-stages", "crm-deals", "crm-contact-notes", "crm-deal-notes", "forms-forms", "forms-submissions"]},
    {"id": "post-redirect-get", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "modules", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": null, "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "members_affected": ["forms"]},
    {"id": "module-page-main-landmark", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "open-world"}, "handoff": [], "members_affected": ["analytics"]},
    {"id": "kit-select-accessible-name", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["defect"], "population": "module-page-bases", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": null, "check": {"kind": "template-structure", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["tech"], "members_affected": ["orgs"]},
    {"id": "contract-step-class-runtime-only", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": "project_contract.yml header (class definitions and the runtime-adoption clause)", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "the focused vintage-gate controls and the live gate ran 2026-11-19", "members_affected": ["sa373b-scheduled-enabled-setting-v2", "sa373b-scheduled-enabled-setting-analytics-v2", "sa373b-scheduled-enabled-setting-crm-v2", "sa373b-scheduled-enabled-setting-forms-v2", "sa373b-scheduled-enabled-setting-storage-v2"]},
    {"id": "post-commit-send-failure-status", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "F", "cost": ["ambiguity"], "population": "post-commit-senders", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": "decisions.md:687-693 (post-commit sender failure policy and public forms exception)", "check": {"kind": "behavioural", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "the focused forms and core contract suites ran 2026-11-19; the retained orgs invitation checks stay the policy control", "members_affected": ["forms"]},
    {"id": "generator-shadowed-admin-templates", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "L", "cost": ["tax"], "population": "generator-templates", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": null, "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "verification_basis": "the focused generator suite ran the structural guard's rejecting and accepting controls on 2026-11-19", "members_affected": ["templates/admin/index.html.j2", "templates/admin/app_index.html.j2"]},
    {"id": "settings-reader-coercion-defaults", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "B", "cost": ["tax", "ambiguity"], "population": "modules", "first_seen": "2026-11-18", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md:103-104 (rule 3)", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "handoff": [], "verification_basis": "focused module-conventions controls and the live-tree check ran 2026-11-19", "members_affected": ["blog", "social"]},
    {"id": "dr-backup-connection-guard-pairing", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "B", "cost": ["defect", "ambiguity"], "population": "dr-backup-connection-consumers", "first_seen": "2026-11-17", "last_verified": "2026-11-20", "rule_ref": "module_architecture.md:149-153 (capture and restore; the post-restore target reuses the guarded connection)", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": ["tech:dr-restore-target-identity-unchecked"], "members_affected": null},
    {"id": "module-runtime-step-help-text", "kind": "rule-violation", "status": "superseded", "verification": "confirmed", "aspect": "R", "cost": ["ambiguity"], "population": "project-contract-steps", "first_seen": "2026-11-19", "last_verified": "2026-11-29", "rule_ref": "project_contract.yml:102-117 (SA463 runtime-adoption clause, runtime_adoption_since 0.90.0)", "check": {"kind": "vintage-gate", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "members_affected": ["backups"], "scope_evidence": "SA468 predates SA463 activation"},
    {"id": "view-as-banner-coverage", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "E", "cost": ["defect", "ambiguity"], "population": "org-page-shells", "first_seen": "2026-11-15", "last_verified": "2026-11-20", "rule_ref": "decisions.md:807-811; organizations.md:667", "check": {"kind": "conformance", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "verification_basis": "focused orgs and kit suites ran 2026-11-17", "members_affected": ["analytics", "billing", "theme"]},
    {"id": "orgs-ui-kit-dependency", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "C", "cost": ["defect", "tax"], "population": "kit-consuming-modules", "first_seen": "2026-11-15", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md:777-786; module_architecture.md:209", "check": {"kind": "dependency", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "focused module-conventions suite and live-tree check ran 2026-11-17", "members_affected": ["orgs"]},
    {"id": "manifest-declared-surface", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "L", "cost": ["tax", "ambiguity"], "population": "manifest-wiring-fields", "first_seen": "2026-10-13", "last_verified": "2026-11-17", "rule_ref": "module_architecture.md:376-385; module_conventions.md:818-820", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "regressed": true, "verification_limit": "source conforms at 68d55acb (SA423 refuses spa_routes by name; test_manifest_loader.py:2727-2736 is the negative control); the control was not run by this audit and no run evidence was supplied", "members_affected": null},
    {"id": "spa-retirement-residue", "kind": "drift", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "retirement-surfaces", "first_seen": "2026-11-15", "last_verified": "2026-11-20", "rule_ref": "module-extension.md:764-771; module_conventions.md:818-820; module_architecture.md:376-385", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "verification_basis": "focused module-conventions suite and live-tree check ran 2026-11-17", "members_affected": null},
    {"id": "notifications-template-extension-answer", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "template-declaring-modules", "first_seen": "2026-11-15", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md:951-965; module-extension.md:498-500", "check": {"kind": "documentation", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "verification_basis": "focused module-conventions suite ran 2026-11-17", "members_affected": ["notifications"]},
    {"id": "deploy-cancellation-exit-code", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "cost": ["defect", "ambiguity"], "population": "cli-commands", "first_seen": "2026-11-03", "last_verified": "2026-11-20", "rule_ref": "commands/interaction.py:10-18; user_manual.md:567", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current source recheck", "members_affected": null},
    {"id": "command-failure-exit-contract", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "J", "cost": ["defect", "ambiguity"], "population": "commands", "first_seen": "2026-11-04", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md rule 17", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current source recheck", "members_affected": null},
    {"id": "publish-context-conformance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "U", "cost": ["tax", "ambiguity"], "population": "scripts-gates", "first_seen": "2026-11-04", "last_verified": "2026-11-20", "rule_ref": "release_gates_policy.md:101-115", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current registry implication recomputed", "members_affected": ["check-module-app-declaration", "check-gate-suites"]},
    {"id": "http-api-shape", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "H", "cost": ["tax", "ambiguity"], "population": "json-collections", "first_seen": "2026-09-26", "last_verified": "2026-11-20", "rule_ref": "module_conventions.md rule 9", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "regressed": true, "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current source recheck", "members_affected": null},
    {"id": "saas-workspace-selection-policy", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "P", "cost": ["tax", "ambiguity"], "population": "saas-selection-ui", "first_seen": "2026-11-04", "last_verified": "2026-11-20", "rule_ref": "decisions.md:162-174,705", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current template/session recheck", "members_affected": null},
    {"id": "saas-organization-creation-cardinality", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "D", "cost": ["defect", "ambiguity"], "population": "organization-creation-transports", "first_seen": "2026-11-04", "last_verified": "2026-11-20", "rule_ref": "decisions.md:164; organizations.md:155", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior focused-suite evidence 2026-11-06 retained; current source recheck", "members_affected": null},
    {"id": "module-manifest-absence-guidance", "kind": "rule-violation", "status": "resolved", "verification": "confirmed", "aspect": "O", "cost": ["tax", "ambiguity"], "population": "authoring-guides", "first_seen": "2026-11-04", "last_verified": "2026-11-20", "rule_ref": "module_architecture.md:214; module-extension.md:857-870", "check": {"kind": "conformance", "state": "observed-in-source", "model": "contract-based"}, "handoff": [], "verification_basis": "prior doc-check evidence 2026-11-06 retained; current guide recheck", "members_affected": null},
    {"id": "core-cli-module-knowledge", "kind": "drift", "status": "accepted", "verification": "confirmed", "aspect": "C", "cost": ["tax"], "population": "modules", "first_seen": "2026-10-08", "last_verified": "2026-11-20", "rule_ref": "2026-10-13 acceptance retained; current module_conventions.md rule 37", "check": {"kind": "structural", "state": "observed-in-source", "model": "open-world"}, "handoff": ["arch"], "revisit_trigger": "thirteenth module or new module-named apply step", "members_affected": null},
    {"id": "theme-retired-error-shapes", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-11-20", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "members_affected": null},
    {"id": "theme-request-paths", "kind": "drift", "status": "superseded", "verification": "confirmed", "aspect": "P", "cost": ["tax"], "population": "theme", "first_seen": "2026-10-16", "last_verified": "2026-11-20", "rule_ref": "SA390 SPA retirement", "check": {"kind": "structural", "state": "observed-in-source", "model": "closed-world"}, "handoff": [], "members_affected": null},
    {"id": "planning-naming-doc-unindexed", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "O", "cost": ["tax"], "population": "docs-content", "first_seen": "2026-11-03", "last_verified": "2026-11-04", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "generated-module-branches", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "L", "cost": ["tax", "ambiguity"], "population": "generator-templates", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "notifications-anymail-wiring-split", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "B", "cost": ["tax"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "billing-feature-gate", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "H", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "billing-admin-org-filter", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["tax"], "population": "tenant-admin-classes", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "forms-tenant-isolation-evidence", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "M", "cost": ["tax"], "population": "tenant-isolation-suites", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "tenant-suite-default-role", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "M", "cost": ["tax"], "population": "test-settings", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "crm-null-org-legacy", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "G", "cost": ["tax", "ambiguity"], "population": "tenant-models", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "public-read-marker-mixins", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "listings-publish-org-fallback", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "D", "cost": ["ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "stale-isolation-narratives", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "O", "cost": ["tax"], "population": "tenant-isolation-suites", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "orgs-invitation-notification-failure", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "F", "cost": ["defect", "ambiguity"], "population": "modules", "first_seen": "2026-10-24", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "readonly-admin-computed-fields", "kind": "rule-violation", "status": "resolved", "verification": "unknown", "aspect": "E", "cost": ["defect", "tax"], "population": "readonly-admin-classes", "first_seen": "2026-11-02", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "webhook-unmatched-event-policy", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": "H", "cost": ["defect", "ambiguity"], "population": "inbound-webhooks", "first_seen": "2026-11-02", "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "cli-module-name-branches", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "startup-presence-guard-copies", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "throttle-rate-merge-copies", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "readme-flag-coverage", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-02", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "api-renderer-parser-pinning", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "superuser-escape-spelling", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "adapter-restates-manifest-validation", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "command-off-refusal-and-atomic", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "test-ticket-ids-in-identifiers", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "test-harness-parity", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-10-16", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "pyproject-residue", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "manifest-option-residue", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-11-03", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "structured-log-fields", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": "2026-10-16", "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "markdownx-shared-mount", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "tenant-authorization", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "option-schema-and-validation", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "unauthenticated-status-code", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "module-error-http-mapping", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "startup-checks-and-errors", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "upward-name-references", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "throttle-attachment", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "optional-sender-guard", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "module-dependency-direction", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "capability-collection", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "command-flag-conventions", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "dependency-spec-sources", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "secret-env-var-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "session-and-host-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "model-basics", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "template-folder-depth", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "test-file-names", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "ticket-ids-in-shipped-source", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "constraint-purpose-tokens", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"},
    {"id": "contract-vintage-identity", "kind": "drift", "status": "resolved", "verification": "unknown", "aspect": null, "cost": [], "population": null, "first_seen": null, "last_verified": null, "verification_limit": "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  ],
  "gaps": [
    {"id": 44, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "manifest-declared-surface", "note": "load-time refusal present; control not run by this audit"},
    {"id": 47, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "dr-backup-connection-guard-pairing", "note": "SA435 auto-discovering AST check; rejecting control is the pre-fix restore form, accepting controls capture and dry run"},
    {"id": 48, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "core-module-name-references", "note": "SA440 rule 37 string-form scan over core and kit; rejecting controls are the pre-SA438 restore-gate and purge-predicate forms, accepting controls runtime/urls.py and module_options.py"},
    {"id": 49, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": null, "note": "SA432 reissues the step as sa413-log-redaction-v2 and parses every module-level LOGGING block so every handler's filters list must name redaction; rejecting control is a mail_admins handler without it, accepting control the current templates"},
    {"id": 50, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "core-module-name-references", "note": "SA440 adds the kit to rule 37's corpus; _shell.py's orgs entries are listed with reason, trigger and fix"},
    {"id": 51, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "core-module-name-references", "note": "SA456 lists the cross-database site; check-module-conventions passes; rejecting control without the entry, accepting control _connection.py"},
    {"id": 52, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "settings-reader-coercion-defaults", "note": "SA464 rule 3 coercion clause and conditional-default clause; check-module-conventions exits 0 on the live tree; rejecting controls are the pre-fix blog reader and social conditional defaults, accepting controls are a raw read and an explicit null fallback"},
    {"id": 53, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "post-commit-send-failure-status", "note": "SA466 adds quickscale_core/tests/test_post_commit_sender_contract.py, which reads every shipped module's declared notification workflow (the rule 4 notification_templates key, covering orgs' injected sender) and requires a recorded policy with behavioural tests that assert their outcome; a second workflow in an existing module is a new key and fails until recorded. Forms' tests pin the recorded exception (submission kept, queued status, address-free warning for a raised error and a persisted provider failure) and the retained orgs HTML and JSON invitation checks pin the failed status; rejecting control is a synthetic second key through the same discovery, accepting controls are the shipped registry and the orgs checks"},
    {"id": 54, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "contract-step-class-runtime-only", "note": "SA463 watches quickscale_modules/<name>/src/ and refuses informational for core or shipped-module runtime changes; a core runtime step is package or manual, a shipped-module runtime step is manual and must bind every changed module with a modules/<name>/ target; the boundary keeps historical commits exempt. Rejecting controls are the pre-fix informational and core-pin-only shapes; accepting controls are the lockfile-only informational step, the package step and the bound manual step"},
    {"id": 55, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "generator-shadowed-admin-templates", "note": "SA462 adds a test_themes.py structural scan that rejects a root template shadowed by a common/ copy; the pre-fix root pair is the rejecting control, an unshadowed root template and a theme-specific override are accepting controls"},
    {"id": 56, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "kit-select-accessible-name", "note": "SA461 adds quickscale_core/tests/test_module_page_style_contract.py scans: no <main> in any module template, and every qs_select/qs_input/qs_textarea call has aria_label or an id with a label in the same or an enclosing branch (a sibling branch does not count); rejecting controls are the pre-fix analytics dashboard, the orgs members select, a removed branch label and a label moved to a sibling branch, accepting controls crm's base and the listings/forms controls"},
    {"id": 57, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "user-manual-plan-section", "note": "SA460 adds quickscale_cli/tests/test_docs_command_parity.py: Click-tree flags plus Django and shipped manage.py commands in current docs; rejecting controls are the pre-fix --overwrite and backups_create lines, accepting controls --output and the placeholder forms; required-env and list claims stay review-held"},
    {"id": 58, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "paged-collection-stable-order", "note": "SA465 adds the collection ordering contract test; it discovers every pagination_class collection and every paginate_queryset call, requires a unique final ordering term or a documented unique key, and requires core's StableOrderingFilter in place of DRF's raw OrderingFilter; rejecting control is a two-name contact ordering, accepting controls are orgs my-orgs and crm tags"},
    {"id": 59, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Cross-module post-redirect-get discovery", "linked_item": "post-redirect-get", "note": "SA564 adds the rule 53 post-redirect-get detector in scripts/module_conventions/_routes_post_redirect.py: it discovers every class-based Django view's post/form_valid success handler across the modules (auth, orgs, forms and billing carry the eligible HTML POSTs), accepts redirects and same-module redirect helpers, retains error-status renders and form_invalid refusals, and rejects a direct render after a saved POST; scripts/tests_module_conventions/test_post_redirect_get.py covers the accepting redirect and intended-error controls, the rejecting direct render and render helper, and the DRF and admin exclusions, and check-module-conventions passes on the live tree"},
    {"id": 60, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": null, "note": "SA474 rule 17 classifies flag-selected write modes and accepts a default read-only preview; test_preview_and_path_segments.py covers the rejecting no-preview writes and the accepting shipped reconciliation report"},
    {"id": 61, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "core-module-name-references", "note": "SA474 rule 37 reads module-named path segments and lists the three core `.quickscale/backups/` exceptions for SA478; the focused controls and the full module-conventions suite pass on v90"},
    {"id": 62, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "coverage-policy-context-parity", "note": "SA502 wires the shared combined coverage recipe into branch CI and tag publish with the restricted profile's connection; scripts/test_coverage_contexts.py pins both steps and their preceding setup, and exercises a passing aggregate with a below-floor file through the real recipe in local serial, local parallel and both hosted contexts; the hosted job itself was not executed"},
    {"id": 63, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "rendered-frontend-lint-publish-parity", "note": "The registered frontend-proof gate now runs scripts/lint_frontend.sh, the same rendered ESLint and TypeScript proof behind branch CI's make lint-frontend, before its existing install/type-check/build proof; scripts/test_frontend_lint_publish_parity.py pins the generated recipe and publish step, and a lint-only probe failed while the clean variants passed"},
    {"id": 64, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Workspace static scope", "linked_item": "workspace-static-roster-scope", "note": "the generated Make include carries WS_LINT_SECTIONS and WS_TYPECHECK_SECTIONS from the roster; lint, lint-fix, typecheck, format and quiet check dispatch iterate them, named exclusions remove only their gate, the roster check reconciles root Poetry dependency identities and member manifests, and the fixture-distribution and fixture-exclusion controls run the real Make dry-run dispatch"},
    {"id": 65, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "coordinated-release-build-roster", "note": "the Make full build and clean recipes derive membership and order from the release roster through the generated workspace include; the fixture-distribution control runs the real make build in a disposable tree for an added and a removed roster member, checks the ordered build calls and the shell/JSON and isolated prepare-publish inputs, and checks the cleanup failure and success paths, while a null release_order stays excluded"},
    {"id": 66, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Scoped module test profile", "linked_item": "scoped-module-test-profile", "note": "the make test module section delegates to make test-integration, so a scoped module run uses the owned restricted PostgreSQL profile and coverage policy; focused K=/ARGS= runs pass --no-cov and require a collected test, and the retry-record and inherited-selector scrub controls pass"},
    {"id": 67, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Off-switch profiles", "linked_item": "module-enabled-switch", "note": "SA569 retains the configured ANYMAIL map while off; the characterized off dict requires the exact on-state map (accepting control) and the configured-profile parity test expects no violations while the dropping-adapter control still rejects an absent off-state map (rejecting control)"},
    {"id": 68, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Scalar settings snapshot conversions", "linked_item": "module-snapshot-scalar-coercion", "note": "SA557 removes scalar casts over manifest-declared settings from the four snapshot factories (notifications keeps str() only for Django's unvalidated EMAIL_BACKEND) and makes the rule 42 scanner reject bool/float/int/str wrapping of declared settings in snapshot factory arguments in _settings.py; direct reads and tuple/list copies of validated lists are accepted, nested and function-builder wraps are rejected, keyword/qualified spellings are a documented detector limit, and each module suite pins the direct typed read with unchanged startup refusal of wrong types"},
    {"id": 69, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Command rollback", "linked_item": "orgs-promotion-atomicity", "note": "SA529 gives slug promotion a called-support transaction in management/commands/_promotion.py; the behavioral control interrupts the second slug write and verifies the first slug is unchanged, with successful, idempotent and preview runs pinned unchanged. The structural AST check still does not resolve called-support atomicity"},
    {"id": 70, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Optional starter route availability", "linked_item": "starter-auth-links-by-route", "note": "SA497 resolves the starter Profile's six account destinations by their named routes through quickscale_core.runtime.urls.installed_module_context, gated on the Auth module's enabled setting and per-route reverse success; the resolver matrix covers enabled, disabled, absent and one unresolved route, and the rendered Profile matrix, driven by the generated root URLconf and context processor, with the managed URLconf writer's output built from the Auth manifest's declared URL includes, covers all six links, no links, a switched-off module and one missing link. The profile template carries no /accounts/ literal."},
    {"id": 71, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Nested route ownership", "linked_item": "auth-single-allauth-mount", "note": "SA568 extends the rule 41 URL check in scripts/module_conventions/_routes_urls.py to expand module URLconfs through nested includes, discover effective route paths and their route names, and reject duplicate paths and repeated target mounts while accepting distinct routes under a shared prefix; scripts/tests_module_conventions/test_routes.py covers the rejecting and accepting controls, and the live auth tree passes the checker"},
    {"id": 72, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Public metadata presence", "linked_item": "public-page-seo-head", "note": "SA576 classifies the public form page public and supplies its canonical build_seo object from the active form title and description with an absolute request-path canonical (query string ignored); suppressing build_seo raises the public-page template error and missing, inactive and slugless forms return 404 with no canonical. With starter home, billing pricing, anonymous auth and social already classified, every inspected public family has adopted its classification; controls in quickscale_modules/forms/tests/test_page_metadata.py"},
    {"id": 73, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Visible field relationships", "linked_item": "forms-configurable-fields-accessible-feedback", "note": "SA531 adds the rendered-DOM matrix in quickscale_modules/forms/tests/test_field_feedback.py, which exercises every visible field kind for help/error relationships and required-state semantics (rejecting a visual-only error, accepting named group-level descriptions); kit tag attributes are pinned in quickscale_ui/tests/test_component_tags.py"},
    {"id": 74, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Staged operational exit status", "linked_item": "cli-dr-execute-failure-exit", "note": "SA520 records and prints the same human/JSON payload and returns failure when a selected surface ends failed or partial; a failed receipt write also fails without printing the aggregated report; completed surfaces and intentional skips stay successful, and manual_required stays a reported follow-up; focused command tests cover human failure, the persisted JSON payload, a returned partial status with later work still attempted, an unavailable env-var surface, a receipt failure, a resumed completed surface preserved after an earlier hard failure and the existing success/skip controls"},
    {"id": 75, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Update journal timing", "linked_item": "cli-update-journal-check-at-operation", "note": "SA505 rechecks the update journal under the apply lock before adoption and both mutation entries; the deploy tests seed the journal and apply recovery ledger after deploy's early check, and deploy refuses both under the shared lock before any remote step; remove already rechecks under its lock"},
    {"id": 76, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "linked_item": "dynamic-island-output-ownership", "note": "SA498 declares the island registry and managed shim family in the emitter's dynamic-output owner map and the migration classifier consumes it; the core actual-emitted-set test and the CLI classification/conformance tests pin generated-untouched/customized, the missing-counterpart case and a project-owned island control"},
    {"id": 77, "state": "open", "evidence": "observed-in-source", "title": "Nested collection envelopes", "linked_item": "http-api-shape"},
    {"id": 78, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Root-only environments", "linked_item": "root-poetry-venv-scope", "note": "scripts/check_workspace_environments.py discovers every eligible roster member plus the module workspace, fails on a nested .venv or a missing [virtualenvs] create = false, honors the devtools environment exclusion, and the hosted CI step calls make check-workspace-environments; fixtures cover the root-only, nested, newly registered and named-exception controls"},
    {"id": 79, "state": "closed", "evidence": "observed-in-source", "remedy": "implemented", "title": "Readiness and bootstrap parity", "linked_item": "production-readiness-predeploy-cache", "note": "SA495 makes readiness check the effective database cache table the pre-deploy bootstrap creates; the focused runtime-facade and generator template controls cover missing, present and Redis selections"}
  ],
  "counts": {"unique_confirmed_needing_work": 1, "cost_classes": {"defect": 0, "ambiguity": 1, "tax": 1, "collision": 0}, "prior_ids": 76, "prior_unverified": 49, "open_enforcement_gaps": 1, "coverage_states": {"complete": 7, "partial": 39, "pending": 1, "inert": 3}, "items_by_lifecycle": {"open": 0, "decided": 1, "resolved": 109, "superseded": 3, "accepted": 1}}
}
```

## 3. Summary table

**1 confirmed current item needs work.** Cost classes overlap: 0 defect, 0 collision, 1 contributor tax and 1 ambiguity. 1 enforcement gap remains. All 76 prior IDs were reconciled, including 49 whose prior lifecycle is retained with verification unknown.

| Rank and ID | Kind | Aspect / population | Cost | Affected / applicable | Status / confidence |
| --- | --- | --- | --- | --- | --- |
| 25 · [`core-module-name-references`](#core-module-name-references) | rule-violation | C / modules | ambiguity, tax | 0 unlisted / 13 prior scoped sites | decided / high |

Prior unverified IDs and remaining pairs appear in §§10 and 12.

## 4. Aspect sections

### A — Identity and shared namespaces

<a id="modules-a"></a>

#### modules / A

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | 12 declared app and package names align with discovery. Core and kit module names are governed by a scoped exception table. Persisted names and distributable names occupy distinct scopes. | module_catalog.py:48–108, module_conventions rules 2/33/37 | Scope is declared module identities and the reopened rule 37 sites. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Scope is declared module identities and the reopened rule 37 sites.

<a id="cli-a"></a>

#### cli / A

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | 22 named help nodes unique. Development startup and service lookup resolve the same effective Compose project and service identity. | main.py:26–63, cli_help.py, docker_workflows.md:18–27 | Scope is CLI path and backend target selection. |

**Qualifying differences.** None.

**Unknowns and scope.** Scope is CLI path and backend target selection.

<a id="ui-a"></a>

#### ui / A

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Both auth include branches are partitioned by effective account path: direct allauth owns its account routes under accounts/, the Auth module URLconf owns only its profile routes under quickscale_auth, and the starter Profile route ownership uses both namespaces. | auth/module.yml:100–108, auth urls.py:8–23, rule 41 | Downstream site-controlled URLconf use outside the shipped contract remains. |

**Qualifying differences.** None.

**Unknowns and scope.** Downstream site-controlled URLconf use outside the shipped contract remains.

<a id="generated-a"></a>

#### generated / A

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | All three package naming inputs enforce one package-name rule; scaffold roots are derived from the emission map plus the generated runtime and ignore roots. | file_utils.py:22–142, config_schema.py:141–157, emission_mapping.py:330–420 | Scope is package versus scaffold root collisions. |

**Unknowns and scope.** Scope is package versus scaffold root collisions.

### B — Configuration and feature policy

<a id="modules-b"></a>

#### modules / B

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12 enable declarations inspected. Default adapter settings are compared by source checks. All five snapshot producers read validated settings directly, with tuple copies of validated lists excepted. The supported non-default notifications case retains its provider map while off. | module_conventions rules 1/3/42, test_module_off_switch_parity.py:26–84 | Full derived-option, override and runtime boot matrix pending. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full derived-option, override and runtime boot matrix pending.

<a id="deployment-b"></a>

#### deployment / B

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Both effective production cache choices and migration environment reviewed. Launch command markers are one-shot by decision. | decisions.md:509–555, production.py.j2:253–282 | Full deployment overrides and rollback remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full deployment overrides and rollback remain.

### C — Dependencies and layering

<a id="modules-c"></a>

#### modules / C

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12 manifests and dependency declarations reconciled. Auth/orgs installation closure is deliberate and the direct import direction stays separately governed. | manifest/required_modules.py:70–84,130–169, module_conventions rules 39/43 | Full dynamic reference and extension dependency census pending. |

**Qualifying differences.** [`core-module-name-references`](#core-module-name-references)

**Unknowns and scope.** Full dynamic reference and extension dependency census pending.

### D — Public surface and semantic contracts

<a id="modules-d"></a>

#### modules / D

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12/12 services.py have explicit __all__, with 232 names including operations, types and constants. Selected signatures and returned values were traced. | module_conventions rules 4/23 and services.py declarations | Full downstream distribution and failure cases pending. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full downstream distribution and failure cases pending.

<a id="cli-d"></a>

#### cli / D

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Status plus four DR commands expose designated JSON. Other fourteen leaves do not. Staged failure and captured subprocess output checked. | status_command.py:63–70,136, dr_commands.py:80,133,380,538 | Full schema, subprocess stream and long-running failures remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full schema, subprocess stream and long-running failures remain.

### E — Authorization and trust

<a id="cli-e"></a>

#### cli / E

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Commands use a shared cancellation boundary. Native vs container DDL role behavior inspected. | decisions.md:509–555, interaction.py, development_commands.py | Full vendor trust and operator privilege contexts remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full vendor trust and operator privilege contexts remain.

<a id="http-e"></a>

#### http / E

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 46 ordinary JSON identities partition as 43 authenticated and 3 explicitly public. There are also two signed webhook identities and one CSV path. Checked representative settings and roles. | decisions.md JSON base contract, module_conventions rules 9/26/44 | Full role/path matrix, downstream overrides and sensitive policy leads remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full role/path matrix, downstream overrides and sensitive policy leads remain.

### F — Effects and transactions

<a id="http-f"></a>

#### http / F

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Selected domain writes and notification/provider effects were traced. Provider initiation and post-commit callbacks have distinct boundaries. | module_conventions rule 21, billing _webhooks.py:100–148, notifications services.py:191–236 | Full rollback/failure evidence pending. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full rollback/failure evidence pending.

### G — Data model basics

<a id="modules-g"></a>

#### modules / G

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 40 concrete model types, 40 display methods, 36 effective default orderings and four allowed omissions. 15 user relations, with 12 SET_NULL and three documented exceptions. | Module model sources, module_conventions rules 13/14/27 | Complete relationship and migration semantics remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete relationship and migration semantics remain.

### H — API and protocol shape

<a id="http-h"></a>

#### http / H

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 48 JSON route identities plus one CSV. All 14 first-class collections use shared pagination and unique effective ordering. Parser and provider paths differ in scoped cases. | module_conventions rules 9/26, conventions.py, test_collection_ordering_contract.py | Full protocol/version/error matrix remains. |

**Qualifying differences.** [`api-nested-note-object-validation`](#api-nested-note-object-validation), [`billing-webhook-retry-error-class`](#billing-webhook-retry-error-class)

**Unknowns and scope.** Full protocol/version/error matrix remains.

### I — Outbound integrations

<a id="http-i"></a>

#### http / I

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Stripe, Anymail/Resend and analytics adapter paths sampled for outbound error translation. Providers differ by capability and ownership. | decisions.md operational provider rules, billing _stripe_client.py, notifications and analytics services.py | Complete budget and actual upstream delivery behavior remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete budget and actual upstream delivery behavior remain.

### J — Commands and jobs

<a id="cli-j"></a>

#### cli / J

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 19 leaves and 3 groups enumerated. Six dev wrappers, six prompt workflows and four DR commands examined. | implementation_contract.md:139–175, test_help_tree.py:38–92 | Remaining exceptional exits and cancellation/signal handling. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Remaining exceptional exits and cancellation/signal handling.

<a id="django-commands-j"></a>

#### django-commands / J

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 19 command classes and flags searched. Three scheduled commands use one helper. Three DB-only mutating commands offer preview and all three own their batch atomic scope in called support. | module_conventions rule 17, rules_package.py:252–263, _package_commands.py:178–221,344–381 | Full error and dry-run effects across the broader set remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full error and dry-run effects across the broader set remain.

### K — Observability

<a id="cli-k"></a>

#### cli / K

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Four captured child contexts compared. The up, shell and manage paths preserve useful child diagnostics; shell and manage replay captured output on stderr through the shared redaction policy, and the DR adapter emits its classified failure message while withholding unmarked raw output. Interactive streams have a distinct path. | development_commands.py:561,657, _development_up_errors.py:71–101, _dr_adapter.py:45–65,101–119 | Broader vendor and log consumers remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Broader vendor and log consumers remain.

<a id="http-k"></a>

#### http / K

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Selected request telemetry and provider receipt semantics inspected. | analytics README and services.py, provider receipt handlers | Full log fields, label and redaction coverage remain. |

**Qualifying differences.** [`analytics-request-policy-conformance`](#analytics-request-policy-conformance)

**Unknowns and scope.** Full log fields, label and redaction coverage remain.

### L — Files, packaging and generation

<a id="modules-l"></a>

#### modules / L

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | 12/12 module manifests, pyprojects and READMEs present. Manifest settings and extension vocabularies are closed by rule. | module-extension.md:497–540,544–650, module_conventions rule 52 | Source layout only. Built contents covered in U. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Source layout only. Built contents covered in U.

<a id="generated-l"></a>

#### generated / L

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 88 source template files discovered, 87 mapped and one excluded theme README. All three dynamic output classes are declared in the map. | generated_file_ownership.md:50–64,151–157, emission_mapping.py:243–313,396–406 | Emitted combinations and historical actual output remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Emitted combinations and historical actual output remain.

### M — Tests and conformance

<a id="modules-m"></a>

#### modules / M

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Source guards for manifest, startup settings, snapshots, commands and test scope reviewed. Hosted tests did not run during this audit. | module_conventions rule 40, scripts/check_module_conventions.py | Full rule-by-rule control acceptance and branch requirement evidence remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full rule-by-rule control acceptance and branch requirement evidence remain.

<a id="ui-m"></a>

#### ui / M

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 4 browser proof groups, 7 data-free route entries and two in-use React parity peers reviewed from source. | public-pages.spec.ts, test_kit_island_parity.py:63–112 | Actual browser checks and future usage discovery remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Actual browser checks and future usage discovery remain.

<a id="validation-m"></a>

#### validation / M

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 17 package manifests inventoried and three module test runner entry contexts traced. Dedicated profiles serve intentional restricted or privileged purpose. | validation_policy.md:175–215,230–311, Makefile:493–615,692–834 | Effective execution and full policy controls unavailable. |

**Qualifying differences.** None; the scoped module test entry delegates to the owned runner (SA504).

**Unknowns and scope.** Effective execution and full policy controls unavailable.

### N — Tooling and parity

<a id="validation-n"></a>

#### validation / N

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Four full contexts and 26 registered gates inventoried. Full lint/type scope, environment scan, coverage and frontend lint compared. | gate_registry.json, check_gate_parity.py, validation_policy.md | Actual required checks and undeclared control discovery remain. |

**Qualifying differences.** None; the prior roster-scope and root-only-environment items are resolved by SA503.

**Unknowns and scope.** Actual required checks and undeclared control discovery remain.

### O — Documentation and governance

<a id="modules-o"></a>

#### modules / O

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12/12 READMEs and description fields checked for current client claims and selected access/on-off guidance. The Forms access matrix now matches the effective challenge. | module-extension.md, module README/manifest pairs, docs Command Parity test | Full authoring and maintained prose claims remain. |

**Qualifying differences.** None remaining in the scope of [`forms-admin-anonymous-status-documentation`](#forms-admin-anonymous-status-documentation).

**Unknowns and scope.** Full authoring and maintained prose claims remain.

<a id="cli-o"></a>

#### cli / O

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Help tests discover visible commands and require examples/options. Current remove and launcher guidance compared with runtime. | test_help_tree.py:38–92, test_docs_command_parity.py:33–56,94–114,232–256 | Emitted and maintained docs beyond verified examples remain. |

**Qualifying differences.** None remaining in the scope of [`cli-remove-keep-data-option-contract`](#cli-remove-keep-data-option-contract).

**Unknowns and scope.** Emitted and maintained docs beyond verified examples remain.

<a id="ui-o"></a>

#### ui / O

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Current user manual, generated README and advertised module rendering were compared to shipped Django entry points. | implementation_contract.md:124–136, frontend.md, generated README.md.j2 | All historical/downstream copies remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** All historical/downstream copies remain.

<a id="generated-o"></a>

#### generated / O

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Current generated setup and runtime guides were compared with selected emitted settings and route choices. | generated_project_structure.md, README.md.j2, OPERATIONS.md.j2 | Remaining instructions and adopters. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Remaining instructions and adopters.

<a id="host-example-o"></a>

#### host-example / O

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | One linked extension example under its explicit registration invariant. Automatic project generation is excluded today. | examples/client_extensions/README.md:5–17, module-extension.md:45–64 | External copies remain beyond repository visibility. |

**Qualifying differences.** None in this checked scope; the example registration finding is resolved.

**Unknowns and scope.** External copies remain beyond repository visibility.

### P — Frontend and clients

<a id="ui-p"></a>

#### ui / P

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12/12 module UI declarations, nine shell page families and three other roles. Seven SEO families, ten visible Forms kinds and all six Profile actions checked in scope. | design_system.md:85–95,143–179, shared-design-system.md:166–174 | Exhaustive routes, noindex and browser/assistive evidence remain. |

**Qualifying differences.** [`forms-option-checkbox-single-value`](#forms-option-checkbox-single-value), [`billing-dashboard-subscription-actions`](#billing-dashboard-subscription-actions), [`public-page-seo-head`](#public-page-seo-head), [`forms-configurable-fields-accessible-feedback`](#forms-configurable-fields-accessible-feedback), [`blog-taxonomy-navigation-head`](#blog-taxonomy-navigation-head), [`forms-required-control-semantics`](#forms-required-control-semantics), [`orgs-view-as-kit-controls`](#orgs-view-as-kit-controls)

**Unknowns and scope.** Exhaustive routes, noindex and browser/assistive evidence remain.

<a id="deployment-p"></a>

#### deployment / P

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| inert | Production cache configurations concern service initialization. The generated frontend has its own population. | generated production settings and deployment docs | No repeated user interface in this population. |

### Q — Locale and presentation

<a id="ui-q"></a>

#### ui / Q

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | One default language and mixed translation markup. No shipped second language identified. | design_system.md:154–157, generated settings/base, module templates | Complete locale and page format census remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete locale and page format census remains.

<a id="release-q"></a>

#### release / Q

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| inert | Build stations allocate package and artifact identity. Locale presentation is not part of their shared contract. | gate_registry.json, publish_procedure.md | No locale-carrying interface in this population. |

### R — Compatibility and retirement

<a id="modules-r"></a>

#### modules / R

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 12 current shipped modules match the catalog and package targets. Older generated callers retain user-owned frontend behavior. | module-extension.md:530–540, module_catalog.py:48–108 | Full installation/version/removal matrix remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full installation/version/removal matrix remains.

<a id="cli-r"></a>

#### cli / R

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Three pending-journal refusal consumers plus update recovery traced. Remove rechecks under the lock; apply and deploy recheck early and again under it before their protected writes. | plan-apply-system.md:209, _context_contract.py, _steps.py, deployment_commands.py, remove_command.py | Complete prior-project recovery matrix remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete prior-project recovery matrix remains.

<a id="ui-r"></a>

#### ui / R

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | New pages use Django templates and islands. Older projects adopt by vintage and own their copied starter files. | decisions.md:214–263, project_contract.yml:1490–1538 | Donor and mixed-release behavior remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Donor and mixed-release behavior remains.

<a id="generated-r"></a>

#### generated / R

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Generated Core and UI pins now use the full release floor, as does CLI path replacement; the independent publication verifier already used the full floor. | `runtime_pins.py`, `_dependency_write.py`, `check_release_published.py` | Older consumers and broader lockfile combinations pending. |

**Qualifying differences.** None remaining in the scope of [`generated-lockstep-floor-release-patch`](#generated-lockstep-floor-release-patch).

**Unknowns and scope.** Older consumers and lockfile combinations pending.

<a id="adoption-r"></a>

#### adoption / R

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | 150 declarations indexed, including 107 manual, 19 package, 21 informational and 3 managed. 282 nested adoption entries. Historical applicability gate reverified. | project_contract.yml:1–123, adoption_checks.py:583–716, _vintage_adoption.py:102–119 | Individual manual acceptance and old project state replay remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Individual manual acceptance and old project state replay remain.

### S — Asynchronous delivery

<a id="modules-s"></a>

#### modules / S

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| pending | Non-HTTP post-commit callbacks and scheduled delivery need a complete comparison. | module_conventions rules 16/17/21 | Review effective retries, queues and cancellation. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Review effective retries, queues and cancellation.

<a id="http-s"></a>

#### http / S

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Two signed boundary handlers traced through ordinary validation, ignored/duplicate receipt and provider failure branches. | module_conventions rule 26, billing and notifications webhook files | Real provider redelivery and ordering remain unknown. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Real provider redelivery and ordering remain unknown.

### T — Runtime lifetime and recovery

<a id="modules-t"></a>

#### modules / T

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Read-only and mutating operator scopes were compared in the management subgroup. Background child ownership and capacity are separate. | decisions.md DR and Notifications contracts, module command sources | Complete client and process lifetime census remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete client and process lifetime census remains.

<a id="cli-t"></a>

#### cli / T

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Crash/retry path examined around pending update, DR receipt and apply startup checkpoints. | _steps.py, dr_commands.py, plan-apply-system.md | Full timeout, overlap and historical checkpoint behavior remains. |

**Qualifying differences.** None remaining: the update-journal recheck now runs under the shared operation lock in apply and deploy.

**Unknowns and scope.** Full timeout, overlap and historical checkpoint behavior remains.

<a id="http-t"></a>

#### http / T

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Selected outbound client lifetime and failure behavior examined. | billing _stripe_client.py, notifications services.py, decisions.md:487–500 | Complete capacity, deadlines and callback recovery remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Complete capacity, deadlines and callback recovery remain.

<a id="deployment-t"></a>

#### deployment / T

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | Two cache branches traced through predeploy, liveness and readiness. Readiness now checks the effective database cache table; liveness remains process-only. | railway-config-as-code.md:65–74,187–189, predeploy.sh.j2:110–130, urls.py.j2:34–67 | Scoped bootstrap contract only. No deployed outcome verified. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Scoped bootstrap contract only. No deployed outcome verified.

### U — Build, release and artifact trust

<a id="generated-u"></a>

#### generated / U

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| complete | Source metadata, built 0.90.0 wheel contents and emitted artifact bytes reviewed against the installed candidate. | publish_procedure.md:29–55 | Bounded by the 0.90.0 candidate: 12 bundled manifests byte-identical, 91 emitted files against the 91 mapped outputs (89 template-backed plus the lock and registry entries) with only the offline-probe-skipped lockfile absent, and the lockstep pin ranges and kit stamp present. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Bounded by the 0.90.0 candidate; the offline probe does not resolve a lockfile, and no deployed outcome was verified.

<a id="release-u"></a>

#### release / U

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Four coordinated distributions, six full build routes, five wheel prep stations and two staged upload paths compared; the 0.90.0 candidate's 8-file manifest, coordinated ranges and installed smoke verified, and the staged order is source- and fixture-verified; the closeout check is delivered and fixture-tested. | workspace_packages.py:190–208, publish.yml:439–497, publish_procedure.md:550–557 | Remote approval and hosted provenance remain (SA397); the closeout check has not run on the tag, and artifact bytes were verified on the 0.90.0 candidate, while the hosted TestPyPI and PyPI jobs were not executed. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Remote approval and provenance remain.

<a id="host-example-u"></a>

#### host-example / U

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| inert | This sample is copied into a host project and is not independently built or published. | examples/client_extensions/README.md:7–11 | No distribution role for this member. |

### V — Data lifecycle and sensitive copies

<a id="modules-v"></a>

#### modules / V

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Module declarations and selected anonymization, purge and restore paths inspected. AppConfig owns module-specific declarations. | module_conventions rules 47–50, orgs apps.py:220–258 | Derived copies, restore, export and downstream policy remain. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Derived copies, restore, export and downstream policy remain.

<a id="http-v"></a>

#### http / V

| State | Observed effective contract | Source anchors | Coverage or exception |
| --- | --- | --- | --- |
| partial | Selected data retention, caller context and provider-copy paths inspected. | module_conventions rules 47–50, AppConfig capability consumers | Full lifecycle across stores, restore and provider copies remains. |

**Qualifying differences.** None in this checked scope.

**Unknowns and scope.** Full lifecycle across stores, restore and provider copies remains.

### Scenario probes

| Scenario | Peer outcomes | Evidence still needed |
|---|---|---|
| Add one more peer | CLI help discovery requires a new example. Tooling still needs manual gate membership edits while the full local build follows the release roster. An island declaration produces a managed shim classified by migration ownership, and a project island stays project-owned. | Verify a representative addition across all applicable consumers. |
| Upgrade or roll back | Apply, deploy and remove all recheck the pending update under the shared lock; deploy additionally binds the admitted deployment inputs and state and refuses a change before source submission. Package, mechanical and manual adoption have deliberately different proof. | Existing project lockfiles and prior artifacts, and provider-side interruption during a deploy. |
| An effect fails or loses acknowledgement | DR stores a partial receipt and returns failure after a selected surface fails; Billing's webhook can classify a dependency failure as invalid data. | Real provider retry and end-to-end replay remain unknown. |
| Configuration changes | Traced auth-on/off starter links, Redis/database-cache bootstrap and a non-default notifications settings projection. | Full startup combinations and host overrides. |
| Interruption or capacity | Traced Docker startup/migration checkpoints and the DB-only promotion path. | Broader queue, vendor and child process lifetime. |
| Add a public page | Module route ownership, kit metadata and generated browser lists are independently governed. | Complete page, assisted navigation and evidence coverage. |

## 5. Coherence items

<a id="cli-update-journal-check-at-operation"></a>

### Item 1 — Recheck pending update recovery at the mutation boundary

`cli-update-journal-check-at-operation` · rule-violation · resolved · [cli / T](#cli-t) · 3/3 non-update consumers · high confidence.

**Authority.** Plan/Apply Contract, update journal. **Cost.** defect.

Three consumers must refuse a pending update per implementation_contract.md:57. Remove checks pre-prompt and in lock (remove_command.py:659–663,713–729). Apply checks early and again under the shared lock before recording adoption and before both mutation entries (_context_contract.py:32–47, _steps.py:78–115, _context.py:406–475 and 729–742, _steps_lock.py:49–59). Deploy checks early and again under the shared lock before its adoption write or any remote effect, binds its deployment inputs and state as the admitted snapshot, and verifies the acquisition and snapshot immediately before the first Railway call, before each mutating setup dispatch and before source submission (deployment_commands.py:171–357). Fourth lifecycle member update resumes/owns. Source controls are test_update_journal.py:1529–1543, test_remove_command.py:267–298 and test_deploy_admission.py.

**Resolution.** SA505 gives apply the under-lock recheck before adoption and both mutation entries. SA506 gives deploy one shared admission acquisition before its adoption write and remote phase, with the update journal and apply recovery ledger re-read under it, the deployment files, declared contract-check witnesses, frontend package, workspace, lock and Vite metadata, desired YAML and state bound as the settled snapshot, the adoption write rechecking the admitted state bytes at its save boundary with only the exact payload it wrote advancing the expected snapshot, and pre-dispatch checks of the lock ownership and the admitted inputs before each mutating setup dispatch and source submission. The set is not a whole-tree hash; an edit outside it after the uncommitted-changes check remains outside the lock's protection. The deploy tests create the journal and ledger only when the lock is acquired and prove refusal before any remote step; gap 75 is closed.

**Conformance rule.** A mutation or deploy snapshot must verify update-journal absence while holding the operation lock or binding an equivalent immutable snapshot.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical, architectural.

<a id="cli-dr-execute-failure-exit"></a>

### Item 2 — Return failure after a selected DR surface fails

`cli-dr-execute-failure-exit` · rule-violation · resolved · [cli / J](#cli-j) · 1/1 staged executor, both output modes · high confidence.

**Authority.** Implementation Contract, exit status. **Cost.** defect, ambiguity.

At audit time, execute caught selected failure, persisted the partial recovery payload and exited 0 in both modes (dr_commands.py:254–312,315–326,496–519). Capture/plan/report success covers their performed action, execute preflight errors already raise. test_dr_commands.py:415–483 asserts 0 despite selected DB failure and unattempted media. Implementation contract 155–157 says 1 for command failure. User manual 523–541 and Railway operations 322–341 prescribe resume, no exception. Defect/ambiguity for ordinary shell automation. Preserve recording and return 1 on actual failed selected surface, retain success for completed and allowed no-op, classify manual-required separately. Change release notes and existing test, add JSON and human controls.

**Resolution.** SA520 makes `quickscale dr execute` store and print the same aggregated payload in human and `--json` modes, then return a failure status when a selected surface ends `failed` or `partial`; a failed receipt write also fails without printing the aggregated report. Completed surfaces and intentional skips keep their success status, and a `manual_required` surface remains a reported follow-up. Focused command tests cover one injected surface failure in human mode, the same persisted payload in JSON mode, a returned partial status with later work still attempted, an unavailable env-var surface, a receipt failure, a resumed completed surface preserved after an earlier hard failure and the existing success/skip controls.

**Conformance rule.** Each selected DR execution failure must return the documented failure status after writing the staged receipt.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="forms-option-checkbox-single-value"></a>

### Item 3 — Preserve the answer selected in the browser

`forms-option-checkbox-single-value` · drift · resolved · [ui / P](#ui-p) · 1/3 option-backed field controls · high confidence.

**Authority.** Scalar answer and field contract. **Cost.** defect.

Choice subtype frames 3 option-backed widgets: select and radio expose exclusive selection, checkbox allows concurrent selections; boolean checkbox exempt. Model forms/models.py:86-113 documents option-backed type, service services.py:474-489, :525-541 accepts one string, serializer/API tests exercise scalar model, and no skip/waiver. Marking multiple independent option-backed checkboxes in normal browser, then submitting, keeps only first via _submitted_payload views.py:431-449 and the success path :548-575 proceeds. Actual differing effect and user-visible data loss, no deployed counts. Proposed maintain scalar wire by rendering an exclusive widget for option-backed checkbox, and reject multiply supplied values at adapter boundary. Larger alternative changes service, JSON API, storage, CSV consumers to a list; expensive and incompatible. Accept unchanged boolean and existing scalar records, reject successful loss upon multiple selections, independently verify rendered controls and service acceptance. Responsibility forms maintainer.

**Conformance rule.** A field backed by a scalar answer must offer exclusive selection and must reject an over-cardinality submission. Boolean fields retain their current scalar behavior.

**Resolution.** SA530 renders an option-backed checkbox field as a radio group on the form page and rejects a submission carrying several values for a choice field at the service boundary on both the form page and the JSON API, without writing a submission; the optionless boolean checkbox keeps its literal true/false payload and existing scalar records are unchanged. Focused integration tests pin the exclusive rendering, the repeated-parameter and JSON-list rejections, and the single-value acceptances through both entry points.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="cli-local-schema-migration-role"></a>

### Item 4 — Apply the migration role contract to native launches

`cli-local-schema-migration-role` · rule-violation · resolved · [cli / J](#cli-j) · 1/4 launch contexts, plus four maintained examples · high confidence.

**Authority.** Decisions, One-Shot Command-Env Contract. **Cost.** defect, tax.

At audit time, four launcher contexts, native existing-project apply omits scoped DB command mode; Docker up, Docker CLI manage/indirect apply, generated Railway predeploy emit it. _runtime.py:62–79,98–114; core utils/poetry_env.py:8–31; _steps_helpers.py:13–19; _steps.py:526–543; development_commands.py:265–274,528–539,622–631; generated predeploy.sh.j2:56. Authority decisions.md:518–555,720–727. Local settings template 147–174 selects runtime URL when set or falls back to privileged URL, orgs apps.py:290–329 calls eager guard checks.py:145–181,218–249. Four local doc examples affected: generator README.md.j2:40,98,232 only clear runtime URL, main user_manual.md:696 leaves both unchanged. CLI emitted examples _steps.py:542 and remove_output.py:56 omit both. Generated OPERATIONS.md.j2:167–172 valid Railway example. Defect/tax, ordinary orgs native path can fail from DDL permissions or guard. Preserve guard and apply settled one-shot launcher rule; test normal native apply and fail-closed normal server.

**Resolution.** SA516 routes the native existing-project and `--no-docker` apply migration and cache-table children through `quickscale_core.runtime.privilege.privileged_command_environment`, so each child selects its sanctioned one-shot mode with `QS_RUNTIME_DB_URL` cleared and runs under the superuser `DATABASE_URL`; the caller and ordinary serving keep the restricted runtime role, and Django's `createcachetable` creates a table only for a database-backed cache. Focused CLI tests pin both privileged child environments, the unchanged serving environment, the migration-failure short circuit and the cache-table failure path, and the generated README, production-settings cache example, .env.example runtime-role guidance, user manual, development guide, Docker workflow guide and the CLI's next-step examples show the same one-shot prefixes.

**Conformance rule.** Every supported schema-migration launcher must select the one-shot command and database role policy for that invocation.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="orgs-promotion-atomicity"></a>

### Item 5 — Run slug promotion as one database operation

`orgs-promotion-atomicity` · rule-violation · resolved · [django-commands / J](#django-commands-j) · 1/3 database-only bulk commands with preview · high confidence.

**Authority.** Module Conventions rule 17. **Cost.** defect.

At audit time, the documented solo-to-SaaS command saved each changed slug inside its loop without a containing transaction. A later write failure under Django's normal autocommit could leave earlier slugs committed. Forms retention and purge-history import both placed their comparable database-only batch in called support and owned an atomic boundary. All three offered a write-free preview. Rule 17 has no progressive promotion exception.

See `docs/technical/module_conventions.md:453–480`, `docs/technical/organizations.md:65–76`, `quickscale_orgs_promote_to_saas.py:84–90,101–157`, forms `management/commands/_retention.py:41–103`, orgs `_purge_history.py:621–703` and orgs `tests/test_management_commands.py:145–258`. Those source ranges describe the audited revision; the command is now a thin wrapper over `management/commands/_promotion.py`, and the rollback control is named in the Resolution below. The AST check does not resolve transaction ownership in called services (`scripts/module_conventions/_package_commands.py:178–221,344–381`).

Keep the documented preview and give a called support operation ownership of the batch transaction. A proposed behavioral check interrupts the second write and verifies the first slug remains unchanged. Accept a successful run, an idempotent rerun and a preview with zero writes. Keep command arguments stable and report changes after their commit. Responsibility lies with orgs maintainers.

**Resolution.** SA529 moves the pass into `management/commands/_promotion.py`, which owns one `transaction.atomic()` over the used-slug snapshot and every personal-organization slug write; the command keeps `--dry-run` and its other arguments and prints each report line only after that transaction commits. The behavioral control interrupts the second `Organization.save` in a `transaction=True` PostgreSQL test and verifies both personal slugs keep their original values with no updated summary printed; it fails against the pre-fix autocommit loop. Successful, idempotent and preview runs keep their pinned output. The structural AST check still does not resolve called-support atomicity (gap 69 closes on the behavioral control).

**Evidence state.** Existing controls are source-observed; the SA529 rollback control is locally exercised on PostgreSQL. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="production-readiness-predeploy-cache"></a>

### Item 6 — Cover required bootstrap in the production readiness contract

`production-readiness-predeploy-cache` · rule-violation · resolved · [deployment / T](#deployment-t) · 2/2 production cache branches now share the bootstrap prerequisite · high confidence.

**Authority.** Generated Operations and Railway readiness wording. **Cost.** defect, ambiguity.

Rule violation, defect/ambiguity, high from static source. G/templates/predeploy.sh.j2:51–70 runs migrate plus createcachetable when Redis unset. G/templates/project_name/settings/production.py.j2:253–282 selects that DatabaseCache table. G/templates/project_name/urls.py.j2:43–61 checks database connection/migration plan only. OPERATIONS.md.j2:107–111 and docs/deployment/railway-config-as-code.md:187–189 say skipping predeploy prevents promotion; narrower URL docstring limits to outdated schema. A Redis-to-DB-cache switch with current migrations can answer ready after omitted bootstrap when cache table absent. No claim Railway skipped predeploy in production. Can align full readiness with configured prerequisite or narrow promise and verify successful predeploy in deploy orchestration. Existing runtime probe should exercise current migrations and missing cache table, accept Redis without DB cache or healthy database table, preserve DB-free liveness. Existing projects own urls.py so adoption required rather than overwrite. Technical hand-off.

The narrower source result is that readiness checks the same predicates across both cache configurations. Managed Railway predeploy failure aborts before readiness. The mismatch concerns skipped bootstrap or a configuration change with migrations already current.

**Resolution.** SA495 adds `quickscale_core.runtime.settings.database_cache_table_missing`, which reads the effective default `CACHES` entry and reports a missing table only for a `BaseDatabaseCache` subclass. The generated readiness view returns `503 NOT READY` while a migration is pending or that table is absent, and the generated `predeploy.sh` runs Django's `createcachetable` unconditionally so the command creates the table only for the database-backed cache and is a no-op for Redis. Focused runtime-facade and generator template controls pin a missing table, a present table, Redis and LocMem selection, a missing `LOCATION` and an unimportable backend; a generated URLconf endpoint test exercises `503`/`200`/Redis and zero-query liveness, and the generated-project start.sh smoke passes. The generated `README.md` and `OPERATIONS.md` state the expanded readiness contract. Existing projects adopt the `urls.py` and `predeploy.sh` edits through the manual `sa495-readiness-cache-bootstrap` step.

**Conformance rule.** A readiness probe described as a bootstrap backstop must account for mandatory initialization in the effective configuration. Process liveness remains independent.

**Evidence state.** Controls are source-observed and locally exercised; no deployed outcome was verified. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="billing-dashboard-subscription-actions"></a>

### Item 8 — Connect visible subscription controls to their actions

`billing-dashboard-subscription-actions` · drift · resolved · [ui / P](#ui-p) · 2/3 subscription-card actions wired · high confidence.

**Authority.** Interactive Billing dashboard workflow. **Cost.** defect.

At the audited revision, the subscribed dashboard rendered two enabled controls without a link, submitting form or shipped listener. Their data attributes had no other shipped application references. The no-subscription card's View plans link already resolved, and server endpoints existed for the separately documented operations.

See billing `templates/quickscale_billing/dashboard.html:103–123`, `views.py:265–317`, kit `templatetags/_controls.py:31–78` and `templates/qs_ui/button.html`. Reverified after reading the prior standalone lead.

Visible Billing actions must invoke the declared operation for the supported viewer/state. Wire accessible controls to the supported server operations or remove the controls until that flow exists. Behavioral acceptance exercises a subscribed owner's legitimate actions, insufficient-role handling and the existing no-subscription link. Keep the same endpoint/compatibility and confirmation contracts. Responsibility lies with Billing maintainers.

**Resolution.** SA537 wires the dashboard portal control to the owner-only `billing/dashboard/portal/` action, a CSRF-protected POST form that calls the existing organization-scoped billing portal session service, stores the validated hosted URL in the session bound to the active organization and redirects to the same-origin `billing/dashboard/portal/continue/` page whose explicit link opens the hosted portal under the generated CSP `form-action 'self'` policy; a missing, mismatched or non-HTTP(S) pending state redirects to the dashboard with an error message, while Stripe enforces the hosted session's own expiry. The cancel control links to the `billing/dashboard/cancel/` confirmation page whose POST requires the explicit confirmation value when a cancellable current subscription exists before calling the existing cancellation service and redirecting to the dashboard; a missing or wrong confirmation re-renders the page with `400` without calling the service, and a missing or non-cancellable subscription redirects to the dashboard. Both action views reuse the dashboard's login and owner-role guard, apply the shared `quickscale_billing_portal` throttle scope with `429` retry guidance before calling a service, keep the existing JSON endpoints and their permission, POST and CSRF contracts unchanged, and report service failures through Django messages; the no-subscription card keeps its View plans links. `quickscale_modules/billing/tests/test_dashboard_actions.py` covers the subscribed owner's same-origin portal continuation and confirmed cancellation, unusable provider URLs, explicit confirmation refusal, admin/member/viewer denials, missing-CSRF refusal, rendered-form submission with CSRF enforcement, shared JSON/HTML throttle budget and `429` refusals, anonymous login redirects, the unsubscribed view and service-error handling. `quickscale_core/src/quickscale_core/data/project_contract.yml` declares the `billing-dashboard-subscription-actions` manual adoption step and the CHANGELOG records the change.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="starter-auth-links-by-route"></a>

### Item 9 — Resolve optional auth navigation by its active routes

`starter-auth-links-by-route` · rule-violation · resolved · [ui / P](#ui-p) · 6/6 optional links · high confidence.

**Authority.** Module Conventions rule 41. **Cost.** defect, tax.

At the audited base, all 6/6 links on the generated Profile hardcoded auth module paths and rendered in a supported project with no auth. Rule 41 (module_conventions.md:848-881) prohibits module path literals in templates. Normal entry Starter urls.py.j2:64-81 + views.py.j2:13-18 + theme templates/profile.html.j2:16-74. Auth URLs enter only via manifest :100-108. CLI tests/test_plan_command.py:196-211 describes no-module selection. Billing comparator is a conditional route-name resolver, runtime/urls.py:119-174, but there are no shipped callers of modules.billing.url. Avoid claiming it provides a shipped working Billing link. Helper how-to is usable; actual base includes no module link and dashboard only lists badges. At the audited base, test_react_theme_integration.py:1110-1161 required the offending literal strings without resolver checks. Rule/acceptance: emit an optional destination only when the declared route resolves and module capability exists. Replace assertions with embedded-auth and no-auth render/resolver matrix; preserve public paths, reverse four allauth names and two QuickScale names; existing generated Profile is user-owned and requires adoption. Responsibility generator maintainer.

**Resolution.** SA497 resolves the six destinations by their named routes through `quickscale_core.runtime.urls.installed_module_context`, gated on the Auth module's enabled setting and per-route reverse success; the Profile renders a card only while its link exists, so a project without Auth shows no `/accounts/` destinations. The resolver matrix covers enabled, disabled, absent and one missing route; the rendered matrix, driven by the generated root URLconf and context processor, with the managed URLconf writer's output built from the Auth manifest's declared URL includes, covers all six, none, a switched-off module and one missing; an enabled project without the managed include renders none. The pinned generated-page PNG lane passes. The user-owned Profile and the generated context-processor docstring adopt through the manual contract step `starter-account-links-by-route`.

**Conformance rule.** Starter navigation may expose an optional module action only when a declared named route resolves in the enabled project.

**Evidence state.** Controls are observed in source and exercised by the focused resolver and rendered-page tests; the generated and core suites pass. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="api-nested-note-object-validation"></a>

### Item 10 — Validate nested note input before applying parent context

`api-nested-note-object-validation` · rule-violation · resolved · [http / H](#http-h) · 2 nested note write handlers · high confidence.

**Authority.** Module Conventions rule 9. **Cost.** defect.

Four same-role note-create adapters across ContactNote and DealNote (two standalone collection routes, two nested note routes). Nested actions both unpack parsed data before validating (CRM views.py:364-383,442-461); standalone note ModelViewSets (views.py:531-556) give data directly to standard serializers. Mapped invalid data keeps shared 400 (Core runtime/conventions.py:725-749), whereas a structurally valid non-object JSON body on either nested route raises an undeclared TypeError before serializer validation, leaving Django's generic error path. This is ordinary API validation, not an authorization or infrastructure issue. Source evidence for valid nested creation in crm/tests/test_views.py:732-752,896-915; independent object-shape controls for Blog (tests/test_api.py:391-404), Listings (tests/test_api.py:268-283), Forms (tests/test_views.py:679-694). Existing Rule 9 gate inspects structure and response construction; no runtime behavior guarantee. Acceptance: per-note-route contract control requires shaped 400 before any write for a non-object while a valid note object creates one attached note. Existing responses/URL/data compatible. Module maintainer; technical handoff.

**Conformance rule.** JSON write adapters must validate parsed data shape before mapping operations and report object-shape errors through the shared handler.

**Resolution.** SA534 validates both parsed bodies are objects in the nested contact and deal note actions before merging the authoritative URL parent: a structurally valid non-object body now returns the normal validation error before any write instead of raising an undeclared TypeError from the unpack. The org-scoped parent lookup still runs first, so a foreign parent stays 404, and a body-supplied parent key never overrides the URL parent or its organization. `TestNestedNoteObjectValidation` in `quickscale_modules/crm/tests/test_views.py` exercises array, string, number, boolean and null bodies on both routes (400, nothing written), the URL-parent override on valid object bodies, and the foreign-parent 404; the standalone note routes already rejected non-objects through DRF and are unchanged.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="billing-webhook-retry-error-class"></a>

### Item 11 — Preserve transient failure classification at webhook ingress

`billing-webhook-retry-error-class` · rule-violation · resolved · [http / H](#http-h) · 1/2 signed webhook adapters · high confidence.

**Authority.** Module Conventions rule 26. **Cost.** defect, ambiguity.

At the audited revision, signed webhooks billing/notifications (2) shared Rule 26's signature and payload 400 response. Billing's valid Stripe subscription receipt encountering a provider retrieval failure caught all Stripe SDK errors and explicitly anticipated retry (_subscription_events.py:290-319, _stripe_client.py:445-458); _webhooks.py:127-140 stored the receipt error and rethrew BillingWebhookError, which exceptions.py:110-114 defined as 400 webhook_payload_invalid. Notifications used that code for invalid JSON/type/required delivery fields (_webhooks.py:158-195,214-240) and left unmapped infrastructure errors as server failures. The same client error thus had two outcomes and root causes; actual provider retry behavior and monitoring remain unverified. The existing billing/tests/test_views.py:1879-1902 control covered missing invoice ID, not a dependency outage.

**Conformance rule.** A verified inbound delivery whose required provider read fails transiently must preserve a retryable server-failure classification through its stored receipt and response.

**Resolution.** SA538 routes verified event dispatch through the Stripe client adapter's `_translate_stripe_errors` boundary inside the receipt's processing try: a transient provider read failure becomes the module's base `BillingError` (`500` `billing_error`), the stored `WebhookEvent` receipt keeps `processed=False` with the processing error, and a later delivery of the same event id resumes processing and returns the normal non-duplicate acknowledgement, with subsequent deliveries acknowledged as duplicates. Malformed payloads and missing required fields keep `BillingWebhookError` (`400` `webhook_payload_invalid`), signature handling is unchanged, and the webhook view renders the shared error shape for both classes. `quickscale_modules/billing/tests/test_webhook_failure_classification.py` exercises subscription and invoice provider outages, unavailable retrieval, malformed required-field input, valid retry and deduplication, and the view's 500, 400 and signature responses; the focused billing suite passes locally and hosted execution was not observed.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="coverage-policy-context-parity"></a>

### Item 12 — Apply the documented coverage floor throughout required CI

`coverage-policy-context-parity` · rule-violation · resolved · [validation / N](#validation-n) · 4/4 full validation contexts wired · high confidence.

**Authority.** Validation Policy, coverage thresholds. **Cost.** defect, ambiguity.

Validation policy :207–215 says CI fails below 90% equal-weight mean or any individual file below 80% and documents combined Core+CLI+UI on required backups exercise. Local serial and parallel share the required combined check (check_ci_locally.sh:914–928; Makefile:652–667,833–835). Branch CI and tag publish now run the same `make test-cov REQUIRE_BACKUPS_COVERAGE=1` step after provisioning the restricted PostgreSQL profile, mapping its exported `QS_BACKUPS_DB_*` values to the recipe's `_QS_BACKUPS_DB_*` inputs, and keeping the step and its job able to fail; hosted unit lanes report coverage with `UNIT_COVERAGE_REPORT_ONLY=1` and no longer enforce separate CLI/UI thresholds. The backups coverage phase runs serially because pytest's worker database suffix would differ from the configured backup URL. `scripts/test_coverage_contexts.py` pins both workflow steps, their preceding provisioning step and the job failure settings, and runs the real recipe against a passing aggregate and a below-floor file in local serial, local parallel and both hosted contexts. Hosted execution itself was not observed. Six pre-existing files remain below the 80% per-file floor on v90, owned by Track 3 deliveries; the policy is unchanged. Test closeout maintainer/CI owner.

**Conformance rule.** Every full CI and publish lane must require the same declared aggregate and source-file coverage rule.

**Evidence state.** Existing controls are source-observed. New controls are proposed. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="rendered-frontend-lint-publish-parity"></a>

### Item 13 — Require rendered frontend lint in tag validation

`rendered-frontend-lint-publish-parity` · rule-violation · resolved · [validation / N](#validation-n) · 4/4 full validation contexts wired when tools are present · high confidence.

**Authority.** Release Gates Policy, full publish coverage. **Cost.** defect.

Full publish coverage and no silent narrowing are settled (release_gates_policy.md:99–117). Local serial/parallel run `make lint-frontend` given Node + pnpm (check_ci_locally.sh:441–451,663–665,826–827), branch CI runs it as its own job (.github/workflows/ci.yml:17–65), and tag publish now runs the same `scripts/lint_frontend.sh` proof through the registered `frontend-proof` gate before `scripts/frontend_proof.sh` installs, type-checks and builds the generated project (publish.yml:186–188, gates.mk). `lint_frontend.sh` runs ESLint plus TypeScript on both the social and no-social rendered variants, so a lint-only failure that type-checks and builds fails tag preflight. The lint context now supplies the module-derived `dev_proxy_routes` the managed route template calls `.rstrip()` on, so the proof renders and passes on `v90` instead of raising an undefined-variable error. `scripts/test_frontend_lint_publish_parity.py` derives the branch-CI lint script from the Makefile and rejects a registry recipe or publish step that drops it; `scripts/test_render_j2_template.py` pins the dev-proxy context in both variants. A local lint-only probe failed at the lint phase while the clean social and no-social variants passed, and the generated build proof passed. The rendered lint is now declared through the existing registered proof rather than an undeclared hosted job; the documented missing-tool local behavior is unchanged. CI owner, technical hand-off.

**Conformance rule.** Tag validation must require the same rendered frontend lint rule it promises in full release coverage.

**Evidence state.** Controls are source-observed and locally exercised; hosted tag execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="scoped-module-test-profile"></a>

### Item 14 — Use the owned test profile for scoped module integration

`scoped-module-test-profile` · rule-violation · resolved · [validation / M](#validation-m) · 1/3 entry point contexts for 12 module suites · high source; medium outcomes confidence.

**Authority.** Validation Policy module integration criteria. **Cost.** defect, ambiguity.

Validation testing standards :194–202 calls module integration a restricted owned PG18 gate, contributor testing :64–67 and development.md:275–277 tell users to scope make test to modules. General unscoped make test delegates to make test-integration (Makefile:493–501); direct test-integration, even when MODULE scoped, provisions/uses the restricted profile and applies runner's per-file policy (602–615; scripts/test_integration.sh:209–228,298–332,393–431). Scoped make test with modules uses an inline pytest loop with neither PG lease acquisition nor coverage policy (Makefile:520–548; clears default addopts). Same selected module on stock development checkout can fail to connect in scoped make test while make test-integration provisions the database. A manually available PG role does not repair the gate semantic difference. All 12 have eligible suite layout and scoped loop, while per-module runtime results unexecuted. Route module suite component through owned integration runner with existing focused and single-module semantics, or if intentionally kept as diagnostic document and label different command semantics. Existing rule favors delegation. Control rejects omitted restricted-profile dispatch, accepts hosted provisioned equivalent and deliberately focused run. (Audited at `90fb85ef`; current behavior below.)

**Resolution.** SA504 delegates the `make test` module section to `make test-integration`, so `make test -- --modules` and `make MODULE=<name> test -- --modules` provision the owned restricted PostgreSQL profile and keep the integration runner's coverage policy. A focused `K=`/`ARGS=` run passes `--no-cov`, publishes no coverage report, and requires a collected test (single-module `_QS_REQUIRE_TESTS`, all-module `_QS_REQUIRE_ANY_TESTS`), while pytest exit 5 remains a success only for a permitted subset run. The runner-control fixtures scrub inherited `SECTIONS`/`SECTION` and selector inputs, and the focused dispatch, selector, empty-selection, retry-record and scrub controls pass (173 tests). Hosted workflows were not executed. Gap 66 is closed.

**Conformance rule.** Scoped module integration must retain its owned database profile and coverage policy. Named focused diagnostics may use their documented scope.

**Evidence state.** Source-observed and exercised in the focused script suites; hosted workflows were not executed. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="cli-apply-docker-migration-phase"></a>

### Item 15 — Run Docker migrations at the apply migration checkpoint

`cli-apply-docker-migration-phase` · rule-violation · resolved · [cli / J](#cli-j) · 1/2 apply runtime paths · high confidence.

**Authority.** Apply startup and migration step contract. **Cost.** defect, ambiguity.

**Resolution.** SA511(b) A1–A3 separates apply startup (`skip_migrations=True`) from the migration stage, which is the only apply schema owner; standalone `quickscale up` still migrates. The v90 drill interrupted an apply during its Docker migration, settled the named pending marker, stopped and started the same containers, and the retry re-proved the recorded Compose, daemon, volume and database target at the migration stage, completed the migration (18 Django migrations) and kept the container IDs and volume identity unchanged. The CLI Docker E2E file passed twice consecutively with per-node namespaces. A first provision that attempted startup without evidence still refuses a plain retry.

**Conformance rule.** Apply startup and migration must own their separate checkpoints. Standalone up retains its convenience migration behavior.

**Evidence state.** Existing controls are source-observed. New controls are proposed. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical, architectural.

<a id="public-page-seo-head"></a>

### Item 17 — Apply the metadata contract to each classified public page family

`public-page-seo-head` · rule-violation · resolved · [ui / P](#ui-p) · 5/7 at audit; 0/7 remain · high scoped confidence.

**Authority.** Design System, Pages and SEO. **Cost.** defect, ambiguity.

Design System :143-150 requires public SEO context, noindex for logged-in, and fail-loud in debug/tests. Design plan :166-174 explicitly names home/landing, pricing, Blog, Listings, Social pages, public forms and auth. Families 2/7 supply metadata on audited routes (Blog views.py:305-319, :377-382, :450-455, :485-492, :522-529; Listings views.py:228-233, :324-331); 5/7 omit on inspected route representatives (starter Home views.py.j2:16; auth public allauth templates via auth/module.yml:100-108; billing Pricing views.py:443-476; forms FormPage views.py:505-534; both active social pages views.py:46-67 and inactive runtime/urls.py:60-89). At audit time the host base called qs_head only if seo existed, so the qs_head missing-context exception (_head.py:31-54) never ran on unclassified pages, yielding a title-only shell; the generated shell now calls the kit policy hook before that branch. SA501 classifies the starter home, SA535 the billing pricing page, SA536 the anonymous auth utility pages, SA567 the Social public pages and SA576 the public forms; no inspected family remains unadopted. Full-page rendered snapshot tests inject SEO where checking it; helper present, route-wide gate absent. Trigger is normal public GET; canonicals/descriptions and missing-contract diagnostics differ. Proposed rule encode page classification and route render checks; every documented public SEO page supplies seo; explicit noindex classification remains possible (auth may choose title with noindex). Reject missing seo on required routes, accept intentional errors and noindex auth. Preserve paths, hand off to tech for metadata behavior. Check starter migration applicability project-owned shell.
Pending separate logged-in noindex audit: source search finds only Blog/Listings noindex use, though helper exists. No exhaustive logged-in route or third-party header census, so no all-route claim.

**Resolution.** SA501 wires the kit-owned `{% qs_page_metadata %}` policy into the generated shell. The starter landing page is classified public and supplies a `build_seo` object; the profile and settings pages are explicitly noindex; a page with no usable metadata renders explicit noindex metadata instead of a title-only document; and a public page without `seo` raises. A non-empty `seo` object without a classification keeps the existing public path for Blog and Listings. Billing pricing adopts the same classification under SA535: `PricingPageView` is public and supplies a canonical `build_seo` object, with pageload and missing-context controls in the billing suite. Anonymous auth utility pages adopt an explicit noindex classification under SA536 through a template metadata adapter on the top-level account overrides; the auth suite checks the resolved sign-in, sign-up and recovery routes render their titles with explicit noindex, plus the public landing metadata and account navigation. Social public pages adopt the classification under SA567: both page views classify from their payload's enabled flag — enabled surfaces (including empty) supply a canonical `build_seo` object, paused or errored surfaces carry explicit noindex with no `seo` object, and the inactive fallback pages render explicit noindex — with both-mode rendered and missing-metadata controls in the social suite. Forms adopts it under SA576: `FormPageView` is classified public and supplies a canonical `build_seo` object (absolute request-path canonical, query string ignored) from the active form's title and description, with missing-metadata and unavailable-state controls in the forms suite; missing, inactive and slugless forms return 404 with no canonical. Every inspected public family has now adopted its classification, so this item is resolved and gap 72 is closed.

**Conformance rule.** Every classified public page must supply the shared metadata context. Deliberate noindex remains a separately expressed classification.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="forms-configurable-fields-accessible-feedback"></a>

### Item 18 — Link configurable field feedback to its controls

`forms-configurable-fields-accessible-feedback` · rule-violation · resolved · [ui / P](#ui-p) · 10/10 lacked explicit association, one type omitted help · high confidence.

**Authority.** Design System accessibility. **Cost.** defect.

Population 10 visible FormField kinds; 8 (6 inputs, select, textarea) pass row.invalid to aria-invalid. Radio + checkbox (2) don't. 9 show help when configured (all except radio); 0 use aria-describedby to link feedback and descriptions to controls or group. Evidence form_page.html:28-94, form field common shared attrs models.py:104-113, kit tag implementation _controls.py:190-384. Django-backed auth and orgs forms use common FORM_RENDERER and its linked IDs, proof tests quickscale_ui/tests/test_forms.py:56-85; these automatic render paths cannot fix manually rendered Forms fields. User-facing radio help omission reachable when configured, and control focus omits the available field explanation. Rule design_system.md:37-39, :177-179 expects accessible interactive widgets; maintain service validation and current Django adapters, add accessible error/help relationships for every configurable visible field. Hidden excluded. New render tests should reject a visual-only error and accept named group-level descriptions; existing template scan checks accessible names separately and can't decide relationship. Technical handoff radio help text.

**Conformance rule.** Each visible configured field must associate help and errors with its control or named group and communicate applicable invalid state.

**Resolution.** SA531 computes the kit renderer's `{id}_helptext`/`{id}_error` ids (normal-case; suffixed when a control id already owns the normal-case id) and `aria-describedby` (help then error) once per row in `_field_rows`; scalar controls and the boolean checkbox carry them with `aria-invalid`, radio groups carry them on the fieldset with invalid on each radio, radio help text now renders, and each field's errors render as one `qs-alert-error` container. The rendered-DOM matrix in `quickscale_modules/forms/tests/test_field_feedback.py` rejects a visual-only error and accepts named group-level descriptions across every visible kind, pinning native controls with bound labels/groups and no tabindex substitutes; real-browser keyboard operation was not exercised, and hidden fields are excluded. Gap 73 is closed on that matrix.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="blog-taxonomy-navigation-head"></a>

### Item 19 — Keep enhanced Blog navigation in sync with page identity

`blog-taxonomy-navigation-head` · drift · resolved · [ui / P](#ui-p) · 1/2 taxonomy link roles · high source confidence.

**Authority.** Shared Design System and view metadata. **Cost.** defect, ambiguity.

Taxonomy navigation link pair on same post-card interaction: category uses ordinary anchor, tag anchor includes hx-get + hx-push-url (blog/_post_card.html:12-24). All three list templates target their content-only #blog-root, and tag view computes a new SEO identity :522-528. Full URLs render head + body via base; htmx tag sends only results via BlogResultsFragmentMixin views.py:325-350, so existing head title/description/canonical remain while URL and H1 update. Post detail category/tag both ordinary anchors. docs/planning/shared-design-system.md:635-637 explicitly wants tag filter htmx, while design_system.md:167-169 ordinary navigation says page changes load normally; existing test_views.py:1032-1054 knowingly expects htmx tag. Recommend preserve htmx for intended tag-filter enhancement and make title/canonical equivalent to direct page visit (or ask what scope team intends before changing behavior). Proposed generated Playwright comparison category/tag title/canonical, back and direct reload; accept partial results where head stays semantically unchanged. Verify live browser was not executed.

**Conformance rule.** Partial navigation that changes page identity must make its document metadata agree with a direct load.

**Resolution.** SA554 makes blog taxonomy and pagination navigation ordinary full-page loads: card tag links and pagination links are plain anchors with no htmx swap or pushed URL, and the list, category and tag views no longer serve a results fragment, so JS-on, JS-off, history-restore and direct loads of a URL all render that URL's own complete head (title, canonical, description, robots, Open Graph). `TestBlogFullNavigation` in `quickscale_modules/blog/tests/test_views.py`, `TestEveryLoadPathReturnsTheFullPage` in `test_js_off.py` and `TestBlogRenderedHead` in `test_seo.py` pin the plain anchors, the full page on htmx-header and history-restore requests, and the rendered head.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="analytics-request-policy-conformance"></a>

### Item 20 — Apply documented analytics policy throughout request adapters

`analytics-request-policy-conformance` · rule-violation · resolved · [http / K](#http-k) · restricted · medium confidence.

**Authority.** Documented request analytics policy. **Cost.** defect.

A request adapter can supply context that prevents the documented analytics policy from taking effect. Identifying evidence and proposed controls are in the restricted companion. No deployment observation is asserted.

Every applicable request adapter must preserve the context needed to enforce the documented analytics policy. State any intentional exception and its data-handling expectations. Owning maintainers should agree on intended context and verify both opt-out and opt-in behavior.

**Resolution.** SA533 preserves only the context the analytics policy reads (the actor and the session) in the shared Forms submission service: when an adapter presented an anonymous actor by capture time, the session actor Django resolves is snapshotted with the session, so configured staff exclusion and signed-in identity apply on the public page and the JSON adapter alike, with no authentication added to either public endpoint. The dual-route controls in `quickscale_modules/forms/tests/test_analytics_request_policy.py` exercise excluded-staff (opt-out), eligible signed-in and anonymous (opt-in) submission on both routes with real session login and only capture mocked; no intentional exception remains.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="extension-example-registration-idempotence"></a>

### Item 21 — Make the documented extension registration idempotent

`extension-example-registration-idempotence` · rule-violation · resolved · [host-example / O](#host-example-o) · 1/1 under reusable registration contract · high confidence.

**Authority.** Project extension example registration instructions. **Cost.** defect.

At audit time, the example hook created a new receiver on every call and connected it strongly without a stable identity. Repeated startup registration could therefore handle one user-created event more than once. An unused alternative config pointed to an implementation absent from the example.

At audited revision `90fb85ef`, see `examples/client_extensions/README.md:7–17`, `apps.py:4–23`, `backend_extensions.py:11–42` and `docs/technical/module-extension.md:45–64`. Generation does not install this optional example.

A project-owned example registration hook must leave a single subscription for each logical receiver after repeated registration. The regression calls the hook twice and observes one event handling. Existing adopters who copied the example have to update their own app if affected.

**Resolution.** SA550 uses a stable receiver and dispatch UID, removes the unused alternative config, and tells owners to update copied code. The focused regression calls registration twice and observes one delivery.

**Evidence state.** The focused regression ran locally; external copies remain unverified. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** technical.

<a id="auth-single-allauth-mount"></a>

### Item 22 — Mount each account path once

`auth-single-allauth-mount` · rule-violation · resolved · [ui / A](#ui-a) · 2 branches claimed the same paths · high core, unknown downstream use confidence.

**Authority.** Module Conventions rule 41. **Cost.** collision, tax.

At the audited revision, Auth `module.yml:100-108` ordered direct allauth then the namespaced Auth URLconf under `accounts/`, while Auth's `urls.py:13-19` included allauth again at the empty inner prefix. Two resolver entries reached the same request paths in the same generated URLconf scope, the first dispatch masked the second, and the reverse namespaces differed; the shared manifest validator saw two different same-owner targets and did not resolve overlapping nested URL declarations. Rule 41 expressly permits a shared prefix for distinct targets and forbids two routes resolving one path. Auth templates call global allauth names and auth-specific namespaced keys; the inventory found no namespaced allauth consumer in authored sources or tests, and the recorded migrated-site constraint keeps both sites' direct allauth mounts with any unsupported alias escalated.

**Conformance rule.** Each effective account path must have one route owner. Keep supported names through explicit compatibility where required.

**Resolution.** SA568 removes the repeated inner include from `quickscale_modules/auth/src/quickscale_modules_auth/urls.py`; the manifest mounts direct allauth first and the module URLconf second under `accounts/`, so direct allauth owns the login, signup, logout, password and email routes while `quickscale_auth` owns only `profile/`, `profile/edit/` and `account/delete/`. The README standalone setup and manifest describe the same ownership, and the `auth-account-route-ownership` manual adoption step verifies the shipped URLconf. `scripts/module_conventions/_routes_urls.py` expands nested module URLconfs, including inline include lists and tuple-backed include sequences, discovers effective route paths and their route names, and rejects duplicate paths and repeated target mounts while accepting distinct routes under a shared prefix; rejecting and accepting controls live in `scripts/tests_module_conventions/test_routes.py`. `quickscale_modules/auth/tests/test_routes.py` executes the rendered managed URLconf, exercises effective nested paths with Auth enabled and disabled, and resolves the global plus namespaced reverse names. Third-party include targets remain opaque to the static check: a repeated mount is rejected, but their leaf routes are not enumerated.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution and downstream site repositories were not observed. **Responsibility.** Maintainers of the cited surface.

<a id="release-testpypi-promotion"></a>

### Item 23 — Align release instructions with the production upload order

`release-testpypi-promotion` · rule-violation · resolved · [release / U](#release-u) · 1/2 staged publish paths · high confidence.

**Authority.** Publish Procedure phase 6. **Cost.** ambiguity, tax.

At audit time, docs/technical/publish_procedure.md:497–504 said the tag publishes to TestPyPI then PyPI, while .github/workflows/publish.yml:370–415 showed both depending directly on build and the TestPyPI upload error ignored. Out-of-band scripts/publish.sh:706–719 manual full already waited for verification before PyPI, and production-only was an explicit separate operation. A maintainer expecting staging ahead of irreversible tag publication could not use it that way.

**Resolution.** SA547 makes the tag workflow's TestPyPI upload blocking and adds an unprivileged `verify-testpypi` job: it re-checks the downloaded candidate's checksum companion and exact inventory, then reconciles every candidate filename and SHA-256 against TestPyPI's JSON API with a bounded retry budget. `publish-pypi` needs `build`, `candidate-smoke` and `verify-testpypi`, so a failed staging upload, a changed file or missing index evidence stops production promotion before the PyPI environment approval. `quickscale_core/tests/test_publish_trigger.py` pins the job graph, `scripts/test_check_release_published.py` rejects a partial TestPyPI upload, and Publish Procedure §§1.3/1.4 and phase 6 now state the blocking order. The manual `publish.sh prod` route keeps its verified-candidate exact-file check and operator approval. The hosted jobs themselves were not executed.

**Conformance rule.** The hosted stage ordering must match the recorded normal publication procedure. An out-of-band route keeps its separately documented policy.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** architectural.

<a id="workspace-static-roster-scope"></a>

### Item 24 — Drive full lint and typing scope from the workspace roster

`workspace-static-roster-scope` · rule-violation · resolved · [validation / N](#validation-n) · 3/4 contexts omit one eligible package, all inherit fixed dispatch · high confidence.

**Authority.** Gate registry and workspace package scope. **Cost.** ambiguity, tax.

All five workspace entries enable lint/typecheck. Hosted main uses defaults (ci.yml:835–851); local serial, local parallel and tag publish explicitly select core/CLI/UI/devtools/modules, omitting the eligible metapackage (check_ci_locally.sh:623,636,810,819; publish.yml:235–245). The metapackage currently has only an empty initializer, so do not imply a known source lint error. Even the hosted defaults only choose branches already present in Makefile (Makefile:243–269,874–900,980–1001); a new registered eligible section produces generated variables but no iteration dispatch. Quiet make check has another dispatch copy (:1396–1476). Roster checker ensures filesystem membership and rendered text (workspace_packages.py:330–389). Guard scripts/test_workspace_packages.py:248–256 asserts bare hosted command and the presence of known roster names, not execution dispatch. Normative scope is registry description (gate_registry.json:11–12; workspace_packages.py:3–16). Derive eligible roots and apply them in full contexts, keeping named exceptions and scoped selectors. Control fixture with added valid package expected to appear in command dispatch plus named exclusion accepted. Maintainer tooling owner. Merge narrow omission and add-peer dispatch in one rule.

**Resolution.** SA503 derives the full lint, format and typing dispatch from the `packages.roots` roster: the generated Make include carries `WS_LINT_SECTIONS`, `WS_TYPECHECK_SECTIONS` and each section's package root, and the Make `lint`, `lint-fix`, `typecheck`, `format` and quiet-check lanes iterate it with no per-package branch. Full local serial, local parallel, hosted branch and tag publish contexts pass no hand-written section list; the branch workflow keeps its explicitly focused `--cli --devtools` selector, and a named `excluded_from` entry removes only its gate. `scripts/test_workspace_packages.py` adds a fixture distribution that reaches both dry-run dispatches and a fixture lint exclusion that is absent from lint but present in typecheck. The roster check now reconciles the root Poetry dependency name and path and each member manifest's normalized distribution against the roster, so a workspace member cannot silently omit or rename its roster entry.

**Conformance rule.** Full static validation must select every workspace root eligible in the registry while retaining declared exclusions and focused selectors.

**Evidence state.** Source-observed; the focused workspace-package and CI-parity suites run in the scripts suite. Hosted workflows were not executed. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** architectural.

<a id="core-module-name-references"></a>

### Item 25 — Apply the settled naming rule to state-directory segments

`core-module-name-references` · rule-violation · decided · [modules / C](#modules-c) · 0 unlisted / 13 prior scoped sites · high confidence.

**Authority.** Module Conventions rule 37 and roadmap decision. **Cost.** ambiguity, tax.

Three core state-directory references remain in the prior scoped 13-site census; SA474 lists them as temporary rule 37 exceptions. They cover a legacy lease fallback, a legacy-record reader and a retained journal default. The supported journal import supplies its directory explicitly. The journal helper is at the core package root, which corrects the older report's location. The prior move of restore gate and purge predicate ownership remains in effect.

See `docs/technical/roadmap.md:91,418–440,547`, `docs/technical/module_conventions.md:738–775`, `quickscale_core/src/quickscale_core/dr_engine/_lock.py:162`, `quickscale_core/src/quickscale_core/_purge_authority_journal.py:61–65` and `quickscale_core/src/quickscale_core/purge_records.py:68–69`.

SA474 landed the recorded decision: the detector reads path-segment references, and the three retained sites are listed with reason, trigger and fix. Rejecting controls cover an unlisted module-named path; accepting controls cover a core-owned directory and the listed legacy paths. The focused controls and the full module-conventions suite pass on v90. SA478 owns the later migration to core-owned storage with compatibility for existing records. Core and tooling maintainers own the recorded steps.

**Evidence state.** The path-segment and read-only-preview controls were run on v90; detector limitations remain review-held. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** architectural.

<a id="module-enabled-switch"></a>

### Item 26 — Account for provider-dependent settings on the off path

`module-enabled-switch` · rule-violation · resolved · [modules / B](#modules-b) · 1/12 adapter families, configured profile · high confidence.

**Authority.** Module Conventions rule 1. **Cost.** ambiguity.

At the 2026-11-20 audit, the generic off-switch comparison checked that off emits every on setting key, but called each adapter with only `enabled` changed and defaults for all other options. The Notifications adapter selected live delivery based on `enabled`, a nonblank `resend_domain` and validated sender settings (`adapter.py:37–61`); its post-hook claimed a stable settings surface but emitted `ANYMAIL` only on the live backend path. The module tests checked a valid live on case and a separate default off case, not the same configured profile in both states. No competing declaration of `ANYMAIL` was found in the generated templates or other adapters. The other 11 adapters did not drop configuration-dependent settings on the enable flag in the inspected paths. Default scenarios had parity across all 12 by source inspection; the audit did not run the suite.

Cost ambiguity: a project integrating the installed Anymail app may have active consumers while the QuickScale sending service is disabled, and a one-flag reapply removes the vendor map. The 2026-11-20 audit found no concrete downstream case and recommended a configured on/off test plus a disabled-service refusal control. D11 now settles the vendor-map policy: preserve the configured map and keep the service gate independent of backend selection. The characterization below is not evidence of deployed behavior or a security defect in the console fallback.

This reopens the older enable-switch scope. The provider projection behaved this way before the prior ownership move, so there is no demonstrated regression. The older default-profile fixes still hold.

**Conformance rule.** Disabling a module must retain its settings projection unless the authority declares a specific derived-provider exception.

**Progress.** SA541 characterized one valid non-default Resend profile without changing production code and observed `ANYMAIL` absent while off. The adapter matrix below is the current result after SA569; only the `enabled` input changes. The `QS_NOTIFICATIONS_` prefix is omitted from the grouped suffixes for readability.

| Projection | On | Off |
| --- | --- | --- |
| `PROVIDER`, `SENDER_NAME`, `SENDER_EMAIL`, `REPLY_TO_EMAIL`, `RESEND_DOMAIN` | `resend`, `Ops Alerts`, `ops@example.com`, `replies@example.com`, `mg.example.com` | Same |
| `RESEND_API_KEY_ENV_VAR`, `WEBHOOK_SECRET_ENV_VAR` | `OPS_RESEND_API_KEY`, `OPS_RESEND_WEBHOOK` | Same |
| `RESEND_API_KEY`, `WEBHOOK_SECRET` | `__QS_ENV__:OPS_RESEND_API_KEY`, `__QS_ENV__:OPS_RESEND_WEBHOOK` | Same |
| `DEFAULT_TAGS`, `ALLOWED_TAGS`, `WEBHOOK_TTL_SECONDS`, `EXTENSION` | `[ops, alerts]`, `[ops, alerts, auth]`, `600`, `quickscale_modules_notifications.extension.NotificationsExtension` | Same |
| `DEFAULT_FROM_EMAIL`, `SERVER_EMAIL` | Both `ops@example.com` | Same |
| Apps, middleware and URL mount | Notifications wiring | Unchanged |
| `QS_NOTIFICATIONS_ENABLED` | `True` | `False` |
| `EMAIL_BACKEND` | `anymail.backends.resend.EmailBackend` | `django.core.mail.backends.console.EmailBackend` |
| `ANYMAIL` | `RESEND_API_KEY` and `WEBHOOK_SECRET` reuse the deferred references above; `RESEND_SENDER_DOMAIN` is `mg.example.com` | Same as on |

The off-state snapshot reads the configured Resend values, and `check_vendor_secrets` returns no errors with the switch off and both secrets empty, even when Django's backend setting is overridden to live Resend. Separately, `test_configured_resend_creation_obeys_switch` and `test_configured_resend_queued_dispatch_obeys_switch` in `quickscale_modules/notifications/tests/test_services.py` hold the live Resend `EMAIL_BACKEND` override constant in both states: on reaches a fake mailer, off rejects creation without rows or a callback and rejects queued dispatch without changing queued status; neither off path calls the mailer. This does not test a real provider call.

**Resolution.** SA569 retains the configured `ANYMAIL` map while off: the adapter emits the provider map from the configured-profile predicate (sending domain plus the manifest-validated sender and env-var options), while backend selection stays enabled-gated, so the off state keeps the console `EMAIL_BACKEND` and an unconfigured profile gains no `ANYMAIL`. The off expected dictionary in `test_configured_live_profile_off_surface_is_characterized` now requires `ANYMAIL` equal to the on map, and `test_configured_notifications_profile_retains_anymail_while_off` expects no wiring losses under the configured profile; the generic dropping-adapter control still rejects an off branch that drops settings, and `check_vendor_secrets` stays silent while off, so retained env-var references demand no secrets. Service refusal remains independent of backend selection: the configured-Resend creation and queued-dispatch controls hold the live backend constant in both states and still prove the off paths refuse without calling the mailer. The item and gap 67 are resolved. **Responsibility.** Maintainers of the cited surface.

<a id="cli-compose-target-identity"></a>

### Item 27 — Resolve the same backend after direct Compose and CLI startup

`cli-compose-target-identity` · drift · resolved · [cli / A](#cli-a) · 1/2 startup routes in that context · medium confidence.

**Authority.** Documented Docker development workflows. **Cost.** defect, ambiguity.

Direct Compose uses generated slug in explicit container names without override (docker-compose.yml.j2:4,30,73; generator.py:307–310). QuickScale up injects directory-derived prefix or explicit env (utils/docker_utils.py:174–185,312–325,620–634; development_commands.py:165–177). Shell/manage and local DR use directory-derived lookup by default (utils/project_manager.py:63–90, development_commands.py:563,618,622, _dr_adapter.py:38,178). Operator can start documented direct Compose (docker_workflows.md:18–27, generator README.md.j2:81–101) in checkout with a different basename, then CLI wrappers cannot find the same backend. CLI-only up injects matching prefix. Ambiguity/defect, medium given checkout compatibility assumption and no runtime evidence. Effective Compose project+service resolution proposal with legacy and verifier exceptions. Shared-host ownership interactions outside this card.

**Conformance rule.** Supported backend wrappers must resolve the service from effective Compose identity or declare and enforce a narrower launch contract.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

**Resolution.** SA509 resolves the effective Compose identity through Compose's own config output and carries it through up, apply, down, logs, ps, shell and manage. Census resolution uses that model for the project name, service container names, fixed host ports and volume identities; child digest validation has the apply child up and the step-13 migration child refuse a mismatch before container lookup; the launch pins the checked project name with `--project-name` and replays the frozen config JSON on stdin with `-f -`, disabling dotenv and stripping orphan/env-file selectors; teardown, including the apply stale-volume preflight, requires the frozen model, stops only declared services, keeps its managed-network cleanup (external networks are retained) and fails closed when the model cannot be resolved. Focused tests cover renamed and same-slug checkouts, the digest handoff, unreadable image inputs, declared, empty and failed-model teardown and the `.env` `PORT` preflight. The hosted wrappers were not executed.

**Hand-off.** technical.

<a id="module-json-action-input-policy"></a>

### Item 28 — Apply the shared JSON media-type policy to bodyless actions

`module-json-action-input-policy` · rule-violation · resolved · [http / H](#http-h) · 2 actions compared with body-consuming peers · high confidence.

**Authority.** Module Conventions rule 9. **Cost.** ambiguity.

Scope two mounted explicit bodyless Org JSON actions, other Org POSTs and Billing's cancel/portal action peers provide controls. Rule 9 promises a form-posting client 415. Member remove and invitation revoke use URL identifiers only (_api_views.py:225-281) and never read request.data; base initial handles auth/negotiation, not parser validation (_api_views.py:84-112). DRF Request data parse is lazy (local 3.18.3 request.py:215-226,286-305,330-361), so the calls can commit while an unsupported nonempty form body goes unexamined. Member role/settings and invite parse; Billing cancel and portal call the object helper even though these may not need payload fields (views.py:84-89,262-309). Historical bodyless canonical calls are valid and should remain supported (orgs tests/test_views.py:2494-2535,2608-2642). Option apply Rule 9 to supplied content and allow empty body, or record an explicit bodyless-action contract exception if the team intends to disregard supplied content. Proposed behavior contract check for empty body success, unsupported supplied media 415 with no mutation, malformed JSON shared 400. Existing gate static structure only. Technical handoff if classified as live defect.

**Conformance rule.** A JSON-only action must enforce the shared media-type policy for a supplied body. Bodyless calls and enumerated upload exceptions retain their own semantics.

**Resolution.** SA566 runs the base's shared optional-body validator at the start of member removal and invitation revoke, after the existing authorization gate and before any lookup or mutation: an empty byte body is accepted, any nonempty body is read from the effective request boundary—including a terminated WSGI stream without a `Content-Length`—and parsed through the composed JSON-only media-type and parser checks, an oversized JSON body answers the shared `413` error while an unsupported media type keeps `415`, and decoded null, arrays and scalars answer the shared object-shape 400. A new orgs-scoped manual contract step records the embedded-module adoption. Focused tests cover both actions, every refusal with the target still present, the CSRF-enforced `403` precedence, the anonymous `401` challenge, the terminated-WSGI-body refusals, the oversized-body and media-precedence cases, and the existing canonical empty-body and `{}` calls. Payload-consuming org actions keep their parser answer before the role gate.

**Evidence state.** Existing controls are source-observed. New controls are source-observed and locally exercised. **Responsibility.** Maintainers of the cited surface.

<a id="cli-development-child-exit-contract"></a>

### Item 29 — Disambiguate child failure from wrapper usage errors

`cli-development-child-exit-contract` · rule-violation · resolved · [cli / J](#cli-j) · 2/6 development wrappers · high confidence.

**Authority.** Implementation Contract, exit codes. **Cost.** ambiguity.

Before SA558, six wrappers, four normalized failure to 1 (up/down/logs/ps), and two passed the raw status (shell/manage including manage help). development_commands.py:421–426,496–505,581–594,633–642,678–706; cli_help.py:193–205. test_development_commands_extended.py:1088–1110 asserts operational child exit 2, implementation_contract.md:155–157 defines 2 as usage. Pass-through arguments were deliberate with no declared child-status exception. Ambiguity for CI. Preserve raw status separately in diagnostics if normalizing, or explicitly scope pass-through if compatibility calls for existing behavior. Test statuses 0, operational 2, invalid wrapper usage. High, technical hand-off. Signals separately pending: up/down/manage 130, shell/logs 0, ps framework. Interactive session/follow may legitimately end normally, one-shot -c and logs inherit the behavior without that justification.

**Conformance rule.** CLI exit status must distinguish operational failure from wrapper usage. Any deliberate raw child status pass-through must be declared.

**Resolution.** SA558 returns 1 for a child failure in the shell and manage wrappers while preserving the child's original status in the redacted diagnostics, keeps wrapper usage errors at 2, and documents the status matrix for automation. The focused CLI tests cover success, child status 2, usage status 2, launch failure and the supported interactive interrupts.

**Evidence state.** Existing controls are source-observed. New controls are source-observed and locally exercised. **Responsibility.** Maintainers of the cited surface.

<a id="cli-container-failure-diagnostics"></a>

### Item 30 — Preserve useful captured child diagnostics

`cli-container-failure-diagnostics` · drift · resolved · [cli / K](#cli-k) · 2/4 captured backend command contexts · high confidence.

**Authority.** Shared operator workflow. **Cost.** ambiguity, tax.

Before SA558, four captured non-TTY backend contexts. Up printed child stderr (_development_up_errors.py:110–123), the DR adapter sanitized and emitted its classified child message (_dr_adapter.py:45–65), and shell -c and manage captured and checked the child but ignored captured failed output (development_commands.py:508–551,565–591,621–642). SA558 replays the shell and manage streams once on stderr through the shared redaction policy (development_commands.py:561,657; _development_up_errors.py:71–101), and the DR adapter keeps its classified-message path and withholds unmarked raw output (_dr_adapter.py:101–119). TTY streams remain distinct. Manage retains its generic stopped-container message; shell returns 1 and names the child's status in the diagnostic. Tax/ambiguity.

**Conformance rule.** A captured child failure must preserve useful redacted diagnostics. Already streamed TTY output should not repeat.

**Resolution.** SA558 replays a captured child's stdout and stderr once on stderr through the shared redaction policy, never repeats already streamed TTY output, and preserves the original failure status. The nested apply and CLI diagnostics tests cover both streams, redaction, encoding and the settlement guidance.

**Evidence state.** Existing controls are source-observed. New controls are source-observed and locally exercised. **Responsibility.** Maintainers of the cited surface.

<a id="cli-remove-keep-data-option-contract"></a>

### Item 31 — Describe what module removal does with retained data

`cli-remove-keep-data-option-contract` · rule-violation · resolved · [cli / O](#cli-o) · 1/2 help variants · high confidence.

**Authority.** Implementation Contract module removal. **Cost.** ambiguity, tax.

Reusable CLI help contract; two variants of one command. --keep-data promises skip reverse migrations (remove_command.py:629–632); flag only affects presentation (704,737 and remove_output.py:30–56,74–84); mutations identical (549–618 and 732). Long help and user_manual.md:675–679 say tables always remain. Ambiguity, false assurance of deleting data under default and removal of code needed for migration. Preserve safe behavior, clarify presentation effect or alias deprecation, document sequencing.

**Conformance rule.** Removal guidance must accurately state the data-retention effect of every accepted flag and the default.

**Resolution.** The remove option help, long help, runtime warning, Implementation Contract and user manual now state that removal never runs reverse migrations or drops tables, that the module's tables, rows and migration records remain, and that its migration files leave with its code, so where the module has Django migrations reverse migrations run before removal after the full plan is inspected with `--plan`, its target database and affected apps are confirmed, and a backup is taken, because Django also reverses dependent apps' migrations. The post-removal note says compatible module code must be restored before a reverse plan can be reviewed. `--keep-data` is documented as hiding the retained-data guidance only, and the warning names the correct `quickscale_<module>` app label. Focused help and output controls pin the wording.

**Evidence state.** Existing controls are source-observed. New controls are source-observed and locally exercised. **Responsibility.** Maintainers of the cited surface.

<a id="starter-rendering-guides-current"></a>

### Item 32 — Describe the shipped Django starter in current instructions

`starter-rendering-guides-current` · drift · resolved · [ui / O](#ui-o) · current-facing instructions and discovery copy · high confidence.

**Authority.** Frontend Rendering Decisions. **Cost.** ambiguity, tax.

Repo no longer ships SPA and generated first entry is Django TemplateView; frontend.md:21-37, :64-96, views.py.j2:13-18 and root urls.py.j2:64-81 agree. Contradictory current authoring/operator entry points: user_manual.md:25-35 and :361-365 promise SPA/React API-page exercise, generator README.md.j2:41-74 tells new users to build SPA JS and describes React shell, implementation_contract.md:129 still says current theme is React SPA with migration later despite final release. frontend.md:251-252 itself calls manifest unused while :123-129 and shipped Blog posts :57 use django-vite entry; optional billing link claim as above. Forms manifest :8 still says React renderer. Noncurrent upgrade archival content can remain clearly scoped to old output, including transition history. Cost: users follow update checks for deleted pages and look for the wrong code seam. Tests projected :1110-1161 further fossilize one legacy link convention (covered separately). One current-rule wording: current/starter instructions describe Django ownership and declare only actual islands/programmatic API consumers, and explicitly date legacy upgrade steps. Proposed negative explicit retired shell assertion in current starter docs/examples; accept migration text clearly labeled old transition. Reuse written anchor from frontend.md and current release's opening. Existing generated README snapshots remain adopter-owned.

The CRM README at lines 104–107 also attributes current dashboard totals to a shipped React consumer. The server view computes the current template totals in `crm/views.py:101–113`. The separately supported stats endpoint and project-owned clients retain their own contracts.

**Conformance rule.** Current instructions must describe the actual Django rendering and island boundaries. Date and scope migration instructions for legacy React clients.

**Resolution.** SA560 updates the current manual, generated README, discovery copy, Forms description and CRM and Billing guidance to describe Django pages and declared islands; it dates legacy SPA examples and migration guidance, corrects the starter navigation claim, and records an informational adoption step for the user-owned README. Existing downstream copies are not automatically rewritten.

**Evidence state.** Existing controls are source-observed. New controls are proposed. **Responsibility.** Maintainers of the cited surface.

<a id="forms-required-control-semantics"></a>

### Item 33 — Expose required state consistently for scalar fields

`forms-required-control-semantics` · drift · resolved · [ui / P](#ui-p) · 3/9 comparable visible scalar controls lacked native required · high confidence.

**Authority.** Shared FormField required setting. **Cost.** ambiguity, tax.

Of 10 visible field kinds 6 standard inputs explicitly pass required=row.field.required, while select/radio/checkbox/textarea (4) don't. Both select/textarea and radio tag accept required; field model default required=True. Checkbox boolean semantics differ by design (false is a valid scalar even when the field must be present, services.py:474-489, :525-541), and option-backed checkbox needs its own single-choice decision before guard. Three select/radio/textarea siblings can share native required directly. Web users encounter pre-submit prevention for standard inputs versus 422 after POST for equivalent missing required rows of those other types, creating extra submits. Propose a stable native or accessible required contract by control cardinality, preserve server validation, and accept optional controls/boolean semantics. A browser/focus or rendered DOM matrix over dynamic types can reject text/select inconsistency. No known compatibility change to stored data. Could merge with accessible feedback only if the recommended rule treats required state as accessibility metadata; controls differ enough to remain a separate compact card.

**Conformance rule.** Equivalent required scalar controls must expose required state at the browser and enforce it at the service.

**Resolution.** SA531 renders native `required` on select, textarea and every radio (the option-backed checkbox renders as a radio group since SA530, so it shares the group treatment), matching the text-like inputs, while the shared submission service keeps enforcing required server-side. The optionless boolean checkbox deliberately carries no native `required`: unchecked submits the valid scalar `false`, so browser and server semantics stay aligned. The rendered-DOM matrix in `quickscale_modules/forms/tests/test_field_feedback.py` rejects text/select inconsistency across dynamic types and accepts optional controls and boolean semantics; no stored-data change.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

<a id="module-snapshot-scalar-coercion"></a>

### Item 34 — Keep snapshots as direct typed settings reads

`module-snapshot-scalar-coercion` · rule-violation · resolved · [modules / B](#modules-b) · 4/5 snapshot producers · high confidence.

**Authority.** Module Conventions rules 3 and 42. **Cost.** tax.

Rules 3 and 42 require direct settings reads, no coercion, and the private default-free snapshot seam (docs/technical/module_conventions.md:86–108,883–889). Census of module source `class .*Snapshot|def from_settings|build_.*settings` yields five snapshot producers. Four apply scalar constructors (analytics/_settings.py:31–46; backups/_settings.py:18–41; billing/_settings.py:109–122; notifications/_settings.py:72–96). Social/_settings.py:30–47 reads scalars directly. Social and notifications also normalize owned validated list settings to an immutable tuple, which is meaning-preserving copying and should be an exception for frozen snapshots if the rule is enforced. Remaining seven modules do not have this snapshot pattern. Backups has a private free function producing the core-owned frozen BackupPolicySnapshot port value supplied to the registered persistence provider (backups/persistence.py:609–619,651–673 and quickscale_core/dr_engine/primitives.py:115–130), rather than a module-local classmethod. Retain this type-ownership constraint, e.g. make scalar read rule independent of factory shape, or make the provider boundary an explicit exception in separate review if warranted.

newcomer copying older snapshot source gets a general coercion pattern disallowed by the written convention, duplicate scalar typing declarations have to be maintained and callers examining a factory have to trace whether it validates, coerces or just snapshots. No defaulted or live wrong-type deployed input shown. startup rejects wrong declared values without coercion (quickscale_core/runtime/conventions.py:512–517,579–588) before normal reads. Guard _settings_snapshots.py:34–69 explicitly recognizes wrapped coercions as candidate shapes but checks only location/export at lines 139–168. Contract-based proposed guard: direct scalar setting reads only in snapshot factory arguments, immutable copies of validated list fields permitted and proof cases for both, reject scalar bool/int/string direct wrapping. Owners module maintainers + conformance. Migrate private factories without changing settings schema or the DR port. Confidence high for behavior/guard, medium for demonstrated tax rather than a runtime defect.

**Conformance rule.** A private snapshot must read already validated scalar settings directly without defaults or conversions. Meaning-preserving immutable sequence copies require explicit scope.

**Resolution.** SA557 removes the `bool`/`int`/`str` scalar constructors over manifest-declared settings from the analytics, backups, billing and notifications snapshot factories above; each now reads its manifest-typed settings directly, so the annotated snapshot fields carry the startup-validated values as-is and a missing setting still raises `AttributeError`. Notifications keeps `str()` only for Django's own `EMAIL_BACKEND`, which the manifest does not declare and startup validation therefore does not type-guarantee; a non-string backend there normalizes exactly as before and its startup boundary is pinned in the notifications suite. Notifications and social keep `tuple()` copies of validated list settings into their immutable tuple fields, backups keeps its free-function builder returning the core-owned `BackupPolicySnapshot` port (the scalar rule is factory-shape independent), and the projected-secret accessors (`str(...).strip()` outside snapshot factories) are unchanged. The rule 42 scanner in `scripts/module_conventions/_settings_snapshots.py` now rejects scalar `bool`/`float`/`int`/`str` wrapping in snapshot factory arguments in `_settings.py` — `from_settings()` returns and function builders alike, reporting the outermost wrapper in a nested chain — while accepting direct reads and `tuple`/`list` sequence copies (the detector recognizes bare single-positional wrappers; keyword and qualified spellings are a documented limit, unused by shipped factories); `test_settings_snapshot_wrapped_read_controls` pins the rejecting, nested, function-builder and accepting controls. Each module suite pins the direct typed read and preserves wrong-typed values without coercion, with startup validation unchanged as the refusing boundary for wrong declared types. The item and gap 68 are resolved. **Responsibility.** Maintainers of the cited surface.

<a id="coordinated-release-build-roster"></a>

### Item 35 — Use the release roster in the documented full build

`coordinated-release-build-roster` · rule-violation · resolved · [release / U](#release-u) · 6/6 build entry points wired · high confidence.

**Authority.** Gate registry coordinates membership and order. **Cost.** tax.

The documented Make build for all distributions (development.md:503–509) was the only enumerating build entry in this census (Makefile:1583–1593) and used a different order. `scripts/workspace_packages.py` now emits `WS_RELEASE_DIRS` in `release_packages()` order into the generated `scripts/workspace_packages.mk`, and `make build` and `make clean` dispatch over that list; the core wheel keeps the shared `scripts/build_core_wheel.sh` materialization step, and the local build keeps no release-only README, version or dependency rewrite. The other five build routes already read the same roster (source-inspected), so all six full build entries follow one ordered set. Registering or removing a release package now reaches the local build without a Make edit, while a maintainer-only package with null `release_order` stays excluded. `scripts/test_workspace_packages.py` runs the real `make build` in a disposable tree, compares its ordered build calls with `release_directories()`, and reads the same fixture registry through the `--format=shell|json` export and, in an isolated process, `scripts/prepare_publish.py`'s import-time package list; it proves a fixture distribution added between core and the kit and the kit removed at those boundaries, a dry run executes nothing, and a failed release cleanup aborts both targets without building. The five peer build-loop sources are inspected, not executed. The Make membership recipes are guarded separately because the per-package lanes legitimately name one package per branch.

**Conformance rule.** A full coordinated build must consume the release roster while applying its purpose-specific preparation.

**Evidence state.** The roster export, the generated include and the Make membership recipes were source-observed; the focused workspace-package suite ran on 2026-11-22. **Responsibility.** Maintainers of the cited surface.

<a id="release-wheel-dependency-rewrite-parity"></a>

### Item 36 — Apply one coordinated dependency rule across wheel builders

`release-wheel-dependency-rewrite-parity` · drift · resolved · [release / U](#release-u) · 5 stations, one shared preparation · high confidence.

**Authority.** Shared release roster and package dependency policy. **Cost.** tax.

**Pre-SA544 evidence:** Drift, tax, high. Gate registry/workspace_packages.py shared roster; standalone stations differ in valid input and rewrites: tag .github/workflows/publish.yml:329–339 targets package and dependency names; hosted E2E .github/workflows/e2e.yml:198–216 and install_global.sh:251–256,340ff use broad sibling regex; scripts/_installed_wheel_venv.sh:378–395 matches core only; scripts/publish.sh:433–452 delegates the parsed helper. Current CLI core path fits all and meta already carries caret pins. A new coordinated package or a new existing-package sibling dependency makes maintainer inspect and modify multiple selectors beyond roster. Norm: every release-wheel builder applies the same declared coordinated-peer dependency rewrite policy and verifies resulting parsed metadata. Reusable preparation loader or common artifact conformance are alternatives; acceptance rejects coordinated sibling path in releasable metadata, preserves compatible caret pins and unrelated paths according to policy. Confirm metadata parity before rollout. Architectural hand-off.

`scripts/prepare_publish.py` now owns the policy for the packages it stages: `coordinated_packages()` derives the directory/distribution pairs from the workspace roster, a `{path = "../<roster directory>"}` dependency is rewritten to `^X.Y.Z`, and a dependency name that disagrees with the roster is refused instead of shipped under the wrong name. `scripts/check_release_wheel_metadata.py` verifies the artifact side: exactly one wheel per release distribution, every declared coordinated dependency present, no direct reference for a coordinated sibling, and a version range that matches the source-declared supported range and admits the released version; `scripts/test_check_release_wheel_metadata.py` supplies the accepting and rejecting controls, and the roster-derived policy has its own focused controls. The hosted publish workflow now builds one candidate through this policy and installs it before publishing. Manual publication now builds or consumes one verified candidate through the same preparation, pins a private snapshot, and publishes only its manifest-listed artifacts. At that point the E2E and global-install stations still carried their own selectors (SA548).

**Resolution.** SA548 stages the hosted E2E wheel build, the global-install station and the installed-wheel provisioner through the same `scripts/prepare_publish.py` policy. The E2E workflow prepares the release packages with `prepare --all` and restores them through an EXIT trap with `restore --all --if-safe`; the global-install station uses the same prepare and safe-restore calls; the installed-wheel provisioner applies the preparation to its disposable staged copies. `coordinated_packages()` derives the directory/distribution pairs from the workspace roster, rewrites a `{path = "../<roster directory>"}` dependency to `^X.Y.Z`, and refuses a dependency name that disagrees with the roster, while `scripts/check_release_wheel_metadata.py` keeps the artifact-side invariant. Focused controls cover the shared preparation, the real workflow step restoring staged metadata after a failure and a retry consuming retained state, the safe-restore refusals and the README ownership evidence; the manual publish path keeps its verified-candidate checks (SA545).

**Conformance rule.** Every equivalent wheel builder must verify the same coordinated dependency invariant against the metadata its clients receive.

**Evidence state.** The roster-derived staging policy and the artifact checker were source-observed, and their focused controls ran on 2026-11-22; the hosted workflow path and the manual candidate path are source-observed, and the manual path's fake-publisher shell controls ran on 2026-11-23. The E2E and global-install stations now use the same preparation; the E2E workflow step was executed with build doubles and its restore/retry controls, while the hosted workflows themselves were not run. **Responsibility.** Maintainers of the cited surface.

**Hand-off.** architectural.

<a id="generated-lockstep-floor-release-patch"></a>

### Item 37 — Use the same released core floor in generation and publication

`generated-lockstep-floor-release-patch` · rule-violation · resolved · [generated / R](#generated-r) · high scoped confidence.

**Authority.** Publish Procedure version integrity. **Cost.** ambiguity, tax.

At audited revision `90fb85ef`, `runtime_pins.py` truncated the minimum to `major.minor.0` for rendered Core and UI pins, while `check_release_published.py` used the full version as specified by the Publish Procedure. The formulas agreed for `0.90.0` but diverged for releases with a nonzero patch such as `0.74.2`: generation could admit an older patch in the same minor series.

**Resolution.** SA549 keeps the full release version as the floor for both Core and UI, with the next minor excluded, and uses the generator's derivation for CLI path replacements. The standalone publication verifier retains its dependency-free derivation from the release version. Existing project pins and valid locks do not require an adoption step or a rewrite for this change.

**Conformance rule.** Generated Core and UI dependencies must use the full release floor and the existing next-minor upper bound.

**Evidence state.** Focused tests render both pins for `.0` and `.3`, accept matching and refuse older patch wheel candidates, and exercise byte preservation with real `poetry check --lock` on a dependency-free project. This is not live-index or downstream deployment evidence. **Responsibility.** Maintainers of the cited surface.

<a id="root-poetry-venv-scope"></a>

### Item 38 — Apply root-only environment guidance across the workspace

`root-poetry-venv-scope` · rule-violation · resolved · [validation / N](#validation-n) · 2/17 package manifests · high source, medium cost confidence.

**Authority.** Development guide root environment policy. **Cost.** ambiguity, tax.

Development guide :327–342 tells author to remove all stale nested environments and promises CI will flag a nested venv, with creation disabled by poetry.toml for independently invoked peers.15/17 manifests (three top-level legacy packages and 12 modules) have package poetry.toml and are named through hardcoded cleanup/CI scopes, 2/17 (UI/devtools) have neither. CI scans only quickscale{,_core,_cli} and quickscale_modules to depth 2 (ci.yml:820–833); UI and devtools are real root registrations, UI built by Make :1591 and devtools is explicitly independently buildable (prepare_publish.py:38–45). Evidence is supported drift/discoverability, not a claim a stale env is currently deployed. Derive stale-environment check and cleanup documentation for all monorepo Poetry members, record any intentional devtools out-of-band override. Positive control only root venv allowed, negative test fictitious newly registered package containing nested venv. Contributor tooling owner. Could demote to coverage gap if root judges lack of concrete current onboarding exposure.

**Resolution.** SA503 adds `quickscale_ui/poetry.toml` and derives `scripts/check_workspace_environments.py` from the roster: every eligible member plus the module workspace is scanned for a nested `.venv`, each eligible member must carry `poetry.toml` with `[virtualenvs] create = false`, and the devtools `environment` exclusion records its owner and intentional isolation. The development guide's cleanup and prevention text points at the roster-derived commands, and the hosted CI step calls `make check-workspace-environments`. Focused controls cover the root-only state, a nested member, a newly registered package and the named exception.

**Conformance rule.** Root-only Poetry environment controls must discover all workspace members and honor explicit isolation exceptions.

**Evidence state.** Source-observed; the focused environment-control suite runs in the scripts suite. Hosted workflows were not executed. **Responsibility.** Maintainers of the cited surface.

<a id="orgs-view-as-kit-controls"></a>

### Item 39 — Render the shared VIEW-AS controls through the kit

`orgs-view-as-kit-controls` · rule-violation · resolved · [ui / P](#ui-p) · 1/9 normal page families lacked kit controls · high confidence.

**Authority.** Design System template and style policy. **Cost.** tax.

At the audited revision, of 9 normal project-shell module UI families scanned, 1 used inline style attributes on shipped project shell module markup (orgs VIEW-AS). Three inline styles and a raw button appeared in quickscale_orgs/_debug_banner.html:1-17. quickscale_ui/_shell.py:71-93 and base.html.j2:37 proved the host normal shell renders it whenever an optional orgs debug session is active. The Django Admin override also had an inline style; software-owned Admin and email were excluded from normal shell assessment. Design System :85-95 and :167-176 require kit controls and prohibit style attributes; policy permits style-inline for Radix runtime, which did not establish an exception for this DTL. The cost was separate custom hardcoded palette/typography/button maintenance for a shared shell interaction. The fix adopts qs_alert/qs_button and approved layout techniques while retaining the conspicuous warning and exit POST. Check must discover the shell-owned included module template, reject style attributes and raw components, and accept admin/mail exclusions. The existing component/name/landmark guard covered related properties but not these.

**Conformance rule.** Normal project shell components must use the kit and approved styling while retaining the existing opt-in scope.

**Resolution.** SA555 renders the shell VIEW-AS banner through `qs_alert` (`destructive`), `qs_alert_title`, `qs_alert_description` and a `qs_button` submit inside the same CSRF-protected `POST` form to `quickscale_orgs:debug_exit_root`, sharing the warning message partial with the admin override; the project contract declares the new `orgs-view-as-kit-controls` manual adoption step with targets on the shipped orgs templates. The admin change list renders its own Django-admin warning and admin-styled submit form through the same superuser-only `debug_as_active` predicate. `quickscale_core/tests/test_module_page_style_contract.py` discovers shell-owned module template references from `_shell.py`, rejects inline `style` attributes and raw `<button>` elements in normal module UI templates (including conditional attributes inside opening tags), and accepts admin, account and email exclusions; `quickscale_modules/orgs/tests/test_debug.py` covers the rendered kit controls, native submit keyboard semantics, the exited session after posting and superuser-only availability.

**Evidence state.** Controls are source-observed and locally exercised; hosted execution is unobserved. **Responsibility.** Maintainers of the cited surface.

<a id="forms-admin-anonymous-status-documentation"></a>

### Item 40 — Document the Forms admin challenge consistently

`forms-admin-anonymous-status-documentation` · rule-violation · resolved · [modules / O](#modules-o) · 1/3 compared module access guides · high confidence.

**Authority.** Module Conventions rule 9. **Cost.** ambiguity, tax.

At the audited revision, the Forms README access matrix (lines 125–140) claimed anonymous `403`, although its four admin endpoints used the shared session authentication challenge from rule 9. The existing `test_views.py` checks pinned anonymous `401` for form list and CSV export. The Orgs and Billing READMEs already distinguished a missing session from insufficient privileges. The mismatch could lead a client to report permission denied instead of prompting for sign-in. The README checker verifies the presence of a role statement, not its response semantics. The number of peer READMEs without an explicit status-by-actor table remains unassessed.

**Conformance rule.** Documented admin access matrices must distinguish the anonymous challenge, denied privilege and disabled surface as specified by the shared handler.

**Resolution.** SA556 corrects the Forms README on `v91`: the enabled admin API challenges anonymous callers with `401` and `WWW-Authenticate: Session`, distinct from insufficient-role `403` and disabled-API `404` for requests that reach the views. Middleware redirects remain separate. Runtime and generated projects are unchanged.

**Evidence state.** Existing Forms access tests are the behavior controls; the README is reviewed against them and the shared authenticator. **Responsibility.** Maintainers of the cited surface.

## 6. Proposed rules

The item wording applies existing authority where it is settled. The following rules are proposals for observed drift.

- [`forms-option-checkbox-single-value`](#forms-option-checkbox-single-value) · A field backed by a scalar answer must offer exclusive selection and must reject an over-cardinality submission. Boolean fields retain their current scalar behavior.

- [`blog-taxonomy-navigation-head`](#blog-taxonomy-navigation-head) · Partial navigation that changes page identity must make its document metadata agree with a direct load.

- [`cli-container-failure-diagnostics`](#cli-container-failure-diagnostics) · A captured child failure must preserve useful redacted diagnostics. Already streamed TTY output should not repeat.

- [`forms-required-control-semantics`](#forms-required-control-semantics) · Equivalent required scalar controls must expose required state at the browser and enforce it at the service.


## 7. Enforcement gaps

Each gap counts once. Underlying controls are source-observed. Gap 59 closes with SA564's rule 53 post-redirect-get detector; its accepting redirect and intended-error controls, rejecting direct-render controls, and DRF and admin exclusions run in the module-conventions suite. Gaps 60–61 close with SA474's landed controls; their positive and negative cases run in the module-conventions suite. Gaps 64 and 78 close with SA503's roster-derived dispatch and environment controls; their positive and negative fixtures run in the workspace-package and environment-control suites. Gap 66 closes with SA504's delegated dispatch and focused-run controls; its positive and negative cases run in the focused script suites. Gap 67 closes with SA569's retained configured `ANYMAIL` map; the accepting characterized off dict and the rejecting dropping-adapter parity control run in the notifications adapter and core parity suites, and service refusal stays independent of backend selection. Gap 68 closes with SA557's rule 42 scanner rejecting scalar casts in snapshot factories; the accepting direct and `tuple`-copy controls and the rejecting wrapped, nested and function-builder controls run in the module-conventions suite, and each module suite pins the direct typed read with unchanged startup refusal of wrong types. Gap 69 closes with SA529's called-support promotion transaction and its PostgreSQL rollback control; the structural check still does not resolve called-support atomicity. Gap 71 closes with SA568's nested route ownership check and its rejecting and accepting controls in the module-conventions suite; third-party include targets remain opaque beyond a repeated target mount.

| Gap | Check | Observed gap and acceptance | Related ID |
| --- | --- | --- | --- |
| 72 | Public metadata presence | The shell's kit policy hook rejects a classified public page without metadata and marks pages with no usable metadata noindex; every inspected public family has adopted its classification — starter home, billing pricing, anonymous Auth utility pages, Social public pages and public forms. | [`public-page-seo-head`](#public-page-seo-head) |
| 77 | Nested collection envelopes | Shape scans pin twelve class-backed views. The ordering check separately sees two additional CRM router actions. Both conform at source. | http-api-shape |

## 8. Consistent by design

- Django auth and orgs install together under the recorded closure. Code imports remain layered. The editor mount has its own declared storage owner.
- Signed webhooks, a multipart file upload, admin and email templates, and ordinary JSON or pages carry different capabilities. Current exceptions retain their declared scope.
- Railway liveness is process-only, while readiness now covers the database cache bootstrap the managed predeploy must complete under the effective cache configuration.
- The November 19 rule 17 decision accepts a write-free default report as the preview of a named write action. The restore report may still return zero when its report says deployment is blocked. The corresponding checker change stays pending.
- The November 19 public-list tie-break decision defers HTML Blog and Listings ordering changes until a seed or import writes equal timestamps. The fourteen JSON collection identities already have unique effective ordering.
- Public Forms notifications keep the recorded best-effort outcome. Org invitation status follows its documented distinct behavior.
- Retired frontend_resources remains limited compatibility metadata until the naming release.
- Older user-owned SPA files and explicit emergency publication follow their documented compatibility and operational policies.

## 9. Hand-offs

### To the technical audit

[`forms-option-checkbox-single-value`](#forms-option-checkbox-single-value), [`billing-dashboard-subscription-actions`](#billing-dashboard-subscription-actions), [`api-nested-note-object-validation`](#api-nested-note-object-validation), [`billing-webhook-retry-error-class`](#billing-webhook-retry-error-class), [`public-page-seo-head`](#public-page-seo-head), [`forms-configurable-fields-accessible-feedback`](#forms-configurable-fields-accessible-feedback), [`blog-taxonomy-navigation-head`](#blog-taxonomy-navigation-head), [`analytics-request-policy-conformance`](#analytics-request-policy-conformance)

Standalone technical leads include outbound deadlines and shutdown ownership, delivery callback timing before a receipt is linked to the provider identifier, child process lifecycle and post-commit delivery recovery. Source comparisons alone do not establish operational exposure. The earlier Billing dashboard lead now has a qualifying coherence item. The public list tie-break is governed by the recorded team decision.

### To the architectural audit

[`core-module-name-references`](#core-module-name-references)

Standalone structural leads are optional kit shell fragment ownership, external deployment snapshot boundaries, and recovery of downstream personal-data copies. The Vite proxy lead remains pending because the supported primary Django route was not shown to depend on its route table. Media sync and restore history scopes differ by documented verified-target and available-source authority. End-to-end recovery evidence remains partial.

### Disposition of remaining prior leads

- A post-embed ledger checkpoint failure still warns and continues in `quickscale_cli/src/quickscale_cli/commands/_steps.py:619–642`. Git checkpoint commit failures have explicit hard-stop tests. The ledger-write and Git-commit roles differ, so the common-owner and replay-impact checks remain a technical lead.
- The private generator React method is still an uncalled no-op despite its compatibility docstring (`quickscale_core/src/quickscale_core/generator/generator.py:414–432)). The search found no shipped consumer or comparable live extension contract. Retain as cleanup context.
- Social's cache invalidation helper still has no shipped caller. Its omission from the public exports is intentional (`quickscale_modules/social/src/quickscale_modules_social/services.py:174,571`). The caller-free observation stays outside the active count.
- The runtime purge-record surface is now read-only: its docstring describes the legacy reader and the one-shot import, and the retired write API is gone. Resolved by SA482. (`quickscale_core/src/quickscale_core/runtime/purge_records.py`)
- Previously reported vendor defaults, subscriber recovery and role-specific service returns remain in the source/history record. Their current affected runtime contexts or effect policies require further evidence before promotion to a coherence item.

## 10. Catalogue additions and residual work

No new aspect was needed. This run has 7 complete scoped pairs, 39 partial pairs, 1 pending pair and 3 inert pairs. The final counterchecks and reconciliation concluded the independent pass for the scopes above. Complete peer behavior, runtime trust and artifacts need the work below. No sampled pair was carried forward as a substitute for source review.

| Remaining pair | Continuation |
| --- | --- |
| modules / B | Full derived-option, override and runtime boot matrix pending. |
| modules / C | Full dynamic reference and extension dependency census pending. |
| modules / D | Full downstream distribution and failure cases pending. |
| modules / G | Complete relationship and migration semantics remain. |
| modules / M | Full rule-by-rule control acceptance and branch requirement evidence remain. |
| modules / O | Full authoring and maintained prose claims remain. |
| modules / R | Full installation/version/removal matrix remains. |
| modules / S | Review effective retries, queues and cancellation. |
| modules / T | Complete client and process lifetime census remains. |
| modules / V | Derived copies, restore, export and downstream policy remain. |
| cli / D | Full schema, subprocess stream and long-running failures remain. |
| cli / E | Full vendor trust and operator privilege contexts remain. |
| cli / J | Remaining exceptional exits and cancellation/signal handling. |
| cli / K | Broader vendor and log consumers remain. |
| cli / O | Emitted and maintained docs beyond verified examples remain. |
| cli / R | Complete prior-project recovery matrix remains. |
| cli / T | Full timeout, overlap and historical checkpoint behavior remains. |
| django-commands / J | Full error and dry-run effects across the broader set remain. |
| http / E | Full role/path matrix, downstream overrides and sensitive policy leads remain. |
| http / F | Full rollback/failure evidence pending. |
| http / H | Full protocol/version/error matrix remains. |
| http / I | Complete budget and actual upstream delivery behavior remain. |
| http / K | Full log fields, label and redaction coverage remain. |
| http / S | Real provider redelivery and ordering remain unknown. |
| http / T | Complete capacity, deadlines and callback recovery remain. |
| http / V | Full lifecycle across stores, restore and provider copies remains. |
| ui / A | Downstream reverse use and whole generated resolver remain. |
| ui / M | Actual browser checks and future usage discovery remain. |
| ui / O | All historical/downstream copies remain. |
| ui / P | Exhaustive routes, noindex and browser/assistive evidence remain. |
| ui / Q | Complete locale and page format census remains. |
| ui / R | Donor and mixed-release behavior remains. |
| generated / L | Emitted combinations and historical actual output remain. |
| generated / O | Remaining instructions and adopters. |
| generated / R | Older consumers and lockfile combinations pending. |
| deployment / B | Full deployment overrides and rollback remain. |
| validation / M | Effective execution and full policy controls unavailable. |
| validation / N | Actual required checks and undeclared control discovery remain. |
| release / U | Remote approval and provenance remain; artifact bytes verified on the 0.90.0 candidate. |
| adoption / R | Individual manual acceptance and old project state replay remain. |

## 11. Questions that would change a rule

1. ~~Must hosted TestPyPI succeed before production upload?~~ Settled by D6 and SA547: the hosted TestPyPI upload is blocking, `verify-testpypi` reconciles the candidate filenames and SHA-256 there, and `publish-pypi` waits for that check and the isolated install smoke; the manual production-only path keeps its verified-candidate check and approval.
2. ~~Should shell and manage preserve raw child status as an explicit exception?~~ Settled by D13 and SA558: the shell and manage wrappers return 1 for a child failure and name the child's original status in the redacted diagnostic; wrapper usage errors stay 2.
3. ~~Is the auxiliary Notifications provider map intentionally volatile on disable?~~ D11 requires retention. SA541's configured controls confirmed the loss; SA569 retains `ANYMAIL` while off and the conformance tests now reject its absence. The separate console-off backend expectation stays.
4. Does the public metadata rule classify anonymous auth as noindex? Five of seven audited public page families lack metadata on inspected representatives.

## 12. Reconciliation log

Earlier dated entries are retained in the pre-write Git snapshot at `90fb85ef:docs/others/coherence-audit.md`. This table records the current disposition of every prior ID. Previously reported runs keep their dated basis. Closure does not imply this audit executed a check.

| Date and prior ID | Disposition | Current evidence or limit |
| --- | --- | --- |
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
