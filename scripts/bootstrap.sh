#!/usr/bin/env bash
# Bootstrap development environment with Poetry

set -e

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=./_python_requirement.sh
source "$ROOT/scripts/_python_requirement.sh"

REQUIRED_PYTHON_SPEC="$(quickscale_requires_python_spec "$ROOT")"
REQUIRED_PYTHON_VERSION="$(quickscale_min_python_version "$ROOT")"

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    echo "❌ Do not run bootstrap with sudo/root."
    echo "Running as root creates root-owned cache/.venv files that break local Poetry workflows."
    exit 1
fi

echo "🚀 Bootstrapping QuickScale development environment..."
echo ""

# Check Python version
echo "📋 Checking Python version..."

PYTHON_CMD="$(quickscale_find_compatible_python "$ROOT" || true)"

if [[ -z "$PYTHON_CMD" ]]; then
    detected_version="unknown"
    if command -v python3 &> /dev/null; then
        detected_version="$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1,2)"
    elif command -v python &> /dev/null; then
        detected_version="$(python --version 2>&1 | cut -d' ' -f2 | cut -d'.' -f1,2)"
    fi

    echo "❌ Python $REQUIRED_PYTHON_VERSION or higher is required (project constraint: $REQUIRED_PYTHON_SPEC; found $detected_version)"
    echo "Install python$REQUIRED_PYTHON_VERSION and retry (or ensure python3 points to $REQUIRED_PYTHON_VERSION+)"
    exit 1
fi

echo "✓ Python version: $($PYTHON_CMD --version)"
echo ""

if [[ -d ".venv" ]]; then
    venv_uid="$(stat -c '%u' .venv 2>/dev/null || echo '')"
    current_uid="$(id -u)"

    if [[ -n "$venv_uid" && "$venv_uid" != "$current_uid" ]]; then
        backup_path=".venv.root-owned.backup.$(date +%Y%m%d-%H%M%S)"
        echo "⚠️  Found .venv not owned by current user (uid=$venv_uid, current=$current_uid)."
        echo "   This usually happens after running Poetry with sudo."
        echo "   Moving broken .venv to $backup_path so Poetry can recreate it..."

        if mv .venv "$backup_path"; then
            echo "✓ Moved old .venv to $backup_path"
        else
            echo "❌ Could not move .venv automatically."
            echo "Run one of:"
            echo "  sudo chown -R \"$USER:$USER\" .venv"
            echo "  sudo rm -rf .venv"
            exit 1
        fi
        echo ""
    fi

    if [[ ! -x ".venv/bin/python" ]]; then
        backup_path=".venv.incomplete.backup.$(date +%Y%m%d-%H%M%S)"
        echo "⚠️  Found .venv without a working .venv/bin/python launcher."
        echo "   This usually means the project was moved or copied without the virtualenv interpreter files."
        echo "   Moving broken .venv to $backup_path so Poetry can recreate it..."

        if mv .venv "$backup_path"; then
            echo "✓ Moved incomplete .venv to $backup_path"
        else
            echo "❌ Could not move incomplete .venv automatically."
            echo "Move or remove .venv, then re-run bootstrap."
            exit 1
        fi
        echo ""
    fi
fi

# Check if Poetry is installed
echo "📋 Checking Poetry installation..."
if ! command -v poetry &> /dev/null; then
    echo "❌ Poetry is not installed"
    echo "📦 Installing Poetry..."
    curl -sSL https://install.python-poetry.org | "$PYTHON_CMD" -
    echo ""
    echo "✓ Poetry installed"
    echo "⚠️  Please restart your shell or run: source $HOME/.local/bin/env"
    echo "⚠️  Then run this script again"
    exit 0
else
    echo "✓ Poetry version: $(poetry --version)"
    # Update Poetry if requested
    if [[ "${UPDATE_POETRY:-0}" == "1" ]]; then
        echo "🆙 Updating Poetry..."
        poetry self update
        echo "✓ Poetry updated"
        echo ""
    fi
fi
echo ""

# Check for Docker (required for E2E tests)
echo "📋 Checking Docker installation (optional, required for E2E)..."
_DOCKER_AVAILABLE=false
if ! command -v docker &> /dev/null; then
    echo "⚠️  Docker is not installed."
    echo "   Docker is required for running E2E tests (\`make test-e2e\`)."
    echo "   Please install Docker from https://docs.docker.com/get-docker/"
else
    echo "✓ Docker version: $(docker --version)"
    if ! docker info &> /dev/null; then
        echo "⚠️  Docker is installed but not running."
        echo "   Please start the Docker daemon to run E2E tests."
    else
        echo "✓ Docker is running"
        _DOCKER_AVAILABLE=true
    fi
fi

# Provision PostgreSQL test roles if Docker is available and a PG container
# is running (SA59.3).  Handles both CI-local parity and local dev setup.
if [ "$_DOCKER_AVAILABLE" = true ]; then
    # Find a running PostgreSQL container
    PG_CONTAINER=""
    for candidate in pg18-af10 quickscale-postgres-1 postgres; do
        if docker ps --format '{{.Names}}' 2>/dev/null | grep -q "$candidate"; then
            PG_CONTAINER="$candidate"
            break
        fi
    done
    if [ -n "$PG_CONTAINER" ]; then
        echo "📋 Provisioning PostgreSQL test roles (SA59.3)..."
        _QS_PG_CONTAINER="$PG_CONTAINER" ./scripts/provision_test_roles.sh --docker && \
            echo "✓ PostgreSQL test roles provisioned" || \
            echo "⚠️  Could not provision test roles (may need manual setup)"
    else
        echo "ℹ️  No PostgreSQL container found — skipping test role provisioning."
        echo "   Run 'make test-integration' after starting PostgreSQL via Docker Compose."
    fi
fi
echo ""

# Configure Poetry to create virtual environments in project directory
echo "🔧 Configuring Poetry..."
poetry config virtualenvs.in-project true
echo "✓ Poetry configured to use .venv in project"
echo ""

echo "🔧 Ensuring root Poetry environment uses $PYTHON_CMD..."
poetry env use "$PYTHON_CMD" >/dev/null
ROOT_VENV_PATH="$(poetry env info -p 2>/dev/null || true)"

if [[ -z "$ROOT_VENV_PATH" ]]; then
    echo "❌ Could not resolve Poetry virtual environment path"
    exit 1
fi

export VIRTUAL_ENV="$ROOT_VENV_PATH"
export PATH="$ROOT_VENV_PATH/bin:$PATH"
export POETRY_ACTIVE=1

echo "✓ Using root virtual environment: $ROOT_VENV_PATH"
echo ""

# Install quickscale_core with dev dependencies
echo "📦 Installing quickscale_core..."
cd quickscale_core
poetry install
cd ..
echo ""

# Install quickscale_cli with dev dependencies
echo "📦 Installing quickscale_cli..."
cd quickscale_cli
poetry install
cd ..
echo ""

# Make scripts executable
echo "🔧 Making scripts executable..."
chmod +x scripts/*.sh
echo ""

echo "✅ Bootstrap complete!"
echo ""
echo "📋 Next steps:"
echo "  1. Activate Poetry shell:"
echo "     cd quickscale_core && poetry shell"
echo "     OR"
echo "     cd quickscale_cli && poetry shell"
echo ""
echo "  2. Run unit tests: ./scripts/test_unit.sh"
echo "  3. Run linters: ./scripts/lint.sh"
echo "  4. Try the CLI:"
echo "     cd quickscale_cli && poetry run quickscale --help"
echo ""
echo "💡 Tip: Use 'poetry run <command>' to run commands in the Poetry environment"
echo "💡 Or use 'poetry shell' to activate the environment"
echo ""
echo "Happy coding! 🎉"
