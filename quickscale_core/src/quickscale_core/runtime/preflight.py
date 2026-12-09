"""Deploy preflight: report every reason the serving process would refuse.

The generated ``predeploy.sh`` calls :func:`main` (a static Python heredoc the
launcher grammar can inspect) after the runtime role is provisioned and before
any schema work.  No privileged-command selector is set, so the settings take
serving mode and connect as the restricted runtime role; serving-mode
settings never read ``DATABASE_URL``.  ``python -m
quickscale_core.runtime.preflight`` runs the same check by hand.  It loads
the project's settings and runs ``django.setup()`` with module startup checks
collected rather than raised, then prints one list of every failure — a
missing vendor credential for each enabled module, container-local media in
production, a missing runtime database URL — and exits non-zero.

Without it a deploy whose environment lacks two module credentials fails
twice: once per module, each after a full image build, and each failure is a
traceback from whichever ``AppConfig.ready()`` ran first.  A failed
pre-deploy step leaves the previous deployment serving.

The preflight never serves requests; a module check that reads the database
(the orgs RLS-role guard) runs as the runtime role it would serve under. The
startup contract (rule 10) is unchanged for every other process,
because only this entry point installs the collector, in-process.
"""

from __future__ import annotations

import sys

#: Exit status for a configuration the serving process would refuse.
EXIT_REFUSED = 1


def _format_report(
    settings_error: str | None,
    module_failures: list[tuple[str, tuple[str, ...]]],
    setup_error: str | None,
) -> str:
    """Return the operator-facing report for the collected failures."""
    lines = ["❌ Deploy preflight: the serving process would refuse to start."]
    if settings_error is not None:
        lines.append("  settings:")
        lines.extend(f"    - {line}" for line in settings_error.splitlines() if line)
    for label, failures in module_failures:
        lines.append(f"  {label}:")
        for failure in failures:
            lines.extend(
                f"    {'- ' if index == 0 else '  '}{line}"
                for index, line in enumerate(failure.splitlines())
            )
    if setup_error is not None:
        lines.append("  django.setup():")
        lines.extend(f"    - {line}" for line in setup_error.splitlines() if line)
    lines.append(
        "Set the named variables on the service (or turn the module off in "
        "quickscale.yml and run `quickscale apply`), then redeploy. The previous "
        "deployment keeps serving."
    )
    return "\n".join(lines)


def run_preflight() -> tuple[int, str]:
    """Load settings and set up Django, collecting every startup refusal.

    Returns:
        ``(0, message)`` when the serving process would start, else
        ``(EXIT_REFUSED, report)`` naming every failure found.
    """
    from django.core.exceptions import ImproperlyConfigured

    settings_error: str | None = None
    try:
        from django.conf import settings

        # Force the settings module import: the production media and runtime
        # database guards run at import time and raise one error each.
        settings.INSTALLED_APPS  # noqa: B018 - attribute read triggers setup
    except ImproperlyConfigured as exc:
        settings_error = str(exc)
        # Nothing below can run without settings.
        return EXIT_REFUSED, _format_report(settings_error, [], None)

    import django

    from quickscale_core.runtime.conventions import collect_startup_failures

    setup_error: str | None = None
    with collect_startup_failures() as module_failures:
        try:
            django.setup()
        except ImproperlyConfigured as exc:
            setup_error = str(exc)
    if module_failures or setup_error is not None:
        return EXIT_REFUSED, _format_report(None, module_failures, setup_error)
    return 0, "✅ Deploy preflight: settings and module startup checks pass."


def main(argv: list[str] | None = None) -> int:
    """Run the preflight and print its report; return the exit status."""
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        print("usage: python -m quickscale_core.runtime.preflight", file=sys.stderr)
        return 2
    status, report = run_preflight()
    print(report, file=sys.stderr if status else sys.stdout)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
