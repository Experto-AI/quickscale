# Changelog

`CHANGELOG.md` is the canonical QuickScale release history index. Each published version pairs with one official release note in `docs/releases/`, linked from its GitHub tag. A release note prepared before the maintainer completes the manual tag/publish step must say so and must not imply publication. Use `docs/technical/roadmap.md` for active or unpublished release status. Entries are version-ordered.

## How to write an entry

Each version is **one line** — `- vX.Y.Z — <status/date> — [Title](docs/releases/release-vX.Y.Z.md). <what it consolidates>` — followed by indented sub-bullets, one per change. The version line must stay a single self-contained line: the publish workflow greps `^- vX.Y.Z` and uses that one line verbatim as the GitHub Release body. (A "not published" status in it must therefore be reworded before the tag is pushed.)

A sub-bullet is a **bold headline plus one sentence of observable behavior**, present tense, describing what is now true:

```
- **E2E memory guard.** Low-memory conditions override explicit xdist counts and force serial
  execution unless `_QS_E2E_NO_MEMORY_GUARD=1` is set.
```

Two sentences maximum. Name the setting, command, or file a reader would touch.

**Never put in a changelog entry:** ticket IDs (`SA160`, `TA67`, `EV-8`), commit SHAs, branch or worktree names, dates inside sub-bullets, test/pass/skip counts, coverage percentages, timings, exit codes, evidence paths, or review, attestation, and authorization status. No planning narration — rebalance passes, track moves, "retained partial", "ticket remains open", "no-verdict", what was superseded or corrected in a later pass.

Those belong elsewhere: planning and ticket state in `docs/technical/roadmap.md`; validation evidence in the release PR; process history in Git.

**The test:** if the change cannot be stated without naming a ticket or a run, it is process, not a change, and it does not go here. Write for someone upgrading QuickScale who never saw the work happen. One bullet per change — describe the end state only, not the path to it, and amend the existing bullet rather than appending a correction.

## Releases

- v0.91.0 — released 2026-12-29 — [Verified Updates and Canonical Origin](docs/releases/release-v0.91.0.md). Verifies embedded module updates against the delivered files, adds an optional canonical site origin, and consolidates the post-0.90 fixes across frontend builds, backups and restores, publication, analytics, Railway deploys, and the CLI.
  - **Orgs publication markers are applied as separate transitions.** Partial saves, first-publication stamping, republication and legacy marker inference keep their existing behavior; existing projects receive the split through a sealed Orgs update with no data migration or host edits.
  - **Blog post publication lives apart from media uploads.** Publish-payload validation and post creation live in their own support module behind the existing Blog service surface, so media uploads, post publication and error outcomes are unchanged; existing projects receive the split through a sealed Blog update with no data migration or host edits.
  - **Blog slug preparation is separate from saving posts.** Publication, partial saves, and the admin slug repair filter keep their existing behavior; existing projects receive the refactor through a sealed Blog update with no data migration or host edits.
  - **Over-complex functions are split behind their existing surfaces.** The routable-slug publication checks, contract-vintage supersession and module-convention findings, managed-region restore, and module-update finalize and wiring helpers run as named helpers behind their existing entry points, so publishing, rollback, refusal guidance and wiring regeneration outcomes are unchanged; existing projects receive the Listings split through a sealed module update with no data migration or host edits.
  - **Module settings checks cover newly added modules.** `make check-module-conventions` rejects scalar wrappers around manifest-typed reads in every discovered module, while direct reads and tuple copies of validated sequences still pass.
  - **Maintainer dependencies include patched sqlparse.** The root Poetry environment pins `sqlparse` 0.6.1 to address CVE-2026-112307, and the core collection regression checks module conftest names without relying on another test to set the import path.
  - **Blog imports preserve original dates and source identity.** `POST blog/api/import/` previews or atomically creates and updates Markdown posts by organization and source, defaults new posts to draft, and shares the publish and media throttle; existing projects update Blog and Orgs and apply the appended Blog migration before serving.
  - **Blog posts render code and blockquotes without activating authored HTML.** Fenced and inline code display literal characters, blockquotes render as quotes, and the post page neutralizes unsafe link and image destinations; existing projects receive the change by updating the embedded Blog module and redeploying.
  - **Solo Blog shows the same public posts before and after sign-in.** Both audiences see System-org posts, authorized new posts and media default to System, and post pages have padded cards and scrollable Markdown tables.
  - **Orgs mode is read through one published accessor.** Code that needs the configured solo/saas mode reads it through `is_saas_mode` in `quickscale_modules_orgs.public_context` instead of reading `QS_ORGS_MODE` itself, and orgs' own admin, view, middleware, redirect and staff-check code uses the same accessor, so both modes keep their existing behavior. Existing projects record the new orgs adoption step after updating the embedded orgs module.
  - **Adaptive context is smaller and task-specific.** The root and cross-domain hydration checks retain ownership, validation and review controls while detailed generated-project layout and upgrade references are read on demand.
  - **Maintainer validation fixtures follow current contracts.** The installed smoke plan supplies an explicit PostHog host, Social witness controls keep current declared content, the tenant registry includes the global UI report budget, and generated performance-budget tests pass Ruff formatting.
  - **A failed module addition no longer records unwired option changes.** When embedding stops partway, applied state keeps each existing module's previous option values and records only successfully embedded modules, so removing the failed module from `quickscale.yml` and re-running `quickscale apply` still wires pending option changes instead of reporting convergence over settings the project never received.
  - **PostHog host is required configuration with derived CSP origins.** The analytics ingestion host is the `posthog_host` value in `quickscale.yml` only — there is no environment override and no fallback host — and `quickscale plan`/`apply` and live startup refuse an enabled analytics block with a blank host. Generated projects derive the exact ingestion and assets origins from that host into both `script-src` and `connect-src` at apply time, so switching region is a `quickscale.yml` edit, an apply and a deploy with no code change, while browser analytics reads only the server-rendered config block, so no rebuild is needed either; existing projects record the new PostHog adoption step after updating the embedded analytics module and adopting the settings composition, browser block and reader it names.
  - **The PostHog browser reader ships as managed assets behind a shim.** Fresh projects record the managed reader implementation, its declaration pair, and the stable `frontend/src/analytics.ts` shim under the managed-file hash guard, while custom init options live in the user-owned `analyticsOverrides.ts` that regeneration never overwrites and unknown bytes at any managed path refuse untouched and unrecorded; existing projects hand-create the overrides file, hand-adopt the shim in the same pre-run commit as every other applicable prerequisite, then record the new manual adoption step and its managed companion on the one plain `apply`/`update` run.
  - **Module updates prove the delivered tree before publishing.** `quickscale update` checks the final tree of each updated module at or above the minimum of an active sealed step, even with `--allow-local-changes`. The Forms public-page metadata step checks the installed seal instead of embedded source text; custom shell and template adoption stay separate.
  - **Module embedding uses the configured module options.** `quickscale apply` embeds each module with the options already configured in `quickscale.yml`, so a configured analytics PostHog host carries into the embed validation instead of the manifest defaults alone.
  - **Installed modules prove their sealed delivery without the update journal.** A clean committed project proves its installed module tree against the sealed release from the recorded module receipt alone — after the journal is removed and with no Git writes — accepting LF and CRLF worktrees, excusing only the enumerated lockstep, wheel and preserved pin forms shared with the dependency writer, and refusing stale, edited and genuinely older seals by name while manual host actions stay separate declared steps; a seal failure is never acknowledgement-bypassable, with a corrected sealed candidate as the recovery for divergence and read repair plus re-proof for unreadable evidence.
  - **A sealed module can satisfy an adoption step without a text witness.** A non-optional `modules/<module>/` target that requires exactly that module and declares no other check verifies through the sealed-installation proof at or above the step's minimum release, so an unchanged sealed tree passes on LF and CRLF checkouts even after an upstream helper rename; a stale embed or unknown pin form fails naming the divergent paths, a wrong-module or optional target fails naming the shape defect, and a genuinely older intact seal fails naming the older receipt and required minimum; the Blog and Billing ordinary-settings steps and the storage inventory adoption step in this release use the form.
  - **Sealed embeds earn adoption credit through the CLI.** Admission, recording, recorded-evidence and status checks supply the sealed-installation proof to every sealed-module adoption check, so an intact sealed embed at or above the step minimum records through apply, update and deploy while an edited, stale, unsealed or genuinely older embed stays pending and an absent module stays inapplicable.
  - **Backups adoption steps check sealed modules.** The Backups policy-snapshot, catalog-maintenance boundary, restore-claim ownership, catalog-maintenance retention, partial media-sync failure and restored-snapshot relink steps prove the installed module tree against its seal instead of matching embedded source text, so a stale or older seal leaves the step outstanding and a previously recorded predecessor id stays readable.
  - **Analytics and Orgs adoption steps check sealed modules.** The Analytics settings-snapshot and dashboard staff-only steps and the Orgs site-wide path and partial-save publication steps prove the installed module tree against its seal instead of matching embedded source text, so a stale or older seal leaves the step outstanding and a previously recorded predecessor id stays readable.
  - **Social and Notifications adoption steps check sealed modules.** The Social public-page and missing-relation steps and the Notifications provider-retention, settings-snapshot and zero-send steps prove the installed module tree against its seal instead of matching embedded source text, so a stale or older seal leaves the step outstanding and a previously recorded predecessor id stays readable. The Social shell hook and page confirmations, the Notifications settings confirmation and the maintenance-route prerequisites remain separate operator actions.
  - **Sealed-embed lifecycle proof is regression-tested.** Public apply carries an unproved sealed embed to a proved one through embed, retry and provenance-repair recovery, recording the sealed step and advancing the contract version on re-proof, while acknowledgement alone never proves it; no production behavior changes.
  - **Absent sealed modules do not block contract adoption.** A sealed-module step for a module the project does not install is inapplicable — it is not pending, does not refuse admission, and is never recorded by automatic or confirmed runs — while an installed module's vintage still records and embedding the module later makes the step pending without lowering the recorded contract version.
  - **Fresh projects earn no sealed-module credit.** A fresh project snapshot withholds sealed-module step tokens until the adopted proof evaluates them, so an applicable withheld sealed step holds `contract_version` below its release while `project_contract` records the generation release; every other active step keeps its fresh stamp.
  - **A live package call can satisfy an adoption step without a text witness.** A manual step can declare a verified `package_call` target naming a facade symbol or a kit template tag, which passes only on a live call or binding of that symbol or a live tag invocation; comments, strings, dead branches, unrelated imports and raw settings sequences fail, and package pin proof still needs no project file; the canonical-origin adoption step is the first shipped use of the form.
  - **Sites can name one canonical origin.** Generated projects read the optional `QS_SITE_BASE_URL` origin through the settings facade and redirect only its exact `www` counterpart on GET and HEAD, and a counterpart missing from `ALLOWED_HOSTS` reaches the existing 400 instead of redirecting or serving a file, so public URLs built through `absolute_public_url` keep one origin on every host while billing returns and invitations stay on the request host; existing projects adopt the setting, the exact middleware line and position, and the `ALLOWED_HOSTS` guidance through the new manual adoption step proved by the live facade call.
  - **Blog and Listings canonicals use the configured site origin.** Page canonicals, images, JSON-LD, sitemap locations and Blog feed links build through `absolute_public_url`, so with `QS_SITE_BASE_URL` set they share that origin on every host while absolute CDN images and media-upload responses stay unchanged and an empty setting keeps the current URLs and the feed's Sites-row fallback; existing projects update the embedded Blog and Listings modules and record the two new sealed adoption steps, and feed readers may show recent posts once more because item GUIDs follow the moved links.
  - **Social, Forms and Billing canonicals follow the configured origin.** Their public page canonicals are built through `absolute_public_url`, so with `QS_SITE_BASE_URL` set they name the configured origin on every host and without it they keep the request host; billing checkout and portal return URLs stay on the request host. Existing projects receive the change through a sealed module update with no data migration or host edits.
  - **Live managed-region text can satisfy an adoption step without a whole-file text witness.** A manual step can declare a `managed_region` target naming a marker-paired region and the live text its body must carry; the marker pair must appear exactly once and in order and every declared line must be live inside the body, so commented, outside-marker and unmarked occurrences fail while custom code around the markers passes, and historical text forms keep their whole-file readings.
  - **Dockerfile frontend install and output copy are managed regions.** The generated Dockerfile carries its frontend dependency install and whole built-output copy in core-owned marker-paired regions with the current command text unchanged, refreshed by `quickscale apply`/`update` while custom lines outside the markers stay intact; existing projects insert the marker pairs and the conforming region bodies, then record the two new adoption steps (the whole-output step supersedes the earlier whole-file copy check, whose recorded credit stays readable), and a commented, outside-marker or legacy per-folder copy refuses at preflight.
  - **Compose frontend install is a managed region.** The generated `docker-compose.yml` carries its frontend install command in a core-owned marker-paired region with the current command text unchanged, refreshed by `quickscale apply`/`update` while custom lines outside the markers stay intact; existing projects insert the marker pair and the conforming region body, then record the new adoption step, and a commented, outside-marker or flag-trimmed command refuses at preflight.
  - **Generated image builds prove frontend install recovery and nested public assets.** A generated project image build recovers unattended when the first frontend dependency install attempt fails, a nested `frontend/public/` file is collected into the image and served through the production static path, and region sync on an adopted project fills the Dockerfile and Compose frontend regions while preserving custom lines outside the markers; no production behavior changes.
  - **Hosted harness suites and provisioning follow their single memberships.** Hosted verification runs the scripts harness suites once through the `check-gate-suites` job dependency with no standalone repeats, and PostgreSQL provisioning consumes the validated module roster instead of a second hand-kept count, so an approved new module joins provisioning and version checks with no further shell edit.
  - **Contract vintage gate compares the endpoint diff.** `make check-project-contract-vintage` compares the base and head trees instead of walking every commit between them, so a generated-project contract change still requires a fresh adoption step in the same change while merge resolutions and intermediate checkpoints are judged by their net effect; `--staged` keeps checking the index for pre-commit.
  - **Contract vintage verification runs hosted and at publication.** The endpoint-diff gate runs as a hosted job with a five-minute limit and a full-history checkout gating the test job, and re-runs on the publish path through the same job, while the local serial and parallel modes keep running it unchanged.
  - **Contract vintage gate recognizes structured-evidence shapes.** `make check-project-contract-vintage` recognizes verified `package_call`, `managed_region` and modaless sealed-module targets as exactly one check mode with the loader's value shapes, refuses a structured-evidence marker change under an existing step id even beside `prose_only: true`, and validates the fixed grandfathered-id boundary against the assembled declaration; the ownership-zone report classifies the new forms as contract seams or managed regions, and shipped declarations use the managed-region and sealed-module forms for the frontend-region, ordinary-settings and storage-inventory steps.
  - **Structured-evidence kinds are active for marked steps.** The contract vintage gate and the runtime reader refuse a marked manual step that declares text evidence over an embedded module target, refuse targets declaring zero or multiple check modes (a well-formed modaless sealed-module target excepted) and malformed supersession at every revision, and return identical verdicts on the same declaration fixtures, while unmarked historical steps keep their readings.
  - **Railway deploy service configuration is split by responsibility.** Environment-variable configuration, Railway plan rendering and refusal, submission evidence and deploy dispatch live in bounded sibling modules behind the existing service-config re-exports, so provider status, plan refusal messages and no-write outcomes are unchanged.
  - **DR restore completion is split by responsibility.** Restore source resolution and post-replacement completion (schema advance, purge replay, replay-marker finalization and artifact relink) live in bounded sibling modules behind the existing restore re-exports, so replay-marker, relink and do-not-rerun outcomes are unchanged.
  - **DR execute admission, dispatch and receipt recording are split by responsibility.** Preparation, surface dispatch and carried-evidence/receipt handling for `quickscale dr execute` live in bounded sibling modules behind the existing command surface, so routed restore, receipt and refusal outcomes are unchanged.
  - **Railway project and deploy entrypoints are split by responsibility.** Poetry lock consistency checks live in their own sibling module behind the existing project re-exports, and the Railway deploy command's pre-lock refusals, target proof and lock-check adoption run as named helpers, so deployment outcomes and no-write refusals are unchanged.
  - **Contract vintage gate readers share their declaration reads.** Manifest and module-vintage parsing, per-revision caching and the ever-declared sweep run through shared helpers behind the gate's existing interfaces, so declaration identity, published snapshots, eligibility and staged, merge and endpoint verdicts are unchanged.
  - **Staged contract vintage checks share one pipeline.** The staged gate's ordinary and
    merge-resolution paths run through shared helpers behind its existing `--staged` interface, so
    every staged refusal, inherited-merge check and verdict is unchanged.
  - **Malformed contract check targets refuse under any step id.** The contract vintage gate
    refuses a declared check target with zero or multiple modes, or a malformed mode value,
    under existing ids as well as new ones, in range and staged runs with inherited merge
    declarations included, while well-shaped shipped declarations keep passing.
  - **Contract vintage emission discovery shares its archive and cache reads.** Emission mapping and per-revision template sources extract each compared revision's tree through one archive helper, and all four per-revision and checked-out derivations cache through the shared memoizer, so mapping comparisons, fallback verdicts and staged, merge and endpoint outcomes are unchanged.
  - **Contract vintage step-class checks share their coverage helpers.** The step-class gate derives coverage, module-evidence binding and region confinement through shared helpers behind its existing `make check-project-contract-vintage` interface, so destination classes, module binding refusals and staged and endpoint verdicts are unchanged.
  - **Contract vintage recording and selection are split by responsibility.** Adoption recording (automatic and confirmed passes and the module-mint refusal) and step selection and filtering live in bounded sibling modules behind the existing contract-vintage re-exports, so evidence, credit and refusal outcomes are unchanged.
  - **Contract steps declare their evidence boundary.** The project-contract declaration index fixes the existing unmarked steps it grandfathers and the release that introduced the structured-evidence marker, and the loader refuses a step that is neither marked nor grandfathered at assembly, so a new step cannot silently keep a historical reading while every existing step keeps its current reading.
  - **Apply state snapshot and locked admission gates are split by responsibility.** Snapshot assembly lives in a bounded sibling module behind the existing `_state` re-exports and the under-lock gate sequence runs as named admission, refresh, delta-gate and finish stages, so fresh credit, resumed intent and partial-embed outcomes are unchanged.
  - **Apply provenance repair is split by responsibility.** Provenance repair and its deferred flush live in a bounded sibling module behind the existing `_context` re-exports, so no-op repair, deferred state-write and adoption outcomes are unchanged.
  - **Gate guidance derives membership from the registry.** The scripts and validation guides state hosted and local gate membership by linking the registry-generated gate roster and name `make check-gate-suites` as the owning invocation instead of expanding its recipe, and gate parity controls reject hosted claims for local-only gates, stated job totals, and serial suite expansions without worker or loadfile distribution.
  - **Blog posts publish only with a routable slug.** Publishing refuses a post whose slug and title cannot produce a routable slug while drafts keep a blank slug, legacy blank-slug posts are omitted from the index, category and tag pages, sitemap and RSS feed and listed in the admin for slug repair, and categories and tags without a slug render as unlinked text with no sitemap location. Existing projects record the sealed successor adoption step after updating the embedded blog module, and a stale or older Blog seal leaves that step outstanding while a previously recorded routable-slug id stays readable.
  - **Listings publish only with a routable slug, and filters keep the head in step.** Publishing refuses a listing whose slug and title cannot produce a routable slug while drafts keep a blank slug, legacy unroutable published listings are omitted from the list page, sitemap and rename redirects and listed in the admin for slug repair, and the public status choices offer only All and Published so every offered choice can match while an old sold query answers empty. Enhanced filter responses carry the page title, canonical and robots state and the current filter values, so filtering, clearing and history back/forward keep the results, URL, form and head aligned with a direct load without a page reload; existing projects record the new listings adoption step after updating the embedded listings module and the lockstep UI kit, and projects overriding the list template carry the head-state marker and enhanced Clear controls into their override or adopt the shipped template.
  - **Partial saves never publish through an unsaved status.** A Blog excerpt-only or Listings price-only save decides publication from the stored status, so setting `published` in memory without writing it leaves a draft unpublished and answering 404 with no publication timestamp or history, while a save that writes the status still stamps the first publication and a withdrawal still answers 410.
  - **Missing Social tables answer empty inside a tenant transaction.** A Social link-tree or embeds cache miss against a database where the module tables were never migrated returns the documented empty payload and leaves the surrounding transaction usable for later queries, while other database errors still propagate; existing projects record the new Social missing-relation adoption step after updating the embedded social module.
  - **Anonymous PostHog captures create no person profile, and browser analytics apply the recommended defaults and route-change pageviews.** Anonymous server captures send `options={"process_person_profile": False}` so no PostHog person is created while identified captures keep the default handling, and browser analytics initializes with `defaults: '2026-08-30'` and `capture_pageview: { path: true, search: true }` through the managed `frontend/src/analytics.ts` shim into the shipped reader in `frontend/src/quickscaleAnalytics.ts` (`parseAnalyticsPublicConfig`/`initializeAnalytics`), with custom init options in the user-owned `frontend/src/analyticsOverrides.ts`, over the server-rendered `quickscale-analytics` config block, capturing a pageview on first load and on client-side route changes; existing projects hand-create the overrides file with its shipped export, hand-adopt the shipped shim in the same pre-run commit, and run `quickscale update` (or `quickscale apply` when analytics is not embedded) to record the `analytics-reader-shim-adoption` manual step and its managed companion, with the reader and its companion `frontend/src/posthog-js.d.ts` declaration delivered as hash-tracked managed assets and unknown bytes at any managed analytics path refused untouched and unrecorded.
    Existing projects adopt this reader only as part of the combined PostHog adoption sequence in **PostHog SDKs are refreshed** below — CSP cutover, SDK refresh, and every other applicable non-deferable edit in the same clean tree, then the command for this project (update where Analytics is already embedded and no module is being added; apply where it is being installed, after older embeds are updated; apply where no modules are embedded and none is being added, with lockstep proof current) — not as a standalone recipe.
  - **Starter guidance describes the current rendering boundary.** The generated README and maintainer guides describe Django templates and declared islands, and distinguish older React migration instructions from fresh output.
  - **Client extension registration is idempotent.** The optional example uses a stable signal receiver identity so repeated registration handles a user creation once.
  - **Generated dependency floors include the release patch.** Fresh `pyproject.toml` files require `quickscale-core` and `quickscale-ui` at the generator's full release version or a later patch in the same minor series.
  - **Package contract steps prove the effective lockstep pin.** On an existing project, a package step records only when the declared `quickscale-core` and `quickscale-ui` bounds, the resolved `poetry.lock` versions, and the versions installed in the project's environment all agree at or above the step's minimum, and `quickscale status` reports a recorded package step whose current pin state no longer proves it while keeping its recorded id.
  - **Developer wheel stations share one release preparation.** The E2E wheel build, the global install and the installed-wheel provisioner stage dependency and README metadata through `scripts/prepare_publish.py`.
  - **Manual releases verify staged TestPyPI bytes and run member suites in the root environment.** `scripts/publish.sh test` and `full` reconcile every candidate filename and SHA-256 against TestPyPI after staging, so a skipped file with different bytes fails before staging success or the production prompt, while an identical retry passes; fresh candidate test suites for Core, CLI and UI run under the root Poetry interpreter captured at the repository root.
  - **Workspace checks follow the package roster.** Lint, typing and the nested-environment scan cover every registered workspace package, so a new package joins them without a hand-written command list; the independently built devtools package keeps a named isolation exception.
  - **Global install keeps a runnable command through failed or interrupted activation.** `scripts/install_global.sh` allocates a fresh environment per install, proves the prepared entry point, publishes an upgrade's shim before the active-link rename, and once publication starts never removes the environment a rename may have activated; on an upgrade the previous command stays runnable when activation does not commit, and the completed new command stays runnable when it does.
  - **Secret scanning cleans up its download.** `make check-secret-scanning` removes its temporary Gitleaks archive and executable after the scans finish or if acquisition or scanning fails, without touching existing binaries.
  - **Plan points apply at the saved configuration.** `quickscale plan` prints an apply command for the file it wrote, quoting custom paths with spaces for POSIX shells.
  - **Plan, status and apply resolve one existing project.** Durable state beside the selected configuration makes that directory the project root for all three commands even when its name is not the project slug, and an interrupted force swap with a leftover installing marker refuses retry until manual git-model recovery removes the marker and backup.
  - **Lifecycle commands agree on the project package.** `quickscale apply`, `quickscale update`, `quickscale remove` and `quickscale deploy railway` refuse before any write when `quickscale.yml` names a different `project.package` than `.quickscale/state.yml` records, and `quickscale status` reports the disagreement as pending instead of a match; package renames stay unsupported.
  - **Plan adds one named module without the picker.** Inside an existing project, `quickscale plan --add <module>` plans that single available module with the same required-module and configuration handling as the picker, while bare `quickscale plan --add` still opens the picker and unknown, extra or conflicting names fail with usage guidance before anything is written.
  - **Module guides name executable installation recipes.** The Auth, Blog, Listings and CRM guides add their module inside an existing project with `quickscale plan --add <module>` and name the bare picker (the Auth, Blog and Listings guides also name the fresh wizard form), the Auth manual URLconf mounts orgs at `orgs/` so the project home stays at `/`, the CRM and Forms manual recipes name their required apps, and migration remedies use the schema-role launcher; a docs parity guard over the tracked module guides rejects ignored plan slugs, root orgs mounts, omitted prerequisites and bare `manage.py migrate` recipes. Hosts that copied the root orgs mount move its prefix to `orgs/`.
  - **Account URLs have one effective owner.** Django-allauth mounts its account routes directly under `/accounts/`, the Auth module URLconf owns only QuickScale's profile routes in the `quickscale_auth` namespace, and the route-ownership check rejects duplicate nested paths while accepting distinct routes under a shared prefix. Existing projects record the new Auth account-route adoption step after updating the embedded auth module.
  - **VIEW-AS controls render through the kit.** The orgs debug banner renders its warning and exit action through the kit alert and button components without inline styles, keeping the superuser-only POST and CSRF exit form, and the admin change list uses its own admin-styled warning and exit control. Existing projects record the new orgs adoption step after updating the embedded orgs module.
  - **Forms documents its admin API challenge.** The Forms README distinguishes a missing session from insufficient permissions and a disabled API.
  - **Forms field feedback follows the kit contract.** Configured help and errors are linked to their control (or choice group) by stable ids, invalid fields are flagged, and equivalent required controls — including select, radio and textarea — expose `required` in the browser while server validation stays authoritative; the optionless boolean checkbox keeps its valid unchecked value.
  - **Forms retention processes its backlog in bounded batches.** `quickscale_forms_anonymize_submissions` counts the expired backlog for `--dry-run` and anonymizes submissions in fixed-size batches, so a large backlog never loads every expired submission id into memory; each form's retention window and the reported counts are unchanged. Existing projects record the new Forms retention adoption step after updating the embedded forms module.
  - **Forms submissions honor analytics exclusions on both submit routes.** A submitter the analytics policy excludes (staff when staff exclusion is configured) captures no `quickscale_forms_submitted` event through the public page or the JSON adapter, and an eligible signed-in submitter captures under their account identity on both routes; anonymous submission and public endpoint permissions are unchanged.
  - **Forms can screen submissions with a signed time token.** When `QS_FORMS_SIGNED_TIME_TOKEN_ENABLED` and a form's `signed_time_token_enabled` flag are both on, the schema API and form page issue a token signed for that form and organization, and a missing, forged, other-form, younger-than-`QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS`, or older-than-`QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS` token stores the submission as spam behind the normal success response; with either switch off, submissions are unchanged. Existing projects record the new Forms signed-time-token adoption step after the CLI verifies the embedded source markers, and must still migrate the updated module before serving so the per-form flag column exists.
  - **CRM nested notes refuse non-object bodies with a validation error.** Posting a non-object JSON body to a contact or deal nested note route returns the normal validation response before anything is written, while object bodies still create the note under the URL parent and its organization. Existing projects record the new CRM nested-note adoption step after updating the embedded crm module.
  - **Nested router collection actions page in the action.** A router GET action that answers a bare list or a one-list-key envelope pages through core's paginator in the action itself, so an ordered but unpaged envelope fails the module-conventions check even when the host view declares a paginator; paginated nested actions and multi-key composite documents keep their current shapes.
  - **Billing pricing page carries canonical public metadata.** The pricing page supplies its title, description and absolute canonical URL through the shared seo builder, so it renders indexable head metadata instead of the title-only noindex fallback, and a classified public page that supplies no metadata object fails instead of guessing. Existing projects record the new billing pricing adoption step after updating the embedded billing module.
  - **Social public pages carry classified metadata.** The link-tree and embed pages supply title, description and absolute canonical metadata through the shared seo builder while their surface is enabled (including the empty state), carry an explicit noindex classification with no seo object while paused or errored, and the inactive fallback pages render explicit noindex with no seo object. Existing projects record the new social public-page adoption step after updating the embedded social module, and projects with a custom shell adopt the metadata shell hook the step names first.
  - **Public form pages carry canonical public metadata.** The server-rendered page for an active form supplies its title, description and absolute request-path canonical through the shared seo builder, so it renders indexable head metadata instead of the title-only noindex fallback, and a classified public page that supplies no metadata object fails instead of guessing; the canonical ignores any query string, and a missing, inactive or slugless form still answers 404 with no canonical. Existing projects record the new forms public-page adoption step after updating the embedded forms module.
  - **Billing dashboard subscription actions are wired.** The active-organization owner can open the Stripe billing portal through a same-origin continuation link and cancel the current subscription through a confirmed POST form flow from the dashboard, reusing the existing owner permission, POST, CSRF and `quickscale_billing_portal` throttle budget. Existing projects record the new billing dashboard adoption step after updating the embedded billing module.
  - **Billing webhooks classify provider failures as server errors.** A verified Stripe event whose provider lookup fails transiently is recorded as an unprocessed receipt and answers `500` with the shared `billing_error` code, preserving the server-failure classification, while malformed payloads keep `400` `webhook_payload_invalid`. Existing projects record the new billing webhook adoption step after updating the embedded billing module.
  - **Storage media inventory keeps its transaction in the support module.** `quickscale_storage_media_inventory` delegates its provider read scope to the sibling support module beside it, which opens the transaction only when a provider is present, so the public command opens no transaction itself; provider-absent reads, provider refusals and the inventory output are unchanged. Existing projects record the new storage adoption step after updating the embedded storage module.
  - **Failed blog media uploads compensate only the exact object they wrote.** Guarded uploads write the locked final key without backend rename or an alternate object — the stock filesystem backend creates it exclusively and the S3-compatible backend sends one conditional put — and a definitely failed row insert deletes the object only while holding the key locks, after proving no row references it and while the backend confirms the recorded incarnation (the file's device, inode, size and timestamps or the provider's immutable version id), while unversioned or unprovable incarnations, mismatched or unreadable identity, incomplete checks, failed deletes and other backends retain the object; existing projects record the new blog and storage contract steps after updating the embedded modules.
  - **Blog taxonomy and pagination navigation loads the complete page.** Tag and pagination links on blog list, category and tag pages are ordinary anchors instead of htmx fragment swaps, so a reader with or without JavaScript — and on history back or forward — receives the complete document for the URL, including its title, canonical and robots metadata. Existing projects with the stock blog templates receive the change by updating the embedded blog module and recording the new blog navigation adoption step; projects overriding the blog post-card or pagination templates must remove the `hx-get` and `hx-push-url` attributes from their copies, which otherwise keep the retired swap behavior.
  - **Bodyless JSON actions enforce the shared input policy.** Organization member removal and invitation revocation accept an absent body, refuse an unsupported supplied media type with `415`, refuse malformed or non-object JSON with `400`, and reject an oversized JSON body with `413` before any change. Existing projects record the new manual contract step after updating the embedded orgs module.
  - **Interrupted FIFO cleanup reports its close failures.** A cancelled `quickscale apply` cleanup preserves the interruption and reports, on a best-effort basis, a staging handle it could not close, and a quarantined FIFO is removed only when its owner record exactly matches its recorded device and inode; an unreadable or mismatched owner record refuses the retry and the payload it cannot prove is preserved for manual inspection.
  - **Development child failures keep their diagnostics.** The shell and manage wrappers report a failed child with its original status in the redacted diagnostics, keep wrapper usage errors distinct, and replay captured output once on stderr without repeating already streamed output; the shared redaction policy loads without Django.
  - **Interrupted module removal keeps a durable recovery record.** `quickscale remove` stages verified preimages under `.quickscale/remove-recovery/` before its first write, restores them on a failure or interrupt, and a later invocation continues a safe interrupted removal or refuses unrecorded bytes; a pending removal blocks apply, update and deploy, and the generated ignore files exclude the store.
  - **Ticket-numbered script and gate names are retired.** The version-lockstep scope and publication-evidence helpers, their Make targets, hosted gate names, and suppression review baselines use behavior names; the exact-manifest fixture is `emission_manifests.json`.
  - **Maintainer script prose names behavior, not tickets.** Script docstrings, comments and diagnostics describe their gate, probe or split by purpose, while live closing references and recorded identity exceptions keep their IDs.
  - **Long child diagnostics are redacted in one pass.** `quickscale shell` and `quickscale manage` redact a long single-line child stream that contains an `@` in linear time, and an address whose local part follows punctuation still becomes `<email>`.
  - **Backup restore reports a closed gate consistently.** `quickscale_backups_restore` reports the closed restore gate through Django's command error and still records the failed attempt for the dispatched restore that owns the restoring artifact's claim.
  - **Interrupted module updates resume only over their own recorded images.** The update journal records each tracked replacement's exact intended image before it publishes and clears only through a completed set commit, a just-returned no-op or the resumed complete proof; a retry accepts only the baseline, a recorded output or intended image, or an independently proved post-pull index, and refuses unrecorded bytes, a foreign staging entry or a staged state copy while keeping its journal. A wheelhouse wheel resumes an interrupted update only when it reproduces the live receipted wheel's exact bytes.
  - **Candidate wheels follow one decision per distribution.** During `quickscale update` dependency sync, a staged candidate that a project's spec or pins reject is never copied into an embedded module. A same-name candidate whose bytes differ from a pinned artifact refuses before any copy that would overwrite it, while a project already pinned to that artifact everywhere keeps it unchanged, and completed-set proof reads the effective nested module layout.
  - **Module removal states its retained data contract.** `quickscale remove` reports that it removes module code, wiring and dependencies but never runs reverse migrations or drops tables; the module's tables, rows and migration records remain, and guidance to reverse migrations before removal now calls for reviewing the full plan (Django also reverses dependent apps' migrations) and backing up first. `--keep-data` only hides the retained-data reminder.
  - **Restore takes one lifecycle lease and the legacy purge journal is read-only.** The restore pipeline uses the lifecycle lease for every engine, a non-PostgreSQL harness keeps a file-backed lease, and the retired purge-journal and v1 purge-record write APIs are gone while the one-shot `quickscale_orgs_import_journal_history --directory <journal path>` import still reads old journals; the purge-history registrar exposes one implementation for each of its approved eight hooks.
  - **Cleanup and legacy-journal refusals stay regression-tested.** Apply's publication cleanup tests exercise the FIFO and marker helpers in their owning modules, and the retired file purge-journal reader keeps its missing, empty and truncated refusals while an empty journal raises; no production behavior changes.
  - **The release-ceremony scope and publication helpers are retired.** The version-lockstep scope guard, the publication-evidence helper, their tests and the maintenance-only Make targets are gone, and the gate-parity tests prove every registered gate keeps an actionable Make target — with a live hosted-CI consumer wherever the gate declares that context — instead of a hand-pinned registry count.
  - **Scoped module tests use the owned database profile.** `make test -- --modules` and `make MODULE=<name> test -- --modules` delegate module suites to the integration runner, so a scoped run keeps the private PostgreSQL profile and coverage policy; a focused `K=` or `ARGS=` run skips coverage measurement and fails when a single-module selection collects no test.
  - **Gate diagnostics have one owner.** The remaining gate-script split controls are deleted, and
    their exact schema, generator, coverage-policy, vintage and publish diagnostics plus
    sibling-facade checks are asserted by each gate's own behavior tests.
  - **`quickscale status` lists module template overrides.** The listing names each project
    template that shadows an embedded module, marks a copy that is behind the module's current
    template when Git proves the upstream changed after the copy's content last matched it (or
    after its first commit when it never matched), and warns about a file or folder under a
    module's app label or package name that shadows no module template.
  - **PostHog SDKs are refreshed.** Generated projects resolve PostHog 8.x in Python and the current `posthog-js` 1.x browser SDK. Existing projects follow the [combined maintenance route](docs/technical/project_migration_procedure.md): commit the SDK refresh (raise the `posthog-js` floor to `^1.458.9` in `frontend/package.json` and update `frontend/pnpm-lock.yaml`), the hand-created overrides file, the shipped shim, and all other applicable pre-run edits together, regardless of whether Analytics is installed; record adoption with the appropriate plain `quickscale update` or `quickscale apply`, then rebuild the frontend bundle before deployment where a host-built bundle is used.
  - **Generated Vite is patched to 8.3.7.** Fresh projects resolve Vite 8.3.7 with Rolldown 1.2.19 through the raised `^8.3.7` floor in `frontend/package.json`, so a new install cannot resolve the advisory-affected Vite 8.3.4 or Rolldown 1.2.13. Existing projects raise the floor, run `pnpm update vite@8.3.7` in `frontend/`, record the new adoption step on the plain `quickscale update` or `quickscale apply` for their embed state, then rebuild the frontend and restart the dev server.
  - **Ticket-ID placement is enforced across the tree.** `roadmap_tool.py check-ids` refuses
    schedule ticket IDs outside the roadmap, audits and planning docs, while declared
    contract-step identities and recorded compatibility keeps stay recognized by exact
    location and value.
  - **Invitation revoke and acceptance are mutually exclusive.** An organization invitation
    is consumed under its row lock, so a revoke racing an acceptance (or the reverse) loses
    with the existing not-found outcome and only the winning action changes state; revoking
    an accepted or expired invitation keeps its existing refusal, and existing projects
    record the new manual contract step after updating the embedded orgs module.
  - **Organization slug promotion is atomic.** `quickscale_orgs_promote_to_saas` applies every
    personal-organization slug change in one transaction, so a mid-run failure rolls back the
    whole set and reports nothing, while `--dry-run` still reports without writing; existing
    projects record the new manual contract step `org-slug-promotion-atomic` after updating
    the embedded orgs module.
  - **Forms choice and typed answers are validated on the server.** Option-backed choice fields render exclusive controls and reject multiple submitted values, number, date and URL fields reject invalid values through the shared submission service on both the form page and the JSON API, and the honeypot field name `_hp_name` is reserved when configuring fields.
  - **Forms fields must admit an answer before they save active and required.** The stock admin inline edits choice options and refuses an active required select, radio or option-declaring checkbox with no non-blank option value, and creating an active required hidden field, which has no stock value source, while model validation refuses the same choice definitions and drafts, optional fields, the boolean checkbox's `false` answer and host-supplied hidden values stay valid; the stock page renders number inputs with `step="any"` so fractional answers submit in a browser while server bounds stay enforced; existing projects record the new Forms answerable-fields adoption step after updating the embedded forms module, and projects overriding `form_page.html` carry the same `step="any"` on their number input.
  - **Local media replacements publish atomically.** A local media copy is staged beside
    its destination and replaces the previous file only after the staged copy completes, so a
    failed copy preserves the previous file and its permissions.
  - **Module status checks reuse computed splits.** `make seal-status` and `make publish-module-status` compute each module's subtree split in parallel and reuse tree-verified cached results on later runs on the same commit when available, reading split branches and seal tags in a single remote query; seal and publish verification reads stay live.
  - **Validation tiers have one target each.** `make check-change` runs the change-aware selection plus one focused pytest node when `T=` is given, `make check-task` runs the detected sections' unit suites and touched modules' integration suites, and `make check-release` runs every hosted CI lane except the seal-freshness publish step, so a validation verdict never depends on whether the tree is tagged.
  - **Validation guides point at the tier targets.** The project intake, validation policy, publish procedure and package rules name `make check-change`, `make check-task` and `make check-release`, and the legacy `release-gate` target and `SKIP_STEPS_COVERED_BY_CI_E2E` flag are gone.
  - **Hosted E2E requires a working Chromium at the install location.** The hosted E2E step runs with `_QS_REQUIRE_BROWSER=1` and no browsers-path override, so the workflow install, the runner install and the browser tests share Playwright's resolved default location, and a Chromium that cannot launch fails the job instead of skipping on branch and tag runs; the local release run sets the same requirement, and a plain local E2E run still warns and continues when browser setup fails.
  - **Apply resume resolves steps by their stable names.** The recovery executor and every apply stage, Docker startup and migrations included, derive the resume step, each stage gate and checkpoint, the checkpoint successor and the remaining-step suffix from each step's stable identity in the registry, while every persisted step identity and the execution order stay unchanged, so a resumed apply lands on the same step it would have before.
  - **Restores gate live serving while replay is pending.** While a database restore's replay marker is set — or its state cannot be read — a project updated with the orgs module answers `503` with a maintenance page on its pages and `/ready/`, keeps `/healthcheck/` independent, and resumes serving on the next request after the marker clears.
  - **Direct upgrades start at the migrated 0.90.0 baseline.** `quickscale update` with installed modules and `quickscale deploy railway` refuse a project recorded below 0.90.0 with the intermediate-path instruction on every flag form, and no flag bypasses the floor. For a project at or after the floor, contract steps declared below it no longer block or pend as active checks, while their recorded adoption evidence stays readable.
  - **htmx responses vary on history restore, and public caching keeps explicit revalidation.** Kit fragment and full-page responses send `Vary: HX-Request, HX-History-Restore-Request`, so a shared cache cannot serve a fragment as the restored page (or the reverse), and a marked public-cache view whose response carries `no-cache` stays `private, no-store` instead of receiving the public freshness header.
  - **Interrupted Railway deploys refuse a second submission.** `quickscale apply` records a step-14 deploy submission in `.quickscale/apply-recovery.yml` before dispatching it; if the apply stops before that step checkpoints, the retry refuses naming the ambiguous deployment until the operator reconciles it in Railway, so an interruption or a lost acknowledgement never triggers a second deploy blindly; only a missing Railway CLI clears the marker without that reconciliation.
  - **A lost Railway deployment acknowledgement stays unresolved.** A detached Railway submission that times out before Railway acknowledges it fails both `quickscale deploy railway` and the apply Railway step without a success summary or an automatic retry, directing the operator to check the service's deployment history in the Railway dashboard before resubmitting, and the deployment summary lists the public domain and the database link only when each step's own result confirms them.
  - **Apply requests a Railway deploy only on a live link.** `quickscale apply` reads the provider link state at the project path, so a linked project with no local `.railway` marker deploys to its proved project, environment and service after confirmation, while a stale marker alone, an unknown or offline status, a changed target, or a prior ambiguous submission stops without submitting. An adoption flag added on a reconciled retry is recorded with the bound target, so a later retry that drops it refuses.
  - **Railway service settings are declared as Python IaC.** Generated projects declare the
    project contract's start command, pre-deploy command, readiness path and timeout, and restart
    policy in `.railway/railway.py`, and `quickscale deploy railway` applies them with
    `railway config plan`/`apply`, refuses a destructive plan, and reads the live settings back
    before uploading source. Generated projects no longer emit `railway.json`/`railway.toml`, and a root
    legacy file is refused before any settings write or upload; existing projects delete any root
    legacy file, adopt `.railway/railway.py`, and record the `railway-python-service-settings`
    adoption step before a plain deploy proceeds.
  - **Existing-service Railway adoption gates on the immutable recovery baseline.** Operator guidance captures or verifies every affected inheritor's baseline before a Config File clear is confirmed and verifies it again after any undo, reuses a standing baseline on restart and captures only before any mutation on that target, and an unprovable config-plan refusal directs upgrading or fixing the Railway CLI before the fresh same-target preview on the version the retry will run.
  - **Published packages carry PyPI-ready READMEs and checked long descriptions.** Each package README introduces its distribution with absolute repository, docs and changelog links, the UI kit contributor reference lives in the design-system guide, and the release wheel metadata check renders every long description with its declared Markdown variant and rejects relative links or broken markup before upload.
  - **Client failure reports refuse malformed structure and keep an atomic budget.** The kit's `/csp-report/` endpoint accepts UTF-8 JSON nested at most 16 container levels with scalar values in its validated report fields, answers `400` for deeper input, an unknown kit field or a structured validated field, and keeps unknown browser extension fields dropped. The per-client report throttle is counted atomically on both Django's Redis cache and a kit-owned database-cache budget table created by the kit migration.
  - **Backup validation and restore dry runs preserve active restore claims.** Artifact validation records its status only while the row still matches the status and restore claim it observed before validating, and a restore dry run leaves an active restore's status, start time and error unchanged; only a dispatched background restore holding the exact claim it persisted records start and failure transitions, so a concurrent or changed claim is never overwritten. Existing projects record the new backups restore claim adoption step after updating the embedded backups module.
  - **Client failure reports normalize only the entries they log.** The kit's `/csp-report/` endpoint validates every Reporting API entry but sanitizes only the first ten logged entries, counting excess entries for the dropped-report summary without normalizing them; accepted reports, log lines and bad-shape responses are unchanged.
  - **Backup capture distinguishes a preserved dump from a full snapshot.** A capture reports `capture_outcome: full` for a complete snapshot and `dump-only` when the database dump survived a failed full snapshot; `quickscale_backups_create` and `quickscale dr capture` print the readable dump's identifiers and a safe failure stage, then exit nonzero for a dump-only outcome or a post-capture catalog failure, a metadata recording failure retains the readable dump uncataloged at its path with its checksum and manual-cleanup guidance, and an eligible snapshot can be retried with `--resume`. Existing projects adopt the behavior by updating the embedded backups module with the lockstep QuickScale dependency.
  - **DR plans and resumed receipts report only proved destinations.** `quickscale dr plan` records a missing or unresolvable media destination as a `partial` media surface with a nonsecret `media_destination_unprovable` warning in the printed, JSON and stored plan, and `quickscale dr execute --resume` carries a completed media surface only when the recorded destination matches the destination the transfer resolves now, with core reporting the object-key location prefix it actually applies.
  - **Routed restores prove the admitted catalog artifact before replacing the database.** `quickscale dr execute --database` restores from the artifact admission resolved for the snapshot — refusing a pending, missing, or mismatched catalog artifact before any replacement — while an exported report restored without a catalog row keeps its explicit saved-report route under the owning catalog's admission.
  - **Routed restores reconcile the catalog before recording completion.** `quickscale dr execute --database` relinks the restored snapshot to its artifact after the catalog rewind and before the verification append, so a completed replacement records exactly one completion; a relink, post-restore check, or append failure — or an interrupted relink — reports the completed replacement with manual-reconciliation guidance and keeps deployment blocked instead of claiming success or suggesting a blind replay, and a resume over stale evidence republishes a partial aggregate without dispatching the database surface again. Existing projects record the new backups restored-snapshot relink adoption step after updating the embedded backups module.
  - **Partial media syncs fail instead of reporting success.** A media sync that copies only part of the planned files fails on both the backups command and `quickscale dr execute --media` after printing its one structured report, names the missing paths, and directs the operator to inspect the already copied files at the target destination before retrying; complete copies and dry-run previews succeed.
  - **Backup maintenance commands share one exclusive catalog boundary.** Prune, pin/unpin, restore-source use and direct artifact deletion in separate processes now hold the same PostgreSQL advisory-lock boundary for a backup catalog, so a pin that completes first survives cleanup and an overlapping command is refused busy with no changes; a failed remote deletion leaves that snapshot's cleanup retryable while preserving the newest complete snapshot as a recoverable copy. Existing projects record the new backups catalog-maintenance adoption steps after updating the embedded backups module and the lockstep QuickScale dependency.
  - **Backup completeness distinguishes proven, failed and unknown snapshots.** A read-only classifier proves a snapshot complete only from dump bytes and recorded migration identity, required sidecar payloads, provenance agreement and captured-media checksums, routing unproven prerequisites to unknown instead of treating them as proven failures; prune preview and execution subtract the classifier's retained points — the newest proven-complete snapshot and the tiered live-artifact selector's separate slot — and any candidate whose completeness is unknown from the deletion candidates, rechecking each candidate before its tombstone, so a newer incomplete or unprovable capture cannot displace the older complete point, normal expiry resumes once it is repaired or proven, and snapshot deletion waits while no retained snapshot is proven complete.
  - **Social cache fills refuse stale publication results.** Link-tree and embed payloads keep one generation-stamped non-expiring cache entry per organization, enforce `QS_SOCIAL_CACHE_TTL_SECONDS` from its issue time on read, and serialize fills with commit-time and organization-purge invalidation under transaction-scoped partition locks, so once an invalidation completes a stale fill cannot republish the withdrawn record.
  - **Profile saves write only the declared name fields.** The auth profile form updates only its declared name fields on an existing active account and refuses a missing, deactivated or anonymized account, so a concurrent password, email, username or deactivation change is preserved. Existing projects record the new Auth profile adoption step after updating the embedded auth module.
  - **Anonymous Auth utility pages carry explicit noindex classification.** Sign-in, sign-up and account-recovery pages keep their page titles and classify themselves noindex through the kit page metadata policy, preserving the existing robots directive while recording the intentional classification instead of the unclassified-page fallback. Existing projects record the new Auth page-metadata adoption step after updating the embedded auth module.
  - **Generated-project contract witnesses can be replaced without rewriting recorded history.** A replacement step retires its superseded predecessors from the active window while keeping their declarations and recorded ids readable, and the kit adoption step now checks the Poetry dependency, AST settings statements and module declarations structurally. Apply's contract preflight defers a missing root dependency to the pending dependency sync from the shipped module manifests, and a refused sync stops with its recovery resume pointer while recording no adoption.
  - **Successful HTML form posts redirect instead of rendering.** The module-convention check refuses a direct page render from a successful HTML POST handler in a module view, while deliberate error responses keep their error status; JSON, webhook and admin POST surfaces keep their own contracts.
  - **Notifications retains its Resend provider settings while disabled.** The generated settings keep the configured `ANYMAIL` map when `QS_NOTIFICATIONS_ENABLED=False` — the email backend stays on the console backend, a fully configured profile's provider settings survive the switch, and an unconfigured profile emits no `ANYMAIL` map — while notification creation and queued dispatch still refuse to send. Existing projects record the new notifications adoption step after updating the embedded notifications module.
  - **Module settings snapshots read validated values directly.** The analytics, backups, billing and notifications settings snapshots carry each manifest-validated setting as-is without scalar coercion, so startup validation remains the one refusal for a wrong-typed value and a missing setting still fails; tuple copies of validated list settings stay as the immutable sequence form. Existing projects record the new analytics, backups, billing and notifications snapshot adoption steps after updating the embedded modules.
  - **Contract steps are classified by ownership zone.** `scripts/contract_step_zones.py` reports each active generated-project contract step as package, contract seam, managed file or region, or project-owned (informational steps apart) and names the seam that would retire each policy check in a project file or embedded module source.
  - **Local gate regressions are cleared at their owners.** The exact-manifest fixture records the current version-stamped generated output, module-removal recovery records load through the strict SafeLoader instance rather than the generic loader call, the website-migration source window ends at the running release, and the provisioning, Compose-port, serial-signal and module-update controls synchronize on process exit, a free port, process identity and complete project state instead of fixed timing windows or partial mocks. The oversized removal and update-journal modules are split by concern and the development command module's repeated inspect and teardown paths are deduplicated, so every scanned source file stays below the quality gate's size limit and the recovery-record loader stays below its complexity limit.
  - **Zero-send notification deliveries are failures.** A notifications backend that reports zero sent messages marks each affected delivery failed with the zero-send reason instead of sent (the message status follows all of its deliveries), while a successful send without a provider message id still marks sent and a disabled notifications service still refuses dispatch. Existing projects record the new notifications zero-send adoption step after updating the embedded notifications module.
  - **Analytics stands alone and its dashboard is staff-only.** The analytics module no longer requires the organizations module, so running `quickscale plan --add` and selecting analytics adds only analytics, and the overview page at `analytics/` requires a logged-in staff user instead of an organization viewer role, with anonymous visitors redirected to the admin sign-in and authenticated non-staff users refused. Existing projects record the new analytics dashboard adoption step after updating the embedded analytics module.
  - **Production images ship the whole frontend build output.** The generated Dockerfile copies the entire `static/frontend` build output in one step, so files under `frontend/public/` (for example images) reach `collectstatic` instead of serving 404 for any folder a per-folder COPY list did not name. Existing projects adopted that step by replacing the per-folder COPY lines or keeping an equivalent hand-added copy, then rebuilding the image; the v0.91 successor requires the single whole-output COPY live inside the new managed Dockerfile region, so existing projects insert the marker pair and conforming region body before recording it.
  - **First module installs record their adoption step.** `quickscale apply` records a newly added module's contract adoption step in `.quickscale/state.yml` at install, so adding a module to an existing project needs no adoption flag, while an installed module whose step is unrecorded still blocks and the refusal names the step and the release that introduced it; `quickscale plan --add` explains each pulled-in module with the module that requires it.
  - **Module contract vintages are declared in the release files.** Existing shipped module vintages now live as `module_steps` entries in `data/contract_steps/<release>.yml` and are synthesized into their manifests at load, so the module manifests carry no vintage blocks; existing projects keep their recorded adoption ids readable with no state rewrite.
  - **Website migrations keep a project app's applied migrations.** The website migration carries a donor project app's migration files into the recipient byte for byte and lets `makemigrations` add only a delta migration for model changes, so a database that already applied the donor files follows the recipient graph without re-running carried data operations; apps without donor migrations still regenerate theirs, and a delta needing a manual decision (a rename or a non-null field without a default) refuses before `migrate` instead of guessing.
  - **Project state carries the completed contract release.** The `project` section of `.quickscale/state.yml` accepts a `contract_version` release value alongside the recorded adoption ids: it is omitted while unset, a malformed value refuses state loading, and the recorded ids stay the authority for which steps are adopted, so existing state files load unchanged with no rewrite.
  - **New contract adoptions record release-keyed version keys.** `quickscale apply`, `quickscale update` and `quickscale deploy railway --confirm-contract-adoption` record newly adopted steps and first-install module vintages by their release-keyed version key while preserving legacy tokens already in `.quickscale/state.yml` by union, and fresh projects stamp `contract_version`; a locked recording write also persists the monotonic completion scalar without lowering it when a release is only partly adopted or its recorded package proof fails on that run. `--confirm-contract-adoption` records an outstanding installed module's vintage once every applicable project step verifies on that run, even when the project marker is already recorded and the completion scalar still lags; a recorded marker or covering scalar alone never records the module, and the report names the outstanding module with its recovery instead.
  - **Contract enforcement credits release keys and retires witnesses outside one actionable window.** Recorded adoption tokens credit a contract step or module vintage through its release-keyed version key or unique legacy id while displayed lists keep legacy ids, and when `project_contract` is absent and `contract_version` has completed the declared floor window, `quickscale apply`'s post-write check and `quickscale deploy railway`'s witness admission use that floor window so retired manual witnesses no longer refuse them while `quickscale status` keeps the all-steps diagnostic window. After an approved lock repair, `quickscale deploy railway` lists each affected package step once, whether the ledger records its release key or legacy id.
  - **Backup verification appends preserve recorded reports.** Recording a snapshot verification serializes appends under a lock and publishes the sidecar by staged atomic replace, so an interrupted or overlapping append keeps the prior reports instead of restarting the sidecar from empty.
  - **`quickscale up` launches the frontend install non-interactively.** The frozen Compose model a launch feeds Compose carries `CI=true` for the frontend service unless that service already sets `CI` or passes a pnpm purge-confirmation flag, so pnpm purges a host-installed `node_modules` recorded against a different store instead of aborting with `ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY`. The project's `docker-compose.yml` is unchanged by the launch, and no adoption step gates deployment on this local-development command.
  - **Import and complexity gates pass again.** Private DR post-restore code imports `BackupError` and `BackupStageError` from their defining modules, and sidecar capture, project-state snapshot building, recovery-ledger parsing and checkpoint writing delegate their decision branches to helpers, so `make check-split-facade-imports` reports no facade reach and `make quality` reports no function at cyclomatic complexity 21 or above; capture write order, serialized state, ledger refusals and checkpoint order are unchanged and no production behavior changes.
  - **Apply retries keep their adoption flags and recheck recorded evidence under the lock.** A staged `quickscale apply` retry retains the bound `--confirm-contract-adoption` and `--acknowledge-contract-vintage` flags beside its intent digest — dropping a recorded flag refuses before any write, while adding one is accepted and becomes binding — rechecks recorded adoption evidence under the lock before suffix effects, and keeps the recovery ledger until adoption recording is durable; a missing lockstep pin defers to dependency sync only when an installed module declares it and the added pin passes the recorder proof against the effective `quickscale-core` pin after dependency sync, with every other missing pin refusing at the locked gate.
  - **Module updates reject a stale recorded adoption proof before publishing state.** `quickscale update` rechecks the installed modules' recorded contract evidence — content witnesses, lockstep pins and package proofs — after dependency sync, lockfile refresh and wiring regeneration and before the single state write, on plain, confirmed and resumed runs alike, so a pulled target that broke a recorded proof refuses with the journal kept for the retry instead of advancing completion; `--acknowledge-contract-vintage` keeps its bypass for content and package gaps but not recorded lockstep, a repeat update over unchanged provenance republishes byte-identical state, and unrecorded steps stay outstanding for the completion report to name.
  - **Baseline gate findings are cleared at their owning seams.** The sealed-module failure filter imports `ContentCheckResult` from its defining contracts module, the Forms-only seal-proof pilot is a recorded module-conventions exception, the receipt-lineage walk delegates its segment scan to helpers, and the Pillow advisory is carried as an expiring suppression because no shipped or installed code uses the affected image-math path, retiring when the fixed Pillow release is adopted.
  - **Blog and Billing ordinary settings reads are direct.** The enabled readers, the Blog media-URL startup check and the Blog upload limits read each validated setting without scalar coercion, so startup validation stays the one refusal for a wrong-typed value, and existing projects record the new adoption steps after updating the embedded Blog and Billing modules.
  - **Roadmap tasks can wait for an operator.** `roadmap_tool.py` marks a held queue head as blocked in the synced board and readiness report until its `Operator hold` line is removed.
  - **Unit tests protect the checkout and preserve stall diagnostics.** CLI tests run in temporary directories by default and fail by name on checkout Git writes; concurrent `make test-unit` sections stop after ten minutes of silence, and interruptions and timeouts retain logs and report active tests.
  - **Analytics and Auth read their enabled flags directly.** The modules use the validated `QS_ANALYTICS_ENABLED` and `QS_AUTH_ENABLED` booleans without coercion, and a quoted boolean still fails at startup. Existing projects record the new adoption steps after updating the embedded modules.
  - **Backups reads its enabled flag directly.** The service and private-remote credential check use the validated `QS_BACKUPS_ENABLED` boolean without coercion, so quoted booleans still fail startup and disabled Backups still skip the credential check. Existing projects record the new adoption step after updating the embedded Backups module.
  - **CRM and Forms read their enabled flags directly.** The services use the validated `QS_CRM_ENABLED` and `QS_FORMS_ENABLED` booleans without coercion. Existing projects receive the change by updating the embedded modules and redeploying.
  - **Listings and Notifications read their enabled flags directly.** The modules use the validated `QS_LISTINGS_ENABLED` and `QS_NOTIFICATIONS_ENABLED` booleans without coercion, and Notifications still retains its provider settings when disabled. Existing projects receive the change by updating the embedded modules and redeploying.
  - **Orgs and Social read their enabled flags directly.** The services use the validated `QS_ORGS_ENABLED` and `QS_SOCIAL_ENABLED` booleans without coercion and keep Social's configured paths and immutable provider allowlist unchanged. Existing projects receive the change by updating the embedded modules and redeploying.
  - **Storage reads its validated settings directly.** `QS_STORAGE_ENABLED`, `QS_STORAGE_PUBLIC_BASE_URL` and `MEDIA_URL` no longer need runtime casts; URL suffixes and inventory output are unchanged. Existing projects receive the change by updating the embedded Storage module and redeploying.
  - **The dev environment supplies the candidate smoke interpreter.** The root project declares `poetry-core` as a dev dependency alongside the already-resolved `packaging`, so a fresh `poetry install --with dev` supplies both to the candidate smoke venv reuse probe instead of falling back to pip provisioning during hosted verification.
  - **Unit-test timeouts interrupt blocked waits and the hosted test job is time-bounded.** The unit lane's per-test timeout now interrupts tests blocked in C-level waits instead of leaving the lane wedged, the subprocess-heavy module-update suites carry a larger per-test budget under hosted load, and the hosted Run Tests job ends at its 180-minute limit.
  - **The installed-wheel lifecycle test chooses a free frontend host port.** Its environment sets `QS_FRONTEND_HOST_PORT` from the same distinct port pair as the app port, so an unrelated project holding the generated default port 5173 no longer fails the test; an explicitly set `QS_FRONTEND_HOST_PORT` still wins.

- v0.90.0 — released 2026-12-10 — [Post-Cutover Maintenance](docs/releases/release-v0.90.0.md). Refreshes the generated React theme dependencies, moves every QuickScale-defined environment variable to `QS_`, and consolidates the post-0.89 fixes across the design system, contract adoption, media ownership and purge authority, disaster recovery, organizations, publication, and the CLI.
  - **Deploys report every missing module credential up front.** `quickscale deploy railway`
    refuses before the upload while an enabled module's vendor credential (for example
    `POSTHOG_API_KEY`) is empty on the service or media would be container-local without
    `QS_ALLOW_LOCAL_MEDIA`, and prints the `railway variable set ... --stdin` command for each gap.
    The generated `predeploy.sh` runs `python -m quickscale_core.runtime.preflight` before
    migrations, so a push-triggered deploy lists every refusal at once and leaves the previous
    deployment serving.
  - **Generated projects rehearse the production image locally.** `make prod-local` builds the
    production image, runs `./predeploy.sh` and `./start.sh` against a disposable
    `<package>_prodlocal` database on the Compose server, and fails unless `/ready/` answers 200;
    `.env.prod.local` carries the local overrides and is git-ignored.
  - **`make check` runs the repository gates concurrently.** Every registry gate starts in the
    background beside lint, typecheck and the unit tests, its log is replayed in registry order, and
    every failing gate is reported; `CHECK_PARALLEL=0` keeps the serial run.
  - **Unit-test sections run concurrently.** `make test-unit` runs its core, CLI and UI sections
    as concurrent worker pools with per-section coverage files and HTML reports, replaying each
    section's log in order; focused runs and `PYTEST_XDIST_WORKERS=0` stay sequential.
  - **`make test-cov` overlaps its measurement phases.** The core + CLI, UI kit and backups
    coverage phases run concurrently with isolated coverage files, and the combine starts only
    after every phase that owns coverage data has finished.
  - **A change-aware inner-loop check.** `make check-fast` runs lint, typecheck and unit tests for
    the sections a changed path touches plus the registry gates whose trigger inputs match, and
    prints every skipped gate; a shared gate path, an unplaced path, a detached HEAD or a missing
    Git repository runs the full local set.
  - **`make ci` runs its harness suites once.** The local CI static fan-out runs
    `scripts/test_ci_local_parallel.py`, `scripts/test_ci_coverage_policy.py`,
    `scripts/test_integration_worker_pool.py` and `scripts/test_e2e_parallel.py` only through
    `make check-gate-suites`; `make ci` no longer repeats them as a prerequisite or separate
    workers, and the standalone harness targets remain.
  - **`make ci` overlaps its database stages.** The coverage and integration stages run
    concurrently after the static fan-out; the coverage phase runs the backups suite once and hands
    its retained data to the integration stage, which rebuilds its module mean and per-file floor
    from it, while `CI_PARALLEL=0` keeps the serial order and `make retry` replays the pair through
    the wrapper, leaving the saved failures untouched when either stage's result is interrupted or
    missing.
  - **The orgs integration suite runs on four workers.** `make test-integration`
    reads a module's declared pytest-xdist worker count from
    `scripts/integration_workers.toml` and runs an unfocused module's pool with
    `-n N --dist loadfile`, while every module not listed and every focused run
    defaults to serial.
  - **`make retry` keeps every stage's failures.** A coverage failure and an
    integration failure stay replayable together, a retry keeps only the entries
    that still fail, a green retry clears what it replayed, and a bookkeeping
    read failure leaves the saved records untouched and fails the command.
  - **Unit-test modules are split by theme.** The website-migration iterate and generator-template
    cases keep their names and parametrizations but now live in focused sibling modules with shared
    helpers, so a moved test's pytest selector names its new file.
  - **Website migration renames the prod-local Makefile names.** Fresh-first migration rewrites the
    generated `Makefile`'s prod-local image, database and container names to the donor identity.
  - **The migration procedure carries the v0.90 site lessons.** Its checklist covers module
    enablement, browser parity, deploy credentials and rehearsal, disposable browser fixtures,
    restore-target prerequisites and interruption recovery, with each item naming the phase that
    applies it.
  - **The experto-ai-web migration closes the site swap.** The migrated checkout sits on its
    migration branch, with the donor history joined and the pre-migration donor preserved as the
    rollback copy.
  - **Contract guidance avoids internal ticket references.** Restore adoption guidance describes the unfinished-runner boundary without an internal ticket number; adoption checks and identifiers remain unchanged.
  - **UI kit docstrings avoid internal ticket references.** The settings, shell, theme toggle, and island docstrings describe their behavior without ticket numbers.
  - **Core package prose avoids internal ticket references.** Comments and docstrings describe adoption, manifests, runtime interfaces, scaffold generation, project state, apply recovery, managed-output helpers and disaster-recovery persistence and restore without changing behavior or generated output.
  - **CLI helper prose avoids internal ticket references.** Module management, status, disaster recovery and Railway helpers describe their behavior without internal citations.
  - **CLI apply and migration-tool prose avoids internal ticket references.** Contract-vintage, apply context and website-migration helpers describe their behavior without internal citations.
  - **Test modules use purpose-based names and behavior prose.** Test module names, fixtures and assertions describe the behavior they verify without internal ticket citations; contract identities remain unchanged.
  - **Technical documentation avoids internal ticket references.** The technical guides under `docs/technical/` and the `.gitignore` comments describe behavior and adoption without ticket numbers; contract identities remain unchanged.
  - **Generated React theme dependencies are patched.** The starter lock resolves zod 4.6.7,
    undici 8.12.3 and minimatch 11.0.3, and the form schema uses the zod 4 API; a fresh
    `showcase_react` project reports no known vulnerabilities from `pnpm audit`.
  - **The generated theme builds with Tailwind 4.** A fresh `showcase_react` project compiles
    through `@tailwindcss/vite` with `oklch()` design tokens mapped through CSS `@theme`, and a
    managed `@source` list emits utilities written in project and embedded-module templates; an
    existing project adopts the design-layer and token changes as a manual contract step.
  - **The UI kit ships component classes.** A fresh `showcase_react` project emits the
    version-stamped managed `frontend/src/quickscaleUi.css` with the kit's `@layer components`
    classes for buttons, cards, forms, alerts, dialogs, tabs, tables and the app set, styled on
    the design tokens through Radix state attributes; the theme entry imports it.
  - **Modules declare custom-element islands.** A module manifest's `islands:` field lists
    `{tag, entry}` pairs, the `{% qs_island %}` kit tag renders the element with its JSON
    `data-qs-props` payload, and `quickscale check` refuses a malformed tag, a tag another
    installed module declares, or an entry file that does not resolve inside its module.
  - **The starter theme retires the SPA.** A fresh `showcase_react` project renders its
    dashboard, profile, settings and module pages as Django templates on the QuickScale UI kit;
    the React shell, its client seam and page tests are gone, and analytics loads as a static
    build-time module from `base.html`.
  - **The starter Profile follows the installed Auth routes.** A fresh `showcase_react` project's
    Profile page renders each account card only while the Auth module is enabled and its named
    route resolves, so a project without Auth shows no `/accounts/` destinations; an existing
    project adopts the template through one manual contract step.
  - **The starter landing page carries an explicit metadata classification.** A fresh
    `showcase_react` project's shell enforces one kit-owned page-metadata policy: the landing page
    is public and supplies a `seo` object, the profile and settings pages and every unclassified
    page without usable metadata render `noindex`, and a public page that omits metadata fails
    instead of emitting an indexable title-only document; an existing project adopts the shell
    and views through one manual contract step.
  - **Islands build and load per page.** A fresh `showcase_react` project emits the managed
    `frontend/src/quickscaleIslands.ts` registry and one Vite shim per declared island, and a
    page loads its own island entry through django-vite so a page without an island requests no
    island bundle; a production image ships the built Vite manifest the loader reads. The kit
    React components under `frontend/src/components/kit/` render on the same `qs-` classes as the
    Django partials, and the blog post page ships the documented reading-progress example island.
  - **The Vite dev proxy follows the module manifests.** A fresh `showcase_react` project emits
    the managed `frontend/src/quickscaleRoutes.ts` from every installed module's declared URL
    mount, and the user-owned `frontend/vite.config.ts` imports it for the module prefixes while
    keeping only the core Django routes; a module mount written as a Vite proxy literal fails the
    module-conventions gate.
  - **The generated shell renders on the kit.** A fresh `showcase_react` project's
    `templates/base.html` renders its header, main region, flash messages and footer through the
    `qs_ui` partials with a project-owned navigation and no module slot, and `settings/base.py`
    sets `FORM_RENDERER` so `{{ form }}` and allauth forms render on the kit field templates.
  - **Modules declare the kit contract and the stylesheet is checked.** Every module manifest
    declares `ui_contract: v1`, generation refuses a missing or unsupported contract, and
    `quickscale check` fails while the managed `frontend/src/quickscaleUi.css` stamp differs from
    the installed `quickscale-ui` version; `quickscale apply` rewrites the managed file.
  - **Kit partials render the component set.** The `qs_ui` template tags and Alpine widgets
    render buttons, badges, cards, alerts, form fields, pagination, header, footer, flash messages,
    dialog, dropdown, tabs, toast, table, empty state, loading indicator, avatar and breadcrumb on
    the kit classes, with Radix state attributes and WAI-ARIA keyboard behavior;
    `QS_UI_EXTRA_VARIANTS` adds project-declared variants that a sync test checks against the
    stylesheets.
  - **The kit ships the dark-mode preference.** `{% qs_theme_toggle %}` renders an Alpine toggle
    that stores the light/dark choice in `localStorage` (defaulting to the OS setting),
    `{% qs_shell_head %}` and `{% qs_head %}` emit the same pre-paint bootstrap whose one CSP
    hash `quickscale_ui.settings.kit_csp_script_sources()` adds to a project's `script-src`, and
    a fresh `showcase_react` project renders the toggle in its header.
  - **The kit owns the page-shell wiring.** A generated project's `templates/base.html` renders
    the pre-paint theme bootstrap, the failure detector and the kit script tags through
    `{% qs_shell_head %}` and `{% qs_shell_scripts %}`, and `settings/base.py` imports `KIT_APPS`,
    `KIT_MIDDLEWARE` and `kit_csp_script_sources()` from `quickscale_ui.settings`, so a kit
    release updates its own shell through the lockstep pin; an existing project adopts the
    fragments through one manual contract step that reports an edited wiring block instead of
    overwriting it.
  - **The VIEW-AS warning renders on every shell page.** A generated project's `templates/base.html`
    renders the orgs VIEW-AS banner through `{% qs_shell_banner %}`, which shows it once while a
    superuser debug session is active and emits nothing without the orgs module, and the blog, CRM,
    listings and orgs bases no longer include it themselves; an existing project adopts the tag
    through one manual contract step.
  - **The UI kit and generated pages guard component drift.** The kit's browser tests compare
    every component partial's DOM, state attributes and light/dark computed styles, plus the
    document head, against checked-in references, while `make ui-snapshots` compares light/dark PNG
    screenshots of every partial and of a fresh project's dashboard, profile, settings and social
    pages in the pinned Playwright image and checks that the kit React components an island reuses
    match their Django partials; `make ui-snapshots-update` is the only regeneration path.
  - **The module conventions gate guards the UI contract.** A module manifest without a supported
    `ui_contract`, a module template writing a kit component class directly, or a module stylesheet
    that is not a listed content stylesheet fails `make check-module-conventions`.
  - **The UI kit's template tags live in private modules.** The `qs_ui` library keeps its name and
    every tag, filter and signature while the implementation is split so each source file stays
    under the quality gate's large-file limit.
  - **The kit ships the htmx CSRF script and Alpine's CSP build.** `{% qs_shell_head %}` renders
    a `meta[name="csrf-token"]` on pages the public-caching helper cannot serve, a static
    `quickscale_ui` script fills htmx's `X-CSRFToken` header from it or the CSRF cookie, and a
    cached page carries no token; generated projects declare `@alpinejs/csp` for the kit's
    `Alpine.data()` widgets.
  - **Generated projects send an enforcing Content Security Policy.** A fresh `showcase_react`
    project installs Django's CSP middleware with an enforcing policy (`script-src 'self'` plus
    the dark-mode bootstrap's hash, `style-src 'self' 'unsafe-inline'`, and a bounded `frame-src`
    for the social gallery's YouTube and TikTok embeds) and keeps the same policy report-only
    under `DEBUG` for the Vite dev server; it loads the kit's `qs-csrf.js`
    and carries the SPA runtime seam in a non-executable JSON data block hydrated by
    `frontend/src/lib/quickScaleConfig.ts` instead of a dynamic inline script; existing
    projects adopt it as a manual contract step.
  - **Configured cloud media loads under the enforcing image policy.** A generated project's
    `img-src` adds the exact origin of the configured public media base or an absolute
    `MEDIA_URL`, and helper-built media URLs keep the base's query and fragment after the joined
    object key.
  - **Generated projects check their public pages in a browser.** A fresh `showcase_react`
    project ships Playwright checks that fail when a server-rendered public page's content or links
    depend on JavaScript, when a page raises an uncaught exception or console error, when a
    script or stylesheet URL returns non-200, when a page reports a CSP violation outside the
    development asset server, or when the kit never marks the document `data-qs-ready`; the
    generated shell loads the kit's failure-detection script and mounts its `/csp-report/` view,
    and the generated CI runs the checks against a migrated database and a built frontend.
  - **Generated projects budget public-page assets and queries.** A fresh `showcase_react`
    project's pytest suite fails when a public page loads a script or stylesheet outside the
    shell's first-party allowlist or exceeds its per-page SQL query cap, and it skips a module
    page the project does not route.
  - **Public pages opt into anonymous caching.** Setting `QS_PUBLIC_CACHING` and marking a
    cache-safe view with `quickscale_ui.cache.public_cache` or `PublicCacheMixin` sends
    `Cache-Control: public, max-age=300, stale-while-revalidate=86400` to anonymous visitors,
    while authenticated and cookie-setting responses stay `private, no-store`; the setting is off
    by default and the generated suite checks both states.
  - **Billing pages render on the kit.** The billing pricing, dashboard, portal-return and
    checkout-result pages use the `qs_ui` partials and kit classes instead of a module stylesheet,
    so `quickscale_billing/css/billing.css` is no longer shipped.
  - **CRM pages render on the kit.** The CRM dashboard uses the `qs_ui` partials and kit classes
    instead of a module stylesheet, so `quickscale_crm/css/crm.css` is no longer shipped.
  - **Listings pages render on the kit.** The listings index and detail pages use the `qs_ui`
    partials and kit classes instead of a module stylesheet, so
    `quickscale_listings/css/listings.css` is no longer shipped; the filter form stays a plain
    GET form and htmx swaps the results fragment from the same URL with `hx-push-url`, and the
    detail page renders its featured image through the kit's native `<dialog>` lightbox. A fresh
    generated project's browser suite restores the full page after Back from a filtered listing
    URL, checks the gallery dialog with axe and the keyboard, and lists the filtered listings
    state among its JavaScript-off public pages.
  - **Blog pages render on the kit.** The blog index, category, tag and detail pages use the
    `qs_ui` partials and kit classes instead of a module stylesheet, so
    `quickscale_blog/css/blog.css` is no longer shipped; rendered Markdown keeps its prose styling
    through a content-only `quickscale_blog/css/prose.css`. Pagination and tag links swap the
    blog page's content from the page URL with `hx-push-url`, and a plain GET still returns the
    full page.
  - **Social pages render server-side on the kit.** The public `/social` and `/social/embeds`
    pages render the social module's curated links and embeds in the first HTML response through
    the `qs_ui` kit, and an absent or switched-off module keeps the theme's inactive fallback.
  - **Forms pages render on the kit.** The forms public page uses the `qs_ui` card and alert
    partials inside the kit's Tailwind layout, and the project-owned form renderer mounts into
    the preserved `#form-root` element.
  - **Generated error pages render on the kit.** The generated `templates/404.html` and
    `templates/500.html` render through the `qs_ui` card, alert and button partials with no
    inline stylesheet, and the 500 handler renders without the request context so a database or
    session failure cannot break the page.
  - **Auth pages render on the kit.** The login, signup, logout, password and profile pages use
    the `qs_ui` partials and the form renderer's kit field and error markup instead of a module
    stylesheet, so `quickscale_auth/css/auth.css` is no longer shipped; an invalid or already-used
    password-reset link renders the kit warning and a fresh-link action instead of a dead form. A
    fresh generated project's browser suite drives signup, login, logout and both password-reset
    and email-confirmation completion when a harness seeds those single-use links, with JavaScript
    disabled and enabled.
  - **Django forms render on the kit classes.** Setting
    `FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"` renders `{{ form }}`,
    `{{ form.as_p }}` and allauth forms with kit labels, controls, help text and error alerts;
    `{% qs_icon %}` inlines the vendored Lucide icon set on `currentColor` and rejects an unknown
    name.
  - **Public pages carry SEO metadata and sitemaps.** The generated `templates/base.html` renders a
    page's `seo` context through `{% qs_head %}` (title, description, Open Graph, canonical and
    optional JSON-LD), while a page that supplies neither a classification nor a usable `seo`
    object renders the shell's explicit `noindex` classification; blog and listings views pass
    that context, filtered and page-2+ lists are `noindex` with a canonical to the unfiltered
    page, and `/blog/sitemap.xml` and `/listings/sitemap.xml` list their public URLs.
  - **Unpublished content returns real HTTP statuses.** A blog post or listing that was never
    published returns 404, a previously published one returns 410 Gone, and a renamed slug
    permanently redirects to the object's current URL.
  - **Unmatched URLs return a real 404.** The generated URLconf serves the React shell only at
    the declared shell routes and lets Django answer every other URL, so direct navigation to an
    undeclared path returns the 404 page instead of the SPA document with 200; an existing project
    adopts the public-entry change as a manual contract step.
  - **Naming guards accept both stems.** The module-convention harness and the version-lock inventory
    accept `quickscale_` and `qs_` module spellings, and the naming docs state the target `qs_` rules,
    so the naming migration lands one slice at a time without breaking a gate.
  - **The convention guards meet the complexity ceiling.** The ENV-naming, corpus-loading and
    package-surface guard modules are split into focused helpers, so `make quality` reports no
    function at cyclomatic complexity 21 or above while every guard keeps its exact findings.
  - **Module settings use the `QS_` stem.** Analytics, auth, billing, blog, crm, forms,
    listings, notifications, orgs, social and storage read `QS_ANALYTICS_*`, `QS_AUTH_*`,
    `QS_BILLING_*`, `QS_BLOG_*`, `QS_CRM_*`, `QS_FORMS_*`, `QS_LISTINGS_*`,
    `QS_NOTIFICATIONS_*`, `QS_ORGS_*`, `QS_SOCIAL_*` and `QS_STORAGE_*` settings and
    environment variables; a leftover `QUICKSCALE_<MODULE>_*` setting refuses startup as
    retired.
  - **Module settings readers validate, never coerce.** The blog RSS route reads
    `QS_BLOG_RSS_ENABLED` directly, the social error payload reports unavailable option values
    as `null` instead of manifest defaults, and the module-convention gate rejects an
    `isinstance()` branch over a declared setting and a conditional fallback that repeats a
    manifest default.
  - **Repo tooling leaves the product env-var namespace.** Runner scripts read `_QS_*`
    variables, `make test-integration JOBS=N` and `make ci CI_PARALLEL=0` replace the
    tooling `QS_*` knobs, and no tooling reads `QS_`; the shipped generator keeps its
    product read of `QS_SKIP_POETRY_LOCK`.
  - **The convention gate enforces the env-var split.** `make check` fails on a `_QS_`
    environment read in shipped source and on a non-product `QS_` read in repo tooling, and it
    refuses retired `QUICKSCALE_*`/`RUNTIME_*` reads, `_DATABASE_` database names and another
    module's variable read from a module; `DATABASE_URL` stays the only platform-provided
    exception.
  - **Core, CLI and deploy variables use the `QS_` namespace.** Generated projects and the
    CLI deploy read and write `QS_RUNTIME_DB_URL`, `QS_RUNTIME_DB_ROLE`,
    `QS_RUNTIME_DB_PASSWORD`, `QS_PRIVILEGED_COMMAND`, `QS_NON_DB_COMMAND`,
    `QS_ALLOW_BYPASSRLS` and the other core flags, and the retired `QUICKSCALE_*` and
    `RUNTIME_*` names are never read; operators re-set each variable in every deployed
    environment from the per-environment list in the Railway guide.
  - **Backups settings and credentials use the `QS_` namespace.** The backups module reads
    `QS_BACKUPS_*` settings and environment variables (including `QS_BACKUPS_ALLOW_RESTORE`),
    and a leftover `QUICKSCALE_BACKUPS_*` setting refuses startup as retired. The dedicated
    backup role reads `QS_BACKUPS_DB_URL`, and the retired `QUICKSCALE_BACKUP_DATABASE_URL`
    and `QS_BACKUP_DATABASE_URL` spellings fail the backup instead of silently falling back to
    `DATABASE_URL`.
  - **Non-interactive CLI runs.** `quickscale plan`, `apply`, `update` and `remove` accept
    `--yes`/`--non-interactive` and answer each prompt with its declared default, so CI and
    upgrade automation run without keystrokes.
  - **React shell routes take only the request.** The managed `profile`/`settings` and org-scoped
    shell routes pass no captured path segment, so a project-owned request-only
    `react_shell_view` serves those pages instead of raising `TypeError`.
  - **Read-only admin change views render.** The shared read-only admin mixin honors a subscriber's
    declared `readonly_fields` as well as `_extra_readonly_fields`, so a computed field such as a
    notification message's recipient count renders read-only instead of raising `FieldError`.
  - **Untracked webhook events are acknowledged.** The notifications webhook answers a verified
    Resend event it does not track — a non-`email.*` type or an unknown message id — with
    `200 {"status": "ignored"}` and records no delivery state, so the provider stops retrying it.
  - **Tenant admin defaults to System.** A platform operator with no selected organization sees the
    System organization's rows, or the sole non-personal organization's, with an "organization not
    selected" notice instead of an empty changelist; non-operators stay fail-closed.
  - **Tenant admin scope is authorized.** In SaaS mode only the platform owner can select or retain
    an admin organization scope, while outside SaaS a non-owner staff account must belong to the
    selected organization; a refused selection fails closed, a nonexistent or malformed retained
    one is cleared, a valid SaaS workspace selection is preserved, and every switch or denial is
    logged with the actor, organization, a redaction-safe reference and path. A non-superuser `is_staff`
    account in SaaS mode fails `manage.py check` and the pre-deploy `migrate`.
  - **Generated error mail never invents a domain.** Production settings derive
    `DEFAULT_FROM_EMAIL`, `SERVER_EMAIL`, and `ADMINS` from the notifications sender when that
    module is installed, and otherwise leave `ADMINS` empty unless `ADMIN_EMAIL` is set.
  - **The website-migration smoke gate proves the 0.90.0 line.** Its declared source window moves to
    `>=0.88.0,<0.91.0`: the 0.90.0 donor migrates, while 0.88.0 and 0.89.0 donors are refused
    before mutation with the Tailwind 4 adoption step because their design source predates it, and
    a donor that fails an earlier runtime check reports that failure beside the design refusal
    instead of masking it.
  - **Website-migration classification follows the landing-page identity text.** A generated donor's
    landing-page SEO title and description in `views.py` and the starter test's rendered-title
    assertion normalize as generated identity, so a fresh-first plan reports them as
    generated-untouched instead of customized.
  - **Website-migration verification owns its Compose project.** A database-backed verification run
    starts the recipient's database under a unique tool-owned Compose project and removes only the
    containers and networks whose Compose labels prove that run created them, plus volumes whose
    Compose labels prove ownership and image-declared volumes the run-owned database container
    mounted outside the model; incomplete cleanup keeps the run marker and reports the resources it
    left in place instead of guessing.
  - **Website-migration verification protects the database startup.** A database-backed
    verification run replaces the recipient database's published ports with one reserved loopback
    binding, allows only the generated init-script file mount on the `db` service, refuses a
    persistent bind mount or declared anonymous database volume before the database starts, and
    removes a volume the database image declares itself after the stack stops.
  - **The generated-project automation gate runs in the publish preflight.** The publish workflow
    provisions the restricted PostgreSQL profile and executes a fresh generated project's CI
    test, migrate, and healthcheck commands before building or publishing, and the local make
    target remains.
  - **Contract adoption steps declare their ownership.** Each step in the generated-project
    contract declaration carries `managed`, `region`, `manual`, or `informational` ownership,
    and the vintage gate refuses a new manual step that names no content or hash check.
  - **Managed and region contract steps upgrade themselves.** `quickscale apply` and
    `quickscale update` rewrite a managed file or marker-paired region and record that contract
    step without `--confirm-contract-adoption`, while `quickscale status` reports a missing
    marker pair or a modified region body as region drift.
  - **Manual contract steps are verified before adoption.** Every manual step declares one or more
    targets with text or a SHA-256 digest; `quickscale apply` and `quickscale update` record the step
    with no flag once every applicable target verifies, and `--confirm-contract-adoption` records
    only the passing steps, proceeds for one invocation, and names each target that still fails. The
    tenant-isolation step requires the generated tests, Makefile target, CI job, and production
    serving contract when `orgs` is installed, is re-verified on later contract checks, and
    `quickscale status` reports any recorded step whose targets no longer verify.
  - **Package-only contract steps record from the installed pin.** A contract step whose change
    ships entirely inside `quickscale-core` records itself when the project's lockstep
    `quickscale-core` pin already carries it, with no `--confirm-contract-adoption`; the
    request-only shell-route step is the end-to-end case, so a plain `quickscale update` on an
    existing project serves those routes from the installed package with no project edit, while an
    unchanged manual target still blocks adoption and stays unrecorded; a step that changes a
    project-owned file is `informational` when it has no runtime behavior or `manual` with a
    content check, never `package`.
  - **Shared media helpers are published.** `quickscale_modules_storage.services` exposes the
    decoded-image format, fixed-extension, and media-owner helpers that the blog and listings
    fallbacks use, so the fallback and storage-backed paths share one implementation.
  - **Informational steps record automatically.** A contract step that changes no generated-project
    runtime behavior records itself on the next `quickscale apply` or `quickscale update` with no
    confirmation flag.
  - **A drifted managed region refreshes without a flag.** `quickscale status` still reports a
    missing marker pair or a modified region body as region drift, and a plain `quickscale apply`
    (or `quickscale update` when the project embeds modules) refreshes and records the region; the
    region warnings no longer direct the operator to the adoption flag.
  - **The docs index links the naming-conventions plan.** Every tracked document under `docs/` is
    reachable from `docs/index.md`, including the naming census and its decided rules.
  - **Uploaded media is owner-scoped.** New blog, listing, avatar, and Markdown editor uploads are
    stored under an `org/<organization-uuid>/` or `user/<id>/` prefix, and object keys written
    before this change remain readable.
  - **Generated local media is writable by the host user.** A fresh `showcase_react` project's
    Compose backend runs as the host `DOCKER_UID`/`DOCKER_GID`, the runtime image gives `/app/media`
    that owner, and `quickscale up` refuses a launch whose resolved Compose model gives the backend
    a different user; an existing project adopts the Dockerfile and Compose change through one
    manual contract step.
  - **An organization purge deletes its media.** Blog post images, blog media assets, and listing
    images are removed from storage under the organization's owner prefix after the purge's row
    transaction commits, and a failed object delete is retried by re-running the purge.
  - **An organization purge records its history in the database.** The purge writes its
    history row in the same transaction as the deletion, and the retired file journal is never
    written; a failed write rolls the deletion back.
  - **Purge history is the sole restore authority.** A database restore reads the target's, the
    restored artifact's and every retained report's recorded purges and, for a copy, the source
    database's, then re-applies their union, while a media sync refuses a recovery point at or
    before a completed purge or its recorded file-effects completion, and a live tombstone with no
    history row refuses both paths.
  - **Purge and recovery operations exclude each other.** The organization purge, a database
    restore and media sync take one PostgreSQL advisory lock on the target database over the direct
    backup connection for the whole operation, so they exclude each other across hosts; a routed
    media sync locks the target service's database when the target runtime supplies one, and a lease
    file from an earlier release still blocks during the transition. Restore and media sync re-run
    the purge-history preflight after acquiring the lock, so a completed erasure is not
    resurrected by an overlapping recovery point, and a refused operation reports that another
    lifecycle operation is running and asks the operator to wait.
  - **A database restore verifies its lease before clearing pending replay.** The replay marker
    and attempt evidence change in one transaction on the original PostgreSQL lock session,
    so losing that session before commit leaves deployment blocked.
  - **An interrupted restore can be reconciled without a second restore.** The restore records
    each attempt and a target-database commit probe, and `quickscale_orgs_reconcile_restore`
    reports the deploy blocker and clears the replay marker only when a recorded attempt's probe
    proves `pg_restore` rolled back, every earlier attempt is resolved, and no live
    purged organization remains; an ambiguous commit, stale or unproved attempt or unreconciled
    cross-database history keeps the marker and every purge record.
  - **A successful restore retry discharges a finished earlier interrupted attempt.** The retry
    records every earlier attempt that finished as `committed` or `unknown` and started before it
    as `superseded`, so `quickscale_orgs.E005` clears after the retry completes; an unfinished
    attempt, a late-skewed attempt, a lost lease or a competing restore keeps the earlier evidence
    and the marker, and `quickscale_orgs_reconcile_restore --clear` still refuses an attempt it
    cannot prove rolled back.
  - **Restore diagnostics withhold untrusted text.** A restore failure, stored attempt detail,
    saved-report source identity and retained-report label are shown only when QuickScale authored
    the message or the identity is provably plain; anything else becomes a fixed withheld message
    or a withheld-identity marker, and a retained record with unreadable evidence keeps the restore
    blocked and asks the operator to recover or corroborate it rather than delete it.
  - **Purge-journal variables are retired.** Fresh projects declare neither
    `QS_PURGE_AUTHORITY_DIRECTORY` nor `QS_ALLOW_LOCAL_PURGE_AUTHORITY`, a leftover name fails the
    generated settings at startup, and an existing file journal imports once with
    `quickscale_orgs_import_journal_history --directory <journal path>` after the retired names are
    removed from the environment.
  - **A no-op purge heal keeps the original completion time.** Re-running the organization purge on
    an already-purged organization keeps the tombstone's original purge completion and writes a
    missing history row for an older tombstone, so a backup captured between the purge and the heal
    stays post-purge.
  - **Media inventory reports unowned objects.** `quickscale_storage_media_inventory` lists the
    configured local or S3-compatible backend's keys that no installed model's file field or text
    content references and keys written before owner-scoped uploads, and deletes nothing; `--json`
    emits the structured report.
  - **A capture refuses unapplied migrations.** Backup capture stops before writing a dump while
    the database has an unapplied migration, so the recorded migration identity always describes
    the captured schema; a fully migrated capture is unchanged.
  - **A backup URL cannot target another database.** Capture refuses a privileged backup URL that
    names a different database than the running project, or reaches it through a different host or
    port unless `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` declares a proxy alias; a malformed backup URL
    reports its variable and parse-error class without echoing the URL or its credentials.
  - **Restore refuses a backup URL that targets another database.** Restore and its post-restore
    migration apply the same identity guard as capture: a different database name refuses, and a
    different host or port refuses unless `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1` declares a proxy
    alias. The post-restore migration reuses the guarded connection instead of resolving it again.
  - **Forward restore migrates under the privileged role and refuses a newer target.** A DR
    snapshot restore runs its forward migration in a fresh privileged command bound to the
    restored target, so a backup behind the installed modules applies its schema while the
    serving connection stays restricted; an in-place target with schema objects the archive does
    not define (control tables every capture preserves are exempt) is refused before `pg_restore`,
    so after review remove those target-only objects and their migration-recorder rows and retry;
    the forward migration recreates them.
  - **Restore refuses a backup-catalog identity collision.** An artifact-backed database restore
    reads the archive's backup-catalog rows before `pg_restore` and refuses, without replacing the
    target, when the archive carries a different capture at the trusted artifact's id, when its
    filename already exists under another id, or when the catalog cannot be read; the post-restore
    catalog write only updates a row it can prove is the same capture.
  - **Removing a module removes its dependency entry.** `quickscale remove <module>` deletes the
    module's managed `pyproject.toml` path dependency and refreshes `poetry.lock`, and restores the
    module tree and project files if the lock refresh fails; a same-named user replacement from
    another path is left untouched.
  - **A rolled-back restore request launches no child.** The backups restore dispatch registers its
    `quickscale_backups_restore` child with `transaction.on_commit`, so a caller transaction that
    rolls back starts no restore; the claim is still persisted immediately, the outermost commit
    launches exactly one child, and a spawn failure is logged and rolls the claim back to its prior
    recoverable state.
  - **Restore permission is an explicit request value.** The backups module reads
    `QS_BACKUPS_ALLOW_RESTORE` and passes `allow_restore` on every restore request; the DR engine
    no longer reads the variable and refuses a request that omits the value outside local `DEBUG`.
  - **Tenant scope cleanup keeps the prior context.** `org_scope()`, `org_scope_restored()` and
    `tenant_context()` restore the prior organization ContextVar and PostgreSQL tenant setting when
    setup, body, or cleanup fails; a later no-context query fails closed instead of retaining the
    departed organization, and a cleanup that cannot run after a database error is logged rather
    than replacing the original error.
  - **Tenant many-to-many through tables are derived and gated.** The tenant-table conformance
    gate derives every auto-created ManyToMany through table between tenant models from its
    relation endpoints, records the three existing tables as reviewed deferrals until the
    migration release adds organization scope or a same-org constraint, and fails a new one;
    `quickscale_orgs.W008` lists each derived table.
  - **Apply recovery records its desired intent.** The recovery ledger can carry a canonical,
    nonsecret digest of the desired configuration and execution choices, keeps it across
    checkpoints and recovery rewrites, and refuses an intent written by a newer QuickScale
    rather than reading it.
  - **Interrupted applies resume only for the same intent.** `quickscale apply` binds the
    canonical desired configuration and invocation options before the first step and refuses a
    changed, legacy, or newer-format recovery before embedding; `--discard-recovery` starts a
    reviewed fresh apply and rolls back no local or remote effect, and refuses to reuse a
    generated scaffold or an unresolved module prefix under a changed intent.
  - **Module embeds keep recovery state and partial refs honest.** Each embed checkpoint commits
    only the module subtree and the authoritative QuickScale files, leaving the transient
    `.quickscale/apply-recovery*` ledger untracked and removing an already-tracked legacy copy
    from the index without rewriting its history. A module's split commit is recorded only when
    local subtree evidence proves it, a missing recorded ref is repaired from that evidence
    rather than a moving branch, and a retry carries each completed embed's verified ref into
    `state.yml` instead of re-adding it, refusing any scheduled module prefix it cannot prove.
  - **Docker apply resumes verified checkpoints and separates startup from migrations.**
    `quickscale apply` with Docker enabled runs startup without schema work, so the migration
    stage is the only apply schema owner; a migration-only retry re-proves matching Compose,
    daemon, volume and database evidence under the recorded namespace admission, while a changed,
    missing or unsettled target refuses and names the settlement procedure. A first provision that
    attempted startup without saved evidence keeps its vacancy guard, and `--discard-recovery`
    rolls back no effect.
  - **Apply wires only the installed module set.** `quickscale apply --no-modules` publishes
    a fresh project and regenerates managed wiring from the modules recorded in
    `.quickscale/state.yml`, so a module that is only in `quickscale.yml` stays pending instead of
    reaching generated settings, URLs, or project scaffolding.
  - **An unconfirmed volume teardown keeps its settlement marker.** `quickscale down --volumes`
    keeps the namespace `.pending` marker and refuses a same-namespace start when Docker does not
    confirm a removal, while a confirmed rejection clears it.
  - **Desired configuration writes are atomic.** `quickscale plan` and `quickscale apply` stage the
    selected configuration file beside its destination and publish it with one replacement, so a
    failed write keeps the previous bytes, permissions, owner and access ACL and the file reopens
    through the same parser. A force apply preserves the selected file, a supported configuration
    link at the project root with its target-root link chain and alias, and an external or
    project-root referent, and refuses a link inside a project directory or a chain the swap would
    move.
  - **Apply publication runs under the project lock.** `quickscale apply` stages a fresh project
    beside its destination, admits the target under `.quickscale/state.lock`, and holds that one
    lock through Git initialization and the step runner; before recording adoption or mutating,
    it rechecks the update journal under the same lock, so an unfinished update blocks a sibling
    apply and its owner resumes it. A force swap keeps a recovery copy of the replaced project;
    an interrupted publication moves the original entries back where it can, retains the backup
    when it cannot, preserves entries another writer added meanwhile, and a plain retry removes
    apply-owned probe or staging entries left behind.
  - **An account creates one organization.** Ordinary creation through `/orgs/new/` and
    `/orgs/api/` succeeds only while the account has no organization membership; a second create
    returns a shaped validation error, writes no organization or membership rows, and leaves the
    active-organization session unchanged.
  - **Organization selection keeps the server in sync.** The generated SaaS shell no longer
    offers a workspace switcher or a second-organization create action; opening a workspace is a
    full document navigation through `/orgs/<slug>/select/`, which records the active organization
    before the SPA loads so flat blog, listings, and CRM content follow it.
  - **Organization lists paginate.** `GET /orgs/api/` answers one bare page of the acting user's
    memberships, sized by `QS_ORGS_ORGANIZATIONS_PER_PAGE` with a deterministic order and
    an empty page past the end, and the generated theme follows pages so no organization is lost.
  - **Every local and hosted gate re-runs before publication.** The gate registry rejects a gate
    that declares local and hosted contexts without the publish context, and the publish workflow
    runs the module app-declaration check and the registered script-gate suites.
  - **Publish preparation keeps the original dependency files.** A failed, interrupted or repeated
    `scripts/publish.sh` run restores each prepared `pyproject.toml` from its backup, so path
    dependencies survive a retry; the prepare helper refuses to overwrite an outstanding backup that
    matches neither the original file nor its prepared form.
  - **Blank optional form fields submit.** An untouched optional email, URL, minimum-length or
    regex field in the generated React form submits as an empty string instead of blocking
    validation, while required blanks and invalid non-empty values still fail.
  - **CRM lists batch their related reads.** Company, stage, contact and deal lists keep their
    declared relation plan, annotate same-organization counts and deal-owner membership, and read
    tags from the scoped prefetch cache, so a page's query count stays flat as it grows to 50 rows.
  - **CRM writes run through module services.** CRM API writes, the organization-scoped rules
    behind its validation and display fields, and its bulk deal transitions live in
    `quickscale_modules_crm.services`, so serializers keep only input validation and output
    shaping.
  - **Forms writes and exports run through module services.** The public submission flow (spam
    screening, field-value snapshots, notification and analytics), the admin submission update and
    read boundary, and the CSV export rules live in `quickscale_modules_forms.services`, so the
    API views keep only request validation and response rendering.
  - **Organizations writes and member rules run through module services.** The organization,
    membership, invitation, and settings rules behind the HTML pages and JSON API — including the
    invitation acceptance transaction and its post-commit email — live in
    `quickscale_modules_orgs.services`, so views and forms validate input and render results.
  - **Private org views resolve services through their defining module.** The orgs module's
    private view modules import each service name they call from the module that defines it,
    so no private module imports the `services` facade as a module.
  - **Contact recency only moves forward.** Creating a contact note advances `last_contacted_at`
    only when the stored value is unset or older, so a delayed earlier note cannot overwrite a
    newer interaction time.
  - **CRM partial edits keep concurrent changes.** A contact or deal update writes only the
    submitted fields inside one transaction with its tags, so a stale edit cannot revert a newer
    `last_contacted_at` or a bulk stage move; deleting a stage that still holds deals answers
    `409` instead of a server error.
  - **Publication fields are bounded before persistence.** Blog and listing publish requests
    validate titles, tag names, featured-image alt text, locations and generated slugs against
    their model-declared lengths and answer a shaped `400` field error instead of a failed
    database write; a duplicate slug still answers `409`.
  - **Publication inputs answer field errors.** A listing price outside its decimal column's range
    and a malformed submission date filter return shaped `400` errors, and a partial blog-post or
    listing save persists the slug and excerpt it derives from the submitted fields.
  - **A declined terminal prompt is a failure.** `quickscale push` and `quickscale deploy railway`
    report a failed status when the operator declines a preflight or confirmation prompt, matching
    the documented CLI contract; an optional choice or a completed no-op still succeeds.
  - **Module admission guidance agrees with the loader.** The architecture and extension guides state
    that a present module directory requires its manifest and adapter while an absent directory
    remains a valid subset, and a named review step checks the linked guides against those four
    admission cases.
  - **Billing reconciliation reports provider failures.** `quickscale_billing_reconcile_checkouts`
    keeps later organizations' progress and prints its summary before reporting a failed status
    when a Stripe lookup fails or a malformed provider response occurs; live or pending
    reservations and successful dry runs remain successful outcomes.
  - **Partial social saves keep derived values current.** Saving a social link or embed with
    `update_fields` that names `url` also writes the normalized URL, detected provider and refreshed
    embed preview metadata, so the public payload never serves the previous destination.
  - **Admin bulk deletes clear social caches.** Deleting social links or embeds from the Django
    admin clears the affected organization's public cache keys on commit, so the public payload
    never serves deleted entries.
  - **A running stack is reconciled, not refused.** `quickscale up` and `quickscale apply` accept a
    port already published by this project's own Compose backend and let Compose restart or
    recreate it; a port held by an unrelated process still fails with the conflict guidance.
  - **Compose teardown and container lookup prove their target.** `quickscale down` resolves the
    effective Compose model once, stops only that model's declared services, removes its managed networks and
    fails closed instead of running a name-only teardown when the model cannot
    be resolved; the apply
    stale-volume preflight releases containers from the same model; `quickscale down --volumes`
    removes only volumes whose Compose project, logical key and physical name still match the
    inspected model and refuses when that census cannot be proven; `quickscale shell`,
    `manage` and the post-start Django commands refuse to guess a backend container when Compose
    identity or its service labels cannot be verified, and one-off `compose run` containers are
    never treated as a persistent service.
  - **A first apply with modules embeds them.** The module embed check ignores QuickScale's own
    `.quickscale/apply-recovery.yml`, so recording the apply intent no longer reports a false
    "uncommitted changes" error before the first subtree embed.
  - **Automated prompts and documentation are discovered.** The non-interactive CLI contract
    derives the `plan`, `apply`, `update` and `remove` call trees, so a new direct prompt fails
    unless it routes through the shared helper or a reviewed manifest-default owner; every tracked
    content document under `docs/` is required to be linked from `docs/index.md`, with the release
    directory and the Adaptive include documented as exceptions.
  - **Backup tools receive the password exactly.** `pg_dump` and `pg_restore` receive the
    configured PostgreSQL password byte-for-byte, so a role password whose leading or trailing
    characters are whitespace authenticates instead of being silently altered.
  - **The UI kit spike ships its widget pattern.** `quickscale_ui` provides button, badge and card
    component classes with `qs_ui` template tags, plus an Alpine dropdown that follows the WAI-ARIA
    menu-button pattern and passes axe at WCAG 2.2 AA on a scratch Tailwind 4 setup.
  - **htmx responses follow the kit rulebook.** `quickscale_ui` ships `django-htmx` response
    helpers and middleware for out-of-band flash messages, `HX-Redirect` completing submits and
    login redirects, no-swap 403 permission messages, 422 invalid forms and parent-page
    redirects for fragment URLs; a fresh generated project declares `django-htmx`, installs both
    middleware entries in that order, and renders the shell's single `#qs-messages` region; a
    kit script sets htmx's `responseHandling` table and `quickscale_ui.testing.htmx_request`
    sends the browser's headers from tests. The shell loads the Django-shipped htmx build and
    the theme's Alpine entry with the kit's widget and boot scripts, so htmx filters push
    history and the kit's Alpine widgets initialize on server-rendered pages.
  - **The UI kit detects JavaScript failures.** `quickscale_ui` ships a failure-detection script
    that reports uncaught errors, unhandled rejections, CSP violations and htmx failures to the
    new `csp_report` endpoint, shows a visible failure alert, gives islands a mount-failure state
    and marks the document `data-qs-ready` after initialization; the endpoint accepts the kit's
    JSON, legacy CSP and Reporting API payloads and logs them for the project's error tracker.
  - **The CLI reports overlapping module URL prefixes.** `quickscale check` reads a project's
    embedded module manifests and fails when a module adds an include target under another
    module's prefix, or one module's mount sits inside another's, before `apply` writes the
    managed URLconf.
  - **The UI kit ships as a lockstep distribution.** Fresh generated projects pin
    `quickscale-ui`, install `quickscale_ui`, and resolve the kit from declared dependencies;
    auth, billing, blog, CRM, forms, listings and orgs declare the kit because their templates load
    `qs_ui`.
  - **Module surface answers are checked against the real dependency and override path.** The
    conventions gate refuses a module whose templates load `qs_ui` without declaring
    `quickscale-ui`, and a `templates` declaration whose README answer names no project override
    path (`templates/<app label>/`) or explicit presentation surface; notifications' README names
    `templates/quickscale_notifications/`.
  - **Module manifests declare their extension surfaces.** Every shipped `module.yml` lists the
    extension mechanisms its module documents — settings, templates, base classes, and, when
    shipped, an extension class or signals — and `make check-module-conventions` refuses an
    unknown value or a declaration that disagrees with the README or the module's files.
  - **Modules resolve one cached extension class.** A module's `QS_<MODULE>_EXTENSION` setting
    selects a subclass of the class its manifest declares, `get_extension()` returns one cached
    instance per module and refreshes it when the setting changes, and a system check refuses an
    unimportable path or a non-subclass.
  - **Generated CI reports public-page performance.** The generated workflow audits its public
    pages with Lighthouse three times each, reports LCP, CLS, total blocking time and TTFB against
    their budgets as warnings, and uploads the reports as an artifact; module pages the shell does
    not enable are skipped.
  - **Notifications ship a behavior extension class.** A project subclasses `NotificationsExtension`
    and names it in `QS_NOTIFICATIONS_EXTENSION` to replace the delivery backend; the default class
    keeps sending through Django's configured email backend.
  - **The module extension contract names four surfaces.** The contract describes settings,
    templates, base classes, and the per-module extension class selected by `QS_<MODULE>_EXTENSION`,
    with signals as the event companion; service APIs are the module's public API.
  - **A fresh generated project passes its own lint.** The generated
    `tests/test_public_caching.py` groups its kit import with the Django imports, so a new
    `showcase_react` project's Ruff run reports no import-order error.
  - **Generated lint leaves the managed wiring alone.** A fresh `showcase_react` project's Ruff
    configuration and pre-commit hooks exclude the apply-managed `settings/modules.py` and
    `urls_modules.py`, and `scripts/lint.sh` keeps the `--backend` alias while rejecting an
    unknown flag.
  - **The contract vintage gate binds each adopted step to its evidence.** A commit that changes an
    existing generated-project step's class, content check, targets, optionality or package minimum
    must issue a new step id, while a prose-only edit keeps its id only with an explicit
    `prose_only` marker; steps that earlier releases rewrote in place are reissued —
    `sa153e3-public-page-prerender-reverted-v2`, `sa219-discovery-seam-producer-v2`,
    `sa219-foundation-enabled-flags-v2`, `sa219-module-enabled-flags-v2`,
    `sa219-orgs-mode-setting-v2`, `sa223-billing-url-mount-v2`, `sa223-crm-forms-url-mount-v2`,
    `sa223-orgs-url-mount-v2`, `sa223-theme-error-shape-v2`,
    `sa223-theme-error-shape-social-v2`, `sa223-theme-error-shape-forms-v2`,
    `sa226-org-role-back-offices-v2`, `sa235-module-shell-routes-v2`,
    `sa258-runtime-seam-tag-v2`, `sa261-seam-module-api-paths-v2`, `sa274-crm-theme-stats-v2`,
    `sa276-theme-seam-consumers-v2`, `sa289-theme-one-error-parser-v2`,
    `sa289-theme-request-client-and-seam-paths-v2`, `sa320-managed-module-hooks-v2`,
    `sa320b-theme-module-contracts-v2`, `sa333-react-theme-advisories-v2`,
    `sa348c-session-backed-org-selection-v2`, `sa349-org-list-pagination-v2`,
    `sa353-blank-optional-form-fields-v2`, `sa372a-env-var-rename-v2`,
    `sa373-module-qs-settings-v2`, `sa373c-orgs-mode-setting-v2`,
    `sa373c-sa372a-merged-theme-settings-v2`, `sa377b-strict-csp-report-only-v2`, and
    `sa379c-generated-shell-failure-detection-v2` — so a recorded id always names the evidence the
    project actually adopted.
  - **Client failure reports and logs are bounded and redacted.** The report endpoint accepts an
    allowlisted payload with a token-stripped path, logs a bounded entry count per request and
    throttles a flood with `429`; the generated JSON log formatter removes token, query and email
    shapes before any handler writes a record. Forms notification logs name the submission and
    form and a recipient count instead of addresses.
  - **The generated frontend test lane collects its tests.** A fresh `showcase_react` project's
    `pnpm test:coverage` runs the island and kit component tests under `frontend/src/test/` and
    passes the configured per-file thresholds instead of failing with "No test files found".
  - **Gate tests derive their ledgers.** Closing a roadmap ticket no longer edits a test pin or a
    count literal: the roadmap consistency test reads closed tickets from the roadmap itself, and
    the generated-project     and module-wiring suites count each module's declared Django settings
    from its `module.yml`, so adding a setting needs no count edit.
  - **The UI kit joins every gate.** One workspace-package roster in
    `scripts/gate_registry.json` derives the lint, typecheck, unit, Bandit, CSRF-exempt, coverage
    and version roots, the kit suite runs in local and hosted CI, and `quickscale check` compares
    the managed stylesheet stamp with the kit version installed in the project's own environment.
  - **A retired manifest wiring field is refused.** A `module.yml` that declares the retired
    `spa_routes` wiring field fails to load with an error naming it and the server-rendered
    `url_includes` / `pre_home_url_includes` replacement.
  - **Retired SPA references are cleaned and guarded.** The module authoring checklist names only
    `_TEMPLATE_MODULE_URLS`, rule 31 is a retired stub, and `make check-module-conventions` refuses
    a stale rule citation or a retired seam/client-hook identifier in an authoritative document.
  - **Interrupted module updates resume safely.** `quickscale update` refuses to resume over a
    commit or file change the interrupted transaction did not record, and `quickscale remove`
    refuses while an update journal is pending, so recovery never restores over later operator work.
  - **The release roster drives publishing.** Every publish station derives its package and
    distribution list from `scripts/gate_registry.json` through
    `scripts/workspace_packages.py --format=shell|json`, so adding or removing a released
    distribution edits the roster only; a release test refuses a reintroduced hand-written list.
  - **CI and install follow the release roster.** The hosted lint, typecheck, unit and codecov
    stations, the E2E wheelhouse and the global install build derive their package and coverage
    lists from `scripts/gate_registry.json` through `scripts/workspace_packages.py`, and a roster
    test refuses a literal list at every known station; the hosted E2E jobs run in the shared
    verification workflow on pushes to `main`, `develop` and release branches, on pull requests
    targeting `main` or `develop`, and on release tags.
  - **The full local build follows the release roster.** `make build` and `make clean` read the
    coordinated-release directories in release order from `scripts/gate_registry.json`, route the
    core wheel through the shared core-build step, and exclude a maintainer-only package with no
    release order.
  - **Bandit suppressions are keyed by file and rule.** The security ledger records each
    `quickscale_ui` finding once per file and Bandit test ID, so shifting a suppressed line needs
    no ledger edit while an unlisted finding still fails the gate.
  - **Listing publish errors keep their cause.** A listings publish write that the payload price
    cannot explain answers the generic `publish_failed` server error and logs the unexpected
    database failure, while an out-of-range price or a price-column rejection stays a shaped
    `price` field error.
  - **A retired environment name fails startup.** A generated project refuses a leftover
    `QUICKSCALE_*` or unprefixed `RUNTIME_*` variable — in the process environment or the
    `settings.ini`/`.env` file decouple reads — and names the module-declared replacement where one
    exists (`QUICKSCALE_MODE` becomes `QS_ORGS_MODE`) or the `QS_*` name otherwise; a custom
    `*_env_var` name that uses the retired prefix or the `_DATABASE_` marker is refused at plan
    time, and `quickscale deploy railway` applies the same refusal before it changes the service.
  - **Module names in core and kit strings are gated.** `make check-module-conventions` scans
    `quickscale_core` and `quickscale_ui` for a module's package, app label, template path or
    `QS_*` setting name in string form, and each remaining site records its reason, revisit
    trigger and conforming fix.
  - **Log redaction covers every generated handler.** A generated project's adoption check
    requires every handler in each settings file's `LOGGING` block to list the shared `redaction`
    filter and refuses a block it cannot read; the generator test proves the same coverage.
  - **A purge records its history in the database.** A completed organization purge writes the
    organization UUID, purge ID and completion time to a purge-history table that every QuickScale
    database dump excludes, so restoring an older recovery point cannot overwrite it.
  - **An existing purge journal imports into the database history.**
    `quickscale_orgs_import_journal_history` reads a legacy file purge journal without changing it
    and records each terminal purge in `OrganizationPurgeHistory`; pass `--directory` to name the
    journal explicitly. A missing or unreadable journal, a pending intent with no terminal intent
    recorded after it, or another lifecycle operation running refuses with no rows written, a rerun
    adds nothing, and `--dry-run` reports the counts.
  - **An in-place restore re-applies recorded purges.** A database restore reads the target's purge
    history before `pg_restore`, keeps it through the restore, and re-applies every recorded purge
    inside the same lifecycle lease, so a restore cannot resurrect a purged organization; an
    unreadable history refuses the restore.
  - **An interrupted restore leaves a durable replay-pending mark.** A database restore writes a
    restore-level replay-pending marker into the preserved purge history immediately before
    `pg_restore` and clears it only after every recorded purge is re-applied; a process that stops
    in between leaves the marker, so the orgs system check fails `manage.py check` and the next
    deploy until a retry clears it.
  - **A capture carries the source's purge history.** Capture stores the database's registered
    purge history and a non-secret source database identity in the artifact metadata, and refuses
    the capture when that history cannot be read, so a cross-database restore can prove which
    recorded purges the dump predates.
  - **A copy restore carries the source purge history.** A restore into a different database reads
    the target's, the restored artifact's, every retained report's and the source database's
    recorded purges over a declared read-only `QS_BACKUPS_SOURCE_DB_URL` connection and re-applies
    their union, and refuses before replacing the target when that source history is unreachable.
  - **Backups documents its source connection.** The backups README names the read-only
    `QS_BACKUPS_SOURCE_DB_URL` declaration and `QS_BACKUPS_ALLOW_DB_HOST_ALIAS=1`, which
    relaxes only a connection's host and port comparison and never the database name.
  - **A lost source no longer blocks disaster recovery.** A cross-database restore accepts a
    typed `--source-lost` acknowledgement naming the recorded source database, applies the target's
    and every retained report's purge history without reading the lost source, and names the
    unrecoverable window: the newest readable retained capture of that source when it is strictly
    newer than the restored capture, otherwise the restored capture.
  - **Disaster-recovery guidance covers the purge window.** The Railway operations runbook documents
    scheduled captures sized to accepted data loss and a verified capture after each completed
    organization purge.
  - **An older recovery point keeps newer purges.** A database restore unions the purge history
    captured by every retained report of the same source, so restoring an older point in place, as
    a copy, or with `--source-lost` keeps an organization purged after that point absent when the
    purge is recorded in the target's or a retained report's history; an unreadable retained report
    refuses the restore. The lost-source runbook states the window that remains when no such
    evidence survives.
  - **A lock-release error does not mask a completed restore.** When the restore lifecycle lock
    cannot be released after the database was replaced, `quickscale_backups_restore` keeps the
    restore's existing warnings, adds a `lifecycle_lock_release_failed` warning, and leaves the
    artifact restored; only a restore failure marks it `failed`.
  - **The user manual matches the shipped CLI.** The manual documents the interactive overwrite
    prompt, all twelve modules, the prefixed backups commands, the required `QS_RUNTIME_DB_URL`,
    the managed island registry and shims, and the supported update-recovery path; a docs check
    resolves fenced `quickscale` flags through the Click tree and `manage.py` names through the
    shipped commands.
  - **Module pages keep one main landmark and name their role selectors.** The analytics dashboard
    renders inside the shell's single `<main>`, every organization member row's role selector
    carries a per-member accessible name through `qs_select aria_label`, and a module-template
    check refuses a nested `<main>` or an unnamed kit form control.
  - **The generated admin pages have one template source.** A fresh `showcase_react` project
    renders its admin index and app-index overrides from the shared `common/templates/admin/`
    files, and the generator no longer carries shadowed root copies.
  - **Runtime contract changes bind their adoption evidence.** A new generated-project step for a
    changed core or shipped-module runtime tree cannot be `informational`: a core runtime change
    records from the lockstep pin as `package` or from a verified manual edit, while a
    shipped-module runtime change must bind the embedded module evidence under `modules/<name>/`.
    The reissued scheduled-command steps check each installed module's effective enabled setting
    and the module service's read, so a core-only upgrade leaves a stale embedded checkout
    unadopted.
  - **Paged module lists keep a stable order.** CRM list endpoints end both their default and
    `?ordering=` orderings on a unique key, and the forms admin lists end their default ordering
    on `pk`, so rows that share a sort value cannot repeat or go missing across pages while the
    result set is unchanged.
  - **Public form submissions confirm the save.** The server-rendered form page states that the
    submission was saved and that the submitter need not send it again or wait for a confirmation
    email, beside any configured success message; the notification email names its purpose and
    recipient role, and `notification_status` describes the best-effort email to the form's
    configured recipients with no delivery promise.
  - **Public forms redirect after submission.** A successful HTML POST follows the configured
    `redirect_url` or shows a one-time confirmation on a GET, so refreshing does not resend the form.
  - **Generated projects require a Poetry lockfile.** Generation exits nonzero when `poetry lock`
    fails, times out, or Poetry is missing, and leaves no half-written project; `QS_SKIP_POETRY_LOCK=1`
    remains only the offline probe path. The generated Dockerfile copies `poetry.lock` as a
    required build input, so an image build fails rather than re-resolving dependencies.
  - **Generated package names are validated.** `quickscale plan` and `quickscale apply` refuse an
    explicit Python package name that would shadow a reserved import or a generated scaffold path,
    such as `django` or `tests`, before writing project files.
  - **Read-only previews and path-segment identity are checked.** A management command may default
    to a read-only preview when an explicit flag selects writes, and rule 37 reads module names in
    bare path-segment literals while recording the three legacy `.quickscale/backups/` sites until
    a compatible move.
  - **Gunicorn serves four concurrent requests per worker by default.** A fresh project's
    `start.sh` runs its one worker with `GUNICORN_THREADS` threads (default 4), so a request
    waiting on the database or a vendor API no longer blocks every other visitor, at up to one
    PostgreSQL connection per thread; an existing project adopts the two launcher lines through
    one manual contract step.
  - **Generated image builds exclude nested `node_modules`.** A fresh project's `.dockerignore`
    keeps the root `node_modules/` rule and adds `**/node_modules`, so a checkout with installed
    frontend dependencies no longer sends `frontend/node_modules` into a Docker build and
    `docker compose up --build`/`quickscale up` no longer aborts on pnpm's host store path; an
    existing project adopts both lines through one manual contract step.
  - **Local settings stay out of image builds.** A fresh project's `.dockerignore` and `.gitignore`
    exclude both local configuration files the generated settings read (`settings.ini` and `.env`)
    from the project, package and settings directories python-decouple searches, while every
    deployment input, including Vite's `frontend/.env`, remains in the Docker build context.
  - **Generated island shims are classified as generated output.** The migration audit recognizes a
    donor's `frontend/src/islands/quickscale/*.ts` shim as generated output and compares it with the
    recipient's managed copy instead of reporting it as project-owned, while a project's own
    islands under `frontend/src/islands/` stay project-owned.
  - **Privilege mode has one owner.** The runtime package owns the sanctioned privileged-command
    set, the process-mode classification and the one-shot environment selected by the generated
    launchers, `quickscale manage` and native `quickscale apply` migrations and cache-table
    bootstrap, which run schema work under the superuser connection with the restricted runtime URL
    cleared while ordinary serving keeps the runtime role; the settings facade, organizations boot
    guard, CLI, DR adapter and migration tooling read that one source instead of keeping command
    allowlist copies.
  - **The web worker refuses maintenance credentials.** The generated `start.sh` marks the
    serving process with `QS_SERVING_PROCESS=1`; the DR credential resolver and the backups admin
    create/restore dispatch refuse it before reading `DATABASE_URL` or a project `.env`, and a
    separate one-off operator job runs the capture or restore outside the serving process.
  - **The serving process holds only the restricted database credential.** The generated
    `predeploy.sh` creates or updates the runtime role before migrations, and `start.sh` strips
    `DATABASE_URL`, `DATABASE_PUBLIC_URL`, `QS_BACKUPS_DB_URL` and `QS_BACKUPS_SOURCE_DB_URL` before
    Gunicorn starts; production and local settings select their database URL through one runtime call.
  - **The generated launcher env checks and settings reads are package-owned.** A fresh project's
    `start.sh` and `predeploy.sh` ask `quickscale_core.runtime.env` for their critical-variable lists
    and the restricted runtime database URL's name, and the generated settings read their QuickScale
    values through the same package, so renaming those names changes the package and the operator
    interface rather than each generated file; the website-migration preflight refuses a donor that
    performs a direct `DATABASE_URL` lookup outside the serving-gated selection.
  - **The roadmap board is derived from the schedule.** `scripts/roadmap_tool.py` reports each
    track's next item, open dependencies and file overlaps, writes the board's queues, diagram,
    next-ready line and track states back into the roadmap, owns the roadmap consistency controls,
    and its `sync --check` rejects a board that no longer matches the written schedule, task bodies
    and queue; live readiness remains a separate `ready` check.
  - **Audit links are checked against the roadmap.** `scripts/roadmap_tool.py check-audits` fails
    when an open audit finding or gap lacks a backticked citation in a task or the Deferred table,
    and when a task audit field, decision source, Deferred table or audit section cites a slug
    absent from every audit index or audit prose.
  - **A failed DR surface fails the command.** `quickscale dr execute` stores and prints the
    same aggregated report and reports failure when a selected surface ends `failed` or
    `partial`, while completed surfaces and intentional skips keep their success status and
    `manual_required` surfaces remain reported follow-ups.
  - **M5 restores run under exclusive maintenance.** The operator runbook names the target and
    rollback-point verifiers, drains serving writers, suspends scheduled retention and pin
    changes, refuses a retry until the earlier writer is proved stopped and the report authorizes
    it, and resumes traffic only after a verified finalization or a proved rollback, with both
    paths rehearsed on disposable databases.
  - **Required CI applies both coverage floors.** Local CI, branch CI and tag publication run the
    combined 90% equal-weight package mean and 80% per-file check, hosted unit lanes report coverage
    without enforcing their own thresholds, and the backups coverage phase runs serially so its
    database matches the configured backup URL.
  - **Manual release preparation follows the workspace roster.** `scripts/prepare_publish.py`
    derives every coordinated sibling rewrite from the workspace roster, and
    `scripts/check_release_wheel_metadata.py` rejects a built wheel that names a coordinated sibling
    by path or whose dependency range excludes the released version.
  - **Gunicorn access output follows the shared redaction policy.** The generated
    `gunicorn.conf.py` writes access events through the same JSON formatter the application
    logging uses, with method, path, status, bytes, request time and client address only; query
    strings, full UUIDs and other token-shaped path segments, email addresses and referrers never
    reach the output, and `start.sh` loads the config explicitly.
  - **Tag publication runs the rendered frontend lint.** The publish gate invokes the same rendered
    ESLint and TypeScript proof as branch CI on both theme variants before the generated-project
    type-check and build, so a lint-only failure stops the tag before packages build.
  - **Readiness waits for the database cache bootstrap.** The generated `/ready/` probe answers
    `503` while the selected database cache table is missing, and `predeploy.sh` lets Django's
    `createcachetable` create that table from the effective `CACHES` selection instead of
    repeating a `REDIS_URL` check; an existing project adopts both through one manual contract
    step.
  - **The tag publish path ships one verified release candidate.** The hosted workflow builds every
    release artifact once in an unprivileged job and records each file's size and SHA-256 in a
    candidate manifest, then an isolated job verifies that manifest, builds each archived sdist and
    installs exactly the recorded wheels before either index upload; a mutated or extra artifact is
    refused.
  - **Manual publication ships the same verified candidate.** `scripts/publish.sh build` writes one
    fresh candidate in `dist/`, and `test`/`prod`/`full` either build that candidate or consume an
    explicitly supplied `--manifest`/`--dist-dir` pair, smoke its exact files, and upload only the
    manifest-listed wheel and sdist per distribution; a changed or stale artifact is refused.
  - **Publication reconciles the indexed bytes.** After a PyPI upload, the release gate compares
    every verified candidate filename and SHA-256 with the index before the GitHub Release is
    created, including a file an earlier attempt already uploaded; a differing digest fails, and a
    transient index error uses the same bounded retry budget as a slow index.
  - **Production promotion follows a verified TestPyPI stage.** The tag publish path uploads the
    one verified release candidate to TestPyPI, then promotes it to PyPI only after an unprivileged
    job confirms every candidate filename and SHA-256 there; a failed staging upload, a changed
    file or missing index evidence stops the promotion, while manual production-only publication
    keeps its exact-file check and operator approval.
  - **Release closeout verifies the published bytes.** Phase 7 runs
    `scripts/check_release_closeout.py`, which re-verifies the candidate and its checksum companion,
    re-runs the installed-artifact smoke on the exact wheels, and requires each release
    distribution's TestPyPI and PyPI entries to carry exactly the candidate's filenames, versions
    and SHA-256; it records the source revision, manifest, install result and each index's
    filenames, versions and digests in one document.
  - **Release-candidate package and generated-install coverage is recorded against the shared
    manifest.** A candidate's manifest inventory, each wheel's coordinated dependency ranges and
    the core wheel's bundled module manifests are checked, and audit coverage records the lockstep
    pins and complete mapped output set of a generation from the installed candidate; the resolved
    lockfile remains the normal generation path and is excluded from the offline probe.
  - **Deploy holds the project operation lock through its remote phase.** `quickscale deploy
    railway` refuses a competing project operation or a deployment input that changed after
    preflight, and `.quickscale/state.yml` keeps the operator's umask and default ACL when it is
    written.
  - **Website-migration promotion keeps the prior recipient.** An iterate promotion stages the
    replacement beside the recipient, publishes it with one no-replace rename, and preserves the
    previous tree for recovery when publication fails, restoring it in place when it can and
    retaining it otherwise; a report destination that aliases a promotion path by case is refused
    on case-insensitive volumes.
  - **Website migration reconciles the build-context ignore file.** A fresh-first migration rewrites
    the scaffold project name in the recipient's `.dockerignore`, so the Docker build context no
    longer carries the old package path.
  - **Private modules import their defining siblings.** Disaster-recovery internals and CLI command
    helpers import the sibling modules that define their collaborators, the runtime DR facade
    resolves its primitives through the private defining module as a package-only contract step,
    and `scripts/check_split_facade_imports.py` reports no private-module facade reach.
  - **Serving credentials follow module declarations.** The generated launcher and its operator
    guides render their serving-strip list from each module's `project_blocks.serving_strip_env`
    declaration instead of a core template literal, and a closed backup restore gate reports
    through `CommandError` while still recording the refusal on the artifact.
  - **The quality gate passes.** `make quality` reports no dead code, no function above cyclomatic
    complexity 20, no source file at 800 lines and no 20-line duplication block; its remaining
    findings are advisory warnings only.
  - **Apply and restore failure paths stay regression-tested.** The publication boundary's
    replaced-stage, unreadable-marker and FIFO cleanup refusals, the purge-history registration and
    restore-hook contracts, and DR capture's remote, sidecar and persistence failures now fail the
    unit lane when regressed; no production behavior changes.

  - **Railway settings are applied through the API.** `quickscale deploy railway` applies the
    project contract's start command, pre-deploy command, readiness path and timeout, and restart
    policy through Railway's public API, reads them back, refuses a mismatch, clears a legacy
    Config File path, and deploys only afterward. Generated projects no longer emit
    `railway.json`/`railway.toml`, and a root legacy file is refused; an existing project
    records the new adoption step before a plain deploy proceeds.
  - **Concurrent E2E Poetry installs are isolated.** `scripts/test_e2e.sh` runs generated-project
    Poetry with the keyring disabled and bounded request retries, and each checkout, lane and xdist
    worker keeps its own warm Poetry cache under `$XDG_CACHE_HOME/quickscale-e2e`, locked per run and
    reclaimed after 14 days unused; lane logs list the slowest tests.
  - **Security gates reuse verified scanner downloads.** The pinned Trivy, gitleaks and actionlint
    archives are cached under `$XDG_CACHE_HOME/quickscale` (default `~/.cache/quickscale`) and
    re-verified on every use, and the Trivy vulnerability database is shared behind one lock and a
    24-hour freshness marker, so a warm `make check-dependency-vulnerabilities` run needs no
    network.
  - **The module seal check reads the current tree directly.** `make release-check-module-seals`
    compares each module's tree at `HEAD` with its seal tag and computes a subtree split only to
    name a stale module, so a clean check no longer splits every module.
  - **E2E development-command tests run in parallel classes.** The CLI development-command E2E
    cases are split into three workflow classes with runner-reserved per-worker ports, so
    `--dist loadscope` spreads them across workers; `make test-e2e` forwards only `-k <expr>`,
    ignores `PYTEST_ADDOPTS`, and skips a lane with no matching test.
  - **Test-commons ownership is a standalone policy document.** The rule that places org-context
    runtime helpers with the orgs module and cross-module test plumbing under `tests_shared/` now
    lives in `docs/technical/decisions-test-commons.md`, indexed with the other authoritative docs.
  - **The runtime settings facade is split below the quality cap.** `quickscale_core.runtime.settings`
    keeps every public name while its correlation-id and log-redaction helpers move into a private
    runtime module, keeping the facade under the 800-line file cap.
  - **The orgs admin splits its scope resolver below the quality cap.** The organizations admin keeps
    every public class, form and helper import while its organization-scope resolution helpers move
    into a private sibling, keeping the admin module under the 800-line file cap.
  - **Hosted E2E runs in the one shared verification workflow.** The E2E jobs run in
    `.github/workflows/verify.yml` for branch, pull-request and tag verification, and
    `make check-project-contract-vintage` bases its default range on the last release tag instead
    of the previous commit.
- v0.89.0 — released 2026-11-01 — [Development Maintenance](docs/releases/release-v0.89.0.md). Begins the post-v0.88 maintenance line with source-derived validation expectations.
  - **One module convention.** Every first-party module follows the numbered rules in
    `docs/technical/module_conventions.md` — `QUICKSCALE_<MODULE>_<NAME>` settings, one
    `quickscale_<module>` identity stem, snake_case routes, one file layout and README outline —
    and a registered gate (`make check-module-conventions`) enforces them.
  - **Manifest-owned configuration.** Each module's `module.yml` declares its options, defaults,
    checks, throttle scopes, CI placeholders and operations text; retired setting names and
    conflicting settings fail startup.
  - **Shared runtime contracts.** DRF composition, module URL wiring, the React shell seam,
    throttling, pagination, session `401`s and API errors ship from `quickscale_core.runtime`, and
    every module API answers one JSON error shape.
  - **Server-rendered pages share the theme.** Auth, billing, blog, listings and CRM pages use the
    React theme's design tokens and page shell; generated projects own their `frontend/design/`
    layer.
  - **Billing works against real Stripe.** Webhooks, checkout, delayed payments and reconciliation
    work against Stripe API version `2026-06-24.dahlia`; billing owns the organization's Stripe
    customer and its JSON API moves under its module mount.
  - **Billing webhooks apply provider order.** Subscription and invoice webhooks read the current
    subscription from Stripe under the organization's provider mutex before applying its status,
    and the subscription Checkout metadata key fits Stripe's 40-character limit.
  - **Billing Checkout and gates are idempotent and tenant-correct.** A repeated purchase request
    returns the organization's still-payable Checkout URL instead of opening a second session;
    `require_org_feature` answers `401`/`402` in the shared error shape with the
    `feature_not_available` code; and billing's tenant admins filter by organization.
  - **Safe organization purge and account removal.** Purge refuses while live Stripe state exists
    and follows the installed tenant-model graph; account removal disables and anonymizes instead
    of deleting, through app-declared handlers.
  - **Project-owned tenant models.** Models inheriting `TenantModel` join tenant classification
    and FORCE RLS refresh; tenant-to-tenant references are storage-enforced.
  - **Tenancy checks wait for migrations.** The `quickscale_orgs.W004` FORCE-RLS and `W007`
    tenant-reference checks skip a model whose table or app migrations are not applied yet, so a
    fresh `migrate` or `quickscale up` reports no warning for tables its own migrations create.
  - **CLI help shows the whole command tree.** `quickscale --help` prints every command,
    subcommand, option, and argument with examples; `quickscale manage --help` lists the project's
    Django commands by app, and `quickscale logs` names the services its compose file declares.
  - **A module can be switched off** without uninstalling it, and destructive module commands
    accept `--dry-run`.
  - **Generated-project contract adoption is recorded.** Contract changes carry a step id and
    `quickscale apply --confirm-contract-adoption` records adoption; module updates regenerate the
    managed wiring and keep each applied migration's content identity.
  - **Module-owned generated-project blocks.** The generated admin templates, Makefile, CI
    workflow and Compose file name no module: admin shortcuts render from a module-owned template
    through the generic `quickscale_admin` tag, Make/CI/Compose contributions render from each
    manifest's `project_blocks` into marker-paired managed regions that `apply` and `update`
    refresh, and the notifications adapter writes `ANYMAIL`; the module-convention gates fail a
    core template that names a module's branch or setting.
  - **The contract gate watches runtime behavior and module-managed outputs.** A change to a public
    `quickscale_core.runtime` module requires a declared adoption step, and every file under
    `<package>/quickscale_managed/` is hash-tracked, so a local edit appears as managed-file drift
    in `quickscale status`.
  - **Module resource contracts are generated.** The managed
    `frontend/src/quickscaleSeam.hooks.ts` carries each shipped module's declared API resource
    subpaths, parameterized path builders, and payload types, and the theme's module pages import
    them instead of restating a path or response shape.
  - **Railway deploys preserve live configuration** and reuse a pre-linked directory; the settings
    module comes from project state.
  - **Disaster recovery streams large objects** and restores check migration content instead of
    version labels; backup and restore inherit the database's TLS posture.
  - **Backups use the privileged database role.** `quickscale_backups_create` and restore connect
    with `QUICKSCALE_BACKUP_DATABASE_URL` (falling back to `DATABASE_URL`) for the `pg_dump` and
    `pg_restore` child process, so FORCE-RLS tenant tables dump and restore instead of failing under
    the restricted runtime role.
  - **Backup manifests are versioned.** Each backup records a manifest version and the migration
    content identity of installed modules and project-owned apps; restore refuses an unknown
    version or a changed migration file, and backup files are created owner-only with
    collision-resistant names.
  - **Backups capture media and serialize restores.** Each backup stores its media set with
    per-file checksums and media sync restores that captured set; a restore holds an advisory
    lock, and a version 1 backup restores only the database and says so.
  - **Module contracts share one home.** Every module option default lives only in its
    `module.yml`, every accepted option reaches a live consumer, source messages carry no release
    stamps, and each README's Extending section answers the five standard ownership and upgrade
    questions; storage's inert `private_media_enabled` switch is refused by name and billing's
    configured currency gates Checkout.
  - **Supply chain pinned and scanned.** Publishing actions are pinned, the generated container and
    the published core wheel are checked, and security suppressions expire on review horizons.
  - **Quality gate uses fixed thresholds.** `make quality` fails at CC ≥ 21, files ≥ 800 lines,
    20-line duplication or 100%-confidence dead code, with no baseline.
  - **Website migration is single-mode (fresh-first)** and classifies every donor file before
    mutation, carrying project-owned apps, migrations and frontend dependencies.
  - **The `teams` placeholder is removed.**
  - **Generated projects test their own suite.** `pytest` collects only `tests/`, and
    `make test-backend`, the generated CI test and migration steps, and the README's direct
    commands set the test-only `QUICKSCALE_ALLOW_BYPASSRLS=1` allowance a project with orgs needs.
  - **Website migration onto an existing baseline.** `make website-migrate-iterate BASELINE=1` migrates
    the donor into an existing `quickscale plan` + `apply` recipient in place, keeping its `.git`,
    and blocks when the recipient's slug, package, theme, or resolved modules differ from the donor's.
    The verification stack purges a stale `node_modules` directory non-interactively and runs
    pytest with the generated `make test-backend` RLS allowance.
  - **Website migration is the upgrade path's name.** The maintainer tool ships as
    `quickscale_devtools.website_migration` with `make website-migrate-fresh`,
    `make website-migrate-iterate` and `make check-website-migration-smoke`; the two-stage
    upgrade path, its boundary rule and revocation triggers are recorded in
    `docs/technical/migration_upgrade_path.md`.
  - **Generated projects ship a working browser smoke test.** `frontend/e2e/home.spec.ts` asserts
    the current dashboard heading, and `playwright.config.ts` targets the Django-served origin
    because the React starter validates the runtime seam that Vite alone does not inject.
  - **The regenerated project matches its live reference.** `bap-web-new` matches
    buenosairesproperties.com on `/`, `/about`, and `/contact` at desktop and mobile viewports,
    including service-form states, computed styles, and internal links.
  - **A fresh generated stack installs from its committed artifacts.** The Docker build resolves
    `quickscale-core` from the project's `.quickscale/wheels/` wheel and each module from
    `modules/`; a fresh database migrates under the privileged connection and seeds under the
    restricted runtime role.
  - **The cutover project keeps its admin screens.** `bap-web-new` registers its custom auth user
    with Django's `UserAdmin`, keeps the forms admin's columns, filters, and status actions, and
    leaves the `published_at` rename plus the orgs and notifications admins in place as intended.
  - **The cutover carries the old form submissions.** `bap-web-new`'s `import_form_submissions`
    command recreates each matched submission and field value in the form's organization with its
    timestamp, status, spam flag, IP, and user agent. It reports unmatched forms, fields, and
    old-only columns, and a rerun or `--dry-run` writes nothing twice.
  - **A stale module seal fails the release check.** The publish workflow runs the seal-freshness
    check automatically before publication, and `make release-gate` names any module whose
    `X.Y.Z` split tag no longer matches its current split; `make publish-module-status` reports
    the same **sealed but stale** state with the Phase 5 reseal path.
  - **The release and security gates are wired.** `make check` and the publish workflow run the
    security negative-probe controls, generated-workflow actionlint, migration-hash currency, and
    tree-and-history secret scanning; a newly registered gate cannot silently miss either context.
  - **Secret scanning covers history.** Gitleaks scans every commit reachable from `HEAD` as well as
    the working tree, and each surviving finding needs a fingerprint-scoped, expiring entry with an
    owner, rationale, and decision reference.
  - **Quiet checks are not weaker.** `make check QUIET=1` and `make test-cov QUIET=1` capture output
    but run the same coverage commands and thresholds as their non-quiet forms.
  - **Rule 17 covers computed dispatch.** A destructive operation selected through
    `ADAPTER_FUNCTIONS[operation]` or `ADAPTER_FUNCTIONS.get(name)` requires `--dry-run`, and the
    backups pin and DR bridge commands report the intended call without writing.
  - **Local module edits block an update.** `quickscale update` compares each embedded module with
    the split commit recorded in `.quickscale/state.yml`, stops with the changed paths before
    pulling, and lets `--allow-local-changes` override; `quickscale status` reports the same drift,
    and an existing `quickscale-core` wheel path is left unchanged.
  - **Dependency refresh.** Generated projects raise the Pillow floor to 13, install DRF 3.18.3
    and virtualenv 21.14.13 or newer, and pin Node 24.22.1, Python 3.14.9, and PostgreSQL 18.6;
    the React starter lockfile moves to DOMPurify 3.4.17 and Vitest 4.1.12.
  - **System-org public forms stay reachable for signed-in staff.** Public form schema and submit
    requests always resolve the System org regardless of the session's active org, and the forms
    submission admin exposes an organization column and filter so operators can select System.
  - **Generated CI starts on GitHub.** The generated `ci.yml` no longer gates its `frontend-lint`
    job with a `hashFiles` expression GitHub rejects at job scope, so the workflow starts and the
    frontend lint, type-check, and coverage steps run.
  - **Production npm audits are clean.** The React starter declares `tailwindcss-animate` as a
    build-only dependency, so production installs and audits no longer carry Tailwind's build
    toolchain.
  - **Dependency audit exceptions expire.** The technical audit records each accepted dev-only
    advisory with its exact package path, evidence, toolchain risk, owner, and review date, and a
    finding without a matching exception blocks release.
  - **The cutover project's local gates pass.** `bap-web`'s backend and frontend suites meet
    their coverage gates, its ruff, ESLint, and type-check steps pass, and its frontend route
    tests follow the property portal instead of the retired starter UI.
  - **Website migration declares its supported sources.** `make check-website-migration-smoke` migrates
    a project generated by the running release and by each of the two preceding minor releases,
    and every emitted `MIGRATION_PROMPT.md` names its format version from the versioned template
    in the repository.
  - **Generated release defaults are safe.** The README presents Docker Compose as local
    development, its examples parse and edit the generated `.env` instead of overwriting it,
    `.dockerignore` excludes local backups, the Redis cache declares and requires its client,
    and a partial PyPI publish resumes.
  - **Module dependency floors clear the advisory range.** Every first-party module requires
    Django `>=6.0.8`, `sqlparse >=0.6.0` and, where it uses DRF, `djangorestframework >=3.18.2`;
    analytics, backups, notifications and storage also declare `certifi >=2026.10.19` and
    `urllib3 >=2.8.0`. Generated projects pin the same Django floor.
  - **Apply state has one owner and destructive CLI paths are contained.** The recovery ledger
    records only the resume pointer and progress, while `quickscale apply` writes modules,
    managed-file hashes, and adopted contract steps to `.quickscale/state.yml`; `quickscale remove`
    rejects traversal names, `apply --force` stages and swaps a non-empty target, and
    `--existing-recipient` refuses uncommitted tracked files.
  - **Module updates verify the sealed release.** `quickscale update` resolves each module's
    `splits/<module>-module/<version>` tag before pulling, refuses a split branch whose tip no
    longer carries the seal's tree, and refreshes `poetry.lock` once for the whole updated set;
    `make check-module-seals` also fails when a published split branch moved away from its seal.
  - **Generated tenant isolation runs under the restricted role.** A project with `orgs` gets a
    `tenant-isolation` CI lane that creates a `NOSUPERUSER/NOBYPASSRLS` test role, runs a
    two-organization isolation template, and pins the same GitHub Action releases as the generated
    workflow; production settings refuse the `QUICKSCALE_ALLOW_BYPASSRLS` serving escape hatch.
  - **Module updates are one journaled transaction.** `quickscale update` records the module set and
    its verified targets in `.quickscale/update-journal.yml` before the first pull, writes
    `.quickscale/state.yml` once for the set, and commits the set once; the next run resumes an
    interrupted set without re-pulling an already merged target.
  - **Backups restore safely and keep a recovery point.** A PostgreSQL restore runs in one
    transaction, re-records the restored backup's artifact and snapshot rows, and fails visibly when
    it cannot; pruning always keeps the newest complete snapshot and newest live artifact, and the create lock stays
    held for the whole backup.
  - **Tenant boundaries tighten.** A deal owner must belong to the request organization, an
    organization ADMIN cannot change or remove an OWNER, cloud uploads never overwrite an existing
    object key, and a JSON `null` in an optional public form field is stored empty.
  - **Billing credits are tenant-safe and idempotent.** `credit_user` and `debit_user` enter the
    organization's tenant scope themselves, a debit accepts a `reference` that returns its original
    transaction on retry, failed invoices apply only to subscription invoices that name a
    subscription, and a zero-credit plan activates without a ledger write.
  - **Organization lifecycle boundaries hold.** A bulk delete that would leave an organization's
    members without an owner rolls back, the admin can delete an organization with a sole owner,
    the `new` slug is reserved for the create page, and a failed invitation email keeps the
    invitation and reports its delivery status instead of returning a 500.
  - **Email changes go through django-allauth.** The profile edit page no longer writes the account
    email; the profile page links to django-allauth's address management, so a changed address is
    verified there and the old address stops resetting the password.
  - **Account-deletion logs carry no identity.** Failure, compensation, and retained-organization
    skip records name the account and organization by primary key, never by name, username, or
    address.
  - **Generated deployments run migrations before the new version starts.** `railway.json` runs
    `./predeploy.sh` as the pre-deploy command, `/ready/` gates the deployment on a reached
    database with no pending migrations, and production serving refuses container-local media
    unless `QUICKSCALE_ALLOW_LOCAL_MEDIA=1` marks a development or test deployment.
  - **Module boundaries tighten.** Oversized images are refused from their header before decoding,
    option-backed form choices must match the declared options, CSV export streams in bounded chunks,
    retention clears submissions stored without an IP, and sibling webhook events serialize so the
    message status stays current.
  - **Tenant writes take an explicit organization.** Listings' publish service requires the
    organization as a keyword-only argument and refuses to fall back to the System organization;
    billing and forms public pages declare the no-DB public-read shape; CRM drops its unreachable
    NULL-organization constraints and branches.
- v0.88.0 — released 2026-09-15 — [Request Identity and Manifest-Driven Modules](docs/releases/release-v0.88.0.md). Consolidates canonical request identity and CSRF transport in generated projects, manifest-owned Django app declarations with relocated module adapters, idempotent metadata-derived FORCE RLS enrollment, inode-bound backup locking, one authoritative CI PostgreSQL provisioning contract, and three-state module presence in `quickscale status`. Raises the Python floor to 3.14 for the repository and generated projects.
  - **One canonical request identity.** Generated projects resolve the client identity once behind validated proxy configuration; DRF throttling, the custom blog limiter, form persistence, and CSRF all read that seam instead of deriving it independently.
  - **`ClientIdentityMiddleware` in generated projects.** A first-position middleware aligns ordinary DRF request identity with the canonical resolver, so a short forwarded chain cannot be trusted by one consumer and rejected by another. Proxy configuration is validated before mutation and the production proxy count is derived rather than guessed.
  - **Modules declare their Django wiring in their manifest.** App declarations moved into `module.yml` behind a dedicated gate, adapters live inside their own module packages, and the imperative wiring they replaced is deleted.
  - **Embedded module manifests must match the running core exactly.** A version mismatch is a hard, named error instead of a downstream failure; modules stay versioned in lockstep with the release.
  - **Idempotent, metadata-derived RLS enrollment.** Applying FORCE RLS twice is safe, table names come from each model's own metadata, and the operator-read/tenant-write policy split is preserved; a live-PostgreSQL regression applies the forward template twice.
  - **Backup and recovery locking is correct under contention.** The advisory lock is inode-bound with atomic stale reclamation and acquisition-bound release identity.
  - **One authoritative CI database environment.** PostgreSQL provisioning is a single contract with five profiles consumed by every station, replacing four divergent hand-rolled variants.
  - **Three-state module presence in `quickscale status`.** A module reports as present, absent, or placeholder rather than collapsing into a true/false guess.
  - **Frontend CSRF transport hardened.** Token handling in the React starter handles malformed and duplicate cookies, matching Django's last-value precedence.
  - **Commit-testimony gate.** Any non-merge commit touching a workflow, the gate registry, or a provisioning station must carry a `vNN` roadmap reference, bare (`v88`) or dotted (`v0.88.0`); a ticket id or changelog entry does not satisfy it. A `commit-msg` hook rejects it while rewording is still free, and CI re-checks the range.
  - **Security and interpreter gates.** A consolidated security static-analysis gate with recorded, expiring suppressions, plus a guard that keeps repository tooling on the project interpreter.
  - **Local CI stage selection and failure replay.** `ONLY=`/`FROM=`/`SKIP_INSTALL=` run part of the pipeline and replay just what failed; partial runs announce themselves and never count as a full pass.
  - **Installed-wheel proof.** A source-free, all-module `plan → apply → up` lifecycle runs from an external working directory against current artifacts.
  - **E2E lifecycle.** Content-addressed backend image identity with measured cold-versus-warm reuse, run-scoped resource labels, retention-aware teardown, and exact-label cleanup that leaves no stray containers, volumes, or networks.
  - **Quality and gate hygiene.** A merge-base monotonicity gate for the quality baseline, parallelised gate suites, and a closed-universe check that makes an unregistered CI job a red build.
  - **Python floor raised to 3.14** (`>=3.14,<3.15`) for the repository and generated projects. Django stays at `>=6.0.7,<6.1.0`, PostgreSQL at 18. Pre-1.0 upgrades remain a clean break: regenerate and apply against a fresh database.
  - **Bulk split-ref embedding.** `quickscale apply --split-refs-from-branches` embeds every selected module from its own `splits/<module>-module` branch, replacing one repeated `--split-ref` argument per module.
  - **Release closeout lanes.** An unscoped `make ci-e2e` runs the dedicated BYPASSRLS lane exactly once; `make release-gate` then runs the migration-topology guard, generated-project migration proof, integration, typecheck, E2E, and quality lanes, stopping at the first failure.
  - **Publish status offers the expected SHA.** `make publish-module-status` observes each remote split branch and prints a ready-to-paste publish command carrying that 40-hex SHA for every outdated module with an existing observed tip.
  - **One-command split publish.** `make publish-modules` publishes every outdated module serially, each against its own freshly observed remote SHA, from the tree the release gate checked; the disabled bare-`--force` batch stays disabled.
  - **Railway deploy provisions the runtime database role.** `quickscale deploy railway` sets `RUNTIME_DB_ROLE`, `RUNTIME_DB_PASSWORD`, and a reference-variable `RUNTIME_DATABASE_URL`; the generated `start.sh` creates the restricted `NOSUPERUSER/NOBYPASSRLS` role before migrating. Re-deploys reuse the password, and a hand-set `RUNTIME_DATABASE_URL` is left alone.
  - **`quickscale manage` keeps the runtime role.** Only `migrate`, `createcachetable`, and `migrate_billing_to_orgs` switch to the superuser connection, so `quickscale manage createsuperuser` no longer trips the RLS boot guard.
  - **Deployment fixes.** The generated Dockerfile creates the `django` user's home directory, silencing gunicorn's control-socket permission error, and `quickscale deploy railway` lists services non-interactively instead of hanging on Railway CLI's link prompt.
  - Release-tier validation is owed on the bumped bytes: the `0.88.0` tag, GitHub release, and PyPI distributions do not exist yet, the split branches are not republished, and the twelve `0.88.0` split tags are not sealed.

- v0.87.0 — released 2026-08-20 — [Hardening Release](docs/releases/release-v0.87.0.md). Consolidates a large hardening pass across tenant isolation, module configuration, the generator, split publication and lockstep, and disaster recovery.
  - **Tenant isolation unified.** Every tenant-scoped model inherits one shared isolation base instead of hand-copied boilerplate; a project-wide check requires each model to be explicitly tenant-scoped or excluded and is wired into generated projects' own CI.
  - **Fail-closed database access.** The app refuses to boot under a database role that bypasses row-level security (`BYPASSRLS` or `SUPERUSER`) unless explicitly overridden; production requires a restricted tenant-safe role, with the elevated role reserved for migrations.
  - **Database-level parent/child isolation.** Parent/child records (e.g. a CRM contact and its notes) are kept in the same organization via `NOT DEFERRABLE` composite foreign-key constraints, replacing the fragile trigger-based check; a conformance gate verifies every composite FK.
  - **Fixed a row-level-security bug affecting pooled database connections**, and removed redundant per-statement tenant-context setup within a transaction.
  - **Public `org_scope` API.** Internal org-context primitives are retired in favor of one public `org_scope()` seam used everywhere, with a canonical `PublicSystemOrgReadMixin` for anonymous public reads and a lint gate enforcing the boundary.
  - **Operator tooling.** Admins can "view as" a specific organization from the admin panel (visible banner, one-click exit); a single audited `operator_access()` path gates cross-tenant reads and sensitive maintenance commands, logging who ran what and why.
  - **`TenantModelAdmin` base.** An orgs-owned admin base resolves the active org and scopes every admin view through `org_scope()`, fail-closed; every module admin is ported onto it, removing hand-copied scoping and inline formsets.
  - **Fail-hard configuration sweep.** Missing or invalid module settings (page sizes, rate limits, feature flags, provider/enabled flags, proxy config, storage backend, orgs mode) now raise at boot or apply time instead of silently defaulting or coercing; validators are wired into the apply path and the dead coercions they masked are removed.
  - **`QUICKSCALE_MODE` fails hard at boot** instead of defaulting to `solo`, and legacy `quickscale.yml` keys are rejected with a named-replacement error instead of being silently translated.
  - **Public-content sanitization.** Markdown-rendered links on public blog/listing pages are run through an allowlist URI-scheme sanitizer (blocking `javascript:` and obfuscated schemes per the WHATWG URL spec); the analytics template-tag payload is escaped before `mark_safe`; and orgs debug-view `next` redirects are validated same-host/scheme.
  - **Non-string public form submissions** return validation errors instead of 500ing.
  - **Client-IP and cache infrastructure.** Generated projects gain a canonical `get_client_ip()` helper with trusted-proxy config (matching DRF's proxy-count semantics) and a shared `CACHES` backend (Redis when available, else `DatabaseCache` with a deploy-script `createcachetable` step); forms/blog throttles and IP logging point at the shared seam.
  - **Cross-org account-deletion safety.** User FKs on org content are `SET_NULL`/`PROTECT` (never `CASCADE`) so deleting a user no longer destroys content across organizations, enforced by a conformance gate.
  - **Last-owner invariant.** One canonical last-owner deletion-blocking check (with `select_for_update` concurrency protection and a `pre_delete` cascade backstop) replaces three divergent copies and is enforced at the account-deletion boundary.
  - **Secrets kept out of logs and argv.** The deploy script prints per-variable set/`MISSING` status instead of raw values; Railway/DR adapter secrets are piped via stdin instead of command-line arguments, with a hard-stop rather than an insecure fallback.
  - **Billing ownership and integrity.** Subscriptions are authoritatively owned by the organization; a partial unique constraint enforces credit-ledger idempotency at the database level; account-deletion cleanup distinguishes a benign "nothing to cancel" from an anomalous subscription missing its Stripe id; and billing's state-changing endpoints move onto the DRF baseline (automatic CSRF) with a decisions-doc rule naming the two sanctioned JSON-API bases.
  - **Backups and disaster recovery.** Admin backup create/prune/restore run off the synchronous request path via background subprocess with atomic claiming; the uploaded-restore copy is crash-safe; stranded `STATUS_RESTORING` artifacts are detected and recoverable; DR media-backend resolution fails hard on real misconfiguration instead of silently falling back to local storage; and a `csrf_exempt` CI gate requires every callsite to pair with verification.
  - **Core/module boundary.** A single `quickscale_core.runtime` facade is the only public core import surface (import-linter enforced); a Django-free persistence protocol lets backups/DR inject model access; managed adapters register explicitly instead of at import time; and a bidirectional import ban keeps core from importing modules.
  - **Resilient project generation.** `apply` checkpoints progress after each step and resumes on failure; destructive or remote actions require explicit confirmation; `apply --force` stages to a backup directory with full rollback; module `pyproject` splices route through a validated TOML writer; and generator internals are split into smaller focused modules.
  - **Declarative module configuration.** The `module.yml` derivation loader is proven by round-trip tests, listings is fully migrated off imperative wiring, and a guardrail blocks any module from reintroducing it; a manifest-sync gate fails on drift between each module's `module.yml` and its core snapshot.
  - **Contract-version tracking.** Generated projects record the contract version they were built against, a compatibility gate probes each module against its claimed minimum core version, and `quickscale status` flags modules ahead of the project's contract.
  - **Retired the `showcase_html` generator theme** in favor of React-only output; existing generated projects keep their user-owned files.
  - **Generator emission mapping** is exported as a single authoritative function shared by production and its beta-migration conformance gate.
  - **Frontend de-specialization.** Generator-owned frontend files — including the theme root — are byte-static verbatim copies (`.j2`/`{% raw %}` removed), and project identity is injected at runtime via `window.__QUICKSCALE__.projectName`; generated projects differ only in data, never in source.
  - **Fail-hard runtime seams.** Every load-bearing `window.__QUICKSCALE__` read is validated at boot (seam, non-empty project name, strict booleans); silent fallbacks and the default config are gone.
  - **Blocking frontend proof.** `lint-frontend` is a blocking job in CI and local `make ci` — with an absent-Node guard that never masks real failures — and `frontend-proof` runs before build/publish.
  - **Frontend install resilience.** Generated installs mirror the pip house pattern: bounded retries and raised pnpm fetch timeouts.
  - **Cross-module signal decoupling.** Orgs no longer reverse-imports CRM/auth: a `organization_created` signal drives CRM's default-stage seeding (self-sufficient under restricted roles), the auth adapter fails hard when the module is absent, and version-floor constraints on `required_modules` are enforced at apply time.
  - **PostgreSQL-only test infrastructure.** All modules test exclusively against PostgreSQL (SQLite removed everywhere) under a shared pre-provisioned restricted (`NOBYPASSRLS`) role; a dedicated integration gate proves tenant isolation under that role and is structured so it cannot pass by silently skipping.
  - **Parallel integration execution.** The per-module integration loop runs as a configurable parallel worker pool with isolated coverage/log state, joined failure propagation, deterministic replay, and signal-safe cleanup, matching sequential verdicts and coverage.
  - **Build/test artifacts are no longer accreted** (coverage/log files, blog test-upload media) and test `MEDIA_ROOT` points at a temp directory.
  - **Migration squash.** All nine modules now start from final-schema `0001_initial` migrations with required organization ownership and catalog/data parity against the previous schema.
  - **DR persistence port.** Backup persistence runs behind a fail-hard provider registry and a Django-free protocol that preserves the bidirectional core/module import boundary.
  - **Idempotent split publication.** Mutable split branches can be safely republished, immutable split tags form a separate sealing boundary, and the core-tag push remains the distinct PyPI trigger.
  - **Identity-derived split versions.** Module source resolves from immutable `splits/<module>-module/<version>` tags derived from the core version, failing hard when absent while retaining a maintainer-only `--split-ref` override.
  - **Split push workflow retired.** Publication no longer force-pushes split branches through GitHub Actions, and publish triggers now follow the split-tag namespace.
  - **Authoritative module inventory.** Release and embed paths reject modules outside the canonical inventory before mutation, including unlisted directories that previously qualified as split sources.
  - **Fail-closed split-tag sealing.** Sealing samples and rereads the branch tip, rejects conflicting tags, pushes one explicit refspec, and verifies the tag and branch afterward while documenting the unavoidable client-side race window.
  - **Seal tooling hardened.** Tag creation, peeling, equal-tree reuse, cleanup precedence, repository-version binding, and lightweight-tag idempotence are covered by fail-hard integrity checks.
  - **Publication sequence ratified.** The required order is version bump and commit, local core tag, idempotent split publication and testing, immutable split-tag sealing, clean all-module verification, then the human-gated core-tag push.
  - **All twelve split modules sealed.** Every module has an immutable `0.87.0` split tag matching its source and branch, and the core tag is published.
  - **Release rollback refs retained.** Local backup refs preserve the prior core tag and removed stale teams branch for the release rollback window.
  - **Installed apply ordering repaired.** `quickscale_core.runtime` loads its Django-dependent DR surface lazily so managed adapters can load before generated-project dependencies are installed.
  - **Managed adapter discovery repaired.** Embedded module adapters can be retried from their active `src` trees without leaking temporary `sys.path` changes or weakening fail-hard imports.
  - **Publication preflight.** Mutating publication commands require nonblank repo-local Git credentials and identity while keeping global configuration disabled, secrets out of URLs and argv, and selected tag or override details visible in embed output.
  - **Exact publication leases.** Split-branch updates require explicit ref-qualified expected SHAs and reject the unsafe unqualified absent-branch lease path.
  - **Publication safety.** Blank origins fail closed, PostgreSQL verification owns signal-safe lifecycle cleanup, and staged-index checks safely handle arbitrary filenames.
  - **Publication authorization binds and consumes.** Mutable branch publication carries per-branch remote expectations, sealing derives and verifies its own remote state, and the later core-tag push remains human-gated.
  - **Lockstep enforced.** The manifest lockstep checker rejects any Python binding that could rebind `__version__` and requires exact canonical three-component versions across manifests.
  - **Installed-context resolution.** Module discovery resolves source, then bundled snapshot, then fails hard so installed `plan` and `apply` work outside the monorepo, including zero-module projects.
  - **Installed-artifact smoke gate.** Wheels are built from isolated staged copies, installed into a throwaway external virtualenv, and probed with a sanitized environment.
  - **Installed-wheel lifecycle proof.** External-working-directory E2E covers `plan → apply → up`, all twelve modules, live HTTP, migrations, bounded subprocesses, exact service scoping, and fail-loud cleanup.
  - **Tracebacks survive installed `apply`.** `QUICKSCALE_DEBUG=1` prints the full wiring traceback while preserving the standard failure banner.
  - **Generated-project Poetry isolation.** Project lock, install, and run subprocesses scrub the ambient worktree virtualenv and use project-specific environments across apply, module installation, Railway checks, migration, and E2E paths.
  - **Generated-project Poetry installs serialized.** Isolated environments force `POETRY_INSTALLER_PARALLEL=false` to prevent high-concurrency installer hangs while preserving per-worker cache overrides.
  - **E2E lane parallelism.** Core and CLI lanes support isolated xdist workers with deterministic cleanup, a configurable worker count, and a memory guard that can force serial execution.
  - **Authoritative gate topology.** Local, hosted, publish, and E2E gate membership derives from `scripts/gate_registry.json`, with blocking parity and generation checks preventing drift.
  - **Installed-wheel E2E triggers registered.** The generated hosted workflow includes the complete installed-wheel lifecycle trigger set exactly once and in order.
  - **Quality-baseline monotonicity gate.** Positive ceiling deltas and new exemptions require a structured waiver, separating measurement from permission.
  - **File line-ceiling gate retired.** Line-count ceilings were removed because they could not distinguish required growth from decay, while complexity ceilings remain enforced.
  - **Green release gates.** `make check`, `make quality`, `make ci`, and `make ci-e2e` pass at one baseline, with publication retaining full gate coverage.
  - **Hosted E2E prompt parity.** Hosted apply now supplies both required confirmations so generated-project builds and full E2E can complete.
  - **E2E memory guard.** Low-memory conditions override explicit xdist counts and force serial execution unless `QS_E2E_NO_MEMORY_GUARD=1` is set.
  - **E2E harness.** Concurrent Core and CLI lanes use isolated ports and scopes, signal-safe cleanup, stuck-lane heartbeats, and provenance banners explaining serial execution.
  - **Parallel unit and static gates.** Unit tests use xdist with isolated coverage and a serial override, while local-CI static gates run concurrently and replay output in declaration order.
  - **Installed-wheel lifecycle acceptance.** The ordered serial-then-concurrent E2E acceptance campaign passed at one merged tip (serial 31m42s, concurrent 21m46s, 1.46x at three xdist workers per lane, no memory-guard bypass), with every Docker scope verified empty and the all-module installed-wheel lifecycle green in both runs.
  - **Apply-path complexity repair.** The late destructive/remote confirmation block is extracted from `_execute_apply_steps_locked` into a dedicated helper with byte-identical prompts, banners, defaults, and cancellation behavior, returning the function under its fixed ceiling without touching step order or recovery.
  - **Dependency-sync complexity repair.** `module_dependency_sync` path-dependency patching and project sync are decomposed into nine small helpers with no behavior change, restoring both functions below their baseline tuples; `make quality` reports `total_regressions: 0` and the repository holds no accepted quality exception.
  - **Quality baseline cleared.** Complexity-preserving extractions brought all measured functions within their fixed ceilings without rebaselining or adding waivers.
  - **Dependency upgrade.** Python floor 3.13 → 3.14; Django ≥6.0.7 with every module pin locked in lockstep — intentional drift retired.

- v0.86.0 — Organizations Module (multi-tenancy with Solo/SaaS runtime modes, org-scoped RBAC and invitation flow, billing bridge with authoritative org ownership fields and `Plan.features` feature gates, `migrate_billing_to_orgs` and `promote_to_saas` management commands, React org management pages and org switcher, and billing wiring regression fix with planner/apply guard test)
- v0.85.0 — Billing Module (Stripe-backed one-time credit purchases and recurring subscriptions, credits-first Django-owned ledger, planner/apply readiness with auth-module dependency enforcement, module-owned `/billing/pricing/` and `/billing/dashboard/` pages, and starter-theme billing links)
- v0.84.0 — Backups Hardening Release (admin backup artifact download/create/integrity actions, upload-driven restore safety and compatibility checks, full-snapshot backup-contract hardening, and repo-owned runtime/tooling support alignment for the refreshed Python/frontend baseline)
- v0.83.0 — Hardening Release (repo-wide hardening across strict desired-config validation, notifications live-config placeholder rejection, generated production `SECRET_KEY` fail-hard behavior, CRM staff-only parity, forms CSV and backup artifact safety, blog upload/thumbnail/rate-limit hardening)
- v0.82.0 — Disaster Recovery & Environment Promotion Workflows (public `quickscale dr capture/plan/execute/report` workflows for local and Railway routes with `snapshot_id`-based stored snapshots, resumable capture and execute, rollback pins for production routes, conservative env-var sync, and source-side media sync)
- v0.81.0 — Beta-Site Migration Maintainer Tooling (maintainer-only Make/Python workflows for beta-site catch-up: fresh-first and in-place paths with checkpoint-first semantics)
- v0.80.0 — Analytics Module (PostHog-only website analytics with flat `QUICKSCALE_ANALYTICS_*` settings, service-style capture helpers, apply-time env-example sync, guarded forms integration, QuickScale-owned social click tracking)
- v0.79.0 — Social & Link Tree Module (curated social links and embeds, backend-owned YouTube/TikTok preview metadata, managed `/_quickscale/social/` integration endpoints, Django-owned public React pages)
- v0.78.0 — Notifications Module (transactional email foundation, Anymail-backed Resend delivery, recipient-granular tracking, signed delivery webhooks)
- v0.77.0 — internal main-branch baseline — Backups Module (private database backups, optional private remote offload, guarded CLI restore, scheduler-ready command hooks)
- v0.76.0 — Storage Module (cloud file hosting, media storage adapters, CDN-ready media infrastructure)
- v0.75.0 — Forms Module (generic customizable form builder with admin, DRF API, spam protection, GDPR anonymization, and React mount point)
- v0.74.0 — React Default Theme (showcase_react theme with Vite, TypeScript, TanStack Query, and Zustand)
- v0.73.0 — CRM Module (API-first Django CRM with 7 core models and CLI integration)
- v0.72.0 — Plan/Apply Cleanup (removed legacy init/embed commands, full transition to plan/apply)
- v0.71.0 — Module manifests & config mutability (Plan/Apply system complete)
- v0.70.0 — Existing project support (status, plan --add, plan --reconfigure)
- v0.69.0 — State management and incremental applies
- v0.68.0 — Plan/Apply System core commands (Terraform-style declarative workflow)
- v0.67.0 — Listings module with AbstractListing base model for verticals
- v0.66.0 — Blog module with Markdown, featured images, and RSS feeds
- v0.65.0 — Enhanced auth module and development tooling
- v0.64.0 — Theme rename to showcase_* (breaking change)
- v0.63.0 — Authentication Module with django-allauth and interactive embed
- v0.62.0 — Split Branch Infrastructure (module management CLI commands, GitHub Actions automation)
- v0.61.0 — Theme System Foundation (--theme CLI flag, theme abstraction layer, HTML theme)
- v0.60.0 — Railway Deployment Support (automated deployment via quickscale deploy railway)
- v0.59.0 — CLI Development Commands (Docker/Django operation wrappers)
- v0.58.0 — Comprehensive E2E testing infrastructure with Playwright and PostgreSQL
- v0.57.0 — Production-ready generator baseline
- v0.56.0 — Quality, Testing & CI/CD
- v0.55.0 — CLI implementation
- v0.54.0 — Project Generator
- v0.53.3 — Project Metadata & DevOps Templates
- v0.53.2 — Templates and Static Files
- v0.53.1 — Core Django Project Templates
- v0.52.0 — Project Foundation
- v0.51.0 — Documentation foundation
- v0.41.0 and earlier — legacy codebase (see Github repository for history)
