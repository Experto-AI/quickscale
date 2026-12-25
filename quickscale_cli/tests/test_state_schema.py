"""Tests for QuickScale state schema and StateManager"""

import os
import pwd
import re
import shutil
import stat
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest
import yaml

from quickscale_core.schema import _state_writer
from quickscale_core.schema.config_schema import ConfigValidationError

from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateError,
    StateManager,
    StateVerificationError,
)


class TestModuleState:
    """Tests for ModuleState dataclass"""

    def test_module_state_creation(self):
        """Test creating a ModuleState"""
        module = ModuleState(
            name="auth",
            version="1.0.0",
            commit_sha="abc123",
            embedded_at="2025-01-01T00:00:00",
            options={"registration": True},
        )

        assert module.name == "auth"
        assert module.version == "1.0.0"
        assert module.commit_sha == "abc123"
        assert module.embedded_at == "2025-01-01T00:00:00"
        assert module.options == {"registration": True}

    def test_module_state_defaults(self):
        """Test ModuleState with default values"""
        module = ModuleState(name="auth")

        assert module.name == "auth"
        assert module.version is None
        assert module.commit_sha is None
        assert isinstance(module.embedded_at, str)
        assert module.options == {}

    def test_module_state_normalizes_legacy_prefixed_version(self):
        """Legacy v-prefixed module versions should normalize on load/save."""
        module = ModuleState(name="auth", version="v1.0.0")

        assert module.version == "1.0.0"

    def test_module_state_rejects_legacy_auth_keys(self):
        """Legacy auth keys raise ConfigValidationError in ModuleState."""
        with pytest.raises(ConfigValidationError, match="allow_registration"):
            ModuleState(
                name="auth",
                options={
                    "registration_enabled": True,
                    "allow_registration": False,
                    "social_providers": ["google"],
                },
            )


class TestProjectState:
    """Tests for ProjectState dataclass"""

    def test_project_state_creation(self):
        """Test creating a ProjectState"""
        project = ProjectState(
            slug="myapp",
            package="myapp",
            theme="showcase_react",
            project_contract="0.87.0",
            created_at="2025-01-01T00:00:00",
            last_applied="2025-01-02T00:00:00",
        )

        assert project.slug == "myapp"
        assert project.theme == "showcase_react"
        assert project.project_contract == "0.87.0"
        assert project.created_at == "2025-01-01T00:00:00"
        assert project.last_applied == "2025-01-02T00:00:00"

    def test_project_state_defaults(self):
        """Test ProjectState with default timestamps"""
        project = ProjectState(slug="myapp", package="myapp", theme="showcase_react")

        assert project.slug == "myapp"
        assert project.theme == "showcase_react"
        assert project.project_contract is None
        assert isinstance(project.created_at, str)
        assert isinstance(project.last_applied, str)


class TestQuickScaleState:
    """Tests for QuickScaleState dataclass"""

    def test_quickscale_state_creation(self):
        """Test creating a complete QuickScaleState"""
        project = ProjectState(slug="myapp", package="myapp", theme="showcase_react")
        auth_module = ModuleState(name="auth", version="1.0.0")

        state = QuickScaleState(
            version="1",
            project=project,
            modules={"auth": auth_module},
        )

        assert state.version == "1"
        assert state.project.slug == "myapp"
        assert "auth" in state.modules
        assert state.modules["auth"].name == "auth"

    def test_quickscale_state_empty_modules(self):
        """Test QuickScaleState with no modules"""
        project = ProjectState(slug="myapp", package="myapp", theme="showcase_react")
        state = QuickScaleState(version="1", project=project)

        assert state.version == "1"
        assert state.project.slug == "myapp"
        assert state.modules == {}


class TestStateManager:
    """Tests for StateManager class"""

    def test_state_manager_initialization(self):
        """Test StateManager initialization"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            assert manager.project_path == project_path
            assert manager.state_dir == project_path / ".quickscale"
            assert manager.state_file == project_path / ".quickscale" / "state.yml"

    def test_load_nonexistent_state(self):
        """Test loading state when file doesn't exist"""
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = StateManager(Path(tmpdir))
            state = manager.load()

            assert state is None

    def test_save_and_load_state(self):
        """Test saving and loading state"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create state
            project = ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            )
            auth_module = ModuleState(
                name="auth",
                version="1.0.0",
                commit_sha="abc123",
                embedded_at="2025-01-01T00:00:00",
                options={"registration": True},
            )
            state = QuickScaleState(
                version="1",
                project=project,
                modules={"auth": auth_module},
            )

            # Save state
            manager.save(state)

            # Verify file exists
            assert manager.state_file.exists()

            # Load state
            loaded_state = manager.load()

            assert loaded_state is not None
            assert loaded_state.version == "1"
            assert loaded_state.project.slug == "myapp"
            assert loaded_state.project.theme == "showcase_react"
            assert loaded_state.project.project_contract is None
            assert "auth" in loaded_state.modules
            assert loaded_state.modules["auth"].name == "auth"
            assert loaded_state.modules["auth"].version == "1.0.0"
            assert loaded_state.modules["auth"].options == {"registration": True}

    def test_save_and_load_state_round_trips_crm_canonical_keys(self):
        """Canonical CRM keys round-trip through save and load."""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            project = ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            )
            crm_module = ModuleState(
                name="crm",
                version="1.0.0",
                commit_sha="def456",
                embedded_at="2025-01-01T00:00:00",
                options={
                    "api_enabled": True,
                    "deals_per_page": 25,
                    "contacts_per_page": 50,
                },
            )
            state = QuickScaleState(
                version="1",
                project=project,
                modules={"crm": crm_module},
            )

            manager.save(state)

            saved_data = yaml.safe_load(manager.state_file.read_text())
            assert saved_data["modules"]["crm"]["options"] == {
                "api_enabled": True,
                "deals_per_page": 25,
                "contacts_per_page": 50,
            }

            loaded_state = manager.load()
            assert loaded_state is not None
            assert loaded_state.modules["crm"].options == {
                "api_enabled": True,
                "deals_per_page": 25,
                "contacts_per_page": 50,
            }

    def test_load_state_rejects_legacy_auth_keys(self):
        """Legacy auth keys in state file raise StateError wrapping ConfigValidationError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            manager.state_dir.mkdir(parents=True, exist_ok=True)
            manager.state_file.write_text(
                'version: "1"\n'
                "project:\n"
                "  slug: myapp\n"
                "  package: myapp\n"
                "  theme: showcase_react\n"
                "modules:\n"
                "  auth:\n"
                '    version: "1.0.0"\n'
                "    options:\n"
                "      registration_enabled: true\n"
                "      allow_registration: false\n"
                "      social_providers:\n"
                "        - google\n"
            )

            with pytest.raises(StateError, match="allow_registration"):
                manager.load()

    def test_load_state_rejects_other_retired_keys_despite_cutover_drop(self):
        """Only the analytics cutover key is tolerated at state load (rule 6)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            manager.state_dir.mkdir(parents=True, exist_ok=True)
            manager.state_file.write_text(
                'version: "1"\n'
                "project:\n"
                "  slug: myapp\n"
                "  package: myapp\n"
                "  theme: showcase_react\n"
                "modules:\n"
                "  backups:\n"
                '    version: "1.0.0"\n'
                "    options:\n"
                "      remote_access_key_id: SOME_KEY\n"
            )

            with pytest.raises(StateError, match="remote_access_key_id"):
                manager.load()

    def test_save_state_atomic(self):
        """Test that state saving is atomic (uses temporary file)"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            project = ProjectState(
                slug="myapp", package="myapp", theme="showcase_react"
            )
            state = QuickScaleState(version="1", project=project)

            manager.save(state)

            # Verify no .tmp file left behind
            tmp_files = list(project_path.glob("**/*.tmp"))
            assert len(tmp_files) == 0

    def test_update_state(self):
        """Test updating state with new timestamp"""
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = StateManager(Path(tmpdir))

            project = ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            )
            state = QuickScaleState(version="1", project=project)

            # Save initial state
            manager.save(state)

            # Update state
            manager.update(state)

            # Load and verify last_applied was updated
            loaded_state = manager.load()
            assert loaded_state is not None
            assert loaded_state.project.last_applied != "2025-01-01T00:00:00"

    def test_load_invalid_yaml(self):
        """Test loading state with invalid YAML"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create invalid YAML file
            manager.state_dir.mkdir(parents=True, exist_ok=True)
            with open(manager.state_file, "w") as f:
                f.write("invalid: [unclosed")

            with pytest.raises(StateError, match="Failed to parse state file"):
                manager.load()

    def test_load_invalid_structure(self):
        """Test loading state with invalid structure"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create state file with invalid structure
            manager.state_dir.mkdir(parents=True, exist_ok=True)
            with open(manager.state_file, "w") as f:
                yaml.dump("not a dict", f)

            with pytest.raises(StateError, match="State file must be a YAML mapping"):
                manager.load()

    def test_verify_filesystem_no_state(self):
        """Test filesystem verification when no state exists"""
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = StateManager(Path(tmpdir))
            drift = manager.verify_filesystem()

            assert drift["orphaned_modules"] == []
            assert drift["missing_modules"] == []

    def test_verify_filesystem_orphaned_modules(self):
        """Test detection of orphaned modules (in filesystem but not in state)"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create state without auth module
            project = ProjectState(
                slug="myapp", package="myapp", theme="showcase_react"
            )
            state = QuickScaleState(version="1", project=project, modules={})
            manager.save(state)

            # Create auth module in filesystem
            modules_dir = project_path / "modules" / "auth"
            modules_dir.mkdir(parents=True)

            # Verify drift
            drift = manager.verify_filesystem()
            assert "auth" in drift["orphaned_modules"]
            assert drift["missing_modules"] == []

    def test_verify_filesystem_missing_modules(self):
        """Test detection of missing modules (in state but not in filesystem)"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create state with auth module
            project = ProjectState(
                slug="myapp", package="myapp", theme="showcase_react"
            )
            auth_module = ModuleState(name="auth")
            state = QuickScaleState(
                version="1", project=project, modules={"auth": auth_module}
            )
            manager.save(state)

            # Don't create auth module in filesystem

            # Verify drift
            drift = manager.verify_filesystem()
            assert drift["orphaned_modules"] == []
            assert "auth" in drift["missing_modules"]

    def test_verify_filesystem_consistent(self):
        """Test filesystem verification when state matches filesystem"""
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = Path(tmpdir)
            manager = StateManager(project_path)

            # Create state with auth module
            project = ProjectState(
                slug="myapp", package="myapp", theme="showcase_react"
            )
            auth_module = ModuleState(name="auth")
            state = QuickScaleState(
                version="1", project=project, modules={"auth": auth_module}
            )
            manager.save(state)

            # Create auth module in filesystem
            modules_dir = project_path / "modules" / "auth"
            modules_dir.mkdir(parents=True)

            # Verify no drift
            drift = manager.verify_filesystem()
            assert drift["orphaned_modules"] == []
            assert drift["missing_modules"] == []


def _minimal_state(slug: str = "myapp") -> QuickScaleState:
    """Return a state document with one identifiable project slug."""
    return QuickScaleState(
        version="1",
        project=ProjectState(slug=slug, package=slug, theme="showcase_react"),
    )


def _default_acl_user() -> str:
    """Return the current user's spelling for a named default-ACL entry."""
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return str(os.getuid())


class TestStateManagerStaging:
    """State publication follows the operator's file-creation policy."""

    def test_save_inherits_a_default_acl_under_a_restrictive_umask(
        self, tmp_path: Path
    ) -> None:
        """The published state keeps an inherited default ACL, not a chmod mode."""
        if shutil.which("setfacl") is None or shutil.which("getfacl") is None:
            pytest.skip("ACL tooling is unavailable")
        state_dir = tmp_path / ".quickscale"
        state_dir.mkdir()
        user = _default_acl_user()
        applied = subprocess.run(
            [
                "setfacl",
                "-d",
                "-m",
                f"u:{user}:r--,u::rwx,g::rwx,o::---,m::rwx",
                str(state_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if applied.returncode != 0:
            pytest.skip(f"default ACLs are unsupported here: {applied.stderr.strip()}")

        manager = StateManager(tmp_path)
        previous = os.umask(0o077)
        try:
            manager.save(_minimal_state("first"))
            manager.save(_minimal_state("second"))
        finally:
            os.umask(previous)

        listing = subprocess.run(
            ["getfacl", "-p", str(manager.state_file)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        inherited = re.search(
            rf"^user:(?:{re.escape(user)}|{os.getuid()}):r--$",
            listing,
            re.MULTILINE,
        )
        effective_mask = re.search(r"^mask::rw-$", listing, re.MULTILINE)
        assert inherited is not None, listing
        assert effective_mask is not None, listing
        assert stat.S_IMODE(manager.state_file.stat().st_mode) == 0o660

    def test_save_refusal_keeps_another_writers_stage(self, tmp_path: Path) -> None:
        """A refused publication removes only its own stage."""
        manager = StateManager(tmp_path)
        manager.save(_minimal_state("committed"))
        committed = manager.state_file.read_bytes()
        other_stage = manager.state_dir / ".state.yml.other-writer.tmp"
        other_stage.write_text("other: writer\n", encoding="utf-8")

        def _refuse() -> None:
            raise RuntimeError("the admitted snapshot changed")

        with pytest.raises(StateVerificationError, match="admitted snapshot changed"):
            manager.save(_minimal_state("refused"), verify=_refuse)

        assert manager.state_file.read_bytes() == committed
        assert other_stage.read_text(encoding="utf-8") == "other: writer\n"
        assert list(manager.state_dir.glob("*.tmp")) == [other_stage]

    def test_save_refuses_a_replaced_stage(self, tmp_path: Path) -> None:
        """A stage replaced during verification is refused, not published."""
        manager = StateManager(tmp_path)
        manager.save(_minimal_state("committed"))
        committed = manager.state_file.read_bytes()
        replacement_path: list[Path] = []

        def _replace_stage() -> None:
            stage = next(manager.state_dir.glob(".state.yml.*.tmp"))
            stage.unlink()
            stage.write_text("replacement\n", encoding="utf-8")
            replacement_path.append(stage)

        with pytest.raises(StateError, match="staged state file changed"):
            manager.save(_minimal_state("refused"), verify=_replace_stage)

        assert manager.state_file.read_bytes() == committed
        assert replacement_path[0].read_text(encoding="utf-8") == "replacement\n"

    def test_save_verification_refusal_keeps_a_replaced_stage(
        self, tmp_path: Path
    ) -> None:
        """A refusing verification removes only the stage it still owns."""
        manager = StateManager(tmp_path)
        manager.save(_minimal_state("committed"))
        committed = manager.state_file.read_bytes()
        replacement_path: list[Path] = []

        def _replace_then_refuse() -> None:
            stage = next(manager.state_dir.glob(".state.yml.*.tmp"))
            stage.unlink()
            stage.write_text("replacement\n", encoding="utf-8")
            replacement_path.append(stage)
            raise RuntimeError("the admitted snapshot changed")

        with pytest.raises(StateVerificationError, match="admitted snapshot changed"):
            manager.save(_minimal_state("refused"), verify=_replace_then_refuse)

        assert manager.state_file.read_bytes() == committed
        assert replacement_path[0].read_text(encoding="utf-8") == "replacement\n"

    def test_save_keeps_a_replacement_when_identity_capture_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unproven entry is never unlinked when identity capture fails."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()
        replacements: list[Path] = []

        def _replace_then_fail(_descriptor: int) -> None:
            stage = next(manager.state_dir.glob(".state.yml.*.tmp"))
            stage.unlink()
            stage.write_text("replacement\n", encoding="utf-8")
            replacements.append(stage)
            raise OSError("fstat interrupted")

        monkeypatch.setattr(_state_writer.os, "fstat", _replace_then_fail)

        with pytest.raises(StateError, match="Failed to save state"):
            manager.save(_minimal_state())

        assert replacements[0].read_text(encoding="utf-8") == "replacement\n"

    def test_save_fdopen_failure_closes_the_descriptor(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failure before fdopen ownership closes the raw descriptor."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()
        descriptors: list[int] = []
        real_open = _state_writer.os.open

        def _record_open(*args: object, **kwargs: object) -> int:
            descriptor = real_open(*args, **kwargs)
            descriptors.append(descriptor)
            return descriptor

        def _fail_fdopen(*_args: object, **_kwargs: object) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(_state_writer.os, "open", _record_open)
        monkeypatch.setattr(_state_writer.os, "fdopen", _fail_fdopen)

        with pytest.raises(KeyboardInterrupt):
            manager.save(_minimal_state())

        assert descriptors
        with pytest.raises(OSError):
            os.fstat(descriptors[0])
        assert list(manager.state_dir.glob("*.tmp")) == []

    def test_flush_refuses_a_fifo_without_blocking(self, tmp_path: Path) -> None:
        """The consolidation read refuses a special file instead of blocking."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()
        os.mkfifo(manager.state_file)

        with pytest.raises(StateError, match="not a regular file"):
            manager.flush_empty_consolidated_sections()

    def test_save_interrupt_under_a_read_masked_umask_removes_the_stage(
        self, tmp_path: Path
    ) -> None:
        """Cancellation removes the owned stage even when its bytes are unreadable."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()

        def _interrupt() -> None:
            raise KeyboardInterrupt

        previous = os.umask(0o477)
        try:
            with pytest.raises(KeyboardInterrupt):
                manager.save(_minimal_state("interrupted"), verify=_interrupt)
        finally:
            os.umask(previous)

        assert list(manager.state_dir.glob("*.tmp")) == []

    def test_save_write_failure_removes_the_partial_stage(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed write leaves no stage, even after a partial write."""
        manager = StateManager(tmp_path)
        real_fdopen = _state_writer.os.fdopen

        class _PartialWriter:
            def __init__(self, descriptor: int) -> None:
                self._handle = real_fdopen(descriptor, "w", encoding="utf-8")

            def __enter__(self) -> "_PartialWriter":
                return self

            def write(self, _text: str) -> None:
                self._handle.write("partial")
                raise OSError("disk full")

            def flush(self) -> None:
                self._handle.flush()

            def fileno(self) -> int:
                return self._handle.fileno()

            def __exit__(self, *_exc: object) -> None:
                self._handle.close()

        monkeypatch.setattr(
            _state_writer.os,
            "fdopen",
            lambda descriptor, *_args, **_kwargs: _PartialWriter(descriptor),
        )

        with pytest.raises(StateError, match="Failed to save state"):
            manager.save(_minimal_state())

        assert list(manager.state_dir.glob("*.tmp")) == []

    def test_save_succeeds_when_the_creation_policy_masks_owner_read(
        self, tmp_path: Path
    ) -> None:
        """A read-masked creation policy still publishes the state file."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()
        previous = os.umask(0o477)
        try:
            manager.save(_minimal_state("masked"))
        finally:
            os.umask(previous)

        assert manager.state_file.exists()
        assert list(manager.state_dir.glob("*.tmp")) == []

    def test_save_interrupt_during_verification_leaves_no_stage(
        self, tmp_path: Path
    ) -> None:
        """A cancellation after staging removes the invocation-owned stage."""
        manager = StateManager(tmp_path)
        manager.save(_minimal_state("committed"))
        committed = manager.state_file.read_bytes()

        def _interrupt() -> None:
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            manager.save(_minimal_state("refused"), verify=_interrupt)

        assert manager.state_file.read_bytes() == committed
        assert list(manager.state_dir.glob("*.tmp")) == []

    def test_flush_uses_the_same_staging_policy(self, tmp_path: Path) -> None:
        """The consolidation write ignores a stale shared stage and keeps the umask."""
        manager = StateManager(tmp_path)
        manager.state_dir.mkdir()
        manager.state_file.write_text(
            "version: '1'\n"
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n",
            encoding="utf-8",
        )
        stale_stage = manager.state_dir / "state.tmp"
        stale_stage.write_text("stale writer\n", encoding="utf-8")
        os.chmod(stale_stage, 0o664)
        previous = os.umask(0o077)
        try:
            manager.flush_empty_consolidated_sections()
        finally:
            os.umask(previous)

        assert stale_stage.read_text(encoding="utf-8") == "stale writer\n"
        assert stat.S_IMODE(manager.state_file.stat().st_mode) == 0o600
        written = yaml.safe_load(manager.state_file.read_text(encoding="utf-8"))
        assert written["modules"] == {}
        assert written["managed_files"] == []
        assert list(manager.state_dir.glob("*.tmp")) == [stale_stage]

    def test_concurrent_saves_publish_one_intact_document(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two saves stage separately, publish atomically and leave no stage."""
        manager = StateManager(tmp_path)
        manager.save(_minimal_state("initial"))
        first_staged = threading.Event()
        second_published = threading.Event()
        stages: list[tuple[Path, int, int]] = []
        real_open = _state_writer.os.open

        def _record_open(path, flags, mode=0o777):
            descriptor = real_open(path, flags, mode)
            if flags & os.O_CREAT and flags & os.O_EXCL:
                stages.append((Path(path), flags, mode))
            return descriptor

        monkeypatch.setattr(_state_writer.os, "open", _record_open)
        errors: list[BaseException] = []

        def _first() -> None:
            def _verify() -> None:
                first_staged.set()
                if not second_published.wait(10):
                    raise AssertionError("the second save did not publish")

            try:
                manager.save(_minimal_state("first"), verify=_verify)
            except BaseException as error:  # pragma: no cover - reported below
                errors.append(error)

        def _second() -> None:
            try:
                if not first_staged.wait(10):
                    raise AssertionError("the first save did not stage")
                manager.save(_minimal_state("second"))
            except BaseException as error:  # pragma: no cover - reported below
                errors.append(error)
            finally:
                second_published.set()

        first = threading.Thread(target=_first)
        second = threading.Thread(target=_second)
        first.start()
        second.start()
        first.join(15)
        second.join(15)
        assert not first.is_alive() and not second.is_alive()
        assert errors == []
        assert len(stages) == 2
        assert len({path for path, _, _ in stages}) == 2
        assert all(flags & os.O_EXCL for _, flags, _ in stages)
        assert all(mode == 0o666 for _, _, mode in stages)
        assert list(manager.state_dir.glob("*.tmp")) == []
        loaded = manager.load()
        assert loaded is not None
        assert loaded.project.slug == "first"
