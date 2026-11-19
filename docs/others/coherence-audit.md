# Coherence Audit — Cross-Module Conformance

Audited: `f7b918cc6044433d9b2f0a047e52aea3971a802a` (v90) · 2026-11-19 · working tree dirty (only the audit deliverables, excluded from product evidence) · visibility public · prompt: deep-coherence-audit v4 · passes: 3 · stopping reason: this pass reverified the nine resolutions that the SA460–SA467 commits had written into this report, completed the two partial pairs (`modules/D`, `docs-content/O`) and classified the 21-commit delta; a final gap pass added no further supported item. `packages/U` stays partial (no 0.90 artifact built). No test, build, generator, linter or gate was run · run: partial

Source basis: HEAD `f7b918cc`. The product tree is clean; `docs/others/tech-audit.md` and `docs/others/arch-audit.md` are dirty (SHA-256 prefixes `5d1b6c16…` and `ac542edd…`) and excluded. This file was `d9f7d9bc…` at HEAD before this pass. Scratch ledgers are in `/tmp/claude-1000/-home-victor-code-quickscale/63d8d6c2-0187-45a4-93d4-65a8c3a6171b/scratchpad/coh/` (`w1.md`–`w3.md`). This file is the audit's only repository write.

This pass is a continuation (§3c) over `c0fbb0d5..f7b918cc`: 21 non-merge commits (SA460–SA470 plus roadmap rebalances), 107 changed files outside `docs/`. **Between audit runs the implementing commits edited this report** and set nine items to `resolved` with `verification: confirmed`. Those statuses were treated as claims, not evidence: a worker re-censused every affected population at HEAD and found each resolution holds at source (details in the 2026-11-19 reconciliation entry). The guards' rejecting and accepting controls are `observed-in-source`; the "ran 2026-11-19" statements in `verification_basis` are supplied by the implementing commits, not by this audit. **Delegation (§3a):** three general-purpose workers on the same model (resolution recheck; `modules/D` export census; `docs-content/O` plus delta classification) returned candidate cards; the main agent judged every card against §0 and reopened each confirmed anchor itself. No separate cold verifier ran this pass; the main agent's source reopen is the second pass (disclosed limitation). Only read-only `git`, `grep`, `sed`, `find` and `sha256sum` were used.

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
| commands | Public `quickscale_*.py` module management commands | 18 / 18 / 0 | **Correction:** 18, not 17; `quickscale_orgs_import_journal_history` (SA444b) was missing from the prior count |
| cli-commands | Terminal proceed/save/cancel workflows | 6 / 6 / 0 | Source recheck of the shared abort |
| json-collections | First-class routed GET collections | 12 / 12 / 0 | Carried; the orgs paginator was rechecked |
| scripts-gates | `scripts/gate_registry.json` `gates` rows | 26 / 26 / 0 | Implication recomputed: 0 local+hosted rows lack publish |
| models | Module `models.py` classes, with approved abstract bases | 41 / 41 / 0 | No class added or removed in the delta (diff of `^class` lines) |
| project-contract-steps | Top-level `id` entries in `project_contract.yml` | 136 / 136 / 0 | **Correction:** 136 after SA463's package step and four per-module steps; 96 manual / 21 informational / 3 managed / 16 package / 0 region; 177 manual check targets traced to source |
| manifest-wiring-fields | Executable `wiring_projections` fields | 4 / 4 / 0 | apps, middleware, url_includes, pre_home_url_includes; `spa_routes` is now refused by name |
| kit-consuming-modules | Modules whose templates load `qs_ui` | 7 / 7 / 0 | auth, billing, blog, CRM, forms, listings, orgs |
| template-declaring-modules | Manifests that declare `templates` | 9 / 9 / 0 | Unchanged |
| org-page-shells | Module page bases under the active-org shell | 6 / 6 / 0 | Banner now comes from the shell tag |
| dr-backup-connection-consumers | Production consumers of the DR backup connection; SA435 routes every resolution through `resolve_guarded_backup_connection` | 6 consumers / 3 operations / 0 skipped | Capture (`_capture.py`, `_metadata.py`), restore (`_restore.py`); the post-restore target (`adapter.py`) reuses the restore's guarded connection |
| core-module-name-sites | Non-docstring references to a module's identity: package name, app label, settings name, `QS_<MODULE>_` environment name, or template path. Scope is core runtime, `dr_engine` and the kit, outside rule 37's listed `module_options.py`/`social_manifest.py` constants | 11 / 11 / 0 | 1 listed (`runtime/urls.py` template-URL table), 8 core unlisted, 2 kit |
| **post-commit-senders** (new) | Modules whose committed write triggers a `send_notification` call | 2 / 2 / 0 | forms, orgs |
| **module-page-bases** (new) | Module page base templates rendered inside the kit shell's `qs_main` | 8 / 8 / 0 | Of the 9 modules that render pages; backups, notifications and storage render none |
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

### Delta after the prior source basis (`fbe6bda9..c0fbb0d5`)

**Convention-applying:**
- SA456 lists `dr_engine/_cross_database.py` under rule 37 (`rules_identity.py:342-354`) and gives the orgs tombstone probe its own ticket, SA457 (`roadmap.md:408`).
- SA454 moves module renames into the manifests' `retired_settings` maps; core's `_env_retirement.py` reads them generically, without a module name. All 11 shipped `*_env_var` options (analytics 2, backups 2, billing 3, notifications 2, storage 2) now carry the same retired-name exclusion pattern. That is eleven copies of one regex, but `test_env_retirement_contract.py` discovers every shipped manifest and every `*_env_var` option and checks it against the guard's own refused names, so the copies are held by a contract-based check (recorded under *Consistent by design*).
- SA455 widens the E2E gate's trigger paths; `gate_registry.json` still has 26 rows.
- orgs' new `checks.py` IDs (`quickscale_orgs.E001–E006`, `W001–W009`) follow the `quickscale_<module>.Ennn` namespace that the seven peers with checks use.

**Unrelated:** SA450, SA451, SA452 and SA453 are restore behaviour fixes owned by the technical audit; roadmap rebalances. Every classification was read at source.

### Delta after the prior source basis (`c0fbb0d5..f7b918cc`)

**Convention-applying:** SA460 (manual/CLI parity guard), SA461 (landmark and accessible-name template scans), SA462 (one generator admin source), SA463 (runtime-adoption clause), SA464 (rule 3 coercion/default clauses), SA465 (stable ordering contract), SA466 (post-commit sender policy), SA467 (forms PRG). SA470 adds `quickscale_orgs_reconcile_restore`: `BaseCommand`, `CommandError` refusals, README parity (`orgs/README.md:210,298`), migration hash recorded, a `package` step for the core runtime change and a bound `manual` orgs step (`project_contract.yml:1766-1782`).

**Convention-breaking:** SA468 (`5253f791`) edits the `--source-lost` `help=` literal of `quickscale_backups_restore`; that is an AST change under `quickscale_modules/backups/src/`, and no backups `manual` step was added (Item 12).

**Unrelated:** SA469 (tests and docs only), `6f6a50e1` and the roadmap rebalances.

### Aspect × population activation / coverage

| Population | Aspect(s) | Activation / coverage | Evidence bounds |
|---|---|---|---|
| modules | A | active / complete | Twelve identities |
| modules | B, C, E, F, G, K, L, M, O, R, S, V | active / complete | Full 12-member census this run (workers 1–5); bounds per aspect in the index notes |
| modules | H, I, P, T | active / complete | Pass 4 closed the sub-questions: 12 paged collections' ordering; SDK effective defaults (stripe 15.3.1, posthog 7.33.0, botocore 1.43.58; anymail unpinned); 22 form templates and duplicate-submit handling; backups child leases, analytics exit behaviour |
| modules | D | active / complete | 2026-11-19: the six remaining modules' 96 `services.__all__` exports classified (one `<Module>Error` base each, no async export, keyword-only signatures, `is_enabled()` in all); private raise paths read by signature only |
| modules | Q | inert | English-only rule; the template i18n lead stays pending |
| commands | J | active / complete | 18/18: errors, exit codes, `--dry-run`, `--json`, `--confirm`, `--trigger`, README parity |
| cli-commands | J | active / complete | Shared abort rechecked |
| json-collections | H | active / complete | Carried with an orgs recheck |
| scripts-gates | N, U | active / complete | Implication recomputed |
| authoring-guides | O | active / complete | Carried; SA424 checklist confirmed |
| docs-content | O | active / complete | 2026-11-19: the four Railway documents' flags, 37 `QS_*` names, `quickscale dr`/`deploy` options and management commands checked against source with no contradiction; `module_architecture.md` MUST-rules checked. Step-order prose in the interrupted-restore section was checked by name, not by behaviour |
| saas-selection-ui | P | active / complete | Carried |
| organization-creation-transports | D | active / complete | Shared form/service rechecked |
| project-contract-steps | R, L | active / complete | 136 steps; class semantics checked against the header; 177 manual check targets traced; whether checks prove every prose obligation stays a stated limit |
| theme | P | active / complete | Kit tags, shell and all six kit JS files plus `auth.js` |
| theme | Q | active / complete | Translation-tag census over generator, theme, kit and modules |
| packages | N | active / complete | Seventeen distributions |
| packages | U | active / partial | Artifacts not built |
| org-page-shells | E | active / complete | Shell tag; no module-base include remains |
| kit-consuming-modules | C | active / complete | Seven consumers declare the kit |
| template-declaring-modules | O | active / complete | Carried; notifications answer rechecked |
| manifest-wiring-fields | L | active / complete | Four live fields plus the named refusal |
| retirement-surfaces | O | active / complete | Carried (SA424) |
| generator-templates | L | active / complete | Whole template source tree and emission precedence; emitted output not generated |
| post-commit-senders | F | active / complete | Both senders |
| module-page-bases | P | active / complete | Landmarks and labelled controls |
| dr-backup-connection-consumers | B | active / complete | All six production call sites and both guards |
| core-module-name-sites | C | active / complete | Grep census over `quickscale_core/src/{runtime,dr_engine}` and `quickscale_ui/src`; docstring-only mentions excluded |

**§3c.3 note (2026-11-18, basis `c0fbb0d5`).** The obligation is met. All 24 pairs that were at `runs_sampled: 3` received a full census this run and leave the `sampled` state, so every counter resets to 0. After pass 4, twenty-two are `complete` and two are `partial` on named, bounded limits: `modules/D` (six modules' export bodies) and `docs-content/O` (runbook prose). A partial pair is examined further, not re-sampled, on the next continuation.

## 2. Machine-readable index

```yaml
schema: coherence-audit/v3
prompt: deep-coherence-audit/v4
run: partial
audited: "f7b918cc6044433d9b2f0a047e52aea3971a802a"
snapshot_basis: "HEAD f7b918cc product source (clean); dirty tech/arch deliverables excluded; prior deliverable sha256 d9f7d9bc… at HEAD"
visibility: public
populations:
  - {id: modules, size: 12, inspected: 12, unknown: 0, discovery: "module.yml, catalog, root editable dependencies"}
  - {id: packages, size: 17, inspected: 17, unknown: 0, discovery: "five workspace distributions plus twelve modules"}
  - {id: commands, size: 18, inspected: 18, unknown: 0, discovery: "public quickscale_*.py command files; corrected from 17"}
  - {id: cli-commands, size: 6, inspected: 6, unknown: 0, discovery: "registered terminal-cancellation workflows"}
  - {id: json-collections, size: 12, inspected: 12, unknown: 0, discovery: "routed first-class resource GET collections"}
  - {id: scripts-gates, size: 26, inspected: 26, unknown: 0, discovery: "gate_registry.json gates"}
  - {id: models, size: 41, inspected: 41, unknown: 0, discovery: "38 concrete plus 3 approved abstract classes; no class delta"}
  - {id: authoring-guides, size: 2, inspected: 2, unknown: 0, discovery: "linked manifest-admission workflow"}
  - {id: docs-content, size: 42, inspected: 42, unknown: 0, discovery: "carried; not recounted"}
  - {id: theme, size: 1, inspected: 1, unknown: 0, discovery: "showcase_react generated scaffold"}
  - {id: saas-selection-ui, size: 2, inspected: 2, unknown: 0, discovery: "organization list and dashboard/select session route"}
  - {id: organization-creation-transports, size: 2, inspected: 2, unknown: 0, discovery: "orgs HTML and JSON creation routes"}
  - {id: project-contract-steps, size: 136, inspected: 136, unknown: 0, discovery: "project_contract.yml top-level ids; 268 nested instructions"}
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
  - {population: modules, aspect: B, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; registration, is_enabled, own-setting and env reads, snapshot form"}
  - {population: modules, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; required_modules vs imports, direction, published names"}
  - {population: modules, aspect: D, activation: active, coverage: complete, runs_sampled: 0, last_basis: "f7b918cc", note: "all twelve modules' exports classified; billing cancel None-return judged a no-op (question 11)"}
  - {population: modules, aspect: E, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; views, API bases, webhooks; host overrides out of scope"}
  - {population: modules, aspect: F, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; rule 21 effects; file effects unassessed"}
  - {population: modules, aspect: G, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; concrete/abstract models, field types, ordering"}
  - {population: modules, aspect: H, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "12 paged collections' ordering"}
  - {population: modules, aspect: I, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "SDK effective defaults read from installed source; anymail version unpinned"}
  - {population: modules, aspect: K, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; loggers, channels, telemetry names; consumers unknown"}
  - {population: modules, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; required files, rule 28 names, version stamp, cov targets"}
  - {population: modules, aspect: M, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; required-test matrix, isolation and RLS suites; not run"}
  - {population: modules, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; 97 manifest options vs README, URL names, QS_* names, links; free prose sampled"}
  - {population: modules, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "22 form templates; duplicate-submit census"}
  - {population: modules, aspect: R, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; manifest R keys, contract-vintage prose"}
  - {population: modules, aspect: S, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; webhook owners, post-commit senders, subprocess launch"}
  - {population: modules, aspect: T, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "child leases, exit flush; deployment behaviour unknown"}
  - {population: modules, aspect: V, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "full census; personal-data declarations, retention commands; copies in caches/logs/backups untraced"}
  - {population: modules, aspect: Q, activation: inert, reason: "explicit English-only module policy; template i18n tags remain a pending lead", runs_sampled: 0, last_basis: "68d55acb"}
  - {population: commands, aspect: J, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "18 commands; count corrected"}
  - {population: cli-commands, aspect: J, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: json-collections, aspect: H, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: scripts-gates, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: scripts-gates, aspect: U, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: authoring-guides, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: docs-content, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "f7b918cc", note: "Railway runbooks and module_architecture MUST-rules checked against source"}
  - {population: saas-selection-ui, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7", note: "carried; delta did not touch it"}
  - {population: organization-creation-transports, aspect: D, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: project-contract-steps, aspect: R, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "132 steps; class semantics vs header"}
  - {population: project-contract-steps, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "166 manual check pairs traced to source"}
  - {population: theme, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "kit tags, shell and kit JS"}
  - {population: theme, aspect: Q, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "translation-tag census over generator, theme, kit and modules"}
  - {population: packages, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: packages, aspect: U, activation: active, coverage: partial, runs_sampled: 0, last_basis: "68d55acb", note: "artifacts not built; publication execution unknown"}
  - {population: org-page-shells, aspect: E, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: kit-consuming-modules, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: template-declaring-modules, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: manifest-wiring-fields, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: retirement-surfaces, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: generator-templates, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "template source tree and emission precedence; output not generated"}
  - {population: post-commit-senders, aspect: F, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5"}
  - {population: module-page-bases, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5"}
  - {population: json-collections, aspect: H, activation: active, coverage: complete, runs_sampled: 0, last_basis: "c0fbb0d5", note: "ordering sub-question added in pass 4"}
  - {population: dr-backup-connection-consumers, aspect: B, activation: active, coverage: complete, runs_sampled: 0, last_basis: "68d55acb"}
  - {population: core-module-name-sites, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "fbe6bda9"}
items:
  - id: user-manual-plan-section
    kind: drift
    status: resolved
    verification: confirmed
    aspect: O
    cost: ["defect", "ambiguity"]
    population: docs-content
    members_affected: null
    rule_ref: null # the CLI, command discovery, production settings, managed-path table and module catalog are the authorities
    check: {kind: docs-parity, state: observed-in-source, model: contract-based}
    handoff: ["tech"]
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    resolution: "SA460 corrects the manual's plan overwrite, module list, backups commands, production run, managed-file lists and recovery guidance, and the adapter census; quickscale_cli/tests/test_docs_command_parity.py walks the Click tree and the shipped module commands for every fenced example's quickscale and manage.py spans, with the pre-fix --overwrite and backups_create lines as rejecting controls."
  - id: paged-collection-stable-order
    kind: drift
    status: resolved
    verification: confirmed
    aspect: H
    cost: ["defect"]
    population: json-collections
    members_affected: [crm-companies, crm-contacts, crm-stages, crm-deals, crm-contact-notes, crm-deal-notes, forms-forms, forms-submissions]
    rule_ref: "module_conventions.md:244-256 (rule 9)"
    check: {kind: structural, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    verification_basis: "the collection ordering contract test and the CRM/forms PostgreSQL integration suites ran 2026-11-19"
    resolution: "SA465 adds core's StableOrderingFilter: DRF still validates the client's ordering_fields terms, and the filter appends pk unless the final term is already the primary key. CRM's seven viewsets use it, the six tie-prone defaults and both nested note actions end on pk, and forms' form and submission lists order by title, pk and -submitted_at, pk; the tag name and orgs organization_id stay accepted as keys unique in their result scope. quickscale_core/tests/test_collection_ordering_contract.py discovers every pagination_class collection and every paginate_queryset call, rejecting a tie-prone declaration or a raw OrderingFilter; its rejecting control is a two-name contact ordering and its accepting controls are the shipped tree plus documented unique-key fixtures."
  - id: post-redirect-get
    kind: drift
    status: resolved
    verification: confirmed
    aspect: P
    cost: ["defect"]
    population: modules
    members_affected: [forms]
    rule_ref: null # proposed
    check: {kind: behavioural, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    resolution: "SA467 redirects both public forms success paths; the Forms PostgreSQL control fails on the old 200-on-POST path and checks that repeated GETs create no second submission or notification."
  - id: module-page-main-landmark
    kind: drift
    status: resolved
    verification: confirmed
    aspect: P
    cost: ["defect"]
    population: module-page-bases
    members_affected: [analytics]
    rule_ref: null # proposed; the shell-owned main landmark is now enforced by the module template scan
    check: {kind: template-structure, state: observed-in-source, model: open-world}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    resolution: "SA461 renders the analytics dashboard in a <div>, adds a core module-template scan that refuses a <main> start tag under every module's templates, and proves the pre-fix dashboard and crm's base as rejecting and accepting controls."
  - id: kit-select-accessible-name
    kind: drift
    status: resolved
    verification: confirmed
    aspect: P
    cost: ["defect"]
    population: module-page-bases
    members_affected: [orgs]
    rule_ref: null # proposed; the accessible-name requirement is now enforced by the module template scan
    check: {kind: template-structure, state: observed-in-source, model: contract-based}
    handoff: ["tech"]
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    resolution: "SA461 adds an optional aria_label to qs_select, names every orgs member-row role selector from its member, and adds a core module-template scan requiring aria_label or an id bound to a kit or native label; the pre-fix members select is the rejecting control and listings/forms are accepting controls."
  - id: contract-step-class-runtime-only
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: R
    secondary_aspects: [L]
    cost: ["ambiguity"]
    population: project-contract-steps
    members_affected: ["sa373b-scheduled-enabled-setting-v2", "sa373b-scheduled-enabled-setting-analytics-v2", "sa373b-scheduled-enabled-setting-crm-v2", "sa373b-scheduled-enabled-setting-forms-v2", "sa373b-scheduled-enabled-setting-storage-v2"]
    rule_ref: "project_contract.yml header (class definitions and the runtime-adoption clause)"
    check: {kind: vintage-gate, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    verification_basis: "the focused vintage-gate controls and the live gate ran 2026-11-19"
    resolution: "SA463 reissues the helper as the package step sa373b-scheduled-enabled-setting-v2 and adds four per-module manual steps (sa373b-scheduled-enabled-setting-{analytics,crm,forms,storage}-v2) plus the runtime-adoption clause: a new step for changed core or shipped-module runtime code cannot be informational; a core runtime change is package with its package_minimum or manual, while a shipped-module runtime change is manual and binds each changed module through a non-optional modules/<name>/ content target. The clause applies from runtime_adoption_since and rejects the pre-fix informational and core-pin-only module classifications."
  - id: post-commit-send-failure-status
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: F
    secondary_aspects: [S, D]
    cost: ["ambiguity"]
    population: post-commit-senders
    members_affected: [forms]
    rule_ref: "decisions.md:687-693 (post-commit sender failure policy and public forms exception)"
    check: {kind: behavioural, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    verification_basis: "the focused forms and core contract suites ran 2026-11-19; the retained orgs invitation checks stay the policy control"
    resolution: "SA466 records forms as the exception the decision now names: the committed submission stays, notification_status keeps its workflow value, and a raised NotificationsError or a provider failure persisted on the returned message is logged without recipient addresses. The public HTML page signals the successful submission independently of the optional success message and shows a fixed plain confirmation, the notification email names its purpose and recipient role, and the README distinguishes the public status values from the helper-only skipped_spam value. quickscale_core/tests/test_post_commit_sender_contract.py reads each module's declared notification workflow (the rule 4 notification_templates key, which also covers orgs' injected sender) and requires a recorded policy with behavioural tests that assert their outcome; a second workflow in an existing module is a new key and fails until recorded. Forms' tests are the exception control and the retained orgs HTML and JSON invitation checks are the accepting policy controls."
  - id: generator-shadowed-admin-templates
    kind: drift
    status: resolved
    verification: confirmed
    aspect: L
    cost: ["tax"]
    population: generator-templates
    members_affected: ["templates/admin/index.html.j2", "templates/admin/app_index.html.j2"]
    rule_ref: null # proposed rule 6 (this audit); the guard refuses a root copy shadowed by common/
    check: {kind: structural, state: observed-in-source, model: closed-world}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    verification_basis: "the focused generator suite ran the structural guard's rejecting and accepting controls on 2026-11-19"
    resolution: "SA462 deletes the shadowed root templates/admin pair, keeps common/templates/admin as the shared fallback and the winning source when no theme override exists, points REACT_THEME_SHARED_DJANGO_TEMPLATES and test_themes.py at that source, and adds a structural scan that rejects a root template shadowed by a common/ copy; an intentional theme-specific override still takes precedence."
  - id: settings-reader-coercion-defaults
    kind: rule-violation
    status: resolved
    verification: confirmed
    aspect: B
    cost: ["tax", "ambiguity"]
    population: modules
    members_affected: [blog, social]
    rule_ref: "module_conventions.md:103-104 (rule 3)"
    check: {kind: structural, state: observed-in-source, model: open-world}
    handoff: []
    first_seen: "2026-11-18"
    last_verified: "2026-11-19" # reverified at source by this audit 2026-11-19
    verification_basis: "focused module-conventions controls and the live-tree check ran 2026-11-19"
    resolution: "SA464 reads QS_BLOG_RSS_ENABLED directly in blog's RSS gate and reports social's option-derived error-payload fields (the provider allowlists included) as null; rule_3_settings_reads rejects an isinstance() branch over a declared read (direct or a local alias bound only from declared reads) and a None-guarded conditional fallback that repeats a manifest default when its configured branch reads that option. Rejecting controls are the two pre-fix shapes, accepting controls are a raw read and an explicit null fallback."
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
  - id: module-runtime-step-help-text
    kind: rule-violation
    status: open
    verification: confirmed
    aspect: R
    secondary_aspects: [L]
    cost: ["ambiguity"]
    population: project-contract-steps
    members_affected: [backups]
    rule_ref: "project_contract.yml:102-117 (SA463 runtime-adoption clause, runtime_adoption_since 0.90.0)"
    check: {kind: vintage-gate, state: observed-in-source, model: contract-based}
    handoff: []
    first_seen: "2026-11-19"
    last_verified: "2026-11-19"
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
    last_verified: "2026-11-19"
    regressed: false # the item never closed
    note: "2026-11-19: three unlisted path-segment sites — core writes DR state under the backups module's default directory `.quickscale/backups/` (dr_engine/_lock.py:162, _purge_authority_journal.py:62, purge_records.py:69); the detector does not read bare names in path segments (gap 61)"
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
  - {id: 52, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: settings-reader-coercion-defaults, note: "SA464 rule 3 coercion clause and conditional-default clause; check-module-conventions exits 0 on the live tree; rejecting controls are the pre-fix blog reader and social conditional defaults, accepting controls are a raw read and an explicit null fallback"}
  - {id: 53, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: post-commit-send-failure-status, note: "SA466 adds quickscale_core/tests/test_post_commit_sender_contract.py, which reads every shipped module's declared notification workflow (the rule 4 notification_templates key, covering orgs' injected sender) and requires a recorded policy with behavioural tests that assert their outcome; a second workflow in an existing module is a new key and fails until recorded. Forms' tests pin the recorded exception (submission kept, queued status, address-free warning for a raised error and a persisted provider failure) and the retained orgs HTML and JSON invitation checks pin the failed status; rejecting control is a synthetic second key through the same discovery, accepting controls are the shipped registry and the orgs checks"}
  - {id: 54, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: contract-step-class-runtime-only, note: "SA463 watches quickscale_modules/<name>/src/ and refuses informational for core or shipped-module runtime changes; a core runtime step is package or manual, a shipped-module runtime step is manual and must bind every changed module with a modules/<name>/ target; the boundary keeps historical commits exempt. Rejecting controls are the pre-fix informational and core-pin-only shapes; accepting controls are the lockfile-only informational step, the package step and the bound manual step"}
  - {id: 55, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: generator-shadowed-admin-templates, note: "SA462 adds a test_themes.py structural scan that rejects a root template shadowed by a common/ copy; the pre-fix root pair is the rejecting control, an unshadowed root template and a theme-specific override are accepting controls"}
  - {id: 56, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: kit-select-accessible-name, note: "SA461 adds quickscale_core/tests/test_module_page_style_contract.py scans: no <main> in any module template, and every qs_select/qs_input/qs_textarea call has aria_label or an id with a label in the same or an enclosing branch (a sibling branch does not count); rejecting controls are the pre-fix analytics dashboard, the orgs members select, a removed branch label and a label moved to a sibling branch, accepting controls crm's base and the listings/forms controls"}
  - {id: 57, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: user-manual-plan-section, note: "SA460 adds quickscale_cli/tests/test_docs_command_parity.py: Click-tree flags plus Django and shipped manage.py commands in current docs; rejecting controls are the pre-fix --overwrite and backups_create lines, accepting controls --output and the placeholder forms; required-env and list claims stay review-held"}
  - {id: 58, state: closed, evidence: observed-in-source, remedy: implemented, linked_item: paged-collection-stable-order, note: "SA465 adds the collection ordering contract test; it discovers every pagination_class collection and every paginate_queryset call, requires a unique final ordering term or a documented unique key, and requires core's StableOrderingFilter in place of DRF's raw OrderingFilter; rejecting control is a two-name contact ordering, accepting controls are orgs my-orgs and crm tags"}
  - {id: 59, state: open, evidence: observed-in-source, linked_item: post-redirect-get, note: "SA467 guards both Forms redirect paths; the proposed cross-module discovery check is not implemented"}
counts:
  unique_confirmed_open: 1
  cost_defect: 0
  cost_collision: 0
  cost_tax: 1
  cost_ambiguity: 1
  current_resolved_confirmed: 21
  prior_accepted_confirmed: 1
  resolved_unverified: 50 # 49 historical plus manifest-declared-surface
  prior_superseded: 2
  open_enforcement_gaps: 1
  collisions: 0
```

## 3. Summary table

**One unique confirmed item needs work; one cross-module enforcement gap remains open.** Overlapping cost totals: **defect 0, collision 0, tax 1, ambiguity 1**. Nine items were new in the audit run; all came from the full census of the formerly sampled pairs (seven in pass 3, two in pass 4), and none from the 14-commit delta.
- Twenty-one current items are resolved and confirmed.
- One prior item remains accepted.
- Fifty IDs are `resolved` with `verification: unknown`: the 49 historical IDs plus `manifest-declared-surface`, whose control was not run.
- Two IDs are superseded.
- Gap 59 is open; gaps 51–58 are closed.

**2026-11-19 update.** Two unique confirmed items need work: `core-module-name-references` (widened by three path-segment sites) and the new `module-runtime-step-help-text`. Overlapping cost totals: defect 0, collision 0, tax 1, ambiguity 2. Two enforcement gaps were opened (60, 61). The nine SA460–SA467 resolutions were reverified at source by this audit.

Ranking (§6): `core-module-name-references` leads; it covers the most sites and has scheduled retirements. `module-runtime-step-help-text` is a single missed step whose consequence is limited to stale help text in embedded projects.

| Priority / ID | Kind | Aspect / population | Cost | Affected / applicable | Status / confidence |
|---|---|---|---|---|---|
| 1 · `core-module-name-references` | rule-violation | C (B, N) / core-module-name-sites | ambiguity, tax | 10 listed sites plus 3 unlisted `.quickscale/backups/` path segments | open / high (cost: medium) |
| 2 · `module-runtime-step-help-text` | rule-violation | R (L) / project-contract-steps | ambiguity | 1 commit (SA468), 1 module (backups) | open / medium |
| `post-redirect-get` | drift | P / modules handling HTML POSTs | defect | 1 of 6 at audit basis | resolved / high |
| prior `manifest-declared-surface` | rule-violation | L / manifest-wiring-fields | — | 0 of 4 | resolved / verification unknown |
| prior `core-cli-module-knowledge` | drift | C / modules | tax | accepted scope; trigger not fired | accepted / source-confirmed |

Items 1 and 3–11 are resolved by SA435 and SA460–SA467; Item 2 stays open on its scheduled retirements. Item numbers are section labels, and priority is the table order above.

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
| present manual class, content_check declared | 96 contract IDs | `project_contract.yml`; 268 nested instructions |
| present informational class | 21 IDs | Same declaration |
| present managed class | 3 IDs | Same declaration |
| present package class | 16 IDs | Same declaration |
| region class | absent / 0 | Closed vocabulary permits it; no current step uses it |
| retired SPA cleanup step present | `sa390-spa-retirement` / 1 | Project contract; release note |

Denominator 136 IDs; no duplicate top-level ID. The class counts and 177 target total are the current declaration after SA463; the `c0fbb0d5` basis had 132 steps and 166 traced manual pairs, retained in the reconciliation history. **Already consistent:** class vocabulary agrees across loader/gate; all manual steps declare a check; module manifests/pyprojects share the release stamp. **Items:** none; `manifest-declared-surface` and `spa-retirement-residue` are resolved. The historical `sa235-module-shell-routes-v2` step (minimum 0.89.0) still tells an older project to regenerate routes from `spa_routes` (`project_contract.yml:377`); the later `sa390-spa-retirement` step supersedes it for any project crossing 0.90, and dated contract text may name retired artifacts (Proposed rule 4 of the prior run), so this is consistent by design. The contract's own steps are correctly classed. **Unknowns:** whether every content/hash predicate proves all prose obligations; actual adoption, downgrade/restore results.

| Contract-step layout (L) / state | Count / value | Source |
|---|---|---|
| top-level IDs / nested adoption instructions | 136 / 268 | `project_contract.yml` |
| class vocabulary | 96 manual, 21 informational, 3 managed, 16 package, 0 region | Same |
| content checks / package minimums | 96 / 16 | Same |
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

Items 1 and 3–11 are resolved by SA435 and SA460–SA467. Item 2 remains open on its scheduled retirements.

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

### Item 3: O — The user manual (and one architecture table) disagree with the CLI, the commands and the catalog

**ID / kind / status:** `user-manual-plan-section` · drift · resolved (new 2026-11-18; resolved by SA460, 2026-11-19).

**Aspect / population / context:** O; `docs-content`. Every operator using the manual, and maintainers reading `module_architecture.md`. Coverage: every section of `user_manual.md` walked in pass 4; the ID is kept from pass 3, when only the planning section was known.

**Table / evidence:**
- `--overwrite`: documented at `user_manual.md:386-387` ("# Overwrite existing config / quickscale plan myapp --overwrite"). The command declares `--output`, `--package`, `--add`, `--reconfigure`, `--include-experimental`, `--configure-modules` and the shared non-interactive option, and no `--overwrite` (`plan_command.py:66-105`).
- Module list: `user_manual.md:392` names 11 modules and omits orgs. The catalog marks orgs ready (`module_catalog.py:60`), and README, `START_HERE.md` and `implementation_contract.md` list all 12.
- Backup commands: `user_manual.md:430-434` and `:497` run `manage.py backups_create` and `backups_restore`. The shipped commands are `quickscale_backups_create` and `quickscale_backups_restore`, with no alias, so the restore runbook fails as written.
- Production run: the `docker run` example (`user_manual.md:692-698`) sets `SECRET_KEY`, `ALLOWED_HOSTS` and `DATABASE_URL`, but not `QS_RUNTIME_DB_URL`, which the generated production settings require. This is inferred from the settings source and was not run (medium).
- Managed files: four managed-file lists omit `frontend/src/quickscaleIslands.ts` and its shims, which source manages (`project_state_hashes.py:84-90`).
- Recovery advice: manual `git subtree` is called useful for recovery (`:135`, `:151`) and unsupported (`:733`).
- Adapter list: `module_architecture.md:514` lists 9 modules whose adapter is imported; all 12 ship and load `adapter.py` (auth, orgs and storage are missing).

**Difference and cost — defect, ambiguity.** An operator following the restore runbook gets Django's unknown-command error at the moment a restore is needed. The documented `plan` command fails with Click's unknown-option error. The intended path is the interactive overwrite prompt, which `--yes` answers No, so a scripted reader cannot reproduce the documented step. The list misleads a SaaS planner about whether orgs can be selected.

**Declared rule:** none for the user manual; rule 38 binds module command READMEs only.

**Recommended rule (proposal):** documents state CLI flags, management-command names, required environment variables, managed paths and module lists from their authorities: the Click declarations, the shipped command files, the production settings, the managed-path table and the module catalog. Examples name only declared commands and options.

**Enforcement (delivered by SA460, 2026-11-19).** `quickscale_cli/tests/test_docs_command_parity.py`
extracts `quickscale …` and `manage.py …` spans from fenced examples in current docs, resolves CLI
command paths and option spellings through the Click tree in `quickscale_cli.main`, and resolves
`manage.py` names through Django's installed management-command packages plus the shipped module
commands; a bare `<placeholder>` is accepted. Rejecting controls: the pre-fix `--overwrite` and
`backups_create`/`backups_restore` lines. Accepting controls: `--output`, the DR command examples
and the angle-bracket placeholder forms. Planning, audit and release-note docs are outside the
corpus; required-env and list claims stay review-held.

**Delivered (SA460, 2026-11-19).** The manual documents the interactive overwrite prompt instead
of `--overwrite`, lists all twelve modules, names `quickscale_backups_create` and
`quickscale_backups_restore` (runbook and DR plan text), adds `QS_RUNTIME_DB_URL` to the production
`docker run` example, lists the managed `frontend/src/quickscaleIslands.ts` and
`frontend/src/islands/quickscale/` shims in every managed-file list, and points interrupted-update
recovery at `quickscale update`. `module_architecture.md`'s G4 row names all twelve adapters.

**Migration / acceptance:** documentation edits only; no compatibility impact. Acceptance met
2026-11-19: the live docs and manual pass the check, whose rejecting controls fail on the pre-fix
lines and whose accepting control passes `--output`. Owner: `unassigned`.

**Confidence / hand-off:** high. Hand-off to the technical audit as a documentation defect; delivered by SA460.

### Item 4: P — Module page bases render inside the shell's `<main>`, but analytics adds its own

Compact form.
- **ID / kind / status:** `module-page-main-landmark` · drift · resolved (new 2026-11-18; resolved by SA461, 2026-11-19).
- **Population / context:** `module-page-bases`, 8 of the 9 page-rendering modules (backups, notifications and storage render none); every rendered analytics dashboard.
- **Table / anchors:** 7 of 8 use `<div>` content roots inside `{% qs_main %}` (`quickscale_ui/templates/qs_ui/main.html:1`). At the audit basis, analytics' dashboard, a child of `analytics/base.html`, rendered `<main>` inside its block (`analytics/templates/quickscale_analytics/dashboard.html:7-18`); SA461 now renders it as a `<div>`.
- **Consequence — defect (audit basis):** two `<main>` landmarks were on one page. HTML allows one visible `main`, and assistive technology announces a nested main region.
- **Rule / exceptions:** none declared. Proposed: module templates never emit `<main>`, because the shell owns the page landmark.
- **Guard / acceptance:** gap 56. A template scan refuses a `<main>` element or a `qs_main` tag under `quickscale_modules/*/templates`. Rejecting control: the audit-basis analytics dashboard. Accepting control: crm's base.
- **Migration:** change one tag to `<div>`; no compatibility impact.
- **Confidence:** high.

**Enforcement (delivered by SA461, 2026-11-19).** `quickscale_core/tests/test_module_page_style_contract.py`
scans every `.html` template a module ships and refuses a `<main>` element or a `qs_main` tag,
because the shell owns the single page landmark; comments and longer element names such as
`<main-panel>` are not landmarks. The analytics dashboard renders its content root as a `<div>`.
Rejecting control: the pre-fix dashboard markup. Accepting control: crm's base. The scan proves
source markup, not visibility; the rendered page test owns that.

**Migration / acceptance:** one template tag changed to `<div>`; no compatibility impact. Acceptance
met 2026-11-19: the scan passes on the delivered templates, the rendered analytics dashboard exposes
one `<main>`, and the scan's rejecting control is the pre-fix markup.

### Item 5: P — Kit select controls in module templates carry an accessible name, except one

Compact form.
- **ID / kind / status:** `kit-select-accessible-name` · drift · resolved (new 2026-11-18; resolved by SA461, 2026-11-19).
- **Population / context:** `qs_select` call sites in module templates, 3 in total; orgs' members page, per member row.
- **Table / anchors:** forms (`form_page.html:47`) and listings (`listing_list.html:43`) pass an `id` bound to a label. At the audit basis, orgs passed only `name="role"` (`members.html:93`), with no id, label or `aria-label`; SA461 now passes a per-row `aria_label`.
- **Consequence — defect (audit basis):** a screen-reader user heard an unnamed combo box once per member row and could not tell what it changes (WCAG 4.1.2).
- **Rule / exceptions:** none declared. Proposed: every kit form control rendered by a module has an accessible name, from an associated label or `aria-label`.
- **Guard / acceptance:** gap 56. Either the kit tags refuse a call without an `id` or `aria_label`, or a template scan does. Rejecting control: the audit-basis `members.html:93`. Accepting control: `listing_list.html:43`.
- **Migration:** pass a per-row `aria_label`. A kit-level refusal would be a kit contract change, so it needs a release note.
- **Confidence / hand-off:** high. The general kit-tag lead goes to the technical audit (§9).

**Enforcement (delivered by SA461, 2026-11-19).** `qs_select` takes an optional `aria_label`, which
renders as the native attribute, and the module-template scan requires every `qs_select`, `qs_input`
and `qs_textarea` call to carry `aria_label` or a label named for its `id` in the same or an
enclosing `if`/`for` branch; a label in a sibling branch does not count. The orgs member list names
each row's selector from that member ("Role for <member>"). Rejecting controls: `members.html:93`
pre-fix and one unlabelled branch of a shared-id template. Accepting controls: `listing_list.html:43`,
forms' labelled controls and the new `aria_label` call. Known limit: a dynamic `aria_label` that
resolves empty, or a label supplied by an included partial, is outside a source scan; the rendered
member-list test covers the shipped call sites.

**Migration / acceptance:** the kit argument is optional, so no downstream caller is required to
change. Acceptance met 2026-11-19: the scan passes, the rendered member list names each row's
selector, and the kit tag test escapes the value. The general lead that the kit tags themselves do
not require a name remains with the technical audit.

### Item 6: R — A runtime-only contract step is classed `informational`

**ID / kind / status:** `contract-step-class-runtime-only` · rule-violation · resolved (new 2026-11-18; resolved by SA463, 2026-11-19).

**Aspect / population / context:** R, with L secondary; `project-contract-steps` (136); the subgroup is the 16 steps whose change reaches the project only through package code. Coverage: complete.

**Table / evidence:** 15 runtime-only steps are `package`, with a `package_minimum` that the installed pin proves. At the audit basis `sa373b-scheduled-enabled-setting` (`project_contract.yml:1116-1121`) was `informational`. Its own prose says "the shared scheduled-command refusal now resolves each module's manifest-declared enabled setting" and asks for an embedded-module update.

**Difference and cost — ambiguity.**
- The header defines `informational` as "no generated-project runtime behavior changes" and routes a runtime-only change to `package` (`:40-67`).
- `update` records an `informational` step automatically, so a project can be marked adopted without the pin proof that the other 15 require.
- The step was added after the `package` class existed (SA336c2), so this is not dated history.

**Declared rule:** the contract header, enforced in part by `check_project_contract_vintage.py`.

**Recommended rule (settled; compliance only):** a step whose change reaches the project only through package code is `package` and names its `package_minimum`.

**Enforcement (delivered by SA463, 2026-11-19).** The vintage gate watches
`quickscale_modules/<name>/src/` as a runtime surface and refuses `informational` for a new step whose
diff touches core or shipped-module runtime code. A core runtime change may be `package` with its
`package_minimum` or `manual`; a shipped-module runtime change is `manual` and must bind every
changed module with a non-optional content-check target under `modules/<name>/`, with one scoped
step per changed module. The `runtime_adoption_since` boundary keeps historical commits exempt.
Gap 54 is closed. Rejecting controls: the pre-fix `informational` classification and a core-pin-only
module step. Accepting controls: a lockfile-only `informational` step, a `package` core-runtime
step, a bound `manual` module step and a mixed package-plus-scoped-manual commit. A content check
proves the declared text is present; a deliberately edited comment that reproduces the block and
the source read is outside a text check, as with every content check.

**Migration / acceptance:** step IDs are persisted adoption records, so the helper is reissued as
`sa373b-scheduled-enabled-setting-v2` (class `package`) and the four module steps are
`sa373b-scheduled-enabled-setting-{analytics,crm,forms,storage}-v2` (class `manual`, each scoped by
`requires_modules` to its non-optional `modules/<module>/module.yml` block and the module service's
`settings.QS_<MODULE>_ENABLED` read). A core-pin-only upgrade leaves the module steps outstanding and
a module-only upgrade leaves the package step outstanding. Owner: `unassigned`.

**Resolution (SA463, 2026-11-19):** the gate's runtime-adoption clause refuses the old
`informational` and core-pin-only shapes while accepting updated consumers, the package core-runtime
control, the lockfile-only documentation control and a mixed commit's package-plus-manual split.
Existing recorded step IDs are preserved.

**Confidence:** high on the class mismatch; whether any project skipped the module update is unknown.

### Item 7: F — Post-commit senders surface a failed send differently

**ID / kind / status:** `post-commit-send-failure-status` · rule-violation · resolved (new; resolved by SA466).

**Aspect / population / context:** F, with S and D secondary; `post-commit-senders` (2); public form submissions, and the API or HTML caller that reads `notification_status`.

**Table / evidence (audit basis `c0fbb0d5`):**
- orgs conforms. After a failed send it re-reads the message status, records FAILED and warns on the HTML surface (`orgs/services.py:123-160`).
- forms catches `NotificationsError` and only logs (`forms/_email.py:116-124`). It returns `"queued"` before commit (`:126-132`), and the submission result carries that value (`forms/services.py:249`).

**Difference and cost — ambiguity.** For a forms submission whose send then fails, the caller and any client reading the payload see `queued`. Orgs exposes the same failure as FAILED. The same apparent contract carries two meanings.

**Declared rule:** `decisions.md:687-693`: a sender whose write commits "catches only `NotificationsError`, logs the failure without recipient PII, and surfaces it (a delivery status and, on the HTML surface, a warning)". It names orgs as the "first adopter" and records the public forms exception.

**Options:** the rule is settled, so the work is compliance.
- (a) forms records a terminal delivery status after dispatch and exposes it on the submission.
- (b) The decision records forms as an exception, because its recipient is the form owner and not the submitter, with a revisit trigger.

**Recommended rule (audit basis):** (a) unless the team records (b). "First adopter" read as an ordering, not an exemption; the team recorded (b) on 2026-11-19 (see Decision).

**Decision:** the Notifications Contract records option (b): forms is the public forms exception, keeps best-effort sends and the existing `notification_status` values, names the configured recipients, and requires the public confirmation copy to say the submission was saved and the submitter need not resend it or wait for an email confirmation. A provider failure persisted on the tracked message is refreshed and logged; the response value stays `queued`.

**Enforcement:** implemented (gap 53). `quickscale_core/tests/test_post_commit_sender_contract.py` reads every shipped module's declared notification workflow — the rule 4 `notification_templates` key, which also covers orgs' injected sender — and requires a recorded policy with behavioural tests that assert their outcome; a second workflow in an existing module is a new declared key and fails until recorded, and a declaration with no literal key fails closed; a mapping unpacked beside literal keys is outside the literal-key read boundary (neither shipped sender unpacks). Forms' tests pin the recorded exception — the committed submission stays, `notification_status` stays `queued`, and a raised or persisted failure is logged without recipient addresses — and the retained orgs HTML and JSON invitation checks pin the failed status. Rejecting control: a synthetic second key in the forms app through the same discovery. Accepting controls: the shipped registry and the retained orgs checks.

**Migration / acceptance:** no status meaning changes for API consumers under option (b); the README now states whose email `notification_status` describes and that it carries no delivery promise. No data migration. Owner: `unassigned`.

**Resolution (SA466, 2026-11-19):** the public form page signals a successful submission independently of the optional success message and shows a fixed plain confirmation beside it: the submission was saved and the submitter need not send it again or wait for a confirmation email. The notification email names its purpose and recipient role without listing addresses, and the forms README documents the public status values, the absent-recipient and switched-off paths, the helper-only `skipped_spam` value, and the raised or persisted post-commit failure that stays `queued` for operators to find in logs. `quickscale_core/tests/test_post_commit_sender_contract.py` binds both declared notification workflows to the decision, with forms' failure tests as the exception control and the retained orgs HTML and JSON checks as the accepting controls.

**Confidence:** high on the recorded exception. The durability lead (a send inside `on_commit` is lost on a crash) goes to the technical audit.

### Item 8: L — Two generator admin templates are shadowed copies named canonical

Compact form.
- **ID / kind / status:** `generator-shadowed-admin-templates` · drift · resolved (new 2026-11-18; resolved by SA462).
- **Population / context:** `generator-templates`; every generated project's admin index pages.
- **Table / anchors (pre-fix basis `c0fbb0d5`):**
  - `generator/templates/templates/admin/{index,app_index}.html.j2` and `generator/templates/common/templates/admin/` held byte-identical pairs (`cmp`).
  - The lookup checks `themes/<theme>/` and then `common/` and never the root `templates/` (`generator.py:142-154`); the emission mapping gives `common/` priority over root-level templates for the same emitted path (`emission_mapping.py:246-251`), so the root copies were never emitted.
  - Yet `REACT_THEME_SHARED_DJANGO_TEMPLATES` (`generator.py:42-47`) and `test_themes.py:381-395` called the root copies canonical.
- **Consequence — tax:** commits `6fe010b4` and `337c7fd8` each edited all four files. An edit to the "canonical" copy alone would never ship and no test would notice.
- **Rule / exceptions:** none declared. Proposed: each emitted generator path resolves to exactly one winning template source; a `common/` copy is the shared fallback and a theme-specific copy is an intentional override that wins.
- **Guard / acceptance:** gap 55. A structural check over the template tree refuses a root template shadowed by a `common/` copy. Rejecting control: the pre-fix root pair. Accepting controls: any unshadowed template and an intentional theme-specific override.
- **Migration:** delete one copy and point the constant and test at the survivor; no generated-output change.
- **Confidence:** high.

**Resolution (SA462, 2026-11-19):** the root `templates/admin/{index,app_index}.html.j2`
pair is deleted; `common/templates/admin/` is the shared fallback and the winning source
when no theme override exists. `REACT_THEME_SHARED_DJANGO_TEMPLATES` names those common
sources, `test_themes.py` asserts the emission mapping resolves both admin overrides
through the theme-then-common precedence, and its `_shadowed_root_templates` scan rejects
any root template that a `common/` copy shadows. The pre-fix root pair is the rejecting
control; an unshadowed root template and an intentional theme-specific override are
accepting controls, and the same source assertions run against an isolated override
tree. Generated admin output is byte-identical to the pre-change baseline.

### Item 9: B — Two settings readers coerce or repeat manifest defaults

Compact form.
- **ID / kind / status:** `settings-reader-coercion-defaults` · rule-violation · resolved (new 2026-11-18; resolved by SA464).
- **Population / context:** `modules` (12); a configuration error path in social, and the RSS route gate in blog.
- **Table / anchors (audit basis `c0fbb0d5`):**
  - 10 of 12 readers read their declared setting raw.
  - blog's `_blog_rss_enabled()` coerces strings ("0/false/no/off", "1/true/yes/on") and falls back to `bool()` (`blog/urls.py:16-31`).
  - social repeats four manifest defaults in code, `"list"`, 24, 300 and 12 (`social/services.py:313-321,346-354`; `module.yml:27,55,63,71`), and puts them in its error payload when no runtime settings exist.
- **Consequence — tax, ambiguity:**
  - The blog coercion is a permitted-but-unused hazard: startup validation already rejects a non-boolean, so the code never runs, yet it invites copying.
  - social's literal defaults will drift silently from the manifest on the next default change, and the error payload then reports values the project never configured.
- **Rule / exceptions:** rule 3 ❌: "a settings reader that defaults or coerces, or defaults written in code" (`module_conventions.md:103-104`). No exception is listed. Settled; compliance only.
- **Guard / acceptance (proposed at the audit basis):** gap 52. A detector over module source refuses `isinstance(settings.QS_…, str)` coercion branches and literal fallbacks in `x if settings is not None else <literal>` for declared options. Rejecting controls: the two sites. Accepting control: crm's raw read.
- **Migration:** delete the branches and fallbacks; no compatibility impact.
- **Confidence:** high.

**Resolution (SA464, 2026-11-19):** blog's `_blog_rss_enabled()` returns
`settings.QS_BLOG_RSS_ENABLED` directly, so the generic startup check is the only type gate.
Social's error payload reports the option-derived fields (`provider_allowlist`,
`embed_provider_allowlist`, `layout_variant`, `links_per_page`, `cache_ttl_seconds` and
`embeds_per_page`) as `null`; only a valid runtime snapshot supplies those values, and the
module README and `frontend_resources` types record the nullable fields.
`rule_3_settings_reads` adds two clauses: an `isinstance()` call over a declared setting read
(direct, or a local alias bound only from declared reads in the same scope) is a coercion
surface, and a literal `x if configured is not None else <literal>` fallback that repeats a
manifest default is a second home when the configured branch reads that option from a settings
snapshot or its declared Django setting. The controls under `scripts/tests_module_conventions/test_settings.py` reject the
pre-fix shapes and accept a raw read and an explicit `None` fallback;
`poetry run python scripts/check_module_conventions.py` exits 0 on the live tree.

### Item 10: H — Paged collections end their ordering on a unique key in 4 of 12

**ID / kind / status:** `paged-collection-stable-order` · drift · resolved (new, pass 4; resolved by SA465).

**Aspect / population / context:** H; `json-collections` (12 routed GET collections on `PlainListPagination`); every API client that pages. Coverage: complete.

**Table / evidence (audit basis `c0fbb0d5`):**
- Deterministic (4): billing's plans and transactions (`pk`/`-id` tie-break); orgs' my-orgs list (`order_by("organization__name", "organization_id")`, `orgs/services.py:293-301`, with the comment "Names are not unique, so the membership's organization id keeps every page boundary stable"); crm tags by `name`, unique per org (`crm/views.py:306`).
- Tie-prone (8): crm companies by `name` (`crm/views.py:319`; Company `name` is not unique, `models.py:60-68`), contacts by last and first name (`:342`), stages by `order` (`:393`), deals and both note lists by `-created_at` (`:418`); forms' form list by `title` and submissions by `-submitted_at`.
- crm's `ordering_fields` let a client reorder by a non-unique field, which drops even the tags' unique key.

**Difference and cost — defect.** PostgreSQL gives no stable order among rows that tie under `ORDER BY`. Offset paging can therefore repeat a row on one page and skip another, for example two contacts with the same name. A client syncing a list can silently miss records.

**Declared rule (audit basis):** none; the orgs comment stated the intent in source. Rule 9 now declares the requirement (see Resolution).

**Recommended rule (proposal at the audit basis):** every paged collection's effective ordering, including client-selected orderings, ends on a unique key (the primary key).

**Enforcement (proposed at the audit basis):** gap 58. A test discovers every view using `PlainListPagination` and asserts that the final `ordering` or `order_by` term is unique, appending `pk` to client orderings. Rejecting control: crm contacts. Accepting control: orgs my-orgs.

**Migration / acceptance:** append `pk` to eight orderings and the ordering filter. Response order changes only among ties, so there is no compatibility concern. Owner: `unassigned`.

**Confidence:** medium. The ordering and the PostgreSQL semantics are verified; no repeat or skip has been observed.

**Resolution (SA465, 2026-11-19):** core's `StableOrderingFilter` reuses DRF's
`ordering_fields` validation and appends `pk` unless the final term is already the primary key;
CRM's seven viewsets install it in place of DRF's `OrderingFilter`. The six tie-prone CRM
defaults (companies, contacts, stages, deals, contact notes and deal notes) end on `pk`, both
nested note actions order their relation by `-created_at, pk`, and forms' form and submission
lists order by `title, pk` and `-submitted_at, pk`. CRM's tag name and orgs' membership
`organization_id` are accepted as keys unique in their result scope.
`quickscale_core/tests/test_collection_ordering_contract.py` discovers every
`pagination_class` collection and every direct `paginate_queryset` call, rejecting a tie-prone
declaration, an unordered direct call, or a raw `OrderingFilter`. Rejecting controls are a
two-name contact ordering and an unordered nested note query; accepting controls are the
shipped tree, the documented unique-key fixtures, and the CRM/forms tied-page integration tests.

### Item 11: P — Forms was missing a redirect after a successful HTML POST

Compact form.
- **ID / kind / status:** `post-redirect-get` · drift · resolved by SA467 (new, pass 4).
- **Population / context:** module page views that handle an HTML POST, across 6 modules (22 form templates); a public form without a configured redirect URL.
- **Table / anchors at audit basis:** every auth and orgs POST view redirected on success. Forms redirected only when `result.redirect_url` was set; otherwise it rendered 200 on the POST.
- **Consequence at audit basis:** refreshing could resubmit the form after the browser's resend prompt, creating a duplicate submission and a second notification.
- **Proposed rule:** a successful HTML POST redirects (post/redirect/get); a validation failure re-renders with 422, as Forms already did at the audit basis.
- **Guard / acceptance:** gap 59. A behavioural test posts a valid payload to each discovered page form and asserts a 3xx. Rejecting control: a forms form with no redirect URL. Accepting control: the orgs invitation POST.
- **Resolution:** Forms redirects to the configured URL or to its own page with a one-time browser confirmation; no API change. The Forms integration test checks both branches, notification count and persisted count after GET refresh. The cross-module guard remains a proposal.
- **Confidence:** high.

### Item 12: R — A shipped-module runtime change landed without its manual contract step

- **ID / kind / status:** `module-runtime-step-help-text` · rule-violation · open.
- **Aspect / population / context:** R (secondary L); the commits that change `quickscale_modules/<name>/src/` since `runtime_adoption_since` (0.90.0). In this delta, three commits change module source: SA464 (blog, social), SA470 (orgs) and SA468 (backups).
- **Evidence:**
  - SA470 → `sa470-restore-reconciliation-orgs` (`manual`, orgs-bound): conforms.
  - SA468 → no step. `git show 5253f791 -- quickscale_modules/backups/src` changes the `help=` literal of `--source-lost` in `quickscale_backups_restore.py`.
  - `scripts/_vintage_module_runtime.py:82-111` strips only docstrings before comparing ASTs. A help literal is therefore runtime, and no step after `:1741` names `modules/backups/`.
  - SA464's steps were not re-checked by name this pass (unknown).
- **Difference and cost:** an embedded backups copy keeps the old `--source-lost` help, which describes the unrecoverable window differently from `railway-operations.md` and the module README after SA468 (ambiguity for an operator in a recovery incident). The clause and the gate also disagree in practice: either the gate refused this commit and the refusal was bypassed, or the gate admits it. Both outcomes are unknown, because no gate run was supplied.
- **Declared rule:** `project_contract.yml:102-117`. A comment- or docstring-only edit is exempt; nothing else is.
- **Options:**
  - (a) Add a `manual` backups step that adopts the new help text.
  - (b) Widen the exemption to argparse `help=` literals in management commands, with the gate changed to match.
- **Recommended rule:** keep the clause as written and add the step (a). Option (b) would make a user-visible string unadoptable.
- **Enforcement:** existing, `observed-in-source`. Rejecting control: SA468's diff. Accepting control: SA470's bound orgs step. Whether the vintage gate evaluated `5253f791` is unknown.
- **Migration / acceptance:** one `manual` step bound to `modules/backups/` with a non-optional content target. Acceptance is the vintage gate passing on a range that includes `5253f791`.
- **Confidence:** medium. The violation is verified at source; whether the gate saw the commit is not.

## 6. Proposed rules

The rules below are proposals made at the audit basis; Items 3–5 and 8's checks are delivered, Item 10's stable-paging rule is adopted as rule 9 with its check delivered, and the others remain unrecorded decisions.

1. **Guarded backup connection (new invariant, extends `module_architecture.md:149-151`).** Every non-dry-run DR operation that runs a tool against the resolved privileged connection applies the privilege guard and the identity guard first. A post-restore step reuses the guarded connection. The only relaxation is the documented host-alias opt-out, and it never relaxes the database name.
2. **Module names in core and kit (sharpens rules 5/35/37).** Core and kit source names a module's package, app label, setting, environment variable, or template path only at a site rule 37 lists with its reason. Any other module input arrives through that module's policy, request, adapter, or declared capability. The restore gate's authority is stated once.

3. **CLI documentation authority (Item 3).** User-facing documents state CLI flags and module lists from the Click declarations and the module catalog; examples name only declared options. SA460 implements the command and option check.
4. **Shell owns the page landmark (Item 4).** Module templates never emit `<main>`; SA461 implements the template scan.
5. **Accessible names for kit controls (Item 5).** Every kit form control a module renders has an associated label or an `aria-label`; SA461 implements the template scan and the optional `qs_select` argument.
6. **One template source per emitted path (Item 8).** A root template may not duplicate a `common/` fallback's emitted path; an intentional theme-specific override is separate and takes precedence. A constant naming a shared fallback says so, while an assertion about the effective winner applies the theme-then-common precedence.
7. **Stable paging (Item 10; adopted as rule 9).** Every paged collection's effective ordering ends on a unique key; SA465 delivers the check.
8. **Post/redirect/get (Item 11).** A successful HTML POST redirects.

**Compliance work under settled rules:**
- Item 6: SA463 reissues `sa373b` as the package step `sa373b-scheduled-enabled-setting-v2` plus four `sa373b-scheduled-enabled-setting-<module>-v2` manual steps, and the gate refuses `informational` for core or shipped-module runtime changes.
- Item 7: SA466 records forms as the exception and adds the sender contract test with its behavioural controls.
- Item 9: SA464 drops the blog and social rule 3 coercion and fallbacks and adds the gap-52 detector.
- Item 10: SA465 adds core's stable ordering filter and the collection ordering contract test.

## 7. Enforcement gaps

Three gaps are open (59–61); gaps 44, 47–58 are closed. Each is counted once per rule.

| Gap ID | State | Evidence and proposed control | Linked item |
|---|---|---|---|
| 44 | closed (source) | `spa_routes` refused at load (`loader_derivation_rules.py:57-66`). The negative control `test_manifest_loader.py:2727-2736` is observed in source and was not run | `manifest-declared-surface` |
| 47 | closed (source) | SA435's `test_dr_engine_connection_guards.py` discovers every resolver call in `dr_engine/`; the pre-fix restore form is the rejecting control, and capture and dry-run restore are accepting controls | `dr-backup-connection-guard-pairing` |
| 48 | closed (source) | SA440's rule 37 scan reads core and the kit for module package names, app labels, stem paths and `QS_<MODULE>_` names in string constants, including `getattr`, `os.getenv`, `import_module` and `is_installed` arguments; `test_identity.py` holds the pre-SA438 restore-gate and purge-predicate rejecting controls and the `runtime/urls.py`/`module_options.py` accepting controls | `core-module-name-references` |
| 49 | closed (source) | SA432 replaces the presence-only `sa413-log-redaction` check with `sa413-log-redaction-v2`: each settings target's module-level `LOGGING` dict is parsed, every handler's literal `filters` list must name `redaction`, and an indirect or extended block fails closed. `test_contract_adoption_checks.py` holds the rejecting `mail_admins` control and the accepting templates control, and `test_templates.py` pins the same coverage on the generated output | none: the three blocks agree today |
| 51 | closed (source and run) | SA456 lists the site in `RULE_37_ALLOWED_STRING_SITES`; `poetry run python scripts/check_module_conventions.py` exits 0 on the live tree. Rejecting control: the same `_cross_database.py` source without the entry fails; accepting control: `_connection.py`'s listed site passes | `core-module-name-references` |
| 52 | closed (source and run) | SA464 adds rule 3's coercion clause and conditional-default clause; `test_settings.py` holds the rejecting pre-fix shapes and the accepting raw-read and explicit-null controls, and `check_module_conventions.py` exits 0 on the live tree | `settings-reader-coercion-defaults` |
| 53 | closed (source and run) | SA466's `test_post_commit_sender_contract.py` reads every shipped module's declared notification workflow (the rule 4 `notification_templates` key, covering orgs' injected sender) and requires a recorded policy with behavioural tests that assert their outcome; a second workflow in an existing module is a new key and fails until recorded. The forms failure tests pin the recorded exception (submission kept, `queued` status, address-free warning for a raised error and a persisted provider failure) and the retained orgs HTML and JSON invitation checks pin the failed status. Rejecting control: a synthetic second key; accepting controls: the shipped registry and the orgs checks | `post-commit-send-failure-status` |
| 54 | closed (source and run) | SA463 watches `quickscale_modules/<name>/src/` and refuses `informational` for core or shipped-module runtime changes; a core runtime step is `package` or `manual`, a shipped-module runtime step is `manual` and must bind every changed module with a `modules/<name>/` target. The pre-fix `informational` and core-pin-only shapes are the rejecting controls; the lockfile-only `informational` step, the `package` core-runtime step and the bound `manual` module step are the accepting controls; the focused gate suite and the live gate pass | `contract-step-class-runtime-only` |
| 55 | closed (source and run) | SA462's `test_themes.py` `_shadowed_root_templates` scan rejects a root template whose emitted path a `common/` copy claims; the pre-fix root admin pair is the rejecting control, and an unshadowed root template plus a theme-specific override are accepting controls | `generator-shadowed-admin-templates` |
| 56 | closed (source and run) | SA461's `quickscale_core/tests/test_module_page_style_contract.py` scans every module template for a `<main>` start tag and every module `qs_select`/`qs_input`/`qs_textarea` call for `aria_label` or an `id` bound to a kit/native label; the pre-fix analytics dashboard and orgs members select are the rejecting controls, and crm's base plus the listings/forms controls are accepting controls | `module-page-main-landmark`, `kit-select-accessible-name` |
| 57 | closed (source and run) | SA460's `quickscale_cli/tests/test_docs_command_parity.py` resolves every fenced `quickscale` span through the Click tree and every `manage.py` span through Django's installed commands plus the shipped module commands; the pre-fix `--overwrite` and `backups_create` lines are the rejecting controls, and `--output` plus the placeholder forms are accepting controls. Required-env and list claims stay review-held | `user-manual-plan-section` |
| 58 | closed (source and run) | SA465 adds `quickscale_core/tests/test_collection_ordering_contract.py`: it discovers every `pagination_class` collection and every direct `paginate_queryset` call, requires a unique final ordering term or a documented unique key, and requires core's `StableOrderingFilter` instead of DRF's raw `OrderingFilter`. Rejecting controls: a two-name contact ordering and an unordered nested note query; accepting controls: orgs my-orgs, CRM tags and the shipped tree | `paged-collection-stable-order` |
| 59 | open (cross-module only) | SA467 guards both successful Forms POST paths and rejects the pre-fix 200 response; no cross-module discovery check | `post-redirect-get` |
| 60 | open (proposed) | Rule 17's destructive-command check (`scripts/module_conventions/_package_commands.py:333-380`) keys on the name of the operation a command calls. `quickscale_orgs_reconcile_restore` deletes the replay marker through `reconcile_restore(clear=True)`, so the check does not classify it as destructive. Proposed: classify a command by the service's declared effect, or require `--dry-run` on any flag that selects a write mode. Rejecting control: a flag-selected delete. Accepting control: a read-only default whose report equals the preview (see question 12) | none (question 12) |
| 61 | open (proposed) | Rule 37's detector reads package names, labels, stem paths and `QS_<M>_` names, but not bare module names used as path segments. Three core constants place DR state under `.quickscale/backups/`. Proposed: add path-segment literals to the vocabulary scan. Rejecting control: `_DR_STATE_DIRECTORY_NAME = "backups"`. Accepting control: a core-owned directory name | `core-module-name-references` |
| 50 | closed (source) | SA440 adds `quickscale_ui` to rule 37's corpus; `_shell.py`'s orgs entries are listed with reason, revisit trigger (SA447) and conforming fix, and a kit string naming an unlisted module fails the check | `core-module-name-references` |

Prior gaps 21–43 and 45–46 retain their recorded closures. No broad waiver is inferred. Actual required branch statuses remain unknown.

## 8. Consistent by design

All prior entries hold. This run adds the following:

- **Retired-name exclusion copied into 11 `*_env_var` patterns** (SA454). There are eleven copies of one regex across five manifests. `test_env_retirement_contract.py` discovers every shipped manifest and option and checks each pattern against the guard's refused names, so a new option or a changed guard fails the test. Revisit if the manifest schema gains a shared pattern reference.
- **Explicit SDK clients without explicit timeouts** (4 modules, uniform). With no declared rule and no divergence, this is a technical lead, not drift (§9).
- **Webhook reply bodies** (billing `accepted`, notifications `ignored`). No consumer reads the body; rule 26 records the response difference.
- **Missing-org handling in blog's API.** blog falls back to the personal and then the System org (`blog/views.py:74-89`), while crm and listings refuse with 403 (`listings/views.py:90-92`). Rule 23's "never a resolved System" clause binds `services.py` signatures, not view helpers, and the decision assigns published-public content to the System org. The audit therefore does not call it drift; §11 asks whether the range is intended.
- **Logger presence.** crm, social and storage have no module logger, but every `except` site re-raises. Backups now has one (correction to the prior K table).
- **Module service failure contract (crm, orgs, backups).** All 116 exports raise on failure. Validators return an empty value for "valid" (crm's `*_errors` dicts, orgs' `str | None` error helpers, backups' issue lists), which is a lookup result, not rule 23's banned failure signal.
- **Outbound budgets differ per vendor.** The effective timeouts and retries differ in ways each vendor and role can justify; the missing declared policy is a technical lead (§9), not drift.
- **Contract `minimum` values.** About nine 0.90 steps (`sa334a/b`, `sa334-5`, `sa339*`, `sa404`) say 0.89.0 while `sa365` onward say 0.90.0. Code reads only the maximum and display, so no cost is shown; §11 asks.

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

### To the technical audit: new leads (2026-11-18)

- **Linked:** `user-manual-plan-section` (resolved by SA460) and `kit-select-accessible-name` (resolved by SA461; the general kit-tag lead below remains).
- **Standalone:**
  - No direct vendor client sets an explicit timeout or retry policy (analytics, billing, backups, storage); SDK defaults are untraced.
  - backups starts create and prune child processes with no dispatch-time claim, while restore claims atomically; it also discards the process handles.
  - analytics' async PostHog client has no explicit exit flush.
  - forms and orgs call `send_notification` inside their `on_commit` callback, so a crash after commit loses the stored message.
  - social's `invalidate_social_cache` (`services.py:194`) is outside `__all__` with no caller.
  - Kit tags `qs_select`, `qs_input` and `qs_textarea` do not require an accessible name; `qs_main` has no default id and the shell has no skip link.
  - backups' `contract_vintage` prose cites a nonexistent `decisions.md` §Backups-Contract; the rule lives at `module_architecture.md:133`.
  - Pass 4: the billing dashboard's "Manage via Stripe portal" and "Cancel subscription" buttons have no form, href or bound JS (`billing/templates/…/dashboard.html:105-107`).
  - Pass 4: backups asymmetry. Restore is claimed with a 30-minute stale reset. A create writes its snapshot `pending` (`dr_engine/_capture.py:622`) and is refused only in the child, after the admin is told "dispatched", so a killed child leaves a pending row with no reset. Prune takes no lock, and no Popen handle is reaped.
  - Pass 4: effective outbound defaults, with no module override: stripe 80 s and 2 retries, posthog 15 s, anymail/Resend 30 s and no retry, botocore 60 s/60 s and 5 legacy attempts. billing and storage block the request path, and no budget policy is declared.
  - Pass 4: PostHog's atexit `join` does not flush its queue; analytics' best-effort exception covers the loss but does not say so.
  - Pass 4: orgs `acting_membership` returns None both for a platform operator and for a non-member (`orgs/services.py:376-391`); its siblings raise not-found.
  - Pass 4: no form disables itself on submit and the kit has no submit lock; org creation has no dedupe.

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

**Pending candidates (excluded from totals):** the hard-coded "QuickScale" brand in module page titles, badges and email headers versus the theme's `{{ project_name }}`. It needs a declared branding rule or a demonstrated consumer cost before it is an item. All eight prior leads also carry, unchanged by the delta: module-template-i18n-tags, theme-social-card-class, authoring-checklist-ui-contract, orgs-select-vs-detail-route, public-page-list-discovery, notifications-validation-status, analytics initialization recovery, and runtime dependency set equality. The former `purge-consumer-capability` lead is resolved by SA439.

**Remaining coverage:**
- `packages/U` is partial (artifacts not built).
- §3c.3 is met: the 24 formerly sampled pairs were censused in full. After pass 4, two remain `partial` on named limits: `modules/D` (export bodies of blog, billing, forms, listings, notifications and storage) and `docs-content/O` (railway runbook prose and `module_architecture.md` MUST-rules).
- `packages/U` stays partial. The only local artifacts are untracked 0.89.0 cli/core dists, and the latest hosted CI run (2026-11-01, `e6e82153`) predates both deltas.
- All test execution and deployment evidence remains unassessed.

A continuation should close those two partial pairs; `packages/U` needs supplied 0.90 build or CI evidence.

## 11. Questions that would change a rule

11. **Billing cancel in capture mode.** `cancel_current_subscription` returns `None` when `capture_transition=True` finds no subscription (`_subscription_mutations.py:177-180`), but raises `BillingValidationError` for the same case by default (`:301-302`). The only capture-mode caller is billing's own account-deletion hook (`apps.py:383`), where `None` means "nothing to cancel", so this is not an item. Should rule 23 name idempotent no-op returns explicitly? It is the only `None`-typed return among the 96 exports of the six modules.
12. **Read-only default as the `--dry-run` equivalent.** `quickscale_orgs_reconcile_restore` has no `--dry-run`. Its default run is read-only and reports what `--clear` would remove. Rule 17 says a deleting command takes `--dry-run`. Does a read-only default report satisfy the rule? The command also exits 0 when it reports "Deployment blocked", so a script cannot detect that state from the exit code.
5. **Post-commit sender policy (Item 7).** Answered 2026-11-19: `decisions.md:687-693` binds every post-commit sender and records the public forms exception; SA466 implements the wording and the sender contract test closes gap 53.
6. **Missing-org write policy for APIs.** One of four org-scoped write APIs (blog) falls back to the personal or System org; three refuse (crm, listings, billing's `org_selection_required`). Is that spread intended? A caller must learn which behaviour each API has.
7. **Snapshot casts versus "no coercion".** analytics, backups, billing and notifications wrap validated snapshot reads in `bool()`, `str()` or `int()`, while social reads raw, and rule 42's docstrings say "no coercion". Is a no-op cast within the rule?
8. **Contract `minimum` meaning.** The header says `minimum` is the release that introduced a step, yet about nine 0.90 steps say 0.89.0. Should `minimum` mean "introduced in", or "earliest release the step applies to"?
10. **Confirmation for destructive orgs actions.** Removing a member and revoking an invitation are single-click POSTs, while auth asks `confirm()` and backups restore needs a typed confirmation. Is the range intended? A user learns a different safety level per module.
9. **Template translation stance.** `{% translate %}` appears in 4 generator/theme templates and 2 module templates; the shell, the kit and the rest hard-code English. The English-only rule (`module_conventions.md:432-434`) names only `gettext`. Should it cover template tags too?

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
