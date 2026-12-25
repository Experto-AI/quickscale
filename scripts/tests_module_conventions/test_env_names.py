"""Control cases for the ENV-naming guard."""

from __future__ import annotations

from dataclasses import replace

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import _corpus, _golden_module

#: A shipped source that reads the accepted product, platform and third-party
#: names plus an internal private constant.
CORE_READS = """\
import os

BYPASS = os.environ.get("QS_ALLOW_BYPASSRLS")
LOCK = os.environ["QS_SKIP_POETRY_LOCK"]
PLATFORM = os.getenv("DATABASE_URL")
PORT = os.getenv("PORT")
_MARKER = "__QS_ENV__:"
"""

#: A shipped declaration that puts the two read names in the product namespace.
CORE_DECLARATIONS = """\
ALLOW_BYPASSRLS_ENV = "QS_ALLOW_BYPASSRLS"
SKIP_POETRY_LOCK_ENV = "QS_SKIP_POETRY_LOCK"
"""


def _env_corpus(**populations: object) -> checker.Corpus:
    corpus = _corpus(_golden_module(), _golden_module("billing"))
    return replace(corpus, **populations)


def _violations(**populations: object) -> list[str]:
    return checker.env_name_violations(_env_corpus(**populations))


def test_accepts_shipped_product_and_platform_reads() -> None:
    assert _violations(core_files={"runtime.py": CORE_READS}) == []


def test_accepts_tooling_internal_and_product_references() -> None:
    scripts = {
        "run.sh": (
            'if [ -n "${_QS_JOBS:-}" ]; then\n  QS_SKIP_POETRY_LOCK=1 poetry run pytest\nfi\n'
        ),
        "checks.py": "import os\n\nVALUE = os.environ.get('_QS_E2E_LANE')\n",
    }
    makefile = "QS_DEMO_DB_USER ?= postgres\n"
    violations = _violations(
        core_files={"runtime.py": CORE_DECLARATIONS},
        script_files=scripts,
        makefile_text=makefile,
    )
    assert violations == []


def test_rejects_internal_reads_in_shipped_source() -> None:
    violations = _violations(
        core_files={"runtime.py": "import os\n\nVALUE = os.environ.get('_QS_JOBS')\n"},
    )
    assert any("_QS_JOBS" in violation and "ENV rule 4" in violation for violation in violations)


def test_rejects_internal_references_in_shipped_templates() -> None:
    violations = _violations(
        core_files={
            "templates/start.sh.j2": "QS_RUNTIME_DB_URL=$_QS_RUNTIME_DB_URL ./start.sh\n",
        },
    )
    assert any(
        "_QS_RUNTIME_DB_URL" in violation and "ENV rule 4" in violation for violation in violations
    )


def test_rejects_product_reads_in_tooling() -> None:
    violations = _violations(
        script_files={"leaf.py": "import os\n\nJOBS = os.environ.get('QS_JOBS')\n"},
    )
    assert any("QS_JOBS" in violation and "ENV rule 4" in violation for violation in violations)


def test_rejects_retired_reads_in_shipped_templates() -> None:
    violations = _violations(
        core_files={
            "manage.py.j2": "import os\n\nDEBUG = os.environ.get('QUICKSCALE_DEBUG')\n",
            "start.sh.j2": 'command --url "$RUNTIME_DATABASE_URL"\n',
        },
    )
    assert any(
        "QUICKSCALE_DEBUG" in violation and "ENV rule 1" in violation for violation in violations
    )
    assert any(
        "RUNTIME_DATABASE_URL" in violation and "ENV rule 1" in violation
        for violation in violations
    )


def test_contract_steps_release_files_skip_the_retired_name_scan() -> None:
    violations = _violations(
        core_files={"data/contract_steps/0.87.0.yml": 'legacy: "QUICKSCALE_DEBUG"\n'},
    )
    assert violations == []


def test_rejects_non_environment_placeholders_as_product_names() -> None:
    violations = _violations(
        script_files={"probe.py": "import os\n\nVALUE = os.getenv('QS_REDIRECT')\n"},
    )
    assert any("QS_REDIRECT" in violation and "ENV rule 4" in violation for violation in violations)


def test_rejects_product_reads_in_tests() -> None:
    violations = _violations(
        test_files={
            "quickscale_core/tests/test_leaf.py": (
                "import os\n\nJOBS = os.environ.get('QS_JOBS')\n"
            ),
        },
    )
    assert any("QS_JOBS" in violation and "ENV rule 4" in violation for violation in violations)


def test_rejects_product_references_in_the_makefile() -> None:
    violations = _violations(makefile_text="QS_JOBS ?= 4\n")
    assert any("QS_JOBS" in violation and "_QS_*" in violation for violation in violations)


def test_rejects_retired_quickscale_names() -> None:
    violations = _violations(
        core_files={"runtime.py": "import os\n\nVALUE = os.getenv('QUICKSCALE_DEBUG')\n"},
        makefile_text="QUICKSCALE_JOBS ?= 4\n",
    )
    assert any(
        "QUICKSCALE_DEBUG" in violation and "ENV rule 1" in violation for violation in violations
    )
    assert any(
        "QUICKSCALE_JOBS" in violation and "ENV rule 1" in violation for violation in violations
    )


def test_rejects_retired_runtime_deploy_names() -> None:
    violations = _violations(
        core_files={
            "runtime.py": "import os\n\nVALUE = os.environ['RUNTIME_DATABASE_URL']\n",
        },
    )
    assert any(
        "RUNTIME_DATABASE_URL" in violation and "ENV rule 1" in violation
        for violation in violations
    )


def test_rejects_database_names_that_are_not_db_names() -> None:
    violations = _violations(
        core_files={
            "runtime.py": "import os\n\nVALUE = os.environ.get('QS_BACKUPS_DATABASE_URL')\n",
        },
    )
    assert any(
        "QS_BACKUPS_DATABASE_URL" in violation and "ENV rule 2" in violation
        for violation in violations
    )


def test_rejects_another_modules_variable_in_a_module() -> None:
    demo = _golden_module()
    read = "import os\n\nVALUE = os.environ.get('QS_BILLING_SECRET_KEY')\n"
    module = replace(demo, files={**demo.files, "services.py": read})
    corpus = replace(_env_corpus(), modules=(module, _golden_module("billing")))
    violations = checker.env_name_violations(corpus)
    assert any(
        "QS_BILLING_SECRET_KEY" in violation and "ENV rule 3" in violation
        for violation in violations
    )


def test_accepts_a_modules_own_variable() -> None:
    demo = _golden_module()
    read = "import os\n\nVALUE = os.environ.get('QS_DEMO_RUNTIME_TOKEN')\n"
    module = replace(demo, files={**demo.files, "services.py": read})
    corpus = replace(_env_corpus(), modules=(module, _golden_module("billing")))
    assert checker.env_name_violations(corpus) == []


def test_rejects_environment_setdefault_reads() -> None:
    violations = _violations(
        core_files={
            "runtime.py": (
                "import os\n\nos.environ.setdefault('QUICKSCALE_DEBUG', '0')\n"
                "os.environ.setdefault('_QS_LANE', 'local')\n"
            ),
        },
    )
    assert any("QUICKSCALE_DEBUG" in violation for violation in violations)
    assert any("_QS_LANE" in violation for violation in violations)
