"""Behavioral tests for the donor design port.

The fresh-first workflow must copy the donor's design into the recipient's
never-overwritten ``frontend/design/`` layer: every file of a donor that has
its own design layer, or the two legacy sources (``frontend/src/index.css``
and ``frontend/tailwind.config.js``) for a donor generated before the layer
existed.  The recipient must carry the layer; a donor with no design source
at all keeps the fresh recipient design, while references the migration
cannot preserve — an uncarried target or an undecodable stylesheet — block
before mutation.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from quickscale_core.generator import ProjectGenerator
from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    _iterate_stage_dir,
    plan_website_migration,
    run_website_migration,
)
from test_website_migration import _docker_verification_result

SLUG = "design-site"
CUSTOM_TOKEN = "--primary: oklch(0.5 0.1 30);"
LEGACY_STYLESHEET = (
    "@tailwind base;\n"
    "@tailwind components;\n"
    "@tailwind utilities;\n\n"
    ":root {\n  --primary: 200 50% 40%;\n}\n"
)


def _write_project_config(project: Path, slug: str) -> None:
    package = slug.replace("-", "_")
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
        "docker: {}\n"
    )


def _generate_project(root: Path, slug: str) -> Path:
    project = root / slug
    ProjectGenerator(theme="showcase_react").generate(slug, project)
    _write_project_config(project, slug)
    return project


def _install_subprocess_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def fake_run(argv: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        command = tuple(argv)  # type: ignore[arg-type]
        calls.append(command)
        if command[:1] == ("docker",):
            return _docker_verification_result(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def test_fresh_first_ports_the_donor_design_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_tokens = donor / "frontend" / "design" / "tokens.css"
    donor_tokens.write_text(
        donor_tokens.read_text().replace(
            "--primary: oklch(0.21 0.006 285.884);", CUSTOM_TOKEN
        )
    )
    donor_font = donor / "frontend" / "design" / "fonts" / "Brand.woff2"
    donor_font.write_bytes(b"donor-brand-font")
    donor_logo = donor / "frontend" / "design" / "brand" / "logo.svg"
    donor_logo.write_text("<svg>darling-brand</svg>\n")

    recipient_tokens = recipient / "frontend" / "design" / "tokens.css"
    recipient_tokens.write_text("/* stale recipient tokens */\n")

    _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert "port-donor-design" in [step.step for step in report.completed_steps]
    assert recipient_tokens.read_text() == donor_tokens.read_text()
    assert (
        recipient / "frontend" / "design" / "fonts" / "Brand.woff2"
    ).read_bytes() == (b"donor-brand-font")
    assert (recipient / "frontend" / "design" / "brand" / "logo.svg").read_text() == (
        donor_logo.read_text()
    )
    # The donor tree stays read-only.
    assert CUSTOM_TOKEN in donor_tokens.read_text()
    assert donor_font.read_bytes() == b"donor-brand-font"


def test_fresh_first_blocks_legacy_design_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_design = donor / "frontend" / "design"
    legacy_stylesheet = LEGACY_STYLESHEET
    legacy_config = "export default {\n  content: ['./index.html'],\n}\n"
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "index.css").write_text(legacy_stylesheet)
    (donor / "frontend" / "tailwind.config.js").write_text(
        legacy_config + "// donor legacy config\n"
    )
    recipient_tokens = recipient / "frontend" / "design" / "tokens.css"
    recipient_tokens_before = recipient_tokens.read_text()

    _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "predates Tailwind 4" in blocker and "sa365-tailwind4-theme" in blocker
        for blocker in report.blockers
    )
    # A refused donor mutates nothing; the recipient keeps its Tailwind 4 design.
    assert recipient_tokens.read_text() == recipient_tokens_before
    assert not (recipient / "frontend" / "design" / "tailwind.preset.js").exists()
    assert not (donor / "frontend" / "design").exists()


def test_plan_reports_the_design_refusal_beside_a_runtime_blocker(
    tmp_path: Path,
) -> None:
    """An earlier runtime blocker must not hide the pre-Tailwind design refusal."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_design = donor / "frontend" / "design"
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "index.css").write_text(LEGACY_STYLESHEET)
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )
    package = SLUG.replace("-", "_")
    (donor / package / "settings" / "production.py").write_text(
        "DATABASES = {\n"
        '    "default": {\n'
        '        "ENGINE": "django.db.backends.postgresql",\n'
        '        "NAME": "donor",\n'
        "    }\n"
        "}\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    ), report.blockers
    assert any(
        "predates Tailwind 4" in blocker and "sa365-tailwind4-theme" in blocker
        for blocker in report.blockers
    ), report.blockers


def test_plan_reports_all_three_diagnostics_when_the_recipient_layer_is_missing(
    tmp_path: Path,
) -> None:
    """A recipient-side failure must not hide the donor-side design refusal."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_design = donor / "frontend" / "design"
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "index.css").write_text(LEGACY_STYLESHEET)
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )
    package = SLUG.replace("-", "_")
    (donor / package / "settings" / "production.py").write_text(
        "DATABASES = {\n"
        '    "default": {\n'
        '        "ENGINE": "django.db.backends.postgresql",\n'
        '        "NAME": "donor",\n'
        "    }\n"
        "}\n"
    )
    shutil.rmtree(recipient / "frontend" / "design")

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not select its database through the QuickScale runtime settings facade"
        in blocker
        for blocker in report.blockers
    ), report.blockers
    assert any(
        "the recipient has no" in blocker and "frontend/design" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert any(
        "predates Tailwind 4" in blocker and "sa365-tailwind4-theme" in blocker
        for blocker in report.blockers
    ), report.blockers
    # A blocked plan mutates nothing and schedules no execution.
    assert report.planned_actions == []
    assert report.changed_files == []


def test_plan_lists_the_design_port_action(tmp_path: Path) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    actions = {action.step: action for action in report.planned_actions}
    assert "port-donor-design" in actions
    assert (
        str(recipient / "frontend" / "design") in actions["port-donor-design"].targets
    )
    assert (
        str(donor / "frontend" / "design" / "tokens.css")
        in actions["port-donor-design"].targets
    )
    assert report.changed_files == []


def test_plan_blocks_when_the_recipient_lacks_the_design_layer(
    tmp_path: Path,
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    shutil.rmtree(recipient / "frontend" / "design")

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Design-layer preflight failed" in blocker and "frontend/design" in blocker
        for blocker in report.blockers
    )


def test_plan_keeps_the_fresh_design_when_the_donor_has_none(tmp_path: Path) -> None:
    """A donor with no design source has nothing to port; nothing blocks."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    shutil.rmtree(donor / "frontend" / "design")
    (donor / "frontend" / "src" / "index.css").unlink()

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert any(
        check.name == "fresh-first-design-layer"
        and check.status == "passed"
        and "no design source" in check.detail
        for check in report.preflight_checks
    )


def test_plan_blocks_when_a_recipient_design_destination_is_a_symlink(
    tmp_path: Path,
) -> None:
    """A linked recipient design root must be refused before any mutation.

    The executor removes each destination before copying, so a linked design
    root could make it delete donor files through the link.
    """
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    donor_before = {
        path.relative_to(donor): path.read_bytes()
        for path in sorted(donor_design.rglob("*"))
        if path.is_file()
    }
    shutil.rmtree(recipient / "frontend" / "design")
    (recipient / "frontend" / "design").symlink_to(
        donor_design, target_is_directory=True
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "symbolic link" in blocker and "frontend/design" in blocker
        for blocker in report.blockers
    )
    donor_after = {
        path.relative_to(donor): path.read_bytes()
        for path in sorted(donor_design.rglob("*"))
        if path.is_file()
    }
    assert donor_after == donor_before


def test_plan_blocks_when_a_recipient_design_subdirectory_is_a_symlink(
    tmp_path: Path,
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    linked_target = recipient / "frontend" / "src" / "assets"
    linked_target.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(recipient / "frontend" / "design" / "fonts")
    (recipient / "frontend" / "design" / "fonts").symlink_to(
        linked_target, target_is_directory=True
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "symbolic link" in blocker and "frontend/design/fonts" in blocker
        for blocker in report.blockers
    )


def test_legacy_stylesheet_reference_rebasing_is_unit_covered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused legacy donor never reaches the port; the rebase stays unit-tested."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "index.css").write_text(stylesheet)
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )
    recipient_tokens = recipient / "frontend" / "design" / "tokens.css"
    recipient_tokens_before = recipient_tokens.read_text()

    _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert recipient_tokens.read_text() == recipient_tokens_before

    from quickscale_devtools.website_migration import design_layer

    rebased = design_layer._relocate_legacy_stylesheet(
        '@import "./assets/extra.css";\n'
        + stylesheet
        + '\n@font-face { src: url("./assets/Brand.woff2"); }\n'
        + ".hero { background-image: url(assets/Hero.png); }\n"
        + '.icon { background: url("./assets/Icon.svg?v=3"); }\n'
        + '.parentref { background: url("../src/assets/Icon.svg"); }\n'
        + '.absolute { background: url("/static/absolute.png"); }\n'
        + '.inline { background: url("data:image/png;base64,AAAA"); }\n'
        + '.shared { background: url("../shared/z.png"); }\n'
    )
    assert '@import "../src/assets/extra.css";' in rebased
    assert 'url("../src/assets/Brand.woff2")' in rebased
    assert "url(../src/assets/Hero.png)" in rebased
    assert 'url("../src/assets/Icon.svg?v=3")' in rebased
    assert 'url("../src/assets/Icon.svg")' in rebased
    assert 'url("/static/absolute.png")' in rebased
    assert 'url("data:image/png;base64,AAAA")' in rebased
    assert 'url("../shared/z.png")' in rebased
    assert 'url("./assets/' not in rebased


def test_plan_blocks_when_the_legacy_stylesheet_references_an_uncarried_file(
    tmp_path: Path,
) -> None:
    """A relative reference whose target the migration cannot preserve blocks.

    Only utility directories, component directories, and generator-emitted
    paths survive fresh-first; a stylesheet reference to anything else would
    silently break, so it must be named before mutation.
    """
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./extra.css";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "references files the migration does not carry" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )


def test_plan_blocks_when_a_query_suffixed_reference_target_is_uncarried(
    tmp_path: Path,
) -> None:
    """A ?query/#fragment suffix must not hide an uncarried target.

    The suffix names no file; the filesystem path is what the preservation
    oracle must resolve and block on.
    """
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./extra.css?v=1";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "references files the migration does not carry" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )


def test_plan_blocks_when_a_flat_component_file_reference_is_uncarried(
    tmp_path: Path,
) -> None:
    """The oracle must match the executor's directory-only component copy.

    Fresh-first copies component *directories*; a regular file directly under
    frontend/src/components/ is never transplanted, so a reference to one must
    block rather than pass as preserved.
    """
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "components").mkdir(parents=True, exist_ok=True)
    (donor / "frontend" / "src" / "components" / "custom.css").write_text(
        ".custom { color: red; }\n"
    )
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./components/custom.css";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "references files the migration does not carry" in blocker
        and "frontend/src/components/custom.css" in blocker
        for blocker in report.blockers
    )


def test_plan_blocks_when_the_legacy_tailwind_config_loads_a_relative_module(
    tmp_path: Path,
) -> None:
    """Relocation cannot rebase relative module specifiers without guessing."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    (donor / "frontend" / "src" / "index.css").write_text(
        (donor_design / "tokens.css").read_text()
    )
    shutil.rmtree(donor_design)
    (donor / "frontend" / "tailwind.config.js").write_text(
        'import colors from "./src/data/colors.js";\n'
        "export default { theme: { extend: { colors } } };\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "relative modules that relocation" in blocker
        and "./src/data/colors.js" in blocker
        for blocker in report.blockers
    )


def test_design_layer_build_artifacts_are_not_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)

    donor_layer = donor / "frontend" / "design"
    (donor_layer / ".env").write_text("DONOR_SECRET=do-not-copy\n")
    (donor_layer / "node_modules" / "pkg").mkdir(parents=True)
    (donor_layer / "node_modules" / "pkg" / "index.js").write_text(
        "module.exports = 1;\n"
    )
    (donor_layer / "cache").mkdir()
    (donor_layer / "cache" / "state.pyc").write_bytes(b"cache-bytes")
    (donor_layer / "fonts" / "Brand.woff2").write_bytes(b"donor-font")

    _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    recipient_layer = recipient / "frontend" / "design"
    assert (recipient_layer / "fonts" / "Brand.woff2").read_bytes() == b"donor-font"
    assert not (recipient_layer / ".env").exists()
    assert not (recipient_layer / "node_modules").exists()
    assert not (recipient_layer / "cache").exists()


def test_plan_blocks_when_a_reference_escapes_a_copied_directory(
    tmp_path: Path,
) -> None:
    """Normalization must expose a target that only lexically looks carried.

    ``./assets/../extra.css`` starts with a copied utility directory but
    actually resolves to the uncarried frontend/src/extra.css.
    """
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./assets/../extra.css";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "references files the migration does not carry" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )


def test_plan_blocks_when_a_design_layer_stylesheet_references_an_uncarried_file(
    tmp_path: Path,
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    donor_tokens = donor / "frontend" / "design" / "tokens.css"
    donor_tokens.write_text('@import "../src/extra.css";\n' + donor_tokens.read_text())

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "references files the migration does not carry" in blocker
        and "frontend/design/tokens.css" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )


def test_design_layer_same_layer_references_are_carried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A design-layer stylesheet may import another file the port itself carries."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    donor_tokens = donor / "frontend" / "design" / "tokens.css"
    donor_tokens.write_text('@import "./custom.css";\n' + donor_tokens.read_text())
    (donor / "frontend" / "design" / "custom.css").write_text(
        ".custom { color: red; }\n"
    )

    _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert (
        recipient / "frontend" / "design" / "custom.css"
    ).read_text() == ".custom { color: red; }\n"
    assert (
        '@import "./custom.css";'
        in (recipient / "frontend" / "design" / "tokens.css").read_text()
    )


def test_iterate_blocks_before_replacing_the_recipient_on_a_bad_design_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A donor-side design failure must block before staged apply and replacement."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./extra.css";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()


def test_iterate_reports_the_design_refusal_beside_a_manifest_blocker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A manifest blocker must not hide the pre-Tailwind design refusal."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")

    shutil.rmtree(donor / "frontend" / "design")
    (donor / "frontend" / "src" / "index.css").write_text(LEGACY_STYLESHEET)
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )
    (donor / "frontend" / "package.json").write_text("{not a manifest\n")

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor frontend manifest preflight failed" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert any(
        "predates Tailwind 4" in blocker and "sa365-tailwind4-theme" in blocker
        for blocker in report.blockers
    ), report.blockers


def test_iterate_blocks_before_regeneration_when_a_stylesheet_cannot_be_decoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An undecodable stylesheet must fail closed, not skip reference checks."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    custom = donor / "frontend" / "design" / "custom.css"
    custom.write_bytes(
        (
            '@charset "ISO-8859-1";\n@import "../src/extra.css";\n/* caf\u00e9 */\n'
        ).encode("latin-1")
    )

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "frontend/design/custom.css" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()


def test_iterate_blocks_when_an_extensionless_module_target_is_uncarried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Extensionless module specifiers must resolve to their donor target."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    (donor / "frontend" / "src" / "colors.json").write_text('{"primary": "red"}\n')
    (donor / "frontend" / "design" / "helpers.cjs").write_text(
        'module.exports = require("../src/colors");\n'
    )

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "frontend/src/colors.json" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()


def test_extensionless_module_import_of_a_carried_target_is_allowed(
    tmp_path: Path,
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    assets = donor / "frontend" / "src" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "colors.json").write_text('{"primary": "red"}\n')
    donor_design_module = donor / "frontend" / "design" / "colors.js"
    donor_design_module.write_text('import colors from "../src/assets/colors";\n')

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers


def test_iterate_blocks_when_a_module_target_is_a_package_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Package-manifest directory loading is unsupported and must fail closed."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    (donor / "frontend" / "src" / "colors.json").write_text('{"primary": "red"}\n')
    package_dir = donor / "frontend" / "src" / "assets" / "helpers"
    package_dir.mkdir(parents=True)
    (package_dir / "package.json").write_text('{"main": "../../colors.json"}\n')
    (donor / "frontend" / "design" / "helpers.cjs").write_text(
        'module.exports = require("../src/assets/helpers");\n'
    )

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "package-manifest" in blocker
        and "frontend/src/assets/helpers/package.json" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()


def test_iterate_blocks_before_regeneration_when_a_layer_module_import_is_uncarried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A carried design-layer module may not import an uncarried file."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    (donor / "frontend" / "src" / "colors.js").write_text("export default {};\n")
    donor_design_module = donor / "frontend" / "design" / "colors.js"
    donor_design_module.write_text('import colors from "../src/colors.js";\n')

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "frontend/src/colors.js" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()


def test_design_layer_module_import_of_a_carried_dependency_is_allowed(
    tmp_path: Path,
) -> None:
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", SLUG)
    assets = donor / "frontend" / "src" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "colors.js").write_text("export default {};\n")
    donor_design_module = donor / "frontend" / "design" / "colors.js"
    donor_design_module.write_text('import colors from "../src/assets/colors.js";\n')

    report = plan_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers


def test_iterate_blocks_before_regeneration_on_a_transitive_stylesheet_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An imported partial's own uncarried imports must block before mutation."""
    donor = _generate_project(tmp_path / "donor-root", SLUG)
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-design-site")
    marker = recipient / "keep-marker.txt"
    marker.write_text("previous recipient\n")

    donor_design = donor / "frontend" / "design"
    stylesheet = LEGACY_STYLESHEET
    shutil.rmtree(donor_design)
    assets = donor / "frontend" / "src" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "brand.css").write_text('@import "../extra.css";\n')
    (donor / "frontend" / "src" / "extra.css").write_text("/* donor partial */\n")
    (donor / "frontend" / "src" / "index.css").write_text(
        '@import "./assets/brand.css";\n' + stylesheet
    )
    (donor / "frontend" / "tailwind.config.js").write_text(
        "// donor legacy config\nexport default {};\n"
    )

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a blocked donor must not reach staged apply")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Donor design-source preflight failed" in blocker
        and "frontend/src/extra.css" in blocker
        for blocker in report.blockers
    )
    assert marker.read_text() == "previous recipient\n"
    assert not _iterate_stage_dir(recipient).exists()
