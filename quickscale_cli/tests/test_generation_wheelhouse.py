"""Apply generation defers its lock only when candidate wheels are staged."""

import os
import sys
from pathlib import Path
from unittest.mock import Mock, patch

from quickscale_cli.commands._generation import _generate_project
from quickscale_core import __version__ as CORE_VERSION


def _config() -> Mock:
    config = Mock()
    config.project.slug = "myapp"
    config.project.package = "myapp"
    config.project.theme = "showcase_react"
    config.modules = {}
    return config


def _write_lockstep_wheels(wheelhouse: Path) -> Path:
    wheelhouse.mkdir()
    for name in ("quickscale_core", "quickscale_ui"):
        (wheelhouse / f"{name}-{CORE_VERSION}-py3-none-any.whl").write_bytes(b"")
    return wheelhouse


def _write_ambiguous_wheelhouse(wheelhouse: Path) -> Path:
    _write_lockstep_wheels(wheelhouse)
    (wheelhouse / "quickscale_core-0.89.0-py3-none-any.whl").write_bytes(b"")
    return wheelhouse


def _write_incompatible_wheelhouse(wheelhouse: Path) -> Path:
    wheelhouse.mkdir()
    for name in ("quickscale_core", "quickscale_ui"):
        (wheelhouse / f"{name}-0.89.0-py3-none-any.whl").write_bytes(b"")
    return wheelhouse


def _capture_skip(seen: dict[str, str | None]) -> None:
    seen["skip"] = os.environ.get("QS_SKIP_POETRY_LOCK")


def test_explicit_wheelhouse_defers_generation_lock(tmp_path, monkeypatch) -> None:
    """An explicit wheelhouse lets apply pin candidate wheels before locking."""
    wheelhouse = _write_lockstep_wheels(tmp_path / "wheelhouse")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] == "1"
    assert "QS_SKIP_POETRY_LOCK" not in os.environ


def test_staged_wheelhouse_defers_generation_lock(tmp_path, monkeypatch) -> None:
    """A locally installed CLI's staged wheelhouse is also an acceptance input."""
    _write_lockstep_wheels(tmp_path / "quickscale_wheels")
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] == "1"
    assert "QS_SKIP_POETRY_LOCK" not in os.environ


def test_empty_staged_wheelhouse_keeps_the_lock(tmp_path, monkeypatch) -> None:
    """A staged directory with no candidate wheels is not an acceptance input."""
    (tmp_path / "quickscale_wheels").mkdir()
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] is None


def test_explicit_wheelhouse_without_both_wheels_is_refused(
    tmp_path, monkeypatch
) -> None:
    """An unusable explicit wheelhouse is rejected before the scaffold exists."""
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / f"quickscale_core-{CORE_VERSION}-py3-none-any.whl").write_bytes(b"")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        assert _generate_project(_config(), tmp_path / "myapp") is False

    generator_cls.return_value.generate.assert_not_called()
    assert not (tmp_path / "myapp").exists()


def test_explicit_ambiguous_wheelhouse_is_refused(tmp_path, monkeypatch) -> None:
    """Two matches for one lockstep distribution are refused before generation."""
    wheelhouse = _write_ambiguous_wheelhouse(tmp_path / "wheelhouse")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        assert _generate_project(_config(), tmp_path / "myapp") is False

    generator_cls.return_value.generate.assert_not_called()
    assert not (tmp_path / "myapp").exists()


def test_ambiguous_staged_wheelhouse_keeps_the_lock(tmp_path, monkeypatch) -> None:
    """An ambiguous implicit wheelhouse keeps the ordinary initial lock."""
    _write_ambiguous_wheelhouse(tmp_path / "quickscale_wheels")
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] is None


def test_explicit_incompatible_wheelhouse_is_refused(tmp_path, monkeypatch) -> None:
    """Wheels outside the generated lockstep pin are refused before generation."""
    wheelhouse = _write_incompatible_wheelhouse(tmp_path / "wheelhouse")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        assert _generate_project(_config(), tmp_path / "myapp") is False

    generator_cls.return_value.generate.assert_not_called()
    assert not (tmp_path / "myapp").exists()


def test_incompatible_staged_wheelhouse_keeps_the_lock(tmp_path, monkeypatch) -> None:
    """An incompatible implicit wheelhouse keeps the ordinary initial lock."""
    _write_incompatible_wheelhouse(tmp_path / "quickscale_wheels")
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] is None


def test_without_a_wheelhouse_generation_keeps_its_lock(tmp_path, monkeypatch) -> None:
    """Ordinary generation keeps the fail-closed lock path."""
    monkeypatch.delenv("QS_LOCAL_WHEELHOUSE", raising=False)
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    seen: dict[str, str | None] = {}

    with patch("quickscale_core.generator.ProjectGenerator") as generator_cls:
        generator_cls.return_value.generate.side_effect = lambda *args, **kwargs: (
            _capture_skip(seen)
        )
        assert _generate_project(_config(), tmp_path / "myapp") is True

    assert seen["skip"] is None
