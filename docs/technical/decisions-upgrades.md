# Project Upgrade Decisions (Authoritative)

Companion to [decisions.md](decisions.md), which wins any conflict and lists this file in
[§ Document Responsibilities](decisions.md#document-responsibilities). Scope: module migration history, contract seams and step identity, the website migration path and its external-verification boundary.

## Clean-Break Migration History {#migration-squash-decision}

**Rule:** QuickScale is pre-1.0 and, for a release before the freeze release, does
not support in-place database upgrades between releases: its supported upgrade
path is a fresh database, no incremental migration history is kept, and each
model-bearing shipped module carries one final-schema `0001_initial`.
Service-style modules carry no migrations. From the freeze release on, a database
created at or after it moves forward in place: an applied migration file is
immutable, and the migrations a later pull adds are applied by `migrate`. The
clean-break posture holds on both sides — there is no cross-release backfill or
compatibility migration class — and the rules below are standing constraints for
anyone adding or changing migrations.

**Freeze release: 0.89.0.** Module migration history is frozen from `0.89.0` on.
`scripts/migration_hashes.json` holds the content identity — the SHA-256 hash of
every numbered migration file — of each shipped module's applied migrations, and
`MIGRATION_FREEZE_VINTAGE` in `quickscale_core.migration_hashes` names `0.89.0` as
the release that carries it. A recorded file is never rewritten in place or
removed, and a schema change ships as a new, higher-numbered migration. The
identity binds every release whose applied vintage is at or after this one:
`quickscale update` refuses to replace an applied migration file and keeps the
transaction's journal open with the committed pull, so the next update re-checks
the refusal; the operator reconciles the module content or moves to a fresh
database. `make check-migration-freeze` holds the recorded identity append-only
against the latest release tag, and `make check-migration-hashes` requires the committed manifest to match every shipped migration file. A project on an earlier release keeps
the fresh-database upgrade path and may still have a migration rewritten in
place.

**Standing rules:**

1. **One `0001_initial` per model-bearing module.** The current ten are auth,
   backups, billing, blog, crm, forms, listings, notifications, orgs, and social.
   Each carries its model state in a single initial migration with
   `Migration.initial = True` — the final schema the module held before the
   freeze release; analytics and storage are service-style and carry no
   migrations. From the freeze release on (the paragraph above) that file is
   immutable and a schema change ships as a new, higher-numbered migration.
   Cross-release backfill `RunPython` steps stay prohibited either way. New tenant
   tables ship with `organization_id NOT NULL` from creation.

2. **Each tenant app installs its own RLS.** Every tenant module's `0001_initial` carries its own `RunPython(apply_force_rls, ...)` and is authoritative for its own exact two-policy FORCE-RLS pair. A project-owned tenant app follows the same rule in its own initial migration. The orgs module installs no module-table policy (it runs before enrolled tables exist). `apply_force_rls`/`revert_force_rls` in `orgs/tenancy.py` are the only supported RLS-management entrypoints.

3. **No raw cross-table `organization_id` DML in migrations.** A bounded tripwire test regex-scans for the `UPDATE … SET organization_id` cross-table shape against an explicit allowlist; it is a smoke check, not a soundness proof. Correctness is proven by the `pg_policies`/catalog/data parity gate against the baseline (22 FORCE-RLS tables / 44 policies). Any new allowlist entry must be scoped to exact file-plus-statement identity.

4. **Preserved schema surfaces — keep matching the baseline:** forms' four presets / 16 fields (auto-created via initial data migration), the eight parent UNIQUE constraints and ten composite FKs, and listings' pinned index names.

5. **Quality maxima stay under the fixed threshold lines.** Remediation may only
   reduce a measured maximum or leave it unchanged. A migration that would push
   a metric into a fail column must be compacted with a parity proof preserving
   its exact historical operation, schema, data, and reverse contracts — never
   allowlisted, threshold-exempted, or gate-exempted. See
   §[Quality Thresholds Gate](release_gates_policy.md#quality-thresholds-gate) for the fixed fail/warn
   lines.

**Related docs:** [roadmap.md](./roadmap.md) | [CHANGELOG.md](../../CHANGELOG.md)

---

## Generated-File Ownership (Website-Migration Taxonomy) {#generated-file-ownership-taxonomy}

Rules and inventory: [generated_file_ownership.md](generated_file_ownership.md#rules). That taxonomy classifies emitted files by website-migration path, not upgrade ownership; ownership zones and contract seams: [§ Ownership Zones and Contract Seams](#ownership-zones-and-contract-seams).

## Ownership Zones and Contract Seams {#ownership-zones-and-contract-seams}

**Rule:** A contract step checks that a contract seam exists, never the policy behind it. A contract seam — distinct from a test seam (§[Split-Facade Seams](decisions.md#split-facade-seams)) — has one check: an installed package API call, a schema-validated `quickscale.yml` key, a hash-tracked managed file, or a marker-paired managed region; §[Runtime Settings Facade](decisions.md#runtime-settings-facade) is the package-API-call form. An installed-tree seal proof is a permitted contract-seam check for an embedded module target and is distinct from a host-seam check: it proves the installed tree equals the approved seal at or above the step minimum and never reads embedded implementation text as evidence.

- ✅ QuickScale-owned behavior lives in an installed package: a `package` step records its pin proof and checks no project text.
- ❌ `quickscale apply`, `quickscale update` and `quickscale remove` never rewrite project-owned code; they check that code only where it wires a contract seam. The website-migration tool's recognized pre-facade rewrite in §[Runtime Settings Facade](decisions.md#runtime-settings-facade) is a one-time migration rule, not an apply-time rewrite.
- ❌ No new `manual` step carries QuickScale policy in a project-owned file, and none text-checks embedded module source; existing manual steps stay declared until a successor recasts them at their seam, and `scripts/contract_step_zones.py` lists each active step's zone and, for policy targets, the seam that would retire the check. A manual step declared under the structured-evidence contract that text-checks an embedded target refuses in the retained vintage gate and in the runtime reader alike; its embedded evidence is the seal proof, and host actions stay separate manual adoption steps.
- ✅ Embedded module trees are QuickScale-owned copies that reach a project through `quickscale update`; a real local edit is upstreamed with `quickscale push --module` or re-expressed in project-owned code, never kept divergent ([project_migration_procedure.md §1. Binding rules](project_migration_procedure.md#1-binding-rules)).
- ✅ Theme scaffolding is project-owned (§[Module & Theme Architecture](decisions.md#module-theme-architecture), Themes — generator templates); anything QuickScale needs from it ships as a hash-tracked managed seam file (for example `frontend/src/quickscaleRoutes.ts`), and a manual theme adoption step checks only the seam it wires.

---

## Contract Step Identity {#contract-step-identity}

**Decision (2026-12-16):** A generated-project contract step is identified by the QuickScale release that ships it: `<release>/<name>`, unique inside that release's append-only file under `data/contract_steps/`. The `project_contract.yml` index at the same path keeps only the direct-upgrade floor, the `*_since` rule boundaries (including the structured-evidence introduction release), the fixed grandfathered-id set that introduction declares, and the `railway` service settings. Each step keeps its legacy `id:` as its name in this layout and declares a global `order` that preserves the loaded order; recorded legacy ids in applied state stay readable as aliases and are never rewritten. A semantic change to an adopted step's check, targets or class still needs a new step (the retained vintage gate's identity rule), and a prose-only edit still needs its reviewed marker; this decision replaces the roadmap's earlier new-global-id identity row and narrows the direct-upgrade floor's "keep historical adoption evidence" to readable legacy ids. Module vintages live as `module_steps` entries in the release files under `<release>/<module>/<name>` identity, keep their legacy ids, and the loader synthesizes each shipped manifest's `contract_vintage` from its module's entry. Bare legacy names stay globally unique across release files: the vintage gate refuses a new bare name another declaration declares within its sweep from the direct-upgrade floor's published tag, even though its version key would differ, because a recorded legacy alias would otherwise credit the wrong step. A step declared under the structured-evidence contract carries `structured_evidence: true` in its release-file body; the loader refuses at assembly any step neither marked nor named in the index's fixed grandfathered set, and each set entry names an assembled unmarked step. A marked step refuses when the index declares no introduction release. The marker is part of a step's semantic identity in the retained vintage gate, so adding, removing, or changing it under an existing id needs a new step and a prose-only edit cannot excuse it. The marker is active: the retained vintage gate and the runtime reader refuse a marked manual step that declares text evidence over an embedded module target, refuse a target declaring zero modes (a well-formed modaless sealed-module target excepted) or multiple modes at every revision, and refuse malformed supersession in the compared declaration, inherited declarations included; historical ids, aliases and readings are unchanged.

---

## Website Migration Upgrade Path {#website-migration-upgrade-path}

**Decision:** One upgrade path in two stages; the boundary rule and revocation trigger are binding
in the [project migration procedure](project_migration_procedure.md#1-binding-rules), which also
tracks the [adoption step count](project_migration_procedure.md#7-count-to-watch).

---

## Beta-Site External Verification Scope {#beta-site-external-verification-scope}

**Decision:** Verifying the *deployed* state of `bap-web` — confirming a commit's changes
reached the running site, checking its live Redis configuration, or patching its donor-owned
`settings/production.py` — is **permanently out of scope for this monorepo's automated
tooling and any coding-agent session inside it.** A locally available site checkout may be
inspected read-only for migration planning; this does not authorize site edits or access to
the live deployment. This boundary belongs to the two-repo maintainer workflow
(`quickscale_devtools/website_migration/`,
[project migration procedure](project_migration_procedure.md)).

**Why:** the sites are maintainer-operated; a local checkout is not evidence of deployed state.

**What stays in scope:** the generator templates, website-migration taxonomy and conformance gate, and the launcher env-pair
contract's correctness in the templates it emits. Live inspection and patching remain excluded.

**Standing rule for future findings:** any roadmap item, tech-audit finding, or arch-audit red
flag whose acceptance criteria requires inspecting or patching the live `bap-web` deployment is
closed on discovery with a pointer to this section. Record the manual-verification ask as a
maintainer to-do in the project's `CUTOVER.md` and its roadmap ticket (see [Phase 7 — Record and close](project_migration_procedure.md#phase-7--record-and-close)); the roadmap
tracks repo-local implementation work, not manual maintainer operations against external
infrastructure.

**Related docs:** [roadmap.md](./roadmap.md) | [arch-audit.md live findings](../others/arch-audit.md) | [project_migration_procedure.md](project_migration_procedure.md)
