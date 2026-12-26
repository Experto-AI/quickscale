# QuickScale Forms Module

Generic, customizable form builder module for QuickScale Django projects. It lets you define,
render, and manage any kind of form (contact, feedback, support, newsletter) through a
data-driven admin interface — no code changes required to add or modify forms.

## Overview

- Data-driven forms: forms, fields, and validation live in the database and are managed in the
  Django admin.
- Four built-in presets (`contact`, `newsletter`, `feedback`, `support`) are created by the
  initial migration.
- A public schema and submit API, and a member-role submission-management API.
- Honeypot spam protection, an optional signed time token, and per-IP rate limiting.
- Tenant-scoped: submissions belong to an organization through orgs' `TenantModel`; `orgs`
  is required alongside `forms`.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_FORMS_ENABLED` | Mount the module's pages and APIs. Off keeps the app and its data installed, serves none of its URLs, and stops the scheduled retention command. |
| `submissions_per_page` | integer | `25` | `QS_FORMS_SUBMISSIONS_PER_PAGE` | Number of submissions shown per page in the admin submissions API. |
| `per_page` | integer | `25` | `QS_FORMS_PER_PAGE` | Number of forms per page in the admin form list API. |
| `spam_protection_enabled` | boolean | `true` | `QS_FORMS_SPAM_PROTECTION_ENABLED` | Enable honeypot spam protection globally for forms that also keep their per-form flag enabled. |
| `signed_time_token_enabled` | boolean | `false` | `QS_FORMS_SIGNED_TIME_TOKEN_ENABLED` | Enable signed time-token spam screening globally for forms that also keep their per-form flag enabled. |
| `signed_time_token_min_age_seconds` | integer | `3` | `QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS` | Minimum age in seconds a signed time token must reach; younger submissions are stored as spam. |
| `signed_time_token_max_age_seconds` | integer | `3600` | `QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS` | Maximum age in seconds a signed time token may reach; older submissions are stored as spam. It must be higher than the minimum age. |
| `rate_limit` | string | `5/hour` | `QS_FORMS_RATE_LIMIT` | Throttle rate for form submissions, per IP. Format: `<count>/<period>`. |
| `retention_days` | integer | `365` | `QS_FORMS_RETENTION_DAYS` | Default days assigned to newly created forms before anonymization (`0` = keep forever); existing forms keep their stored value. |
| `api_enabled` | boolean | `false` | `QS_FORMS_API_ENABLED` | Enable REST API endpoints for organization submission management. |

A manual installation must set these settings explicitly; generated projects have them rendered
by `quickscale apply`. The public schema and submit endpoints are opt-in with
`QS_FORMS_API_ENABLED`; the server-rendered form page calls the same service directly and keeps
working while the JSON adapters are off.

## Public surface

### Page metadata

The server-rendered form page is classified public through the kit's page metadata
policy (`{% qs_page_metadata %}`): an active form's page supplies a metadata object
built from the form's title and description with the canonical built through
`absolute_public_url` from the request path, so the project shell renders its title and
canonical link — and its description when the form carries one — with no robots noindex
tag. The canonical uses the request path only, on the configured `QS_SITE_BASE_URL`
origin when that setting is set and on the request host when it is not, so a query
string — including the submission-confirmation receipt — never enters it. A form's title is part of that metadata and must be nonempty after trimming:
Django model validation accepts a whitespace-only title, and a database row can carry
an empty one, so seeders must supply a title that is nonempty after trimming —
otherwise the page fails at render instead of emitting an untitled public page. A
missing, inactive or slugless form answers 404
and emits no canonical. The metadata renders through the project
shell's metadata hook and head branch; a custom shell without that branch keeps the
page's title block but emits no canonical metadata.

### Submission confirmation

The server-rendered form page redirects after a valid POST. A configured `redirect_url` takes
precedence; otherwise following the redirect in the same browser shows the configured
`success_message` and explains that the submission was saved and no further action is needed,
as long as the short-lived confirmation cookie is still valid.
Refreshing the page does not resend the form. The optional notification email goes to the form's
configured recipients, not to the submitter.

In a template override, use `submission_saved` and `success_message` for that confirmation.
The confirmation uses a short-lived cookie, not submitted field values; those values remain
available when the POST re-renders validation errors.

### API

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `forms/api/{slug}/` | Public | Fetch form schema |
| `POST` | `forms/api/{slug}/submit/` | Public | Submit form data |
| `GET` | `forms/api/admin/forms/` | Viewer+ | List forms with submission counts |
| `GET` | `forms/api/admin/forms/{id}/submissions/` | Viewer+ | List submissions |
| `GET/PATCH` | `forms/api/admin/forms/{id}/submissions/{sub_id}/` | Viewer+ / Member+ | Submission detail (GET) and update (PATCH) |
| `GET` | `forms/api/admin/forms/{id}/submissions/export/` | Viewer+ | Download CSV |

Every error answers the shared `{"error": {"code", "message", "fields"}}` shape (`fields` only
for validation errors), produced by `quickscale_core.runtime.conventions.exception_handler` —
the handler `quickscale apply` installs in `REST_FRAMEWORK`; a manual installation must install
it the same way (see Operations). Submission lists accept `status`, `is_spam`, and ISO-date
`submitted_at__date__gte` / `submitted_at__date__lte` query filters; a malformed date answers a
shaped `400`.

Forms emits the `quickscale_forms_submitted` analytics event for each accepted submission the
analytics policy allows, through analytics' generic `capture_event` — with staff exclusion
configured, an excluded staff submitter's accepted submission captures nothing; see
[analytics Configuration](../analytics/README.md#configuration) for the policy. `analytics` is
declared in `required_modules` and the capture path asks its `is_enabled()` directly, so a
disabled analytics module registers no
emission. The module's public service surface (`services.py`) names that event.

The module's `services.py` is the service surface behind the pages and API: it owns public-form
resolution, the submission write flow (spam screening, field-value snapshots, notification and
analytics), the organization-scoped admin read boundary, the submission update, and the CSV
export rules; views validate the request shape and render its results.

### Built-in form presets

| Slug | Fields |
|------|--------|
| `contact` | full_name, email, company (optional), subject, project_context |
| `newsletter` | full_name, email |
| `feedback` | full_name (optional), email (optional), rating (1–5), message |
| `support` | full_name, email, subject, priority (low/medium/high), description |

### Submission field rules

Every field stores one scalar string. Choice fields (select, radio, and checkbox fields with
declared options) offer exclusive selection — an option-backed checkbox renders as a radio
group — and a submission carrying several values for one field is rejected with a field error
on both the form page and the JSON API instead of silently keeping the first or last value.
The exception is a checkbox without options: the shipped boolean control's checked-plus-hidden
pair still submits the literal `"true"`/`"false"` strings.

Number, date, and URL fields are type-checked by the shared submission service rather than
only by browser controls; a number field's `validation_rules` may also declare numeric
`min`/`max` bounds. An invalid value is rejected with a field error and nothing is stored.
Stored values remain the submitted strings, and an empty value on an optional field stays
valid. Telephone fields have no intrinsic format check. The stock page renders number
inputs with `step="any"`, so a fractional answer the service accepts also submits in a
browser; a project overriding `templates/quickscale_forms/form_page.html` carries the
same `step="any"` on its number input (for example `{% qs_input ... step="any" %}` for a
number row), or fractions keep failing browser validation there.

#### Answerable field definitions

An active required field must admit an answer. A select or radio field needs at least one
option with a non-blank `value` — the admin inline edits `options` as a JSON list like
`[{"value": "low", "label": "Low"}]` — and a checkbox that declares option values needs
the same. Model validation refuses those definitions without a usable option, and the
stock editor refuses them too, so a respondent never faces a choice with nothing to
choose. Drafts (inactive fields), optional fields, and a checkbox with no declared option
values stay accepted: the optionless checkbox is the boolean control, whose unchecked
`false` is a valid answer.

A hidden field renders with an empty value on the stock page, and the stock editor offers
no value source for it, so the stock editor refuses to create an active required hidden
field or newly make one active and required. Optional and draft hidden fields stay
editable there. A host that supplies the value —
through a template override that renders the hidden input with its value, or through the
submit API — defines the field through that surface instead; model validation and the
submission service accept a required hidden field's supplied value as an ordinary field.

Existing definitions written before this rule keep loading and their stored submissions
stay readable; saving one again runs the same validation and refuses until it is repaired.
Detect the affected fields once per organization scope (an unscoped query does not see
other organizations' rows under row-level security):

```python
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization
from quickscale_modules_forms.models import FormField

def usable(field):
    if not isinstance(field.options, list):
        return False
    return any(
        isinstance(option, dict)
        and "value" in option
        and option["value"] is not None
        and str(option["value"]).strip()
        for option in field.options
    )

def declares_values(field):
    return isinstance(field.options, list) and any(
        isinstance(option, dict) and "value" in option for option in field.options
    )

for org in Organization.objects.all():
    with org_scope(org):
        choices = FormField.objects.filter(
            is_active=True, required=True, field_type__in=["select", "radio", "checkbox"]
        )
        for field in choices:
            if field.field_type == "checkbox" and not declares_values(field):
                continue  # the optionless boolean checkbox admits false
            if not usable(field):
                print(org.slug, field.form.slug, field.label, field.options)
        hidden = FormField.objects.filter(
            is_active=True, required=True, field_type="hidden"
        )
        for field in hidden:
            print(org.slug, field.form.slug, field.label, "active required hidden")
```

Run the detection before updating the embedded module; it needs no options editor. After
redeploying the update, make the repairs in the deployed admin, whose updated inline
edits options against this database: add at least one option with a non-blank value, or
make the field optional or inactive. For an active required hidden field, make it optional
or inactive in the stock editor, or keep it for a host surface that supplies its value.
Leave an already-active required hidden row unchanged in the inline while repairing other
fields on the same form: the editor refuses only creating such a field, newly making one
active and required, or renaming one while it stays active and required, so the unchanged
host-supplied row saves with the repaired fields. Rename such a field only together with
its host client through the host-owned path (the model or a shell), never in the inline
alone.
Stored submissions keep their snapshot names and values; nothing is rewritten. A project
overriding `form_page.html` makes the number-step carry described under Submission field
rules above in its checkout before deploying; only the field-row repairs happen after
the deploy, in the deployed admin.

### Spam protection

When both the global `QS_FORMS_SPAM_PROTECTION_ENABLED` setting and a form's `spam_protection_enabled`
flag are true, the public schema includes a honeypot field (`_hp_name`) and submission
handling treats a populated value as spam while still returning success — preventing bot
enumeration. If either switch is off, `_hp_name` is ignored. The name is reserved: a field
cannot be configured with the internal name `_hp_name`, because submission handling reads the
same key as the honeypot. A form defined before the reservation keeps its stored values
readable; rename such a field to any other internal name (in the admin, unless the row is
active, required and hidden — that row renames only through the host-owned path, together
with its host client) — past submissions keep their snapshot name and stored strings,
and new submissions then store under the new name instead of being read as honeypot spam. Rate limiting
(the scoped throttle with `QS_FORMS_RATE_LIMIT`, keyed by client IP)
adds a second layer of protection.

A field configured with the reserved name before the reservation existed keeps loading, and
the admin refuses to save its form while the name is still in use.

### Signed time token

When both the global `QS_FORMS_SIGNED_TIME_TOKEN_ENABLED` setting and a form's
`signed_time_token_enabled` flag are true, the public schema carries a `time_token`
and the server-rendered page carries the same token in a hidden `_time_token`
input. The token is signed with `django.core.signing`, salted with the form and
its organization, and carries its issue time. Submission handling accepts a
submission with the token enabled only when the returned `_time_token` verifies
for that form and its age is at least `QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS`
(default 3) and at most `QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS` (default
3600) seconds. A missing, forged, other-form, too-young, or too-old token stores
the submission with `is_spam=True` and answers the normal success response
without a notification status, the same response a filled honeypot gets. If
either switch is off, the token is neither issued nor checked and `_time_token`
is ignored as a token (a field configured with that name before the
reservation still stores its answer). The name is reserved like `_hp_name`: a configured field cannot use
it. A field configured with that name before the reservation keeps loading;
rename it to any other internal name so its answers store under the new
name — in the admin, unless the row is active, required and hidden, in which case rename
it only through the host-owned path together with its host client. Before enabling
screening, run that detection for this name
explicitly — once per organization scope, `FormField.objects.filter(name="_time_token")`
with `org_scope(org)` active — and rename every hit first (by the route its row shape
allows): while screening is
on, a configured answer under that name is read as the token, so legitimate
submissions to that form are stored as spam behind the normal success
response until it is renamed. Past submissions keep their snapshot name and
stored strings. Replaying one valid token many times within its lifetime is not
prevented here; the submission throttle bounds it.

A site-owned frontend that posts to the submit API fetches the token from the
schema when the form renders, keeps it, and sends it back on submit. The two
phases stay separate: the submit happens at least
`QS_FORMS_SIGNED_TIME_TOKEN_MIN_AGE_SECONDS` (default 3) seconds after the
fetch — a human filling the form takes longer than that — and within
`QS_FORMS_SIGNED_TIME_TOKEN_MAX_AGE_SECONDS` (default 3600) seconds, so a
token fetched earlier is refetched when it has gone stale:

```javascript
// On render: fetch the schema once and keep its token with the form state.
const schema = await (await fetch(`/forms/api/${slug}/`)).json();
const timeToken = schema.time_token;

// On submit: send the kept token back with the form fields.
const body = { _time_token: timeToken /*, ...form fields */ };
await fetch(`/forms/api/${slug}/submit/`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
```

The fetch needs the opt-in JSON surface (`QS_FORMS_API_ENABLED`) that also
serves the submit; the server-rendered page needs no site code.

**Owner-reviewed remediation** (approved by the QuickScale Forms maintainer for this change,
2026-12-13): detect colliding fields for every organization before upgrading the embedded
module, and rename each one found. The snippet below is the honeypot collision
check; run the same scoped check with `name="_time_token"` for the signed time
token before enabling screening, as described under Signed time token above. An unscoped query does not establish visibility: row-level
security hides other organizations' fields from the restricted runtime role, so run the
detection once per organization scope in the project shell:

```python
from quickscale_modules_orgs.current_org import org_scope
from quickscale_modules_orgs.models import Organization
from quickscale_modules_forms.models import FormField

for org in Organization.objects.all():
    with org_scope(org):
        hits = list(
            FormField.objects.filter(name="_hp_name").values("form__slug", "label")
        )
        if hits:
            print(org.slug, hits)
```

A non-empty result blocks the upgrade until those fields are renamed. The remediation is a
rename, with no data-rewriting step alongside it:

1. Change that field's internal name to any other slug and save the form; the label
   shown to visitors can stay the same. Use the admin for this rename unless the row is
   active, required and hidden: such a row renames only through the host-owned path,
   together with its host client, because the inline refuses that rename.
2. Stored submissions keep their snapshot field name and stored strings; nothing is rewritten.
3. Submit the form once and confirm the renamed field's answer is stored on a non-spam
   submission.

Until a colliding field is renamed, submissions to that form keep the older behavior: the
JSON endpoint reads a populated `_hp_name` value as honeypot spam, and the form page's own
honeypot input hides the configured field's answer. Only forms that use the reserved name are
affected.

### Email notifications

Set `notify_emails` on a `Form` to receive an email on every legitimate (non-spam) submission.
The message is dispatched through the notifications module's `send_notification` service
(tagged `forms`, workflow `form-submission`) under the module-owned
`quickscale_forms.submission` template key, declared through notifications'
`notification_templates` capability with the bodies under
`templates/quickscale_forms/email/`, so delivery is tracked; the module declares
`notifications` in `required_modules` and carries no fallback sender. The send runs only after
the submission commits, so a rolled-back submission sends nothing; delivery failures are logged
and never block submission processing, and a skipped send (notifications disabled or no
recipients) reports a non-`queued` notification status; a spam submission (a filled honeypot
or an invalid signed time token) returns no status at all.

The email goes only to the recipients configured on that form; the submitter receives no
confirmation email. Its copy names its purpose and recipient role and never lists the recipient
addresses.

The public submit response's `notification_status` describes this best-effort send workflow and
carries no promise of delivery. `queued` means the send to the form's configured recipients was
scheduled after the submission committed (a raised sender error or a persisted provider failure
is logged for operators and does not change the value); `no_recipients` means the form names
none; `skipped` means the notifications module is switched off; and `enqueue_error` means the
send could not be prepared. The spam response omits the field; the notification helper
reports `skipped_spam` for a submission already flagged as spam, and the public payload never
carries that value.

### Access model

Admin access (`forms/api/admin/forms/*`) authorizes by the active organization's role; an active
organization selection is required for a regular member to see any data. Reads (list, retrieve,
export) require the `viewer` role and writes (`PATCH`) require the `member` role.

| Role | Org context | Behavior |
|------|-------------|----------|
| Superuser | After org selection | Cross-tenant SELECT via `operator_access` (audited). All `GET`/list operations run inside `operator_access`, which is gated to superusers and logged at `INFO` level. `PATCH` saves inside the target submission's `org_scope`. Without an active org selected, the middleware redirects to `/orgs/`; a direct superuser call with no org context still reaches this audited operator path (`200`). |
| Organization member | Active org selected | Data is scoped via RLS to the request's active organization; only records belonging to that org are visible. Reads need `viewer` or above; writes need `member` or above; a caller below the action's minimum is refused (`403`). |
| Organization member | None | Fail-closed: `TenantMiddleware` redirects to `/orgs/` before view execution (302). A non-superuser view-unit call without org context is refused by the permission (`403`). No data is leaked. |
| Anonymous | N/A | The enabled admin API returns `401 Unauthorized` with the shared `WWW-Authenticate: Session` challenge. Sign in before retrying. |

When `QS_FORMS_API_ENABLED` is false, admin and public API requests that reach the Forms views
return `404 Not Found`. Middleware can respond first, for example by redirecting a signed-in
member without a selected organization as described above. The server-rendered form page keeps
working.

## URLs

`quickscale apply` mounts the module at `forms/` (its manifest `url_includes` entry); the
module's paths are:

| URL name | Path | View |
|----------|------|------|
| `quickscale_forms:form_list` | `forms/` | No page: the slugless route returns 404 |
| `quickscale_forms:form_page` | `forms/<slug>/` | Public server-rendered form page |
| `quickscale_forms:form_schema` | `forms/api/<slug>/` | Public form schema (opt-in API) |
| `quickscale_forms:form_submit` | `forms/api/<slug>/submit/` | Public submission endpoint (opt-in API) |
| `quickscale_forms:admin_form_list` | `forms/api/admin/forms/` | Viewer-role form list |
| `quickscale_forms:admin_submission_list` | `forms/api/admin/forms/<pk>/submissions/` | Viewer-role submission list |
| `quickscale_forms:admin_submission_detail` | `forms/api/admin/forms/<pk>/submissions/<sub_pk>/` | Viewer-role GET / member-role PATCH submission detail |
| `quickscale_forms:admin_submission_export` | `forms/api/admin/forms/<pk>/submissions/export/` | Viewer-role CSV export |

## Management commands

- `quickscale_forms_seed_presets` — creates the four built-in form presets. Idempotent and safe
  to run multiple times.
- `quickscale_forms_anonymize_submissions` — nulls `ip_address` and clears `user_agent` for
  submissions older than each form's `data_retention_days`; a GDPR compliance helper. `--trigger`
  defaults to `manual`; a `scheduled` run refuses while the module is switched off. `--dry-run`
  reports the submissions that would be anonymized without changing them.

## Operations

Add the module through QuickScale:

```bash
quickscale plan --add --configure-modules
quickscale apply
```

Select `forms` at the picker. Installing forms also installs auth through orgs, so the
Auth fresh-database prerequisite applies: a project that already applied migrations
against Django's stock user model keeps that history only through a reviewed
migration-history reconciliation before adding forms (apply does not convert it, and
adopting Auth then can require a destructive reset); a fresh project embeds Auth before
its first migration. Forms requires the analytics module, enabled with a
configured host. When the configurator prompts for it, supply
`modules.analytics.posthog_host` (for example `https://eu.i.posthog.com`). If
`quickscale.yml` already has an analytics block without `posthog_host` (or with
analytics disabled), enable it and add the host there first: `quickscale plan`
validates the existing configuration before configuring and refuses a hostless or
disabled block before any prompt opens. Analytics cannot be disabled while Forms
is installed.

A manual installation requires an already configured orgs baseline first:
`quickscale_modules_orgs` installed with the `quickscale_modules_auth` and
`quickscale_modules_notifications` apps it requires, installed with the complete wiring
`quickscale apply` writes for them and for orgs — `MODULE_SETTINGS_SCHEMA` plus every
declared and projected setting, including every `QS_ORGS_*` setting and the projected
`QS_NOTIFICATIONS_WEBHOOK_SECRET` supplied and valid while notifications is enabled;
Module Conventions rule 3 — together with its middleware and its `orgs/` mount.
On top of that baseline it adds
`rest_framework`,
`django_filters` and `quickscale_modules_analytics` (forms requires analytics alongside
the baseline's orgs and notifications), `quickscale_ui`
(the lockstep `quickscale-ui` package's app, which supplies the
`qs_ui` tag library and partials the public form page renders through), and
`quickscale_modules_forms` to `INSTALLED_APPS`, extends `MODULE_SETTINGS_SCHEMA` with the
analytics and forms entries and completes the wiring `quickscale apply` writes for both
(every declared and projected setting, including the projected `QS_ANALYTICS_POSTHOG_API_KEY`), and defines their declared settings (including
`QS_FORMS_*`, `QS_ANALYTICS_*`, and `QS_NOTIFICATIONS_*`), mounts the module's URLs,
composes `REST_FRAMEWORK` through `quickscale_core.runtime.settings.compose_rest_framework`
(the shared error handler and core's default throttle classes) with the
`quickscale_forms_submit` rate from `QS_FORMS_RATE_LIMIT` contributed under
`DEFAULT_THROTTLE_RATES` alongside every baseline-contributed throttle rate, and runs the migrations through the schema-role launcher:
`QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate`. A fresh
`migrate` on a clean database creates the four built-in presets as part of the initial data
migration — no separate seed step is needed on first install. Run
`python manage.py quickscale_forms_seed_presets` to re-create a preset that was manually
deleted or to recover presets in an older database that was not created by the current squashed
migration.

New `Form` rows created after migrations complete — including those created by a manual
`quickscale_forms_seed_presets` run — inherit `QS_FORMS_RETENTION_DAYS` when
`data_retention_days` is omitted. Fresh-install preset rows created by the initial seed
migration hardcode the historical 365-day default and do not inherit the runtime setting.
Existing forms always keep their stored per-row retention window regardless of how they were
created.

Schedule `python manage.py quickscale_forms_anonymize_submissions --trigger scheduled`
periodically — daily is a reasonable interval — through your cron or platform scheduler; the
module ships no scheduler, a scheduled run refuses while the module is switched off, and
anonymization runs only when the command is invoked.

## Extending

### What QuickScale owns

The module package under `modules/forms/` — models, migrations, admin, public and admin APIs,
the retention command, and its templates — its manifest options and derived settings, and the
managed wiring `quickscale apply` writes (`<package>/settings/modules.py`,
`<package>/urls_modules.py`).

### What the project owns

The actual forms, fields, preset choices, and submission data operators create; `quickscale.yml`
values for the options above; project template overrides; the project's own client code that
consumes the optional schema/submit APIs; and all project-owned apps.

### Update-safe customizations

Change option values and override `templates/quickscale_forms/form_page.html` (or the module's
other templates). The page is server-rendered from the module service, so a project changes the
presentation with normal template overriding; QuickScale never rewrites user-owned template
files.

### Structured extension points

The server-rendered `FormPageView` (which calls the module service), the optional public
schema/submit APIs (enabled with `api_enabled: true`), the submission-management API contract,
and the `quickscale_forms.submission` notification template are the documented surfaces. The form
model is data-driven, so adding or changing a form is configuration in the admin, not code.
Forms emits `quickscale_forms_submitted` for policy-allowed accepted submissions through
analytics' generic `capture_event` service. The
manifest's `settings` options configure the module, and project overrides under
`templates/quickscale_forms/` are the presentation surface.

### Upgrade expectations

Tier 1 settings, API contracts, service events, and template overrides survive normal module
updates. Preset rows created by migrations keep their historical values; new rows inherit the
runtime settings. Never edit `modules/forms/`: `quickscale update` refuses a local edit unless
`--allow-local-changes`, and managed wiring is regenerated.

The module provides a server-rendered form page: `FormPageView` resolves the published form,
renders its fields on the QuickScale UI kit, validates a POST through the same service the JSON
adapter uses, and redirects on success (or re-renders with HTTP 422). Each visible field's help
text and errors carry the kit renderer's stable ids and are linked to the control (or, for radio
groups, the fieldset) with `aria-describedby`, invalid fields are flagged with `aria-invalid`,
and equivalent required controls expose `required` in the browser while the service keeps
enforcing it server-side; the optionless boolean checkbox carries no native `required` because
an unchecked box submits the valid value `false`. A project
customises it by overriding `templates/quickscale_forms/form_page.html`; an external client uses
the optional schema/submit APIs after enabling `api_enabled`.
