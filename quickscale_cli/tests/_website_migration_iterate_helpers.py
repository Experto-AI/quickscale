"""Shared helpers for the iterate website-migration tests."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
import pytest
from quickscale_core.generator import ProjectGenerator
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ProjectState,
    QuickScaleState,
    StateManager,
)
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion


def _write_donor(
    root: Path,
    *,
    slug: str = "iterate-donor",
    package: str = "iterate_donor",
    modules: tuple[str, ...] = (),
) -> Path:
    """Write a donor project holding only its desired-state file."""
    donor = root / "donor"
    donor.mkdir()
    lines = [
        'version: "1"',
        "project:",
        f"  slug: {slug}",
        f"  package: {package}",
        "  theme: showcase_react",
    ]
    if modules:
        lines.append("modules:")
        lines.extend(f"  {name}: null" for name in modules)
    else:
        lines.append("modules: {}")
    lines.append("docker: {}")
    (donor / "quickscale.yml").write_text("\n".join(lines) + "\n")
    return donor


def _write_project_config(project: Path, slug: str) -> None:
    package = slug.replace("-", "_")
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
        "docker: {}\n"
    )


def _generate_project(root: Path, slug: str) -> Path:
    """Generate a real QuickScale project with applied-state records."""
    project = root / slug
    ProjectGenerator(theme="showcase_react").generate(slug, project)
    _write_project_config(project, slug)
    package = slug.replace("-", "_")
    managed_paths = (
        f"{package}/settings/modules.py",
        f"{package}/urls_modules.py",
    )
    state_manager = StateManager(project)
    state_manager.save(
        QuickScaleState(
            version="1",
            project=ProjectState(
                slug=slug,
                package=package,
                theme="showcase_react",
            ),
            managed_files={
                relative_path: ManagedFileRecord(
                    path=relative_path,
                    hash=hashlib.sha256(
                        (project / relative_path).read_bytes()
                    ).hexdigest(),
                )
                for relative_path in managed_paths
            },
        )
    )
    state_manager.flush_empty_consolidated_sections()
    return project


def _install_subprocess_stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    template: Path | None = None,
    apply_returncode: int = 0,
    recorded_configs: list[str] | None = None,
    git_repo: bool = True,
    git_clean: bool = True,
    git_available: bool = True,
) -> list[dict[str, object]]:
    """Stub subprocess.run, simulating apply, git probes, and verification."""
    calls: list[dict[str, object]] = []
    configs = recorded_configs if recorded_configs is not None else []
    reserved_ports: dict[str, str] = {}

    def reserved_port(command: tuple[str, ...]) -> str | None:
        """Return the reserved loopback port the run's override file names."""
        compose_files = [
            Path(command[index + 1])
            for index, token in enumerate(command[:-1])
            if token == "-f" and command[index + 1] != "-"
        ]
        if not compose_files:
            return None
        match = re.search(r"127\.0\.0\.1:(\d+):5432", compose_files[-1].read_text())
        return match.group(1) if match else None

    def fake_run(argv: object, **kwargs: object) -> subprocess.CompletedProcess:
        command = tuple(argv)  # type: ignore[arg-type]
        calls.append(
            {
                "argv": command,
                "cwd": kwargs.get("cwd"),
                "input": kwargs.get("input"),
                "pass_fds": kwargs.get("pass_fds"),
            }
        )
        if command[:2] == ("git", "rev-parse"):
            if not git_available:
                raise FileNotFoundError("git")
            if not git_repo:
                raise subprocess.CalledProcessError(
                    128, command, stderr="fatal: not a git repository"
                )
            return subprocess.CompletedProcess(command, 0, stdout="true\n", stderr="")
        if command[:2] == ("git", "status"):
            stdout = b"" if git_clean else b" M tracked.txt\x00"
            return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr=b"")
        if command[:2] == ("quickscale", "apply"):
            working_dir = Path(str(kwargs["cwd"]))
            configs.append((working_dir / "quickscale.yml").read_text())
            if apply_returncode == 0 and template is not None:
                shutil.copytree(template, working_dir, dirs_exist_ok=True)
            return subprocess.CompletedProcess(
                command,
                apply_returncode,
                stdout="",
                stderr="apply failed" if apply_returncode else "",
            )
        if command[:2] == ("docker", "inspect"):
            if command[3] == "{{.State.Health.Status}}":
                return subprocess.CompletedProcess(
                    command, 0, stdout="healthy", stderr=""
                )
            if "Config.Labels" in command[3]:
                project = command[4].removesuffix("_db")
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {
                            "com.docker.compose.project": project,
                            "com.docker.compose.service": "db",
                        }
                    ),
                    stderr="",
                )
            if "Config.Env" in command[3]:
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        [
                            "POSTGRES_DB=iterate_donor",
                            "POSTGRES_USER=postgres",
                            "POSTGRES_PASSWORD=postgres",
                        ]
                    ),
                    stderr="",
                )
            if "Mounts" in command[3]:
                return subprocess.CompletedProcess(
                    command, 0, stdout=json.dumps([]), stderr=""
                )
            if "NetworkSettings.Ports" in command[3]:
                project = command[4].removesuffix("_db")
                port = reserved_ports.get(project)
                assert port is not None
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": port}]}
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(command, 0, stdout="true", stderr="")
        if command[:3] == ("docker", "compose", "--project-name"):
            if "config" in command:
                project = command[3]
                port = reserved_port(command)
                db_service: dict[str, object] = {"container_name": f"{project}_db"}
                if port is not None:
                    reserved_ports[project] = port
                    db_service["ports"] = [
                        {
                            "mode": "ingress",
                            "host_ip": "127.0.0.1",
                            "target": 5432,
                            "published": port,
                            "protocol": "tcp",
                        }
                    ]
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {
                            "name": project,
                            "services": {"db": db_service},
                            "volumes": {},
                        }
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(
            command, 0, stdout=f"stdout:{' '.join(command)}", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def _write_previous_recipient(recipient: Path) -> None:
    """Write a replaceable directory that marks the previous recipient."""
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    (recipient / "prior.txt").write_text("prior\n")


def _interrupt_project_rename(
    monkeypatch: pytest.MonkeyPatch, project_dir: Path
) -> object:
    """Fail the staged-project rename while allowing every other rename."""
    original_rename = recipient_promotion._rename_path

    def fail_project_rename(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", fail_project_rename)
    return original_rename


def _interrupt_project_rename_hard(
    monkeypatch: pytest.MonkeyPatch, project_dir: Path
) -> object:
    """Terminate at the commit rename, leaving the between-moves state."""
    original_rename = recipient_promotion._rename_path

    def terminate_before_commit(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise SystemExit("simulated process termination")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", terminate_before_commit)
    return original_rename


def _install_repeated_donor_link_chain(
    donor: Path, recipient: Path, external: Path
) -> None:
    """Route the donor config through a reused directory link into the recipient."""
    config_path = donor / "quickscale.yml"
    external.write_text(config_path.read_text())
    sub = donor / "sub"
    sub.mkdir()
    (sub / "first.yml").symlink_to(Path("..") / "alias" / "via" / "external-config.yml")
    (sub / "via").symlink_to(recipient / "..")
    (donor / "alias").symlink_to(Path("sub"))
    config_path.unlink()
    config_path.symlink_to(Path("alias") / "first.yml")
