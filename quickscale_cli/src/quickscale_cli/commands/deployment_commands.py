"""Deployment commands for production platforms.

The implementation lives in private sibling modules grouped by concern
(``_deploy_steps``, ``_deploy_service_config``); this module owns the public command surface, re-exports public names for
unchanged import paths, and resolves collaborators through the sibling modules
that define them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path as Path

import click as click
import yaml

from quickscale_cli.cli_help import QuickScaleGroup
from quickscale_cli.commands.contract_vintage import (
    enforce_shipped_contract_vintage as enforce_shipped_contract_vintage,
    record_confirmed_adoption as record_confirmed_adoption,
)
from quickscale_core.utils.regular_file import (
    ProjectInputError as ProjectInputError,
    read_regular_bytes as read_regular_bytes,
)
from quickscale_core.contracts.adoption_checks import (
    package_proof_problems_by_id,
    recorded_package_proof_failures,
)
from quickscale_core.generator.runtime_database import (
    QS_RUNTIME_DB_ROLE as QS_RUNTIME_DB_ROLE,
)
from quickscale_core.project_state import ProjectStateManager as ProjectStateManager
from quickscale_core.project_state_legacy import state_data_has_consolidated_sections
from quickscale_core.schema.state_schema import StateError as StateError

from quickscale_cli.utils.railway_utils import (
    check_poetry_lock_consistency as check_poetry_lock_consistency,
    check_railway_cli_version as check_railway_cli_version,
    check_uncommitted_changes as check_uncommitted_changes,
    deploy_railway_service as deploy_railway_service,
    fix_poetry_lock as fix_poetry_lock,
    generate_django_secret_key as generate_django_secret_key,
    generate_railway_domain as generate_railway_domain,
    get_app_service_name as get_app_service_name,
    get_railway_cli_version as get_railway_cli_version,
    get_railway_variables as get_railway_variables,
    install_railway_cli as install_railway_cli,
    is_npm_installed as is_npm_installed,
    is_railway_authenticated as is_railway_authenticated,
    is_railway_cli_installed as is_railway_cli_installed,
    is_railway_project_initialized as is_railway_project_initialized,
    link_database_to_service as link_database_to_service,
    login_railway_cli_browserless as login_railway_cli_browserless,
    run_railway_command as run_railway_command,
    set_railway_variables_batch as set_railway_variables_batch,
    upgrade_railway_cli as upgrade_railway_cli,
    verify_dockerfile as verify_dockerfile,
    verify_no_railway_config_file as verify_no_railway_config_file,
    verify_railway_dependencies as verify_railway_dependencies,
)
from quickscale_cli.commands._deploy_service_config import (
    runtime_database_url as runtime_database_url,
)
from quickscale_cli.commands._deploy_package import (
    _deploy_settings_package as _deploy_settings_package,
    _refuse_snapshot_package_disagreement as _refuse_snapshot_package_disagreement,
    _snapshot_desired_package as _snapshot_desired_package,
    _stateless_deploy_package as _stateless_deploy_package,
)
import quickscale_cli.commands.contract_vintage as _contract_vintage
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_core.advisory_lock as _advisory_lock
import quickscale_core.project_state_manager as _project_state_manager
import quickscale_core.schema.state_schema as _state_schema
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.commands._deploy_steps as _deploy_steps
import quickscale_cli.commands._deploy_service_config as _deploy_service_config


_SNAPSHOT_FILES = (
    "railway.json",
    "railway.toml",
    ".railway/railway.py",
    "Dockerfile",
    ".dockerignore",
    "predeploy.sh",
    "start.sh",
    "gunicorn.conf.py",
    "pyproject.toml",
    "poetry.lock",
    "quickscale.yml",
    ".quickscale/state.yml",
)

# Read-through compatibility inputs.  They are admitted only while the
# authoritative state still lacks consolidated sections; otherwise the state
# manager ignores them, so a leftover or unreadable copy must not refuse a
# deployment.
_LEGACY_STATE_INPUTS = (
    ".quickscale/config.yml",
    ".quickscale/file_hashes.yml",
)


def _state_document_uses_legacy_inputs(state_bytes: bytes | None) -> bool:
    """Return True when read-through import can consume the legacy inputs."""
    if state_bytes is None:
        return False
    try:
        data = yaml.safe_load(state_bytes.decode("utf-8"))
    except UnicodeDecodeError, yaml.YAMLError:
        return False
    if not isinstance(data, dict):
        return False
    return not state_data_has_consolidated_sections(data)


def _read_snapshot_file(project_path: Path, relative: str) -> bytes | None:
    """Read one admitted regular input, distinguishing absence from a refusal."""
    try:
        return read_regular_bytes(project_path / relative)
    except ProjectInputError as error:
        raise click.ClickException(
            f"The project input {relative} cannot be read: {error}"
        ) from error


def _admitted_project_snapshot(project_path: Path) -> dict[str, bytes | None]:
    """Capture the deployment inputs the preflight validates and the state it reads."""
    return {
        relative: _read_snapshot_file(project_path, relative)
        for relative in _SNAPSHOT_FILES
    }


def _verify_package_proof_after_lock_repair(
    state: _state_schema.QuickScaleState | None,
    project_path: Path,
    *,
    acknowledged: bool,
    confirming: bool,
) -> None:
    """Refuse deploy when the approved lock repair broke effective package proof.

    The preflight proved package steps against the lockfile admitted at
    admission; the operator-approved repair may have replaced it.  The
    proof is rechecked against the repaired lock before any confirmation
    records adoption or Railway setup begins.  An acknowledged plain run
    keeps its one-invocation bypass; a confirmation refuses, exactly as
    over a failing adopted check.  Recorded ids are never discarded.
    Recorded tokens classify through the shared credit resolution, so a
    step credited by its release key or its legacy id is reported once,
    by the pass that owns it.  Both passes judge the same actionable
    window enforcement uses (the covering-scalar floor window for an
    absent recorded contract; read-only diagnostics keep the all-steps
    window), and the refusal lists each failure in declaration order.
    """
    if state is None or (acknowledged and not confirming):
        return
    declared = _contract_vintage.load_declared_project_steps()
    steps = _contract_vintage.adoption_window_steps(declared, state)
    credit = _contract_vintage.contract_token_credit(
        state.project.adopted_contract_steps,
        declared,
        _contract_vintage._shipped_declaration_vintage_entries(),
    )
    adopted = _contract_vintage.credited_step_ids(steps, credit)
    lines_by_id: dict[str, str] = {}
    for failure in recorded_package_proof_failures(
        steps, project_path, adopted_steps=adopted
    ):
        lines_by_id[failure.step_id] = f"  \u2022 {failure.step_id}: {failure.reason}"
    unrecorded = [
        step
        for step in steps
        if step.step_class == "package" and step.id not in adopted
    ]
    for step_id, problems in package_proof_problems_by_id(
        unrecorded, project_path
    ).items():
        lines_by_id[step_id] = f"  \u2022 {step_id}: {'; '.join(problems)}"
    lines = [lines_by_id[step.id] for step in steps if step.id in lines_by_id]
    if lines:
        recovery = (
            _contract_vintage._pending_module_recovery_lines(credit, state.modules)
            if confirming
            else []
        )
        raise click.ClickException(
            "\n".join(
                [
                    "Cannot deploy: a package step's effective pin proof no longer "
                    "holds against the approved lockfile.",
                    *lines,
                    "Restore the locked and installed quickscale-core/"
                    "quickscale-ui versions so they agree, then re-run deploy.",
                    *recovery,
                ]
            )
        )


def _verify_admitted_snapshot(
    project_path: Path,
    snapshot: dict[str, bytes | None],
    lock: _advisory_lock.AdvisoryLock,
) -> None:
    """Refuse dispatch when the admitted inputs or the lock acquisition changed."""
    state_input = ".quickscale/state.yml"
    changed = [
        relative
        for relative, expected in snapshot.items()
        if relative != state_input
        and _read_snapshot_file(project_path, relative) != expected
    ]
    # The destination state is checked after the broader witness scan so an
    # edit during that scan cannot be masked by an earlier match.
    if (
        state_input in snapshot
        and _read_snapshot_file(project_path, state_input) != snapshot[state_input]
    ):
        changed.append(state_input)
    if changed:
        raise click.ClickException(
            "The project snapshot changed while deployment preflight ran: "
            f"{', '.join(changed)}. Re-run 'quickscale deploy railway' so it "
            "deploys the admitted project snapshot."
        )
    # Ownership is the last check: a loss while the inputs were scanning must
    # still refuse the dispatch that follows this call.
    if not lock.verify_ownership():
        raise click.ClickException(
            "The project operation lock is no longer held by this deployment. "
            "Re-run 'quickscale deploy railway' after checking for a competing "
            "project operation."
        )


def _admit_project_snapshot(
    project_path: Path,
) -> tuple[_state_schema.QuickScaleState | None, dict[str, bytes | None]]:
    """Capture the admitted inputs and parse state from those exact bytes.

    The legacy compatibility inputs join the snapshot only while read-through
    import can consume them: consolidated state ignores them, so an inert
    leftover cannot refuse the deployment.  A live state or legacy input that
    changed while it was parsed refuses before any contract or remote work.
    """
    snapshot = _admitted_project_snapshot(project_path)
    legacy_inputs: tuple[str, ...] = ()
    if _state_document_uses_legacy_inputs(snapshot[".quickscale/state.yml"]):
        legacy_inputs = _LEGACY_STATE_INPUTS
        for relative in legacy_inputs:
            snapshot[relative] = _read_snapshot_file(project_path, relative)
    try:
        state = _project_state_manager.ProjectStateManager(project_path).load_state(
            admitted=True,
            state_bytes=snapshot[".quickscale/state.yml"],
            legacy_config_bytes=snapshot.get(".quickscale/config.yml"),
            legacy_hashes_bytes=snapshot.get(".quickscale/file_hashes.yml"),
        )
    except (_state_schema.StateError, OSError) as error:
        raise click.ClickException(
            f"Unable to read project state for the contract-vintage check: {error}"
        ) from error
    if (
        _read_snapshot_file(project_path, ".quickscale/state.yml")
        != snapshot[".quickscale/state.yml"]
    ):
        raise click.ClickException(
            "The project state changed while deployment admission read it. "
            "Re-run 'quickscale deploy railway'."
        )
    for relative in legacy_inputs:
        if _read_snapshot_file(project_path, relative) != snapshot[relative]:
            raise click.ClickException(
                "The project state changed while deployment admission read it. "
                f"Re-run 'quickscale deploy railway'. Changed: {relative}"
            )
    _refuse_snapshot_package_disagreement(state, snapshot)
    # A known pre-floor project stops here with the intermediate-path
    # instruction on every deploy, confirming or not, before any
    # declared-check witness is read into the snapshot: a repurposed
    # retired-only target (even a directory where a file was declared)
    # must not mask the prescribed refusal with a witness error.
    # At-floor and unknown-vintage projects continue into snapshot
    # verification and, when confirming, verified recording.
    # Loose state doubles may not carry the recorded contract; they take
    # the unknown-vintage path like a legacy project.
    recorded_contract = (
        getattr(state.project, "project_contract", None) if state is not None else None
    )
    if state is not None:
        floor = _contract_vintage.load_direct_upgrade_floor()
        if _contract_vintage.direct_upgrade_floor_below(recorded_contract, floor):
            _contract_vintage._print_below_direct_upgrade_floor(
                recorded_contract or "unknown (legacy project)",
                str(floor),
                "'quickscale deploy railway'",
            )
            raise click.Abort()
    admitted_inputs = list(snapshot)
    package = state.project.package if state is not None else None
    if package is None:
        # No recorded state: admitted YAML/Dockerfile evidence binds the
        # selection instead of guessing from the service name.
        package = _stateless_deploy_package(snapshot)
    admitted_inputs.extend(
        _contract_vintage.declared_check_target_paths(
            package, recorded_contract, state=state
        )
    )
    if package:
        admitted_inputs.append(f"{package}/settings/production.py")
    admitted_inputs.extend(
        (
            "frontend/package.json",
            "frontend/pnpm-lock.yaml",
            "frontend/pnpm-workspace.yaml",
            "frontend/tsconfig.json",
            "frontend/vite.config.ts",
            "frontend/.env",
            "frontend/.env.local",
            "frontend/.env.production",
            "frontend/.env.production.local",
        )
    )
    if snapshot["pyproject.toml"] is not None:
        admitted_inputs.extend(
            _railway_project._poetry_metadata_paths(snapshot["pyproject.toml"])
        )
    for relative in dict.fromkeys(admitted_inputs):
        if relative not in snapshot:
            snapshot[relative] = _read_snapshot_file(project_path, relative)
    return state, snapshot


def _refuse_pre_lock_blockers(project_path: Path) -> None:
    """Refuse deploy before the admission lock is created.

    A pending module update or a stateless package conflict refuses
    before the lock creates ``.quickscale/``; admission re-proves
    the snapshot under lock.
    """
    if _module_update_journal._update_journal_path(project_path).exists():
        raise click.ClickException(
            "An interrupted module update is pending. Run 'quickscale update' "
            "to restore the recorded module set before deploying."
        )
    # A stateless package conflict refuses before the lock creates
    # .quickscale/; admission re-proves it from the snapshot under lock.
    if _read_snapshot_file(project_path, ".quickscale/state.yml") is None:
        _stateless_deploy_package(
            {
                "quickscale.yml": _read_snapshot_file(project_path, "quickscale.yml"),
                "Dockerfile": _read_snapshot_file(project_path, "Dockerfile"),
            }
        )


def _resolve_railway_target(
    project_path: Path,
    project_name: str | None,
    *,
    acknowledge_contract_vintage: bool,
    confirm_contract_adoption: bool,
) -> tuple[str, str]:
    """Return the app service and retry flags, refusing an unproved target."""
    if project_name is None:
        project_name = project_path.name
    app_service = _railway_project.get_app_service_name(project_name)

    # The --project-name override selects the app service independently
    # of the generated IaC file, so a conflicting name refuses here,
    # before any remote setup creates or writes the wrong service.  The
    # admitted IaC file itself is validated here too: a missing,
    # malformed, or service-less file refuses before remote setup can
    # create a project or service for a definition that cannot apply.
    iac_file = project_path / ".railway" / "railway.py"
    retry_flags = ""
    if acknowledge_contract_vintage:
        retry_flags += " --acknowledge-contract-vintage"
    if confirm_contract_adoption:
        retry_flags += " --confirm-contract-adoption"
    if not iac_file.is_file():
        raise click.ClickException(
            "The generated Railway IaC file .railway/railway.py is missing, so "
            "the deploy cannot prove its target service. Adopt the file "
            "(contract step 'railway-python-service-settings': create "
            ".railway/railway.py declaring the service settings from the project "
            f"contract), then re-run 'quickscale deploy railway "
            f"--project-name {app_service}{retry_flags}'. Nothing was applied."
        )
    declared_service = _deploy_service_config._declared_iac_service_name(
        iac_file, app_service, retry_flags
    )
    if declared_service != app_service:
        raise click.ClickException(
            f".railway/railway.py declares the service "
            f"{declared_service!r}, but this deploy targets "
            f"{app_service!r}; applying it would configure a "
            "different service than the upload. Rename the declared "
            f"service in .railway/railway.py to {app_service!r} (and "
            "its PARTIAL when the partial names the service), or "
            f"re-run without --project-name from the project "
            f"directory named {declared_service!r}. Nothing was "
            "applied or created."
        )
    return app_service, retry_flags


def _run_lock_check_and_adoption(
    project_path: Path,
    state: _state_schema.QuickScaleState | None,
    snapshot: dict[str, bytes | None],
    lock: _advisory_lock.AdvisoryLock,
    app_service: str,
    retry_flags: str,
    *,
    verify: Callable[[], None],
    acknowledge_contract_vintage: bool,
    confirm_contract_adoption: bool,
) -> _state_schema.QuickScaleState | None:
    """Run pre-flight and lock checks, then record a confirmed adoption.

    The adoption is recorded after the lock repair and its proof
    recheck, so confirmation never records against the pre-repair lock,
    and under the admission lock.  *snapshot* is mutated in place with
    exactly the bytes this invocation proved; the possibly replaced
    *state* is returned.
    """
    # Step 0: Pre-flight checks
    click.echo("\n🔍 Running pre-flight checks...")
    _deploy_steps._check_uncommitted_changes_step()
    _deploy_steps._verify_railway_files_step(app_service, retry_flags)
    _deploy_steps._verify_dependencies_step()
    poetry_metadata = (
        {
            relative: snapshot.get(relative)
            for relative in _railway_project._poetry_metadata_paths(
                snapshot["pyproject.toml"]
            )
        }
        if snapshot["pyproject.toml"] is not None
        else {}
    )
    repaired_poetry_lock = _deploy_steps._check_poetry_lock_step(
        verify=verify,
        pyproject_bytes=snapshot["pyproject.toml"],
        lock_bytes=snapshot["poetry.lock"],
        admitted=True,
        metadata_bytes=poetry_metadata,
    )
    if isinstance(repaired_poetry_lock, bytes):
        # The operator approved the one local repair; exactly the bytes the
        # step read back are the admitted output. Other edits stay refused.
        snapshot["poetry.lock"] = repaired_poetry_lock
        _verify_package_proof_after_lock_repair(
            state,
            project_path,
            acknowledged=acknowledge_contract_vintage or confirm_contract_adoption,
            confirming=confirm_contract_adoption,
        )
    # Record the confirmed adoption after the lock repair and its proof
    # recheck, so confirmation never records against the pre-repair lock,
    # and under the admission lock so the write cannot overwrite a
    # concurrent change.
    if confirm_contract_adoption:
        _verify_admitted_snapshot(project_path, snapshot, lock)
        adoption = _contract_vintage.record_confirmed_adoption(
            project_path,
            operation="deploy",
            lock=lock,
            expected_state_bytes=snapshot[".quickscale/state.yml"],
            verify_state_bytes=True,
            verify_project=verify,
            admitted=True,
            admitted_state_bytes=snapshot[".quickscale/state.yml"],
            legacy_config_bytes=snapshot.get(".quickscale/config.yml"),
            legacy_hashes_bytes=snapshot.get(".quickscale/file_hashes.yml"),
        )
        if adoption.state is not None:
            state = adoption.state
        # Advance the expected bytes only from the write this invocation
        # proved, never from a fresh disk read after return.
        if adoption.written_state_bytes is not None:
            snapshot[".quickscale/state.yml"] = adoption.written_state_bytes
    return state


@click.group(cls=QuickScaleGroup)
def deploy() -> None:
    """Deployment commands for production platforms."""
    pass


@deploy.command()
@click.option(
    "--project-name",
    help=(
        "Railway app service name (derived from directory name if not "
        "provided); must match the service declared in .railway/railway.py"
    ),
)
@click.option(
    "--acknowledge-contract-vintage",
    is_flag=True,
    help="Proceed after manually adopting the required generated deployment files.",
)
@click.option(
    "--confirm-contract-adoption",
    is_flag=True,
    help=(
        "Record the generated-project contract steps that verify — the "
        "manual steps whose content/hash check passes, the informational "
        "steps, and any package step the effective lockstep pin state "
        "(declared core/UI bounds, poetry.lock, installed distributions) proves — in "
        ".quickscale/state.yml and proceed for this invocation. "
        "A manual step whose check fails stays unrecorded and is named. "
        "Deploy rewrites no managed file or region, so those steps stay "
        "pending for apply or update."
    ),
)
def railway(
    project_name: str | None,
    acknowledge_contract_vintage: bool,
    confirm_contract_adoption: bool,
) -> None:
    """
    Deploy project to Railway with automated setup.

    This command uses the project contract as the settings source:
    - the contract's Railway service settings, declared in .railway/railway.py,
      are applied through ``railway config plan``/``apply`` before the upload;
      a plan that destroys an undeclared resource and a legacy root
      railway.json or railway.toml are refused
    - ./predeploy.sh provisions the runtime role, runs migrations and the cache
      table before the deployment
    - ./start.sh strips the superuser database URLs and starts Gunicorn under
      the restricted role
    - Public domain is generated when Railway returns one; when none is
      confirmed the deploy reports it unconfirmed with check-first
      guidance and leaves ALLOWED_HOSTS unchanged, and ALLOWED_HOSTS is
      set from the confirmed domain when one was obtained
    """
    project_path = Path.cwd()
    _refuse_pre_lock_blockers(project_path)
    # One admission acquisition covers the local adoption write and the remote
    # phase: a journal or recovery ledger another command left after the
    # pre-lock check above refuses under the lock, and a competing operation
    # cannot start while this deployment runs.
    lock = _advisory_lock.AdvisoryLock(project_path, operation="deploy")
    try:
        try:
            lock.acquire()
        except _advisory_lock.AdvisoryLockContentionError as error:
            click.secho(f"❌ {error}", fg="red", err=True)
            raise click.Abort() from error
        _operation_admission.enforce_project_admission(project_path, operation="deploy")
        # An earlier submission whose command did not complete stays
        # unreconciled across invocations: refuse before any remote setup
        # until the operator reconciles it in the Railway dashboard.
        _deploy_service_config._refuse_unreconciled_deploy_submission(project_path)
        state, snapshot = _admit_project_snapshot(project_path)

        def _verify_admission() -> None:
            _verify_admitted_snapshot(project_path, snapshot, lock)

        _contract_vintage.enforce_shipped_contract_vintage(
            state,
            state.modules if state else (),
            operation="'quickscale deploy railway'",
            acknowledged=acknowledge_contract_vintage or confirm_contract_adoption,
            confirming=confirm_contract_adoption,
            project_path=project_path,
            # Deploy installs nothing, so a recorded package step whose
            # effective proof broke refuses here instead of passing silently.
            check_recorded_package_proof=True,
        )

        click.echo("🚀 Deploying to Railway...")

        app_service, retry_flags = _resolve_railway_target(
            project_path,
            project_name,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
            confirm_contract_adoption=confirm_contract_adoption,
        )

        state = _run_lock_check_and_adoption(
            project_path,
            state,
            snapshot,
            lock,
            app_service,
            retry_flags,
            verify=_verify_admission,
            acknowledge_contract_vintage=acknowledge_contract_vintage,
            confirm_contract_adoption=confirm_contract_adoption,
        )

        # A stale preflight must not reach the first Railway call: a changed
        # input or a lost lock acquisition refuses here.
        _verify_admitted_snapshot(project_path, snapshot, lock)

        # Step 1: Check Railway CLI installation
        click.echo("\n🔧 Checking Railway CLI...")
        _deploy_steps._ensure_railway_cli_step()

        # Step 2: Check Railway authentication
        click.echo("\n🔐 Checking Railway authentication...")
        _deploy_steps._ensure_railway_auth_step(verify=_verify_admission)

        # Long setup prompts can outlive the admission; re-prove the lock and
        # inputs before the first mutating setup dispatch.
        _verify_admitted_snapshot(project_path, snapshot, lock)

        # Step 3: Initialize Railway project if needed
        _deploy_steps._init_railway_project_step(verify=_verify_admission)

        # Step 4: Read app state before any re-deploy mutation
        app_service_exists = _deploy_steps._app_service_exists_step(app_service)
        existing_vars = (
            _deploy_service_config._existing_service_variables(app_service)
            if app_service_exists
            else None
        )
        # Refuse a service that still carries any retired name before creating
        # or linking any remote resource, so the live runtime-role password is
        # never rotated and the push cannot fail at predeploy.
        _deploy_service_config._refuse_retired_service_variables(existing_vars)
        # Sealed live settings must refuse here, before PostgreSQL setup,
        # linking, domain generation or any variable write: redeploy
        # cannot preserve a value it cannot read.
        _deploy_service_config._refuse_sealed_deploy_settings(existing_vars)

        _verify_admitted_snapshot(project_path, snapshot, lock)

        # Step 5: Check for PostgreSQL service
        click.echo("\n🗄️  Setting up PostgreSQL database...")
        postgres_service = _deploy_steps._setup_postgres_step(verify=_verify_admission)

        # Step 6: Create a first-deploy app service, then read its empty live state
        if not app_service_exists:
            _verify_admitted_snapshot(project_path, snapshot, lock)
            click.echo(f"\n📦 Creating application service: {app_service}...")
            _deploy_steps._create_app_service_step(
                app_service, verify=_verify_admission
            )
            existing_vars = _deploy_service_config._existing_service_variables(
                app_service
            )
            _deploy_service_config._refuse_retired_service_variables(existing_vars)

        # Step 6c: Prove the live app service is the one the IaC file
        # declares (exact name), read-only, before the database link,
        # domain and variable writes resolve the name case-insensitively.
        _verify_admitted_snapshot(project_path, snapshot, lock)
        click.echo("\n🔍 Proving the Railway target service...")
        railway_link = _deploy_service_config._prove_railway_target(
            app_service, retry_flags=retry_flags
        )

        # Step 7: Link DATABASE_URL from PostgreSQL to app service.
        # A failed link attempt is proved against the variable's stored
        # (unrendered) definition: only the exact reference the link step
        # writes counts, never the resolved connection string it renders
        # to. Anything else refuses here, before the variable writes and
        # the IaC apply that can itself trigger a deployment.
        _verify_admitted_snapshot(project_path, snapshot, lock)
        click.echo("\n🔗 Linking DATABASE_URL to app service...")
        database_linked = _deploy_steps._link_database_step(
            app_service,
            postgres_service,
            verify=_verify_admission,
            project_id=railway_link.project_id,
            environment_id=railway_link.environment_id,
            service_id=railway_link.service_id,
            retry_flags=retry_flags,
        )
        if not database_linked:
            try:
                definition = _railway_project.get_railway_variable_definition(
                    railway_link.project_id,
                    railway_link.environment_id,
                    railway_link.service_id,
                    "DATABASE_URL",
                )
            except ValueError as error:
                raise click.ClickException(
                    "Unable to prove the DATABASE_URL link from its stored "
                    f"definition: {error}; nothing was deployed."
                ) from error
            database_linked = definition == (
                f"${{{{{postgres_service}.DATABASE_URL}}}}"
            )
        if not database_linked:
            raise click.ClickException(
                f"DATABASE_URL is not linked to the {postgres_service} service, "
                "so the deploy cannot prove the app can boot; nothing was "
                "deployed. Link it with: railway variable set "
                f"'DATABASE_URL=${{{{{postgres_service}.DATABASE_URL}}}}' "
                f"--project {railway_link.project_id} --environment {railway_link.environment_id} --service {railway_link.service_id} --skip-deploys (single quotes, so the shell does "
                "not expand the reference). Then re-run "
                f"'quickscale deploy railway --project-name {app_service}{retry_flags}'."
            )

        # Step 8: Generate public domain first
        click.echo("\n🌐 Generating public domain...")
        domain_name = _deploy_steps._generate_domain_step(
            app_service,
            verify=_verify_admission,
            target_selector=(
                f"--project {railway_link.project_id} "
                f"--environment {railway_link.environment_id} "
                f"--service {railway_link.service_id}"
            ),
        )
        domain_url = f"https://{domain_name}" if domain_name else None

        # Setup prompts (CLI install, login, project init) can be long; the
        # inputs the remote phase relies on must still be the admitted ones
        # before the first variable write and before source submission.
        _verify_admitted_snapshot(project_path, snapshot, lock)

        # Step 9: Configure environment variables in batch
        click.echo("\n⚙️  Configuring environment variables...")
        _deploy_service_config._configure_env_vars_step(
            app_service,
            domain_name,
            postgres_service,
            existing_vars,
            settings_package=_deploy_settings_package(state, snapshot),
            verify=_verify_admission,
        )

        # Step 9b: Refuse a configuration the serving process would refuse:
        # an enabled module's empty vendor credential or container-local
        # media. Read the live variables after Step 9's write, so an operator
        # who set a credential between runs is seen.
        if state is not None:
            click.echo("\n🧪 Checking module credentials and media storage...")
            _deploy_service_config._refuse_unbootable_service_configuration(
                app_service,
                {name: module.options for name, module in state.modules.items()},
                _deploy_service_config._existing_service_variables(app_service),
                link=railway_link,
                retry_flags=retry_flags,
            )
            click.secho("✅ Enabled modules' credentials are set", fg="green")

        # Step 9c: Apply the contract's Railway service settings from IaC.
        # This runs only after the database link, domain, variable writes
        # and bootability refusal above: an IaC apply that changes deploy
        # settings can itself trigger a deployment, so every prerequisite
        # of that deployment is in place before it can fire.
        _verify_admitted_snapshot(project_path, snapshot, lock)
        click.echo("\n🛠️  Applying Railway service settings...")
        railway_link = _deploy_service_config._apply_service_settings_step(
            app_service,
            verify=_verify_admission,
            link=railway_link,
            retry_flags=retry_flags,
        )

        _verify_admitted_snapshot(project_path, snapshot, lock)

        # Step 10: Deploy to app service
        click.echo("\n🚢 Deploying application...")
        _deploy_service_config._deploy_app_step(
            app_service, railway_link, verify=_verify_admission, retry_flags=retry_flags
        )

        # Step 11: Verify environment variables
        click.echo("\n🔍 Verifying environment configuration...")
        _deploy_service_config._verify_deployment_step(app_service)

        # Step 12: Display deployment summary
        _deploy_service_config._display_summary(
            app_service,
            domain_url,
            database_linked,
            postgres_service,
            link=railway_link,
        )

        # The acknowledgement has been reported and every later step has
        # completed, so the submission evidence clears here: an
        # interruption anywhere before this point leaves it in place and
        # the next invocation refuses until dashboard reconciliation.
        _deploy_service_config._clear_deploy_submission(project_path)
    finally:
        lock.release()
