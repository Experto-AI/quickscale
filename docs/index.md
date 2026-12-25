# QuickScale Documentation

New here: [START_HERE.md](../START_HERE.md). **A** marks an authoritative document. Its
rules are binding and use MUST / MUST NOT wording. decisions.md wins any conflict, and
[§ Document Responsibilities](technical/decisions.md#document-responsibilities) names each topic's owner.

## Entry points
- [README.md](../README.md): overview, quick start, packages
- [GLOSSARY.md](../GLOSSARY.md) **A**: terminology
- [CHANGELOG.md](../CHANGELOG.md): release history; [releases/](releases/): one note per version

## Technical
- [decisions.md](technical/decisions.md) **A**: repo-wide rules, prohibitions, document ownership
- [decisions-test-commons.md](technical/decisions-test-commons.md) **A**: test-commons ownership: org-context runtime helpers and cross-module test plumbing
- [decisions-recovery.md](technical/decisions-recovery.md) **A**: DR engine boundary, backup artifacts, recovery policy
- [decisions-tenancy.md](technical/decisions-tenancy.md) **A**: multi-tenant SaaS architecture, RLS enforcement, isolation rules
- [decisions-upgrades.md](technical/decisions-upgrades.md) **A**: migration freeze, contract seams and step identity, website migration path
- [implementation_contract.md](technical/implementation_contract.md) **A**: shipped contract and CLI surface
- [module_architecture.md](technical/module_architecture.md) **A**: plan/apply state, module manifest, derivation, wiring, inventory
- [module_conventions.md](technical/module_conventions.md) **A**: numbered module conventions (rules 1–53)
- [design_system.md](technical/design_system.md) **A**: UI kit, template component rules, island rules
- [release_gates_policy.md](technical/release_gates_policy.md) **A**: version lockstep, gate coverage and budget, quality thresholds
- [validation_policy.md](technical/validation_policy.md) **A**: validation entrypoints, testing and coverage
- [generated_project_structure.md](technical/generated_project_structure.md) **A**: generated-project layout
- [repository_layout.md](technical/repository_layout.md) **A**: maintainer-repo layout, naming and imports
- [module-extension.md](technical/module-extension.md) **A**: module extension contract and authoring checklist
- [generated_file_ownership.md](technical/generated_file_ownership.md) **A**: website-migration generated-file ownership rules and inventory
- [project_migration_procedure.md](technical/project_migration_procedure.md) **A**: project migration procedure — rules, route choice, phase steps, edge cases, checklist
- [publish_procedure.md](technical/publish_procedure.md) **A**: pre-publish gate, release phases, release-note format, closeout attestation
- [plan-apply-system.md](technical/plan-apply-system.md): plan/apply schemas and execution order
- [frontend.md](technical/frontend.md): Django/React seam, URL ownership, static pipeline
- [organizations.md](technical/organizations.md): multi-tenant orgs model
- [quality_tools.md](technical/quality_tools.md): analyzers and threshold gate
- [versioning.md](technical/versioning.md): `VERSION` single source
- [roadmap.md](technical/roadmap.md): the v0.91 release plan and scheduling rules
- [user_manual.md](technical/user_manual.md): `quickscale` CLI workflows and examples
- [development.md](technical/development.md): contributor environment, repository commands, E2E setup, local wheelhouse
- [docker_workflows.md](technical/docker_workflows.md): Docker workflows
- [ai_context.md](technical/ai_context.md): compact AI hydration baseline (derived, never authoritative)
- [ai_hydration_topology.md](technical/ai_hydration_topology.md) **A**: Adaptive wiring and which docs each agent role hydrates

## Contributing
- [contrib/contributing.md](contrib/contributing.md): guide map
- [contrib/rules.md](contrib/rules.md) **A**: contributor engineering rules
- Stage guides: [plan](contrib/plan.md), [code](contrib/code.md), [review](contrib/review.md), [testing](contrib/testing.md), [debug](contrib/debug.md)

## Overview
- [positioning.md](overview/positioning.md): positioning, comparison with alternatives, commercial use

## Operations
- [deployment/railway.md](deployment/railway.md): deploy to Railway; [operations](deployment/railway-operations.md) (backups, DR, media), [service settings](deployment/railway-config-as-code.md), [troubleshooting](deployment/railway-troubleshooting.md)
- [planning/shared-design-system.md](planning/shared-design-system.md): templates-first design system: one look for templates and islands, real HTML for SEO
- [planning/ui-kit-spike.md](planning/ui-kit-spike.md): UI kit spike result, exit-bar evidence and per-widget effort estimate
- [planning/headless-theme.md](planning/headless-theme.md): proposal for an API-only `headless` theme
- [planning/naming-conventions.md](planning/naming-conventions.md): naming decisions (`qs` prefix across the product) and the rename list for the migration release
- [planning/ticket-id-exceptions.md](planning/ticket-id-exceptions.md): where ticket IDs may stay outside the roadmaps, by exact location and value
- [planning/sa581-slice3-coverage-evidence.md](planning/sa581-slice3-coverage-evidence.md): slice-3 gate-script split-control coverage evidence
- [planning/sa581-slice4-coverage-evidence.md](planning/sa581-slice4-coverage-evidence.md): slice-4 gate-script split-control coverage evidence
- [planning/module-extension-standardization.md](planning/module-extension-standardization.md): one extension model for modules: settings, templates, base classes and a per-module extension class
- [planning/saas-organization-policy-discovery.md](planning/saas-organization-policy-discovery.md): caller matrix and first-creation contract for SaaS organizations
- [planning/post-release-update-evidence.md](planning/post-release-update-evidence.md): migrated-v0.90 update-delivery evidence and fixture recreation commands
- [planning/build-evidence-plan.md](planning/build-evidence-plan.md): owned build-integration boundaries: Dockerfile/Compose managed-region slices, successor steps and Docker proof gates
- [planning/browser-evidence-plan.md](planning/browser-evidence-plan.md): browser analytics ownership: managed reader and shim, CSP composer, successor steps and browser proof gates
- [planning/structured-evidence.md](planning/structured-evidence.md): structured-evidence design: evidence kinds, gate shape and identity, and slice order
- [others/e2e-performance-analysis.md](others/e2e-performance-analysis.md): parallel E2E run-time analysis and the warm Poetry cache follow-up
- [others/validation-lanes-baseline.md](others/validation-lanes-baseline.md): validation-lane timing baseline (2026-12-07) and the re-measure procedure for the validation-lane tickets

## Audits (open findings only; not authoritative)
- [arch-audit.md](others/arch-audit.md), [tech-audit.md](others/tech-audit.md), [coherence-audit.md](others/coherence-audit.md)
