"""Module-owned notifications manifest adapter."""

from __future__ import annotations

from typing import Any

from quickscale_core.runtime.manifest import (
    ModuleWiringSpec,
    ResolvedOptions,
    build_generic_manifest_spec,
    collect_resolved_option_validation_issues,
    load_module_manifest,
    resolve_manifest_module_options,
)

#: Django email backend the module selects when live Resend delivery is ready.
NOTIFICATIONS_LIVE_EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"
#: Django email backend the module selects while live delivery is not configured.
NOTIFICATIONS_CONSOLE_EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

#: The delivery options whose declared validation decides whether live Resend
#: delivery is configured: the sender identity, the sending domain, and the
#: API-key environment-variable reference.  Their ``validation`` blocks are the
#: one home of the email, domain, and env-var-name patterns and of the
#: placeholder-sender exclusion, so the predicates below evaluate the
#: manifest's declared rules instead of restating them (rule 12).
_LIVE_DELIVERY_OPTIONS = frozenset(
    {"resend_api_key_env_var", "resend_domain", "sender_email", "sender_name"}
)


# ---------------------------------------------------------------------------
# Runtime backend predicates (adapter code, not option validation)
# ---------------------------------------------------------------------------


def _production_targeted(resolved: ResolvedOptions) -> bool:
    return bool(resolved.enabled) and bool(str(resolved.resend_domain).strip())


def _provider_options_configured(resolved: ResolvedOptions) -> bool:
    """Return whether the options name a complete live provider profile.

    The sending domain and the options live delivery depends on must satisfy
    the validation the manifest declares next to them — the sender-email
    pattern and placeholder exclusion included.  Several live rules are
    declared only for enabled configurations (the placeholder-sender
    exclusion and the API-key reference requirement), so a caller answering
    the retention question for a disabled profile evaluates this predicate
    on a probe resolved with ``enabled`` forced on — never on the actual
    disabled resolved set, whose conditional rules would not fire.
    """
    if not str(resolved.resend_domain).strip():
        return False
    issues = collect_resolved_option_validation_issues(
        load_module_manifest("notifications"), resolved
    )
    return all(issue.option_name not in _LIVE_DELIVERY_OPTIONS for issue in issues)


def _live_delivery_configured(resolved: ResolvedOptions) -> bool:
    """Return whether live Resend delivery is fully configured.

    The configuration must target live delivery, which additionally requires
    the module to be enabled: a disabled module retains the configured
    provider settings but never selects the live backend.
    """
    return bool(resolved.enabled) and _provider_options_configured(resolved)


def _configured_provider_profile(options: dict[str, Any]) -> bool:
    """Return whether *options* name a complete live provider profile.

    The probe resolves the same options with ``enabled`` forced on, so the
    manifest's conditional live-profile rules — the placeholder-sender
    exclusion and the API-key reference requirement — decide eligibility
    exactly as they do for an enabled module.  Rule 1 retains a configured
    profile's settings while the module is off, so the provider map follows
    this predicate while backend selection stays enabled-gated on the
    actual resolved options.  The post-hook calls this only after the
    generic builder has already refused retired or invalid supplied options
    with ``ManifestError``, so the probe's resolver never pre-empts that
    canonical refusal.
    """
    probe = ResolvedOptions(
        resolve_manifest_module_options("notifications", {**options, "enabled": True})
    )
    return _provider_options_configured(probe)


def _runtime_email_backend(resolved: ResolvedOptions) -> str | None:
    if not bool(resolved.enabled):
        return None
    if _live_delivery_configured(resolved):
        return NOTIFICATIONS_LIVE_EMAIL_BACKEND
    return NOTIFICATIONS_CONSOLE_EMAIL_BACKEND


def notifications_production_targeted(options: dict[str, Any] | None) -> bool:
    """Return whether *options* target live Resend delivery."""
    return _production_targeted(
        ResolvedOptions(resolve_manifest_module_options("notifications", options))
    )


def notifications_live_delivery_configured(options: dict[str, Any] | None) -> bool:
    """Return whether live Resend delivery is fully configured."""
    return _live_delivery_configured(
        ResolvedOptions(resolve_manifest_module_options("notifications", options))
    )


def notifications_runtime_email_backend(options: dict[str, Any] | None) -> str | None:
    """Return the resolved Django email backend, or ``None`` when disabled."""
    return _runtime_email_backend(
        ResolvedOptions(resolve_manifest_module_options("notifications", options))
    )


# ---------------------------------------------------------------------------
# Generic CLI hook
# ---------------------------------------------------------------------------


def option_validation_guidance(options: dict[str, Any] | None) -> str | None:
    """Return operator remediation text for refused option values.

    This is the CLI's generic adapter hook (Module Conventions rule 37): the
    CLI calls ``option_validation_guidance`` when the manifest's declared
    checks refuse a configured module's values, and the returned text
    replaces the shared hint.  A configuration that targets live Resend
    delivery cannot proceed on the console email backend, so completing the
    missing settings is the first step.  ``None`` defers to the shared hint.
    """
    resolved = ResolvedOptions(
        resolve_manifest_module_options("notifications", options)
    )
    if not _production_targeted(resolved):
        return None
    return (
        "This configuration targets live Resend delivery; complete the "
        "missing notifications settings, then re-run 'quickscale plan "
        "--reconfigure --configure-modules' or edit quickscale.yml."
    )


# ---------------------------------------------------------------------------
# Wiring spec
# ---------------------------------------------------------------------------


def _notifications_post_hook(
    spec: ModuleWiringSpec,
    resolved: ResolvedOptions,
    *,
    provider_options_configured: bool,
) -> ModuleWiringSpec:
    """Select the runtime email backend for the resolved options.

    The manifest owns every option default, normalization rule, check, and
    projection: the ``QS_NOTIFICATIONS_*`` settings (each secret
    included, through the generic ``_ENV_VAR`` boundary) and the
    ``DEFAULT_FROM_EMAIL``/``SERVER_EMAIL`` aliases arrive already projected,
    so this hook contributes the runtime-selected backend and, while the
    live provider profile is configured, the ``ANYMAIL`` map that backend
    reads.  Rule 1 (D3): the email settings stay in place while the module
    is off, so the settings surface does not change with the switch;
    delivery is refused at the runtime service boundary instead.  Backend
    selection alone stays enabled-gated, so an off module keeps the console
    backend and its configured provider map together.
    """
    settings = dict(spec.settings)
    settings["EMAIL_BACKEND"] = (
        _runtime_email_backend(resolved) or NOTIFICATIONS_CONSOLE_EMAIL_BACKEND
    )
    if provider_options_configured:
        # The vendor settings are the module's own contract: the generated
        # base settings template carries only the generic MODULE_SETTINGS
        # application, so a provider change or a renamed *_env_var option
        # changes only this module.  The secret settings already carry the
        # deferred ``__QS_ENV__`` references the renderer resolves through the
        # process environment, so ANYMAIL reuses them instead of reading the
        # variables a second way.
        anymail: dict[str, object] = {}
        resend_api_key = settings.get("QS_NOTIFICATIONS_RESEND_API_KEY")
        if resend_api_key:
            anymail["RESEND_API_KEY"] = resend_api_key
        webhook_secret = settings.get("QS_NOTIFICATIONS_WEBHOOK_SECRET")
        if webhook_secret:
            anymail["WEBHOOK_SECRET"] = webhook_secret
        resend_domain = str(resolved.resend_domain).strip()
        if resend_domain:
            anymail["RESEND_SENDER_DOMAIN"] = resend_domain
        if anymail:
            settings["ANYMAIL"] = anymail
    return ModuleWiringSpec(
        apps=spec.apps,
        middleware=spec.middleware,
        settings=settings,
        pre_home_url_includes=spec.pre_home_url_includes,
        url_includes=spec.url_includes,
        managed_files=spec.managed_files,
        throttle_scopes=spec.throttle_scopes,
    )


def _notifications_manifest_adapter(
    options: dict[str, Any],
    *,
    project_package: str | None = None,
) -> ModuleWiringSpec:
    """Build a ModuleWiringSpec for notifications from its manifest contract."""
    del project_package

    def post_hook(
        spec: ModuleWiringSpec, resolved: ResolvedOptions
    ) -> ModuleWiringSpec:
        return _notifications_post_hook(
            spec,
            resolved,
            provider_options_configured=_configured_provider_profile(options),
        )

    return build_generic_manifest_spec(
        "notifications",
        options,
        post_hook=post_hook,
    )


def get_manifest_adapter() -> Any:
    """Return the notifications module's manifest adapter callable."""
    return _notifications_manifest_adapter
