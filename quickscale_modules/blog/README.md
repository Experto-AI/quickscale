# QuickScale Blog Module

Production-ready blog module for Django projects with Markdown support, featured images,
categories, tags, and optional RSS feeds.

## Overview

- Markdown editing through django-markdownx.
- Rich post model: title, slug, content, excerpt, featured image, and draft/published status.
- Categories and tags for content classification.
- Author profiles with bio and avatar.
- Featured images with generated thumbnails.
- A two-step automation API: upload images over HTTP, then publish Markdown posts with a
  featured-image reference. An import endpoint preserves source identity and dates.
- An RSS feed of the latest 20 published posts with a routable slug when enabled.
- Semantic HTML templates on the shared `qs_ui` kit partials, a content-only prose stylesheet for
  rendered Markdown, and SEO-friendly slugs.
- Tenant-scoped through orgs' `TenantModel`; `orgs` is required alongside `blog`.

Dependencies: Django >= 6.0, djangorestframework >= 3.18.2, django-markdownx >= 4.0.11,
django-vite >= 3.2, Pillow >= 13.0.0,<14.0.0, and the lockstep `quickscale-ui` kit package.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_BLOG_ENABLED` | Mount the module's pages, API, and RSS routes. Off keeps the app, its data, and the admin Markdownx editor (behind a staff check) but serves none of the module's own public URLs. |
| `posts_per_page` | integer | `10` | `QS_BLOG_POSTS_PER_PAGE` | Number of posts per page. |
| `api_rate_limit` | string | `5/hour` | `QS_BLOG_API_RATE_LIMIT` | Throttle rate for the blog API, keyed per authenticated user. Format: `<count>/<period>`. |
| `rss_enabled` | boolean | `true` | `QS_BLOG_RSS_ENABLED` | Enable the RSS route at runtime. |
| `api_upload_max_bytes` | integer | `10485760` | `QS_BLOG_API_UPLOAD_MAX_BYTES` | Maximum accepted media-upload size in bytes. |
| `api_upload_max_width` | integer | `4096` | `QS_BLOG_API_UPLOAD_MAX_WIDTH` | Maximum accepted media-upload image width in pixels. |
| `api_upload_max_height` | integer | `4096` | `QS_BLOG_API_UPLOAD_MAX_HEIGHT` | Maximum accepted media-upload image height in pixels. |
| `api_allowed_image_formats` | list | `["PNG", "JPEG", "WEBP", "GIF"]` | `QS_BLOG_API_ALLOWED_IMAGE_FORMATS` | Image formats accepted by the media-upload API. |

Additional Django settings configure the editor and the shared error shape. The staff-guarded
Markdownx editor mount and its `MARKDOWNX_*` globals belong to the storage module (the one shared
mount, Module Conventions rule 41), so a blog installation declares none of them:

```python
# DRF: the shared contract composition (error shape, core's default throttle
# classes, proxy state) plus the blog API throttle rate, retaining the orgs
# baseline's invitation throttle rates
from quickscale_core.runtime.settings import compose_rest_framework

REST_FRAMEWORK = compose_rest_framework(
    {
        "DEFAULT_THROTTLE_RATES": {
            "quickscale_blog_api": QS_BLOG_API_RATE_LIMIT,
            "quickscale_orgs_invite": QS_ORGS_INVITE_RATE_LIMIT,
            "quickscale_orgs_invite_organization": QS_ORGS_INVITE_RATE_LIMIT,
        },
    },
    use_x_forwarded_for=USE_X_FORWARDED_FOR,
    trusted_proxy_count=TRUSTED_PROXY_COUNT,
)
```

## Public surface

Models: `Post`, `Category`, `Tag`, `AuthorProfile`, and `BlogMediaAsset`, the stored
image-upload asset the automation flow references. `BlogMediaAsset.file` uses
`BlogMediaAssetImageField`, the public field class the module's `0001_initial` migration
names, so its import path is a stability promise. The models are registered in the Django
admin with Markdown editing support.

Module-to-module use goes through `services.py` (Module Conventions rule 4): the publish and
media-upload operations and the `BlogError` base are its declared `__all__` surface, and every
argument after the leading request or payload subject is keyword-only (rule 23).

### Automation API

The two-step automation flow is:

1. Upload each image with `POST blog/api/media/`.
2. Rewrite Markdown image links to the returned URLs.
3. Publish the post with `POST blog/api/publish/`.

All three endpoints accept a session with CSRF and authorize against the destination organization
(System in Solo, the active organization in SaaS). A platform operator or a member with role
`member` or above can write; a `viewer` is refused. The DRF throttle (`quickscale_blog_api`, its
rate from `QS_BLOG_API_RATE_LIMIT`) applies after authentication and permissions. Media upload
accepts `multipart/form-data` with `file` (required), `alt`, and `kind`
(`inline`, `featured`, or `general`), and enforces `QS_BLOG_API_UPLOAD_MAX_BYTES`, the allowed
image formats, `QS_BLOG_API_UPLOAD_MAX_WIDTH`, and `QS_BLOG_API_UPLOAD_MAX_HEIGHT`. Publish accepts
`application/json` with `title` and `content` (required), and optional `excerpt`,
`category_slug`, `tags`, `featured_image_id`, and `featured_image_alt`. The publish response
returns the post `id`, `slug`, `url`, and `status`.

Automation clients sign in with access to the destination organization and send the
session cookie with the CSRF token; the
former bearer-token scheme (`BLOG_API_TOKENS`) is removed.

#### Import dated Markdown

Use `POST blog/api/import/` with `application/json`, one object per post. Send the session
cookie and CSRF token as for publishing. Upload originals through `blog/api/media/` first if
needed. Each request requires `source` (up to 64 characters) and `source_id` (up to 255);
both are trimmed, non-empty, case-sensitive strings. The same pair in the same organization
updates the original row and preserves its author; another organization has a separate identity.

| Field | Contract |
|---|---|
| `title`, `content` | Non-blank strings required on create; title max 200, content is Markdown. |
| `slug` | Optional on create (derived from title). Explicit slugs are at most 200 ASCII letters, digits, hyphens or underscores; an omitted slug on update is retained. A rename records the previous slug. |
| `status` | `draft` or `published`; new posts default to draft. |
| `published_at` | ISO 8601 timestamp in extended date/time form with `Z` or a numeric offset, e.g. `2016-05-04T03:02:01Z`. Stored even on drafts, never scheduled. First publication supplies the current timestamp only when no date is stored. |
| `excerpt` | String up to 500 characters; an empty value generates an excerpt from the Markdown. |
| `category`, `tags` | Category name (max 100) and array of tag names (max 50 each), resolved in the destination organization by exact name or derived slug. One matching row is reused, no match creates it, and two different matches are rejected. `null` clears category; `[]` clears tags. |
| `featured_image_id`, `featured_image_alt` | Positive integer ID of an existing same-org media upload, or `null` to clear the image and alt. A new selection defaults to the upload's alt; an explicit alt string (max 200) overrides it when an image is present. Imports reuse originals without writing thumbnails. |
| `dry_run` | JSON boolean, default `false`. |

Omitted update fields retain their existing values. Unknown fields and invalid values return
the shared validation error; a slug currently owned by another post returns `409 post_conflict`.
A write returns `201` on create or `200` on update, with `id`, `slug`, `url` and `status`.
The URL does not grant draft access. Preview returns `200` with `action` (`create`, `update`,
or `noop`), current `id` or `null`, resulting `slug` and `status`, `changed_fields` (field
names), and `would_create` (`category` name or `null`, plus a `tags` array of names).
Preview is advisory and does not change Blog rows or media. It consumes the same per-user
`quickscale_blog_api` throttle budget as import writes, publish and media upload.

### RSS feed

The default `blog/feed/` route exists only when `QS_BLOG_RSS_ENABLED` is true; it publishes the
latest 20 published posts with a routable slug and full metadata. When `QS_SITE_BASE_URL` is
set, the channel, self and item links carry that origin on every host and item GUIDs follow the
item links, so feed readers may show recent posts once more after the setting is adopted; when
it is empty, the links keep the Sites-row absolutization the framework applies today.

### Sitemap and SEO

The `blog/sitemap.xml` route lists the blog index, category and tag pages, and every published
post with a routable slug. Posts whose slug is blank or otherwise unroutable are omitted from
the index, category and tag pages, sitemap and feed. Categories and tags whose slug is blank
or otherwise unroutable have no public URL, so
they have no sitemap location and render as unlinked text on post cards and detail pages (their
names still appear as feed categories). Publishing requires a
usable slug from the slug field or the title, and the admin post list filters posts without a
routable slug for repair. Each public view passes a `seo` context object (title, description, canonical URL, Open
Graph fields and optional JSON-LD) to the shared `{% qs_head %}` head tag. Pages after the first
carry `noindex` and point their canonical at the page-1 URL. Page canonicals, images, JSON-LD,
sitemap locations and feed links build through `absolute_public_url`: with `QS_SITE_BASE_URL`
set they share that origin on every host, an absolute CDN image URL stays unchanged, an
empty setting keeps the request-host URLs on pages and in sitemaps, and feed links
keep the Sites-row fallback described above; the configured origin does not affect
media-upload response URLs (a configured storage public base keeps naming its host, and the
local-media fallback stays on the request host). A post detail page returns 404 for a
slug that was never published, 410 Gone for a post that was published and then withdrawn, and 301
to the current URL for a slug the post previously used when the current slug is routable; a
previously used slug of a post whose current slug is blank or otherwise unroutable returns
410 until the post is repaired.

## URLs

`quickscale apply` mounts the module at `blog/` (its manifest `url_includes` entry); the
module's routes are:

| URL name | Path | Purpose |
|----------|------|---------|
| `quickscale_blog:post_list` | `blog/` | Paginated post list |
| `quickscale_blog:sitemap` | `blog/sitemap.xml` | Sitemap of the blog index, categories, tags and published posts |
| `quickscale_blog:post_detail` | `blog/post/<slug>/` | Post detail |
| `quickscale_blog:category_list` | `blog/category/<slug>/` | Posts by category |
| `quickscale_blog:tag_list` | `blog/tag/<slug>/` | Posts by tag |
| `quickscale_blog:feed` | `blog/feed/` | RSS feed when `QS_BLOG_RSS_ENABLED` is true |
| `quickscale_blog:api_upload_media` | `blog/api/media/` | Member-role image upload for the automation API |
| `quickscale_blog:api_publish_post` | `blog/api/publish/` | Member-role publish endpoint for Markdown posts |
| `quickscale_blog:api_import_post` | `blog/api/import/` | Member-role date-preserving import and preview |

There are no `/orgs/<slug>/blog/...` paths. The index, detail, taxonomy pages and sitemap
read the System organization for anonymous and signed-in Solo readers. Signed-in SaaS readers
use their active `request.org`, including a retained personal workspace. The RSS feed always
reads the System organization. Solo does not move existing posts from personal organizations,
and those posts are not served on Solo public Blog pages.

The list, category and tag pages are ordinary full pages. Tag links and pagination links are
plain anchors, so with or without JavaScript — and on history back or forward — the reader loads
the complete page for the URL, including the head metadata (title, canonical, description and
robots) that page renders; no blog navigation swaps a content fragment.

## Management commands

This module ships no management commands.

## Operations

Inside an existing project, add the module by name and apply it:

```bash
quickscale plan --add blog
quickscale apply
```

Bare `quickscale plan --add` opens the picker instead; select `blog` there.
Selecting blog also selects the required `orgs` and `storage` modules. Installing blog also
installs auth through orgs, so the Auth fresh-database prerequisite applies: a project that
already applied migrations against Django's stock user model keeps that history only
through a reviewed migration-history reconciliation before adding blog (apply does not
convert it, and adopting Auth then can require a destructive reset); a fresh project
embeds Auth before its first migration. For a new project, `quickscale plan myapp` runs the wizard; select blog in its
module picker, then run `quickscale apply` inside the new project.

`quickscale apply` embeds the module into `modules/blog/`, configures settings and URLs, and
captures the module options in `quickscale.yml`.

The pages render through the kit's `qs_ui` tag library, so the project needs the lockstep
`quickscale-ui` package and `quickscale_ui` in `INSTALLED_APPS`. `quickscale apply` does not wire
the kit app yet: adding both is a current adoption step for a generated project that installs or
upgrades the blog.

A manual installation embeds the orgs baseline first (the orgs baseline: `quickscale_modules_orgs`
with the `quickscale_modules_auth` and `quickscale_modules_notifications` apps it requires,
installed with the complete wiring `quickscale apply` writes for them and for orgs —
`MODULE_SETTINGS_SCHEMA` plus every declared and projected setting, including every
`QS_ORGS_*` setting and the projected `QS_NOTIFICATIONS_WEBHOOK_SECRET` supplied and valid
while notifications is enabled; Module Conventions rule 3),
then adds `rest_framework`, `markdownx`, `quickscale_modules_storage`, `quickscale_ui` (the lockstep
`quickscale-ui` package's app, which supplies the `qs_ui` tag library and partials the blog pages
render through), `django_vite` (the `django-vite` package's app, which serves the post-detail
island entry), and `quickscale_modules_blog` to `INSTALLED_APPS`, adds
`quickscale_modules_orgs.middleware.TenantMiddleware` after the session and authentication
middleware (the blog pages make no htmx requests, so the `django_htmx` and kit
htmx middleware pair is project-wide wiring for projects that use kit htmx surfaces, not a blog
prerequisite), extends `MODULE_SETTINGS_SCHEMA` with the storage and blog entries and completes the
wiring `quickscale apply` writes for storage and blog (every declared and projected
setting, including the `AWS_*` settings storage declares), and sets the required `MEDIA_URL` (non-trivial), `QS_BLOG_RSS_ENABLED`, and `DJANGO_VITE` settings (the
`static/frontend/.vite/manifest.json` manifest and the `frontend` static prefix),
relies on storage's shared staff-guarded Markdownx editor mount, and composes DRF through
`quickscale_core.runtime.settings.compose_rest_framework` (the shared error handler, core's
default throttle classes, the proxy state, and the `quickscale_blog_api` throttle rate shown
under Configuration), mounts the module at `blog/`, and runs the migrations
through the schema-role launcher:
`QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate`.
The pages render through the kit's Tailwind component classes, so the
project's `frontend/src/index.css` must import the kit stylesheet
(`frontend/src/quickscaleUi.css`) and Tailwind must scan the module templates (the managed
`frontend/src/quickscaleSources.css` `@source` list).

The post-detail page now ships an island, so an existing project also completes the island
sequence before it builds and deploys:

1. Compare and adopt the starter `frontend/vite.config.ts` island wiring: import
   `QS_ISLAND_ENTRIES` from `./src/quickscaleIslands`, add the module-island input builder and
   project-island discovery, the plugin that resolves bare imports from `../modules/` through the
   frontend package, and the dev server's `fs.allow` entry for the project root.
2. Copy the starter `frontend/src/islands/_defineIsland.tsx` and `frontend/src/components/kit/`
   (both user-owned after generation), and add the `react`, `react/*`, `react-dom` and
   `react-dom/*` mappings to `frontend/tsconfig.json` so `tsc -b` resolves the runtime
   declarations from a module entry outside `frontend/`.
3. Add `django-vite` to `pyproject.toml`, `django_vite` to `INSTALLED_APPS`, and the
   `DJANGO_VITE` manifest setting above.
4. Run `quickscale apply` (or `quickscale update` when the module is embedded) to write
   `frontend/src/quickscaleIslands.ts` and the shim under `frontend/src/islands/quickscale/`,
   then `pnpm build` so Vite's manifest contains
   `src/islands/quickscale/qs-blog-reading-progress.ts`; run `collectstatic` after the build.
5. Confirm the post-detail page renders `{% vite_react_refresh %}` and `{% vite_asset %}`. A
   deployment whose manifest lacks the shim entry fails the post page with
   `DjangoViteAssetNotFoundError`.

The generated-project contract's `sa391b-island-convention-v2` step and the starter theme README's
"Islands" section carry the same sequence.

```python
urlpatterns = [
    path("blog/", include("quickscale_modules_blog.urls")),
]
```

Creating posts:

- Through the Django admin: create categories and tags, then a post with Markdown content and
  an optional featured image, and set its status to published. In Solo the post add form
  preselects System for staff allowed to select it; an explicit permitted choice wins unless
  VIEW-AS has locked the field. Categories and tags must belong to the post's organization.
- Programmatically: import `Post`, `Category`, and `Tag`; public content uses the System
  organization (`Organization.objects.get_system_org()`), while tenant-scoped content uses
  `request.org` set by `TenantMiddleware`.

Template customization: all templates extend `quickscale_blog/base.html`. Override the
base at `templates/quickscale_blog/base.html` or individual pages at
`templates/quickscale_blog/<page>.html`. The module renders through the shared
`qs_ui` kit partials and Tailwind layout utilities; a content-only
`quickscale_blog/css/prose.css` styles rendered Markdown, so the module ships no page or
component stylesheet. Add project-specific styling through the project design layer.

Troubleshooting:

- **"No such table: quickscale_blog_post"** — run the scoped migration through
  the schema-role launcher:
  `QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate quickscale_blog`
  (see the [Launcher One-Shot Command-Env Contract](https://github.com/Experto-AI/quickscale/blob/main/docs/technical/decisions.md#launcher-one-shot-command-env-contract-launcher-one-shot-command-env-contract)).
- **Markdown not rendering** — the public post detail view supplies `rendered_content`;
  use `{{ rendered_content|safe }}` in a template override instead of applying Markdownx
  to the stored `post.content`. Public post pages support fenced and inline code, quotes,
  lists, tables, links and images without activating authored HTML. Extra Markdownx
  editor extensions do not extend the public rendering grammar.
- **Images not uploading** — check `MEDIA_URL`, `MEDIA_ROOT`, and the development media route.
- **Thumbnails not generating** — ensure Pillow is installed.
- **RSS feed not validating** — ensure posts have `published_at` set and status published.

## Extending

### What QuickScale owns

The module package under `modules/blog/` — models, migrations, admin, views, API, feed,
templates, the content-only prose stylesheet, and the `islands/reading_progress.tsx` example
island — its manifest options, and the managed wiring and island files `quickscale apply`
regenerates (`<package>/settings/modules.py`, `<package>/urls_modules.py`,
`frontend/src/quickscaleIslands.ts`, and the island shims under
`frontend/src/islands/quickscale/`).

### What the project owns

Post, category, tag, and media content; `quickscale.yml` values for the options above; project
template overrides under `templates/`; the project frontend and its automation clients; and all
project-owned apps and data.

### Update-safe customizations

Change option values, override templates under `templates/quickscale_blog/`, and use the
publish/media-upload services from project-owned code. Template overrides survive updates
because QuickScale never rewrites them; they also stop receiving later module fixes to that
template.

The post-detail page is the documented island example: the manifest declares
`qs-blog-reading-progress` with `islands/reading_progress.tsx`, the generator writes its Vite
shim from that declaration, and only the post-detail template renders
`{% qs_island %}` plus `{% vite_react_refresh %}` and `{% vite_asset %}` for it. A project island
follows the same shape: a `.tsx` entry under `frontend/src/islands/` that calls
`defineIsland(tag, Component)` from `@/islands/_defineIsland` and renders the kit React
components from `@/components/kit`.

### Structured extension points

Subclass `Post` (a proxy model works when no extra columns are needed) and register the
subclass in the admin with `MarkdownxModelAdmin`. Subclass
`quickscale_modules_blog.feeds.LatestPostsFeed`, override its `title`, `description`, or
`items()`, and mount it at `blog/feed/` under the `QS_BLOG_RSS_ENABLED` gate.
`BlogMediaAssetImageField`'s import path is a stability promise. The automation API contract is
documented under Public surface. The manifest's `settings` options configure the module, and
project overrides under `templates/quickscale_blog/` are the presentation surface.

### Upgrade expectations

Tier 1 settings, documented services, and template overrides survive normal module updates;
Tier 2 subclassing survives minor updates while the documented contract holds. Never edit
`modules/blog/`: `quickscale update` refuses a local edit unless `--allow-local-changes`, and
managed wiring and island files are regenerated, never hand-edited.

To adopt the import API, update both embedded Blog and Orgs from a clean tree with
`quickscale update`, then redeploy. Apply the appended Blog schema migration through
the schema-role launcher before serving the new code; the migration leaves existing posts
without an external identity.

Projects overriding `templates/quickscale_blog/post_detail.html` must carry the taxonomy
fallback into their copy when they update: reverse the category and tag URLs with
`{% url ... as category_url %}` and `{% url ... as tag_url %}` and render the label name as
unlinked text when the variable is empty, or adopt the shipped template. An override that
still reverses the slug inline fails the whole detail page for a post whose category or tag
has no routable slug.

### Development and support

- **Development**: `make MODULE=blog test -- --modules` from the repository root; Ruff and MyPy
  run through the repository's shared configuration.
- **License**: Apache 2.0, see the LICENSE file for details.
- **Support and contributions**: [GitHub Issues](https://github.com/Experto-AI/quickscale/issues),
  the [QuickScale documentation](https://github.com/Experto-AI/quickscale), and CONTRIBUTING.md.
