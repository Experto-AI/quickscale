"""Focused contracts for the generated-project deploy-posture gate (SA485)."""

from __future__ import annotations

import pytest

import scripts.check_generated_deploy_posture as posture


def _observation(
    *,
    marker: str = "1",
    database: str = "absent",
    public_database: str = "absent",
    backup_database: str = "absent",
    source_database: str = "absent",
    runtime: str = "present",
) -> str:
    return "\n".join(
        (
            f"marker={marker}",
            f"database={database}",
            f"public_database={public_database}",
            f"backup_database={backup_database}",
            f"source_database={source_database}",
            f"runtime={runtime}",
        )
    )


def test_serving_environment_accepts_only_the_runtime_url() -> None:
    posture._require_serving_environment(_observation())


def test_serving_environment_rejects_a_surviving_database_url() -> None:
    """A surviving DATABASE_URL must fail even when the public URL is absent."""
    with pytest.raises(posture.DeployPostureError, match="left DATABASE_URL"):
        posture._require_serving_environment(_observation(database="present"))


def test_serving_environment_rejects_a_surviving_public_database_url() -> None:
    with pytest.raises(posture.DeployPostureError, match="left DATABASE_PUBLIC_URL"):
        posture._require_serving_environment(_observation(public_database="present"))


def test_serving_environment_rejects_a_surviving_backup_database_url() -> None:
    with pytest.raises(posture.DeployPostureError, match="left QS_BACKUPS_DB_URL"):
        posture._require_serving_environment(_observation(backup_database="present"))


def test_serving_environment_rejects_a_surviving_source_database_url() -> None:
    with pytest.raises(posture.DeployPostureError, match="left QS_BACKUPS_SOURCE_DB_URL"):
        posture._require_serving_environment(_observation(source_database="present"))


def test_serving_environment_rejects_a_lost_runtime_url() -> None:
    with pytest.raises(posture.DeployPostureError, match="did not leave QS_RUNTIME_DB_URL"):
        posture._require_serving_environment(_observation(runtime="absent"))


@pytest.mark.parametrize("marker", ["absent", "", "0", "true"])
def test_serving_environment_rejects_an_unexpected_serving_marker(
    marker: str,
) -> None:
    with pytest.raises(posture.DeployPostureError, match="did not deliver QS_SERVING_PROCESS"):
        posture._require_serving_environment(_observation(marker=marker))


def test_serving_environment_rejects_an_unexpected_shape() -> None:
    with pytest.raises(posture.DeployPostureError, match="unexpected shape"):
        posture._require_serving_environment("marker=present\ndatabase=absent")


def test_serving_environment_rejects_an_extra_key() -> None:
    observation = _observation() + "\nextra=present"

    with pytest.raises(posture.DeployPostureError, match="unexpected shape"):
        posture._require_serving_environment(observation)
