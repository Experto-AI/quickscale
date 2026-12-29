# Post-release update delivery on migrated vintages — evidence

> Related docs: [Roadmap](../technical/roadmap.md) (QST19 and QST71) |
> [Project migration procedure](../technical/project_migration_procedure.md) |
> [User manual update contract](../technical/user_manual.md)

## v0.91 candidate verification

Completed 2026-12-28 on disposable copies of both migrated sites against one
rehearsal candidate (the final source differs only as the equivalence note
below records; the operator accepted that substitution on 2026-12-28): source `v91` `f195d0165c8ff8704538afa73529456903fbb924`, merged into
`develop` as `45f5a9b420908d45efa707dbbda026f39ff4fb5c` (tree-equal to the
source tip). Hosted run [52374134942](https://github.com/Experto-AI/quickscale/actions/runs/52374134942)
concluded success (32 jobs, none skipped) and is the release-tier evidence for
that tree; the sections below record the superseded runs, the isolated DR,
fresh-wheel and simulated-promotion lanes, and both site rehearsals on the
same source. Ticket retirement, board sync and these evidence-only edits stay
on the planning branch. The per-delivery mapping below is the durable
handoff record; the release PR opened at publication links this record —
no PR exists yet and none is claimed here (operator decision recorded
2026-12-28 accepting this sequencing). Publication remains
operator-gated and no `0.91.0` seal tag exists yet.

| Site | Starting revision and pins | First update and seal evidence | Second update and residual diff | Rollback result | Manual edits and remaining actions |
|---|---|---|---|---|---|
| bap-web | `develop` `423b948827e2f86ee140127ce9f7d559f48be361`, `project_contract: 0.90.0`, local 0.90.0 wheel pins; live tree read-only (its uncommitted contact-form edit and untracked rules file excluded in the copy) | Pre-adoption committed in the copy (analytics shim and host, `.railway/railway.py`, canonical-origin lines). First update pulled the 7 sealed modules, repinned and refreshed the lock, then stopped at the lockstep proof (installed 0.90.0 vs locked 0.91.0); resume with `--acknowledge-contract-vintage` published the set with sealed steps outstanding | `poetry install`, then second update completed clean: contract `0.91.0`, 0 steps behind, 0 package-proof failures; 165 tracked paths changed from post-adoption copy commit `218a936fdff74d9245997f7b82459cf4ce116302` to the second-update commit `f776b41a8bc933a8ad03af0f05ad466ba307fcaa` (140 modified, 25 added: module trees, pins, lock, state, wheels, managed CSS and wiring), the second update alone changing only `.quickscale/state.yml`. Tenant isolation 6/6. Served `/ready/`, `/`, login, listings and sitemap 200; marker exactly once on `/` and login; `www` host 301 to `https://buenosairesproperties.com/`; listings canonical on the configured origin | Disposable copy and stack torn down; restore and rollback paths are covered by the isolated DR drills below | Island content check on `frontend/vite.config.ts`; project-code canonical and sitemap builders remain live-site actions; readiness negative tests and browser-replica console/dark-mode failures recorded below |
| experto-ai-web | `develop` `ceda5b340c5326839a521f4b70e647a4529aea0b` cloned in scratch (live checkout untouched on `v02` `078d59151e31a045cdaa34392da32ddab1fc221b`), `project_contract: 0.90.0`, local 0.90.0 pins | Pre-run copy commits (analytics host in `quickscale.yml`, reader shim and overrides, `.railway/railway.py`, canonical origin with `https://experto.ai` default and `SITE_BASE_URL` alias). First update pulled the 7 sealed modules, then stopped at the lockstep proof; `poetry install` plus resume published the set | Second update with `--confirm-contract-adoption` recorded the sealed steps: 189 tracked paths changed from pre-run copy commit `84950484ae76d8a42ea6cd09f57a897759253537` to the second-update commit `0cee98bc4324764cac897de5212076e8558a221b` (156 modified, 33 added), the second update alone changing only `.quickscale/state.yml`; tenant isolation 8/8. Served `/ready/`, `/`, login, blog and sitemap 200; marker exactly once; `www` 301 to `https://experto.ai/`; blog canonical on the configured origin. Six manual steps remain outstanding (below) | Disposable copies and stacks torn down; restore and rollback paths are covered by the isolated DR drills below | Six manual steps remain, each with its edit: `merged-ignore-and-redaction-resolution` (`.dockerignore` merged sections), `posthog-frontend-sdk-refresh-2026-12` (`posthog-js` `^1.458.9` plus lockfile), `posthog-csp-from-configured-host` (settings CSP composition from the configured host plus the `{% qs_public_config %}` shell line in `templates/base.html` beside the analytics script), `frontend-whole-output-region` (Dockerfile whole-output managed region with its conforming body), `dockerfile-frontend-install-region` and `compose-frontend-install-region` (marker pairs with conforming bodies). Separately, two `templates/base.html` content checks (`sa376b-kit-base-shell-form-renderer`, `sa392b-dark-mode-shell-v2`) need the site template adoption. Route `_site_url()` through `absolute_public_url` and verify configured and explicitly empty origins. Rename `SITE_BASE_URL` to `QS_SITE_BASE_URL` on the live service, confirm the Railway service name in `.railway/railway.py`, and apply the updated blog canonical pins below before any deploy |

Role, route and browser results per site are recorded in the site-rehearsal
subsection below. Prior results are retained with their source revisions when
the candidate changes.

### Hosted vintage verification (2026-12-26)

The candidate push merged `v91` into `develop` as
`193cd67f146bef8297efd06dcfed04d88673612d` (tree equal to the `v91` tip
`7e0d9cccfed37992e40a599bb1da61e55aa05097`) and pushed `develop` explicitly.
Hosted CI run [51967364460](https://github.com/Experto-AI/quickscale/actions/runs/51967364460):
started 2026-12-26T15:21:00Z, completed 15:41:30Z (20m30s), conclusion failure.
The `Project Contract Vintage Gate` job passed in 1m45s and Full E2E passed in
20m25s. The only failing job was Registered Script Gate Suites (4 tests),
failing identically on the 2026-12-25 run 51796726695 of the previous `develop`
merge: its smoke-interpreter provisioning finds no `packaging` distribution in
the hosted environment. That defect predates this candidate and is unchanged
by it.

Local filter on the candidate tree: `_QS_E2E_INTEGRATION_REF=v91 make
check-release` ran 80m with every lane green except coverage policy (the same
7 files below the per-file floor as on the integration baseline) and three
lane-local failures that pass on isolated rerun (the recovery-intent assertion
fixed in the candidate; Playwright harness timing and installed-wheel port
contention under parallel load). Generated parity on the candidate tree:
`sync_ci_gate_jobs.py --check`, `make check-gate-parity` and the roadmap
`check` / `sync --check` controls all exit 0.

That candidate is superseded: the combined verification refreshed both site
shapes on the later `develop` commit that includes the canonical site origin
work (roadmap D20). Its replacement runs are recorded next, with each
superseded run's cause.

Intervening candidate pushes between that run and the final candidate
(each a `develop` merge of the then-current `v91` tip, paired here from the
`develop` first-parent chain and each run's creation order; the run records
have since expired from the GitHub API, so failed steps below come from the
retained watch records and finer per-test causes are unavailable rather
than guessed): `51987007215` on `develop` `b01ca4d6710340d8063d996ebd186c6f85694255` (v91 `94abb30a1604d3f6ce7e13e4a4962ef91df77397`); `51998376987` on `develop` `f3e6bc14bb4b53b41ea6d6878ef56f2b48b52321` (v91 `0e18e5d22e5ef586b8e5ea312036783f6adf01d2`); `52268773000` on `develop` `a3e5774d45fb9a3fcdaa05557ddb40000a21778a` (v91 `cfdabc79eec80fff55a4337c2942df6d6b80bca3`); `52278801020` on `develop` `993434cf9babd073c8017208141118befe4fd4ff` (v91 `3541e5fff9bb3886638c9b9ace44d75cadbafa0c`). `51987007215` — Run Tests failed at the modules
integration step (the Registered Script Gate Suites passed, which was the
poetry-core fix's evidence); `51998376987` — Run Tests failed at the unit
step after the long wedge run, motivating the signal-timeout fix;
`52268773000` — Run Tests failed again at the unit step; `52278801020` —
Registered Script Gate Suites and Full E2E failed. Each fix landed on `v91`
before the next push.

### Hosted verification on the final candidate (2026-12-28)

The candidate push merged `v91` `f195d0165c8ff8704538afa73529456903fbb924` into
`develop` as `45f5a9b420908d45efa707dbbda026f39ff4fb5c` (tree-equal to the
`v91` tip) and pushed `develop` explicitly. Hosted CI run
[52374134942](https://github.com/Experto-AI/quickscale/actions/runs/52374134942):
started 2026-12-28T19:59:41Z, updated 2026-12-28T21:48:56Z, conclusion
success — 32 jobs succeeded, none failed or skipped. The Project Contract
Vintage Gate, Registered Script Gate Suites, Run Tests, Full E2E Tests and
Install Release Candidate jobs all succeeded.

Superseded run 52281948114 on `develop` `ed33f541a13703589f75613c86fc021c82e27638`
(tree of `v91` `eb66860b3f3b211de320c2d90eb90cc7f09bb11e`) concluded failure:
Run Tests had one failure,
`test_react_theme_routes_are_server_rendered`, whose exact import-string
assertion predates the canonical-origin import of `absolute_public_url`
alongside `build_seo` in generated views; the assertion was corrected in
`07a4f8cac` and merged as `04964822c`. Its Full E2E core lane passed 42 tests
and failed one browser navigation with `ERR_NETWORK_CHANGED` in
`test_production_shell_csrf_token_accepts_authenticated_org_mutation`; the
CLI E2E lane passed 62. The replacement run 52299744749 on `develop`
`e8e4dfbab1326349806ced1301c1166b7791fe65` (source
`04964822c971823a7876edcd34b412e7c822fbf4`) was green (32 jobs) but was
superseded before sign-off when review found the signal-timeout fix could
silently cancel the outer test timeout across `verification_deadline`;
the preservation fix landed as `f5c911017`, and run 52299744749's successor
52329817717 on `develop` `2fc11dc9ece8db72200359683d5c0ba752a8b444`
(source `1a705982f907b81e654a900b4e4cc0188a942965`) was also green before a second review round found an earlier
outer alarm could still be postponed until the scope exited; the enforcement
fix landed as `66467db28`, and run 52349033431 on `develop` `5e949b53f80797a01275734499fc7ac839e010af` (source `7ae411609e6aa889e9c8ea605e5c66fd7270c4c8`) was green before
the closing review found the facade complexity regression; the table-driven
facade refactor with its package declaration step landed as `30d481c8f`, run
52367288450 then failed only on the dispatch handler's typing (corrected in
`1e6d4914a`), and run 52370451330 failed only on the two shipped-declaration
expectation sets (corrected in `d9d593f84`) on the final source above, whose
run is green including both lanes.

Local candidate lanes on the same source: the isolated DR drills passed
on the final source chain (latest SHA-bound rerun header records `86f91ecff`, before the test-only expectation update):
`make test-integration MODULE=backups K=maintenance_drill`: 2 passed,
finalization and rollback/reconcile on disposable PostgreSQL;
`K=maintenance_rehearsal`: 19 passed catalog-boundary rehearsal; focused runs
skip the coverage gate, so the claim is the named drill tests). A pure clone at
`86f91ecff` (the last product-code tip; the final hosted revision
`f195d0165` differs from it only by two test-expectation lines) built one
candidate through the hosted build path
(`scripts/ci_build_candidate.sh`): the manifest verified (exit 0), candidate-mode
`make smoke-install` passed every probe including the all-module plan, and the
simulated promotion (`scripts/check_release_closeout.py` with an authored
index fixture for both indexes plus the recorded install evidence bound to the
manifest digest) attested exit 0 in `dry-run` mode only — a simulation, not
publication evidence. That attestation binds core wheel sha256
`8a755ee1428b02ae6d242943e6423135fbe4dfe7ec3229e7a821692b1129c613` and CLI
wheel sha256
`2eda6e3de2291d26c9b806f1d86f7890845c649b999852aac2054161ab391ca1`,
distinct from the rehearsal wheelhouse digests in the site-rehearsal
subsection. Deadline-composition known limit: an earlier caller alarm whose
handler returns only after consuming the rest of the inner verification
budget leaves that scope's deadline disarmed on exit; no production caller
supplies a returning alarm handler (the test timeout raises). The
module-seal probe on the tip (`make release-check-module-seals`) reports all
twelve `0.91.0` seals absent (unpublished), exit 0; no sealing was performed.

### Required-delivery evidence mapping

Required deliveries reconcile to the green final run as follows. Audit IDs
name the source findings in the roadmap's audit-integration table and the
retired ticket bodies; guard results are the final candidate's hosted jobs
in run 52374134942 unless a local control is named.

| Delivery | Audit ID / source | Guard result | Final passing slice |
|---|---|---|---|
| QST95 Backups successors | arch `upgrade-path-manual-ledger` successors; coherence `adoption-embedded-source-checks` (gap 90) | Backups PG18 Contract and Run Tests coverage phases green | Successor merge `3748ee193`; hosted run 52374134942 |
| QST134 quality-gate repair | Quality-gate findings (ticket retired earlier) | `make quality` green at the repair merge and on the final candidate | Repair merge `a0e1a7dd1`; hosted run 52374134942 |
| QST19 hosted vintage verification | coherence `vintage-check-discovery` (gap 100) | Project Contract Vintage Gate and gate-parity controls green | Delivery merge `cd5c536d`; hosted run 52374134942 (supersedes 51967364460) |
| QST135 canonical origin and www redirect | D20 | Run Tests and vintage gate green | `a1df7a2d` merged `498f8ee0` |
| QST138 canonical-origin review gaps | D20 | Run Tests and vintage gate green | `13a90472` merged `f7608faf` |
| QST136 Blog and Listings canonical origin | D20 | Run Tests and vintage gate green | `2475b117` merged `450391d4` |
| QST137 Social, Forms and Billing canonical origin | D20 | Run Tests and vintage gate green | `e3be95b9` merged `1475c32d` |
| QST71 blocker: poetry-core dev dependency | Script-suite smoke interpreter | Registered Script Gate Suites green (first seen in 51987007215) | `56f4c332b` merged `94abb30a` |
| QST71 blockers: coverage branches | Coverage policy per-file floors | Run Tests combined coverage green | `9437a242` / `2ea1d413` / `ab0ee10c` merged `0e18e5d2` |
| QST71 blockers: unit signal timeout and hosted bound | Unit-lane wedge | Run Tests unit step green | `c85ba415e` merged `cfdabc79`; alarm preservation `f5c911017`, earlier-alarm enforcement `66467db28`, facade refactor `30d481c8f`, typing `1e6d4914a` and expectation updates `d9d593f84` merged through `f195d0165` |
| QST71 blocker: stale generated-views assertion | Generated views import | Run Tests green | `07a4f8cac` merged `04964822c` |
| QST71 blocker: live package-call fixtures | Vintage-gate evidence | Project Contract Vintage Gate green | `72c08df6` merged `3541e5ff` |
| QST71 blocker: maintainer-roster intake | coherence `maintainer-module-roster`, gap 103 | `check-audits` green; finding stays open | `171632b8` merged `eb66860b` |
| QST71 verification (this record) | D19/D20 candidate | All 32 hosted jobs green | Run 52374134942 on `45f5a9b42` |

### Site rehearsals on the final candidate (2026-12-28)

Scratch candidate: clone at `04964822c` plus one disposable marker commit
`d150bda1797a48c11a4413302e2a0c34ea3aec3a` (orgs banner line outside the
debug block). The final source `f195d0165` differs from that rehearsal
candidate in the CLI deadline fixes, the behavior-preserving table-driven
facade dispatch refactor (declared by the new `runtime-facade-lazy-dispatch`
package step), tests, the Makefile comment and docs; module trees are
unchanged and the UI wheel digest is identical, while the core wheel was
rebuilt (`8a755ee1...` in the promotion lane above). The rehearsal module
trees and served evidence carry over on that equivalence, while the DR,
wheel and promotion lanes above were rerun on the final source chain. The
operator accepted this substitution on 2026-12-28 in place of repeating
both rehearsals on the final tip. Each union module was split with `--ignore-joins` and
ancestor-checked against its `0.90.0` seal, then sealed with an annotated
`0.91.0` tag on a disposable bare remote:

| Module | Split tip | Seal tag object |
|---|---|---|
| analytics | `54b288dd0e27149aca90f486087a6f28960337e8` | `fc4ac6ed69feafe6b4dd6b78d33c80d5c4c78d36` |
| auth | `0f6fcaa4c516273019b47a159bee85ca16c0f85e` | `e83923907385109a91551faff51bba1feef16c45` |
| blog | `0384d70c45a06803cf4858d04a364a7f5bbf1687` | `e97219c1475c321ea9f653adc3797e4231d5a845` |
| forms | `214bc7fd3d61cbd7568702286d516d2dddb6bea8` | `86181263137ad6774f737f193e3a32fe05d35a4c` |
| listings | `bb23ce164efdb320594d6a99a4f0898315a200e7` | `4d4cc36de89efe1fab19e26911f5390a4bde3e2f` |
| notifications | `bd188b9ff2c40cdd1bb5959b11f9d67c3f66f3bd` | `f1978918871021441ac3d07b00d915143b13482a` |
| orgs | `3119fc4793dde4d5dcd1602fffda0ccbcbc90fe9` | `27971bd346daf115eb45b5937a89acadeb47183e` |
| storage | `ec1eb0b485bdcd958bfe39c9c4a02613ab46ec42` | `777e6c56a10ddfe94c60591cb54ff2a366066f5e` |

Candidate wheels from `make build` in that clone, staged as the wheelhouse:
`quickscale_core-0.91.0-py3-none-any.whl` sha256
`673572f00ec2185e6afe6c857e995b5e162b2eab2acefaa262a714541a38c1f1`, and
`quickscale_ui-0.91.0-py3-none-any.whl` sha256
`419a4ef33a09b6af328156a76a1af48cf82252a1b296c85bf57920c1591be419`; the
candidate CLI prints version `0.91.0`. Isolation per copy (fresh `qst71`
Compose projects and resource prefixes; bap db host port `15436` via the
copy's overlay, experto `15437`; serve ports `18101`/`18102`; experto browser
fixture project `expertoqst71e2e` on the same db port after the prod-local
stack was torn down). Both live sites were re-verified untouched afterwards:
bap-web still at its baseline with only its pre-existing local dirt, and
experto-ai-web clean on `v02`.

Update mechanics ran the recorded twice shape on both copies: the first
update pulled the seven sealed modules and repinned, then stopped at the
lockstep proof; `poetry install` and a resume with
`--acknowledge-contract-vintage` published the module set, and a second
update recorded the sealed steps. Bap-web's first resume refused on the
unrecorded empty `frontend/src/islands/quickscale` directory kept from
the rsync copy; removing that empty directory in the copy let the
acknowledged resume publish. That tripwire is separate from the
outstanding `sa391b-island-review` content check on
`frontend/vite.config.ts`. Bap-web's plain second update completed
with 0 steps behind; experto-ai-web's plain second update refused on the
manual region targets (no marker pairs in its Dockerfile/Compose), so the
second update ran with `--confirm-contract-adoption`, recording the sealed
steps and leaving exactly the six manual steps in the table outstanding.
Tenant isolation on each copy's prod-local database passed (bap-web 6/6,
experto-ai-web 8/8). Served replicas answered `/ready/`, `/`, login and the
site's module index (listings / blog) and sitemap with 200, served the marker
exactly once on `/` and login, redirected the `www` host 301 to the apex,
and carried the configured-origin canonical on listings/blog pages.

Browser results: the bap-web replica ran the generated public-pages suite
(156 passed, 18 failed, 39 skipped): the failures are console-error page
checks across chromium/webkit and two dark-preference checks, the same
families as the superseded bap run, recorded as site follow-ups below. The
experto browser journeys ran against the disposable seeded `*_e2e`
fixture database the Make fixture prepares: the Make target itself
stopped at Vite startup (host port 5173 occupied by an unrelated
stack), so the suite ran by direct Chromium invocation on that fixture
(60 passed, 2 failed), and the two Vite-proxy journeys passed on rerun
(2 passed) after a copy-only isolation change moved the Vite port from the occupied host
5173 to 15174 in the copy's config and specs.
Bap-web's readiness test file rerun kept the two recorded negative-test
failures (database-unreachable and migrations-pending reach the orgs
middleware before the view and need the `django_db` mark in the site tests);
its two ready-state tests errored on database connection in that invocation,
while the served replica's `/ready/` answered 200 on both sites.

Canonical-origin adoption on the live sites still owes: experto-ai-web —
apply the rehearsal copy's settings and environment adoption on the live
tree, rename `SITE_BASE_URL` to `QS_SITE_BASE_URL` wherever the live
service sets it, and update the blog canonical pins in
`tests/test_blog_pages.py`. Those pins were verified on a disposable
copy carrying the live test file with expectations moved from
`testserver` to `https://experto.ai`: 8 tests passed, including every
canonical, sitemap and feed assertion; 4 further tests fail only because
that live file also expects post-baseline project templates and wording
absent at the rehearsal baseline, and must be rerun on the live baseline.
carau-web embeds no modules: its project-code canonical builder in
`carau_web/tools/seo.py` (building canonicals from localized paths on the
request host), its registry sitemap (`carau_web/tools/sitemap.py` mounted
at `sitemap.xml` with localized alternates) and its `robots_txt` sitemap
URL (built from the request) remain live-site actions to route through
the configured origin while preserving localized paths, verified by the
sitemap locations and alternates and the robots URL naming the
configured origin. Bap-web's project-owned views still build canonicals
from the request host (`request.build_absolute_uri` in `bap_web/views.py`
for home, about, privacidad and contact, and in `properties/views.py`
for the property index and detail pages), and its project sitemap
locations and robots sitemap URL in `properties/public_pages.py` are
also request-built; route all of those through `absolute_public_url` as
live-site edits, as the declared adoption step requires for fresh
generations, and verify them on a permitted non-redirecting host and
with the setting empty. Experto-ai-web's live `_site_url()` already builds canonicals and the OG
image from `settings.SITE_BASE_URL`; keeping that alias pointed at
`QS_SITE_BASE_URL` (as the rehearsal copy does) carries a configured
origin, but with the supported explicitly empty `QS_SITE_BASE_URL` it
would emit relative paths, so route `_site_url()` through
`absolute_public_url(path, request)` and verify both a configured origin
and an explicitly empty one; do the same for the project sitemap URLs
(`sitemaps.py` rewrites locations onto the alias origin) and the
`robots_txt` Sitemap URL in `views.py`, which likewise concatenate the
alias and go relative when it is empty, requiring configured-origin
absolute URLs when set and request-origin absolute URLs when empty; the
scratch baseline's request-host home view was superseded on the live
tree. No carau tree was touched.

## Historical SA573 verification

Final evidence for SA573, recorded 2026-12-13 on Track 1. The bounded slice
(2026-12-12, below) proved sealed subtree delivery on synthetic fixtures;
this record proves the remainder on disposable copies of both promoted
sites: real seal preflight, real dependency repin and lock refresh against
locally built candidate wheels, managed-wiring regeneration from the real
manifests, Compose redeploy serving a throwaway marker, `quickscale status`
before/after, and byte-level ownership comparison.

Candidate provenance: product base `9bfca318f993ff7eeb68a16b29a57ddbb36893d8`
(the `v91` tip when this dispatch started) plus this delivery's delta, whose
only product change is the candidate-wheel repin fix described under
Findings. The sealed candidate used for the site runs is a scratch clone of
that base plus one throwaway marker commit (below); the marker commit is
disposable and never merges. No `0.91.0` release tag or published module
seal tags exist yet, so the candidate was sealed locally: subtree splits
plus annotated seal tags on a disposable bare remote, the same local-remote
technique the v0.90 candidate rehearsal and the bounded-slice probe used.
Published-seal transport on the canonical remote remains release-time work
(the roadmap's pending lead), and Railway was not touched (operator gate).
Independent review of the CLI delta found remaining defects in the repin
and interrupted-recovery seams. The 2026-12-13 triage closed the repin and
completed-set defects and deferred interrupted wheelhouse-free recovery to
QST25 (see Review defects); the copy proof above is the operational
evidence those fixes must preserve.

## Baseline shapes

Recovered from the retired candidate record at `673dc14d6`
(`docs/planning/migrations/v0.90-candidate.md`, candidate fixture rehearsal):
one disposable fixture per site shape, rendered with the site's module set,
no site content, secret, or recovery ledger copied.

| Shape | Modules | Live site baseline observed 2026-12-12, re-verified 2026-12-13 |
|---|---|---|
| listings (bap-web) | auth, listings, forms, analytics, notifications, orgs, storage | `bap-web` `develop` `423b948827e2f86ee140127ce9f7d559f48be361`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |
| blog (experto-ai-web) | auth, forms, blog, analytics, notifications, orgs, storage | `experto-ai-web` `develop` `ceda5b340c5326839a521f4b70e647a4529aea0b`, clean tree, `project_contract: 0.90.0`, local 0.90.0 wheel pins |

The disposable v0.90 recipient directories from the migrations no longer
exist on this host; the live sites above are the baselines, read-only. After
all runs below, both live sites were re-checked: still at the baseline SHAs
with clean trees.

## Bounded slice delivered (2026-12-12)

`quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py`
runs, for each shape, a real `quickscale update` against a fixture that
reproduces the shape's module set at the 0.90.0 baseline:

- modules embedded by real subtree adds from a local bare remote;
- candidate side: one split branch tip and one annotated seal tag
  `splits/<module>-module/0.91.0` per module, each carrying an observable
  content change plus its unchanged applied `0001_initial` migration;
- the real seal preflight, content-drift guard, and required-module
  preflight restored (the CLI suite's autouse fixtures stub seal resolution
  and the required-module check for other suites), real journal, subtree
  pulls, finalize, and single state write;
- dependency sync, managed-wiring regeneration, and lockfile refresh
  stubbed, as in the existing real-subtree journal test, because the
  synthetic module trees carry minimal manifests with no declared required
  modules — so the restored preflight runs but verifies no real site
  dependency declarations — and have no index access.

Command (from the Track 1 worktree):

```bash
poetry run pytest \
  quickscale_cli/tests/commands/test_post_release_migrated_shapes_update.py \
  --tb=short -m "not e2e" -o addopts= --no-cov -q
# 2 passed
```

Observed on both shapes:

- every module's observable candidate content landed by subtree pull;
- applied migration files stayed byte-identical across the version change
  (the frozen-vintage identity guard passes on identified content);
- state recorded the candidate version and each candidate commit SHA with
  its split branch; the update journal was consumed and the tree clean,
  with exactly one `chore(modules): update installed modules` commit;
- user-owned sentinels stayed byte-identical, including the listings
  shape's hand-added Dockerfile `images` COPY line and the blog shape's
  hand-written PostHog CSP origins setting — both are the kind of site edit
  a D1 delivery claim must flag, and here they survived untouched.

## Remainder delivered (2026-12-13)

### Candidate

Scratch clone of the Track 1 worktree at the base above, plus one marker
commit (`92b279a2a3fbddcea38f4831c44f2bfbce9757a9`, disposable, never
merged): one hidden line in the orgs module-owned shell partial
`templates/quickscale_orgs/_debug_banner.html`, placed outside the
`{% if is_debug_active %}` block so it renders anonymously on every shell
page. The marker is needed in the orgs tree because the only real code
change since `0.90.0` in either site's module set is in orgs, and both
sites run `QS_ORGS_MODE: 'solo'`, where every orgs API route answers 404.
The banner partial is rendered into every page by the kit's
`{% qs_shell_banner %}` tag; both sites' `templates/base.html` carry the
tag (their recorded `project_contract: 0.90.0` includes its content check)
and neither site overrides `templates/quickscale_orgs/` — verified on the
copies before the update, so the marker surface was not site-defeated.

Each union module (auth, blog, forms, listings, notifications, orgs,
storage) was split from the candidate commit and ancestor-checked against
its published `splits/<module>-module/0.90.0` seal commit (all eight
ancestors verified), then sealed on a disposable bare remote with an
annotated `splits/<module>-module/0.91.0` tag at each branch tip:

| Module | Split tip | Seal tag object |
|---|---|---|
| analytics | `1cd83e77c891ec0d3ab7ae0db1175a5a77990dc4` | `8e55d7e8c0721be18846bf3c4bbb35d1c4dc22bb` |
| auth | `50f3dd5b245f1c70234aaa63960eb0911c34a6c2` | `a2b91d7fc48db1ea5f3397d025ae6177536de42a` |
| blog | `3b20a5fc59ddfaba3f490ef2ed2da9381bced756` | `d9acfd15e7d82c22a9ca2196fbeab82085ac43af` |
| forms | `fe551cc37a9d6f7895a24483b3dd314f22603afd` | `7e622e3f2f510336c1a42874d6ba68ae7b37d357` |
| listings | `a30d24cfbb410d85dd220878cdd4f0680418b6ac` | `0ee18cf9e1a8d679932606dc6418207832d3aa85` |
| notifications | `09735de6767a3362f301e1624958cab947a02856` | `452783dba21830fb270312ef8f25dcb88d26a93b` |
| orgs | `11d71a25f64bd74666e8565f7b133331dc96dbb2` | `3627da5ccf8f09c22f4a3a6388c53d62234cfa30` |
| storage | `1b29fead68300c40dd41e9fc23120651802daf1f` | `14f6d96a712ca64f4150d08a72f149a2f5e72009` |

Candidate wheels were built in the scratch clone (`poetry install`, then
`make build`) and staged as an explicit wheelhouse holding exactly
`quickscale_core-0.91.0-py3-none-any.whl`
(sha256 `f1070a4f6ee520f90d361e5eabb0de84a759efcc5e00426181ea6aec2d98b576`)
and `quickscale_ui-0.91.0-py3-none-any.whl`
(sha256 `7fcb9bee2ec44b426a1ae02c2f0bcecf61d320df75b9baffeaeeefb6acad6af4`).

### Disposable copies and isolation

Each copy is a full-tree copy of the live site (including `.git`, so subtree
history is real). The live `.env` and `.env.prod.local` were excluded from
use — removed in the copy before any command ran there and replaced with
fresh files (recreators exclude them at copy time with rsync, as in the
Recreation commands below) — and only gitignored bulk (`.venv`,
`frontend/node_modules`, caches, `__pycache__`) was left behind. The live
sites were never mutated. Isolation per copy (all values recorded so the
copies collide neither with the live stacks nor each other):

| Knob | bap-web copy | experto-ai-web copy |
|---|---|---|
| Copy path | `sa573-remainder/bap/bap-web` | `sa573-remainder/experto/experto-ai-web` |
| `COMPOSE_PROJECT_NAME` | `bap-sa573` | `experto-sa573` |
| `QS_RESOURCE_PREFIX` | `bapsa573` | `expertosa573` |
| `QS_BACKEND_IMAGE` | `bap-web-sa573:local` | `experto-ai-web-sa573:local` |
| `PORT` (host, serve proof) | `18101` | `18102` |
| `QS_FRONTEND_HOST_PORT` | `15173` | `15174` |
| `QS_DB_HOST_PORT` | — (db publishes no host port) | `15435` |
| `PROD_LOCAL_IMAGE` | `bap-web-sa573-prodlocal:latest` | `experto-ai-web-sa573-prodlocal:latest` |

Each copy got a fresh `.env` derived from the site's `.env.example` with
invented local-only values (no live secret used) and a fresh
`.env.prod.local` with the documented rehearsal keys
(`ALLOWED_HOSTS`, `QS_RUNTIME_DB_PASSWORD` invented,
`QS_ALLOW_LOCAL_MEDIA=1`). The update's hard-coded canonical remote was
redirected to the local bare with a copy-local rewrite
(`git config url."<bare>".insteadOf "https://github.com/Experto-AI/quickscale.git"`);
no product code was patched to do it.

### Update runs

Per copy, in order: sha256 snapshot of every tracked/non-ignored file
(bap-web 621 files, experto-ai-web 606 files), `quickscale status --json`
baseline, then the candidate CLI (the Track 1 worktree's 0.91.0
`quickscale`):

```bash
QS_LOCAL_WHEELHOUSE=<wheelhouse> quickscale update \
  --no-preview --yes --confirm-contract-adoption
```

Observed on both copies:

- exit 0; seven subtree pulls (the site's module set), dependency entries
  synced, `poetry.lock` refreshed in isolation, managed wiring
  regenerated, exactly one `chore(modules): update installed modules`
  set commit (bap-web `109e7529e300806885a9448eef31ac4771d02a24`,
  experto-ai-web `0610505445019b6d0d93aa1561316285ed62b084`), journal
  consumed, tree clean afterwards;
- project and embedded-module `quickscale-core`/`quickscale-ui` pins
  repinned to the 0.91.0 candidate wheels; `poetry.lock` resolves both at
  `0.91.0`; the new wheel files are tracked in the set commit (the
  superseded 0.90.0 wheels remain tracked alongside);
- changed paths are only `modules/<site modules>/**`,
  `frontend/src/quickscaleUi.css` (managed), `.quickscale/state.yml`,
  `.quickscale/wheels/*0.91.0*`, `pyproject.toml`, and `poetry.lock` — the
  before/after sha256 snapshot diff is exactly that set. No user-owned
  file changed: package settings (including both sites' hand-written
  PostHog CSP handling), project apps, `templates/`, `Dockerfile`
  (including both sites' hand-added `images` COPY line), `Makefile`, and
  `frontend/package.json` are byte-identical. The known hand edits
  therefore did not need a site edit to receive the module update; they
  are still the D1-boundary edits the frontend-image and PostHog-CSP
  tasks own;
- the marker line is present in each copy's pulled orgs banner partial.

`quickscale status` after vs before, both copies:

- contract steps behind: 11 → 2. The update recorded the passing 0.91
  steps; the two still outstanding on both sites are manual steps whose
  targets do not contain the declared text:
  `merged-ignore-and-redaction-resolution` (`.dockerignore`) and
  `posthog-frontend-sdk-refresh-2026-12` (`frontend/package.json`,
  `frontend/pnpm-lock.yaml`). Those need manual site adoption; they did
  not block module delivery;
- no managed-file, managed-region, or module-content drift
  (`module_content_drift` entries keep `changed_paths: []`; only the
  recorded module commit SHAs changed, to the candidate tips above);
- one new informational item: `drift.version_drift` reports the legacy
  `.quickscale/config.yml` mirror at module version `0.90.0` against
  `state.yml` at `0.91.0` (the authoritative store). The update does not
  rewrite the legacy mirror; status alone cannot prove user-owned files,
  so the snapshot diff above is the ownership proof.

### Redeploy and served marker

Each updated copy then ran its documented production rehearsal
(`make prod-local` with the isolation env above): production image built
(`INSTALL_DEV=false`), disposable `<package>_prodlocal` database created
on the copy's own Compose database, `./predeploy.sh` migrations and cache
table, `./start.sh` serving, `/ready/` answered HTTP 200 — exit 0 on both
copies. `prod-local` stops its serving container, so the marker was
observed on a replica of the sites' `prod-local-serve` shape with the
copy's invented secret, port, and container name (the sites' own serve
target publishes loopback `8000`, which the live stacks hold):

```bash
docker run -d --name <site>-sa573-serve --network <copy-network> \
  --env-file .env --env-file .env.prod.local \
  -e DATABASE_URL="postgresql://postgres:postgres@db:5432/<package>_prodlocal" \
  -e QS_RUNTIME_DB_ROLE="quickscale_runtime_prodlocal" \
  -e QS_RUNTIME_DB_URL="postgresql://quickscale_runtime_prodlocal:<pw>@db:5432/<package>_prodlocal" \
  -e SECRET_KEY="<invented-local-secret>" -e PORT=8000 \
  -e QS_DISPOSABLE_TARGET=1 -e SECURE_SSL_REDIRECT=False \
  -p 127.0.0.1:<18101|18102>:8000 <prod-local-image> ./start.sh
```

Observed on both copies: `/ready/` HTTP 200 within seconds,
`/healthcheck/` 200, and the marker token served exactly once on both
`/accounts/login/` and `/` — the throwaway orgs change reached the served
page through the sealed subtree pull and the production image build.
Caution for recreators: resolve the copy network from the copy's database
container (`docker inspect <QS_RESOURCE_PREFIX>_db`), never from
`docker compose ps` without the project env — both copies share the live
sites' directory basenames, so an unscoped compose lookup resolves the
live project's network (one such attempt during this proof authenticated
against the live database, was refused, and mutated nothing).

Stacks were torn down with `docker compose down -v` under the same
isolation env and the prod-local images removed; the live stacks stayed
healthy throughout.

### Findings fixed by this delivery

1. **Candidate-wheel repin never landed for wheel-pinned projects.** The
   first bap-web run (before the fix) updated every subtree and the state
   correctly, but the project and module pins stayed on the tracked
   0.90.0 wheels, `poetry.lock` still resolved core/ui at 0.90.0, and the
   staged 0.91.0 wheels were left untracked: dependency sync discarded
   the candidate wheel whenever a committed wheel path existed, the
   module patcher skipped resolvable wheel pins, and the update commit
   never staged `.quickscale/wheels`. A wheel-pinned migrated site
   therefore could not adopt a version upgrade without editing its own
   `pyproject.toml`. Fixed in `_dependency_sync_ops.py` /
   `_dependency_write.py` (in repin mode, a staged candidate wheel
   ordering at or after the pinned wheel supersedes it — local labels and
   pre-release-plus-post forms are refused and never supersede — in the
   project and in embedded module pyprojects, decided before any copy;
   older candidates and add-only mode never downgrade or move a pin, and
   module trees reuse the pinned artifact) and `_module_update_io.py`
   (the set commit stages only wheel files the final pins reference;
   rollback tracking stays per-file through journal receipts, staged
   wheels are unstaged before the rollback commit, and that commit is
   scoped to the staged subset of restored paths), with regression tests in
   `quickscale_cli/tests/commands/test_repin_candidate_wheels.py` and
   `test_update_journal.py`. The
   copies above were redone from pristine baselines with the fixed CLI.
   The re-check the ticket's resume note asked for (does the
   `test_generation_wheelhouse` red break the candidate-wheel lock
   refresh?) is answered by finding 1 plus the runs above: the fixture
   red itself did not break refresh with real 0.91.0 wheels, but the
   repin guard did.
2. **`test_generation_wheelhouse` version-stamp red.** Its fixture wheels
   were hardcoded at 0.90.0 while the lockstep pins derive from VERSION
   0.91.0, so explicit-wheelhouse generation returned False (2 failed, 7
   passed on the base). Fixture wheels are now derived from the running
   core version (`quickscale_cli/tests/test_generation_wheelhouse.py`).
3. **Journaled-update tests expected the 0.90 pin.** Three tests in
   `test_update_journal.py` asserted the hardcoded
   `>=0.90.0,<0.91.0` spec (failing on the base identically); they now
   derive the expectation from `QS_CORE_PIN`.

### Review defects (2026-12-13 triage cycle)

1. **Closed.** One artifact decision per distribution now governs every
   write: the rejected dispositions derived from the shared
   accepted-candidate decision are threaded through the module writer
   (`_patch_module_path_dependencies` / `_build_path_dependency_overrides`),
   so a candidate the root decision
   rejected (root version spec, module wheel 0.89.0, candidate 0.90.0)
   is never copied — an existing module pin is kept and an unresolvable
   module dependency keeps its published spec. A spec-pinned or absent
   root entry now runs the same-name byte-conflict digest check, and
   every byte conflict involving a candidate that would be copied is
   detected before the first wheel copy in the sync (a later
   distribution's conflict never leaves an earlier distribution's
   wheel published), so a candidate with different
   bytes than a module-pinned artifact refuses instead of overwriting
   it. Regressions:
   `test_root_spec_rejection_keeps_module_wheel_pin`,
   `test_root_spec_rejection_keeps_module_spec_when_unresolvable`,
   `test_spec_root_byte_conflict_refuses_before_copy`,
   `test_absent_root_byte_conflict_refuses_before_copy` and
   `test_later_byte_conflict_refuses_before_any_copy_*` (both root
   shapes) in `test_repin_candidate_wheels.py`, alongside the earlier
   divergent-pin ordering regressions.
2. **Closed by QST25.** Interrupted recovery without a wheelhouse now
   refuses with the journal retained at both crash points (after wheel
   publication, after set staging), and the reproduction check requires
   the wheelhouse wheel to reproduce the live receipted wheel's exact
   bytes: a superseded intent's wheel never accepts a later publication
   under the same filename. Regression:
   `test_unreproduced_journal_wheels_rejects_a_superseded_intent_wheel`
   in `test_update_journal.py`, alongside the existing public-retry
   controls for both crash points; a superseded intent promoted into
   outputs without landing still leaves an untouched baseline wheel
   resumable without a wheelhouse
   (`test_unreproduced_journal_wheels_ignores_a_promoted_baseline_intent`).
3. **Closed.** Completed-set proof now resolves referenced wheels from
   the effective pyproject at the set commit with the same nested-first
   precedence as staging (`_set_commit_references_wheel`): a shadowed
   flat pyproject naming an abandoned wheel clears the proof, while an
   effective nested reference still refuses it. Regression:
   `test_wheel_output_proves_uses_the_effective_nested_layout` in
   `test_update_journal.py`.

## Recreation commands

Dependent tasks reuse these shapes against their own candidate. `<scratch>`
is a disposable root outside every live checkout (this proof used
`/tmp/opencode/sa573-remainder`); `<cli>` is the candidate worktree's
`.venv/bin/quickscale`, and `<cli> --version` must print the candidate
version before any site command runs.

Candidate (once):

```bash
git clone <quickscale-wt> <scratch>/candidate
git -C <scratch>/candidate checkout -b sa573-candidate
# marker commit: one hidden line in the orgs banner partial, outside the
# debug-active if-block (see Candidate above), committed in scratch only
git -C <scratch>/candidate add quickscale_modules/orgs/src/quickscale_modules_orgs/templates/quickscale_orgs/_debug_banner.html
git -C <scratch>/candidate commit -m "throwaway served marker (disposable candidate)"
for m in auth listings blog forms analytics notifications orgs storage; do
  git -C <scratch>/candidate subtree split \
    --prefix=quickscale_modules/$m -b splits/$m-module-candidate --ignore-joins HEAD
  git -C <scratch>/candidate merge-base --is-ancestor \
    "splits/$m-module/0.90.0^{commit}" "splits/$m-module-candidate"
done
git init --bare <scratch>/remote.git
for m in auth listings blog forms analytics notifications orgs storage; do
  git -C <scratch>/candidate tag -a "splits/$m-module/0.91.0" \
    -m "seal $m 0.91.0 local candidate" "splits/$m-module-candidate"
  git -C <scratch>/candidate push <scratch>/remote.git \
    "splits/$m-module-candidate:splits/$m-module" "refs/tags/splits/$m-module/0.91.0"
done
poetry --directory <scratch>/candidate install
poetry --directory <scratch>/candidate run make build
mkdir -p <scratch>/wheelhouse
cp <scratch>/candidate/quickscale_core/dist/quickscale_core-*.whl \
   <scratch>/candidate/quickscale_ui/dist/quickscale_ui-*.whl \
   <scratch>/wheelhouse/
```

Per site (values from the isolation table; `bap-web` shown, experto-ai-web
substitutes its own row):

```bash
mkdir -p <scratch>/bap/bap-web
rsync -a --exclude=.env --exclude=.env.prod.local --exclude=.venv \
  --exclude=frontend/node_modules --exclude=.ruff_cache \
  --exclude=.mypy_cache --exclude=__pycache__/ \
  /home/victor/code/bap-web/ <scratch>/bap/bap-web/
# live env files are excluded at copy time and never materialize in
# scratch; create fresh .env (site's .env.example, invented local values)
# and .env.prod.local (ALLOWED_HOSTS, QS_RUNTIME_DB_PASSWORD invented,
# QS_ALLOW_LOCAL_MEDIA=1)
git -C <scratch>/bap/bap-web rev-parse HEAD
# must print the recorded baseline SHA for the shape (bap-web:
# 423b948827e2f86ee140127ce9f7d559f48be361) and the tree must be clean:
git -C <scratch>/bap/bap-web status --porcelain
git -C <scratch>/bap/bap-web config \
  url."<scratch>/remote.git".insteadOf "https://github.com/Experto-AI/quickscale.git"
(cd <scratch>/bap/bap-web && git ls-files -co --exclude-standard -z | sort -z \
  | xargs -0 sha256sum > <evidence>/hashes-before.txt)
(cd <scratch>/bap/bap-web && <cli> status --json > <evidence>/status-before.json)
(cd <scratch>/bap/bap-web && QS_LOCAL_WHEELHOUSE=<scratch>/wheelhouse \
  <cli> update --no-preview --yes --confirm-contract-adoption)
(cd <scratch>/bap/bap-web && <cli> status --json > <evidence>/status-after.json)
(cd <scratch>/bap/bap-web && git ls-files -co --exclude-standard -z | sort -z \
  | xargs -0 sha256sum > <evidence>/hashes-after.txt)
diff <(sort -k2 <evidence>/hashes-before.txt) <(sort -k2 <evidence>/hashes-after.txt)
env COMPOSE_PROJECT_NAME=bap-sa573 QS_RESOURCE_PREFIX=bapsa573 \
    QS_BACKEND_IMAGE=bap-web-sa573:local PORT=18101 QS_FRONTEND_HOST_PORT=15173 \
    make -C <scratch>/bap/bap-web prod-local \
    PROD_LOCAL_IMAGE=bap-web-sa573-prodlocal:latest
# serve replica as in Redeploy above (network from the copy's db container:
# docker inspect <QS_RESOURCE_PREFIX>_db), then verify the served marker:
curl -s http://127.0.0.1:18101/accounts/login/ | grep -c post-release-update-marker
curl -s http://127.0.0.1:18101/ | grep -c post-release-update-marker
env COMPOSE_PROJECT_NAME=bap-sa573 QS_RESOURCE_PREFIX=bapsa573 \
    docker compose -f <scratch>/bap/bap-web/docker-compose.yml down -v
```

## Not proved — remaining

- Published-seal transport on the canonical remote happens only at the
  v0.91 publication (operator-gated push and tag); it is a pending lead in
  the roadmap. Rerun one migrated-site fixture update against the
  published 0.91 seals once they exist.
- Railway is out of scope (operator gate); redeploy proof is the local
  Compose production path.
- Both sites still owe manual adoption of the outstanding manual contract steps
  named under Update runs plus `posthog-csp-from-configured-host` (the current list
  is in the roadmap's Deferred leads), and their superseded 0.90.0 wheel files
  remain tracked after the repin. Only `merged-ignore-and-redaction-resolution`
  and the SDK refresh were outstanding on the flagged run and did not block
  that delivery; `posthog-csp-from-configured-host` joined this list later. The
  browser guidance in `posthog-personless-anonymous-captures` was informational
  for that rehearsal. For the current candidate, its manual successor
  `analytics-reader-shim-adoption` verifies the shipped shim bytes and the
  overrides export. Both sites follow the
  [analytics pre-run sequence](../technical/project_migration_procedure.md)
  before plain update; an applicable user-owned witness can block the pull,
  while embedded-module witnesses verify after it.
