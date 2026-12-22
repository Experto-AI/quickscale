# Ticket-ID exceptions

> Owner: QST9 (`roadmap_tool.py check-ids`). Moved out of the roadmap on 2026-11-29.

The ticket-ID rule ([roadmap rules](../technical/roadmap.md#rules)) allows IDs only in the roadmaps,
the audits, `docs/planning/`, commit messages and branch names. Each exception below is keyed by
exact location and value. Line numbers are lookup anchors, not allowlist keys.

## Emitted text until N11

- Until N11 lands, emitted text keeps SA487 in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py` and `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/vite.config.ts`, SA391 in `quickscale_core/src/quickscale_core/generator/island_entries.py`, SA377 in `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/public-pages.spec.ts`, and SA29 in `quickscale_core/src/quickscale_core/generator/templates/README.md.j2`.

## Compatibility identities

- Keep `qs-sa117b-` in `quickscale_cli/src/quickscale_cli/utils/_compose_identity.py:33` and `scripts/verify_public_module_apply.py:81–82` so cleanup still recognizes previously created verification resources.
- Keep the historical `quickscale_cli/tests/commands/test_sa582_regressions.py` path inside `scripts/secret_scan_suppressions.json`: the literal is part of retained gitleaks fingerprints for removed history, so rewriting it would stop matching the recorded finding.
- Keep `# F-EXCEPTION: F12.2` in `quickscale_core/src/quickscale_core/project_state_manager.py`, in `_read_through_import_legacy` and `materialize_authoritative_state`: the fail-hard policy requires these labels while the legacy state consolidation exception applies.
- Keep `# F-EXCEPTION: F12.2` in `quickscale_cli/src/quickscale_cli/commands/remove_command.py`, in `_load_legacy_tracking` and `_record_mutation_snapshots`: the fail-hard policy requires both labels for legacy tracking reads and rollback snapshots.
- Keep that prefix in the controls that assert the ownership boundary: `quickscale_cli/tests/commands/test_development_commands_extended.py:163,173,183,201,1038,2601,2639,2676`, `quickscale_cli/tests/test_apply_command_extended.py:580,594`, `quickscale_cli/tests/utils/test_docker_utils.py:1292`, `scripts/test_verify_public_module_apply.py:878,880,885,889,951,1013`.
- Keep `sa365-tailwind4-theme` where diagnostics or adoption guidance point to the existing Tailwind 4 step: `quickscale_core/src/quickscale_core/data/contract_steps/0.89.0.yml:358`, `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml:88`, `quickscale_devtools/src/quickscale_devtools/website_migration/design_layer.py:436`, `docs/releases/release-v0.90.0.md:173,233`, `docs/technical/generated_file_ownership.md:128,427`; keep its controls in `quickscale_cli/tests/test_website_migration_design_layer.py:138,181,225,711`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:308`, `quickscale_core/tests/test_manifest_loader.py:3737`, `scripts/_website_migration_smoke_cases.py:256`.
- Keep `sa486-env-var-rename-v3` in `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml:127,367`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:460`, `quickscale_cli/tests/test_website_migration.py:1741`, `quickscale_core/tests/test_manifest_loader.py:3828`, `quickscale_core/tests/test_contract_adoption_checks.py:987` to resolve or verify the existing env rename step.
- Keep `sa486-runtime-database-selection-v3` in `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml:1306,1308`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:604`, `quickscale_cli/tests/test_website_migration.py:1812`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:302,324`, `quickscale_core/tests/test_manifest_loader.py:3830`, `quickscale_core/tests/test_contract_adoption_checks.py:1356`, `quickscale_core/tests/test_generator/test_templates_runtime_pins.py:247` to resolve or verify the existing database selection step.
- Keep `sa486-launcher-environment-contract` in `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml:154,1324`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:461,612`, `quickscale_core/tests/test_generator/test_templates_runtime_pins.py:248` to resolve or verify the existing launcher step; likewise `sa486-generated-settings-environment-contract` in `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml:154,1341`, `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py:462,611`, `quickscale_cli/tests/test_website_migration.py:1813,2235,2272`, `quickscale_core/tests/test_generator/test_templates_runtime_pins.py:249` for the existing settings step.
- Keep the other contract step identities and the emitted image-contract value in their moved test controls: `sa485-runtime-role-provisioning` at `quickscale_core/tests/test_generator/test_templates_runtime_pins.py:246,268`, `sa493-gunicorn-access-log-policy` at `quickscale_core/tests/test_generator/test_templates_runtime_pins.py:250`, and `sa142` at `quickscale_core/tests/test_generator/test_templates_project_files.py:202,372`, so the adoption checks and generated ownership label keep their identity.

## Declared and historical step identities

- Keep full declared contract-step IDs only at their inventoried locations below: the declaration index in `project_contract.yml` with its steps in the `data/contract_steps/<release>.yml` release files, and the release-file `module_steps` `id:` lines, are the identity surface, and every other scanned occurrence is listed by exact path and value in the enumerated inventory. The same spelling elsewhere, or under an unlisted `-v<n>` suffix, fails the check.
- Keep the superseded IDs asserted absent in `quickscale_core/tests/test_manifest_loader.py` (`test_packaged_declaration_reissues_only_live_step_ids`): `sa318-generated-tenant-isolation-lane`, `sa372a-env-var-rename`, `sa372a-sa373-merged-env-names` and `sa485-runtime-database-selection`, each reissued under a current `sa486-...-v3` ID, plus the retired `sa321-production-deploy-contract` it also asserts absent.
- Keep the historical shipped adoption IDs in the fixtures of `quickscale_cli/tests/test_contract_vintage_enforcement.py`: `sa209-stripe-webhook-version` and `sa208-provider-id-classification`, recorded there as identity-bearing fixtures, not citations.
- Keep the `sa142` image-contract value in `scripts/test_e2e.sh`, `scripts/test_e2e_parallel.py` and `quickscale_core/tests/test_e2e_full_workflow.py`, where it selects and asserts the generated image-contract label and digest.
- Keep explicit detection examples in the self-tests (`scripts/test_roadmap_tool.py`, `scripts/module_conventions/_identity_tests.py`, `scripts/tests_module_conventions/test_identity.py`), inventoried by path and value below; the detector (`scripts/_roadmap_ids.py`) holds no keeps of its own.
- Keep the closing ticket IDs in `OPEN_RULES` in `scripts/module_conventions/registry.py` (`SA216` for rule 21, `SA215` for rule 27): the conventions coverage test requires every open rule to name its closer.
- Keep `SA207` in the restored vintage gate's display name in `scripts/gate_registry.json` and the `verify.yml` job generated from it: the historical hosted job name is restored verbatim so hosted run history keeps one identity for the gate.

## Enumerated step-identity keeps

Machine-readable inventory: `check-ids` derives its enforced keeps from this section,
one bullet per path. Removing a value here withdraws the keep.

- Keep `sa160` in `CHANGELOG.md`.

- Keep `sa373-module-qs-settings-v2` in `docs/deployment/railway.md`.

- Keep `sa581-slice3-coverage-evidence`, `sa581-slice4-coverage-evidence` in `docs/index.md`.

- Keep `sa597`, `sa612` in `docs/others/e2e-performance-analysis.md`.

- Keep `sa603`, `sa604`, `sa605`, `sa607`, `sa609`, `sa610`, `sa611`, `sa612`, `sa613`, `sa614`,
  `sa615` in `docs/others/validation-lanes-baseline.md`.

- Keep `sa291-declared-throttle-scopes` in `docs/releases/release-v0.89.0.md`.

- Keep `sa365-tailwind4-theme`, `sa367-kit-component-classes`, `sa390-spa-retirement` in
  `docs/releases/release-v0.90.0.md`.

- Keep `sa321-production-deploy-contract` in `docs/technical/decisions.md`.

- Keep `sa365-tailwind4-theme`, `sa367-kit-component-classes`,
  `sa493-gunicorn-access-log-policy` in `docs/technical/generated_file_ownership.md`.

- Keep `sa390-spa-retirement` in
  `docs/technical/generated_project_structure.md`.

- Keep `sa320c-project-blocks`, `sa376b-kit-base-shell-form-renderer`,
  `sa486-tenant-isolation-lane-v3` in `docs/technical/user_manual.md`.

- Keep `sa117b` in `quickscale_cli/src/quickscale_cli/utils/_compose_identity.py`.

- Keep `sa117b`, `sa117b-bad` in
  `quickscale_cli/tests/commands/test_development_commands_extended.py`.

- Keep `sa280-stripe-webhook-version` in
  `quickscale_cli/tests/commands/test_module_commands.py`.

- Keep `sa117b`, `sa201-throttling` in `quickscale_cli/tests/test_apply_command_extended.py`.

- Keep `sa201-throttling` in `quickscale_cli/tests/test_apply_recovery_intent.py`.

- Keep `sa282-backups-pg18-tooling` in
  `quickscale_cli/tests/test_contract_adoption_acceptance_probe.py`.

- Keep `sa192-shared-design`, `sa200-proxy-trust`, `sa201-throttling`,
  `sa206-runtime-settings-facade`, `sa208-provider-id-classification`,
  `sa209-stripe-webhook-version`, `sa221-orgs-check-id`, `sa258-managed-urlconf`,
  `sa282-backups-pg18-tooling`, `sa282-social-public-pages`,
  `sa286-managed-ci-environment`, `sa289-theme-one-error-parser-v2`, `sa320c-project-blocks`,
  `sa321`, `sa321-production-deploy-contract`, `sa334-5-generated-email-fallback`,
  `sa334a-request-only-shell-routes`, `sa334b-read-only-admin-union`, `sa365-tailwind4-theme`,
  `sa373b-scheduled-enabled-setting`, `sa373b-scheduled-enabled-setting-forms-v2`,
  `sa373b-scheduled-enabled-setting-v2`, `sa485-runtime-role-provisioning`,
  `sa486-runtime-database-selection-v3`, `sa486-tenant-isolation-lane-v3` in
  `quickscale_cli/tests/test_contract_vintage_enforcement.py`.

- Keep `sa486-env-var-rename-v3`, `sa486-generated-settings-environment-contract`,
  `sa486-runtime-database-selection-v3`, `sa486-tenant-isolation-lane-v3` in
  `quickscale_cli/tests/test_website_migration.py`.

- Keep `sa365-tailwind4-theme` in `quickscale_cli/tests/test_website_migration_design_layer.py`.

- Keep `sa117b` in `quickscale_cli/tests/utils/test_docker_utils.py`.

- Keep `sa282-backups-pg18-tooling`, `sa282-social-public-pages` in
  `quickscale_core/src/quickscale_core/data/contract_steps/0.87.0.yml`.

- Keep `sa153e1-properties-public-page`, `sa153e3-public-page-prerender-reverted-v2`,
  `sa192-shared-design`, `sa200-proxy-trust`, `sa201-throttling`, `sa206-runtime-settings-facade`,
  `sa214-design-layer`, `sa217-schema-import-exposure`, `sa217-settings-schema`,
  `sa218-drf-error-shape`, `sa219-billing-projected-secrets`, `sa219-discovery-seam-producer-v2`,
  `sa219-foundation-enabled-flags-v2`, `sa219-module-enabled-flags-v2`,
  `sa219-orgs-mode-setting-v2`, `sa221-identity-stem`, `sa221-orgs-check-id`,
  `sa223-billing-url-mount-v2`,
  `sa223-crm-forms-url-mount-v2`, `sa223-orgs-url-mount-v2`, `sa223-theme-error-shape-forms-v2`,
  `sa223-theme-error-shape-social-v2`, `sa223-theme-error-shape-v2`,
  `sa225-generated-ci-test-credentials`, `sa225-vendor-secret-build-placeholders`,
  `sa225-vendor-secret-compose-route`, `sa225-vendor-secret-route-generic`,
  `sa225-vendor-secret-skip-guard`, `sa226-org-role-back-offices-v2`,
  `sa235-context-processor-billing-urls`, `sa235-module-shell-routes-v2`,
  `sa251-billing-async-payment-events`, `sa253-frontend-coverage`, `sa253-generated-automation`,
  `sa258-managed-urlconf`, `sa258-runtime-drf-composition`, `sa258-runtime-seam-tag-v2`,
  `sa261-seam-module-api-paths-v2`, `sa261-theme-seam-test-fixtures`,
  `sa262-social-resolution-marker`, `sa266-command-flags`,
  `sa272-generated-ci-notifications-secret`, `sa274-crm-theme-stats-v2`, `sa276-managed-seam-types`,
  `sa276-seam-manifest-rendering`, `sa276-theme-seam-consumers-v2`,
  `sa280-operations-stripe-version`, `sa280-stripe-webhook-version`,
  `sa286-managed-ci-environment`,
  `sa286-managed-operations-page`, `sa289-theme-one-error-parser-v2`,
  `sa289-theme-request-client-and-seam-paths-v2`, `sa291-declared-throttle-scopes`,
  `sa299d-generated-test-harness`, `sa300b-generated-home-e2e`, `sa306-generated-ci-frontend-job`,
  `sa306-sa308-generated-ci-pins`, `sa308-dependency-runtime-refresh`,
  `sa308b-tailwind-plugin-dev-only`, `sa312-generated-release-safety`,
  `sa320-managed-module-hooks-v2`, `sa320b-theme-module-contracts-v2`, `sa320c-project-blocks`,
  `sa327-dependency-floors`, `sa333-react-theme-advisories-v2`, `sa334-5-generated-email-fallback`,
  `sa334a-request-only-shell-routes`, `sa334b-read-only-admin-union`,
  `sa339a-operator-read-scope-capability`, `sa339b-durable-purge-record-surface`,
  `sa339b1-purge-authority-port`, `sa339b2-purge-writer-binding`, `sa339c1-restore-purge-preflight`,
  `sa348c-session-backed-org-selection-v2`, `sa349-org-list-pagination-v2`,
  `sa353-blank-optional-form-fields-v2`, `sa365-tailwind4-theme`,
  `sa376b-kit-base-shell-form-renderer`, `sa390-spa-retirement`, `sa404-extension-helper` in
  `quickscale_core/src/quickscale_core/data/contract_steps/0.89.0.yml`.

- Keep `sa365-tailwind4-theme`, `sa367-kit-component-classes`, `sa372b-backups-qs-settings`,
  `sa373-module-qs-settings-v2`, `sa373a-merged-theme-settings`,
  `sa373b-scheduled-enabled-setting-analytics-v2`, `sa373b-scheduled-enabled-setting-crm-v2`,
  `sa373b-scheduled-enabled-setting-forms-v2`, `sa373b-scheduled-enabled-setting-storage-v2`,
  `sa373b-scheduled-enabled-setting-v2`, `sa373c-orgs-mode-setting-v2`,
  `sa373c-sa372a-merged-theme-settings-v2`, `sa376b-kit-base-shell-form-renderer`,
  `sa377a-kit-csrf-alpine-csp`, `sa377b-strict-csp-report-only-v3`, `sa377c-strict-csp-enforcing`,
  `sa377c1-strict-csp-enforcing-alias`, `sa378b-htmx-middleware-v2`,
  `sa379b-generated-playwright-checks`, `sa379c-generated-shell-failure-detection-v3`,
  `sa380a-seo-context-builder`, `sa380d-spa-public-entry`, `sa380e-base-html-seo-head`,
  `sa381d-blog-public-page-state`, `sa382c-generated-widget-runtime-and-listings-checks-v2`,
  `sa383c-auth-flow-browser-checks`, `sa384d-social-server-rendered-pages`,
  `sa384e-kit-error-pages`, `sa388-ui-kit-lockstep-v2`, `sa389-ui-contract-kit-stamp`,
  `sa390-sa391b-merge-integration-v2`, `sa390-spa-retirement`, `sa391b-island-convention-v2`,
  `sa391b-island-review`, `sa392b-dark-mode-shell-v2`, `sa393c2-kit-button-default-type`,
  `sa394-gate-fixes`, `sa401a-generated-performance-budgets`, `sa401b-generated-lighthouse-budgets`,
  `sa402-public-caching-helper`, `sa408-lifecycle-lease`, `sa413-log-redaction-v2`,
  `sa414-generated-vitest-lane`, `sa415-kit-shell-fragments`, `sa417-view-as-banner`,
  `sa424-retirement-reference-cleanup`, `sa434-retired-env-refusal`, `sa436-purge-history-table`,
  `sa437-in-place-restore-purge-history`, `sa439-purge-consumer-declaration`,
  `sa444b-purge-journal-retirement`, `sa453-restore-lock-release-completion`,
  `sa454-retired-env-guard-v2`, `sa465-stable-collection-ordering`, `sa467-forms-post-redirect-get`,
  `sa470-restore-reconciliation-orgs`, `sa470-restore-replay-marker-reconciliation`,
  `sa473-orgs-restore-attempt-supersede`, `sa473-orgs-restore-chain-preflight`,
  `sa473-orgs-restore-chain-report`, `sa473-orgs-restore-diagnostics`,
  `sa473-orgs-restore-finalizer-order`, `sa473-orgs-restore-finalizer-order-v2`,
  `sa473-orgs-restore-retry-guidance`, `sa473-orgs-terminal-supersede`,
  `sa473-restore-retry-supersede`, `sa479-orgs-restore-lease-finalization`,
  `sa480-required-generated-lockfile`, `sa481-orgs-admin-scope-v1`, `sa484-orgs-privilege-owner`,
  `sa484-runtime-privilege-owner`, `sa485-runtime-role-provisioning`, `sa486-env-var-rename-v3`,
  `sa486-generated-settings-environment-contract`, `sa486-launcher-environment-contract`,
  `sa486-merged-env-names-v3`, `sa486-runtime-database-selection-v3`,
  `sa486-tenant-isolation-lane-v3`, `sa487-manifest-dev-proxy`, `sa493-gunicorn-access-log-policy`,
  `sa493-gunicorn-logging-override-boundary`, `sa493-gunicorn-logging-override-guard`,
  `sa494-local-settings-build-exclusions`, `sa495-readiness-cache-bootstrap`,
  `sa495-readiness-wording-v3`, `sa496-listings-public-media-url`, `sa496-media-csp-origin`,
  `sa496-storage-public-media-url`, `sa496b-storage-media-query-fragment`,
  `sa496c-listings-media-fallback`, `sa516-native-migration-privileged-mode`,
  `sa526-backups-catalog-identity-guard`, `sa572-backups-maintenance-dispatch`,
  `sa572-serving-process-boundary`, `sa591-restore-gate-command-error`,
  `sa591-serving-strip-declaration`, `sa596-railway-service-settings`,
  `sa599-generated-lint-contract` in
  `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml`.

- Keep `sa388-ui-kit-lockstep-v2`, `sa473-orgs-restore-finalizer-order`,
  `sa473-orgs-restore-finalizer-order-v2`, `sa482-lease-only-restore`,
  `sa482-orgs-lease-registration`, `sa507-removal-recovery-ignores-v2`,
  `sa566-bodyless-json-input-policy-v2`, `sa596-railway-service-settings`
  (superseded by the Python IaC step) in
  `quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml`.

- Keep `sa192-shared-design`, `sa200-proxy-trust`, `sa201-throttling`,
  `sa206-runtime-settings-facade`, `sa218-drf-error-shape`,
  `sa221-identity-stem`, `sa225-vendor-secret-compose-route`,
  `sa225-vendor-secret-build-placeholders`,
  `sa225-vendor-secret-route-generic`, `sa225-vendor-secret-skip-guard`,
  `sa225-generated-ci-test-credentials`, `sa217-settings-schema`,
  `sa223-theme-error-shape-v2`, `sa223-theme-error-shape-social-v2`,
  `sa223-theme-error-shape-forms-v2`, `sa223-orgs-url-mount-v2`,
  `sa223-billing-url-mount-v2`, `sa223-crm-forms-url-mount-v2`,
  `sa219-orgs-mode-setting-v2`, `sa219-module-enabled-flags-v2`,
  `sa219-foundation-enabled-flags-v2`, `sa217-schema-import-exposure`,
  `sa219-discovery-seam-producer-v2`, `sa235-module-shell-routes-v2`,
  `sa235-context-processor-billing-urls`, `sa219-billing-projected-secrets`,
  `sa226-org-role-back-offices-v2`, `sa214-design-layer`,
  `sa251-billing-async-payment-events`, `sa266-command-flags`,
  `sa258-runtime-seam-tag-v2`, `sa258-runtime-drf-composition`,
  `sa258-managed-urlconf`, `sa262-social-resolution-marker`,
  `sa253-generated-automation`, `sa253-frontend-coverage`,
  `sa261-seam-module-api-paths-v2`, `sa261-theme-seam-test-fixtures`,
  `sa272-generated-ci-notifications-secret`, `sa276-managed-seam-types`,
  `sa276-theme-seam-consumers-v2`, `sa276-seam-manifest-rendering`,
  `sa274-crm-theme-stats-v2`, `sa280-operations-stripe-version`,
  `sa289-theme-one-error-parser-v2`,
  `sa289-theme-request-client-and-seam-paths-v2`,
  `sa286-managed-ci-environment`, `sa286-managed-operations-page`,
  `sa291-declared-throttle-scopes`,
  `sa153e3-public-page-prerender-reverted-v2`,
  `sa299d-generated-test-harness`, `sa300b-generated-home-e2e`,
  `sa308-dependency-runtime-refresh`, `sa308b-tailwind-plugin-dev-only`,
  `sa306-generated-ci-frontend-job`, `sa306-sa308-generated-ci-pins`,
  `sa312-generated-release-safety`, `sa327-dependency-floors`,
  `sa486-tenant-isolation-lane-v3`, `sa320-managed-module-hooks-v2`,
  `sa320b-theme-module-contracts-v2`, `sa320c-project-blocks`,
  `sa596-railway-service-settings`, `sa333-react-theme-advisories-v2`,
  `sa334a-request-only-shell-routes`, `sa334-5-generated-email-fallback`,
  `sa334b-read-only-admin-union`, `sa339a-operator-read-scope-capability`,
  `sa339b2-purge-writer-binding`, `sa339b-durable-purge-record-surface`,
  `sa353-blank-optional-form-fields-v2`,
  `sa348c-session-backed-org-selection-v2`, `sa349-org-list-pagination-v2`,
  `sa339b1-purge-authority-port`, `sa339c1-restore-purge-preflight`,
  `sa365-tailwind4-theme`, `sa367-kit-component-classes`,
  `sa486-env-var-rename-v3`, `sa434-retired-env-refusal`,
  `sa454-retired-env-guard-v2`, `sa372b-backups-qs-settings`,
  `sa373-module-qs-settings-v2`, `sa373c-orgs-mode-setting-v2`,
  `sa373c-sa372a-merged-theme-settings-v2`,
  `sa373b-scheduled-enabled-setting-v2`,
  `sa373b-scheduled-enabled-setting-analytics-v2`,
  `sa373b-scheduled-enabled-setting-crm-v2`,
  `sa467-forms-post-redirect-get`,
  `sa373b-scheduled-enabled-setting-forms-v2`,
  `sa373b-scheduled-enabled-setting-storage-v2`,
  `sa373a-merged-theme-settings`, `sa486-merged-env-names-v3`,
  `sa380a-seo-context-builder`, `sa388-ui-kit-lockstep-v2`,
  `sa380d-spa-public-entry`, `sa389-ui-contract-kit-stamp`,
  `sa376b-kit-base-shell-form-renderer`,
  `sa384d-social-server-rendered-pages`, `sa380e-base-html-seo-head`,
  `sa377a-kit-csrf-alpine-csp`, `sa377b-strict-csp-report-only-v3`,
  `sa377c-strict-csp-enforcing`, `sa377c1-strict-csp-enforcing-alias`,
  `sa496-media-csp-origin`, `sa496-storage-public-media-url`,
  `sa496b-storage-media-query-fragment`, `sa496c-listings-media-fallback`,
  `sa496-listings-public-media-url`, `sa379b-generated-playwright-checks`,
  `sa379c-generated-shell-failure-detection-v3`,
  `sa381d-blog-public-page-state`, `sa384e-kit-error-pages`,
  `sa383c-auth-flow-browser-checks`, `sa378b-htmx-middleware-v2`,
  `sa382c-generated-widget-runtime-and-listings-checks-v2`,
  `sa390-spa-retirement`, `sa391b-island-convention-v2`,
  `sa391b-island-review`, `sa390-sa391b-merge-integration-v2`,
  `sa392b-dark-mode-shell-v2`, `sa401a-generated-performance-budgets`,
  `sa401b-generated-lighthouse-budgets`, `sa404-extension-helper`,
  `sa393c2-kit-button-default-type`, `sa402-public-caching-helper`,
  `sa394-gate-fixes`, `sa413-log-redaction-v2`,
  `sa414-generated-vitest-lane`, `sa408-lifecycle-lease`,
  `sa444b-purge-journal-retirement`, `sa415-kit-shell-fragments`,
  `sa417-view-as-banner`, `sa424-retirement-reference-cleanup`,
  `sa436-purge-history-table`, `sa437-in-place-restore-purge-history`,
  `sa439-purge-consumer-declaration`,
  `sa453-restore-lock-release-completion`,
  `sa465-stable-collection-ordering`,
  `sa470-restore-replay-marker-reconciliation`,
  `sa470-restore-reconciliation-orgs`,
  `sa479-orgs-restore-lease-finalization`, `sa473-restore-retry-supersede`,
  `sa473-orgs-restore-attempt-supersede`,
  `sa473-orgs-restore-retry-guidance`, `sa473-orgs-restore-diagnostics`,
  `sa473-orgs-terminal-supersede`, `sa473-orgs-restore-chain-preflight`,
  `sa473-orgs-restore-chain-report`, `sa473-orgs-restore-finalizer-order`,
  `sa473-orgs-restore-finalizer-order-v2`,
  `sa480-required-generated-lockfile`, `sa481-orgs-admin-scope-v1`,
  `sa487-manifest-dev-proxy`, `sa494-local-settings-build-exclusions`,
  `sa484-runtime-privilege-owner`, `sa484-orgs-privilege-owner`,
  `sa572-serving-process-boundary`, `sa572-backups-maintenance-dispatch`,
  `sa485-runtime-role-provisioning`, `sa486-runtime-database-selection-v3`,
  `sa486-launcher-environment-contract`,
  `sa486-generated-settings-environment-contract`,
  `sa526-backups-catalog-identity-guard`,
  `sa493-gunicorn-access-log-policy`,
  `sa493-gunicorn-logging-override-guard`,
  `sa493-gunicorn-logging-override-boundary`,
  `sa495-readiness-cache-bootstrap`, `sa495-readiness-wording-v3`,
  `sa516-native-migration-privileged-mode`,
  `sa566-bodyless-json-input-policy-v2`,
  `sa507-removal-recovery-ignores-v2`, `sa591-serving-strip-declaration`,
  `sa591-restore-gate-command-error`, `sa482-lease-only-restore`,
  `sa482-orgs-lease-registration`, `sa599-generated-lint-contract` in
  `quickscale_core/src/quickscale_core/data/project_contract.yml`.

- Keep `sa487` in `quickscale_core/src/quickscale_core/generator/dev_proxy_routes.py`.

- Keep `sa391` in `quickscale_core/src/quickscale_core/generator/island_entries.py`.

- Keep `sa142` in `quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2`.

- Keep `sa29` in `quickscale_core/src/quickscale_core/generator/templates/README.md.j2`.

- Keep `sa142` in
  `quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2`.

- Keep `sa377` in
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/e2e/public-pages.spec.ts`.

- Keep `sa487` in
  `quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/vite.config.ts`.

- Keep `sa105`, `sa106`, `sa107`, `sa107-cr-002`, `sa107-cr-002-final-fix`,
  `sa107-cr-002-inherited-boolean`, `sa107-cr-002-pass`, `sa107-fix-pass`, `sa112d`, `sa142`,
  `sa160`, `sa170-c-correct`, `sa188`, `sa189`, `sa192`, `sa193`, `sa200`, `sa206`, `sa210`,
  `sa214`, `sa214-d`, `sa217`, `sa217-schema-import-exposure`, `sa218`, `sa219`,
  `sa219-discovery-seam-producer`, `sa219-foundation-enabled-flags`, `sa219-orgs-mode-setting`,
  `sa221`, `sa223`, `sa223-billing-url-mount`, `sa223-crm-forms-url-mount`,
  `sa223-forms-error-shape`, `sa223-orgs-url-mount`, `sa223-social-page`, `sa225`,
  `sa225-build-placeholders`, `sa225-skip-guard`, `sa235`,
  `sa235-context-processor-billing-urls`, `sa253`, `sa253-frontend-coverage`, `sa258`,
  `sa258-managed-urlconf`, `sa258-runtime-drf-composition`, `sa258-runtime-seam-tag`, `sa261`,
  `sa262-social-marker`, `sa266`, `sa272`, `sa272b`, `sa274`, `sa274-crm-theme-stats`, `sa276`,
  `sa276-a-managed-seam-declaration`, `sa276-b-theme-seam-consumers`, `sa286`,
  `sa286-b-managed-operations-page`, `sa289`, `sa289-b-theme-request-client-and-seam-paths`,
  `sa291`, `sa291-declared-throttle-scopes`, `sa299d`, `sa300b`, `sa306`, `sa308`, `sa308-b`,
  `sa312`, `sa318`, `sa320`, `sa320b`, `sa320c`, `sa321`, `sa327`, `sa328-action-pins`, `sa333`,
  `sa334`, `sa334-5`, `sa348`, `sa348c`, `sa349`, `sa353`, `sa365`, `sa367`, `sa372`, `sa372a`,
  `sa372a-changed-paths`, `sa372b`, `sa373`, `sa373a`, `sa373c`, `sa375`, `sa375a`, `sa375b`,
  `sa376`, `sa376a`, `sa376b`, `sa377`, `sa377a`, `sa377b`, `sa377c`, `sa378`, `sa378b`,
  `sa379`, `sa379b`, `sa379c`, `sa380`, `sa380d`, `sa380e`, `sa381`, `sa381d`, `sa382`,
  `sa382c`, `sa383`, `sa383c`, `sa384`, `sa384d`, `sa384e`, `sa388`, `sa390`, `sa392`, `sa392b`,
  `sa394`, `sa401`, `sa401a`, `sa401b`, `sa402`, `sa410`, `sa413`, `sa413-log-redaction`,
  `sa414`, `sa415`, `sa417`, `sa444b`, `sa480`, `sa485`, `sa487`, `sa493`, `sa494`, `sa495`,
  `sa572`, `sa94` in `quickscale_core/tests/fixtures/emission_manifests.json`.

- Keep `sa367-kit-component-classes`, `sa372b-backups-qs-settings`,
  `sa373-module-qs-settings-v2`, `sa391b-island-convention-v2`, `sa486-env-var-rename-v3`,
  `sa486-runtime-database-selection-v3`, `sa493-gunicorn-access-log-policy`,
  `sa494-local-settings-build-exclusions`, `sa516-native-migration-privileged-mode` in
  `quickscale_core/tests/test_contract_adoption_checks.py`.

- Keep `sa280-stripe-webhook-version`, `sa282-backups-pg18-tooling`,
  `sa282-social-public-pages`, `sa221-orgs-check-id`,
  `sa486-tenant-isolation-lane-v3` in
  `quickscale_core/tests/test_contract_version.py`.

- Keep `sa142` in `quickscale_core/tests/test_e2e_full_workflow.py`.

- Keep `sa377b-strict-csp-report-only-v3`, `sa377c-strict-csp-enforcing`,
  `sa377c1-strict-csp-enforcing-alias`, `sa392b-dark-mode-shell-v2`, `sa496-media-csp-origin` in
  `quickscale_core/tests/test_generated_csp.py`.

- Keep `sa378b-htmx-middleware-v2` in `quickscale_core/tests/test_generated_htmx.py`.

- Keep `sa495-readiness-cache-bootstrap` in
  `quickscale_core/tests/test_generator/test_generated_production_contract.py`.

- Keep `sa494-local-settings-build-exclusions`, `sa507-removal-recovery-ignores-v2` in
  `quickscale_core/tests/test_generator/test_generated_project_release_artifacts.py`.

- Keep `sa401b-generated-lighthouse-budgets` in
  `quickscale_core/tests/test_generator/test_generated_project_test_harness.py`.

- Keep `sa142` in `quickscale_core/tests/test_generator/test_templates_project_files.py`.

- Keep `sa485-runtime-role-provisioning`, `sa486-generated-settings-environment-contract`,
  `sa486-launcher-environment-contract`, `sa486-runtime-database-selection-v3`,
  `sa493-gunicorn-access-log-policy` in
  `quickscale_core/tests/test_generator/test_templates_runtime_pins.py`.

- Keep `sa153e3-public-page-prerender-reverted`, `sa192-shared-design`, `sa200-proxy-trust`,
  `sa201-throttling`, `sa206-runtime-settings-facade`, `sa219-discovery-seam-producer`,
  `sa219-foundation-enabled-flags`, `sa219-module-enabled-flags`, `sa219-orgs-mode-setting`,
  `sa223-billing-url-mount`, `sa223-crm-forms-url-mount`, `sa223-orgs-url-mount`,
  `sa223-theme-error-shape`, `sa223-theme-error-shape-forms`, `sa223-theme-error-shape-social`,
  `sa226-org-role-back-offices`, `sa235-module-shell-routes`, `sa258-runtime-seam-tag`,
  `sa261-seam-module-api-paths`, `sa274-crm-theme-stats`, `sa276-managed-seam-types`,
  `sa276-theme-seam-consumers`, `sa289-theme-one-error-parser`,
  `sa289-theme-request-client-and-seam-paths`, `sa318-generated-tenant-isolation-lane`,
  `sa320-managed-module-hooks`, `sa320b-theme-module-contracts`,
  `sa321-production-deploy-contract`, `sa333-react-theme-advisories`,
  `sa334a-request-only-shell-routes`, `sa334b-read-only-admin-union`,
  `sa339a-operator-read-scope-capability`, `sa339b-durable-purge-record-surface`,
  `sa339b1-purge-authority-port`, `sa339b2-purge-writer-binding`,
  `sa339c1-restore-purge-preflight`, `sa348c-session-backed-org-selection`,
  `sa349-org-list-pagination`, `sa353-blank-optional-form-fields`, `sa365-tailwind4-theme`,
  `sa372a-env-var-rename`, `sa372a-sa373-merged-env-names`, `sa373-module-qs-settings`,
  `sa373b-scheduled-enabled-setting-v2`, `sa373c-orgs-mode-setting`,
  `sa373c-sa372a-merged-theme-settings`, `sa377b-strict-csp-report-only`,
  `sa377b-strict-csp-report-only-v2`, `sa377b-strict-csp-report-only-v3`,
  `sa378b-htmx-middleware`, `sa379c-generated-shell-failure-detection`,
  `sa379c-generated-shell-failure-detection-v2`, `sa379c-generated-shell-failure-detection-v3`,
  `sa380a-seo-context-builder`, `sa382c-generated-widget-runtime-and-listings-checks`,
  `sa388-ui-kit-lockstep`, `sa390-sa391b-merge-integration`, `sa391b-island-convention`,
  `sa392b-dark-mode-shell`, `sa404-extension-helper`, `sa408-lifecycle-lease`,
  `sa436-purge-history-table`, `sa437-in-place-restore-purge-history`,
  `sa439-purge-consumer-declaration`, `sa453-restore-lock-release-completion`,
  `sa454-retired-env-guard-v2`, `sa465-stable-collection-ordering`,
  `sa470-restore-replay-marker-reconciliation`, `sa473-restore-retry-supersede`,
  `sa482-lease-only-restore`, `sa484-runtime-privilege-owner`,
  `sa485-runtime-database-selection`, `sa486-env-var-rename-v3`, `sa486-merged-env-names-v3`,
  `sa486-runtime-database-selection-v2`, `sa486-runtime-database-selection-v3`,
  `sa486-tenant-isolation-lane-v3`, `sa596-railway-service-settings` in
  `quickscale_core/tests/test_manifest_loader.py`.

- Keep `sa201-throttling` in `quickscale_core/tests/test_project_state.py`.

- Keep `sa486-env-var-rename-v3`, `sa486-generated-settings-environment-contract`,
  `sa486-launcher-environment-contract`, `sa486-runtime-database-selection-v3` in
  `quickscale_devtools/src/quickscale_devtools/website_migration/compatibility.py`.

- Keep `sa365-tailwind4-theme` in
  `quickscale_devtools/src/quickscale_devtools/website_migration/design_layer.py`.

- Keep `sa391b-island-convention-v2` in `quickscale_modules/blog/README.md`.

- Keep `sa365-tailwind4-theme` in `scripts/_website_migration_smoke_cases.py`.

- Keep `sa207` in `.github/workflows/verify.yml`.

- Keep `sa207` in `scripts/gate_registry.json`.

- Keep `sa35`, `sa41-bench`, `sa47owner1`, `sa61` in
  `scripts/module_conventions/_identity_tests.py`.

- Keep `sa215`, `sa216` in `scripts/module_conventions/registry.py`.

- Keep `sa582` in `scripts/secret_scan_suppressions.json`.

- Keep `sa192-shared-design` in `scripts/test_check_project_contract_vintage.py`.

- Keep `sa142` in `scripts/test_e2e.sh`.

- Keep `sa142` in `scripts/test_e2e_parallel.py`.

- Keep `qst263`, `qst799`, `qst800`, `qst801`, `qst899`, `qst900`, `qst901`, `qst902`, `qst903`,
  `qst904`, `qst999`, `sa142`, `sa142-qst999`, `sa365-tailwind4-theme`,
  `sa365-tailwind4-theme-v999`, `sa999`, `sa999-widget` in `scripts/test_roadmap_tool.py`.

- Keep `sa117b`, `sa117b-not-a-uuid` in `scripts/test_verify_public_module_apply.py`.

- Keep `sa282-demo-adoption`, `sa999`, `sa999-widget` in
  `scripts/tests_module_conventions/test_identity.py`.

- Keep `sa117b` in `scripts/verify_public_module_apply.py`.

## History records

- Keep historical IDs in released changelog sections: the checker skips `CHANGELOG.md` lines from its first released-version heading onward, while the unpublished section is scanned like any other prose. Keep the inventoried IDs in `docs/releases/` and the non-audit `docs/others/` analyses likewise by exact path and value above: they record shipped history, not current prose, and rewriting them would falsify the record. The audits themselves are allowed by the rule.

## Contract step IDs in `docs/technical`

- Keep `sa596-railway-service-settings` where the superseded API-applied Railway step is still declared and named: `quickscale_core/tests/test_manifest_loader.py:3963`; the contract declaration in `quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml` is its identity surface, and `contract_steps/0.91.0.yml` supersedes it by the Python IaC step.
- Keep the retired `sa321-production-deploy-contract` identity where the retirement policy and its controls name it: `docs/technical/decisions.md:511`, `quickscale_cli/tests/test_contract_vintage_enforcement.py:1332,1336`, `quickscale_core/tests/test_manifest_loader.py:3870`.
- Keep the live contract step IDs retained in `docs/technical` as identity exceptions by location and value: `sa320c-project-blocks` (user_manual.md, project-blocks step), `sa365-tailwind4-theme` (generated_file_ownership.md, Tailwind 4 adoption), `sa367-kit-component-classes` (generated_file_ownership.md, kit-class adoption), `sa376b-kit-base-shell-form-renderer` (user_manual.md, shell adoption), `sa390-spa-retirement` (generated_project_structure.md, SPA-retirement adoption), `sa486-tenant-isolation-lane-v3` (user_manual.md, tenant-lane adoption), and `sa493-gunicorn-access-log-policy` (generated_file_ownership.md, access-log adoption), plus the standing container name `pg18-af10` (validation_policy.md). (found in QST8)
