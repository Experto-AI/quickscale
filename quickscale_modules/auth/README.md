# QuickScale Auth Module

Production-ready standalone authentication module for QuickScale projects using django-allauth,
with a custom user model and organization-aware account flows.

## Overview

- django-allauth integration for email/password authentication.
- Custom `User` model extending Django's `AbstractUser`, ready for custom fields.
- Authentication views: login, logout, signup, and password management.
- Account management: profile view/edit, django-allauth email address management, and account
  deletion.
- Responsive account templates on the shared `qs_ui` kit partials and the project form renderer,
  with client-side plus server-side form validation.
- Security: CSRF protection and password strength indicators.
- A post-registration signal receiver for project-specific logic.
- A declarative `module.yml` manifest with mutable and immutable options.

`orgs` is required alongside `auth`: it supplies the tenant middleware, the
`QS_ORGS_MODE` runtime mode, and the organization-aware post-auth redirects, which it
declares as an `AppConfig` capability this module's account adapter collects. Dependencies:
Django 6.0+ and django-allauth `>=65.18.0,<66.0.0`.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

### Mutable options

Mutable options can be changed at any time with `quickscale apply`.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_AUTH_ENABLED` | Mount the module's public account pages (signup, login, profile). Off keeps the app, its data, the allauth backend, and the settings installed but serves none of its account URLs; an installed module that lists `auth` in `required_modules` makes `apply` refuse the switch. |
| `registration_enabled` | boolean | `true` | `ACCOUNT_ALLOW_REGISTRATION` | Allow new user signups. |
| `email_verification` | string | `none` | `ACCOUNT_EMAIL_VERIFICATION` | Email verification requirement: `none`, `optional`, or `mandatory`. |
| `session_cookie_age` | integer | `1209600` | `SESSION_COOKIE_AGE` | Session cookie lifetime in seconds (default: 2 weeks). |

```yaml
modules:
  auth:
    registration_enabled: false  # Disable signups
    session_cookie_age: 86400    # 1 day session
```

```bash
quickscale apply
```

### Immutable options

Immutable options are set when the module is first added and cannot be changed in place.
Changing one requires removing the module configuration and adding it again with the new
values:

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `authentication_method` | string | `email` | How users authenticate: `email`, `username`, or `both`. |

```bash
quickscale remove auth
# Update quickscale.yml with the new immutable options
quickscale apply
```

### allauth settings

The generated settings render the options above into the django-allauth configuration
(65.x format):

```python
AUTH_USER_MODEL = "quickscale_auth.User"
SITE_ID = 1
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_ALLOW_REGISTRATION = True
ACCOUNT_ADAPTER = "quickscale_modules_auth.allauth_adapter.QuickscaleAccountAdapter"
ACCOUNT_SIGNUP_FORM_CLASS = "quickscale_modules_auth.forms.SignupForm"
LOGIN_REDIRECT_URL = "/accounts/profile/"
LOGOUT_REDIRECT_URL = "/"
QS_ORGS_MODE = "solo"  # or "saas"
QS_ORGS_ENABLED = True
QS_ORGS_INVITE_RATE_LIMIT = "20/day"
QS_ORGS_PENDING_INVITATION_LIMIT = 50
QS_ORGS_ORGANIZATIONS_PER_PAGE = 50
```

`ACCOUNT_LOGIN_METHODS` and `ACCOUNT_SIGNUP_FIELDS` follow `authentication_method`:

```python
# username only
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "password1*", "password2*"]

# both
ACCOUNT_LOGIN_METHODS = {"email", "username"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
```

Session handling:

```python
SESSION_COOKIE_AGE = 1209600  # 2 weeks
SESSION_SAVE_EVERY_REQUEST = True  # Extend session on activity
```

## Public surface

- `User` model (`quickscale_auth.User`) extending `AbstractUser`; `AUTH_USER_MODEL` points at
  it.
- `SignupForm` in `forms.py`, wired through `ACCOUNT_SIGNUP_FORM_CLASS`.
- Account templates under `templates/quickscale_auth/` (with allauth overrides under
  `templates/account/`) extending `quickscale_auth/base.html` and rendering through the `qs_ui`
  kit partials and the project form renderer. Anonymous sign-in, sign-up and account-recovery
  pages classify themselves noindex through the kit page metadata policy while keeping their
  page titles; the top-level `templates/account/` overrides apply that classification with the
  module's `quickscale_auth_metadata` template tag adapter.
- A client-side account script under `static/quickscale_auth/js/`; the module ships no
  stylesheet.
- Account flows: login, logout, signup, password change and reset, profile view/edit, allauth
  email address management, and account deletion.
- Account removal disables and anonymizes the account in place; the row is retained so authored
  records stay attributed to the disabled account. The view collects installed modules' declared
  `account_deletion_handlers` capabilities (billing declares the provenance discovery, Stripe
  reconciliation, cancellation, and compensation operations) and drives them, so the view
  imports no provider module.
- `receivers.py` connects a `user_signed_up` receiver from `ready()` as the post-registration
  hook; `signals.py` is reserved for signals the module sends.
- `allauth_adapter.py` holds the module's allauth account adapter; it collects installed
  modules' declared post-auth redirect hooks (orgs declares the organization-aware ones) and
  falls back to `LOGIN_REDIRECT_URL` when none answers.
- `services.py` re-exports `AuthError`, the module's one error base (Module Conventions
  rules 4 and 23); the account flows themselves are allauth- and Django-wired views.

## URLs

The manifest mounts django-allauth's URLconf directly under `accounts/` and
then this module's URLconf under the same prefix. Direct allauth owns the
account routes (login, signup, logout, password change and reset, and email
management); the module URLconf owns only the QuickScale profile routes below
under the `quickscale_auth` namespace. The module URLconf does not include
allauth again, so every effective path has one owner.

| Path | Source | Purpose |
|------|--------|---------|
| `accounts/login/` | django-allauth | Login page |
| `accounts/signup/` | django-allauth | Registration page |
| `accounts/logout/` | django-allauth | Logout confirmation |
| `accounts/password/change/` | django-allauth | Change password |
| `accounts/password/reset/` | django-allauth | Request password reset |
| `accounts/email/` | django-allauth | Manage email addresses |
| `accounts/profile/` (`quickscale_auth:profile`) | Module | View profile |
| `accounts/profile/edit/` (`quickscale_auth:profile_edit`) | Module | Edit profile (name only) |
| `accounts/account/delete/` (`quickscale_auth:account_delete`) | Module | Delete account |

The profile edit page deliberately does not edit the email address:
django-allauth owns the login identity through its `EmailAddress` rows, so an
address change goes through `accounts/email/` (add, verify, make primary,
remove the old address).  Writing `User.email` from the profile form would
leave the old verified address usable for login and password reset.  The form
writes only its declared name fields through one scoped update and refuses the
save when the account row is missing or deactivated, so a concurrent
authoritative account change (password, email, username or deactivation) is
preserved.

## Management commands

This module ships no management commands.

## Operations

Inside an existing project, add the module by name and apply it:

```bash
quickscale plan --add auth
quickscale apply
```

Bare `quickscale plan --add` opens the picker instead; select `auth` there.
Selecting auth also selects the required `orgs` module. For a new project,
`quickscale plan myapp` runs the wizard; select auth in its module picker,
then run `quickscale apply` inside the new project.

Install auth before the project's first migration, in a fresh database. A project that
already applied migrations against Django's stock user model cannot adopt the custom user
model through apply alone: the applied admin migration depends on the stock user, so its
history needs a reviewed migration-history reconciliation before auth is added, and adding
auth after baseline auth migrations can require a destructive database reset. Neither
`quickscale apply` nor the scoped migrate remedy below performs that conversion.

`quickscale apply` embeds the module into `modules/auth/` and configures settings,
middleware, and URLs. A fresh Docker-started install also runs the initial migrations. A
fresh native install (no Docker) does not migrate — after embedding, run the first
schema-role migration below before serving; an existing native project instead runs its
local migrations through Apply after the dependency refresh.

The account pages render through the lockstep `quickscale-ui` package. `quickscale apply` does
not wire the kit app or the form renderer yet: adding `quickscale_ui` to `INSTALLED_APPS`,
setting `FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"`, and importing the managed
`frontend/src/quickscaleUi.css` from `frontend/src/index.css` are current adoption steps for a
generated project that installs or upgrades auth.

A manual installation adds `allauth`, `allauth.account`, `django.contrib.sites`,
`quickscale_ui` (the lockstep `quickscale-ui` package's app, which supplies the `qs_ui` tag
library and partials the account pages render through), `quickscale_modules_auth`,
`quickscale_modules_notifications`, and `quickscale_modules_orgs` (installing the orgs
baseline auth requires) to `INSTALLED_APPS`;
sets `FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"`; adds
`allauth.account.middleware.AccountMiddleware` and
`quickscale_modules_orgs.middleware.TenantMiddleware` to `MIDDLEWARE`; applies the settings
block above; declares `MODULE_SETTINGS_SCHEMA` covering auth, notifications and orgs
together with every declared and projected setting `quickscale apply` writes for them
(including every `QS_ORGS_*` setting and the projected `QS_NOTIFICATIONS_WEBHOOK_SECRET`,
supplied and valid while notifications is enabled) — the complete managed wiring of
Module Conventions rule 3, reproduced in full; and adds these includes to its URLconf,
keeping its home route at the root:

```python
urlpatterns = [
    path("admin/", admin.site.urls),
    path("", home_view, name="home"),  # the project home route, kept at the site root
    # Direct allauth owns its account routes; the module URLconf owns the
    # QuickScale profile routes under quickscale_auth and includes no allauth
    # URLconf of its own.
    path("accounts/", include("allauth.urls")),
    path("accounts/", include("quickscale_modules_auth.urls")),
    # Required alongside auth. Mounted at orgs/ in both modes: solo places
    # this include before the home route, saas after it; either way the
    # orgs/ prefix resolves /orgs/ and leaves / to the home route above.
    path("orgs/", include("quickscale_modules_orgs.urls")),
]
```

A host that copied an earlier root mount of the orgs URLconf changes its
prefix to `orgs/`: the project home route then resolves at `/` and the
organization index at `/orgs/`.

Run migrations through the privileged one-shot command; orgs refuses a superuser or BYPASSRLS
database connection otherwise:

```bash
QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate
```

Serve under a restricted role (NOSUPERUSER, NOBYPASSRLS). The `QS_ALLOW_BYPASSRLS=1`
opt-in is for non-serving single-tenant development and tests, never serving; see the
[Launcher One-Shot Command-Env Contract](https://github.com/Experto-AI/quickscale/blob/main/docs/technical/decisions.md#launcher-one-shot-command-env-contract-launcher-one-shot-command-env-contract).

Optionally create a superuser with `python manage.py createsuperuser`.

### Template customization

All account templates extend `quickscale_auth/base.html`. Override the base template at
`templates/quickscale_auth/base.html` or individual pages at
`templates/quickscale_auth/account/<page>.html`. The module renders through the shared `qs_ui`
kit partials and Tailwind layout utilities and ships no stylesheet, so add project-specific
styling through the project design layer.

### Troubleshooting

- **"No such table: quickscale_auth_user"** — run the scoped migration through
  the schema-role launcher:
  `QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate quickscale_auth`.
- **"AUTH_USER_MODEL refers to model that has not been installed"** — add
  `quickscale_modules_auth` to `INSTALLED_APPS` before running migrations.
- **Login redirects to `/accounts/profile/` but the page does not exist** — set a different
  `LOGIN_REDIRECT_URL`.
- **Templates not found** — ensure `quickscale_modules_auth` is in `INSTALLED_APPS` and run
  `python manage.py collectstatic`.

## Extending

### What QuickScale owns

The module package under `modules/auth/` — the `User` model and migrations, the allauth adapter,
account views, templates, and the account script — its manifest options, and the managed wiring
`quickscale apply` writes (`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

`quickscale.yml` values for the options above, project templates under `templates/` including
`templates/quickscale_auth/` overrides, project-owned models that relate to the user, project
static assets, and the account data itself.

### Update-safe customizations

Change the mutable options, override account templates or assets in the project, and connect a
project-owned receiver to django-allauth's `user_signed_up` signal from a project `AppConfig`.
None of these edits module source, and `quickscale update` never rewrites project templates.

### Structured extension points

`User` is the `AUTH_USER_MODEL` foundation; project-specific user data belongs in a project-owned
model related to `settings.AUTH_USER_MODEL`, not in `modules/auth/models.py`. Installed modules
publish post-auth redirect hooks and `account_deletion_handlers` capabilities that the module's
adapter and deletion view collect, so a project module can contribute either without auth
naming it. Social provider integrations are not part of the shipped contract. The module's
`settings` options and project `templates/quickscale_auth/` overrides are the configuration and
presentation surfaces.

### Upgrade expectations

Tier 1 settings, documented services, template overrides, and signals survive normal module
updates; the `User` model and migrations are updateable module code, so never edit them in place.
`quickscale update` refuses a local edit under `modules/auth/` unless `--allow-local-changes`,
and managed wiring is regenerated, never hand-edited.

### Development and support

- **Development**: module tests run from the maintainer repository root, for example
  `make MODULE=auth test -- --modules`; run `poetry run pytest` inside the module directory for
  a standalone checkout.
- **Documentation**: [django-allauth documentation](https://django-allauth.readthedocs.io/),
  [QuickScale user manual](../../docs/technical/user_manual.md), and
  [QuickScale roadmap](../../docs/technical/roadmap.md).
- **Support**: [GitHub Issues](https://github.com/Experto-AI/quickscale/issues) and the
  [QuickScale documentation](https://github.com/Experto-AI/quickscale/tree/main/docs).
- Licensed under the Apache 2.0 License, same as the QuickScale project.
