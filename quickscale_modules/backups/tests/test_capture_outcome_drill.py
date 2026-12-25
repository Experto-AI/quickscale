"""Scheduled capture outcome drill on the PostgreSQL restore fixture."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tests.test_restore_drill import _run_django, drill_environment  # noqa: F401


def test_scheduled_media_failure_preserves_readable_postgresql_dump(
    drill_environment: dict[str, object],  # noqa: F811
) -> None:
    media_root = Path(str(drill_environment["media_root"]))
    media_root.rmdir()
    media_root.write_text("not a directory", encoding="utf-8")
    environment = drill_environment["environment"]
    assert isinstance(environment, dict)

    created = _run_django(
        ["quickscale_backups_create", "--trigger", "scheduled", "--json"],
        environment=environment,
    )

    assert created.returncode != 0, created.stdout + created.stderr
    report = json.loads(created.stdout)
    assert report["capture_outcome"] == "dump-only"
    assert report["status"] == "failed"
    artifact = report["authoritative_dump"]
    assert artifact["backup_format"] == "pg_dump_custom"
    dump_path = Path(artifact["local_path"])
    assert dump_path.is_file()
    listing = subprocess.run(  # noqa: S603 - fixed argv list in a test
        ["pg_restore", "--list", str(dump_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert listing.returncode == 0, listing.stderr
    assert listing.stdout.strip()
    assert report["snapshot_id"] in created.stderr
    assert artifact["filename"] in created.stderr
    assert "raw diagnostics are withheld" in created.stdout
