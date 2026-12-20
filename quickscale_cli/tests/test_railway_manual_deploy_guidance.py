"""Manual Railway deployment guidance keeps its safety stops and secret hygiene.

The migration procedure, the deploy guides, the generated operations guide
source and the website-migration handoff are operator instructions: a claim
that a Railway variable deletion skips deploys, a password written as SQL
text or a process argument, a verification that prints resolved secrets, or
a first deploy that writes the runtime URL before checking its credential
is a defect in the shipped guidance. These controls read the guidance at
its owning surfaces and fail while any of those shapes is present.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PROCEDURE = ROOT / "docs" / "technical" / "project_migration_procedure.md"
GUIDE = ROOT / "docs" / "deployment" / "railway.md"
SERVICE_SETTINGS = ROOT / "docs" / "deployment" / "railway-config-as-code.md"
TROUBLESHOOTING = ROOT / "docs" / "deployment" / "railway-troubleshooting.md"
HANDOFF_SOURCE = (
    ROOT
    / "quickscale_devtools"
    / "src"
    / "quickscale_devtools"
    / "website_migration"
    / "planning.py"
)
HANDOFF_FIXTURE = ROOT / "quickscale_cli" / "tests" / "fixtures" / "handoff_prompt.md"
OPERATIONS_TEMPLATE = (
    ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / "OPERATIONS.md.j2"
)

MISSING_CREDENTIAL_CHECK = ': "${QS_RUNTIME_DB_PASSWORD:?'


def _manual_deployment_slice(guide: str) -> str:
    """Return the manual-deployment example of the deploy guide."""
    return guide.split("## Manual Deployment (Alternative)", 1)[1].split(
        "## Configuration", 1
    )[0]


def _manual_role_slice(operations: str) -> str:
    """Return the generated manual-deploy section of the operations guide."""
    return operations.split("**Manual deploy:**", 1)[1].split("## Probes", 1)[0]


def test_preparatory_removal_stops_before_any_delete() -> None:
    """Preparatory steps stop before removal; no write/delete no-deploy claim."""
    procedure = PROCEDURE.read_text(encoding="utf-8")
    assert "every write and delete with `--skip-deploys`" not in procedure
    assert "every variable write/delete with --skip-deploys" not in procedure
    assert (
        procedure.count("accepts no `--skip-deploys`")
        + procedure.count("accepts no --skip-deploys")
        >= 4
    )
    assert procedure.count("STOP before any variable removal") >= 3
    assert "in Resend only once" in procedure
    assert "production is live" in procedure

    for surface in (HANDOFF_SOURCE, HANDOFF_FIXTURE):
        handoff = surface.read_text(encoding="utf-8")
        assert "on every write or delete" not in handoff
        assert "Stop before any variable removal" in handoff


def test_manual_runtime_role_flow_uses_psql_password_and_stdin() -> None:
    """The manual role password uses psql ``\\password`` and ``--stdin`` writes."""
    guide = GUIDE.read_text(encoding="utf-8")
    assert "PASSWORD '<password>'" not in guide
    assert "\\password quickscale_runtime" in guide
    assert "variable set QS_RUNTIME_DB_URL --stdin" in guide

    operations = OPERATIONS_TEMPLATE.read_text(encoding="utf-8")
    assert "PASSWORD '<password>'" not in operations
    assert "\\password" in operations
    assert "variable set QS_RUNTIME_DB_URL --stdin" in operations
    assert "secured source" in _manual_role_slice(operations)
    assert guide.count("[!A-Za-z0-9._~-]") >= 2
    assert operations.count("[!A-Za-z0-9._~-]") >= 1
    assert operations.index("isLinked: true") < operations.index("railway connect")
    assert (
        "railway connect <postgres-service> --project <project-id> "
        "--environment <environment-id>" in operations
    )


def test_database_link_verification_reads_back_only_the_reference() -> None:
    """Manual database-link steps read back the reference, never resolved secrets."""
    guide = GUIDE.read_text(encoding="utf-8")
    manual = _manual_deployment_slice(guide)
    assert "railway variables" not in manual
    assert "${{primary-db.DATABASE_URL}}" in manual
    assert "variable set 'DATABASE_URL=" not in manual

    settings = SERVICE_SETTINGS.read_text(encoding="utf-8")
    normalized_settings = " ".join(settings.split())
    assert "stop where the automated route would refuse" in normalized_settings
    assert (
        "no other non-fork environment, ephemeral ones included" in normalized_settings
    )
    assert "no other persistent non-fork" not in normalized_settings
    assert "inventory cannot be proved" in normalized_settings
    assert "inventory cannot be proved" in " ".join(
        settings.split("## Why", 1)[1].split()
    )
    assert "Before any IaC plan or apply" in " ".join(settings.split())
    assert "reads back the app's variables" not in settings
    assert "variable set 'DATABASE_URL=" not in settings
    assert "variable set DATABASE_URL --stdin" in settings

    troubleshooting = TROUBLESHOOTING.read_text(encoding="utf-8")
    assert "railway variables" not in troubleshooting
    assert "variable set 'DATABASE_URL=" not in troubleshooting


def test_manual_first_deploy_stops_on_missing_credential() -> None:
    """Manual examples stop on a missing credential before any URL write or IaC."""
    guide = GUIDE.read_text(encoding="utf-8")
    manual = _manual_deployment_slice(guide)
    check = manual.index(MISSING_CREDENTIAL_CHECK)
    assert check < manual.index("variable set QS_RUNTIME_DB_URL")
    assert check < manual.index("railway config plan")
    assert manual.index("railway config apply") < manual.index("railway up --detach")
    assert manual.index("\\password quickscale_runtime") < manual.index(
        "variable set QS_RUNTIME_DB_URL"
    )
    normalized_manual = " ".join(manual.split())
    assert "no other non-fork environment, ephemeral ones included" in (
        normalized_manual
    )
    assert "no other persistent non-fork" not in normalized_manual
    assert "secured source" in manual
    assert "read -rsp" in manual

    operations = OPERATIONS_TEMPLATE.read_text(encoding="utf-8")
    manual_role = _manual_role_slice(operations)
    role_check = manual_role.index(MISSING_CREDENTIAL_CHECK)
    assert role_check < manual_role.index("variable set QS_RUNTIME_DB_URL")


def test_manual_apply_requires_bootability_checks_before_apply() -> None:
    """Manual IaC apply is preceded immediately by the bootability checks."""
    guide = GUIDE.read_text(encoding="utf-8")
    manual = _manual_deployment_slice(guide)
    normalized = " ".join(manual.split())
    plan_at = normalized.index("railway config plan")
    bootability_at = normalized.index("bootability checks")
    apply_at = normalized.index("railway config apply")
    assert plan_at < bootability_at < apply_at
    assert "every enabled module's vendor credential is present" in normalized
    assert "media backend is allowed" in normalized
    assert "QS_ALLOW_LOCAL_MEDIA=1" in manual
    assert "[Module Vendor Credentials](#module-vendor-credentials)" in manual
    assert "railway-operations.md#media-storage-on-railway" in manual

    settings = SERVICE_SETTINGS.read_text(encoding="utf-8")
    manual_settings = settings.split("## Manual Deployments", 1)[1].split("## Why", 1)[
        0
    ]
    normalized_settings = " ".join(manual_settings.split())
    assert normalized_settings.index("bootability checks") < normalized_settings.index(
        "railway config apply --yes"
    )
    assert "every enabled module's vendor credential is present" in normalized_settings
    assert "railway.md#module-vendor-credentials" in manual_settings
    assert "railway-operations.md#media-storage-on-railway" in manual_settings


def test_rename_guidance_stops_before_deleting_retired_names() -> None:
    """The QS_ rename section gates deletion instead of directing it preparatorily."""
    guide = GUIDE.read_text(encoding="utf-8")
    rename = guide.split("### Re-set Variables After the QS_ Env-Var Rename", 1)[
        1
    ].split("### Module Vendor Credentials", 1)[0]

    assert "then delete the old ones" not in rename
    assert "STOP before deleting any old name" in rename


def _manual_flow_blocks() -> tuple[str, str]:
    """Return the credential-read and guarded write/deploy blocks of the guide."""
    manual = _manual_deployment_slice(GUIDE.read_text(encoding="utf-8"))
    blocks = re.findall(r"```bash\n(.*?)```", manual, re.DOTALL)
    read_block = next(block for block in blocks if "read -rsp" in block)
    guarded_block = next(
        block
        for block in blocks
        if block.lstrip().startswith("(") and "variable set QS_RUNTIME_DB_URL" in block
    )
    return read_block, guarded_block


def _run_script(tmp_path: Path, script: str, password: str | None) -> tuple[str, str]:
    """Run a Bash script in interactive Bash against a stubbed Railway CLI."""
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub_log = tmp_path / "railway-stub.log"
    stub = stub_dir / "railway"
    stub.write_text(
        '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$STUB_LOG"\n', encoding="utf-8"
    )
    stub.chmod(0o755)
    env = {
        "PATH": f"{stub_dir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "STUB_LOG": str(stub_log),
    }
    if password is not None:
        env["QS_RUNTIME_DB_PASSWORD"] = password
    runnable = re.sub(r"<[^>]+>", "placeholder", script)
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-i"],
        input=f"{runnable}\n",
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    log = stub_log.read_text(encoding="utf-8") if stub_log.exists() else ""
    return log, result.stdout + result.stderr


def _run_shipped_block(
    tmp_path: Path, block: str, password: str | None
) -> tuple[str, str]:
    """Run one shipped Bash block in interactive Bash against a stubbed CLI."""
    return _run_script(tmp_path, block, password)


def _run_manual_flow(tmp_path: Path, password: str | None) -> tuple[str, str]:
    """Run the shipped guarded block with the credential the read leaves behind."""
    _read_block, guarded_block = _manual_flow_blocks()
    return _run_shipped_block(tmp_path, guarded_block, password)


def _role_fence_block() -> str:
    """Return the pre-role check-and-connect fence of the manual deployment."""
    manual = _manual_deployment_slice(GUIDE.read_text(encoding="utf-8"))
    blocks = re.findall(r"```bash\n(.*?)```", manual, re.DOTALL)
    return next(
        block
        for block in blocks
        if "railway connect" in block and "not URL-safe" in block
    )


def test_pre_role_flow_rejects_url_unsafe_credential_before_connect(
    tmp_path: Path,
) -> None:
    """The pre-role fence stops on metacharacters before any database connection."""
    log, output = _run_shipped_block(tmp_path, _role_fence_block(), "p@ss:word/x")

    assert "not URL-safe" in output
    assert "connect" not in log


def _run_combined(
    tmp_path: Path, first_block: str, typed: str, second_block: str = ""
) -> tuple[str, str]:
    """Run a credential-read block and an optional following block as one typed flow."""
    read_lines = first_block.splitlines()
    script = "\n".join([read_lines[0], typed, *read_lines[1:]])
    if second_block:
        script += "\n" + second_block
    return _run_script(tmp_path, script + "\n", None)


def _run_read_and_role(tmp_path: Path, typed: str) -> tuple[str, str]:
    """Run the shipped credential read and pre-role fence as one typed flow."""
    read_block, _guarded_block = _manual_flow_blocks()
    return _run_combined(tmp_path, read_block, typed, _role_fence_block())


def _plan_fence_block() -> str:
    """Return the guarded IaC plan fence of the manual deployment."""
    manual = _manual_deployment_slice(GUIDE.read_text(encoding="utf-8"))
    blocks = re.findall(r"```bash\n(.*?)```", manual, re.DOTALL)
    return next(
        block
        for block in blocks
        if block.lstrip().startswith("(") and "railway config plan" in block
    )


def _apply_fence_block() -> str:
    """Return the guarded IaC apply fence of the manual deployment."""
    manual = _manual_deployment_slice(GUIDE.read_text(encoding="utf-8"))
    blocks = re.findall(r"```bash\n(.*?)```", manual, re.DOTALL)
    return next(
        block
        for block in blocks
        if block.lstrip().startswith("(") and "railway config apply" in block
    )


def _run_write_plan_apply(tmp_path: Path, typed: str) -> tuple[str, str]:
    """Run credential read, variable writes, IaC plan and apply as one typed flow."""
    read_block, guarded_block = _manual_flow_blocks()
    following = "\n".join([guarded_block, _plan_fence_block(), _apply_fence_block()])
    return _run_combined(tmp_path, read_block, typed, following)


def test_read_and_role_flow_rejects_padded_credential_before_connect(
    tmp_path: Path,
) -> None:
    """Whitespace-padded input is preserved by the read and rejected pre-role."""
    log, output = _run_read_and_role(tmp_path, " pSafe-123 ")

    assert "not URL-safe" in output
    assert "connect" not in log


def test_read_and_role_flow_connects_with_exact_url_safe_credential(
    tmp_path: Path,
) -> None:
    """An exact URL-safe typed value passes the read and pre-role fence."""
    log, _output = _run_read_and_role(tmp_path, "pSafe-123")

    assert "connect primary-db" in log


def test_pre_role_flow_connects_with_url_safe_credential(tmp_path: Path) -> None:
    """A URL-safe credential passes the pre-role fence to the pinned connect."""
    log, _output = _run_shipped_block(
        tmp_path, _role_fence_block(), "test-secret-value"
    )

    assert "connect primary-db" in log


def test_iac_plan_fence_stops_without_credential(tmp_path: Path) -> None:
    """The IaC plan fence refuses before any Railway call when credential is absent."""
    log, output = _run_shipped_block(tmp_path, _plan_fence_block(), None)

    assert "STOP" in output
    assert "config plan" not in log


def test_iac_plan_fence_stops_for_url_unsafe_credential(tmp_path: Path) -> None:
    """The IaC plan fence refuses metacharacter credentials before any call."""
    log, output = _run_shipped_block(tmp_path, _plan_fence_block(), "p@ss:word/x")

    assert "not URL-safe" in output
    assert "config plan" not in log


def test_iac_plan_fence_runs_with_url_safe_credential(tmp_path: Path) -> None:
    """A URL-safe credential lets the guarded IaC plan run."""
    log, _output = _run_shipped_block(
        tmp_path, _plan_fence_block(), "test-secret-value"
    )

    assert "config plan" in log


def test_write_plan_apply_flow_rejects_padded_credential_before_any_railway_call(
    tmp_path: Path,
) -> None:
    """A padded typed credential stops writes, plan and apply before any Railway call."""
    log, output = _run_write_plan_apply(tmp_path, " pSafe-123 ")

    assert "not URL-safe" in output
    assert log == ""


def test_write_plan_apply_flow_runs_writes_plan_then_apply(
    tmp_path: Path,
) -> None:
    """An exact URL-safe typed credential writes, plans and applies in order."""
    log, _output = _run_write_plan_apply(tmp_path, "pSafe-123")

    write_at = log.index("variable set QS_RUNTIME_DB_URL")
    plan_at = log.index("config plan")
    apply_at = log.index("config apply")
    assert write_at < plan_at < apply_at
    assert "up --detach" not in log


def test_runtime_role_read_rejects_padded_credential_before_connect(
    tmp_path: Path,
) -> None:
    """The standalone runtime-role read preserves padding and stops pre-connect."""
    guide = GUIDE.read_text(encoding="utf-8")
    section = guide.split("## Runtime Role Setup", 1)[1]
    blocks = re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
    read_block = next(block for block in blocks if "IFS= read" in block)

    log, output = _run_combined(tmp_path, read_block, " pSafe-123 ")

    assert "not URL-safe" in output
    assert "connect" not in log


def test_operations_read_rejects_padded_credential_before_connect(
    tmp_path: Path,
) -> None:
    """The generated operations read preserves padding and stops pre-connect."""
    template = OPERATIONS_TEMPLATE.read_text(encoding="utf-8")
    blocks = re.findall(r"```bash\n(.*?)```", template, re.DOTALL)
    read_block = next(block for block in blocks if "IFS= read" in block)
    connect_block = next(
        block for block in blocks if "railway connect <postgres-service>" in block
    )

    log, output = _run_combined(tmp_path, read_block, " pSafe-123 ", connect_block)

    assert "not URL-safe" in output
    assert "connect" not in log


def test_manual_flow_writes_nothing_when_credential_is_missing(
    tmp_path: Path,
) -> None:
    """A missing credential stops the guarded block before any write or upload."""
    log, output = _run_manual_flow(tmp_path, None)

    assert "STOP" in output
    assert "variable set QS_RUNTIME_DB_URL" not in log
    assert "up --detach" not in log


def test_manual_flow_writes_nothing_for_url_unsafe_credential(
    tmp_path: Path,
) -> None:
    """A credential with URL metacharacters stops before the URL write."""
    log, output = _run_manual_flow(tmp_path, "p@ss:word/x")

    assert "not URL-safe" in output
    assert "variable set QS_RUNTIME_DB_URL" not in log
    assert "up --detach" not in log


def test_manual_flow_writes_url_without_uploading(tmp_path: Path) -> None:
    """A loaded credential writes the URL; the block itself never uploads."""
    log, _output = _run_manual_flow(tmp_path, "test-secret-value")

    assert "variable set QS_RUNTIME_DB_URL" in log
    assert "up --detach" not in log


def test_behind_steps_print_removal_gate_for_frozen_delete_instruction(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A frozen adoption step that directs deletion prints the current gate beside it."""
    from quickscale_cli.commands._contract_vintage_reporting import (
        _print_behind_steps,
    )

    _print_behind_steps(
        [
            {
                "id": "env-var-rename-step",
                "class": "manual",
                "minimum": "0.90.0",
                "title": "Adopt the QS_ operator-interface environment names",
                "manual_adoption_steps": [
                    "Before deploying the renamed image, re-set the Railway "
                    "variables, then delete the old names."
                ],
            }
        ],
        [],
        "deploy",
    )

    err = capsys.readouterr().err
    assert "then delete the old names" in err
    assert "STOP before deleting retired Railway variables" in err


def test_behind_steps_builder_carries_removal_gate_into_status_and_json() -> None:
    """The builder appends the gate so status text and JSON both carry it."""
    from quickscale_cli.commands._contract_vintage_support import (
        check_contract_vintage,
        load_declared_project_steps,
    )

    result = check_contract_vintage(
        None,
        None,
        project_steps=load_declared_project_steps(),
        adopted_steps=(),
    )

    def gated_with(marker: str) -> bool:
        return any(
            any(
                "STOP before deleting retired Railway variables" in step
                for step in entry["manual_adoption_steps"]
            )
            and any(marker in step for step in entry["manual_adoption_steps"])
            for entry in result["project_steps_behind"]
        )

    assert gated_with("then delete the old names")
    assert gated_with("Rename or delete each variable")
    assert gated_with("QS_PURGE_AUTHORITY_DIRECTORY")
    assert gated_with("POSTHOG_HOST")
    assert gated_with("Rename the deployment environment variables in Railway")

    def all_ungated_with(marker: str) -> bool:
        matched = [
            entry
            for entry in result["project_steps_behind"]
            if any(marker in step for step in entry["manual_adoption_steps"])
        ]
        assert matched
        return all(
            not any(
                "STOP before deleting retired Railway variables" in step
                for step in entry["manual_adoption_steps"]
            )
            for entry in matched
        )

    assert all_ungated_with("GUNICORN_CMD_ARGS")
    assert all_ungated_with("root `railway.json`")


def _normalized(path_text: str) -> str:
    """Collapse whitespace for order assertions over wrapped guidance prose."""
    return " ".join(path_text.split())


def test_pre_write_baseline_precedes_phase5_preparation_and_checklist_writes() -> None:
    """Phase 5 captures the baseline before its first preparation writes."""
    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    assert procedure.index(
        "capture the same-target recovery baseline for every service"
    ) < procedure.index("disable the platform's auto-deploy on every service")
    checklist = procedure.split("Phase 5 — Deploy (operator)", 1)[1]
    assert checklist.index(
        "Same-target recovery baseline captured before the first remote mutation"
    ) < checklist.index("Auto-deploy disabled on every service")
    assert checklist.index("Auto-deploy disabled on every service") < checklist.index(
        "Every service (develop included) has runtime role vars"
    )
    assert checklist.index(
        "Preview gate passed before invoking deploy"
    ) < checklist.index("First deploy per service via quickscale deploy railway")


def test_maintenance_paths_gate_baseline_and_preview_unconditionally() -> None:
    """Maintenance gates even when no new module variables are set."""
    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    numbered = procedure.split(
        "5. Prove and retain the baseline before the merge can deploy,", 1
    )[1].split("## 4. Slicing, review and tickets", 1)[0]
    assert "capture the immutable baseline record" in numbered
    assert numbered.index("disable auto-deploy") < numbered.index("then merge;")
    assert numbered.index("preview gate") < numbered.index("then deploy.")
    checklist = procedure.split("### Maintenance checklist", 1)[1]
    env_item = checklist.split("[ ] Env vars set in Railway", 1)[1].split("[ ]", 1)[0]
    assert env_item.index(
        "recovery record captured and variable-name/volume inventory"
    ) < env_item.index("pinned to the proved IDs")
    deploy_item = checklist.split(
        "[ ] Intended environment linked and proved active and baseline record",
        1,
    )[1]
    assert (
        "and inventory captured before the merge can deploy, even"
        " when no new module variables were set" in deploy_item
    )
    assert deploy_item.index(
        "auto-deploy disabled on affected targets"
    ) < deploy_item.index("then merged;")
    assert "preview gate passed before invoking" in deploy_item


def test_first_adoption_retries_reconcile_and_preview_before_redeploy() -> None:
    """Retry instructions reconcile remote writes before any redeploy."""
    settings = _normalized(SERVICE_SETTINGS.read_text(encoding="utf-8"))
    step_six = settings.split("6. Record the verified settings", 1)[1]
    assert step_six.index("reconcile every remote effect") < step_six.index(
        "re-run the exact command the refusal printed"
    )
    assert "fresh same-target preview" in step_six
    sdk = settings.split("A missing SDK fails the plan", 1)[1].split("## Offline", 1)[0]
    assert sdk.index("reconcile any remote writes") < sdk.index("re-run the deploy")
    assert "fresh same-target preview under step 5" in sdk
    assert sdk.index("fresh same-target preview under step 5") < sdk.index(
        "re-run the deploy"
    )


def test_readback_diagnostics_reconcile_and_preview_before_rerun() -> None:
    """Emitted readback refusals route through reconciliation and preview."""
    source = (
        ROOT / "quickscale_cli/src/quickscale_cli/commands/_deploy_service_config.py"
    ).read_text(encoding="utf-8")
    for marker in (
        "Unable to verify the applied Railway settings",
        "do not match the project contract",
    ):
        segment = source.split(marker, 1)[1][:1100]
        assert segment.index("reconcile every remote") < segment.index("then re-run")
        assert segment.index("against the recovery baseline") < segment.index(
            "then re-run"
        )
        assert segment.index("same-target preview") < segment.index("then re-run")


def test_generated_handoff_routes_through_recovery_and_preview_gates() -> None:
    """Generated handoff actions capture the baseline and preview first."""
    surfaces = (
        (HANDOFF_SOURCE, 'action="set-module-env-vars"', 'action="deploy-and-verify"'),
        (HANDOFF_FIXTURE, "`set-module-env-vars`", "`deploy-and-verify`"),
    )
    for surface, set_marker, deploy_marker in surfaces:
        text = _normalized(surface.read_text(encoding="utf-8"))
        set_env = text.split(set_marker, 1)[1].split(deploy_marker, 1)[0]
        assert set_env.index("capture the same-target recovery record") < set_env.index(
            "pin each write"
        )
        deploy = text.split(deploy_marker, 1)[1]
        assert deploy.index("record the project ID") < deploy.index(
            "capture the same-target recovery record"
        )
        assert deploy.index("capture the same-target recovery record") < deploy.index(
            "pass a same-target structured preview (`railway config plan --json`) under Existing Services step 5"
        )
        assert deploy.index(
            "pass a same-target structured preview (`railway config plan --json`) under Existing Services step 5"
        ) < deploy.index("The deploy prints the config plan")
        assert deploy.index(
            "every affected inheritor's immutable baseline captured or verified "
            "before confirming"
        ) < deploy.index("retain the `.railway/.cac-migration.json` snapshot")
        assert "verified again after any undo" in deploy


def test_rollback_cases_are_exclusive_and_preserve_the_first_baseline() -> None:
    """Undo-plus-revert requires a sole clear; the baseline never recaptures."""
    settings = _normalized(SERVICE_SETTINGS.read_text(encoding="utf-8"))
    rollback = settings.split("Rollback of the adoption patch", 1)[1].split(
        "## Existing Services: Cutover", 1
    )[0]
    assert "that is the sole remote effect" in rollback
    assert "restore removed mounts and the recorded trigger state" in rollback
    assert "digest-compare every variable against the recovery record" in rollback
    assert (
        "first record per target stays unchanged as the rollback baseline" in settings
    )
    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    step_nine = procedure.split("9. Before any deployment", 1)[1].split(
        "10. Before invoking", 1
    )[0]
    assert (
        "That first record per target stays unchanged as the rollback baseline"
        in step_nine
    )


def test_phase5_step_one_and_checklist_reuse_a_standing_baseline() -> None:
    """Phase 5 step 1 never recaptures a baseline after a target mutation."""
    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    step_one = procedure.split("1. Before disabling auto-deploy", 1)[1].split(
        "2. From", 1
    )[0]
    assert "reuse the standing baseline" in step_one
    assert (
        "capture the same-target recovery baseline for every service only when "
        "a record does not exist yet for it and no mutation has happened on "
        "that target" in step_one
    )
    assert "instead of recapturing" in step_one
    assert step_one.index("reuse the standing baseline") < step_one.index(
        "disable the platform's auto-deploy"
    )

    checklist = procedure.split("Phase 5 — Deploy (operator)", 1)[1]
    baseline_item = checklist.split(
        "[ ] Same-target recovery baseline captured before the first remote mutation",
        1,
    )[1].split("[ ]", 1)[0]
    assert "reuse the standing baseline on a restart" in baseline_item
    assert "only when no mutation has happened on that target" in baseline_item
    assert "instead of recapturing" in baseline_item


def test_phase5_checklist_gates_clear_on_every_inheritor_baseline() -> None:
    """The checklist requires every inheritor baseline before confirming a clear."""
    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    checklist = procedure.split("Phase 5 — Deploy (operator)", 1)[1]
    cutover_item = checklist.split(
        "[ ] Intended environment linked and proved active", 1
    )[1].split("[ ] Preview gate", 1)[0]
    baseline_at = cutover_item.index(
        "every affected inheritor's immutable baseline captured or verified "
        "before confirming"
    )
    assert baseline_at < cutover_item.index("stored Config File path cleared")
    assert "verified again after any undo" in cutover_item


def test_unprovable_plan_diagnostic_upgrades_before_preview() -> None:
    """The unprovable-plan refusal upgrades the CLI before the preview it enables."""
    import click

    from quickscale_cli.commands._deploy_service_config import (
        _render_and_refuse_railway_plan,
    )

    with pytest.raises(click.ClickException) as excinfo:
        _render_and_refuse_railway_plan("not structured json", "app-service")

    message = " ".join(str(excinfo.value).split())
    assert message.index("upgrade or fix the Railway CLI") < message.index(
        "fresh same-target preview"
    )
    assert message.index("fresh same-target preview") < message.index("then re-run")
    assert "on the CLI version the retry will run" in message


def test_adoption_guidance_sites_carry_the_same_baseline_gates() -> None:
    """Manual, rehearsal and preview surfaces state the owning guide's gates."""
    settings = _normalized(SERVICE_SETTINGS.read_text(encoding="utf-8"))
    manual = settings.split("## Manual Deployments", 1)[1].split("## Why", 1)[0]
    assert manual.index(
        "every affected target's baseline captured or verified before confirming"
    ) < manual.index(
        "retaining the `<environment-id>-<app-service-id>.cac-migration.json`"
    )
    assert "verified again after any undo" in manual

    step_five = settings.split("5. From a clean tree, run", 1)[1].split("6. Record", 1)[
        0
    ]
    assert "railway config plan --json --file .railway/railway.py" in step_five

    guide = _normalized(GUIDE.read_text(encoding="utf-8"))
    rehearsal = guide.split("## Rehearse Railway IaC Adoption Offline", 1)[1].split(
        "## Quick Start", 1
    )[0]
    assert "Before the earliest remote mutation" in rehearsal
    assert rehearsal.index("auto-deploy disable") < rehearsal.index(
        "captures the same-target recovery record"
    )

    procedure = _normalized(PROCEDURE.read_text(encoding="utf-8"))
    assert "measured declared values == contract" not in procedure
    preview_item = procedure.split(
        "[ ] Preview gate passed before invoking deploy:", 1
    )[1].split("[ ]", 1)[0]
    assert "structured (`--json`) `railway config plan` preview" in preview_item
    maintenance = procedure.split("### Maintenance checklist", 1)[1]
    assert "exact differences recorded" in maintenance
