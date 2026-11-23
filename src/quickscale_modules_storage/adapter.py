"""Module-owned storage manifest adapter."""

from __future__ import annotations

from typing import Any

from quickscale_core.runtime.manifest import (
    ModuleWiringSpec,
    ResolvedOptions,
    build_generic_manifest_spec,
)
from quickscale_modules_storage._public_url import django_media_url, media_url_suffix


def _cloud_storage_settings(resolved: ResolvedOptions) -> dict[str, Any]:
    """Project the ordered S3-compatible settings for cloud backends.

    Every value arrives canonical from the manifest boundary: optional
    provider entries are omitted while blank. Credential aliases are already
    projected by the manifest and are not manufactured by this composite. The
    hook neither re-coerces nor re-reads a raw option.
    """
    querystring_auth = resolved.querystring_auth
    optional_options = {
        option_name: option_value
        for option_name, option_value in (
            ("bucket_name", resolved.bucket_name),
            ("endpoint_url", resolved.endpoint_url),
            ("region_name", resolved.region_name),
            ("default_acl", resolved.default_acl),
        )
        if option_value
    }
    storage_options: dict[str, Any] = {
        "querystring_auth": querystring_auth,
        # Never replace an existing object: two saves can still race to the
        # same owner-scoped key, so an overwrite would substitute existing
        # media.  The module-owned backend also gives every save a fresh key,
        # closing the check-then-write race that file_overwrite alone leaves
        # open between concurrent uploads.
        "file_overwrite": False,
        **optional_options,
    }
    settings: dict[str, Any] = {
        "STORAGES": {
            "default": {
                "BACKEND": "quickscale_modules_storage._backends.UniqueKeyS3Storage",
                "OPTIONS": storage_options,
            },
            "staticfiles": {
                "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
            },
        },
        "AWS_QUERYSTRING_AUTH": querystring_auth,
    }
    settings.update(
        {
            setting_name: optional_options[option_name]
            for option_name, setting_name in (
                ("bucket_name", "AWS_STORAGE_BUCKET_NAME"),
                ("endpoint_url", "AWS_S3_ENDPOINT_URL"),
                ("region_name", "AWS_S3_REGION_NAME"),
            )
            if option_name in optional_options
        }
    )

    return settings


def _storage_post_hook(
    spec: ModuleWiringSpec, resolved: ResolvedOptions
) -> ModuleWiringSpec:
    """Project storage's cloud-backend settings from canonical values.

    The manifest declares every option's default, normalization rule, check,
    projection, and derived setting — MEDIA_URL included, through the
    ``path_or_absolute_url`` kind whose blank handling resolves through the
    option's own declared default.  This hook contributes what the declarative
    resolver cannot express: the ordered ``STORAGES`` composite, provider
    filtering, and the neutral public media projections (``PUBLIC_MEDIA_URL``,
    Django's slash-terminated ``MEDIA_URL`` path and ``MEDIA_URL_SUFFIX``). The
    manifest owns cloud-only scalar aliases.
    """
    settings = dict(spec.settings)
    # Django requires MEDIA_URL to end in "/", so its setting carries only the
    # slash-terminated path base; the authored query and fragment stay in the
    # neutral suffix the public URL builder appends after the joined key.
    media_url = str(resolved.media_url)
    settings["MEDIA_URL"] = django_media_url(media_url)
    settings["MEDIA_URL_SUFFIX"] = media_url_suffix(media_url)
    # The generated enforcing CSP reads this neutral public media base, so a
    # core template names no module setting. It is the configured public base
    # alone; the generated base settings add an absolute MEDIA_URL's origin
    # beside it.
    settings["PUBLIC_MEDIA_URL"] = str(resolved.public_base_url).strip()
    if resolved.backend in {"s3", "r2"}:
        settings.update(_cloud_storage_settings(resolved))

    # Rule 41: storage owns the one shared Markdownx editor mount, so its
    # global settings live here and no consumer module writes them.  The
    # media path stays the vendor's neutral default for any vendor form; the
    # shared staff upload allocates its owner-scoped key through storage's
    # builder.  The accepted upload types are the vendor's minus SVG: the
    # shared upload decodes every file, and an SVG is an active document on
    # the site's origin.
    settings["MARKDOWNX_MARKDOWN_EXTENSIONS"] = [
        "markdown.extensions.fenced_code",
        "markdown.extensions.tables",
        "markdown.extensions.toc",
    ]
    settings["MARKDOWNX_MEDIA_PATH"] = "markdownx/"
    settings["MARKDOWNX_UPLOAD_CONTENT_TYPES"] = [
        "image/jpeg",
        "image/png",
        "image/gif",
    ]

    if not resolved.enabled:
        # Rule 1 (D3): off keeps the module installed — app, migrations,
        # admin, and settings — and mounts none of its public URLs.  The
        # retained admin editors keep the shared staff-guarded Markdownx
        # mount, which is storage's one URL include (rule 41).
        editor_includes = tuple(
            (prefix, target)
            for prefix, target in spec.url_includes
            if target == "quickscale_modules_storage.markdownx_urls"
        )
        return ModuleWiringSpec(
            apps=spec.apps,
            middleware=spec.middleware,
            settings=settings,
            pre_home_url_includes=(),
            url_includes=editor_includes,
            managed_files=spec.managed_files,
            throttle_scopes=spec.throttle_scopes,
        )

    return ModuleWiringSpec(
        apps=spec.apps,
        middleware=spec.middleware,
        settings=settings,
        pre_home_url_includes=spec.pre_home_url_includes,
        url_includes=spec.url_includes,
        managed_files=spec.managed_files,
        throttle_scopes=spec.throttle_scopes,
    )


def _storage_manifest_adapter(
    options: dict[str, Any],
    *,
    project_package: str | None = None,
) -> ModuleWiringSpec:
    """Build the storage module's manifest-driven wiring specification."""
    del project_package

    return build_generic_manifest_spec(
        "storage",
        options,
        post_hook=_storage_post_hook,
    )


def get_manifest_adapter() -> Any:
    """Return the storage module's manifest adapter callable."""
    return _storage_manifest_adapter
