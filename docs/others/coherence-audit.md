# Coherence Audit — Cross-Module Conformance

Audited: `ce5933b7aeed799ebd6537a134d9c277a1c4f6dc` (v90) · 2026-11-15 · working tree dirty (this deliverable plus the companion `docs/others/arch-audit.md` and `docs/others/tech-audit.md`; audit outputs excluded from product evidence) · visibility public · prompt: deep-coherence-audit v4 · passes: 3 · stopping reason: delta-focused re-run completed its census, prior-ID reconciliation, candidate evidence, and cold verification; deep runtime, generated-artifact, deployment, browser, and all test-execution coverage remains partial, so the run stops truthfully at `run: partial` · run: partial

Source basis: HEAD `ce5933b7`; the product tree is clean and the only changed paths are the three audit deliverables, excluded from product evidence. Their SHA-256 values at inspection were `ec2642bd36d7c5891c730e64a0792dddb280b7a00fe0aa8a1a6c363a43b55451` (arch) and `d89eec145211faee045c404cb615313255191ce5162d71aeb521695e3e4a6545` (tech). The prior coherence deliverable, read for reconciliation, was `docs/others/coherence-audit.md` at commit `60e680ad` (SHA-256 `f6b94776361f1c96c6a46b4732a050b5047d02910151d645e647899eaa87e3cb`); its original source basis was `6d6f1f86` (2026-11-04), and its content already included the 2026-11-06 and 2026-11-11 reconciliations. Scratch evidence is outside the repository at `/tmp/opencode/quickscale-coherence-v4-20261115/`; this file is the audit's only repository write.

This pass was a delta-focused re-run. It enumerated the current populations, re-read every prior ID's current anchors, inspected the SA372–SA406 convention changes, and judged four new items plus one reopened historical item. A fresh read-only verifier independently checked all five claims after main judgment; every claim survived, with two count corrections (orgs has seven `qs_ui` templates; eight other template-declaring modules name project overrides) and two anchor corrections (the debug-banner test range is 802–825; `module_conventions.md:818-820` supports the retirement premise rather than contradicting it). No repository test, build, generator, linter, hook, migration, install, or service was run.

Visibility is **public** (verified hosting metadata for `Experto-AI/quickscale`). No new private security evidence is introduced; the VIEW-AS item was a trust/UI conformance gap, not an exploit. The shareable report keeps ordinary conformance detail.

## 1. Orientation and coverage

QuickScale is a Python 3.14 / Django 6 generator, CLI, runtime library, first-party `quickscale_ui` kit, and workspace of twelve embedded Django modules. The generated frontend is now templates-first: Django templates on the kit, Tailwind 4, Alpine's CSP build, htmx, and declared React islands. Supported source contexts include the maintainer monorepo, installed core/CLI/kit, standalone module distributions, generated Docker development projects, and generated Railway/PostgreSQL 18 applications. Solo/SaaS mode, module enabled flags, local/cloud storage, provider integrations, and restricted/operator database roles affect applicability. Actual deployments, installed versions, credentials, retention obligations, and branch-protection requirements remain unknown.

All twelve modules share the explicit module contract, not merely a directory: `module_conventions.md` rules 1–52 (rule 31 is a retired stub), the four-surface `module-extension.md` contract, `module_architecture.md`, and `decisions.md`. Rule 52 now keeps `extension_surfaces`, the README answer, and the shipped extension files in agreement; rule 51 owns the `ui_contract` and kit-template contract. Versions are lockstep at 0.90.0; migration history is frozen from 0.89.0. No rolling-deploy or downgrade guarantee is invented.

### Population register

| ID | Membership / discovery | Total / inspected / skipped | Bounds |
|---|---|---:|---|
| modules | Real directories with `quickscale_modules/*/module.yml`; reconciled with the module catalog, discovery, and root editable dependencies | 12 / 12 / 0 | Manifest/package/AppConfig census complete; deep semantics sampled |
| packages | Five workspace distributions (`quickscale`, core, CLI, devtools, UI kit) plus the twelve modules; `VERSION`-derived stamp | 17 / 17 / 0 | Metadata complete; artifact execution unassessed |
| commands | Public `quickscale_*.py` management-command modules in the module packages | 17 / 17 / 0 | Backups 9, orgs 4, forms 2, billing 1, storage 1; excludes two forms `_` support files |
| cli-commands | Terminal proceed/save/cancel workflows registered in the CLI | 6 / 6 / 0 | plan, apply, update, remove, push, deploy railway |
| json-collections | First-class routed GET resource collections, not every document containing an array | 12 / 12 / 0 | CRM 7, forms 2, billing 2, orgs 1; composite/detail/schema arrays excluded |
| scripts-gates | Every row of `scripts/gate_registry.json` | 26 / 26 / 0 | All contexts; publication execution unknown |
| models | Classes in module `models.py`, tracing approved abstract tenant bases | 41 / 41 / 0 | 38 concrete plus 3 abstract; deep field/migration behavior partial |
| authoring-guides | Linked instructions defining the add-one-more module workflow | 2 / 2 / 0 | `module_architecture.md` and `module-extension.md` |
| docs-content | Tracked content Markdown under `docs/`, excluding the index, the agent include, release notes reached through the directory link, and audit outputs | 42 / 42 / 0 | Index and semantic spot-checks |
| theme | Generated `showcase_react` theme scaffold | 1 / 1 / 0 | Templates-first shell, islands, no SPA |
| saas-selection-ui | Ordinary-user workspace selection surfaces | 2 / 2 / 0 | Django organization list page and the dashboard/select session route; the former React surfaces are retired |
| organization-creation-transports | HTML and JSON new-organization creation routes | 2 / 2 / 0 | Shared creation form/service; other acquisition paths excluded |
| project-contract-steps | Top-level `id` entries in `project_contract.yml` | 119 / 119 / 0 | 239 nested adoption instructions; 87 manual / 20 informational / 3 managed / 9 package; execution unassessed |
| org-page-shells | Module page bases that render under the active-organization shell | 6 / 6 / 0 | analytics, billing, blog, CRM, listings, orgs |
| kit-consuming-modules | Modules whose own templates load `qs_ui` | 7 / 7 / 0 | analytics excluded (no kit tags); auth, billing, blog, CRM, forms, listings, orgs |
| template-declaring-modules | Manifests declaring `templates` in `extension_surfaces` | 9 / 9 / 0 | analytics, auth, billing, blog, CRM, forms, listings, notifications, orgs |
| manifest-wiring-fields | Accepted `wiring_projections` fields | 5 / 5 / 0 | apps, middleware, url_includes, pre_home_url_includes, spa_routes |
| retirement-surfaces | Current authoritative surfaces inspected for the retired rule-31/theme-seam/client-hook contract | 16 / 16 / 0 | Guide, index, harness comments, core docstrings, five manifests, blog README, orgs view docstring |
| generator-templates | Historical item population for generated template branches | 1 / 1 / 0 | Theme/template set inspected for per-module branches |

Historical item-scoped populations (`tenant-admin-classes`, `tenant-isolation-suites`, `test-settings`, `tenant-models`, `inbound-webhooks`, `readonly-admin-classes`) remain as recorded subgroup labels in the index; they are not new census populations.

Source module discovery admits all twelve names; no placeholder or retired directory was silently included. Bundled manifests are inventory metadata rather than a second runtime wiring authority. Packaging copies and generated outputs were not built or compared byte-for-byte.

### Namespaces, references, and authoring context

| Namespace / scope | Allocator → consumer / effective convention | Coverage |
|---|---|---|
| Django registry, URL namespaces, tables, template/static paths | Each module manifest/AppConfig → Django/host wiring; label `quickscale_<module>` and Python package `quickscale_modules_<module>` | Twelve identities verified; ten modules own an `app_name`; backups/storage have no ordinary public URLconf |
| Settings and environment names, project lifetime | Module options → apply projection → settings schema → startup/runtime readers; every first-party setting is `QS_*`; retired `QUICKSCALE_*` settings are refused at startup | Twelve declarations re-read; exhaustive option override paths sampled |
| Dependencies and capability vocabulary | Manifests `required_modules` (first-party) and `dependencies` (packages) → resolver/installed apps; capabilities stay a closed core vocabulary | All declarations enumerated; inverse consumer coverage sampled |
| Commands and process exit | Command registrations → operator/shell callers; terminal failure/cancellation must be nonzero | Tables J.1/J.2; six terminal workflows and all 17 commands |
| API response/resource vocabulary | Module views/manifests → server-rendered pages and remaining JSON clients | Twelve collections; composite/upload/webhook exceptions inspected |
| Constraints/indexes | Module model/migration declarations → shared PostgreSQL namespace; declared stems and length limits | Concrete/abstract source census; no supported collision established |
| Release gates, global station IDs | Registry → local/hosted/publish/e2e projections | All 26 rows; implication holds; execution unassessed |
| Adopted steps and managed-region keys | Contract declaration → loader/checks → state/status, `path::title` hashes | 119 IDs, four classes; no duplicate step ID; actual adoption unrun |

Settings, route, event, cache, session, command, and constraint names all carry the module stem. The environment-variable rename is complete and guarded; the package/label slices remain unscheduled, so the conformance check accepts both `quickscale_<module>` and `qs_<module>` stems for those names. Naming variety alone was never called a collision. The naming questions are settled: every QuickScale-defined variable uses `QS_`; retired `QUICKSCALE_*` environment reads and `_ENV_VAR` defaults are refused; retired module settings are refused; and no namespace collision was established under actual scope.

Reference members: CRM/blog illustrate tenant page shells and collections; billing/notifications illustrate public-owner and extension-class boundaries; backups/orgs illustrate operator commands; listings/social illustrate public-read pages and abstract bases; notifications is the only extension-class module. The authoring guide sends authors to architecture and conventions. References were compared to decisions rather than used as majority law.

### Delta after the prior source basis

The current tree is **332 commits and 1,195 changed files** from `6d6f1f86` (`+81,228 / −33,854`). Classification of the relevant delta:

- **Convention-applying:** SA372/SA373 renamed first-party settings and environment variables to `QS_*` and added the ENV guard; SA371 made the convention guards stem-agnostic; SA403 declared `extension_surfaces` in every manifest; SA406 rewrote the extension contract to the four-surface model; SA405 shipped the notifications extension class; SA388 made `quickscale_ui` a lockstep distribution; SA389/SA393 added the kit/UI contract and generated performance budgets; SA390 retired the SPA and moved the theme and module pages to Django templates; SA391/SA392 added islands and dark mode; SA401 added performance budgets; SA402 added public caching; SA394 closed the quality-gate pass; SA349/SA364/SA339 changed organization pagination, service boundaries, and purge authority.
- **Convention-breaking / observed residue:** SA390 removed rule 31 and the client seam but left rule-31/seam/client-hook references in the authoring guide, generated docs, core docstrings, manifests, and one shipped view docstring (Item 4); it also left `spa_routes` accepted and resolved with no consumer (Item 3, the reopened `manifest-declared-surface` ID). The templates-first move added module templates and exposed the VIEW-AS banner gap (Item 1, resolved by SA417) and the orgs kit dependency omission (Item 2, resolved by SA422). SA406's README answers exposed the notifications `templates` false-green (Item 5).
- **Unrelated:** roadmap, release-note, changelog, and documentation-only bookkeeping. No unlabeled behaviour change was used as evidence.

No current module manifest declares `spa_routes`. The 119-step project contract replaces the prior 75-step census; the 138 nested-instruction count is now 239. The prior seven resolved/current items still hold at this snapshot. The two prior theme-client items are superseded by SA390. One prior historical item (`manifest-declared-surface`) reopened with a concrete current instance. The remaining 49 historical resolutions stay `verification: unknown`.

**Corrections to the prior report:** repository visibility is now verified **public**, not unknown; the package population is **17**, not 16, because `quickscale_ui` is a published lockstep distribution; `modules/P` is **active**, not inert, because modules now ship server-rendered templates; the theme is templates-first with islands, not the retired React SPA; the contract census is **119 top-level IDs / 239 nested instructions**, not 75/138; and the current population includes seven kit-template consumers, nine template-declaring modules, and six org-scoped page shells. These are current-state corrections, not retroactive claims about the prior source basis.

### Aspect × population activation / coverage

Complete means the **named source census**, never runtime success. `sampled` states a frame; `partial` states a known gap. Unlisted populations are subgroups/consumers of the named rows, not a project-wide Cartesian product.

| Population | Aspect(s) | Activation / coverage | Evidence bounds |
|---|---|---|---|
| modules | A | active / complete | Twelve labels, packages, and manifest identities |
| modules | B, C, D, E, F, G, H, I, K, L, M, O, R, S, T, V | active / sampled each | Delta settings/dependencies/services/models/templates/docs plus prior anchors; not every path |
| modules | P | active / sampled | Ten module template trees; kit tags and base shells; not all accessibility |
| modules | Q | inert | Explicit English-only rule; three template i18n tags remain a pending lead |
| commands | J | active / sampled | All 17 command modules and prior error-path anchors; flags not fully re-censused |
| cli-commands | J | active / complete | Six reviewed terminal workflows and the shared abort |
| json-collections | H | active / complete | Twelve shipped collection views; paginator detector and orgs controls |
| scripts-gates | N, U | active / complete | Twenty-six registry rows, context implication, workflow calls |
| authoring-guides | O | active / complete | Both linked guides; current checklist contradiction found |
| docs-content | O | active / sampled | Index and semantic spot-checks; not every prose page |
| saas-selection-ui | P | active / complete | Organization list and dashboard/select session behavior |
| organization-creation-transports | D | active / complete | Two transports through the shared form/service |
| project-contract-steps | R, L | active / sampled | 119 IDs, class distribution, current SA390 cleanup step; not every nested obligation |
| theme | P, Q | active / sampled | Shell, islands, social pages, locale tags; not all browser behavior |
| packages | N | active / complete | Tooling/version metadata for 17 packages |
| packages | U | active / partial | Version/lockstep/release order; artifacts not built |
| org-page-shells | E | active / complete | Six module bases plus the theme shell; the kit shell renders the banner |
| kit-consuming-modules | C | active / complete | Seven template consumers; all seven declare the kit dependency |
| template-declaring-modules | O | active / complete | Nine declarations and nine Structured answers |
| manifest-wiring-fields | L | active / complete | Five wiring fields; one retired field still accepted |
| retirement-surfaces | O | active / complete | Sixteen surfaces inspected; current references cleaned or marked retired |
| generator-templates | L | active / sampled | Current theme/template set; emitted-output guard unrun |

The prior v2 index recorded no `runs_sampled`; this run records `1` for every sampled pair and `0` for complete, inert, and partial pairs. No pair reached `runs_sampled: 2`, so the §3c.3 promotion rule does not trigger. Full source-cell receipts and the prior-report copy are in `/tmp/opencode/quickscale-coherence-v4-20261115/`. They are local scratch evidence, not dependencies a future run may assume exist.

## 2. Machine-readable index

```yaml
schema: coherence-audit/v3
prompt: deep-coherence-audit/v4
run: partial
audited: "ce5933b7aeed799ebd6537a134d9c277a1c4f6dc"
snapshot_basis: "HEAD ce5933b7 product source; dirty companion audit reports excluded; prior deliverable f6b94776 from 60e680ad; original prior basis 6d6f1f86"
visibility: public
populations:
  - {id: modules, size: 12, inspected: 12, unknown: 0, discovery: "module.yml, catalog, root editable dependencies"}
  - {id: packages, size: 17, inspected: 17, unknown: 0, discovery: "five workspace manifests plus twelve modules"}
  - {id: commands, size: 17, inspected: 17, unknown: 0, discovery: "public quickscale_*.py command files"}
  - {id: cli-commands, size: 6, inspected: 6, unknown: 0, discovery: "registered terminal-cancellation workflows"}
  - {id: json-collections, size: 12, inspected: 12, unknown: 0, discovery: "routed first-class resource GET collections"}
  - {id: scripts-gates, size: 26, inspected: 26, unknown: 0, discovery: "gate_registry.json"}
  - {id: models, size: 41, inspected: 41, unknown: 0, discovery: "38 concrete plus 3 approved abstract classes"}
  - {id: authoring-guides, size: 2, inspected: 2, unknown: 0, discovery: "linked manifest-admission workflow"}
  - {id: docs-content, size: 42, inspected: 42, unknown: 0, discovery: "tracked docs content plus directory-link policy"}
  - {id: theme, size: 1, inspected: 1, unknown: 0, discovery: "showcase_react generated scaffold"}
  - {id: saas-selection-ui, size: 2, inspected: 2, unknown: 0, discovery: "organization list and dashboard/select session route"}
  - {id: organization-creation-transports, size: 2, inspected: 2, unknown: 0, discovery: "orgs HTML and JSON creation routes"}
  - {id: project-contract-steps, size: 119, inspected: 119, unknown: 0, discovery: "project_contract.yml top-level ids; 239 nested instructions"}
  - {id: org-page-shells, size: 6, inspected: 6, unknown: 0, discovery: "module page bases under the active-org shell"}
  - {id: kit-consuming-modules, size: 7, inspected: 7, unknown: 0, discovery: "modules whose templates load qs_ui"}
  - {id: template-declaring-modules, size: 9, inspected: 9, unknown: 0, discovery: "extension_surfaces containing templates"}
  - {id: manifest-wiring-fields, size: 5, inspected: 5, unknown: 0, discovery: "accepted wiring_projection fields"}
  - {id: retirement-surfaces, size: 16, inspected: 16, unknown: 0, discovery: "current authoritative names of the retired SPA/seam/rule-31 contract"}
  - {id: generator-templates, size: 1, inspected: 1, unknown: 0, discovery: "generated theme/template set"}
coverage:
  - {population: modules, aspect: A, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: modules, aspect: B, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "settings/env delta and all 12 declarations"}
  - {population: modules, aspect: C, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "required_modules/dependencies and kit consumers"}
  - {population: modules, aspect: D, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "service boundaries and org creation"}
  - {population: modules, aspect: E, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "public-read markers, tenant admins, VIEW-AS shells"}
  - {population: modules, aspect: F, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: G, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: H, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: I, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: K, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: L, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "manifest surfaces and packaging"}
  - {population: modules, aspect: M, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "test presence only; no run"}
  - {population: modules, aspect: O, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "README answers and guide"}
  - {population: modules, aspect: P, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "module template trees now active after SPA retirement"}
  - {population: modules, aspect: Q, activation: inert, reason: "explicit English-only module policy; template i18n tags remain a pending lead", runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: modules, aspect: R, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: S, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: T, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: modules, aspect: V, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: commands, aspect: J, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7", note: "all 17 modules; flag census sampled"}
  - {population: cli-commands, aspect: J, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: json-collections, aspect: H, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: scripts-gates, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: scripts-gates, aspect: U, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: authoring-guides, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: docs-content, aspect: O, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: saas-selection-ui, aspect: P, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: organization-creation-transports, aspect: D, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: project-contract-steps, aspect: R, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: project-contract-steps, aspect: L, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: theme, aspect: P, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: theme, aspect: Q, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
  - {population: packages, aspect: N, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: packages, aspect: U, activation: active, coverage: partial, runs_sampled: 0, last_basis: "ce5933b7", note: "artifacts not built; publication execution unknown"}
  - {population: org-page-shells, aspect: E, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: kit-consuming-modules, aspect: C, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: template-declaring-modules, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: manifest-wiring-fields, aspect: L, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: retirement-surfaces, aspect: O, activation: active, coverage: complete, runs_sampled: 0, last_basis: "ce5933b7"}
  - {population: generator-templates, aspect: L, activation: active, coverage: sampled, runs_sampled: 1, last_basis: "ce5933b7"}
items:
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
    status: open
    verification: confirmed
    aspect: L
    cost: ["tax", "ambiguity"]
    population: manifest-wiring-fields
    members_affected: null
    rule_ref: "module_architecture.md:376-385; module_conventions.md:818-820"
    check: {kind: structural, state: proposed, model: closed-world}
    handoff: ["arch"]
    first_seen: "2026-10-13"
    last_verified: "2026-11-15"
    regressed: true
    reopening_basis: "prior closure covered a different inert manifest switch; the current parsed-but-unread surface is spa_routes"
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
  - {id: 32, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 34, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 35, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 36, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 37, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 38, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 39, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 40, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 41, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 43, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 45, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 46, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 42, state: closed, evidence: observed-in-source, remedy: implemented}
  - {id: 44, state: open, evidence: observed-in-source, remedy: proposed, linked_item: manifest-declared-surface}
counts:
  unique_confirmed_open: 1
  cost_defect: 0
  cost_collision: 0
  cost_tax: 1
  cost_ambiguity: 1
  prior_accepted_confirmed: 1
  prior_resolved_unverified: 49
  prior_superseded: 2
  open_enforcement_gaps: 1
  collisions: 0
```

`verification: unknown` on a historical resolution preserves its lifecycle without pretending the declared guard passed. Current source observations and acceptance are separate. The v3 index adds `run`, `runs_sampled`, and `last_basis`; the prior v2 index did not record these. The prior 60 IDs are all present; two are superseded, one reopened, and 49 retain last-known `resolved` with `verification: unknown`.

## 3. Summary table

One unique confirmed open item. Overlapping cost totals: **defect 0, collision 0, tax 1, ambiguity 1**. One prior accepted item remains accepted. Forty-nine prior IDs retain last-known `resolved` with `verification: unknown`; two are superseded. One enforcement gap is open.

| Priority / ID | Kind | Aspect / population | Cost | Affected / applicable | Status / confidence |
|---|---|---|---:|---|---|
| 1 · `manifest-declared-surface` | rule-violation | L / manifest-wiring-fields | tax, ambiguity | 1 divergent field of 5; `spa_routes` | open / high |
| prior `core-cli-module-knowledge` | drift | C / modules | tax | accepted scope; no trigger | accepted / source-confirmed |

The remaining item is an authoring/check integrity tax, not a runtime outage.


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
| purge authority / restore preflight | orgs + backups / 2 | Purge authority port, journal, restore preflight |
| unknown: full effect closure | analytics, auth, backups, listings, storage / 5 | Unread paths not called absent |

**Already consistent:** the effect owner schedules inspected callbacks; purge intent is recorded before deletion and restore refuses an unreconciled pre-journal point. **Items:** none. **Unknowns:** not all rollback negatives were read; no tests were run.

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
| present five accepted wiring fields; one inert | 5 fields / 1 divergent | Loader/resolver/assembler; no reader for `spa_routes` |

**Already consistent:** no placeholder module directories; one module-owned adapter source; required files present. **Items:** `manifest-declared-surface` (§5.3). **Unknowns/Exceptions:** emitted package/bundled-output parity was not generated or established; frozen migration helper copies are historical artifacts, not a demand to rewrite applied files.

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
| absent stale rule-31/seam/client-hook references | retirement-surfaces / 16 | §5.4; guard in `scripts/module_conventions/_docs_references.py` |

**Already consistent:** required outlines, indexed naming plan, generic loader admission, and the four-surface model. **Resolved:** `module-manifest-absence-guidance`, `spa-retirement-residue`. **Items:** none. **Unknowns:** full README option/flag prose and every relative-link consumer were not revalidated by a run; historical navigation repair stays source-observed.

### P/Q — Frontend policy and presentation

| Effective surface / state | Members / count | Source |
|---|---|---|
| present templates-first shell, no SPA routes, project-owned nav, kit tags | theme / 1 | Theme `base.html.j2`; generated pages |
| present module page bases extending the shell with kit tags | analytics, auth, billing, blog, CRM, forms, listings, orgs / 8 | Respective base/page templates |
| present ordinary-user organization list, no selector, session-authority dashboard/select | saas-selection-ui / 2 | `org_list.html`; orgs views |
| present: shell renders the VIEW-AS banner once while active | analytics, billing, blog, CRM, listings, orgs, theme / 7 | §5.1 |
| present declared islands only (blog reading progress) | blog / 1 | Manifest; `qs_island`; Vite shim |
| theme translation tags, no locale catalogs | theme / 1 | Social/theme templates; default language |

**Already consistent:** selected client calls use the kit and server-rendered pages; loading/error/empty/success states were read on the org list; islands are declared and per-page. **Items:** none (the prior `view-as-banner-coverage` is resolved). **Exceptions:** solo hides SaaS surfaces; operator VIEW-AS is separately sanctioned; public pages that render a POST form or CSRF token stay private even when marked for caching. **Unknowns:** whole theme accessibility, stale/account races, all mutation states and custom project themes; module template i18n tags remain a pending lead.

### R — Compatibility, rollout, retirement

| Effective declaration / state | Members / count | Source |
|---|---|---|
| present manual class, content_check declared | 87 contract IDs | `project_contract.yml`; 239 nested instructions |
| present informational class | 20 IDs | Same declaration |
| present managed class | 3 IDs | Same declaration |
| present package class | 9 IDs | Same declaration |
| region class | absent / 0 | Closed vocabulary permits it; no current step uses it |
| retired SPA cleanup step present | `sa390-spa-retirement` / 1 | Project contract; release note |

Denominator 119 IDs; no duplicate top-level ID. **Already consistent:** class vocabulary agrees across loader/gate; all manual steps declare a check; module manifests/pyprojects share the release stamp. **Items:** `manifest-declared-surface` (§5.3) is a retirement-surface issue; the prior `spa-retirement-residue` (§5.4) is resolved. The contract's own steps are correctly classed. **Unknowns:** whether every content/hash predicate proves all prose obligations; actual adoption, downgrade/restore results.

| Contract-step layout (L) / state | Count / value | Source |
|---|---|---|
| top-level IDs / nested adoption instructions | 119 / 239 | `project_contract.yml` |
| class vocabulary | 87 manual, 20 informational, 3 managed, 9 package, 0 region | Same |
| content checks / package minimums | 87 / 9 | Same |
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

## 5. Coherence items

### Item 1: E — VIEW-AS must render its warning on every org-scoped page shell

**ID / kind / status:** `view-as-banner-coverage` · rule-violation · resolved 2026-11-17 (SA417). **Population/context:** six module page bases that render under the active-organization shell; four included the banner, two did not. The generated theme shell also had no banner, so its pages and auth account pages inherited none; that shell-level part was an ownership question in the options below and is not counted in the six.

**Table / evidence.**

| Effective banner value / state | Members / count | Source |
|---|---|---|
| resolved: shell renders the orgs banner once while active | six module shells + theme / 7 | `{% qs_shell_banner %}` in `base.html.j2` |
| former: includes `quickscale_orgs/_debug_banner.html` | blog, CRM, listings, orgs / 4 | Removed by SA417 |
| former: no include while the view is org-scoped | analytics, billing / 2 | Resolved by the shell |
| former: theme shell | theme / 1 | Resolved by the shell |

`AnalyticsDashboardView` uses `OrgRoleMixin` with `min_org_role = VIEWER`; `BillingDashboardView` uses it with `OWNER`; a platform operator passes `user_has_org_role` and the debug middleware sets `request.org` first. The partial is session-gated and safe to include on the shell (authenticated responses remain `private, no-store` under the public-cache helper).

**Difference and cost — defect, ambiguity (resolved).** A superuser in VIEW-AS could open the analytics or billing dashboard and read or act on the selected organization's data without the persistent warning the decision requires. The operator therefore could not tell that their actions were being taken as that organization. Four other org-scoped bases showed the warning, so the omission was both a rule violation and a cross-member drift; the theme shell omission extended the same gap to dashboard/profile/settings pages. SA417 makes the shell render the warning once for every page.

**Declared rule:** `decisions.md:807-811` — “Every activation is audit-logged, and a debug banner renders while active”; `organizations.md:667` — “A persistent debug banner renders at the top of every page.” No exception for owner-only pages is recorded.

**Options:** (a) add the include to the two missing module bases and, separately, decide the theme shell; (b) make the theme shell render the banner once through a core/kit tag or guarded partial, then remove the four module-local includes and let all pages inherit it; (c) keep per-module includes and add them to every shell page. Option (b) is the only one that makes the invariant automatic for new pages; it requires deciding how the theme shell reaches the orgs debug flag when orgs is not installed. Options (a)/(c) are local and lower-risk but repeat the decision for every future page.

**Recommended rule:** every page rendered under the generated shell includes the VIEW-AS banner exactly once while the debug session is active; the shell owns the include (or a core/kit debug-banner tag) and module bases do not duplicate it. Public non-tenant pages may omit it only if a recorded decision says so; the current decision says every page. This is a compliance rule for an existing decision, plus a shell-ownership proposal.

**Enforcement:** `quickscale_modules/orgs/tests/test_debug.py` now walks the URL resolver for every view class that inherits `OrgRoleMixin`, requests each sample URL under a VIEW-AS session, and requires exactly one banner on every rendered page; analytics and billing are mounted in that harness, and an anonymous public page is the rejecting control. `quickscale_core/tests/test_react_theme_integration.py` and `test_module_page_style_contract.py` require `{% qs_shell_banner %}` in the emitted theme base, and `quickscale_ui/tests/test_shell.py` proves the tag is inert without orgs. State observed-in-source; the focused orgs, kit and core suites ran 2026-11-17.

**Migration / acceptance:** the shell tag, the removed module includes and the contract step `sa417-view-as-banner` adopt the change; existing projects keep their user-owned theme until adoption, and the release note carries the step. Acceptance: the debug-session render shows the banner on every discovered org-scoped page and exactly once on shell pages; no public anonymous response carries it. **Confidence:** high; the focused suites re-read and exercised all four former include sites, both absent bases, the theme base pin and the operator predicate. **Hand-off:** none; resolved.

**Resolution (SA417, 2026-11-17):** `{% qs_shell_banner %}` in the kit's `_shell.py` renders the orgs partial once at the top of the generated theme body. It checks the app registry before touching orgs, so a project without orgs renders nothing and imports nothing; a request-less or pre-registry render is inert. The blog, CRM, listings and orgs bases drop their includes, analytics and billing inherit the banner, and the orgs suite replaced its hard-coded CRM/blog/listings list with resolver discovery plus the anonymous control. One manual contract step adopts the tag in existing themes.

### Item 2: C — A template-only `qs_ui` consumer must declare the kit dependency

**ID / kind / status:** `orgs-ui-kit-dependency` · rule-violation · resolved 2026-11-17 (SA422). **Population/context:** seven modules whose own templates load `qs_ui`; six declare `quickscale-ui` in both the manifest and pyproject, orgs declared neither. The generated project always installs the kit and the orgs test settings added it manually, which hid the omission in those contexts.

**Table / evidence.**

| Effective dependency value / state | Members / count | Source |
|---|---|---|
| present in `module.yml` and `pyproject.toml` | auth, billing, blog, CRM, forms, listings / 6 | Respective declarations |
| present in `module.yml` and `pyproject.toml`; seven templates load `qs_ui` | orgs / 1 | Respective declarations; `templates/quickscale_orgs/*.html` |

**Difference and cost — defect, tax.** A standalone install of the orgs distribution did not pull the kit, so rendering any orgs page failed at `{% load qs_ui %}` unless the host happened to install `quickscale-ui`. Fresh generated projects masked this because their pyproject unconditionally pins the kit, and the orgs test settings added it; the published module contract was incomplete. The rule was explicit and the six peer modules were the comparison.

**Declared rule:** `module_conventions.md:777-786` — “every module declares `quickscale-core`, and a `qs_ui` consumer `quickscale-ui`”; rule 18's pyproject template carries the module's runtime packages. `generated_project_structure.md:183` also says a module loading `qs_ui` declares the kit dependency. No exception is recorded.

**Options:** add `quickscale-ui` to orgs' manifest and pyproject (the settled rule); or record a project-level-kit exception for foundations, which would need an explicit decision and a different package contract. The audit recommends the former; it is one line in each file and changes no generated-project behavior.

**Recommended rule:** a module whose templates load a `quickscale_ui` tag library declares `quickscale-ui` in `dependencies` and carries the matching Poetry spec; the dependency is required even when the generated project also installs the kit. This is compliance with existing rule 39.

**Enforcement:** rule 39 now validates declared names against pyproject specs and imports, and scans each module's template tree for `{% load qs_ui %}` and requires the dependency (`_dependencies_manifests.py`); accepting controls: the six declarations, a multi-library load, and a synthetic module with no kit tags; rejecting control: the old orgs shape. State observed-in-source; the focused suite and live-tree check ran 2026-11-17.

**Migration / acceptance:** `quickscale-ui` is declared in `module.yml` and `pyproject.toml`; no runtime API or persisted-name migration. The split-package publish path already stages the kit before modules. Acceptance: a clean standalone install of the orgs distribution can render its templates with the kit resolvable; the dependency check accepts the fixed module and rejects the old shape. **Confidence:** high; source, seven templates, six peer declarations, generator pin and test settings were re-read and cold-verified. **Hand-off:** technical audit for the standalone packaging defect.

**Landed (SA422, 2026-11-17):** orgs declares `quickscale-ui` in its manifest and Poetry dependency table, the lock entry carries it, and rule 39 rejects a module whose template loads `qs_ui` without the declaration.

### Item 3: L — A parsed manifest field must not be inert: `spa_routes`

**ID / kind / status:** `manifest-declared-surface` · rule-violation · open (reopened historical ID, `regressed: true`) 2026-11-15. The prior ID's last-known closure referred to a different inert manifest switch; the current concrete instance is `spa_routes`.

**Table / evidence.**

| Effective wiring-field value / state | Members / count | Source |
|---|---|---|
| present and consumed | apps, middleware, url_includes, pre_home_url_includes / 4 | Loader, resolver, wiring renderer |
| accepted and resolved but unread | spa_routes / 1 | `loader_derivation_rules.py:57-59`; `resolver_wiring.py:22,172`; `resolver.py:326`; `assembler.py:172`; `module_wiring.py:85-91` |

No current module manifest declares `spa_routes`; the loader still accepts it as a valid `wiring_projection` field, resolves it into `ModuleWiringSpec.spa_routes`, and no runtime/CLI code reads the result. `url_prefixes.py:120-128` explicitly excludes it from URL includes; `test_url_prefixes.py:114-125` accepts and ignores it; `test_module_wiring.py:886` asserts an empty tuple. The `module_conventions.md:818-820` statement that the field is “no longer emitted” supports retirement; the operative contradiction is `module_architecture.md:376-385` (“No parsed-but-unread declarative surface … or MUST be removed from the schema”).

**Difference and cost — tax, ambiguity.** A module author or project can declare `spa_routes` and reasonably expect shell routes to be mounted; `apply` accepts the declaration and silently does nothing. That is a false-green in the manifest contract and a trap for old manifests copied forward. It is also the one field that violates the architecture's own no-inert-surface rule.

**Declared rule:** the architecture rule above plus rule 41's retirement statement. No compatibility exception is recorded for `spa_routes` (unlike `frontend_resources`, which `plan-apply-system.md:170-175` explicitly retains until the naming release).

**Options:** (a) remove `spa_routes` from the loader schema, resolver, assembler and `ModuleWiringSpec`, and reject it with a naming message; (b) keep it for a stated compatibility window with an explicit “retired, no effect” notice, as `frontend_resources` does; (c) convert it into a live server-rendered route mapping, which would undo SA390 and is not recommended. Option (a) is the clean rule; option (b) is acceptable only if a release boundary is named.

**Recommended rule:** the manifest loader accepts only wiring fields with a live consumer; a retired field is either removed from the schema and refused by name with its replacement, or retained under an explicit compatibility decision that names the removal release and marks it non-executable. `spa_routes` currently has neither, so it must be refused or explicitly deprecated. This is a new check rule for an existing architecture principle.

**Enforcement:** no current check rejects it; the tests assert it is ignored, which is the false-green. Proposed: a closed-world schema check over `wiring_projections` fields, and a negative control that declares `spa_routes` and expects a load-time error; accepting control: the four live fields and a `frontend_resources` compatibility case if that exception is intended. State proposed; no run.

**Migration / acceptance:** remove the field from the core schema/loader/resolver/assembler and from `ModuleWiringSpec`; internal only, no project file or persisted name changes. If option (b), publish the removal release and keep the field non-executable. Acceptance: a manifest declaring `spa_routes` is refused (or marked retired) and a shipped manifest with only live fields loads. **Confidence:** high; every producer/consumer path and the two tests were re-read and cold-verified. **Hand-off:** architectural audit for the retirement decision.

### Item 4: O — SPA retirement residue still speaks as if rule 31 and the client seam exist

**ID / kind / status:** `spa-retirement-residue` · drift · resolved 2026-11-17 (SA424). **Population/context:** sixteen current authoritative surfaces that named the retired rule-31/theme-seam/`quickscaleSeam.hooks.ts` contract. Historical project-contract adoption text that intentionally names retired artifacts for older projects is excluded. All sixteen surfaces are now cleaned or explicitly marked retired.

The states below are the finding's evidence at 2026-11-15; the Landed note records the current tree.

| Residue surface | Original claim / state | Source |
|---|---|---|
| authoring checklist | add rows to `_SEAM_MODULE_PATHS`, `_SEAM_MODULE_API_PATHS`, `_SEAM_DOCUMENT_PATHS`; cites “rules 31, 41” | `module-extension.md:764-771` |
| docs index | “numbered module conventions (rules 1–52)” while rule 31 is undefined | `docs/index.md:16` |
| conformance harness comments | seven references to rule 31 | `_identity_module_lists.py:237`, `_package_files.py:299`, `_settings_core_templates.py:13,30`, `rules_identity.py:166`, `test_settings.py:979`, `test_package.py:762` |
| runtime URL comment | cites `runtime/seam._SEAM_MODULE_PATHS`, which does not exist | `runtime/urls.py:64,127` |
| runtime package comment | cites rule 31 | `runtime/__init__.py:13-15` |
| wiring spec docstring | `spa_routes` described as React shell routes | `module_wiring.py:85-91` |
| URL-prefix docstring | `spa_routes` described as React shell route regexes | `url_prefixes.py:125-126` |
| manifest schema docstrings | `frontend_resources` described as rendered by the managed hooks file | `manifest/schema.py:307,439` |
| loader frontend docstring | same retired hook claim | `loader_frontend.py:292` |
| five manifests | `frontend_resources` “consumed by the managed theme hook” | billing:129, CRM:102, forms:92, orgs:69-70, social:131 |
| blog README | QuickScale “owns” the managed `frontend/src/quickscaleSeam.hooks.ts` | `quickscale_modules/blog/README.md:233-234` |
| orgs view docstring | theme “serves `/orgs/<slug>/` from its React shell” | `_view_org_management.py:400-408` |

**Difference and cost — tax, ambiguity.** A new module author following the authoritative checklist is told to edit three tables that do not exist and a rule that cannot be found; the same guide later says the client seam is gone. A project author reading the blog README looks for a managed hook that `apply` no longer emits. A conformance contributor cannot resolve the harness's rule-31 vocabulary. These are current, not historical: the guide is marked authoritative and the manifests/docstrings are shipped files. The docs that *do* state retirement (`module-architecture.md:216-218`, `plan-apply-system.md:170-175`, `generated_project_structure.md:185`, `module-extension.md:825`, `runtime/seam.py`) show the intended direction; the residue contradicts them.

**Declared rule:** the architecture's no-inert-surface rule, rule 41's retirement, and rule 37's requirement that the authoring checklist state each core edit a new module needs. There is no recorded exception for referring to removed seam tables or rule 31.

**Options:** (a) one retirement-cleanup edit: remove the three seam-table instructions, update the checklist to `_TEMPLATE_MODULE_URLS` only, add a retired-rule-31 stub or state the gap in the conventions index, update the five manifest comments and blog README to “retained for compatibility until the naming release,” fix the two core docstrings and the orgs view docstring; (b) restore rule 31 as a live rule, which would contradict SA390 and is not recommended; (c) leave the prose and rely on review. Option (a) is the only one that removes the tax.

**Recommended rule:** a retired rule, field or seam is removed from every current authoritative surface or explicitly labelled retired/compatibility-only; every `rule N` and backticked core identifier referenced by authoritative docs or the conformance harness resolves to a defined rule/symbol or a declared retired stub. Historical project-contract and release-note text may name retired artifacts when it instructs older projects.

**Enforcement:** the docs-reference guard (`scripts/module_conventions/_docs_references.py`, run by `make check-module-conventions`) resolves every `rule N` citation in the **A** documents against `module_conventions.md` and refuses the retired identifiers (`_SEAM_MODULE_PATHS`, `_SEAM_MODULE_API_PATHS`, `_SEAM_DOCUMENT_PATHS`, `quickscaleSeam.hooks.ts`) unless the surrounding text marks them retired or compatibility-only. Accepting controls: the cleaned guide and a retirement statement; rejecting controls: a stale rule-31 citation and each retired identifier. State observed-in-source; the focused suite and live-tree check ran 2026-11-17.

**Migration / acceptance:** documentation and comments only; no runtime API or persisted-name migration. If rule 31 is renumbered rather than stubbed, preserve the stable-ID history and update every reference. Acceptance: every current `rule N` reference resolves or is declared retired; the authoring checklist names only existing core symbols; the manifest comments describe `frontend_resources` as compatibility-only. **Confidence:** high; every surface was re-read and cold-verified. **Hand-off:** architectural audit for rule/field retirement governance.

**Landed (SA424, 2026-11-17):** the authoring checklist names only `_TEMPLATE_MODULE_URLS`, rule 31 is a retired stub, the manifest comments describe `frontend_resources` as compatibility-only, the blog README lists only current managed files, the harness comments cite rule 41, and the docs-reference guard resolves rule citations and rejects retired identifiers in the **A** documents. Focused suite and live-tree check ran 2026-11-17.

### Item 5: O — A declared extension surface must be named by its real answer

**ID / kind / status:** `notifications-template-extension-answer` · rule-violation · resolved 2026-11-17 (SA422). **Population/context:** nine manifests declare `templates`; all nine READMEs name project template overrides under `templates/quickscale_<module>/`; notifications' Structured extension points answer previously named a sender's “template key” and `NotificationTemplateDefinition`, a different mechanism.

**Table / evidence.**

| Effective Structured answer / state | Members / count | Source |
|---|---|---|
| names project overrides under `templates/quickscale_<module>/` | analytics, auth, billing, blog, CRM, forms, listings, orgs / 8 | Respective READMEs |
| names the project override path `templates/quickscale_notifications/` | notifications / 1 | `README.md`; Structured extension points |

**Difference and cost — tax, ambiguity.** A project author reading the authoritative answer could not tell whether `templates/quickscale_notifications/` is an override surface or only the module's own email template. Rule 52's check accepted the answer because the word “template” appears in “template key,” so the declaration/README agreement was a false-green. The ambiguity is narrow but directly in the extension contract's discovery path.

**Declared rule:** `module_conventions.md:951-965` — each declared `extension_surfaces` value is named in the README's `### Structured extension points` answer; `module-extension.md:498-500` — the answer names each surface the manifest declares. For `templates`, the surface is project overrides of `templates/<app label>/...`.

**Options:** (a) add one sentence to notifications' answer: “Project overrides under `templates/quickscale_notifications/` are the presentation surface”; (b) record that notifications' `templates` declaration is sender-only and remove it from `extension_surfaces` (but the module does ship its own template tree, so this would contradict rule 52's file check); (c) replace the free-text check with a structured per-surface answer. Option (a) is the low-cost compliance fix; option (c) prevents future semantic false-greens.

**Recommended rule:** the Structured extension points answer names each declared surface by its actual extension point; for `templates`, it names the project override path (or explicitly states the module ships no project-overridable template). This is compliance with existing rule 52 and rule 38.

**Enforcement:** rule 52 now accepts either the module's project override path `templates/quickscale_<module>/` or the explicit phrase “template override”/“presentation surface” for `templates` (`rules_extensions.py`); accepting controls: the eight prior answers and the phrase form; rejecting controls: notifications' sender-only wording and another module's path. State observed-in-source; the focused suite ran 2026-11-17.

**Migration / acceptance:** one README sentence; no runtime or package change. Acceptance: the tightened check accepts all nine fixed answers and rejects the sender-only wording. **Confidence:** high for the source divergence; medium for the exact wording policy. **Hand-off:** none; this is a documentation/check repair.

**Landed (SA422, 2026-11-17):** notifications' answer names `templates/quickscale_notifications/` as its presentation surface, and rule 52 refuses a `templates` answer that names neither the module's override path nor an explicit override/presentation phrase.

## 6. Proposed rules

The first, second and fifth items are **compliance with existing rules**; the third and fourth add or sharpen enforcement rules.

1. **VIEW-AS banner (compliance, existing decision).** Every page rendered under the generated shell shows the VIEW-AS banner exactly once while the debug session is active. The shell owns the include or a kit/core debug-banner tag; module bases do not duplicate it. Public non-tenant pages may omit it only under a recorded decision; the current decision says every page.
2. **Kit dependency (compliance, existing rule 39).** A module whose templates load a `quickscale_ui` tag library declares `quickscale-ui` in `dependencies` and carries the matching Poetry spec, even when generated projects also install the kit.
3. **Manifest surfaces (new check, existing architecture principle).** The manifest loader accepts only wiring fields with a live consumer. A retired field is removed from the schema and refused by name with its replacement, or retained under an explicit compatibility decision that names the removal release and marks it non-executable. `spa_routes` currently has neither and must be refused or explicitly deprecated.
4. **Retirement references (new check, existing governance principle).** A retired rule, field or seam is removed from every current authoritative surface or explicitly labelled retired/compatibility-only. Every `rule N` and backticked core identifier referenced by authoritative docs or the conformance harness resolves to a defined rule/symbol or a declared retired stub. Historical project-contract and release-note text may name retired artifacts when instructing older projects.
5. **Extension answers (compliance, existing rule 52).** The `### Structured extension points` answer names each declared surface by its actual extension point; for `templates`, it names the project override path (or explicitly states that the module ships no project-overridable template).

## 7. Enforcement gaps

One new rule/check gap remains open; prior gaps 32–41 remain closed, and 42, 43, 45 and 46 closed on 2026-11-17 (SA417, SA422, SA424). Each new gap is counted once per rule, not per affected member.


| Gap ID | State / scope | Evidence and proposed control | Linked item |
|---|---|---|---|
| 44 | open | No check rejects `spa_routes`; the tests accept the projection and assert it is ignored, so the architecture's no-inert-surface rule is unenforced. Proposed: closed-world wiring-field check or load-time refusal; accepting control: the four live fields | `manifest-declared-surface` |

Prior gaps 21, 22, 23, 25, 26, 28, 29, 30, 31, 33 retain historical closure; 32 and 34 closed on 2026-11-06; 35–41 closed by the focused controls recorded in the prior report; 45 closed by the docs-reference guard and its focused controls. No broad waiver is inferred merely because this audit did not execute a station. Actual required branch statuses remain unknown.

## 8. Consistent by design

- Foundations publish approved extension bases; features consume services/capabilities. Required-module selection cycles and Python import cycles have different meanings; auth→orgs is a one-way same-layer import, not an import cycle.
- Analytics capture is explicitly best effort. Notifications accepts a logical durable message and tracks recipient delivery separately; forms/orgs nonfatal post-commit sender behavior follows the recorded Notifications Contract. Billing's failed-lookup exit is a separate, resolved command-outcome rule.
- Backups' private snapshot builder constructs a core-owned immutable policy; other modules own local dataclass snapshots. Revisit if ownership changes or another module copies it with actual contributor cost.
- Only scheduled provenance is refused when a module is off; manual/admin command use differs deliberately. Three commands claim scheduling, not seventeen.
- A deploy/push operator workflow may remain prompted without `--yes`; this does not waive the global terminal-cancellation exit meaning.
- Admin operator selection and ordinary content authority are distinct recorded contexts. Revisit operator-only assumptions if delegated/non-operator admin access is introduced; no new security decision is made here.
- Composite API documents, upload/parser exceptions and provider webhook authentication/throttle rules differ by role. A composite payload is not paginated merely because it contains an array.
- Abstract model index naming and frozen migration helper copies have explicit extension/history exceptions. New migrations should follow current shared helpers without editing frozen applied files.
- Core/CLI's listed vocabulary exceptions remain accepted under `core-cli-module-knowledge`, original decision 2026-10-13 and current rule 37. The thirteenth-module/new-apply-step trigger did not fire.
- Module English-only policy, root-only module mypy configuration, stricter backups typing, recorded narrower Ruff selection, and different release paths for different artifact classes are settled variations. Auth/listings template `{% translate %}` tags remain a pending policy lead, not a confirmed item.
- `frontend_resources` retains an explicit compatibility exception: `plan-apply-system.md:170-175` says it remains in the schema until the naming release removes it, while no current consumer renders it. The field itself is consistent by design; its stale comments are Item 4.
- Public pages that render a POST form or CSRF token (forms, auth) are correctly not marked for public caching; pages that are cache-safe carry `PublicCacheMixin`, and every authenticated or session-bearing response stays `private, no-store`.
- The organization list links to the detail route, and the dashboard/select routes both write the active-organization session. The docs name `select` as the migration route; both are document navigation, and the current list behavior is consistent.

## 9. Hand-offs

### To the technical audit — linked live defects

- **`view-as-banner-coverage`:** resolved 2026-11-17 (SA417); the kit shell now renders the VIEW-AS warning on every page, and the orgs suite discovers every `OrgRoleMixin` page and asserts one banner.

### To the architectural audit — structural roots / standalone leads

- **`view-as-banner-coverage`:** resolved 2026-11-17 (SA417). The shell owns the banner through a kit tag that is inert without orgs, so no module base duplicates it and a new page inherits it automatically.
- **`manifest-declared-surface`:** `spa_routes` is a retired wiring field still accepted by the loader/resolver/assembler; the architecture's no-inert-surface rule needs a real retirement decision.
- **Standalone lead:** `theme-shell-orgs-coupling` — the shell can own the banner without hard-depending on orgs; `{% qs_shell_banner %}` checks the app registry and renders nothing when the module is absent. Closed by SA417.


### Companion reports

The current companion audits were opened after the fresh census. Their orientation confirms the templates-first/kit/islands/caching/extension migration and the public repository; this audit did not repeat their findings as coherence items. No unverified security detail from them is copied here.

## 10. Catalogue additions and residual work

No new aspect letter is needed: all findings fit A–V. The new populations make page-shell ownership, kit template consumption, extension-answer semantics, and retirement surfaces explicit rather than hiding them inside the twelve-module table.

**Add-one-more probe (paper):** a module author now must add `ui_contract`, `extension_surfaces` (`settings` always; `templates` when the tree exists; `base_classes` when documented; `extension_class`/`signals` when the files exist), `required_modules`, and package-only `dependencies` including `quickscale-ui` when templates load the kit. The checklist now names only `_TEMPLATE_MODULE_URLS`, and rule 31 is a retired stub (Item 4 resolved); the kit dependency now follows from the checked template scan and the notifications answer names its override path (Items 2 and 5 resolved); a new view-as-aware page inherits the shell banner (Item 1 resolved); a new first-class list still needs the shared paginator; a new local+hosted gate still needs publish membership. No generator was run.


**Change/failure probes (source walkthroughs, no injection):** add/enable/disable/remove was traced through manifest discovery, settings registration, scheduled-off, and command capability source. SA390 add/remove/retire was traced through the project-contract `sa390-spa-retirement` step, the retired theme files, and the remaining references; the residue is the result. Upgrade/rollback was reviewed through lockstep, retired-name refusal, frozen migration constraints, and manual/package adoption; execution unknown. Lost reply/ack and duplicate/reordered provider events were source-walked in billing/notifications; outbound exactly-once behavior was not inferred. Permission/config/secret changes were reviewed through role/own-setting/snapshot responsibilities; deployment rotation/revocation behavior unknown. Delayed/cancelled operations were compared in the terminal CLI and provider batch; background recovery/deadlines/capacity remain partial.

**Pending candidates/questions, excluded from totals:**

| Lead | Disposition / evidence needed |
|---|---|
| module-template-i18n-tags | Auth and listings module templates use `{% translate %}`/`{% blocktranslate %}` while rule 14 says modules are English-only; no locale catalogs ship. Decide whether rule 14 covers templates or record a template-translation decision before promoting |
| theme-social-card-class | The theme's inactive social fallback uses `qs-social-card`, which has no kit stylesheet definition; visual-only, not promoted |
| authoring-checklist-ui-contract | The add-one-more checklist does not name the required `ui_contract` field; `module_architecture.md` does. A low-cost doc gap, not promoted |
| orgs-select-vs-detail-route | The org list links the detail route while docs name the select route; both write the session. Clarify the preferred document route during the next orgs doc pass |
| public-page-list-discovery | The generated Lighthouse/JS-off public page list is hand-maintained and documented as append-on-new-slice; current data-free pages are covered, but no automatic discovery. A separate enforcement weakness, not a current divergence |
| notifications-validation-status | Exported service validation/template errors still lack explicit HTTP mapping; trace a real consumer before promotion |
| analytics initialization recovery | Same-settings initialization failure caches a disabled client; intended process-lifetime recovery promise unknown |
| runtime dependency set equality | One detector checks declared→runtime names; inverse guard coverage not fully traced |

The final adjacent searches added no further independently decidable rule. Deep SDK defaults, full dynamic dependency graphs, every exported service path, every test body, all theme/accessibility/account-transition behavior, generated artifacts, external project adoption, retention/restore, and production assumptions remain explicitly partial/unknown. A complete check run, generated-output census, and deployed-state evidence require a separately authorized execution task; this read-only audit supplies no such verdict.

**Remaining coverage:** `packages/U` is partial (artifacts not built); `modules` B–V and `commands/J` are sampled; `project-contract-steps` R/L, `docs-content` O, `theme` P/Q, and `generator-templates` L are sampled; all test execution and deployment evidence is unassessed. A continuation should start with `packages/U` and the sampled module aspects, then promote any sampled pair that reaches two consecutive runs.

## 11. Questions that would change a rule

1. ~~Should the VIEW-AS banner be owned by the theme shell (one global include/tag) or remain a per-module-base include?~~ Answered 2026-11-17 (SA417): the shell owns it through `{% qs_shell_banner %}`; existing themes adopt `sa417-view-as-banner`, and the tag is inert when orgs is absent.
2. Is `quickscale-ui` a project-level kit dependency that template-only module consumers need not declare, or a per-module runtime dependency under rule 39? Item 2 follows the current rule text; a project-level exception would need a recorded decision.
3. Should `spa_routes` be refused immediately, or retained under a named compatibility window like `frontend_resources`? Item 3 currently has no recorded exception.
4. Is rule 31 permanently retired (leave a numbered stub) or should the conventions be renumbered and every reference cleaned? Item 4 preserves stable IDs unless a renumbering decision is recorded. **Resolved 2026-11-17:** rule 31 is a retired stub and its number stays reserved; no renumbering.
5. Is notifications' generic email template an intended project override surface, or is the declared `templates` only for its own sender templates? Item 5 assumes the former; the latter would change the declaration.

## 12. Reconciliation log

**2026-11-15 — current pass.** All 60 prior IDs are accounted for. The seven prior resolved/confirmed items and the one accepted item were re-read against current source; their prior supplied-suite evidence is retained and not re-run. Two theme-client IDs are superseded by SA390. One historical ID (`manifest-declared-surface`) reopened with a current concrete instance. The remaining 49 historical IDs retain `resolved` with `verification: unknown`. Four new IDs were added. The prior 2026-11-03/04/06/11 reconciliation history and the earlier 25-ID census remain in the prior file content at commit `60e680ad`; this run did not alter their statuses.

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

**New IDs this run:** `view-as-banner-coverage`, `orgs-ui-kit-dependency`, `spa-retirement-residue`, `notifications-template-extension-answer`; `manifest-declared-surface` reopened. No prior ID was dropped. The nominal historical 41-item census still has one unrecoverable, unitemized ID; no synthetic ID was invented for it.

**Retained history:** the prior report's 2026-11-03/04/06 reconciliation entries, the 2026-11-11 v0.90 release note, the earlier 25-ID census, and the 2026-10-16 recovered IDs remain unchanged in the file content at commit `60e680ad` (`f6b94776…`). This run adds the 2026-11-15 entries above; the 2026-11-17 rows record the three resolved items. It does not certify any unrun guard.
