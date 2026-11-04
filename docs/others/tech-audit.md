Audited: e885a1077edcad4d4b931eca9f422d1fdddd8f0e (v90) · 2026-11-04 · working tree dirty · repository public · prompt: deep-technical-audit v8

Source snapshot: HEAD above; SHA-256 of staged source diff `c0fb4a9805101eb399c77a9eb5853ae6d6cb1cc113336bced343891718855149`; unstaged source diff `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`; relevant untracked inputs: none. Fingerprint excludes the three audit deliverables. Eleven paths were dirty at orientation (including architectural deliverable); all ten non-audit source/doc/test changes were read. Concurrent drift was detected and re-read: existing edits moved to staging, and a package-capability contract step plus its manifest assertions were added. They do not alter finding evidence. Final fingerprint above supersedes the initial fingerprint; both are retained in snapshot.json and snapshot-final.json. Scratch orientation and exact status: `/tmp/quickscale-tech-v8/orientation.yaml`, `orientation.md`, `snapshot-final.json`.

## Orientation summary

QuickScale is a Python3.14 / Django6.0 generator and CLI with twelve first-party Django modules, a React19/TypeScript starter, PostgreSQL18 tenant RLS, and separate maintainer migration/release tools. Deployment realities: generated internet-facing Railway applications, self-managed generated output subject to the same shipped defaults, local development Compose, and privileged maintainer publishing. Railway is the documented production deployment path; Compose is development. Public visibility was independently verified from unauthenticated [GitHub hosting metadata](https://github.com/Experto-AI/quickscale); no SECURITY.md was found. Entry points include CLI plan/apply/update/remove/up/deploy/DR, exported model/service APIs, Django management/admin, module views/DRF routes, Stripe and Resend webhooks, and CI/publishing. Actors are anonymous visitors, members/admins/owners, operators, host-library consumers and release maintainers. Crown jewels are tenant data, credentials, billing, database/media recovery, local project files and the release pipeline. Axes include solo/SaaS, enabled/API module flags, runtime versus privileged DB URLs, explicit bypass/test command modes, local/S3/R2 storage, backup local/remote and automation, cache backend/TTL, proxy trust, and worker count. CI has blocking lint/types, convention, migration, negative-security-probe, dependency, secret, workflow and generated-project gates. Depth focused on tenant boundaries, restore/capture, project mutation and release paths; every module received signature searches. This pass began independently; previous audits were opened only after the fresh enumeration was complete.

**Declared oracles checked:**

- Runtime setting schema is validated at boot; secrets are referenced by environment-variable name and required enabled features fail closed.
- Tenant managers/RLS fail closed without org context; public org scopes restore previous context; session selects flat SaaS content; owner/member roles gate mutations.
- One owner survives org membership deletion; invitation acceptance and credit/webhook effects respect uniqueness/transaction guards.
- Stripe/Resend signatures use raw bytes; event IDs deduplicate, and delivery status does not regress.
- Backups are private PostgreSQL18 custom dumps with captured media and applied-migration compatibility; restore requires exact confirmation and production opt-in.
- Module removal leaves an operable project; apply/update have locks/recovery state; managed/manual/package adoption records only its supported proof.
- Public form validation agrees with schema; retention clears IP and user agent; CSV exports neutralize spreadsheet formulas.
- Generated production startup separates restricted serving from privileged schema work, rejects unsafe production defaults, and executes Gunicorn with signal propagation.

**Data sensitivity:** accounts, emails, organization membership, CRM data, form content/IP/user agents, billing/provider payloads, notification recipients, uploaded media, and full database/media snapshots. Credentials travel through runtime environment and child connection settings. Personal-data purge/anonymization and form metadata retention are declared; no universal provider-side erasure, immediate media-row erasure or independent backup-erasure replay obligation was invented. No credential was used or printed.

**Guarantees/platforms:** Python3.14 (local3.14.6, CI3.14.9), Django6.0.8, DRF3.18.3, PostgreSQL18 (CI18.6), Poetry2.4.1/core2.4.0, Node24.22.1 and locked Zod4.6.7. Tenant FORCE-RLS assumes a restricted runtime role. PostgreSQL restore is one `--single-transaction`; capture/restore locks are same-host filesystem mechanisms. No cross-host lock, exact mail delivery or recovery-time objective is inferred. Primary semantics checked: [Django6.0 transactions](https://docs.djangoproject.com/en/6.0/topics/db/transactions/), [Django6.0 model saves](https://docs.djangoproject.com/en/6.0/ref/models/instances/#specifying-which-fields-to-save), [PostgreSQL18 restore](https://www.postgresql.org/docs/18/app-pgrestore.html), [PostgreSQL18 ALTER ownership](https://www.postgresql.org/docs/18/sql-altertable.html), [Zod4 validation](https://zod.dev/api); installed Django/Poetry source supplies the exact local-version details. No claimed defect depends solely on a remembered framework default.

**Measurements:** raw12-month nonmerge ≤30-file query:3,763 commits after129 bulk exclusions; subtree-split replay made obsolete paths misleading. Refined first-parent/existing-production-source/scripts/workflows, excluding tests/docs/lock/vendor/build:380 production-touching commits,61 bulk exclusions. Top meaningful churn: apply_command37, project_contract29, module_config29, ci.yml19, Dockerfile17, module_commands17, publish.yml15, blog/views15, generator15. Fix density includes project_contract8/29, apply8/37, Dockerfile6/17, module_config7/29. History is not thin. Current source—not raw rankings—determined reading depth. Runtime seam imports and tenant/public helpers were traced as shared high-fan-in code; a full resolved dynamic import graph was not built.

**Rerun delta, after the fresh pass:** prior header9b337c33..HEAD:13 nonmerge commits (10 review-tracked,3 housekeeping),6 merges. SA336 adoption/content checks and SA338/339 media work dominate. `c363596c` (“satisfy module-convention gates”) changes purge dispatch/error semantics: treated as behavioral and read fully despite its gate-shaped title, with an explicit ticket trail. Merge533ce0fc combines storage exports; d7fe5764 resolves status/tests; four other merge-owned diffs are documentation. Contract proof production mechanisms and all44 media production/test delta paths were read; repetitive declaration retrofit and large additive tests sampled. Removed/inverted assertion hunks were inspected; informational auto-record changes match reviewed policy, failed-manual checks remain. No unexplained safety weakening found. Existing fixes were reopened at current anchors; no resolved ID regressed. At final review, an additive package capability step changed the declaration census from72 to73 (manual55 unchanged); its8 source lines and2 added test assertions were re-read, with no changed finding or removed assertion.

### Coverage and residual risk

- **Full reads:** exposed views/services/models/URLs of analytics/blog/CRM/forms/listings/notifications; forms/CRM serializers; notifications delivery/webhooks; org context/priming/middleware/managers/permissions/control-plane views and RLS helpers; social model/services/admin; auth profile/deletion entry flows; billing views/credits/locks/webhooks; DR connection/metadata/restore/lock/prune/remote/media/adapter; storage services/backends/helpers/guards; apply/remove/up entry and recovery steps, dependency synchronization; generated settings/launchers; release preparation/publish scripts and publishing workflows; frontend API/org navigation/forms/public launchers; developer migration execution/shell/snapshot code. “Full” applies to named files, not every file of those subsystems.
- **Sampled/partial:** remaining billing provider transforms and deletion internals, org purge/private machinery beyond delta, larger DR capture/sidecar/admin/report modules, generator internals/update subtree plumbing, full historical migrations, maintainer migration planning/AST rewrites, React components outside traced flows, full tests, static import graph and docs. Inventory dirty capability changes and org operator changes were read explicitly.
- **Skipped runtime/external:** all actual project services, PostgreSQL concurrency/restore drills, Docker/Railway/build/install/migration/deploy, browser E2E, real vendor calls, current CVE feeds, external IAM/WAF/branch protection and publisher settings. No dependency advisory is asserted without feature/version verification. Historical runtime claims in the prior report were not adopted as current facts.
- **Tools run:** git2.43.0, rg15.2.0, Python3.14.6, Node24.22.1; Bandit1.9.4 read-only scan (Ruff0.16.3 version checked, not lint run). Initial Bandit roots inadvertently included module-local virtualenvs:3,362 raw hits/902,348 lines; third-party/tests/migration results excluded, leaving240 first-party leads, chiefly subprocess/import/assert signatures. Nontrivial HTML/Jinja/SQL/bind/catch hits were inspected with their safeguards; low-only subprocess/assert breadth was sampled, not each hit independently certified. No scanner lead became a finding without source tracing; parse errors0. Scanner output and exact triage remain in scratch. Existing CI scanner enforcement was inspected rather than invoked because acquisition/build/install paths are outside this read-only audit.
- **Empirical checks:** pure Zod4.6.7 on Node24.22.1: optional blank email/URL/min-length text rejected while undefined accepted; `.min` exists on format schemas, killing the suspected format-method crash. Inspected publish helper in isolated temp fixture: prepare twice then restore did not recover original bytes. Isolated AST-extracted apply helpers: skipped duplicate migration on resume, but upstream `up` already migrates before checkpoint, killing the missing-schema claim. First AST harness failed before execution due absent lineno, then was corrected. No project tests or live-service experiment ran. All scratch writes stayed outside repo.
- **Category activation:** active I–IX and X generator/CLI/library/frontend/service-webhook/multi-tenant/deploy-config. Inert X mobile/desktop, GraphQL/RPC, data-stream engine, ML/LLM, firmware/native/unsafe/FFI: no corresponding first-party runtime surface found. IaC considered through generated deployment, not an invented cloud infrastructure estate. Produced findings: I,II,III,IV,V,VI,IX. VIII/VII searches supplied evidence/tooling/clean results, not stand-alone quotas.
- **Sibling/variant/chain passes:** all12 modules signature-searched for SQL/shell/deserialization/network/HTML/broad-catch/update/validation patterns (141 matching lines, including a few migration signatures, individually not all full reads).20 correctness/security fix commits from2026-09-30..11-01 were read/sampled and collapsed into14 variant patterns: provider-lock cleanup, stale events, path deps, module discovery, package inclusion, public page tails, suppression identities and contract gates. Prior/companion leads were reconciled afterward. No confirmed pair raises severity beyond the individual findings; migration-identity and forward-role defects affect different restore branches and both must be fixed. No new chain with accepted/watch items was established.
- **Failure scenarios (§3b):** reply-lost/retry: webhook/event/credit guards read, provider transport outcomes only sampled; interrupted steps: module removal dependency defect, publish recovery, scope cleanup and restore dispatch findings; old work: CRM timestamp ordering, provider authoritative-event repair; authority/data withdrawal: current membership checks and social bulk deletion defect, account/provider erasure sampled and restore/erasure authority structural; dependency slow: explicit subprocess limits inspected, mail/SDK aggregate deadlines and fleet capacity unresolved; versions/environments: forward restore role and applied identity findings, package/adoption proof and media migrations checked. Media capture coherence during simultaneous writes and cross-host recovery remain unverified; no runtime consistency proof is claimed.

This is broad source coverage with explicitly partial depths, not proof of production safety or a fresh CVE/credential clearance. Out-of-repo settings, runtime interleavings, real latency, restoration behavior and skipped paths remain residual risk. Detailed receipts/ledgers are under `/tmp/quickscale-tech-v8/ledger/`. Prior audit visibility was corrected from initial unknown using hosting metadata; stale one-org/no-switcher prose and the pre-signature query count were corrected from code.

## Machine-readable index

```yaml
{
  "schema": "tech-audit/v6",
  "audited": "e885a1077edcad4d4b931eca9f422d1fdddd8f0e",
  "items": [
    {
      "id": "dr-capture-records-unapplied-migrations",
      "severity": "S2",
      "category": "IX",
      "title": "Backup metadata claims installed migrations were applied",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_core/src/quickscale_core/dr_engine/_metadata.py",
        "quickscale_core/src/quickscale_core/dr_engine/_capture.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_core/src/quickscale_core/dr_engine/_metadata.py",
        "quickscale_core/src/quickscale_core/dr_engine/_capture.py",
        "quickscale_core/tests/test_dr_engine_orchestration.py"
      ]
    },
    {
      "id": "dr-forward-migrate-restricted-role",
      "severity": "S2",
      "category": "VI",
      "title": "Forward restore migrates using the restricted serving role",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_core/src/quickscale_core/dr_engine/adapter.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_core/src/quickscale_core/dr_engine/adapter.py",
        "quickscale_core/tests/test_dr_engine_adapter.py"
      ]
    },
    {
      "id": "cli-remove-leaves-path-dependency",
      "severity": "S2",
      "category": "I",
      "title": "Module removal leaves a dependency on its deleted directory",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_cli/src/quickscale_cli/commands/remove_command.py",
        "quickscale_cli/src/quickscale_cli/utils/_dependency_sync_ops.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_cli/src/quickscale_cli/commands/remove_command.py",
        "quickscale_cli/src/quickscale_cli/utils/_dependency_sync_ops.py",
        "quickscale_cli/tests/commands/test_remove_command.py"
      ]
    },
    {
      "id": "spa-org-selection-session-stale",
      "severity": "S2",
      "category": "I",
      "title": "Workspace navigation leaves the server using the previous organization",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/components/orgs/OrgSwitcher.tsx",
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/pages/orgs/OrgListPage.tsx",
        "quickscale_modules/orgs/src/quickscale_modules_orgs/_api_views.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/components/orgs/OrgSwitcher.tsx",
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/pages/orgs/OrgListPage.tsx",
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/test/orgComponents.test.tsx",
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/test/orgListPage.test.tsx"
      ]
    },
    {
      "id": "orgs-contextvar-leak-on-db-error",
      "severity": "S2",
      "category": "III",
      "title": "Organization scope cleanup can leave tenant context active",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-03",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_modules/orgs/src/quickscale_modules_orgs/current_org.py",
        "quickscale_modules/orgs/tests/test_guc_priming.py"
      ]
    },
    {
      "id": "dr-restore-dispatch-before-commit",
      "severity": "S2",
      "category": "II",
      "title": "A rolled-back caller can still launch a destructive restore",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/backups/src/quickscale_modules_backups/services.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04",
      "fix_files": [
        "quickscale_modules/backups/src/quickscale_modules_backups/services.py",
        "quickscale_modules/backups/tests/test_services.py"
      ]
    },
    {
      "id": "crm-list-n-plus-one",
      "severity": "S3",
      "category": "V",
      "title": "CRM list serialization performs per-row database lookups",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/crm/src/quickscale_modules_crm/serializers.py",
        "quickscale_modules/crm/src/quickscale_modules_crm/views.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "crm-contact-timestamp-regresses",
      "severity": "S3",
      "category": "II",
      "title": "Concurrent notes can move contact recency backwards",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/crm/src/quickscale_modules_crm/models.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "optional-blank-form-fields",
      "severity": "S3",
      "category": "I",
      "title": "Blank optional fields prevent form submission",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/components/forms/FormRenderer.tsx"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "cli-up-rejects-own-running-port",
      "severity": "S3",
      "category": "VI",
      "title": "Incremental Docker apply rejects its own running backend",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_cli/src/quickscale_cli/commands/development_commands.py",
        "quickscale_cli/src/quickscale_cli/utils/docker_utils.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "publication-model-bounds",
      "severity": "S3",
      "category": "IX",
      "title": "Publish endpoints turn overlong fields into HTTP 500",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/blog/src/quickscale_modules_blog/services.py",
        "quickscale_modules/listings/src/quickscale_modules_listings/services.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "publish-prepare-overwrites-recovery-backup",
      "severity": "S3",
      "category": "IV",
      "title": "Publish retry overwrites the original dependency backup",
      "effort": "Small",
      "confidence": "High",
      "reality": "maintainer-toolchain",
      "anchors": [
        "scripts/prepare_publish.py",
        "scripts/publish.sh"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "social-cache-bulk-invalidation",
      "severity": "S3",
      "category": "I",
      "title": "Admin bulk deletion leaves deleted social content cached",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/social/src/quickscale_modules_social/admin.py",
        "quickscale_modules/social/src/quickscale_modules_social/models.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-03",
      "last_verified": "2026-11-04"
    },
    {
      "id": "social-save-update-fields-derived-state",
      "severity": "S3",
      "category": "I",
      "title": "Partial social URL saves retain stale public destinations",
      "effort": "Small",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_modules/social/src/quickscale_modules_social/models.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "dr-password-whitespace-stripped",
      "severity": "S3",
      "category": "I",
      "title": "Backup subprocess changes valid database passwords",
      "effort": "Trivial",
      "confidence": "High",
      "reality": "generated-project",
      "anchors": [
        "quickscale_core/src/quickscale_core/dr_engine/primitives.py"
      ],
      "status": "open",
      "depends_on": [],
      "first_seen": "2026-11-04",
      "last_verified": "2026-11-04"
    },
    {
      "id": "apply-yes-auto-confirms-destructive-remote",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "orgs-role-mixin-checks-request-org",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "backups-upload-restore-by-model-permission",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "single-sync-worker-vendor-calls",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "social-config-error-served-200",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "account-deletion-hook-exception-text",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "deploy-existing-settings-module-never-corrected",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "orgs-provider-id-check-blocks-migrate",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "crm-stage-seed-lost-on-commit-failure",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "development-workflow-intermittent-root-500",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "core-e2e-poetry-cache-install-candidates",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "orgs-personal-membership-not-owner",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "orgs-purge-unclassified-models",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "tenant-admin-org-selector",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "billing-webhook-payload-retention",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "billing-provider-erasure",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "billing-refunds-disputes",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "auth-email-verification-none",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "auth-account-deletion-no-reauth",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "notifications-pre-signature-db-read",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "media-storage-orphans",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    },
    {
      "id": "backups-artifact-path-trust",
      "status": "watchlist",
      "last_verified": "2026-11-04"
    }
  ]
}
```

## Summary table

Open: **S1 0 · S2 6 · S3 9 · S4 0**. Thirteen new IDs; two prior watchlist IDs promoted. No accepted items.

| ID | Severity | Category | Title | Effort | Confidence | Since |
|---|---|---|---|---|---|---|
| `dr-capture-records-unapplied-migrations` | S2 | IX | Backup metadata claims installed migrations were applied | Small | High | new |
| `dr-forward-migrate-restricted-role` | S2 | VI | Forward restore migrates using the restricted serving role | Small | High | new |
| `cli-remove-leaves-path-dependency` | S2 | I | Module removal leaves a dependency on its deleted directory | Small | High | new |
| `spa-org-selection-session-stale` | S2 | I | Workspace navigation leaves the server using the previous organization | Small | High | new |
| `orgs-contextvar-leak-on-db-error` | S2 | III | Organization scope cleanup can leave tenant context active | Small | High | carried (promoted) |
| `dr-restore-dispatch-before-commit` | S2 | II | A rolled-back caller can still launch a destructive restore | Small | High | new |
| `crm-list-n-plus-one` | S3 | V | CRM list serialization performs per-row database lookups | Small | High | new |
| `crm-contact-timestamp-regresses` | S3 | II | Concurrent notes can move contact recency backwards | Small | High | new |
| `optional-blank-form-fields` | S3 | I | Blank optional fields prevent form submission | Small | High | new |
| `cli-up-rejects-own-running-port` | S3 | VI | Incremental Docker apply rejects its own running backend | Small | High | new |
| `publication-model-bounds` | S3 | IX | Publish endpoints turn overlong fields into HTTP 500 | Small | High | new |
| `publish-prepare-overwrites-recovery-backup` | S3 | IV | Publish retry overwrites the original dependency backup | Small | High | new |
| `social-cache-bulk-invalidation` | S3 | I | Admin bulk deletion leaves deleted social content cached | Small | High | carried (promoted) |
| `social-save-update-fields-derived-state` | S3 | I | Partial social URL saves retain stale public destinations | Small | High | new |
| `dr-password-whitespace-stripped` | S3 | I | Backup subprocess changes valid database passwords | Trivial · quick win | High | new |

## Findings


### Finding 1: Backup metadata claims installed migrations were applied

**ID:** `dr-capture-records-unapplied-migrations` · **Status:** open

- **Severity:** S2 · High × Common; zero unverified preconditions · generated PostgreSQL projects, including host-owned apps · violates the documented applied-migration compatibility guarantee. Pre-migration capture is ordinary operator work.
- **Category / Confidence:** IX · High: capture, compatibility comparison and direct restore read end to end; paper replay, independently cold-verified.
- **Location:** `_metadata.py:58–95,122–173,332–343`, `_collect_module_migration_hashes`, `_collect_project_migration_hashes`, `_build_backup_metadata`; `_capture.py:639–704`, dump/metadata sequence.
- **Defect:** Capture hashes every installed migration file without checking the database's applied set. A dump can therefore be labeled compatible with schema it never contained.
- **Failure scenario:** Install project migration `0002` adding a column while the database is still at `0001`; take a backup before migration; apply `0002`; restore that artifact directly on the same code. Both recorded and installed maps include `0002`, so compatibility passes, but the restored database lacks the column and current queries fail. Paper replay; no restore executed.
- **Evidence:** `_build_backup_metadata` assigns `migration_hashes = _collect_module_migration_hashes()` and `project_migration_hashes = _collect_project_migration_hashes()`; both collectors call `compute_migration_hashes(migrations_dir)`. Direct restore compares those maps and does not run forward migrations (`_restore.py:274–306`).
- **Refutation:** Generated startup normally migrates, but the exported backup/management entry points have no pending-migration guard. `/ready/` checking migrations does not protect an operator capture. Use a project-owned migration so backup operational tables already exist. No test or comment justifies mislabeling; the collector docstrings explicitly promise applied identity.
- **Fix:** Validate database migration state before dumping and refuse a capture with unapplied migrations, or derive the existing identity maps from the applied set while ensuring they describe the dump snapshot. Keep installed-file comparison on restore. **Effort:** Small.
- **Fix files:** `_metadata.py`, `_capture.py`, core DR capture/compatibility tests. **Depends on:** none.
- **Verification:** Scratch PostgreSQL project with installed/unapplied `0002`: capture must refuse or accurately record only `0001`; a direct restore must never claim it is current-schema compatible.
- **Fix risk:** A refusal changes pre-migration backup workflows; give a clear diagnostic. Applied-set filtering must handle squashed/replaced migrations and avoid comparing a different point in time from the dump.
- **Detection signal:** Successful direct restore followed by missing-column/table errors; compare restored `django_migrations` with recorded file identities.
- **Deliberate?** No justification found; directory hashing is deliberate, its equivalence to applied state is not. Long-standing collector behavior.


### Finding 2: Forward restore migrates using the restricted serving role

**ID:** `dr-forward-migrate-restricted-role` · **Status:** open

- **Severity:** S2 · High × Common; zero unverified preconditions · standard generated Docker/Railway database-role separation and supported forward restore · violates the post-restore migrate/check promise.
- **Category / Confidence:** VI · High: CLI bridge, settings, privileged child connection and migration caller traced; independent cold verification. Database failure is a paper replay using verified PostgreSQL 18 ownership semantics.
- **Location:** `dr_engine/adapter.py:305–326`, `execute_database_restore`; `_connection.py:65–102`; generated `settings/local.py.j2:144–155` and runtime database selector.
- **Defect:** `pg_restore` receives a separately resolved privileged connection; subsequent in-process Django `migrate` retains the restricted default connection.
- **Failure scenario:** Restore an accepted `0001` snapshot with additive `0002` installed, using generated defaults with privileged `DATABASE_URL` and restricted `RUNTIME_DATABASE_URL`. Restore commits `0001`; migration then attempts an ALTER under the runtime role and fails, leaving the app behind its installed schema. Paper replay.
- **Evidence:** Adapter passes `allow_forward=True`, then calls `call_command("migrate", "--noinput", stdout=migrate_buffer)`. `_connection` explicitly keeps privileged credentials out of Django `DATABASES`. The CLI invokes the adapter bridge without the privileged migrate environment.
- **Refutation:** The ordinary `up` migration helper and `predeploy.sh` correctly elevate sanctioned migration commands, but neither wraps this bridge. The bridge directly calls the registered adapter function; success tests mock `call_command`. A same-schema restore needing no DDL masks the defect only in that configuration cell.
- **Fix:** Run the post-restore migration through a fresh, target-bound privileged command process using the existing role-selection mechanism, then run checks under the intended role; propagate failures. **Effort:** Small.
- **Fix files:** `dr_engine/adapter.py`, adapter tests; reuse the existing privileged launcher rather than weakening the serving-role guard. **Depends on:** none.
- **Verification:** On disposable PostgreSQL 18, restore `0001`, apply additive `0002`, assert migrated schema and successful check while the serving connection remains restricted.
- **Fix risk:** Preserve target identity, output/error handling and explicit restore gates. Do not globally switch the running Django process to the owner role.
- **Detection signal:** Restore child succeeds, then adapter raises permission denied / must be owner during `migrate`; application missing-column errors follow.
- **Deliberate?** No intentional exception found. In-process migration originated in `f5da1b36b`; the later privileged pg-tool fix did not cover this step.


### Finding 3: Module removal leaves a dependency on its deleted directory

**ID:** `cli-remove-leaves-path-dependency` · **Status:** open

- **Severity:** S2 · High × Common; zero unverified preconditions · generated projects with ordinary embedded optional modules · the next dependency install/build, a main workflow, fails.
- **Category / Confidence:** I · High: dependency producer, complete removal flow and regeneration read; cold verification checked installed Poetry 2.4.1 / poetry-core 2.4.0 path validation.
- **Location:** `remove_command.py:523–566`, `_perform_removal_steps`; `_dependency_sync_ops.py:274–305`, embedded package path producer.
- **Defect:** Remove deletes the module tree and records desired/applied removal without removing the Poetry path dependency or updating its lock entry.
- **Failure scenario:** Apply a project containing optional `blog`; run `quickscale remove blog --force`. The command succeeds, but `pyproject.toml` still names the deleted module path. The next Poetry resolution/install or Docker build fails because the dependency directory is missing. Paper replay; no install/build executed.
- **Evidence:** Removal mutates config, state, module directory and wiring only. Snapshots omit `pyproject.toml`/`poetry.lock`. The dependency producer adds the embedded directory; remaining-module sync is add/update-only.
- **Refutation:** The success message recommends `quickscale apply`, but applied state already omits the module and sync does not prune absent modules even when invoked. Wiring regeneration touches settings/URLs/project blocks, not dependency declarations. Removal tests use fixtures without real path dependencies.
- **Fix:** Resolve the module package/path before deletion, snapshot dependency files, remove its matching managed path dependency and refresh the lock within rollback handling. **Effort:** Small.
- **Fix files:** removal/dependency helpers, realistic removal tests. **Depends on:** none.
- **Verification:** Remove a module from a realistic applied fixture and assert no dependency points to its removed tree; injected lock failure restores config, state, dependency files and directory.
- **Fix risk:** Preserve unrelated operator-owned dependencies and required modules. A dependency-name match alone must not delete a user replacement from another location.
- **Detection signal:** Successful removal followed by Poetry's missing-path validation or Docker dependency-install failure.
- **Deliberate?** No documentation requiring manual dependency removal found. Removal transaction is long-standing (`91beb064f`).


### Finding 4: Workspace navigation leaves the server using the previous organization

**ID:** `spa-org-selection-session-stale` · **Status:** open

- **Severity:** S2 · High × Common; zero unverified preconditions · generated SaaS React projects · violates session-authoritative tenant selection and presents one workspace while flat module routes serve another. No membership bypass is claimed.
- **Category / Confidence:** I · High: rendered switcher/list links, detail API, session writers and blog/listings/CRM sinks traced; independent cold verification.
- **Location:** `OrgSwitcher.tsx:54`, `OrgListPage.tsx:87`; orgs `_api_views.py:114–157`; `_view_org_management.py:361–372`; `middleware.py:176–199`.
- **Defect:** Both workspace selectors perform SPA navigation, bypassing the document view that writes the active-org session. Detail JSON returns the URL-selected org but never changes the session.
- **Failure scenario:** Create/join organizations A and B, leave session active A, select B in the generated switcher, then open Blog → View Blog or the flat CRM workspace. B's dashboard metadata loads, while the subsequent content request still uses A. With no selected session, flat module navigation redirects back to org selection. Paper browser/request replay.
- **Evidence:** Switcher calls `navigate(buildOrgPath(slug))`; list uses `<Link to={buildOrgPath(organization.slug)}>`. Only document `OrgDashboardView.get` writes the session for selection; flat-content middleware reads that session.
- **Refutation:** Full document navigation already works, but React Router avoids it. Docs say one org/no user switcher; live `Sidebar` renders the switcher for SaaS users, create permits multiple memberships and API lists them. Thus that stale prose cannot make this path dead. The switcher test asserts only the changed browser route.
- **Fix:** Use full document navigation for both workspace-selection controls so the existing authorized document view sets the session before flat module access. **Effort:** Small.
- **Fix files:** the two frontend selectors and their browser/session integration tests. **Depends on:** none.
- **Verification:** Real generated frontend with A selected: switch to B through each control, open flat blog/listings/CRM, assert B content and session. Include first selection with no active-org session.
- **Fix risk:** Selection reloads the document and discards unsaved page state; preserve existing membership checks. No new tenant header or session-on-GET API contract is necessary.
- **Detection signal:** Dashboard org slug disagrees with subsequent content; missing-session users loop back to organization selection.
- **Deliberate?** No justification for session/UI mismatch. The document view explicitly explains its session write. Existing route-only test masks the failure.


### Finding 5: Organization scope cleanup can leave tenant context active

**ID:** `orgs-contextvar-leak-on-db-error` · **Status:** open

- **Severity:** S2 · Critical × Rare: baseline Common plus one unverified caller-controlled host error-recovery context · exported orgs library API in generated projects. Shipped HTTP middleware separately clears context; no direct HTTP cross-request exploit is claimed.
- **Category / Confidence:** III · High: scope, managers, priming wrapper and installed Django 6.0.8 source traced; independent cold verification.
- **Location:** `current_org.py:314–352`, `org_scope`; related setup/cleanup helpers at `83–133`.
- **Failure scenario:** held in the private companion.
- **Evidence:** held in the private companion.
- **Refutation:** held in the private companion.
- **Fix:** Restore the Python tenant context in an outer `finally` covering setup, body, database cleanup and transaction exit; restore database state only after failed savepoint rollback or while the transaction remains usable. Preserve nested-scope semantics and original errors. **Effort:** Small.
- **Fix files:** `current_org.py`, org context regression tests. **Depends on:** none.
- **Verification:** Disposable PostgreSQL database-error regression: prior context must be restored, original error preserved, and subsequent no-context query must remain fail-closed.
- **Fix risk:** Nested transactions and the explicit `None` scope need separate assertions; cleanup must not damage a valid outer transaction.
- **Detection signal:** Cleanup-related transaction errors followed by unexpected tenant scope in a reused host execution context.
- **Deliberate?** No sound suppression found; the public helper promises restoration. Long-standing (`7a690a950`). Prior watchlist promoted because its library-context liveness gate was too narrow, rather than because new source or a production incident was discovered. Chain details: held in the private companion.


### Finding 6: A rolled-back caller can still launch a destructive restore

**ID:** `dr-restore-dispatch-before-commit` · **Status:** open

- **Severity:** S2 · Critical × Rare: baseline Common plus one unverified caller-controlled enclosing-transaction context · exported backups service. A database restore changes the system of record; no missing admin authorization is asserted.
- **Category / Confidence:** II · High: dispatch, claim, child command eligibility and restore boundary read; independent cold verification; paper replay only.
- **Location:** backups `services.py:483–539`, `dispatch_background_restore`; `_atomic_claim_restore`; management `quickscale_backups_restore` artifact path.
- **Defect:** The service launches a subprocess immediately after a database claim that may still belong to the caller's uncommitted transaction. A rollback cannot cancel the child.
- **Failure scenario:** With an existing committed READY artifact and valid confirmation/restore gates, a host executes dispatch inside `transaction.atomic()` and subsequently raises. The claim rolls back to READY; the child, scheduled after rollback, can still restore the database because it does not require a committed RESTORING claim. Paper interleaving; no subprocess or restore executed.
- **Evidence:** `_atomic_claim_restore(artifact)` is followed directly by `subprocess.Popen([... "quickscale_backups_restore", str(artifact.pk), ...])`; there is no `on_commit` registration or atomic-context rejection. Child READY eligibility is independent of tracking status.
- **Refutation:** Compare-and-swap prevents duplicate claims only after commit. Confirmation, privilege and file gates authorize the operation, but do not bind it to caller commit. Restore locking serializes children without cancelling rolled-back intent. Current admin autocommit masks this only for that caller; the public service remains host-callable.
- **Fix:** Dispatch from `transaction.on_commit`, preserving spawn-failure state/error reporting in the callback; alternatively explicitly reject enclosing transactions before claiming if synchronous spawn failure must remain part of the API. **Effort:** Small.
- **Fix files:** backups `services.py`, dispatch tests. **Depends on:** none.
- **Verification:** Outer rollback must invoke no child; outer commit invokes exactly one; spawn failure leaves a recoverable claim/error. Exercise nested savepoint rollback too.
- **Fix risk:** Deferred spawn errors occur after caller commit and need explicit logging/state rollback. Do not imply that this local fix supplies a durable cross-process delivery protocol.
- **Detection signal:** Restore process/log appears despite rolled-back dispatch request, while artifact tracking remains READY.
- **Deliberate?** No atomic-context restriction or justification found; comments claim atomic dispatch exclusion but omit the commit boundary.


### Finding 7: CRM list serialization performs per-row database lookups

**ID:** `crm-list-n-plus-one` · **Status:** open

**S3 · Moderate × Common · generated CRM API.** `serializers.py:129–136,246–258,390–399,523–548` (company/stage counts, contact/deal tags and owner membership); `views.py:284–300` rebuilds querysets and retains only `select_related`. Ordinary 50-contact pages or 25-deal pages where every deal has an owner add at least 50 SQL reads. Declared prefetches neither survive that rebuild nor satisfy fresh `Tag.all_objects.filter(...)` calls. Pagination bounds rows but does not batch these round trips; actual latency is unmeasured.

**Fix / verification:** Annotate scoped counts/membership and prefetch scoped tags to cached attributes; preserve prefetches when scoping. Assert query count stays bounded from 1 to 50 rows and retain cross-tenant redaction assertions. **Effort:** Small. **Confidence:** High for query multiplicity, static end-to-end trace. **Depends on:** none. Long-standing; no intentional performance trade-off found.


### Finding 8: Concurrent notes can move contact recency backwards

**ID:** `crm-contact-timestamp-regresses` · **Status:** open

**S3 · Moderate × Common · generated CRM.** `models.py:244–260`, `ContactNote.save`: A inserts note at t1 and pauses; B inserts at t2>t1 and updates the contact; A then unconditionally writes t1. The API exposes/orders by an older `last_contacted_at` although the newer note remains stored. No parent lock or conditional timestamp update exists in the model/view/serializer path; ordinary concurrency is not an extra speculative precondition.

**Fix / verification:** Conditional atomic update only when timestamp is null or older; replay the A/B interleaving and assert max(t1,t2). **Effort:** Small. **Confidence:** High, paper interleaving; no runtime race executed. **Depends on:** none. Fix risk: preserve existing behavior when editing an old note (currently no update). Introduced in `f5af17719`.


### Finding 9: Blank optional fields prevent form submission

**ID:** `optional-blank-form-fields` · **Status:** open

**S3 · Moderate × Common · generated Forms React page.** `FormRenderer.tsx:41–75,86–90,109–113`, `buildZodSchema` / defaults: optional email/URL or min-length/regex text is wrapped in `.optional()` but seeded with `''`. An untouched optional URL therefore rejects an otherwise valid submission before any POST; backend accepts blank optional values (`forms/serializers.py:221–240`). Success tests fill the optional website. Pure Zod 4.6.7 checks reproduced blank rejection versus undefined acceptance; independently cold-verified.

**Fix / verification:** Permit empty strings for non-required fields or normalize before typed validation; test blank optional email/URL/constrained text still submits while nonempty invalid values fail. **Effort:** Small. **Confidence:** High. **Depends on:** none. Preserve server string payload shape; long-standing since `c0dea7237`.


### Finding 10: Incremental Docker apply rejects its own running backend

**ID:** `cli-up-rejects-own-running-port` · **Status:** open

**S3 · Moderate × Common · local development Compose.** `development_commands.py:528–549`, `up`, and `docker_utils.py:459–477`: the unconditional bind-only port check rejects an already running backend from this same project. Ordinary option change → `quickscale apply` with `docker.start=true`, or `quickscale up --build`, fails before Compose can reconcile; stop services and retry is the workaround. The apply startup adapter performs no regular shutdown first. The port-conflict test covers a busy port without ownership, whereas docs promise existing-project apply usually needs no manual restart.

**Fix / verification:** Recognize the same project's existing port owner or delegate publication conflict detection to Compose; test running-own-backend succeeds and unrelated process conflict remains clear. **Effort:** Small. **Confidence:** High, source/paper trace; no Docker execution. **Depends on:** none. Long-standing port check (`3483bac43`).


### Finding 11: Publish endpoints turn overlong fields into HTTP 500

**ID:** `publication-model-bounds` · **Status:** open

**S3 · Moderate × Common · generated blog/listings publish APIs.** Blog `services.py:221–243,301–319,335–347,415–425`; listings `services.py:82–130`. An authenticated member submits title length201 with nonempty content/description. Type/nonempty validation passes; PostgreSQL varchar200 rejects insertion; the declared publish error maps it to500. Blog tags>50, featured alt>200 and listing location>200 share the class. Model constraints prevent corruption, so this is recoverable bad input and false incident noise. No upstream serializer/full_clean fills the gap; independently cold-verified.

**Fix / verification:** Validate constrained scalar fields and generated slugs before persistence, returning shaped400 field errors; assert boundary200/201 and tag50/51. **Effort:** Small. **Confidence:** High, paper trace. **Depends on:** none. Do not change valid duplicate-slug409 handling. Full class locations: blog services/model fields above; listings services/model fields above.


### Finding 12: Publish retry overwrites the original dependency backup

**ID:** `publish-prepare-overwrites-recovery-backup` · **Status:** open

**S3 · Moderate × Common · maintainer toolchain.** `prepare_publish.py:305–355`, `prepare_pyproject` / `restore_pyproject`: unconditional copy at328 replaces an outstanding backup before the no-change return. A failed/interrupted publish exits before shell restoration (`publish.sh:344–405,419–476`); retry prepares already-rewritten TOML, losing the original local path dependencies. Two prepares then restore reproduced non-original bytes in an isolated temporary fixture. Git/manual edits provide recovery; this is not release-pipeline compromise.

**Fix / verification:** Preserve/refuse an outstanding backup and add failure/interrupt cleanup to shell publication. Assert repeated prepare plus restore returns byte-identical original. **Effort:** Small. **Confidence:** High, reproduced. **Depends on:** none. Comment's “most recent unedited copy” rationale is stale on retry: the second copy is already edited. Long-standing `d95eda065`.


### Finding 13: Admin bulk deletion leaves deleted social content cached

**ID:** `social-cache-bulk-invalidation` · **Status:** open

**S3 · Moderate × Common · generated social admin/public payload.** `admin.py:43–108` inherits the standard `delete_selected` action; invalidation exists only in model instance `save/delete` (`models.py:143–155`). Warm a published list, bulk-delete its links/embeds in admin, and the public payload continues returning deleted entries until cache TTL (default300 seconds). Django's queryset delete bypasses the instance delete override; no social delete signal or admin queryset invalidation fills the gap.

**Fix / verification:** Invalidate each affected org's keys on commit from `delete_queryset` or model post_delete; test warm-cache → actual admin bulk action → public list excludes deleted content. **Effort:** Small. **Confidence:** High, framework source and live action traced. **Depends on:** none. Prior watchlist promoted on demonstrated current action reachability, not an asserted new incident; no recorded team acceptance blocks re-evaluation.


### Finding 14: Partial social URL saves retain stale public destinations

**ID:** `social-save-update-fields-derived-state` · **Status:** open

**S3 · High × Rare · social model API for host applications.** Baseline Common plus one unverified host partial-save caller. `models.py:125–149`, `BaseSocialItem.save`, recomputes normalized/provider/embed fields but forwards unchanged `update_fields`. Set a different valid same-provider URL on an existing link and `save(update_fields=['url'])`; reload and public `SocialLinkRecord.from_model` still returns the old normalized URL. Full admin saves mask this in current first-party callers; public Django model consumers control partial saves.

**Fix / verification:** Include derived fields when their inputs are partially saved, respecting empty update_fields no-op; reload then assert public link/embed payload reflects the new URL. **Effort:** Small. **Confidence:** High, end-to-end source plus Django6.0 update_fields semantics. **Depends on:** none. Fix risk: avoid accidentally persisting unrelated in-memory edits.


### Finding 15: Backup subprocess changes valid database passwords

**ID:** `dr-password-whitespace-stripped` · **Status:** open

**S3 · High × Rare · generated PostgreSQL backup/restore with a valid whitespace-bearing role password; quick win.** `primitives.py:291–309`, `_resolve_postgres_connection_parameters`, strips PASSWORD before assigning PGPASSWORD, although URL parsing preserved it (`_connection.py:154–161`). Django/privilege preflight can authenticate with the exact password while pg_dump/pg_restore fails with the altered one. No credential was read or used; legitimate edge password class only.

**Fix / verification:** Preserve password bytes instead of stripping; assert synthetic leading/trailing whitespace survives both command builders. **Effort:** Trivial. **Confidence:** High, source trace. **Depends on:** none. No normalization justification found; long-standing `f5da1b36b`.


## Safeguard matrix

V = verified in source at named layer; U = unverified, with missing evidence; N/A = inapplicable for the stated reason. These are safeguard populations, not statements that every method in a partially read population is clean.

| Population | Authentication / authorization / object scope | Input / output / CSRF | Resource controls | Atomicity / audit / exceptions |
|---|---|---|---|---|
| Org HTML/JSON management | V LoginRequired/session auth; OrgRoleMixin/API base; member/invite identifiers constrained to org | V Mapping/forms/allowlists; template encoding; session CSRF | V invite user/org throttles; U gateway/global limits | V org/invite locks; once-only acceptance; U comprehensive write audit; `spa-org-selection-session-stale` session binding |
| Tenant scopes / scoped query consumers | V manager ContextVar + FORCE-RLS; current session membership rechecked; operator explicit | N/A transport checks on internal helper; V caller-role checks on request entry | N/A no outbound work in scope primitive | `orgs-contextvar-leak-on-db-error`; V HTTP finally resets; U host caller context |
| Auth profile/delete | V self-object + login; deletion owner/provider guards | V profile allowlist, allauth email route, CSRF; deliberate reauth watch | U external allauth/proxy throttles not re-proven; provider deadlines sampled | V deletion coordination/owner locks; U full retention/provider policy |
| Billing APIs | V session + owner permission; organization-filtered reads/writes | V explicit payload handling, CSRF; N/A caller price authority (plan loaded server-side) | V pagination; U complete SDK/proxy total deadlines | V credit/org locks, reference uniqueness, checkout reservations/provider keys; event history |
| Stripe / Resend webhook | V raw-byte signature; no ambient session authority | V signature TTL/constant-time where local; malformed payload handling; N/A CSRF for signed transport | V generated Django body default; deliberate no webhook throttle; U external ingress limits | V event ID uniqueness + locks, forward-only status; V event history; pre-signature settings watch |
| Blog/listings publish + uploads | V member role, resolved org FK/scope | V Mapping/type/image byte+dimension checks; `publication-model-bounds`; V sanitized Markdown, CSRF | V publish throttle, upload caps | V transaction + scoped slug uniqueness; U failed-file-write ownership cleanup; U promised write audit absent |
| Blog/listings public page/feed | V explicit public System-org or active-org context | V eager template render and sanitized output; safe GET so CSRF N/A | V pagination/feed20 | N/A idempotency for read; U service runtime cache behavior |
| CRM7 viewsets + stats/actions | V shared session/role + explicit org filtering; related FK/owner membership | V ModelSerializer types/allowlists, CSRF; JSON encoding | V page25/50; `crm-list-n-plus-one`; U bulk input/outer gateway max | V bulk SQL update; `crm-contact-timestamp-regresses`; U audit promise |
| Forms public schema/submit | V deliberately anonymous; always System org | V Mapping/text/choices/required/custom validators/honeypot; `optional-blank-form-fields`; N/A ambient CSRF auth | V submit throttle/generated body cap; U gateway rates | V submission/value atomic writes, on_commit side effects; U exact external delivery |
| Forms admin/export/retention | V viewer/member, target-org scope; audited operator escape | V patch allowlist; CSV formula neutralization incl headers | V pagination/iterator200; U historical-field cardinality | V iterator restores scope; V retention anonymizes IP+agent; U comprehensive deletion obligations |
| Social public/admin/model | V public System-org payload and org cache keys; operator admin policy | V URL/provider/model validation, safe payload; V admin CSRF | V configured TTL; N/A public list remote fetch | `social-save-update-fields-derived-state`, `social-cache-bulk-invalidation`; V ordinary save/delete on_commit cache invalidation |
| Analytics | V viewer dashboard; anonymous-ID configuration; no tenant data query | V startup config, JSON HTML escaping; N/A safe read CSRF | U vendor shutdown/aggregate deadline | N/A once-only: explicitly best effort; V initialization/capture failure log |
| Storage/inventory | V staff-only Markdownx; owner keys; inventory single capability + command-only audited scope | V safe paths/formats/size/dimensions/symlink checks; N/A web CSRF on local command | V streaming/spooling; U live cloud IAM/limits | V partial provider-delete errors fail; V report-only inventory; U row-level media lifecycle |
| Backup admin / commands / public service | V model permission/trusted-match upload; exact confirmation + env/role guards | V root/path/checksum/private0700/0600; V admin CSRF; N/A local command CSRF | V process timeout; same-host lock; U cross-host exclusion | V pg_restore transaction; `dr-restore-dispatch-before-commit`, `dr-capture-records-unapplied-migrations`, `dr-forward-migrate-restricted-role`; V metadata relink errors visible |
| CLI apply/update/remove/up/generator | N/A remote request auth; local operator; V config/module/path checks | V explicit argv, no shell in traced paths; V prompts/locks | V subprocess deadlines; U every Git/network subprocess deadline | V apply staging/update journal; `cli-remove-leaves-path-dependency`, `cli-up-rejects-own-running-port`; V failure exit paths |
| Maintainer migration | N/A request auth; operator-controlled source/destination | V distinct roots, disposable-recipient/stage checks, static launcher grammar | V verification subprocess timeout | V clean-tree guard, partial-report failure; U hard-crash recovery outside staged regeneration |
| CI / publish | V read token default; publish OIDC/job env; U external protections | V SHA-pinned actions, fixed-scope artifact; N/A browser CSRF | U full workflow total deadline; V scanner timeouts/checksums | V same-run build→artifact→publish; `publish-prepare-overwrites-recovery-backup`; V gates fail; U external publisher policy |

Additional negative-space cells: outbound CLI/DR commands have explicit command timeouts in traced adapters; actual TLS/provider SDK deadline/retry combinations are **U** (read SDK/client wrappers only partially), not blanket clean. Scheduled backup/prune/retention is operator-run, with disabled-trigger guards and dry-run where destructive; deployment cron overlap/replica schedule is **U**. Sensitive-store retention is V only for declared form metadata/account-handler paths, U for downstream contracts and restore-erasure continuity. Backup completeness/media-under-concurrent-write/key availability have no real drill evidence and remain U. Readiness/liveness startup contract was inspected; external routing/probe enforcement is U. No sessions/subscriptions instant-revocation guarantee was invented.

## Fix order and batching

1. Fix backup migration identity and forward migration role in separate PRs/tests, coordinating shared DR tests. Neither depends on the other; both are needed for trustworthy recovery. Address dispatch commit timing separately in backups services.
2. Fix tenant-scope cleanup with its PostgreSQL regression. This has no dependency on DR or UI work. Security details are in the private companion.
3. Remove dependency pruning/rollback is one CLI PR; busy-own-port handling is a separate independent PR. Coordinate any shared lifecycle fixture edits.
4. Workspace navigation is one frontend PR across both selectors. Blank optional fields is independent form code.
5. Batch CRM query serialization/queryset changes, with a constant-query-count check; timestamp conditional update can land separately.
6. Batch blog/listings publication bounds as one class fix. Batch social derived partial-save fields separately from bulk-delete cache invalidation; both touch model tests, so serialize shared-line edits.
7. Publish backup preservation and failure/interrupt cleanup land together with repeated-prepare regression. Password preservation is the Trivial quick win.

No hard finding-to-finding dependencies. Each PR should include its named regression check; broad cleanup is unnecessary. No chain-driven severity escalation was established.

## Per-subsystem verdicts

- **Org/tenant core:** exposed scope/permission/middleware/control-plane files read fully; `orgs-contextvar-leak-on-db-error`, UI session-binding defect. Deletion internals only partially read.
- **Auth:** profile/deletion entry paths clean for inspected invariants; underlying provider cleanup sampled, no blanket whole-module verdict.
- **Billing:** no new closeable defect in fully read credits/locks/webhook/view paths; provider transformations/retries partially read.
- **Blog/listings:** exposed production files read; `publication-model-bounds`; updated media ownership/purge delta has no new confirmed defect.
- **CRM:** exposed files/serializers read; query multiplicity and timestamp findings.
- **Forms:** backend paths clean at inspected validation/CSV/retention safeguards; frontend optional blank defect.
- **Notifications/analytics:** no new qualifying defect in fully read views/services and delivery/webhook/settings paths; provider runtime/retention remains partial/unverified.
- **Social:** model/admin/public paths read; partial-save and bulk-delete invalidation findings.
- **Storage/backups/DR:** storage guards inspected without new qualifying defect; DR applied identity, forward role, dispatch timing and password findings; large report/admin portions partial.
- **CLI/core generator:** removal and own-port findings; recovery/adoption mechanisms inspected, several internals sampled.
- **Maintainer/release:** repeated-prepare recovery finding; workflow trust checks clean for inspected source; external policy unverified.
- **Frontend/devtools:** traced org/form paths produce findings; remaining UI/AST rewrites sampled, no whole-subsystem clean claim.

## Clean sweeps and rejected candidates

- Missing migration on resumed apply was **killed**: successful step12 already ran migrations through `up`; the isolated helper result was real but its alleged schema failure was not.
- Production HttpOnly-CSRF-cookie concern was **killed**: generated index injects a meta token and the client reads it before cookies.
- Zod format `.min` crash was **killed** by installed4.6.7 source and pure experiment; format schemas expose the method.
- Duplicate blog/listing slug creation is protected by scoped UniqueConstraint and savepoint-aware conflict handling; check-then-act alone is not duplicate-data proof.
- Lazy template/RLS context concern was **killed** by eager render inside public org scope; CSV streaming explicitly restores tenant/operator context.
- CSV formula injection was **killed** by lstrip-aware neutralization on every header/cell. Markdown/analytics script injection was **killed** by sanitization/JSON HTML escaping in traced paths.
- Webhook spoofing/duplicate status races were **killed** by raw signature, unique event, locking and status-rank safeguards. Notifications' system-wide store is explicitly excluded from tenant enrollment.
- The old live-lock expiry, non-atomic restore, private-file permissions, media traversal, owner-deletion, profile-email and scoped invoice/credit defects retain their fixes at inspected anchors; per-ID log follows.
- Arbitrary uploaded restore was **killed** by exact size+checksum matching to a trusted catalog artifact and staging. Catalog-authority corruption remains a watch, not a caller-upload bypass.
- Scanner B104 is a port-availability bind probe, not a listening service. B608 in migration settings is diagnostic prose, not SQL execution. `mark_safe` hits have bounded/runtime-reversed inputs or HTML-safe JSON encoding. Generator autoescape exception is deliberate for code output; no current tainted HTML sink established. Broad catch probes either fail with an explicit caller error or are declared best-effort inventory. First-party subprocess/assert remainder is sampled; no claim every low scanner hit was fully adjudicated.
- Historical secret signatures returned documented fixtures/example classes and suppression ledgers; no live credential established. This is targeted tree/history inspection, not fresh full-history scanner clearance. No dependency advisory finding was invented from the lock or old audit.
- Test changes that newly mock adoption checks are local recovery-test isolation; real check/acceptance tests still execute the guard. No global safety-test bypass established.

## Structural smells

- Restoring an old database also rewinds deletion/tombstone authority; independent erasure authority and replay-before-serve require a recovery ownership/contract decision (architectural `media-ownership-unmodeled`).
- DR route/service labels are not bound to database transport: local adapter dispatch ignores the named remote target. Honest remote execution/target ownership is a boundary/control-flow decision; alternatively refuse unsupported database routes in a contained follow-up after scope is agreed.
- Notification email effect and state commit lack durable once-only dispatch/retry ownership; crash-after-send and on_commit-loss fixes require a delivery protocol, not a new local catch.
- Media-row replacement/deletion and failed database writes can orphan objects; universal lifecycle cleanup needs an explicit ownership contract. Existing org purge does handle declared owner prefixes.
- Apply recovery progress is not intrinsically bound to changed desired intent; architectural finding owns that recovery contract. The refuted duplicate-migration branch does not duplicate it.
- Generator-wide autoescape-off needs validated context discipline for mixed source/HTML templates; no concrete live injection found.

## Tooling gaps

- Real PostgreSQL role-separated recovery fixture should test installed-versus-applied migration identity, forward restore and transaction-dispatch rollback (`dr-capture-records-unapplied-migrations`, `dr-forward-migrate-restricted-role`, `dr-restore-dispatch-before-commit`). Current mocked migration success cannot catch the role mismatch.
- A shared context-scope failure regression should assert restoration after setup/body/cleanup errors, including None/nesting (`orgs-contextvar-leak-on-db-error`).
- Installed/applied removal fixture should check no dependency points at deleted module paths and rollback includes lock files (`cli-remove-leaves-path-dependency`); same-project running-container fixture covers `cli-up-rejects-own-running-port`.
- Browser/session test must cross SPA selection and flat backend content (`spa-org-selection-session-stale`); route-only assertions miss it. Table-driven blank/required/typed fields catch `optional-blank-form-fields`.
- Constant query-count checks plus timestamp interleaving assertion catch the two CRM findings. Boundary-field tests cover the collapsed publication class.
- Public-model save(update_fields) and actual default admin delete action regressions cover both social findings. Repeated publish prepare/failure restoration and synthetic password-preservation checks catch the remaining local defects.

## Watchlist and accepted trade-offs

Twenty-two carried watchlist IDs; **no team-accepted current items**. “Not fired / unverified” means the source trigger was evaluated but deployment/incident facts are unavailable; it never means an external safeguard or absent exposure was verified. Two previous watch IDs moved to Findings because fresh evidence/gate correction establishes current liveness.

| ID | Concern / failed gate today | Trigger | This pass |
|---|---|---|---|

| `apply-yes-auto-confirms-destructive-remote` | `--yes` takes the destructive/remote prompt's default `True` (stale-volume removal, local migrations, Railway deploy); the stale-volume prompt also defaults to removal | an automation uses `quickscale apply --yes` on a Railway-linked or Docker-starting project expecting only non-destructive prompts; a stale-volume removal surprises an operator | **not fired**: behavior explicitly documented; no new incident/authorization-policy change supplied. |
| `orgs-role-mixin-checks-request-org` | `OrgRoleMixin.dispatch` checks `resolve_request_org()` while `get_organization()` prefers the URL slug | a new path sets `request.org` on `/orgs/<slug>/` for a non-superuser | **not fired**: shipped management routes are exempt from middleware org assignment; no conflicting ordinary-user setter traced. |
| `backups-upload-restore-by-model-permission` | uploaded-dump restore needs `change_backuppolicy` + `QUICKSCALE_BACKUPS_ALLOW_RESTORE=true` | that permission granted to non-superuser staff while restore is enabled | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `single-sync-worker-vendor-calls` | one sync worker plus Stripe's default stalls all requests | A latency incident or supported deployment workload demonstrating capacity exhaustion with the one-worker default. | **not fired / runtime unknown**: one-worker default remains. Corrects prior inverted trigger: more workers mitigate this particular concern, rather than cause it. |
| `social-config-error-served-200` | DRF payload views return 200 with `str(exc)` | a new raise of `SocialConfigurationError` | **not fired**: service catches the exception, but no current settings raise site; uncaught template payload exceptions have a stable503 boundary. |
| `account-deletion-hook-exception-text` | undeclared reconcile hooks flash `str(exc)` | a documented host extension point for that hook | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `deploy-existing-settings-module-never-corrected` | deploy keeps an existing `DJANGO_SETTINGS_MODULE` | an older Railway service fails to boot | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `orgs-provider-id-check-blocks-migrate` | the conformance ERROR blocks `check`/`migrate` (deliberate) | a contract-vintage step that does not list it | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `crm-stage-seed-lost-on-commit-failure` | an `on_commit` seed failure leaves an org without stages | a report of an org without stages | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `development-workflow-intermittent-root-500` | one unreproduced 500 on `/` in E2E | a recurrence with a traceback | **not fired / recurrence unknown**: no new traceback or fresh-cache incident supplied; no runtime reproduction attempted. |
| `core-e2e-poetry-cache-install-candidates` | Poetry "Unable to find installation candidates" | a recurrence with a fresh cache | **not fired / recurrence unknown**: no new traceback or fresh-cache incident supplied; no runtime reproduction attempted. |
| `orgs-personal-membership-not-owner` | any membership in an `is_personal` org is treated as the user's personal org | an invitee in a personal org plus a switch back to solo mode | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `orgs-purge-unclassified-models` | the purge plan covers marker-derived tenant models; a plain `organization_id` project model survives | a project adds such a model and the CI isolation check is bypassed | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `tenant-admin-org-selector` | `TenantModelAdmin` trusts a POST/GET org UUID; superuser-only staff is a policy | a non-superuser staff account is created | **not fired / deployment unknown**: explicit selector remains unchecked for membership; documented operator-only staff policy is the premise, not a runtime authorization guard. |
| `billing-webhook-payload-retention` | `WebhookEvent.payload` stores full Stripe customer/invoice PII; org purge declares `SKIP` | a customer erasure/retention policy covers webhook payloads | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `billing-provider-erasure` | no Stripe Customer/invoice deletion after account/org removal | a privacy policy or contract requires provider-side erasure | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `billing-refunds-disputes` | `charge.refunded`, `charge.dispute.created`, `invoice.voided` are ignored | the product adds refunds/disputes to the billing contract | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `auth-email-verification-none` | the auth module ships `ACCOUNT_EMAIL_VERIFICATION="none"` with open registration | a capability is granted on an unverified email match | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `auth-account-deletion-no-reauth` | the account-delete POST needs only session + CSRF | a threat model requires elevation for irreversible self-service deletion | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |
| `notifications-pre-signature-db-read` | Webhook settings lookup precedes signature verification; mirror-present path does existence plus row lookup and may synchronize fields. | sustained unauthenticated traffic to the webhook endpoint | **not fired / traffic unknown**: source verified; corrects prior “one exists()” claim. Deliberate no throttle by convention26. |
| `media-storage-orphans` | deleting a blog/listing media row directly leaves its object behind; the org purge now deletes declared media and leaves a durable purge record, but row-level cleanup has no storage path | an erasure/retention obligation covers media objects | **not fired / obligation unknown**: org purge now deletes owner prefixes with tombstone retry and writes a durable record outside the restored database; direct row replacement/deletion and restore continuity remain broader lifecycle concerns. |
| `backups-artifact-path-trust` | download/restore/purge treat a restored row's paths as authoritative | a crafted/restored DB row reaches the backup admin | **not fired / unverified externally**: source mechanism remains; no new trigger evidence supplied. |


## Questions that would change severity

1. Are non-superuser staff granted tenant-admin or backup-policy change permission while restore is enabled? This promotes `tenant-admin-org-selector` / `backups-upload-restore-by-model-permission`; current operator-only policy is testimony, not an enforced selector check.
2. Do deployed host workers catch database errors around `org_scope`, or wrap restore dispatch in transactions/ATOMIC_REQUESTS? This removes the single unverified caller precondition for `orgs-contextvar-leak-on-db-error` / `dr-restore-dispatch-before-commit` and can raise S2→S1.
3. Do any deployments use multiple restore hosts, pooling modes, or independently enforced target/restore routing? This changes operational exposure of the DR structural smells and lock assumptions; a target safeguard outside this repository must be identified.
4. Have real erasure/media retention obligations or sustained unsigned-webhook/vendor-latency incidents begun? This can promote `media-storage-orphans`, billing-retention/provider-erasure, `notifications-pre-signature-db-read` or `single-sync-worker-vendor-calls` after workload/policy verification.
5. Has an older Railway settings override or the root500/Poetry fresh-cache symptom recurred with logs? This settles the corresponding carried deploy/E2E watchlists.

No new team answers were supplied. Historical “no delegated staff/no live uploads” statements were not treated as current verified answers; the two promoted watches were settled by current source/API reachability, not deployment testimony.

## Coherence hand-offs

- `organizations.md` says regular users have exactly one org and no switcher, while Sidebar/API/create implement multiple-org selection; the behavioral defect is `spa-org-selection-session-stale`, and policy prose should reconcile with that fix.
- Core/developer command groups outside plan/apply/update/remove still use raw operator prompts. No new consequential divergence proven; companion coherence audit owns the consistency decision.
- Existing companion handoffs for read-only admin computed fields, unmatched webhook policy, generated email fallback and tenant-admin default remain resolved at inspected mechanisms; operator authority and no-webhook-throttle choices retain their documented premises.

## Reconciliation log



- 2026-11-03 — pass `9b337c33` (v90); prior audited SHA `1edc5293` (v90); delta `1edc5293..9b337c33`
  is 28 commits (17 non-merge, 15 first-parent). Prior full text is in git history.
- 2026-11-03 — **prior resolved, still resolved (fix anchors re-read):** the six fixes from the
  prior pass — `react-shell-route-capturing-group`, `notifications-admin-recipient-count`,
  `notifications-webhook-unmatched-event`, `generated-email-fallback-domain`,
  `tenant-admin-default-org`, `generated-project-automation-local-only` — plus the 43 resolved IDs
  recorded in the prior log: `billing-subscription-checkout-metadata-key-too-long`,
  `crm-deal-owner-cross-tenant`, `media-s3-fixed-path-overwrite`, `orgs-admin-can-demote-owner`,
  `generated-compose-called-production-runs-debug`, `generated-redis-cache-missing-client`,
  `forms-null-optional-field-500`, `billing-webhook-status-applied-out-of-order`,
  `billing-invoice-payment-failed-unscoped`, `billing-credit-services-missing-org-scope`,
  `billing-debit-not-idempotent`, `billing-checkout-double-submit`,
  `backups-restore-drops-own-artifact-row`, `backups-prune-no-keep-last`,
  `backups-restore-not-atomic`, `backups-creation-lock-expires-live`,
  `auth-profile-email-change-desync`, `cli-remove-accepts-path-traversal`,
  `dockerignore-bakes-local-backups`, `cli-apply-force-never-forces`,
  `e2e-generated-ci-contract-stale-grep`, `publish-pypi-no-skip-existing`,
  `media-image-decode-before-dimension-cap`, `orgs-bulk-delete-leaves-zero-owners`,
  `orgs-admin-org-delete-blocked`, `orgs-slug-new-shadows-route`,
  `backups-validate-action-view-permission`, `backups-dump-files-world-readable`,
  `backups-filename-second-resolution-collision`, `forms-csv-export-materializes-all-values`,
  `forms-option-values-not-validated`, `generated-readme-examples-invalid`,
  `billing-zero-credit-plan-webhook-loop`, `auth-deletion-logs-pii`,
  `beta-migrate-existing-recipient-no-dirty-guard`, `notifications-message-status-aggregate-race`,
  `forms-retention-skips-null-ip-rows`, `backups-run-under-runtime-role`,
  `allow-bypassrls-serving-undetected`, `migrate-runs-per-replica`,
  `templates-local-media-production`, `templates-healthcheck-liveness`,
  `media-sync-manifest-traversal`. No regression found in the delta.
- 2026-11-03 — `braces-build-time-advisory`: **withdrawn** (prior disposition; advisory withdrawn
  upstream).
- 2026-11-03 — **prior watchlist carried (trigger not fired):** `contract-content-check-unread` and
  `apply-yes-auto-confirms-destructive-remote` are new this pass; the 23 prior items —
  `orgs-role-mixin-checks-request-org`, `backups-upload-restore-by-model-permission`,
  `single-sync-worker-vendor-calls`, `social-config-error-served-200`,
  `account-deletion-hook-exception-text`, `deploy-existing-settings-module-never-corrected`,
  `orgs-provider-id-check-blocks-migrate`, `crm-stage-seed-lost-on-commit-failure`,
  `development-workflow-intermittent-root-500`, `core-e2e-poetry-cache-install-candidates`,
  `orgs-contextvar-leak-on-db-error`, `orgs-personal-membership-not-owner`,
  `orgs-purge-unclassified-models`, `tenant-admin-org-selector`,
  `billing-webhook-payload-retention`, `billing-provider-erasure`, `billing-refunds-disputes`,
  `auth-email-verification-none`, `auth-account-deletion-no-reauth`,
  `notifications-pre-signature-db-read`, `media-storage-orphans`,
  `backups-artifact-path-trust`, `social-cache-bulk-invalidation` — all carried with the trigger
  evaluations above.
- 2026-11-03 — `postcss-selector-parser-build-time-advisory`: **retired** (the React theme lock
  resolves 6.1.5; the advisory was already retired in the prior pass). No new dependency hit was
  verified this pass.
- 2026-11-03 — `cli-headless-gap` (architectural structural smell recorded in the prior technical
  audit): **resolved** by SA335's shared `--yes`/`--non-interactive` contract; the prior technical
  audit's structural-smell line is removed from the current document, and the non-interactive path
  is in the matrix and clean sweeps.
- 2026-11-03 — **new open:** `region-drift-hint-bulk-adopts-manual-steps` (S2, VI). Reproducer and
  fix are in the finding; the scratch recorder check recorded all 72 declared steps for one
  `apply_contract_adoption` call and only the two `managed` steps for the mechanical path.
- 2026-11-03 — **new watchlist:** `contract-content-check-unread` (dormant; no step declares a
  check) and `apply-yes-auto-confirms-destructive-remote` (deliberate/documented).
- 2026-11-03 — **fact correction:** the working-tree architectural audit's "72 steps / 124 nested
  adoption entries" is not reproducible from `project_contract.yml`; the measured count is **72
  steps / 135 nested entries**, matching `migration_upgrade_path.md`. The companion should correct
  its figure on its next reconciliation.
- 2026-11-03 — reconciliation counts: prior open **0**; prior resolved **49** (43 + the six recent
  fixes); prior withdrawn **1**; carried watchlist **23**; prior accepted **0**; regressed **0**;
  superseded **0**; new open **1**; new watchlist **2**; new accepted **0**; retired **0**. Total
  open **1** (S2 1 · S3 0); watchlist **25**.
- 2026-11-04 — `region-drift-hint-bulk-adopts-manual-steps`: **resolved**. The status/apply
  remediation and the `--confirm-contract-adoption` help state the flag's scope and name
  `quickscale status` as the manual-step list; the concurrent-apply retry repeats the original
  command; both pinned tests assert it. Total open **0**; watchlist **25**.
- 2026-11-04 — `contract-content-check-unread`: **resolved**. Adoption evaluates each manual step's
  check before the state write, and all 55 manual steps declare one. Watchlist **24**.
- 2026-11-04 — `media-storage-orphans`: **carried**. The org purge now deletes blog and listing
  objects under the organization's owner prefix after the row transaction commits, and a failed
  delete is retried through the tombstone. Row-level media deletion and restore reconciliation
  remain uncovered; arch `media-ownership-unmodeled` stays open for SA339. Watchlist **24**.
- 2026-11-04 — **structural smells resolved (SA336 c4).** Generated-project contracts record a
  step only when its proof passes: verified manual targets and informational steps record with no
  flag, the confirmation records only passing steps and proceeds for one invocation, and a
  no-delta `apply` refreshes a present managed region whose body drifted or has no recorded hash.
  The flag-based adoption and region-refresh smells are removed.
- 2026-11-04 — `generated-contract-adoption-unverified`: **resolved** (SA336 d). The acceptance
  probe runs the real `update` path against an existing 0.90.0-pinned project with no
  `--confirm-contract-adoption`; it records `sa334a` from the pin, leaves the managed URLconf and
  user-owned views unchanged, and resolves the request-only shell routes from the installed package.
  The retired capturing pattern is the control, and an unchanged manual target still blocks a plain
  run unrecorded. The live two-version update remains unexercised. Watchlist **24**.


### Independent fresh pass — 2026-11-04, e885a107

The previous log above is preserved verbatim. Current index contains only open/watchlist/accepted items; resolved historical IDs live here. Prior header snapshot was used only after independent enumeration.

- 2026-11-04 — `region-drift-hint-bulk-adopts-manual-steps`: resolved (fix retained; current proof/hint code re-read; no regression in delta).
- 2026-11-04 — `contract-content-check-unread`: resolved (fix retained; current proof/hint code re-read; no regression in delta).
- 2026-11-04 — `apply-yes-auto-confirms-destructive-remote`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `orgs-role-mixin-checks-request-org`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `backups-upload-restore-by-model-permission`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `single-sync-worker-vendor-calls`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `social-config-error-served-200`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `account-deletion-hook-exception-text`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `deploy-existing-settings-module-never-corrected`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `orgs-provider-id-check-blocks-migrate`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `crm-stage-seed-lost-on-commit-failure`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `development-workflow-intermittent-root-500`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `core-e2e-poetry-cache-install-candidates`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `orgs-contextvar-leak-on-db-error`: promoted (current reachable public API/action; prior liveness gate was too narrow; source not newly introduced).
- 2026-11-04 — `orgs-personal-membership-not-owner`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `orgs-purge-unclassified-models`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `tenant-admin-org-selector`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `billing-webhook-payload-retention`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `billing-provider-erasure`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `billing-refunds-disputes`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `auth-email-verification-none`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `auth-account-deletion-no-reauth`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `notifications-pre-signature-db-read`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `media-storage-orphans`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `media-storage-orphans`: **carried** (SA339 b groundwork). The org purge writes a durable record provisionally inside its top-level transaction and marks it committed at the commit boundary, so a failed write rolls the purge back and an aborted purge is never read as committed; a caller-owned outer transaction or disabled autocommit is refused before deletion. Row-level media deletion and restore re-application remain uncovered; arch `media-ownership-unmodeled` stays open for SA339 (c). Watchlist **22**.
- 2026-11-04 — `backups-artifact-path-trust`: carried (trigger not evidenced fired; source/available context checked; external/runtime uncertainty retained in watchlist).
- 2026-11-04 — `social-cache-bulk-invalidation`: promoted (current reachable public API/action; prior liveness gate was too narrow; source not newly introduced).
- 2026-11-04 — `allow-bypassrls-serving-undetected`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `auth-deletion-logs-pii`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `auth-profile-email-change-desync`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-creation-lock-expires-live`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-dump-files-world-readable`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-filename-second-resolution-collision`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-prune-no-keep-last`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-restore-drops-own-artifact-row`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-restore-not-atomic`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-run-under-runtime-role`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `backups-validate-action-view-permission`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `beta-migrate-existing-recipient-no-dirty-guard`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-checkout-double-submit`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-credit-services-missing-org-scope`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-debit-not-idempotent`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-invoice-payment-failed-unscoped`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-subscription-checkout-metadata-key-too-long`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-webhook-status-applied-out-of-order`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `billing-zero-credit-plan-webhook-loop`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `braces-build-time-advisory`: withdrawn (prior upstream withdrawal retained; no new advisory asserted).
- 2026-11-04 — `cli-apply-force-never-forces`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `cli-headless-gap`: resolved (structural hand-off closure retained; current adoption/interaction mechanism inspected).
- 2026-11-04 — `cli-remove-accepts-path-traversal`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `crm-deal-owner-cross-tenant`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `dockerignore-bakes-local-backups`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `e2e-generated-ci-contract-stale-grep`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `forms-csv-export-materializes-all-values`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `forms-null-optional-field-500`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `forms-option-values-not-validated`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `forms-retention-skips-null-ip-rows`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `generated-compose-called-production-runs-debug`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `generated-contract-adoption-unverified`: resolved (structural hand-off closure retained; current adoption/interaction mechanism inspected).
- 2026-11-04 — `generated-email-fallback-domain`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `generated-project-automation-local-only`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `generated-readme-examples-invalid`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `generated-redis-cache-missing-client`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `media-image-decode-before-dimension-cap`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `media-ownership-unmodeled`: carried (structural smell remains open in companion; not a resolved technical finding).
- 2026-11-04 — `media-s3-fixed-path-overwrite`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `media-sync-manifest-traversal`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `migrate-runs-per-replica`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `notifications-admin-recipient-count`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `notifications-message-status-aggregate-race`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `notifications-webhook-unmatched-event`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `orgs-admin-can-demote-owner`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `orgs-admin-org-delete-blocked`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `orgs-bulk-delete-leaves-zero-owners`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `orgs-slug-new-shadows-route`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `postcss-selector-parser-build-time-advisory`: retired (prior patched-lock disposition retained; lock read, no current advisory claim).
- 2026-11-04 — `publish-pypi-no-skip-existing`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `react-shell-route-capturing-group`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `templates-healthcheck-liveness`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `templates-local-media-production`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `tenant-admin-default-org`: resolved (historical fix retained at inspected current mechanism; source-only verification, no runtime test asserted).
- 2026-11-04 — `dr-capture-records-unapplied-migrations`: new open (S2; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `dr-forward-migrate-restricted-role`: new open (S2; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `cli-remove-leaves-path-dependency`: new open (S2; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `spa-org-selection-session-stale`: new open (S2; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `dr-restore-dispatch-before-commit`: new open (S2; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `crm-list-n-plus-one`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `crm-contact-timestamp-regresses`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `optional-blank-form-fields`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `cli-up-rejects-own-running-port`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `publication-model-bounds`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `publish-prepare-overwrites-recovery-backup`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `social-save-update-fields-derived-state`: new open (S3; independent fresh sweep, confirmed/rechecked).
- 2026-11-04 — `dr-password-whitespace-stripped`: new open (S3; independent fresh sweep, confirmed/rechecked).

Reconciliation counts against the previous current index: prior open0; still-open0; newly resolved0 (two already-resolved IDs reverified); regressed0; withdrawn0; watchlist promoted2; watchlist carried22; new open13; retired0 current watch items; total open15. Historical resolved/withdrawn/retired dispositions above remain in the log. Concurrent source drift was rechecked and fingerprinted in snapshot-final.json before this deliverable was written.
