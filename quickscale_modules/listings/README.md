# QuickScale Listings Module

Generic listings module for Django projects with filtering, search, and an abstract base model
for marketplace verticals (real estate, jobs, events, products).

## Overview

- `AbstractListing`: an extensible base model for marketplace listings.
- A concrete `Listing` model that the shipped views, URLs, and admin target out of the box.
- Rich listing fields: title, slug, description, price, location, status, and featured image.
- Filtering by price range, location, and status through django-filter.
- Status lifecycle: draft, published, sold, archived.
- Semantic HTML templates on the shared `qs_ui` kit partials and SEO-friendly slugs.
- Tenant-scoped through orgs' `TenantModel`; `orgs` is required alongside `listings`.

Dependencies: Django >= 6.0, Django REST Framework >= 3.18.2, django-filter >= 26.1,
django-markdownx >= 4.0.11, Pillow >= 13.0.0,<14.0.0, and the lockstep
`quickscale-ui` kit whose `qs_ui` tags render the pages.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_LISTINGS_ENABLED` | Mount the module's pages and API. Off keeps the app, its data, and the admin Markdownx editor (behind a staff check) but serves none of the module's own public URLs. |
| `per_page` | integer | `12` | `QS_LISTINGS_PER_PAGE` | Number of listings per page. |
| `api_rate_limit` | string | `5/hour` | `QS_LISTINGS_API_RATE_LIMIT` | Throttle rate for the listing publish API, keyed per authenticated user. Format: `<count>/<period>`. |

## Public surface

Module-to-module use goes through `services.py` (Module Conventions rule 4):
`create_published_listing_from_payload()` and the `ListingsError` base are its declared
`__all__` surface, and every argument after the leading payload subject is keyword-only
(rule 23). `organization` is required and has no default: the service writes exactly the
organization it is given and never resolves the ambient context or the System organization.

### AbstractListing model

| Field | Type | Description |
|-------|------|-------------|
| `title` | CharField(200) | Listing title |
| `slug` | SlugField(200) | Auto-generated URL slug |
| `description` | TextField | Plain text description |
| `price` | DecimalField | Price (nullable for "Contact for price") |
| `location` | CharField(200) | Free-text location |
| `status` | CharField | DRAFT, PUBLISHED, SOLD, ARCHIVED |
| `featured_image` | ImageField | Featured image (optional, stored under `org/<organization-uuid>/listings/images/`) |
| `featured_image_alt` | CharField | Alt text for accessibility |
| `created_at` | DateTimeField | Auto-set on creation |
| `updated_at` | DateTimeField | Auto-set on update |
| `published_at` | DateTimeField | Set when the status becomes PUBLISHED |
| `ever_published` | BooleanField | Set once on the first publish; withdrawn listings stay distinguishable |
| `slug_history` | JSONField | Previous slugs, kept for permanent redirects |

### Publish API

`POST listings/api/publish/` creates and publishes a listing from a JSON payload for
authenticated organization members (minimum role: `member`; a `viewer` is refused). It is a DRF
`APIView` with session authentication only (CSRF is
enforced) and answers JSON only through the composed `REST_FRAMEWORK` defaults, so the view
carries no renderer or parser pin. The publishing write is throttled by its
`quickscale_listings_api` scope at the `api_rate_limit` rate, keyed per authenticated user
(rule 32). Every error the view answers takes the shared QuickScale
shape `{"error": {"code", "message", "fields"}}`, produced by
`quickscale_core.runtime.conventions.exception_handler` — the handler `quickscale apply`
installs in `REST_FRAMEWORK` (a manual installation must install it the same way; see
Operations). The view publishes for `request.org`, the organization orgs' `TenantMiddleware`
resolves; a session naming an organization the user no longer belongs to is refused by that
middleware before the view runs, and a request that reaches the view without an organization
is refused with `permission_denied` instead of falling back to the System organization. The
service takes that organization as a required argument. Requests are validated before creation
and answer with a validation error, or a conflict error when the slug or a unique field already
exists. `price`, when supplied, must be a finite number between `0` and `9999999999.99`; an
out-of-range value answers a `price` field error instead of a database failure.

### Filtering

The list view supports query parameters:

```
/listings/?price_min=100&price_max=500
/listings/?location=New+York
/listings/?status=published
/listings/?price_min=100&price_max=500&location=LA&status=published
```

The filter form is an ordinary GET form enhanced with htmx: it sends `hx-get` to the page URL,
swaps the results region in place and pushes the filtered URL (`hx-push-url`), so a shared link
loads the full page. Without htmx, or on a direct page load, the same form submits a plain GET
and the view returns the full page. The public status choices are `All` and `Published` only: a
listing's sold lifecycle state stays in the data and the admin, and an old bookmarked
`?status=sold` URL still answers with an empty published-only result. Each enhanced response
carries the page's head state (title, canonical, noindex) in the results fragment, and the kit's
htmx script applies it to the document head, so the head matches a direct load of the pushed URL
through filtering, clearing and history back/forward without a page reload. Both Clear filters
controls swap the bare list URL into the results region in place and reset the filter form fields
(they keep their plain link as the no-JavaScript fallback); a project overriding
`listing_list.html` must remove the Sold option from its status choices, carry the enhanced
Clear controls and the complete head-state marker
(its `data-qs-form` selector matching the override's filter form, plus the price, location and
status filter-value attributes) into its override or adopt the shipped template, so Back and
Forward restore the form values with the results.

## URLs

`quickscale apply` mounts the module under `listings/`; the module's paths are:

| URL name | Path | Purpose |
|----------|------|---------|
| `quickscale_listings:listing_list` | `listings/` | Paginated, filterable listing list |
| `quickscale_listings:listing_detail` | `listings/<slug>/` | Listing detail |
| `quickscale_listings:sitemap` | `listings/sitemap.xml` | Sitemap of the listings index and published listings |
| `quickscale_listings:api_publish_listing` | `listings/api/publish/` | Member-role publish endpoint (JSON) |

Filtered and page-2+ list views carry `noindex` and a canonical URL without query state. Each
public view passes a `seo` context object (title, description, canonical URL, Open Graph fields
and optional JSON-LD) to the shared `{% qs_head %}` head tag. Page canonicals, images, JSON-LD
and sitemap locations build through `absolute_public_url`: with `QS_SITE_BASE_URL` set they
share that origin on every host, an absolute CDN image URL stays unchanged, and an empty
setting keeps the request-host URLs. A listing detail page returns 404
for a slug that was never published, 410 Gone for a listing that was published and then made
non-public, and 301 to the current URL for a previously used slug.

A published listing needs a routable slug (letters, numbers, hyphens or underscores): publishing
refuses a listing whose supplied slug and title-derived slug are both unusable, while a draft may
keep a blank slug. Legacy published rows with an unroutable slug are omitted from the list page,
the sitemap and rename redirects until repaired; the admin's "Listings without a routable slug"
filter lists them for slug repair, and unrelated edits to such a row still save.

Project-owned verticals typically override the list, detail and sitemap views with subclasses
that set their own concrete model and mount them under their own paths (for example
`properties/`), as described in
[module-extension.md](../../docs/technical/module-extension.md). Set the sitemap subclass's
`index_url_name` to the project's list route and override the concrete model's
`get_absolute_url()` too, so its page and sitemap entry share one URL.

## Management commands

This module ships no management commands.

## Operations

Inside an existing project, add the module by name and apply it:

```bash
quickscale plan --add listings
quickscale apply
```

Bare `quickscale plan --add` opens the picker instead; select `listings`
there. Selecting listings also selects the required `orgs` and `storage`
modules. Installing listings also installs auth through orgs, so the Auth fresh-database
prerequisite applies: a project that already applied migrations against Django's stock
user model keeps that history only through a reviewed migration-history reconciliation
before adding listings (apply does not convert it, and adopting Auth then can require a
destructive reset); a fresh project embeds Auth before its first migration. For a new project, `quickscale plan myapp` runs the wizard; select
listings in its module picker, then run `quickscale apply` inside the new
project.

`quickscale apply` embeds the module into `modules/listings/`, configures settings and URLs, and
captures the module options in `quickscale.yml`.

A manual installation embeds the orgs baseline first (the orgs baseline:
`quickscale_modules_orgs` with the `quickscale_modules_auth` and
`quickscale_modules_notifications` apps it requires, installed with the complete wiring
`quickscale apply` writes for them and for orgs — `MODULE_SETTINGS_SCHEMA` plus every
declared and projected setting, including every `QS_ORGS_*` setting and the projected
`QS_NOTIFICATIONS_WEBHOOK_SECRET` supplied and valid while notifications is enabled;
Module Conventions rule 3), and the `TenantMiddleware` its models need), then adds
`rest_framework`, `django_filters`, `markdownx`,
`quickscale_modules_storage` (the required module that mounts the shared staff-guarded
Markdownx editor endpoints at `markdownx/`),
`quickscale_ui` (the lockstep `quickscale-ui` package's app, which supplies the `qs_ui` tag
library and partials the listings pages render through), and `quickscale_modules_listings` to
`INSTALLED_APPS`, mounts the module URLs under `listings/`, composes `REST_FRAMEWORK` through the
runtime helper so the shared error handler, core's default throttle classes, and the proxy state
are installed, extends `MODULE_SETTINGS_SCHEMA` with the storage and listings entries and completes
the wiring `quickscale apply` writes for storage and listings (every declared and
projected setting, including the `AWS_*` settings storage declares), and runs the migrations through the schema-role launcher:
`QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate`.
The pages render through the kit's Tailwind component classes, so the project's
`frontend/src/index.css` must import the kit stylesheet
(`frontend/src/quickscaleUi.css`) and Tailwind must scan the module templates (the managed
`frontend/src/quickscaleSources.css` `@source` list).
Pass every module-contributed key — such as this module's
`quickscale_listings_api` throttle rate from `QS_LISTINGS_API_RATE_LIMIT` — as the
helper's contribution; replacing the dict drops them:

```python
from quickscale_core.runtime.settings import compose_rest_framework

REST_FRAMEWORK = compose_rest_framework(
    {
        "DEFAULT_THROTTLE_RATES": {
            "quickscale_listings_api": QS_LISTINGS_API_RATE_LIMIT,
            "quickscale_orgs_invite": QS_ORGS_INVITE_RATE_LIMIT,
            "quickscale_orgs_invite_organization": QS_ORGS_INVITE_RATE_LIMIT,
        },
    },
    use_x_forwarded_for=USE_X_FORWARDED_FOR,
    trusted_proxy_count=TRUSTED_PROXY_COUNT,
)
```

Template customization: all templates extend `quickscale_listings/base.html`.
Override the base at `templates/quickscale_listings/base.html` or individual pages at
`templates/quickscale_listings/<page>.html`. The module renders through the shared
`qs_ui` kit partials and Tailwind layout utilities, so it ships no module stylesheet;
add project-specific styling through the project design layer.

## Extending

### What QuickScale owns

The module package under `modules/listings/` — `AbstractListing`, the concrete `Listing`,
views, URLs, admin, API, templates, and migrations — its manifest options, and the managed
wiring `quickscale apply` writes (`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

A project-owned concrete model subclassing `AbstractListing`, its migrations, views, URLs,
filters, and admin registration; all listing data; `quickscale.yml` values; and project
templates and frontend code.

### Update-safe customizations

Change option values, override the module's templates under `templates/quickscale_listings/`,
and call `create_published_listing_from_payload()` from project-owned code, passing the target
organization explicitly. The concrete model and its routes stay project-owned and are never
rewritten by an update.

### Structured extension points

Create vertical-specific listings by subclassing `AbstractListing` in a project app and running
its own migrations:

```python
from django.db import models

from quickscale_modules_listings.models import AbstractListing


class PropertyListing(AbstractListing):
    """Real estate property listing"""

    bedrooms = models.IntegerField(default=0)
    bathrooms = models.IntegerField(default=0)
    square_feet = models.IntegerField(default=0)

    class Meta(AbstractListing.Meta):
        abstract = False
        verbose_name = "Property Listing"
        verbose_name_plural = "Property Listings"
```

An existing project-owned concrete model needs its own additive migration after this update: the
`slug_history` and `ever_published` fields are inherited from `AbstractListing`, and the module
migration changes only its own `Listing` table. Existing rows need no data backfill: a non-null
`published_at` still identifies a published row, and the first save after the upgrade also sets
`ever_published`.

Ship the FORCE RLS migration through orgs' `apply_force_rls`, classify every non-relational
`*_id` field in `provider_id_classification`, and point project views, URLs, filters, and admin
registration at the concrete model. The
[module extension guide](../../docs/technical/module-extension.md) documents project-owned
tenant models, their provider-ID classification, and the RLS boundary they inherit. The
manifest's `settings` options configure the module, and project overrides under
`templates/quickscale_listings/` are the presentation surface.

### Upgrade expectations

Tier 2 subclassing survives minor updates while the documented contract holds; a change to the
abstract base is called out in the release note. Never edit `modules/listings/`: `quickscale
update` refuses a local edit unless `--allow-local-changes`, and managed wiring is regenerated.

### Development and support

- **Development**: `make MODULE=listings test -- --modules` from the repository root; Ruff and
  MyPy run through the repository's shared configuration.
- **License**: Apache 2.0, see the LICENSE file for details.
- **Support and contributions**: [GitHub Issues](https://github.com/Experto-AI/quickscale/issues),
  the [QuickScale documentation](https://github.com/Experto-AI/quickscale), and CONTRIBUTING.md.
