"""
Manifest vintages, declaration ids, and identity rules for the gate-script split.

A module's ``contract_vintage`` block (or its folded release-file ``module_steps``
entry) and the project contract declaration share one
adopted legacy-id namespace in this layout: project steps moved to append-only
``contract_steps/<release>.yml`` files beside the ``project_contract.yml`` index, and this
sibling aggregates the sources ``_vintage_declaration`` enumerates (inline ``steps:`` for legacy
revisions, else the release files) at every revision. It parses both, keeps the sweep id
sets, and decides when an edit lacks a fresh identity. The facade imports these names from this
defining sibling, never through the facade (decisions.md, Split-Facade Seams). Behavior is
unchanged from the pre-split module apart from the step-identity rule, which parses each step's
body and semantic digest so a changed evidence body cannot keep its id.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from _vintage_declaration import (
    DECLARATION_PATH,
    DECLARATION_RELEASES_PATH,
    _declaration_contents_at,
    _declaration_contents_in_index,
    _is_declaration_path,
    _safe_load,
)
from _vintage_git import (
    VintageError,
    _commits_touching,
    _file_at_commit,
    _file_in_index,
    _git,
    _is_ancestor,
    _path_exists_at,
    _tag_commit,
)

MODULE_MANIFEST_ROOTS = (
    "quickscale_modules/",
    "quickscale_core/src/quickscale_core/data/manifests/",
)
MODULE_MANIFEST_FILENAME = "module.yml"
#: Declaration keys that activate rules from the revision that declares them.
RUNTIME_WATCH_FIELD = "runtime_watch_since"
STEP_CLASSES_FIELD = "step_classes_since"
RUNTIME_ADOPTION_FIELD = "runtime_adoption_since"
DIRECT_UPGRADE_FLOOR_FIELD = "direct_upgrade_floor"

_MANIFEST_VINTAGES_AT: dict[tuple[str, str], ModuleVintage | None] = {}
_MANIFEST_PATHS_AT: dict[str, tuple[str, ...]] = {}
_DECLARATION_STEPS_AT: dict[str, dict[str, DeclaredStep]] = {}
# Per-revision parse caches for the declaration: a revision's content never
# changes, and the bounded sweep revisits the declaration-touching revisions
# between the floor tag and the compared revision.
_DECLARED_STEP_IDS_AT: dict[str, frozenset[str]] = {}
_EVER_STEP_IDS: dict[tuple[str | None, str], frozenset[str]] = {}
_DECLARATION_VALUES_AT: dict[tuple[str, str], object] = {}


@dataclass(frozen=True)
class Violation:
    commit: str
    subject: str
    paths: tuple[str, ...]
    reason: str = ""


@dataclass(frozen=True)
class ModuleVintage:
    """A module manifest's ``contract_vintage`` block, normalized for identity."""

    id: str | None
    minimum: str | None
    text: tuple[str, ...]


@dataclass(frozen=True)
class DeclaredStep:
    """
    One project-contract step body as the gate needs it.

    The values stay raw: the class rule reports an invalid or missing class
    as a violation instead of raising, and the content check is validated by
    the defining sibling so the runtime loader and the gate agree.  ``body``
    is the whole parsed declaration step without ``prose_only`` and without
    ``order``, so the identity rule can tell a prose edit from an unchanged
    step and a layout-only move into a release file (which adds ``order``)
    is not an edit; ``prose_only`` is the explicit reviewed marker that lets
    a prose edit keep its id.
    """

    id: str
    step_class: object
    content_check: object
    package_minimum: object = None
    supersedes: object = None
    prose_only: object = None
    body: object = None
    source: str = ""


def _is_module_manifest_path(path: str) -> bool:
    """Return whether the path is a module manifest or its bundled snapshot."""
    return path.endswith(MODULE_MANIFEST_FILENAME) and path.startswith(MODULE_MANIFEST_ROOTS)


def _module_vintage(content: str, label: str) -> ModuleVintage | None:
    """Parse a manifest's ``contract_vintage`` block; a malformed block fails closed."""
    if not content:
        return None
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse module manifest {label}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"module manifest {label} must be a mapping")
    raw = data.get("contract_vintage")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise VintageError(f"module manifest {label} contract_vintage must be a mapping")
    minimum = raw.get("minimum")
    if minimum is not None and not isinstance(minimum, str):
        raise VintageError(f"module manifest {label} contract_vintage.minimum must be a string")
    steps_raw = raw.get("manual_adoption_steps", [])
    if steps_raw is None:
        steps_raw = []
    if not isinstance(steps_raw, list) or any(not isinstance(step, str) for step in steps_raw):
        raise VintageError(
            f"module manifest {label} contract_vintage.manual_adoption_steps "
            "must be a list of strings"
        )
    step_id = raw.get("id")
    if step_id is not None and (not isinstance(step_id, str) or not step_id):
        raise VintageError(
            f"module manifest {label} contract_vintage.id must be a non-empty string"
        )
    return ModuleVintage(id=step_id, minimum=minimum, text=tuple(steps_raw))


def _manifest_vintage_at(commit: str, path: str) -> ModuleVintage | None:
    # Memoized: the sweep lookups revisit the same (commit, path)
    # pairs from several roots, and every miss costs a YAML parse.
    key = (commit, path)
    if key not in _MANIFEST_VINTAGES_AT:
        _MANIFEST_VINTAGES_AT[key] = _module_vintage(
            _file_at_commit(commit, path), f"{path} at {commit[:12]}"
        )
    return _MANIFEST_VINTAGES_AT[key]


def _manifest_ids_at(commit: str, path: str) -> set[str]:
    vintage = _manifest_vintage_at(commit, path)
    return {vintage.id} if vintage is not None and vintage.id is not None else set()


def _manifest_module_name(path: str) -> str:
    """Return the module a manifest path belongs to (source and snapshot share it)."""
    return Path(path).parent.name


def _manifest_paths_present_at(commit: str) -> tuple[str, ...]:
    cached = _MANIFEST_PATHS_AT.get(commit)
    if cached is None:
        output = _git("ls-tree", "-r", "--name-only", commit)
        cached = tuple(line for line in output.splitlines() if _is_module_manifest_path(line))
        _MANIFEST_PATHS_AT[commit] = cached
    return cached


def _declaration_exists_at(commit: str) -> bool:
    """Return whether the declaration index exists in ``commit``'s tree."""
    return _path_exists_at(commit, DECLARATION_PATH)


def _declaration_value_at(commit: str, field: str) -> object:
    """Return one declaration-index value at ``commit`` (None when absent)."""
    key = (commit, field)
    if key not in _DECLARATION_VALUES_AT:
        content = _file_at_commit(commit, DECLARATION_PATH)
        if not content:
            _DECLARATION_VALUES_AT[key] = None
        else:
            try:
                data = _safe_load(content)
            except yaml.YAMLError as error:
                raise VintageError(
                    f"cannot parse {DECLARATION_PATH} at {commit[:12]}: {error}"
                ) from None
            if not isinstance(data, dict):
                raise VintageError(f"{DECLARATION_PATH} at {commit[:12]} must be a mapping")
            _DECLARATION_VALUES_AT[key] = data.get(field)
    return _DECLARATION_VALUES_AT[key]


def _declaration_field_at(commit: str, field: str) -> bool:
    """Return whether ``commit``'s declaration activates ``field``'s rule."""
    return _declaration_value_at(commit, field) is not None


def _index_declares_field(field: str) -> bool:
    """Return whether the staged declaration index activates ``field``'s rule."""
    content = _file_in_index(DECLARATION_PATH)
    if not content:
        return False
    try:
        data = _safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} in the index: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} in the index must be a mapping")
    return field in data


def _effective_floor(head: str) -> str | None:
    """
    Return the review-boundary floor for ``head``.

    The declared direct-upgrade floor wins; a head predating the field
    falls back to the literal 0.90.0 boundary when its tag resolves.  One
    effective floor drives endpoint admission, alias sweeps, and published
    snapshot selection alike.
    """
    declared = _declaration_value_at(head, DIRECT_UPGRADE_FLOOR_FIELD)
    if isinstance(declared, str) and declared:
        return declared
    return "0.90.0" if _cached_tag_commit("0.90.0") is not None else None


def _sweep_start(revision: str, head: str) -> str | None:
    """
    Return the oldest revision the ever-declared sweep may read for ``revision``.

    The sweep starts at the effective floor's published tag when that tag
    is an ancestor of both the compared revision and ``head``, and only
    descendants of the floor are read.  Without a resolvable floor tag (a
    fixture) it reads from the root; the range walker refuses a declared
    floor whose tag is unavailable or whose base predates it.
    """
    floor = _effective_floor(head)
    if floor is None:
        return None
    tag = _cached_tag_commit(floor)
    if tag is None or not _is_ancestor(tag, head):
        return None
    return tag if _is_ancestor(tag, revision) else revision


_TAG_COMMITS: dict[str, str | None] = {}
_ALL_TAGS: frozenset[str] | None = None


def _cached_tag_commit(tag: str) -> str | None:
    """Return the commit ``tag`` names, memoized (tags are immutable here)."""
    global _ALL_TAGS
    if tag not in _TAG_COMMITS:
        if _ALL_TAGS is None:
            _ALL_TAGS = frozenset(_git("tag", "--list").splitlines())
        _TAG_COMMITS[tag] = _tag_commit(tag) if tag in _ALL_TAGS else None
    return _TAG_COMMITS[tag]


def _dotted_version(value: object) -> tuple[int, ...] | None:
    """Return ``value`` as a version tuple, or None when it is not dotted-numeric."""
    if not isinstance(value, str) or not value:
        return None
    parts = value.split(".")
    if any(not part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def _step_minimum(step: DeclaredStep) -> object:
    """Return a step body's declared ``minimum`` value."""
    return step.body.get("minimum") if isinstance(step.body, dict) else None


def _superseded_bare_ids(bodies: dict[str, DeclaredStep]) -> set[str]:
    """Return bare step ids another declared step supersedes."""
    superseded: set[str] = set()
    for step in bodies.values():
        raw = step.supersedes
        if not isinstance(raw, list):
            continue
        for entry in raw:
            if isinstance(entry, str) and entry:
                bare = entry.split("/")[-1]
                if bare != step.id:
                    superseded.add(bare)
    return superseded


def _eligible_tag_stems(
    floor: object = None,
    identity_since: object = None,
    head_rev: str | tuple[str, ...] | None = None,
) -> list[tuple[str, str]]:
    """
    Return ``(stem, tag commit)`` for eligible published tag snapshots.

    Only dotted-version tags at or after the direct-upgrade floor (and the
    step-identity boundary, when known) and ancestral to ``head_rev``
    qualify: obligations from releases before the floor retire with the
    floor, and a head that predates a tag cannot owe it anything.
    """
    global _ALL_TAGS
    if _ALL_TAGS is None:
        _ALL_TAGS = frozenset(_git("tag", "--list").splitlines())
    thresholds = [
        value
        for value in (_dotted_version(floor), _dotted_version(identity_since))
        if value is not None
    ]
    threshold = max(thresholds) if thresholds else None
    eligible: list[tuple[str, str]] = []
    for stem in sorted(_ALL_TAGS):
        stem_tuple = _dotted_version(stem)
        if stem_tuple is None:
            continue
        if threshold is not None and stem_tuple < threshold:
            continue
        tag_commit = _cached_tag_commit(stem)
        if tag_commit is None:
            continue
        if head_rev is not None:
            heads = (head_rev,) if isinstance(head_rev, str) else head_rev
            if not any(_is_ancestor(tag_commit, rev) for rev in heads):
                continue
        eligible.append((stem, tag_commit))
    return eligible


def _shipping_stem(
    present_stems: set[str],
    version: str | None,
    head_rev: str | tuple[str, ...] | None = None,
    *,
    exact_tag: bool = True,
) -> str | None:
    """
    Return the release stem currently shipping, or None when none qualifies.

    The shipping release is ``VERSION`` itself while its file is untagged,
    and also when the compared head is exactly its tagged candidate; before
    the version stamp it is the smallest untagged stem above ``VERSION``
    (the release in progress).  With no ``VERSION`` (fixtures) it is the
    smallest untagged stem present.
    """
    if exact_tag and version and head_rev and _cached_tag_commit(version) == head_rev:
        # The compared head is the exact tagged candidate: its own release
        # file ships at this head even though the tag now exists.
        return version

    def _published_at(stem: str) -> bool:
        tag = _cached_tag_commit(stem)
        if tag is None:
            return False
        # A tag on a descendant does not publish the stem yet at this head:
        # replaying the verified pre-tag tip keeps its credit.  For a staged
        # merge every parent counts: a tag reachable from any parent is
        # already published for the resolution.
        if head_rev is None:
            return True
        heads = (head_rev,) if isinstance(head_rev, str) else head_rev
        return any(_is_ancestor(tag, rev) for rev in heads)

    untagged = {s for s in present_stems if not _published_at(s)}
    if not untagged:
        return None
    version_tuple = _dotted_version(version) if version else None
    if version_tuple is None:
        return min(untagged, key=lambda s: _dotted_version(s) or ())
    if version in untagged:
        return version
    above = [s for s in untagged if (_dotted_version(s) or ()) > version_tuple]
    return min(above, key=lambda s: _dotted_version(s) or ()) if above else None


def _eligible_step_ids(
    bodies: dict[str, DeclaredStep],
    *,
    version: str | None,
    floor: object,
    present_stems: set[str] | None = None,
    head_rev: str | tuple[str, ...] | None = None,
    exact_tag: bool = True,
) -> set[str]:
    """
    Return ids of steps that may credit a contract change.

    A credited step must be active in the shipping release: filed in the
    shipping release file (never a published/tagged one, except the exact
    tagged candidate at its own head), at or above the direct-upgrade
    floor, and not superseded by another declared step.  Inline legacy
    declarations have no release file, so only the floor and supersession
    tests apply.
    """
    superseded = _superseded_bare_ids(bodies)
    floor_tuple = _dotted_version(floor)
    if present_stems is None:
        present_stems = {
            Path(step.source).stem
            for step in bodies.values()
            if step.source and step.source != DECLARATION_PATH
        }
    shipping = _shipping_stem(present_stems, version, head_rev, exact_tag=exact_tag)
    eligible: set[str] = set()
    for step_id, step in bodies.items():
        if step_id in superseded:
            continue
        if step.source and step.source != DECLARATION_PATH:
            if shipping is None or Path(step.source).stem != shipping:
                continue
        minimum = _dotted_version(_step_minimum(step))
        if floor_tuple is not None and minimum is not None and minimum < floor_tuple:
            continue
        eligible.add(step_id)
    return eligible


def _published_step_ids(bodies: dict[str, DeclaredStep]) -> set[str]:
    """
    Return ids declared in a published release.

    A step is published when its release file's stem names a tag in this
    repository, or (inline layout) its ``minimum`` release is tagged.
    """
    published: set[str] = set()
    for step_id, step in bodies.items():
        if step.source and step.source != DECLARATION_PATH:
            if _cached_tag_commit(Path(step.source).stem) is not None:
                published.add(step_id)
        else:
            minimum = _step_minimum(step)
            if isinstance(minimum, str) and _cached_tag_commit(minimum) is not None:
                published.add(step_id)
    return published


def _index_declaration_value(field: str) -> object:
    """Return one declaration-index value from the staged index."""
    content = _file_in_index(DECLARATION_PATH)
    if not content:
        return None
    try:
        data = _safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} in the index: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} in the index must be a mapping")
    return data.get(field)


def _release_of_step(step: DeclaredStep) -> str | None:
    """Return the release naming a step: its file stem, else its minimum."""
    if step.source and step.source != DECLARATION_PATH:
        return Path(step.source).stem
    minimum = _step_minimum(step)
    return minimum if isinstance(minimum, str) else None


def _published_tag_steps(
    floor: object = None, identity_since: object = None, head_rev: str | None = None
) -> dict[tuple[str, str], DeclaredStep]:
    """
    Return ``(release, bare id) -> step`` for every eligible published snapshot.

    Each eligible tag's tree is parsed once (cached per revision) and
    filtered to the steps that release shipped.
    """
    snapshot: dict[tuple[str, str], DeclaredStep] = {}
    for stem, tag_commit in _eligible_tag_stems(floor, identity_since, head_rev):
        for step_id, step in _declared_step_bodies_at(tag_commit).items():
            if _release_of_step(step) == stem:
                snapshot[(stem, step_id)] = step
    return snapshot


def _ever_step_ids(commit: str, start: str | None) -> frozenset[str]:
    """
    Return every project step id declared at ``commit`` or in ``start..commit``.

    The sweep walks only declaration-touching revisions in the bounded range
    (from the floor tag when available), so a retired id stays in the alias
    namespace without reading pre-floor history.
    """
    key = (start, commit)
    cached = _EVER_STEP_IDS.get(key)
    if cached is not None:
        return cached
    ids: set[str] = set(_declared_step_ids_at(commit))
    if start is not None and start != commit:
        ids.update(_declared_step_ids_at(start))
    for sha in _commits_touching(start, commit, (DECLARATION_PATH, DECLARATION_RELEASES_PATH)):
        if start is not None and not _is_ancestor(start, sha):
            continue
        for path, content in _declaration_contents_at(sha, validate=False):
            ids.update(_declared_step_bodies(content, f"{path} at {sha[:12]}"))
    cached = frozenset(ids)
    _EVER_STEP_IDS[key] = cached
    return cached


def _tree_declared_module_ids_at(
    commit: str, *, exclude_module: str | None = None
) -> frozenset[str]:
    """Return the module step ids declared at ``commit`` by either source."""
    from _vintage_module_vintages import _tree_module_vintages_at  # noqa: PLC0415

    return frozenset(
        vintage.id
        for module, vintages in _tree_module_vintages_at(commit).items()
        if module != exclude_module
        for vintage in vintages
        if vintage.id is not None
    )


def _index_declared_module_ids(*, exclude_module: str | None = None) -> frozenset[str]:
    """Return the module step ids declared in the index by either source."""
    from _vintage_module_vintages import _index_module_vintages  # noqa: PLC0415

    return frozenset(
        vintage.id
        for module, vintages in _index_module_vintages().items()
        if module != exclude_module
        for vintage in vintages
        if vintage.id is not None
    )


def _foreign_declared_step_ids(commit: str, path: str, start: str | None = None) -> frozenset[str]:
    """
    Every step id another source has declared at or within the sweep to ``commit``.

    Applied state may carry adopted legacy ids from older writers in one
    namespace, so an id another declaration ever used cannot name a new step:
    a project that adopted the other step would pass the new one without
    doing it (new writers record release-keyed version keys).
    """
    from _vintage_module_vintages import _ever_module_map  # noqa: PLC0415

    module_ids = _ever_module_map(commit, start)
    if _is_declaration_path(path):
        return frozenset(step_id for ids in module_ids.values() for step_id in ids)
    own_module = _manifest_module_name(path)
    ids: set[str] = set(_ever_step_ids(commit, start))
    for module_name, module_step_ids in module_ids.items():
        if module_name != own_module:
            ids.update(module_step_ids)
    return frozenset(ids)


def _declared_step_ids(content: str, label: str) -> set[str]:
    """Parse a declaration's step ids; a malformed declaration fails closed."""
    return set(_declared_step_bodies(content, label))


def _declared_step_bodies(content: str, label: str) -> dict[str, DeclaredStep]:
    """
    Parse every declared step body for the class rule.

    A malformed declaration fails closed, as the id-only parser does; a step
    body's class and check stay raw so the rule can report the exact defect
    against the step that declares it.
    """
    if not content:
        return {}
    try:
        data = _safe_load(content)
    except yaml.YAMLError as error:
        raise VintageError(f"cannot parse {DECLARATION_PATH} {label}: {error}") from None
    if not isinstance(data, dict):
        raise VintageError(f"{DECLARATION_PATH} {label} must be a mapping")
    steps = data.get("steps")
    if steps is None and "module_steps" in data:
        steps = []
    if not isinstance(steps, list):
        raise VintageError(f"{DECLARATION_PATH} {label} must declare a 'steps' list")

    declared: dict[str, DeclaredStep] = {}
    for step in steps:
        if not isinstance(step, dict):
            continue
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id:
            continue
        prose_only = step.get("prose_only")
        if "prose_only" in step and not isinstance(prose_only, bool):
            raise VintageError(
                f"{DECLARATION_PATH} {label} step {step_id!r} prose_only must be a boolean"
            )
        declared[step_id] = DeclaredStep(
            id=step_id,
            step_class=step.get("class"),
            content_check=step.get("content_check"),
            package_minimum=step.get("package_minimum"),
            supersedes=step.get("supersedes"),
            prose_only=prose_only,
            body={key: value for key, value in step.items() if key not in {"prose_only", "order"}},
        )
    return declared


def _aggregate_step_bodies(
    contents: list[tuple[str, str]], label_suffix: str
) -> dict[str, DeclaredStep]:
    """Merge step bodies across declaration sources, failing on a duplicate id."""
    declared: dict[str, DeclaredStep] = {}
    for path, content in contents:
        for step_id, step in _declared_step_bodies(content, f"{path} {label_suffix}").items():
            if step_id in declared:
                raise VintageError(
                    f"step id {step_id!r} is declared twice in the {DECLARATION_PATH} "
                    f"declaration {label_suffix} (again in {path})"
                )
            step = DeclaredStep(
                id=step.id,
                step_class=step.step_class,
                content_check=step.content_check,
                package_minimum=step.package_minimum,
                supersedes=step.supersedes,
                prose_only=step.prose_only,
                body=step.body,
                source=path,
            )
            declared[step_id] = step
    return declared


def _declared_step_bodies_at(commit: str) -> dict[str, DeclaredStep]:
    cached = _DECLARATION_STEPS_AT.get(commit)
    if cached is None:
        cached = _aggregate_step_bodies(_declaration_contents_at(commit), f"at {commit[:12]}")
        _DECLARATION_STEPS_AT[commit] = cached
    return cached


def _index_declared_step_bodies() -> dict[str, DeclaredStep]:
    return _aggregate_step_bodies(_declaration_contents_in_index(), "in the index")


def _index_new_declaration_step_ids(
    revisions: tuple[str, ...], starts: tuple[str | None, ...] | None = None
) -> set[str]:
    """Return the ids the index declares that no compared revision ever did (within sweep)."""
    historical: set[str] = set()
    for index, revision in enumerate(revisions):
        start = starts[index] if starts is not None else None
        historical |= _ever_step_ids(revision, start)
    return set(_index_declared_step_bodies()) - historical


def _declared_step_ids_at(commit: str) -> set[str]:
    cached = _DECLARED_STEP_IDS_AT.get(commit)
    if cached is None:
        cached = frozenset(_declared_step_bodies_at(commit))
        _DECLARED_STEP_IDS_AT[commit] = cached
    return set(cached)


def _index_declared_step_ids() -> set[str]:
    return set(_index_declared_step_bodies())


def _source_reference_path(module_name: str) -> str:
    """Return the repo path that best names a declaration source."""
    if not module_name:
        return DECLARATION_PATH
    return f"quickscale_modules/{module_name}/{MODULE_MANIFEST_FILENAME}"
