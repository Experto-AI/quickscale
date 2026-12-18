"""Verification-command execution for website migration."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


from .model import (
    VerificationCommandSpec,
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    _append_blocker,
    _append_check,
    _append_completed_step,
    _append_skipped_step,
    _make_report,
    _record_changed_file,
)
from .verification_commands import (
    _append_verification_result,  # noqa: F401  (re-exported for execution)
    _build_verification_subprocess_context,
    _run_verification_command,
)
from .manual_checks import (
    _manual_app_source_failures,
    _manual_completeness_failures,
    _manual_existing_extras_by_app,
    _manual_migration_snapshot,
    _manual_pending_carry_failures,
    _manual_promotion_journal_failure,
    _manual_replay_preservation_failures,
    _record_generated_migration_files,
)
from .planning import _build_pending_manual_actions, _prepare_website_migration_report
from .preflight import _verification_command_specs_for
from .project_apps import (
    _donor_migration_carry_inventory,
    _mount_project_app_urls,
    _project_app_has_donor_migrations,
    _recipient_bound_migration_failures,
    _register_project_apps,
)
from .promotion_paths import ReportPathOperationalError, _validate_report_path
from .recipient_promotion import PromotionLockError, _promotion_lock
from .services import (
    RecipientServicesRun,
    _new_recipient_services_run,
    _spec_needs_recipient_services,
    _start_recipient_services,
    _stop_recipient_services,
)
from ..handoff_prompt import HANDOFF_PROMPT_FILENAME, write_handoff_prompt


_RECIPIENT_INVENTORY_SCRIPT = (
    "import json\n"
    "from django.conf import settings\n"
    "from django.db.migrations.loader import MigrationLoader\n"
    "loader = MigrationLoader(None)\n"
    "inventory = {}\n"
    "for label, name in sorted(loader.disk_migrations):\n"
    "    inventory.setdefault(label, []).append(name)\n"
    "dotted_settings = {}\n"
    "for setting_name in dir(settings):\n"
    "    setting_value = getattr(settings, setting_name)\n"
    "    if (\n"
    "        setting_name.isupper()\n"
    "        and isinstance(setting_value, str)\n"
    "        and '.' in setting_value\n"
    "        and all(part.isidentifier() for part in setting_value.split('.'))\n"
    "    ):\n"
    "        dotted_settings[setting_name] = setting_value\n"
    "print('QS_INVENTORY=' + json.dumps({"
    "'apps': inventory, "
    "'auth_user_model': str(settings.AUTH_USER_MODEL), "
    "'dotted_settings': dotted_settings}))\n"
)


def _parse_loader_apps(payload: object) -> dict[str, set[str]] | str:
    """Validate the loader payload's app inventory, or return its failure."""
    apps_payload = payload.get("apps") if isinstance(payload, dict) else None
    if not isinstance(apps_payload, dict):
        return "recipient inventory loader output is unparseable"
    inventory: dict[str, set[str]] = {}
    for label, names in apps_payload.items():
        if not isinstance(label, str) or not isinstance(names, list):
            return "recipient inventory loader output is unparseable"
        if not all(isinstance(name, str) for name in names):
            return "recipient inventory loader output is unparseable"
        inventory[label] = set(names)
    return inventory


def _parse_loader_dotted_settings(payload: object) -> dict[str, str] | str:
    """Validate the loader payload's dotted settings, or return its failure."""
    dotted_payload = (
        payload.get("dotted_settings") if isinstance(payload, dict) else None
    )
    if dotted_payload is None:
        return {}
    if isinstance(dotted_payload, dict) and all(
        isinstance(name, str) and isinstance(value, str)
        for name, value in dotted_payload.items()
    ):
        return dict(dotted_payload)
    return "recipient inventory loader output is unparseable"


def _recipient_inventory_from_loader(
    report: WebsiteMigrationReport, lock_fd: int | None
) -> tuple[dict[str, set[str]], str, dict[str, str]] | str:
    """Return the recipient-environment migration graph, or its failure.

    Runs Django's ``MigrationLoader`` (disk migrations only, no database
    connection) in the recipient's own environment through ``manage.py shell``
    with stdin closed and the promotion lock inherited, exactly like the
    fail-closed ``makemigrations`` child. Anything short of a valid positive
    inventory verdict — a non-zero exit (the active graph itself rejects,
    for example with ``NodeNotFoundError``), unparseable output, or a
    successful exit carrying no inventory line at all — returns the failure
    detail string, because the active graph is then unproven and the static
    verdict must not substitute for it.
    """
    spec = VerificationCommandSpec(
        display_command="poetry run python manage.py shell -c <recipient inventory>",
        argv=(
            "poetry",
            "run",
            "python",
            "manage.py",
            "shell",
            "-c",
            _RECIPIENT_INVENTORY_SCRIPT,
        ),
        stdin_devnull=True,
    )
    try:
        _working_dir, subprocess_kwargs = _build_verification_subprocess_context(
            report, spec, None, lock_fd=lock_fd
        )
        result = subprocess.run(list(spec.argv), **subprocess_kwargs)  # noqa: S603
    except (OSError, subprocess.SubprocessError) as exc:
        return f"recipient inventory loader could not start: {exc}"
    if result.returncode != 0:
        output_tail = " ".join(((result.stderr or "") + (result.stdout or "")).split())[
            -500:
        ]
        return f"recipient inventory loader exited {result.returncode}: {output_tail}"
    for line in (result.stdout or "").splitlines():
        if not line.startswith("QS_INVENTORY="):
            continue
        try:
            payload = json.loads(line.removeprefix("QS_INVENTORY="))
        except ValueError:
            return "recipient inventory loader output is unparseable"
        auth_user_model = (
            payload.get("auth_user_model") if isinstance(payload, dict) else None
        )
        if not isinstance(auth_user_model, str):
            return "recipient inventory loader output is unparseable"
        inventory = _parse_loader_apps(payload)
        if isinstance(inventory, str):
            return inventory
        dotted_settings = _parse_loader_dotted_settings(payload)
        if isinstance(dotted_settings, str):
            return dotted_settings
        return inventory, auth_user_model, dotted_settings
    return "recipient inventory loader exited 0 without an inventory verdict"


def _enforce_recipient_bound_edges(
    report: WebsiteMigrationReport, lock_fd: int | None
) -> None:
    """Require every carried donor edge to resolve before ``makemigrations``.

    The recipient-environment loader graph is authoritative when it loads:
    its verdict replaces the static inventory verdict in both directions, so
    a static miss the recipient resolves passes and a static pass the active
    recipient settings removed refuses. When the loader ran and failed, the
    active graph is unproven and the check refuses on the loader failure
    (with the static failures as diagnostics) instead of letting the static
    inventory — assembled across settings files the active settings never
    compose — turn the failure into a pass. The loader verdict is obtained
    before any static discovery runs, so a static failure (an inactive
    settings file naming an app the tool process cannot import) can never
    abort or veto it; static findings ride along as diagnostics only on
    loader failure. A donor with no carried migrations needs no graph
    verdict at all, so the loader is not run and the (necessarily empty)
    static verdict stands.
    """
    if report.donor is None or not any(
        _project_app_has_donor_migrations(report.donor.path / app_name)
        for app_name in report.donor.project_apps
    ):
        bound_failures = _recipient_bound_migration_failures(report)
        if bound_failures:
            raise ValueError(
                "Recipient-bound migration graph check failed before makemigrations: "
                + "; ".join(bound_failures)
            )
        return
    loader_inventory = _recipient_inventory_from_loader(report, lock_fd)
    if isinstance(loader_inventory, str):
        bound_failures = [
            "recipient migration loader failed; refusing to substitute the "
            f"static inventory for the active graph: {loader_inventory}",
        ]
        try:
            bound_failures.extend(_recipient_bound_migration_failures(report))
        except Exception as exc:  # noqa: BLE001 - diagnostics must not veto
            bound_failures.append(f"static diagnostics unavailable: {exc}")
    else:
        inventory, auth_user_model, dotted_settings = loader_inventory
        bound_failures = _recipient_bound_migration_failures(
            report,
            inventory_override=inventory,
            auth_user_model_override=auth_user_model,
            swappable_settings_override=dotted_settings,
        )
    if bound_failures:
        raise ValueError(
            "Recipient-bound migration graph check failed before makemigrations: "
            + "; ".join(bound_failures)
        )


def _makemigrations_check_spec(labels: tuple[str, ...]) -> VerificationCommandSpec:
    """Return the fail-closed clean-check spec for the given app labels."""
    return VerificationCommandSpec(
        display_command=(
            "poetry run python manage.py makemigrations "
            + " ".join(labels)
            + " --check --dry-run"
        ),
        argv=(
            "poetry",
            "run",
            "python",
            "manage.py",
            "makemigrations",
            *labels,
            "--check",
            "--dry-run",
        ),
        stdin_devnull=True,
    )


def _verification_command_specs(
    report: WebsiteMigrationReport,
) -> tuple[VerificationCommandSpec, ...]:
    """Return the app-aware verification stack for the report's donor.

    Planning renders its command list from the same builder, so the plan and
    the executed stack agree on the app migration delta command.
    """
    return _verification_command_specs_for(report.donor)


def _run_generation_spec(
    report: WebsiteMigrationReport,
    spec: VerificationCommandSpec,
    services_run: RecipientServicesRun | None,
    *,
    lock_fd: int | None,
    manual_proof: bool,
    preexisting_extras: dict[str, set[str]] | None,
    preexisting_names: dict[str, set[str]],
) -> None:
    """Run one generation spec, accounting its writes on any outcome.

    A generation command that writes its delta and then fails still changed
    the recipient, in fresh-first and manual runs alike: the created files
    are recorded before the failure propagates, so the blocked report names
    what the next retry must reckon with instead of claiming nothing
    changed. Manual runs then prove completeness before ``migrate``.
    """
    try:
        _run_verification_command(report, spec, services_run, lock_fd=lock_fd)
    except Exception:
        _record_generated_migration_files(report, preexisting_names)
        raise
    _record_generated_migration_files(report, preexisting_names)
    if manual_proof:
        _prove_manual_post_generation(
            report,
            labels=spec.argv[5:],
            services_run=services_run,
            lock_fd=lock_fd,
            preexisting_extras=preexisting_extras,
            preexisting_names=preexisting_names,
        )


def _prove_manual_post_generation(
    report: WebsiteMigrationReport,
    *,
    labels: tuple[str, ...],
    services_run: RecipientServicesRun | None,
    lock_fd: int | None,
    preexisting_extras: dict[str, set[str]] | None,
    preexisting_names: dict[str, set[str]] | None = None,
) -> None:
    """Prove completeness after generation and require a clean check.

    Runs between the manual stack's generation spec and ``migrate``: only
    the delta this stack's generation produced may be reused, and a clean
    ``makemigrations --check`` must pass before any writing step ahead of
    ``migrate``. Files generation created are recorded as changed before
    the proof, so a refusal still names what the run wrote.
    """
    if preexisting_names is not None:
        _record_generated_migration_files(report, preexisting_names)
    failures = _manual_completeness_failures(
        report, preexisting_extras=preexisting_extras
    )
    if failures:
        raise ValueError(
            "Manual continuation completeness proof failed under "
            "the promotion lock before migrate: " + "; ".join(failures)
        )
    if labels:
        _run_verification_command(
            report,
            _makemigrations_check_spec(labels),
            services_run,
            lock_fd=lock_fd,
        )


def _execute_verification_stack(
    report: WebsiteMigrationReport,
    *,
    lock_fd: int | None = None,
    manual_continuation: bool = False,
) -> None:
    """Execute the shared verification stack and capture subprocess output.

    The recipient's Compose database service is started lazily under a unique
    run-owned Compose project before the first database-backed command and
    stopped after the stack even when a command fails. After a successful
    teardown, the run removes the volumes whose labels prove that project
    created them plus image-declared volumes the run-owned database container
    mounted outside the model, and leaves no container behind; a failed or
    timed-out teardown keeps the marker and reports the resources it could not
    clean. When the mount evidence cannot be read, the run-owned project, the
    database container and the run marker are preserved for inspection, and
    the report carries the recovery action. A command marked ``pre_port_surface``
    records its non-zero
    exit as a remaining manual action and the stack continues with the next
    command; a non-zero exit from any other command still blocks.
    """
    if report.recipient is None:
        raise ValueError("Recipient snapshot is unavailable.")

    services_run: RecipientServicesRun | None = None
    services_started = False
    bound_checked = False
    # Snapshot before any spec runs: provenance for a reused delta is that
    # it appeared during this stack's generation, never that it merely
    # looks generated when the stack starts.
    preexisting_extras = (
        _manual_existing_extras_by_app(report) if manual_continuation else None
    )
    preexisting_names = (
        _manual_migration_snapshot(report)
        if report.donor is not None and report.recipient is not None
        else {}
    )
    try:
        for spec in _verification_command_specs(report):
            if spec.stdin_devnull and not bound_checked:
                # Recipient-bound proof at the makemigrations point: donor
                # apps are copied and registered and the stack's install
                # specs have already run, so the recipient-environment loader
                # graph is authoritative before generation.
                _enforce_recipient_bound_edges(report, lock_fd)
                bound_checked = True
            if not services_started and _spec_needs_recipient_services(spec):
                # Flag before starting so a partially started stack is still
                # cleaned up by the finally block.
                services_run = _new_recipient_services_run(report)
                services_started = True
                _append_completed_step(
                    report,
                    step="start-recipient-services",
                    detail=_start_recipient_services(report, services_run),
                )
            if spec.stdin_devnull:
                # Generation (delta or initial) runs with dependencies
                # installed; its writes are accounted on any outcome, then
                # completeness is proved and a clean check required before
                # any writing generation step could run ahead of migrate.
                _run_generation_spec(
                    report,
                    spec,
                    services_run,
                    lock_fd=lock_fd,
                    manual_proof=manual_continuation,
                    preexisting_extras=preexisting_extras,
                    preexisting_names=preexisting_names,
                )
            else:
                _run_verification_command(report, spec, services_run, lock_fd=lock_fd)
    finally:
        if services_started and services_run is not None:
            teardown = _stop_recipient_services(services_run)
            report.recipient_services_teardown = teardown
            if teardown.completed:
                detail = (
                    "No run-owned Compose resources were started; nothing to clean up."
                    if not services_run.resources_may_exist
                    else "Stopped the run-owned recipient Compose project and removed "
                    "its owned networks and volumes."
                )
                _append_completed_step(
                    report,
                    step="stop-recipient-services",
                    detail=detail,
                )
            else:
                _append_skipped_step(
                    report,
                    step="stop-recipient-services",
                    detail=(
                        "Recipient Docker Compose cleanup did not complete: "
                        f"{teardown.detail}"
                    ),
                )

    failed_pre_port = [
        result
        for result in report.verification_results
        if result.status == "failed" and result.pre_port_surface
    ]
    detail = f"Executed {len(report.verification_results)} verification commands."
    if failed_pre_port:
        detail += (
            " Recorded pre-port surface failures as remaining manual actions: "
            + ", ".join(result.command for result in failed_pre_port)
            + "."
        )
    else:
        detail += " Every command passed."
    _append_completed_step(report, step="run-verification-stack", detail=detail)


def _report_path_failure(
    inputs: WebsiteMigrationInput, exc: Exception
) -> WebsiteMigrationReport:
    """Build the structured blocked report for an unverifiable destination."""
    report = _make_report(inputs, phase="admission")
    detail = f"Could not verify the report destination: {exc}"
    _append_check(report, name="report-path", status="failed", detail=detail)
    _append_blocker(report, detail)
    report.pending_manual_actions = _build_pending_manual_actions(report)
    return report


def _admit_journal_dependent_report_path(
    inputs: WebsiteMigrationInput,
) -> tuple[Path | None, WebsiteMigrationReport | None]:
    """Re-check the journal-dependent report reservation, reporting I/O failures."""
    if inputs.report_path is None:
        return None, None
    try:
        return _validate_report_path(inputs), None
    except (ReportPathOperationalError, OSError) as exc:
        return None, _report_path_failure(inputs, exc)


def _replay_earlier_carry_stations(report: WebsiteMigrationReport) -> None:
    """Complete the deterministic carry stations under the lock.

    The fresh-first handlers are idempotent for a recipient the interrupted
    run already carried: identity reconciliation and the rewrite no-op once
    applied, copies re-copy byte-identical donor files, and the merge/port
    stations re-derive their work from the current recipient files. The
    app-copy station is not replayed — the source proof has already proved
    that copy complete, and wholesale recopying would discard preserved
    recipient files the proof just refused over. Registration/mounting
    keeps its existing completion step after this replay.
    """
    from . import execution as migration_execution

    handlers = [
        migration_execution._execute_identity_reconciliation,
        migration_execution._execute_copy_custom_router_and_pages,
        migration_execution._execute_copy_custom_components_and_utilities,
        migration_execution._execute_copy_selected_django_files,
        migration_execution._execute_rewrite_pre_facade_production_settings,
        migration_execution._execute_sync_missing_path_dependencies,
        migration_execution._execute_merge_frontend_dependencies,
        migration_execution._execute_port_donor_design,
    ]
    for handler in handlers:
        handler(report)


def _execute_manual_continuation_locked(
    report: WebsiteMigrationReport, *, lock_fd: int | None
) -> None:
    """Run the locked manual continuation proof sequence on a prepared report.

    The caller holds the recipient promotion lock for the whole sequence.
    A promotion journal beside the recipient refuses first, untouched, for
    iterate recovery to classify. The carried app source and donor
    migration completeness are proved before any verification command
    runs, any interrupted app
    registration/URL-mount wiring is completed idempotently, and the
    verification stack then prepares the recipient environment
    (lock/install specs), enforces the recipient-bound graph, generates any
    missing delta or initial migration through the fail-closed
    ``makemigrations``, re-proves completeness against that output, requires
    ``makemigrations --check`` clean, and only then runs ``migrate`` — all
    under the same lock, with no writing generation step between the final
    check and ``migrate``.
    """
    if report.donor is None or report.recipient is None:
        raise ValueError("Donor and recipient snapshots are required.")
    journal_failure = _manual_promotion_journal_failure(report.recipient.path)
    if journal_failure is not None:
        raise ValueError(f"Manual continuation refused: {journal_failure}")
    source_failures = _manual_app_source_failures(report)
    if source_failures:
        raise ValueError(
            "Manual continuation app source proof failed under the promotion "
            "lock: " + "; ".join(source_failures)
        )
    failures = _manual_completeness_failures(report)
    if failures:
        raise ValueError(
            "Manual continuation completeness proof failed under the promotion "
            "lock: " + "; ".join(failures)
        )
    if report.donor.project_apps:
        inventory = (
            "; ".join(_donor_migration_carry_inventory(report.donor)) or "(none)"
        )
        _append_completed_step(
            report,
            step="copy-project-owned-apps",
            detail=(
                "Proved donor project-owned apps complete in the recipient: "
                f"{', '.join(report.donor.project_apps)}. "
                f"Donor migration carry: {inventory}."
            ),
        )
    preservation_failures = _manual_replay_preservation_failures(report)
    if preservation_failures:
        raise ValueError(
            "Manual continuation refused: carry replay would destroy "
            "recipient work; preserve the named file(s) outside the tree or "
            "remove them deliberately, then rerun manual continuation: "
            + "; ".join(preservation_failures)
        )
    _replay_earlier_carry_stations(report)
    pending_carry = _manual_pending_carry_failures(report)
    if pending_carry:
        raise ValueError(
            "Manual continuation refused: unfinished carry work remains "
            "after app wiring; complete the named stations by hand, then "
            "rerun manual continuation: " + "; ".join(pending_carry)
        )
    if report.donor.project_apps:
        # An interruption between registration and URL mounting leaves the
        # recipient tracked-dirty with the app unmounted; completing the
        # idempotent wiring under the same lock is part of the documented
        # continuation, never verification over a half-wired carry.
        registration_detail = _register_project_apps(report)
        mount_detail = _mount_project_app_urls(report)
        _append_completed_step(
            report,
            step="register-and-mount-project-owned-apps",
            detail=f"{registration_detail} {mount_detail}",
        )
    _execute_verification_stack(report, lock_fd=lock_fd, manual_continuation=True)
    report.phase = "manual-continuation-executed"
    report.status = "ready"
    _append_completed_step(
        report,
        step="manual-continuation",
        detail=(
            "Refused beside any promotion journal, proved donor migration "
            "completeness under the promotion lock, completed any interrupted "
            "app registration/URL-mount wiring, prepared the recipient "
            "environment, enforced the recipient-bound graph, generated any "
            "missing delta or initial migration, required makemigrations "
            "--check clean, and ran the verification stack through migrate "
            "under the same lock."
        ),
    )


def run_manual_continuation(
    inputs: WebsiteMigrationInput,
    admitted_report_path: Path | None = None,
) -> WebsiteMigrationReport:
    """Continue an interrupted migration by hand under the promotion lock.

    This is the shipped manual route for a tracked-dirty in-place
    interruption whose bare retry refuses at the clean-tree guard: the
    promotion lock is acquired before the completeness proof or any carry
    mutation, and held through delta completion, ``makemigrations --check``,
    and the verification stack's ``migrate``.
    """
    if inputs.dry_run or not inputs.recipient.parent.is_dir():
        report = _prepare_website_migration_report(inputs, execution_intent="run")
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report
    try:
        with _promotion_lock(inputs.recipient) as lock_fd:
            locked_destination, failure = _admit_journal_dependent_report_path(inputs)
            if failure is not None:
                return failure
            if (
                inputs.report_path is not None
                and locked_destination != admitted_report_path
            ):
                raise ValueError(
                    "REPORT_PATH changed after admission: "
                    f"admitted {admitted_report_path}, now {locked_destination}"
                )
            report = _prepare_website_migration_report(inputs, execution_intent="run")
            if report.blockers:
                report.pending_manual_actions = _build_pending_manual_actions(report)
                return report
            try:
                _execute_manual_continuation_locked(report, lock_fd=lock_fd)
                if report.status == "ready":
                    report.pending_manual_actions = _build_pending_manual_actions(
                        report
                    )
                    prompt_path = write_handoff_prompt(report)
                    _record_changed_file(report, prompt_path)
                    _append_completed_step(
                        report,
                        step="write-handoff-prompt",
                        detail=(
                            f"Wrote {HANDOFF_PROMPT_FILENAME} into the recipient "
                            f"with {len(report.pending_manual_actions)} remaining "
                            "manual actions."
                        ),
                    )
            except Exception as exc:
                report.phase = "manual-continuation-failed"
                report.status = "blocked"
                _append_blocker(report, f"manual-continuation failed: {exc}")
            report.pending_manual_actions = _build_pending_manual_actions(report)
            return report
    except PromotionLockError as exc:
        report = _make_report(inputs, phase="admission")
        detail = str(exc)
        _append_check(report, name="promotion-lock", status="failed", detail=detail)
        _append_blocker(report, detail)
        report.pending_manual_actions = _build_pending_manual_actions(report)
        return report
