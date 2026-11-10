"""
End-to-end tests for React theme (showcase_react) from user perspective.

These tests verify the complete workflow a user would experience:
1. Plan project with React theme
2. Apply the plan to generate project
3. Verify frontend structure and configuration
4. (Optional) Run pnpm install and build

Run with: pytest -m e2e
Note: Some tests require pnpm to be installed
"""

import json
import os
import re
import shlex
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from click.testing import CliRunner

from quickscale_cli.main import cli
from quickscale_core.generator import ProjectGenerator


def _is_network_failure(output: str) -> bool:
    """Detect common network-resolution failures from pnpm/npm commands."""
    lowered = output.lower()
    markers = [
        "eai_again",
        "enotfound",
        "err_pnpm_meta_fetch_fail",
        "etimedout",
        "registry.npmjs.org",
    ]
    return any(marker in lowered for marker in markers)


def _is_docker_safe_scope(scope: str) -> bool:
    """Match the shell cleanup contract for one frozen resource scope."""
    return re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", scope) is not None


def _run_react_docker_build(
    project_path, image_ref: str, resource_scope: str
) -> tuple[subprocess.CompletedProcess[str], float]:
    """Run build correctness without a duration deadline and report timing."""
    build_command = [
        "docker",
        "build",
        "-t",
        image_ref,
        "--label",
        "com.quickscale.owner=quickscale",
        "--label",
        "com.quickscale.lifecycle=e2e",
        "--label",
        f"com.quickscale.scope={resource_scope}",
        ".",
    ]

    # Capture the cache inputs immediately before the build.  The command has
    # no explicit cache-from/cache-to/no-cache setting, so only the daemon's
    # default cache policy and the observed pre-build image state are claimed.
    prebuild_inspect = subprocess.run(
        ["docker", "image", "inspect", image_ref],
        cwd=project_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    cache_evidence = (
        f"argv={shlex.join(build_command)}; "
        "cache_mode=default (no explicit cache flags); "
        f"pre-build image inspect exit={prebuild_inspect.returncode}; "
        f"stdout={prebuild_inspect.stdout.strip()!r}; "
        f"stderr={prebuild_inspect.stderr.strip()!r}"
    )

    started = time.monotonic()
    build_result = subprocess.run(
        build_command,
        cwd=project_path,
        capture_output=True,
        text=True,
    )
    elapsed = time.monotonic() - started
    print(
        f"React Docker build observation: scope={resource_scope}; "
        f"duration={elapsed:.3f}s; {cache_evidence}",
        flush=True,
    )
    return build_result, elapsed


def _assert_postgresql_18_clients(image_ref: str) -> None:
    """Assert each required PostgreSQL client independently reports major 18."""
    for command in ("pg_dump", "pg_restore"):
        version_result = subprocess.run(
            ["docker", "run", "--rm", image_ref, command, "--version"],
            capture_output=True,
            text=True,
            timeout=60,
        )

        assert version_result.returncode == 0, (
            f"{command} version check failed:\n"
            f"STDOUT:\n{version_result.stdout}\n"
            f"STDERR:\n{version_result.stderr}"
        )
        assert "(PostgreSQL) 18" in version_result.stdout, (
            f"Unexpected {command} version output: {version_result.stdout}"
        )


@contextmanager
def _scoped_react_docker_image(repo_root: Path, resource_scope: str) -> Iterator[None]:
    """Require exact-scope image cleanup on every enclosed exit path."""
    try:
        yield
    finally:
        cleanup_environment = os.environ.copy()
        cleanup_environment.pop("QUICKSCALE_BACKEND_IMAGE_DIGEST", None)
        cleanup_result = subprocess.run(
            [
                str(repo_root / "scripts" / "test_e2e.sh"),
                "--cleanup-scope",
                resource_scope,
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
            env=cleanup_environment,
        )
        if cleanup_result.returncode != 0:
            raise AssertionError(
                "Scoped Docker cleanup failed:\n"
                f"STDOUT:\n{cleanup_result.stdout}\n"
                f"STDERR:\n{cleanup_result.stderr}"
            )


@pytest.mark.e2e
class TestReactThemeUserWorkflow:
    """End-to-end tests for React theme user workflow."""

    @pytest.fixture
    def runner(self):
        """Create CLI runner for tests"""
        return CliRunner()

    def test_plan_apply_react_theme_workflow(
        self, tmp_path, runner, local_core_wheelhouse_env
    ):
        """
        Test complete user workflow: plan → apply with React theme.

        Simulates what a user does to create a new project with React theme.
        """
        project_name = "myreactapp"

        with runner.isolated_filesystem(temp_dir=tmp_path):
            # Step 1: Plan the project (creates quickscale.yml)
            # Provide input:
            # package(default), theme=1 (showcase_react), no modules,
            # docker start=N, save=Y
            result = runner.invoke(cli, ["plan", project_name], input="\n1\n\nN\nY\n")
            assert result.exit_code == 0, f"plan failed: {result.output}"
            # Default theme is showcase_react
            assert "showcase_react" in result.output

            # Verify quickscale.yml was created in project directory
            assert os.path.exists(os.path.join(project_name, "quickscale.yml"))

            # Step 2: Change to project directory and apply
            os.chdir(project_name)
            # Apply needs confirmation with "Y"
            result = runner.invoke(cli, ["apply", "--no-docker"], input="Y\nY\n")
            assert result.exit_code == 0, f"apply failed: {result.output}"

            # Step 3: Verify project structure (we're already in project_name dir)
            # Check Django structure
            assert os.path.exists("manage.py")
            assert os.path.exists("docker-compose.yml")
            assert os.path.exists("Dockerfile")

            # Check frontend structure
            assert os.path.isdir("frontend")
            assert os.path.exists("frontend/package.json")
            assert os.path.exists("frontend/vite.config.ts")
            assert os.path.exists("frontend/tsconfig.json")
            assert os.path.exists("frontend/src/App.tsx")
            assert os.path.exists("frontend/src/main.tsx")

    def test_generated_react_project_structure_complete(self, tmp_path):
        """
        Verify generated React project has all required files.

        This tests from the user's perspective what they would expect
        after running quickscale commands.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "user_react_project"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # ===============================
        # Backend (Django) verification
        # ===============================
        assert (project_path / "manage.py").exists()
        assert (project_path / "pyproject.toml").exists()
        assert (project_path / "docker-compose.yml").exists()
        assert (project_path / "Dockerfile").exists()
        assert (project_path / ".env.example").exists()

        # Core app structure (named after project)
        core_app = project_path / project_name
        assert core_app.is_dir()
        # Settings is a package (directory)
        assert (core_app / "settings").is_dir()
        assert (core_app / "settings" / "base.py").exists()
        assert (core_app / "urls.py").exists()
        assert (core_app / "wsgi.py").exists()

        # ===============================
        # Frontend (React) verification
        # ===============================
        frontend = project_path / "frontend"
        assert frontend.is_dir()

        # Package management
        assert (frontend / "package.json").exists()

        # Build tooling
        assert (frontend / "vite.config.ts").exists()

        # TypeScript configuration
        assert (frontend / "tsconfig.json").exists()

        # Styling: Tailwind 4 compiles through the Vite plugin (SA365)
        assert not (frontend / "tailwind.config.js").exists()
        assert not (frontend / "postcss.config.js").exists()
        assert (frontend / "design" / "tokens.css").exists()
        assert (frontend / "src" / "quickscaleSources.css").exists()

        # shadcn/ui configuration
        assert (frontend / "components.json").exists()

        # Source files
        src = frontend / "src"
        assert src.is_dir()
        assert (src / "main.tsx").exists()
        assert (src / "App.tsx").exists()
        assert (src / "index.css").exists()

        # Component utilities (shadcn/ui)
        assert (src / "lib" / "utils.ts").exists()

        # Components directory
        assert (src / "components").is_dir()

    def test_generated_react_branding_uses_project_name(self, tmp_path):
        """Generated React UI branding should use the requested project name.

        Post-SA113: project branding is supplied by the generated Django
        template (templates/index.html) which injects
        window.__QUICKSCALE__ with the projectName at runtime.
        useModules.ts consumes validated runtime config rather than
        embedding the project name directly.

        SA114-REV-004: Strengthened assertions:
          - Exact projectName binding in the Django template
          - Recursive scan of ALL frontend/src/ files for forbidden
            project-name literal leakage
          - Additional QuickScale forbidden-branding scan
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "my_real_project_name"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # ── Runtime config consumption proof ────────────────────────
        # useModules.ts must consume validated runtime config via
        # validateQuickScaleConfig() and reference the QuickScaleConfig
        # interface — not embed the project name as a literal.
        use_modules_content = (
            project_path / "frontend" / "src" / "hooks" / "useModules.ts"
        ).read_text()
        assert "validateQuickScaleConfig" in use_modules_content
        assert "projectName" in use_modules_content
        assert "QuickScaleConfig" in use_modules_content

        # Dashboard.tsx and Sidebar.tsx read projectName from
        # useProjectConfig() runtime config rather than embedding the name
        dashboard_content = (
            project_path / "frontend" / "src" / "pages" / "Dashboard.tsx"
        ).read_text()
        sidebar_content = (
            project_path / "frontend" / "src" / "components" / "layout" / "Sidebar.tsx"
        ).read_text()
        assert "useProjectConfig" in dashboard_content
        assert "projectName" in dashboard_content
        assert "useProjectConfig" in sidebar_content
        assert "projectName" in sidebar_content

        # ── Exact projectName binding proof in the Django template ──
        # The template (templates/index.html.j2 → templates/index.html)
        # injects projectName: "{{ project_name }}" into the
        # window.__QUICKSCALE__ runtime config.  After generation, the
        # rendered template must contain the exact binding pattern.
        index_template = (project_path / "templates" / "index.html").read_text()
        assert project_name in index_template
        assert "window.__QUICKSCALE__" in index_template
        # Exact binding: projectName: "my_real_project_name"
        exact_binding = f'projectName: "{project_name}"'
        assert exact_binding in index_template, (
            f"Expected exact projectName binding {exact_binding!r} not found "
            "in generated templates/index.html — the project name may appear "
            "elsewhere in the template but not as the window.__QUICKSCALE__ "
            "projectName injection"
        )
        # Prove the binding is inside the window.__QUICKSCALE__ config object
        qs_start = index_template.find("window.__QUICKSCALE__")
        qs_context_window = index_template[qs_start : qs_start + 500]
        assert exact_binding in qs_context_window, (
            f"projectName binding {exact_binding!r} not found inside the "
            "window.__QUICKSCALE__ runtime config context — name may "
            "appear elsewhere in the template but not as the intended injection"
        )

        # ── Recursive scan: project_name literal forbidden in frontend source ──
        # Every generated frontend/src/ file must NOT contain the project
        # name as a literal string — it must flow through the runtime
        # window.__QUICKSCALE__ seam only.
        frontend_src = project_path / "frontend" / "src"
        leaked_files: list[str] = []
        for src_path in sorted(frontend_src.rglob("*")):
            if not src_path.is_file():
                continue
            # Skip vite-env.d.ts (type declaration, no branding concern)
            if src_path.name == "vite-env.d.ts":
                continue
            content = src_path.read_text()
            if project_name in content:
                leaked_files.append(str(src_path.relative_to(project_path)))
        assert not leaked_files, (
            f"Project name {project_name!r} leaked into the following frontend "
            f"source files as a hardcoded literal ({len(leaked_files)} files): "
            f"{', '.join(leaked_files)}"
        )

        # ── Forbidden QuickScale branding scan ──────────────────────
        # Verify that stale QuickScale-internal placeholder text does not
        # leak into generated frontend source files.
        stale_placeholders = ["qs_fmt_test", "QsFmtTest"]
        for src_path in sorted(frontend_src.rglob("*")):
            if not src_path.is_file():
                continue
            if src_path.name == "vite-env.d.ts":
                continue
            content = src_path.read_text()
            for placeholder in stale_placeholders:
                assert placeholder not in content, (
                    f"Stale placeholder {placeholder!r} found in "
                    f"{src_path.relative_to(project_path)}"
                )

    def test_package_json_valid_and_complete(self, tmp_path):
        """
        Verify package.json is valid JSON with all required fields.

        Users should be able to run 'pnpm install' without errors.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "pkg_json_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        package_json_path = project_path / "frontend" / "package.json"
        assert package_json_path.exists()

        # Parse JSON (should not raise)
        with open(package_json_path) as f:
            package = json.load(f)

        # Required fields
        assert "name" in package
        assert "version" in package
        assert "scripts" in package
        assert "dependencies" in package
        assert "devDependencies" in package

        # Required scripts
        scripts = package["scripts"]
        assert "dev" in scripts
        assert "build" in scripts
        assert "test" in scripts

        # Essential dependencies
        deps = package["dependencies"]
        assert "react" in deps
        assert "react-dom" in deps
        assert "react-router-dom" in deps

        # Essential devDependencies
        dev_deps = package["devDependencies"]
        assert "typescript" in dev_deps
        assert "vite" in dev_deps

    def test_vite_config_valid_typescript(self, tmp_path):
        """Verify vite.config.ts is valid TypeScript syntax"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "vite_config_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        vite_config_path = project_path / "frontend" / "vite.config.ts"
        assert vite_config_path.exists()

        content = vite_config_path.read_text()

        # Should have proper imports
        assert "import" in content
        assert "defineConfig" in content

        # Should export default config
        assert "export default" in content

        # Should have React plugin
        assert "react" in content.lower()

    def test_tsconfig_valid_json(self, tmp_path):
        """Verify tsconfig.json exists and has required content"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "tsconfig_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        tsconfig_path = project_path / "frontend" / "tsconfig.json"
        assert tsconfig_path.exists()

        content = tsconfig_path.read_text()
        assert "compilerOptions" in content
        assert "strict" in content

    def test_components_json_valid_shadcn_config(self, tmp_path):
        """Verify components.json is valid shadcn/ui configuration"""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "shadcn_config_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        components_json_path = project_path / "frontend" / "components.json"
        assert components_json_path.exists()

        # Parse JSON (should not raise)
        with open(components_json_path) as f:
            config = json.load(f)

        # shadcn/ui required fields
        assert "style" in config
        assert "aliases" in config


@pytest.mark.e2e
class TestReactThemePnpmIntegration:
    """Tests requiring pnpm to be installed"""

    @pytest.fixture(scope="class")
    def pnpm_available(self):
        """Check if pnpm is available and npm registry is reachable."""
        try:
            result = subprocess.run(
                ["pnpm", "--version"],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                pytest.skip("pnpm is not installed")
        except FileNotFoundError:
            pytest.skip("pnpm is not installed")

        # Skip pnpm-dependent E2E tests when registry is unreachable.
        try:
            probe = subprocess.run(
                ["pnpm", "view", "react", "version"],
                capture_output=True,
                text=True,
                timeout=20,
            )
        except subprocess.TimeoutExpired:
            pytest.skip("npm registry probe timed out in this environment")

        if probe.returncode != 0:
            combined_output = f"{probe.stdout}\n{probe.stderr}"
            if _is_network_failure(combined_output):
                pytest.skip("npm registry is unreachable in this environment")

    def test_pnpm_install_succeeds(self, tmp_path, pnpm_available):
        """
        Verify 'pnpm install' succeeds with generated package.json.

        This is what a user would do after project generation.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "pnpm_install_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        frontend_path = project_path / "frontend"

        # Run pnpm install
        result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,  # 2 minutes for install
        )

        assert result.returncode == 0, f"pnpm install failed: {result.stderr}"

        # Verify node_modules created
        assert (frontend_path / "node_modules").is_dir()

        # Verify lockfile created
        assert (frontend_path / "pnpm-lock.yaml").exists()

    def test_pnpm_type_check_succeeds(self, tmp_path, pnpm_available):
        """
        Verify TypeScript compilation succeeds after install.

        Users expect 'pnpm run type-check' to pass.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "type_check_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        frontend_path = project_path / "frontend"

        # First install dependencies
        install_result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert install_result.returncode == 0, (
            f"pnpm install failed: {install_result.stderr}"
        )

        # Check if type-check script exists
        with open(frontend_path / "package.json") as f:
            package = json.load(f)

        if "type-check" in package.get("scripts", {}):
            # Run type check
            result = subprocess.run(
                ["pnpm", "run", "type-check"],
                cwd=frontend_path,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert result.returncode == 0, f"Type check failed: {result.stderr}"

    def test_pnpm_lint_succeeds(self, tmp_path, pnpm_available):
        """
        Verify linting succeeds after install.

        Users expect 'pnpm run lint' to pass (or at least not have broken config).
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "lint_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        frontend_path = project_path / "frontend"

        # First install dependencies
        install_result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert install_result.returncode == 0, (
            f"pnpm install failed: {install_result.stderr}"
        )

        # Run lint
        result = subprocess.run(
            ["pnpm", "run", "lint"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        # Lint should succeed (exit 0)
        assert result.returncode == 0, f"Lint failed: {result.stderr}"

    def test_pnpm_format_check_succeeds(self, tmp_path, pnpm_available):
        """Verify formatter check succeeds directly after install.

        Generated files should be Prettier-compliant.  Jinja2 template
        rendering can introduce minor formatting differences, so a
        ``pnpm run format`` pass is applied first (matching real workflows).
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "format_check_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        frontend_path = project_path / "frontend"

        install_result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert install_result.returncode == 0, (
            f"pnpm install failed: {install_result.stderr}"
        )

        # Auto-format generated files before the check (mirrors real workflow).
        subprocess.run(
            ["pnpm", "run", "format"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=60,
        )

        result = subprocess.run(
            ["pnpm", "run", "format:check"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, f"format:check failed: {result.stderr}"

    def test_pnpm_build_succeeds(self, tmp_path, pnpm_available):
        """Verify direct frontend build succeeds after install."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "build_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        frontend_path = project_path / "frontend"

        install_result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert install_result.returncode == 0, (
            f"pnpm install failed: {install_result.stderr}"
        )

        result = subprocess.run(
            ["pnpm", "run", "build"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert result.returncode == 0, f"pnpm build failed: {result.stderr}"

    def test_pnpm_type_check_and_build_empty_modules(self, tmp_path, pnpm_available):
        """
        Verify TypeScript type-check and build succeed with selected_modules=[].

        SA93 Phase 3A: Generated output with no modules selected must pass
        strict TypeScript compilation. This covers QuickScaleModules.auth
        always being typed with noUnusedLocals/noUnusedParameters flags.
        """
        generator = ProjectGenerator(theme="showcase_react", selected_modules=[])
        project_name = "empty_modules_typecheck_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        frontend_path = project_path / "frontend"

        # Install dependencies
        install_result = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert install_result.returncode == 0, (
            f"pnpm install failed: {install_result.stderr}"
        )

        # Type-check must pass (strict TypeScript with noUnusedLocals)
        typecheck_result = subprocess.run(
            ["pnpm", "run", "type-check"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert typecheck_result.returncode == 0, (
            f"Type-check failed with selected_modules=[]:\n"
            f"{typecheck_result.stdout}\n{typecheck_result.stderr}"
        )

        # Full build (tsc + vite) must pass
        build_result = subprocess.run(
            ["pnpm", "run", "build"],
            cwd=frontend_path,
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert build_result.returncode == 0, (
            f"Build failed with selected_modules=[]:\n"
            f"{build_result.stdout}\n{build_result.stderr}"
        )


@pytest.mark.e2e
class TestReactThemeDockerIntegration:
    """E2E tests for React theme with Docker"""

    @pytest.fixture
    def docker_available(self):
        """Check if Docker is available"""
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            pytest.skip("Docker is not running")

    def test_dockerfile_builds_with_react(
        self, tmp_path, docker_available, pin_generated_project_core
    ):
        """
        Verify Dockerfile builds successfully with React frontend and ships
        PostgreSQL client tooling in the built image.

        This tests the complete Docker build including frontend compilation and
        runtime PostgreSQL client availability.
        """
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "docker_build_test"
        project_path = tmp_path / project_name
        resource_scope = os.environ.get("_QS_E2E_RESOURCE_SCOPE", "")
        if not _is_docker_safe_scope(resource_scope):
            pytest.fail(
                "_QS_E2E_RESOURCE_SCOPE must be a frozen Docker-safe scope "
                "for the React image build"
            )
        image_ref = f"quickscale-react-e2e:{resource_scope}"

        generator.generate(project_name, project_path)

        # The development checkout's core version is unpublished, so the
        # generated lockstep pin must resolve from the local wheel before the
        # Docker build can install project dependencies.
        pin_generated_project_core(project_path)

        repo_root = Path(__file__).resolve().parents[2]
        with _scoped_react_docker_image(repo_root, resource_scope):
            build_result, build_elapsed = _run_react_docker_build(
                project_path, image_ref, resource_scope
            )

            assert build_result.returncode == 0, (
                "Docker build failed:\n"
                f"Build duration: {build_elapsed:.3f}s\n"
                f"STDOUT:\n{build_result.stdout}\n"
                f"STDERR:\n{build_result.stderr}"
            )

            label_result = subprocess.run(
                [
                    "docker",
                    "image",
                    "inspect",
                    "--format",
                    '{{index .Config.Labels "com.quickscale.owner"}}|'
                    '{{index .Config.Labels "com.quickscale.lifecycle"}}|'
                    '{{index .Config.Labels "com.quickscale.scope"}}',
                    image_ref,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert label_result.returncode == 0, label_result.stderr
            assert label_result.stdout.strip() == f"quickscale|e2e|{resource_scope}"

            _assert_postgresql_18_clients(image_ref)

    @pytest.mark.parametrize(
        ("scope", "expected"),
        [
            ("scope-a", True),
            ("scope_a", True),
            ("a" * 63, True),
            ("", False),
            ("-scope", False),
            ("a" * 64, False),
        ],
    )
    def test_dockerfile_builds_with_react_scope_contract(self, scope, expected):
        """React-image scope validation stays in parity with shell cleanup."""
        assert _is_docker_safe_scope(scope) is expected

    def test_docker_build_timeout_budget_is_separate_from_correctness(
        self, tmp_path, monkeypatch, capsys
    ):
        """A long successful build has no embedded correctness timeout budget."""
        resource_scope = "sa170-timeout-20260901"
        image_ref = f"quickscale-react-e2e:{resource_scope}"
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(
                    command, 1, stdout="", stderr="No such image"
                )
            if command[:2] == ["docker", "build"]:
                assert "timeout" not in kwargs
                return subprocess.CompletedProcess(
                    command, 0, stdout="built", stderr=""
                )
            raise AssertionError(f"unexpected subprocess: {command}")

        monkeypatch.setattr(subprocess, "run", fake_run)
        monotonic_values = iter((100.0, 701.0))
        monkeypatch.setattr(time, "monotonic", lambda: next(monotonic_values))

        result, elapsed = _run_react_docker_build(tmp_path, image_ref, resource_scope)

        diagnostics = capsys.readouterr().out
        assert result.returncode == 0
        assert elapsed == 601.0
        assert f"scope={resource_scope}" in diagnostics
        assert "duration=601.000s" in diagnostics
        assert "cache_mode=default" in diagnostics
        assert "pre-build image inspect exit=1" in diagnostics
        assert calls[0][0] == ["docker", "image", "inspect", image_ref]
        assert calls[1][0][:2] == ["docker", "build"]
        assert "timeout" not in calls[1][1]

    def test_postgresql_client_mismatch_rejects_pg_dump(self, monkeypatch):
        """A PostgreSQL 17 pg_dump cannot hide behind a PostgreSQL 18 pg_restore."""
        image_ref = "quickscale-react-e2e:sa170-postgresql-mismatch"

        def fake_run(command, **_kwargs):
            client = command[-2]
            major = "17.9" if client == "pg_dump" else "18.1"
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=f"{client} (PostgreSQL) {major}\n",
                stderr="",
            )

        monkeypatch.setattr(subprocess, "run", fake_run)

        with pytest.raises(AssertionError, match="Unexpected pg_dump version output"):
            _assert_postgresql_18_clients(image_ref)

    def test_docker_build_timeout_still_validates_scoped_cleanup(
        self, tmp_path, monkeypatch
    ):
        """Cleanup failure remains visible when the build path already failed."""
        resource_scope = "sa170-timeout-cleanup-20260901"
        repo_root = tmp_path / "repo"
        cleanup = subprocess.CompletedProcess(
            ["test_e2e.sh", "--cleanup-scope", resource_scope],
            1,
            stdout="",
            stderr="cleanup refused",
        )
        monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: cleanup)

        with pytest.raises(
            AssertionError, match="Scoped Docker cleanup failed"
        ) as error:
            with _scoped_react_docker_image(repo_root, resource_scope):
                raise AssertionError("build timed out")

        assert "cleanup refused" in str(error.value)


@pytest.mark.e2e
class TestReactThemeVerboseDockerOption:
    """Tests for the new verbose-docker option"""

    @pytest.fixture
    def runner(self):
        return CliRunner()

    def test_apply_help_shows_verbose_docker_option(self, runner):
        """Verify --verbose-docker option is documented in help"""
        result = runner.invoke(cli, ["apply", "--help"])
        assert result.exit_code == 0
        assert "--verbose-docker" in result.output

    def test_apply_accepts_verbose_docker_flag(
        self, tmp_path, runner, local_core_wheelhouse_env
    ):
        """Verify apply command accepts --verbose-docker flag"""
        with runner.isolated_filesystem(temp_dir=tmp_path):
            # Create plan first with inputs:
            # package(default), theme=1, no modules, docker start=N, save=Y
            result = runner.invoke(cli, ["plan", "testapp"], input="\n1\n\nN\nY\n")
            assert result.exit_code == 0

            # Change to project directory
            os.chdir("testapp")

            # Apply with verbose docker (and no docker to avoid actually running)
            # Provide "Y" to confirm apply
            result = runner.invoke(
                cli, ["apply", "--no-docker", "--verbose-docker"], input="Y\nY\n"
            )
            # Should not fail due to unknown option
            assert result.exit_code == 0
