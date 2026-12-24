"""Tests for the contract-step ownership-zone classification report."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import contract_step_zones as zones
import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "contract_step_zones.py"
REAL_CONTRACT = (
    ROOT / "quickscale_core" / "src" / "quickscale_core" / "data" / "project_contract.yml"
)


def _step(
    step_id: str,
    step_class: str,
    check: dict[str, Any] | None = None,
    *,
    minimum: str = "0.90.0",
    **extra: Any,
) -> dict[str, Any]:
    """Return one synthetic contract step."""
    step: dict[str, Any] = {
        "id": step_id,
        "class": step_class,
        "minimum": minimum,
        "title": step_id,
        "adoption_steps": ["Adopt the step."],
    }
    if step_class == "package":
        step["package_minimum"] = "0.90.0"
    if check is not None:
        step["content_check"] = check
    step.update(extra)
    return step


def _declaration(steps: list[dict[str, Any]], floor: str = "0.90.0") -> dict[str, Any]:
    """Return a synthetic contract declaration around the given steps."""
    return {"direct_upgrade_floor": floor, "steps": steps}


def _shipped_declaration() -> dict[str, Any]:
    """Return the shipped declaration as loader-derived step mappings."""
    from quickscale_core.manifest.loader import load_project_contract_vintage

    vintage = load_project_contract_vintage(REAL_CONTRACT)
    return {
        "direct_upgrade_floor": vintage.direct_upgrade_floor,
        "steps": [zones._loader_step_dict(step) for step in vintage.steps],
    }


def _by_id(report: zones.ZoneReport) -> dict[str, zones.StepZone]:
    """Index a report's step zones by step id."""
    return {step.step_id: step for step in report.steps}


def _policy_by_step(report: zones.ZoneReport) -> dict[str, tuple[zones.PolicyTarget, ...]]:
    """Group a report's policy targets by step id."""
    grouped: dict[str, list[zones.PolicyTarget]] = {}
    for entry in report.policy_targets:
        grouped.setdefault(entry.step_id, []).append(entry)
    return {step_id: tuple(entries) for step_id, entries in grouped.items()}


@pytest.mark.parametrize(
    ("step_class", "check", "expected_zone"),
    [
        ("package", None, zones.ZONE_PACKAGE),
        ("informational", None, zones.ZONE_INFORMATIONAL),
        ("managed", None, zones.ZONE_MANAGED),
        ("region", None, zones.ZONE_MANAGED),
        (
            "manual",
            {"path": "{package}/settings/modules.py", "contains": "INSTALLED_APPS"},
            zones.ZONE_MANAGED,
        ),
        (
            "manual",
            {
                "path": "Makefile",
                "contains": "# QuickScale module make targets (managed)",
            },
            zones.ZONE_MANAGED,
        ),
        (
            "manual",
            {"path": "templates/base.html", "contains": "{% qs_shell_banner %}"},
            zones.ZONE_CONTRACT_SEAM,
        ),
        (
            "manual",
            {"path": "templates/base.html", "contains": "{% qs_field_help %}"},
            zones.ZONE_CONTRACT_SEAM,
        ),
        (
            "manual",
            {
                "path": "{package}/settings/base.py",
                "contains": "from quickscale_core.runtime.settings import JsonFormatter",
            },
            zones.ZONE_CONTRACT_SEAM,
        ),
        (
            "manual",
            {
                "path": "quickscale.yml",
                "yaml_path": "project.slug",
                "yaml_equals": "example",
            },
            zones.ZONE_CONTRACT_SEAM,
        ),
        (
            "manual",
            {
                "path": "modules/orgs/module.yml",
                "manifest_enabled_setting": "QS_EXAMPLE_ENABLED",
            },
            zones.ZONE_CONTRACT_SEAM,
        ),
        (
            "manual",
            {"path": "pyproject.toml", "toml_lockstep_dependency": "quickscale-core"},
            zones.ZONE_CONTRACT_SEAM,
        ),
    ],
)
def test_step_classes_and_seam_targets_land_in_their_zones(
    step_class: str, check: dict[str, Any] | None, expected_zone: str
) -> None:
    """Each declared class and seam-shaped manual target keeps its zone."""
    report = zones.classify_steps(_declaration([_step("only-step", step_class, check)]))

    assert _by_id(report)["only-step"].zone == expected_zone
    assert report.policy_targets == ()


def test_contains_any_dockerfile_target_classifies_project_owned() -> None:
    """An alternatives check on a user-owned file is a policy target, not an error."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "only-step",
                    "manual",
                    {
                        "path": "Dockerfile",
                        "contains_any": ["whole-output copy", "hand-added copy"],
                    },
                )
            ]
        )
    )

    assert _by_id(report)["only-step"].zone == zones.ZONE_PROJECT_OWNED
    assert [(entry.step_id, entry.path) for entry in report.policy_targets] == [
        ("only-step", "Dockerfile")
    ]


def test_contains_any_region_target_keeps_the_weakest_alternatives_zone() -> None:
    """One non-marker alternative makes a Makefile target project-owned."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "only-step",
                    "manual",
                    {
                        "path": "Makefile",
                        "contains_any": [
                            "# QuickScale module make targets (managed)",
                            "project-owned makefile policy text",
                        ],
                    },
                )
            ]
        )
    )

    assert _by_id(report)["only-step"].zone == zones.ZONE_PROJECT_OWNED
    assert [(entry.step_id, entry.path) for entry in report.policy_targets] == [
        ("only-step", "Makefile")
    ]


def test_contains_any_all_seam_alternatives_stay_a_contract_seam() -> None:
    """Alternatives that are all kit-tag invocations classify as a seam."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "only-step",
                    "manual",
                    {
                        "path": "templates/base.html",
                        "contains_any": ["{% qs_shell_banner %}", "{% qs_field_help %}"],
                    },
                )
            ]
        )
    )

    assert _by_id(report)["only-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert report.policy_targets == ()


def test_contains_any_import_alternative_does_not_upgrade_another() -> None:
    """Import evidence in one alternative cannot seam-classify a local form."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "only-step",
                    "manual",
                    {
                        "path": "{package}/settings/base.py",
                        "contains_any": [
                            "from quickscale_core.runtime.settings import JsonFormatter",
                            "JsonFormatter = local_formatter",
                        ],
                    },
                )
            ]
        )
    )

    assert _by_id(report)["only-step"].zone == zones.ZONE_PROJECT_OWNED


def test_contains_any_ignores_a_null_contains_placeholder() -> None:
    """A null ``contains`` declares no mode and cannot change the zone."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "only-step",
                    "manual",
                    {
                        "path": "templates/base.html",
                        "contains": None,
                        "contains_any": ["{% qs_shell_banner %}", "{% qs_field_help %}"],
                    },
                )
            ]
        )
    )

    assert _by_id(report)["only-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert report.policy_targets == ()


@pytest.mark.parametrize(
    ("path", "check_value", "expected_seam_fragment"),
    [
        (
            "{package}/settings/base.py",
            "SECURE_PROXY_SSL_HEADER = True",
            "package API call",
        ),
        (
            "templates/base.html",
            "{% block content %}",
            "managed seam file",
        ),
        (
            "frontend/src/index.css",
            "@import './design/tokens.css';",
            "managed seam file",
        ),
        (
            "start.sh",
            "exec gunicorn example.wsgi",
            "package API call invoked by the launcher",
        ),
        (
            "modules/orgs/src/example_orgs/views.py",
            "def example_view(request):",
            "embedded module update",
        ),
        (
            "Dockerfile",
            "FROM python:3.14-slim",
            "marker-paired managed region",
        ),
        (
            "Makefile",
            "prod-local: ## Production-image rehearsal",
            "marker-paired managed region",
        ),
        (
            "Makefile",
            "# QuickScale module environment (managed)",
            "marker-paired managed region",
        ),
        (
            "templates/base.html",
            "{{ qs_shell_banner }}",
            "managed seam file",
        ),
        (
            "templates/base.html",
            "{% qs_shell_banner-other %}",
            "managed seam file",
        ),
    ],
)
def test_policy_targets_are_project_owned_with_a_retiring_seam(
    path: str, check_value: str, expected_seam_fragment: str
) -> None:
    """Policy text in a project file is listed with its retiring seam."""
    check = {"path": path, "contains": check_value}
    report = zones.classify_steps(_declaration([_step("policy-step", "manual", check)]))

    assert _by_id(report)["policy-step"].zone == zones.ZONE_PROJECT_OWNED
    policy = _policy_by_step(report)["policy-step"]
    assert [(entry.path, entry.retiring_seam) for entry in policy] == [
        (path, policy[0].retiring_seam)
    ]
    assert expected_seam_fragment in policy[0].retiring_seam


def test_mixed_seam_and_policy_step_is_project_owned_and_dedupes_targets() -> None:
    """One policy target makes the step project-owned; repeats collapse."""
    check = {
        "targets": [
            {
                "path": "{package}/settings/base.py",
                "contains": "from quickscale_core.runtime.settings import JsonFormatter",
            },
            {"path": "{package}/settings/base.py", "contains": "CUSTOM_POLICY = True"},
            {"path": "{package}/settings/base.py", "contains": "CUSTOM_POLICY = True"},
        ]
    }
    report = zones.classify_steps(_declaration([_step("mixed-step", "manual", check)]))

    assert _by_id(report)["mixed-step"].zone == zones.ZONE_PROJECT_OWNED
    assert [entry.path for entry in report.policy_targets] == ["{package}/settings/base.py"]


def test_below_floor_and_superseded_steps_are_not_active() -> None:
    """Only steps at or after the floor, un-superseded, are classified."""
    steps = [
        _step("old-step", "manual", {"path": "README.md", "contains": "x"}, minimum="0.89.0"),
        _step("replaced-step", "package", minimum="0.90.0"),
        _step(
            "replacement-step",
            "package",
            minimum="0.91.0",
            supersedes=["replaced-step"],
        ),
    ]
    report = zones.classify_steps(_declaration(steps))

    assert report.declared_count == 3
    assert report.superseded_count == 1
    assert [step.step_id for step in report.steps] == ["replacement-step"]


def test_informational_steps_are_reported_apart_from_zone_counts() -> None:
    """Informational steps leave the zone counts but stay in the report."""
    steps = [
        _step("package-step", "package"),
        _step("info-step", "informational"),
    ]
    report = zones.classify_steps(_declaration(steps))

    assert report.zone_counts() == {
        zones.ZONE_PACKAGE: 1,
        zones.ZONE_CONTRACT_SEAM: 0,
        zones.ZONE_MANAGED: 0,
        zones.ZONE_PROJECT_OWNED: 0,
    }
    assert report.informational_ids() == ("info-step",)
    text = zones.format_report(report)
    assert "informational (reported apart): 1" in text
    assert "Informational steps: info-step" in text


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"steps": []},
        {"direct_upgrade_floor": "0.90.0", "steps": []},
        {"direct_upgrade_floor": "0.90.0", "steps": [None]},
        {"direct_upgrade_floor": "0.90", "steps": {}},
        _declaration([_step("bad-step", "unknown-class")]),
        _declaration([_step("bad-step", "manual")]),
        _declaration([_step("bad-step", "manual", {"contains": "x"})]),
        _declaration([_step("bad-step", "manual", {"targets": []})]),
        _declaration([_step("dup-step", "package"), _step("dup-step", "package")]),
        _declaration([_step("bad-step", "package", minimum="not-a-version")]),
        _declaration([_step("self-step", "package", supersedes="self-step")]),
        _declaration([_step("self-step", "package", supersedes=["self-step"])]),
        _declaration([_step("step-a", "package", supersedes=["missing-step"])]),
        {
            "direct_upgrade_floor": "0.90.0",
            "steps": [
                {
                    "id": "list-class-step",
                    "class": ["package"],
                    "minimum": "0.90.0",
                    "title": "list-class-step",
                    "adoption_steps": ["Adopt the step."],
                }
            ],
        },
    ],
)
def test_malformed_declarations_fail_closed(data: Any) -> None:
    """Malformed declarations raise instead of guessing a zone."""
    with pytest.raises(ValueError):
        zones.classify_steps(data)


def test_main_prints_text_and_json_reports(tmp_path: Path, capsys: Any) -> None:
    """The CLI prints the same classification as text or JSON."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(
        yaml.safe_dump(
            _declaration(
                [
                    _step("package-step", "package"),
                    _step(
                        "policy-step",
                        "manual",
                        {"path": "templates/base.html", "contains": "policy"},
                    ),
                ]
            )
        ),
        encoding="utf-8",
    )

    assert zones.main(["--contract", str(contract)]) == 0
    text = capsys.readouterr().out
    assert "package: 1" in text
    assert "project-owned: 1" in text
    assert "templates/base.html -> hash-tracked managed seam file" in text

    assert zones.main(["--contract", str(contract), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["zones"]["package"] == 1
    assert payload["policy_targets"][0]["path"] == "templates/base.html"


def test_main_classifies_a_split_layout_declaration(tmp_path: Path, capsys: Any) -> None:
    """The CLI aggregates contract_steps release files behind the index."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(yaml.safe_dump({"direct_upgrade_floor": "0.90.0"}), encoding="utf-8")
    steps_dir = contract.parent / "contract_steps"
    steps_dir.mkdir()
    (steps_dir / "0.90.0.yml").write_text(
        yaml.safe_dump(
            {
                "steps": [
                    {**_step("package-step", "package"), "order": 0},
                    {
                        **_step(
                            "policy-step",
                            "manual",
                            {"path": "templates/base.html", "contains": "policy"},
                        ),
                        "order": 1,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    (steps_dir / "0.87.0.yml").write_text(
        yaml.safe_dump(
            {
                "module_steps": [
                    {
                        "module": "backups",
                        "id": "backups-vintage-step",
                        "manual_adoption_steps": ["do backups thing"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert zones.main(["--contract", str(contract)]) == 0
    text = capsys.readouterr().out
    assert "declared steps: 2" in text
    assert "package: 1" in text
    assert "project-owned: 1" in text


def test_classify_resolves_version_keyed_supersedes() -> None:
    """A supersedes entry may name its target by bare id or version key."""
    report = zones.classify_steps(
        _declaration(
            [
                _step("alpha-step", "informational", minimum="0.89.0"),
                _step("beta-step", "informational", minimum="0.90.0"),
                _step(
                    "gamma-step",
                    "informational",
                    minimum="0.91.0",
                    supersedes=["alpha-step", "0.90.0/beta-step"],
                ),
            ],
            floor="0.89.0",
        )
    )

    assert report.declared_count == 3
    assert report.superseded_count == 2
    assert [step.step_id for step in report.steps] == ["gamma-step"]


def test_classify_rejects_unknown_check_keys() -> None:
    """The raw classifier still refuses a check carrying an unknown mode key."""
    with pytest.raises(ValueError, match="malformed content check"):
        zones.classify_steps(
            _declaration(
                [
                    _step(
                        "extra-key-step",
                        "manual",
                        {"path": "README.md", "contains": "policy", "bogus_mode": "x"},
                    )
                ]
            )
        )


def test_classify_exact_version_key_wins_over_bare_id_spelling() -> None:
    """An entry matching a version key resolves there, never to a same-spelled id."""
    report = zones.classify_steps(
        _declaration(
            [
                _step("beta-step", "informational", minimum="0.90.0"),
                _step(
                    "0.90.0/beta-step",
                    "informational",
                    minimum="0.91.0",
                    supersedes=["0.90.0/beta-step"],
                ),
            ],
            floor="0.90.0",
        )
    )

    assert report.superseded_count == 1
    assert [step.step_id for step in report.steps] == ["0.90.0/beta-step"]


def test_classify_leading_zero_minimum_version_key_resolves() -> None:
    """Authored minimum spelling is kept when resolving version keys."""
    report = zones.classify_steps(
        _declaration(
            [
                _step("beta-step", "informational", minimum="0.090.0"),
                _step(
                    "gamma-step",
                    "informational",
                    minimum="0.91.0",
                    supersedes=["0.090.0/beta-step"],
                ),
            ],
            floor="0.90.0",
        )
    )

    assert report.superseded_count == 1
    assert [step.step_id for step in report.steps] == ["gamma-step"]


def test_main_inline_leading_zero_minimum_reports_superseded_only(
    tmp_path: Path, capsys: Any
) -> None:
    """The CLI accepts a legacy inline step whose minimum keeps a leading zero."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(
        yaml.safe_dump(
            _declaration(
                [
                    _step("beta-step", "informational", minimum="0.090.0"),
                    _step(
                        "gamma-step",
                        "informational",
                        minimum="0.91.0",
                        supersedes=["beta-step"],
                    ),
                ],
                floor="0.90.0",
            )
        ),
        encoding="utf-8",
    )

    assert zones.main(["--contract", str(contract)]) == 0
    text = capsys.readouterr().out
    assert "Active steps: 1" in text
    assert "gamma-step" in text


def test_main_classifies_split_supersedes_by_version_key(tmp_path: Path, capsys: Any) -> None:
    """The CLI accepts the loader's version-keyed supersedes fixture shape."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(yaml.safe_dump({"direct_upgrade_floor": "0.89.0"}), encoding="utf-8")
    steps_dir = contract.parent / "contract_steps"
    steps_dir.mkdir()
    fixtures = {
        "0.89.0": {
            "steps": [{**_step("alpha-step", "informational", minimum="0.89.0"), "order": 0}]
        },
        "0.90.0": {
            "steps": [{**_step("beta-step", "informational", minimum="0.90.0"), "order": 1}]
        },
        "0.91.0": {
            "steps": [
                {
                    **_step(
                        "gamma-step",
                        "informational",
                        minimum="0.91.0",
                        supersedes=["alpha-step", "0.90.0/beta-step"],
                    ),
                    "order": 2,
                }
            ]
        },
    }
    for release, payload in fixtures.items():
        (steps_dir / f"{release}.yml").write_text(yaml.safe_dump(payload), encoding="utf-8")

    assert zones.main(["--contract", str(contract)]) == 0
    text = capsys.readouterr().out
    assert "declared steps: 3" in text
    assert "Active steps: 1" in text
    assert "gamma-step" in text


def test_classify_vintage_refuses_a_blank_version_key() -> None:
    """A loader step without its version key fails instead of fabricating one."""
    step = SimpleNamespace(
        id="beta-step",
        minimum="0.90.0",
        title="beta-step",
        step_class="informational",
        manual_adoption_steps=["Adopt."],
        content_check=None,
        package_minimum=None,
        supersedes=(),
        supersedes_version_keys=(),
        version_key="",
    )
    vintage = SimpleNamespace(direct_upgrade_floor="0.90.0", steps=[step])

    with pytest.raises(ValueError, match="carries no version_key"):
        zones.classify_vintage(vintage)


def test_classify_vintage_never_reresolves_supersession(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loader-backed path retires by loaded keys without re-resolving."""
    from quickscale_core.manifest.loader import load_project_contract_vintage

    contract = tmp_path / "project_contract.yml"
    contract.write_text(yaml.safe_dump({"direct_upgrade_floor": "0.89.0"}), encoding="utf-8")
    steps_dir = contract.parent / "contract_steps"
    steps_dir.mkdir()
    fixtures = {
        "0.89.0": {
            "steps": [{**_step("alpha-step", "informational", minimum="0.89.0"), "order": 0}]
        },
        "0.90.0": {
            "steps": [{**_step("beta-step", "informational", minimum="0.90.0"), "order": 1}]
        },
        "0.91.0": {
            "steps": [
                {
                    **_step(
                        "gamma-step",
                        "informational",
                        minimum="0.91.0",
                        supersedes=["alpha-step", "0.90.0/beta-step"],
                    ),
                    "order": 2,
                }
            ]
        },
    }
    for release, payload in fixtures.items():
        (steps_dir / f"{release}.yml").write_text(yaml.safe_dump(payload), encoding="utf-8")

    def forbidden_resolver(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("loader-backed classification must not re-resolve supersession")

    monkeypatch.setattr(zones, "_resolve_superseded_entry", forbidden_resolver)
    report = zones.classify_vintage(load_project_contract_vintage(contract))

    assert report.declared_count == 3
    assert report.superseded_count == 2
    assert [step.step_id for step in report.steps] == ["gamma-step"]


def test_main_exact_version_key_wins_over_same_spelled_id(tmp_path: Path, capsys: Any) -> None:
    """Loader-resolved supersession keeps a same-spelled legacy id active."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(yaml.safe_dump({"direct_upgrade_floor": "0.90.0"}), encoding="utf-8")
    steps_dir = contract.parent / "contract_steps"
    steps_dir.mkdir()
    (steps_dir / "0.90.0.yml").write_text(
        yaml.safe_dump(
            {"steps": [{**_step("beta-step", "informational", minimum="0.90.0"), "order": 0}]}
        ),
        encoding="utf-8",
    )
    (steps_dir / "0.91.0.yml").write_text(
        yaml.safe_dump(
            {
                "steps": [
                    {
                        **_step(
                            "0.90.0/beta-step",
                            "informational",
                            minimum="0.91.0",
                            supersedes=["0.90.0/beta-step"],
                        ),
                        "order": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert zones.main(["--contract", str(contract)]) == 0
    text = capsys.readouterr().out
    assert "declared steps: 2" in text
    assert "Active steps: 1" in text
    assert "0.90.0/beta-step" in text


def test_main_missing_contract_exits_two_without_traceback(tmp_path: Path, capsys: Any) -> None:
    """An unreadable declaration is a one-line ERROR with exit 2."""
    exit_code = zones.main(["--contract", str(tmp_path / "missing.yml")])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert captured.err.startswith("ERROR:")
    assert "Traceback" not in captured.err


def test_cli_subprocess_reports_and_refuses_malformed_input(tmp_path: Path) -> None:
    """The script entry point classifies a file and refuses a bad one."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(
        yaml.safe_dump(_declaration([_step("package-step", "package")])),
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--contract", str(contract)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "Active steps: 1" in result.stdout

    contract.write_text("steps: [unclosed\n", encoding="utf-8")
    refused = subprocess.run(
        [sys.executable, str(SCRIPT), "--contract", str(contract)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 2
    assert refused.stdout == ""
    assert refused.stderr.startswith("ERROR:")
    assert refused.stderr.count("\n") == 1
    assert "Traceback" not in refused.stderr


def test_module_invocation_parses_arguments() -> None:
    """``python -m scripts.contract_step_zones`` works from the repo root."""
    result = subprocess.run(
        [sys.executable, "-m", "scripts.contract_step_zones", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "ownership zone" in result.stdout


@pytest.mark.parametrize(
    "text",
    [
        'direct_upgrade_floor: "0.90.0"\nsteps: [null]\n',
        'direct_upgrade_floor: "0.90.0"\nsteps: []\n',
        "steps: [unclosed\n",
        (
            'direct_upgrade_floor: "0.90.0"\nsteps:\n'
            "  - id: self-step\n"
            "    class: package\n"
            '    minimum: "0.90.0"\n'
            '    package_minimum: "0.90.0"\n'
            "    title: self-step\n"
            '    adoption_steps: ["Adopt."]\n'
            "    supersedes: [self-step]\n"
        ),
        (
            'direct_upgrade_floor: "0.90.0"\nsteps:\n'
            "  - id: self-step\n"
            "    class: package\n"
            '    minimum: "0.90.0"\n'
            '    package_minimum: "0.90.0"\n'
            "    title: self-step\n"
            '    adoption_steps: ["Adopt."]\n'
            "    supersedes: self-step\n"
        ),
        (
            'direct_upgrade_floor: "0.90.0"\nsteps:\n'
            "  - id: no-check-step\n"
            "    class: manual\n"
            '    minimum: "0.90.0"\n'
            "    title: no-check-step\n"
            '    adoption_steps: ["Adopt."]\n'
        ),
        (
            'direct_upgrade_floor: "0.90.0"\nsteps:\n'
            "  - id: extra-key-step\n"
            "    class: manual\n"
            '    minimum: "0.90.0"\n'
            "    title: extra-key-step\n"
            '    adoption_steps: ["Adopt."]\n'
            "    content_check:\n"
            "      path: README.md\n"
            "      contains: policy\n"
            "      1: extra\n"
        ),
        (
            'direct_upgrade_floor: "0.90.0"\nsteps:\n'
            "  - id: list-class-step\n"
            "    class: [package]\n"
            '    minimum: "0.90.0"\n'
            "    title: list-class-step\n"
            '    adoption_steps: ["Adopt."]\n'
        ),
    ],
)
def test_main_malformed_declarations_exit_two_with_one_error_line(
    tmp_path: Path, capsys: Any, text: str
) -> None:
    """Malformed declarations refuse as one ERROR line, never a traceback."""
    contract = tmp_path / "project_contract.yml"
    contract.write_text(text, encoding="utf-8")

    assert zones.main(["--contract", str(contract)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("ERROR:")
    assert captured.err.count("\n") == 1
    assert "Traceback" not in captured.err


def test_shipped_declaration_classifies_with_consistent_totals() -> None:
    """The shipped declaration classifies every active step exactly once."""
    report = zones.classify_steps(_shipped_declaration())

    zoned = sum(report.zone_counts().values())
    assert zoned + len(report.informational_ids()) == len(report.steps)
    assert report.declared_count > len(report.steps)
    assert report.policy_targets
    by_id = _by_id(report)
    assert all(
        by_id[entry.step_id].zone == zones.ZONE_PROJECT_OWNED for entry in report.policy_targets
    )
    assert {step.zone for step in report.steps} <= {
        zones.ZONE_PACKAGE,
        zones.ZONE_CONTRACT_SEAM,
        zones.ZONE_MANAGED,
        zones.ZONE_PROJECT_OWNED,
        zones.ZONE_INFORMATIONAL,
    }
    # Shipped controls, located by their checks rather than by naming the
    # steps: a kit tag invocation is a package API seam, while checks
    # outside a region's markers stay in the policy inventory.
    declared = _shipped_declaration()

    def shipped_step_with(fragment: str) -> str:
        """Return the shipped step id whose check targets carry a fragment."""
        for step in declared["steps"]:
            check = step.get("content_check") or {}
            targets = check.get("targets", [check]) if check else []
            if any(fragment in str(value) for target in targets for value in target.values()):
                return str(step["id"])
        raise AssertionError(f"no shipped step checks {fragment!r}")

    policy_paths = {(entry.step_id, entry.path) for entry in report.policy_targets}
    banner_step = shipped_step_with("{% qs_shell_banner %}")
    assert by_id[banner_step].zone == zones.ZONE_CONTRACT_SEAM
    assert banner_step not in _policy_by_step(report)
    prod_local_step = shipped_step_with("prod-local: ##")
    assert (prod_local_step, "Makefile") in policy_paths
    compose_step = shipped_step_with("services.backend.build.args.DOCKER_UID")
    assert (compose_step, "docker-compose.yml") in policy_paths
    lockstep_step = shipped_step_with("from quickscale_ui.settings import KIT_APPS")
    assert by_id[lockstep_step].zone == zones.ZONE_CONTRACT_SEAM
    assert lockstep_step not in _policy_by_step(report)


def test_package_call_targets_are_contract_seams() -> None:
    """A verified package call checks a seam on either declaration form."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "facade-call-step",
                    "manual",
                    {
                        "path": "{package}/settings/base.py",
                        "package_call": ("quickscale_core.runtime.settings.JsonFormatter"),
                    },
                ),
                _step(
                    "kit-tag-step",
                    "manual",
                    {
                        "targets": [
                            {
                                "path": "templates/base.html",
                                "package_call": "qs_ui.qs_shell_banner",
                            }
                        ]
                    },
                ),
            ]
        )
    )

    assert _by_id(report)["facade-call-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert _by_id(report)["kit-tag-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert report.policy_targets == ()


def test_managed_region_targets_are_managed() -> None:
    """The region pair classifies by mode, never as project-owned policy."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "region-path-step",
                    "manual",
                    {
                        "path": "docker-compose.yml",
                        "managed_region": "module environment",
                        "managed_region_contains": "FOO=bar",
                    },
                ),
                _step(
                    "plain-path-step",
                    "manual",
                    {
                        "path": "Dockerfile",
                        "managed_region": "frontend install",
                        "managed_region_contains": "COPY . .",
                    },
                ),
            ]
        )
    )

    assert _by_id(report)["region-path-step"].zone == zones.ZONE_MANAGED
    assert _by_id(report)["plain-path-step"].zone == zones.ZONE_MANAGED
    assert report.policy_targets == ()


def test_shipped_dockerfile_region_steps_are_managed() -> None:
    """The Dockerfile successors classify as regions, never project-owned policy."""
    report = zones.classify_steps(_shipped_declaration())

    by_id = _by_id(report)
    assert by_id["frontend-whole-output-region"].zone == zones.ZONE_MANAGED
    assert by_id["dockerfile-frontend-install-region"].zone == zones.ZONE_MANAGED
    # The superseded whole-file alternatives check is no longer active.
    assert "frontend-whole-output-copy" not in by_id
    policy_steps = {entry.step_id for entry in report.policy_targets}
    assert "frontend-whole-output-region" not in policy_steps
    assert "dockerfile-frontend-install-region" not in policy_steps


def test_shipped_compose_frontend_region_step_is_managed() -> None:
    """The Compose successor classifies as a region, never project-owned policy."""
    report = zones.classify_steps(_shipped_declaration())

    by_id = _by_id(report)
    assert by_id["compose-frontend-install-region"].zone == zones.ZONE_MANAGED
    policy_steps = {entry.step_id for entry in report.policy_targets}
    assert "compose-frontend-install-region" not in policy_steps


def test_sealed_module_target_is_a_contract_seam() -> None:
    """A modaless sealed-module target checks the delivery seam, not policy text."""
    report = zones.classify_steps(
        _declaration(
            [
                _step(
                    "sealed-single-step",
                    "manual",
                    {
                        "requires_modules": ["forms"],
                        "path": "modules/forms/src/quickscale_modules_forms/views.py",
                    },
                ),
                _step(
                    "sealed-targets-step",
                    "manual",
                    {
                        "requires_modules": ["forms"],
                        "targets": [
                            {"path": ("modules/forms/src/quickscale_modules_forms/views.py")}
                        ],
                    },
                ),
            ]
        )
    )

    assert _by_id(report)["sealed-single-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert _by_id(report)["sealed-targets-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert report.policy_targets == ()


def test_structured_evidence_marker_does_not_change_the_zone() -> None:
    """A marked step classifies exactly like its unmarked equivalent."""
    check = {
        "path": "{package}/settings/base.py",
        "package_call": "quickscale_core.runtime.settings.JsonFormatter",
    }
    report = zones.classify_steps(
        _declaration(
            [
                _step("unmarked-step", "manual", check),
                _step("marked-step", "manual", check, structured_evidence=True),
            ]
        )
    )

    assert _by_id(report)["marked-step"].zone == _by_id(report)["unmarked-step"].zone
    assert _by_id(report)["marked-step"].zone == zones.ZONE_CONTRACT_SEAM


def test_loader_step_dict_carries_the_new_mode_fields() -> None:
    """Loader conversion keeps package-call and region fields for classification."""
    target = SimpleNamespace(
        path="{package}/settings/base.py",
        contains=None,
        contains_any=None,
        sha256=None,
        logging_handlers_require_filter=None,
        manifest_enabled_setting=None,
        manifest_dependency=None,
        python_ast_contains=None,
        toml_dependency=None,
        toml_lockstep_dependency=None,
        package_call="quickscale_core.runtime.settings.JsonFormatter",
        managed_region="module environment",
        managed_region_contains="FOO=bar",
        yaml_path=None,
        yaml_equals=None,
        optional=False,
    )
    step = SimpleNamespace(
        id="converted-step",
        step_class="manual",
        minimum="0.90.0",
        title="converted-step",
        manual_adoption_steps=["Adopt."],
        content_check=SimpleNamespace(targets=[target], requires_modules=("forms",)),
        package_minimum=None,
        supersedes=(),
        supersedes_version_keys=(),
    )
    entry = zones._loader_step_dict(step)

    converted = entry["content_check"]["targets"][0]
    assert converted["package_call"] == "quickscale_core.runtime.settings.JsonFormatter"
    assert converted["managed_region"] == "module environment"
    assert converted["managed_region_contains"] == "FOO=bar"


def test_classify_vintage_package_call_step_is_a_seam() -> None:
    """The loader-backed path zones a package-call step as a contract seam."""
    target = SimpleNamespace(
        path="{package}/settings/base.py",
        contains=None,
        contains_any=None,
        sha256=None,
        logging_handlers_require_filter=None,
        manifest_enabled_setting=None,
        manifest_dependency=None,
        python_ast_contains=None,
        toml_dependency=None,
        toml_lockstep_dependency=None,
        package_call="quickscale_core.runtime.settings.JsonFormatter",
        managed_region=None,
        managed_region_contains=None,
        yaml_path=None,
        yaml_equals=None,
        optional=False,
    )
    step = SimpleNamespace(
        id="package-call-step",
        minimum="0.90.0",
        title="package-call-step",
        step_class="manual",
        manual_adoption_steps=["Adopt."],
        content_check=SimpleNamespace(targets=[target], requires_modules=()),
        package_minimum=None,
        supersedes=(),
        supersedes_version_keys=(),
        version_key="0.90.0/package-call-step",
    )
    vintage = SimpleNamespace(direct_upgrade_floor="0.90.0", steps=[step])

    report = zones.classify_vintage(vintage)

    assert _by_id(report)["package-call-step"].zone == zones.ZONE_CONTRACT_SEAM
    assert report.policy_targets == ()
