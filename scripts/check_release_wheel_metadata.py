#!/usr/bin/env python3
"""
Verify coordinated-release wheel metadata before publication.

The release-only rewrite that makes sibling packages installable is applied by
``scripts/prepare_publish.py`` when it stages the manual publish packages from
the workspace roster (``scripts/gate_registry.json``).  A wheel can still reach
an index with a path or direct reference, or with a range that excludes the
version being published, so this check inspects the artifact clients actually
receive.

For every coordinated-release distribution it requires exactly one built wheel,
the released ``Version`` in its METADATA, and for every coordinated sibling it
declares (a distribution with a ``release_order``) a version range that matches
the source-declared supported range and admits the released version.  It also
requires every coordinated dependency the checked tree's package
``pyproject.toml`` declares to appear in that package's wheel, so a builder
cannot silently drop a supported pin.  Unrelated dependencies are left to their
own policy.

It also inspects each wheel's long description (the METADATA body PyPI renders
as the project page): the declared content type must be Markdown with valid
parameters (``packaging.metadata`` is the declaration authority), the body
must be present and must render, and every link or image target in it must be
absolute.  A relative target survives rendering yet 404s on PyPI, so the
render verdict comes from ``readme_renderer`` (the ticket's named check,
declared with its ``md`` extra and required on every release interpreter
through the release-verification installs), link targets come from parsing
with markdown-it-py, and raw HTML links come from the rendered HTML; a
missing renderer or parser fails closed instead of skipping the check.
``twine`` itself is not used.

Usage:
    python scripts/check_release_wheel_metadata.py [--dist-dir PATH]
        [--version VERSION] [REPO_ROOT]

``--dist-dir`` defaults to ``<REPO_ROOT>/dist``; ``--version`` defaults to the
trimmed ``<REPO_ROOT>/VERSION``.

Exit codes:
    0 - every coordinated release wheel carries valid coordinated metadata
    1 - a coordinated requirement is a direct reference, has no range, or its
        range excludes the released version, or a wheel's version disagrees,
        or a wheel's long description is missing, does not render, or links
        to a relative target
    2 - the distribution directory, roster, VERSION or a wheel could not be
        inspected (fail closed)
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from email.parser import BytesParser
from email.policy import compat32
from pathlib import Path
from typing import Any

import workspace_packages
from _release_metadata import (
    REGISTRY_RELATIVE,
    WHEEL_SUFFIX,
    canonical_names,
    declared_coordinated_dependencies,
    declared_violations,
    parse_released_version,
    read_version,
    requirement_violations,
    wheel_identity,
    wheel_metadata,
)
from _release_metadata import (
    InspectionError as _InspectionError,
)
from packaging.metadata import Metadata
from packaging.utils import canonicalize_name

DIST_DIR_RELATIVE: Path = Path("dist")

try:
    from markdown_it import MarkdownIt
except ImportError:  # pragma: no cover - declared and provisioned on release interpreters
    MarkdownIt = None  # type: ignore[assignment,misc]

try:
    from mdit_py_plugins.footnote import footnote_plugin
except ImportError:  # pragma: no cover - declared and provisioned on release interpreters
    footnote_plugin = None  # type: ignore[assignment]

try:
    from readme_renderer import markdown as _readme_markdown
except ImportError:  # pragma: no cover - declared and provisioned on release interpreters
    _readme_markdown = None  # type: ignore[assignment]

_FENCE_RE: re.Pattern[str] = re.compile(r"^\s{0,3}(```+|~~~+)")
_REFERENCE_USE_RE: re.Pattern[str] = re.compile(r"!?\[(?P<text>[^\]]+)\]\[(?P<label>[^\]]*)\]")
_HTML_LINK_RE: re.Pattern[str] = re.compile(
    r"<(?:a|link)\b[^>]*\bhref\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))"
    r"|<img\b[^>]*\bsrc\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))",
    re.IGNORECASE,
)
_SCHEME_RE: re.Pattern[str] = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_ID_RE: re.Pattern[str] = re.compile(r"\bid\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)


def _release_wheels(
    dist_dir: Path, release: tuple[workspace_packages.Package, ...]
) -> dict[str, Path]:
    """Return one wheel path for every released distribution, keyed canonically."""
    if not dist_dir.is_dir():
        raise _InspectionError(f"distribution directory not found: {dist_dir}")
    expected: dict[str, workspace_packages.Package] = {
        canonicalize_name(package.distribution): package for package in release
    }
    if not expected:
        raise _InspectionError("the workspace roster has no coordinated-release packages")
    found: dict[str, Path] = {}
    for wheel in sorted(dist_dir.glob(f"*{WHEEL_SUFFIX}")):
        name, _version = wheel_identity(wheel)
        if name not in expected:
            continue
        if name in found:
            raise _InspectionError(
                f"expected exactly one {expected[name].distribution} wheel in {dist_dir}; "
                f"found {found[name].name} and {wheel.name}"
            )
        found[name] = wheel
    missing = [expected[name].distribution for name in sorted(set(expected) - set(found))]
    if missing:
        raise _InspectionError(f"no release wheel for: {', '.join(missing)} in {dist_dir}")
    return found


def _identity_violations(wheel: Path, expected_name: str, message: Any, version: str) -> list[str]:
    """Return violations in the wheel's identity fields."""
    violations: list[str] = []
    _distribution, filename_version = wheel_identity(wheel)
    if filename_version != version:
        violations.append(
            f"{wheel.name}: filename version {filename_version} != released {version}"
        )
    metadata_name = canonicalize_name((message.get("Name") or "").strip())
    if metadata_name != expected_name:
        violations.append(
            f"{wheel.name}: metadata name {metadata_name or '(missing)'} "
            f"!= wheel distribution {expected_name}"
        )
    metadata_version = (message.get("Version") or "").strip()
    if metadata_version != version:
        violations.append(
            f"{wheel.name}: metadata version {metadata_version or '(missing)'} "
            f"!= released {version}"
        )
    return violations


def _is_relative_target(target: str) -> bool:
    return target == "" or (not target.startswith("//") and _SCHEME_RE.match(target) is None)


def _markdown_parser() -> Any:
    """
    Return the Markdown parser with GFM footnotes enabled.

    Without the footnote plugin, markdown-it parses a footnote definition
    as an ordinary reference definition and invents relative targets the
    declared renderer (comrak) never emits.
    """
    assert MarkdownIt is not None and footnote_plugin is not None  # guarded by the caller
    parser = MarkdownIt()
    parser.use(footnote_plugin)
    return parser


def _parse_link_data(body: str) -> tuple[list[str], str]:
    """
    Return link targets and non-code text from parsing *body*.

    Tokenizing (rather than regexing) keeps badges, reference links and code
    in agreement with the rendered page: a linked badge yields both the image
    source and the outer link target, link-shaped text inside fenced,
    indented or inline code yields neither, and a defined reference use is
    consumed by the parser (its text token carries no bracket pattern) while
    an undefined one stays literal for the reference check to flag.
    """
    assert MarkdownIt is not None  # guarded by the caller
    targets: list[str] = []
    parts: list[str] = []

    def visit(tokens: Any) -> None:
        for token in tokens:
            if token.type in ("code_block", "fence", "code_inline"):
                continue
            if token.type in ("link_open", "image") and token.attrs:
                attribute = "href" if token.type == "link_open" else "src"
                value = dict(token.attrs).get(attribute)
                if value is not None:
                    targets.append(value)
            # Container tokens (inline, paragraph, heading) carry the raw
            # source in .content; only leaf text is literal rendered text.
            # Appending container content would resurrect code-span examples
            # the child walk is about to skip.
            if token.type == "text" and token.content:
                parts.append(token.content)
            if token.children:
                visit(token.children)

    visit(_markdown_parser().parse(body))
    return targets, "\n".join(parts)


def _html_link_targets(rendered_html: str) -> list[str]:
    """Return link/image targets in rendered HTML (code is escaped there)."""
    targets: list[str] = []
    for match in _HTML_LINK_RE.finditer(rendered_html):
        targets.append(next(group for group in match.groups() if group is not None))
    return targets


def _has_unclosed_fence(body: str) -> bool:
    """
    Return whether *body* opens a fenced code block it never closes.

    A fence closes only on a run of the same character at least as long as
    the opening run, so a four-backtick block may contain triple-backtick
    lines as literal content.
    """
    in_fence = False
    fence_char = ""
    fence_length = 0
    for line in body.splitlines():
        fence = _FENCE_RE.match(line)
        if not fence:
            continue
        run = fence.group(1)
        if not in_fence:
            in_fence, fence_char, fence_length = True, run[0], len(run)
        elif run[0] == fence_char and len(run) >= fence_length:
            in_fence, fence_char, fence_length = False, "", 0
    return in_fence


def _declared_variant(content_type: str) -> str:
    """Return the declared Markdown variant from *content_type* (default GFM)."""
    for parameter in content_type.split(";")[1:]:
        key, separator, value = parameter.partition("=")
        if separator and key.strip().lower() == "variant":
            variant = value.strip().strip("\"'")
            if variant in ("GFM", "CommonMark"):
                return variant
    return "GFM"


def _render_link_targets(
    wheel: Path, body: str, variant: str
) -> tuple[list[str], str, str, list[str]]:
    """Return (targets, rendered HTML, non-code text, violations) for *body*."""
    assert MarkdownIt is not None and _readme_markdown is not None  # guarded by the caller
    try:
        rendered = _markdown_parser().render(body)
        targets, text = _parse_link_data(body)
    except Exception as exc:  # the parser rejecting the markup is a violation
        return [], "", "", [f"{wheel.name}: long description does not render: {exc}"]
    violations: list[str] = []
    try:
        named_render = _readme_markdown.render(body, variant=variant)
    except Exception as exc:  # the named renderer rejecting the markup is a violation
        named_render = None
        violations.append(f"{wheel.name}: long description does not render: {exc}")
    if named_render is None and not violations:
        violations.append(f"{wheel.name}: long description does not render")
    elif named_render is not None and not named_render.strip():
        violations.append(f"{wheel.name}: long description renders to an empty PyPI page")
    # Link destinations under the declared renderer's own semantics: a
    # GFM footnote continuation is a link there but indented code to a
    # footnote-less parser. Supplement targets from both rendered outputs
    # are filtered by the ids those outputs actually contain: renderer-
    # generated navigation (heading self-links, footnote references and
    # back-references, named or numeric) resolves to an id on the page,
    # while an authored fragment link to a nonexistent anchor does not.
    # Token targets are never filtered: authored links are author-written
    # even when they happen to spell a generated-looking fragment.
    generated = _generated_navigation_targets(named_render or "", rendered)
    targets.extend(t for t in _html_link_targets(rendered) if t not in generated)
    if named_render:
        targets.extend(t for t in _html_link_targets(named_render) if t not in generated)
    return targets, rendered, text, violations


def _generated_navigation_targets(*rendered_htmls: str) -> set[str]:
    """Return fragment hrefs in *rendered_htmls* that resolve to a rendered id."""
    ids: set[str] = set()
    for html in rendered_htmls:
        for match in _ID_RE.finditer(html):
            ids.add(next(group for group in match.groups() if group is not None))
    generated: set[str] = set()
    for html in rendered_htmls:
        for target in _html_link_targets(html):
            if target.startswith("#") and target[1:] in ids:
                generated.add(target)
    return generated


def _declaration_violations(wheel: Path, content_type: str, raw_metadata: bytes) -> list[str]:
    """Return a violation when ``packaging`` rejects the description declaration."""
    try:
        Metadata.from_email(raw_metadata)
    except Exception as exc:
        details = [str(item) for item in getattr(exc, "exceptions", [exc])]
        invalid = [
            detail
            for detail in details
            if "description-content-type" in detail.lower() or "'description'" in detail
        ]
        if invalid:
            return [
                f"{wheel.name}: long description content type {content_type} "
                f"is invalid: {'; '.join(invalid)}"
            ]
    return []


def _relative_target_violations(wheel: Path, targets: list[str]) -> list[str]:
    """Return one violation per distinct relative (or empty) link target."""
    violations: list[str] = []
    seen: list[str] = []
    for target in targets:
        if not _is_relative_target(target) or target in seen:
            continue
        seen.append(target)
        if target == "":
            violations.append(f"{wheel.name}: long description has a link with an empty target")
        else:
            violations.append(
                f"{wheel.name}: long description links to relative target {target!r}, "
                "which does not resolve on PyPI; use an absolute URL"
            )
    return violations


def _undefined_reference_violations(wheel: Path, text: str) -> list[str]:
    """
    Return one violation per literal reference use left in non-code *text*.

    Defined uses never reach here: the parser consumes them into link tokens,
    so any bracket pair remaining in non-code text named no definition.
    """
    violations: list[str] = []
    seen: list[str] = []
    for match in _REFERENCE_USE_RE.finditer(text):
        label = " ".join((match.group("label") or match.group("text")).split()).lower()
        if label not in seen:
            seen.append(label)
            violations.append(f"{wheel.name}: long description uses undefined reference [{label}]")
    return violations


def _long_description_violations(wheel: Path, message: Any, raw_metadata: bytes) -> list[str]:
    """Return violations in the wheel's long description (its PyPI page body)."""
    if (
        MarkdownIt is None
        or footnote_plugin is None
        or _readme_markdown is None
        or not _readme_markdown.variants
    ):
        # pragma: no cover - provisioned on every release interpreter
        raise _InspectionError(
            "markdown-it-py, mdit-py-plugins and readme-renderer[md] are required "
            "to render wheel long descriptions; install the release verification "
            "dependencies"
        )
    violations: list[str] = []
    content_type = (message.get("Description-Content-Type") or "").strip()
    media_type = content_type.split(";")[0].strip().lower()
    if media_type != "text/markdown":
        shown = content_type or "(missing)"
        violations.append(
            f"{wheel.name}: long description content type {shown} is not text/markdown"
        )
    else:
        violations.extend(_declaration_violations(wheel, content_type, raw_metadata))
    payload = message.get_payload()
    # Only trailing whitespace goes: leading indentation is meaningful (an
    # indented first line is a code block, not a paragraph link).
    body = payload.rstrip() if isinstance(payload, str) else ""
    if not body.strip():
        violations.append(
            f"{wheel.name}: wheel has no long description; its PyPI page would be blank"
        )
        return violations

    if _has_unclosed_fence(body):
        violations.append(f"{wheel.name}: long description has an unclosed code fence")
    variant = _declared_variant(content_type)
    targets, rendered, text, render_violations = _render_link_targets(wheel, body, variant)
    violations.extend(render_violations)
    violations.extend(_relative_target_violations(wheel, targets))
    violations.extend(_undefined_reference_violations(wheel, text))
    return violations


def _collect_violations(
    wheels: dict[str, Path],
    release: tuple[workspace_packages.Package, ...],
    version: str,
    repo_root: Path,
) -> list[str]:
    """Return deterministic metadata violations across the release wheels."""
    released = parse_released_version(version)
    release_names = canonical_names(release)
    release_by_name: dict[str, workspace_packages.Package] = {
        canonicalize_name(package.distribution): package for package in release
    }
    violations: list[str] = []
    for name in sorted(wheels):
        wheel = wheels[name]
        package = release_by_name[name]
        declared = declared_coordinated_dependencies(repo_root, package, release_names, version)
        raw_metadata = wheel_metadata(wheel)
        message = BytesParser(policy=compat32).parsebytes(raw_metadata)
        violations.extend(_identity_violations(wheel, name, message, version))
        violations.extend(_long_description_violations(wheel, message, raw_metadata))
        range_violations, present = requirement_violations(
            wheel,
            message.get_all("Requires-Dist", []),
            release_names,
            released,
            version,
        )
        violations.extend(range_violations)
        violations.extend(declared_violations(wheel, declared, present))
    return violations


def collect_release_violations(repo_root: Path, dist_dir: Path, version: str) -> list[str]:
    """
    Return coordinated-wheel violations for *dist_dir* in *repo_root*.

    Raises :class:`InspectionError` when the roster, distribution directory or
    a release wheel cannot be inspected.  The release-candidate checker calls
    this so wheels and sdists share one requirement policy.
    """
    release = workspace_packages.release_packages(
        workspace_packages.load_packages(repo_root / REGISTRY_RELATIVE)
    )
    wheels = _release_wheels(dist_dir, release)
    return _collect_violations(wheels, release, version, repo_root)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check coordinated-release wheel dependency metadata.",
    )
    parser.add_argument(
        "--dist-dir",
        type=str,
        default=None,
        help="Directory holding the built wheels (default: <REPO_ROOT>/dist)",
    )
    parser.add_argument(
        "--version",
        type=str,
        default=None,
        help="Released version to verify (default: <REPO_ROOT>/VERSION)",
    )
    parser.add_argument(
        "repo_root",
        nargs="?",
        type=str,
        default=None,
        help="Repository root path (default: cwd or REPO_ROOT env)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the release wheel metadata check and return an exit code."""
    args = _parse_args(argv)
    repo_root = (
        Path(args.repo_root).resolve()
        if args.repo_root
        else Path(os.environ.get("REPO_ROOT", os.getcwd())).resolve()
    )
    dist_dir = Path(args.dist_dir).resolve() if args.dist_dir else repo_root / DIST_DIR_RELATIVE

    try:
        version = read_version(repo_root, args.version)
        release = workspace_packages.release_packages(
            workspace_packages.load_packages(repo_root / REGISTRY_RELATIVE)
        )
        wheels = _release_wheels(dist_dir, release)
        violations = _collect_violations(wheels, release, version, repo_root)
    except (_InspectionError, workspace_packages.RosterError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ERROR: I/O error: {exc}", file=sys.stderr)
        return 2

    if violations:
        print(f"Release wheel violations in {dist_dir}:")
        for violation in violations:
            print(f"  {violation}")
        print(
            f"\n{len(violations)} violation(s) found.\n"
            "Release wheels must name every coordinated sibling by a supported "
            "version range and carry a long description whose links are absolute; "
            "publish only after scripts/prepare_publish.py has staged the "
            "metadata and this check passes."
        )
        return 1

    print(
        f"{len(wheels)} release wheel(s) carry supported coordinated dependency "
        f"ranges and absolute-link long descriptions for {version}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
