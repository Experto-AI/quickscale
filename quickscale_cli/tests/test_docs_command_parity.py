"""Current docs name only commands and options the shipped CLI declares.

A fenced example that runs ``quickscale`` (bare or through ``poetry run``) or
``manage.py`` is an operator claim, not prose. This check walks the Click command
tree in ``quickscale_cli.main`` for every ``quickscale`` span and resolves every
``manage.py`` span against Django's installed management commands plus the
shipped module commands. A bare ``<placeholder>`` stands for a caller-supplied
value and is accepted; a placeholder where a command group's child would go is
accepted without checking that unknown child's options.

Planning drafts, release notes and audit snapshots are excluded: they may name
planned or retired surfaces and are not claims about the shipped command tree.

Tracked module guides are operator recipes too, inline spans included. In a
module guide, a ``plan`` span binds its module name as the single positional
beside the ``--add`` flag (bare ``--add`` is the picker), a ``manage.py
migrate`` span carries the schema-role launcher pair, a manual URL example
never mounts the orgs URLconf at the root, and a manual ``INSTALLED_APPS``
recipe names every app its module manifest requires.
"""

from __future__ import annotations

import importlib.util
import pkgutil
import re
import shlex
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path

import click
import django.contrib
import django.core.management.commands
import yaml

from quickscale_cli.main import cli

ROOT = Path(__file__).resolve().parents[2]

#: Documentation that states current behavior. Planning, historical release and
#: audit material may quote future or retired commands and stays out of the
#: contract this check enforces.
_NON_CURRENT_PREFIXES = ("docs/others/", "docs/planning/", "docs/releases/")
_FENCE = re.compile(r"^\s*(```+|~~~+)")
_SHELL_PROMPT = re.compile(r"^[$>]\s*")
_PLACEHOLDER = re.compile(r"^<[^<>]+>$")
_CONTRIB_COMMANDS = "management.commands"


def _tracked_docs() -> list[Path]:
    """Return the tracked Markdown docs whose examples claim current behavior."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", "docs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(
        ROOT / name
        for name in listing.split("\0")
        if name.endswith(".md") and not name.startswith(_NON_CURRENT_PREFIXES)
    )


def _fenced_commands(text: str) -> list[tuple[int, str]]:
    """Return the shell commands of every fenced block, with their start line."""
    commands: list[tuple[int, str]] = []
    in_fence = False
    pending = ""
    pending_line = 0
    for number, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            pending = ""
            continue
        if not in_fence:
            continue
        stripped = _SHELL_PROMPT.sub("", line.strip())
        if pending:
            stripped = f"{pending} {stripped}"
        else:
            pending_line = number
        if stripped.endswith("\\"):
            pending = stripped[:-1].rstrip()
            continue
        pending = ""
        if stripped and not stripped.startswith("#"):
            commands.append((pending_line, stripped))
    return commands


def _tokens(command: str) -> list[str]:
    """Split one shell line into words, dropping shell comments."""
    try:
        return shlex.split(command, comments=True)
    except ValueError:
        return []


def _cli_tree() -> dict[tuple[str, ...], click.Command]:
    """Return every command in the CLI tree by its command path."""

    def walk(
        command: click.Command, path: tuple[str, ...] = ()
    ) -> Iterator[tuple[tuple[str, ...], click.Command]]:
        yield path, command
        if isinstance(command, click.Group):
            for name, child in command.commands.items():
                yield from walk(child, path + (name,))

    return dict(walk(cli))


def _declared_options(command: click.Command) -> set[str]:
    """Return the option spellings a command declares, plus its help option."""
    options = {"--help"}
    for param in command.params:
        options.update(getattr(param, "opts", []))
        options.update(getattr(param, "secondary_opts", []))
    return options


def _management_commands() -> set[str]:
    """Return Django's installed management commands plus the shipped modules'."""
    commands = {
        info.name
        for info in pkgutil.iter_modules(django.core.management.commands.__path__)
        if not info.name.startswith("_")
    }
    for contrib in pkgutil.iter_modules(django.contrib.__path__):
        package = f"django.contrib.{contrib.name}.{_CONTRIB_COMMANDS}"
        try:
            spec = importlib.util.find_spec(package)
        except ImportError, ModuleNotFoundError:
            continue
        if spec and spec.submodule_search_locations:
            commands.update(
                info.name
                for info in pkgutil.iter_modules(spec.submodule_search_locations)
                if not info.name.startswith("_")
            )
    module_commands = (ROOT / "quickscale_modules").glob(
        "*/src/quickscale_modules_*/management/commands/*.py"
    )
    commands.update(
        command.stem
        for command in module_commands
        if command.stem != "__init__" and not command.stem.startswith("_")
    )
    return commands


def _cli_violations(
    tokens: list[str], tree: Mapping[tuple[str, ...], click.Command]
) -> list[str]:
    """Return the undeclared command paths and options in one ``quickscale`` span."""
    path: tuple[str, ...] = ()
    command = tree[path]
    index = 1
    while index < len(tokens):
        name = tokens[index]
        if name.startswith("-"):
            break
        if _PLACEHOLDER.match(name):
            if isinstance(command, click.Group):
                # A placeholder can name any child of this group; its options
                # cannot be checked without knowing the command.
                return []
            index += 1
            continue
        if isinstance(command, click.Group):
            if name not in command.commands:
                return [f"undeclared command 'quickscale {' '.join(path + (name,))}'"]
            path += (name,)
            command = command.commands[name]
            index += 1
            continue
        # A bare token after a leaf command is a positional argument.
        index += 1
    if path == ("manage",):
        # ``quickscale manage`` forwards its arguments to Django.
        return []
    options = _declared_options(command)
    violations: list[str] = []
    for token in tokens[index:]:
        if token in {"\\", "--help"} or not token.startswith("-") or token == "-":
            continue
        option = token.split("=", 1)[0]
        if option not in options:
            violations.append(
                f"undeclared option '{option}' for 'quickscale {' '.join(path)}'"
            )
    return violations


def _manage_violations(tokens: list[str], commands: set[str]) -> list[str]:
    """Return an undeclared Django management command in one ``manage.py`` span."""
    try:
        index = tokens.index("manage.py")
    except ValueError:
        return []
    if index + 1 >= len(tokens):
        return []
    name = tokens[index + 1]
    if name.startswith(("-", "<")) or name in commands:
        return []
    return [f"undeclared management command '{name}'"]


def _cli_tokens(tokens: list[str]) -> list[str] | None:
    """Return the tokens from ``quickscale`` onward, dropping a Poetry wrapper."""
    if tokens[:1] == ["quickscale"]:
        return tokens
    if tokens[:3] == ["poetry", "run", "quickscale"]:
        return tokens[2:]
    return None


def _violations(
    command: str,
    tree: Mapping[tuple[str, ...], click.Command] | None = None,
    commands: set[str] | None = None,
) -> list[str]:
    """Return every command-parity violation in one fenced shell line."""
    tokens = _tokens(command)
    if not tokens:
        return []
    cli_tokens = _cli_tokens(tokens)
    if cli_tokens is not None:
        return _cli_violations(cli_tokens, tree if tree is not None else _cli_tree())
    if "manage.py" in tokens:
        return _manage_violations(
            tokens, commands if commands is not None else _management_commands()
        )
    return []


def _tracked_module_readmes() -> list[Path]:
    """Return the tracked shipped module guides."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", "quickscale_modules"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(
        ROOT / name
        for name in listing.split("\0")
        if name.startswith("quickscale_modules/")
        and name.endswith("/README.md")
        and len(name.split("/")) == 3
    )


def _recipe_spans(text: str) -> list[tuple[int, str]]:
    """Return fenced commands and inline code spans, with their start lines."""
    masked_lines: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            masked_lines.append("")
            continue
        masked_lines.append("" if in_fence else line)
    masked = "\n".join(masked_lines)
    spans = _fenced_commands(text)
    for match in re.finditer(r"`([^`]+)`", masked, re.DOTALL):
        span = " ".join(match.group(1).split())
        if span:
            spans.append((masked.count("\n", 0, match.start()) + 1, span))
    return sorted(set(spans))


def _available_module_slugs() -> set[str]:
    """Return the shipped module slugs from the maintainer-side manifests."""
    return {
        manifest.parent.name
        for manifest in (ROOT / "quickscale_modules").glob("*/module.yml")
    }


def _required_modules(slug: str) -> list[str]:
    """Return one module manifest's declared prerequisite slugs."""
    manifest = ROOT / "quickscale_modules" / slug / "module.yml"
    declared = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    return list(declared.get("required_modules") or [])


def _plan_binding_violations(
    tokens: list[str],
    slugs: set[str],
    tree: Mapping[tuple[str, ...], click.Command],
) -> list[str]:
    """Return slug-binding violations in one ``quickscale plan`` span.

    ``--add`` is a flag: its module name is the command's one positional, and
    omitting the positional opens the picker. A project slug beside ``--add``
    therefore names a nonexistent module instead of the project.
    """
    command = tree.get(("plan",))
    if command is None:
        return []
    value_options = {
        spelling
        for param in command.params
        if isinstance(param, click.Option) and not param.is_flag
        for spelling in (
            *getattr(param, "opts", []),
            *getattr(param, "secondary_opts", []),
        )
    }
    positionals: list[str] = []
    seen: set[str] = set()
    index = 2
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            positionals.extend(tokens[index + 1 :])
            break
        if token.startswith("--add="):
            return [
                "'quickscale plan --add=<module>' is invalid: --add is a flag "
                "and the module name is its one positional"
            ]
        if token in value_options:
            seen.add(token)
            index += 2
            continue
        if token.startswith("-") and token != "-":
            seen.add(token.split("=", 1)[0])
            index += 1
            continue
        positionals.append(token)
        index += 1
    violations: list[str] = []
    if "--add" in seen and "--reconfigure" in seen:
        violations.append(
            "'quickscale plan --add --reconfigure' is invalid: "
            "pass exactly one of --add or --reconfigure"
        )
    if "--add" in seen:
        if len(positionals) > 1:
            violations.append(
                f"unexpected extra positional '{positionals[1]}' for "
                "'quickscale plan --add': --add takes one module positional "
                "or none for the picker"
            )
        elif positionals:
            name = positionals[0]
            if not _PLACEHOLDER.match(name) and name.lower() not in slugs:
                violations.append(
                    f"unknown module slug '{name}' for 'quickscale plan --add': "
                    "not a discovered module"
                )
    elif "--reconfigure" in seen:
        if positionals:
            violations.append(
                f"positional '{positionals[0]}' conflicts with "
                "'quickscale plan --reconfigure': run inside the existing project"
            )
    elif len(positionals) > 1:
        violations.append(
            f"unexpected extra positional '{positionals[1]}' for "
            "'quickscale plan': the new-project wizard takes one project slug"
        )
    return violations


def _migrate_violations(span: str) -> list[str]:
    """Return a bare ``manage.py migrate`` span lacking the schema-role pair."""
    tokens = _tokens(span)
    if not tokens or "manage.py" not in tokens:
        return []
    index = tokens.index("manage.py")
    if index + 1 >= len(tokens) or tokens[index + 1] != "migrate":
        return []
    privileged = re.search(r"QS_PRIVILEGED_COMMAND=migrate", span) and re.search(
        r"QS_RUNTIME_DB_URL=(?:\"\"|''|(?=\s|$))", span
    )
    if privileged:
        return []
    return [
        "'manage.py migrate' without the schema-role launcher "
        "('QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL=\"\"')"
    ]


def _orgs_root_mount_violations(text: str) -> list[str]:
    """Return root mounts of the orgs URLconf in manual URL examples."""
    pattern = re.compile(
        r"path\(\s*['\"]\s*['\"]\s*,\s*include\("
        r"\s*['\"]quickscale_modules_orgs\.urls['\"]"
    )
    violations: list[str] = []
    for match in pattern.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        violations.append(
            f"{line}: orgs URLconf mounted at the root shadows the project "
            "home route; mount it at 'orgs/'"
        )
    return violations


def _baseline_segment(paragraph: str) -> str:
    """Return the paragraph up to its post-baseline additions boundary.

    The segment ends where the recipe starts adding its own apps, so a later
    module's complete-wiring clause cannot satisfy the baseline check (and
    the baseline clause cannot satisfy a later module's check).
    """
    baseline_at = paragraph.lower().find("orgs baseline")
    if baseline_at == -1:
        return ""
    tail = paragraph[baseline_at:]
    end = len(paragraph)
    for boundary in ("then adds", "on top of that baseline"):
        at = tail.lower().find(boundary)
        if at > 0:
            end = min(end, baseline_at + at)
    return paragraph[:end]


def _states_complete_baseline(paragraph: str) -> bool:
    """Return whether a manual recipe paragraph states the complete orgs baseline."""
    segment = _baseline_segment(paragraph)
    lowered = segment.lower()
    if "baseline" not in lowered:
        return False
    if "complete" not in lowered or "wiring" not in lowered or "apply" not in lowered:
        return False
    if "MODULE_SETTINGS_SCHEMA" not in segment or "QS_ORGS_" not in segment:
        return False
    if "QS_NOTIFICATIONS_WEBHOOK_SECRET" not in segment:
        return False
    for required_slug in ("auth", "notifications"):
        apps = (f"quickscale_modules_{required_slug}", f"quickscale_{required_slug}")
        if not any(re.search(rf"\b{re.escape(app)}\b", segment) for app in apps):
            return False
    return True


def _prerequisite_violations(text: str, required: list[str]) -> list[str]:
    """Return prerequisites a manual ``INSTALLED_APPS`` recipe omits."""
    violations: list[str] = []
    for match in re.finditer(r"A manual installation", text):
        end = text.find("\n\n", match.start())
        paragraph = text[match.start() : end if end != -1 else len(text)]
        if "INSTALLED_APPS" not in paragraph:
            continue
        paragraph = " ".join(paragraph.split())
        for slug in required:
            apps = (f"quickscale_modules_{slug}", f"quickscale_{slug}")
            if not any(re.search(rf"\b{re.escape(app)}\b", paragraph) for app in apps):
                violations.append(
                    f"manual installation omits required module '{slug}': "
                    f"name 'quickscale_modules_{slug}' in the INSTALLED_APPS recipe"
                )
            elif slug == "orgs" and not _states_complete_baseline(paragraph):
                violations.append(
                    "manual installation does not state the complete orgs baseline "
                    "(complete wiring quickscale apply writes, required auth and "
                    "notifications apps, MODULE_SETTINGS_SCHEMA, declared QS_ORGS_* "
                    "settings, projected webhook secret)"
                )
        for slug in required:
            if slug in {"orgs", "auth", "notifications"}:
                continue
            remainder = paragraph[len(_baseline_segment(paragraph)) :]
            lowered = remainder.lower()
            if (
                "complete" not in lowered
                or "wiring" not in lowered
                or "apply" not in lowered
                or slug not in lowered
            ):
                violations.append(
                    f"manual installation omits the complete apply wiring for '{slug}' "
                    "(schema entries plus every declared and projected setting)"
                )
    return violations


def test_current_docs_name_declared_commands() -> None:
    """Every current doc example passes the shipped command surfaces."""
    tree = _cli_tree()
    commands = _management_commands()
    violations: list[str] = []
    for path in _tracked_docs():
        for line, command in _fenced_commands(path.read_text(encoding="utf-8")):
            for violation in _violations(command, tree, commands):
                violations.append(
                    f"{path.relative_to(ROOT)}:{line}: {violation} ({command})"
                )
    assert not violations, "\n".join(violations)


def test_user_manual_examples_name_declared_commands() -> None:
    """The manual's worked examples are executable against the shipped CLI."""
    manual = ROOT / "docs/technical/user_manual.md"
    tree = _cli_tree()
    commands = _management_commands()
    violations = [
        f"{line}: {violation} ({command})"
        for line, command in _fenced_commands(manual.read_text(encoding="utf-8"))
        for violation in _violations(command, tree, commands)
    ]
    assert not violations, "\n".join(violations)


def test_stale_plan_flag_is_rejected() -> None:
    """The removed ``--overwrite`` example fails the parity check."""
    assert _violations("quickscale plan myapp --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale plan'"
    ]


def test_stale_backup_command_is_rejected() -> None:
    """Bare backups command names fail; the shipped names carry the module prefix."""
    assert _violations("poetry run python manage.py backups_create") == [
        "undeclared management command 'backups_create'"
    ]
    assert _violations("poetry run python manage.py backups_restore 12") == [
        "undeclared management command 'backups_restore'"
    ]


def test_undeclared_cli_command_is_rejected() -> None:
    """An unsupported top-level or group command fails the parity check."""
    assert _violations("quickscale eject blog") == [
        "undeclared command 'quickscale eject'"
    ]
    assert _violations("quickscale dr caputre") == [
        "undeclared command 'quickscale dr caputre'"
    ]


def test_poetry_wrapper_is_still_a_command_claim() -> None:
    """A ``poetry run`` prefix does not bypass the parity check."""
    assert _violations("poetry run quickscale plan testproject --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale plan'"
    ]
    assert _violations("poetry run quickscale --version") == []


def test_placeholder_does_not_hide_a_literal_flag() -> None:
    """A positional placeholder keeps its adjacent literal options checked."""
    assert _violations("quickscale remove <module> --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale remove'"
    ]


def test_declared_examples_and_placeholders_pass() -> None:
    """Real examples and angle-bracket placeholders are accepted."""
    examples = (
        "quickscale plan myapp --output ./configs/myapp.yml",
        "quickscale plan <project_slug> --package <python_package>",
        "quickscale dr capture --route <label> --source-service <service>",
        "quickscale dr execute --route <label> --snapshot-id <snapshot_id> --database",
        "quickscale remove <module> --force",
        "quickscale --help",
        "quickscale manage <cmd>",
        "poetry run quickscale plan myapp",
        "poetry run python manage.py migrate",
        "poetry run python manage.py quickscale_backups_restore 12 --dry-run",
        "railway ssh --service myapp python manage.py createsuperuser",
    )
    for example in examples:
        assert _violations(example) == [], example


def test_module_guides_name_supported_recipes() -> None:
    """Every module guide recipe binds, migrates, mounts, and prerequisites."""

    def plan_violations(span: str, slugs: set[str]) -> list[str]:
        tokens = _tokens(span)
        cli_tokens = _cli_tokens(tokens) if tokens else None
        if cli_tokens is None or len(cli_tokens) < 2 or cli_tokens[1] != "plan":
            return []
        return _plan_binding_violations(cli_tokens, slugs, _cli_tree())

    tree = _cli_tree()
    commands = _management_commands()
    slugs = _available_module_slugs()
    violations: list[str] = []
    for path in _tracked_module_readmes():
        text = path.read_text(encoding="utf-8")
        relative = path.relative_to(ROOT)
        for line, span in _recipe_spans(text):
            found = _violations(span, tree, commands)
            found += plan_violations(span, slugs)
            found += _migrate_violations(span)
            violations.extend(f"{relative}:{line}: {item} ({span})" for item in found)
        violations.extend(
            f"{relative}:{item}" for item in _orgs_root_mount_violations(text)
        )
        violations.extend(
            f"{relative}: {item}"
            for item in _prerequisite_violations(
                text, _required_modules(path.parent.name)
            )
        )
    assert not violations, "\n".join(violations)


def test_module_guides_document_install_and_migration_recipes() -> None:
    """The guides at risk name a supported install and a scoped remedy."""

    def guide(slug: str) -> str:
        return (ROOT / "quickscale_modules" / slug / "README.md").read_text(
            encoding="utf-8"
        )

    for slug in ("auth", "blog", "listings", "crm"):
        assert f"quickscale plan --add {slug}" in guide(slug), slug
        assert "`quickscale plan --add` opens the picker" in guide(slug), slug
    forms = guide("forms")
    assert "quickscale plan --add --configure-modules" in forms
    assert "Select `forms` at the picker" in forms
    assert 'path("orgs/", include("quickscale_modules_orgs.urls"))' in guide("auth")
    assert 'path("", home_view, name="home")' in guide("auth")
    launcher = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate'
    )
    assert f"{launcher} quickscale_auth" in guide("auth")
    assert f"{launcher} quickscale_blog" in guide("blog")
    for slug in ("blog", "listings"):
        text = guide(slug)
        assert '"quickscale_orgs_invite": QS_ORGS_INVITE_RATE_LIMIT' in text, slug
        assert (
            '"quickscale_orgs_invite_organization": QS_ORGS_INVITE_RATE_LIMIT' in text
        ), slug

    def manual_paragraph(slug: str) -> str:
        text = guide(slug)
        for match in re.finditer(r"A manual installation", text):
            end = text.find("\n\n", match.start())
            paragraph = text[match.start() : end if end != -1 else len(text)]
            if "INSTALLED_APPS" in paragraph:
                return paragraph
        raise AssertionError(f"no manual installation recipe in {slug} guide")

    for slug, label in (("blog", "quickscale_blog"), ("crm", "quickscale_crm")):
        paragraph = " ".join(manual_paragraph(slug).split())
        assert launcher in paragraph, slug
        assert f"{launcher} {label}" not in paragraph, slug


def test_plan_slug_forms_are_rejected_and_supported_forms_pass() -> None:
    """Only the named positional, the bare picker, and the wizard slug bind."""

    def binding(span: str) -> list[str]:
        tokens = _tokens(span)
        assert tokens is not None
        cli_tokens = _cli_tokens(tokens)
        assert cli_tokens is not None
        return _plan_binding_violations(cli_tokens, {"auth", "blog"}, _cli_tree())

    assert binding("quickscale plan myapp --add auth") == [
        "unexpected extra positional 'auth' for 'quickscale plan --add': "
        "--add takes one module positional or none for the picker"
    ]
    assert binding("quickscale plan --add=auth") == [
        "'quickscale plan --add=<module>' is invalid: --add is a flag "
        "and the module name is its one positional"
    ]
    assert binding("quickscale plan --add teams") == [
        "unknown module slug 'teams' for 'quickscale plan --add': "
        "not a discovered module"
    ]
    for accepted in (
        "quickscale plan --add auth",
        "quickscale plan --add",
        "quickscale plan --add --configure-modules",
        "quickscale plan myapp",
        "quickscale plan myapp --configure-modules",
        "quickscale plan --reconfigure",
        "quickscale plan --add <module>",
        "quickscale plan <project_slug>",
    ):
        assert binding(accepted) == [], accepted


def test_bare_migrate_is_rejected_and_launcher_forms_pass() -> None:
    """A split-role migrate span must carry the schema-role launcher pair."""
    assert _migrate_violations("python manage.py migrate") == [
        "'manage.py migrate' without the schema-role launcher "
        "('QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL=\"\"')"
    ]
    assert _migrate_violations("python manage.py migrate quickscale_auth") == [
        "'manage.py migrate' without the schema-role launcher "
        "('QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL=\"\"')"
    ]
    launcher = (
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL="" python manage.py migrate'
    )
    for accepted in (
        launcher,
        f"{launcher} quickscale_blog",
        "docker compose exec -e QS_PRIVILEGED_COMMAND=migrate "
        "-e QS_RUNTIME_DB_URL= backend python manage.py migrate quickscale_auth",
        "python manage.py collectstatic",
        "quickscale apply",
    ):
        assert _migrate_violations(accepted) == [], accepted


def test_root_orgs_mount_is_rejected_and_prefixed_mount_passes() -> None:
    """Manual URL examples leave the site root to the project home route."""
    root_mount = 'path("", include("quickscale_modules_orgs.urls"))'
    assert _orgs_root_mount_violations(root_mount) == [
        "1: orgs URLconf mounted at the root shadows the project home route; "
        "mount it at 'orgs/'"
    ]
    for accepted in (
        'path("orgs/", include("quickscale_modules_orgs.urls"))',
        'path("", include("quickscale_ui.urls"))',
    ):
        assert _orgs_root_mount_violations(accepted) == [], accepted


def test_manual_recipe_omitting_a_required_app_is_rejected() -> None:
    """A manual app list names each direct prerequisite app or label."""
    omitted = (
        "A manual installation adds `quickscale_modules_crm` to "
        "`INSTALLED_APPS` and runs the migrations."
    )
    assert _prerequisite_violations(omitted, ["orgs"]) == [
        "manual installation omits required module 'orgs': "
        "name 'quickscale_modules_orgs' in the INSTALLED_APPS recipe"
    ]
    incomplete_message = (
        "manual installation does not state the complete orgs baseline "
        "(complete wiring quickscale apply writes, required auth and "
        "notifications apps, MODULE_SETTINGS_SCHEMA, declared QS_ORGS_* "
        "settings, projected webhook secret)"
    )
    unconfigured = (
        "A manual installation adds `quickscale_modules_orgs` to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(unconfigured, ["orgs"]) == [incomplete_message]
    incomplete = (
        "A manual installation requires the configured orgs baseline: the "
        "`quickscale_modules_orgs` app with its middleware, its `QS_ORGS_MODE` "
        "setting and its `orgs/` mount, added to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(incomplete, ["orgs"]) == [incomplete_message]
    named = (
        "A manual installation requires the configured orgs baseline "
        "(`quickscale_modules_orgs` with the `quickscale_modules_auth` and "
        "`quickscale_modules_notifications` apps it requires, installed with the "
        "complete wiring `quickscale apply` writes — `MODULE_SETTINGS_SCHEMA`, "
        "every declared `QS_ORGS_*` setting and the "
        "projected `QS_NOTIFICATIONS_WEBHOOK_SECRET`), then adds "
        "`quickscale_modules_crm` to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(named, ["orgs"]) == []
    labelled = (
        "A manual installation requires the configured orgs baseline "
        "(`quickscale_orgs` with `quickscale_auth` and `quickscale_notifications`, "
        "installed with the complete wiring `quickscale apply` writes — "
        "`MODULE_SETTINGS_SCHEMA`, every declared `QS_ORGS_*` setting and the "
        "projected `QS_NOTIFICATIONS_WEBHOOK_SECRET`) and adds "
        "`quickscale_modules_crm` to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(labelled, ["orgs"]) == []
    finite_baseline = (
        "A manual installation requires the configured orgs baseline "
        "(`quickscale_modules_orgs` with the `quickscale_modules_auth` and "
        "`quickscale_modules_notifications` apps it requires, installed with "
        "settings limited to `MODULE_SETTINGS_SCHEMA`, every declared `QS_ORGS_*` "
        "setting and the projected `QS_NOTIFICATIONS_WEBHOOK_SECRET`). On top of "
        "that baseline it adds `quickscale_modules_analytics`, extends "
        "`MODULE_SETTINGS_SCHEMA` with the analytics entries and completes the "
        "wiring `quickscale apply` writes for analytics, to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(finite_baseline, ["orgs", "analytics"]) == [
        incomplete_message
    ]
    declared_only = (
        "A manual installation requires the configured orgs baseline "
        "(`quickscale_modules_orgs` with the `quickscale_modules_auth` and "
        "`quickscale_modules_notifications` apps it requires, installed with the "
        "complete wiring `quickscale apply` writes — `MODULE_SETTINGS_SCHEMA`, "
        "every declared `QS_ORGS_*` setting and the projected "
        "`QS_NOTIFICATIONS_WEBHOOK_SECRET`). On top of that baseline it adds "
        "`quickscale_modules_analytics` and sets the declared `QS_ANALYTICS_*` "
        "settings, to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(declared_only, ["orgs", "analytics"]) == [
        "manual installation omits the complete apply wiring for 'analytics' "
        "(schema entries plus every declared and projected setting)"
    ]
    complete_downstream = (
        "A manual installation requires the configured orgs baseline "
        "(`quickscale_modules_orgs` with the `quickscale_modules_auth` and "
        "`quickscale_modules_notifications` apps it requires, installed with the "
        "complete wiring `quickscale apply` writes — `MODULE_SETTINGS_SCHEMA`, "
        "every declared `QS_ORGS_*` setting and the projected "
        "`QS_NOTIFICATIONS_WEBHOOK_SECRET`). On top of that baseline it adds "
        "`quickscale_modules_analytics`, extends `MODULE_SETTINGS_SCHEMA` with "
        "the analytics entries and completes the wiring `quickscale apply` "
        "writes for analytics, to `INSTALLED_APPS`."
    )
    assert _prerequisite_violations(complete_downstream, ["orgs", "analytics"]) == []
