"""Contract-version scalar and version-keyed adoption helpers.

The scalar stored on project state names the release up to which every
applicable contract step is recorded.  Parsing carries it verbatim and
never derives it; derivation and pending computation are pure helpers
over the loaded declaration, the installed modules, and the recorded
tokens.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pytest
import yaml

from quickscale_core.contracts.adoption_verification import (
    derive_contract_version,
    effective_contract_version,
    merged_contract_version,
    pending_contract_steps,
    qualifying_legacy_aliases,
    recorded_token_credits,
    step_applies_to_installed_modules,
)
from quickscale_core.manifest import (
    ContractVintage,
    ProjectContractStep,
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.project_state import ProjectStateManager
from quickscale_core.schema.state_schema import (
    ProjectState,
    QuickScaleState,
    StateError,
    StateManager,
    build_state_payload,
    parse_state_document,
)

_FLOOR = "0.90.0"


def _step(
    step_id: str,
    minimum: str,
    *,
    supersedes: tuple[str, ...] = (),
    supersedes_version_keys: tuple[str, ...] = (),
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum=minimum,
        title=f"Adopt {step_id}",
        step_class="manual",
        manual_adoption_steps=[f"Complete {step_id}."],
        supersedes=supersedes,
        supersedes_version_keys=supersedes_version_keys,
    )


def _vintage(module: str, step_id: str, minimum: str) -> ContractVintage:
    return ContractVintage(
        minimum=minimum,
        manual_adoption_steps=[f"Complete {step_id}."],
        id=step_id,
        module=module,
        version_key=f"{minimum}/{module}/{step_id}",
    )


_PRE_FLOOR = _step("pre-floor-step", "0.89.0")
_CURRENT_A = _step("current-step-a", "0.90.0")
_CURRENT_B = _step("current-step-b", "0.90.0")
_SUPERSEDED = _step("superseded-step", "0.90.0")
_REPLACEMENT = _step("replacement-step", "0.91.0", supersedes=("superseded-step",))
_NEXT = _step("next-step", "0.91.0")
_STEPS = (_PRE_FLOOR, _CURRENT_A, _CURRENT_B, _SUPERSEDED, _REPLACEMENT, _NEXT)
_ORG_VINTAGE = _vintage("orgs", "orgs-check-step", "0.89.0")


def _subject_ids(
    subjects: Iterable[ProjectContractStep | ContractVintage],
) -> list[str]:
    return [str(subject.id) for subject in subjects]


def _state(
    *,
    contract_version: str | None = None,
    adopted: tuple[str, ...] = (),
) -> QuickScaleState:
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="versionprobe",
            package="versionprobe",
            theme="showcase_react",
            project_contract=_FLOOR,
            contract_version=contract_version,
            adopted_contract_steps=list(adopted),
            created_at="2025-01-01T00:00:00",
            last_applied="2025-01-01T00:00:00",
        ),
        modules={},
    )


# ---------------------------------------------------------------------------
# State storage: round-trip, omission, validation, materialization
# ---------------------------------------------------------------------------


def test_contract_version_round_trips_through_save_and_load(
    tmp_path: Path,
) -> None:
    manager = StateManager(tmp_path)
    manager.save(_state(contract_version="0.90.0"))

    loaded = manager.load()

    assert loaded is not None
    assert loaded.project.contract_version == "0.90.0"
    raw = yaml.safe_load(manager.state_file.read_text())
    assert raw["project"]["contract_version"] == "0.90.0"


def test_contract_version_is_omitted_when_unset(tmp_path: Path) -> None:
    state = _state()
    assert "contract_version" not in build_state_payload(state)["project"]

    manager = StateManager(tmp_path)
    manager.save(state)
    raw = yaml.safe_load(manager.state_file.read_text())

    assert "contract_version" not in raw["project"]


def test_legacy_state_without_contract_version_loads_as_none() -> None:
    state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "legacy",
                "package": "legacy",
                "theme": "showcase_react",
                "project_contract": "0.90.0",
                "adopted_contract_steps": ["current-step-a", "current-step-b"],
                "created_at": "2025-01-01T00:00:00",
                "last_applied": "2025-01-01T00:00:00",
            },
            "modules": {},
        }
    )

    # Parsing is pure: a fully recorded floor ledger still loads with no
    # scalar; derivation is the helpers' job, not the parser's.
    assert state.project.contract_version is None


@pytest.mark.parametrize(
    "value",
    [0.9, 190, True, "1", "", "v0.90.0", "0.90.x", "0.90.0-rc1"],
)
def test_invalid_contract_version_refuses_state_loading(value: object) -> None:
    with pytest.raises(StateError, match="contract_version"):
        parse_state_document(
            {
                "version": "1",
                "project": {
                    "slug": "bad",
                    "package": "bad",
                    "theme": "showcase_react",
                    "contract_version": value,
                },
                "modules": {},
            }
        )


@pytest.mark.parametrize("value", ["0.90.0", "0.90", "1.2.3.4"])
def test_dotted_contract_version_loads_verbatim(value: str) -> None:
    state = parse_state_document(
        {
            "version": "1",
            "project": {
                "slug": "ok",
                "package": "ok",
                "theme": "showcase_react",
                "contract_version": value,
            },
            "modules": {},
        }
    )

    assert state.project.contract_version == value


def test_unquoted_yaml_version_scalar_refuses_loading(tmp_path: Path) -> None:
    state_dir = tmp_path / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: floaty\n"
        "  package: floaty\n"
        "  theme: showcase_react\n"
        "  contract_version: 0.90\n"
        "  created_at: '2025-01-01T00:00:00'\n"
        "  last_applied: '2025-01-01T00:00:00'\n"
        "modules: {}\n"
    )

    with pytest.raises(StateError, match="contract_version"):
        StateManager(tmp_path).load()


def test_materialization_carries_stored_contract_version(
    tmp_path: Path,
) -> None:
    (tmp_path / "quickscale.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myproject\n"
        "  package: myproject\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
    )
    quickscale_dir = tmp_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        "version: '1'\n"
        "project:\n"
        "  slug: myproject\n"
        "  package: myproject\n"
        "  theme: showcase_react\n"
        "  project_contract: '0.90.0'\n"
        "  contract_version: '0.90.0'\n"
        "  adopted_contract_steps:\n"
        "    - current-step-a\n"
        "  created_at: '2024-06-15T10:30:00'\n"
        "  last_applied: '2024-12-01T14:45:00'\n"
    )
    (quickscale_dir / "config.yml").write_text(
        "default_remote: https://github.com/Experto-AI/quickscale.git\nmodules: {}\n"
    )

    result = ProjectStateManager(tmp_path).materialize_authoritative_state()

    assert result is not None
    assert result.project.contract_version == "0.90.0"
    reloaded = StateManager(tmp_path).load()
    assert reloaded is not None
    assert reloaded.project.contract_version == "0.90.0"


def test_resaving_a_loaded_state_is_byte_identical(tmp_path: Path) -> None:
    manager = StateManager(tmp_path)
    manager.save(_state(contract_version="0.90.0", adopted=("current-step-a",)))
    first = manager.state_file.read_bytes()

    loaded = manager.load()
    assert loaded is not None
    manager.save(loaded)

    assert manager.state_file.read_bytes() == first


# ---------------------------------------------------------------------------
# Recorded-token crediting
# ---------------------------------------------------------------------------


def test_version_key_and_qualifying_alias_both_credit() -> None:
    aliases = qualifying_legacy_aliases(_STEPS, (_ORG_VINTAGE,))

    assert recorded_token_credits(
        "0.90.0/current-step-a", "current-step-a", ["current-step-a"], aliases
    )
    assert recorded_token_credits(
        "0.90.0/current-step-a",
        "current-step-a",
        ["0.90.0/current-step-a"],
        aliases,
    )
    assert not recorded_token_credits(
        "0.90.0/current-step-a", "current-step-a", ["current-step-b"], aliases
    )
    assert not recorded_token_credits(
        "0.90.0/current-step-a", "current-step-a", ["pre-floor-step"], aliases
    )


def test_ambiguous_bare_alias_refuses_instead_of_first_match() -> None:
    first = _step("shared-name", "0.90.0")
    second = _step("shared-name", "0.91.0")

    with pytest.raises(ValueError, match="Ambiguous legacy contract step"):
        qualifying_legacy_aliases((first, second))
    with pytest.raises(ValueError, match="Ambiguous legacy contract step"):
        derive_contract_version(
            (first, second),
            recorded_steps=["shared-name"],
            direct_upgrade_floor=_FLOOR,
        )


def test_positional_project_state_arguments_keep_their_meaning() -> None:
    project = ProjectState("slug", "pkg", "showcase_react", "0.90.0", ["adopted-id"])

    assert project.adopted_contract_steps == ["adopted-id"]
    assert project.contract_version is None
    payload = build_state_payload(
        QuickScaleState(version="1", project=project, modules={})
    )
    assert payload["project"]["adopted_contract_steps"] == ["adopted-id"]
    assert "contract_version" not in payload["project"]


def test_legacy_id_matching_a_version_key_refuses() -> None:
    beta = _step("beta-step", "0.90.0")
    successor = _step("0.90.0/beta-step", "0.91.0", supersedes=("0.90.0/beta-step",))

    with pytest.raises(ValueError, match="collide with a version key"):
        qualifying_legacy_aliases((beta, successor))
    with pytest.raises(ValueError, match="collide with a version key"):
        derive_contract_version(
            (beta, successor),
            recorded_steps=["0.90.0/beta-step"],
            direct_upgrade_floor=_FLOOR,
        )


def test_same_release_version_key_collision_refuses() -> None:
    first = _step("first", "0.90.0")
    namesake = _step("0.90.0/first", "0.90.0")

    with pytest.raises(ValueError, match="collide with a version key"):
        qualifying_legacy_aliases((first, namesake))


def test_duplicate_derived_version_key_refuses() -> None:
    project = _step("orgs/boundary", "0.90.0")
    vintage = _vintage("orgs", "boundary", "0.90.0")

    with pytest.raises(ValueError, match="Duplicate contract version key"):
        qualifying_legacy_aliases((project,), (vintage,))
    with pytest.raises(ValueError, match="Duplicate contract version key"):
        derive_contract_version(
            (project,),
            (vintage,),
            recorded_steps=["orgs/boundary"],
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )


def test_duplicate_version_key_on_id_less_vintages_refuses() -> None:
    # The loader requires vintage ids, so an ID-less entry with an
    # explicit version key is reachable only with constructed inputs;
    # two such entries sharing a key must refuse instead of letting one
    # recorded token credit both.
    first = ContractVintage(
        minimum="0.90.0",
        manual_adoption_steps=["Complete the first step."],
        id=None,
        module="orgs",
        version_key="0.90.0/orgs/shared",
    )
    second = ContractVintage(
        minimum="0.90.0",
        manual_adoption_steps=["Complete the second step."],
        id=None,
        module="orgs",
        version_key="0.90.0/orgs/shared",
    )

    with pytest.raises(ValueError, match="Duplicate contract version key"):
        qualifying_legacy_aliases((), (first, second))
    with pytest.raises(ValueError, match="Duplicate contract version key"):
        derive_contract_version(
            (),
            (first, second),
            recorded_steps=["0.90.0/orgs/shared"],
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )


def test_id_less_vintage_without_a_version_key_stays_pending() -> None:
    vintage = ContractVintage(
        minimum="0.90.0",
        manual_adoption_steps=["Complete the step."],
        id=None,
        module="orgs",
        version_key="",
    )

    assert (
        derive_contract_version(
            (),
            (vintage,),
            recorded_steps=["0.90.0/orgs/shared"],
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )
        is None
    )
    pending = pending_contract_steps(
        (),
        (vintage,),
        recorded_steps=["0.90.0/orgs/shared"],
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )
    assert pending == (vintage,)


def test_untagged_module_vintage_refuses_instead_of_dropping() -> None:
    untagged = ContractVintage(
        minimum="0.89.0",
        manual_adoption_steps=["Complete the untagged step."],
        id="untagged-step",
    )

    with pytest.raises(ValueError, match="tagged with their module"):
        derive_contract_version(
            _STEPS,
            (untagged,),
            direct_upgrade_floor=_FLOOR,
        )


def test_ambiguous_alias_is_not_in_the_qualifying_set() -> None:
    aliases = qualifying_legacy_aliases(_STEPS)

    assert "current-step-a" in aliases
    assert not recorded_token_credits(
        "0.90.0/current-step-a", "current-step-a", ["current-step-a"], ()
    )


# ---------------------------------------------------------------------------
# Derivation: contiguous completion from the floor
# ---------------------------------------------------------------------------


def test_fresh_floor_ledger_derives_the_floor_release() -> None:
    # The ledger records the applicable floor steps only: no pre-floor
    # ids and no superseded ids.
    derived = derive_contract_version(
        _STEPS,
        recorded_steps=["current-step-a", "current-step-b"],
        direct_upgrade_floor=_FLOOR,
    )

    assert derived == "0.90.0"


def test_partially_recorded_floor_release_derives_none() -> None:
    derived = derive_contract_version(
        _STEPS,
        recorded_steps=["current-step-a"],
        direct_upgrade_floor=_FLOOR,
    )

    assert derived is None


def test_complete_later_release_does_not_hide_a_floor_gap() -> None:
    # Every 0.91.0 step is recorded, but current-step-a is missing: the
    # walk stops at the floor and derives nothing.
    derived = derive_contract_version(
        _STEPS,
        recorded_steps=[
            "current-step-b",
            "replacement-step",
            "next-step",
        ],
        direct_upgrade_floor=_FLOOR,
    )

    assert derived is None


def test_version_key_tokens_derive_the_same_release() -> None:
    derived = derive_contract_version(
        _STEPS,
        recorded_steps=["0.90.0/current-step-a", "0.90.0/current-step-b"],
        direct_upgrade_floor=_FLOOR,
    )

    assert derived == "0.90.0"


def test_superseded_step_needs_no_record_to_complete_its_release() -> None:
    pending = pending_contract_steps(
        _STEPS,
        recorded_steps=["current-step-a", "current-step-b"],
        direct_upgrade_floor=_FLOOR,
        installed_version="0.90.0",
    )

    assert pending == ()


def test_resolved_version_key_supersession_retires_its_target() -> None:
    successor = _step(
        "keyed-successor",
        "0.91.0",
        supersedes_version_keys=("0.90.0/current-step-b",),
    )
    steps = (_CURRENT_A, _CURRENT_B, successor)

    derived = derive_contract_version(
        steps,
        recorded_steps=["current-step-a"],
        direct_upgrade_floor=_FLOOR,
    )
    pending = pending_contract_steps(
        steps,
        recorded_steps=["current-step-a"],
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )

    assert derived == "0.90.0"
    assert pending == ()


# ---------------------------------------------------------------------------
# Pending: both sides of the scalar, capped at the installed version
# ---------------------------------------------------------------------------


def test_pending_returns_exactly_the_missing_gap_step() -> None:
    pending = pending_contract_steps(
        _STEPS,
        recorded_steps=[
            "current-step-b",
            "replacement-step",
            "next-step",
        ],
        direct_upgrade_floor=_FLOOR,
        installed_version="0.91.0",
    )

    assert _subject_ids(pending) == ["current-step-a"]


def test_pending_is_capped_at_the_installed_version() -> None:
    recorded = ["current-step-a", "current-step-b"]

    at_floor = pending_contract_steps(
        _STEPS,
        recorded_steps=recorded,
        direct_upgrade_floor=_FLOOR,
        installed_version="0.90.0",
    )
    at_next = pending_contract_steps(
        _STEPS,
        recorded_steps=recorded,
        direct_upgrade_floor=_FLOOR,
        installed_version="0.91.0",
    )

    assert at_floor == ()
    assert _subject_ids(at_next) == ["replacement-step", "next-step"]


def test_installed_pin_alone_never_advances_the_derivation() -> None:
    # No recorded tokens: derivation stays empty however high the pin,
    # and every applicable step at or below the pin remains pending.
    assert (
        derive_contract_version(_STEPS, recorded_steps=(), direct_upgrade_floor=_FLOOR)
        is None
    )
    pending = pending_contract_steps(
        _STEPS,
        recorded_steps=(),
        direct_upgrade_floor=_FLOOR,
        installed_version="99.0.0",
    )

    assert _subject_ids(pending) == [
        "current-step-a",
        "current-step-b",
        "replacement-step",
        "next-step",
    ]


def test_module_joined_after_its_release_surfaces_its_vintage() -> None:
    recorded = ["current-step-a", "current-step-b"]

    before = pending_contract_steps(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=recorded,
        installed_modules=(),
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )
    after = pending_contract_steps(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=recorded,
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )

    assert before == ()
    assert _subject_ids(after) == ["orgs-check-step"]
    # The below-floor vintage enters the derivation walk at its own
    # release: uncredited, it stops advancement instead of letting the
    # scalar pass it; recording it lets the walk complete the floor.
    assert (
        derive_contract_version(
            _STEPS,
            (_ORG_VINTAGE,),
            recorded_steps=recorded,
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )
        is None
    )
    assert (
        derive_contract_version(
            _STEPS,
            (_ORG_VINTAGE,),
            recorded_steps=[*recorded, "orgs-check-step"],
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )
        == "0.90.0"
    )


def test_module_vintage_credited_by_alias_or_version_key() -> None:
    by_alias = pending_contract_steps(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=["current-step-a", "current-step-b", "orgs-check-step"],
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )
    by_key = pending_contract_steps(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=[
            "current-step-a",
            "current-step-b",
            "0.89.0/orgs/orgs-check-step",
        ],
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
        installed_version=_FLOOR,
    )

    assert by_alias == ()
    assert by_key == ()


def test_uncredited_installed_vintage_blocks_scalar_advancement() -> None:
    # Every applicable project step through 0.91.0 is recorded, but the
    # installed orgs vintage is not: the scalar must not advance past
    # it, an already stored scalar is never lowered, and recording the
    # vintage lets the derivation complete.
    recorded = [
        "current-step-a",
        "current-step-b",
        "replacement-step",
        "next-step",
    ]

    derived = derive_contract_version(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=recorded,
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
    )
    pending = pending_contract_steps(
        _STEPS,
        (_ORG_VINTAGE,),
        recorded_steps=recorded,
        installed_modules=("orgs",),
        direct_upgrade_floor=_FLOOR,
        installed_version="0.91.0",
    )

    assert derived is None
    assert merged_contract_version("0.90.0", derived) == "0.90.0"
    assert _subject_ids(pending) == ["orgs-check-step"]
    assert (
        derive_contract_version(
            _STEPS,
            (_ORG_VINTAGE,),
            recorded_steps=[*recorded, "orgs-check-step"],
            installed_modules=("orgs",),
            direct_upgrade_floor=_FLOOR,
        )
        == "0.91.0"
    )


# ---------------------------------------------------------------------------
# Monotonic merge and the pure effective value
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stored", "derived", "expected"),
    [
        (None, None, None),
        ("0.90.0", None, "0.90.0"),
        (None, "0.91.0", "0.91.0"),
        ("0.91.0", "0.90.0", "0.91.0"),
        ("0.90.0", "0.91.0", "0.91.0"),
        ("0.90.0", "0.90.0", "0.90.0"),
    ],
)
def test_merged_contract_version_never_decreases(
    stored: str | None, derived: str | None, expected: str | None
) -> None:
    assert merged_contract_version(stored, derived) == expected


def test_effective_contract_version_is_pure_and_monotonic() -> None:
    recorded_state = _state(
        adopted=("current-step-a", "current-step-b"),
    )
    assert (
        effective_contract_version(recorded_state, _STEPS, direct_upgrade_floor=_FLOOR)
        == "0.90.0"
    )
    # Derivation on read persists nothing.
    assert recorded_state.project.contract_version is None

    stored_ahead = _state(
        contract_version="0.91.0",
        adopted=("current-step-a",),
    )
    assert (
        effective_contract_version(stored_ahead, _STEPS, direct_upgrade_floor=_FLOOR)
        == "0.91.0"
    )
    assert stored_ahead.project.contract_version == "0.91.0"


# ---------------------------------------------------------------------------
# Shipped declaration controls
# ---------------------------------------------------------------------------


def test_shipped_fresh_floor_ledger_derives_the_floor() -> None:
    declaration = load_project_contract_vintage()
    floor = declaration.direct_upgrade_floor
    assert floor == "0.90.0"
    retired_ids = {old for step in declaration.steps for old in step.supersedes}
    recorded = [
        step.id
        for step in declaration.steps
        if step.minimum == floor and step.id not in retired_ids
    ]

    assert (
        derive_contract_version(
            declaration.steps,
            recorded_steps=recorded,
            direct_upgrade_floor=floor,
        )
        == floor
    )
    assert (
        pending_contract_steps(
            declaration.steps,
            recorded_steps=recorded,
            direct_upgrade_floor=floor,
            installed_version=floor,
        )
        == ()
    )


def test_shipped_pending_at_next_release_is_exactly_its_steps() -> None:
    declaration = load_project_contract_vintage()
    floor = declaration.direct_upgrade_floor
    assert floor is not None
    retired_ids = {old for step in declaration.steps for old in step.supersedes}
    recorded = [
        step.id
        for step in declaration.steps
        if step.minimum == floor and step.id not in retired_ids
    ]
    # A 0.91.0 step superseded by a later 0.91.0 declaration is retired
    # from the active window, exactly as today's readers retire it.
    # Order is asserted, not only membership: pending project steps
    # keep the declaration's loaded order. A well-formed sealed-module
    # step whose module this project does not install is inapplicable,
    # so the pending call below (blog and billing installed) excludes
    # the storage sealed step while surfacing the other two.
    expected_next = [
        step.id
        for step in declaration.steps
        if step.minimum == "0.91.0"
        and step.id not in retired_ids
        and step_applies_to_installed_modules(step, ("blog", "billing"))
    ]

    # Sealed-module steps are pending only once their module is installed;
    # installing blog and billing surfaces the two ordinary-settings steps
    # while the storage sealed step stays inapplicable.
    pending = pending_contract_steps(
        declaration.steps,
        recorded_steps=recorded,
        installed_modules=("blog", "billing"),
        direct_upgrade_floor=floor,
        installed_version="0.91.0",
    )

    assert _subject_ids(pending) == expected_next


def test_shipped_module_vintage_surfaces_for_its_installed_module() -> None:
    declaration = load_project_contract_vintage()
    floor = declaration.direct_upgrade_floor
    assert floor is not None
    retired_ids = {old for step in declaration.steps for old in step.supersedes}
    recorded = [
        step.id
        for step in declaration.steps
        if step.minimum == floor and step.id not in retired_ids
    ]
    orgs_vintage = next(
        vintage for vintage in declaration.module_vintages if vintage.module == "orgs"
    )

    pending = pending_contract_steps(
        declaration.steps,
        declaration.module_vintages,
        recorded_steps=recorded,
        installed_modules=("orgs",),
        direct_upgrade_floor=floor,
        installed_version=floor,
    )

    assert _subject_ids(pending) == [orgs_vintage.id]


def test_shipped_gap_fixture_returns_exactly_the_missing_step() -> None:
    declaration = load_project_contract_vintage()
    floor = declaration.direct_upgrade_floor
    assert floor is not None
    retired_ids = {old for step in declaration.steps for old in step.supersedes}
    recorded = {
        step.id
        for step in declaration.steps
        if parse_version_tuple(step.minimum) >= parse_version_tuple(floor)
        and step.id not in retired_ids
    }
    recorded.update(
        str(vintage.id) for vintage in declaration.module_vintages if vintage.id
    )
    recorded.discard("sa486-tenant-isolation-lane-v3")
    installed = tuple(str(vintage.module) for vintage in declaration.module_vintages)

    pending = pending_contract_steps(
        declaration.steps,
        declaration.module_vintages,
        recorded_steps=sorted(recorded),
        installed_modules=installed,
        direct_upgrade_floor=floor,
        installed_version="0.91.0",
    )

    assert _subject_ids(pending) == ["sa486-tenant-isolation-lane-v3"]


def test_shipped_module_pending_follows_release_module_order() -> None:
    declaration = load_project_contract_vintage()
    floor = declaration.direct_upgrade_floor
    assert floor is not None
    retired_ids = {old for step in declaration.steps for old in step.supersedes}
    recorded = [
        step.id
        for step in declaration.steps
        if step.minimum == floor and step.id not in retired_ids
    ]
    installed = tuple(str(vintage.module) for vintage in declaration.module_vintages)

    pending = pending_contract_steps(
        declaration.steps,
        declaration.module_vintages,
        recorded_steps=recorded,
        installed_modules=installed,
        direct_upgrade_floor=floor,
        installed_version=floor,
    )

    assert _subject_ids(pending) == [
        "sa282-backups-pg18-tooling",
        "sa282-social-public-pages",
        "sa280-stripe-webhook-version",
        "sa221-orgs-check-id",
    ]
