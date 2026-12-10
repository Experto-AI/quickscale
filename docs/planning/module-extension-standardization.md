# Module Extension Standardization

Analysis of how QuickScale modules expose extension points to generated projects, and a proposal
to standardize them on as few mechanisms as possible.

> **Related docs**: [Module Extension Contract](../technical/module-extension.md) |
> [Module Conventions](../technical/module_conventions.md)

## Current state

What is already standardized:

- **Build-time wiring**: every module ships `adapter.py` with `_<module>_manifest_adapter` and
  `get_manifest_adapter()`. `_<module>_post_hook` is optional by contract
  ([implementation_contract.md](../technical/implementation_contract.md)); backups has none
  because its manifest covers its whole wiring.
- **Module layout**: all 12 modules ship `module.yml`, `pyproject.toml`, `README.md`, `src/`,
  `tests/`.
- **Contract doc**: [module-extension.md](../technical/module-extension.md) defines four extension
  surfaces — settings, templates, base classes, and the extension class, with signals as the event
  companion. Service APIs are the module's public API, and managed integration files are not an
  extension surface.
- **README structure**: every module README's `## Extending` section answers the same five
  questions, checked by the Module Conventions rule 38 conformance test.
- **Module-to-module hooks**: go through `collect_capabilities` on `AppConfig`
  (`account_deletion_handlers`, `removal_obligations`, ...).
- **Settings**: flat `QS_<MODULE>_*` naming, in every module. The unprefixed
  `QS_ALLOW_BYPASSRLS` and `QS_PRIVILEGED_COMMAND` are core's runtime-role environment
  variables, not orgs settings; orgs' RLS boot guard classifies them through
  `quickscale_core.runtime.privilege` and no module reads them directly (Module Conventions
  rule 35). Orgs' app-label prefix constant, formerly `QS_APP_PREFIX`, is now
  `MODULE_APP_LABEL_PREFIX` so it no longer looks like a setting.

What is not standardized — the runtime "how do I change behavior" answer differs per module:

- **Service functions**: analytics, notifications, storage, social, billing
- **Subclassing**: blog (`Post`, `LatestPostsFeed`), listings (`AbstractListing`), orgs (`TenantModel`)
- **Admin / viewsets / serializers**: crm
- **Configuration only**: forms (data-driven), backups (no plugin registry)

Signals are barely used: only orgs defines one (`organization_created`). Each module declares its
supported surfaces in `module.yml` `extension_surfaces`, and Module Conventions rule 52 checks the
declaration against the README's `### Structured extension points` answer and the files the module
ships.

## Can one mechanism cover everything?

No. The seven surfaces solve different problems:

- **Configuring** — settings
- **Presentation** — template overrides
- **Data shape** — abstract base models, admin base classes
- **Behavior** — signals, service APIs
- **Not extension at all** — managed files (QuickScale-owned, never user-edited)

No single mechanism changes HTML *and* database columns; Django itself uses a different tool for
each job, and forcing one would be a leaky abstraction.

But the seven can collapse to **four, one per job**:

1. **Settings** — flat `QS_<MODULE>_*` for every toggle. Already uniform.
2. **Templates** — override `templates/<module>/...` in the project. Already Django standard.
3. **Base classes** — only for modules that own a reusable data shape (orgs, listings, blog,
   auth). Admin base classes fold in here: both are "subclass this".
4. **One behavior mechanism** — the only real decision, and where modules diverge today.

Service APIs remain the module's **public API** (what you call) but stop being listed as an
extension surface (what you change). Managed files leave the list.

The alternatives below are candidates for #4.

## Alternatives

### A. Keep the mix, declare it in the manifest

**How it works:** Nothing changes at runtime. Each `module.yml` gets
`extension_surfaces: [settings, templates, signals]`, and a test checks it against the README.

- **Pros:** cheap; no migration; makes support machine-checkable
- **Cons:** "how do I customize behavior" still has a different answer per module
- **Organic fit:** very high — formalizes what exists
- **Effort:** ~1 day
- **Maintenance:** very low
- **Who uses it:** most Django reusable apps (informally)
- **Verdict:** prerequisite for every other option, not a solution on its own

### B. One extension class per module (allauth style)

**How it works:** Each module ships a class such as `BillingExtension` whose methods are the
decisions you are allowed to change (`get_price_for(user)`, `on_payment_failed(...)`). The module
always calls `get_extension("billing").method()`. To customize, a project subclasses it, overrides
one method, and sets `QS_BILLING_EXTENSION = "myproject.billing.MyExtension"`.

- **Pros:** one answer for every module ("subclass its extension class"); IDE autocomplete
  shows every extension point; methods are the stable contract, so upgrades are safe; easy to
  explain
- **Cons:** one project override per module (two extensions cannot stack); needs up-front
  design of the right methods; empty boilerplate for modules with nothing to customize
- **Organic fit:** high — matches the `QS_*` settings pattern, and the project already runs
  allauth's `ACCOUNT_ADAPTER`
- **Effort:** medium — ~0.5–1 day per module where useful, plus a shared helper in core
- **Maintenance:** low–medium — each new method is a stability promise
- **Who uses it:** django-allauth, DRF (pluggable classes via settings), Django swappable models
- **Naming caveat:** do not call it "adapter" — that collides with the build-time `adapter.py`.
  Use `extension.py` / `*Extension`.

### C. Hook registry (Wagtail / pluggy style)

**How it works:** A module announces named hook points (`"billing.before_charge"`). Any app
registers a function with `@hooks.register("billing.before_charge")`; the module calls every
registered function in order.

- **Pros:** multiple apps can extend the same point; generalizes `collect_capabilities`, so one
  mechanism would cover module→module and project→module
- **Cons:** string-named hooks are less discoverable than methods; ordering and conflicts need
  rules; more abstract; weak typing unless pluggy-style specs are added
- **Organic fit:** medium-high — `AppConfig` capabilities already behave like a registry
- **Effort:** medium-high — ~1–2 weeks for core plus migrating capabilities and modules
- **Maintenance:** medium — you own a small framework
- **Who uses it:** Wagtail, pytest (pluggy), WordPress actions/filters

### D. Signals only

**How it works:** Modules fire Django signals (`payment_succeeded`); projects connect receivers
that react.

- **Pros:** pure Django, zero new concepts; loose coupling
- **Cons:** receivers react but cannot change the outcome or return a value — covers roughly
  half the needs; hard to debug ("who is listening?"); ordering not guaranteed
- **Organic fit:** medium — allowed by the contract, used only by orgs
- **Effort:** low–medium
- **Maintenance:** low
- **Who uses it:** Django core, django-oscar (partly)
- **Verdict:** good companion mechanism, too weak alone

### E. Swappable backends by dotted path (Django `EMAIL_BACKEND` / `STORAGES` style)

**How it works:** Each pluggable piece is a setting holding a class path
(`QS_NOTIFICATIONS_BACKEND = "...ResendBackend"`); the project swaps in its own class with the
same interface.

- **Pros:** very Django-native; ideal for "replace the provider" (email, storage, payments)
- **Cons:** only covers provider swaps, not small behavior tweaks
- **Organic fit:** high for storage, notifications, billing; irrelevant elsewhere
- **Effort:** low per module
- **Maintenance:** low
- **Who uses it:** Django (email, cache, storage, sessions), django-anymail
- **Verdict:** a special case of B — an extension class can own `get_backend()`

### F. Global plugin base class with a manager (Saleor style)

**How it works:** One `BasePlugin` defines every possible extension method across all modules;
projects list enabled plugins and a manager runs them all.

- **Pros:** a single mechanism; stacks
- **Cons:** one huge interface coupled to every module; heavy
- **Organic fit:** low
- **Effort:** high
- **Maintenance:** high — Saleor sustains it with a large team
- **Verdict:** disproportionate for a 12-module, single-maintainer project

### G. Eject a file into the project (Bullet Train style)

**How it works:** A command copies one module-owned file (template, view, class) into the
project, e.g. `quickscale eject blog templates/blog/post_detail.html`. Django's lookup order makes
the project copy win. The CLI records which version was ejected, so after an upgrade it can report
"you ejected this file and upstream changed it — review the diff".

- **Pros:** makes "override any template" concrete and discoverable; drift becomes visible
  instead of silent; no runtime mechanism needed
- **Cons:** an ejected file stops receiving upstream changes automatically; only fits
  file-shaped customization (presentation), not behavior decisions
- **Organic fit:** high for templates — formalizes the existing template-override surface; the
  CLI already tracks managed files
- **Effort:** low–medium — eject command plus an ejected-files record and drift report
- **Maintenance:** low
- **Who uses it:** Bullet Train (`bin/resolve --eject`), Laravel (`vendor:publish`), shadcn/ui
  (copy components into the project)
- **Verdict:** complements B for the templates surface; does not replace it

## What competing projects use

These are recalled from general knowledge rather than a fresh survey, so check the current docs
before quoting them externally.

Django starters (direct competitors):

- **SaaS Pegasus** — code generator; you edit the generated code. Upgrades are regenerate +
  git merge; conflicts are yours. No extension layer.
- **Cookiecutter Django** — one-shot template; no upgrade path. Customize by editing.
- **DjaoDjin (djaodjin-saas)** — reusable Django apps customized via settings, signals, and
  template overrides — plain Django, roughly QuickScale's current state.

Other ecosystems (closest to QuickScale's model):

- **Laravel Fortify / Jetstream** — closest to option B. The package defines contracts
  (`CreatesNewUsers`) and publishes small action classes into your app
  (`app/Actions/Fortify/CreateNewUser.php`); you edit them while the package keeps updating.
- **Laravel Spark** — package configured with callbacks in a service provider
  (`Spark::billable(User::class)->resolve(fn ...)`) — option B expressed as closures.
- **Bullet Train (Rails)** — features ship as gems; customize by ejecting individual files
  (option G), with Rails override order making your copy win.
- **Jumpstart Pro (Rails)** — template repo; pull upstream via git merges (the Pegasus model).
- **Wasp / Open SaaS** — config DSL with a few named lifecycle hooks (`onAfterSignup`,
  `onBeforeLogin`) — option C, narrowly scoped.
- **ShipFast, Supastarter (Next.js)** — templates; no extension layer.
- **Saleor** — plugin manager (option F).

Takeaways:

1. **Most competitors chose "own the code, merge upstream".** It is simpler, and it is the real
   alternative to everything in this doc. QuickScale deliberately does not do this; upgrade-safe
   modules are a differentiator.
2. **Upgrade-safe products converge on option B.** Laravel Fortify actions and Spark callbacks
   are both "the package calls your class or function for a defined decision".
3. **Eject (G) is the proven answer for presentation.** It turns the template surface from
   implicit override into a tracked, drift-reported operation.

## Recommendation

**A + B, with D as the companion, E folded into B, and G for templates.**

The final rule fits in one sentence:

> To change behavior, subclass the module's extension class. To react to events, connect a
> signal.

Settings, templates, and base models remain the standard Django tools for config, presentation,
and data.

Per-module landing:

- **Gets an extension class:** auth, billing, notifications, storage, orgs, social, crm; blog
  and listings for feed/query tweaks. Each starts with the 2–4 methods projects actually need,
  not a full API.
- **Declares none:** backups and forms (configuration only), analytics (called, not customized).
  The manifest states this explicitly instead of implicitly.

Why B over C: typed, discoverable, and simple matters more for a single maintainer than stacking.
B does not block a later move to C — an extension method can fan out to signals internally if
stacking is ever needed.

## Definitions of the new pieces

Rollout steps 1–3 landed the manifest declaration, the core helper and the notifications pilot; this section records their settled shape. The eject command in the last subsection remains rollout step 5.

### `extension_surfaces` in `module.yml`

```yaml
extension_surfaces:
  - settings          # always present
  - templates         # module ships templates/quickscale_<module>/...
  - base_classes      # abstract models or admin base classes
  - extension_class   # module ships extension.py
  - signals           # module ships signals.py
```

- Closed vocabulary: exactly these five values. `settings` is required.
- An explicit empty-behavior module (backups, forms, analytics) lists no `extension_class`
  and no `signals`; omission is the declaration.
- Conformance check (Module Conventions rule 52):
  - each listed value is named in the README's `### Structured extension points` (rule 38
    keeps the five `## Extending` headings fixed, so no new subsections);
  - `extension_class` ⇔ `src/<pkg>/extension.py` exists and defines `<Module>Extension`;
  - `signals` ⇔ `src/<pkg>/signals.py` exists and defines at least one `Signal`;
  - `templates` ⇔ `src/<pkg>/templates/<app label>/` exists (today
    `templates/quickscale_<module>/`; social and storage ship none).

### Extension class

- File: `src/<pkg>/extension.py`. Class: `<Module>Extension` (for example
  `NotificationsExtension`). Never named "adapter".
- Setting: `QS_<MODULE>_EXTENSION`, a dotted path, defaulting to the module's own class. It is
  declared in `module.yml` like any other option.
- Methods are the contract: each one is public, typed, documented, and covered by a test that
  subclasses it. Adding a method is a minor version change; removing or changing a signature is
  a breaking change.
- A provider swap (option E) is a `get_backend()` method on the class, not a separate setting.
- A module calls its extension only through `get_extension("<module>")`, never by importing a
  project class.

### Core `get_extension()` helper

```python
# quickscale_core/runtime/extensions.py
def get_extension(module: str) -> Any:
    """Return the cached instance of the module's configured extension class."""
```

- Reads `settings.QS_<MODULE>_EXTENSION`, imports it with `import_string`, and checks that it
  subclasses the module's default class.
- One instance is cached per module; the cache is cleared on `setting_changed` so tests can
  override the setting.
- A system check fails startup on a bad path or a class that is not a subclass.

### Signals

- File: `src/<pkg>/signals.py`. Name: past-tense event, `<noun>_<verb_past>`
  (`organization_created`, `payment_succeeded`).
- New signals fire after the transaction commits (`transaction.on_commit`), with keyword-only
  arguments documented in the README. The shipped `organization_created` signal dispatches
  synchronously at its creation call site and can run inside the creating transaction; its
  receivers defer their own effects with `transaction.on_commit`, as CRM's default-stage receiver
  does.
- Receivers react only; a decision that changes an outcome belongs on the extension class.

### Eject command

- `quickscale eject <module> <template path>` copies the module's template into the project's
  `templates/<app label>/...` and records the module version and file hash in
  `.quickscale/state.yml`, next to the managed-file drift records.
- `quickscale status` (or the upgrade flow) reports each ejected file whose upstream hash
  changed since it was ejected.

## Rollout

1. [x] Add `extension_surfaces` to every `module.yml` plus a conformance test against the README (A).
2. [x] Add the core `get_extension()` helper (setting lookup, default class, import caching).
3. [x] Migrate one module end to end — notifications, whose backend swap is concrete — and
   validate the pattern.
4. [ ] Migrate the rest only when a real project needs that extension point; do not add methods
   speculatively.
5. [ ] Add the eject command and drift report for templates (G) once a project has customized
   module templates.
6. [x] Update [module-extension.md](../technical/module-extension.md) to the four-surface model.

Steps 1–3 and 6 landed; steps 4–5 remain open.
