"""Generated-project-owned runtime pin definitions.

These pins are emitted into user-owned projects at generation time and are
independently maintained from the generator's own runtime constraints
(which live in the repo-level ``pyproject.toml`` files — see
:doc:`/technical/implementation_contract` for the full inventory).

Change these values when bumping a generated project's runtime version.
All templates that reference a pin use the same value from this module,
so a single change here propagates to every emitted file.
"""

from quickscale_core.version import __version__ as CORE_VERSION

# ── Python ──────────────────────────────────────────────────────────
# The Python major.minor line used by the Poetry constraint, MyPy
# configuration, Ruff target, and the interpreter path inside the image.
PYTHON_VERSION: str = "3.14"
# The exact Python patch release the CI matrix and Docker images pin.
PYTHON_PATCH_VERSION: str = "3.14.9"
# Full Poetry-compatible constraint string for ``[tool.poetry.dependencies] python``.
PYTHON_CONSTRAINT: str = f">={PYTHON_VERSION},<3.15"
# Docker image tag for the Python slim-bookworm base image.
PYTHON_DOCKER_TAG: str = f"{PYTHON_PATCH_VERSION}-slim-bookworm"

# ── Django ──────────────────────────────────────────────────────────
# Full Poetry-compatible constraint string for ``[tool.poetry.dependencies] Django``.
DJANGO_CONSTRAINT: str = ">=6.0.8,<6.1.0"
# The Django major.minor version used in the CI matrix.
DJANGO_CI_MATRIX_VERSION: str = "6.0"

# ── PostgreSQL ──────────────────────────────────────────────────────
# PostgreSQL major version used for the client package and version checks.
POSTGRES_VERSION: str = "18"
# The exact PostgreSQL patch release the container images pin.
POSTGRES_PATCH_VERSION: str = "18.6"
# Docker image tag for the PostgreSQL Alpine base image.
POSTGRES_DOCKER_TAG: str = f"{POSTGRES_PATCH_VERSION}-alpine"


# ── QuickScale lockstep pins ────────────────────────────────────────
# Every generated project depends on quickscale-core and quickscale-ui at
# the generator's full release version or a later patch in the same line, so the
# runtime settings facade and the UI kit ship with the project that imports
# them. Both distributions are released from this repository at one version.
#: The lockstep distributions shipped from this repository.  Dependency
#: writers repin these entries in embedded module declarations and the
#: sealed-delivery reader excuses exactly these entries, so the writer
#: and reader policies share this one list.
LOCKSTEP_DISTRIBUTIONS: tuple[str, ...] = ("quickscale-core", "quickscale-ui")


def _lockstep_pin(version: str) -> str:
    """Return the bounded lockstep pin for a QuickScale distribution version."""
    major, minor, *_ = version.split(".")
    return f">={version},<{major}.{int(minor) + 1}.0"


QS_CORE_PIN: str = _lockstep_pin(CORE_VERSION)
QS_UI_PIN: str = _lockstep_pin(CORE_VERSION)
