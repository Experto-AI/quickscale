Audited: 90fb85ef98f6159b0ba2729963b44a95ae33d25c (v90) · 2026-11-20 · working tree dirty · repository public · prompt: deep-technical-audit v9 · run: complete

Source snapshot: tracked index fingerprint `dbd86813de5325f80e01b3eb1d9b81f39a0d1f58`; HEAD-to-worktree binary diff fingerprint excluding this audit `d48d8cb9fb67d5040cc6d4a710545d06284235d2`. The only pre-existing worktree modification was the coherence companion. It was consulted in reconciliation. No uncommitted production changes were present.

## Orientation

QuickScale ships a local Click/Jinja scaffolder, a generated Django application with a React/TypeScript theme, twelve optional first-party Django modules, a published UI kit and repository-only developer and release tools. Generated projects run on Python 3.14, Django 6.0 and PostgreSQL 18, with Compose for local development and Docker/Railway for production. Operational modes include solo and SaaS tenancy, PostgreSQL runtime/elevated roles, Redis/database cache, local/cloud media, optional modules, CLI source checkout/installed wheel, and hosted/manual release. Entry points include anonymous and authenticated pages, tenant controllers, provider webhooks, Django admin, cron and management commands, local operator commands and GitHub Actions. The most sensitive assets are tenant and account records, credentials, Stripe business state, recoverable PostgreSQL and media history, module provenance, and distributable packages. GitHub labels the upstream repository public. No repository SECURITY.md was found. [GitHub repository](https://github.com/Experto-AI/quickscale)

### Declared invariants and guarantees

- Plan/apply converges safely, treats applied state as authoritative, and refuses mutation while interrupted update recovery is pending. Managed file ownership and immutable embed provenance survive upgrades. [Plan and apply](../technical/plan-apply-system.md), [generated file ownership](../technical/generated_file_ownership.md)
- Tenant access follows role and org membership, with scoped managers and PostgreSQL policy where applicable. Billing keys stay environment-only, and the Stripe webhook event record gates replays. [Organizations](../technical/organizations.md), [implementation contract](../technical/implementation_contract.md)
- Rollback pins and recovery claims protect coherent snapshots. A PostgreSQL dump plus applicable media and sidecars is a full recovery point; a valid dump can survive failed sidecar capture. Production restore uses guarded database identity, checksum and migration history. [Backup contract](../../quickscale_modules/backups/README.md)
- Auth sessions and recovery tokens, organization membership, contact/form submissions, media and backups, Stripe references and delivery metadata cross DB, cache, object storage, operator exports and provider/log boundaries. Runtime retention/edge policy and actual deployment settings were unavailable.
- Production publishes from a verified tag, with per-package locks and a release-gate contract. Generated browser reporting is bounded and redacted, and htmx fragment and page histories have distinct representations. [Release policy](../technical/release_gates_policy.md), [design system](../technical/design_system.md)
- Primary semantics used in judgment include [Django 6.0 transactions](https://docs.djangoproject.com/en/6.0/topics/db/transactions/), [model field-limited writes](https://docs.djangoproject.com/en/6.0/ref/models/instances/#specifying-which-fields-to-save), [email backends](https://docs.djangoproject.com/en/6.0/topics/email/#defining-a-custom-email-backend), [cache increments](https://docs.djangoproject.com/en/6.0/topics/cache/#django.core.cache.cache.incr), [PostgreSQL 18 isolation](https://www.postgresql.org/docs/18/transaction-iso.html), [pg_restore](https://www.postgresql.org/docs/18/app-pgrestore.html), [CPython 3.14 copying](https://raw.githubusercontent.com/python/cpython/3.14/Lib/shutil.py), [Docker Compose naming](https://docs.docker.com/compose/how-tos/project-name/), [Compose teardown](https://docs.docker.com/reference/cli/docker/compose/down/), [Docker build context](https://docs.docker.com/build/concepts/context/#dockerignore-files), [Gunicorn access format](https://gunicorn.org/reference/settings/#access-log-format), [CSP image sources](https://www.w3.org/TR/CSP3/#directive-img-src), [HTTP cache selection](https://www.rfc-editor.org/rfc/rfc9111.html), [Poetry 2.4.1 uploader](https://github.com/python-poetry/poetry/blob/2.4.1/src/poetry/publishing/uploader.py#L67-L91), and [PyPI file digests](https://docs.pypi.org/api/json/).

### Coverage and residual risk

Independent enumeration ran first and covered source and live entry-point signatures across each first-party subsystem. A second phase opened and reconciled the previous report. Depth focused on crown-jewel paths. Auth profile/account actions, tenant invitation and permission flows, Stripe event/credit flows, report parsing and caching, backup capture/prune/restore/media/reporting paths, CLI apply/remove and release artifact lifecycle were traced from entry point to the decisive guards/writes. Catalog/module wiring, generated app startup, each module’s routes, web/deployment settings, frontend tags/scripts, tests, lint/gate definitions and developer tools received additional source reads and targeted sampling. Generated output, vendored build artifacts, ignored local data and external deployment settings were outside first-party source coverage. Existing local dependency implementations were inspected only for relevant platform semantics.

- Active I–X. X web, CLI, Django/library, browser UI, database, jobs/backup, packaging/pipeline and generator blocks apply. Firmware/native memory safety, mobile/desktop platform behavior, ML/agentic pipelines and native/FFI host code were inapplicable to tracked first-party sources. Subprocess boundaries were reviewed. All twelve siblings received signature sweeps for route/auth scope, model mutations, cache/query usage, error handling and I/O. Focused checks followed the strongest lead into its caller, defaults, tests and sibling implementations.
- History measurements used nonmerge commits, a 30-file bulk cutoff and excluded docs/Markdown, build/vendor/generated paths and locks. Twelve months contained 4,265 nonmerge commits, 2,925 after filtering, 580 matched the fix terminology filter. Generator contract enforcement, apply orchestration and manifest entry logic were concentrated hotspots. Fix variants were read against current siblings, including E2E artifact inventory, log redaction, build context, cache/tenant isolation and restore state. Reporting counts durable source findings only.
- Read-only checks used Git 2.43.0 and ripgrep 15.2.0. Gitleaks 8.30.1 yielded zero current tracked-tree records and 50 historical metadata matches, all matched to unexpired recorded fixture/documentation suppressions. Reports and ignored local data were excluded. Zizmor 1.30.1 had zero results under the gate-matched medium/medium floor across four root workflows. Its lower-band leads were reviewed by class. Python 3.14.6 parsed 1,374 tracked Python files with zero errors and Bash 5.2.21 parsed 26 tracked scripts without diagnostics. A scratch-only symlink failure model confirmed the activation gap. A scratch Git model using the generated ignore rules verified that broad checkpoint staging includes the recovery ledger and that its unlink leaves a tracked deletion. No project deployment, migration, workflow, restore or security vulnerability reproduction was run.
- **Committed, reply lost.** Stripe transport and business replay checks were verified in source. Notifications delivery has unresolved provider-outcome ambiguity. Release upload and retry verification can disagree with the indexed artifact set.
- **Interrupted between steps.** Disk failure during media copying and report append, interrupted CLI removal, install activation, and migration recipient promotion were traced. Backup capture can preserve a valid dump while its snapshot fails and still exit successfully.
- **Old work resumes.** Restore finalization checks its original lease session. Validation can overwrite a newer restore claim, retention can delete a newly pinned point, and resumed apply may lose its first-start guard.
- **Authority or data withdrawn.** Reviewed account deactivation/session scrub, invitation revoke, tenant read scope and social cache invalidation. External CDN purge/retention and provider session revocation remain unverified.
- **Dependency slow or unavailable.** Package-index network errors escape retry. Backup runner connection timeout covers only connection establishment. End-to-end deployed worker/API deadlines and capacity were unavailable. Notification delivery under a write transaction remains a structural issue.
- **Versions or environments differ.** Traced packaged manifest inputs, import-name collision, cache configurations, optional storage, resumed update and restore into an advanced PostgreSQL schema. Verified source identity guards where present. Mixed-version deployment behavior and restore tests against a live scratch DB were outside empirical coverage.
- Threat model and chain pass considered account mutation, provider delivery, archive availability, reconfiguration and publication. Manual stale artifacts can feed hosted index/attachment divergence. A resumed apply missing first-start volume checks and a mismatched Compose project identity are related gaps with distinct fixes. Retention fencing also protects a point already selected for restore. Detailed public-security failure material stays with restricted defensive triage.

### Delta and prior-artifact reconciliation

The prior audit covered `f7b918cc`. This delta has 16 nonmerge commits and one merge with documentation changes only in the combined view. Ticketed behavior: SA479 `d697d8c5` and SA473 `2b21ad31`, `e3429de0`, `3d51efd6`, `d2d3ef32`, `e0c04f73`, `6450e53b`, `5f96d1ad`. Ticketed contract/test witness: `3825103e`, `589641ab`. Documentation/roadmap: `9edef603`, `a6270202`, `48fced77`, `6671ffb2`, `b6f86aaa`, `90fb85ef`. The source delta spans 25 files (+2,300/−252), excluding audit artifacts. No unreviewed behavioral commit was identified. All seven changed test files were checked for removed or weakened behavior. The retry eligibility assertions changed with the declared policy and retained the manual-clear refusal. PostgreSQL drill coverage was strengthened in source. Runtime acceptance was not executed. No old audit findings or unit states were used before the independent candidate list was recorded.

## Machine-readable index

```yaml
schema: tech-audit/v7
audited: 90fb85ef98f6159b0ba2729963b44a95ae33d25c
run: complete
continuation:
  units:
    - {"id": "I-correctness", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Entry points and independent validated defects"}
    - {"id": "II-concurrency", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Focused protection, transactions and interleavings"}
    - {"id": "III-security", "state": "sampled", "runs_sampled": 1, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Focused live trust paths and scanner evidence; host role and deployment controls unavailable"}
    - {"id": "IV-resources-io", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Failure boundaries and cross-subsystem signature sweep"}
    - {"id": "V-performance", "state": "sampled", "runs_sampled": 1, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Focused public cache, bulk forms, long-running jobs; production profiles unavailable"}
    - {"id": "VI-operability", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Entry point failure status, boot, logs and recovery"}
    - {"id": "VII-dependencies-pipeline", "state": "sampled", "runs_sampled": 1, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Artifact verification and policy read; no full package advisory census"}
    - {"id": "VIII-tests", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Relevant gates, legacy regressions and complete changed-test review"}
    - {"id": "IX-data-handling", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Sampled retention/export and focused persistent artifact, form and session paths"}
    - {"id": "X-archetypes", "state": "sampled", "runs_sampled": 1, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Active tool, web, runtime, browser, database, generator and operator parts checked; host extensions sampled"}
    - {"id": "matrix", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Applicable columns populated with inherited/default, finding or unverified evidence"}
    - {"id": "measurements", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Filtered history and hotspot inventory"}
    - {"id": "variant-analysis", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "17 fix-derived sibling scans plus current restore and received candidates"}
    - {"id": "failure-scenarios", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Six paper traces; runtime verification limits above"}
    - {"id": "fix-regression", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "SA473 and SA479 source and scope"}
    - {"id": "test-diff", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Seven changed test files"}
    - {"id": "closure-reconciliation", "state": "complete", "runs_sampled": 0, "last_basis": "90fb85ef98f6159b0ba2729963b44a95ae33d25c", "note": "Both prior open IDs and 43 prior watchlist decisions evaluated"}
items:
  - {"id": "apply-no-modules-wires-desired-set", "status": "open", "severity": "S2", "category": "I", "title": "Apply with --no-modules still wires modules it skipped", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_context.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "apply-update-journal-recheck", "status": "open", "severity": "S2", "category": "II", "title": "Apply can start while an interrupted update requires recovery", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/apply_command.py", "quickscale_cli/src/quickscale_cli/commands/_context_contract.py", "quickscale_cli/src/quickscale_cli/commands/_context.py", "quickscale_cli/src/quickscale_cli/commands/_steps.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-forward-restore-leaves-target-only-tables", "status": "open", "severity": "S2", "category": "I", "title": "Forward restore can fail after replacing the target database", "effort": "Medium", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/primitives.py", "quickscale_core/src/quickscale_core/dr_engine/_restore.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20", "fix_files": ["quickscale_core/src/quickscale_core/dr_engine/_restore.py", "quickscale_core/src/quickscale_core/dr_engine/primitives.py"]}
  - {"id": "backup-incomplete-capture-exits-success", "status": "open", "severity": "S2", "category": "VI", "title": "Scheduled backup reports success after a full snapshot fails", "effort": "Small", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/_capture.py", "quickscale_core/src/quickscale_core/dr_engine/_sidecar.py", "quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_create.py", "quickscale_cli/src/quickscale_cli/commands/dr_commands.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "cli-dr-execute-failure-exit", "status": "open", "severity": "S2", "category": "VI", "title": "DR execute can exit successfully after a selected surface fails", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/dr_commands.py", "quickscale_cli/tests/commands/test_dr_commands.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "generated-gunicorn-logs-sensitive-urls", "status": "open", "severity": "S2", "category": "III", "title": "Gunicorn access output bypasses generated URL redaction", "effort": "Small", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/start.sh.j2", "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2", "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "generated-project-package-import-collision", "status": "open", "severity": "S2", "category": "I", "title": "Explicit project package names can break generation or boot", "effort": "Small", "confidence": "High", "reality": "generator", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/manage.py.j2", "quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py", "quickscale_core/src/quickscale_core/schema/config_schema.py", "quickscale_core/src/quickscale_core/generator/emission_mapping.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20", "fix_files": ["quickscale_core/src/quickscale_core/utils/file_utils.py", "quickscale_core/src/quickscale_core/schema/config_schema.py", "quickscale_core/src/quickscale_core/generator/generator.py", "quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py"]}
  - {"id": "remove-interrupt-skips-rollback", "status": "open", "severity": "S2", "category": "IV", "title": "Interrupting module removal bypasses rollback", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/remove_command.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "update-resume-fail-closed-wedges", "status": "open", "severity": "S2", "category": "IV", "title": "Interrupted module update can block its own recovery", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_module_update.py", "quickscale_cli/src/quickscale_cli/commands/_module_update_ownership.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-19", "last_verified": "2026-11-20"}
  - {"id": "apply-resume-skips-fresh-volume-guard", "status": "open", "severity": "S2", "category": "II", "title": "Resumed first apply can attach stale Docker volumes", "effort": "Medium", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_steps.py", "quickscale_cli/src/quickscale_cli/commands/_context.py", "quickscale_cli/src/quickscale_cli/commands/_runtime.py"], "depends_on": [], "chain": ["stale-volume-uses-directory-not-compose-project"], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "auth-profile-stale-user-write", "status": "open", "severity": "S2", "category": "III", "title": "Profile saves can overwrite concurrent account security changes", "effort": "Small", "confidence": "High", "reality": "generated-auth", "anchors": ["quickscale_modules/auth/src/quickscale_modules_auth/_profile_views.py", "quickscale_modules/auth/src/quickscale_modules_auth/forms.py", "quickscale_modules/auth/src/quickscale_modules_auth/_anonymization.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-local-media-copy-clobbers-destination", "status": "open", "severity": "S2", "category": "IV", "title": "Local media restore can truncate an existing file on copy failure", "effort": "Small", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/_media.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-prune-races-rollback-pin", "status": "open", "severity": "S2", "category": "II", "title": "Retention can delete a newly pinned rollback point", "effort": "Medium", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/_prune.py", "quickscale_core/src/quickscale_core/dr_engine/_report.py", "quickscale_modules/backups/src/quickscale_modules_backups/persistence.py"], "depends_on": [], "chain": ["backup-validation-overwrites-restore-claim"], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "manual-publish-stale-dist", "status": "open", "severity": "S2", "category": "VII", "title": "Manual production publishing can upload stale build artifacts", "effort": "Small", "confidence": "High", "reality": "maintainer-release", "anchors": ["scripts/publish.sh"], "depends_on": [], "chain": ["publish-artifact-index-divergence"], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "stale-volume-uses-directory-not-compose-project", "status": "open", "severity": "S2", "category": "IV", "title": "Stale-volume cleanup checks a different Docker project from startup", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/utils/docker_utils.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "website-migration-compose-project-collision", "status": "open", "severity": "S2", "category": "IV", "title": "Website-migration verification can delete another checkout’s Compose volumes", "effort": "Medium", "confidence": "High", "reality": "maintainer", "anchors": ["quickscale_devtools/src/quickscale_devtools/website_migration/services.py", "quickscale_devtools/src/quickscale_devtools/website_migration/constants.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "generated-build-includes-decouple-settings", "status": "open", "severity": "S2", "category": "III", "title": "Generated container builds can include local credential configuration", "effort": "Small", "confidence": "Medium", "reality": "generated-container", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2", "quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20", "fix_files": ["quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2", "quickscale_core/src/quickscale_core/generator/templates/.gitignore.j2"]}
  - {"id": "publish-artifact-index-divergence", "status": "open", "severity": "S2", "category": "VII", "title": "A release retry can report success for different package-index bytes", "effort": "Small", "confidence": "Medium", "reality": "hosted-release", "anchors": [".github/workflows/publish.yml", "scripts/check_release_published.py", "scripts/publish.sh"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "analytics-request-policy-conformance", "status": "open", "severity": "S3", "category": "III", "title": "A Forms adapter can bypass configured analytics exclusions", "effort": "Small", "confidence": "High", "reality": "embedded-forms-API", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/views.py", "quickscale_modules/forms/src/quickscale_modules_forms/services.py", "quickscale_modules/analytics/src/quickscale_modules_analytics/services.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "api-nested-note-object-validation", "status": "open", "severity": "S3", "category": "I", "title": "CRM nested note actions return server errors for non-object input", "effort": "Small", "confidence": "High", "reality": "embedded-CRM", "anchors": ["quickscale_modules/crm/src/quickscale_modules_crm/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "apply-commits-transient-recovery-ledger", "status": "open", "severity": "S3", "category": "VI", "title": "Module embedding commits the transient apply recovery ledger", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_apply_intent.py", "quickscale_cli/src/quickscale_cli/commands/_embedding.py", "quickscale_cli/src/quickscale_cli/commands/_git_ops.py", "quickscale_cli/src/quickscale_cli/commands/_state.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-verification-report-rewrite-truncates-sidecar", "status": "open", "severity": "S3", "category": "IV", "title": "Verification append can erase prior report evidence", "effort": "Small", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/_report.py", "quickscale_core/src/quickscale_core/dr_engine/_sidecar.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "billing-dashboard-subscription-actions", "status": "open", "severity": "S3", "category": "I", "title": "Billing dashboard subscription controls have no action", "effort": "Small", "confidence": "High", "reality": "embedded-billing", "anchors": ["quickscale_modules/billing/src/quickscale_modules_billing/templates/quickscale_billing/dashboard.html", "quickscale_modules/billing/src/quickscale_modules_billing/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "blog-upload-orphan-on-row-save", "status": "open", "severity": "S3", "category": "IV", "title": "Failed blog-media inserts can leave uploaded objects behind", "effort": "Small", "confidence": "High", "reality": "embedded-blog", "anchors": ["quickscale_modules/blog/src/quickscale_modules_blog/services.py", "quickscale_modules/blog/src/quickscale_modules_blog/models.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "cli-compose-target-identity", "status": "open", "severity": "S3", "category": "I", "title": "CLI wrappers can miss a backend started by direct Compose", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/utils/project_manager.py", "quickscale_cli/src/quickscale_cli/utils/docker_utils.py", "quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "compose-port-dotenv-ignored", "status": "open", "severity": "S3", "category": "I", "title": "Docker port preflight ignores the project’s .env PORT", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/utils/docker_utils.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "coverage-policy-context-parity", "status": "open", "severity": "S3", "category": "VIII", "title": "Hosted coverage gates miss part of the local coverage policy", "effort": "Small", "confidence": "High", "reality": "hosted-CI", "anchors": ["docs/technical/validation_policy.md", ".github/workflows/ci.yml", ".github/workflows/publish.yml", "Makefile"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "desired-config-truncate-on-write-failure", "status": "open", "severity": "S3", "category": "IV", "title": "Saving desired config can destroy the previous file on a write failure", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py", "quickscale_cli/src/quickscale_cli/commands/_plan_add.py", "quickscale_cli/src/quickscale_cli/commands/_plan_reconfigure.py", "quickscale_cli/src/quickscale_cli/commands/_config.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "e2e-wheel-transitive-input-trigger-gap", "status": "open", "severity": "S3", "category": "VIII", "title": "Wheel E2E trigger omits inputs consumed by the build", "effort": "Small", "confidence": "High", "reality": "hosted-CI", "anchors": [".github/workflows/e2e.yml", "scripts/check_gate_parity.py", "scripts/build_core_wheel.sh", "scripts/sync_module_manifests.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "forms-configurable-fields-accessible-feedback", "status": "open", "severity": "S3", "category": "I", "title": "Configured form help and errors are unavailable from control focus", "effort": "Small", "confidence": "High", "reality": "embedded-forms", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html", "quickscale_ui/src/quickscale_ui/templatetags/_controls.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "forms-option-checkbox-single-value", "status": "open", "severity": "S3", "category": "I", "title": "Forms presents multiple checkbox answers but saves only the first", "effort": "Small", "confidence": "High", "reality": "embedded-forms", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html", "quickscale_modules/forms/src/quickscale_modules_forms/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "generated-csp-blocks-cloud-media", "status": "open", "severity": "S3", "category": "VI", "title": "Generated CSP blocks documented cloud media images", "effort": "Small", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2", "quickscale_modules/storage/src/quickscale_modules_storage/services.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "global-install-activation-loses-previous", "status": "open", "severity": "S3", "category": "IV", "title": "Failed install activation can break the previously installed command", "effort": "Small", "confidence": "High", "reality": "maintainer", "anchors": ["scripts/install_global.sh"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "notifications-zero-send-marked-sent", "status": "open", "severity": "S3", "category": "I", "title": "A notification can be marked sent when the backend sends zero messages", "effort": "Trivial", "confidence": "High", "reality": "embedded-notifications", "anchors": ["quickscale_modules/notifications/src/quickscale_modules_notifications/_delivery.py", "quickscale_modules/notifications/src/quickscale_modules_notifications/services.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "publish-index-retries-skip-outages", "status": "open", "severity": "S3", "category": "VI", "title": "Release verification skips retries during transient index failures", "effort": "Small", "confidence": "High", "reality": "hosted-release", "anchors": ["scripts/check_release_published.py", ".github/workflows/publish.yml"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "rendered-frontend-lint-publish-parity", "status": "open", "severity": "S3", "category": "VIII", "title": "Publish proof omits rendered frontend lint", "effort": "Small", "confidence": "High", "reality": "hosted-release", "anchors": [".github/workflows/ci.yml", ".github/workflows/publish.yml", "scripts/frontend_proof.sh"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "scoped-module-test-profile", "status": "open", "severity": "S3", "category": "VIII", "title": "Documented scoped module test skips owned database provisioning", "effort": "Small", "confidence": "High", "reality": "maintainer", "anchors": ["Makefile", "quickscale_core/src/quickscale_core/testing/settings.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "social-cache-stale-refill-after-unpublish", "status": "open", "severity": "S3", "category": "II", "title": "A stale result can repopulate the social cache after unpublication", "effort": "Small", "confidence": "High", "reality": "embedded-social", "anchors": ["quickscale_modules/social/src/quickscale_modules_social/services.py", "quickscale_modules/social/src/quickscale_modules_social/models.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "starter-auth-links-by-route", "status": "open", "severity": "S3", "category": "I", "title": "Generated Profile links to Auth routes when Auth is absent", "effort": "Small", "confidence": "High", "reality": "generated-app", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/profile.html.j2", "quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2", "quickscale_modules/auth/module.yml"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "ui-client-report-json-depth", "status": "open", "severity": "S3", "category": "VI", "title": "Malformed browser reports can bypass bad-input error handling", "effort": "Trivial", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_ui/src/quickscale_ui/reporting.py", "quickscale_ui/src/quickscale_ui/urls.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "ui-database-cache-throttle-count-race", "status": "open", "severity": "S3", "category": "II", "title": "Database-cache fallback can lose client-report throttle counts", "effort": "Small", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_ui/src/quickscale_ui/reporting.py", "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "website-iterate-replace-gap", "status": "open", "severity": "S3", "category": "IV", "title": "Failed migration promotion can destroy the prior recipient", "effort": "Small", "confidence": "High", "reality": "maintainer", "anchors": ["quickscale_devtools/src/quickscale_devtools/website_migration/regeneration.py", "quickscale_devtools/src/quickscale_devtools/website_migration/execution.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "forms-retention-unbounded-pk-materialization", "status": "open", "severity": "S3", "category": "V", "title": "Form retention materializes its entire backlog twice", "effort": "Small", "confidence": "Medium", "reality": "embedded-forms", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/management/commands/_retention.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "apply-drops-partial-embed-provenance", "status": "open", "severity": "S3", "category": "I", "title": "Partial apply can lose the known immutable embed provenance", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_embedding.py", "quickscale_cli/src/quickscale_cli/commands/_context.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-restore-dry-run-mutates-claim", "status": "open", "severity": "S3", "category": "I", "title": "Restore dry-run can change an active restore’s lifecycle state", "effort": "Small", "confidence": "High", "reality": "backups", "anchors": ["quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "backup-validation-overwrites-restore-claim", "status": "open", "severity": "S3", "category": "II", "title": "Validation can overwrite a concurrent restore claim", "effort": "Small", "confidence": "High", "reality": "backups", "anchors": ["quickscale_core/src/quickscale_core/dr_engine/_report.py", "quickscale_modules/backups/src/quickscale_modules_backups/services.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "cli-local-schema-migration-role", "status": "open", "severity": "S3", "category": "VI", "title": "Native CLI migrations bypass the required privileged schema context", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_runtime.py", "quickscale_cli/src/quickscale_cli/commands/development_commands.py", "quickscale_modules/orgs/src/quickscale_modules_orgs/checks.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "forms-reserved-honeypot-collides-with-field", "status": "open", "severity": "S3", "category": "IX", "title": "A configurable form field can be mistaken for the honeypot", "effort": "Small", "confidence": "High", "reality": "embedded-forms", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/models.py", "quickscale_modules/forms/src/quickscale_modules_forms/services.py", "quickscale_modules/forms/src/quickscale_modules_forms/serializers.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "forms-submit-typed-field-validation", "status": "open", "severity": "S3", "category": "I", "title": "Forms JSON submission accepts invalid values for typed fields", "effort": "Small", "confidence": "High", "reality": "embedded-forms-API", "anchors": ["quickscale_modules/forms/src/quickscale_modules_forms/models.py", "quickscale_modules/forms/src/quickscale_modules_forms/services.py", "quickscale_modules/forms/src/quickscale_modules_forms/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "generated-docker-python-lock-optional", "status": "open", "severity": "S3", "category": "VII", "title": "Generated production image can resolve dependencies without a lock", "effort": "Small", "confidence": "High", "reality": "generated-container", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2", "quickscale_core/src/quickscale_core/generator/generator.py", "quickscale_cli/src/quickscale_cli/commands/_deploy_steps.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "orgs-invite-revoke-accept-race", "status": "open", "severity": "S3", "category": "II", "title": "Concurrent invitation acceptance can survive a successful revoke", "effort": "Small", "confidence": "High", "reality": "generated-SaaS", "anchors": ["quickscale_modules/orgs/src/quickscale_modules_orgs/services.py", "quickscale_modules/orgs/src/quickscale_modules_orgs/_api_views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "orgs-promotion-atomicity", "status": "open", "severity": "S3", "category": "IV", "title": "Org promotion can leave a partially promoted set", "effort": "Small", "confidence": "High", "reality": "embedded-orgs", "anchors": ["quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_promote_to_saas.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "production-readiness-predeploy-cache", "status": "open", "severity": "S3", "category": "VI", "title": "Readiness can pass before database-cache bootstrap completes", "effort": "Small", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2", "quickscale_core/src/quickscale_core/generator/templates/predeploy.sh.j2", "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "restore-retry-cannot-clear-after-unresolved-attempt", "status": "open", "severity": "S3", "category": "VI", "title": "Unfinished or unresolved cross-database attempts block all recovery entries", "effort": "Medium", "confidence": "High", "reality": "backups", "anchors": ["quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_lease.py", "quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_reconciliation.py", "quickscale_core/src/quickscale_core/dr_engine/_restore.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-19", "last_verified": "2026-11-20"}
  - {"id": "backup-restore-overwrites-catalog-pk-collision", "status": "open", "severity": "S3", "category": "I", "title": "Cross-database restore can overwrite an unrelated backup catalog row", "effort": "Medium", "confidence": "Medium", "reality": "backups", "anchors": ["quickscale_modules/backups/src/quickscale_modules_backups/persistence.py", "quickscale_core/src/quickscale_core/dr_engine/_restore.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "public-page-seo-head", "status": "open", "severity": "S4", "category": "I", "title": "Several public routes bypass the declared SEO context check", "effort": "Small", "confidence": "High", "reality": "generated-app", "anchors": ["quickscale_core/src/quickscale_core/generator/templates/project_name/views.py.j2", "quickscale_modules/billing/src/quickscale_modules_billing/views.py", "quickscale_modules/forms/src/quickscale_modules_forms/views.py", "quickscale_modules/social/src/quickscale_modules_social/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "billing-webhook-retry-error-class", "status": "open", "severity": "S4", "category": "VI", "title": "Billing classifies provider outages as invalid webhook payloads", "effort": "Small", "confidence": "High", "reality": "embedded-billing", "anchors": ["quickscale_modules/billing/src/quickscale_modules_billing/_subscription_events.py", "quickscale_modules/billing/src/quickscale_modules_billing/_webhooks.py", "quickscale_modules/billing/src/quickscale_modules_billing/exceptions.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "blog-taxonomy-navigation-head", "status": "open", "severity": "S4", "category": "I", "title": "Enhanced Blog taxonomy navigation leaves old document metadata", "effort": "Small", "confidence": "High", "reality": "embedded-blog", "anchors": ["quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/_post_card.html", "quickscale_modules/blog/src/quickscale_modules_blog/views.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "cli-apply-docker-migration-phase", "status": "open", "severity": "S4", "category": "VI", "title": "Apply runs migrations again after its Docker startup step migrated", "effort": "Small", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_runtime.py", "quickscale_cli/src/quickscale_cli/commands/development_commands.py", "quickscale_cli/src/quickscale_cli/commands/_steps.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "plan-custom-config-next-command", "status": "open", "severity": "S4", "category": "IX", "title": "Plan can print an apply command pointing at the wrong config", "effort": "Trivial", "confidence": "High", "reality": "CLI", "anchors": ["quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "ui-report-normalizes-dropped-entries", "status": "open", "severity": "S4", "category": "V", "title": "Browser reporter sanitizes each report it discards", "effort": "Trivial", "confidence": "High", "reality": "generated-production", "anchors": ["quickscale_ui/src/quickscale_ui/reporting.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "extension-example-registration-idempotence", "status": "open", "severity": "S4", "category": "I", "title": "Documented extension registration can subscribe one logical receiver twice", "effort": "Trivial", "confidence": "High", "reality": "host-extension", "anchors": ["examples/client_extensions/backend_extensions.py", "examples/client_extensions/apps.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "secret-scan-acquisition-temp-leak", "status": "open", "severity": "S4", "category": "IV", "title": "Secret scanner retains its temporary download and executable", "effort": "Small", "confidence": "High", "reality": "maintainer", "anchors": ["scripts/check_secret_scanning.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "ui-htmx-history-vary", "status": "open", "severity": "S4", "category": "I", "title": "Fragment helper omits history restore from the cache key", "effort": "Trivial", "confidence": "High", "reality": "embedded-UI", "anchors": ["quickscale_ui/src/quickscale_ui/htmx.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "ui-public-cache-overwrites-no-cache", "status": "open", "severity": "S4", "category": "I", "title": "Public cache helper replaces a view’s revalidation requirement", "effort": "Trivial", "confidence": "High", "reality": "embedded-UI", "anchors": ["quickscale_ui/src/quickscale_ui/cache.py"], "depends_on": [], "chain": [], "first_seen": "2026-11-20", "last_verified": "2026-11-20"}
  - {"id": "account-deletion-hook-exception-text", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "apply-yes-auto-confirms-destructive-remote", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "auth-account-deletion-no-reauth", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "auth-email-verification-none", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "backup-restore-dead-runner-fencing", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "backups-artifact-path-trust", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "backups-upload-restore-by-model-permission", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "bandit-file-keyed-suppression-absorbs-new-findings", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "billing-provider-erasure", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "billing-refunds-disputes", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "billing-webhook-payload-retention", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "core-e2e-poetry-cache-install-candidates", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "crm-stage-seed-lost-on-commit-failure", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "deploy-existing-settings-module-never-corrected", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "development-workflow-intermittent-root-500", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "dr-advisory-lock-loss-unfenced", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "dr-advisory-lock-zombie-session", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "dr-routed-media-sync-target-url-fallback", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "gate-recipes-not-roster-derived", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "journal-import-legacy-reader-untested", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "kit-csrf-meta-render-time-decision", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "log-redaction-email-regex-quadratic", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "logging-redaction-gate-shape-only", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "media-storage-orphans", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "media-sync-secrets-on-argv", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "notifications-pre-signature-db-read", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "orgs-personal-membership-not-owner", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "orgs-provider-id-check-blocks-migrate", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "orgs-purge-unclassified-models", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "orgs-role-mixin-checks-request-org", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "post-restore-failure-replays-on-old-schema", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "public-list-pagination-non-unique-order", "status": "accepted", "last_verified": "2026-11-20"}
  - {"id": "purge-authority-check-blocks-manage-commands", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "reconcile-probe-target-name-only", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "replay-tombstone-restore-time", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "restore-lock-tmp-predictable", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "rule37-string-site-allowlist-file-wide", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "same-base-manifest-cache-stale", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "session-advisory-lock-pooling", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "single-sync-worker-vendor-calls", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "social-config-error-served-200", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "source-lost-name-only-confirmation", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "tenant-admin-org-selector", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "tenant-m2m-mixed-through-unclassified", "status": "watchlist", "last_verified": "2026-11-20"}
  - {"id": "update-resume-records-disk-not-writes", "status": "watchlist", "last_verified": "2026-11-20"}
```

## Summary table

Open **S1 0 · S2 18 · S3 37 · S4 10**. Watchlist **44**. Accepted **1**.

| ID | Severity | Category | Title | Effort | Confidence | Since |
| --- | --- | --- | --- | --- | --- | --- |
| `apply-no-modules-wires-desired-set` | S2 | I | Apply with --no-modules still wires modules it skipped | Small | High | new |
| `apply-update-journal-recheck` | S2 | II | Apply can start while an interrupted update requires recovery | Small | High | new |
| `backup-forward-restore-leaves-target-only-tables` | S2 | I | Forward restore can fail after replacing the target database | Medium | High | new |
| `backup-incomplete-capture-exits-success` | S2 | VI | Scheduled backup reports success after a full snapshot fails | Small | High | new |
| `cli-dr-execute-failure-exit` | S2 | VI | DR execute can exit successfully after a selected surface fails | Small | High | new |
| `generated-gunicorn-logs-sensitive-urls` | S2 | III | Gunicorn access output bypasses generated URL redaction | Small | High | new |
| `generated-project-package-import-collision` | S2 | I | Explicit project package names can break generation or boot | Small | High | new |
| `remove-interrupt-skips-rollback` | S2 | IV | Interrupting module removal bypasses rollback | Small | High | new |
| `update-resume-fail-closed-wedges` | S2 | IV | Interrupted module update can block its own recovery | Small | High | new |
| `apply-resume-skips-fresh-volume-guard` | S2 | II | Resumed first apply can attach stale Docker volumes | Medium | High | new |
| `auth-profile-stale-user-write` | S2 | III | Profile saves can overwrite concurrent account security changes | Small | High | new |
| `backup-local-media-copy-clobbers-destination` | S2 | IV | Local media restore can truncate an existing file on copy failure | Small | High | new |
| `backup-prune-races-rollback-pin` | S2 | II | Retention can delete a newly pinned rollback point | Medium | High | new |
| `manual-publish-stale-dist` | S2 | VII | Manual production publishing can upload stale build artifacts | Small | High | new |
| `stale-volume-uses-directory-not-compose-project` | S2 | IV | Stale-volume cleanup checks a different Docker project from startup | Small | High | new |
| `website-migration-compose-project-collision` | S2 | IV | Website-migration verification can delete another checkout’s Compose volumes | Medium | High | new |
| `generated-build-includes-decouple-settings` | S2 | III | Generated container builds can include local credential configuration | Small | Medium | new |
| `publish-artifact-index-divergence` | S2 | VII | A release retry can report success for different package-index bytes | Small | Medium | new |
| `analytics-request-policy-conformance` | S3 | III | A Forms adapter can bypass configured analytics exclusions | Small | High | new |
| `api-nested-note-object-validation` | S3 | I | CRM nested note actions return server errors for non-object input | Small | High | new |
| `apply-commits-transient-recovery-ledger` | S3 | VI | Module embedding commits the transient apply recovery ledger | Small | High | new |
| `backup-verification-report-rewrite-truncates-sidecar` | S3 | IV | Verification append can erase prior report evidence | Small | High | new |
| `billing-dashboard-subscription-actions` | S3 | I | Billing dashboard subscription controls have no action | Small | High | new |
| `blog-upload-orphan-on-row-save` | S3 | IV | Failed blog-media inserts can leave uploaded objects behind | Small | High | new |
| `cli-compose-target-identity` | S3 | I | CLI wrappers can miss a backend started by direct Compose | Small | High | new |
| `compose-port-dotenv-ignored` | S3 | I | Docker port preflight ignores the project’s .env PORT | Small | High | new |
| `coverage-policy-context-parity` | S3 | VIII | Hosted coverage gates miss part of the local coverage policy | Small | High | new |
| `desired-config-truncate-on-write-failure` | S3 | IV | Saving desired config can destroy the previous file on a write failure | Small | High | new |
| `e2e-wheel-transitive-input-trigger-gap` | S3 | VIII | Wheel E2E trigger omits inputs consumed by the build | Small | High | new |
| `forms-configurable-fields-accessible-feedback` | S3 | I | Configured form help and errors are unavailable from control focus | Small | High | new |
| `forms-option-checkbox-single-value` | S3 | I | Forms presents multiple checkbox answers but saves only the first | Small | High | new |
| `generated-csp-blocks-cloud-media` | S3 | VI | Generated CSP blocks documented cloud media images | Small | High | new |
| `global-install-activation-loses-previous` | S3 | IV | Failed install activation can break the previously installed command | Small | High | new |
| `notifications-zero-send-marked-sent` | S3 | I | A notification can be marked sent when the backend sends zero messages | Trivial ⚡ | High | new |
| `publish-index-retries-skip-outages` | S3 | VI | Release verification skips retries during transient index failures | Small | High | new |
| `rendered-frontend-lint-publish-parity` | S3 | VIII | Publish proof omits rendered frontend lint | Small | High | new |
| `scoped-module-test-profile` | S3 | VIII | Documented scoped module test skips owned database provisioning | Small | High | new |
| `social-cache-stale-refill-after-unpublish` | S3 | II | A stale result can repopulate the social cache after unpublication | Small | High | new |
| `starter-auth-links-by-route` | S3 | I | Generated Profile links to Auth routes when Auth is absent | Small | High | new |
| `ui-client-report-json-depth` | S3 | VI | Malformed browser reports can bypass bad-input error handling | Trivial ⚡ | High | new |
| `ui-database-cache-throttle-count-race` | S3 | II | Database-cache fallback can lose client-report throttle counts | Small | High | new |
| `website-iterate-replace-gap` | S3 | IV | Failed migration promotion can destroy the prior recipient | Small | High | new |
| `forms-retention-unbounded-pk-materialization` | S3 | V | Form retention materializes its entire backlog twice | Small | Medium | new |
| `apply-drops-partial-embed-provenance` | S3 | I | Partial apply can lose the known immutable embed provenance | Small | High | new |
| `backup-restore-dry-run-mutates-claim` | S3 | I | Restore dry-run can change an active restore’s lifecycle state | Small | High | new |
| `backup-validation-overwrites-restore-claim` | S3 | II | Validation can overwrite a concurrent restore claim | Small | High | new |
| `cli-local-schema-migration-role` | S3 | VI | Native CLI migrations bypass the required privileged schema context | Small | High | new |
| `forms-reserved-honeypot-collides-with-field` | S3 | IX | A configurable form field can be mistaken for the honeypot | Small | High | new |
| `forms-submit-typed-field-validation` | S3 | I | Forms JSON submission accepts invalid values for typed fields | Small | High | new |
| `generated-docker-python-lock-optional` | S3 | VII | Generated production image can resolve dependencies without a lock | Small | High | new |
| `orgs-invite-revoke-accept-race` | S3 | II | Concurrent invitation acceptance can survive a successful revoke | Small | High | new |
| `orgs-promotion-atomicity` | S3 | IV | Org promotion can leave a partially promoted set | Small | High | new |
| `production-readiness-predeploy-cache` | S3 | VI | Readiness can pass before database-cache bootstrap completes | Small | High | new |
| `restore-retry-cannot-clear-after-unresolved-attempt` | S3 | VI | Unfinished or unresolved cross-database attempts block all recovery entries | Medium | High | carried |
| `backup-restore-overwrites-catalog-pk-collision` | S3 | I | Cross-database restore can overwrite an unrelated backup catalog row | Medium | Medium | new |
| `public-page-seo-head` | S4 | I | Several public routes bypass the declared SEO context check | Small | High | new |
| `billing-webhook-retry-error-class` | S4 | VI | Billing classifies provider outages as invalid webhook payloads | Small | High | new |
| `blog-taxonomy-navigation-head` | S4 | I | Enhanced Blog taxonomy navigation leaves old document metadata | Small | High | new |
| `cli-apply-docker-migration-phase` | S4 | VI | Apply runs migrations again after its Docker startup step migrated | Small | High | new |
| `plan-custom-config-next-command` | S4 | IX | Plan can print an apply command pointing at the wrong config | Trivial | High | new |
| `ui-report-normalizes-dropped-entries` | S4 | V | Browser reporter sanitizes each report it discards | Trivial | High | new |
| `extension-example-registration-idempotence` | S4 | I | Documented extension registration can subscribe one logical receiver twice | Trivial | High | new |
| `secret-scan-acquisition-temp-leak` | S4 | IV | Secret scanner retains its temporary download and executable | Small | High | new |
| `ui-htmx-history-vary` | S4 | I | Fragment helper omits history restore from the cache key | Trivial | High | new |
| `ui-public-cache-overwrites-no-cache` | S4 | I | Public cache helper replaces a view’s revalidation requirement | Trivial | High | new |

## Findings

### S1

No open findings.

### S2

#### Finding 19 · Apply with --no-modules still wires modules it skipped

- **ID** `apply-no-modules-wires-desired-set`.
- **Severity** S2. High × Common. Supported flag with a nonempty desired module set. Deployment reality is CLI.
- **Category** I.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/_context.py:326-351](../../quickscale_cli/src/quickscale_cli/commands/_context.py#L326).
- **Defect and evidence** The skip flag bypasses embedding; later configuration still receives the desired set and resolves adapters or writes imports for modules never installed.
- **Failure scenario** Paper trace a new project requesting auth with --no-modules through installed-wheel entry points. Validation knows the manifest, embedding skips it, and wiring cannot find an on-disk adapter.
- **Refutation** The checkout test checks embed calls only. A checkout adapter can mask the immediate failure but still leaves imports for an absent module.
- **Fix** Drive wiring from the embedded set when embedding is skipped and keep skipped modules out of applied state. **Effort** Small.
- **Verification** Test installed-wheel and source-checkout behaviors with a desired module and --no-modules. Confirm generated output boots and state excludes it.
- **Fix risk** Preserve existing modules when the flag is used against a configured project.
- **Detection signal** Adapter discovery failure or a missing module import after apply.
- **Deliberate behavior and age** The flag is documented to skip embedding.
- **Depends on** None.

#### Finding 20 · Apply can start while an interrupted update requires recovery

- **ID** `apply-update-journal-recheck`.
- **Severity** S2. High × Common. Applies to an interactive apply overlapping a failed update. Deployment reality is CLI.
- **Category** II.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/apply_command.py:290-297,386-407](../../quickscale_cli/src/quickscale_cli/commands/apply_command.py#L290), [quickscale_cli/src/quickscale_cli/commands/_context_contract.py:32-47](../../quickscale_cli/src/quickscale_cli/commands/_context_contract.py#L32), [quickscale_cli/src/quickscale_cli/commands/_context.py:714-743](../../quickscale_cli/src/quickscale_cli/commands/_context.py#L714), [quickscale_cli/src/quickscale_cli/commands/_steps.py:78-117](../../quickscale_cli/src/quickscale_cli/commands/_steps.py#L78).
- **Defect and evidence** The recovery guard runs before confirmation. Apply rechecks other state under lock but can record adoption while interrupted update recovery remains pending.
- **Failure scenario** Paper trace an adoption-only apply paused at confirmation. Update takes the shared lock, fails and leaves its journal, then releases. Apply acquires it and can record adoption over the unfinished update.
- **Refutation** The lock prevents simultaneous mutation. It does not reject the persisted journal left after release. Remove already rechecks this guard after locking.
- **Fix** Recheck the update journal under the lock before any apply writes, for both mutation entries. **Effort** Small.
- **Verification** Pause after preflight, create the journal through a test stub, and verify apply refuses without writing.
- **Fix risk** Normal reconciliation must still resume through update.
- **Detection signal** Changes staged while update-journal.yml is pending.
- **Deliberate behavior and age** No justification found.
- **Depends on** None.

#### Finding 21 · Forward restore can fail after replacing the target database

- **ID** `backup-forward-restore-leaves-target-only-tables`.
- **Severity** S2. High × Common. Supported forward restore into a database already running newer migrations. Deployment reality is backups.
- **Category** I.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/dr_engine/primitives.py:395-415](../../quickscale_core/src/quickscale_core/dr_engine/primitives.py#L395), [quickscale_core/src/quickscale_core/dr_engine/_restore.py:804-869](../../quickscale_core/src/quickscale_core/dr_engine/_restore.py#L804).
- **Defect and evidence** pg_restore --clean removes objects in the archive. A target-only relation may remain while its migration recorder entry is replaced with the older archive data.
- **Failure scenario** Paper trace a newer migration that creates a table, present on target and absent from the archive. Restore commits, then forward migration attempts to create the retained table and errors.
- **Refutation** Single-transaction pg_restore protects its own changes. Forward migration runs afterward. Existing drills introduce a migration on disk without first applying it to the target.
- **Fix** Reject this incompatible target before restore, with a precise remediation path, until target-only schema cleanup is intentionally supported. **Effort** Medium.
- **Verification** Use scratch fixture topology with a newer already-applied CREATE TABLE and verify refusal before the runner. Keep valid forward restore working.
- **Fix risk** The guard will reject a subset of in-place restore that appeared supported. Define supported schema namespaces.
- **Detection signal** Duplicate-table migration failure following a committed restore.
- **Deliberate behavior and age** Current drill misses an already-advanced migration recorder.
- **Fix files** `quickscale_core/src/quickscale_core/dr_engine/_restore.py`, `quickscale_core/src/quickscale_core/dr_engine/primitives.py`.
- **Depends on** None.

#### Finding 22 · Scheduled backup reports success after a full snapshot fails

- **ID** `backup-incomplete-capture-exits-success`.
- **Severity** S2. High × Common. Sidecar dependencies can fail during scheduled capture. Deployment reality is backups.
- **Category** VI.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/dr_engine/_capture.py:143-168,194-200](../../quickscale_core/src/quickscale_core/dr_engine/_capture.py#L143), [quickscale_core/src/quickscale_core/dr_engine/_sidecar.py:483-557](../../quickscale_core/src/quickscale_core/dr_engine/_sidecar.py#L483), [quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_create.py:20-46,76-96](../../quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_create.py#L20), [quickscale_cli/src/quickscale_cli/commands/dr_commands.py:97-106](../../quickscale_cli/src/quickscale_cli/commands/dr_commands.py#L97).
- **Defect and evidence** Sidecar failure marks the snapshot FAILED but create returns success and prints Created backup. Exit-only monitoring reads a missed full recovery point as green.
- **Failure scenario** On paper, let the PostgreSQL dump finish and the required media capture fail. Inspect the persisted snapshot status, command output and process exit path.
- **Refutation** The warning and structured snapshot status allow an attentive consumer to notice. Standard exit monitoring still receives zero. Saving the valid dump is deliberate.
- **Fix** Preserve the dump and report details, then return failure when the requested full capture is failed. **Effort** Small.
- **Verification** Command test with injected sidecar failure. Verify nonzero and retained recovery identifiers. Assert success on a READY snapshot.
- **Fix risk** Callers using success only may need to handle incomplete state explicitly.
- **Detection signal** FAILED snapshot despite zero scheduler exit and Created backup output.
- **Deliberate behavior and age** Dump-first capture is deliberate.
- **Depends on** None.

#### Finding 23 · DR execute can exit successfully after a selected surface fails

- **ID** `cli-dr-execute-failure-exit`.
- **Severity** S2. High × Common. A required selected operation can fail during a supported DR execute. Deployment reality is CLI.
- **Category** VI.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/dr_commands.py:290-312,496-519](../../quickscale_cli/src/quickscale_cli/commands/dr_commands.py#L290), [quickscale_cli/tests/commands/test_dr_commands.py:415-483](../../quickscale_cli/tests/commands/test_dr_commands.py#L415).
- **Defect and evidence** The surface runner records failures and returns a failure flag. The caller ignores the flag, persists the partial payload and exits zero in both output modes.
- **Failure scenario** On paper, let the selected database runner raise an ordinary operation error. The CLI stores the failure and prints a partial report but its exit status signals success.
- **Refutation** The durable report is intentionally useful after partial execution and the existing test actually expects zero. An operator or scheduler relying on exit status has no equivalent signal.
- **Fix** Emit and persist the same result, then return failure when a selected required surface failed. Keep intentional skips and manual steps on their declared exit behavior. **Effort** Small.
- **Verification** Inject one selected failure and assert durable partial payload, consistent human/JSON output and nonzero process status. Verify authorized skip behavior.
- **Fix risk** Automation that treated partial results as success will need to handle the new status.
- **Detection signal** Zero command exit with a stored selected surface marked failed.
- **Deliberate behavior and age** Current tests deliberately pin the return status. Coherence hand-off.
- **Depends on** None.

#### Finding 24 · Gunicorn access output bypasses generated URL redaction

- **ID** `generated-gunicorn-logs-sensitive-urls`.
- **Severity** S2. High × Common. Standard production launcher and routine traffic. Deployment reality is generated-production.
- **Category** III.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/generator/templates/start.sh.j2:141-150](../../quickscale_core/src/quickscale_core/generator/templates/start.sh.j2#L141), [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2:130-135](../../quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2#L130), [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2:320-369](../../quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2#L320).
- **Fix** Configure safe Gunicorn access fields or bind an appropriate redacting logger at the Gunicorn layer. **Effort** Small.
- Failure scenario, evidence, refutation and chain details are held in the private companion.
- **Depends on** None.

#### Finding 25 · Explicit project package names can break generation or boot

- **ID** `generated-project-package-import-collision`.
- **Severity** S2. High × Common. Common valid Python identifiers can collide with dependencies. Deployment reality is generator.
- **Category** I.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/generator/templates/manage.py.j2:27-28,54](../../quickscale_core/src/quickscale_core/generator/templates/manage.py.j2#L27), [quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py:94-127](../../quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py#L94), [quickscale_core/src/quickscale_core/schema/config_schema.py:236-243](../../quickscale_core/src/quickscale_core/schema/config_schema.py#L236), [quickscale_core/src/quickscale_core/generator/emission_mapping.py:120-132,168-195](../../quickscale_core/src/quickscale_core/generator/emission_mapping.py#L120).
- **Defect and evidence** Explicit project package validation accepts names reserved by the slug validator. The generated package can shadow a dependency such as django, preventing boot. An accepted name can also collide with scaffold-owned tests output and stop generation.
- **Failure scenario** On paper, supply the ordinary package name django along with a distinct valid project slug. Generation succeeds. Manage.py resolves the project directory before the framework package and cannot load the framework management import. The output mapper detects its own file collision late, after plan has accepted the package.
- **Refutation** The safe slug does not constrain an explicit package override. Both YAML and direct generation take independently validated package values. The mapping resolver detects file collision only after plan has already accepted the name.
- **Fix** Apply the appropriate reserved-import check wherever explicit package names enter, reusing the existing reserved-name policy where possible. **Effort** Small.
- **Verification** Assert plan and apply reject the colliding package early and continue accepting legitimate distinct import names.
- **Fix risk** Existing broken projects need a rename or regenerated scaffold. Distinguish slug-only exclusions from real import collisions.
- **Detection signal** Django management import failure on newly generated output.
- **Deliberate behavior and age** No deliberate override for framework import collisions found.
- **Fix files** `quickscale_core/src/quickscale_core/utils/file_utils.py`, `quickscale_core/src/quickscale_core/schema/config_schema.py`, `quickscale_core/src/quickscale_core/generator/generator.py`, `quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py`.
- **Depends on** None.

#### Finding 26 · Interrupting module removal bypasses rollback

- **ID** `remove-interrupt-skips-rollback`.
- **Severity** S2. High × Common. An operator can interrupt the slow dependency refresh in normal use. Deployment reality is CLI.
- **Category** IV.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/remove_command.py:558-618,721-734](../../quickscale_cli/src/quickscale_cli/commands/remove_command.py#L558).
- **Defect and evidence** Mutations run after backup, before dependency refresh, and only `Exception` triggers rollback. A keyboard interrupt bypasses that branch and temporary snapshots are cleaned up.
- **Failure scenario** Paper trace Ctrl-C while Poetry refreshes after module/state writes. KeyboardInterrupt unwinds the temporary directory and releases the lock with partial generated wiring.
- **Refutation** The outer finally releases only the lock. Earlier backups only help while still accessible.
- **Fix** Run the same rollback for KeyboardInterrupt and preserve exit 130 or existing aborted semantics. **Effort** Small.
- **Verification** Inject KeyboardInterrupt at dependency refresh. Compare all managed files and module tree with the initial state.
- **Fix risk** Preserve original errors and report separately if rollback itself fails.
- **Detection signal** Partial module configuration or missing paths after an aborted remove.
- **Deliberate behavior and age** No justification found.
- **Depends on** None.

#### Finding 27 · Interrupted module update can block its own recovery

- **ID** `update-resume-fail-closed-wedges`.
- **Severity** S2. High × Common. Interrupted update during a normal state commit. Deployment reality is CLI.
- **Category** IV.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/_module_update.py:502-515,639-640](../../quickscale_cli/src/quickscale_cli/commands/_module_update.py#L502), [quickscale_cli/src/quickscale_cli/commands/_module_update_ownership.py:512-542](../../quickscale_cli/src/quickscale_cli/commands/_module_update_ownership.py#L512).
- **Defect and evidence** The new authoritative state is saved before the journal records its output digest. Recovery treats those new bytes as unowned if interruption occurs in between.
- **Failure scenario** Paper trace a successful state save, a process stop before the corresponding journal write, then the documented resume. The state digest is neither the before digest nor any permitted after digest.
- **Refutation** Rejecting user edits is intentional. Applying that refusal to the update’s own expected state prevents its documented recovery.
- **Fix** Record and verify the exact planned state digest while the lock is held before publishing state. Keep refusing genuinely unowned bytes. **Effort** Small.
- **Verification** Interrupt between state publication and digest journaling. Resume the recorded operation and reject a control with an unrelated user edit.
- **Fix risk** Retain treatment of older journals that lack the planned digest, and avoid authorizing arbitrary changed state.
- **Detection signal** Resume refuses an unrecognized state hash immediately after an aborted update.
- **Deliberate behavior and age** Promoted from prior watchlist after identifying a concrete write boundary.
- **Depends on** None.

#### Finding 28 · Resumed first apply can attach stale Docker volumes

- **ID** `apply-resume-skips-fresh-volume-guard`.
- **Severity** S2. Critical × Rare. The project has pending initial deployment and same-name volumes already exist. Deployment reality is CLI.
- **Category** II.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/commands/_steps.py:485-491,658-686,743-764](../../quickscale_cli/src/quickscale_cli/commands/_steps.py#L485), [quickscale_cli/src/quickscale_cli/commands/_context.py:313-322,469-475](../../quickscale_cli/src/quickscale_cli/commands/_context.py#L313), [quickscale_cli/src/quickscale_cli/commands/_runtime.py:118-127](../../quickscale_cli/src/quickscale_cli/commands/_runtime.py#L118).
- **Defect and evidence** Apply persists its embedded snapshot before Docker starts. Retrying interprets it as prior installation and skips the documented first-start stale-volume guard. The same reclassification can enable local migrations on a no-Docker retry even though the initial run would skip them.
- **Failure scenario** Paper trace a first apply interrupted before late Docker approval and then rerun with old same-name Docker volumes present. The second run skips the first-start census.
- **Refutation** Existing tests simulate resume with a manually false prior-state flag. Real snapshots make it true on reload.
- **Fix** Persist first-provision intent until Docker initialization is confirmed. Retain the guard through a resume. **Effort** Medium.
- **Verification** Interrupt after snapshot write and assert retry checks stale volumes before any Compose up.
- **Fix risk** Prevent freshly created volumes during a legitimate resume from being classified as foreign.
- **Detection signal** Unexpected existing DB/media content on an initial startup.
- **Deliberate behavior and age** The runtime helper explicitly calls for protection on resume.
- **Related chain** `stale-volume-uses-directory-not-compose-project`. For prerequisites and effect see Fix order and batching.
- **Depends on** None.

#### Finding 29 · Profile saves can overwrite concurrent account security changes

- **ID** `auth-profile-stale-user-write`.
- **Severity** S2. Critical × Rare. Requires a concurrent security-sensitive account update after the profile request loaded its user. Deployment reality is generated-auth.
- **Category** III.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_modules/auth/src/quickscale_modules_auth/_profile_views.py:36-57](../../quickscale_modules/auth/src/quickscale_modules_auth/_profile_views.py#L36), [quickscale_modules/auth/src/quickscale_modules_auth/forms.py:44-60](../../quickscale_modules/auth/src/quickscale_modules_auth/forms.py#L44), [quickscale_modules/auth/src/quickscale_modules_auth/_anonymization.py:44-63](../../quickscale_modules/auth/src/quickscale_modules_auth/_anonymization.py#L44).
- **Fix** Constrain the SQL write to the permitted profile fields and recheck active account state at the write boundary. **Effort** Small.
- Failure scenario, evidence, refutation and chain details are held in the private companion.
- **Depends on** None.

#### Finding 30 · Local media restore can truncate an existing file on copy failure

- **ID** `backup-local-media-copy-clobbers-destination`.
- **Severity** S2. Critical × Rare. Local-to-local restore must fail after opening an existing target for overwrite. Deployment reality is backups.
- **Category** IV.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/dr_engine/_media.py:435-465,475-514,657-693,800-813](../../quickscale_core/src/quickscale_core/dr_engine/_media.py#L435).
- **Defect and evidence** The local branch copies directly to the live destination. The existing file is opened for writes before the full copy succeeds.
- **Failure scenario** Paper trace a local snapshot media file replacing an existing file, with storage returning a short/failing copy after the target opens. The original file is lost or truncated.
- **Refutation** The restore lease controls concurrent work and the checksum validates the source. Neither makes that write atomic. The remote-to-local branch already stages and replaces.
- **Fix** Apply the same-directory staged replacement to local files and preserve the established permission behavior. **Effort** Small.
- **Verification** Inject a normal I/O failure after writing partial staged bytes. The destination is byte-identical and staging is cleaned up.
- **Fix risk** Preserve permissions and any legitimate metadata; consider free space during staging.
- **Detection signal** A sync error coincides with a broken formerly readable media file.
- **Deliberate behavior and age** c42f6574a introduced the path and 840c0d8f6 adjusted permission handling.
- **Depends on** None.

#### Finding 31 · Retention can delete a newly pinned rollback point

- **ID** `backup-prune-races-rollback-pin`.
- **Severity** S2. Critical × Rare. The snapshot must be an expired, eligible non-newest point and the two operations must overlap. Deployment reality is backups.
- **Category** II.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/dr_engine/_prune.py:119-172](../../quickscale_core/src/quickscale_core/dr_engine/_prune.py#L119), [quickscale_core/src/quickscale_core/dr_engine/_report.py:718-752](../../quickscale_core/src/quickscale_core/dr_engine/_report.py#L718), [quickscale_modules/backups/src/quickscale_modules_backups/persistence.py:514-528](../../quickscale_modules/backups/src/quickscale_modules_backups/persistence.py#L514).
- **Defect and evidence** Prune loads pin state into memory then deletes against that stale state. A successful pin can occur between the check and deletion. Active restores also lack a fence on this path.
- **Failure scenario** Paper trace an expired unpinned snapshot through prune’s check, persist a pin, then resume the original prune. The row is marked deleted and the files are removed despite the pin confirmation.
- **Refutation** The newest-point guard applies only to other rows in this trace. Existing sequential pin tests do not coordinate the writer and prune. Restore’s advisory lock does not wrap prune.
- **Fix** Serialize pin, restore-source claims and deletion per snapshot, recheck eligibility under coordination, and refuse pins once deletion begins. **Effort** Medium.
- **Verification** Synchronize prune after its initial read and race pin or restore claim. Assert the winner determines the final eligibility.
- **Fix risk** Remote delete failure and retry must release or preserve the claim consistently.
- **Detection signal** A successful pin is followed by a DELETED row or absent archive.
- **Deliberate behavior and age** Introduced in 04d896d83 and c42f6574a.
- **Related chain** `backup-validation-overwrites-restore-claim`. For prerequisites and effect see Fix order and batching.
- **Depends on** None.

#### Finding 32 · Manual production publishing can upload stale build artifacts

- **ID** `manual-publish-stale-dist`.
- **Severity** S2. Critical × Rare. The supported manual release path and stale populated dist directories are required. Deployment reality is maintainer-release.
- **Category** VII.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [scripts/publish.sh:489-533,606-629,680-703](../../scripts/publish.sh#L489).
- **Defect and evidence** The production flow uses nonempty directories as the only evidence of artifact freshness and skips build/testing.
- **Failure scenario** Paper trace a prior build followed by a version or source change. The source-only version check passes and the publish command still receives the old distribution directory.
- **Refutation** A clean tracked tree and consistent source versions say nothing about ignored existing distribution artifacts. Package index checks happen after upload.
- **Fix** Build and test each production artifact into fresh staging, or require a checked manifest binding it to the exact commit and version. **Effort** Small.
- **Verification** Fake the publish runner with old files and changed source. Confirm the upload receives only fresh exact-version artifacts.
- **Fix risk** Manual retry support may need verified artifact reuse.
- **Detection signal** Incorrect distribution version or contents at the package index.
- **Deliberate behavior and age** Long-standing reuse behavior.
- **Related chain** `publish-artifact-index-divergence`. For prerequisites and effect see Fix order and batching.
- **Depends on** None.

#### Finding 33 · Stale-volume cleanup checks a different Docker project from startup

- **ID** `stale-volume-uses-directory-not-compose-project`.
- **Severity** S2. Critical × Rare. Explicit Compose project override, existing volumes, and ordinary operator confirmation before deletion. Deployment reality is CLI.
- **Category** IV.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_cli/src/quickscale_cli/utils/docker_utils.py:695-714](../../quickscale_cli/src/quickscale_cli/utils/docker_utils.py#L695).
- **Defect and evidence** Stale volume detection uses normalized directory name, while Compose itself honors its explicit project identity.
- **Failure scenario** Paper trace a documented explicit Compose project name and a separate stack named from the directory’s basename. Startup selects the intended project but the stale-volume dialog selects volumes under the other name.
- **Refutation** Operator consent lists candidate volumes but does not establish that the namespace belongs to this project. Volume labels are inspected using the wrong project identity.
- **Fix** Resolve effective project name once and use it for census, ownership validation and startup. **Effort** Small.
- **Verification** Mock Compose and volumes for two distinct namespaces and confirm cleanup only inspects its own namespace.
- **Fix risk** Preserve project customizations and historical volume recovery options.
- **Detection signal** Unexpected old data at startup or a deletion prompt for a separate project.
- **Deliberate behavior and age** No justification found.
- **Depends on** None.

#### Finding 34 · Website-migration verification can delete another checkout’s Compose volumes

- **ID** `website-migration-compose-project-collision`.
- **Severity** S2. Critical × Rare. A separate checkout on the same daemon with the same effective project name is required. Deployment reality is maintainer.
- **Category** IV.
- **Confidence** High. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_devtools/src/quickscale_devtools/website_migration/services.py:26-54,251-286,320-335](../../quickscale_devtools/src/quickscale_devtools/website_migration/services.py#L26), [quickscale_devtools/src/quickscale_devtools/website_migration/constants.py:482-484](../../quickscale_devtools/src/quickscale_devtools/website_migration/constants.py#L482).
- **Defect and evidence** Both pre-start and cleanup use the caller’s Compose namespace and remove its volumes. Distinct checkout paths can resolve to the same namespace.
- **Failure scenario** On a paper walk of two separate same-basename checkouts, migration verification selects the existing project name and schedules cleanup for its database and media volumes.
- **Refutation** Filesystem path, existing-recipient, and Git checks all pass for distinct directories. The generated resource prefix changes labels and explicit names. Compose resolves its project namespace independently.
- **Fix** Use a unique tool-owned Compose project per run with the same effective identity in startup, inspection and cleanup. Verify ownership before destructive cleanup. **Effort** Medium.
- **Verification** Fake Compose runner with two same-basename paths and inherited project override. Assert distinct namespaces and tool-owned cleanup.
- **Fix risk** Define how interrupted runs identify resources for recovery. Existing local stacks may have custom prefixes.
- **Detection signal** An unrelated checkout stops or starts with newly initialized volumes.
- **Deliberate behavior and age** Namespace handling predates the implementation split.
- **Depends on** None.

#### Finding 35 · Generated container builds can include local credential configuration

- **ID** `generated-build-includes-decouple-settings`.
- **Severity** S2. Critical × Rare. The documented alternate config is present and a built artifact crosses the local trust boundary. The latter is unverified. Deployment reality is generated-container.
- **Category** III.
- **Confidence** Medium. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2:33-37](../../quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2#L33), [quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2:46,82,168](../../quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2#L46).
- **Fix** Exclude recognized local secret configuration from generated build and source staging. Test artifact membership using dummy files. **Effort** Small.
- Failure scenario, evidence, refutation and chain details are held in the private companion.
- **Fix files** `quickscale_core/src/quickscale_core/generator/templates/.dockerignore.j2`, `quickscale_core/src/quickscale_core/generator/templates/.gitignore.j2`.
- **Depends on** None.

#### Finding 36 · A release retry can report success for different package-index bytes

- **ID** `publish-artifact-index-divergence`.
- **Severity** S2. Critical × Rare. Same filename and version must already exist with differing bytes, an unverified deployment condition. Deployment reality is hosted-release.
- **Category** VII.
- **Confidence** Medium. Source path and strongest plausible guard checked. Medium confidence reflects the unverified operational precondition in severity.
- **Location** [.github/workflows/publish.yml:394-435,447-480](../../.github/workflows/publish.yml#L394), [scripts/check_release_published.py:55-71,170-209](../../scripts/check_release_published.py#L55), [scripts/publish.sh:528-533](../../scripts/publish.sh#L528).
- **Defect and evidence** Skip-existing can retain earlier files, and the index check only requires some file for each version. GitHub attaches the current bundle without comparing bytes. The manual fallback also treats a first duplicate file as package success even if Poetry did not reach the remaining file.
- **Failure scenario** On paper, start with a partial upload with alternate built bytes under the same version and filenames. The retry skips those files and reports index presence, then attaches its own bundle.
- **Refutation** Tag provenance and artifact transfer protect the bytes within the current run. They do not prove already-indexed contents. Identical retries are legitimate.
- **Fix** Compare all expected filenames and SHA-256 before attaching a release, failing closed on mismatched pre-existing files. **Effort** Small.
- **Verification** Verify absent artifact and digest mismatch with stub package-index metadata. Keep exact-byte retries working.
- **Fix risk** Existing mismatches may require a new package version.
- **Detection signal** The GitHub asset digest differs from the index digest for the same filename.
- **Deliberate behavior and age** Skip-existing was added deliberately in 5d32a3ed.
- **Depends on** None.


### S3

- `analytics-request-policy-conformance` · A Forms adapter can bypass configured analytics exclusions · III · embedded-forms-API · Moderate × Common. Opt-in Forms API, analytics and an excluded actor class are configured. [quickscale_modules/forms/src/quickscale_modules_forms/views.py:133-145](../../quickscale_modules/forms/src/quickscale_modules_forms/views.py#L133), [quickscale_modules/forms/src/quickscale_modules_forms/services.py:406-436](../../quickscale_modules/forms/src/quickscale_modules_forms/services.py#L406), [quickscale_modules/analytics/src/quickscale_modules_analytics/services.py:225-238](../../quickscale_modules/analytics/src/quickscale_modules_analytics/services.py#L225). Preserve the minimal analytics policy context when adapting the request while preserving the public endpoint’s permission semantics. Coherence hand-off. **Small, High confidence.**
- `api-nested-note-object-validation` · CRM nested note actions return server errors for non-object input · I · embedded-CRM · Moderate × Common. Scoped API caller supplies a parsed body of the wrong shape. [quickscale_modules/crm/src/quickscale_modules_crm/views.py:376-382,454-460](../../quickscale_modules/crm/src/quickscale_modules_crm/views.py#L376). Both nested note actions unpack the parsed body before serializer checks. Validate object shape before adding parent context and reuse the normal validation-error response. Coherence hand-off. **Small, High confidence.**
- `apply-commits-transient-recovery-ledger` · Module embedding commits the transient apply recovery ledger · VI · CLI · Moderate × Common. Ordinary generated module apply. [quickscale_cli/src/quickscale_cli/commands/_apply_intent.py:266-279](../../quickscale_cli/src/quickscale_cli/commands/_apply_intent.py#L266), [quickscale_cli/src/quickscale_cli/commands/_embedding.py:112-119](../../quickscale_cli/src/quickscale_cli/commands/_embedding.py#L112), [quickscale_cli/src/quickscale_cli/commands/_git_ops.py:194-202](../../quickscale_cli/src/quickscale_cli/commands/_git_ops.py#L194), [quickscale_cli/src/quickscale_cli/commands/_state.py:530-539](../../quickscale_cli/src/quickscale_cli/commands/_state.py#L530). Recovery ledger exists before git add -A and is deleted only from the worktree on success. Exclude it from checkpoint staging and address already tracked journals. **Small, High confidence.**
- `backup-verification-report-rewrite-truncates-sidecar` · Verification append can erase prior report evidence · IV · backups · Moderate × Common. Interrupted writes or overlapping report appends. [quickscale_core/src/quickscale_core/dr_engine/_report.py:629-681](../../quickscale_core/src/quickscale_core/dr_engine/_report.py#L629), [quickscale_core/src/quickscale_core/dr_engine/_sidecar.py:281-301,324-349,387-389](../../quickscale_core/src/quickscale_core/dr_engine/_sidecar.py#L281). Appending rewrites canonical JSON in place and can restart from empty after a failed read. Stage then replace, serialize append and distinguish malformed from absent. **Small, High confidence.**
- `billing-dashboard-subscription-actions` · Billing dashboard subscription controls have no action · I · embedded-billing · Moderate × Common. A subscribed customer uses dashboard controls. [quickscale_modules/billing/src/quickscale_modules_billing/templates/quickscale_billing/dashboard.html:103-123](../../quickscale_modules/billing/src/quickscale_modules_billing/templates/quickscale_billing/dashboard.html#L103), [quickscale_modules/billing/src/quickscale_modules_billing/views.py:262-309](../../quickscale_modules/billing/src/quickscale_modules_billing/views.py#L262). Enabled controls have no link, form or listener. Wire them to authorized endpoint flows with existing CSRF and confirmation semantics. Coherence hand-off. **Small, High confidence.**
- `blog-upload-orphan-on-row-save` · Failed blog-media inserts can leave uploaded objects behind · IV · embedded-blog · Moderate × Common. Storage succeeds before a database write fails. [quickscale_modules/blog/src/quickscale_modules_blog/services.py:203-247](../../quickscale_modules/blog/src/quickscale_modules_blog/services.py#L203), [quickscale_modules/blog/src/quickscale_modules_blog/models.py:115-134,392-422](../../quickscale_modules/blog/src/quickscale_modules_blog/models.py#L115). FileField writes before SQL, while the outer handler only translates the exception. Compensate using the allocated storage name when insertion definitely failed. **Small, High confidence.**
- `cli-compose-target-identity` · CLI wrappers can miss a backend started by direct Compose · I · CLI · Moderate × Common. Direct Compose from a renamed generated checkout. [quickscale_cli/src/quickscale_cli/utils/project_manager.py:63-90](../../quickscale_cli/src/quickscale_cli/utils/project_manager.py#L63), [quickscale_cli/src/quickscale_cli/utils/docker_utils.py:174-185,312-325](../../quickscale_cli/src/quickscale_cli/utils/docker_utils.py#L174), [quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2:4,30,73](../../quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2#L4). Direct startup derives explicit container names from the generated slug, while CLI lookup derives them from the current basename. Resolve the actual Compose service identity. Coherence hand-off. **Small, High confidence.**
- `compose-port-dotenv-ignored` · Docker port preflight ignores the project’s .env PORT · I · CLI · Moderate × Common. Documented .env override while fallback port is busy. [quickscale_cli/src/quickscale_cli/utils/docker_utils.py:591-606](../../quickscale_cli/src/quickscale_cli/utils/docker_utils.py#L591). The generated Compose and CLI port checks resolve different inputs. Reuse the effective Compose environment and validate the port before probing. **Small, High confidence.**
- `coverage-policy-context-parity` · Hosted coverage gates miss part of the local coverage policy · VIII · hosted-CI · Moderate × Common. Coverage regressions can pass the actual hosted release path. [docs/technical/validation_policy.md:207-215](../../docs/technical/validation_policy.md#L207), [.github/workflows/ci.yml:853-880](../../.github/workflows/ci.yml#L853), [.github/workflows/publish.yml:247-271](../../.github/workflows/publish.yml#L247), [Makefile:552-576,795-834](../../Makefile#L552). Hosted flows generate reports and enforce a smaller floor than mandatory local coverage. Enforce the shared dual-floor policy before publication. Coherence hand-off. **Small, High confidence.**
- `desired-config-truncate-on-write-failure` · Saving desired config can destroy the previous file on a write failure · IV · CLI · Moderate × Common. Existing desired config and ordinary disk/write interruption. [quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py:166-177](../../quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py#L166), [quickscale_cli/src/quickscale_cli/commands/_plan_add.py:279-282](../../quickscale_cli/src/quickscale_cli/commands/_plan_add.py#L279), [quickscale_cli/src/quickscale_cli/commands/_plan_reconfigure.py:205-215](../../quickscale_cli/src/quickscale_cli/commands/_plan_reconfigure.py#L205), [quickscale_cli/src/quickscale_cli/commands/_config.py:273-297](../../quickscale_cli/src/quickscale_cli/commands/_config.py#L273). Callers write existing desired YAML directly. Use same-directory staging, preserve permissions, and confirm prior bytes survive a failed replacement. **Small, High confidence.**
- `e2e-wheel-transitive-input-trigger-gap` · Wheel E2E trigger omits inputs consumed by the build · VIII · hosted-CI · Moderate × Common. A manifest, README or packaging helper changes by itself. [.github/workflows/e2e.yml:17-76,184-218](../../.github/workflows/e2e.yml#L17), [scripts/check_gate_parity.py:154-200](../../scripts/check_gate_parity.py#L154), [scripts/build_core_wheel.sh:67-80](../../scripts/build_core_wheel.sh#L67), [scripts/sync_module_manifests.py:126-146](../../scripts/sync_module_manifests.py#L126). PR path filters and parity census omit transitive inputs. Derive trigger inventory from the actual build and test single-file changes. **Small, High confidence.**
- `forms-configurable-fields-accessible-feedback` · Configured form help and errors are unavailable from control focus · I · embedded-forms · Moderate × Common. Configured help/errors and a keyboard or assistive-technology consumer. [quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html:28-94](../../quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html#L28), [quickscale_ui/src/quickscale_ui/templatetags/_controls.py:187-384](../../quickscale_ui/src/quickscale_ui/templatetags/_controls.py#L187). Manual form rendering omits assistance/error associations and the radio branch omits help text. Bind stable IDs and applicable invalid state. Coherence hand-off. **Small, High confidence.**
- `forms-option-checkbox-single-value` · Forms presents multiple checkbox answers but saves only the first · I · embedded-forms · Moderate × Common. A configurable checkbox has multiple choices and the submitter selects more than one. [quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html:31-39](../../quickscale_modules/forms/src/quickscale_modules_forms/templates/quickscale_forms/form_page.html#L31), [quickscale_modules/forms/src/quickscale_modules_forms/views.py:431-447](../../quickscale_modules/forms/src/quickscale_modules_forms/views.py#L431). Independent checked values are presented but scalar normalization selects one silently. Match controls to scalar storage or reject multiple submitted values with clear feedback. Coherence hand-off. **Small, High confidence.**
- `generated-csp-blocks-cloud-media` · Generated CSP blocks documented cloud media images · VI · generated-production · Moderate × Common. Generated default CSP with supported external storage. [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2:95-110,152-157](../../quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2#L95), [quickscale_modules/storage/src/quickscale_modules_storage/services.py:84](../../quickscale_modules/storage/src/quickscale_modules_storage/services.py#L84). Project CSP allows self/data for images while storage generates external public URLs. Bind the exact configured media origin or require and document its explicit setting when enabling storage. **Small, High confidence.**
- `global-install-activation-loses-previous` · Failed install activation can break the previously installed command · IV · maintainer · Moderate × Common. Install base writable but shim update fails. [scripts/install_global.sh:228-240,270-286,323-330,356-365](../../scripts/install_global.sh#L228). The current symlink moves before shim update. Exit cleanup removes the pending venv leaving a dangling current link. Prepare shim first or roll back current. **Small, High confidence.**
- `notifications-zero-send-marked-sent` · A notification can be marked sent when the backend sends zero messages · I · embedded-notifications · Moderate × Common. A supported configured backend returns zero without throwing. [quickscale_modules/notifications/src/quickscale_modules_notifications/_delivery.py:83-121](../../quickscale_modules/notifications/src/quickscale_modules_notifications/_delivery.py#L83), [quickscale_modules/notifications/src/quickscale_modules_notifications/services.py:212-237](../../quickscale_modules/notifications/src/quickscale_modules_notifications/services.py#L212). The Django mailer ignores send count so dispatch persists SENT. Treat zero as delivery failure without requiring a provider ID from successful backends. **Trivial, High confidence.**
- `publish-index-retries-skip-outages` · Release verification skips retries during transient index failures · VI · hosted-release · Moderate × Common. A dependency outage or timeout after upload. [scripts/check_release_published.py:55-66,154-167,238-249](../../scripts/check_release_published.py#L55), [.github/workflows/publish.yml:417-440](../../.github/workflows/publish.yml#L417). Explicit retry handles missing versions but lets transport errors exit immediately. Classify transient errors and include them in the same bounded retry budget. **Small, High confidence.**
- `rendered-frontend-lint-publish-parity` · Publish proof omits rendered frontend lint · VIII · hosted-release · Moderate × Common. Valid TS/build output can still fail mandatory React lint rules. [.github/workflows/ci.yml:17-65](../../.github/workflows/ci.yml#L17), [.github/workflows/publish.yml:186-188](../../.github/workflows/publish.yml#L186), [scripts/frontend_proof.sh:80-89](../../scripts/frontend_proof.sh#L80). Release proof runs type/build and skips the rendered ESLint phase used by hosted CI. Reuse the emitted frontend lint proof on publish. Coherence hand-off. **Small, High confidence.**
- `scoped-module-test-profile` · Documented scoped module test skips owned database provisioning · VIII · maintainer · Moderate × Common. A developer uses scoped make test without an ambient PostgreSQL instance. [Makefile:520-548,591-615](../../Makefile#L520), [quickscale_core/src/quickscale_core/testing/settings.py:70-77](../../quickscale_core/src/quickscale_core/testing/settings.py#L70). The selected test branch bypasses the supported owned PostgreSQL lease. Delegate DB-backed module scopes to integration provisioning while keeping pure focused tests lightweight. Coherence hand-off. **Small, High confidence.**
- `social-cache-stale-refill-after-unpublish` · A stale result can repopulate the social cache after unpublication · II · embedded-social · Moderate × Common. A read crosses the invalidation boundary during normal concurrency. [quickscale_modules/social/src/quickscale_modules_social/services.py:370-463](../../quickscale_modules/social/src/quickscale_modules_social/services.py#L370), [quickscale_modules/social/src/quickscale_modules_social/models.py:157-176](../../quickscale_modules/social/src/quickscale_modules_social/models.py#L157). The scoped cache can be filled from an old query after on-commit invalidation. Bind fills to the generation observed before querying. **Small, High confidence.**
- `starter-auth-links-by-route` · Generated Profile links to Auth routes when Auth is absent · I · generated-app · Moderate × Common. Supported projects without optional auth browse the starter Profile. [quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/profile.html.j2:16-74](../../quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/templates/profile.html.j2#L16), [quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2:64-82](../../quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2#L64), [quickscale_modules/auth/module.yml:100-108](../../quickscale_modules/auth/module.yml#L100). Six rendered controls hard-code optional routes. Gate named route resolution on enabled capability and verify both generator variants. Coherence hand-off. **Small, High confidence.**
- `ui-client-report-json-depth` · Malformed browser reports can bypass bad-input error handling · VI · generated-production · Moderate × Common. Public report parsing handles ordinary invalid JSON but not every decoder failure. [quickscale_ui/src/quickscale_ui/reporting.py:134-174](../../quickscale_ui/src/quickscale_ui/reporting.py#L134), [quickscale_ui/src/quickscale_ui/urls.py:12](../../quickscale_ui/src/quickscale_ui/urls.py#L12). Handle bounded parser failures as client errors and enforce supported JSON structure before logging. **Trivial, High confidence.**
- `ui-database-cache-throttle-count-race` · Database-cache fallback can lose client-report throttle counts · II · generated-production · Moderate × Common. Supported no-Redis fallback with concurrent requests. [quickscale_ui/src/quickscale_ui/reporting.py:354-364](../../quickscale_ui/src/quickscale_ui/reporting.py#L354), [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2:253-282](../../quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2#L253). Use an atomic counter for the shipped fallback or enforce a backend providing the required increment semantics. Django documents that cache increments are atomic only on supporting backends. **Small, High confidence.**
- `website-iterate-replace-gap` · Failed migration promotion can destroy the prior recipient · IV · maintainer · Moderate × Common. Recipient is documented as throwaway, but promotion can fail as normal I/O. [quickscale_devtools/src/quickscale_devtools/website_migration/regeneration.py:381-409](../../quickscale_devtools/src/quickscale_devtools/website_migration/regeneration.py#L381), [quickscale_devtools/src/quickscale_devtools/website_migration/execution.py:662-669](../../quickscale_devtools/src/quickscale_devtools/website_migration/execution.py#L662). Old recipient is removed in a separate step before promotion. Move it aside until same-parent staged promotion succeeds and recover it on errors. **Small, High confidence.**
- `forms-retention-unbounded-pk-materialization` · Form retention materializes its entire backlog twice · V · embedded-forms · Moderate × Common. Job impact depends on eligible backlog size. [quickscale_modules/forms/src/quickscale_modules_forms/management/commands/_retention.py:41-101](../../quickscale_modules/forms/src/quickscale_modules_forms/management/commands/_retention.py#L41). Both dry run and actual job load every matching PK into memory. Actual update sends the same list back. Count or update the original scoped predicate, or use bounded batches. **Small, Medium confidence.**
- `apply-drops-partial-embed-provenance` · Partial apply can lose the known immutable embed provenance · I · CLI · High × Rare. A later module fails after an earlier success and tracking is later repaired. [quickscale_cli/src/quickscale_cli/commands/_embedding.py:130-139](../../quickscale_cli/src/quickscale_cli/commands/_embedding.py#L130), [quickscale_cli/src/quickscale_cli/commands/_context.py:119-145](../../quickscale_cli/src/quickscale_cli/commands/_context.py#L119). The failure adapter drops provenance the core recorded. Later repair can substitute the mutable branch tip. Forward the partial provenance and recover old incomplete state only from verified local evidence. **Small, High confidence.**
- `backup-restore-dry-run-mutates-claim` · Restore dry-run can change an active restore’s lifecycle state · I · backups · High × Rare. A dry-run must select an already claimed artifact. [quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py:69-120,202-231](../../quickscale_modules/backups/src/quickscale_modules_backups/management/commands/quickscale_backups_restore.py#L69). Command start and failure hooks run even when core returns before destructive work. Gate both lifecycle hooks on dispatch ownership and exclude dry-run. **Small, High confidence.**
- `backup-validation-overwrites-restore-claim` · Validation can overwrite a concurrent restore claim · II · backups · High × Rare. Operator validation and restore dispatch must overlap. [quickscale_core/src/quickscale_core/dr_engine/_report.py:689-714](../../quickscale_core/src/quickscale_core/dr_engine/_report.py#L689), [quickscale_modules/backups/src/quickscale_modules_backups/services.py:290-319](../../quickscale_modules/backups/src/quickscale_modules_backups/services.py#L290). Validation performs a delayed unconditional state write. The database lease serializes restore execution but cannot preserve admin dispatch ownership. Use a conditional lifecycle write and check its result. **Small, High confidence.**
- `cli-local-schema-migration-role` · Native CLI migrations bypass the required privileged schema context · VI · CLI · High × Rare. Supported local orgs deployment with the split runtime role and native migration path. [quickscale_cli/src/quickscale_cli/commands/_runtime.py:62-69](../../quickscale_cli/src/quickscale_cli/commands/_runtime.py#L62), [quickscale_cli/src/quickscale_cli/commands/development_commands.py:528-539](../../quickscale_cli/src/quickscale_cli/commands/development_commands.py#L528), [quickscale_modules/orgs/src/quickscale_modules_orgs/checks.py:148-181,218-249](../../quickscale_modules/orgs/src/quickscale_modules_orgs/checks.py#L148). Native migrations inherit the runtime connection and can hit eager guard or DDL permission failure. Reuse the existing scoped privileged context. Coherence hand-off. **Small, High confidence.**
- `forms-reserved-honeypot-collides-with-field` · A configurable form field can be mistaken for the honeypot · IX · embedded-forms · High × Rare. Spam protection must be enabled and an author chooses a conflicting name. [quickscale_modules/forms/src/quickscale_modules_forms/models.py:104-132](../../quickscale_modules/forms/src/quickscale_modules_forms/models.py#L104), [quickscale_modules/forms/src/quickscale_modules_forms/services.py:192-245](../../quickscale_modules/forms/src/quickscale_modules_forms/services.py#L192), [quickscale_modules/forms/src/quickscale_modules_forms/serializers.py:54-79](../../quickscale_modules/forms/src/quickscale_modules_forms/serializers.py#L54). Admin permits this field name but legitimate populated submissions are silently marked as spam. Reserve the internal field name and handle existing definitions. **Small, High confidence.**
- `forms-submit-typed-field-validation` · Forms JSON submission accepts invalid values for typed fields · I · embedded-forms-API · High × Rare. The generated project must enable the opt-in JSON API and define typed fields. [quickscale_modules/forms/src/quickscale_modules_forms/models.py:86-97](../../quickscale_modules/forms/src/quickscale_modules_forms/models.py#L86), [quickscale_modules/forms/src/quickscale_modules_forms/services.py:180-199,501-541](../../quickscale_modules/forms/src/quickscale_modules_forms/services.py#L180), [quickscale_modules/forms/src/quickscale_modules_forms/views.py:133-183](../../quickscale_modules/forms/src/quickscale_modules_forms/views.py#L133). The server checks choices and email but leaves number, date and URL to browser controls. Add type-specific checks to the common service and preserve stored string representation. **Small, High confidence.**
- `generated-docker-python-lock-optional` · Generated production image can resolve dependencies without a lock · VII · generated-container · High × Rare. A supported direct build uses a checkout without poetry.lock. [quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2:75-101](../../quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2#L75), [quickscale_core/src/quickscale_core/generator/generator.py:469-502](../../quickscale_core/src/quickscale_core/generator/generator.py#L469), [quickscale_cli/src/quickscale_cli/commands/_deploy_steps.py:75-110](../../quickscale_cli/src/quickscale_cli/commands/_deploy_steps.py#L75). The Dockerfile allows missing lock and Poetry resolves at build time; normal apply lock creation only covers that path. Require the lock for production builds. Architecture red-flag hand-off. **Small, High confidence.**
- `orgs-invite-revoke-accept-race` · Concurrent invitation acceptance can survive a successful revoke · II · generated-SaaS · High × Rare. Two different roles act on the same invitation concurrently. [quickscale_modules/orgs/src/quickscale_modules_orgs/services.py:599-611,625-662](../../quickscale_modules/orgs/src/quickscale_modules_orgs/services.py#L599), [quickscale_modules/orgs/src/quickscale_modules_orgs/_api_views.py:262-281](../../quickscale_modules/orgs/src/quickscale_modules_orgs/_api_views.py#L262). Revoke reads pending status before issuing a primary-key delete; acceptance locks and commits the membership meanwhile. Lock and recheck the same invitation in revoke. **Small, High confidence.**
- `orgs-promotion-atomicity` · Org promotion can leave a partially promoted set · IV · embedded-orgs · High × Rare. A later organization hits a data constraint or ordinary I/O failure after earlier writes. [quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_promote_to_saas.py:123-157](../../quickscale_modules/orgs/src/quickscale_modules_orgs/management/commands/quickscale_orgs_promote_to_saas.py#L123). The command saves each slug in autocommit before validating or writing later objects. Use a bounded transaction for the set and test a late failure. Coherence hand-off. **Small, High confidence.**
- `production-readiness-predeploy-cache` · Readiness can pass before database-cache bootstrap completes · VI · generated-production · High × Rare. Current migrations, Redis unset and skipped cache bootstrap are required. [quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2:43-61](../../quickscale_core/src/quickscale_core/generator/templates/project_name/urls.py.j2#L43), [quickscale_core/src/quickscale_core/generator/templates/predeploy.sh.j2:51-70](../../quickscale_core/src/quickscale_core/generator/templates/predeploy.sh.j2#L51), [quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2:253-282](../../quickscale_core/src/quickscale_core/generator/templates/project_name/settings/production.py.j2#L253). Ready probes migrations even when required DatabaseCache storage is absent. Managed predeploy failure blocks normal Railway promotion. Check the effective backend’s bootstrap condition in readiness. Coherence hand-off. **Small, High confidence.**
- `restore-retry-cannot-clear-after-unresolved-attempt` · Unfinished or unresolved cross-database attempts block all recovery entries · VI · backups · High × Rare. A process dies mid-restore or a cross-database attempt finishes unresolved. [quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_lease.py:89-131,230-267](../../quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_lease.py#L89), [quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_reconciliation.py:193-235,644-699](../../quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_reconciliation.py#L193), [quickscale_core/src/quickscale_core/dr_engine/_restore.py:734-751](../../quickscale_core/src/quickscale_core/dr_engine/_restore.py#L734). SA473 closes the finished in-place retry. If the prior process dies or a cross-database verification fails after commit, neither a retry nor the reconciliation clear can unblock serving. The current cross-database error still directs operators to retry. Preserve fail-closed behavior, give accurate operator guidance immediately and add a verified resolution path using evidence of stopped runners and source history. A generalized source-binding protocol belongs in the architectural follow-up. **Medium, High confidence.**
- `backup-restore-overwrites-catalog-pk-collision` · Cross-database restore can overwrite an unrelated backup catalog row · I · backups · Critical × Unlikely. Requires artifact-backed cross-database restoration and a divergent/rekeyed catalog overlap; standard file-backed restore bypasses this path. [quickscale_modules/backups/src/quickscale_modules_backups/persistence.py:309-325,353-445](../../quickscale_modules/backups/src/quickscale_modules_backups/persistence.py#L309), [quickscale_core/src/quickscale_core/dr_engine/_restore.py:605-611,804-815](../../quickscale_core/src/quickscale_core/dr_engine/_restore.py#L605). Post-restore catalog reconstruction selects solely by primary key and rewrites the matching row. Restored databases can contain a different row with that ID. A linked collision can instead roll back metadata reconstruction after data restore has committed. Match stable provenance and allocate a new ID on mismatch. **Medium, Medium confidence.**

### S4

- `public-page-seo-head` · Several public routes bypass the declared SEO context check · I · generated-app · Low × Direct. Ordinary renders on documented public routes. [quickscale_core/src/quickscale_core/generator/templates/project_name/views.py.j2:13-18](../../quickscale_core/src/quickscale_core/generator/templates/project_name/views.py.j2#L13), [quickscale_modules/billing/src/quickscale_modules_billing/views.py:443-476](../../quickscale_modules/billing/src/quickscale_modules_billing/views.py#L443), [quickscale_modules/forms/src/quickscale_modules_forms/views.py:505-534](../../quickscale_modules/forms/src/quickscale_modules_forms/views.py#L505), [quickscale_modules/social/src/quickscale_modules_social/views.py:46-67](../../quickscale_modules/social/src/quickscale_modules_social/views.py#L46). When route context omits seo, the shell bypasses the helper and its debug guard. Supply explicit route metadata or noindex classification. Coherence hand-off. **Small, High confidence.**
- `billing-webhook-retry-error-class` · Billing classifies provider outages as invalid webhook payloads · VI · embedded-billing · Low × Common. Valid event processing hits an ordinary provider lookup error. [quickscale_modules/billing/src/quickscale_modules_billing/_subscription_events.py:311-319](../../quickscale_modules/billing/src/quickscale_modules_billing/_subscription_events.py#L311), [quickscale_modules/billing/src/quickscale_modules_billing/_webhooks.py:127-140](../../quickscale_modules/billing/src/quickscale_modules_billing/_webhooks.py#L127), [quickscale_modules/billing/src/quickscale_modules_billing/exceptions.py:110-114](../../quickscale_modules/billing/src/quickscale_modules_billing/exceptions.py#L110). Distinguish retryable processing errors from malformed input. Stripe still retries unsuccessful deliveries, so the verified consequence is incorrect failure classification. Coherence hand-off. **Small, High confidence.**
- `blog-taxonomy-navigation-head` · Enhanced Blog taxonomy navigation leaves old document metadata · I · embedded-blog · Low × Common. Ordinary htmx tag navigation. [quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/_post_card.html:12-24](../../quickscale_modules/blog/src/quickscale_modules_blog/templates/quickscale_blog/_post_card.html#L12), [quickscale_modules/blog/src/quickscale_modules_blog/views.py:325-350,522-528](../../quickscale_modules/blog/src/quickscale_modules_blog/views.py#L325). Tag navigation pushes URL and updates results without updating title/canonical. Synchronize document metadata or use native navigation where page identity changes. Coherence hand-off. **Small, High confidence.**
- `cli-apply-docker-migration-phase` · Apply runs migrations again after its Docker startup step migrated · VI · CLI · Low × Common. Docker-enabled apply takes both steps. [quickscale_cli/src/quickscale_cli/commands/_runtime.py:210-249](../../quickscale_cli/src/quickscale_cli/commands/_runtime.py#L210), [quickscale_cli/src/quickscale_cli/commands/development_commands.py:406-424](../../quickscale_cli/src/quickscale_cli/commands/development_commands.py#L406), [quickscale_cli/src/quickscale_cli/commands/_steps.py:526-535](../../quickscale_cli/src/quickscale_cli/commands/_steps.py#L526). Apply invokes standalone startup and then explicit migration. Isolate the apply startup path or checkpoint the completed migration once. Coherence hand-off. **Small, High confidence.**
- `plan-custom-config-next-command` · Plan can print an apply command pointing at the wrong config · IX · CLI · Low × Common. [quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py:139-143,174-177,285-290](../../quickscale_cli/src/quickscale_cli/commands/_plan_new_project.py#L139). The success branch compares only the parent basename. Produce instructions using the actual saved path and quote it. **Trivial, High confidence.**
- `ui-report-normalizes-dropped-entries` · Browser reporter sanitizes each report it discards · V · generated-production · Low × Common. Request-byte and report-count ceilings already limit impact. [quickscale_ui/src/quickscale_ui/reporting.py:170-183,198-206](../../quickscale_ui/src/quickscale_ui/reporting.py#L170). Validate batch shape and count dropped entries without allocating normalized output above the log cap. **Trivial, High confidence.**
- `extension-example-registration-idempotence` · Documented extension registration can subscribe one logical receiver twice · I · host-extension · Low × Rare. A host uses the optional example and calls registration again. [examples/client_extensions/backend_extensions.py:23-36](../../examples/client_extensions/backend_extensions.py#L23), [examples/client_extensions/apps.py:4-23](../../examples/client_extensions/apps.py#L4). Each registration creates a new receiver. Use a stable dispatch UID. Coherence hand-off. **Trivial, High confidence.**
- `secret-scan-acquisition-temp-leak` · Secret scanner retains its temporary download and executable · IV · maintainer · Moderate × Rare. Local acquisition fallback without managed system cleanup. [scripts/check_secret_scanning.py:158-185,401-436](../../scripts/check_secret_scanning.py#L158). A roughly 30 MB temporary directory survives each acquisition path. Use caller-owned cleanup around acquisition and both scans. **Small, High confidence.**
- `ui-htmx-history-vary` · Fragment helper omits history restore from the cache key · I · embedded-UI · Moderate × Rare. A host using the exported helper must also cache htmx responses. [quickscale_ui/src/quickscale_ui/htmx.py:61-90](../../quickscale_ui/src/quickscale_ui/htmx.py#L61). Full page and fragment can share HX-Request. Include HX-History-Restore-Request in Vary for responses using this branch. **Trivial, High confidence.**
- `ui-public-cache-overwrites-no-cache` · Public cache helper replaces a view’s revalidation requirement · I · embedded-UI · Moderate × Rare. Opt-in host use and explicit revalidation header are required. [quickscale_ui/src/quickscale_ui/cache.py:139-165](../../quickscale_ui/src/quickscale_ui/cache.py#L139). Preserve an explicit no-cache policy before adding default freshness and stale-serving directives. **Trivial, High confidence.**

## Safeguard matrix

“Unverified” identifies evidence outside the source reviewed. “N/A” identifies a control that does not apply to that path.

| Population | Identity and scope | Validation, encoding and resource caps | Atomicity, replay and lifecycle | Failure reporting and external controls |
| --- | --- | --- | --- | --- |
| Generated public UI and content | Anonymous routes, published filters, tenant-scoped managers where required, marked public-cache defaults exclude session-bearing requests | Framework escaping, htmx header representation, application CSP and file guards. `ui-htmx-history-vary`, `ui-public-cache-overwrites-no-cache`, `generated-csp-blocks-cloud-media` | Read-only pages, N/A idempotency. Social post-commit cache invalidation still vulnerable to stale refill | Global browser error handler. CDN/edge limits and purge settings unverified |
| Generated report endpoint | Intentionally anonymous, per-user/IP key, CSRF exemption for browser reports | Accepted types, byte cap, field allowlist and output redaction. `ui-client-report-json-depth`, `ui-database-cache-throttle-count-race` | No persisted business mutation, N/A transaction. Cache counter semantics depend on backend | 204/no-store, 400/413/415/429, bounded warning count. Edge firewall/log retention unverified |
| Auth, orgs and scoped module pages/API | Django auth/allauth, session membership and view/API role checks. Scope managers/RLS where present | Framework forms/serializers and CSRF middleware for cookie writes, `forms-submit-typed-field-validation` | Row locks on invitation accept and tenant mutations, `orgs-invite-revoke-accept-race`, `auth-profile-stale-user-write`. Revocation uses account disable/password scrub and session cleanup | User-visible responses and operator logs; host-specific sessions, audit retention, upstream rate limits unverified |
| Billing and notification webhooks | State-changing calls authenticate provider via raw-body signature, notification provider verifies timestamp | Signature before processing and scoped object resolution. Host body/rate limits unverified | Stripe event key, event lock and business guards. Notification event uniqueness and status ranking | Provider-specific success/error mapping sampled. Secret injection and production provider guarantees unverified |
| Outbound Stripe, email, storage & release | App configuration/credentials; HTTPS where endpoint takes provider default. Custom endpoints or CA policy unverified | TTLs/config/transport settings examined where relevant; overall deadlines unverified for backup/provider | Stripe domain keys in reviewed paths. Notification dispatch outcome remains uncertain, `publish-index-retries-skip-outages` | Provider structured responses and release outputs. External availability, retries and TLS policy unverified |
| Backup/restore and retention jobs | Staff/admin permissions or command operator, source and target identity and role guards | Format, checksum, path/symlink, migration and archive checks. Allocated storage job capacity unverified | Capture lock, restore/purge advisory lease and finalizer session checks. `backup-prune-races-rollback-pin`, `backup-validation-overwrites-restore-claim`, `backup-restore-overwrites-catalog-pk-collision`, `backup-local-media-copy-clobbers-destination` | `backup-incomplete-capture-exits-success`, `cli-dr-execute-failure-exit`; logs and durable attempt markers. Key custody and recovery objective unverified |
| Module install, apply/remove/update and devtools | Local operator and project directory guards, advisory lock and journal, module ref identities | Manifest and path checks, generated ownership, scoped reads/writes sampled; `stale-volume-uses-directory-not-compose-project`, `generated-project-package-import-collision` | Update recovery and checkpoint logic. Apply, interruption, provenance and migration promotion gaps | Confirmation/plan modes and exit errors. Host Git/Docker state and hard-kill recovery unverified |
| Build and release | Tag-selected checkout, least job-token permissions, PyPI OIDC, Git remote/seal checks | Gates, package formats and input census. `publish-artifact-index-divergence`, `manual-publish-stale-dist` | Tag immutability and skip-existing by workflow; agreed index/attachment bytes unverified | Codecov/TestPyPI advisory by policy. Repository and environment protection settings unverified |
| Sensitive copies and exports | Django scoped export/admin controls, backup permissions; potentially sensitive build and log sinks | Form export formula neutralization, template redaction. See public security titles | Sampled auth physical purge, org deletion and restore barriers. Legal/organizational retention commitments unverified | App log policy in source. Operator logging, encryption/key access, object versioning and archive purge unverified |

## Fix order and batching

1. Address destructive namespace and recovery hazards first. CLI and website migration should share verified Compose identity semantics. Sequence retention fencing before expanding restore/prune concurrency. Validate in-place schema eligibility before making forward restore changes.
2. Ship local durability repairs with their failure-path tests. Backup media replacement and report publication share staging semantics but have separate metadata boundaries. Apply journal, retry classification, checkpoint provenance and removal rollback touch overlapping orchestration and should be sequenced.
3. Land exact artifact version/filename/digest verification before enlarging manual or hosted retry behavior. E2E input controls and transient index retries can proceed independently.
4. Apply the security fixes as scoped defensive patches. Public generated settings and output exclusions can proceed independently of account mutation scoping. Verify emitted output plus installed-wheel behavior after generator and CLI changes.
5. Address the remaining bounded module/UI correctness and operator-observability findings independently unless they touch a shared file.

## Per-subsystem verdicts

- **CLI and module wiring.** Entry commands and authoritative state, locks, recovery and runtime preflight traced. Findings cover update journal, resume, remove, provenance, Docker identity and install behavior.
- **Generator and generated runtime.** Output emission, startup, settings, Compose/Docker, Railway and frontend shell traced. Findings cover package identity, telemetry, document/build policy and media configuration.
- **Django modules.** All sibling routes and runtime configuration signatures sampled. Deeper reads in auth, orgs, billing, notifications, forms, blog and social support module and tenant lifecycle findings. Analytics, CRM, listings and storage had targeted checks and no independently qualified standalone defect in the sampled paths.
- **Backups and core recovery.** Capture, validation, retention, restore, report/sidecars and media replacements produced recovery consistency findings.
- **UI kit.** Entry routes, report sink, htmx/CSRF, cache/markup and JS behavior were traced and sampled. Findings cover cache semantics and bounded reporting.
- **CI/releases/devtools.** Tagged publish and manual build selection, artifact-index verification, wheel build input coverage, migration workspace/Compose verification and activation produced findings. Full conformance-tool internals and dependency advisory applicability remain sampled.

## Clean sweeps and rejected candidates

- Stock auth login validates the return target. The HTMX helper adds it as a query value rather than making it the redirect destination.
- Template attribute values are escaped after name validation. JSON-LD escapes markup delimiters and frontend failure labels use textContent.
- Multi-org invitation admission is deliberate independently of self-service org creation policy. The invitation row’s inviter relation is non-null, refuting a suspected nullable JOIN lock issue.
- Stripe reconciliation uses provider pagination. Scoped credit operations use row locking and Stripe transport replay checks. Forms CSV neutralizes spreadsheet formula prefixes.
- Backup direct dry-run stops core execution before destructive steps. Its command-level lifecycle writes are the distinct defect. Restore finalizer lease-session validation survived source tracing.
- Explicitly marked htmx public-cache helper paths stay private. History restore cache-key finding applies to a host that caches other fragment-helper responses.
- Root Zizmor scanner results below enforced thresholds did not establish a lower-privilege path to release context. GitHub tag executor controls remained outside local evidence. Gitleaks reported no unexplained candidate on the defined scan scope.

## Structural smells

- Account deletion decodes all unexpired DB sessions inside its mutation boundary. Direct per-user deletion needs a documented indexed ownership representation or a change to the timing guarantee.
- Notification dispatch may roll back persisted status after an external provider accepts mail. Durable same-recipient exactly-once delivery needs agreement with the provider on operation identity and recovery.

## Tooling gaps

- Generate E2E watched paths from the complete first-party wheel input inventory and add one negative parity fixture per input group. See `e2e-wheel-transitive-input-trigger-gap`.
- Add a scratch fault matrix for backup and CLI interruption at every write and dispatch boundary, including retained-state assertions for media, report output, journal and first-start state.
- Exercise fallback and optional settings in rendered-project checks with fake dependencies. Include no-Redis cache, external media origin, alternate credential config and strict access-log fields.
- Compare exact distribution files and SHA-256 across the staged bundle, package index and GitHub release. Filename/version presence alone cannot establish publication consistency.

## Questions that would change severity

1. Do operators run the manual PyPI fallback or upload builds before rerunning the tag workflow? Usage and retained workspaces affect the two release artifact findings.
2. Can images built with supported local settings files cross the developer host boundary, and what log retention or access governs production access output? These affect generated secret configuration and access log severity.
3. Is the standard target for forward restore a previously migrated database, and are existing data/media volumes disposable in the migration workspace? These affect forward restore and Compose collision severity.
4. What production report rate limits, ordinary worker capacity and Redis coverage are deployed? These affect fallback counter and malformed-report impact.

## Watchlist and accepted trade-offs

| ID | Status | Concern | Revisit trigger | This pass |
| --- | --- | --- | --- | --- |
| `account-deletion-hook-exception-text` | watchlist | Raw extension failure text can reach the deletion status. A relevant host hook is supported. No concrete sensitive error from that host was supplied. | A documented hook sends a sensitive blocking message to the user-facing path. | Carried, trigger not established. The documented extension mechanism is present and blocking exception text can reach HTML. Concrete sensitive host error content remains unverified. |
| `apply-yes-auto-confirms-destructive-remote` | watchlist | `--yes` takes destructive defaults | automation expecting only non-destructive prompts | Carried, trigger not established. CLI finalization and runtime approval defaults remain documented. No benign-only automation was observed. |
| `auth-account-deletion-no-reauth` | watchlist | deletion needs no re-authentication | the threat model requires it | Carried, trigger not established. Stock auth requires logged-in POST and CSRF. No changed reauthentication policy. |
| `auth-email-verification-none` | watchlist | no email verification | a capability granted on an email match | Carried, trigger not established. Default remains none. Invitation also depends on mailed token and account removal uses separately verified recipient identity. |
| `backup-restore-dead-runner-fencing` | watchlist | A dead and a live disconnected runner can both be represented by an unfinished attempt. `_restore_reconciliation.py:193–235` leaves them blocked. | A supported fenced runner or externally provable process-termination step establishes safe resolution. | New watchlist. Reconciliation refuses unfinished rows while the runner lacks fencing. Promote on a documented safe proof of termination or supported fencing control. |
| `backups-artifact-path-trust` | watchlist | trusts a restored row's paths; `source_purge_history` in an artifact row now drives the re-apply, and malformed capture keys on the report path degrade to legacy in-place | a crafted row reaches the admin | Carried, trigger not established. Trusted matching upload gate remains. No lower-privilege path to persisted paths demonstrated. |
| `backups-upload-restore-by-model-permission` | watchlist | upload restore by model permission plus env gate | permission granted to non-superuser staff | Carried, trigger not established. Backup admin still requires model permission, an enabled gate and matching trusted archive. No delegation evidence. |
| `bandit-file-keyed-suppression-absorbs-new-findings` | watchlist | a file-scope suppression absorbs every future hit of its test ID in six kit files | a new `mark_safe` in a suppressed file | Carried, trigger not established. File-scoped adjudication remains. No new suppressible site in the delta. |
| `billing-provider-erasure` | watchlist | no provider-side erasure | a policy requires it | Carried, trigger not established. Billing handles provider cancellation and local scrub. No recorded policy requires provider-side deletion. |
| `billing-refunds-disputes` | watchlist | refund and dispute events ignored | they enter the contract | Carried, trigger not established. Billing dispatch still excludes these events. No declared new refund/dispute contract. |
| `billing-webhook-payload-retention` | watchlist | full PII in webhook payloads | a retention policy | Carried, trigger not established. Billing stores verified payload and can scrub selected fields. No retention policy requiring a shorter window surfaced. |
| `core-e2e-poetry-cache-install-candidates` | watchlist | Poetry install-candidates failure | recurrence | Carried, trigger not established. Hosted cache and worker isolation controls remain. No renewed candidate-resolution failure. |
| `crm-stage-seed-lost-on-commit-failure` | watchlist | the stage seed is lost if `on_commit` fails | an org without stages | Carried, trigger not established. Stage bootstrap is still an idempotent on-commit callback. No stage-less organization was observed. |
| `deploy-existing-settings-module-never-corrected` | watchlist | deploy keeps an existing settings module | an old service fails to boot | Carried, trigger not established. Railway service config deliberately preserves the existing value and validates presence only. No affected service boot failure supplied. |
| `development-workflow-intermittent-root-500` | watchlist | unreproduced root 500 | recurrence with a traceback | Carried, trigger not established. No recurrence with traceback. Existing development workflow test remains in scope. |
| `dr-advisory-lock-loss-unfenced` | watchlist | the lock session can drop while `pg_restore` or replay writes on other connections continue | a connection drop mid-restore while a purge starts | Carried, trigger not established. SA479 fences marker/finalization. External runner/replay boundaries are separate sessions; no observed overlap after lease loss. |
| `dr-advisory-lock-zombie-session` | watchlist | a dead holder keeps the lock until the server's TCP timeout; no keepalive or diagnostics | a host loss during an operation | Carried, trigger not established. Configured direct connection still lacks a dedicated operator deadline. No observed host-loss hold. |
| `dr-routed-media-sync-target-url-fallback` | watchlist | with no target URL, a routed media sync uses the source's lock and history (documented refusal on Railway's private URL) | a supported route with no target URL | Carried, trigger not established. Source fallback survives if recognized target DB vars are all absent. Audited serving-only configuration has plausible runtime path, but supported routed deployment/backup credentials contract and reachable target DB remain unverified. |
| `gate-recipes-not-roster-derived` | watchlist | Make keeps one recipe block per section, unchecked against the roster; SA429/SA430 did not close it | a sixth workspace package | Carried, trigger not established. Five workspace sections remain. No additional supported package introduced. |
| `journal-import-legacy-reader-untested` | watchlist | SA444b deleted the reader's fail-closed tests; an empty journal directory imports 0 and reports success | any install with a pre-release v90 journal | Carried, trigger not established. Legacy import compatibility remains. No supported pre-release journal installation was evidenced. |
| `kit-csrf-meta-render-time-decision` | watchlist | the CSRF meta is decided at render time (fails safe) | a marked view with an htmx action outside a form | Carried, trigger not established. Shell suppresses the CSRF meta when a marked response may be public. No shipped marked out-of-form unsafe interaction found. |
| `log-redaction-email-regex-quadratic` | watchlist | quadratic redaction (re-measured, unchanged); SA432 added no log site | tens of KB of request-controlled text logged | Carried, trigger not established. Bounded browser reporting remains. No newly verified generated request-controlled log call satisfying this watchlist trigger. |
| `logging-redaction-gate-shape-only` | watchlist | the SA432 check proves a filter *named* "redaction" and passes a no-op class or `from .x import LOGGING`; a `local.py` that inherits `LOGGING` reads as missing (a fail-closed wedge) | a project handler defined in an unprovable form | Carried, trigger not established. Adoption checker still uses static shapes. No concrete project with unprovable effective handler in current evidence. Gunicorn sink is a separate finding. |
| `media-storage-orphans` | watchlist | direct row deletion orphans objects; a re-apply for orgs the archive already omits runs no media pass | an erasure obligation | Carried, trigger not established. Deletion/replay path and policy unchanged. Upload compensation has a different trigger and is reported separately. |
| `media-sync-secrets-on-argv` | watchlist | Low-level deprecated bridge and preview expose arguments more broadly than the routed stdin call. | Shared host or runner invokes deprecated direct bridge or persists preview. | Carried, trigger not established. Standard routed CLI uses stdin. Deprecated direct bridge and its preview remain; shared-host use unverified. |
| `notifications-pre-signature-db-read` | watchlist | settings read before the signature check | sustained abusive traffic | Carried, trigger not established. Settings load can still precede signature verification. No sustained abusive load evidenced. |
| `orgs-personal-membership-not-owner` | watchlist | any membership in a personal org is treated as personal | an invitee in a personal org | Carried, trigger not established. Promotion can retain personal status, but the suspect selection is on Solo paths and acceptance is SaaS-only. No supported return to this Solo state demonstrated. |
| `orgs-provider-id-check-blocks-migrate` | watchlist | a conformance ERROR blocks migrate | a step not listing it | Carried, trigger not established. Orgs provider classification checks remain. No project provider that omitted the check was identified. |
| `orgs-purge-unclassified-models` | watchlist | a plain `organization_id` model survives purge | a project adds one | Carried, trigger not established. Orgs model checks and marker enumeration remain. No first-party unclassified model in the delta. |
| `orgs-role-mixin-checks-request-org` | watchlist | the mixin checks the request org, not the URL slug | a path that sets `request.org` for a non-superuser | Carried, trigger not established. Org middleware bypasses management paths and debug selection is superuser-only. JSON resolves against the URL org separately. |
| `post-restore-failure-replays-on-old-schema` | watchlist | when `post_restore` (the forward migration) fails, the SA452 fallback re-applies the known purges against the recovery point's older schema, which the in-lease guard otherwise refuses; each org's re-apply is one transaction, so a mismatch rolls back and the marker stays set, and the migration error is demoted to a note on the replay error | a purge re-applier that is not atomic per organization, or a schema change that makes a partial purge commit | Carried, trigger not established. Fallback replay stays per-organization transactional. No proved partial purge commit. |
| `public-list-pagination-non-unique-order` | accepted | Blog and Listings HTML page ordering lacks a stable key. The team accepted this given sub-second publish timestamps. | A seed or bulk import writes tied timestamps across a page boundary. | Accepted by the recorded 2026-11-19 user decision in docs/technical/roadmap.md:89. Trigger did not fire. No seed or import showing ties was found. |
| `purge-authority-check-blocks-manage-commands` | watchlist | the retired-name refusal now blocks every Django process, including the import (documented in the step) | an operator who cannot remove a platform-injected variable | Carried, trigger not established. Guard and deployment preflight remain. No operator unable to unset a retired variable identified. |
| `reconcile-probe-target-name-only` | watchlist | the reconcile check compares only the recorded database name with the target, and passes when the recorded name is empty (`_restore_reconciliation.py:536-546`); the probe is read on the default alias while `pg_restore` runs on the privileged backup connection, so a false proof needs two same-named databases behind the two connections | a supported configuration whose default and backup connections reach different databases | Carried, trigger not established. Name-only comparison remains. Default/privileged identity checks reject divergence unless host alias is knowingly allowed. No differing supported targets demonstrated. |
| `replay-tombstone-restore-time` | watchlist | a tombstone recreated on re-apply gets the restore time; history keeps the true time | the tombstone time is used for a decision | Carried, trigger not established. Authoritative history keeps original event time. No decision based on rewritten tombstone timestamp under supported history. |
| `restore-lock-tmp-predictable` | watchlist | an unconfigured process falls back to a `/tmp` lease | a supported run without project state | Carried, trigger not established. Compatibility fallback remains with missing BASE_DIR. Generated apps supply BASE_DIR. |
| `rule37-string-site-allowlist-file-wide` | watchlist | SA440 allowlist entries are file-wide, with no orphan check | a second string-form identity in an allowed file | Carried, trigger not established. Exemption remains keyed by tree/file/module name. No new covered string occurrence in the delta. |
| `same-base-manifest-cache-stale` | watchlist | In-process module manifest cache can survive a file replacement at the same path. Entry-point keys memoize the path, and the normal CLI starts a new process. `manifest/entry_point.py:57–89,192–228`. | A supported long-running caller updates and reloads module manifests from the same path. | New watchlist. Normal CLI starts a fresh process; reused module loading path has not been demonstrated in an existing official caller. |
| `session-advisory-lock-pooling` | watchlist | a transaction-mode pooler cannot hold a session lock; pooling is unsupported today (team answer, 2026-11-18) | pooler or PgBouncer support is added | Carried, trigger not established. Lifecycle lease still requires a direct session and the recorded support restriction holds. |
| `single-sync-worker-vendor-calls` | watchlist | one sync worker plus vendor latency | evidenced capacity exhaustion | Carried, trigger not established. Launcher still defaults to one sync worker and vendor calls remain. No measured capacity exhaustion. |
| `social-config-error-served-200` | watchlist | config errors served as 200 | a new raise site | Carried, trigger not established. Both Social configuration catches still render a disabled/error payload. No new raising configuration path. |
| `source-lost-name-only-confirmation` | watchlist | the `--source-lost` acknowledgement compares only the recorded database `name`; on Railway every PostgreSQL database is named `railway`, so the typed value adds friction but no discrimination. The identity check has already proved the source is a different database, so nothing wrong is restored | a second lost-source mode that skips the identity comparison, or an automation that types the name | Carried, trigger not established. Checks still establish source/target identity before name confirmation. No identity-free path found. |
| `tenant-admin-org-selector` | watchlist | a non-superuser staff account granted after the E007 check can still enter `/admin/` | a staff grant after deploy, or a request-time admission gap | SA481 landed the shared authorized selector and the `quickscale_orgs.E007` SaaS staff check: explicit and retained scope is authorized (SaaS: platform owner only; outside SaaS: membership) and audited with actor, organization and path; the CRM fixtures no longer grant `is_staff`. Residual: request-time admin admission for a non-superuser staff account created after checks pass; the `operator_scope` seam remains a watch. |
| `tenant-m2m-mixed-through-unclassified` | watchlist | a mixed M2M has no org column | a module adds one | Carried, trigger not established. Marker classification unchanged. No new mixed through relationship in the delta. |
| `update-resume-records-disk-not-writes` | watchlist | the resume records disk digests, not written bytes | lost-edit report | Carried, trigger not established. Ownership journaling still hashes observed disk. No overlapping edit overwrite evidenced; the separate state-write interruption is promoted. |

## Coherence hand-offs

- Dynamic island shim ownership falls through to general frontend classification. No downstream copy or delete effect survived the technical gate. Keep it with the ownership review.
- Scoped workflow checks and dependency rewrite ownership vary by host. Publish, E2E, and source install differ without a common proven technical defect for every difference. The concrete release paths are reported above.
- Public media access is an intentional supported profile in current source. Whether private business content should use the same surface remains an architecture/policy question.
- The temporary backup resolver can select source-only authority if no recognized remote target DB variables exist. Keep the prior watchlist until supported target configuration is evidenced. The companion Vite proxy route coverage was not shown to affect a supported Django-first route.

## Reconciliation log

- 2026-11-20 — `restore-retry-cannot-clear-after-unresolved-attempt` · **Still open, narrowed.** SA473 closes earlier finished in-place attempts under the verified lease. Unfinished and unresolved cross-database predecessors still block before the runner. No unfenced clear is proposed. See the current finding.
- 2026-11-20 — `public-list-pagination-non-unique-order` · **Accepted.** Recorded 2026-11-19 user decision at `docs/technical/roadmap.md:89`. No seed or bulk import with tied timestamps surfaced; removed from the open table and retained with its trigger.
- 2026-11-20 — `account-deletion-hook-exception-text` · Carried, trigger not established. The documented extension mechanism is present and blocking exception text can reach HTML. Concrete sensitive host error content remains unverified.
- 2026-11-20 — `apply-yes-auto-confirms-destructive-remote` · Carried, trigger not established. CLI finalization and runtime approval defaults remain documented. No benign-only automation was observed.
- 2026-11-20 — `auth-account-deletion-no-reauth` · Carried, trigger not established. Stock auth requires logged-in POST and CSRF. No changed reauthentication policy.
- 2026-11-20 — `auth-email-verification-none` · Carried, trigger not established. Default remains none. Invitation also depends on mailed token and account removal uses separately verified recipient identity.
- 2026-11-20 — `backup-restore-dead-runner-fencing` · New watchlist. Reconciliation refuses unfinished rows while the runner lacks fencing. Promote on a documented safe proof of termination or supported fencing control.
- 2026-11-20 — `backups-artifact-path-trust` · Carried, trigger not established. Trusted matching upload gate remains. No lower-privilege path to persisted paths demonstrated.
- 2026-11-20 — `backups-upload-restore-by-model-permission` · Carried, trigger not established. Backup admin still requires model permission, an enabled gate and matching trusted archive. No delegation evidence.
- 2026-11-20 — `bandit-file-keyed-suppression-absorbs-new-findings` · Carried, trigger not established. File-scoped adjudication remains. No new suppressible site in the delta.
- 2026-11-20 — `billing-provider-erasure` · Carried, trigger not established. Billing handles provider cancellation and local scrub. No recorded policy requires provider-side deletion.
- 2026-11-20 — `billing-refunds-disputes` · Carried, trigger not established. Billing dispatch still excludes these events. No declared new refund/dispute contract.
- 2026-11-20 — `billing-webhook-payload-retention` · Carried, trigger not established. Billing stores verified payload and can scrub selected fields. No retention policy requiring a shorter window surfaced.
- 2026-11-20 — `core-e2e-poetry-cache-install-candidates` · Carried, trigger not established. Hosted cache and worker isolation controls remain. No renewed candidate-resolution failure.
- 2026-11-20 — `crm-stage-seed-lost-on-commit-failure` · Carried, trigger not established. Stage bootstrap is still an idempotent on-commit callback. No stage-less organization was observed.
- 2026-11-20 — `deploy-existing-settings-module-never-corrected` · Carried, trigger not established. Railway service config deliberately preserves the existing value and validates presence only. No affected service boot failure supplied.
- 2026-11-20 — `development-workflow-intermittent-root-500` · Carried, trigger not established. No recurrence with traceback. Existing development workflow test remains in scope.
- 2026-11-20 — `dr-advisory-lock-loss-unfenced` · Carried, trigger not established. SA479 fences marker/finalization. External runner/replay boundaries are separate sessions; no observed overlap after lease loss.
- 2026-11-20 — `dr-advisory-lock-zombie-session` · Carried, trigger not established. Configured direct connection still lacks a dedicated operator deadline. No observed host-loss hold.
- 2026-11-20 — `dr-routed-media-sync-target-url-fallback` · Carried, trigger not established. Source fallback survives if recognized target DB vars are all absent. Audited serving-only configuration has plausible runtime path, but supported routed deployment/backup credentials contract and reachable target DB remain unverified.
- 2026-11-20 — `gate-recipes-not-roster-derived` · Carried, trigger not established. Five workspace sections remain. No additional supported package introduced.
- 2026-11-20 — `journal-import-legacy-reader-untested` · Carried, trigger not established. Legacy import compatibility remains. No supported pre-release journal installation was evidenced.
- 2026-11-20 — `kit-csrf-meta-render-time-decision` · Carried, trigger not established. Shell suppresses the CSRF meta when a marked response may be public. No shipped marked out-of-form unsafe interaction found.
- 2026-11-20 — `log-redaction-email-regex-quadratic` · Carried, trigger not established. Bounded browser reporting remains. No newly verified generated request-controlled log call satisfying this watchlist trigger.
- 2026-11-20 — `logging-redaction-gate-shape-only` · Carried, trigger not established. Adoption checker still uses static shapes. No concrete project with unprovable effective handler in current evidence. Gunicorn sink is a separate finding.
- 2026-11-20 — `media-storage-orphans` · Carried, trigger not established. Deletion/replay path and policy unchanged. Upload compensation has a different trigger and is reported separately.
- 2026-11-20 — `media-sync-secrets-on-argv` · Carried, trigger not established. Standard routed CLI uses stdin. Deprecated direct bridge and its preview remain; shared-host use unverified.
- 2026-11-20 — `notifications-pre-signature-db-read` · Carried, trigger not established. Settings load can still precede signature verification. No sustained abusive load evidenced.
- 2026-11-20 — `orgs-personal-membership-not-owner` · Carried, trigger not established. Promotion can retain personal status, but the suspect selection is on Solo paths and acceptance is SaaS-only. No supported return to this Solo state demonstrated.
- 2026-11-20 — `orgs-provider-id-check-blocks-migrate` · Carried, trigger not established. Orgs provider classification checks remain. No project provider that omitted the check was identified.
- 2026-11-20 — `orgs-purge-unclassified-models` · Carried, trigger not established. Orgs model checks and marker enumeration remain. No first-party unclassified model in the delta.
- 2026-11-20 — `orgs-role-mixin-checks-request-org` · Carried, trigger not established. Org middleware bypasses management paths and debug selection is superuser-only. JSON resolves against the URL org separately.
- 2026-11-20 — `post-restore-failure-replays-on-old-schema` · Carried, trigger not established. Fallback replay stays per-organization transactional. No proved partial purge commit.
- 2026-11-20 — `purge-authority-check-blocks-manage-commands` · Carried, trigger not established. Guard and deployment preflight remain. No operator unable to unset a retired variable identified.
- 2026-11-20 — `reconcile-probe-target-name-only` · Carried, trigger not established. Name-only comparison remains. Default/privileged identity checks reject divergence unless host alias is knowingly allowed. No differing supported targets demonstrated.
- 2026-11-20 — `replay-tombstone-restore-time` · Carried, trigger not established. Authoritative history keeps original event time. No decision based on rewritten tombstone timestamp under supported history.
- 2026-11-20 — `restore-lock-tmp-predictable` · Carried, trigger not established. Compatibility fallback remains with missing BASE_DIR. Generated apps supply BASE_DIR.
- 2026-11-20 — `rule37-string-site-allowlist-file-wide` · Carried, trigger not established. Exemption remains keyed by tree/file/module name. No new covered string occurrence in the delta.
- 2026-11-20 — `same-base-manifest-cache-stale` · New watchlist. Normal CLI starts a fresh process; reused module loading path has not been demonstrated in an existing official caller.
- 2026-11-20 — `session-advisory-lock-pooling` · Carried, trigger not established. Lifecycle lease still requires a direct session and the recorded support restriction holds.
- 2026-11-20 — `single-sync-worker-vendor-calls` · Carried, trigger not established. Launcher still defaults to one sync worker and vendor calls remain. No measured capacity exhaustion.
- 2026-11-20 — `social-config-error-served-200` · Carried, trigger not established. Both Social configuration catches still render a disabled/error payload. No new raising configuration path.
- 2026-11-20 — `source-lost-name-only-confirmation` · Carried, trigger not established. Checks still establish source/target identity before name confirmation. No identity-free path found.
- 2026-11-20 — `tenant-admin-org-selector` · Carried, trigger not established. Admin still requires staff and model permission. No contrary staff grant seen. Roadmap records platform-owner-only admin and a committed follow-up.
- 2026-11-20 — `tenant-m2m-mixed-through-unclassified` · Carried, trigger not established. Marker classification unchanged. No new mixed through relationship in the delta.
- 2026-11-20 — `update-resume-fail-closed-wedges` · promoted after identifying a deterministic gap between the state write and recorded output digest. See finding.
- 2026-11-20 — `update-resume-records-disk-not-writes` · Carried, trigger not established. Ownership journaling still hashes observed disk. No overlapping edit overwrite evidenced; the separate state-write interruption is promoted.
- 2026-11-20 — new open (63). Promoted from watchlist (1). S1 0 · S2 18 · S3 37 · S4 10 open. Watchlist 44, accepted 1.

### Earlier reconciliation entries

The `c0fbb0d5` pass's log is preserved verbatim below this pass's entries. Earlier entries remain in git history.

- 2026-11-19 (audited `f7b918cc`) — **prior-deliverable integrity:** the file at this pass's start carried the `c0fbb0d5` header but had been edited by the SA469 and SA470 delivery commits to mark F16 resolved. The claim was verified in code below.
- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **resolved** (SA470 `978f6625`), verified in code:
  - the attempt is minted before the marker;
  - the probe needs a schema-qualified TOC table definition;
  - `--exclude-table` covers the attempt table;
  - the clear runs under the lease, conditional on the marker generation, and only for a proved-rollback chain.

  Fix-regression: produced F17 (`restore-retry-cannot-clear-after-unresolved-attempt`) and the watchlist item `reconcile-probe-target-name-only`.
- 2026-11-19 — SA460–SA468: verified. SA465 produced the sibling F18. None of these commits closes an audit ID.
- 2026-11-19 — watchlist: **carried** (42), with no trigger fired.
- 2026-11-19 — **new open (2):** F17 (S3) and `public-list-pagination-non-unique-order` (S4).
- 2026-11-19 — **new watchlist (1):** `reconcile-probe-target-name-only`.
- 2026-11-19 — **counts:**
  - prior open: 0 (as edited post-delivery; 1 at its last full count);
  - still open: 0;
  - resolved this pass: 1 (F16);
  - regressed: 0;
  - withdrawn: 0;
  - new: 2.

  Total open is **2** (S3 1 · S4 1); the watchlist is **43**.
- 2026-11-19 — **team answer applied:** a successful retry discharges an earlier unresolved attempt. F17 is confirmed at S3 with its stated fix.

### Prior log (audited `c0fbb0d5`), preserved

- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **resolved** (SA470), verified in code:
  - The restore mints one attempt identity and records a target-database commit probe before the marker (`_restore.py`, `_purge_replay.py`). The probe is a migration-recorder row that the archive's `pg_restore --clean --single-transaction` replaces only when it commits; the host reads the archive TOC first (`primitives._archive_table_names`) and requires a **schema-qualified table definition** for the exact recorder relation, so a surviving probe is positive proof that the attempt did not commit and an absent, data-only, wrong-schema or unsupported probe is never treated as a rollback.
  - Orgs stores every attempt in the dump-excluded `OrganizationRestoreAttempt` table. A retry appends to the chain and never erases an earlier unresolved attempt; the finisher records a terminal outcome only from a confirmed probe. The evidence hooks never clear the marker.
  - `quickscale_orgs_reconcile_restore` is read-only by default and takes no lease; `--clear --attempt-id` takes the target lifecycle lease and requires a terminal `rolled_back` latest attempt whose probe survives, the same proof for every earlier attempt in the chain, an unchanged recorded history and a clear E006, then clears the marker and probes atomically. Non-terminal (including process-death) attempts, absent, unsupported or unreadable probes, stale attempts, cross-database attempts, live purged organizations and lease contention refuse without touching the marker or any purge record; the transition is idempotent. A target still at migration 0004 keeps the marker write and retry path: the evidence table is optional, and a successful restore clears the marker before the next `migrate` installs it.
  - Acceptance: the proved-rollback clear, the committed/stale/lease/E006/cross-database/unverified-archive refusals and the committed-then-rolled-back retry chain are in `quickscale_modules/orgs/tests/test_restore_replay_acceptance.py`; a real `pg_dump`/`pg_restore` drill proves the probe survives a transactional rollback and disappears on commit; the decision matrix is in `test_restore_reconciliation.py`; the begin-before-marker, failure-finish and success-no-finish controls are in `quickscale_core/tests/test_dr_engine_restore_purge_replay.py`. Total open drops to **0** (S1 0 · S2 0 · S3 0 · S4 0); the watchlist stays **42**.

- 2026-11-19 — `restore-marker-wedges-deploy-after-failed-pg-restore` (F16): **evidence established** (SA469); the repair remains open for SA470. The acceptance drives the real restore executor and command builder with a failing shell runner and asserts the marker exists before the `--single-transaction` command; it proves the identical marker and check state after a capture-derived write that rolls back and the same write that commits and removes its own catalog row, a post-restore failure that replays the known purge before reporting, a process stop after the commit that bypasses the fallback replay, a committed-but-unacknowledged restore whose `E006` persists until replay, and a failed cross-database attempt whose imported source rows raise `E006` for an already-live target organization. The tooling gap this pass named — a fault test that fails the restore runner after the marker write — is closed by `test_pg_restore_failure_after_the_marker_keeps_it_set`; the outcome matrix is in `test_restore_replay_acceptance.py`. Total open stays **1** (S3 1); the watchlist stays **42**.

- 2026-11-18 (audited `c0fbb0d5`) — **prior-deliverable integrity:** the file at this pass's start carried the `fbe6bda9` header but had been edited by the SA450, SA452, SA453, SA454 and SA455 delivery commits to mark their own closures. Each claim was verified in code below; none was taken from the changelog.
- 2026-11-18 — `restore-reapply-not-guaranteed-after-pg-restore` (F14): **resolved** (SA452 `7c8bfacc`), verified in code:
  - The marker is written before `pg_restore` (`recovery.py:626`).
  - The post-commit steps run inside a try that re-applies the known history before raising (`_restore.py:483-499`).
  - The marker is cleared only after a complete re-apply (`:509`).
  - E005 and E006 block `check` and `migrate`.
  - Fix-regression: produced F16 and the watchlist item `post-restore-failure-replays-on-old-schema`.
- 2026-11-18 — `dr-cross-db-restore-blocked-when-source-lost` (F15): **resolved** (SA450 `bb266c4d`), verified in code at `_cross_database.py:384-466`. The fix-regression pass produced the watchlist item `source-lost-name-only-confirmation`.
- 2026-11-18 — `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`: **resolved** (SA454 `ea32cc01`), verified at `_env_retirement.py:118-160` (manifest map, decouple `AutoConfig` search path) and `_deploy_service_config.py:70-103` (preflight before any remote mutation); the env-guard tests pass.
- 2026-11-18 — `restore-release-error-masks-completed-restore`: **resolved** (SA453 `c0fbb0d5`), verified on both lease paths (`_lock.py:210-227`, `:269-278`) and in the restore wrapper (`_restore.py:578-597`).
- 2026-11-18 — `e2e-trigger-paths-omit-roster-inputs`: **resolved** (SA455 `eab3d7a4`), verified: the `e2e.yml` paths and `gate_registry.json` trigger inputs agree.
- 2026-11-18 — SA451 (retained-report union) and SA456 (rule-37 site): verified; neither closes an audit ID.
- 2026-11-18 — watchlist: **carried** (40), with no trigger fired. `backups-artifact-path-trust` has a grown surface (noted).
- 2026-11-18 — **new open (1):** `restore-marker-wedges-deploy-after-failed-pg-restore` (S3).
- 2026-11-18 — **new watchlist (2):** `source-lost-name-only-confirmation` and `post-restore-failure-replays-on-old-schema`.
- 2026-11-18 — **counts:**
  - prior open: 4 (as edited post-delivery; 6 at its last full count);
  - still open: 0;
  - resolved this pass: 7 (F14, F15 and five S4s);
  - regressed: 0;
  - withdrawn: 0;
  - new: 1.

  Total open is **1** (S3 1); the watchlist is **42**.

### Prior log (audited `fbe6bda9`), preserved

- 2026-11-18 (audited `fbe6bda9`) — **prior-deliverable integrity:** the file at this pass's start carried the `68d55acb` header but had been edited after delivery by `bcb54af8` and the `3c7a3d90` merge (SA442/SA444b text). Two IDs named in its log (`purge-authority-check-blocks-manage-commands` and `session-advisory-lock-pooling`) were missing from its index and table; both are restored to the watchlist.
- 2026-11-18 — `lifecycle-lease-host-local`: stays **resolved** (SA442), verified in code. The advisory lock is real and contends across hosts, and a live legacy lease blocks. Its caveats are filed as `dr-advisory-lock-loss-unfenced` and `dr-advisory-lock-zombie-session`.
- 2026-11-18 — `dr-restore-target-identity-unchecked` and `listing-dataerror-misattributed-to-price`: stay **resolved** (SA435, SA433), re-verified at their current anchors.
- 2026-11-18 — `kit-report-sink-unthrottled-unredacted` and every earlier-resolved ID: **carried resolved**. The delta does not touch their anchors, except the logging blocks (SA432), which were read.
- 2026-11-18 — watchlist: **carried** (33), with no trigger fired. `backups-artifact-path-trust` and `media-storage-orphans` have a grown surface (noted); `purge-authority-check-blocks-manage-commands` changed form (the env-name refusal).
- 2026-11-18 — **new open (7):** `legacy-tombstones-not-carried-into-purge-history` (S3), `restore-reapply-not-guaranteed-after-pg-restore` (S3), `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv`, `deploy-preflight-misses-guard-refused-vars`, `restore-release-error-masks-completed-restore` and `e2e-trigger-paths-omit-roster-inputs` (all S4).
- 2026-11-18 — **new watchlist (11):** `dr-advisory-lock-loss-unfenced`, `dr-advisory-lock-zombie-session`, `dr-cross-db-requires-live-source`, `dr-cross-db-identity-collision`, `dr-legacy-artifact-cross-db-silent-inplace`, `dr-routed-media-sync-target-url-fallback`, `journal-import-legacy-reader-untested`, `replay-tombstone-restore-time`, `bandit-file-keyed-suppression-absorbs-new-findings`, `rule37-string-site-allowlist-file-wide` and `logging-redaction-gate-shape-only`.
- 2026-11-18 — **counts:**
  - prior open: 0;
  - still open: 0;
  - resolved this pass: 0;
  - regressed: 0;
  - withdrawn: 0;
  - new: 7.
  Total open is **7** (S3 2 · S4 5); the watchlist is **44**.
- 2026-11-18 — **team answers applied** (questions 1–5):
  - `legacy-tombstones-not-carried-into-purge-history`: **withdrawn**. Every trigger needs 0.89 data, and 0.89 upgrades are unsupported.
  - `dr-cross-db-requires-live-source`: **promoted** to `dr-cross-db-restore-blocked-when-source-lost` (S2), because DR is ranked critical.
  - `dr-cross-db-identity-collision`, `dr-legacy-artifact-cross-db-silent-inplace` and `script-name-path-prefix-gaps`: **retired**, because their triggers can no longer occur.
  - `session-advisory-lock-pooling`: **carried**, with the trigger "pooling support added".

  Total open is **7** (S2 1 · S3 1 · S4 5); the watchlist is **40**.
- 2026-11-18 (post-delivery) — `dr-cross-db-restore-blocked-when-source-lost`: **resolved** (SA450), verified in code and tests:
  - The backups restore command and `quickscale dr execute --database` accept `--source-lost SOURCE_DATABASE`; the value must exactly match the artifact's recorded source database name.
  - The override skips the source read, keeps the artifact's captured history, and the post-`pg_restore` refresh returns that same captured history instead of re-reading the lost source.
  - The restore report emits `source_lost_purges_not_reapplied`, the restored artifact's metadata records `source_lost_acknowledgement`, and the purge-replay warning names the source as acknowledged lost and unread rather than claiming it was read.
  - A mismatched name, a same-database restore, or an artifact with no capture identity refuses before any destructive step; a declared `QS_BACKUPS_SOURCE_DB_URL` is ignored, and `--allow-production` and `--yes` do not imply the acknowledgement.
  - Fix-regression: the normal copy path, the captured-history union and the fail-closed refusals are unchanged; the new tests cover the override, the refusal controls, the command and CLI forwarding, and the PostgreSQL dry-run acceptance.
  Total open is **6** (S2 0 · S3 1 · S4 5).
- 2026-11-18 — **post-delivery resolved (1):** `e2e-trigger-paths-omit-roster-inputs` **resolved** by SA455 — the generated E2E path filter now lists `scripts/workspace_packages.py`, `scripts/gate_registry.json`, `quickscale_cli/pyproject.toml`, `quickscale/pyproject.toml`, `VERSION` and `README.md`, and the gate-parity check derives or pins every wheel-build input and fails when the allowlist stops covering one (rejecting controls: each input removed alone). Total open is **4** (S1 0 · S2 0 · S3 0 · S4 4); the watchlist is **40**.

### Prior log (audited `68d55acb`), preserved


- 2026-11-17 — `kit-report-sink-unthrottled-unredacted`: **resolved** (SA413 `f8bbe6cb`, `868eee88`), verified in code:
  - the kit-field allowlist refuses unknown fields;
  - the CSP and Reporting API bodies are reduced to allowlists;
  - every field is bounded, and URLs become token-stripped paths;
  - one request logs at most 10 entries plus a summary line;
  - a per-user/IP throttle on the shared production cache answers 429;
  - the forms log records a recipient count;
  - generated logging adds `RedactionFilter`, the redacting JSON formatter for tracebacks, and `RedactingAdminEmailHandler`.
  The fix-regression pass found only the quadratic regex (new watch).
- 2026-11-17 — the following stay **resolved**, with closures re-verified in code at `68d55acb` and the fix-regression pass done:
  - `crm-update-full-row-clobbers-concurrent-fields` and `crm-protected-delete-500` (SA418);
  - `generated-vitest-collects-zero-tests` (SA414); its only runtime proof skips without node or pnpm, but the static include and guard hold;
  - `listing-publish-price-range-500`, `forms-submission-date-filter-500` and `publication-partial-save-derived-fields` (SA419);
  - `dr-backup-url-error-leaks-password` and `dr-capture-verifies-wrong-database` (SA407), with the restore sibling filed as a new finding;
  - `purge-restore-no-mutual-exclusion` (SA408);
  - `org-scope-restored-cleanup-masks-error` (SA420);
  - `purge-heal-advances-completion-time` (SA409);
  - `generated-htmx-csrf-http-only` (SA416);
  - `cli-update-resume-clobbers-later-work` (SA411);
  - `kit-version-lockstep-ungated` (SA425).
  None regressed.
- 2026-11-17 — the 18 earlier-resolved IDs and the v8 log IDs listed in the 2026-11-15 entries are carried unchanged. The delta does not touch their anchors except where SA407–SA411 extended the same files, and those extensions were read.
- 2026-11-17 — watchlist: **carried** (26), with no trigger fired. `restore-lock-tmp-predictable` is further narrowed by SA410.
- 2026-11-17 — **new open (2):** `dr-restore-target-identity-unchecked` (S3) and `listing-dataerror-misattributed-to-price` (S4).
- 2026-11-17 — **post-delivery resolved (1):** `dr-restore-target-identity-unchecked` **resolved** by SA435 — capture and restore resolve through `resolve_guarded_backup_connection`, which applies the identity guard on every operation (dry run included) and the privilege guard before execution; the post-restore migration reuses the restore's guarded connection instead of re-resolving it, and the auto-discovering AST guard rejects the pre-fix bare-resolver form while accepting capture and dry run. A restore targeting a second scratch database is refused before `pg_restore`, and the SA407 capture refusal remains.
- 2026-11-17 — **new watchlist (8):** `log-redaction-email-regex-quadratic`, `lifecycle-lease-host-local`, `purge-authority-check-blocks-manage-commands`, `update-resume-records-disk-not-writes`, `update-resume-fail-closed-wedges`, `kit-csrf-meta-render-time-decision`, `tenant-m2m-mixed-through-unclassified`, `gate-recipes-not-roster-derived`.
- 2026-11-17 — **counts:**
  - prior open: 1;
  - still open: 0;
  - resolved this pass: 1;
  - regressed: 0;
  - withdrawn: 0;
  - new: 2.
  Total open is **0** (S3 0 · S4 0); the watchlist is **34**.
- 2026-11-17 — `listing-dataerror-misattributed-to-price`: **resolved** (SA433), verified in code:
  - only a parsed price outside its column's bounds or a database error that names the column
    becomes a `price` field error;
  - every other `DataError` raises the module's generic `ListingPublishError` and logs the
    unexpected write failure;
  - the publish API answers an unattributed write error with its 500 `publish_failed` shape, while
    an out-of-range price still answers the shaped `price` field error.
  Total open after SA433 was **1** (S3 1 · S4 0); SA435 then resolved the S3, so the current total is **0** and the watchlist stays **34**.
- 2026-11-18 — `lifecycle-lease-host-local`: **resolved** (SA442). The lifecycle lease is a PostgreSQL session advisory lock on the target database, acquired over the direct privileged connection through the guarded resolver; purge, restore and media sync contend across hosts and two host spellings of one database take one lock, while a file lease from an earlier release still blocks during the transition. The `_lock.py` docstring no longer says "beside the journal". The `session-advisory-lock-pooling` watch remains: a transaction-mode pooler cannot hold a session advisory lock, so the lock connection must be direct. Watchlist **34 → 33**.

- 2026-11-18 — `restore-reapply-not-guaranteed-after-pg-restore`: **resolved** (SA452); SA458 re-verifies it independently:
  - a durable `replay_pending` marker is written to the preserved history rows immediately before
    `pg_restore` and cleared only after every recorded purge is re-applied;
  - a history-reconciliation, forward-migration or source re-read failure after `pg_restore`
    re-applies the already-known history before it raises, and the marker stays set if the process
    stops or the re-apply fails;
  - an orgs system check errors at `manage.py check` and the pre-deploy `migrate` while a marker is
    set or a live organization has a completed history row; the restore command and its forward
    migration are exempt so a retry can clear the marker.
  Total open is **5** (S1 0 · S2 0 · S3 0 · S4 5); the watchlist is **40**.

- 2026-11-18 — `retired-env-guard-refuses-manifest-accepted-names`, `retired-env-guard-reads-only-project-dotenv` and `deploy-preflight-misses-guard-refused-vars`: **resolved** (SA454); SA458 re-verifies them independently:
  - every `*_env_var` pattern in backups, billing, notifications, storage and analytics refuses a name starting with `QUICKSCALE_` or containing `_DATABASE_`, so `plan` refuses the shape instead of rendering a read the startup guard refuses;
  - the guard reads the configuration file `python-decouple` reads (`settings.ini` before `.env`; nearest directory from the settings package upward, then parents) and consults each module manifest's `retired_settings` rename map before the prefix rewrite, so `QUICKSCALE_MODE` names `QS_ORGS_MODE` and a removed setting names its removal;
  - `quickscale deploy railway` applies the same refusal to the service's live Railway variable map before its first remote mutation, so a service with any retired name never reaches a variable write or a deploy;
  - rejecting and accepting controls: a `QUICKSCALE_*` or `QS_*_DATABASE_*` custom variable name is refused at plan while a genuinely custom name passes; the guard refuses a retired name in the file decouple reads and ignores a `.env` it does not read; the preflight refuses before the batch variable write and passes a current-name map.
  With SA455 landed too, total open is **1** (S1 0 · S2 0 · S3 0 · S4 1); the watchlist is **40**.

- 2026-11-18 — `restore-release-error-masks-completed-restore`: **resolved** (SA453); SA458 re-verifies it independently:
  - a release-only failure after the lease body completes raises `BackupLockReleaseError`, and a
    body failure still re-raises the original error with the release failure as a note;
  - the restore wrapper appends a `lifecycle_lock_release_failed` warning to the completed result
    instead of raising, so the restore's existing media and source-lost warnings survive; the
    backups restore command prints them with the completion message, leaves the artifact restored
    and does not write `failed`, while a restore failure still records `failed`;
  - the tests pin the advisory release-only path, the body-failure note, the file-lease release-only
    path, the preserved warnings, and the command's output for both warnings and a restored
    artifact.
  Total open is **0** (S1 0 · S2 0 · S3 0 · S4 0); the watchlist is **40**.
