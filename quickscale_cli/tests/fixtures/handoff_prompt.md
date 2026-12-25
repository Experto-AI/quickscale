# Website migration handoff prompt

This recipient was produced by the fresh-first website migration (`make website-migrate-fresh`);
the deterministic file migration and local verification already ran. Complete the remaining
work below, then hand the recipient back to the maintainer.

- Mode: fresh-first
- Phase: fresh-first-executed
- Prompt version: 4
- Donor: <DONOR>
- Identity reconciliation: not required
- Runtime provenance: settings/production.py=donor, start.sh=recipient, Dockerfile=recipient
- Verification: 7 passed, 0 failed

## What was migrated

Steps completed:
- parse-cli-arguments
- run-preflight-validations
- validate-fresh-first-runtime-files
- load-project-identities-and-diffs
- build-planned-actions
- identity-reconciliation
- copy-custom-router-and-pages
- copy-custom-components-and-utilities
- copy-selected-django-files
- rewrite-pre-facade-production-settings
- copy-project-owned-apps
- register-and-mount-project-owned-apps
- sync-missing-path-dependencies
- merge-frontend-dependencies
- port-donor-design
- preserve-managed-recipient-files
- start-recipient-services
- stop-recipient-services
- run-verification-stack

Carried donor migrations:
- Copied donor project-owned apps into the recipient: (none). Donor migration carry: (none).

Recipient paths changed (15):
- `bap_web/context_processors.py`
- `bap_web/middleware.py`
- `bap_web/settings/production.py`
- `bap_web/sitemaps.py`
- `bap_web/urls.py`
- `bap_web/views.py`
- `frontend/design/brand/README.md`
- `frontend/design/fonts/README.md`
- `frontend/design/tailwind.preset.js`
- `frontend/design/tokens.css`
- `frontend/src/App.tsx`
- `frontend/src/assets`
- `frontend/src/components/layout`
- `frontend/src/pages/About.tsx`
- `pyproject.toml`

Diff summary:
- Module diff: donor-only=['social'], recipient-only=['(none)']
- Path dependency diff: donor-only=['quickscale-module-social'], recipient-only=['(none)']
- Frontend dependency merge: donor-only=['(none)'], version conflicts=['(none)']

Verification commands:
- `poetry lock` — passed
- `poetry install` — passed
- `pnpm install` — passed
- `pnpm build` — passed
- `poetry run python manage.py migrate` — passed
- `poetry run pytest` — passed
- `pnpm test` — passed

## Remaining work

- [ ] `triage-module-divergences` — Triage the donor's module divergences; the migration never copies donor module content verbatim, so each of the 1 differing path(s) is either module content the current version supersedes (keep the current content) or a real local edit to upstream or re-express as project-owned code.
      Paths: `modules/social/README.md`
      Rule: In-place edits under vendored module source are outside the extension contract: keep the current module content where the donor path is only an older copy, and upstream or re-express a real local edit, so the recipient is handed over with no edits under `modules/`.
- [ ] `adopt-production-deployment-contract` — Adopt the project contract's Railway deployment settings before deploying: the /ready/ route in urls.py; the /ready/ HTTPS-redirect exemption in settings/production.py; the production media refusal in settings/production.py. Copy the current /ready/ view and SECURE_REDIRECT_EXEMPT entry from the fresh scaffold, and add require_production_media_backend(...) to the donor production settings (or configure the storage module with S3). Delete the legacy root railway.json, which new services refuse and which on an existing service still overrides the stored settings until 2027-01-01. Record this adoption step locally with `quickscale update` or `quickscale apply`. Do not deploy from the throwaway recipient: the single operator-gated `quickscale deploy railway` runs from the merged candidate after the smoke checks, review and auto-deploy disable (see the deploy step below).
      Paths: `predeploy.sh`, `settings/production.py`, `urls.py`
      Rule: The generated project contract declares predeploy.sh and the /ready/ gate in .railway/railway.py, applied through `railway config plan`/`apply`; a migrated donor whose router or production settings predate that contract must adopt the bounded readiness/media guard and delete any legacy Config File before deploying.
- [ ] `run-local-smoke-checks` — Start the verified recipient, confirm the home page, admin, custom routes, and any installed public module pages.
      Paths: `.`
      Rule: Smoke-check every surface the live site serves before replacing any repository.
- [ ] `replace-existing-repository` — Copy the verified recipient into the real beta-site repository while excluding .git, media, .env, and poetry.lock.
      Paths: `.`
      Rule: Never copy `.git`, `media/`, `.env`, or `poetry.lock` between the donor and the real repository.
- [ ] `create-pr-and-merge` — Commit in the real repository, open a PR, review the diff, prove the intended project/environment/service IDs first, capture the service's recovery baseline (see deploy-and-verify), disable the service's auto-deploy, and merge after approval.
      Paths: `.`
      Rule: Merge exactly the reviewed and verified recipient with the service auto-deploy disabled; a merge must not trigger the first migrated deployment.
- [ ] `set-module-env-vars` — Configure any required Railway environment variables for newly adopted modules without storing secret values in the report. For each environment, prove the intended target first (the deploy-and-verify proof below). Before the first write, capture the same-target recovery record (settings readback fields, per-variable digests never values, volume mounts, source/path states, trigger state, generated-domain state), prove every value to be overwritten exactly restorable from a secured source, and stop on any unexpected or unproved inventory entry — the first record per target is the immutable rollback baseline; reuse that record when it already stands for the target. Then pin each write to the proved project, environment and service IDs, with --skip-deploys on every write so preparatory writes cannot deploy before the gated deployment. Stop before any variable removal: Railway 5.78 `variable delete` accepts no --skip-deploys and triggers a deployment of the service, so do not remove variables in this preparatory step — perform removal only as a separately gated operator action once that triggered deployment is safe.
      Paths: `modules/auth`
      Rule: Set only the modules' declared environment variables; never store secret values in the report or the repository.
- [ ] `deploy-and-verify` — Run the operator-gated `quickscale deploy railway` from the merged candidate after disabling auto-deploy. Install `railway-sdk` in the deploy environment first (`pip install railway-sdk`). Before deploying, always link the intended environment and prove it is active (the `isLinked: true` entry of `railway environment list --json`; project status alone does not prove the linked environment) with `.railway/railway.py` present and no `.railway/railway.ts` beside it, and record the project ID (`railway status --json`), that environment's ID and the app service ID, for every affected target. Reuse the immutable baseline record when one already stands for that target; otherwise, before disabling auto-deploy or any other remote mutation, capture the same-target recovery record (settings readback fields, per-variable digests never values, volume mounts, source/path states, trigger state, generated-domain state), prove every value to be overwritten exactly restorable from a secured source, and stop on any unexpected or unproved inventory entry — the first record per target is the immutable rollback baseline, later snapshots are labelled verification snapshots. Only when a service still carries a stored Config File path, record that path from the service settings, clear it separately with `railway config migrate cutover --service <app-service-name>` only after the deployment guide's inheritance-scope check proves every affected environment and the migration/handoff record contains recorded authorization for the selected environment and every affected inheriting environment (stop if the scope or that recorded authorization is missing from the record), with every affected inheritor's immutable baseline captured or verified before confirming the clear and verified again after any undo, and retain the `.railway/.cac-migration.json` snapshot the cutover writes archived as `<environment-id>-<app-service-id>.cac-migration.json` (copy it back to that fixed path before any undo); the deploy refuses at `railway config plan` until a set path is clear. If the service still carries a GitHub source, detach it in Railway before deploying and record the detachment in the migration/handoff record (the generated file omits source and the deploy refuses a plan that would clear it). Before invoking the deploy, pass a same-target structured preview (`railway config plan --json`) under Existing Services step 5 and stop when it failed, is destructive or out of contract, or the target cannot be proved — the CLI writes variables before its internal plan refusal. The deploy prints the config plan (refusing any destroy), applies it with `railway config apply --yes`, reads the live service settings back on the same verified project, environment and service IDs and refuses the upload unless they match the contract, and only then uploads with the verified IDs; retain the plan and apply output as apply evidence only — that same-target live readback, not the plan/apply output, proves the settings are live. Confirm migrations in logs and run production smoke checks.
      Paths: `.`
      Rule: A merge must not trigger the first migrated deployment: Railway watches the repository, and an auto-deploy does not apply the IaC service settings declared in .railway/railway.py. The first deploy runs through `quickscale deploy railway`, which proves the live settings by same-target readback against the verified link before uploading; plan/apply output alone proves only that apply ran.
- [ ] `keep-rollback-reference` — Keep the previous git and Railway deployment reference available until the new release is validated.
      Paths: (none)
      Rule: Retain the previous git and Railway deployment reference until the reseeded site is verified.

## Hard constraints

- Keep the donor project read-only; every change lands in the recipient.
- Never copy `.git`, `media/`, `.env`, or `poetry.lock` between the two trees.
- Do not hand-patch QuickScale-managed files such as `settings/modules.py`, `urls_modules.py`, and the generated wiring; regenerate them through the supported QuickScale workflow.
- In-place edits under vendored module source (`modules/<name>/`) are outside the extension contract: upstream them into the module or re-express them as project-owned code before the recipient is handed over.
- The migration merged the donor's declared frontend dependencies and reported every version conflict; keep the recipient's declared versions and add no dependency it does not already declare.

## Done criteria

- The recipient's `pytest` suite and frontend `pnpm test` suite pass.
- Local smoke checks pass for the home page, Django admin, custom routes, and any installed public module pages.
- Every remaining item above is completed and recorded in the migration ledger.
- The verified recipient is committed in the real repository and merged through review, with the deploy confirming migrations.
