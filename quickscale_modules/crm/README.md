# QuickScale CRM Module

A lightweight CRM module for QuickScale projects, providing contact management, company
tracking, and deal pipeline functionality.

## Overview

- **7 core models**: Tag, Company, Contact, Stage, Deal, ContactNote, DealNote.
- **RESTful API**: session-authenticated CRUD operations authorized by organization role
  (minimum `viewer` to read, `member` to write) with Django REST Framework.
- **Deal pipeline**: configurable stages with probability tracking.
- **Bulk operations**: update multiple deals at once.
- **Django admin**: full admin interface with inlines.
- **Filtering and search**: built-in filtering for all endpoints.
- Tenant-scoped through orgs' `TenantModel`; `orgs` is required alongside `crm`, so each
  organization sees only its own data.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_CRM_ENABLED` | Mount the module's dashboard and API. Off keeps the app and its data installed but serves none of its URLs. |
| `api_enabled` | boolean | `false` | `QS_CRM_API_ENABLED` | Enable REST API endpoints at `crm/api/`. |
| `deals_per_page` | integer | `25` | `QS_CRM_DEALS_PER_PAGE` | Number of deals per page in list views. |
| `contacts_per_page` | integer | `50` | `QS_CRM_CONTACTS_PER_PAGE` | Number of contacts per page in list views. |
| `tags_per_page` | integer | `50` | `QS_CRM_TAGS_PER_PAGE` | Number of tags per page in the tag list API. |
| `companies_per_page` | integer | `50` | `QS_CRM_COMPANIES_PER_PAGE` | Number of companies per page in the company list API. |
| `stages_per_page` | integer | `50` | `QS_CRM_STAGES_PER_PAGE` | Number of pipeline stages per page in the stage list API. |
| `contact_notes_per_page` | integer | `50` | `QS_CRM_CONTACT_NOTES_PER_PAGE` | Number of contact notes per page in the contact note list APIs. |
| `deal_notes_per_page` | integer | `50` | `QS_CRM_DEAL_NOTES_PER_PAGE` | Number of deal notes per page in the deal note list APIs. |

## Public surface

Models: `Tag`, `Company`, `Contact`, `Stage`, `Deal`, `ContactNote`, and `DealNote`.

- `Tag` provides simple tagging for contacts and deals with a name, unique per organization.
- `Company` holds company records with a name and optional industry and website.
- `Contact` holds first name, last name, email, optional phone and job title, a status
  (`new`, `contacted`, `in_discussion`, `pending_response`, `inactive`), a required company
  association, multiple tags, and a `last_contacted_at` timestamp that advances
  automatically when a contact note is created; it only moves forward, so a
  delayed earlier note cannot overwrite a newer interaction time.
- `Stage` is a pipeline stage with a name and order for sequencing. Terminal won/lost
  semantics are tracked internally and are not part of the public config surface.
- `Deal` holds a title, a required contact association, an optional amount, a required stage,
  an optional expected close date, a probability (default 50), an optional owner, and tags;
  the company is derived from the contact.
- `ContactNote` and `DealNote` attach notes to contacts or deals with `created_by` tracking.

The module's `services.py` is the service surface behind the API: it owns CRM writes, the
organization-scoped rules behind validation and display fields, and the bulk deal transitions;
the serializers validate input and render its results. A contact or deal update writes only the
fields the request submits, so a stale edit cannot revert a newer note time or a bulk stage move,
and deleting a stage that still holds deals answers `409`.

Terminal won/lost stages are managed internally through hidden stage semantics. Stage CRUD
stays editable through the admin and API, and the bulk `mark-won` / `mark-lost` actions
recreate canonical terminal rows if older data snapshots no longer have a semantic terminal
stage.

### API

All member-authenticated API endpoints are available under `crm/api/` when
`QS_CRM_API_ENABLED` is `true` (route names are snake_case under
`quickscale_crm:`):

| Endpoint | Methods | Description |
|----------|---------|-------------|
| `crm/api/` | GET | API root with CRM endpoint links (viewer role) |
| `crm/api/stats/` | GET | Organization totals for the stat cards (viewer role) |
| `crm/api/tags/` | GET, POST | List/create tags |
| `crm/api/tags/{id}/` | GET, PUT, PATCH, DELETE | Tag detail |
| `crm/api/companies/` | GET, POST | List/create companies |
| `crm/api/companies/{id}/` | GET, PUT, PATCH, DELETE | Company detail |
| `crm/api/contacts/` | GET, POST | List/create contacts |
| `crm/api/contacts/{id}/` | GET, PUT, PATCH, DELETE | Contact detail |
| `crm/api/contacts/{id}/notes/` | GET, POST | List/create contact notes |
| `crm/api/stages/` | GET, POST | List/create stages |
| `crm/api/stages/{id}/` | GET, PUT, PATCH, DELETE | Stage detail |
| `crm/api/deals/` | GET, POST | List/create deals |
| `crm/api/deals/{id}/` | GET, PUT, PATCH, DELETE | Deal detail |
| `crm/api/deals/{id}/notes/` | GET, POST | List/create deal notes |
| `crm/api/deals/bulk-update-stage/` | POST | Bulk update deal stages |
| `crm/api/deals/mark-won/` | POST | Mark deals as won |
| `crm/api/deals/mark-lost/` | POST | Mark deals as lost |
| `crm/api/contact-notes/` | GET, POST | List/create contact notes |
| `crm/api/contact-notes/{id}/` | GET, PUT, PATCH, DELETE | Contact note detail |
| `crm/api/deal-notes/` | GET, POST | List/create deal notes |
| `crm/api/deal-notes/{id}/` | GET, PUT, PATCH, DELETE | Deal note detail |

All CRM API endpoints, including standalone note routes, nested note actions, and deal bulk
actions, use session authentication and authorize by the active organization's role: reads
(list, retrieve, and note lists) require the `viewer` role, writes (create, update, delete,
bulk actions, and note creation) require the `member` role, and an authenticated caller below
the minimum is refused. The HTML dashboard at `crm/dashboard/` requires the `viewer` role:
anonymous users are redirected to
the configured login entry, an authenticated caller below `viewer` receives `403`, and a
`viewer` can view the dashboard regardless of the `QS_CRM_API_ENABLED` toggle. When
`QS_CRM_API_ENABLED` is `false`, the
`crm/api/` routes remain hidden and return `404`.

The list endpoints keep rule 9's bare-list shape — a page is the whole response body. The Django
dashboard computes its own totals; API clients can use `crm/api/stats/`, which answers
`{"contacts": <int>, "companies": <int>, "deals": <int>, "tags": <int>}` for the active
organization, counting every row of each resource in that organization.

Filtering:

- Contacts by `status`, `company`, and `tags`.
- Deals by `stage`, `owner`, `tags`, and `contact__company`.

Search:

- Contacts on `first_name`, `last_name`, `email`, and `company__name`.
- Deals on `title`, `contact__first_name`, and `contact__last_name`.

## URLs

`quickscale apply` mounts the module at `crm/` (its manifest `url_includes` entry); the
module's paths are:

| URL name | Path | View |
|----------|------|------|
| `quickscale_crm:dashboard` | `crm/dashboard/` | CRM dashboard (viewer role) |
| `quickscale_crm:api_root` | `crm/api/` | API root with endpoint links (viewer role) |
| `quickscale_crm:stats` | `crm/api/stats/` | Organization totals for the stat cards (viewer role) |
| `quickscale_crm:tag_list`, `quickscale_crm:tag_detail` | `crm/api/tags/` and `crm/api/tags/<id>/` | Tag API |
| `quickscale_crm:company_list`, `quickscale_crm:company_detail` | `crm/api/companies/` and detail | Company API |
| `quickscale_crm:contact_list`, `quickscale_crm:contact_detail`, `quickscale_crm:contact_notes` | `crm/api/contacts/`, detail, and `crm/api/contacts/<id>/notes/` | Contact API |
| `quickscale_crm:stage_list`, `quickscale_crm:stage_detail` | `crm/api/stages/` and detail | Stage API |
| `quickscale_crm:deal_list`, `quickscale_crm:deal_detail`, `quickscale_crm:deal_notes` | `crm/api/deals/`, detail, and `crm/api/deals/<id>/notes/` | Deal API |
| `quickscale_crm:deal_bulk_update_stage`, `quickscale_crm:deal_mark_won`, `quickscale_crm:deal_mark_lost` | `crm/api/deals/bulk-update-stage/`, `mark-won/`, `mark-lost/` | Deal bulk actions |
| `quickscale_crm:contact_note_list`, `quickscale_crm:contact_note_detail` | `crm/api/contact-notes/` and detail | Standalone contact-note API |
| `quickscale_crm:deal_note_list`, `quickscale_crm:deal_note_detail` | `crm/api/deal-notes/` and detail | Standalone deal-note API |

## Management commands

This module ships no management commands.

## Operations

Add the module through QuickScale:

```bash
quickscale plan --add crm
quickscale apply
```

Bare `quickscale plan --add` opens the picker instead; select `crm` there.
Selecting crm also selects the required `orgs` module. Installing crm also installs auth
through orgs, so the Auth fresh-database prerequisite applies: a project that already
applied migrations against Django's stock user model keeps that history only through a
reviewed migration-history reconciliation before adding crm (apply does not convert it,
and adopting Auth then can require a destructive reset); a fresh project embeds Auth
before its first migration.

A manual installation requires an already configured orgs baseline first:
`quickscale_modules_orgs` installed with the `quickscale_modules_auth` and
`quickscale_modules_notifications` apps it requires, installed with the complete wiring
`quickscale apply` writes for them and for orgs — `MODULE_SETTINGS_SCHEMA` plus every
declared and projected setting, including every `QS_ORGS_*` setting and the projected
`QS_NOTIFICATIONS_WEBHOOK_SECRET` supplied and valid while notifications is enabled;
Module Conventions rule 3 — together with its `TenantMiddleware` and its `orgs/` mount.
On top of that baseline it adds
`rest_framework`, `django_filters`, `quickscale_ui` (the lockstep `quickscale-ui`
package's app, which supplies the
`qs_ui` tag library and partials the dashboard renders through), and
`quickscale_modules_crm` to `INSTALLED_APPS`, extends `MODULE_SETTINGS_SCHEMA` with the
crm entries and supplies every declared `QS_CRM_*` setting, mounts the module's URLs, and runs
the migrations through the schema-role launcher:
`QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate`.
The API and dashboard are subject to the active-organization behavior of orgs'
`TenantMiddleware`: a user without a selected organization is redirected to the org
selector before the dashboard or API runs.

## Extending

### What QuickScale owns

The module package under `modules/crm/` — models, migrations, admin, API viewsets,
serializers, filters, and the dashboard — its manifest options, and the managed wiring
`quickscale apply` writes (`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

CRM records and organization data, `quickscale.yml` values for the options above, project
frontend code consuming the API, and any project-owned views, templates, or apps.

### Update-safe customizations

Change option values, consume the documented `crm/api/` contract, and override project
templates or frontend files; QuickScale never rewrites user-owned files. Project-owned
subclasses of the module's viewsets, serializers, or filters live in the project and are
registered from project URLs or admin code.

### Structured extension points

The module's admin, API viewsets, serializers, and filters are the documented base classes to
subclass, and the tenant behavior comes from orgs' `TenantModel` and `TenantModelAdmin`. The
`crm/api/stats/` totals contract and the snake_case route names are stable API surface; the
terminal stage semantics stay internal. The manifest's `settings` options configure the module,
and project overrides under `templates/quickscale_crm/` are the presentation surface.

### Upgrade expectations

Tier 1 settings and API contracts survive normal module updates; Tier 2 subclasses of the
module's documented bases survive minor updates while their contract is documented. Never edit
`modules/crm/`: `quickscale update` refuses a local edit unless `--allow-local-changes`, and
managed wiring is regenerated.

### Development and support

- Development from the maintainer repository:

  ```bash
  make MODULE=crm test -- --modules
  poetry run ruff check quickscale_modules/crm/
  poetry run mypy quickscale_modules/crm/src/
  ```

- Licensed under the Apache 2.0 License; see the main QuickScale project for details.
