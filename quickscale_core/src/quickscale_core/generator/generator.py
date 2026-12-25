"""Project generator implementation"""

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from quickscale_core.contracts.module_options import STRIPE_API_VERSION
from quickscale_core.generator.emission_mapping import get_generator_emission_mapping
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.generator.runtime_pins import (
    DJANGO_CONSTRAINT,
    DJANGO_CI_MATRIX_VERSION,
    POSTGRES_DOCKER_TAG,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_DOCKER_TAG,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
    QS_CORE_PIN,
    QS_UI_PIN,
)
from quickscale_core.runtime._env_retirement import LOCAL_SETTINGS_FILENAMES
from quickscale_core.utils.file_utils import (
    ensure_directory,
    validate_package_name,
    validate_project_name,
    write_file,
)
from quickscale_core.utils.poetry_env import build_isolated_poetry_env


# Hard ceiling for the `poetry lock` subprocess during generation. Without a
# timeout a stalled dependency resolve (unreachable index, hung network) blocks
# generation — and any test that drives it — indefinitely. Bounded so a hang
# fails generation with a clear error instead of wedging it.
POETRY_LOCK_TIMEOUT_SECONDS = 300


# Django-side templates shared by every theme. Each entry names the winning
# source under ``common/``; a theme-specific copy would take precedence, but
# no theme carries one for these admin overrides.
REACT_THEME_SHARED_DJANGO_TEMPLATES: tuple[str, ...] = (
    "common/templates/admin/index.html.j2",
    "common/templates/admin/app_index.html.j2",
)


def railway_partial_name(project_slug: str) -> str:
    """Return the Railway-valid IaC partial name for *project_slug*.

    Railway limits partial names to 64 characters while supported project
    slugs are unbounded, so a slug past the limit keeps its first 55
    characters and gains an 8-character hash suffix: the result stays
    within the limit and distinct long slugs sharing a prefix still
    diverge.  A slug within the limit is its own partial name.
    """
    if len(project_slug) <= 64:
        return project_slug
    digest = hashlib.sha256(project_slug.encode("utf-8")).hexdigest()[:8]
    return f"{project_slug[:55]}-{digest}"


class ProjectGenerator:
    """Generate Django projects from templates"""

    def __init__(
        self,
        template_dir: Path | None = None,
        theme: str = "showcase_react",
        selected_modules: list[str] | None = None,
    ):
        """
        Initialize generator with template directory and theme

        Args:
        ----
            template_dir: Path to template directory (auto-detected if None)
            theme: Theme name to use (default: showcase_react)
            selected_modules: Optional list of module names that the user
                selected. Used for module-specific generation, not to filter
                the static frontend source files copied from the theme.

        Raises:
        ------
            ValueError: If theme is not available
            FileNotFoundError: If template directory not found

        """
        self.theme = theme
        self.selected_modules = (
            list(selected_modules) if selected_modules is not None else None
        )

        # Validate theme
        available_themes = ["showcase_react"]
        if theme not in available_themes:
            raise ValueError(
                f"Invalid theme '{theme}'. Available themes: {', '.join(available_themes)}"
            )

        if template_dir is None:
            # Resolve templates from the installed package path deterministically.
            import quickscale_core

            package_dir = Path(quickscale_core.__file__).parent
            template_dir = package_dir / "generator" / "templates"

        # Validate template directory exists
        if not template_dir.exists():
            raise FileNotFoundError(f"Template directory not found: {template_dir}")

        self.template_dir = template_dir
        self.env = Environment(  # noqa: S701 - renders source templates, not HTML; autoescape would corrupt output
            loader=FileSystemLoader(str(template_dir), followlinks=True),
            keep_trailing_newline=True,
            # Fail closed on a missing or renamed context key. The
            # default ``Undefined`` renders empty text, so a template reading an
            # absent key silently emits incomplete output — the runtime role's
            # attributes and grants, for example, would vanish from
            # ``db/init.sql`` and ``start.sh`` without any error.
            undefined=StrictUndefined,
        )

        # Validate theme directory exists
        theme_dir = self.template_dir / "themes" / self.theme
        if not theme_dir.exists():
            raise ValueError(
                f"Theme directory not found: {theme_dir}. "
                f"Theme '{self.theme}' is not yet implemented."
            )

    def _get_theme_template_path(self, template_name: str) -> str:
        """
        Resolve template path for current theme

        Looks for template in theme-specific directory first,
        falls back to common templates.

        Args:
        ----
            template_name: Name of template file (e.g., 'base.html.j2')

        Returns:
        -------
            str: Full path to template relative to template_dir

        Raises:
        ------
            FileNotFoundError: If the template is not found in the theme
                or common directories — includes the attempted paths.

        """
        # Check theme-specific template first
        theme_path = f"themes/{self.theme}/{template_name}"
        theme_full_path = self.template_dir / "themes" / self.theme / template_name

        if theme_full_path.exists():
            return theme_path

        # Fall back to common template
        common_path = f"common/{template_name}"
        common_full_path = self.template_dir / "common" / template_name

        if common_full_path.exists():
            return common_path

        # Neither theme nor common path exists — raise immediately with
        # attempted paths instead of deferring to a later Jinja
        # TemplateNotFound.
        raise FileNotFoundError(
            f"Template '{template_name}' not found for theme '{self.theme}'. "
            f"Searched:\n"
            f"  - {theme_full_path}\n"
            f"  - {common_full_path}\n"
            f"Ensure the template exists in one of these locations."
        )

    def generate(
        self,
        project_slug: str,
        output_path: Path,
        package_name: str | None = None,
    ) -> None:
        """
        Generate Django project from templates

        Args:
        ----
            project_slug: Filesystem/service slug for the project
            output_path: Path where project will be created
            package_name: Optional explicit Python package name. If omitted,
                defaults to project_slug with hyphens replaced by underscores.

        Raises:
        ------
            ValueError: If project_name is invalid
            FileExistsError: If output_path already exists
            PermissionError: If output_path is not writable
            RuntimeError: If a generation step fails, including the required
                ``poetry lock``; the staged project is removed, so no partial
                project is left at ``output_path``.

        """
        # Reject retired themes before any
        # tempfile creation, file writes/copies, cleanup, or subprocess.
        available_themes = ["showcase_react"]
        if self.theme not in available_themes:
            raise ValueError(
                f"Invalid theme '{self.theme}'. Available themes: {', '.join(available_themes)}"
            )

        # Validate project name
        is_valid, error_msg = validate_project_name(project_slug)
        if not is_valid:
            raise ValueError(f"Invalid project name: {error_msg}")

        if package_name is None:
            package_name = project_slug.replace("-", "_")

        # The resolved package is the scaffold's Python output namespace: an
        # explicit name must pass the same reserved-import and scaffold-path
        # rule plan and YAML validation use, before any file is written.
        is_valid_package, package_error = validate_package_name(
            package_name,
            template_root=self.template_dir,
            theme=self.theme,
        )
        if not is_valid_package:
            raise ValueError(f"Invalid package name: {package_error}")

        # Check if output path already exists
        if output_path.exists():
            raise FileExistsError(
                f"Output path already exists: {output_path}. "
                "Please choose a different name or remove the existing directory."
            )

        # Check if parent directory is writable
        parent = output_path.parent
        if not parent.exists():
            try:
                ensure_directory(parent)
            except (OSError, PermissionError) as e:
                raise PermissionError(
                    f"Cannot create parent directory {parent}: {e}"
                ) from e

        if not os.access(parent, os.W_OK):
            raise PermissionError(f"Parent directory is not writable: {parent}")

        # Generate project in temporary directory first (atomic creation)
        temp_dir = Path(tempfile.mkdtemp(prefix=f"quickscale_{project_slug}_"))

        try:
            # Generate project in temp directory
            self._generate_project(project_slug, package_name, temp_dir)

            # Move to final location
            shutil.move(str(temp_dir), str(output_path))

        except Exception as e:
            # Clean up temp directory on failure
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)
            raise RuntimeError(f"Failed to generate project: {e}") from e

    def _generate_project(
        self,
        project_slug: str,
        package_name: str,
        output_path: Path,
    ) -> None:
        """Generate project structure in specified directory"""
        # Refuse a selected module without the supported kit contract.
        from quickscale_core.generator.ui_contract import (
            validate_selected_module_ui_contracts,
        )

        validate_selected_module_ui_contracts(self.selected_modules)

        # The managed CI environment file renders from each selected
        # module's declared ``ci_env`` placeholders — the same content
        # ``apply``/``update``/``remove`` regenerate under the managed-file
        # hash guard.  Imported here, not at module scope, so the
        # emission-mapping path stays free of the manifest/resolver package.
        from quickscale_core.generator.ci_environment import (
            ci_environment_entries,
            render_ci_environment,
        )

        # The managed operations page renders from each selected
        # module's declared ``operations`` text — the same content
        # ``apply``/``update``/``remove`` regenerate under the managed-file
        # hash guard.
        from quickscale_core.generator.operations_page import (
            render_operations_page,
        )

        # The managed Tailwind source list names the project and
        # embedded-module template roots; ``apply``/``update``/``remove``
        # regenerate the same content from the embedded module set.
        from quickscale_core.generator.tailwind_sources import (
            render_tailwind_sources,
        )

        # The managed UI kit component classes carry the kit's
        # ``@layer components`` stylesheet, stamped with the rendering
        # version; ``apply``/``update``/``remove`` regenerate the same bytes.
        from quickscale_core.generator.kit_styles import render_kit_styles

        # The serving launcher and the operator guides name the privileged
        # maintenance credentials from each module's declaration, so core
        # names no module's environment variable.
        from quickscale_core.generator.serving_strip_env import (
            serving_strip_env_template_context,
        )

        # The managed island registry and its Vite shims render from
        # each selected module's declared ``islands:`` section.
        from quickscale_core.generator.island_entries import (
            island_sources,
            load_declared_islands,
            sync_island_files,
        )

        # The managed dev-proxy route list renders from each selected
        # module's declared URL mount; apply/update/remove regenerate the same
        # content from the embedded module set.
        from quickscale_core.generator.dev_proxy_routes import (
            render_dev_proxy_routes,
        )

        # The generated ``.railway/railway.py`` declares the project
        # contract's typed Railway service settings as Python IaC.  The
        # contract block is their single source; the template renders these
        # values and no hand-copied literal.
        from quickscale_core.manifest.loader import load_project_contract_vintage

        railway_settings = load_project_contract_vintage().railway
        if railway_settings is None:
            raise ValueError(
                "The packaged project contract declares no Railway service "
                "settings, so the generator cannot emit .railway/railway.py."
            )

        island_entries = load_declared_islands(self.selected_modules)

        # The generated project's user-owned root files carry module-declared
        # managed regions; render the same content the CLI recomputes.
        from quickscale_core.generator.project_blocks import (
            render_project_block_content,
        )

        project_blocks = render_project_block_content(
            self.selected_modules, package_name=package_name
        )

        # Context for template rendering
        context = {
            "project_name": project_slug,
            "package_name": package_name,
            "theme": self.theme,
            # Local-settings inputs the generated settings read: the
            # ignore templates derive their exclusions from this one list.
            "local_settings_filenames": LOCAL_SETTINGS_FILENAMES,
            "host_uid": os.getuid() if hasattr(os, "getuid") else 1000,
            "host_gid": os.getgid() if hasattr(os, "getgid") else 1000,
            "selected_modules": list(self.selected_modules)
            if self.selected_modules is not None
            else None,
            # Generated-project runtime pins (owned by this module, not the generator)
            "python_version": PYTHON_VERSION,
            "python_patch_version": PYTHON_PATCH_VERSION,
            "python_constraint": PYTHON_CONSTRAINT,
            "python_docker_tag": PYTHON_DOCKER_TAG,
            "django_constraint": DJANGO_CONSTRAINT,
            "django_ci_version": DJANGO_CI_MATRIX_VERSION,
            "postgres_version": POSTGRES_VERSION,
            "postgres_patch_version": POSTGRES_PATCH_VERSION,
            "postgres_docker_tag": POSTGRES_DOCKER_TAG,
            "quickscale_core_pin": QS_CORE_PIN,
            "quickscale_ui_pin": QS_UI_PIN,
            # Contract value the generated operations guide renders (the one
            # authored Stripe API version constant; no hand-copied literal).
            "stripe_api_version": STRIPE_API_VERSION,
            # Typed Railway service settings the generated
            # ``.railway/railway.py`` declares (see the lazy load above).
            "railway_settings": railway_settings,
            "railway_partial": railway_partial_name(project_slug),
            # Runtime DB role (RLS enforcement — NOSUPERUSER, NOBYPASSRLS)
            **runtime_db_template_context(package_name),
            # Managed CI environment file: the module-owned non-live
            # CI credentials, rendered for the selected module set.
            "ci_environment": render_ci_environment(
                ci_environment_entries(self.selected_modules)
            ),
            # Managed operations page: the module-owned operations
            # text the user-owned OPERATIONS.md links once.
            "operations_page": render_operations_page(self.selected_modules),
            # Managed Tailwind 4 @source list: project
            # templates, each selected module's embedded folder, each declared
            # island entry, and project islands.
            "tailwind_sources": render_tailwind_sources(
                self.selected_modules, island_sources(island_entries)
            ),
            # Managed Vite dev-proxy route list: each selected
            # module's manifest-declared URL mount, read by the theme's
            # user-owned vite.config.ts.
            "dev_proxy_routes": render_dev_proxy_routes(self.selected_modules),
            # Managed UI kit component classes, stamped with the
            # rendering version and guarded like every managed theme file.
            "kit_styles": render_kit_styles(),
            # Managed regions in the user-owned Makefile, CI workflow, and
            # Compose file: each module's declared project blocks.
            "module_make": project_blocks.make,
            "module_ci_test_env": project_blocks.ci_test_env,
            "module_ci_steps": project_blocks.ci_steps,
            "module_ci_jobs": project_blocks.ci_jobs,
            "module_compose_environment": project_blocks.compose_environment,
            # Core-owned frontend regions: the constant install and
            # build-output bodies the CLI sync renders.
            "compose_frontend_install": project_blocks.compose_frontend_install,
            "dockerfile_frontend_install": project_blocks.dockerfile_frontend_install,
            "dockerfile_frontend_build_output": (
                project_blocks.dockerfile_frontend_build_output
            ),
            # The generated serving launcher and guides strip the platform
            # URLs plus every shipped module's declared maintenance
            # credentials; no core template names a module's variable.
            **serving_strip_env_template_context(),
        }

        # Known executable files (emitted paths that should be executable)
        _EXECUTABLE_FILES: frozenset[str] = frozenset(
            {
                "manage.py",
                "scripts/lint.sh",
                # predeploy.sh is a standalone launcher: a manual deployment
                # runs it directly, so it ships executable.
                "predeploy.sh",
                # Note: start.sh is intentionally excluded from executable
                # mode to preserve backward-compatible generated-output
                # behavior (it was False in the original file_mappings).
            }
        )

        # Get the authoritative emission mapping for this theme and selection.
        # This replaces the previous hardcoded file_mappings and
        # _generate_react_frontend routing.
        mapping = get_generator_emission_mapping(
            self.template_dir,
            theme=self.theme,
            package_name=package_name,
            selected_modules=self.selected_modules,
        )

        for emitted_path, template_rel in mapping.items():
            # Dynamic outputs are generated by their owning step, not copied
            # from a template file.
            if template_rel.startswith("<dynamic:"):
                continue

            output_file_path = output_path / emitted_path

            if template_rel.endswith(".j2"):
                # Jinja template — render with project context
                template = self.env.get_template(template_rel)
                content = template.render(**context)

                is_executable = emitted_path in _EXECUTABLE_FILES
                write_file(output_file_path, content, executable=is_executable)
            else:
                # Non-Jinja file — copy as-is (preserving metadata via shutil.copy2)
                source_path = self.template_dir / template_rel
                ensure_directory(output_file_path.parent)
                shutil.copy2(source_path, output_file_path)

        # The island registry and its shims are generated from the manifests,
        # not from a template file per island; write them after the closed set
        # so a stale shim from an earlier selection is removed.
        sync_island_files(output_path, island_entries)

        # Generate poetry.lock dynamically to ensure it's always in sync
        # with pyproject.toml (avoids stale lock file issues)
        self._generate_poetry_lock(output_path)

    def _generate_react_frontend(self, output_path: Path, context: dict) -> None:
        """Generate React frontend from theme templates (delegating compatibility seam).

        The actual frontend generation is now handled by the authoritative
        :meth:`_generate_project` which consumes
        :func:`get_generator_emission_mapping`. This method is retained as
        a delegating seam for any external caller that directly references
        it — it calls ``_generate_project`` via the parent generation flow.

        .. note::

            This method is **not** called by the current generation path
            (``_generate_project`` handles both themes uniformly). It exists
            only as a compatibility shim for any code that may call it
            directly.
        """
        # Delegate to the same mapping-driven path that _generate_project uses.
        # Re-render would be redundant; this is a no-op seam.
        pass

    def _generate_poetry_lock(self, project_path: Path) -> None:
        """
        Generate poetry.lock file for the project.

        Runs `poetry lock` in the project directory to create a fresh lock
        file that matches pyproject.toml. The generated project requires the
        lock: the emitted Dockerfile copies ``poetry.lock`` without a wildcard,
        so generation must not hand back a project that cannot build.

        ``QS_SKIP_POETRY_LOCK=1`` (the offline probe path) defers this step;
        the CLI sets it for an apply that pins local candidate wheels and runs
        the authoritative lock after generation.

        Args:
        ----
            project_path: Path to the generated project directory

        Raises:
        ------
            RuntimeError: If Poetry is unavailable, the lock command fails, or
                it times out. ``generate()`` removes the staged project on the
                way out, so a failed generation leaves no half-written output.

        """
        # Offline probe path: ``poetry lock`` is a network side-effect that,
        # under parallel/repeated generation, serializes on Poetry's global
        # cache lock and can wedge the run. Setting ``QS_SKIP_POETRY_LOCK=1``
        # skips it so unit tests and offline probes stay fast and hermetic;
        # a real generation leaves it unset and requires the lock.
        if os.environ.get("QS_SKIP_POETRY_LOCK") == "1":
            return
        try:
            result = subprocess.run(
                ["poetry", "lock"],  # noqa: S607 - PATH-resolved executable by design
                cwd=project_path,
                capture_output=True,
                text=True,
                check=False,
                timeout=POETRY_LOCK_TIMEOUT_SECONDS,
                env=build_isolated_poetry_env(),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                "`poetry lock` timed out after "
                f"{POETRY_LOCK_TIMEOUT_SECONDS}s; generation needs a lockfile. "
                "Check the package index and retry."
            ) from exc
        except FileNotFoundError as exc:
            raise RuntimeError(
                "Poetry was not found on PATH; generation needs `poetry lock` "
                "to produce the required poetry.lock. Install Poetry and retry."
            ) from exc

        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            message = (
                f"`poetry lock` failed with exit code {result.returncode}; "
                "generation needs a lockfile."
            )
            if detail:
                message = f"{message}\n{detail}"
            raise RuntimeError(f"{message}\nFix the dependency resolution and retry.")

        # A zero exit is not proof of the artifact: a PATH wrapper or a broken
        # Poetry install can report success without writing the required lock.
        if not (project_path / "poetry.lock").is_file():
            raise RuntimeError(
                "`poetry lock` reported success but wrote no poetry.lock; "
                "generation needs the lockfile."
            )
