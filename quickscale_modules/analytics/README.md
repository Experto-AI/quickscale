# QuickScale Analytics Module

Service-style PostHog analytics foundation for QuickScale-generated projects.

## Overview

Analytics is a service-style integration module: it ships no models, admin, migrations, or
data tables. It initializes the PostHog Python SDK safely during startup without blocking
Django boot, exposes a generic server-side capture helper, and offers
template tags for manual server-rendered adoption without a context processor.

- A flat `QS_ANALYTICS_*` settings surface owned by the module manifest.
- One generic server-side capture helper; feature modules own and emit their own event names.
- A module-owned overview page at `analytics/`.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_ANALYTICS_ENABLED` | Enable the analytics runtime. Off keeps the module installed with its data intact and mounts none of its public analytics URLs. |
| `provider` | string | `posthog` | `QS_ANALYTICS_PROVIDER` | Approved analytics provider; PostHog is the only supported option. |
| `posthog_api_key_env_var` | string | `POSTHOG_API_KEY` | `QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR` | Environment-variable name containing the PostHog project API key. |
| `posthog_host` | string | `` (blank) | `QS_ANALYTICS_POSTHOG_HOST` | Required PostHog ingestion host when analytics is enabled; set it in `quickscale.yml`. There is no environment override and no fallback host. |
| `exclude_debug` | boolean | `true` | `QS_ANALYTICS_EXCLUDE_DEBUG` | Disable analytics automatically when Django `DEBUG` is true. |
| `exclude_staff` | boolean | `false` | `QS_ANALYTICS_EXCLUDE_STAFF` | Skip request-scoped analytics payloads for authenticated staff users. |
| `anonymous_by_default` | boolean | `true` | `QS_ANALYTICS_ANONYMOUS_BY_DEFAULT` | Use random session-stored anonymous distinct IDs unless operators explicitly opt into authenticated identity linkage. |

The same desired state in `quickscale.yml`:

```yaml
modules:
  analytics:
    enabled: true
    provider: posthog
    posthog_api_key_env_var: POSTHOG_API_KEY
    posthog_host: https://eu.i.posthog.com
    exclude_debug: true
    exclude_staff: false
    anonymous_by_default: true
```

## Public surface

- `is_enabled()` answers whether the module is switched on; `is_analytics_active()` and
  `analytics_enabled_for_request(request)` answer whether capture runs for the current process and
  request. The settings snapshot and its accessor are private to the module's `_settings.py`.
- `configure_analytics_client()` initializes the PostHog client; `capture_event()` sends an event
  the sending module names; `get_distinct_id()` resolves the active distinct ID — the signed-in
  user's stable non-secret primary key when authenticated identity linkage is enabled
  (`anonymous_by_default: false`), and a random session-stored anonymous ID otherwise. It never
  reads or derives the live session credential.
- `get_template_analytics_context()` builds the dictionary the template tags render.
- Feature modules name their own events in their `services.py` under the
  `quickscale_<module>_<event>` stem — forms, for example, emits `quickscale_forms_submitted`.
  PostHog's `$pageview` name stays the sending client's concern (rule 22's listed exception).
- Template tags, loaded with `{% load quickscale_analytics %}`:
  `analytics_public_config` returns the resolved runtime config dictionary for the current
  request, and `analytics_public_config_json` returns the same payload as JSON. The kit
  shell renders that payload as the `quickscale-analytics` JSON block while analytics is
  installed (declared through the `public_config_blocks` capability), and the managed
  `frontend/src/analytics.ts` shim passes the user-owned `frontend/src/analyticsOverrides.ts`
  options to the shipped reader in `frontend/src/quickscaleAnalytics.ts`, which initializes
  PostHog from that block with no build-time variables, with the recommended defaults
  snapshot and pageviews on client-side route changes (pathname or query-string) as well
  as first load.
- The module-owned dashboard page at `analytics/` is site-wide: it requires login and staff
  access (rule 19 lists this staff guard as an exception); anonymous visitors are redirected
  to the admin sign-in, and an authenticated non-staff caller is refused (`403`). No
  organization is involved, so the page works the same with or without the orgs module
  installed.

## URLs

`quickscale apply` mounts the module under `analytics/`. The single route is:

| URL name | Path | View |
|----------|------|------|
| `quickscale_analytics:dashboard` | `analytics/` | Module-owned analytics overview page (staff-only; see Public surface). |

## Management commands

This module ships no management commands.

## Operations

- Startup is non-blocking for vendor reachability: a missing SDK, or a client that cannot
  initialize, disables analytics safely instead of preventing app startup. A live runtime
  (enabled and not DEBUG-excluded) with an empty `QS_ANALYTICS_POSTHOG_API_KEY`, or a blank
  or unmappable `posthog_host`, is invalid configuration, and the startup check refuses it.
  The host requirement is relaxed only where analytics itself is excluded (`DEBUG` with
  `exclude_debug`), matching the key check; `plan`/`apply` refuse an enabled blank host
  regardless.
- The module never persists raw PostHog credentials in `quickscale.yml` or state files; the
  `posthog_api_key_env_var` option names the environment variable holding the key, and
  `quickscale apply` renders its value into `QS_ANALYTICS_POSTHOG_API_KEY`, which module
  code reads (rule 35). The ingestion host is not a secret and is not read from the
  environment: it is the `posthog_host` value in `quickscale.yml`, projected to
  `QS_ANALYTICS_POSTHOG_HOST`. Switching region (for example US to EU) is a
  `quickscale.yml` edit followed by apply and deploy; an enabled analytics block with a
  blank host is refused by `quickscale plan`/`apply` before anything is written.
- Generated projects derive the exact PostHog CSP origins from the configured host: the
  analytics adapter projects them as the neutral `POSTHOG_CSP_ORIGINS` setting at wiring
  time, and the generated `settings/base.py` spreads them into both `script-src` and
  `connect-src`. A US/EU cloud host (`us|eu.i.posthog.com`) maps to itself plus its
  `-assets` origin; any other host serves assets from itself. Disabled analytics projects
  no origins.
- `exclude_debug` and `exclude_staff` keep non-production and staff traffic out of capture.
  `anonymous_by_default` gives visitors a random session-stored ID — signed-in users included;
  enabling authenticated identity linkage instead names signed-in users by their stable non-secret
  primary key. A capture made with an anonymous distinct ID is sent personless
  (`process_person_profile: False`), so it creates no PostHog person profile; an identified
  capture keeps the SDK default person handling. Neither path reads the session key: a deployment upgrading from a release that did
  must invalidate sessions after upgrading and purge or re-key the PostHog persons created with
  session-key-derived IDs (see the release note).
- Existing React and HTML theme files remain user-owned except the managed analytics
  reader pair and shim: fresh generations carry the config block and the managed pair
  behind the shim with user-owned overrides, older projects adopt them through the
  adoption steps, and other server-rendered templates use the template tags explicitly.

## Extending

### What QuickScale owns

The module package under `modules/analytics/`, its `module.yml` options and derived settings, its
dashboard page, and the managed wiring `quickscale apply` writes (`<package>/settings/modules.py`,
`<package>/urls_modules.py`).

### What the project owns

`quickscale.yml` values for the options above, the project's templates and frontend, its own
event names and call sites, and all application data.

### Update-safe customizations

Setting values, project template overrides, and calls to `capture_event()` from project-owned
code survive a module update; QuickScale never rewrites project templates or frontend files.
Adopting analytics in server-rendered templates stays a manual, project-owned step through the
module's template tags.

### Structured extension points

`capture_event()`, `is_enabled()`, `is_analytics_active()`,
`analytics_enabled_for_request()`, `get_distinct_id()`, and
`get_template_analytics_context()` are the documented service surface; feature modules name
their own events under the `quickscale_<module>_<event>` stem. The settings snapshot and client
internals stay private. Project template overrides under `templates/quickscale_analytics/` are the
presentation surface.

### Upgrade expectations

Tier 1 service, setting, and template-tag surfaces survive normal module updates with little or
no merge work; the dashboard page and its URL remain module-owned. Never edit
`modules/analytics/`: `quickscale update` refuses a local edit unless `--allow-local-changes`,
and the managed wiring is regenerated, never hand-edited.

Related documentation: [provider decision](../../docs/technical/decisions.md#analytics-provider)
and the [module workspace README](../README.md).
