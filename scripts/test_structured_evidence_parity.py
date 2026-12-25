"""
Same-fixture parity controls for structured-evidence activation.

One raw declaration fixture drives the gate (shape pass and the range /
staged subprocess), the packaged loader parser, and the runtime reader, so
a verdict divergence between the three is a test failure here rather than
a shipped surprise.  The hermetic-repository builders are reused from
``test_check_project_contract_vintage`` (the fixture-parity precedent of
importing a sibling test module's builders); no second builder is copied.

The parity claimed here is declaration accept/refuse: the gate owns the
declaration policy, the loader owns parseability, and the reader owns
both the marker policy and the per-target content verdict.  Content-only
verdicts the gate never adjudicates (a live ``package_call`` against a
project file, a stale sealed tree) stay reader controls with passing
providers, paired here with the gate accepting the same declaration
shape.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import _vintage_check_modes as check_modes
import pytest
import yaml
from _vintage_manifest import DeclaredStep
from test_check_project_contract_vintage import (
    DECLARATION,
    DECLARATION_RELEASE,
    _commit,
    _git,
    _run,
    _stage,
)

from quickscale_core.contracts.adoption_checks import check_contract_content
from quickscale_core.contracts.adoption_verification import pending_contract_steps
from quickscale_core.manifest._loader_contract_checks import (
    _parse_contract_content_check,
)
from quickscale_core.manifest.schema import (
    ContentCheckTarget,
    ContractContentCheck,
    ProjectContractStep,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SHIPPED_091 = REPO_ROOT / "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml"

_EXISTING_STEP = (
    "  - id: example-existing\n"
    "    order: 0\n"
    "    class: manual\n"
    "    content_check:\n"
    '      path: "modules/billing/src/quickscale_modules_billing/_settings.py"\n'
    '      contains: "BILLING_ENABLED"\n'
    "      requires_modules: [billing]\n"
    "    minimum: '0.90.0'\n"
    "    title: Adopt the existing billing change\n"
    "    adoption_steps:\n"
    "      - Follow the existing adoption step.\n"
)

_INDEX = (
    "step_classes_since: '0.90.0'\n"
    "step_identity_since: '0.90.0'\n"
    "runtime_adoption_since: '0.90.0'\n"
    "structured_evidence_since: '0.91.0'\n"
    "structured_evidence_grandfathered_ids: [example-existing]\n"
)


def _marked_step(
    step_id: str,
    check_lines: str,
    *,
    order: int = 1,
    supersedes: str = "",
) -> str:
    return (
        f"  - id: {step_id}\n"
        f"    order: {order}\n"
        "    class: manual\n"
        "    structured_evidence: true\n"
        + supersedes
        + "    content_check:\n"
        + check_lines
        + "    minimum: '0.90.0'\n"
        "    title: Adopt the new billing change\n"
        "    adoption_steps:\n"
        "      - Follow the new adoption step.\n"
    )


_MARKED_CONTAINS = _marked_step(
    "example-new-marked",
    '      path: "modules/billing/src/quickscale_modules_billing/_settings.py"\n'
    '      contains: "BILLING_ENABLED_V2"\n'
    "      requires_modules: [billing]\n",
)
_MARKED_SEALED = _marked_step(
    "example-new-sealed",
    '      path: "modules/billing/src/quickscale_modules_billing/_settings.py"\n'
    "      requires_modules: [billing]\n",
)


@pytest.fixture
def parity_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a split repo whose index declares the structured-evidence boundary."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            "README.md": "initial\n",
            DECLARATION: _INDEX,
            DECLARATION_RELEASE: "steps:\n" + _EXISTING_STEP,
        },
    )
    return repo, base


def _release(*extra_steps: str) -> str:
    return "steps:\n" + _EXISTING_STEP + "".join(extra_steps)


def test_gate_range_rejects_marked_contains_on_an_embedded_target(
    parity_repository: tuple[Path, str],
) -> None:
    """A marked legacy text check on an embedded target refuses in range mode."""
    repo, base = parity_repository
    _commit(repo, "declare marked contains", {DECLARATION_RELEASE: _release(_MARKED_CONTAINS)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-new-marked" in result.stderr
    assert "embedded" in result.stderr
    assert "Traceback" not in result.stderr


def test_gate_range_accepts_the_grandfathered_same_predicate(
    parity_repository: tuple[Path, str],
) -> None:
    """The unmarked grandfathered embedded predicate keeps its reading."""
    repo, base = parity_repository
    _commit(repo, "touch the readme", {"README.md": "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_gate_range_accepts_a_marked_sealed_target(
    parity_repository: tuple[Path, str],
) -> None:
    """A marked modaless sealed target is a valid declaration shape."""
    repo, base = parity_repository
    _commit(repo, "declare marked sealed", {DECLARATION_RELEASE: _release(_MARKED_SEALED)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_gate_staged_rejects_marked_contains_on_an_embedded_target(
    parity_repository: tuple[Path, str],
) -> None:
    """Staged mode inherits the fresh-only refusal without a second implementation."""
    repo, _base = parity_repository
    _stage(repo, {DECLARATION_RELEASE: _release(_MARKED_CONTAINS)})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-new-marked" in result.stderr
    assert "embedded" in result.stderr


@pytest.mark.parametrize(
    ("supersedes", "diagnostic"),
    [
        ("    supersedes: [missing-step]\n", "supersedes unknown step 'missing-step'"),
        (
            "    supersedes: [example-new-marked]\n",
            "cannot supersede itself",
        ),
        (
            "    supersedes: [example-existing, example-existing]\n",
            "repeats 'example-existing'",
        ),
    ],
)
def test_gate_range_rejects_malformed_supersession_on_a_new_step(
    parity_repository: tuple[Path, str], supersedes: str, diagnostic: str
) -> None:
    """A split declaration's supersession graph refuses through the loader."""
    repo, base = parity_repository
    step = _marked_step(
        "example-new-marked",
        '      path: "modules/billing/src/quickscale_modules_billing/_settings.py"\n'
        "      requires_modules: [billing]\n",
        supersedes=supersedes,
    )
    _commit(repo, "declare malformed supersession", {DECLARATION_RELEASE: _release(step)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert diagnostic in result.stderr
    assert "Traceback" not in result.stderr


def _inline_step(
    step_id: str,
    *,
    supersedes: str = "",
    marked: bool = False,
    sealed: bool = False,
    minimum: str = "0.90.0",
) -> str:
    marker = "    structured_evidence: true\n" if marked else ""
    mode_line = "" if sealed else '      contains: "BILLING_ENABLED"\n'
    return (
        f"  - id: {step_id}\n"
        "    class: manual\n" + marker + supersedes + "    content_check:\n"
        '      path: "modules/billing/_settings.py"\n'
        + mode_line
        + "      requires_modules: [billing]\n"
        + f"    minimum: '{minimum}'\n"
        f"    title: Adopt the {step_id} change\n"
        "    adoption_steps:\n"
        "      - Follow the adoption step.\n"
    )


def _inline_repository(tmp_path: Path, extra_steps: str) -> tuple[Path, str]:
    """Build an inline-layout repo, then commit *extra_steps* as the head."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    existing = _inline_step("example-existing")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: _INDEX + "steps:\n" + existing},
    )
    _commit(
        repo,
        "declare inline steps",
        {DECLARATION: _INDEX + "steps:\n" + existing + extra_steps},
    )
    return repo, base


def test_gate_range_rejects_unknown_supersession_in_an_inline_declaration(
    tmp_path: Path,
) -> None:
    """Inline declarations skip loader validation, so the gate graph refuses."""
    new_step = _inline_step(
        "example-new-marked",
        supersedes="    supersedes: [missing-step]\n",
        marked=True,
        sealed=True,
    )
    repo, base = _inline_repository(tmp_path, new_step)

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "supersedes unknown step 'missing-step'" in result.stderr
    assert "Traceback" not in result.stderr


def test_gate_range_rejects_a_supersession_cycle_in_an_inline_declaration(
    tmp_path: Path,
) -> None:
    """A cycle through second edges refuses in the inline layout too."""

    def cycle_step(step_id: str, other: str) -> str:
        return _inline_step(
            step_id,
            supersedes=f"    supersedes: [example-existing, {other}]\n",
            marked=True,
            sealed=True,
        )

    repo, base = _inline_repository(
        tmp_path,
        cycle_step("example-cycle-a", "example-cycle-b")
        + cycle_step("example-cycle-b", "example-cycle-a"),
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "supersession cycle includes" in result.stderr
    assert "Traceback" not in result.stderr


def test_gate_range_rejects_a_supersession_cycle_on_new_steps(
    parity_repository: tuple[Path, str],
) -> None:
    """Two new steps superseding each other refuse as a cycle."""
    repo, base = parity_repository
    check = (
        '      path: "modules/billing/src/quickscale_modules_billing/_settings.py"\n'
        "      requires_modules: [billing]\n"
    )
    first = _marked_step(
        "example-cycle-a", check, order=1, supersedes="    supersedes: [example-cycle-b]\n"
    )
    second = _marked_step(
        "example-cycle-b", check, order=2, supersedes="    supersedes: [example-cycle-a]\n"
    )
    _commit(
        repo,
        "declare a supersession cycle",
        {DECLARATION_RELEASE: _release(first, second)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "cycle" in result.stderr


def test_gate_shape_pass_is_universal_over_every_compared_step() -> None:
    """The fresh-only refusal needs no new-id eligibility to fire."""
    raw_check = {
        "path": "modules/billing/_settings.py",
        "contains": "BILLING_ENABLED_V2",
        "requires_modules": ["billing"],
    }
    reasons = _gate_shape_reasons(
        {
            "example-existing": _declared("example-existing", raw_check, marked=False),
            "example-new-marked": _declared("example-new-marked", raw_check, marked=True),
        }
    )

    assert len(reasons) == 1
    assert "example-new-marked" in reasons[0]


def _declared(step_id: str, raw_check: dict, *, marked: bool) -> DeclaredStep:
    """Build one gate DeclaredStep from a raw content-check mapping."""
    return DeclaredStep(
        id=step_id,
        step_class="manual",
        content_check=raw_check,
        structured_evidence=marked,
    )


def _gate_shape_reasons(steps: dict[str, DeclaredStep]) -> list[str]:
    return [
        violation.reason
        for violation in check_modes._step_check_shape_violations(
            commit="head", subject="parity", steps=steps
        )
    ]


def _reader_step(
    step_id: str,
    raw_check: dict,
    *,
    marked: bool,
    minimum: str = "0.91.0",
    supersedes: tuple[str, ...] = (),
    supersedes_version_keys: tuple[str, ...] = (),
    version_key: str = "",
) -> ProjectContractStep:
    """Build one reader step by parsing the same raw check the gate reads."""
    return ProjectContractStep(
        id=step_id,
        minimum=minimum,
        title=f"Adopt {step_id}",
        step_class="manual",
        content_check=_parse_contract_content_check(raw_check, "content_check"),
        supersedes=supersedes,
        supersedes_version_keys=supersedes_version_keys,
        version_key=version_key,
        structured_evidence=marked,
    )


def _write_project_file(project: Path, relative: str, content: str) -> None:
    path = project / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _results(step: ProjectContractStep, project: Path, **kwargs: object) -> tuple:
    return check_contract_content(
        step,
        project,
        package="examplepkg",
        **kwargs,  # type: ignore[arg-type]
    )


def test_reader_marks_text_evidence_on_an_embedded_target_failed(
    tmp_path: Path,
) -> None:
    """The marked Billing contains form fails the reader; the grandfathered passes."""
    raw_check = {
        "path": "modules/billing/src/quickscale_modules_billing/_settings.py",
        "contains": "BILLING_ENABLED_V2",
        "requires_modules": ["billing"],
    }
    _write_project_file(
        tmp_path,
        "modules/billing/src/quickscale_modules_billing/_settings.py",
        "BILLING_ENABLED_V2 = True\n",
    )

    grandfathered = _reader_step("example-existing", raw_check, marked=False)
    marked = _reader_step("example-new-marked", raw_check, marked=True)

    assert _results(grandfathered, tmp_path, installed_modules=["billing"])[0].outcome == "passed"
    marked_result = _results(marked, tmp_path, installed_modules=["billing"])[0]
    assert marked_result.outcome == "failed"
    assert "embedded" in marked_result.reason
    assert _gate_shape_reasons(
        {"example-new-marked": _declared("example-new-marked", raw_check, marked=True)}
    )
    assert (
        _gate_shape_reasons(
            {"example-existing": _declared("example-existing", raw_check, marked=False)}
        )
        == []
    )


@pytest.mark.parametrize(
    ("raw_check", "relative", "content"),
    [
        (
            {
                "path": "modules/billing/_settings.py",
                "contains_any": ["BILLING_ENABLED_V2", "BILLING_ENABLED"],
                "requires_modules": ["billing"],
            },
            "modules/billing/_settings.py",
            "BILLING_ENABLED = True\n",
        ),
        (
            {
                "path": "modules/billing/_settings.py",
                "sha256": hashlib.sha256(b"BILLING_ENABLED = True\n").hexdigest(),
                "requires_modules": ["billing"],
            },
            "modules/billing/_settings.py",
            "BILLING_ENABLED = True\n",
        ),
        (
            {
                "path": "modules/billing/_settings.py",
                "python_ast_contains": "BILLING_ENABLED = True",
                "requires_modules": ["billing"],
            },
            "modules/billing/_settings.py",
            "BILLING_ENABLED = True\n",
        ),
    ],
)
def test_reader_rejects_marked_legacy_modes_even_when_content_matches(
    tmp_path: Path, raw_check: dict, relative: str, content: str
) -> None:
    """A marked step gets no credit for matching legacy embedded text evidence."""
    _write_project_file(tmp_path, relative, content)
    step = _reader_step("example-new-marked", raw_check, marked=True)

    result = _results(step, tmp_path, installed_modules=["billing"])[0]

    assert result.outcome == "failed"
    assert "embedded" in result.reason


def _constructed_step(target: ContentCheckTarget, *, marked: bool) -> ProjectContractStep:
    """Build one reader step around a directly constructed target."""
    return ProjectContractStep(
        id="example-constructed",
        minimum="0.91.0",
        title="Adopt the constructed change",
        step_class="manual",
        content_check=ContractContentCheck(targets=(target,), requires_modules=("billing",)),
        structured_evidence=marked,
    )


def test_reader_refuses_a_multiple_mode_target_instead_of_first_match(
    tmp_path: Path,
) -> None:
    """A two-mode target fails even when the first-dispatched mode matches."""
    _write_project_file(tmp_path, "modules/billing/_settings.py", "BILLING_ENABLED = True\n")
    step = _constructed_step(
        ContentCheckTarget(
            path="modules/billing/_settings.py",
            contains="BILLING_ENABLED",
            sha256=hashlib.sha256(b"BILLING_ENABLED = True\n").hexdigest(),
        ),
        marked=True,
    )

    result = _results(step, tmp_path, installed_modules=["billing"])[0]

    assert result.outcome == "failed"
    assert "mode" in result.reason


def test_reader_refuses_a_zero_mode_host_target(tmp_path: Path) -> None:
    """A modaless non-module target proves nothing and must not pass."""
    _write_project_file(tmp_path, "examplepkg/settings/base.py", "REST_FRAMEWORK = {}\n")
    step = ProjectContractStep(
        id="example-host",
        minimum="0.91.0",
        title="Adopt the host change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="examplepkg/settings/base.py"),)
        ),
    )

    result = _results(step, tmp_path)[0]

    assert result.outcome == "failed"
    assert "mode" in result.reason


def _proof(*, module: str = "billing", proven: bool = True, reason: str = ""):
    return SimpleNamespace(module=module, proven=proven, reason=reason, divergent_paths=())


def test_loader_accepts_a_modaless_sealed_target(tmp_path: Path) -> None:
    """The loader parses the sealed shape the gate and reader already read."""
    raw_check = {
        "path": "modules/billing/src/quickscale_modules_billing/_settings.py",
        "requires_modules": ["billing"],
    }

    step = _reader_step("example-new-sealed", raw_check, marked=True)
    proven = _results(
        step,
        tmp_path,
        installed_modules=["billing"],
        sealed_proof_provider=lambda module, minimum: _proof(module=module),
    )
    older = _results(
        step,
        tmp_path,
        installed_modules=["billing"],
        sealed_proof_provider=lambda module, minimum: _proof(
            module=module, proven=False, reason="sealed embed predates the minimum"
        ),
    )
    absent = _results(step, tmp_path, installed_modules=[])

    assert proven[0].outcome == "passed"
    assert older[0].outcome == "failed"
    assert absent[0].outcome == "not_applicable"
    assert (
        _gate_shape_reasons(
            {"example-new-sealed": _declared("example-new-sealed", raw_check, marked=True)}
        )
        == []
    )


def test_successor_without_supersedes_leaves_both_predicates_pending() -> None:
    """Retirement needs the explicit edge; without it both predicates pend."""
    older = _reader_step(
        "example-old",
        {"path": "modules/billing/_settings.py", "contains": "OLD"},
        marked=False,
        version_key="0.91.0/example-old",
    )
    newer = _reader_step(
        "example-new",
        {"path": "modules/billing/_settings.py", "contains": "NEW"},
        marked=False,
        version_key="0.91.0/example-new",
    )
    retiring = _reader_step(
        "example-new",
        {"path": "modules/billing/_settings.py", "contains": "NEW"},
        marked=False,
        supersedes=("example-old",),
        supersedes_version_keys=("0.91.0/example-old",),
        version_key="0.91.0/example-new",
    )

    def pending_ids(steps: list[ProjectContractStep]) -> list[str]:
        return [
            step.id
            for step in pending_contract_steps(
                steps,
                installed_version="0.91.0",
                direct_upgrade_floor="0.90.0",
            )
        ]

    assert pending_ids([older, newer]) == ["example-old", "example-new"]
    assert pending_ids([older, retiring]) == ["example-new"]


_CONSUMER_STEP_IDS = (
    "billing-pricing-public-metadata",
    "blog-routable-slugs",
    "storage-guarded-exact-write-incarnation",
)


def _shipped_step(step_id: str) -> dict:
    data = yaml.safe_load(SHIPPED_091.read_text(encoding="utf-8"))
    for step in data["steps"]:
        if step["id"] == step_id:
            return step
    raise AssertionError(f"shipped step {step_id!r} missing from 0.91.0.yml")


@pytest.mark.parametrize("step_id", _CONSUMER_STEP_IDS)
def test_shipped_consumer_shapes_read_as_grandfathered_and_marked_they_refuse(
    tmp_path: Path, step_id: str
) -> None:
    """Blog/Billing/Storage shapes are fixtures only; marking them refuses."""
    raw_check = _shipped_step(step_id)["content_check"]

    assert _gate_shape_reasons({step_id: _declared(step_id, raw_check, marked=False)}) == []
    marked_reasons = _gate_shape_reasons({step_id: _declared(step_id, raw_check, marked=True)})
    assert marked_reasons
    assert "embedded" in marked_reasons[0]

    marked_step = _reader_step(step_id, raw_check, marked=True)
    result = _results(
        marked_step,
        tmp_path,
        installed_modules=list(raw_check.get("requires_modules") or []),
    )
    assert result
    assert all(record.outcome == "failed" for record in result)
    assert "embedded" in result[0].reason


def test_loader_refuses_malformed_sealed_targets_like_gate_and_reader() -> None:
    """Wrong-module and optional sealed shapes refuse in the loader too."""
    from quickscale_core.manifest import ManifestError

    wrong_module = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["blog"],
    }
    optional = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["billing"],
        "optional": True,
    }
    for raw_check in (wrong_module, optional):
        with pytest.raises(ManifestError, match="sealed-module"):
            _parse_contract_content_check(raw_check, "content_check")
        reasons = _gate_shape_reasons(
            {"example-sealed": _declared("example-sealed", raw_check, marked=True)}
        )
        assert reasons
    reader_step = ProjectContractStep(
        id="example-sealed",
        minimum="0.91.0",
        title="Adopt the sealed change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="modules/billing/_settings.py"),),
            requires_modules=("blog",),
        ),
        structured_evidence=True,
    )
    result = _results(reader_step, Path("/nonexistent-parity-probe"))
    assert result[0].outcome == "failed"


@pytest.mark.parametrize("optional", [0, None])
def test_gate_and_loader_refuse_non_boolean_optional_on_a_sealed_target(optional: object) -> None:
    """``optional: 0`` and an explicit null refuse in loader and gate alike."""
    from quickscale_core.manifest import ManifestError

    raw_check = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["billing"],
        "optional": optional,
    }

    with pytest.raises(ManifestError, match="boolean"):
        _parse_contract_content_check(raw_check, "content_check")
    reasons = _gate_shape_reasons(
        {"example-sealed": _declared("example-sealed", raw_check, marked=True)}
    )
    assert reasons
    assert "boolean" in reasons[0]


def test_gate_and_loader_refuse_non_boolean_optional_on_a_regular_target() -> None:
    """The loader's boolean rule for ``optional`` binds every target shape."""
    from quickscale_core.manifest import ManifestError

    raw_check = {
        "path": "modules/billing/_settings.py",
        "contains": "BILLING_ENABLED",
        "requires_modules": ["billing"],
        "optional": 0,
    }

    with pytest.raises(ManifestError, match="boolean"):
        _parse_contract_content_check(raw_check, "content_check")
    reasons = _gate_shape_reasons(
        {"example-regular": _declared("example-regular", raw_check, marked=False)}
    )
    assert reasons
    assert "boolean" in reasons[0]


def test_gate_and_loader_accept_an_explicit_false_optional_on_a_sealed_target() -> None:
    """An explicit ``optional: false`` is the well-formed sealed spelling."""
    raw_check = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["billing"],
        "optional": False,
    }

    _parse_contract_content_check(raw_check, "content_check")
    assert (
        _gate_shape_reasons({"example-sealed": _declared("example-sealed", raw_check, marked=True)})
        == []
    )


def _inline_head_repository(
    tmp_path: Path, base_steps: str, head_steps: str, *, index: str = _INDEX
) -> tuple[Path, str]:
    """Build an inline repo whose head declaration spells *head_steps*."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: index + "steps:\n" + base_steps},
    )
    _commit(
        repo,
        "declare inline head",
        {DECLARATION: index + "steps:\n" + head_steps},
    )
    return repo, base


def _boundary_index(grandfathered: str) -> str:
    """Return the inline index declaring *grandfathered* unmarked ids."""
    return _INDEX.replace(
        "structured_evidence_grandfathered_ids: [example-existing]",
        f"structured_evidence_grandfathered_ids: [{grandfathered}]",
    )


@pytest.mark.parametrize("new_first", [True, False])
def test_gate_rejects_double_supersession_in_either_declaration_order(
    tmp_path: Path, new_first: bool
) -> None:
    """A second superseder refuses whichever side declares it."""
    target = _inline_step("example-old-target")
    legacy = _inline_step(
        "example-legacy-successor", supersedes="    supersedes: [example-old-target]\n"
    )
    new = _inline_step(
        "example-new-successor",
        supersedes="    supersedes: [example-old-target]\n",
        marked=True,
        sealed=True,
    )
    base_steps = target + legacy
    head_steps = target + (new + legacy if new_first else legacy + new)
    repo, base = _inline_head_repository(
        tmp_path,
        base_steps,
        head_steps,
        index=_boundary_index("example-old-target, example-legacy-successor"),
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "superseded by both" in result.stderr


def test_gate_rejects_too_early_supersession_of_a_prerelease_minimum(
    tmp_path: Path,
) -> None:
    """A pre-release minimum still orders the too-early comparison."""
    target = _inline_step("example-future-target", minimum="0.91.0-rc1")
    new = _inline_step(
        "example-early-successor",
        supersedes="    supersedes: [example-future-target]\n",
        marked=True,
        sealed=True,
        minimum="0.90.0",
    )
    repo, base = _inline_head_repository(
        tmp_path,
        target,
        target + new,
        index=_boundary_index("example-future-target"),
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "too early" in result.stderr


def test_gate_rejects_an_explicit_null_supersedes_in_an_inline_declaration(
    tmp_path: Path,
) -> None:
    """An explicit null supersedes is malformed, not absent."""
    new = _inline_step(
        "example-null-successor",
        supersedes="    supersedes:\n",
        marked=True,
        sealed=True,
    )
    repo, base = _inline_head_repository(
        tmp_path, _inline_step("example-existing"), _inline_step("example-existing") + new
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "malformed supersedes" in result.stderr


def test_gate_staged_rejects_an_inherited_inline_supersession(tmp_path: Path) -> None:
    """A clean merge inheriting a malformed inline graph refuses staged."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    existing = _inline_step("example-existing")
    _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: _INDEX + "steps:\n" + existing},
    )
    base_branch = _git(repo, "branch", "--show-current").stdout.strip()
    _git(repo, "checkout", "-qb", "feature")
    feature_step = _inline_step(
        "example-feature-step",
        supersedes="    supersedes: [missing-step]\n",
        marked=True,
        sealed=True,
    )
    _commit(
        repo,
        "feature declaration",
        {DECLARATION: _INDEX + "steps:\n" + existing + feature_step},
    )
    _git(repo, "checkout", "-q", base_branch)
    _commit(repo, "main readme", {"README.md": "main\n"})
    _git(repo, "merge", "--no-commit", "feature")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "supersedes unknown step 'missing-step'" in result.stderr


def test_reader_refuses_unresolvable_multiple_mode_target_when_absent(
    tmp_path: Path,
) -> None:
    """Mode-count refusal is path-independent in the reader."""
    step = ProjectContractStep(
        id="example-bogus-path",
        minimum="0.91.0",
        title="Adopt the bogus path change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="{bogus}/settings.py",
                    contains="X",
                    sha256=hashlib.sha256(b"X\n").hexdigest(),
                ),
            ),
            requires_modules=("billing",),
        ),
        structured_evidence=True,
    )

    result = _results(step, tmp_path, installed_modules=[])[0]

    assert result.outcome == "failed"
    assert "mode" in result.reason


def test_reader_adopted_recheck_refuses_marked_embedded_text_when_absent(
    tmp_path: Path,
) -> None:
    """The adopted recheck path applies the same embedded policy."""
    from quickscale_core.contracts.adoption_checks import check_manual_step_contents

    step = _reader_step(
        "example-adopted-marked",
        {
            "path": "modules/billing/_settings.py",
            "contains": "BILLING_ENABLED",
        },
        marked=True,
    )
    _write_project_file(tmp_path, "modules/billing/_settings.py", "BILLING_ENABLED = True\n")

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="examplepkg",
        installed_modules=(),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert results
    assert all(record.outcome == "failed" for record in results)
    assert "embedded" in results[0].reason


@pytest.mark.parametrize(
    "path", ["./modules/billing/_settings.py", "modules//billing/_settings.py"]
)
def test_all_three_sides_refuse_non_normalized_embedded_paths(tmp_path: Path, path: str) -> None:
    """Dot and duplicate-separator paths refuse in gate, loader and reader."""
    from quickscale_core.manifest import ManifestError

    raw_check = {
        "path": path,
        "contains": "BILLING_ENABLED",
        "requires_modules": ["billing"],
    }
    reasons = _gate_shape_reasons(
        {"example-path": _declared("example-path", raw_check, marked=True)}
    )
    assert reasons
    with pytest.raises(ManifestError, match="segments"):
        _parse_contract_content_check(raw_check, "content_check")
    step = ProjectContractStep(
        id="example-path",
        minimum="0.91.0",
        title="Adopt the path change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path=path, contains="BILLING_ENABLED"),),
            requires_modules=("billing",),
        ),
        structured_evidence=True,
    )
    result = _results(step, tmp_path, installed_modules=["billing"])[0]
    assert result.outcome == "failed"


@pytest.mark.parametrize(
    ("raw_check", "diagnostic"),
    [
        (
            {
                "path": "modules/billing/{bogus}/_settings.py",
                "requires_modules": ["billing"],
                "optional": True,
            },
            "must not be optional",
        ),
        (
            {
                "path": "modules/billing/{bogus}/_settings.py",
                "requires_modules": ["blog"],
            },
            "must require exactly module 'billing'",
        ),
    ],
)
def test_unresolvable_malformed_sealed_shapes_refuse_everywhere(
    tmp_path: Path, raw_check: dict, diagnostic: str
) -> None:
    """Unresolvable malformed sealed shapes refuse in gate, loader and reader."""
    from quickscale_core.manifest import ManifestError

    with pytest.raises(ManifestError, match="sealed-module"):
        _parse_contract_content_check(raw_check, "content_check")
    reasons = _gate_shape_reasons(
        {"example-sealed": _declared("example-sealed", raw_check, marked=True)}
    )
    assert any(diagnostic in reason for reason in reasons)
    step = ProjectContractStep(
        id="example-sealed",
        minimum="0.91.0",
        title="Adopt the sealed change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path=raw_check["path"], optional=bool(raw_check.get("optional"))
                ),
            ),
            requires_modules=tuple(raw_check["requires_modules"]),
        ),
        structured_evidence=True,
    )
    result = _results(step, tmp_path, installed_modules=[])[0]
    assert result.outcome == "failed"
    expected_fragment = "optional" if "optional" in diagnostic else "requires exactly"
    assert expected_fragment in result.reason


def test_reader_refuses_non_normalized_path_when_module_absent(
    tmp_path: Path,
) -> None:
    """Raw-segment refusal fires before applicability in the reader."""
    step = ProjectContractStep(
        id="example-path",
        minimum="0.91.0",
        title="Adopt the path change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="./modules/billing/_settings.py", contains="BILLING_ENABLED"
                ),
            ),
            requires_modules=("billing",),
        ),
        structured_evidence=True,
    )

    result = _results(step, tmp_path, installed_modules=[])[0]

    assert result.outcome == "failed"
    assert "segments" in result.reason


@pytest.mark.parametrize(
    "path", ["./modules/billing/_settings.py", "modules//billing/_settings.py"]
)
def test_reader_adopted_recheck_refuses_non_normalized_path(tmp_path: Path, path: str) -> None:
    """The adopted recheck path refuses a non-normalized embedded path."""
    from quickscale_core.contracts.adoption_checks import check_manual_step_contents

    step = ProjectContractStep(
        id="example-path",
        minimum="0.91.0",
        title="Adopt the path change",
        step_class="manual",
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path=path, contains="BILLING_ENABLED"),)
        ),
        structured_evidence=True,
    )

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="examplepkg",
        installed_modules=("billing",),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert results
    assert all(record.outcome == "failed" for record in results)


def test_gate_marked_embedded_rule_scopes_to_manual_steps() -> None:
    """A marked non-manual embedded check carries no content verdict."""
    raw_check = {
        "path": "modules/billing/_settings.py",
        "contains": "BILLING_ENABLED",
        "requires_modules": ["billing"],
    }

    managed = DeclaredStep(
        id="example-managed",
        step_class="managed",
        content_check=raw_check,
        structured_evidence=True,
    )
    manual = DeclaredStep(
        id="example-manual",
        step_class="manual",
        content_check=raw_check,
        structured_evidence=True,
    )

    assert _gate_shape_reasons({"example-managed": managed}) == []
    assert _gate_shape_reasons({"example-manual": manual})
