"""Sealed-delivery failure filtering and installed-tree proof.

A caller that proved a module's final installed tree equal to its
sealed tree filters that module's adopted content failures through
``without_sealed_delivery_failures`` at the boundary that ran the
proof; every other reader keeps verifying the declared witness.

The proof itself is journal-independent: ``compare_sealed_module_trees``
decides, from a ``ModuleState`` receipt alone, whether an installed
tree is the sealed delivery apart from the closed enumerated pin
forms in ``SEALED_MODULE_MANAGED_EXCEPTIONS``.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from quickscale_core.contracts._adoption_contains import ContentCheckResult
from quickscale_core.generator.runtime_pins import (
    LOCKSTEP_DISTRIBUTIONS,
    _lockstep_pin,
)
from quickscale_core.manifest import ProjectContractStep, parse_version_tuple


def without_sealed_delivery_failures(
    failures: Iterable[ContentCheckResult],
    proven_modules: Iterable[str],
    *,
    steps: Iterable[ProjectContractStep] = (),
) -> tuple[ContentCheckResult, ...]:
    """Drop failures a sealed-delivery proof already settled.

    A failure under ``modules/<name>/`` for a module whose final installed
    tree the caller proved equal to its sealed tree is delivery evidence,
    not a stale-copy witness: an upstream helper rename inside that tree
    must not keep the step outstanding at the boundary that ran the
    proof.  Failures outside a proven module — host actions in
    project-owned files, other modules, pin and package proofs — stay
    exactly as they were, so the proof never settles more than the module
    delivery it compared.  Callers use this only where a proof was
    computed for the current run; the journal-independent proof may run
    outside update finalization, but no reader settles a failure without
    running it. Structured evidence keeps its own reading, including the
    sealed-installation provider's version floor.
    """
    prefixes = tuple(f"modules/{name}/" for name in proven_modules)
    if not prefixes:
        return tuple(failures)
    structured = {step.id for step in steps if step.structured_evidence}
    return tuple(
        failure
        for failure in failures
        if failure.step_id in structured
        or not any(failure.path.startswith(prefix) for prefix in prefixes)
    )


#: Closed enumerated managed exceptions a sealed-module tree comparison
#: accepts.  The forms are data, shared by the writers that repin an
#: installed module and the reader that proves it, and the list never
#: grows by a journal-only shape:
#:
#: - ``lockstep_pin``: a ``quickscale-core`` or ``quickscale-ui`` entry
#:   (``LOCKSTEP_DISTRIBUTIONS``) whose seal value is a monorepo path
#:   table is replaced, on its single assignment line, by exactly the
#:   receipt version's bounded lockstep pin.  No other pin string is
#:   that form: an unrecorded edit to any other bounded pin, including
#:   an older release's, diverges.
#: - ``preserved_image``: the installed ``pyproject.toml`` entry is
#:   byte-identical (mode and blob) to the entry committed by the
#:   receipt's installation commit, supplied by the caller as
#:   historical evidence.  A later commit rewriting only the pin
#:   changes the blob and is not this form.
#: - ``wheel_pin``: the same entry is replaced by a single-key
#:   ``{path = ...}`` table naming, relative to the module install
#:   directory as the dependency writer emits it, an existing wheel
#:   file inside the project whose distribution matches the entry and
#:   whose version is the seal receipt version, or the exact wheel the
#:   project root pin already selects (the writer's reuse path,
#:   supplied by the caller as root-pin evidence).
#:
#: Every other difference, including an added dependency or a pin in
#: any other form, is divergence.
SEALED_MODULE_MANAGED_EXCEPTIONS: tuple[str, ...] = (
    "lockstep_pin",
    "wheel_pin",
    "preserved_image",
)

#: Acknowledgement class for a sealed-delivery failure: acknowledgement
#: bypasses content and package gaps, never delivery integrity.  A
#: divergent, stale or genuinely older seal refuses on every posture;
#: the operator recovery is a corrected sealed candidate upstream, or
#: restoring a failed seal/local read and re-running the proof.
SEALED_PROOF_ACKNOWLEDGEMENT_CLASS = "never_bypassable"

_DEPENDENCY_LINE_PATTERN = re.compile(r"^\s*(quickscale-core|quickscale-ui)\s*=")
_DEPENDENCIES_SECTION = "[tool.poetry.dependencies]"


@dataclass(frozen=True)
class SealedModuleProof:
    """Whether one installed module tree is its sealed delivery.

    ``proven`` holds only when the installed tree equals the seal tree
    apart from the enumerated managed exceptions in
    ``SEALED_MODULE_MANAGED_EXCEPTIONS``.  ``divergent_paths`` names the
    module-relative paths outside those exceptions, sorted; it is empty
    when the proof stayed unproven for a receipt or read reason instead.
    ``seal_unreadable`` holds when the seal evidence itself could not be
    read; ``local_unreadable`` holds when the installed tree or a needed
    blob could not be read locally.  Neither unreadable class proves
    divergence.
    """

    module: str
    proven: bool
    divergent_paths: tuple[str, ...] = ()
    reason: str = ""
    seal_unreadable: bool = False
    local_unreadable: bool = False


def _lockstep_pin_accepted(value: str, receipt_version: str) -> bool:
    """Return whether *value* is exactly the receipt version's lockstep pin."""
    return value == _lockstep_pin(receipt_version)


def wheel_matches_distribution(wheel_filename: str, distribution: str) -> bool:
    """Return whether *wheel_filename* names *distribution*.

    The distribution component of a wheel filename must match the
    dependency it is offered for, on every accepted wheel path: the
    sealed reader and the dependency writer share this one rule.
    """
    stem = (
        wheel_filename[: -len(".whl")]
        if wheel_filename.lower().endswith(".whl")
        else wheel_filename
    )
    wheel_distribution = re.sub(r"[-_.]+", "-", stem.split("-")[0]).lower()
    expected = re.sub(r"[-_.]+", "-", distribution).lower()
    return wheel_distribution == expected


def _wheel_pin_accepted(
    value: object,
    *,
    distribution: str,
    receipt_version: str,
    project_path: Path,
    install_prefix: str,
    root_wheel_path: Mapping[str, Path | tuple[Path, ...]] | None,
) -> bool:
    """Return whether *value* is an enumerated wheel pin for *distribution*.

    The writer emits the wheel path relative to the module install
    directory (the module install prefix), so the reader resolves it from
    there and requires the wheel inside the project.  The wheel either
    is the receipt version's own wheel or is the exact wheel the
    project root pin already selects for this exact pin value, which
    is the writer's reuse path for a committed project wheel pin:
    root-wheel evidence is keyed by the pin value it was derived
    for, so another installed value's evidence never excuses it.
    """
    if not isinstance(value, dict) or set(value) != {"path"}:
        return False
    raw_path = value["path"]
    if not isinstance(raw_path, str) or not raw_path.lower().endswith(".whl"):
        return False
    candidate = (project_path / install_prefix / raw_path).resolve()
    try:
        candidate.relative_to(project_path.resolve())
    except ValueError:
        return False
    if not candidate.is_file():
        return False
    if not wheel_matches_distribution(candidate.name, distribution):
        return False
    root_wheel_value = (
        root_wheel_path.get(toml_literal(value)) if root_wheel_path else None
    )
    root_wheels = (
        (root_wheel_value,)
        if isinstance(root_wheel_value, Path)
        else (root_wheel_value or ())
    )
    if any(candidate == root.resolve() for root in root_wheels):
        return True
    parts = candidate.name[: -len(".whl")].split("-")
    if len(parts) < 5:
        return False
    return parts[1] == receipt_version


def _lockstep_value_accepted(
    seal_value: object,
    installed_value: object,
    *,
    distribution: str,
    receipt_version: str,
    project_path: Path,
    install_prefix: str,
    root_wheel_path: Mapping[str, Path | tuple[Path, ...]] | None,
) -> bool:
    """Return whether one differing lockstep entry is an enumerated form."""
    if not (isinstance(seal_value, dict) and "path" in seal_value):
        return False
    if isinstance(installed_value, str):
        return "lockstep_pin" in SEALED_MODULE_MANAGED_EXCEPTIONS and (
            _lockstep_pin_accepted(installed_value, receipt_version)
        )
    return "wheel_pin" in SEALED_MODULE_MANAGED_EXCEPTIONS and _wheel_pin_accepted(
        installed_value,
        distribution=distribution,
        receipt_version=receipt_version,
        project_path=project_path,
        install_prefix=install_prefix,
        root_wheel_path=root_wheel_path,
    )


def _dependency_lines(text: str) -> dict[str, list[str]]:
    """Return the lockstep assignment lines under the dependencies section."""
    found: dict[str, list[str]] = {}
    in_dependencies = False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_dependencies = stripped == _DEPENDENCIES_SECTION
            continue
        if not in_dependencies:
            continue
        match = _DEPENDENCY_LINE_PATTERN.match(line)
        if match is not None:
            found.setdefault(match.group(1), []).append(line)
    return found


def _parsed_pyprojects(
    seal_text: str, installed_text: str
) -> tuple[dict[str, object], dict[str, object]] | None:
    """Return both parsed documents, or ``None`` when either is not TOML."""
    try:
        seal_document = tomllib.loads(seal_text)
        installed_document = tomllib.loads(installed_text)
    except tomllib.TOMLDecodeError:
        return None
    return seal_document, installed_document


def _poetry_dependencies(document: dict[str, object]) -> dict[str, object] | None:
    """Return one document's poetry dependencies table, or ``None``."""
    tool = document.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    dependencies = poetry.get("dependencies") if isinstance(poetry, dict) else None
    return dependencies if isinstance(dependencies, dict) else None


def toml_literal(value: object) -> str:
    """Return the writer's TOML literal rendering of one dependency value."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, dict):
        items = ", ".join(
            f"{key} = {toml_literal(item)}" for key, item in value.items()
        )
        return "{" + items + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_literal(item) for item in value) + "]"
    return str(value)


def rewrite_sealed_pin_lines(text: str, values: Mapping[str, object]) -> str:
    """Return *text* with lockstep pin lines replaced by canonical writer lines.

    This is the one complete whole-file rewrite shared by the
    dependency writer and this reader: assignment lines under
    ``[tool.poetry.dependencies]`` naming a distribution in *values*
    become ``<indent>name = <literal>`` with the source line's indent
    preserved, every other line is verbatim, and the result joins
    the lines with newlines plus one final newline.  Callers gate
    the reconstruction: the reader applies it only when a permitted
    pin value actually changed, and the writer only when an
    override actually changes a parsed pin value, so neither side
    manufactures a final-newline-only difference into writer output.
    """
    transformed: list[str] = []
    in_dependencies = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_dependencies = stripped == _DEPENDENCIES_SECTION
            transformed.append(line)
            continue
        match = _DEPENDENCY_LINE_PATTERN.match(line) if in_dependencies else None
        if match is not None and match.group(1) in values:
            indent = line[: len(line) - len(line.lstrip())]
            transformed.append(
                f"{indent}{match.group(1)} = {toml_literal(values[match.group(1)])}"
            )
        else:
            transformed.append(line)
    return "\n".join(transformed) + "\n"


def _texts_match_after_substitution(
    seal_text: str,
    installed_text: str,
    differing: set[str],
    installed_dependencies: Mapping[str, object],
) -> bool:
    """Return whether the texts match once differing pin lines are substituted.

    Substitution uses the canonical assignment the dependency writer
    emits for the installed value (the seal line's indent plus
    ``name = <literal>``), never the installed line itself, so an
    installed-only annotation such as an inline comment is not
    writer output and still diverges.  The reconstruction is the
    shared whole-file rewrite (lines joined with newlines and one
    final newline), applied only when a permitted pin value
    actually changed, so a seal ending without a newline — at the
    pin line or at a trailing comment after it — still matches the
    genuine writer output for a changed pin, while a newline-only
    edit with an unchanged pin is not writer output and diverges,
    and an installed pin line missing its terminator is not writer
    output and diverges.
    """
    if not differing:
        return seal_text == installed_text
    return rewrite_sealed_pin_lines(seal_text, installed_dependencies) == installed_text


def _sealed_pyproject_exception_accepted(
    *,
    seal_bytes: bytes,
    installed_bytes: bytes,
    receipt_version: str,
    project_path: Path,
    install_prefix: str,
    root_wheel_paths: Mapping[str, Mapping[str, Path | tuple[Path, ...]]],
    restrict_values: bool = True,
) -> bool:
    """Return whether the installed pin image is an enumerated exception.

    Both documents must be UTF-8 TOML with identical dependency keys.
    Outside the lockstep distributions the parsed documents are equal,
    and the normalized texts are equal once each differing lockstep
    assignment line in the seal is replaced by the canonical writer
    assignment for the installed value, so a formatting or content
    change anywhere else still diverges.
    ``\\r\\n`` normalizes to ``\\n`` on both sides before any comparison.
    """
    try:
        seal_text = seal_bytes.decode("utf-8").replace("\r\n", "\n")
        installed_text = installed_bytes.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return False
    parsed = _parsed_pyprojects(seal_text, installed_text)
    if parsed is None:
        return False
    seal_document, installed_document = parsed
    seal_dependencies = _poetry_dependencies(seal_document)
    installed_dependencies = _poetry_dependencies(installed_document)
    if seal_dependencies is None or installed_dependencies is None:
        return False
    if set(seal_dependencies) != set(installed_dependencies):
        return False
    seal_lines = _dependency_lines(seal_text)
    installed_lines = _dependency_lines(installed_text)
    differing: set[str] = set()
    for distribution in LOCKSTEP_DISTRIBUTIONS:
        if distribution not in seal_dependencies:
            continue
        if seal_dependencies[distribution] == installed_dependencies[distribution]:
            continue
        if restrict_values and not _lockstep_value_accepted(
            seal_dependencies[distribution],
            installed_dependencies[distribution],
            distribution=distribution,
            receipt_version=receipt_version,
            project_path=project_path,
            install_prefix=install_prefix,
            root_wheel_path=root_wheel_paths.get(distribution),
        ):
            return False
        if (
            len(seal_lines.get(distribution, [])) != 1
            or len(installed_lines.get(distribution, [])) != 1
        ):
            return False
        differing.add(distribution)
    differing_values = {
        distribution: installed_dependencies[distribution] for distribution in differing
    }
    for distribution in LOCKSTEP_DISTRIBUTIONS:
        seal_dependencies.pop(distribution, None)
        installed_dependencies.pop(distribution, None)
    if seal_document != installed_document:
        return False
    return _texts_match_after_substitution(
        seal_text, installed_text, differing, differing_values
    )


def _preserved_image_excused(
    *,
    seal_entry: tuple[str, str] | None,
    installed_entry: tuple[str, str] | None,
    preserved_entry: tuple[str, str],
    receipt_version: str,
    read_blob: Callable[[str], bytes | None],
    project_path: Path,
    install_prefix: str,
) -> bool | None:
    """Return whether the exact preserved image is a valid pin-only form.

    ``None`` means a needed blob could not be read.  The preserved
    image must share the seal entry's mode, match the installed entry
    exactly or by CRLF-only text equivalence, and differ from the
    seal only in lockstep assignments, so an install image carrying
    unrelated edits is never excused by matching itself.
    """
    if "preserved_image" not in SEALED_MODULE_MANAGED_EXCEPTIONS:
        return False
    if seal_entry is None or installed_entry is None:
        return False
    if installed_entry[0] != preserved_entry[0]:
        return False
    if installed_entry != preserved_entry:
        installed_bytes = read_blob(installed_entry[1])
        preserved_bytes = read_blob(preserved_entry[1])
        if installed_bytes is None or preserved_bytes is None:
            return None
        installed_normalized = _normalized_text(installed_bytes)
        if installed_normalized is None or installed_normalized != _normalized_text(
            preserved_bytes
        ):
            return False
    if preserved_entry[0] != seal_entry[0]:
        return False
    seal_bytes = read_blob(seal_entry[1])
    preserved_bytes = read_blob(preserved_entry[1])
    if seal_bytes is None or preserved_bytes is None:
        return None
    return _sealed_pyproject_exception_accepted(
        seal_bytes=seal_bytes,
        installed_bytes=preserved_bytes,
        receipt_version=receipt_version,
        project_path=project_path,
        install_prefix=install_prefix,
        root_wheel_paths={},
        restrict_values=False,
    )


def _normalized_text(blob: bytes) -> bytes | None:
    """Return *blob* with CRLF line endings normalized, or ``None`` if binary.

    A blob containing a NUL byte is not text and never compares equal
    under line-ending normalization; every other blob compares by its
    LF-normalized bytes, so an LF tree and a CRLF tree of the same
    text prove alike with or without project Git attributes.
    """
    if b"\0" in blob:
        return None
    return blob.replace(b"\r\n", b"\n")


def _pyproject_path_excused(
    *,
    seal_entry: tuple[str, str] | None,
    installed_entry: tuple[str, str] | None,
    preserved_entry: tuple[str, str] | None,
    receipt_version: str,
    read_blob: Callable[[str], bytes | None],
    project_path: Path,
    install_prefix: str,
    root_wheel_paths: Mapping[str, Mapping[str, Path | tuple[Path, ...]]],
) -> bool | None:
    """Return whether the pyproject divergence is an enumerated pin form.

    ``None`` means a needed pyproject blob could not be read.
    """
    if preserved_entry is not None:
        excused = _preserved_image_excused(
            seal_entry=seal_entry,
            installed_entry=installed_entry,
            preserved_entry=preserved_entry,
            receipt_version=receipt_version,
            read_blob=read_blob,
            project_path=project_path,
            install_prefix=install_prefix,
        )
        if excused is None:
            return None
        if excused:
            return True
    if seal_entry is None or installed_entry is None:
        return False
    if seal_entry[0] != installed_entry[0]:
        return False
    seal_bytes = read_blob(seal_entry[1])
    installed_bytes = read_blob(installed_entry[1])
    if seal_bytes is None or installed_bytes is None:
        return None
    return _sealed_pyproject_exception_accepted(
        seal_bytes=seal_bytes,
        installed_bytes=installed_bytes,
        receipt_version=receipt_version,
        project_path=project_path,
        install_prefix=install_prefix,
        root_wheel_paths=root_wheel_paths,
    )


def _normalized_equal(
    seal_entry: tuple[str, str],
    installed_entry: tuple[str, str],
    read_blob: Callable[[str], bytes | None],
) -> bool | None:
    """Return CRLF-normalized text equality, or ``None`` when a blob is unreadable."""
    seal_bytes = read_blob(seal_entry[1])
    installed_bytes = read_blob(installed_entry[1])
    if seal_bytes is None or installed_bytes is None:
        return None
    seal_normalized = _normalized_text(seal_bytes)
    return seal_normalized is not None and seal_normalized == _normalized_text(
        installed_bytes
    )


def compare_sealed_module_trees(
    *,
    module: str,
    receipt_version: str,
    seal_entries: Mapping[str, tuple[str, str]],
    installed_entries: Mapping[str, tuple[str, str]],
    read_blob: Callable[[str], bytes | None],
    project_path: Path,
    minimum_version: str | None = None,
    preserved_entry: tuple[str, str] | None = None,
    root_wheel_paths: Mapping[str, Mapping[str, Path | tuple[Path, ...]]] | None = None,
    pyproject_path: str = "pyproject.toml",
    install_prefix: str | None = None,
) -> SealedModuleProof:
    """Prove an installed module tree against its seal tree, journal-free.

    The receipt is the ``ModuleState`` version the caller derived the
    seal from; no journal or token participates.  *preserved_entry* is
    the ``pyproject.toml`` (mode, blob) entry from the receipt's
    installation commit and *root_wheel_paths* maps each lockstep
    distribution to the resolved wheels the committed project root
    pin selects for each installed pin value, keyed by
    ``toml_literal`` of that value; both are journal-independent
    historical evidence the caller derives, and only an installed pin
    matching the receipt pin, that exact preserved image, or that
    root wheel for its own value is excused.  Entries are
    ``{path: (mode, blob)}`` module-relative tree maps (Git objects, so
    LF and CRLF worktree text entries compare alike through the
    comparator's line-ending normalization, with or without Git text
    normalization; without normalization blob hashes can differ and
    are normalized on read)
    and *read_blob* returns one blob's bytes or ``None`` when unreadable.
    Entries with the same mode whose text blobs differ only in CRLF
    versus LF line endings compare equal, with or without project Git
    text normalization; binary blobs never compare equal that way.
    A receipt version below *minimum_version* is a genuinely older seal
    and stays unproven distinctly from an edited tree.  Only the
    enumerated ``SEALED_MODULE_MANAGED_EXCEPTIONS`` pin forms on the
    module ``pyproject.toml`` are excused; every other divergent path is
    named.  The comparison writes nothing.
    """
    if minimum_version is not None and parse_version_tuple(
        receipt_version
    ) < parse_version_tuple(minimum_version):
        return SealedModuleProof(
            module,
            False,
            reason=(
                f"sealed receipt version {receipt_version} is older than "
                f"required minimum {minimum_version}"
            ),
        )
    divergent: list[str] = []
    for path in sorted(set(seal_entries) | set(installed_entries)):
        if seal_entries.get(path) == installed_entries.get(path):
            continue
        if path == pyproject_path:
            excused = _pyproject_path_excused(
                seal_entry=seal_entries.get(path),
                installed_entry=installed_entries.get(path),
                preserved_entry=preserved_entry,
                receipt_version=receipt_version,
                read_blob=read_blob,
                project_path=project_path,
                install_prefix=install_prefix or f"modules/{module}",
                root_wheel_paths=root_wheel_paths or {},
            )
            if excused is None:
                return SealedModuleProof(
                    module,
                    False,
                    reason="the sealed pyproject image could not be read",
                    local_unreadable=True,
                )
            if excused:
                continue
        seal_entry = seal_entries.get(path)
        installed_entry = installed_entries.get(path)
        if (
            seal_entry is not None
            and installed_entry is not None
            and seal_entry[0] == installed_entry[0]
        ):
            normalized = _normalized_equal(seal_entry, installed_entry, read_blob)
            if normalized is None:
                return SealedModuleProof(
                    module,
                    False,
                    reason="a sealed module image could not be read",
                    local_unreadable=True,
                )
            if normalized:
                continue
        divergent.append(path)
    if divergent:
        return SealedModuleProof(
            module,
            False,
            divergent_paths=tuple(divergent),
            reason="the installed module tree diverges from the sealed tree",
        )
    return SealedModuleProof(module, True)
