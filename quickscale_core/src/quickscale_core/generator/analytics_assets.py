"""Managed analytics reader assets for a generated project.

The shipped PostHog reader is delivered as a hash-tracked managed
implementation (``frontend/src/quickscaleAnalytics.ts``) with its
``posthog-js`` ambient declaration as a managed pair, behind the stable
managed shim at ``frontend/src/analytics.ts`` that the Vite entry
resolves. Custom init options live in the user-owned
``frontend/src/analyticsOverrides.ts``, which regeneration creates only
when absent and never overwrites.

First cutover is refusal-safe: a managed path is written only when it is
absent or its current bytes are a known shipped form (the candidate
bytes, and for the declaration the shipped v0.90 form). Unknown bytes
at any managed path are refused untouched and unrecorded; the caller
warns and names the compare-and-adopt step. Capture applies the same
byte-equality rule, so a refused path never gains a managed hash record
or a drift baseline at any capture site.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, StrictUndefined

#: Project-relative path of the managed analytics reader implementation.
READER_IMPLEMENTATION_RELATIVE_PATH = "frontend/src/quickscaleAnalytics.ts"
#: Project-relative path of the shim's declaration pair.
READER_DECLARATION_RELATIVE_PATH = "frontend/src/posthog-js.d.ts"
#: Project-relative path of the managed shim the Vite entry resolves.
READER_SHIM_RELATIVE_PATH = "frontend/src/analytics.ts"
#: Project-relative path of the user-owned init-overrides surface.
READER_OVERRIDES_RELATIVE_PATH = "frontend/src/analyticsOverrides.ts"

#: The managed analytics destinations, in declaration-pair order.
READER_MANAGED_RELATIVE_PATHS: tuple[str, ...] = (
    READER_IMPLEMENTATION_RELATIVE_PATH,
    READER_DECLARATION_RELATIVE_PATH,
    READER_SHIM_RELATIVE_PATH,
)

_THEME_SRC_DIRECTORY = (
    Path(__file__).parent / "templates" / "themes" / "showcase_react" / "src"
)

#: The shipped v0.90 declaration form (tag ``0.90.0``): it lacks the
#: reader's init options, so the wiring writer may replace it from this
#: known form. Any other declaration bytes refuse untouched.
_KNOWN_V90_DECLARATION = (
    "declare module 'posthog-js' {\n"
    "  interface PostHogConfig {\n"
    "    api_host?: string\n"
    "    capture_pageview?: boolean | 'history_change'\n"
    "    person_profiles?: 'always' | 'identified_only' | 'never'\n"
    "  }\n"
    "\n"
    "  interface PostHogClient {\n"
    "    init(apiKey: string, config?: PostHogConfig): void\n"
    "    capture(event: string, properties?: Record<string, unknown>): void\n"
    "  }\n"
    "\n"
    "  const posthog: PostHogClient\n"
    "  export default posthog\n"
    "}\n"
)


def _read_theme_source(name: str) -> str:
    """Return one showcase-react theme source file's text."""
    return (_THEME_SRC_DIRECTORY / name).read_text(encoding="utf-8")


def render_analytics_implementation() -> str:
    """Return the candidate managed implementation bytes as text.

    The implementation ships as a Jinja template source with no
    variables; rendering it with the generator's strict environment
    keeps generation and the wiring lane on one byte source.
    """
    env = Environment(  # noqa: S701 - renders a shipped source template, no autoescape needed
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    return env.from_string(_read_theme_source("quickscaleAnalytics.ts.j2")).render()


def render_analytics_shim() -> str:
    """Return the candidate managed shim bytes as text."""
    return _read_theme_source("analytics.ts")


def render_analytics_declaration() -> str:
    """Return the candidate managed declaration bytes as text."""
    return _read_theme_source("posthog-js.d.ts")


def analytics_overrides_template() -> str:
    """Return the shipped user-owned overrides template as text."""
    return _read_theme_source("analyticsOverrides.ts")


def candidate_analytics_bytes() -> dict[str, bytes]:
    """Return the candidate shipped bytes for every managed analytics path."""
    return {
        READER_IMPLEMENTATION_RELATIVE_PATH: render_analytics_implementation().encode(
            "utf-8"
        ),
        READER_DECLARATION_RELATIVE_PATH: render_analytics_declaration().encode(
            "utf-8"
        ),
        READER_SHIM_RELATIVE_PATH: render_analytics_shim().encode("utf-8"),
    }


def known_analytics_bytes(relative_path: str) -> frozenset[bytes]:
    """Return the shipped byte forms the writer may replace at *relative_path*.

    The implementation and shim paths are new or candidate-only: only
    the candidate bytes themselves (written idempotently) are known, so
    the legacy full reader at the shim path refuses. The declaration
    also accepts the shipped v0.90 form listed above.
    """
    candidates = candidate_analytics_bytes()
    known = {candidates[relative_path]}
    if relative_path == READER_DECLARATION_RELATIVE_PATH:
        known.add(_KNOWN_V90_DECLARATION.encode("utf-8"))
    return frozenset(known)


def analytics_path_at_candidate_bytes(project_path: Path, relative_path: str) -> bool:
    """Return whether *relative_path* is present at its candidate bytes."""
    target = Path(project_path) / relative_path
    if not target.is_file():
        return False
    try:
        return target.read_bytes() == candidate_analytics_bytes()[relative_path]
    except OSError:
        return False


def analytics_currency_pending(
    project_path: Path,
    managed_files: object,
    relative_paths: tuple[str, ...] = READER_MANAGED_RELATIVE_PATHS,
) -> bool:
    """Return whether a candidate analytics file lacks a managed hash record.

    This is the resume-currency test: a managed analytics destination
    present at candidate shipped bytes with no hash record must reach
    capture before any adoption token records. Refused bytes are not
    pending: they stay unrecorded until adopted.
    """
    records = managed_files if isinstance(managed_files, dict) else {}
    return any(
        relative_path not in records
        and analytics_path_at_candidate_bytes(project_path, relative_path)
        for relative_path in relative_paths
    )


def sync_analytics_assets(project_path: Path) -> tuple[str, ...]:
    """Write candidate analytics assets, refusing unknown current bytes.

    Returns the refused project-relative paths. The implementation,
    declaration, and shim are written unconditionally from the shipped
    template sources when absent or at a known shipped form; unknown
    bytes at any of them refuse untouched. The user-owned overrides
    file is created from the shipped template only when absent and is
    never overwritten. Removing the analytics module leaves the inert
    managed pair tracked: this sync never depends on the module set.
    """
    base = Path(project_path)
    if not (base / "frontend" / "src").is_dir():
        # A project without frontend sources has no Vite entry resolving
        # the shim; invented analytics files would be unmanaged extras.
        return ()
    candidates = candidate_analytics_bytes()
    refused: list[str] = []
    for relative_path in READER_MANAGED_RELATIVE_PATHS:
        target = base / relative_path
        if target.is_file():
            try:
                current = target.read_bytes()
            except OSError:
                refused.append(relative_path)
                continue
            if current not in known_analytics_bytes(relative_path):
                refused.append(relative_path)
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(candidates[relative_path])

    overrides = base / READER_OVERRIDES_RELATIVE_PATH
    if not overrides.exists():
        overrides.parent.mkdir(parents=True, exist_ok=True)
        overrides.write_text(analytics_overrides_template(), encoding="utf-8")
    return tuple(refused)
