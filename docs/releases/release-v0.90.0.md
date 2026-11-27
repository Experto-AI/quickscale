# Release v0.90.0 — Post-Cutover Maintenance

**Date:** 2026-11-11 · **Status:** Prepared release artifact

## Summary

The generated `showcase_react` starter resolves patched versions of `zod`, `undici`, and
`minimatch`, builds through Tailwind 4, and its form schema uses the zod 4 API; a freshly generated
project's full and production dependency audits report no known vulnerabilities. The release also
consolidates the post-0.89 maintenance pass — generated-project contract steps verify and record
themselves, uploaded media is owner-scoped and an organization purge deletes its owned objects,
backup capture refuses to run while migrations are pending, an interrupted apply resumes only for
the intent that started it, and organization selection follows the recorded one-organization
policy — and moves every QuickScale-defined environment variable to the `QS_` namespace. The first
design-system steps ship the UI kit's component classes, template partials and widgets, a Django
form renderer with vendored icons, SEO head helpers and module sitemaps, and the htmx response
rulebook. The starter theme retires the React single-page application: every page is a Django
template on the kit, the client seam and its page tests are gone, and analytics is a static
build-time module.

Existing projects adopt the current frontend dependency files together; the zod upgrade is a
major-version change that touches the generated form schema. Managed files and marker-paired
regions refresh under `quickscale apply` and `quickscale update`, while `quickscale status` reports
a missing marker pair or a modified region body as drift. Deployments re-set every renamed
environment variable from the per-environment list in the Railway guide.

## Highlights

- **Patched React theme dependencies.** A fresh `showcase_react` project resolves zod 4.6.7,
  undici 8.12.x, and minimatch 11.0.x, with no known vulnerabilities in the full or production
  audit.
- **The generated theme builds with Tailwind 4.** A fresh `showcase_react` project compiles
  through `@tailwindcss/vite` with `oklch()` design tokens mapped through CSS `@theme`, and a
  managed `@source` list emits utilities written in project and embedded-module templates; an
  existing project adopts the design-layer and token changes as a manual contract step.
- **The UI kit ships component classes.** A fresh `showcase_react` project emits the
  version-stamped managed `frontend/src/quickscaleUi.css`, carrying the QuickScale UI kit's
  `@layer components` classes for the v1 component set on the design tokens, with widget state
  expressed only through Radix's attributes; the theme entry imports it.
- **The generated shell renders on the kit.** A fresh `showcase_react` project's
  `templates/base.html` renders its header, main region, flash messages and footer through the
  `qs_ui` partials with a project-owned navigation and no module slot, and `settings/base.py`
  sets `FORM_RENDERER` so `{{ form }}` and allauth forms render on the kit field templates.
- **The starter theme retires the SPA.** A fresh `showcase_react` project renders its dashboard,
  profile, settings and module pages as Django templates on the `qs_ui` kit; the React shell, the
  client seam (`quickscaleSeam.*`) and the SPA page tests are gone, analytics loads as a static
  build-time module from `base.html`, and existing projects adopt the change through the
  `sa390-spa-retirement` contract step.
- **Modules declare the kit contract and the stylesheet is checked.** Every module manifest
  declares `ui_contract: v1`, generation refuses a missing or unsupported contract, and
  `quickscale check` fails while the managed `frontend/src/quickscaleUi.css` stamp differs from
  the installed `quickscale-ui` version; `quickscale apply` rewrites the managed file.
- **Kit partials render the component set.** The `qs_ui` template tags and Alpine widgets render
  buttons, badges, cards, alerts, form fields, pagination, header, footer, flash messages, dialog,
  dropdown, tabs, toast, table, empty state, loading indicator, avatar and breadcrumb on the kit
  classes, with Radix state attributes and WAI-ARIA keyboard behavior; `QS_UI_EXTRA_VARIANTS` adds
  project-declared variants that a sync test checks against the stylesheets.
- **Django forms and icons render on the kit.** A fresh project sets
  `FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"`, which renders `{{ form }}`,
  `{{ form.as_p }}` and allauth forms with kit labels, controls, help text and error alerts;
  `{% qs_icon %}` inlines the vendored Lucide icon set on `currentColor` and rejects an unknown
  name.
- **Untouched optional form fields submit.** A generated React form accepts a blank optional email,
  URL, minimum-length or regex field instead of blocking the submission, while required blanks and
  invalid non-empty values still fail.
- **Organization selection is session-backed.** The generated SaaS shell shows the active
  organization without a switcher and offers no second-organization create action; opening a
  workspace is a full document navigation through `/orgs/<slug>/select/`, which records the active
  organization before the SPA loads, so flat blog, listings, and CRM content follow it.
- **Organization lists keep every page.** The organization JSON API returns one bare page sized by
  `QS_ORGS_ORGANIZATIONS_PER_PAGE`, and the generated theme follows pages to the empty
  page, so a multi-membership account keeps every workspace reachable.
- **SEO context and sitemaps ship.** The generated `templates/base.html` renders a page's `seo`
  context through `{% qs_head %}` (title, description, canonical URL, Open Graph fields and optional
  JSON-LD), and blog and listings views pass that context; filtered and page-2+ lists are `noindex`
  with a canonical to the unfiltered page, and `/blog/sitemap.xml` and `/listings/sitemap.xml` list
  their public URLs.
- **Non-interactive CLI runs.** `quickscale plan`, `apply`, `update`, and `remove` accept
  `--yes`/`--non-interactive` and answer each prompt with its declared default, so CI and upgrade
  automation run without reproducing a keystroke sequence.
- **Generated error mail has a real sender.** Production settings derive `DEFAULT_FROM_EMAIL`,
  `SERVER_EMAIL`, and `ADMINS` from the notifications module's applied sender when it is
  installed, and otherwise leave `ADMINS` empty unless `ADMIN_EMAIL` is set.
- **Uploaded media is owner-scoped and purged with its organization.** New blog, listing, avatar and
  Markdown editor uploads are stored under an `org/<organization-uuid>/` or `user/<id>/` prefix, and
  an organization purge removes its owned objects after the row transaction commits; object keys
  written before this change remain readable.
- **Backup capture refuses an unapplied schema.** A capture stops before writing a dump while the
  database has an unapplied migration, so the recorded migration identity always describes the
  captured schema; a fully migrated capture is unchanged. The privileged backup URL must also name
  the same database as the running project, and a malformed backup URL reports only its variable and
  parse-error class, never the URL or its credentials.
- **Purge history lives in the database.** A completed organization purge writes its history row
  in the same transaction as the deletion, and a database restore re-applies the recorded history
  of every retained report of the same source so a recovery point captured before a purge cannot
  resurrect the organization; a media sync also
  requires the recorded file-effects completion. The retired
  `QS_PURGE_AUTHORITY_DIRECTORY` and `QS_ALLOW_LOCAL_PURGE_AUTHORITY` names fail the generated
  settings at startup, and an existing file journal imports once with
  `quickscale_orgs_import_journal_history --directory <journal path>` after the retired names are
  removed from the environment.
- **Purge and recovery operations exclude each other.** The organization purge, a database
  restore and media sync take one PostgreSQL advisory lock on the target database over the direct
  backup connection for the whole operation, so they exclude each other across hosts; a routed
  media sync locks the target service's database when the target runtime supplies one, and a lease
  file from an earlier release still blocks during the transition. Restore and media sync re-run
  the purge-history preflight after acquiring the lock, so a completed erasure is not resurrected
  by an overlapping recovery point. A refused operation reports that another lifecycle operation is
  running and asks the operator to wait.
- **An interrupted apply resumes only for the same intent.** `quickscale apply` binds the desired
  configuration and invocation options before the first step and refuses a changed, legacy or
  newer-format recovery before embedding; `--discard-recovery` starts a reviewed fresh apply and
  rolls back no local or remote effect.
- **Docker apply resumes only a verified target.** `quickscale apply` records the effective Compose
  model, daemon, volume identities and PostgreSQL connection after startup; a migration-only retry
  re-proves that live evidence and the namespace owner before it migrates, while a changed, missing
  or unsettled target refuses and names the settlement procedure. A first provision that attempted
  startup without saved evidence keeps its vacancy guard, and standalone `quickscale up` still
  migrates.
- **Desired configuration writes are atomic.** `quickscale plan` and `quickscale apply` stage the
  selected configuration file beside its destination and publish it with one replacement, so a
  failed write keeps the previous bytes, permissions, owner and access ACL and the file reopens
  through the same parser; a dangling output link is published only when its path can reach the
  new file. A force apply preserves the selected file, a configuration symlink at the project
  root with a target-root link chain, a target-root directory alias through which the selected
  external file or link is reached, and a referent at the project root or outside the project.
  Before rendering or backup it refuses a referent below the project root, a link inside a
  project directory even when its final referent is external, a chain that depends on a project
  directory the swap would move, and a selected path or referent path through more than 20
  symlinks (the selected link itself is not counted). A chain that overlaps generated entries is
  refused after rendering and before the backup; the writer refuses a changed destination or
  retargeted link before its replacement, and a desired-source change saved while the project is
  rendered is refused by the post-render reread before publication. The publication probe and
  recognized stale-stage cleanup can run before force-swap admission.
- **Contract steps verify and record themselves.** Managed files and marker-paired regions refresh
  on `quickscale apply` and `quickscale update`, verified manual steps and informational steps record
  without `--confirm-contract-adoption`, and a package-only step records when the project's
  lockstep `quickscale-core` pin already carries it; `quickscale status` reports missing or modified
  regions and recorded steps whose targets no longer verify.
- **A project's own running stack is reconciled.** `quickscale up` and `quickscale apply` accept a
  port already published by this project's Compose backend and let Compose restart or recreate it;
  a port held by an unrelated process still fails with the conflict guidance.
- **Read-only admin views and tenant defaults render.** The shared read-only admin mixin honors a
  subscriber's declared `readonly_fields`, and a platform operator with no selected organization
  sees the System organization's rows or the sole non-personal organization's, with non-operators
  staying fail-closed.
- **Module behavior keeps derived state current.** CRM lists keep a flat query count as a page grows,
  contact recency only moves forward, blog and listing publish requests validate their model bounds
  before persistence, untracked webhook events are acknowledged, and social partial saves and admin
  bulk deletes keep the public payload current.
- **htmx responses follow the kit rulebook.** `quickscale_ui` ships `django-htmx` response helpers
  and middleware for out-of-band flash messages, `HX-Redirect` completing submits and login
  redirects, no-swap 403 permission messages, 422 invalid forms and parent-page redirects for
  fragment URLs; a fresh generated project declares `django-htmx`, installs both middleware
  entries in that order, and renders the shell's single `#qs-messages` region; a kit script sets
  htmx's `responseHandling` table and `quickscale_ui.testing.htmx_request` sends the browser's
  headers from tests.
- **Environment variables use the `QS_` namespace.** Core, CLI, deploy and module settings read
  `QS_RUNTIME_DB_URL`, `QS_PRIVILEGED_COMMAND`, `QS_<MODULE>_*` and the other `QS_` names, a
  retired `QUICKSCALE_*` or `RUNTIME_*` product name is no longer read, and a retired module
  setting refuses startup instead of falling back; the dedicated backup URL is `QS_BACKUPS_DB_URL`,
  and repo tooling uses `_QS_*`.

## Breaking changes

- **Environment variables use the `QS_` namespace.** Every QuickScale-defined `QUICKSCALE_*` and
  `RUNTIME_*` product variable is now `QS_*`; a retired product name is no longer read, and a
  retired module setting refuses startup instead of falling back. Module settings use
  `QS_<MODULE>_*`, the dedicated backup URL is `QS_BACKUPS_DB_URL`, and repo tooling uses `_QS_*`;
  operators re-set each deployed variable from the per-environment list in the Railway guide.

- **The website-migration tool refuses a pre-Tailwind-4 design.** A donor generated before this
  release must adopt the `sa365-tailwind4-theme` contract step before migrating; the tool names
  that step and mutates nothing. Automatic donor-design conversion is a later milestone.

- **Update's continue prompt defaults to yes.** Pressing Enter at `quickscale update`'s
  "Continue with update?" prompt proceeds, and a declined prompt now exits nonzero like the other
  automated commands instead of returning success.

- **zod 4.** The theme's form schema moves from zod 3 to zod 4 and uses `z.email()`/`z.url()` for
  typed fields. A project that keeps its earlier `frontend/src/components/forms/FormRenderer.tsx`
  or lockfile will fail type-checking or keep resolving the advisory-affected packages; adopt the
  four dependency files together.

- **An account creates one organization.** Ordinary organization creation through `/orgs/new/` or
  `/orgs/api/` succeeds only while the account has no organization membership; a second create
  returns a validation error, writes no organization or membership rows, and leaves the
  active-organization session unchanged. Invitation acceptance, Django admin, and
  `quickscale_orgs_create_site_org` remain separate operator or invitation paths.

- **Ordinary workspace switching leaves the generated shell.** Fresh `showcase_react` generations
  show the active organization without a selector and remove the organizations page's create
  action. A retained legacy multi-membership account opens a workspace through the document route
  `/orgs/<slug>/select/`, which records the session before the SPA reloads. Existing projects keep
  their user-owned theme files until they adopt `OrgSwitcher.tsx`, `OrgListPage.tsx`,
  `useModules.ts`, and the current orgs module mount.

- **The organization list API returns a bare page.** `GET /orgs/api/` no longer wraps memberships
  in `{"organizations": [...]}`. It returns one page sized by
  `QS_ORGS_ORGANIZATIONS_PER_PAGE` (default 50), ordered by organization name then id, and
  answers `[]` past the end. A client that reads the old envelope, including a retained user-owned
  `useOrgs.ts`, sees no organizations until it adopts the paged consumer.

- **An interrupted apply resumes only for the same intent.** An apply started by an earlier version
  or with a changed desired configuration refuses to resume before mutation. `--discard-recovery`
  starts a fresh apply and rolls back no local or remote effect; the recovery ledger is not reused.

- **Backup capture requires a fully migrated database.** A capture now fails before writing a dump
  while a migration is pending; migrate first, then capture.

- **A declined terminal prompt exits nonzero across the CLI.** `quickscale push` and
  `quickscale deploy railway` report a failed status when the operator declines a preflight or
  confirmation prompt, matching the documented exit contract; an optional choice or a completed
  no-op still succeeds.

- **Billing reconciliation reports provider failures.** `quickscale_billing_reconcile_checkouts`
  keeps later organizations' progress and prints its summary before exiting nonzero when a Stripe
  lookup fails or a malformed provider response occurs; a live or pending reservation and a
  successful dry run remain successful outcomes.

- **A failed DR surface fails the command.** `quickscale dr execute` stores and prints the same
  aggregated report and reports failure when a selected surface ends `failed` or `partial`;
  completed surfaces, intentional skips, and `manual_required` surfaces keep their documented
  outcomes.

## Upgrade steps

1. Rename each deployed environment variable to its `QS_` name from the per-environment list in
   the Railway guide. A `QUICKSCALE_*` or `RUNTIME_*` product name is no longer read, and a retired
   module setting refuses startup instead of falling back; module settings use `QS_<MODULE>_*`, the
   dedicated backup connection reads `QS_BACKUPS_DB_URL`, and repo tooling uses `_QS_*`.
2. Adopt the Tailwind 4 design-layer contract first (the project contract step
   `sa365-tailwind4-theme`): convert `frontend/design/tokens.css` to the CSS entry with `oklch()`
   tokens and `@theme inline`, remove `frontend/design/tailwind.preset.js`,
   `frontend/tailwind.config.js`, and `frontend/postcss.config.js`, upgrade `tailwindcss` to 4,
   add `@tailwindcss/vite` to `frontend/package.json` and `frontend/vite.config.ts`, and make
   `frontend/src/index.css` import `../design/tokens.css` and the managed
   `./quickscaleSources.css`. The step also adopts the current Dockerfile frontend-builder stage,
   which copies the project root into the image so Tailwind sees `templates/` and embedded
   `modules/<name>/`, and lists the shell and module-stylesheet token conversions. The
   website-migration tool refuses a donor whose frontend design source predates Tailwind 4 and
   names this step; adopt it before migrating. Automatic donor-design conversion is a later
   milestone.
3. Compare and adopt the current `frontend/package.json`, `frontend/pnpm-workspace.yaml`,
   `frontend/pnpm-lock.yaml`, and `frontend/src/components/forms/FormRenderer.tsx` together. The
   workspace override resolves `minimatch` 11; the lock resolves the patched `zod` and `undici`
   versions; and the form schema uses the zod 4 API.
4. Run `pnpm install --frozen-lockfile` and rebuild the frontend with `pnpm build`.
5. Compare and adopt the current `settings/production.py` email block. The block remembers the
   sender a module projects onto `DEFAULT_FROM_EMAIL` before installing Django's localhost
   fallbacks, and `ADMINS` uses that sender or an explicit `ADMIN_EMAIL`, staying empty when
   neither exists.
6. Replace scripted keystroke sequences with `--yes`/`--non-interactive` on `plan`, `apply`,
   `update`, and `remove`; unattended removal continues to use `--force`.
7. Adopt the managed UI kit classes. First isolate the user-owned shell: compare and adopt the
   current `templates/base.html` and `templates/social/{link_tree,embeds}.html` classes,
   renaming `qs-main`, `qs-messages`, `qs-alert`/`qs-alert-*` (including the dynamic
   `message.tags` suffix), `qs-footer` and the social fallback `qs-card` to their `qs-shell-*` /
   `qs-social-card` names, and update the matching inline selectors. Add
   `@import "./quickscaleUi.css";` to `frontend/src/index.css` after the `quickscaleSources.css`
   import, commit the edits, then run `quickscale apply` (or `quickscale update` when the project
   embeds modules) so `frontend/src/quickscaleUi.css` is written and the
   `sa367-kit-component-classes` step is recorded; rebuild with `pnpm build`. A project that
   adopts the kit base shell (step 16) skips the shell-class rename; that step replaces those
   classes with the `qs_ui` partials.
8. Compare and adopt the current `frontend/src/components/forms/FormRenderer.tsx` so an untouched
   optional field submits its empty string while required blanks and invalid non-empty values still
   fail, then rebuild the frontend with `pnpm build`.
9. Compare and adopt the current `frontend/src/components/orgs/OrgSwitcher.tsx`,
   `frontend/src/pages/orgs/OrgListPage.tsx`, and `frontend/src/hooks/useModules.ts` to remove the
   ordinary workspace selector and route workspace opening through the orgs module's
   `/orgs/<slug>/select/` document path; update the embedded orgs module so the route exists.
10. Update the embedded orgs module and adopt the current `frontend/src/hooks/useApi.ts`,
    `frontend/src/hooks/useOrgs.ts`, `frontend/src/pages/orgs/OrgListPage.tsx`, and
    `frontend/src/components/orgs/OrgSwitcher.tsx` together: the API returns one bare page and the
    hook follows pages until the empty page. Replace user-owned imports of the removed
    `OrgListResponse` type with `OrgSummary[]`, then rebuild the frontend with `pnpm build`.
11. If an interrupted `quickscale apply` from an earlier version exists, review `quickscale.yml` and
    re-run with `--discard-recovery` to start a fresh apply; the old recovery ledger is refused
    rather than resumed.
12. Migrate a project before capturing a backup: a capture with a pending migration now refuses
    instead of recording a schema identity it did not capture.
13. Update automation that invokes `quickscale push` or `quickscale deploy railway` and treats every
    exit as success: a declined terminal prompt now exits nonzero, while a completed no-op still
    exits zero.
14. Update automation that invokes `quickscale_billing_reconcile_checkouts`: a provider lookup
    failure or malformed response exits nonzero after the retained progress and summary, while a
    live or pending reservation and a successful dry run remain successful outcomes.
15. If a project app subclasses `AbstractListing` (for example a `PropertyListing`), generate and
    apply an additive migration for its concrete model after updating the embedded listings
    module. The inherited `slug_history` and `ever_published` fields add columns to that table,
    and the module's migration covers only its own `Listing` model; serving the updated views
    against an unmigrated project table fails with an undefined column. Existing rows need no
    data backfill: a non-null `published_at` is still treated as published, and the first save
    after the upgrade also sets `ever_published`.
16. Compare and adopt the current `templates/base.html` and `<package>/settings/base.py`: the shell
    renders its header, main region, flash messages and footer through `{% qs_header %}`,
    `{% qs_main %}`, `{% qs_messages %}` and `{% qs_footer %}`, keeps the `title`, `extra_css`,
    `content` and `extra_js` blocks plus the project-owned `nav`, and adds `FORM_RENDERER =
    "quickscale_ui.forms.QuickScaleFormRenderer"` so forms render on the kit field templates; add
    any Social or Embeds navigation links by hand. Also compare and adopt
    `templates/social/link_tree.html` and `templates/social/embeds.html`: load `qs_ui`, render the
    enabled page's `<noscript>` notice with `{% qs_alert variant="info" %}`, and remove the
    retired `.qs-shell-main` override. Rebuild the frontend with `pnpm build`.
17. Update automation that invokes `quickscale dr execute`: a selected surface that ends `failed`
    or `partial` now reports failure after the aggregated report is stored and printed, while
    completed surfaces and intentional skips still succeed and a `manual_required` surface remains
    a reported follow-up.
