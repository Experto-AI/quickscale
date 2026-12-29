"""Structured-evidence declaration boundary at loader assembly."""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core.manifest import ManifestError, load_project_contract_vintage


def _index_body(
    *,
    grandfathered: tuple[str, ...] = (),
    since: str | None = "'0.91.0'",
) -> str:
    lines: list[str] = []
    if since is not None:
        lines.append(f"structured_evidence_since: {since}\n")
    if grandfathered:
        lines.append("structured_evidence_grandfathered_ids:\n")
        lines.extend(f"  - {step_id}\n" for step_id in grandfathered)
    return "".join(lines)


def _write_split(
    tmp_path: Path, steps_body: str, *, index_body: str | None = None
) -> Path:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        index_body
        if index_body is not None
        else _index_body(grandfathered=("legacy-step",)),
        encoding="utf-8",
    )
    steps_dir = tmp_path / "contract_steps"
    steps_dir.mkdir(exist_ok=True)
    (steps_dir / "0.91.0.yml").write_text(f"steps:\n{steps_body}", encoding="utf-8")
    return declaration_path


def _informational_step(step_id: str, *, order: int, extra: str = "") -> str:
    return (
        f"  - id: {step_id}\n"
        f"    order: {order}\n"
        "    class: informational\n"
        f"{extra}"
        "    minimum: '0.91.0'\n"
        f"    title: {step_id}\n"
        f"    adoption_steps: [Adopt {step_id}]\n"
    )


def _manual_step(step_id: str, *, content_check: str) -> str:
    return (
        f"  - id: {step_id}\n"
        "    order: 0\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        f"    title: {step_id}\n"
        f"    adoption_steps: [Adopt {step_id}]\n"
        f"{content_check}"
    )


def test_shipped_declaration_loads_under_its_grandfathered_boundary() -> None:
    """The shipped unmarked steps load exactly as the fixed set enumerates them."""
    declaration = load_project_contract_vintage()

    assert declaration.structured_evidence_since == "0.91.0"
    assert declaration.structured_evidence_grandfathered_ids == tuple(
        step.id for step in declaration.steps if not step.structured_evidence
    )
    assert declaration.structured_evidence_grandfathered_ids
    assert {step.id for step in declaration.steps if step.structured_evidence} == {
        "compose-frontend-install-region",
        "dockerfile-frontend-install-region",
        "frontend-whole-output-region",
        "blog-ordinary-settings-reads",
        "billing-ordinary-settings-reads",
        "analytics-ordinary-settings-reads",
        "auth-ordinary-settings-reads",
        "backups-ordinary-settings-reads",
        "crm-ordinary-settings-reads",
        "forms-ordinary-settings-reads",
        "listings-ordinary-settings-reads",
        "notifications-ordinary-settings-reads",
        "orgs-ordinary-settings-reads",
        "social-ordinary-settings-reads",
        "storage-inventory-support-transaction-scope",
        "storage-ordinary-settings-reads",
        "blog-routable-slugs-sealed",
        "orgs-solo-saas-mode-accessor",
        "blog-solo-public-content",
        "analytics-reader-shim-adoption",
        "analytics-reader-managed-assets",
        "blog-source-identified-post-import",
        "orgs-external-publication-date-opt-in",
        "blog-public-markdown-rendering",
        "blog-publication-slug-helpers",
        "blog-compact-service-owner",
        "forms-public-page-metadata-sealed",
        "social-public-page-metadata-sealed",
        "notifications-off-retains-provider-settings-sealed",
        "notifications-settings-snapshot-direct-reads-sealed",
        "notifications-zero-send-is-delivery-failure-sealed",
        "social-missing-relation-savepoint-sealed",
        "analytics-settings-snapshot-direct-reads-sealed",
        "analytics-dashboard-staff-only-access-sealed",
        "orgs-site-wide-paths-skip-tenant-resolution-sealed",
        "orgs-partial-save-publication-state-sealed",
        "orgs-publication-marker-transitions",
        "backups-policy-snapshot-direct-reads-sealed",
        "backups-catalog-maintenance-boundary-sealed",
        "backups-restore-claim-ownership-v2-sealed",
        "backups-catalog-maintenance-retention-sealed",
        "backups-partial-media-sync-failure-sealed",
        "backups-restored-snapshot-relink-guard-sealed",
        "listings-routable-slug-publication-checks",
        "canonical-site-origin-adoption",
        "social-canonical-origin",
        "forms-canonical-origin",
        "billing-canonical-origin",
        "blog-canonical-site-origin-sealed",
        "listings-canonical-site-origin-sealed",
        "runtime-facade-lazy-dispatch",
        "vite-8-3-7-security-floor",
    }


def test_split_boundary_accepts_marked_and_grandfathered(tmp_path: Path) -> None:
    """Marked and grandfathered steps load; the marker reads back parsed."""
    declaration = load_project_contract_vintage(
        _write_split(
            tmp_path,
            _informational_step("legacy-step", order=0)
            + _informational_step(
                "marked-step",
                order=1,
                extra="    structured_evidence: true\n",
            ),
        )
    )

    by_id = {step.id: step for step in declaration.steps}
    assert by_id["legacy-step"].structured_evidence is False
    assert by_id["marked-step"].structured_evidence is True


def test_split_boundary_refuses_unmarked_new_step(tmp_path: Path) -> None:
    """An unmarked step outside the fixed set refuses at assembly."""
    with pytest.raises(ManifestError, match="neither marked"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _informational_step("legacy-step", order=0)
                + _informational_step("new-step", order=1),
            )
        )


def test_no_boundary_declared_keeps_historical_loading(tmp_path: Path) -> None:
    """A declaration without the introduction loads unmarked steps unchanged."""
    declaration = load_project_contract_vintage(
        _write_split(
            tmp_path,
            _informational_step("new-step", order=0),
            index_body="direct_upgrade_floor: '0.90.0'\n",
        )
    )

    assert declaration.structured_evidence_since is None
    assert declaration.structured_evidence_grandfathered_ids == ()
    assert declaration.steps[0].structured_evidence is False

    with pytest.raises(ManifestError, match="no 'structured_evidence_since'"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _informational_step(
                    "marked-step",
                    order=0,
                    extra="    structured_evidence: true\n",
                ),
                index_body="direct_upgrade_floor: '0.90.0'\n",
            )
        )


def test_grandfathered_set_naming_unknown_or_marked_step_refuses(
    tmp_path: Path,
) -> None:
    """Set entries must name assembled unmarked steps."""
    with pytest.raises(ManifestError, match="names unknown step"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _informational_step("legacy-step", order=0),
                index_body=_index_body(grandfathered=("missing-step",)),
            )
        )

    with pytest.raises(ManifestError, match="names marked step"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _informational_step(
                    "marked-step",
                    order=0,
                    extra="    structured_evidence: true\n",
                ),
                index_body=_index_body(grandfathered=("marked-step",)),
            )
        )


def test_malformed_boundary_index_refuses(tmp_path: Path) -> None:
    """Duplicate entries, a malformed release, and a set without introduction refuse."""
    steps = _informational_step("legacy-step", order=0)

    with pytest.raises(ManifestError, match="repeats"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                steps,
                index_body=(
                    "structured_evidence_since: '0.91.0'\n"
                    "structured_evidence_grandfathered_ids:\n"
                    "  - legacy-step\n"
                    "  - legacy-step\n"
                ),
            )
        )

    with pytest.raises(ManifestError, match="dotted-numeric"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                steps,
                index_body=_index_body(since="'not-a-release'"),
            )
        )

    with pytest.raises(ManifestError, match="requires"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                steps,
                index_body=_index_body(since=None, grandfathered=("legacy-step",)),
            )
        )

    with pytest.raises(ManifestError, match="non-empty list"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                steps,
                index_body=(
                    "structured_evidence_since: '0.91.0'\n"
                    "structured_evidence_grandfathered_ids: []\n"
                ),
            )
        )

    with pytest.raises(ManifestError, match="non-empty string"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                steps,
                index_body=(
                    "structured_evidence_since: '0.91.0'\n"
                    "structured_evidence_grandfathered_ids:\n"
                    "  - legacy-step\n"
                    "  - ''\n"
                ),
            )
        )


def test_non_boolean_marker_refuses(tmp_path: Path) -> None:
    """A quoted marker string is not a boolean declaration."""
    with pytest.raises(ManifestError, match="must be a boolean"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _informational_step(
                    "marked-step",
                    order=0,
                    extra="    structured_evidence: 'true'\n",
                ),
                index_body=_index_body(),
            )
        )


def test_zero_and_multiple_check_modes_refuse_at_split_assembly(
    tmp_path: Path,
) -> None:
    """A target declaring zero or several modes carries no grandfathered pass."""
    marker_index = _index_body(grandfathered=("legacy-step",))

    with pytest.raises(ManifestError, match="exactly one"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _manual_step(
                    "legacy-step",
                    content_check=('    content_check:\n      path: "settings.py"\n'),
                ),
                index_body=marker_index,
            )
        )

    with pytest.raises(ManifestError, match="exactly one"):
        load_project_contract_vintage(
            _write_split(
                tmp_path,
                _manual_step(
                    "legacy-step",
                    content_check=(
                        "    content_check:\n"
                        '      path: "settings.py"\n'
                        '      contains: "X"\n'
                        f'      sha256: "{"a" * 64}"\n'
                    ),
                ),
                index_body=marker_index,
            )
        )


def test_inline_layout_applies_the_same_boundary(tmp_path: Path) -> None:
    """The inline twin refuses the same unmarked new step and accepts the marked one."""
    declaration_path = tmp_path / "project_contract.yml"

    def _inline(*, marked: bool, grandfathered: tuple[str, ...]) -> str:
        marker = "    structured_evidence: true\n" if marked else ""
        return (
            _index_body(grandfathered=grandfathered) + "steps:\n"
            "  - id: inline-step\n"
            "    class: informational\n"
            f"{marker}"
            "    minimum: '0.91.0'\n"
            "    title: inline-step\n"
            "    adoption_steps: [Adopt inline-step]\n"
        )

    declaration_path.write_text(
        _inline(marked=False, grandfathered=()), encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="neither marked"):
        load_project_contract_vintage(declaration_path)

    declaration_path.write_text(
        _inline(marked=True, grandfathered=()), encoding="utf-8"
    )
    declaration = load_project_contract_vintage(declaration_path)
    assert declaration.steps[0].structured_evidence is True

    declaration_path.write_text(
        _inline(marked=False, grandfathered=("inline-step",)), encoding="utf-8"
    )
    declaration = load_project_contract_vintage(declaration_path)
    assert declaration.steps[0].structured_evidence is False
