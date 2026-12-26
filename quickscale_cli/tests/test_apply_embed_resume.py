"""Apply embed restart reconciliation and first-provision retry admission."""

from __future__ import annotations

import shutil
import subprocess
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest
import yaml
from click.testing import CliRunner

from test_contract_vintage_enforcement import _prove_fixture_seals

import quickscale_cli.commands._apply_evidence as _apply_evidence
from quickscale_cli.commands._apply_intent import (
    enforce_pending_recovery_before_regeneration,
)
from quickscale_cli.commands._config import _load_and_validate_config
from quickscale_cli.commands._generation import _check_output_directory
from quickscale_cli.commands._git_ops import _git_commit
from quickscale_cli.commands._module_embed import _record_embed_provenance
from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_cli.commands._state import _save_project_state
from quickscale_cli.commands._steps import _embed_modules_for_apply
from quickscale_cli.commands._steps_lock import _run_locked_apply_gates
from quickscale_cli.commands._types import ApplyContext
from quickscale_cli.commands.apply_command import apply
import quickscale_cli.utils.module_checkpoints as _module_checkpoints
from quickscale_cli.utils.module_checkpoints import FirstProvisionVerification
from quickscale_core.apply import LedgerManager, RecoveryLedger, build_apply_intent
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ModuleConfig,
    ProjectConfig,
    QuickScaleConfig,
    generate_yaml,
)
from quickscale_core.schema.delta import compute_delta
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager
from quickscale_core.utils.git_subtree import run_git_subtree_add


def _git(project: Path, *args: str) -> str:
    """Run one git command in *project* and return its stripped stdout."""
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _config(*module_names: str) -> QuickScaleConfig:
    """Return a valid desired configuration for the named modules."""
    return QuickScaleConfig(
        version="1",
        project=ProjectConfig(slug="myapp", package="myapp", theme="showcase_react"),
        modules={
            module_name: ModuleConfig(name=module_name, options={})
            for module_name in module_names
        },
        docker=DockerConfig(start=False, build=True),
    )


def _init_project(
    project: Path,
    config: QuickScaleConfig,
    *,
    with_state: bool = True,
) -> None:
    """Create the generated project's initial Git commit and optional state."""
    project.mkdir(parents=True, exist_ok=True)
    (project / "quickscale.yml").write_text(generate_yaml(config))
    if with_state:
        state_dir = project / ".quickscale"
        state_dir.mkdir()
        (state_dir / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2026-11-28T00:00:00"\n'
            '  last_applied: "2026-11-28T00:00:00"\n'
            "modules: {}\n"
        )
    _git(project, "init")
    _git(project, "config", "user.email", "quickscale-tests@example.com")
    _git(project, "config", "user.name", "QuickScale Tests")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "Initial project structure")


def _seed_source_module(tmp_path: Path, module_name: str) -> tuple[Path, str]:
    """Create a split-style module source and return its path and commit SHA."""
    source = tmp_path / f"source-{module_name}"
    source.mkdir()
    _git(source, "init")
    _git(source, "config", "user.email", "quickscale-tests@example.com")
    _git(source, "config", "user.name", "QuickScale Tests")
    (source / "module.yml").write_text(f'name: {module_name}\nversion: "0.90.0"\n')
    _git(source, "add", "-A")
    _git(source, "commit", "-qm", "module content")
    return source, _git(source, "rev-parse", "HEAD")


def _embed_completed_module(
    project: Path,
    source: Path,
    module_name: str,
    commit_sha: str,
    *,
    operation_token: str | None = None,
) -> None:
    """Perform a real subtree add and its QuickScale checkpoints."""
    run_git_subtree_add(
        prefix=f"modules/{module_name}",
        remote=str(source),
        branch=commit_sha,
        squash=True,
        path=project,
    )
    tracking = project / ".quickscale" / "config.yml"
    tracking.parent.mkdir(parents=True, exist_ok=True)
    tracking.write_text(
        yaml.safe_dump(
            {
                "default_remote": str(source),
                "modules": {
                    module_name: {
                        "prefix": f"modules/{module_name}",
                        "branch": f"splits/{module_name}-module",
                        "installed_version": "0.90.0",
                        "installed_at": "2026-11-28T00:00:00",
                    }
                },
            },
            sort_keys=False,
        )
    )
    assert (
        _git_commit(
            project,
            f"Add module: {module_name}",
            module_name=module_name,
            operation_token=operation_token,
        )
        is True
    )


def _context(
    project: Path,
    config: QuickScaleConfig,
    state,
) -> ApplyContext:
    """Build an apply context over the seeded project and state."""
    return ApplyContext(
        config_path=project / "quickscale.yml",
        qs_config=config,
        output_path=project,
        state_manager=StateManager(project),
        existing_state=state,
        manifests={},
        delta=compute_delta(config, state, {}),
    )


def _fake_embedder(
    source: Path,
    commit_sha: str,
    module_name: str,
    calls: list[str],
):
    """Return an embed callback that performs one real recorded subtree add."""

    def _fake_embed(
        path, name, *, skip_auth_migration_check, provenance_sink, module_options=None
    ):
        del skip_auth_migration_check, module_options
        assert name == module_name, f"unexpected re-embed of {name}"
        run_git_subtree_add(
            prefix=f"modules/{name}",
            remote=str(source),
            branch=commit_sha,
            squash=True,
            path=path,
        )
        tracking = path / ".quickscale" / "config.yml"
        tracking.parent.mkdir(parents=True, exist_ok=True)
        document = (
            yaml.safe_load(tracking.read_text())
            if tracking.exists()
            else {"default_remote": str(source), "modules": {}}
        )
        document.setdefault("modules", {})[name] = {
            "prefix": f"modules/{name}",
            "branch": f"splits/{name}-module",
            "installed_version": "0.90.0",
            "installed_at": "2026-11-28T00:00:00",
        }
        tracking.write_text(yaml.safe_dump(document, sort_keys=False))
        if provenance_sink is not None:
            _record_embed_provenance(
                True,
                ModuleEmbedProvenance(
                    module_name=name,
                    prefix=f"modules/{name}",
                    tracking_branch=f"splits/{name}-module",
                    source_ref=commit_sha,
                    installed_version="0.90.0",
                ),
                provenance_sink,
                project_path=path,
            )
        calls.append(name)
        return True

    return _fake_embed


def _seed_real_module(tmp_path: Path, module_name: str) -> tuple[Path, str]:
    """Seed a split-style source carrying the shipped module manifest."""
    source = tmp_path / f"source-{module_name}"
    source.mkdir()
    _git(source, "init")
    _git(source, "config", "user.email", "quickscale-tests@example.com")
    _git(source, "config", "user.name", "QuickScale Tests")
    real_manifest = (
        Path(__file__).parents[2] / "quickscale_modules" / module_name / "module.yml"
    )
    (source / "module.yml").write_text(real_manifest.read_text(encoding="utf-8"))
    _git(source, "add", "-A")
    _git(source, "commit", "-qm", "module content")
    return source, _git(source, "rev-parse", "HEAD")


def _orgs_vintage_id() -> str:
    from quickscale_cli.commands._contract_vintage_support import (
        load_shipped_contract_manifests,
    )

    vintage = load_shipped_contract_manifests(("orgs",))["orgs"].contract_vintage
    assert vintage is not None and vintage.id
    return vintage.id


def _orgs_vintage_key() -> str:
    from quickscale_cli.commands._contract_vintage_tokens import (
        module_vintage_version_key,
    )
    from quickscale_cli.commands._contract_vintage_support import (
        load_shipped_contract_manifests,
    )

    vintage = load_shipped_contract_manifests(("orgs",))["orgs"].contract_vintage
    assert vintage is not None and vintage.id
    return module_vintage_version_key("orgs", vintage)


def _read_through_retry_project(
    tmp_path: Path,
    *,
    first_install: bool,
):
    """Seed an unconsolidated project whose orgs embed a pending ledger owns.

    The ledger binds first; the orgs checkpoint carries its intent digest
    trailer only when *first_install*.  Legacy read-through supplies orgs
    to the merged state while the raw persisted state holds only auth.
    """
    config = _config("auth", "orgs")
    project = tmp_path / "myapp"
    _init_project(project, config, with_state=False)
    (project / ".quickscale").mkdir(exist_ok=True)
    (project / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        '  slug: "myapp"\n'
        '  package: "myapp"\n'
        '  theme: "showcase_react"\n'
        '  project_contract: "0.90.0"\n'
        '  created_at: "2026-11-28T00:00:00"\n'
        '  last_applied: "2026-11-28T00:00:00"\n'
        "modules:\n"
        "  auth:\n"
        '    name: "auth"\n'
        '    version: "0.90.0"\n',
        encoding="utf-8",
    )
    loaded = _load_and_validate_config(
        project / "quickscale.yml", write_normalized=False
    )
    intent_record = build_apply_intent(
        loaded,
        modules_enabled=True,
        docker_enabled=False,
        split_refs={},
        deploy_requested=False,
    ).to_record()
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint=_git(project, "write-tree"),
            intent=intent_record,
            first_provision=False,
            operation_token="op-token-test",
        )
    )
    source, commit_sha = _seed_source_module(tmp_path, "orgs")
    _embed_completed_module(
        project,
        source,
        "orgs",
        commit_sha,
        operation_token="op-token-test" if first_install else "op-token-historical",
    )
    merged = ProjectStateManager(project).load_state()
    assert merged is not None
    assert "orgs" in merged.modules  # supplied only by legacy read-through
    raw = StateManager(project).load()
    assert raw is not None
    assert "orgs" not in raw.modules
    return project, config, merged


def _read_through_cli_project(
    tmp_path: Path,
    *,
    orgs_token: str,
    ledger_token: str,
) -> tuple[Path, str]:
    """Seed a read-through orgs project with a pending matching ledger.

    Orgs is absent from raw persisted state but present via legacy
    read-through, with a completed checkpoint carrying *orgs_token*
    while the pending ledger carries *ledger_token*.
    """
    from test_contract_vintage_enforcement import (
        _ACTIVE_STEP_IDS,
        _write_declared_content_checks,
    )

    config = _config("auth", "orgs", "notifications")
    project = tmp_path / "myapp"
    _init_project(project, config, with_state=False)
    _write_declared_content_checks(
        project, package="myapp", modules=("auth", "orgs", "notifications")
    )

    def _seed_from_written(module_name: str) -> tuple[Path, str]:
        written_manifest = project / "modules" / module_name / "module.yml"
        if not written_manifest.exists():
            written_manifest.parent.mkdir(parents=True, exist_ok=True)
            shipped = (
                Path(__file__).parents[2]
                / "quickscale_modules"
                / module_name
                / "module.yml"
            )
            written_manifest.write_text(shipped.read_text(encoding="utf-8"))
        source = tmp_path / f"source-{module_name}"
        shutil.copytree(project / "modules" / module_name, source)
        _git(source, "init")
        _git(source, "config", "user.email", "quickscale-tests@example.com")
        _git(source, "config", "user.name", "QuickScale Tests")
        _git(source, "add", "-A")
        _git(source, "commit", "-qm", "module content")
        return source, _git(source, "rev-parse", "HEAD")

    def _embed_written(module_name: str, *, token: str | None) -> str:
        source, sha = _seed_from_written(module_name)
        shutil.rmtree(project / "modules" / module_name)
        _embed_completed_module(
            project, source, module_name, sha, operation_token=token
        )
        return sha

    _embed_written("auth", token=None)
    _embed_written("notifications", token=None)
    orgs_source, orgs_sha = _seed_from_written("orgs")
    (project / ".quickscale").mkdir(exist_ok=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": "0.90.0",
                    "adopted_contract_steps": list(_ACTIVE_STEP_IDS),
                    "created_at": "2026-11-28T00:00:00",
                    "last_applied": "2026-11-28T00:00:00",
                },
                "modules": {"auth": {"name": "auth", "version": "0.90.0"}},
            }
        ),
        encoding="utf-8",
    )
    loaded = _load_and_validate_config(
        project / "quickscale.yml", write_normalized=False
    )
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint=_git(project, "write-tree"),
            intent=build_apply_intent(
                loaded,
                modules_enabled=True,
                docker_enabled=False,
                split_refs={"orgs": orgs_sha},
                deploy_requested=False,
            ).to_record(),
            first_provision=False,
            operation_token=ledger_token,
            railway_deploy_tracking_format=1,
        )
    )
    shutil.rmtree(project / "modules" / "orgs")
    _embed_completed_module(
        project,
        orgs_source,
        "orgs",
        orgs_sha,
        operation_token=orgs_token,
    )
    from quickscale_core.config import add_module

    for restored in ("auth", "notifications"):
        add_module(
            restored,
            prefix=f"modules/{restored}",
            branch=f"splits/{restored}-module",
            version="0.90.0",
            project_path=project,
        )
    return project, orgs_sha


def _first_apply_project(tmp_path: Path) -> tuple[Path, Path, str]:
    """Seed a project whose orgs first embed the public apply will perform.

    Auth and notifications are historical completed embeds; orgs exists
    only as a written source tree ready for the embedder.  No ledger is
    bound yet: the public apply mints the operation token itself.
    """
    from test_contract_vintage_enforcement import (
        _ACTIVE_STEP_IDS,
        _write_declared_content_checks,
    )

    config = _config("auth", "orgs", "notifications")
    project = tmp_path / "myapp"
    _init_project(project, config, with_state=False)
    _write_declared_content_checks(
        project, package="myapp", modules=("auth", "orgs", "notifications")
    )

    def _seed_from_written(module_name: str) -> tuple[Path, str]:
        written_manifest = project / "modules" / module_name / "module.yml"
        if not written_manifest.exists():
            written_manifest.parent.mkdir(parents=True, exist_ok=True)
            shipped = (
                Path(__file__).parents[2]
                / "quickscale_modules"
                / module_name
                / "module.yml"
            )
            written_manifest.write_text(shipped.read_text(encoding="utf-8"))
        source = tmp_path / f"source-{module_name}"
        shutil.copytree(project / "modules" / module_name, source)
        _git(source, "init")
        _git(source, "config", "user.email", "quickscale-tests@example.com")
        _git(source, "config", "user.name", "QuickScale Tests")
        _git(source, "add", "-A")
        _git(source, "commit", "-qm", "module content")
        return source, _git(source, "rev-parse", "HEAD")

    def _embed_written(module_name: str) -> None:
        source, sha = _seed_from_written(module_name)
        shutil.rmtree(project / "modules" / module_name)
        _embed_completed_module(project, source, module_name, sha)

    _embed_written("auth")
    _embed_written("notifications")
    orgs_source, orgs_sha = _seed_from_written("orgs")
    shutil.rmtree(project / "modules" / "orgs")
    (project / ".quickscale").mkdir(exist_ok=True)
    (project / ".quickscale" / "state.yml").write_text(
        yaml.safe_dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": "0.90.0",
                    "adopted_contract_steps": list(_ACTIVE_STEP_IDS),
                    "created_at": "2026-11-28T00:00:00",
                    "last_applied": "2026-11-28T00:00:00",
                },
                "modules": {"auth": {"name": "auth", "version": "0.90.0"}},
            }
        ),
        encoding="utf-8",
    )
    from quickscale_core.config import add_module

    for restored in ("auth", "notifications"):
        add_module(
            restored,
            prefix=f"modules/{restored}",
            branch=f"splits/{restored}-module",
            version="0.90.0",
            project_path=project,
        )
    gitignore = project / ".gitignore"
    gitignore.write_text(
        gitignore.read_text(encoding="utf-8") + ".quickscale/state.lock\n"
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "Seed interrupted project")
    return project, orgs_source, orgs_sha


class TestScheduledEmbedClassification:
    """A retry carries completed embeds instead of re-adding them."""

    def test_retry_carries_checkpointed_sha_and_embeds_the_next(
        self,
        tmp_path: Path,
    ) -> None:
        """The first module stays embedded, its exact SHA is recorded, then the next runs."""
        config = _config("analytics", "blog")
        project = tmp_path / "myapp"
        _init_project(project, config)
        state = StateManager(project).load()
        assert state is not None

        completed_source, completed_sha = _seed_source_module(tmp_path, "analytics")
        _embed_completed_module(project, completed_source, "analytics", completed_sha)

        next_source, next_sha = _seed_source_module(tmp_path, "blog")
        calls: list[str] = []
        ctx = _context(project, config, state)

        with patch(
            "quickscale_cli.commands._embedding._embed_module",
            side_effect=_fake_embedder(next_source, next_sha, "blog", calls),
        ):
            result = _embed_modules_for_apply(
                ctx, no_modules=False, split_ref_overrides=None
            )

        assert result.embedded_modules == ["analytics", "blog"]
        assert result.verified_commit_shas == {"analytics": completed_sha}
        assert _save_project_state(
            project,
            config,
            state,
            result.embedded_modules,
            ctx.delta,
            provenance_payloads=result.provenance_payloads,
            verified_commit_shas=result.verified_commit_shas,
        )
        saved = StateManager(project).load()
        assert saved is not None
        assert saved.modules["analytics"].commit_sha == completed_sha
        assert saved.modules["blog"].commit_sha == next_sha
        assert calls == ["blog"]
        assert _git(project, "log", "-1", "--format=%s", "HEAD") == "Add module: blog"

    def test_read_through_first_embed_stamps_vintage_id_on_retry(
        self,
        tmp_path: Path,
    ) -> None:
        """A carried first embed records its release-keyed token in saved state.

        The interrupted first embed wrote legacy tracking and its
        checkpoint after binding its intent but never reached the state
        snapshot, so legacy read-through supplies orgs to the merged
        state while the raw persisted state lacks it.  Scheduling
        against the merged state excludes orgs; the locked capture
        stamps its module vintage version key so the saved state carries it.
        """
        project, config, merged = _read_through_retry_project(
            tmp_path, first_install=True
        )
        ctx = _context(project, config, merged)
        ctx.has_pending_post_embed_recovery = True
        assert _apply_evidence.capture_first_install_modules(ctx) == {"orgs"}

        result = _embed_modules_for_apply(
            ctx, no_modules=False, split_ref_overrides=None
        )
        assert result.embedded_modules == []

        assert _save_project_state(
            project,
            config,
            merged,
            result.embedded_modules,
            ctx.delta,
            verified_commit_shas=result.verified_commit_shas,
        )
        saved = StateManager(project).load()
        assert saved is not None
        assert "orgs" in saved.modules
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_read_through_historical_checkpoint_is_not_first_install(
        self,
        tmp_path: Path,
    ) -> None:
        """A checkpoint predating the bind grants no first-install stamp."""
        project, config, merged = _read_through_retry_project(
            tmp_path, first_install=False
        )
        ctx = _context(project, config, merged)
        ctx.has_pending_post_embed_recovery = True
        assert _apply_evidence.capture_first_install_modules(ctx) == frozenset()

        result = _embed_modules_for_apply(
            ctx, no_modules=False, split_ref_overrides=None
        )
        assert _save_project_state(
            project,
            config,
            merged,
            result.embedded_modules,
            ctx.delta,
            verified_commit_shas=result.verified_commit_shas,
        )
        saved = StateManager(project).load()
        assert saved is not None
        assert _orgs_vintage_key() not in (saved.project.adopted_contract_steps or ())
        assert _orgs_vintage_id() not in (saved.project.adopted_contract_steps or ())

    def test_locked_gates_stamp_first_install_at_repair_write(
        self,
        tmp_path: Path,
    ) -> None:
        """The first authoritative write (repair) carries the vintage version key.

        An interrupted first orgs embed left legacy tracking and a
        completed checkpoint carrying the pending intent's trailer but
        no snapshot.  Driving the locked gates must capture the verified
        first install before provenance repair consolidates the
        read-through state, so the repair write itself records the id.
        """
        config = _config("auth", "orgs", "notifications")
        project = tmp_path / "myapp"
        _init_project(project, config, with_state=False)
        auth_source, auth_sha = _seed_real_module(tmp_path, "auth")
        _embed_completed_module(project, auth_source, "auth", auth_sha)
        notes_source, notes_sha = _seed_real_module(tmp_path, "notifications")
        _embed_completed_module(project, notes_source, "notifications", notes_sha)
        (project / ".quickscale").mkdir(exist_ok=True)
        (project / ".quickscale" / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            '  slug: "myapp"\n'
            '  package: "myapp"\n'
            '  theme: "showcase_react"\n'
            '  project_contract: "0.90.0"\n'
            '  created_at: "2026-11-28T00:00:00"\n'
            '  last_applied: "2026-11-28T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    name: "auth"\n'
            '    version: "0.90.0"\n',
            encoding="utf-8",
        )
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        tree_id = _git(project, "write-tree")
        intent_record = build_apply_intent(
            loaded,
            modules_enabled=True,
            docker_enabled=False,
            split_refs={},
            deploy_requested=False,
        ).to_record()
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=tree_id,
                intent=intent_record,
                first_provision=False,
                operation_token="op-token-locked",
            )
        )
        orgs_source, orgs_sha = _seed_real_module(tmp_path, "orgs")
        _embed_completed_module(
            project,
            orgs_source,
            "orgs",
            orgs_sha,
            operation_token="op-token-locked",
        )
        # The embed helper rewrites legacy tracking per module; restore the
        # historical notifications entry the production embedder merges.
        from quickscale_core.config import add_module

        add_module(
            "notifications",
            prefix="modules/notifications",
            branch="splits/notifications-module",
            version="0.90.0",
            project_path=project,
        )
        merged = ProjectStateManager(project).load_state()
        assert merged is not None
        assert "orgs" in merged.modules  # supplied only by legacy read-through
        ctx = _context(project, loaded, merged)
        # The locked retry re-runs the vintage gate on the refreshed state;
        # this minimal fixture carries no adopted evidence, so the retry is
        # arranged as a confirming invocation (the posture the public
        # command would need to reach these gates at all).
        ctx.confirm_contract_adoption = True

        proceed, _, _ = _run_locked_apply_gates(
            ctx,
            no_modules=False,
            no_docker=True,
            split_ref_overrides=None,
            split_refs_from_branches=False,
            non_interactive=True,
        )

        assert proceed is True
        assert "orgs" in ctx.first_install_modules
        saved = StateManager(project).load()
        assert saved is not None
        assert saved.modules["orgs"].commit_sha is not None
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_changed_ref_discard_refuses_read_through_first_install(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A read-through first embed is unresolved evidence for discard.

        Orgs is present in merged state (legacy read-through) and absent
        from raw persisted state, with a completed checkpoint carrying
        the pending operation's token.  A ``--discard-recovery`` retry
        naming a different orgs ref must refuse at intent admission
        with state and ledger byte-identical, before capture or repair
        can stamp the old embed under the new selection.
        """
        _prove_fixture_seals(monkeypatch)
        project, orgs_sha = _read_through_cli_project(
            tmp_path, orgs_token="op-token-discard", ledger_token="op-token-discard"
        )
        state_bytes = (project / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (project / ".quickscale" / "apply-recovery.yml").read_bytes()
        monkeypatch.chdir(tmp_path)

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=AssertionError("generation must be skipped"),
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
        ):
            result = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--yes",
                    "--discard-recovery",
                    "--split-ref",
                    f"orgs={'b' * 40}",
                ],
            )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

        # The original intent still resumes and persists the vintage version
        # key with no adoption flag.
        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=AssertionError("generation must be skipped"),
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ),
        ):
            retry = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--yes",
                    "--split-ref",
                    f"orgs={orgs_sha}",
                ],
            )

        assert retry.exit_code == 0, retry.output
        saved = StateManager(project).load()
        assert saved is not None
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_carried_checkpoint_with_operation_token_stamps_vintage_id(
        self,
        tmp_path: Path,
    ) -> None:
        """A carried embed stamps only with this operation's token proof."""
        config = _config("orgs")
        project = tmp_path / "myapp"
        _init_project(project, config, with_state=False)
        (project / ".quickscale").mkdir(exist_ok=True)
        (project / ".quickscale" / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            '  slug: "myapp"\n'
            '  package: "myapp"\n'
            '  theme: "showcase_react"\n'
            '  project_contract: "0.90.0"\n'
            '  created_at: "2026-11-28T00:00:00"\n'
            '  last_applied: "2026-11-28T00:00:00"\n'
            "modules: {}\n",
            encoding="utf-8",
        )
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=_git(project, "write-tree"),
                intent=build_apply_intent(
                    loaded,
                    modules_enabled=True,
                    docker_enabled=False,
                    split_refs={},
                    deploy_requested=False,
                ).to_record(),
                first_provision=False,
                operation_token="op-token-carried",
            )
        )
        source, commit_sha = _seed_real_module(tmp_path, "orgs")
        _embed_completed_module(
            project,
            source,
            "orgs",
            commit_sha,
            operation_token="op-token-carried",
        )
        state = StateManager(project).load()
        assert state is not None
        ctx = _context(project, config, state)

        assert _save_project_state(
            project,
            config,
            state,
            ["orgs"],
            ctx.delta,
            verified_commit_shas={"orgs": commit_sha},
        )
        saved = StateManager(project).load()
        assert saved is not None
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_historical_checkpoint_same_intent_refuses_public_retry(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Another operation's checkpoint with the same intent still refuses."""
        project, orgs_sha = _read_through_cli_project(
            tmp_path,
            orgs_token="op-token-historical",
            ledger_token="op-token-discard",
        )
        state_bytes = (project / ".quickscale" / "state.yml").read_bytes()
        ledger_bytes = (project / ".quickscale" / "apply-recovery.yml").read_bytes()
        monkeypatch.chdir(tmp_path)

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=AssertionError("generation must be skipped"),
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ),
        ):
            result = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--yes",
                    "--split-ref",
                    f"orgs={orgs_sha}",
                ],
            )

        assert result.exit_code != 0
        assert _orgs_vintage_id() in result.output
        assert (project / ".quickscale" / "state.yml").read_bytes() == state_bytes
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def _public_apply_stack(
        self,
        orgs_source: Path,
        orgs_sha: str,
        calls: list[str],
    ) -> ExitStack:
        stack = ExitStack()
        stack.enter_context(
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=AssertionError("generation must be skipped"),
            )
        )
        stack.enter_context(
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps")
        )
        stack.enter_context(
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps")
        )
        stack.enter_context(
            patch("quickscale_cli.commands._steps._run_module_dependency_steps")
        )
        stack.enter_context(
            patch("quickscale_cli.commands._steps._run_dependency_setup_step")
        )
        stack.enter_context(
            patch("quickscale_cli.commands._steps._run_mutable_config_step")
        )
        stack.enter_context(
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            )
        )
        stack.enter_context(
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=_fake_embedder(orgs_source, orgs_sha, "orgs", calls),
            )
        )
        return stack

    def test_public_first_apply_interrupted_before_marker_retry_persists(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Real binder/writer: interruption before the marker, plain retry stamps."""
        import quickscale_cli.commands._state_snapshot as _state_snapshot_module

        _prove_fixture_seals(monkeypatch)
        project, orgs_source, orgs_sha = _first_apply_project(tmp_path)
        calls: list[str] = []
        monkeypatch.chdir(tmp_path)
        with (
            self._public_apply_stack(orgs_source, orgs_sha, calls),
            patch.object(
                _state_snapshot_module,
                "_build_project_state_snapshot",
                side_effect=RuntimeError("interrupted before snapshot"),
            ),
        ):
            first = CliRunner().invoke(
                apply, ["myapp/quickscale.yml", "--no-docker", "--yes"]
            )

        assert first.exit_code != 0
        assert calls == ["orgs"]
        raw = StateManager(project).load()
        assert raw is not None
        assert "orgs" not in raw.modules
        ledger = LedgerManager(project).load()
        assert ledger is not None and ledger.operation_token
        assert ledger.resume_checkpoint is None

        with self._public_apply_stack(orgs_source, orgs_sha, calls):
            retry = CliRunner().invoke(
                apply, ["myapp/quickscale.yml", "--no-docker", "--yes"]
            )

        assert retry.exit_code == 0, retry.output
        assert calls == ["orgs"]
        saved = StateManager(project).load()
        assert saved is not None
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_public_first_apply_interrupted_after_marker_retry_persists(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Real binder/writer: interruption after the marker, plain retry stamps."""
        import quickscale_cli.commands._state as _state_module

        _prove_fixture_seals(monkeypatch)
        project, orgs_source, orgs_sha = _first_apply_project(tmp_path)
        calls: list[str] = []
        monkeypatch.chdir(tmp_path)
        with (
            self._public_apply_stack(orgs_source, orgs_sha, calls),
            patch.object(
                _state_module,
                "_persist_state_snapshot",
                return_value=False,
            ),
        ):
            first = CliRunner().invoke(
                apply, ["myapp/quickscale.yml", "--no-docker", "--yes"]
            )

        assert first.exit_code != 0
        assert calls == ["orgs"]
        raw = StateManager(project).load()
        assert raw is not None
        assert "orgs" not in raw.modules
        ledger = LedgerManager(project).load()
        assert ledger is not None and ledger.operation_token
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == "post-embed state snapshot"

        with self._public_apply_stack(orgs_source, orgs_sha, calls):
            retry = CliRunner().invoke(
                apply, ["myapp/quickscale.yml", "--no-docker", "--yes"]
            )

        assert retry.exit_code == 0, retry.output
        assert calls == ["orgs"]
        saved = StateManager(project).load()
        assert saved is not None
        assert _orgs_vintage_key() in (saved.project.adopted_contract_steps or ())

    def test_retry_keeps_completed_sha_when_the_next_embed_fails(
        self,
        tmp_path: Path,
    ) -> None:
        """A later failure still persists the carried module's verified ref."""
        config = _config("analytics", "blog")
        project = tmp_path / "myapp"
        _init_project(project, config)
        state = StateManager(project).load()
        assert state is not None
        completed_source, completed_sha = _seed_source_module(tmp_path, "analytics")
        _embed_completed_module(project, completed_source, "analytics", completed_sha)
        ctx = _context(project, config, state)

        def _fake_failed_embed(
            path,
            module_name,
            *,
            skip_auth_migration_check,
            provenance_sink,
            module_options=None,
        ):
            del skip_auth_migration_check, provenance_sink, module_options
            assert module_name == "blog"
            blog_dir = path / "modules" / "blog"
            blog_dir.mkdir(parents=True, exist_ok=True)
            (blog_dir / "module.yml").write_text('name: blog\nversion: "0.90.0"\n')
            return False

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=_fake_failed_embed,
            ),
            pytest.raises(click.Abort),
        ):
            _embed_modules_for_apply(ctx, no_modules=False, split_ref_overrides=None)

        saved = StateManager(project).load()
        assert saved is not None
        assert saved.modules["analytics"].commit_sha == completed_sha
        assert "blog" not in saved.modules
        assert (
            _git(project, "log", "-1", "--format=%s", "HEAD")
            == "Partial module: blog (incomplete)"
        )
        assert (
            "Add module: analytics" in _git(project, "log", "--format=%s").splitlines()
        )

    def test_ambiguous_existing_prefix_refuses_before_embedding(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """An existing module path without checkpoint evidence refuses cleanly."""
        config = _config("analytics")
        project = tmp_path / "myapp"
        _init_project(project, config)
        state = StateManager(project).load()
        assert state is not None
        prefix = project / "modules" / "analytics"
        prefix.mkdir(parents=True)
        (prefix / "module.yml").write_text('name: analytics\nversion: "0.90.0"\n')
        baseline_head = _git(project, "rev-parse", "HEAD")
        ctx = _context(project, config, state)

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=AssertionError("an ambiguous prefix must not embed"),
            ),
            pytest.raises(click.Abort),
        ):
            _embed_modules_for_apply(ctx, no_modules=False, split_ref_overrides=None)

        captured = capsys.readouterr()
        assert "cannot be proven a completed QuickScale embed" in captured.err
        assert "analytics" in captured.err
        assert _git(project, "rev-parse", "HEAD") == baseline_head

    def test_dirty_failed_module_refuses_and_keeps_the_completed_checkpoint(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """A dirty partial cleanup refuses while the completed checkpoint survives."""
        config = _config("analytics", "blog")
        project = tmp_path / "myapp"
        _init_project(project, config)
        state = StateManager(project).load()
        assert state is not None
        completed_source, completed_sha = _seed_source_module(tmp_path, "analytics")
        _embed_completed_module(project, completed_source, "analytics", completed_sha)
        completed_head = _git(project, "rev-parse", "HEAD")

        failed_prefix = project / "modules" / "blog"
        failed_prefix.mkdir(parents=True)
        (failed_prefix / "module.yml").write_text('name: blog\nversion: "0.90.0"\n')
        assert (
            _git_commit(
                project,
                "Partial module: blog (incomplete)",
                module_name="blog",
            )
            is True
        )
        (failed_prefix / "leftover.txt").write_text("cleanup failed\n")
        partial_head = _git(project, "rev-parse", "HEAD")
        ctx = _context(project, config, state)

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=AssertionError("a dirty partial prefix must not embed"),
            ),
            pytest.raises(click.Abort),
        ):
            _embed_modules_for_apply(ctx, no_modules=False, split_ref_overrides=None)

        captured = capsys.readouterr()
        assert "blog" in captured.err
        assert "changes" in captured.err
        assert _git(project, "rev-parse", "HEAD") == partial_head
        subjects = _git(project, "log", "--format=%s").splitlines()
        assert "Add module: analytics" in subjects
        assert completed_head in _git(project, "rev-list", "HEAD")


class TestFirstProvisionAdmission:
    """A first provision stopped before state.yml resumes without regeneration."""

    def test_pending_recovery_with_verified_prefixes_is_admitted(self) -> None:
        """Completed local evidence lets the retry pass the regeneration gate."""
        ctx = SimpleNamespace(
            existing_state=None,
            has_pending_post_embed_recovery=True,
            discard_recovery=False,
            first_provision_retry=FirstProvisionVerification(module_shas={}),
        )

        enforce_pending_recovery_before_regeneration(ctx)

        ctx.first_provision_retry = None
        with pytest.raises(click.Abort):
            enforce_pending_recovery_before_regeneration(ctx)

    def test_check_output_directory_admits_only_a_verified_retry(
        self,
        tmp_path: Path,
    ) -> None:
        """The preflight accepts the retry flag and keeps the plain refusal otherwise."""
        project = tmp_path / "myapp"
        project.mkdir()
        (project / "manage.py").write_text("# generated\n")

        _check_output_directory(project, None, False, first_provision_retry=True)

        with pytest.raises(click.Abort):
            _check_output_directory(project, None, False)

    def test_public_apply_refuses_a_tracked_missing_prefix_without_mutation(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A missing worktree prefix still tracked by Git keeps the refusal."""
        config = _config("storage", "notifications")
        project = tmp_path / "myapp"
        _init_project(project, config, with_state=False)
        for module_name in ("storage", "notifications"):
            source, commit_sha = _seed_source_module(tmp_path, module_name)
            _embed_completed_module(project, source, module_name, commit_sha)
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        intent = build_apply_intent(
            loaded,
            modules_enabled=True,
            docker_enabled=False,
            split_refs={},
            deploy_requested=False,
        ).to_record()
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=_git(project, "write-tree"),
                intent=intent,
                first_provision=True,
            )
        )
        ledger_path = project / ".quickscale" / "apply-recovery.yml"
        ledger_bytes = ledger_path.read_bytes()
        head = _git(project, "rev-parse", "HEAD")
        shutil.rmtree(project / "modules" / "notifications")
        status_before = _git(project, "status", "--porcelain")
        generation = Mock(side_effect=AssertionError("generation must be skipped"))
        monkeypatch.chdir(tmp_path)

        with patch(
            "quickscale_cli.commands._generation._generate_new_project",
            generation,
        ):
            result = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--acknowledge-contract-vintage",
                    "--yes",
                ],
            )

        assert result.exit_code != 0
        assert "Directory already exists" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert ledger_path.read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head
        assert _git(project, "status", "--porcelain") == status_before
        assert "Add module: storage" in _git(project, "log", "--format=%s").splitlines()

    def _seed_retry_target(
        self,
        tmp_path: Path,
        module_name: str,
    ) -> tuple[Path, str]:
        """Seed a first-provision target with one completed embed."""
        project = tmp_path / "myapp"
        _init_project(project, _config(module_name), with_state=False)
        # A generated project carries matching lockstep pins; the recorded
        # kit lockstep proof rechecks them on acknowledged retries.
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        _git(project, "add", "-A")
        _git(project, "commit", "-qm", "Add pyproject")
        source, commit_sha = _seed_source_module(tmp_path, module_name)
        _embed_completed_module(project, source, module_name, commit_sha)
        return project, commit_sha

    def _seed_retry_ledger(
        self,
        project: Path,
        module_name: str,
        split_ref: str,
        *,
        first_provision: bool = True,
    ) -> bytes:
        """Bind the pending intent to the original split-ref selection."""
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        intent = build_apply_intent(
            loaded,
            modules_enabled=True,
            docker_enabled=False,
            split_refs={module_name: split_ref},
            deploy_requested=False,
        ).to_record()
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=_git(project, "write-tree"),
                intent=intent,
                first_provision=first_provision,
                # A ledger written by a tracking CLI: no unresolved
                # Railway submission ambiguity belongs to these embeds.
                railway_deploy_tracking_format=1,
            )
        )
        return (project / ".quickscale" / "apply-recovery.yml").read_bytes()

    def _invoke_retry(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *extra_args: str,
    ) -> tuple[Mock, object]:
        """Run the public command with generation and heavy steps stubbed."""
        monkeypatch.chdir(tmp_path)
        generation = Mock(side_effect=AssertionError("generation must be skipped"))
        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                generation,
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
        ):
            result = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--acknowledge-contract-vintage",
                    "--yes",
                    *extra_args,
                ],
            )
        return generation, result

    def test_discard_refuses_a_changed_split_ref_for_a_completed_embed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A changed ref on a carried embed refuses before rebinding recovery."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        ledger_bytes = self._seed_retry_ledger(project, "storage", commit_sha)
        head = _git(project, "rev-parse", "HEAD")
        monkeypatch.chdir(tmp_path)

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
            "--split-ref",
            f"storage={'b' * 40}",
        )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head

    def test_discard_refuses_a_selection_text_that_merely_matches_the_carried_sha(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A ref string equal to the SHA is not proof of the resolved selection."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        ledger_bytes = self._seed_retry_ledger(project, "storage", "b" * 40)
        monkeypatch.chdir(tmp_path)

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
            "--split-ref",
            f"storage={commit_sha}",
        )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes

    def test_incremental_discard_refuses_a_changed_carried_embed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An existing-project carry refuses a changed intent before state writes."""
        project = tmp_path / "myapp"
        _init_project(project, _config("storage"), with_state=True)
        source, commit_sha = _seed_source_module(tmp_path, "storage")
        _embed_completed_module(project, source, "storage", commit_sha)
        ledger_bytes = self._seed_retry_ledger(
            project, "storage", commit_sha, first_provision=False
        )
        state_path = project / ".quickscale" / "state.yml"
        state_bytes = state_path.read_bytes()
        head = _git(project, "rev-parse", "HEAD")

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
            "--split-ref",
            f"storage={'b' * 40}",
        )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        assert state_path.read_bytes() == state_bytes
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head

    def test_first_provision_discard_refuses_a_changed_scaffold_intent(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A changed intent cannot reuse a scaffold generated for another one."""
        original = _config()
        project = tmp_path / "myapp"
        _init_project(project, original, with_state=False)
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        intent = build_apply_intent(
            loaded,
            modules_enabled=True,
            docker_enabled=False,
            split_refs={},
            deploy_requested=False,
        ).to_record()
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=_git(project, "write-tree"),
                intent=intent,
                first_provision=True,
                railway_deploy_tracking_format=1,
            )
        )
        ledger_path = project / ".quickscale" / "apply-recovery.yml"
        ledger_bytes = ledger_path.read_bytes()
        head = _git(project, "rev-parse", "HEAD")
        changed = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="newpkg", theme="showcase_react"
            ),
            modules={},
            docker=DockerConfig(start=False, build=True),
        )
        (project / "quickscale.yml").write_text(generate_yaml(changed))

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
        )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert ledger_path.read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head

    def test_incremental_discard_refuses_an_ambiguous_prefix_before_rebinding(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An ambiguous scheduled prefix is settled before the recovery pointer."""
        project = tmp_path / "myapp"
        _init_project(project, _config("storage"), with_state=True)
        source, commit_sha = _seed_source_module(tmp_path, "storage")
        run_git_subtree_add(
            prefix="modules/storage",
            remote=str(source),
            branch=commit_sha,
            squash=True,
            path=project,
        )
        ledger_bytes = self._seed_retry_ledger(
            project, "storage", commit_sha, first_provision=False
        )
        state_path = project / ".quickscale" / "state.yml"
        state_bytes = state_path.read_bytes()
        head = _git(project, "rev-parse", "HEAD")

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
            "--split-ref",
            f"storage={'b' * 40}",
        )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        assert state_path.read_bytes() == state_bytes
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head

        _git(project, "commit", "--allow-empty", "-qm", "Add module: storage")
        repaired_head = _git(project, "rev-parse", "HEAD")
        repaired_state = state_path.read_bytes()
        repaired_ledger = (project / ".quickscale" / "apply-recovery.yml").read_bytes()

        second_generation, second = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--split-ref",
            f"storage={'b' * 40}",
        )

        assert second.exit_code != 0
        assert "differ from the interrupted run" in second.output
        second_generation.assert_not_called()
        assert state_path.read_bytes() == repaired_state
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == repaired_ledger
        assert _git(project, "rev-parse", "HEAD") == repaired_head

    def test_force_generation_refuses_a_tracked_missing_prefix(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A forced generation cannot replace unproven tracked module evidence."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        ledger_bytes = self._seed_retry_ledger(project, "storage", commit_sha)
        head = _git(project, "rev-parse", "HEAD")
        shutil.rmtree(project / "modules" / "storage")
        status_before = _git(project, "status", "--porcelain")

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--force",
            "--discard-recovery",
        )

        assert result.exit_code != 0
        assert "cannot be proven from local checkpoint evidence" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head
        assert _git(project, "status", "--porcelain") == status_before

    def test_force_generation_refuses_an_unreadable_git_census(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An unreadable census refuses before a forced generation can replace it."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        ledger_bytes = self._seed_retry_ledger(project, "storage", commit_sha)
        head = _git(project, "rev-parse", "HEAD")
        shutil.rmtree(project / "modules" / "storage")
        _git(project, "add", "-A", "--", "modules")
        status_before = _git(project, "status", "--porcelain")
        original_run_git = _module_checkpoints._run_git

        def _failing_run_git(path, arguments, *, index_file=None):
            if "ls-tree" in arguments:
                return subprocess.CompletedProcess(
                    args=arguments,
                    returncode=128,
                    stdout=b"",
                    stderr=b"",
                )
            return original_run_git(path, arguments, index_file=index_file)

        monkeypatch.setattr(_module_checkpoints, "_run_git", _failing_run_git)

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--force",
            "--discard-recovery",
        )

        assert result.exit_code != 0
        assert "Git module census could not be read" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head
        assert _git(project, "status", "--porcelain") == status_before

    def test_force_generation_refuses_an_unreadable_repository_probe(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An unreadable repository probe is not an empty census."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        ledger_bytes = self._seed_retry_ledger(project, "storage", commit_sha)
        head = _git(project, "rev-parse", "HEAD")
        shutil.rmtree(project / "modules" / "storage")
        _git(project, "add", "-A", "--", "modules")
        status_before = _git(project, "status", "--porcelain")
        original_run_git = _module_checkpoints._run_git

        def _failing_run_git(path, arguments, *, index_file=None):
            if "rev-parse" in arguments and "--git-dir" in arguments:
                return subprocess.CompletedProcess(
                    args=arguments,
                    returncode=128,
                    stdout=b"",
                    stderr=b"",
                )
            return original_run_git(path, arguments, index_file=index_file)

        monkeypatch.setattr(_module_checkpoints, "_run_git", _failing_run_git)

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--force",
            "--discard-recovery",
        )

        assert result.exit_code != 0
        assert "Git module census could not be read" in result.output
        generation.assert_not_called()
        assert not (project / ".quickscale" / "state.yml").exists()
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head
        assert _git(project, "status", "--porcelain") == status_before

    def test_discard_refuses_an_omitted_unrecorded_prefix(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An interrupted prefix stays visible when the retry omits it."""
        project = tmp_path / "myapp"
        _init_project(project, _config("storage"), with_state=True)
        source, commit_sha = _seed_source_module(tmp_path, "storage")
        _embed_completed_module(project, source, "storage", commit_sha)
        ledger_bytes = self._seed_retry_ledger(
            project, "storage", commit_sha, first_provision=False
        )
        state_path = project / ".quickscale" / "state.yml"
        state_bytes = state_path.read_bytes()
        head = _git(project, "rev-parse", "HEAD")
        (project / "quickscale.yml").write_text(generate_yaml(_config()))

        with patch(
            "quickscale_cli.commands._context_provenance._attempt_provenance_repair_if_needed"
        ) as repair:
            generation, result = self._invoke_retry(
                tmp_path,
                monkeypatch,
                "--discard-recovery",
            )

        assert result.exit_code != 0
        assert "Cannot change the apply intent" in result.output
        generation.assert_not_called()
        repair.assert_not_called()
        assert state_path.read_bytes() == state_bytes
        assert (
            project / ".quickscale" / "apply-recovery.yml"
        ).read_bytes() == ledger_bytes
        assert _git(project, "rev-parse", "HEAD") == head

    def test_discard_reuses_the_same_carried_ref(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The same recorded ref stays eligible for offline reuse."""
        project, commit_sha = self._seed_retry_target(tmp_path, "storage")
        self._seed_retry_ledger(project, "storage", commit_sha)

        generation, result = self._invoke_retry(
            tmp_path,
            monkeypatch,
            "--discard-recovery",
            "--split-ref",
            f"storage={commit_sha}",
        )

        assert result.exit_code == 0, result.output
        generation.assert_not_called()
        saved = StateManager(project).load()
        assert saved is not None
        assert saved.modules["storage"].commit_sha == commit_sha

    def test_public_apply_resumes_verified_first_provision_without_generation(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The public command resumes the interrupted first provision and records the SHA."""
        config = _config("storage")
        project = tmp_path / "myapp"
        _init_project(project, config, with_state=False)
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n',
            encoding="utf-8",
        )
        _git(project, "add", "-A")
        _git(project, "commit", "-qm", "Add pyproject")
        source, commit_sha = _seed_source_module(tmp_path, "storage")
        _embed_completed_module(project, source, "storage", commit_sha)
        loaded = _load_and_validate_config(
            project / "quickscale.yml", write_normalized=False
        )
        intent = build_apply_intent(
            loaded,
            modules_enabled=True,
            docker_enabled=False,
            split_refs={},
            deploy_requested=False,
        ).to_record()
        LedgerManager(project).save(
            RecoveryLedger(
                git_index_checkpoint=_git(project, "write-tree"),
                intent=intent,
                first_provision=True,
            )
        )
        assert not (project / ".quickscale" / "state.yml").exists()
        generation = Mock(side_effect=AssertionError("generation must be skipped"))
        monkeypatch.chdir(tmp_path)

        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                generation,
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
        ):
            result = CliRunner().invoke(
                apply,
                [
                    "myapp/quickscale.yml",
                    "--no-docker",
                    "--acknowledge-contract-vintage",
                    "--yes",
                ],
            )

        assert result.exit_code == 0, result.output
        generation.assert_not_called()
        saved = StateManager(project).load()
        assert saved is not None
        assert saved.modules["storage"].commit_sha == commit_sha
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()
