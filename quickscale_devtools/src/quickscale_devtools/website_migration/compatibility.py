"""Effective runtime launcher/settings compatibility checks."""

import ast

from .constants import (
    _GUNICORN_SHELL_WORD,
    _REQUIRED_RUNTIME_COMMANDS,
    _RUNTIME_COMMAND_LAUNCHERS,
    _SHELL_ENV_ASSIGNMENT,
    _START_SH_PACKAGE_REFERENCE,
)
from .dockerfile import _dockerfile_final_stage_instructions
from .identity import _replace_identity_text_for_path
from .model import (
    WebsiteMigrationReport,
    RuntimeFileProvenance,
    _append_blocker,
    _append_check,
)
from .runtime_commands import _extract_launcher_runtime_commands
from .settings_facade import (
    PreFacadeSettingsRewrite,
    _load_known_runtime_commands,
    _load_settings_facade_contract,
    _plan_pre_facade_settings_rewrite,
)
from .shell import _active_launcher_line, _shell_tokens
from .start_sh import _start_sh_reachable_logical_lines
import json
import re
from pathlib import Path


#: Environment names retired by the QS_ core/CLI/deploy rename (SA372a).
#: A donor settings module that still reads one of these must adopt the
#: current contract before it is migrated; the migration never reads an old
#: name on the project's behalf.
_LEGACY_ENV_NAMES: tuple[str, ...] = (
    "RUNTIME_DATABASE_URL",
    "RUNTIME_DB_ROLE",
    "RUNTIME_DB_PASSWORD",
    "QUICKSCALE_PRIVILEGED_COMMAND",
    "QUICKSCALE_NON_DB_COMMAND",
    "QUICKSCALE_ALLOW_BYPASSRLS",
)


def _render_effective_launcher_text(
    report: WebsiteMigrationReport, launcher_path: Path
) -> str:
    """Render a launcher as it will look after fresh-first identity substitution."""
    if report.donor is None or report.recipient is None:
        raise ValueError(
            "Project snapshots are required for runtime compatibility checks."
        )

    try:
        launcher_text = launcher_path.read_text()
    except OSError as exc:
        raise ValueError(
            f"Unable to read effective runtime launcher {launcher_path}: {exc}"
        ) from exc

    source = report.recipient
    target = report.donor
    return _replace_identity_text_for_path(
        launcher_text,
        relative_path=launcher_path.name,
        source=source.identity,
        target=target.identity,
    )


def _dockerfile_final_stage_settings_assignment(
    launcher_path: Path, launcher_text: str
) -> tuple[int, str] | None:
    """Return the effective final-stage DJANGO_SETTINGS_MODULE assignment."""
    assignment: tuple[int, str] | None = None
    for line_number, instruction in _dockerfile_final_stage_instructions(
        launcher_path, launcher_text
    ):
        directive, _, payload = instruction.partition(" ")
        if directive.upper() != "ENV":
            continue
        tokens = _shell_tokens(launcher_path, line_number, payload)
        parsed_assignments: list[tuple[str, str]] = []
        if tokens and all(
            _SHELL_ENV_ASSIGNMENT.fullmatch(token) is not None for token in tokens
        ):
            for token in tokens:
                match = _SHELL_ENV_ASSIGNMENT.fullmatch(token)
                if match is not None:
                    parsed_assignments.append(
                        (match.group("name"), match.group("value"))
                    )
        elif (
            len(tokens) >= 2
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tokens[0]) is not None
        ):
            parsed_assignments.append((tokens[0], " ".join(tokens[1:])))
        for name, value in parsed_assignments:
            if name == "DJANGO_SETTINGS_MODULE":
                assignment = (line_number, value)
    return assignment


def _launcher_layout_lines(
    launcher_path: Path, launcher_text: str
) -> list[tuple[int, str]]:
    """Return the launcher lines the compatibility checks evaluate."""
    if launcher_path.name == "start.sh":
        return [
            (line_number, line)
            for line_number, line, reachable, _unconditional in (
                _start_sh_reachable_logical_lines(launcher_path, launcher_text)
            )
            if reachable
        ]
    return list(enumerate(launcher_text.splitlines(), start=1))


def _start_sh_package_line_failures(
    active_line: str,
    *,
    line_number: int,
    launcher_path: Path,
    expected_package: str,
    referenced_packages: list[str],
) -> list[str]:
    """Return the start.sh package-reference failures for one line."""
    failures: list[str] = []
    matches = list(_START_SH_PACKAGE_REFERENCE.finditer(active_line))
    referenced_packages.extend(match.group(1) for match in matches)
    if active_line.count(".wsgi") != len(matches):
        failures.append(
            f"{launcher_path}:{line_number} contains an unresolved or dynamic "
            ".wsgi target"
        )
    for match in matches:
        if match.group(1) != expected_package:
            failures.append(
                f"{launcher_path}:{line_number} references {match.group(1)}; "
                f"expected {expected_package}"
            )
    return failures


def _docker_runtime_directive_failure(
    active_line: str, *, line_number: int, launcher_path: Path
) -> tuple[bool, str | None]:
    """Return (directive present, failure) for one non-continued Dockerfile line."""
    directive_match = re.match(
        r"^\s*(CMD|ENTRYPOINT)\s+(.+?)\s*$",
        active_line,
        re.IGNORECASE,
    )
    if directive_match is None:
        return False, None
    directive = directive_match.group(1).upper()
    payload = directive_match.group(2)
    try:
        command = json.loads(payload)
    except json.JSONDecodeError:
        command = None
    if directive != "CMD" or command != ["./start.sh"]:
        return True, (
            f"{launcher_path}:{line_number} must use the canonical "
            'CMD ["./start.sh"] runtime entrypoint'
        )
    return True, None


def _gunicorn_line_failures(
    active_line: str,
    *,
    line_number: int,
    launcher_path: Path,
    expected_package: str,
) -> tuple[int, list[str]]:
    """Return (invocations, failures) for one start.sh gunicorn line."""
    if launcher_path.name != "start.sh" or not re.search(r"\bgunicorn\b", active_line):
        return 0, []
    tokens = _shell_tokens(launcher_path, line_number, active_line)
    if tokens[-1:] == ["\\"]:
        tokens.pop()
    gunicorn_indices = [
        index for index, token in enumerate(tokens) if token == _GUNICORN_SHELL_WORD
    ]
    failures: list[str] = []
    for index in gunicorn_indices:
        if (
            index + 1 >= len(tokens)
            or re.fullmatch(
                rf"{re.escape(expected_package)}\.wsgi(?::application)?",
                tokens[index + 1],
            )
            is None
        ):
            rendered_target = (
                tokens[index + 1] if index + 1 < len(tokens) else "(missing)"
            )
            failures.append(
                f"{launcher_path}:{line_number} has unresolved or incorrect gunicorn "
                f"target {rendered_target!r}; expected {expected_package}.wsgi:application"
            )
    return len(gunicorn_indices), failures


def _launcher_summary_failures(
    launcher_path: Path,
    launcher_text: str,
    expected_package: str,
    *,
    referenced_packages: list[str],
    gunicorn_invocations: int,
    docker_runtime_directives: int,
) -> list[str]:
    """Return the launcher-level failures the per-line checks cannot see."""
    failures: list[str] = []
    if launcher_path.name == "start.sh" and not referenced_packages:
        failures.append(f"{launcher_path} contains no static .wsgi package reference")
    if launcher_path.name == "start.sh" and gunicorn_invocations != 1:
        failures.append(
            f"{launcher_path} must contain exactly one static gunicorn invocation; "
            f"found {gunicorn_invocations}"
        )
    if launcher_path.name == "Dockerfile" and docker_runtime_directives != 1:
        failures.append(
            f"{launcher_path} must contain exactly one canonical Docker runtime "
            f"CMD directive; found {docker_runtime_directives}"
        )
    if launcher_path.name == "Dockerfile":
        settings_assignment = _dockerfile_final_stage_settings_assignment(
            launcher_path, launcher_text
        )
        expected_settings = f"{expected_package}.settings.production"
        if settings_assignment is None:
            failures.append(
                f"{launcher_path} final stage must define ENV "
                f"DJANGO_SETTINGS_MODULE={expected_settings}"
            )
        elif settings_assignment[1] != expected_settings:
            line_number, actual_settings = settings_assignment
            failures.append(
                f"{launcher_path}:{line_number} final-stage DJANGO_SETTINGS_MODULE "
                f"is {actual_settings!r}; expected {expected_settings!r}"
            )
    return failures


def _launcher_package_mismatch(
    launcher_path: Path,
    launcher_text: str,
    *,
    expected_package: str,
) -> str | None:
    """Return a mismatch when any execution-relevant package target is unresolved."""
    mismatches: list[str] = []
    referenced_packages: list[str] = []
    gunicorn_invocations = 0
    docker_runtime_directives = 0
    docker_continuation = False

    for line_number, line in _launcher_layout_lines(launcher_path, launcher_text):
        active_line = _active_launcher_line(launcher_path, line)
        if not active_line.strip():
            continue
        continued_docker_instruction = docker_continuation
        if launcher_path.name == "Dockerfile":
            docker_continuation = active_line.rstrip().endswith("\\")
        if launcher_path.name == "start.sh":
            mismatches.extend(
                _start_sh_package_line_failures(
                    active_line,
                    line_number=line_number,
                    launcher_path=launcher_path,
                    expected_package=expected_package,
                    referenced_packages=referenced_packages,
                )
            )
        if launcher_path.name == "Dockerfile" and not continued_docker_instruction:
            directive_present, failure = _docker_runtime_directive_failure(
                active_line, line_number=line_number, launcher_path=launcher_path
            )
            if directive_present:
                docker_runtime_directives += 1
            if failure is not None:
                mismatches.append(failure)
        invocation_count, failures = _gunicorn_line_failures(
            active_line,
            line_number=line_number,
            launcher_path=launcher_path,
            expected_package=expected_package,
        )
        gunicorn_invocations += invocation_count
        mismatches.extend(failures)

    mismatches.extend(
        _launcher_summary_failures(
            launcher_path,
            launcher_text,
            expected_package,
            referenced_packages=referenced_packages,
            gunicorn_invocations=gunicorn_invocations,
            docker_runtime_directives=docker_runtime_directives,
        )
    )
    if not mismatches:
        return None
    return "; ".join(mismatches)


def _select_effective_runtime_files(
    report: WebsiteMigrationReport,
) -> tuple[Path, tuple[Path, ...]]:
    """Record provenance and return effective settings and launcher source paths."""
    if report.donor is None or report.recipient is None:
        raise ValueError(
            "Project snapshots are required for runtime compatibility checks."
        )

    report.runtime_provenance = RuntimeFileProvenance(
        settings_production="donor",
        start_sh="recipient",
        dockerfile="recipient",
    )
    return (
        report.donor.package_dir / "settings" / "production.py",
        (
            report.recipient.path / "start.sh",
            report.recipient.path / "Dockerfile",
            report.recipient.path / "predeploy.sh",
        ),
    )


def _record_runtime_compatibility_failure(
    report: WebsiteMigrationReport, detail: str
) -> None:
    """Record one failed runtime-compatibility check and its blocker."""
    _append_check(
        report,
        name="runtime-launcher-settings-compatibility",
        status="failed",
        detail=detail,
    )
    _append_blocker(report, detail)


def _resolve_runtime_command_contract(
    report: WebsiteMigrationReport, settings_path: Path
) -> tuple[dict[str, set[str]], PreFacadeSettingsRewrite | None] | None:
    """Return the facade's command allowlists plus any planned rewrite.

    Returns None after recording the failure when the effective settings do not
    select their database through the facade and no recognized pre-facade
    rewrite applies.
    """
    try:
        return _load_settings_facade_contract(settings_path), None
    except ValueError as exc:
        rewrite = _plan_pre_facade_settings_rewrite(settings_path)
        if rewrite is None:
            _record_runtime_compatibility_failure(report, str(exc))
            return None
        try:
            return _load_known_runtime_commands(), rewrite
        except ValueError as facade_exc:
            _record_runtime_compatibility_failure(report, str(facade_exc))
            return None


def _collect_launcher_command_mismatches(
    report: WebsiteMigrationReport,
    launcher_paths: tuple[Path, ...],
    *,
    known_commands: dict[str, set[str]],
    expected_package: str,
) -> tuple[
    dict[str, set[str]],
    dict[tuple[str, str], list[Path]],
    list[str],
    list[str],
]:
    """Collect launcher command references and every mismatch they carry."""
    referenced_commands: dict[str, set[str]] = {
        "QS_PRIVILEGED_COMMAND": set(),
        "QS_NON_DB_COMMAND": set(),
    }
    command_sources: dict[tuple[str, str], list[Path]] = {}
    package_mismatches: list[str] = []
    launcher_command_mismatches: list[str] = []
    for launcher_path in launcher_paths:
        launcher_text = _render_effective_launcher_text(report, launcher_path)
        launcher_commands = _extract_launcher_runtime_commands(
            launcher_path,
            known_commands=known_commands,
            launcher_text=launcher_text,
        )
        for environment_name, commands in launcher_commands.items():
            referenced_commands[environment_name].update(commands)
            for command in commands:
                command_sources.setdefault((environment_name, command), []).append(
                    launcher_path
                )
                expected_launcher = _RUNTIME_COMMAND_LAUNCHERS[environment_name]
                if launcher_path.name != expected_launcher:
                    launcher_command_mismatches.append(
                        f"{environment_name}={command} appears in {launcher_path}; "
                        f"it is only supported in {expected_launcher}"
                    )
            if launcher_path.name == _RUNTIME_COMMAND_LAUNCHERS[environment_name]:
                for command in sorted(
                    _REQUIRED_RUNTIME_COMMANDS[environment_name] - commands
                ):
                    launcher_command_mismatches.append(
                        f"required {environment_name}={command} invocation is "
                        f"missing from the effective {launcher_path.name}"
                    )
        package_mismatch = _launcher_package_mismatch(
            launcher_path,
            launcher_text,
            expected_package=expected_package,
        )
        if package_mismatch is not None:
            package_mismatches.append(package_mismatch)
    return (
        referenced_commands,
        command_sources,
        launcher_command_mismatches,
        package_mismatches,
    )


def _validate_legacy_env_names(report: WebsiteMigrationReport) -> None:
    """Refuse a donor settings module that still reads a retired env name.

    Runs after the design-layer check, so a pre-Tailwind donor keeps its
    earlier adoption blocker and is not masked by the later rename.
    """
    donor = report.donor
    if report.blockers or donor is None:
        return
    settings_path = donor.package_dir / "settings" / "production.py"
    try:
        settings_text = settings_path.read_text()
    except OSError as exc:
        _record_runtime_compatibility_failure(
            report,
            f"Unable to read effective production settings {settings_path}: {exc}",
        )
        return
    legacy_names = [name for name in _LEGACY_ENV_NAMES if name in settings_text]
    if not legacy_names:
        return
    _record_runtime_compatibility_failure(
        report,
        f"{settings_path} still reads the retired environment names "
        f"{', '.join(legacy_names)}. Adopt the QS_ core, CLI and deploy names "
        "(the sa486-env-var-rename-v3 contract step) and replace the retired "
        "launcher and settings reads (the sa486-launcher-environment-contract "
        "and sa486-generated-settings-environment-contract steps) before "
        "migrating.",
    )


def _is_serving_gate(node: ast.expr) -> bool:
    """Return whether *node* calls the generated serving probe."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "process_serves_requests"
        and not node.args
        and not node.keywords
    )


def _is_database_url_literal(node: ast.expr) -> bool:
    """Return whether *node* is the literal DATABASE_URL key."""
    return isinstance(node, ast.Constant) and node.value == "DATABASE_URL"


def _config_database_url_key(node: ast.Call) -> bool:
    """Return whether a config call names DATABASE_URL by position or option."""
    if node.args and _is_database_url_literal(node.args[0]):
        return True
    return any(
        keyword.arg == "option" and _is_database_url_literal(keyword.value)
        for keyword in node.keywords
    )


def _is_config_database_url_call(node: ast.Call) -> bool:
    """Return whether *node* reads DATABASE_URL through python-decouple."""
    return (
        isinstance(node.func, ast.Name)
        and node.func.id == "config"
        and _config_database_url_key(node)
    )


def _dotted_name(node: ast.expr) -> str | None:
    """Return a plain dotted attribute chain, if static."""
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    parts.append(current.id)
    return ".".join(reversed(parts))


def _is_database_url_environment_read(node: ast.expr) -> bool:
    """Return whether *node* reads DATABASE_URL from the process environment."""
    if isinstance(node, ast.Subscript):
        return _dotted_name(node.value) == "os.environ" and _is_database_url_literal(
            node.slice
        )
    if not isinstance(node, ast.Call) or not node.args:
        return False
    if not _is_database_url_literal(node.args[0]):
        return False
    if isinstance(node.func, ast.Name):
        return node.func.id == "getenv"
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and _dotted_name(node.func.value) == "os.environ"
    )


def _is_database_url_read(node: ast.expr) -> bool:
    """Return whether *node* performs a direct DATABASE_URL lookup."""
    if isinstance(node, ast.Call):
        return _is_config_database_url_call(node) or _is_database_url_environment_read(
            node
        )
    if isinstance(node, ast.Subscript):
        return _is_database_url_environment_read(node)
    return False


def _is_serving_gated_database_url_read(node: ast.IfExp) -> bool:
    """Return whether *node* is the canonical serving-gated read."""
    return (
        isinstance(node.body, ast.Constant)
        and node.body.value is None
        and _is_serving_gate(node.test)
        and _is_database_url_read(node.orelse)
    )


def _direct_database_url_read_lines(text: str) -> list[int] | None:
    """Return direct DATABASE_URL reads outside the canonical serving gate.

    ``None`` means the settings could not be parsed; the caller refuses.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    nodes = list(ast.walk(tree))
    allowed = {
        id(node.orelse)
        for node in nodes
        if isinstance(node, ast.IfExp) and _is_serving_gated_database_url_read(node)
    }
    return sorted(
        node.lineno
        for node in nodes
        if _is_database_url_read(node) and id(node) not in allowed
    )


def _validate_package_owned_env_reads(report: WebsiteMigrationReport) -> None:
    """Refuse a donor whose effective production settings lack SA486's reads.

    A fresh-first recipient records the current adoption ids, so the
    production settings it receives must carry every package-owned runtime-env
    predicate the SA486 steps check.  A pre-facade file's planned rewrite is
    checked instead of its current bytes; a facade-shaped file that still reads
    literals is refused.  The refusal happens before any mutation.
    """
    from .settings_facade import _plan_pre_facade_settings_rewrite

    donor = report.donor
    if report.blockers or donor is None:
        return
    settings_path = donor.package_dir / "settings" / "production.py"
    try:
        settings_text = settings_path.read_text()
    except OSError as exc:
        _record_runtime_compatibility_failure(
            report,
            f"Unable to read effective production settings {settings_path}: {exc}",
        )
        return
    rewrite = _plan_pre_facade_settings_rewrite(settings_path)
    effective_text = rewrite.rewritten_text if rewrite is not None else settings_text
    missing = [
        marker
        for marker in (
            "runtime_database_url(config)",
            "privileged_command()",
            "non_db_command()",
            "bypass_rls_enabled()",
            "allow_local_media(config)",
            'database_url = None if process_serves_requests() else config("DATABASE_URL", default=None)',
        )
        if marker not in effective_text
    ]
    if not missing:
        direct_reads = _direct_database_url_read_lines(effective_text)
        if direct_reads is None:
            _record_runtime_compatibility_failure(
                report,
                f"Unable to parse the effective production settings {settings_path} "
                "for the serving-read check.",
            )
            return
        if direct_reads:
            _record_runtime_compatibility_failure(
                report,
                f"{settings_path} performs a direct DATABASE_URL lookup at line(s) "
                f"{', '.join(str(line) for line in direct_reads)} outside the "
                "serving-gated selection. Adopt the "
                "sa486-runtime-database-selection-v2 step before migrating.",
            )
        return
    _record_runtime_compatibility_failure(
        report,
        f"{settings_path} does not carry the package-owned runtime-env reads "
        f"({', '.join(missing)}). Adopt the "
        "sa486-generated-settings-environment-contract step (and the "
        "sa486-launcher-environment-contract step for the launchers) before "
        "migrating; this preflight does not merge the current settings shape "
        "into an adopted file.",
    )


def _validate_runtime_compatibility(report: WebsiteMigrationReport) -> None:
    """Fail closed when effective launchers invoke unsupported command modes."""
    donor = report.donor
    recipient = report.recipient
    if report.blockers or donor is None or recipient is None:
        return

    settings_path, launcher_paths = _select_effective_runtime_files(report)
    resolved = _resolve_runtime_command_contract(report, settings_path)
    if resolved is None:
        return
    known_commands, pre_facade_rewrite = resolved

    try:
        (
            referenced_commands,
            command_sources,
            launcher_command_mismatches,
            package_mismatches,
        ) = _collect_launcher_command_mismatches(
            report,
            launcher_paths,
            known_commands=known_commands,
            expected_package=donor.identity.package,
        )
    except ValueError as exc:
        _record_runtime_compatibility_failure(report, str(exc))
        return

    unsupported: list[str] = []
    for environment_name, commands in referenced_commands.items():
        for command in sorted(commands - known_commands[environment_name]):
            sources = ", ".join(
                str(path) for path in command_sources[(environment_name, command)]
            )
            unsupported.append(
                f"{environment_name}={command} in {sources} is not allowed by {settings_path}"
            )

    if unsupported or launcher_command_mismatches or package_mismatches:
        mismatches = [*unsupported, *launcher_command_mismatches, *package_mismatches]
        _record_runtime_compatibility_failure(
            report,
            "Effective runtime launcher/settings mismatch: " + "; ".join(mismatches),
        )
        return

    detail_parts = []
    for environment_name in (
        "QS_PRIVILEGED_COMMAND",
        "QS_NON_DB_COMMAND",
    ):
        rendered = ", ".join(sorted(referenced_commands[environment_name])) or "(none)"
        detail_parts.append(f"{environment_name}: {rendered}")
    rewrite_note = ""
    if pre_facade_rewrite is not None:
        carried = ", ".join(pre_facade_rewrite.carried_settings) or "(none)"
        rewrite_note = (
            f" The migration rewrites the donor's pre-facade database selection "
            f"(lines {pre_facade_rewrite.contract_lines[0]}-{pre_facade_rewrite.contract_lines[1]}) "
            f"through the QuickScale runtime settings facade and carries these donor "
            f"settings unchanged: {carried}."
        )
    _append_check(
        report,
        name="runtime-launcher-settings-compatibility",
        status="passed",
        detail=(
            f"Effective launchers are compatible with {settings_path}: "
            + "; ".join(detail_parts)
            + rewrite_note
        ),
    )
