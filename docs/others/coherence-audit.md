# Coherence Audit — Cross-Module Conformance

Audited: `fbe6bda98e699f9d412b32154fd3c1b1b5934e5f` (v90) · 2026-11-18 · working tree dirty (only the three audit deliverables, excluded from product evidence) · visibility public · prompt: deep-coherence-audit v4 · passes: 2 · stopping reason: the continuation finished the census of the 45-commit delta. It re-censused `core-module-name-sites` under rule 37's current exception table and found one new unlisted site. A second pass reopened every cited anchor. The budget did not reach the 24 pairs now at `runs_sampled: 3`. No test, build, generator, linter or detector was run · run: partial

Source basis: HEAD `fbe6bda9`. The product tree is clean. The only changed paths are the audit deliverables: `docs/others/tech-audit.md` and `docs/others/arch-audit.md` are dirty, at SHA-256 prefixes `676a7024…` and `7b68dabe…`. This file was `6472ab22…` before this pass (committed). The prior pass's basis was `68d55acb` (2026-11-17), and several rows were updated in place by later delivery commits (SA435–SA444b). Scratch notes are in `/tmp/claude-1000/-home-victor-code-quickscale/9d15e28b-d9d8-48a7-928f-19be8226c61e/scratchpad/coh/`. This file is the audit's only repository write.

This pass is a continuation (§3c) over `68d55acb..fbe6bda9`: 45 non-merge commits, 140 changed files outside `docs/`. Delegation was not used: enumeration, judgment and the recheck ran sequentially in one agent, and no fresh cold verifier was used. The only executions were read-only `git`, `grep`, `sed`, `sha256sum` and `gh run list`. No repository test, build, generator, linter, hook or detector was run. The latest hosted CI run is from 2026-11-01 (`e6e82153`), so no supplied run evidence covers the delta.

Visibility is **public** (carried from verified hosting metadata). Item 1 overlaps a technical finding that the public tech report already states. This report keeps it at the rule level: it gives file anchors only, and no operating procedure for causing the mismatch.

## 1. Orientation and coverage

QuickScale is a Python 3.14 / Django 6 generator, CLI, runtime library, first-party `quickscale_ui` kit, and workspace of twelve embedded Django modules. The generated frontend is templates-first: Django templates on the kit, plus htmx, Alpine (CSP build), and declared islands. Supported contexts are unchanged from the prior run: the monorepo, installed core/CLI/kit, standalone module distributions, generated Docker development projects, and Railway/PostgreSQL 18 applications. The following remain unknown: actual deployments, installed versions, credentials, retention obligations, and branch protection.

The module contract is the same explicit, shared one:
- `module_conventions.md` rules 1–52 (rule 31 is a retired stub);
- `module-extension.md`;
- `module_architecture.md`;
- `decisions.md`.

Versions are lockstep at 0.90.0.

### Population register

| ID | Membership / discovery | Total / inspected / skipped | Bounds |
|---|---|---:|---|
| modules | Real `quickscale_modules/*/module.yml` directories, reconciled with the catalog | 12 / 12 / 0 | Unchanged membership |
| packages | Five workspace distributions plus twelve modules; the root `pyproject.toml` is the workspace, not a distribution | 17 / 17 / 0 | Metadata only |
| commands | Public `quickscale_*.py` module management commands | 17 / 17 / 0 | Unchanged count |
| cli-commands | Terminal proceed/save/cancel workflows | 6 / 6 / 0 | Source recheck of the shared abort |
| json-collections | First-class routed GET collections | 12 / 12 / 0 | Carried; the orgs paginator was rechecked |
| scripts-gates | `scripts/gate_registry.json` `gates` rows | 26 / 26 / 0 | Implication recomputed: 0 local+hosted rows lack publish |
| models | Module `models.py` classes, with approved abstract bases | 41 / 41 / 0 | No class added or removed in the delta (diff of `^class` lines) |
| project-contract-steps | Top-level `id` entries in `project_contract.yml` | 126 / 126 / 0 | 252 nested instructions; 91 manual / 22 informational / 3 managed / 10 package; 91 content checks; 0 duplicate IDs |
| manifest-wiring-fields | Executable `wiring_projections` fields | 4 / 4 / 0 | apps, middleware, url_includes, pre_home_url_includes; `spa_routes` is now refused by name |
| kit-consuming-modules | Modules whose templates load `qs_ui` | 7 / 7 / 0 | auth, billing, blog, CRM, forms, listings, orgs |
| template-declaring-modules | Manifests that declare `templates` | 9 / 9 / 0 | Unchanged |
| org-page-shells | Module page bases under the active-org shell | 6 / 6 / 0 | Banner now comes from the shell tag |
| **dr-backup-connection-consumers** (new) | Production consumers of the DR backup connection; SA435 routes every resolution through `resolve_guarded_backup_connection` | 6 consumers / 3 operations / 0 skipped | Capture (`_capture.py`, `_metadata.py`), restore (`_restore.py`); the post-restore target (`adapter.py`) reuses the restore's guarded connection |
| **core-module-name-sites** (new) | Non-docstring references to a module's identity: package name, app label, settings name, `QS_<MODULE>_` environment name, or template path. Scope is core runtime, `dr_engine` and the kit, outside rule 37's listed `module_options.py`/`social_manifest.py` constants | 11 / 11 / 0 | 1 listed (`runtime/urls.py` template-URL table), 8 core unlisted, 2 kit |
| authoring-guides, docs-content, theme, saas-selection-ui, organization-creation-transports, retirement-surfaces, generator-templates | As in the prior run | carried | Delta did not touch their membership. SA424 cleaned retirement-surface text, recorded resolved on 2026-11-17 |

The prior `manifest-wiring-fields` population counted five fields, including `spa_routes`. SA423 removed that field from the executable set: `loader_derivation_rules.py:57-66` now refuses it by name. The denominator is therefore four. This is a current-state correction, not a retroactive one.

### Namespaces, references, and authoring context

All namespace rows from the prior run hold. The delta added no new public name.

**Consumer edge retired.** SA410 added a core-owned `quickscale_purge_authority.E001` location check and `register_purge_authority_check()` registrar; SA439 made the call the consumer declaration, and SA444b retired both with the file journal. The current core-facing declaration is `register_purge_history_table`, which carries the owner's reader and re-applier without naming the module.

### Delta after the prior source basis (`ce5933b7..68d55acb`)

**Convention-applying:**
- SA423 refuses `spa_routes` and removes it from the loader, resolver, assembler, `ModuleWiringSpec` and seven adapters.
- SA424 cleans the SPA residue and guards rule references.
- SA422 adds the orgs kit dependency and rule-39 template scanning.
- SA417 moves the VIEW-AS banner into the shell.
- SA415 moves the kit wiring into kit-owned shell fragments.
- SA425 derives gate package roots.
- SA421 derives the tenant M2M classification.
- SA426 derives the closed-ticket pins.
- SA412 binds contract steps to their evidence.

**Convention-breaking / observed residue:**
- SA407 added the backup-database identity check to capture only; at the audit basis the restore and post-restore resolvers still skipped it (Item 1, resolved by SA435).
- SA410 added a core predicate that names orgs and a backups setting; SA439 made it a declaration and SA444b retired it with the file journal (Item 2).
- The SA413 redaction policy was copied into three generated `LOGGING` blocks, and its adoption check tested only for presence at the audit basis (gap 49, closed by SA432).

**Unrelated:** the roadmap rebalances, the changelog, and release notes. SA408, SA409, SA411, SA414, SA416, SA418, SA419 and SA420 are behaviour fixes owned by the technical audit; none of them changed a sibling convention. No commit message was used as proof.

### Delta after the prior source basis (`68d55acb..fbe6bda9`)

**Convention-applying:**
- SA435 adds the single guarded connection entry point (Item 1, resolved).
- SA438 makes the restore gate an explicit request parameter.
- SA439 adds the purge capability; SA444a/b then retire the file journal into `register_purge_history_table`.
- SA440 adds the open-world string-form scan to rule 37 and lists every site.
- SA432 checks that every `LOGGING` handler lists the redaction filter.
- SA429/SA430 move CI and install stations onto the exported workspace roster.
- SA431 keys the kit's Bandit suppressions by file and test ID.
- SA434 refuses leftover retired environment names through one core rename map. That map is listed under rule 37.

**Convention-breaking / observed residue:**
- SA443b (`414cefd0`) adds `SOURCE_DB_URL_ENV_VAR = "QS_BACKUPS_SOURCE_DB_URL"` and its read to core (`dr_engine/_cross_database.py:43,221`). It also reads `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` (`:227`). The file has no `RULE_37_ALLOWED_STRING_SITES` entry, and the commit does not touch rule 37 or its harness. Item 2 is re-scoped below and gap 51 is opened.
- The listed orgs tombstone probe (`dr_engine/_purge_barrier.py:32`) has a self-referential revisit trigger ("the `core-module-name-references` coherence item is scheduled"). That trigger has fired: the roadmap schedules the item as SA445–SA447 (`roadmap.md:389`). None of those tickets covers the probe (`roadmap.md:360-362`).

**Unrelated:** roadmap rebalances, changelog, and behaviour fixes owned by the technical audit (SA436, SA437, SA442, SA443a, SA448). No commit message was used as proof; every classification above was read at source.

### Aspect × population activation / coverage

| Population | Aspect(s) | Activation / coverage | Evidence bounds |
|---|---|---|---|
| modules | A | active / complete | Twelve identities |
| modules | B, C, D, E, F, G, H, I, K, L, M, O, P, R, S, T, V | active / sampled | Delta paths plus prior anchors |
| modules | Q | inert | English-only rule; the template i18n lead stays pending |
| commands | J | active / sampled | Count only; the flag census is not redone |
| cli-commands | J | active / complete | Shared abort rechecked |
| json-collections | H | active / complete | Carried with an orgs recheck |
| scripts-gates | N, U | active / complete | Implication recomputed |
| authoring-guides | O | active / complete | Carried; SA424 checklist confirmed |
| docs-content | O | active / sampled | Spot checks |
| saas-selection-ui | P | active / complete | Carried |
| organization-creation-transports | D | active / complete | Shared form/service rechecked |
| project-contract-steps | R, L | active / sampled | Full ID/class census; prose not proved |
| theme | P, Q | active / sampled | Shell tags rechecked |
| packages | N | active / complete | Seventeen distributions |
| packages | U | active / partial | Artifacts not built |
| org-page-shells | E | active / complete | Shell tag; no module-base include remains |
| kit-consuming-modules | C | active / complete | Seven consumers declare the kit |
| template-declaring-modules | O | active / complete | Carried; notifications answer rechecked |
| manifest-wiring-fields | L | active / complete | Four live fields plus the named refusal |
| retirement-surfaces | O | active / complete | Carried (SA424) |
| generator-templates | L | active / sampled | LOGGING blocks diffed; emitted output not generated |
| dr-backup-connection-consumers | B | active / complete | All six production call sites and both guards |
| core-module-name-sites | C | active / complete | Grep census over `quickscale_core/src/{runtime,dr_engine}` and `quickscale_ui/src`; docstring-only mentions excluded |

**§3c.3 note (2026-11-18).** The 24 pairs below (17 `modules` aspects plus 7 others; earlier passes miscounted them as fourteen) were already at `runs_sampled: 2`. They are sampled again and reach `runs_sampled: 3`. **The §3c.3 obligation is not met, and this report does not claim that sampling is sufficient.** The continuation's budget went into the delta and the re-census of `core-module-name-sites`. These pairs are: `modules` B–V, `commands/J`, `docs-content/O`, `project-contract-steps` R/L, `theme` P/Q, and `generator-templates/L`. They need a dedicated full-census run, split by aspect (for example with delegated per-aspect workers under §3a), before any further delta pass. Until then, the report's silence on them is absence of evidence. For this pass, the delta paths inside them were sampled: DR/backups (modules B, F, S, T, V), the orgs purge-history import command (commands/J), and the operations runbook (docs-content/O).

## 2. Machine-readable index

```yaml
schema: coherence-audit/v3
prompt: deep-coherence-audit/v4
run: partial
audited: "fbe6bda98e699f9d412b32154fd3c1b1b5934e5f"
snapshot_basis: "HEAD fbe6bda9 product source (clean); dirty tech/arch deliverables excluded (676a7024…, 7b68dabe…); prior deliverable sha256 6472ab22… at basis 68d55acb"
visibility: public
populations:
  - {id: modules, size: 12, inspected: 12, unknown: 0, discovery: "module.yml, catalog, root editable dependencies"}
  - {id: packages, size: 17, inspected: 17, unknown: 0, discovery: "five workspace distributions plus twelve modules"}
  - {id: commands, size: 17, inspected: 17, unknown: 0, discovery: "public quickscale_*.py command files"}
  - {id: cli-commands, size: 6, inspected: 6, unknown: 0, discovery: "registered terminal-cancellation workflows"}
  - {id: json-collections, size: 12, inspected: 12, unknown: 0, discovery: "routed first-class resource GET collections"}
  - {id: scripts-gates, size: 26, inspected: 26, unknown: 0, discovery: "gate_registry.json gates"}
  - {id: models, size: 41, inspected: 41, unknown: 0, discovery: "38 concrete plus 3 approved abstract classes; no class delta"}
  - {id: authoring-guides, size: 2, inspected: 2, unknown: 0, discovery: "linked manifest-admission workflow"}
  - {id: docs-content, size: 42, inspected: 42, unknown: 0, discovery: "carried; not recounted"}
  - {id: theme, size: 1, inspected: 1, unknown: 0, discovery: "showcase_react generated scaffold"}
  - {id: saas-selection-ui, size: 2, inspected: 2, unknown: 0, discovery: "organization list and dashboard/select session route"}
  - {id: organization-creation-transports, size: 2, inspected: 2, unknown: 0, discovery: "orgs HTML and JSON creation routes"}
  - {id: project-contract-steps, size: 126, inspected: 126, unknown: 0, discovery: "project_contract.yml top-level ids; 252 nested instructions"}
  - {id: org-page-shells, size: 6, inspected: 6, unknown: 0, discovery: "module page bases under the active-org shell"}
  - {id: kit-consuming-modules, size: 7, inspected: 7, unknown: 0, discovery: "modules whose templates load qs_ui"}
  - {id: template-declaring-modules, size: 9, inspected: 9, unknown: 0, discovery: "extension_surfaces containing templates"}
  - {id: manifest-wiring-fields, size: 4, inspected: 4, unknown: 0, discovery: "_WIRING_FIELDS; spa_routes refused by _RETIRED_WIRING_FIELDS"}
  - {id: retirement-surfaces, size: 16, inspected: 16, unknown: 0, discovery: "carried (SA424)"}
  - {id: generator-templates, size: 1, inspected: 1, unknown: 0, discovery: "generated theme/template set"}
  - {id: dr-backup-connection-consumers, size: 6, inspected: 6, unknown: 0, discovery: "production call sites of _resolve_backup_connection (3 operations)"}
  - {id: core-module-name-sites, size: 10, inspected: 10, unknown: 0, discovery: "(file, module) sites in quickscale_core/src/{runtime,dr_engine,contracts} and quickscale_ui/src carrying a module package/label/stem path/QS_<M>_ name in a non-docstring string; recounted 2026-11-18 by rule 37 key, not by line"}
coverage:
  - {population: modules, aspect: A, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: modules, aspect: B, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: C, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: D, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: E, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: F, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: G, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: H, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: I, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: K, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: L, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: M, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: O, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: P, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: R, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: S, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: T, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: V, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "delta-sampled; §3c.3 unmet; dedicated full run required"}
  - {population: modules, aspect: Q, activation: inert, reason: "explicit English-only module policy; template i18n tags remain a pending lead", runs_sampled: 0, last_basis: "68d55acb"}
  - {population: commands, aspect: J, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "count only; flag census carried; promote next run"}
  - {population: cli-commands, aspect: J, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: json-collections, aspect: H, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: scripts-gates, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: scripts-gates, aspect: U, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: authoring-guides, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: docs-content, aspect: O, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "promote next run"}
  - {population: saas-selection-ui, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7", note: "carried; delta did not touch it"}
  - {population: organization-creation-transports, aspect: D, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: project-contract-steps, aspect: R, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "ID/class census complete; prose obligations sampled; promote next run"}
  - {population: project-contract-steps, aspect: L, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "promote next run"}
  - {population: theme, aspect: P, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "promote next run"}
  - {population: theme, aspect: Q, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "promote next run"}
  - {population: packages, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: packages, aspect: U, activation: active, coverage: partial, runs_sampled: 0, last_basis: "68d55acb", note: "artifacts not built; publication execution unknown"}
  - {population: org-page-shells, aspect: E, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: kit-consuming-modules, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: template-declaring-modules, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: manifest-wiring-fields, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: retirement-surfaces, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: generator-templates, aspect: L, activation: active, coverage: sampled, runs_sampled: 3, last_basis: "fbe6bda9", note: "LOGGING blocks diffed; emitted output not generated; promote next run"}
  - {population: dr-backup-connection-consumers, aspect: B, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: core-module-name-sites, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "fbe6bda9"}
items:
  - id: dr-backup-connection-guard-pairing
    kind: drift
    status: resolved
    verification: confirmed
    aspect: B
    secondary_aspects: [T]
    cost: ["defect", "ambiguity"]
    population: dr-backup-connection-consumers
    members_affected: null
    rule_ref: "module_architecture.md:149-153 (capture and restore; the post-restore target reuses the guarded connection)"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: ["tech:dr-restore-target-identity-unchecked"]
    first_seen: "2026-11-17"
    last_verified: "2026-11-17"
    resolution: "SA435 adds resolve_guarded_backup_connection: capture and restore apply the identity guard (restore also on dry run) and the privilege guard before execution; the post-restore migration reuses the restore's guarded connection; test_dr_engine_connection_guards.py auto-discovers every resolver call and rejects the pre-fix form."
  - id: core-module-name-references
    kind: rule-violation
    status: open
    verification: confirmed
    aspect: C
    secondary_aspects: [B, N]
    cost: ["ambiguity", "tax"]
    population: core-module-name-sites
    members_affected: [] # every site is listed; SA445–SA447 and SA457 retire the remaining temporary entries
    rule_ref: "module_conventions.md:169-170 (rule 5), :722 (rule 35), :738-775 (rule 37); decisions.md:377-378 vs module_architecture.md:140-142"
    check: {kind: structural, state: observed-in-source, model: open-world}
    handoff: ["arch"]
    first_seen: "2026-11-17"
    last_verified: "2026-11-18"
    regressed: false # the item never closed
    note: "every site is listed; gap 51 closed with SA456"
  - id: view-as-banner-coverage
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: E
    cost: ["defect", "ambiguity"]
    population: org-page-shells
    members_affected: ["analytics", "billing", "theme"]
    rule_ref: "decisions.md:807-811; organizations.md:667"
    check: {kind: conformance, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-11-15"
    last_verified: "2026-11-17"
    verification_basis: "focused orgs and kit suites ran 2026-11-17"
    resolution: "The kit shell renders the orgs VIEW-AS banner once through `{% qs_shell_banner %}` in the generated theme base; the tag is inert without orgs, the four module-local includes are gone, and the orgs suite discovers every `OrgRoleMixin` page in the resolver and asserts one banner plus an anonymous public-page control."
  - id: orgs-ui-kit-dependency
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: C
    cost: ["defect", "tax"]
    population: kit-consuming-modules
    members_affected: ["orgs"]
    rule_ref: "module_conventions.md:777-786; module_architecture.md:209"
    check: {kind: dependency, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-15"
    last_verified: "2026-11-17"
    verification_basis: "focused module-conventions suite and live-tree check ran 2026-11-17"
    resolution: "orgs declares quickscale-ui in module.yml and pyproject.toml; rule 39 scans module templates for the qs_ui tag library and requires the dependency; controls reject the old orgs shape and accept the six peers."
  - id: manifest-declared-surface
    kind: rule-violation
    status: resolved
    verification: unknown
    aspect: L
    cost: ["tax", "ambiguity"]
    population: manifest-wiring-fields
    members_affected: null
    rule_ref: "module_architecture.md:376-385; module_conventions.md:818-820"
    check: {kind: structural, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-10-13"
    last_verified: "2026-11-17"
    regressed: true
    verification_limit: "source conforms at 68d55acb (SA423 refuses spa_routes by name; test_manifest_loader.py:2727-2736 is the negative control); the control was not run by this audit and no run evidence was supplied"
    resolution: "loader_derivation_rules.py:57-66 keeps four executable wiring fields and refuses spa_routes with its replacement; resolver, assembler, ModuleWiringSpec and seven adapters no longer carry it"
  - id: spa-retirement-residue
    kind: drift
    status: resolved
    verification: confirmed
    aspect: O
    cost: ["tax", "ambiguity"]
    population: retirement-surfaces
    members_affected: null
    rule_ref: "module-extension.md:764-771; module_conventions.md:818-820; module_architecture.md:376-385"
    check: {kind: documentation, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-11-15"
    last_verified: "2026-11-17"
    verification_basis: "focused module-conventions suite and live-tree check ran 2026-11-17"
    resolution: "The authoring checklist names only _TEMPLATE_MODULE_URLS; rule 31 is a retired stub; the five manifest comments describe frontend_resources as compatibility-only, the blog README lists only current managed files, and the core/orgs docstrings and harness comments describe the seam as retired; the docs-reference guard resolves every rule citation in the **A** documents and refuses the retired identifiers."
  - id: notifications-template-extension-answer
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: O
    cost: ["tax", "ambiguity"]
    population: template-declaring-modules
    members_affected: ["notifications"]
    rule_ref: "module_conventions.md:951-965; module-extension.md:498-500"
    check: {kind: documentation, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-11-15"
    last_verified: "2026-11-17"
    verification_basis: "focused module-conventions suite ran 2026-11-17"
    resolution: "notifications' Structured extension points names templates/quickscale_notifications/; rule 52 requires the module's override path or an explicit template-override/presentation-surface phrase; controls reject sender-only wording and another module's path."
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
    last_verified: "2026-11-15"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current source recheck"
    resolution: "The shared abort still covers the six terminal workflows; the reviewed six-workflow suite is present and the push/deploy declines route through it. Not re-run this pass."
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
    last_verified: "2026-11-15"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current source recheck"
    resolution: "Billing reconciliation still retains later progress and the summary before raising CommandError for actual provider/reconciliation errors; live/pending reservations remain successful outcomes. The command tests are present; not re-run this pass."
  - id: publish-context-conformance
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: U
    cost: ["tax", "ambiguity"]
    population: scripts-gates
    members_affected: ["check-module-app-declaration", "check-gate-suites"]
    rule_ref: "release_gates_policy.md:101-115"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-15"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current registry implication recomputed"
    resolution: "All 26 registry rows keep the local+hosted→publish implication; the publish workflow still invokes both commands. The new publish+e2e-only ui-snapshots gate is a valid separate context. Not re-run this pass."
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
    last_verified: "2026-11-15"
    regressed: true
    reopening_basis: "prior closure missed orgs; historical lifecycle flag retained"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current source recheck"
    resolution: "OrgApiListCreateView still returns one bare page sized by QS_ORGS_ORGANIZATIONS_PER_PAGE with deterministic order and an empty past-end page; the shipped-corpus detector still pins twelve collections. The generated useOrgs hook is retired; the Django org list page consumes the server-side page. Not re-run this pass."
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
    last_verified: "2026-11-15"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current template/session recheck"
    resolution: "The ordinary selector and second-create action remain absent; the Django organization list page opens the dashboard/select route, and OrgDashboardView.get records the active organization before flat content. The former React surfaces are retired by SA390."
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
    last_verified: "2026-11-15"
    verification_basis: "prior focused-suite evidence 2026-11-06 retained; current source recheck"
    resolution: "OrgCreateForm.save still delegates to the shared service guard used by both transports; the first-create, second-create/concurrency, invitation and admin controls remain present. Not re-run this pass."
  - id: module-manifest-absence-guidance
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: O
    cost: ["tax", "ambiguity"]
    population: authoring-guides
    members_affected: null
    rule_ref: "module_architecture.md:214; module-extension.md:857-870"
    check: {kind: conformance, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-04"
    last_verified: "2026-11-15"
    verification_basis: "prior doc-check evidence 2026-11-06 retained; current guide recheck"
    resolution: "The architecture guide still states the mandatory manifest/adapter and no-fallback rule; module-extension.md still carries the four-case admission-contract review. No manifest-less compatibility promise found."
  - id: core-cli-module-knowledge
    kind: drift
    status: accepted
    verification: confirmed
    aspect: C
    cost: ["tax"]
    population: modules
    members_affected: null
    rule_ref: "2026-10-13 acceptance retained; current module_conventions.md rule 37"
    check: {kind: structural, state: observed-in-source, model: open-world}
    handoff: ["arch"]
    first_seen: "2026-10-08"
    last_verified: "2026-11-15"
    revisit_trigger: "thirteenth module or new module-named apply step"
    note: "trigger not fired at 68d55acb; the unlisted core sites in core-module-name-references are outside this accepted scope"
    resolution: "Twelve modules remain; the rule-37 exception table was updated with the seam/urls/env-sync exceptions but no thirteenth module or new module-named apply step was added. Accepted scope retained."
  - id: theme-retired-error-shapes
    kind: drift
    status: superseded
    verification: confirmed
    aspect: P
    cost: ["tax"]
    population: theme
    members_affected: null
    rule_ref: "SA390 SPA retirement"
    check: {kind: structural, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-10-16"
    last_verified: "2026-11-15"
    resolution: "Superseded by SA390: useApi.ts and the React page/client tree no longer exist; the theme's client surface is islands only."
  - id: theme-request-paths
    kind: drift
    status: superseded
    verification: confirmed
    aspect: P
    cost: ["tax"]
    population: theme
    members_affected: null
    rule_ref: "SA390 SPA retirement"
    check: {kind: structural, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-10-16"
    last_verified: "2026-11-15"
    resolution: "Superseded by SA390: the React pages, hooks, seam files, and shell routes are retired; module pages are server-rendered templates."
  - {id: planning-naming-doc-unindexed, kind: rule-violation, status: resolved, verification: unknown, aspect: O, cost: ["tax"], population: docs-content, first_seen: "2026-11-03", last_verified: "2026-11-04", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: generated-module-branches, kind: rule-violation, status: resolved, verification: unknown, aspect: L, cost: ["tax", "ambiguity"], population: generator-templates, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: notifications-anymail-wiring-split, kind: rule-violation, status: resolved, verification: unknown, aspect: B, cost: ["tax"], population: modules, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: billing-feature-gate, kind: rule-violation, status: resolved, verification: unknown, aspect: H, cost: ["ambiguity"], population: modules, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: billing-admin-org-filter, kind: drift, status: resolved, verification: unknown, aspect: E, cost: ["tax"], population: tenant-admin-classes, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: forms-tenant-isolation-evidence, kind: drift, status: resolved, verification: unknown, aspect: M, cost: ["tax"], population: tenant-isolation-suites, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: tenant-suite-default-role, kind: drift, status: resolved, verification: unknown, aspect: M, cost: ["tax"], population: test-settings, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: crm-null-org-legacy, kind: rule-violation, status: resolved, verification: unknown, aspect: G, cost: ["tax", "ambiguity"], population: tenant-models, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: public-read-marker-mixins, kind: rule-violation, status: resolved, verification: unknown, aspect: E, cost: ["ambiguity"], population: modules, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: listings-publish-org-fallback, kind: drift, status: resolved, verification: unknown, aspect: D, cost: ["ambiguity"], population: modules, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: stale-isolation-narratives, kind: drift, status: resolved, verification: unknown, aspect: O, cost: ["tax"], population: tenant-isolation-suites, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: orgs-invitation-notification-failure, kind: drift, status: resolved, verification: unknown, aspect: F, cost: ["defect", "ambiguity"], population: modules, first_seen: "2026-10-24", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: readonly-admin-computed-fields, kind: rule-violation, status: resolved, verification: unknown, aspect: E, cost: ["defect", "tax"], population: readonly-admin-classes, first_seen: "2026-11-02", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: webhook-unmatched-event-policy, kind: drift, status: resolved, verification: unknown, aspect: H, cost: ["defect", "ambiguity"], population: inbound-webhooks, first_seen: "2026-11-02", last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: cli-module-name-branches, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: startup-presence-guard-copies, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: throttle-rate-merge-copies, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: readme-flag-coverage, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-02", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: api-renderer-parser-pinning, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: superuser-escape-spelling, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: adapter-restates-manifest-validation, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: command-off-refusal-and-atomic, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: test-ticket-ids-in-identifiers, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: test-harness-parity, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-10-16", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: pyproject-residue, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: manifest-option-residue, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-11-03", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: structured-log-fields, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: "2026-10-16", verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: module-enabled-switch, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: markdownx-shared-mount, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: tenant-authorization, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: option-schema-and-validation, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: unauthenticated-status-code, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: module-error-http-mapping, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: startup-checks-and-errors, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: upward-name-references, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: throttle-attachment, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: optional-sender-guard, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: module-dependency-direction, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: capability-collection, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: command-flag-conventions, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: dependency-spec-sources, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: secret-env-var-names, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: session-and-host-names, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: model-basics, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: template-folder-depth, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: test-file-names, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: ticket-ids-in-shipped-source, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: constraint-purpose-tokens, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
  - {id: contract-vintage-identity, kind: drift, status: resolved, verification: unknown, aspect: null, cost: [], population: null, first_seen: null, last_verified: null, verification_limit: "last-known lifecycle retained; bound guard/acceptance or named review unavailable"}
gaps:
  - {id: 44, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: manifest-declared-surface, note: "load-time refusal present; control not run by this audit"}
  - {id: 47, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: dr-backup-connection-guard-pairing, note: "SA435 auto-discovering AST check; rejecting control is the pre-fix restore form, accepting controls capture and dry run"}
  - {id: 48, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: core-module-name-references, note: "SA440 rule 37 string-form scan over core and kit; rejecting controls are the pre-SA438 restore-gate and purge-predicate forms, accepting controls runtime/urls.py and module_options.py"}
  - {id: 49, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: null, note: "SA432 reissues the step as sa413-log-redaction-v2 and parses every module-level LOGGING block so every handler's filters list must name redaction; rejecting control is a mail_admins handler without it, accepting control the current templates"}
  - {id: 50, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: core-module-name-references, note: "SA440 adds the kit to rule 37's corpus; _shell.py's orgs entries are listed with reason, trigger and fix"}
  - {id: 51, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: core-module-name-references, note: "SA456 lists the cross-database site; check-module-conventions passes; rejecting control without the entry, accepting control _connection.py"}
counts:
  unique_confirmed_open: 1
  cost_defect: 0
  cost_collision: 0
  cost_tax: 1
  cost_ambiguity: 1
  current_resolved_confirmed: 12
  prior_accepted_confirmed: 1
  resolved_unverified: 50 # 49 historical plus manifest-declared-surface
  prior_superseded: 2
  open_enforcement_gaps: 0
  collisions: 0
```

## 3. Summary table

**One unique confirmed open item; no open enforcement gap.** Overlapping cost totals: **defect 0, collision 0, tax 1, ambiguity 1**.
- Twelve current items are resolved and confirmed at source.
- One prior item remains accepted.
- Fifty IDs are `resolved` with `verification: unknown`: the 49 historical IDs plus `manifest-declared-surface`, whose control was not run.
- Two IDs are superseded.
- No enforcement gap is open; gap 51 closed when SA456 listed the site and the check ran.

| Priority / ID | Kind | Aspect / population | Cost | Affected / applicable | Status / confidence |
|---|---|---|---|---|---|
| 1 · `core-module-name-references` | rule-violation | C (B, N) / core-module-name-sites | ambiguity, tax | all 10 sites listed; nine have a scheduled retirement (SA445–SA447, SA457) and `runtime/urls.py` is permanent | open / high (cost: medium) |
| prior `manifest-declared-surface` | rule-violation | L / manifest-wiring-fields | — | 0 of 4 | resolved / verification unknown |
| prior `core-cli-module-knowledge` | drift | C / modules | tax | accepted scope; trigger not fired | accepted / source-confirmed |

Item 1 is resolved by SA435; item 2 is the remaining open item.

## 4. Aspect sections

### A — Identity and shared namespaces

| Effective value / state | Members / count | Source |
|---|---|---|
| present: manifest/package 0.90.0; package `quickscale_modules_<m>`; label `quickscale_<m>` | modules / 12 | Every `module.yml`, `pyproject.toml`, `apps.py` |
| present: matching URL app namespace `quickscale_<m>` | analytics, auth, billing, blog, CRM, forms, listings, notifications, orgs, social / 10 | Respective `urls.py:app_name` |
| not-applicable: no ordinary public module URLconf | backups, storage / 2 | Admin/adapter routes; storage's MarkdownX mount is a shared guarded URLconf |

**Already consistent:** package identity, Django label, and public stem are one family; the env rename is complete; package/label target slices remain unscheduled and accepted. **Items:** none. **Unknowns / exceptions:** database truncation and dynamic identifier lifetime were not exhaustively traced; vendor/admin exceptions remain explicit. No collision was established.

### B — Configuration and feature policy

| Effective value / state | Members / count | Source |
|---|---|---|
| present: generic settings registration from `ready`; own `is_enabled` exported | modules / 12 | `apps.py`, `services.py`; core runtime conventions |
| present: private frozen snapshot with `from_settings` | analytics, billing, notifications, social / 4 | Each `_settings.py` |
| present: private builder over a core-owned snapshot type | backups / 1 | `_settings.py`; core backup policy snapshot |
| unknown/not required by a demonstrated caller: multi-setting snapshot | auth, blog, CRM, forms, listings, orgs, storage / 7 | Direct settings access does not require one |

**Already consistent:** all twelve manifest/registration cells; no runtime fallback inferred from a mapping accessor; `QS_*` settings and retired-name refusal are consistent. **Items:** none. **Unknowns:** every projected default, override, secret rotation/reload path and actual deployment use; no claim that all runtime readers were proved conforming.

### C — Dependencies and layering

| Required module value / state | Members / count | Manifest anchor |
|---|---|---|
| present `required_modules: []` | backups, notifications, storage / 3 | Respective `module.yml` |
| present `[orgs]` | analytics, auth, billing, CRM, social / 5 | Respective `module.yml` |
| present `[orgs, storage]` | blog, listings / 2 | Respective `module.yml` |
| present `[analytics, notifications, orgs]` | forms / 1 | `module.yml` |
| present `[auth, notifications]` | orgs / 1 | `module.yml` |

| Kit dependency / state | Members / count | Source |
|---|---|---|
| present in manifest and pyproject; seven templates load `qs_ui` | auth, billing, blog, CRM, forms, listings, orgs / 7 | `dependencies` and `pyproject.toml`; `templates/quickscale_orgs/*.html` |

**Already consistent:** all twelve carry bare `required_modules` and package-only `dependencies`; every module declares `quickscale-core`; declared dependency names have pyproject specs; the layer table governs imports and capability vocabulary. **Items:** none (the prior `orgs-ui-kit-dependency` is resolved). **Accepted:** `core-cli-module-knowledge`, rule 37's reasoned exceptions; trigger remains a thirteenth module or new module-named apply step. **Unknowns:** dynamic imports/reference closure and inverse runtime-package equality; see residual work.

### D — Public service semantics

| Value / state | Members / count | Source |
|---|---|---|
| present `services.__all__` and own enabled question | modules / 12 | Every `services.py`; core package-service resolver |
| selected refusal raises module error | blog, CRM, listings, storage, billing / 5 | Service mutators; billing client |
| deliberate result/completion variants | analytics best-effort capture; notifications durable logical message plus delivery status; backups recovery/launch APIs / 3 | `decisions.md`; respective services |
| present extension-class behavior contract | notifications / 1 | `extension.py`; `get_extension("notifications")` |
| unknown: full exported semantics | auth, forms, orgs, social / 4 | Export census is not every-path proof |

**Already consistent:** explicit service publication, keyword-only signatures, role-sensitive completion, and the notifications extension class. **Items:** none. **Exceptions:** analytics' best-effort result and notification logical acceptance differ by purpose; notifications is the only extension-class module. **Unknowns:** notification validation/template errors at API boundaries; exported classes alone do not prove a reachable unmapped failure.

**Organization creation (D.2):**

| Effective ordinary SaaS creation / state | Members / count | Source |
|---|---|---|
| present: first creation creates an owner membership; an existing ordinary member is refused at the shared boundary | HTML `OrgCreateView`, JSON `OrgApiListCreateView.post` / 2 | Shared `OrgCreateForm` → service guard; focused policy tests |
| present: pair uniqueness is per user/organization; ordinary creation additionally refuses any existing membership | both transports / 2 | Model/service; creation tests |
| unknown: future multi-membership acquisition roles | invitation/admin paths / 2 | Separate sanctioned contexts; not this creation subgroup |

**Already consistent:** both transports share the creation form, transactional service guard, and first-organization-only rule. **Items:** none. **Exceptions / unknowns:** invitation acceptance and operator membership add remain separate; no global user-membership uniqueness is prescribed.

### E — Authorization and trust

| Inspected role / state | Members / count | Source |
|---|---|---|
| present public system-org read mixin | blog, listings, social / 3 | Respective public-read mixins |
| present no-tenant-read presentation marker | billing, forms / 2 | `PublicReadPresentationMixin` users |
| present shared tenant-admin contract / selected class review | 20 tenant-model admins (prior census; not re-counted this pass) | Orgs admin bases and prior-ID rechecks |
| present: shell renders the orgs VIEW-AS banner once while active, inert without orgs | six module shells + theme / 7 | `{% qs_shell_banner %}` in `base.html.j2`; module bases carry no include |

**Already consistent:** public-read roles are distinct documented contracts; operator admin and ordinary content authority differ. **Items:** none (the prior `view-as-banner-coverage` is resolved). **Unknowns:** full host/custom view overrides and deployed staff/operator assumptions; no new security-conformance claim is made. The necessary private security evidence remains outside this report.

### F — Effects and transactions

| Effective selected path / state | Members / count | Source |
|---|---|---|
| present `on_commit` for inspected post-write effects | notifications, forms, orgs, social, blog, CRM / 6 | Respective services/views/receivers |
| explicit vendor-before-write exception | billing / 1 | Rule 21; checkout/reservation services |
| purge authority / restore preflight | orgs + backups / 2 | Database purge history and restore preflight |
| unknown: full effect closure | analytics, auth, backups, listings, storage / 5 | Unread paths not called absent |

**Already consistent:** the effect owner schedules inspected callbacks; a purge history row is written in the deletion transaction and restore refuses an unreconciled point. **Items:** none. **Unknowns:** not all rollback negatives were read; no tests were run.

### G — Model basics and extensions

| Source value / state | Members / count | Source |
|---|---|---|
| concrete tenant inheritance / approved Meta inheritance | billing 4, blog 4, CRM 7, forms 4, listings 1, social 2 / 22 | Each `models.py`; approved bases |
| other concrete model roles | auth 1, backups 3, billing 3, blog 1, notifications 4, orgs 4 / 16 | Account/global/provider/configuration contexts |
| no concrete models | analytics, storage / 2 | Source file census |
| explicit abstract extension bases | orgs `TenantModel`, listings `AbstractListing`, social `BaseSocialItem` / 3 | Respective models |

**Already consistent:** 38 concrete plus 3 abstract classes; tenant markers preserve extension invariants; settings mirrors and provider inbox rows differ in purpose. **Items:** none. **Exceptions:** singleton ordering and unnamed indexes on approved abstract models; concrete subclasses own index names. **Unknowns:** full field semantics, storage constraints, migration sequencing and rollback were not executed.

### H — API/protocol shape

| Effective collection value / state | Members / count | Source / consumer |
|---|---|---|
| present bare paged arrays via setting-owned core paginator | CRM 7, forms 2, billing 2, orgs 1 / 12 | Module views/serializers; core paginator |
| denominator | 12 | 12 paged / 0 unpaged / 0 unknown for this aspect |

**Already consistent:** twelve first-class collections share the effective contract; the shipped-corpus detector pins the twelve; `OrgApiListCreateView` returns one bare page. **Items:** none (the prior `http-api-shape` remains resolved). **Exceptions / unknowns:** composite members document, upload/parser endpoints, provider-signature webhooks and detail documents are outside the collection role; a concurrency/cursor-stability guarantee is not claimed.

### I — Outbound integrations

| Client role / state | Members / count | Source |
|---|---|---|
| present module provider client | analytics PostHog, billing Stripe, notifications Anymail/Resend, storage S3 / 4 | Respective services/clients |
| present policy passed to core DR engine | backups / 1 | `_settings.py`, persistence port |
| not-applicable to this direct-client subgroup | auth, blog, CRM, forms, listings, orgs, social / 7 | Delegation/framework paths |

**Already consistent:** module credentials/client responsibilities follow purpose; email senders delegate. **Items:** none. **Unknowns:** SDK/proxy effective timeout and retry defaults, total deadlines and provider runtime behavior. Different numeric budgets were not treated as drift without a shared requirement.

### J — Commands and jobs

Public command membership remains: backups create, dr_adapter_call, pin, prune, record_verification, report, restore, sync_media, validate (9); orgs check_tenant_isolation, create_site_org, promote_to_saas, purge_organization (4); forms seed_presets, anonymize_submissions (2); billing reconcile_checkouts (1); storage media_inventory (1).

| Named aspect / value | Members / count | Source |
|---|---|---|
| present trigger manual by default; shared scheduled-off helper first | backups create/prune, forms anonymize_submissions / 3 | Command files; core helper |
| not-applicable scheduled promise | remaining public commands / 14 | Flag census; operator/manual roles |
| present expected-error translation in inspected paths | backups 9, orgs 4, storage 1 / 14 | Command sources |
| present caught provider errors then CommandError after the summary | billing reconcile_checkouts / 1 | Command; tests |
| not-applicable deeper expected-error translation | forms two commands / 2 | Private helpers have no expected-failure branch |

**Already consistent:** all 17 flags censused; seven explicit `--json` commands; no retired selector spelling found. **Resolved:** `command-failure-exit-contract`. **Unknowns:** the error table certifies only named paths; scheduled-off applies to scheduled provenance.

| Effective terminal decline / state | Members / count | Source |
|---|---|---|
| present abort / exit 1 | plan, apply, update, remove, push, deploy railway / 6 | Shared abort; reviewed six-workflow suite |

**Already consistent:** the shared abort covers every terminal decline; noninteractive flags deliberately cover four workflows. **Resolved:** `deploy-cancellation-exit-code`. **Exceptions:** completed idempotent no-op apply is success; declining an optional feature while continuing is not terminal cancellation.

### K — Observability semantics

| Source value / state | Members / count | Source |
|---|---|---|
| present local logger; inspected splits preserve facade channels | analytics, auth, billing, blog, forms, listings, notifications, orgs / 8 | Services; split-facade loggers |
| local `getLogger` absent in source search | backups, CRM, social, storage / 4 | Module source search; core/caller logging may apply |

**Already consistent:** no equal telemetry name with demonstrated differing unit or meaning found. **Items:** none. **Unknowns:** complete security/audit event `extra=` classification, dashboards and redaction review; local logger absence imposes no demonstrated cost.

### L — Files, packaging, generation

| Effective required files / state | Members / count | Source |
|---|---|---|
| present manifest, adapter, services, apps, `py.typed`, `poetry.toml`, pyproject, README | modules / 12 | Each module root/package; discovery |
| present own public URL/templates only as applicable | purpose-dependent / 12 classified | Manifests and module files; rules 7/8/11/18 |
| present `extension_surfaces`, `ui_contract`, `required_modules`, `dependencies` | modules / 12 | All manifests |
| present four executable wiring fields; `spa_routes` refused by name with its replacement (SA423) | 4 fields / 0 divergent | `loader_derivation_rules.py:57-66`; negative control `test_manifest_loader.py:2727-2736` (not run) |

**Already consistent:** no placeholder module directories; one module-owned adapter source; required files present; the wiring schema is closed over live fields. **Items:** none current; `manifest-declared-surface` is resolved at source (`verification: unknown`, control unrun). **Unknowns/Exceptions:** emitted package/bundled-output parity was not generated or established; frozen migration helper copies are historical artifacts, not a demand to rewrite applied files.

| Generated-template branch / state | Members / count | Source |
|---|---|---|
| present: generic admin shortcut tag and manifest `project_blocks`; no per-module page branch | theme/admin templates / generic | Generated admin templates; `quickscale_admin` tag |
| present: explicit social module checks in the theme's public pages and the orgs import in the generated isolation test | 2 recorded rule 37 exceptions | `social/*.html.j2`; `tests/test_tenant_isolation.py.j2` |

**Already consistent:** the remaining per-module generated references are recorded exceptions, not hidden branches. **Items:** none; historical `generated-module-branches` remains resolved/unverified. **Unknowns:** emitted-output guard was not run.

### M — Tests and conformance evidence

| Evidence state / value | Members / count | Source |
|---|---|---|
| present test_apps and test_services | modules / 12 | Module tests directories |
| present test_migrations | model-owning modules / 10 | Same; analytics/storage no models |
| present isolation and RLS-boundary files | billing, blog, CRM, forms, listings, social / 6 | Respective tests; tenant counts |
| present shared collection hooks | modules / 12 | Conftest imports |
| present new extension/UI/env control suites | scripts / 3 suites | `test_extension_surfaces.py`, `test_ui.py`, `test_env_names.py` |
| supplied-run-evidence | none / 0 | Historical narrative/source tests do not supply bound run results |

**Already consistent:** automatic file discovery and purpose-based suite membership. **Items:** no new M item. **Unknowns:** all tests remain unrun; file presence does not establish behavioural inclusion or closure of prior resolutions.

### N/U — Tooling, gate parity, release trust

| Declared effective contexts | Named gates / count | Source |
|---|---|---|
| local serial+parallel, hosted, publish (no e2e trigger) | module-app-declaration, project-contract-vintage, gate-suites, website-migration-smoke, generated-deploy-posture, generated-project-automation, workflow-security, secret-scanning, module-conventions, split-facade-imports, migration-freeze, security-negative-probes, generated-workflow-lint, migration-hashes / 14 | `scripts/gate_registry.json` |
| local+hosted+publish+e2e-trigger | core-compat, module-core-imports, org-context-primitives, csrf-exempt, dependency-vulnerabilities, security-static-analysis / 6 | Registry |
| hosted only | check-commit-testimony / 1 | Registry |
| local only | quality / 1 | Registry |
| publish + e2e-trigger | frontend-proof, smoke-install, ui-snapshots / 3 | Registry |
| publish only | check-module-seals / 1 | Registry |

All 26 partition 14+6+1+1+3+1; the local+hosted→publish implication holds. **Already consistent:** generated projections follow declared membership. **Resolved:** `publish-context-conformance`. **Exceptions:** local-only quality, hosted-only testimony, publish-only seals, and the publish+e2e visual/smoke lanes have different contexts. **Unknowns:** actual CI runs, required branch statuses, artifact provenance verification; no bad release established.

All 17 package versions align at 0.90.0 and Python 3.14. Release classes: core/CLI/convenience/UI kit (4) use coordinated public wheel publication; devtools (1) is maintainer-only; modules (12) use immutable split tags/embed. The publish order is core → UI → CLI → convenience. **Items:** none (the prior `orgs-ui-kit-dependency` is resolved). **Unknowns:** actual built-artifact binding and publication execution.

### O — Documentation/governance

| Effective source value / state | Members / count | Source |
|---|---|---|
| present required README headings and five Extending subsections | modules / 12 | Every README; conformance harness |
| present current doc-index link | docs-content / 42 | `docs/index.md`; tracked-doc discovery |
| present four-surface extension table and rule 52 | extension guide / 1 | `module-extension.md`; all manifests |
| present authoring checklist | extension guide / 1 | `module-extension.md:548-771`; the current core edit list |
| present declared README extension answers | template-declaring modules / 9 | Manifests and READMEs; all nine answers name their surface |
| absent stale rule-31/seam/client-hook references | retirement-surfaces / 16 | prior `spa-retirement-residue` (resolved); guard in `scripts/module_conventions/_docs_references.py` |

**Already consistent:** required outlines, indexed naming plan, generic loader admission, and the four-surface model. **Resolved:** `module-manifest-absence-guidance`, `spa-retirement-residue`. **Items:** none. **Unknowns:** full README option/flag prose and every relative-link consumer were not revalidated by a run; historical navigation repair stays source-observed.

### P/Q — Frontend policy and presentation

| Effective surface / state | Members / count | Source |
|---|---|---|
| present templates-first shell, no SPA routes, project-owned nav, kit tags | theme / 1 | Theme `base.html.j2`; generated pages |
| present module page bases extending the shell with kit tags | analytics, auth, billing, blog, CRM, forms, listings, orgs / 8 | Respective base/page templates |
| present ordinary-user organization list, no selector, session-authority dashboard/select | saas-selection-ui / 2 | `org_list.html`; orgs views |
| present: shell renders the VIEW-AS banner once while active | analytics, billing, blog, CRM, listings, orgs, theme / 7 | prior `view-as-banner-coverage` (resolved) |
| present declared islands only (blog reading progress) | blog / 1 | Manifest; `qs_island`; Vite shim |
| theme translation tags, no locale catalogs | theme / 1 | Social/theme templates; default language |

**Already consistent:** selected client calls use the kit and server-rendered pages; loading/error/empty/success states were read on the org list; islands are declared and per-page. **Items:** none (the prior `view-as-banner-coverage` is resolved). **Exceptions:** solo hides SaaS surfaces; operator VIEW-AS is separately sanctioned; public pages that render a POST form or CSRF token stay private even when marked for caching. **Unknowns:** whole theme accessibility, stale/account races, all mutation states and custom project themes; module template i18n tags remain a pending lead.

### R — Compatibility, rollout, retirement

| Effective declaration / state | Members / count | Source |
|---|---|---|
| present manual class, content_check declared | 91 contract IDs | `project_contract.yml`; 252 nested instructions |
| present informational class | 22 IDs | Same declaration |
| present managed class | 3 IDs | Same declaration |
| present package class | 10 IDs | Same declaration |
| region class | absent / 0 | Closed vocabulary permits it; no current step uses it |
| retired SPA cleanup step present | `sa390-spa-retirement` / 1 | Project contract; release note |

Denominator 126 IDs; no duplicate top-level ID. **Already consistent:** class vocabulary agrees across loader/gate; all manual steps declare a check; module manifests/pyprojects share the release stamp. **Items:** none; `manifest-declared-surface` and `spa-retirement-residue` are resolved. The historical `sa235-module-shell-routes-v2` step (minimum 0.89.0) still tells an older project to regenerate routes from `spa_routes` (`project_contract.yml:377`); the later `sa390-spa-retirement` step supersedes it for any project crossing 0.90, and dated contract text may name retired artifacts (Proposed rule 4 of the prior run), so this is consistent by design. The contract's own steps are correctly classed. **Unknowns:** whether every content/hash predicate proves all prose obligations; actual adoption, downgrade/restore results.

| Contract-step layout (L) / state | Count / value | Source |
|---|---|---|
| top-level IDs / nested adoption instructions | 126 / 252 | `project_contract.yml` |
| class vocabulary | 91 manual, 22 informational, 3 managed, 10 package, 0 region | Same |
| content checks / package minimums | 91 / 10 | Same |
| duplicate IDs | 0 | Same |

### S — Asynchronous work and delivery

| Effective role / state | Members / count | Source |
|---|---|---|
| incoming provider event dedupe/ordering path present | billing, notifications / 2 | Billing services/locks; notification webhooks |
| post-commit senders | forms, orgs / 2 | F table paths |
| background operation launch | backups / 1 | DR services |
| best-effort SDK queue | analytics / 1 | Analytics services |
| not-applicable to named delivery subgroup | auth, blog, CRM, listings, social, storage / 6 | Selected local synchronous effect paths |

**Already consistent:** notification logical acceptance is not provider delivery; incoming dedupe does not promise exactly-once outgoing effects. **Items:** none. **Unknowns:** reply-lost sends, replay windows and recovery; no uniform safeguard invented solely from missing evidence.

### T — Lifetime, capacity, recovery

| Effective role / state | Members / count | Source |
|---|---|---|
| cached client replacement/shutdown path | analytics / 1 | Analytics services |
| operation/framework client ownership | billing, notifications, storage / 3 | I table paths |
| background child ownership/recovery | backups / 1 | DR services |
| unknown broader member lifetime | auth, blog, CRM, forms, listings, orgs, social / 7 | No common numerical policy inferred |

**Already consistent:** workload-specific ownership can differ. **Items:** none. **Unknowns:** total SDK deadlines/cleanup, fleet capacity and restored deployment behavior. Analytics failed initialization still caches a disabled client until settings/process changes; without an eventual-retry promise this is a residual question, not confirmed drift.

### V — Data lifecycle and sensitive copies

| Declaration role / state | Members / count | Source |
|---|---|---|
| present module-owned personal-data declarations | auth, backups, billing, blog, CRM, forms, listings, notifications / 8 | Respective AppConfigs |
| central own/contrib/third-party declarations | orgs / 1 | `_personal_data.py` |
| no module model declarations | analytics, storage / 2 | No models |
| declarations absent; no user-linked fields established in census | social / 1 | AppConfig/models; no claim about every possible sensitive copy |

**Already consistent:** KEEP_LINK, reasoned exclusions and anonymization execution depend on data subject/role; non-user contacts and organization content are not automatically account-erasure fields. **Items:** no new lifecycle conformance claim. **Unknowns:** complete store/cache/log/artifact copies, project custom models, retention and restore treatment.


### Delta tables (2026-11-17, basis `68d55acb`)

The tables above are carried from basis `ce5933b7`. Rows that the delta made stale were corrected in place: L's wiring-field row and R's contract counts. The two tables below cover the new complete pairs.

#### B (with T) — `dr-backup-connection-consumers`: guards applied after resolving the privileged connection

Two guards apply to a resolved connection:
- **Privilege:** `_ensure_backup_connection_is_privileged`.
- **Identity:** `_ensure_backup_connection_matches_default_database`. It compares NAME, HOST and PORT with Django's default connection.

| Operation · call site | Privilege guard | Identity guard | Anchor |
|---|---|---|---|
| Capture, fresh (`_capture.py:616`) | present | present, through the preflight (`_metadata.py:267`) | `_capture.py:616-624`; `_metadata.py:256-270,315-321` |
| Capture, resume (`_capture.py:492`) | present | present, through the same preflight | `_capture.py:492-503` |
| Capture, self-resolved (`_metadata.py:340`) | present | present: the preflight connection is resolved at `:315` | `_metadata.py:308-346` |
| Restore (`_restore.py:324`) | present, when not a dry run | **absent** | `_restore.py:322-331` |
| Post-restore migration target (`adapter.py:323`) | absent; it reuses the restore's resolution | **absent** | `adapter.py:310-323` |

Count at the audit basis: 3 of 3 capture paths carry both guards; 0 of 2 restore-side paths carry the identity guard. SA435 resolved this: every resolution now goes through `resolve_guarded_backup_connection`, and the post-restore target reuses the restore's connection.

**Already consistent (keep):** every path resolves the connection through one helper. Every path that executes a destructive tool applies the privilege guard. There is one documented proxy-alias opt-out, `QS_BACKUPS_ALLOW_DB_HOST_ALIAS`.

**Item:** `dr-backup-connection-guard-pairing` (§5.1).

**Unknowns:** whether any deployment points `QS_BACKUPS_DB_URL` and `DATABASE_URL` at different databases. Media sync acquires the lease but does not resolve the connection, so it is outside this population.

#### C — `core-module-name-sites`: core and kit source that names a module

| Site | Form | Listed in rule 37 / harness? | Anchor |
|---|---|---|---|
| Template-URL table | URL names for billing | **listed** (`_TEMPLATE_MODULE_URLS`) | `runtime/urls.py:127` |
| Backup URL env | `QS_BACKUPS_DB_URL` constant + env read | no | `dr_engine/_connection.py:43` |
| Host-alias env | `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` | no | `dr_engine/_connection.py:49` |
| Restore gate env | `os.getenv("QS_BACKUPS_ALLOW_RESTORE")` | no | `dr_engine/recovery.py:363-373` |
| Purge-check predicate | `apps.is_installed("quickscale_modules_orgs")` | no | `runtime/purge_authority.py:222` |
| Purge-check predicate | `getattr(settings, "QS_BACKUPS_ENABLED")` | no | `runtime/purge_authority.py:226` |
| Storage import | `import_module("quickscale_modules_storage.services")` | no; the `_media.py` exception covers only the descriptor's `storage` key | `dr_engine/_metadata.py:199-203` |
| Storage absence check | package-name tuple | no | `dr_engine/_sidecar.py:56-58` |
| Storage absence check | package-name tuple | no | `dr_engine/_media.py:370-372` |
| Kit shell banner | orgs app label | outside rule 37's corpus (core/CLI/scripts only) | `quickscale_ui/templatetags/_shell.py:35` |
| Kit shell banner | orgs template path | outside rule 37's corpus | `quickscale_ui/templatetags/_shell.py:36` |

Count: 1 of 11 sites is listed. 8 are unlisted core sites. 2 are kit sites that no rule covers.
SA439 retired the two purge-check predicate rows and SA438 retired the restore-gate row; the
remaining listed exceptions retire with SA445–SA447.

**Current census (2026-11-18, basis `fbe6bda9`), keyed as rule 37 keys exceptions: (tree, file, module).** The table above is the 2026-11-17 line-level census and is kept for history. This one replaces its counts.

| Site (tree/file → module) | Form | Rule 37 entry | Ticket | Anchor |
|---|---|---|---|---|
| core `contracts/module_options.py` → backups | restore-gate classifier name | listed | SA446 | `module_options.py:257-263` |
| core `dr_engine/_connection.py` → backups | `QS_BACKUPS_DB_URL`, `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` | listed | SA446 | `_connection.py:43,49,51` |
| core `runtime/_env_retirement.py` → backups | rename-map replacement | listed | SA446 | `_env_retirement.py:37-38` |
| core `dr_engine/_cross_database.py` → backups | `QS_BACKUPS_SOURCE_DB_URL` constant + read; host-alias read | listed | SA446 | `_cross_database.py:47,249,255` |
| core `dr_engine/_media.py` → storage | package-name tuple | listed | SA445 | `_media.py:375-376` |
| core `dr_engine/_metadata.py` → storage | `import_module` | listed | SA445 | `_metadata.py:206` |
| core `dr_engine/_sidecar.py` → storage | package-name tuple | listed | SA445 | `_sidecar.py:57-58` |
| core `dr_engine/_purge_barrier.py` → orgs | `quickscale_orgs` app label | listed | SA457 | `_purge_barrier.py:32` |
| core `runtime/urls.py` → billing | template-URL table | listed (constant table) | — | `runtime/urls.py` `_TEMPLATE_MODULE_URLS` |
| kit `templatetags/_shell.py` → orgs | app label + template path | listed | SA447 | `_shell.py:35-36` |

Count: 10 sites, all listed after SA456. Nine have a scheduled retirement (SA445–SA447 and SA457) and one is permanent (`runtime/urls.py`). `social_manifest.py` (orgs, social) is outside this population as before. In the delta, `recovery.py` and `runtime/purge_authority.py` no longer name a module.

**Already consistent (keep):**
- `contracts/module_options.py` and `manifest/social_manifest.py` constants are listed, with reasons.
- The DR boundary decision gives backups' policy snapshot to the engine (`module_conventions.md:169-170`).
- The kit banner tag is inert without orgs and imports nothing from it.

**Item:** `core-module-name-references` (§5.2).

**Unknowns:** CLI sites were not re-censused this pass. The prior accepted `core-cli-module-knowledge` covers them.

## 5. Coherence items

Item 1 is resolved by SA435. Item 2 is the remaining open item: a governance and enforcement ambiguity with no runtime fault.

### Item 1: B — Every privileged-connection consumer applies the same guards: identity is missing on restore

**ID / kind / status:** `dr-backup-connection-guard-pairing` · drift · resolved (new 2026-11-17; resolved by SA435).

**Aspect / population / context:**
- Aspects: B (validation placement), with T as secondary.
- Population: `dr-backup-connection-consumers`, 6 production call sites across 3 operations (capture, restore, post-restore target).
- Context: PostgreSQL projects in which `QS_BACKUPS_DB_URL` or `DATABASE_URL` resolves.
- Coverage: complete.

**Table / evidence:** §4 delta table B. At the audit basis, capture applied both guards on all 3 paths, restore applied only the privilege guard (`_restore.py:322-331`), and the post-restore target re-resolved the connection with neither guard (`adapter.py:310-323`).

**Difference and cost — defect, ambiguity.**
- **Defect:** a destructive tool can be bound to a database that differs from the one the project serves. SA407 made capture refuse exactly that configuration, so the restore path now accepts what capture refuses.
- **Ambiguity:** the two guard helpers are separate calls, so each new consumer decides for itself whether identity matters.

Counterevidence checked:
- No shared wrapper applies both guards.
- The proxy-alias opt-out is read only inside the identity guard.
- A dry run skips both guards deliberately; that is a justified variant.

**Declared rule:** ambiguous.
- At the audit basis, `module_architecture.md:149-151` made the identity check a capture invariant only ("Capture MUST use a privileged connection that names the same database"); SA435 amends it to cover capture and restore and the post-restore reuse.
- The guard's own docstring says the dump **and restore** child processes must name the same database (`_connection.py:152-160`).

No approved exception exempts restore.

**Options:**
- **(a)** A single entry point, `resolve_guarded_backup_connection(operation)`, returns a connection only after both guards pass. The bare resolver becomes private to it.
- **(b)** Keep two helpers, but state the pairing as an invariant in `module_architecture.md` and test it.

Option (a) removes the per-site decision. Option (b) keeps today's shape at the cost of a check. Neither changes a persisted name.

**Recommended rule (proposal):** every non-dry-run DR operation that executes a tool against the resolved privileged connection applies both the privilege guard and the identity guard before the first destructive or recording step. The post-restore target reuses the guarded connection that the restore resolved; it does not re-resolve. The only exception is the documented `QS_BACKUPS_ALLOW_DB_HOST_ALIAS` proxy alias, which relaxes host and port, never the database name.

**Enforcement at the audit basis:** no existing check; SA435 adds the auto-discovering AST check named below.
- Proposed contract-based check: an AST test over `dr_engine/` that discovers every call to the resolver automatically. It requires the call to be the guarded entry point, or to be followed in the same function by both guards, or to sit on a dry-run branch.
- Rejecting control: today's `_restore.py:324`.
- Accepting control: `_capture.py:616`, and a dry-run restore.

The technical audit names the same tooling gap (`tech-audit.md:285`).

**Migration / acceptance:** this is internal to core. No project file, setting, or persisted name changes. Acceptance takes two parts:
- the restore and post-restore paths refuse a mismatched NAME, and refuse a mismatched HOST/PORT without the alias;
- the AST check above passes on the tree and rejects its control.

**Resolution (SA435, 2026-11-17):** `resolve_guarded_backup_connection(default_settings, *, operation, verify_role=True)` is the one entry point; capture and restore use it, restore passes `verify_role=not dry_run` so its dry run still applies the identity guard, and the post-restore migration receives the same connection through `guarded_connection_observer` instead of re-resolving. `test_dr_engine_connection_guards.py` discovers every resolver call in `dr_engine/`, rejects the pre-fix restore form, and accepts capture and dry-run controls; the SA407 second-database integration test now also proves the restore refusal.

Owner: core DR maintainers (role); `unassigned` beyond that.

**Confidence / hand-off:** high. All six call sites and both guards were read and rechecked. Linked to the technical audit's `dr-restore-target-identity-unchecked` (F12); both are resolved by SA435.

### Item 2: C — Core and kit name modules outside rule 37's exception list; the restore-gate authority contradicts itself

**ID / kind / status:** `core-module-name-references` · rule-violation · open (new, 2026-11-17).

**Aspect / population / context:**
- Aspects: C (layering), with B and N as secondary.
- Population: `core-module-name-sites`, 11 sites. 1 is listed; 8 are unlisted core sites; 2 are kit sites.
- Context: every generated project.
- Coverage: complete over the stated scope.

**Table / evidence:** §4 delta table C.

**Difference and cost — ambiguity, tax.**
- Rule 5 says core never names a module's settings, and that backups passes a policy to `dr_engine` (`module_conventions.md:169-170`).
- Rule 35 says backups' credentials reach the engine through that policy (`:722`).
- Rule 37 says core names a module only in the listed exceptions (`:738-775`).

Yet core reads three `QS_BACKUPS_*` environment variables itself, one of them a credential URL, plus one `QS_BACKUPS_*` setting. It imports storage by package name, and it hard-codes orgs' app label in a new SA410 predicate.

The restore gate has two contradicting authorities:
- `decisions.md:377-378` says it "becomes an explicit parameter on the restore request rather than the `QS_BACKUPS_ALLOW_RESTORE` env var".
- `module_architecture.md:140-142` and `recovery.py:363-373` keep the environment gate.

**Partial resolution (SA438, 2026-11-17).** `decisions.md:377-378` is now the sole
authority: the backups module reads `QS_BACKUPS_ALLOW_RESTORE` and passes `allow_restore` on
the restore request, core `recovery.py` no longer reads the environment and refuses a request
that omits the value outside local `DEBUG`, and `module_architecture.md:140-142` states the
same contract. The purge predicate is resolved by SA439 (below).

The planning naming doc already flags the restore-gate read as unassessed (`naming-conventions.md:100-102`).

Who pays:
- A module author following the rules cannot tell whether core may read their module's environment.
- A maintainer changing backups' configuration must find core readers that no list names.
- The SA410 predicate means a thirteenth purge consumer edits core.

Counterevidence checked:
- The `_media.py` exception covers only the descriptor key.
- The accepted `core-cli-module-knowledge` scope is the listed exception table, and its trigger did not fire. These sites are outside that list, so the acceptance does not cover them.
- The DR boundary decision makes the engine core-owned, but its interface clause forbids environment-variable passing.

**Declared rule:** rules 5, 35 and 37 as cited. The DR boundary decision is internally contradicted on the restore gate. Under §0 this contradiction is the reason to offer options rather than treat the rule as settled.

**Options:**
- **(a) Conform:**
  - backups passes `db_url`, `allow_host_alias` and `allow_restore` in its policy and request;
  - storage is reached through a declared capability or the adapter;
  - the purge-check predicate becomes a capability the consumers declare, and the shared registrar already exists.

  This matches `decisions.md:377-378` and rule 35, and costs a moderate core change. The environment names are unchanged, because backups' settings would read them.
- **(b) Record exceptions:** add the eight core sites to rule 37's list with reasons, and amend `decisions.md:377-378` to keep the environment gate.

  This is cheap and honest, but leaves core holding backups and storage vocabulary, much like `core-holds-module-vocabulary`.
- **(c) Hybrid:**
  - conform the purge predicate (new, single site) and the restore gate (the decision already says so);
  - list the storage imports and the connection environment names as reasoned exceptions until storage exposes a capability.

**Recommended rule (proposal):** core and kit source names a module's package, app label, setting, environment variable, or template path only where rule 37 lists the site with a reason. Every other module-specific input reaches core through the module's policy, request, adapter, or a declared capability. A cross-module shell fragment in the kit is either listed or registered by the owning module. Option (c) is the recommended path. Whichever option is chosen, one of `decisions.md:377-378` and `module_architecture.md:140-142` must be amended so the two agree.

**Enforcement:**
- **Existing at the audit basis:** rule 37's detector and rule 5's core-setting detector are observed in source, not run. Neither saw these forms (gap 48):
  - rule 5's detector matches only `settings.QS_*` attribute reads (`_core_ast.py:220-229`);
  - rule 37's detector matches bare module names in branches and module-prefixed constants;
  - rule 37's corpus is core, CLI and scripts, so the kit is excluded (`rules_identity.py:359-381`).
- **Proposed at the audit basis:** an open-world detector over core and kit for the following forms, keyed to rule 37's allowlist:
  - string constants matching `quickscale_modules_<m>`, `quickscale_<m>/`, or `QS_<M>_`;
  - `getattr(settings, "<QS_M_…>")`;
  - `os.getenv("QS_<M>_…")`;
  - `import_module`/`is_installed` arguments.

  Rejecting controls: the pre-SA438 `recovery.py:373` form and `purge_authority.py:226`; accepting controls: `runtime/urls.py:127` and `module_options.py`.

**Delivered (SA440, 2026-11-17).** Rule 37's detector now scans core and the kit for these
forms, and every remaining site is listed with its reason, revisit trigger and conforming fix
(`module_conventions.md` rule 37); gaps 48 and 50 are closed. The purge predicate's two listed
exceptions were retired by SA439, and the storage, backups and kit shell sites retire with
SA445–SA447.

**Partial resolution (SA439, 2026-11-18; retired by SA444b).** `register_purge_authority_check()` was the
capability declaration: orgs always declares, backups declares while its module is enabled, and
the location check reports only after a declaration. Core's `apps.is_installed("quickscale_modules_orgs")`
and `QS_BACKUPS_ENABLED` predicate is deleted, and rule 37's two temporary purge-predicate
exceptions are removed. The item remains open for the listed storage, backup-connection and kit
shell sites (SA445–SA447).

**Re-run recheck (2026-11-18, basis `fbe6bda9`).** The item stays open and widens by one site.
- **Unlisted site.** SA443b put `SOURCE_DB_URL_ENV_VAR = "QS_BACKUPS_SOURCE_DB_URL"` in core (`dr_engine/_cross_database.py:43`). Core reads it through `_connection._read_configuration_value` (`:221`) and reads the host-alias name again (`:227`). This is a third backups connection variable read by core, the same form SA446 is meant to retire. `RULE_37_ALLOWED_STRING_SITES` has no `_cross_database.py` key (`rules_identity.py:317-451`). By source, `_string_form_module_names` matches the non-docstring constant against the `QS_BACKUPS_` prefix (`_identity_module_lists.py:154-174`; `_core_ast.py:168-193`), so the rule 37 check is predicted to fail. The check was not run (gap 51).
- **Cost (tax, ambiguity).** SA446's scope names two variables (`roadmap.md:361`), so a third would be missed when backups starts passing its policy. The variable's documentation is also split: the operations runbook (`railway-operations.md:77`) and the restore command's text name it; the backups README names only `QS_BACKUPS_DB_URL`; and no backups document names `QS_BACKUPS_ALLOW_DB_HOST_ALIAS`.
- **Listed site without a ticket.** The orgs tombstone probe (`_purge_barrier.py:32`) is listed, but its revisit trigger points at this item being scheduled. That has happened (`roadmap.md:389`), yet SA445–SA447 do not cover the probe. The conforming fix it records, an orgs-declared tombstone lookup through the purge-history registrar, belongs naturally with `register_purge_history_table` (`orgs/apps.py:352`).
- **Counterevidence checked.** Neither the docstrings nor `social_manifest.py` are counted. The source-history connection is read-only by role, so the absence of the privilege guard there is a justified variant, not Item 1 drift.

**Delivered (SA456, 2026-11-18).** `_cross_database.py` → backups is listed with its reason, the
SA446 trigger and the conforming policy fix; SA446 already names all three connection variables.
`_purge_barrier.py`'s orgs exception now names SA457, its own ticket. The backups README documents
`QS_BACKUPS_SOURCE_DB_URL` and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS`.
`poetry run python scripts/check_module_conventions.py` passed on the live tree; the rejecting
control is the same source without the entry, and the accepting control is `_connection.py`'s
listed site. The item stays open for the SA445–SA447 and SA457 retirements; gap 51 is closed.

**Migration / acceptance:** depends on the option chosen.
- Option (a) or (c) changes backups' policy dataclass and the restore request signature. The environment variable names and the operator documentation (`railway.md:204-206,254`; the backups README) stay valid, because backups would read them.
- A release note is needed if the restore-gate parameter changes the admin path.

Acceptance: the detector passes with every remaining site listed, and the two documents agree on the restore gate. Owner: `unassigned`; this is a decision edit.

**Confidence / hand-off:** high on the census and the contradiction; medium on cost magnitude, because no failure is observed. Hand-off to the architectural audit: `core-holds-module-vocabulary` widens to `dr_engine` and the SA410 predicate, and the kit-to-orgs name is the arch lead "one registration pattern for shell fragments".

## 6. Proposed rules

Both rules are proposals. Neither is a recorded decision.

1. **Guarded backup connection (new invariant, extends `module_architecture.md:149-151`).** Every non-dry-run DR operation that runs a tool against the resolved privileged connection applies the privilege guard and the identity guard first. A post-restore step reuses the guarded connection. The only relaxation is the documented host-alias opt-out, and it never relaxes the database name.
2. **Module names in core and kit (sharpens rules 5/35/37).** Core and kit source names a module's package, app label, setting, environment variable, or template path only at a site rule 37 lists with its reason. Any other module input arrives through that module's policy, request, adapter, or declared capability. The restore gate's authority is stated once.

Compliance work under settled rules: none outstanding. SA417, SA422, SA423 and SA424 completed the prior run's compliance items.

## 7. Enforcement gaps

No gap is open; the six recorded gaps 44 and 47–51 are closed. Each is counted once per rule.

| Gap ID | State | Evidence and proposed control | Linked item |
|---|---|---|---|
| 44 | closed (source) | `spa_routes` refused at load (`loader_derivation_rules.py:57-66`). The negative control `test_manifest_loader.py:2727-2736` is observed in source and was not run | `manifest-declared-surface` |
| 47 | closed (source) | SA435's `test_dr_engine_connection_guards.py` discovers every resolver call in `dr_engine/`; the pre-fix restore form is the rejecting control, and capture and dry-run restore are accepting controls | `dr-backup-connection-guard-pairing` |
| 48 | closed (source) | SA440's rule 37 scan reads core and the kit for module package names, app labels, stem paths and `QS_<MODULE>_` names in string constants, including `getattr`, `os.getenv`, `import_module` and `is_installed` arguments; `test_identity.py` holds the pre-SA438 restore-gate and purge-predicate rejecting controls and the `runtime/urls.py`/`module_options.py` accepting controls | `core-module-name-references` |
| 49 | closed (source) | SA432 replaces the presence-only `sa413-log-redaction` check with `sa413-log-redaction-v2`: each settings target's module-level `LOGGING` dict is parsed, every handler's literal `filters` list must name `redaction`, and an indirect or extended block fails closed. `test_contract_adoption_checks.py` holds the rejecting `mail_admins` control and the accepting templates control, and `test_templates.py` pins the same coverage on the generated output | none: the three blocks agree today |
| 51 | closed (source and run) | SA456 lists the site in `RULE_37_ALLOWED_STRING_SITES`; `poetry run python scripts/check_module_conventions.py` exits 0 on the live tree. Rejecting control: the same `_cross_database.py` source without the entry fails; accepting control: `_connection.py`'s listed site passes | `core-module-name-references` |
| 50 | closed (source) | SA440 adds `quickscale_ui` to rule 37's corpus; `_shell.py`'s orgs entries are listed with reason, revisit trigger (SA447) and conforming fix, and a kit string naming an unlisted module fails the check | `core-module-name-references` |

Prior gaps 21–43 and 45–46 retain their recorded closures. No broad waiver is inferred. Actual required branch statuses remain unknown.

## 8. Consistent by design

All prior entries hold. The delta adds the following:

- **`register_purge_history_table()` registration** (arch lead). Orgs registers its database purge-history table through one core registrar, and the DR engine excludes and replays it without naming the module. The file-journal consumer registrar this section once listed is retired with the journal.
- **Three generated `LOGGING` blocks** (arch lead). `local` and `production` legitimately differ from `base`:
  - `local` has no file handler and logs at DEBUG;
  - `production` adds `mail_admins` through `RedactingAdminEmailHandler` and `require_debug_false`, and writes process and thread fields.

  The redaction and correlation filters agree in all three. The copies impose a tax (SA413 needed a three-file manual adoption step), but there is no divergence today. SA432's step now proves every handler in all three lists the filter (gap 49 closed). Revisit if a logging policy change lands in fewer than three blocks.
- **`frontend_resources`.** The compatibility exception still holds: it stays "until the naming release removes it" (`plan-apply-system.md:170-175`). It is parsed by `loader_frontend.py` and declared by five manifests, with no consumer. Revisit trigger: the naming release.
- **Historical contract step `sa235-module-shell-routes-v2`** cites `spa_routes` (`project_contract.yml:377`). This is dated adoption text for a 0.89.0 minimum, and `sa390-spa-retirement` supersedes it.
- **DataError attribution** (tech lead). Listings maps `DataError` to a price-field error (`listings/services.py:190-196`). Blog maps `DatabaseError` generically. No other module catches `DataError`. This is one defect in one member, owned by the technical audit (`listing-dataerror-misattributed-to-price`). It is not a sibling convention: the payloads differ, and no shared write-error contract exists to drift from.
- **`_lock.py` docstring** (tech lead). The stale "beside the durable purge-authority journal" sentence is no longer present; the current docstring names the target database, and SA444b retired the journal it referred to.

## 9. Hand-offs

### To the technical audit: linked defects (resolved)

- **`dr-backup-connection-guard-pairing`** ↔ `dr-restore-target-identity-unchecked` (F12). Both are resolved by SA435, which also binds the post-restore target that F12 did not list.

### To the architectural audit: structural roots and standalone leads

- **`core-module-name-references`** widens `core-holds-module-vocabulary`:
  - `dr_engine` reads backups' environment and imports storage by name;
  - the purge predicate (SA439) and the restore-gate contradiction (SA438) are retired.
- **Standalone lead: `kit-shell-fragment-registration`.** The kit tag names orgs' label and template path. A second module needing a shell fragment would copy the pattern. Registration owned by the module would keep the kit module-agnostic. This is not a coherence item while only one member exists.

### Companion leads triaged (seven)

| Lead | Disposition |
|---|---|
| Backup identity check on 1 of 3 consumers | Item 1 |
| DataError attribution | Consistent by design (single-member defect, technical) |
| Lease docstring | Rejected: single text, technical |
| `frontend_resources` / contract-step citation | Consistent by design (recorded exception; dated step) |
| `register_purge_history_table()` registration | Consistent by design (shared registrar); SA444b retired the journal consumer declaration |
| Kit shell tag names orgs | Item 2 (gap 50) plus the architectural lead |
| LOGGING copies | Consistent by design; SA432 checks every handler lists the shared filter (gap 49 closed) |

## 10. Catalogue additions and residual work

No new aspect letter is needed.

**Add-one-more probe (paper):**
- A new DR operation author now finds one guarded entry point and an AST check that refuses a bare resolver call (Item 1, resolved).
- A new module that records purge history registers its table through core's registry; a new shell fragment still edits the kit tag (Item 2).

The rest of the prior probe holds. A new wiring field must join `_WIRING_FIELDS`, and a retired field is refused by name.

**Change/failure probes:**
- **Upgrade/rollback:** SA423 turns a stale `spa_routes` declaration into a load-time refusal that names its replacement. The upgrade path for an SPA-era project is the arch audit's SA395 walk. That walk was not repeated, and this audit records no divergence on it.
- **Permission/config change:** pointing `QS_BACKUPS_DB_URL` at another database is refused by capture and by restore (Item 1, resolved).

The other scenarios are carried from the prior run.

**Pending candidates (excluded from totals):** all eight prior leads carry, unchanged by the delta: module-template-i18n-tags, theme-social-card-class, authoring-checklist-ui-contract, orgs-select-vs-detail-route, public-page-list-discovery, notifications-validation-status, analytics initialization recovery, and runtime dependency set equality. The former `purge-consumer-capability` lead is resolved by SA439.

**Remaining coverage:**
- `packages/U` is partial (artifacts not built).
- 24 pairs are sampled and now at `runs_sampled: 3`, so the §3c.3 obligation is unmet: `modules` B–V, `commands/J`, `docs-content/O`, `project-contract-steps` R/L, `theme` P/Q, and `generator-templates/L`. The next run should be a dedicated full census of these pairs, not another delta pass.
- All test execution and deployment evidence remains unassessed.

A continuation should start with those sampled pairs, then `packages/U`.

## 11. Questions that would change a rule

1. Answered 2026-11-17 for 0.90: option (c), the explicit `allow_restore` request parameter, with the backups module owning the environment read (SA438). The purge predicate was replaced by a consumer declaration (SA439); the open-world detector is delivered (SA440).
2. Answered for 0.90: the identity check binds restore as well as capture; `module_architecture.md` now states it, and the post-restore target reuses the guarded connection (SA435).
3. Should shell fragments in the kit be registered by their owning module, or is orgs' VIEW-AS banner a permanent, listed exception? This affects gap 50. Answered for 0.90 (SA440): a listed temporary exception; orgs' fragment registration is SA447, whose trigger is a second module needing a shell fragment.
4. Prior question 2 (whether `quickscale-ui` is a project-level kit dependency) was answered by SA422: it is per-module, under rule 39. Prior question 3 (`spa_routes`) was answered by SA423: refused now. Prior question 5 (the notifications template surface) was answered on 2026-11-17: it is a project override surface.

## 12. Reconciliation log

**2026-11-17 — current pass (basis `68d55acb`).** All 64 prior IDs are accounted for, and two new IDs were added (66 total).

**2026-11-17 — post-delivery SA435.** `dr-backup-connection-guard-pairing` is resolved: one guarded entry point supplies capture and restore, the post-restore migration reuses the restore's connection, and the AST check closes gap 47. Counts: one open item (`core-module-name-references`), twelve current items resolved and confirmed, three open enforcement gaps.

**2026-11-17 — post-delivery SA438.** The restore-gate contradiction in `core-module-name-references` is resolved: the gate is the explicit `allow_restore` request parameter, backups reads `QS_BACKUPS_ALLOW_RESTORE`, core no longer reads it, and `module_architecture.md` agrees with `decisions.md`. The item stays open for the purge predicate (SA439) and the open-world detector (SA440); counts are unchanged.

**2026-11-17 — post-delivery SA440.** Rule 37's detector now reads core and the kit for module package names, app labels, stem paths, `QS_<MODULE>_` names, and the literal arguments of `getattr`, `os.getenv`, `import_module` and `is_installed`. Every remaining site is listed with its reason, revisit trigger and conforming fix; gaps 48 and 50 are closed. `core-module-name-references` stays open for the purge predicate (SA439) and the listed site retirements (SA445–SA447), whose triggers are recorded in rule 37. Counts: one open item, one open enforcement gap.

**2026-11-17 — post-delivery SA432.** The log-redaction adoption step is reissued as `sa413-log-redaction-v2`, and its check now parses each generated settings file's module-level `LOGGING` blocks and requires every handler's `filters` list to name `redaction`; a value built outside a dict literal or extended after assignment fails closed. The generator test pins the same coverage, and the rejecting `mail_admins` control and accepting template control are recorded. Gap 49 is closed. Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA439.** The purge predicate is now a declared capability: orgs and an enabled backups app call `register_purge_authority_check()` from their `AppConfig.ready()`, the location check reports only after such a declaration, and `runtime/purge_authority.py` no longer reads `apps.is_installed("quickscale_modules_orgs")` or `QS_BACKUPS_ENABLED`. Rule 37's two temporary purge-predicate exceptions are removed and the detector passes. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447). Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA444b.** The file journal, its location check and `register_purge_authority_check()` are retired. An existing journal imports once through `quickscale_orgs_import_journal_history --directory`, and the database purge history is the sole authority for restore and media sync. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447). Counts: one open item, no open enforcement gaps.

**2026-11-18 — post-delivery SA456.** `dr_engine/_cross_database.py` → backups is listed with its reason, the SA446 trigger and the conforming policy fix; `_purge_barrier.py`'s orgs trigger now names SA457; and the backups README names both backups connection names. `poetry run python scripts/check_module_conventions.py` passes on the live tree, with the unlisted constant as the rejecting control and `_connection.py`'s listed site as the accepting control. Gap 51 is closed. `core-module-name-references` stays open for the storage, backup-connection and kit shell sites (SA445–SA447) and the tombstone probe (SA457). Counts: one open item, no open enforcement gaps.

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

**New IDs this run:** `dr-backup-connection-guard-pairing`, `core-module-name-references`. No prior ID was dropped.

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
