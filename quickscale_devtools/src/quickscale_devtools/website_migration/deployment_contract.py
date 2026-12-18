"""Railway deployment-contract adoption action for a migrated project."""

from __future__ import annotations

from .model import PendingManualAction, WebsiteMigrationReport


def _deployment_contract_action(
    report: WebsiteMigrationReport,
) -> PendingManualAction | None:
    """Name the production-deployment adoption a migrated project still needs.

    The project contract now carries the pre-deploy command and readiness
    gate, declared in ``.railway/railway.py`` and applied through
    ``railway config plan``/``apply`` by ``quickscale deploy railway``,
    while fresh-first copies the donor's ``settings/production.py`` and router
    unchanged.  A donor that predates the contract therefore lacks a readiness
    route and media guard, and may still carry a legacy ``railway.json`` or
    ``railway.toml`` that would override the IaC-applied settings.
    """
    if report.recipient is None:
        return None

    legacy_files = [
        name
        for name in ("railway.json", "railway.toml")
        if (report.recipient.path / name).exists()
    ]

    package_dir = report.recipient.package_dir
    production_path = package_dir / "settings" / "production.py"
    urls_path = package_dir / "urls.py"
    try:
        production_text = production_path.read_text()
    except OSError:
        production_text = ""
    try:
        urls_text = urls_path.read_text()
    except OSError:
        urls_text = ""

    missing: list[str] = []
    if "readiness" not in urls_text:
        missing.append("the /ready/ route in urls.py")
    if not ("SECURE_REDIRECT_EXEMPT" in production_text and "ready" in production_text):
        missing.append("the /ready/ HTTPS-redirect exemption in settings/production.py")
    if "require_production_media_backend" not in production_text:
        missing.append("the production media refusal in settings/production.py")
    if not missing and not legacy_files:
        return None

    detail = (
        "Adopt the project contract's Railway deployment settings before deploying: "
    )
    if missing:
        detail += (
            "; ".join(missing)
            + ". Copy the current /ready/ view and SECURE_REDIRECT_EXEMPT entry from "
            "the fresh scaffold, and add require_production_media_backend(...) to the "
            "donor production settings (or configure the storage module with S3). "
        )
    if legacy_files:
        detail += (
            "Delete the legacy root "
            + " and ".join(legacy_files)
            + ", which new services refuse and which on an existing service "
            "still overrides the stored settings until 2027-01-01. "
        )
    detail += (
        "Record this adoption step locally with `quickscale update` or "
        "`quickscale apply`. Do not deploy from the throwaway recipient: the single "
        "operator-gated `quickscale deploy railway` runs from the merged candidate after "
        "the smoke checks, review and auto-deploy disable (see the deploy step below)."
    )

    return PendingManualAction(
        action="adopt-production-deployment-contract",
        detail=detail,
        paths=["predeploy.sh", "settings/production.py", "urls.py"],
        rule=(
            "The generated project contract declares predeploy.sh and the /ready/ "
            "gate in .railway/railway.py, applied through `railway config "
            "plan`/`apply`; a migrated donor whose router or production "
            "settings predate that contract must adopt the bounded readiness/media "
            "guard and delete any legacy Config File before deploying."
        ),
    )
