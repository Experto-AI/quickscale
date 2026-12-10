# QuickScale Storage Module

Shared media-storage infrastructure for QuickScale modules.

## Overview

- Storage backend selection for local filesystem and S3-compatible providers.
- Canonical public media URL helpers driven by `public_base_url`.
- Cache-friendly upload path and filename helpers.
- Shared file validation helpers for uploads and image dimensions.

Canonical contract:

- Local filesystem remains the default.
- Cloud storage is opt-in through module configuration and the package's `cloud` extra.
- `public_base_url` is the only supported public media URL setting, and it is required for the
  `s3` and `r2` backends so helper-built URLs reach the stored objects.
- If `public_base_url` is blank, helper-built URLs use Django's effective `MEDIA_URL` path plus
  the authored query/fragment suffix.
- S3-compatible backends cover AWS S3 and Cloudflare R2.

Package dependency contract:

- Pillow remains part of the base package because shared upload validation and image helpers are
  part of the default storage contract.
- Cloud-provider dependencies stay optional behind the `cloud` extra (`django-storages` and
  `boto3`) and are only required for `backend: s3` or `backend: r2`.
- Local-only installs keep working without the `cloud` extra.

Scope: the storage module targets **media**, not **static assets**.

- **Handled by storage:** blog uploads, featured images, avatars, and other Django-managed media
  files.
- **Not handled by storage:** React build output, CSS, JS, icons, `static/`, or WhiteNoise
  staticfiles delivery.

## Configuration

The module declares the options below in `module.yml`; `quickscale plan` and `quickscale apply`
write them to the generated settings, and `quickscale.yml` carries the desired values.

| Option | Type | Default | Django setting | Description |
|--------|------|---------|----------------|-------------|
| `enabled` | boolean | `true` | `QS_STORAGE_ENABLED` | Keep the module's vendor-credential startup check active. Off keeps the app, its settings, and its data untouched (the storage backend stays projected) and skips the check, so a project switching storage off is not refused startup by a half-configured credential pair. |
| `backend` | string | `local` | `QS_STORAGE_BACKEND` | Storage backend: `local`, `s3`, or `r2`. |
| `media_url` | string | `/media/` | `MEDIA_URL` | Base media URL for local/public delivery. Django's `MEDIA_URL` receives its slash-terminated path base; the authored value, query or fragment included, feeds helper-built URLs. |
| `public_base_url` | string | `""` | `QS_STORAGE_PUBLIC_BASE_URL` | Absolute public media base; required for `s3`/`r2`. |
| `bucket_name` | string | `""` | `AWS_STORAGE_BUCKET_NAME` | S3-compatible bucket name when cloud storage is enabled. |
| `endpoint_url` | string | `""` | `AWS_S3_ENDPOINT_URL` | Optional S3 endpoint URL (required for Cloudflare R2). |
| `region_name` | string | `""` | `AWS_S3_REGION_NAME` | Cloud provider region name (or `auto` for endpoint providers). |
| `access_key_id_env_var` | string | `AWS_ACCESS_KEY_ID` | `QS_STORAGE_ACCESS_KEY_ID_ENV_VAR` | Environment variable name for the S3-compatible access key id. |
| `secret_access_key_env_var` | string | `AWS_SECRET_ACCESS_KEY` | `QS_STORAGE_SECRET_ACCESS_KEY_ENV_VAR` | Environment variable name for the S3-compatible secret access key. |
| `default_acl` | string | `""` | `AWS_DEFAULT_ACL` | Default ACL for uploaded objects (blank recommended for modern buckets). |
| `querystring_auth` | boolean | `false` | `AWS_QUERYSTRING_AUTH` | When false, media URLs are public and cache-friendly. |

`private_media_enabled` is retired and refused by name: QuickScale does not implement
private-media authorization, so the switch never had an effect. Public media delivery keeps its
current contract; private-media authorization arrives as a separate, enforced surface.

Cloud uploads allocate a fresh object key for every save. The module's S3-compatible
`STORAGES["default"]` backend (`quickscale_modules_storage._backends.UniqueKeyS3Storage`) appends a
random token to the allocated key, so two uploads of the same filename — including concurrent ones
that both see the key as free — are stored under distinct keys instead of one replacing the other
tenant's media. It keeps `file_overwrite: False` (equivalent to
`AWS_S3_FILE_OVERWRITE=False` for a custom configuration) as a second guard. Existing object keys
are unaffected. A field whose own `max_length` leaves no room for the token keeps Django's stock
allocation; the generated media fields use Django's default limit and always have room.

Every new object key is owner-scoped. `build_upload_path()` requires an `organization` and
prefixes the key with `org/<organization-uuid-hex>/`; `build_user_upload_path()` requires a `user`
and prefixes it with `user/<user-id>/`. Both then add the module, kind, and year/month segments, so
an organization's media shares one deletable prefix and a pre-owner key (anything without the
prefix) is distinguishable without a database lookup. An unsaved owner is refused rather than
stored unowned.

The same desired state in `quickscale.yml`:

```yaml
modules:
  storage:
    backend: s3
    media_url: /media/
    public_base_url: https://cdn.example.com/media
    bucket_name: your-media-bucket
    endpoint_url: ""
    region_name: eu-west-1
    access_key_id_env_var: AWS_ACCESS_KEY_ID
    secret_access_key_env_var: AWS_SECRET_ACCESS_KEY
    default_acl: ""
    querystring_auth: false
```

Reconfiguring storage to the local backend keeps previously authored cloud options (bucket,
endpoint, region, credential-variable names, ACL) in `quickscale.yml`; they take effect only
while the backend is `s3` or `r2`, and are available again if a cloud backend is selected later.

Only the actual credential values need to be set as deploy-time environment variables. The
storage module reads these at runtime through the env-var names configured in `quickscale.yml`:
`AWS_ACCESS_KEY_ID` (default for `access_key_id_env_var`) and `AWS_SECRET_ACCESS_KEY` (default
for `secret_access_key_env_var`). All other storage settings (`backend`, `public_base_url`,
`bucket_name`, `endpoint_url`, `region_name`, `default_acl`, `querystring_auth`) are configured
in `quickscale.yml` under `modules.storage` and applied with `quickscale apply`; do not set
them as environment variables.

## Public surface

Modules that expose public uploaded media should depend on storage's public services rather than
provider-specific URL behavior. Use `quickscale_modules_storage.services`:

- `build_public_media_url()` for canonical public URLs; it resolves storage's own
  `public_base_url`, `MEDIA_URL` and `MEDIA_URL_SUFFIX` settings, so callers read none of them.
- `join_media_url()` for the switched-off fallback; it joins a stored key into the effective
  media path with the authored suffix and does not read the configured public base.
- `build_upload_path()` for organization-owned, cache-friendly object keys; `organization` is
  required.
- `build_user_upload_path()` for user-owned object keys; `user` is required.
- `delete_organization_media()` for a purge boundary deleting an organization's owner prefix,
  optionally narrowed by module; it deletes files only and never touches rows.
- `validate_file_upload()` for shared validation rules.
- `make_cache_friendly_name()` for immutable-style asset naming.
- `detect_image_format()` and `image_extension_for_format()` for the shared uploaded-image
  contract: the stored extension comes from the decoded Pillow format, never the filename.
- `media_owner_identifier()`, `media_owner_reference()` and `media_owner_segment()` for the
  owner-scoped key helpers a module fallback shares with its storage-backed path; the
  services raise `StorageError`, and a fallback that historically raised `ValueError`
  translates it at its own boundary.
- `select_storage_backend()` when backend-aware branching is required.
- `StorageError` for the one error base the failing services raise (validation and
  inventory failures), so callers catch the module's error instead of a built-in.

Feature modules should store relative media keys and let service-backed URL resolution turn
those keys into final public URLs.

## URLs

Storage mounts the one shared Markdownx editor endpoint at `markdownx/` (`upload/` and
`markdownify/`), each staff-guarded, for every installed module whose admin Markdown editor
uses it (Module Conventions rule 41). The mount's global settings
(`MARKDOWNX_MARKDOWN_EXTENSIONS`, `MARKDOWNX_MEDIA_PATH = "markdownx/"`, and
`MARKDOWNX_UPLOAD_CONTENT_TYPES` without SVG) are storage's, so editor uploads land in one
location no matter which modules are installed. Every upload is decoded through the module's
shared image validation before it is stored: the stored name's extension and the stored content
type come from the decoded format, never from the client-supplied filename or media type, and a
document that is not a decodable image (an HTML file named `.png`, or an SVG) is refused. The
stored key carries the staff uploader's `user/<id>/` segment, so editor media is owned like every
other new upload.

## Management commands

- `quickscale_storage_media_inventory` — read-only report over the configured media backend. It
  lists the local `MEDIA_ROOT` files or S3-compatible bucket objects that no installed model's
  file field or text content references ("orphaned keys") and the keys written before
  owner-scoped uploads (anything outside `org/<id>/` or `user/<id>/`). It deletes nothing and writes
  no state. When a module supplies the audited cross-tenant SELECT read scope (the `orgs` module
  does through the `operator_read_scope_providers` capability), the report reads its row references
  under that scope; a supplying module that is installed but switched off fails the command closed.
  Text matching is conservative: a key that appears anywhere in a model's text counts as
  referenced, so an unrelated URL carrying the same path can hide an orphan. `--json` emits the
  structured report for automation.

## Operations

Recommended workflow:

1. Run `quickscale plan myapp --configure-modules` for a new project, or
   `quickscale plan --add --configure-modules` /
   `quickscale plan --reconfigure --configure-modules` for an existing project.
2. Select `storage` in the module list.
3. Answer the storage backend and provider prompts.
4. Review the generated `modules.storage` block in `quickscale.yml`.
5. Run `quickscale apply`.

Manual editing of `quickscale.yml` remains supported.

### Provider setup

If you install the package outside QuickScale's managed apply flow, enable the `cloud` extra
before using `backend: s3` or `backend: r2`.

AWS S3:

- `backend: s3`
- leave `endpoint_url` blank
- set `region_name` to your AWS region
- set `public_base_url` to the final public media host or host+path

Cloudflare R2:

- `backend: r2`
- set `endpoint_url` to the R2 S3 endpoint
- set `region_name` to `auto`
- set `public_base_url` to the final public media host or host+path

### Environment guidance

- **Local development:** keep `backend: local`, keep `public_base_url` blank, and use
  `/media/`.
- **Staging:** validate uploads with the same backend family as production, but use a
  staging-only `public_base_url`.
- **Production:** store uploaded media in external object storage. Do not treat Railway or
  container-local disk as durable media storage.

### CDN and cache guidance

Use `public_base_url` for the final public media host, including host+path shapes such as
`https://cdn.example.com/media`. Storage helpers generate immutable-style filenames for uploaded
assets; for public media, keep `querystring_auth: false` so CDN caches can reuse those stable
URLs without signed-query churn. The storage adapter projects the configured
`public_base_url` as the neutral `PUBLIC_MEDIA_URL` setting, the generated settings also derive an
absolute `MEDIA_URL` fallback, and the enforcing CSP adds each exact origin to `img-src`, so the
CDN host serves images without a wildcard. The builder joins the stored key into the base path
before any query or fragment. Django's `MEDIA_URL` receives the slash-terminated path base, because
Django requires the setting to end in `/`; the authored `media_url`'s query and fragment stay in
the neutral `MEDIA_URL_SUFFIX` setting the builder appends after the joined key. A relative
`MEDIA_URL` keeps same-origin delivery; an invalid absolute `MEDIA_URL` fallback contributes no
origin rather than blocking startup. A `media_url` written as a network-path reference
(`//host/...`) is not a supported public media base: a browser resolves it as another origin the
generated image policy cannot allow, so use an absolute `https://` URL. Use a DNS hostname with a
port between 1 and 65535 for the public base: a bracketed IPv6 literal, a wildcard or an
out-of-range port is refused because browsers cannot express it as a CSP host source.

### Migration guide: local media to cloud-backed media

1. Enable the `storage` module if it is not already configured.
2. Choose `backend: s3` or `backend: r2`.
3. Set `public_base_url` to the final public media host.
4. Run `quickscale apply`.
5. Copy existing local media into the target bucket with your preferred sync tool.
6. Verify blog upload and rendered media URLs in staging before production cutover.

### Troubleshooting

- **Missing credentials:** confirm the bucket and credential settings match the selected
  backend.
- **Broken CDN URLs:** verify `public_base_url` matches the actual public host and any required
  path prefix.
- **Uploads work locally but fail in cloud:** confirm `endpoint_url` / `region_name` values
  match the selected provider.
- **Unexpected signed media URLs:** set `querystring_auth: false` for public media.

## Extending

### What QuickScale owns

The module package under `modules/storage/` — backend selection, validation and URL helpers,
the shared Markdownx mount, and its settings — its manifest options, and the managed wiring
`quickscale apply` writes (`<package>/settings/modules.py`, `<package>/urls_modules.py`).

### What the project owns

`quickscale.yml` values for the options above, the deployment's credential environment
variables, the bucket and CDN account, uploaded media files, and project templates and frontend
code.

### Update-safe customizations

Change option values and call the documented services; project code consumes
`build_public_media_url()` and the other helpers instead of branching on a provider. Private
media authorization is not implemented, so `private_media_enabled` is refused by name rather
than accepted as an inert switch.

### Structured extension points

The services `build_public_media_url()`, `join_media_url()`, `build_upload_path()`,
`build_user_upload_path()`, `delete_organization_media()`, `validate_file_upload()`,
`make_cache_friendly_name()`, `select_storage_backend()`, and the `StorageError` base are the
documented surface. A project
stores relative media keys and lets the service-backed URL resolution turn them into final public
URLs; `public_base_url` is the one supported public media host setting. The manifest's `settings`
options are the configuration surface.

### Upgrade expectations

Tier 1 settings and documented services survive normal module updates. Never edit
`modules/storage/`: `quickscale update` refuses a local edit unless `--allow-local-changes`, and
managed wiring is regenerated. Private media, richer image variants, and async media pipelines
remain deferred and are not part of the current contract.
