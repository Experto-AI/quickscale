"""Shared helpers for the generator template tests."""

import sys
import types
from collections.abc import Callable
import pytest
from jinja2 import Environment


def _module_block_context(selected_modules: object) -> dict[str, object]:
    """Return the managed project-block content for a module selection."""
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    blocks = render_project_block_content(selected_modules, package_name="testproject")
    return {
        "module_make": blocks.make,
        "module_ci_test_env": blocks.ci_test_env,
        "module_ci_steps": blocks.ci_steps,
        "module_ci_jobs": blocks.ci_jobs,
        "module_compose_environment": blocks.compose_environment,
        "compose_frontend_install": blocks.compose_frontend_install,
        "dockerfile_frontend_install": blocks.dockerfile_frontend_install,
        "dockerfile_frontend_build_output": blocks.dockerfile_frontend_build_output,
    }


def _render_template(
    jinja_env: Environment,
    template_name: str,
    context: dict[str, str],
) -> str:
    """Render a template with the shared sample context."""
    merged = {**context, **_module_block_context(context.get("selected_modules"))}
    return jinja_env.get_template(template_name).render(merged)


def _extract_env_value(rendered_env: str, key: str) -> str:
    """Return a rendered env var value from the generated .env.example content."""
    prefix = f"{key}="
    for line in rendered_env.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix)
    raise AssertionError(f"{key} not found in rendered .env.example")


def _build_fake_config(
    values: dict[str, object],
) -> Callable[[str, object, Callable[[object], object] | None], object]:
    """Create a decouple.config stub backed by explicit test values."""

    def fake_config(
        key: str,
        default: object = "",
        cast: Callable[[object], object] | None = None,
    ) -> object:
        value = values.get(key, default)
        if cast is None:
            return value
        return cast(value)

    return fake_config


def _execute_rendered_settings(
    *,
    monkeypatch: pytest.MonkeyPatch,
    package_name: str,
    base_output: str,
    target_output: str,
    target_module_name: str,
    config_values: dict[str, object],
    module_settings: dict[str, object] | None = None,
    module_settings_schema: dict[str, object] | None = None,
    module_throttle_scopes: dict[str, object] | None = None,
) -> dict[str, object]:
    """Execute rendered settings modules with lightweight import stubs."""
    settings_package_name = f"{package_name}.settings"
    modules_name = f"{settings_package_name}.modules"
    base_module_name = f"{settings_package_name}.base"

    package_module = types.ModuleType(package_name)
    package_module.__dict__["__path__"] = []
    settings_package_module = types.ModuleType(settings_package_name)
    settings_package_module.__dict__["__path__"] = []
    modules_module = types.ModuleType(modules_name)
    setattr(modules_module, "MODULE_INSTALLED_APPS", [])
    setattr(modules_module, "MODULE_MIDDLEWARE", [])
    setattr(modules_module, "MODULE_SETTINGS", dict(module_settings or {}))
    setattr(
        modules_module,
        "MODULE_SETTINGS_SCHEMA",
        dict(module_settings_schema or {}),
    )
    setattr(
        modules_module,
        "MODULE_THROTTLE_SCOPES",
        dict(module_throttle_scopes or {}),
    )

    decouple_module = types.ModuleType("decouple")
    setattr(decouple_module, "config", _build_fake_config(config_values))

    dj_database_url_module = types.ModuleType("dj_database_url")
    setattr(
        dj_database_url_module,
        "parse",
        lambda url, conn_max_age=0, conn_health_checks=False, ssl_require=False: {
            "URL": url,
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": conn_health_checks,
            "SSL_REQUIRE": ssl_require,
        },
    )
    setattr(
        dj_database_url_module,
        "config",
        lambda default, conn_max_age=0, conn_health_checks=False: {
            "URL": default,
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": conn_health_checks,
        },
    )

    monkeypatch.setitem(sys.modules, package_name, package_module)
    monkeypatch.setitem(sys.modules, settings_package_name, settings_package_module)
    monkeypatch.setitem(sys.modules, modules_name, modules_module)
    monkeypatch.setitem(sys.modules, "decouple", decouple_module)
    monkeypatch.setitem(sys.modules, "dj_database_url", dj_database_url_module)

    base_module = types.ModuleType(base_module_name)
    base_module.__dict__.update(
        {
            "__file__": f"/tmp/{package_name}/settings/base.py",
            "__name__": base_module_name,
            "__package__": settings_package_name,
        }
    )
    exec(base_output, base_module.__dict__)
    monkeypatch.setitem(sys.modules, base_module_name, base_module)

    target_namespace: dict[str, object] = {
        "__file__": f"/tmp/{package_name}/settings/{target_module_name}.py",
        "__name__": f"{settings_package_name}.{target_module_name}",
        "__package__": settings_package_name,
    }
    exec(target_output, target_namespace)
    return target_namespace


def _execute_rendered_base_settings(
    *,
    jinja_env: Environment,
    test_context: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    """Execute the rendered base settings module with lightweight stubs."""
    base_output = _render_template(
        jinja_env, "project_name/settings/base.py.j2", test_context
    )
    return _execute_rendered_settings(
        monkeypatch=monkeypatch,
        package_name=test_context["package_name"],
        base_output=base_output,
        target_output=base_output,
        target_module_name="base",
        config_values={},
    )
