"""Keep hosted coverage on the same required pipeline as local CI."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.check_coverage_policy import check_policy
from scripts.test_provision_ci_postgres import fake_local_lifecycle_tools, invoke

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("workflow", ["verify.yml"])
def test_hosted_coverage_uses_required_combined_pipeline(workflow: str) -> None:
    """The required hosted job runs the combined policy with the restricted role."""
    data = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())
    steps = data["jobs"]["test"]["steps"]
    assert not data["jobs"]["test"].get("continue-on-error", False)
    coverage = next(
        step for step in steps if step.get("name") == "Enforce combined coverage policy"
    )
    assert coverage["run"] == "make test-cov REQUIRE_BACKUPS_COVERAGE=1"
    assert not coverage.get("continue-on-error", False)
    assert "if" not in coverage
    assert data["jobs"]["build"]["needs"] == "test"
    unit_steps = [s for s in steps if "test-unit" in (s.get("run") or "")]
    assert unit_steps
    assert all(s.get("env", {}).get("UNIT_COVERAGE_REPORT_ONLY") == "1" for s in unit_steps)
    upload = next(s for s in steps if s.get("name") == "Upload coverage reports")
    assert (
        upload["if"] == "always() && (github.ref == 'refs/heads/main' || github.ref_type == 'tag')"
    )
    assert upload["env"]["CODECOV_TOKEN"] == "${{ secrets.CODECOV_TOKEN }}"
    for caller_path, job_id in (("ci.yml", "verify"), ("publish.yml", "verify-workflow")):
        caller = yaml.safe_load((ROOT / ".github/workflows" / caller_path).read_text())
        assert caller["jobs"][job_id]["secrets"] == {
            "CODECOV_TOKEN": "${{ secrets.CODECOV_TOKEN }}"
        }, caller_path
    verify = yaml.safe_load((ROOT / ".github/workflows/verify.yml").read_text())
    call = verify.get("on") or verify.get(True)
    assert call["workflow_call"]["secrets"] == {"CODECOV_TOKEN": {"required": False}}
    for field in ("NAME", "USER", "HOST", "PORT", "PASSWORD"):
        assert coverage["env"][f"_QS_BACKUPS_DB_{field}"] == (
            "${{ env.QS_BACKUPS_DB_" + field + " }}"
        )


def test_passing_package_mean_does_not_hide_low_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A low-coverage file fails even when the equal-weight package mean passes."""
    files = {}
    for path, covered, total in (
        ("quickscale_core/src/high.py", 100, 100),
        ("quickscale_cli/src/high.py", 100, 100),
        ("quickscale_ui/src/high.py", 100, 100),
        ("quickscale_ui/src/low.py", 7, 10),
    ):
        files[path] = {
            "summary": {
                "covered_lines": covered,
                "num_statements": total,
                "percent_covered": covered / total * 100,
            }
        }
    report = tmp_path / "coverage.json"
    report.write_text(
        json.dumps({"files": files, "totals": {"covered_lines": 307, "num_statements": 310}})
    )
    assert check_policy(str(report)) == 1
    output = capsys.readouterr().out
    assert "low.py" in output
    assert "equal-weight mean" not in output.lower() or "below 90" not in output.lower()


@pytest.mark.parametrize("context", ["local-serial", "local-parallel", "verify.yml"])
@pytest.mark.parametrize("low", [False, True], ids=["passing", "low-file"])
def test_coverage_recipe_rejects_low_file(context: str, low: bool, tmp_path: Path) -> None:
    """Run the real coverage recipe against controlled producer outputs."""
    files = {}
    for path, covered, total in (
        ("quickscale_core/src/high.py", 100, 100),
        ("quickscale_cli/src/high.py", 100, 100),
        ("quickscale_ui/src/high.py", 100, 100),
        ("quickscale_ui/src/low.py", 7 if low else 10, 10),
    ):
        files[path] = {
            "summary": {
                "covered_lines": covered,
                "num_statements": total,
                "percent_covered": covered * 100 / total,
            }
        }
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps({"files": files, "totals": {}}))
    (tmp_path / "Makefile").symlink_to(ROOT / "Makefile")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for name in (
        "gates.mk",
        "workspace_packages.mk",
        "_qs_jobs.sh",
        "gate_registry.json",
        "run_coverage_phases.sh",
    ):
        (scripts / name).symlink_to(ROOT / "scripts" / name)
    runner = scripts / "check_ci_locally.sh"
    runner.write_bytes((ROOT / "scripts/check_ci_locally.sh").read_bytes())
    runner.chmod(0o755)
    shim = tmp_path / "poetry"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, shutil, subprocess, sys\n"
        "args = sys.argv[3:]\n"
        "if '--print-check-targets' in args: print('check-fake')\n"
        "elif args[:1] == ['-c']: pass\n"
        "elif args[:2] == ['-m', 'pytest']:\n"
        "    if 'phase2' in os.environ['COVERAGE_FILE']:\n"
        "        for field in ('NAME', 'USER', 'HOST', 'PORT', 'PASSWORD'):\n"
        "            actual = os.environ['QS_BACKUPS_DB_' + field]\n"
        "            assert actual == os.environ['EXPECTED_' + field]\n"
        "    pathlib.Path(os.environ['COVERAGE_FILE']).touch()\n"
        "elif args[:3] == ['-m', 'coverage', 'combine']:\n"
        "    output = next(a.split('=', 1)[1] for a in args if a.startswith('--data-file='))\n"
        "    pathlib.Path(output).touch()\n"
        "elif args[:3] == ['-m', 'coverage', 'json']:\n"
        "    shutil.copyfile(os.environ['FIXTURE'], 'coverage.json')\n"
        "elif args[:2] == ['-m', 'coverage']: pass\n"
        "elif args[:1] == ['scripts/check_coverage_policy.py']:\n"
        f"    checker = {str(ROOT / 'scripts/check_coverage_policy.py')!r}\n"
        "    sys.exit(subprocess.call([sys.executable, checker, args[1]]))\n"
        "else: sys.exit(3)\n"
    )
    shim.chmod(0o755)
    for tool in ("pg_dump", "pg_restore"):
        path = tmp_path / tool
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o755)
    env = os.environ.copy()
    for key in (
        "QUIET",
        "MAKELEVEL",
        "MAKEOVERRIDES",
        "MFLAGS",
        "PYTHON",
        "PYTHON3",
        "PGHOST",
        "PGPORT",
        # A caller's coverage-gate report file and `make ci-github` stage
        # trace (check_ci_locally.sh) must not receive the fixture's result.
        "_QS_COVERAGE_GATE_STATUS",
        "_QS_CI_STAGE_TRACE",
    ):
        env.pop(key, None)
    env.update(
        {
            "PATH": f"{tmp_path}{os.pathsep}{env['PATH']}",
            "FIXTURE": str(fixture),
            "MAKEFLAGS": "",
            "PYTEST_XDIST_WORKERS": "0",
        }
    )
    profile = subprocess.run(
        [
            str(ROOT / "scripts/provision_ci_postgres.sh"),
            "describe",
            "--profile",
            "restricted",
            "--format",
            "json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        env={
            key: value
            for key, value in os.environ.items()
            if key not in {"PYTHON", "PYTHON3", "PGHOST", "PGPORT"}
        },
    )
    profile_env = json.loads(profile.stdout)["environment"]
    for field in ("NAME", "USER", "HOST", "PORT", "PASSWORD"):
        value = profile_env.get("QS_BACKUPS_DB_" + field, "")
        env["EXPECTED_" + field] = value
        env["_QS_BACKUPS_DB_" + field] = value
    if context == "verify.yml":
        workflow = yaml.safe_load((ROOT / ".github/workflows" / context).read_text())
        step = next(
            s
            for s in workflow["jobs"]["test"]["steps"]
            if s.get("name") == "Enforce combined coverage policy"
        )
        assert step["run"] == "make test-cov REQUIRE_BACKUPS_COVERAGE=1"
        steps = workflow["jobs"]["test"]["steps"]
        provision = next(
            s for s in steps if s.get("name") == "Provision hosted PostgreSQL restricted profile"
        )
        assert steps.index(provision) < steps.index(step)
        assert "if" not in provision and not provision.get("continue-on-error", False)
        setup_command = shlex.split(provision["run"])
        assert setup_command == [
            "scripts/provision_ci_postgres.sh",
            "hosted-setup",
            "--profile",
            "restricted",
        ]
        hosted = tmp_path / "hosted"
        hosted.mkdir()
        tools, _ = fake_local_lifecycle_tools(hosted)
        github_env = hosted / "github-env"
        setup = invoke(
            *setup_command[1:],
            env={
                "GITHUB_ACTIONS": "true",
                "RUNNER_TEMP": str(hosted),
                "GITHUB_ENV": str(github_env),
                "PATH": f"{tools}:/usr/bin",
            },
        )
        assert setup.returncode == 0, setup.stderr
        exports = dict(line.split("=", 1) for line in github_env.read_text().splitlines())
        for key, reference in step["env"].items():
            assert reference == "${{ env." + key.removeprefix("_") + " }}"
            source = key.removeprefix("_")
            if not source.endswith("_PASSWORD"):
                assert source in exports
            value = exports.get(source, "")
            env[key] = value
            env["EXPECTED_" + key.rsplit("_", 1)[-1]] = value
        command = step["run"]
    else:
        real_make = shutil.which("make")
        assert real_make
        fake_make = tmp_path / "make"
        fake_make.write_text(
            f'#!/bin/sh\nif [ "$1" = test-cov ]; then exec "{real_make}" "$@"; fi\nexit 0\n'
        )
        fake_make.chmod(0o755)
        env["_QS_CI_PARALLEL"] = "0" if context == "local-serial" else "1"
        env["FAKE_CI_DELAY"] = "0"
        command = f"{runner} --only static,coverage"
    result = subprocess.run(
        command,
        shell=True,
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode != 0) == low, result.stdout + result.stderr
    assert "meets 90.0% threshold" in result.stdout
    assert ("low.py" in result.stdout) == low
