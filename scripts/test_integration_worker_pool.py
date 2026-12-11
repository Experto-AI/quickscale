"""
Focused tests for the SA91 parallel-worker-pool.

Tests ``qs_validate_jobs()``, ``_kill_descendants()``, and the worker-pool
helpers (``_qs_build_worker_order``, ``_qs_enforce_worker_bound``,
``_qs_merge_worker_results``, ``_qs_replay_worker_logs``) from the shared
helper script ``_qs_jobs.sh``.  All tests exercise production code — no
copied snippets.

Test matrix
-----------
*qs_validate_jobs()* — unset -> 0, "0" -> 0, "1" -> 1, "5" -> 5, malformed
  (non-numeric) -> error, leading zeros -> error, overflow -> error, capping
  at eligible worker count.

*Lexical overflow rejection* — max-safe value accepted; max+1, 2^64, and
  much longer digit strings rejected by string-length check before any
  arithmetic context.

*Worker-pool helpers* — order building, bound enforcement, result merge,
  output replay all exercise the production functions in ``_qs_jobs.sh``.
  Max-active-workers respects the concurrency limit; failure propagation
  and deterministic replay/merge order are verified.

*Process-tree management* — ``_kill_descendants`` terminates single-child,
  multi-child, and multi-level branched trees; handles nonexistent PIDs;
  exact exit codes for TERM/INT/HUP signal handlers.

These tests are fast, self-contained, and do not require PostgreSQL.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_QS_JOBS_HELPER = os.path.join(os.path.dirname(__file__), "_qs_jobs.sh")
_INTEGRATION_WORKER_COUNTS_HELPER = os.path.join(
    os.path.dirname(__file__), "_integration_worker_counts.py"
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bash(script: str, **kwargs) -> subprocess.CompletedProcess:
    """Run *script* under ``bash`` and return the completed process."""
    return subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        **kwargs,
    )


def _source_and_call(func_call: str, env: dict | None = None) -> subprocess.CompletedProcess:
    """
    Source ``_qs_jobs.sh`` and call *func_call*.

    The function call's stdout is the result; any error message goes to stderr
    and the exit code signals success/failure.
    """
    cmd = f"""
set -e
source "{_QS_JOBS_HELPER}"
{func_call}
"""
    return _bash(cmd, env=env)


# ---------------------------------------------------------------------------
# qs_validate_jobs — parsing & validation
# ---------------------------------------------------------------------------


class TestQsValidateJobsParsing:
    """_QS_INTEGRATION_JOBS decimal validation rules."""

    # -- Default / zero behaviour -------------------------------------------

    def test_unset_yields_zero(self) -> None:
        """Unset value (no env var) -> prints 0, exits 0."""
        result = _source_and_call('qs_validate_jobs ""')
        assert result.returncode == 0
        assert result.stdout.strip() == "0"

    def test_explicit_zero_yields_zero(self) -> None:
        """``0`` -> prints 0."""
        result = _source_and_call('qs_validate_jobs "0"')
        assert result.returncode == 0
        assert result.stdout.strip() == "0"

    # -- Positive integer behaviour -----------------------------------------

    def test_one_yields_one(self) -> None:
        """``1`` -> prints 1."""
        result = _source_and_call('qs_validate_jobs "1"')
        assert result.returncode == 0
        assert result.stdout.strip() == "1"

    def test_five_yields_five(self) -> None:
        """``5`` -> prints 5."""
        result = _source_and_call('qs_validate_jobs "5"')
        assert result.returncode == 0
        assert result.stdout.strip() == "5"

    def test_large_but_safe_value(self) -> None:
        """A large but non-overflowing value -> accepted."""
        result = _source_and_call('qs_validate_jobs "2147483647"')
        assert result.returncode == 0
        assert result.stdout.strip() == "2147483647"

    # -- Malformed / non-numeric ------------------------------------------

    def test_non_numeric_rejected(self) -> None:
        """A non-numeric string -> exits 1 with error message."""
        result = _source_and_call('qs_validate_jobs "abc"')
        assert result.returncode != 0
        assert "must be a non-negative integer" in result.stderr

    def test_negative_sign_rejected(self) -> None:
        """A negative signed value -> exits 1 (minus sign is not a digit)."""
        result = _source_and_call('qs_validate_jobs "-1"')
        assert result.returncode != 0
        assert "must be a non-negative integer" in result.stderr

    def test_decimal_fraction_rejected(self) -> None:
        """A decimal fraction ``3.5`` -> exits 1 (non-digit char '.')."""
        result = _source_and_call('qs_validate_jobs "3.5"')
        assert result.returncode != 0
        assert "must be a non-negative integer" in result.stderr

    def test_blank_not_zero_rejected(self) -> None:
        r"""Non-digit whitespace ``" "`` -> exits 1."""
        result = _source_and_call('qs_validate_jobs " "')
        assert result.returncode != 0
        assert "must be a non-negative integer" in result.stderr

    # -- Leading zeros ------------------------------------------------------

    def test_leading_zero_rejected(self) -> None:
        """``01`` -> exits 1 (leading zeros not allowed)."""
        result = _source_and_call('qs_validate_jobs "01"')
        assert result.returncode != 0
        assert "leading zeros" in result.stderr

    def test_multi_leading_zeros_rejected(self) -> None:
        """``007`` -> exits 1 (multiple leading zeros)."""
        result = _source_and_call('qs_validate_jobs "007"')
        assert result.returncode != 0
        assert "leading zeros" in result.stderr

    # -- Overflow (lexical rejection before arithmetic) ----------------------

    def test_overflow_rejected(self) -> None:
        """A value >= 2^63 -> exits 1 (lexical overflow check)."""
        # 2^63 = 9223372036854775808, caught by lexical length check
        result = _source_and_call('qs_validate_jobs "9223372036854775808"')
        assert result.returncode != 0
        assert "overflow" in result.stderr.lower()

    def test_max_safe_value_accepted(self) -> None:
        """Max safe value 9223372036854775807 -> accepted."""
        result = _source_and_call('qs_validate_jobs "9223372036854775807"')
        assert result.returncode == 0
        assert result.stdout.strip() == "9223372036854775807"

    def test_two_to_64_rejected(self) -> None:
        """2^64 (18446744073709551616) -> rejected by lexical check."""
        # 2^64 has 20 digits, caught by string-length check before any
        # arithmetic context that would silently wrap to 0.
        result = _source_and_call('qs_validate_jobs "18446744073709551616"')
        assert result.returncode != 0
        assert "overflow" in result.stderr.lower()

    def test_huge_digit_string_rejected(self) -> None:
        """A 30-digit value -> rejected by string-length check."""
        result = _source_and_call('qs_validate_jobs "999999999999999999999999999999"')
        assert result.returncode != 0
        assert "overflow" in result.stderr.lower()

    # -- Capping at max_workers -------------------------------------------

    def test_capped_at_max_workers(self) -> None:
        """Value exceeding max_workers -> silently capped to max."""
        result = _source_and_call('qs_validate_jobs "100" "12"')
        assert result.returncode == 0
        assert result.stdout.strip() == "12"

    def test_below_max_not_capped(self) -> None:
        """Value below max_workers -> unchanged."""
        result = _source_and_call('qs_validate_jobs "8" "12"')
        assert result.returncode == 0
        assert result.stdout.strip() == "8"

    def test_zero_not_capped(self) -> None:
        """0 (unlimited) -> 0, unaffected by max_workers."""
        result = _source_and_call('qs_validate_jobs "0" "12"')
        assert result.returncode == 0
        assert result.stdout.strip() == "0"

    def test_cap_at_one(self) -> None:
        """Value=5 with max=1 -> prints 1 (serial)."""
        result = _source_and_call('qs_validate_jobs "5" "1"')
        assert result.returncode == 0
        assert result.stdout.strip() == "1"


# ---------------------------------------------------------------------------
# Worker-pool helpers — production seam tests
# ---------------------------------------------------------------------------


class TestWorkerOrderBuilding:
    """_qs_build_worker_order discovers modules in sorted order."""

    def test_discovery_order(self) -> None:
        """WORKER_ORDER preserves directory sorted order."""
        tmpdir = tempfile.mkdtemp()
        try:
            mods_dir = os.path.join(tmpdir, "quickscale_modules")
            os.makedirs(os.path.join(mods_dir, "z_last", "tests"))
            os.makedirs(os.path.join(mods_dir, "a_first", "tests"))
            os.makedirs(os.path.join(mods_dir, "m_mid", "tests"))

            result = _source_and_call(
                f'_qs_build_worker_order "{mods_dir}" && echo "${{WORKER_ORDER[@]}}"'
            )
            assert result.returncode == 0
            names = result.stdout.strip().split()
            assert names[0] == "a_first", f"Expected a_first first, got {names}"
            assert names[1] == "m_mid", f"Expected m_mid second, got {names}"
            assert names[2] == "z_last", f"Expected z_last last, got {names}"
        finally:
            _rmrf(tmpdir)

    def test_skips_modules_without_tests(self) -> None:
        """Directories without tests/ are excluded."""
        tmpdir = tempfile.mkdtemp()
        try:
            mods_dir = os.path.join(tmpdir, "quickscale_modules")
            os.makedirs(os.path.join(mods_dir, "has_tests", "tests"))
            os.makedirs(os.path.join(mods_dir, "no_tests"))

            result = _source_and_call(
                f'_qs_build_worker_order "{mods_dir}" && echo "${{WORKER_ORDER[@]}}"'
            )
            assert result.returncode == 0
            names = result.stdout.strip().split()
            assert names == ["has_tests"]
        finally:
            _rmrf(tmpdir)

    def test_module_filter_scopes_to_one_module(self) -> None:
        """An optional module_filter limits WORKER_ORDER to that one module."""
        tmpdir = tempfile.mkdtemp()
        try:
            mods_dir = os.path.join(tmpdir, "quickscale_modules")
            os.makedirs(os.path.join(mods_dir, "blog", "tests"))
            os.makedirs(os.path.join(mods_dir, "orgs", "tests"))

            result = _source_and_call(
                f'_qs_build_worker_order "{mods_dir}" "blog" && echo "${{WORKER_ORDER[@]}}"'
            )
            assert result.returncode == 0
            names = result.stdout.strip().split()
            assert names == ["blog"]
        finally:
            _rmrf(tmpdir)

    def test_module_filter_for_a_module_without_tests_yields_empty(self) -> None:
        """Filtering to a module with no tests/ dir must not fall back to all modules."""
        tmpdir = tempfile.mkdtemp()
        try:
            mods_dir = os.path.join(tmpdir, "quickscale_modules")
            os.makedirs(os.path.join(mods_dir, "no_tests"))
            os.makedirs(os.path.join(mods_dir, "has_tests", "tests"))

            result = _source_and_call(
                f'_qs_build_worker_order "{mods_dir}" "no_tests" && echo "${{WORKER_ORDER[@]}}"'
            )
            assert result.returncode == 0
            names = result.stdout.strip().split()
            assert names == []
        finally:
            _rmrf(tmpdir)


class TestEnforceWorkerBound:
    """_qs_enforce_worker_bound limits concurrent workers."""

    def test_max_active_workers_respects_bound(self) -> None:
        """At most _QS_JOBS workers are active simultaneously."""
        tmpdir = tempfile.mkdtemp()
        try:
            active_file = os.path.join(tmpdir, "active_counts")
            result = _source_and_call(
                f"""
_QS_JOBS=2
WORKER_TEMP_DIR="{tmpdir}/wt"
mkdir -p "$WORKER_TEMP_DIR"
declare -a WORKER_PIDS=()
declare -a WORKER_NAMES=()
ACTIVE_FILE="{active_file}"

for i in a b c d e; do
  (
    echo "$(date +%s%N) START $i" >> "$ACTIVE_FILE"
    sleep 0.3
    echo "$(date +%s%N) END $i" >> "$ACTIVE_FILE"
  ) &
  WORKER_NAMES+=("$i")
  WORKER_PIDS+=($!)

  _qs_enforce_worker_bound "$_QS_JOBS" || true
done

wait 2>/dev/null || true

# Compute max concurrency from the activity log
python3 -c "
lines = open('$ACTIVE_FILE').read().strip().splitlines()
if not lines:
    exit(1)
active = 0
max_active = 0
events = []
for line in lines:
    ts, kind, name = line.split(None, 2)
    events.append((int(ts), kind, name))
events.sort()
for ts, kind, name in events:
    if kind == 'START':
        active += 1
        max_active = max(max_active, active)
    elif kind == 'END':
        active -= 1
print(max_active)
"
"""
            )
            assert result.returncode == 0
            max_active = int(result.stdout.strip())
            assert max_active == 2, f"Expected max 2 active workers, got {max_active}"
        finally:
            _rmrf(tmpdir)

    def test_bound_unlimited_when_zero(self) -> None:
        """With _QS_JOBS=0, _qs_enforce_worker_bound is a no-op."""
        result = _source_and_call(
            """
_QS_JOBS=0
declare -a WORKER_PIDS=(100 200)
declare -a WORKER_NAMES=(a b)
_qs_enforce_worker_bound "$_QS_JOBS" || true
echo "COUNT=${#WORKER_PIDS[@]}"
echo "FIRST=${WORKER_PIDS[0]}"
"""
        )
        assert result.returncode == 0
        assert "COUNT=2" in result.stdout
        assert "FIRST=100" in result.stdout


class TestCapAtEligible:
    """_qs_cap_at_eligible caps _QS_JOBS at the eligible-worker count."""

    def test_cap_at_eligible_count_logs_and_caps(self) -> None:
        """_QS_JOBS above eligible -> capped to eligible count with log."""
        result = _source_and_call(
            """
_QS_JOBS=100
_qs_cap_at_eligible 12
echo "_QS_JOBS=$_QS_JOBS"
"""
        )
        assert result.returncode == 0
        assert "_QS_JOBS=12" in result.stdout
        assert "capped" in result.stderr

    def test_below_eligible_unchanged(self) -> None:
        """_QS_JOBS below eligible -> unchanged, no log."""
        result = _source_and_call(
            """
_QS_JOBS=5
_qs_cap_at_eligible 12
echo "_QS_JOBS=$_QS_JOBS"
"""
        )
        assert result.returncode == 0
        assert "_QS_JOBS=5" in result.stdout
        assert result.stderr.strip() == ""

    def test_zero_not_capped(self) -> None:
        """_QS_JOBS=0 (unlimited) -> unchanged regardless of eligible."""
        result = _source_and_call(
            """
_QS_JOBS=0
_qs_cap_at_eligible 12
echo "_QS_JOBS=$_QS_JOBS"
"""
        )
        assert result.returncode == 0
        assert "_QS_JOBS=0" in result.stdout
        assert result.stderr.strip() == ""

    def test_exact_eligible_unchanged(self) -> None:
        """_QS_JOBS equal to eligible -> unchanged."""
        result = _source_and_call(
            """
_QS_JOBS=12
_qs_cap_at_eligible 12
echo "_QS_JOBS=$_QS_JOBS"
"""
        )
        assert result.returncode == 0
        assert "_QS_JOBS=12" in result.stdout
        assert result.stderr.strip() == ""


class TestModuleWorkerCounts:
    """Per-module pytest-xdist counts loaded from the runner's declaration."""

    def test_declared_counts_loaded_and_undeclared_defaults_to_one(self) -> None:
        """A declared module keeps its count; an unlisted module uses one worker."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 4\nbackups 1\n")
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_worker_count orgs
_qs_module_worker_count backups
_qs_module_worker_count blog
"""
            )
            assert result.returncode == 0
            assert result.stdout.strip().split() == ["4", "1", "1"]
        finally:
            _rmrf(tmpdir)

    def test_empty_declaration_defaults_to_one(self) -> None:
        """An empty counts file loads and every module keeps one worker."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w"):
                pass
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_worker_count orgs
"""
            )
            assert result.returncode == 0
            assert result.stdout.strip() == "1"
        finally:
            _rmrf(tmpdir)

    def test_zero_count_rejected(self) -> None:
        """A zero worker count is not a valid declaration."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 0\n")
            result = _source_and_call(f'_qs_load_module_worker_counts "{counts_file}"')
            assert result.returncode != 0
            assert "invalid integration worker count" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_non_numeric_count_rejected(self) -> None:
        """A non-numeric worker count is refused."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs four\n")
            result = _source_and_call(f'_qs_load_module_worker_counts "{counts_file}"')
            assert result.returncode != 0
            assert "invalid integration worker count" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_invalid_module_name_rejected(self) -> None:
        """A module name outside the lowercase identifier shape is refused."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("Orgs 4\n")
            result = _source_and_call(f'_qs_load_module_worker_counts "{counts_file}"')
            assert result.returncode != 0
            assert "invalid module name" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_missing_counts_file_rejected(self) -> None:
        """A missing declaration file fails instead of silently running serial."""
        result = _source_and_call(
            '_qs_load_module_worker_counts "/nonexistent/integration_workers"'
        )
        assert result.returncode != 0
        assert "not found" in result.stderr

    def test_count_without_loading_defaults_to_one(self) -> None:
        """The accessor defaults to one before any declaration is loaded."""
        result = _source_and_call("_qs_module_worker_count orgs")
        assert result.returncode == 0
        assert result.stdout.strip() == "1"

    def test_out_of_range_count_rejected(self) -> None:
        """A count beyond bash's signed 64-bit range fails instead of going serial."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 9223372036854775808\n")
            result = _source_and_call(f'_qs_load_module_worker_counts "{counts_file}"')
            assert result.returncode != 0
            assert "overflows signed 64-bit integer" in result.stderr
        finally:
            _rmrf(tmpdir)


class TestModuleXdistArgs:
    """The production argument builder the integration runner uses."""

    def test_declared_module_gets_xdist_args(self) -> None:
        """A declared module gets `-n N --dist loadfile` on an unfocused run."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 4\n")
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_xdist_args orgs 0
echo "${{XDIST_ARGS[*]}}"
"""
            )
            assert result.returncode == 0
            assert result.stdout.strip() == "-n 4 --dist loadfile"
        finally:
            _rmrf(tmpdir)

    def test_unlisted_module_pins_serial_xdist_args(self) -> None:
        """A module with no declaration pins serial so ambient xdist flags cannot widen it."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 4\n")
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_xdist_args blog 0
echo "ARGS=${{XDIST_ARGS[*]}}"
"""
            )
            assert result.returncode == 0
            assert result.stdout.strip() == "ARGS=-n 0"
        finally:
            _rmrf(tmpdir)

    def test_focused_run_gets_no_declared_xdist_args(self) -> None:
        """A focused run keeps the serial default so xdist does not reject the flags."""
        tmpdir = tempfile.mkdtemp()
        try:
            counts_file = os.path.join(tmpdir, "module_worker_counts")
            with open(counts_file, "w") as f:
                f.write("orgs 4\n")
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_xdist_args orgs 1
echo "ARGS=${{XDIST_ARGS[*]}}"
"""
            )
            assert result.returncode == 0
            assert result.stdout.strip() == "ARGS="
        finally:
            _rmrf(tmpdir)

    def test_checked_in_declaration_drives_the_production_arguments(self) -> None:
        """The checked-in TOML reaches the runner's argument builder."""
        counts_file = os.path.join(tempfile.mkdtemp(), "module_worker_counts")
        try:
            with open(counts_file, "w") as f:
                subprocess.run(
                    [
                        sys.executable,
                        _INTEGRATION_WORKER_COUNTS_HELPER,
                    ],
                    check=True,
                    stdout=f,
                    text=True,
                )
            result = _source_and_call(
                f"""
_qs_load_module_worker_counts "{counts_file}"
_qs_module_xdist_args orgs 0
printf 'ORGS=%s\\n' "${{XDIST_ARGS[*]}}"
_qs_module_xdist_args blog 0
printf 'BLOG=%s\\n' "${{XDIST_ARGS[*]}}"
"""
            )
            assert result.returncode == 0
            assert "ORGS=-n 4 --dist loadfile" in result.stdout
            assert "BLOG=-n 0" in result.stdout
        finally:
            _rmrf(os.path.dirname(counts_file))


class TestIntegrationWorkerCountsScript:
    """The TOML declaration reader behind the integration runner."""

    def _run(self, config_text: str, tmpdir: str) -> subprocess.CompletedProcess:
        config_path = os.path.join(tmpdir, "integration_workers.toml")
        with open(config_path, "w") as f:
            f.write(config_text)
        return subprocess.run(
            [
                sys.executable,
                _INTEGRATION_WORKER_COUNTS_HELPER,
                "--config",
                config_path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_declared_counts_are_printed_sorted(self) -> None:
        """Declared counts print one sorted ``<module> <workers>`` line each."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("[workers]\norgs = 4\nbackups = 2\n", tmpdir)
            assert result.returncode == 0
            assert result.stdout.splitlines() == ["backups 2", "orgs 4"]
        finally:
            _rmrf(tmpdir)

    def test_absent_workers_table_prints_nothing(self) -> None:
        """A declaration with no [workers] table is valid and declares nothing."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("", tmpdir)
            assert result.returncode == 0
            assert result.stdout == ""
        finally:
            _rmrf(tmpdir)

    def test_non_positive_count_rejected(self) -> None:
        """A zero or negative declared count exits 2 with the module named."""
        tmpdir = tempfile.mkdtemp()
        try:
            for value in ("0", "-1"):
                result = self._run(f"[workers]\norgs = {value}\n", tmpdir)
                assert result.returncode == 2
                assert "must be a positive integer" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_out_of_range_count_rejected(self) -> None:
        """A count beyond bash's signed 64-bit range exits 2 with the module named."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("[workers]\norgs = 9223372036854775808\n", tmpdir)
            assert result.returncode == 2
            assert "overflows signed 64-bit integer" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_boolean_count_rejected(self) -> None:
        """A boolean is not an integer worker count."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("[workers]\norgs = true\n", tmpdir)
            assert result.returncode == 2
            assert "must be a positive integer" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_unknown_top_level_key_rejected(self) -> None:
        """The declaration is a closed world; an unknown key fails."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("[workers]\norgs = 4\n[extra]\nblog = 2\n", tmpdir)
            assert result.returncode == 2
            assert "unknown top-level key" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_invalid_module_name_rejected(self) -> None:
        """A module name outside the lowercase identifier shape fails."""
        tmpdir = tempfile.mkdtemp()
        try:
            result = self._run("[workers]\nOrgs = 4\n", tmpdir)
            assert result.returncode == 2
            assert "invalid module name" in result.stderr
        finally:
            _rmrf(tmpdir)

    def test_missing_config_rejected(self) -> None:
        """A missing declaration exits 2 rather than declaring nothing."""
        result = subprocess.run(
            [
                sys.executable,
                _INTEGRATION_WORKER_COUNTS_HELPER,
                "--config",
                "/nonexistent/integration_workers.toml",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 2
        assert "ERROR:" in result.stderr


class TestIntegrationRunnerArguments:
    """The real runner's final pytest argv, using the checked-in declaration."""

    _SCRIPT_NAMES = (
        "test_integration.sh",
        "_qs_jobs.sh",
        "_integration_worker_counts.py",
        "integration_workers.toml",
    )

    def _build_tree(self, tmpdir: str) -> tuple[str, str, str]:
        """Create a throwaway repo with the runner, its data, and fake tools."""
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        source_dir = os.path.dirname(__file__)
        for name in self._SCRIPT_NAMES:
            shutil.copy2(os.path.join(source_dir, name), os.path.join(scripts_dir, name))
        with open(os.path.join(scripts_dir, "_python_requirement.sh"), "w") as f:
            f.write(
                "quickscale_min_python_version() { printf '3.14\\n'; }\n"
                "quickscale_find_compatible_python() { command -v python3; }\n"
            )
        for module_name in ("blog", "orgs"):
            os.makedirs(os.path.join(tmpdir, "quickscale_modules", module_name, "tests"))
        argv_dir = os.path.join(tmpdir, "argv")
        os.makedirs(argv_dir)
        bin_dir = os.path.join(tmpdir, "bin")
        os.makedirs(bin_dir)
        poetry_path = os.path.join(bin_dir, "poetry")
        with open(poetry_path, "w") as f:
            f.write(
                "#!/usr/bin/env bash\n"
                'if [ "$1" = "run" ] && [ "$2" = "python" ]; then\n'
                "  shift 2\n"
                f'  exec "{sys.executable}" "$@"\n'
                "fi\n"
                'if [ "$1" = "run" ] && [ "$2" = "pytest" ]; then\n'
                "  shift 2\n"
                f'  printf \'%s\\n\' "$@" > "{argv_dir}/pytest_$$"\n'
                "  exit 0\n"
                "fi\n"
                'if [ "$1" = "run" ] && [ "$2" = "coverage" ]; then\n'
                "  exit 0\n"
                "fi\n"
                "exit 0\n"
            )
        os.chmod(poetry_path, 0o755)
        return scripts_dir, argv_dir, bin_dir

    def _run(
        self,
        tmpdir: str,
        argv_dir: str,
        bin_dir: str,
        extra_args: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PATH"] = bin_dir + os.pathsep + env["PATH"]
        env["GITHUB_ACTIONS"] = "true"
        env["_QS_INTEGRATION_JOBS"] = "1"
        env.pop("_QS_TEST_MODULE", None)
        env.pop("_QS_SKIP_COVERAGE_GATE", None)
        env.pop("_QS_POSTGRES_LEASE_TOKEN", None)
        env.pop("_QS_POSTGRES_LEASE_VALIDATED", None)
        env.pop("_QS_POSTGRES_PROFILE", None)
        command = ["bash", os.path.join(tmpdir, "scripts", "test_integration.sh")]
        if extra_args:
            command.append("--")
            command.extend(extra_args)
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            cwd=tmpdir,
        )

    def _pytest_args_for(self, argv_dir: str, module_name: str) -> list[str]:
        marker = os.path.join("quickscale_modules", module_name, "tests")
        for name in sorted(os.listdir(argv_dir)):
            if not name.startswith("pytest_"):
                continue
            with open(os.path.join(argv_dir, name)) as f:
                args = f.read().splitlines()
            if any(marker in arg for arg in args):
                return args
        raise AssertionError(
            f"no pytest invocation for {module_name}; recorded: {os.listdir(argv_dir)}"
        )

    def test_unfocused_run_applies_declared_count_to_orgs_only(self) -> None:
        """The checked-in declaration reaches pytest for orgs; blog pins serial."""
        tmpdir = tempfile.mkdtemp()
        try:
            scripts_dir, argv_dir, bin_dir = self._build_tree(tmpdir)
            result = self._run(tmpdir, argv_dir, bin_dir)
            assert result.returncode == 0, result.stdout + result.stderr
            orgs_args = self._pytest_args_for(argv_dir, "orgs")
            blog_args = self._pytest_args_for(argv_dir, "blog")
            assert "-n" in orgs_args
            assert orgs_args[orgs_args.index("-n") + 1] == "4"
            assert "--dist" in orgs_args
            assert orgs_args[orgs_args.index("--dist") + 1] == "loadfile"
            assert blog_args[blog_args.index("-n") + 1] == "0"
            assert "--dist" not in blog_args
        finally:
            _rmrf(tmpdir)

    def test_inherited_xdist_flag_cannot_widen_multi_slot_module_workers(self) -> None:
        """An ambient PYTEST_ADDOPTS `-n` cannot widen declared or undeclared modules."""
        tmpdir = tempfile.mkdtemp()
        try:
            scripts_dir, argv_dir, bin_dir = self._build_tree(tmpdir)
            env = os.environ.copy()
            env["PATH"] = bin_dir + os.pathsep + env["PATH"]
            env["GITHUB_ACTIONS"] = "true"
            env["_QS_INTEGRATION_JOBS"] = "2"
            env["PYTEST_ADDOPTS"] = "-n 4"
            for name in (
                "_QS_TEST_MODULE",
                "_QS_SKIP_COVERAGE_GATE",
                "_QS_POSTGRES_LEASE_TOKEN",
                "_QS_POSTGRES_LEASE_VALIDATED",
                "_QS_POSTGRES_PROFILE",
            ):
                env.pop(name, None)
            result = subprocess.run(
                ["bash", os.path.join(scripts_dir, "test_integration.sh")],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                cwd=tmpdir,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            blog_args = self._pytest_args_for(argv_dir, "blog")
            orgs_args = self._pytest_args_for(argv_dir, "orgs")
            assert blog_args[blog_args.index("-n") + 1] == "0"
            assert orgs_args[orgs_args.index("-n") + 1] == "4"
        finally:
            _rmrf(tmpdir)

    def test_focused_run_forwards_pdb_without_declared_xdist(self) -> None:
        """A forwarded pytest flag keeps the serial default and reaches pytest."""
        tmpdir = tempfile.mkdtemp()
        try:
            scripts_dir, argv_dir, bin_dir = self._build_tree(tmpdir)
            result = self._run(tmpdir, argv_dir, bin_dir, ("--pdb",))
            assert result.returncode == 0, result.stdout + result.stderr
            orgs_args = self._pytest_args_for(argv_dir, "orgs")
            blog_args = self._pytest_args_for(argv_dir, "blog")
            assert "--pdb" in orgs_args
            assert "--pdb" in blog_args
            assert "-n" not in orgs_args
            assert "--dist" not in orgs_args
        finally:
            _rmrf(tmpdir)

    def test_explicit_worker_override_wins(self) -> None:
        """An explicit `-n` in forwarded args is not replaced by the declaration."""
        tmpdir = tempfile.mkdtemp()
        try:
            scripts_dir, argv_dir, bin_dir = self._build_tree(tmpdir)
            result = self._run(tmpdir, argv_dir, bin_dir, ("-n", "2"))
            assert result.returncode == 0, result.stdout + result.stderr
            orgs_args = self._pytest_args_for(argv_dir, "orgs")
            assert "-n" in orgs_args
            assert orgs_args[orgs_args.index("-n") + 1] == "2"
            assert "--dist" not in orgs_args
        finally:
            _rmrf(tmpdir)

    def test_local_reentry_preserves_pytest_argument_boundary(self) -> None:
        """Local self-provisioning re-enters the runner with `--` intact."""
        tmpdir = tempfile.mkdtemp()
        try:
            scripts_dir, argv_dir, bin_dir = self._build_tree(tmpdir)
            provisioner_path = os.path.join(scripts_dir, "provision_ci_postgres.sh")
            with open(provisioner_path, "w") as f:
                f.write(
                    "#!/usr/bin/env bash\n"
                    f'printf \'%s\\n\' "$@" > "{argv_dir}/provision_$$"\n'
                    "exit 0\n"
                )
            os.chmod(provisioner_path, 0o755)
            env = os.environ.copy()
            env["PATH"] = bin_dir + os.pathsep + env["PATH"]
            env["_QS_INTEGRATION_JOBS"] = "1"
            for name in (
                "GITHUB_ACTIONS",
                "_QS_SKIP_COVERAGE_GATE",
                "_QS_POSTGRES_LEASE_TOKEN",
                "_QS_POSTGRES_LEASE_VALIDATED",
                "_QS_POSTGRES_PROFILE",
            ):
                env.pop(name, None)
            result = subprocess.run(
                ["bash", os.path.join(scripts_dir, "test_integration.sh"), "--", "-v"],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
                cwd=tmpdir,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            recorded_files = [
                name for name in os.listdir(argv_dir) if name.startswith("provision_")
            ]
            assert len(recorded_files) == 1, os.listdir(argv_dir)
            with open(os.path.join(argv_dir, recorded_files[0])) as f:
                recorded = f.read().splitlines()
            assert recorded[0] == "run"
            runner_path = os.path.join(scripts_dir, "test_integration.sh")
            runner_index = recorded.index(runner_path)
            assert recorded[runner_index + 1] == "--"
            assert recorded[-1] == "-v"
        finally:
            _rmrf(tmpdir)


class TestMergeReplayOrder:
    """_qs_merge_worker_results and _qs_replay_worker_logs preserve order."""

    def test_merge_preserves_order(self) -> None:
        """Merged output preserves WORKER_ORDER."""
        tmpdir = tempfile.mkdtemp()
        try:
            work_dir = os.path.join(tmpdir, "wt")
            os.makedirs(work_dir)
            output_file = os.path.join(tmpdir, "merged")

            # Write per-worker result files out of order
            with open(os.path.join(work_dir, "results_z_last"), "w") as f:
                f.write("z|95.00\n")
            with open(os.path.join(work_dir, "results_a_first"), "w") as f:
                f.write("a|92.00\n")
            with open(os.path.join(work_dir, "results_m_mid"), "w") as f:
                f.write("m|88.00\n")

            result = _source_and_call(
                f"""
WORKER_ORDER=(a_first m_mid z_last)
_qs_merge_worker_results "{work_dir}" "{output_file}"
cat "{output_file}"
"""
            )
            assert result.returncode == 0
            lines = result.stdout.strip().splitlines()
            assert len(lines) == 3
            assert lines[0] == "a|92.00"
            assert lines[1] == "m|88.00"
            assert lines[2] == "z|95.00"
        finally:
            _rmrf(tmpdir)

    def test_replay_preserves_order(self) -> None:
        """Replayed output preserves WORKER_ORDER."""
        tmpdir = tempfile.mkdtemp()
        try:
            work_dir = os.path.join(tmpdir, "wt")
            os.makedirs(work_dir)

            with open(os.path.join(work_dir, "log_z_last"), "w") as f:
                f.write("=== z_last ===\n")
            with open(os.path.join(work_dir, "log_a_first"), "w") as f:
                f.write("=== a_first ===\n")
            with open(os.path.join(work_dir, "log_m_mid"), "w") as f:
                f.write("=== m_mid ===\n")

            result = _source_and_call(
                f"""
WORKER_ORDER=(a_first m_mid z_last)
_qs_replay_worker_logs "{work_dir}"
"""
            )
            assert result.returncode == 0
            lines = result.stdout.strip().splitlines()
            assert len(lines) == 3
            assert "a_first" in lines[0]
            assert "m_mid" in lines[1]
            assert "z_last" in lines[2]
        finally:
            _rmrf(tmpdir)


# ---------------------------------------------------------------------------
# Worker pool behaviour — failure propagation, cancellation
# ---------------------------------------------------------------------------


class TestWorkerPoolBehaviour:
    """Behavioural sanity checks via the production seam."""

    def test_worker_failure_propagates(self) -> None:
        """
        A worker that exits non-zero propagates to EXIT_CODE=1.

        The master process captures per-worker exit codes and sets
        ``EXIT_CODE=1`` when any worker fails.  Uses the production
        ``_qs_join_workers`` helper rather than an inline wait loop.
        """
        result = _source_and_call(
            """
EXIT_CODE=0
declare -a WORKER_PIDS=()
declare -a WORKER_NAMES=()
_QS_JOBS=0
WORKER_TEMP_DIR="$(mktemp -d)"

# Launch two workers — one fails, one succeeds
(
  exit 0
) > "$WORKER_TEMP_DIR/log_ok" 2>&1 &
WORKER_PIDS+=($!)

(
  exit 2
) > "$WORKER_TEMP_DIR/log_fail" 2>&1 &
WORKER_PIDS+=($!)

# Join via production helper (replaces inline wait loop)
_qs_join_workers || EXIT_CODE=1

# Cleanup
rm -rf "$WORKER_TEMP_DIR"

echo "EXIT_CODE=$EXIT_CODE"
"""
        )
        assert result.returncode == 0
        assert "EXIT_CODE=1" in result.stdout

    def test_join_workers_all_pass(self) -> None:
        """
        When all workers succeed, ``_qs_join_workers`` preserves EXIT_CODE=0.

        Exercises the production helper with a clean worker set.
        """
        result = _source_and_call(
            """
EXIT_CODE=0
declare -a WORKER_PIDS=()
declare -a WORKER_NAMES=()
WORKER_TEMP_DIR="$(mktemp -d)"

# Launch three workers — all succeed
for i in ok1 ok2 ok3; do
  (exit 0) > "$WORKER_TEMP_DIR/log_$i" 2>&1 &
  WORKER_PIDS+=($!)
done

# Join via production helper
_qs_join_workers || EXIT_CODE=1

rm -rf "$WORKER_TEMP_DIR"
echo "EXIT_CODE=$EXIT_CODE"
"""
        )
        assert result.returncode == 0
        assert "EXIT_CODE=0" in result.stdout

    def test_join_workers_aggregates_failure(self) -> None:
        """
        ``_qs_join_workers`` returns 1 when any worker fails.

        Verifies that a mixed-success worker pool still triggers
        EXIT_CODE=1 through the production helper.
        """
        result = _source_and_call(
            """
EXIT_CODE=0
declare -a WORKER_PIDS=()
declare -a WORKER_NAMES=()
WORKER_TEMP_DIR="$(mktemp -d)"

# Launch three workers — middle one fails
(
  exit 0
) > "$WORKER_TEMP_DIR/log_ok1" 2>&1 &
WORKER_PIDS+=($!)

(
  exit 3
) > "$WORKER_TEMP_DIR/log_fail" 2>&1 &
WORKER_PIDS+=($!)

(
  exit 0
) > "$WORKER_TEMP_DIR/log_ok2" 2>&1 &
WORKER_PIDS+=($!)

# Join via production helper — should detect the failure
_qs_join_workers || EXIT_CODE=1

rm -rf "$WORKER_TEMP_DIR"
echo "EXIT_CODE=$EXIT_CODE"
"""
        )
        assert result.returncode == 0
        assert "EXIT_CODE=1" in result.stdout


# ---------------------------------------------------------------------------
# _kill_descendants — process-tree termination
# ---------------------------------------------------------------------------


class TestKillDescendants:
    """Process-tree traversal and signal propagation."""

    def test_kill_descendants_terminates_child(self) -> None:
        """
        ``_kill_descendants`` terminates a child process.

        Create a child that runs until signalled; send TERM via
        ``_kill_descendants`` and verify the child is reaped.
        """
        result = _source_and_call(
            f"""
TMP="{tempfile.mkdtemp()}"

# Launch a child that creates a marker file, then sleeps until killed
(
  touch "$TMP/child_alive"
  while true; do sleep 1; done
) &
CHILD_PID=$!

# Wait for the child to be alive, then kill it via _kill_descendants
sleep 0.2
_kill_descendants $CHILD_PID TERM

# Wait for reaping
wait $CHILD_PID 2>/dev/null || true

# The child's marker still exists (it didn't remove it)
if [ -f "$TMP/child_alive" ]; then
  echo "CHILD_WAS_ALIVE"
fi
rm -rf "$TMP"
"""
        )
        assert result.returncode == 0
        assert "CHILD_WAS_ALIVE" in result.stdout

    def test_kill_descendants_handles_nonexistent_pid(self) -> None:
        """``_kill_descendants`` with a nonexistent PID -> no-op, returns 0."""
        result = _source_and_call(
            """
_kill_descendants 999999999 TERM
echo "done"
"""
        )
        assert result.returncode == 0
        assert "done" in result.stdout

    def test_kill_descendants_branched_tree(self) -> None:
        """
        ``_kill_descendants`` kills an entire multi-level branched tree.

        Creates ROOT with two children, each with a grandchild, then
        verifies all six processes (ROOT + 2 children + 2 grandchildren)
        are terminated and processes outside the tree survive.
        """
        result = _source_and_call(
            f"""
TMP="{tempfile.mkdtemp()}"
PIDS="$TMP/pids"

# Build a tree:
#   ROOT
#   ├── CHILD1
#   │   └── GRANDCHILD1
#   └── CHILD2
#       └── GRANDCHILD2

(
  (
    sleep 60 &
    echo "$!" >> "$PIDS"
    wait 2>/dev/null || true
  ) &
  echo "$!" >> "$PIDS"

  (
    sleep 60 &
    echo "$!" >> "$PIDS"
    wait 2>/dev/null || true
  ) &
  echo "$!" >> "$PIDS"

  wait 2>/dev/null || true
) &
ROOT=$!
echo "$ROOT" >> "$PIDS"

# Allow tree to settle
sleep 0.3

# Spawn an unrelated process outside the tree
UNRELATED=$!
sleep 1 &
UNRELATED=$!

echo "$UNRELATED" >> "$PIDS.unrelated"

# Kill ROOT's entire tree
_kill_descendants "$ROOT" TERM

sleep 0.2

# Read PIDs and check each one
ALIVE=""
DEAD=""
while IFS= read -r pid; do
  [ -z "$pid" ] && continue
  if kill -0 "$pid" 2>/dev/null; then
    # Skip the test shell's own PID if captured
    [ "$pid" -eq $$ ] 2>/dev/null && continue
    ALIVE="$ALIVE $pid"
  else
    DEAD="$DEAD $pid"
  fi
done < "$PIDS"

# Count unique killed PIDs (ROOT + 2 children + 2 grandchildren)
KILLED_COUNT=$(echo "$DEAD" | tr ' ' '\\n' | sort -un | grep -c . || true)

echo "KILLED=$KILLED_COUNT"
echo "ALIVE_PIDS=$ALIVE"

# Verify unrelated process survived
if kill -0 "$UNRELATED" 2>/dev/null; then
  echo "UNRELATED_ALIVE"
fi

kill "$UNRELATED" 2>/dev/null || true
rm -rf "$TMP"
"""
        )
        assert result.returncode == 0
        assert "UNRELATED_ALIVE" in result.stdout
        # ROOT + at least 2 children = 3+ PIDs killed
        assert any(f"KILLED={n}" in result.stdout for n in (3, 4, 5)), (
            f"Expected KILLED=3,4,5 in stdout, got: {result.stdout}"
        )
        # Most importantly: verify ALIVE_PIDS is exactly empty — no tree PIDs survived.
        # Parse the ALIVE_PIDS= value and assert it is an empty string so that
        # any surviving descendent will cause a discriminating failure.
        alive_pids_line = None
        for line in result.stdout.strip().splitlines():
            if line.startswith("ALIVE_PIDS="):
                alive_pids_line = line
                break
        assert alive_pids_line is not None, f"ALIVE_PIDS= missing in stdout:\n{result.stdout}"
        alive_value = alive_pids_line[len("ALIVE_PIDS=") :].strip()
        assert alive_value == "", (
            f"Expected no surviving tree PIDs after _kill_descendants, "
            f"got: '{alive_value}' in stdout:\n{result.stdout}"
        )

    def test_kill_descendants_multi_child(self) -> None:
        """
        ``_kill_descendants`` kills every child when pgrep returns multiple.

        A parent with two children — both must be killed.
        """
        result = _bash(
            f"""
TMP="{tempfile.mkdtemp()}"
trap 'rm -rf "$TMP"' EXIT

# Create a root process that spawns two children
(
  sleep 30 &
  echo "$!" >> "$TMP/children"
  sleep 30 &
  echo "$!" >> "$TMP/children"
  wait 2>/dev/null || true
) &
ROOT=$!
echo "$ROOT" >> "$TMP/children"

# Source the helper and kill the tree
source "{_QS_JOBS_HELPER}"
sleep 0.3
_kill_descendants "$ROOT" TERM
sleep 0.2

# Verify none of the tree PIDs still exist
ALL_DEAD=true
while IFS= read -r pid; do
  [ -z "$pid" ] && continue
  if kill -0 "$pid" 2>/dev/null; then
    echo "PID_ALIVE:$pid"
    ALL_DEAD=false
  fi
done < "$TMP/children"

if [ "$ALL_DEAD" = true ]; then
  echo "ALL_TREE_DEAD"
fi
"""
        )
        assert result.returncode == 0
        assert "ALL_TREE_DEAD" in result.stdout


# ---------------------------------------------------------------------------
# Signal handler — _handle_worker_signal
# ---------------------------------------------------------------------------


class TestSignalHandler:
    """_handle_worker_signal traps, cleanup, and exact exit codes."""

    def test_handle_signal_exit_code_143(self) -> None:
        """_handle_worker_signal TERM -> exits 143."""
        result = _source_and_call(
            """
cleanup_temp_files() { :; }

WORKER_PIDS=()
WORKER_TEMP_DIR="$(mktemp -d)"

_handle_worker_signal TERM 143
echo "UNEXPECTED"
"""
        )
        assert result.returncode == 143
        assert "UNEXPECTED" not in result.stdout

    def test_handle_signal_exit_code_130(self) -> None:
        """_handle_worker_signal INT -> exits 130."""
        result = _source_and_call(
            """
cleanup_temp_files() { :; }

WORKER_PIDS=()
WORKER_TEMP_DIR="$(mktemp -d)"

_handle_worker_signal INT 130
echo "UNEXPECTED"
"""
        )
        assert result.returncode == 130
        assert "UNEXPECTED" not in result.stdout

    def test_handle_signal_exit_code_129(self) -> None:
        """_handle_worker_signal HUP -> exits 129."""
        result = _source_and_call(
            """
cleanup_temp_files() { :; }

WORKER_PIDS=()
WORKER_TEMP_DIR="$(mktemp -d)"

_handle_worker_signal HUP 129
echo "UNEXPECTED"
"""
        )
        assert result.returncode == 129
        assert "UNEXPECTED" not in result.stdout

    def test_trap_terminates_workers(self) -> None:
        """A real trap kills workers and cleans up temp dir."""
        tmpdir = tempfile.mkdtemp()
        try:
            state_file = os.path.join(tmpdir, "state")
            result = _source_and_call(
                f"""
cleanup_temp_files() {{
  if [ -n "${{WORKER_TEMP_DIR:-}}" ] && [ -d "$WORKER_TEMP_DIR" ]; then
    rm -rf "$WORKER_TEMP_DIR"
  fi
}}

WORKER_PIDS=()
WORKER_TEMP_DIR="$(mktemp -d)"
echo "WTD=$WORKER_TEMP_DIR" > "{state_file}"

# Launch workers
(sleep 30) & WPID0=$!
WORKER_PIDS+=($WPID0)
echo "WP0=$WPID0" >> "{state_file}"
(sleep 30) & WPID1=$!
WORKER_PIDS+=($WPID1)
echo "WP1=$WPID1" >> "{state_file}"

# Verify workers are running
kill -0 $WPID0 2>/dev/null || echo "WP0_GONE_PRE"
kill -0 $WPID1 2>/dev/null || echo "WP1_GONE_PRE"

# Trap and trigger
trap '_handle_worker_signal TERM 143' TERM
kill -TERM $$
echo "UNEXPECTED"
"""
            )
            assert result.returncode == 143
            assert "UNEXPECTED" not in result.stdout

            # Read PIDs from state file
            wp0 = None
            wp1 = None
            wtd = None
            with open(state_file) as f:
                for line in f:
                    if line.startswith("WP0="):
                        wp0 = int(line.strip().split("=", 1)[1])
                    elif line.startswith("WP1="):
                        wp1 = int(line.strip().split("=", 1)[1])
                    elif line.startswith("WTD="):
                        wtd = line.strip().split("=", 1)[1]

            # Workers should be terminated
            if wp0 is not None:
                wp0_result = subprocess.run(["kill", "-0", str(wp0)], capture_output=True)
                assert wp0_result.returncode != 0, f"Worker {wp0} still alive"

            if wp1 is not None:
                wp1_result = subprocess.run(["kill", "-0", str(wp1)], capture_output=True)
                assert wp1_result.returncode != 0, f"Worker {wp1} still alive"

            # Temp dir should be removed
            if wtd is not None:
                assert not os.path.exists(wtd), f"Temp dir {wtd} still exists"
        finally:
            _rmrf(tmpdir)


class TestEffectiveWorkerCounts:
    """The real runner's pins survive ambient xdist flags under two module slots."""

    _SCRIPT_NAMES = (
        "test_integration.sh",
        "_qs_jobs.sh",
        "_integration_worker_counts.py",
        "integration_workers.toml",
    )

    def test_multi_slot_inherited_flags_yield_effective_counts(self) -> None:
        """Blog resolves to zero xdist workers and orgs to four, not the inherited five."""
        tmpdir = tempfile.mkdtemp()
        try:
            repo = os.path.join(tmpdir, "effective-counts")
            scripts = os.path.join(repo, "scripts")
            os.makedirs(scripts)
            for name in self._SCRIPT_NAMES:
                shutil.copy2(
                    os.path.join(os.path.dirname(__file__), name),
                    os.path.join(scripts, name),
                )
            with open(os.path.join(scripts, "_python_requirement.sh"), "w") as f:
                f.write(
                    "quickscale_min_python_version() { printf '3.14\\n'; }\n"
                    "quickscale_find_compatible_python() { command -v python3; }\n"
                )
            bin_dir = os.path.join(repo, "bin")
            os.makedirs(bin_dir)
            poetry_path = os.path.join(bin_dir, "poetry")
            with open(poetry_path, "w") as f:
                f.write(
                    "#!/usr/bin/env bash\nset -euo pipefail\n"
                    'if [ "$1" = "run" ] && [ "$2" = "python" ]; then\n'
                    "  shift 2\n"
                    '  exec "$PYTHON_BIN" "$@"\n'
                    "fi\n"
                    'if [ "$1" = "run" ] && [ "$2" = "pytest" ]; then\n'
                    "  shift 2\n"
                    '  exec "$PYTHON_BIN" -m pytest "$@"\n'
                    "fi\n"
                    'if [ "$1" = "run" ] && [ "$2" = "coverage" ]; then\n'
                    "  exit 0\n"
                    "fi\n"
                    "exit 0\n"
                )
            os.chmod(poetry_path, 0o755)
            counts_dir = os.path.join(repo, "counts")
            os.makedirs(counts_dir)
            for module in ("blog", "orgs"):
                module_dir = os.path.join(repo, "quickscale_modules", module)
                tests = os.path.join(module_dir, "tests")
                os.makedirs(tests)
                package = os.path.join(module_dir, "src", f"quickscale_modules_{module}")
                os.makedirs(package)
                with open(os.path.join(package, "__init__.py"), "w") as f:
                    f.write("VALUE = 1\n")
                with open(os.path.join(tests, "__init__.py"), "w") as f:
                    f.write("")
                with open(os.path.join(tests, "settings.py"), "w") as f:
                    f.write(
                        "SECRET_KEY = 'test'\nINSTALLED_APPS = []\nDATABASES = {}\nUSE_TZ = True\n"
                    )
                with open(os.path.join(tests, "conftest.py"), "w") as f:
                    f.write(
                        "import os\n"
                        "from pathlib import Path\n\n"
                        "def pytest_configure(config):\n"
                        "    if getattr(config, 'workerinput', None):\n"
                        "        return\n"
                        "    args = [str(arg) for arg in config.args]\n"
                        "    module = next(\n"
                        "        (part for arg in args for part in Path(arg).parts "
                        "if part in {'blog', 'orgs'}),\n"
                        "        'unknown',\n"
                        "    )\n"
                        "    Path(\n"
                        "        os.environ['EFFECTIVE_COUNT_DIR'], module + '.count'\n"
                        "    ).write_text(str(config.option.numprocesses))\n"
                    )
                with open(os.path.join(tests, "test_ok.py"), "w") as f:
                    f.write(
                        f"from quickscale_modules_{module} import VALUE\n\n"
                        "def test_ok():\n"
                        "    assert VALUE == 1\n"
                    )
            with open(os.path.join(scripts, "integration_workers.toml"), "w") as f:
                f.write("[workers]\norgs = 4\n")
            env = os.environ.copy()
            env["PATH"] = bin_dir + os.pathsep + env["PATH"]
            env["GITHUB_ACTIONS"] = "true"
            env["_QS_INTEGRATION_JOBS"] = "2"
            env["PYTEST_ADDOPTS"] = "-n 5"
            env["PYTHON_BIN"] = sys.executable
            env["EFFECTIVE_COUNT_DIR"] = counts_dir
            for name in (
                "_QS_TEST_MODULE",
                "_QS_SKIP_COVERAGE_GATE",
                "_QS_POSTGRES_LEASE_TOKEN",
                "_QS_POSTGRES_LEASE_VALIDATED",
                "_QS_POSTGRES_PROFILE",
            ):
                env.pop(name, None)
            result = subprocess.run(
                ["bash", os.path.join(scripts, "test_integration.sh")],
                capture_output=True,
                text=True,
                env=env,
                timeout=180,
                cwd=repo,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            with open(os.path.join(counts_dir, "blog.count")) as f:
                assert f.read() == "0"
            with open(os.path.join(counts_dir, "orgs.count")) as f:
                assert f.read() == "4"
        finally:
            _rmrf(tmpdir)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _rmrf(path: str) -> None:
    """Remove *path* if it exists (file or directory)."""
    import shutil

    try:
        if os.path.isfile(path) or os.path.islink(path):
            os.unlink(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
    except FileNotFoundError:
        pass
