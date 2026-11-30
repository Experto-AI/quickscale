# Ticket-ID exceptions

> Owner: QST9 (`roadmap_tool.py check-ids`). Moved out of the roadmap on 2026-11-29.

The ticket-ID rule ([roadmap rules](../technical/roadmap.md#rules)) allows IDs only in the roadmaps,
the audits, `docs/planning/`, commit messages and branch names. Each exception below is keyed by
exact location and value. Line numbers are lookup anchors, not allowlist keys.

## Emitted text until N11

- Until N11 lands, emitted text keeps SA487 in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py` and `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/vite.config.ts`, SA391 in `quickscale_core/src/quickscale_core/generator/island_entries.py`, SA377 in `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/public-pages.spec.ts`, and SA29 in `quickscale_core/src/quickscale_core/generator/templates/README.md.j2`.

## Compatibility identities

- `qs-sa117b-` stays in `quickscale_cli/src/quickscale_cli/utils/_compose_identity.py:33` and `scripts/verify_public_module_apply.py:81–82` so cleanup still recognizes previously created verification resources.
- Keep `# F-EXCEPTION: F12.2` in `quickscale_core/src/quickscale_core/project_state_manager.py`, in `_read_through_import_legacy` and `materialize_authoritative_state`: the fail-hard policy requires these labels while the legacy state consolidation exception applies.
- Keep `# F-EXCEPTION: F12.2` in `quickscale_cli/src/quickscale_cli/commands/remove_command.py`, in `_load_legacy_tracking` and `_record_mutation_snapshots`: the fail-hard policy requires both labels for legacy tracking reads and rollback snapshots.
- Keep that prefix in the controls that assert the ownership boundary: `quickscale_cli/tests/commands/test_development_commands_extended.py:163,173,183,201,1038,2601,2639,2676`, `quickscale_cli/tests/test_apply_command_extended.py:580,594`, `quickscale_cli/tests/utils/test_docker_utils.py:1292`, `scripts/test_verify_public_module_apply.py:878,880,885,889,951,1013`.
- Keep `sa365-tailwind4-theme` where diagnostics or adoption guidance point to the existing Tailwind 4 step: `quickscale_core/src/quickscale_core/data/project_contract.yml:420,972`, `quickscale_devtools/src/quickscale_devtools/website_migration/design_layer.py:436`, `docs/releases/release-v0.90.0.md:173,233`, `docs/technical/generated_file_ownership.md:128,427`; keep its controls in `quickscale_cli/tests/test_website_migration_design_layer.py:138,181,225,711`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:308`, `quickscale_core/tests/test_manifest_loader.py:3737`, `scripts/_website_migration_smoke_cases.py:256`.
- Keep `sa486-env-var-rename-v3` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1001,1226`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:460`, `quickscale_cli/tests/test_website_migration.py:1741`, `quickscale_core/tests/test_manifest_loader.py:3828`, `quickscale_core/tests/test_contract_adoption_checks.py:987` to resolve or verify the existing env rename step.
- Keep `sa486-runtime-database-selection-v3` in `quickscale_core/src/quickscale_core/data/project_contract.yml:2068,2070`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:604`, `quickscale_cli/tests/test_website_migration.py:1812`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:302,324`, `quickscale_core/tests/test_manifest_loader.py:3830`, `quickscale_core/tests/test_contract_adoption_checks.py:1356`, `quickscale_core/tests/test_generator/test_templates.py:484` to resolve or verify the existing database selection step.
- Keep `sa486-launcher-environment-contract` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1027,2085`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:461,612`, `quickscale_core/tests/test_generator/test_templates.py:485` to resolve or verify the existing launcher step; likewise `sa486-generated-settings-environment-contract` in `quickscale_core/src/quickscale_core/data/project_contract.yml:1027,2101`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:462,611`, `quickscale_cli/tests/test_website_migration.py:1813,2235,2272`, `quickscale_core/tests/test_generator/test_templates.py:486` for the existing settings step.

## Contract step IDs in `docs/technical`

- Keep the live contract step IDs retained in `docs/technical` as identity exceptions by location and value: `sa320c-project-blocks` (user_manual.md, project-blocks step), `sa365-tailwind4-theme` (generated_file_ownership.md, Tailwind 4 adoption), `sa367-kit-component-classes` (generated_file_ownership.md, kit-class adoption), `sa376b-kit-base-shell-form-renderer` (user_manual.md, shell adoption), `sa390-spa-retirement` (generated_project_structure.md, SPA-retirement adoption), `sa486-tenant-isolation-lane-v3` (user_manual.md, tenant-lane adoption), and `sa493-gunicorn-access-log-policy` (generated_file_ownership.md, access-log adoption), plus the standing container name `pg18-af10` (validation_policy.md). (found in QST8)
