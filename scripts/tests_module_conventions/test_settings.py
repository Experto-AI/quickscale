"""Control cases for the settings module-convention rules."""

from __future__ import annotations

import copy
import re
from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker
from scripts.check_module_conventions import Module
from scripts.tests_module_conventions._support import (
    _corpus,
    _golden_module,
    _violations,
    _with_files,
    _with_option,
    _without_option,
)

_GOLDEN_EXTRA_SETTINGS = (
    "QUICKSCALE_DEMO_BACKEND = 'local'\n"
    "QUICKSCALE_DEMO_CDN_URL = '/demo/'\n"
    "QUICKSCALE_DEMO_MARKETING_HOST = ''\n"
    "QUICKSCALE_DEMO_ALLOWED_TAGS = ['quickscale', 'transactional']\n"
)


def _credential_module() -> Module:
    """Return the golden module plus a credential option the golden corpus lacks."""
    return _with_option(
        _golden_module(),
        "api_key_env_var",
        {
            "type": "string",
            "default": "QS_DEMO_API_KEY",
            "django_setting": "QUICKSCALE_DEMO_API_KEY_ENV_VAR",
            "description": "Environment variable name holding the demo API key.",
            "validation": {"pattern": "^(?:[A-Z][A-Z0-9_]*)?$"},
        },
    )


def test_settings_names_control() -> None:
    module = _golden_module()
    assert _violations(checker.rule_1_settings_names, module) == []
    no_enabled = _without_option(module, "enabled")
    assert any(
        "declares no enabled option" in violation
        for violation in _violations(checker.rule_1_settings_names, no_enabled)
    )
    wrong_type = _with_option(
        module,
        "enabled",
        {
            "type": "string",
            "default": "yes",
            "django_setting": "QUICKSCALE_DEMO_ENABLED",
            "description": "Enable the demo module.",
            "validation": {},
        },
    )
    assert any(
        "enabled type" in violation
        for violation in _violations(checker.rule_1_settings_names, wrong_type)
    )
    wrong_name = _with_option(
        module,
        "enabled",
        {
            "type": "boolean",
            "default": True,
            "django_setting": "QUICKSCALE_DEMO_ON",
            "description": "Enable the demo module.",
            "validation": {},
        },
    )
    assert any(
        "enabled setting" in violation
        for violation in _violations(checker.rule_1_settings_names, wrong_name)
    )
    bad_suffix = _with_option(
        module,
        "api_rate_limit",
        {
            "type": "integer",
            "default": 5,
            "django_setting": "QUICKSCALE_DEMO_API_RATE_LIMIT",
            "description": "Throttle rate.",
            "validation": {},
        },
    )
    assert any(
        "expected string" in violation
        for violation in _violations(checker.rule_1_settings_names, bad_suffix)
    )
    bad_default = _with_option(
        module,
        "action_key_env_var",
        {
            "type": "string",
            "default": "not-a-name",
            "django_setting": "QUICKSCALE_DEMO_ACTION_KEY_ENV_VAR",
            "description": "Environment variable name.",
            "validation": {},
        },
    )
    assert any(
        "not an environment-variable name" in violation
        for violation in _violations(checker.rule_1_settings_names, bad_default)
    )


def test_settings_reads_control() -> None:
    module = _golden_module()
    assert _violations(checker.rule_3_settings_reads, module) == []
    undeclared = _with_files(
        module,
        services=("from django.conf import settings\n\nKEY = settings.QUICKSCALE_DEMO_MISSING\n"),
    )
    assert any(
        "reads undeclared" in violation
        for violation in _violations(checker.rule_3_settings_reads, undeclared)
    )
    cross_module = _with_files(
        module,
        services=(
            "from django.conf import settings\n\nKEY = settings.QUICKSCALE_BILLING_SECRET_KEY\n"
        ),
    )
    assert any(
        "reads billing's" in violation
        for violation in _violations(checker.rule_3_settings_reads, cross_module)
    )
    with_default = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            'KEY = getattr(settings, "QUICKSCALE_DEMO_ENABLED", True)\n'
        ),
    )
    assert any(
        "through getattr()" in violation
        for violation in _violations(checker.rule_3_settings_reads, with_default)
    )
    aliased_default = _with_files(
        module,
        services=(
            "from django.conf import settings as cfg\n\n"
            'KEY = getattr(cfg, "QUICKSCALE_DEMO_ENABLED", True)\n'
        ),
    )
    assert any(
        "through getattr()" in violation
        for violation in _violations(checker.rule_3_settings_reads, aliased_default)
    )
    qualified_default = _with_files(
        module,
        services=(
            "import django.conf as conf\n\n"
            'KEY = getattr(conf.settings, "QUICKSCALE_DEMO_ENABLED", True)\n'
        ),
    )
    assert any(
        "through getattr()" in violation
        for violation in _violations(checker.rule_3_settings_reads, qualified_default)
    )
    missing_setting = replace(
        module,
        tests={**module.tests, "settings.py": "SECRET_KEY = 'test'\n"},
    )
    assert any(
        "tests/settings.py does not define" in violation
        for violation in _violations(checker.rule_3_settings_reads, missing_setting)
    )
    commented_setting = replace(
        module,
        tests={
            **module.tests,
            "settings.py": (
                "SECRET_KEY = 'test'\n"
                "# QUICKSCALE_DEMO_ENABLED = True\n"
                "QUICKSCALE_DEMO_API_RATE_LIMIT = '5/hour'\n" + _GOLDEN_EXTRA_SETTINGS
            ),
        },
    )
    assert any(
        "tests/settings.py does not define QUICKSCALE_DEMO_ENABLED" in violation
        for violation in _violations(checker.rule_3_settings_reads, commented_setting)
    )
    annotation_only = replace(
        module,
        tests={
            **module.tests,
            "settings.py": (
                "SECRET_KEY = 'test'\n"
                "QUICKSCALE_DEMO_ENABLED: bool\n"
                "QUICKSCALE_DEMO_API_RATE_LIMIT = '5/hour'\n" + _GOLDEN_EXTRA_SETTINGS
            ),
        },
    )
    assert any(
        "tests/settings.py does not define QUICKSCALE_DEMO_ENABLED" in violation
        for violation in _violations(checker.rule_3_settings_reads, annotation_only)
    )
    annotated_value = replace(
        module,
        tests={
            **module.tests,
            "settings.py": (
                "SECRET_KEY = 'test'\n"
                "QUICKSCALE_DEMO_ENABLED: bool = True\n"
                "QUICKSCALE_DEMO_API_RATE_LIMIT = '5/hour'\n" + _GOLDEN_EXTRA_SETTINGS
            ),
        },
    )
    assert _violations(checker.rule_3_settings_reads, annotated_value) == []
    unpacked_setting = replace(
        module,
        tests={
            **module.tests,
            "settings.py": (
                "SECRET_KEY = 'test'\n"
                "QUICKSCALE_DEMO_ENABLED, = (True,)\n"
                "QUICKSCALE_DEMO_API_RATE_LIMIT = '5/hour'\n" + _GOLDEN_EXTRA_SETTINGS
            ),
        },
    )
    assert _violations(checker.rule_3_settings_reads, unpacked_setting) == []


def test_derived_setting_read_control() -> None:
    """A read of a manifest-declared derived setting is declared surface."""
    module = _golden_module()
    derived = copy.deepcopy(module.manifest)
    derivation = derived["derivation"]
    option_derivations = derivation.setdefault("option_derivations", {})  # type: ignore[union-attr]
    option_derivations["backend"] = {
        "derived_settings": [
            {
                "setting_key": "QUICKSCALE_DEMO_BACKEND_ALIAS",
                "derivation_type": "direct",
                "expression": {"option": "backend"},
                "description": "Backend alias.",
            },
        ],
    }
    declared = _with_files(
        replace(module, manifest=derived),
        services=(
            "from django.conf import settings\n\nKEY = settings.QUICKSCALE_DEMO_BACKEND_ALIAS\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, declared) == []
    undeclared = _with_files(
        module,
        services=(
            "from django.conf import settings\n\nKEY = settings.QUICKSCALE_DEMO_BACKEND_ALIAS\n"
        ),
    )
    assert any(
        "reads undeclared QUICKSCALE_DEMO_BACKEND_ALIAS" in violation
        for violation in _violations(checker.rule_3_settings_reads, undeclared)
    )


def test_duplicated_default_control() -> None:
    """Coherence proposal 12: a manifest default has one home."""
    module = _golden_module()
    assert _violations(checker.rule_3_settings_reads, module) == []
    constant = _with_files(module, services='DEFAULT_BACKEND = "local"\n')
    assert any(
        "defines default constant 'DEFAULT_BACKEND' for option 'backend'" in violation
        for violation in _violations(checker.rule_3_settings_reads, constant)
    )
    fallback = _with_files(
        module,
        services=('def public_url(prefix: str) -> str:\n    return prefix or "/demo/"\n'),
    )
    assert any(
        "writes a code default for option 'cdn_url'" in violation
        for violation in _violations(checker.rule_3_settings_reads, fallback)
    )
    sequence = _with_files(
        module,
        services='DEFAULT_ALLOWED_TAGS = ("quickscale", "transactional")\n',
    )
    assert any(
        "defines default constant 'DEFAULT_ALLOWED_TAGS' for option 'allowed_tags'" in violation
        for violation in _violations(checker.rule_3_settings_reads, sequence)
    )
    reader = _with_files(
        module,
        services=(
            "from django.conf import settings\n\nBACKEND = settings.QUICKSCALE_DEMO_BACKEND\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, reader) == []


def test_coercing_reader_and_conditional_default_control() -> None:
    """Coherence gap 52: no runtime coercion and no conditional code default."""
    module = _golden_module()
    assert _violations(checker.rule_3_settings_reads, module) == []
    coercing_alias = _with_files(
        module,
        urls=(
            "from django.conf import settings\n\n"
            "def rss_enabled() -> bool:\n"
            "    value = settings.QUICKSCALE_DEMO_ENABLED\n"
            "    if isinstance(value, str):\n"
            "        return value.strip().lower() in {'1', 'true'}\n"
            "    return bool(value)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_ENABLED with isinstance()" in violation
        for violation in _violations(checker.rule_3_settings_reads, coercing_alias)
    )
    coercing_direct = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    if isinstance(settings.QUICKSCALE_DEMO_ENABLED, str):\n"
            "        return False\n"
            "    return bool(settings.QUICKSCALE_DEMO_ENABLED)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_ENABLED with isinstance()" in violation
        for violation in _violations(checker.rule_3_settings_reads, coercing_direct)
    )
    module_with_snapshot = _with_files(
        module,
        **{
            "_settings.py": (
                "from dataclasses import dataclass\n\n\n"
                "@dataclass(frozen=True)\n"
                "class DemoRuntimeSettingsSnapshot:\n"
                "    cdn_url: str\n\n\n"
                "def get_demo_runtime_settings() -> DemoRuntimeSettingsSnapshot:\n"
                "    return DemoRuntimeSettingsSnapshot(cdn_url='/demo/')\n"
            )
        },
    )
    conditional_default = _with_files(
        module_with_snapshot,
        services=(
            "from quickscale_modules_demo._settings import DemoRuntimeSettingsSnapshot\n\n"
            "def payload(\n"
            "    runtime_settings: DemoRuntimeSettingsSnapshot | None = None,\n"
            "):\n"
            "    return {\n"
            "        'cdn_url': (\n"
            "            runtime_settings.cdn_url\n"
            "            if runtime_settings is not None\n"
            "            else '/demo/'\n"
            "        ),\n"
            "    }\n"
        ),
    )
    assert any(
        "writes a code default for option 'cdn_url'" in violation
        for violation in _violations(checker.rule_3_settings_reads, conditional_default)
    )
    mirrored_default = _with_files(
        module_with_snapshot,
        services=(
            "from quickscale_modules_demo._settings import DemoRuntimeSettingsSnapshot\n\n"
            "def payload(\n"
            "    runtime_settings: DemoRuntimeSettingsSnapshot | None = None,\n"
            "):\n"
            "    return '/demo/' if runtime_settings is None else runtime_settings.cdn_url\n"
        ),
    )
    assert any(
        "writes a code default for option 'cdn_url'" in violation
        for violation in _violations(checker.rule_3_settings_reads, mirrored_default)
    )
    explicit_absence = _with_files(
        module_with_snapshot,
        services=(
            "from quickscale_modules_demo._settings import DemoRuntimeSettingsSnapshot\n\n"
            "def payload(\n"
            "    runtime_settings: DemoRuntimeSettingsSnapshot | None = None,\n"
            "):\n"
            "    return runtime_settings.cdn_url if runtime_settings is not None else None\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, explicit_absence) == []
    unrelated_fallback = _with_files(
        module,
        services=(
            "def avatar(profile=None):\n"
            "    return profile.avatar_url if profile is not None else '/demo/'\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, unrelated_fallback) == []
    unrelated_same_name = _with_files(
        module,
        services=(
            "def avatar(profile=None):\n"
            "    return profile.cdn_url if profile is not None else '/demo/'\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, unrelated_same_name) == []
    literal_on_presence = _with_files(
        module_with_snapshot,
        services=(
            "from quickscale_modules_demo._settings import DemoRuntimeSettingsSnapshot\n\n"
            "def payload(\n"
            "    runtime_settings: DemoRuntimeSettingsSnapshot | None = None,\n"
            "):\n"
            "    return '/demo/' if runtime_settings is not None else runtime_settings.cdn_url\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, literal_on_presence) == []
    settings_read_fallback = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def cdn() -> str:\n"
            "    return (\n"
            "        settings.QUICKSCALE_DEMO_CDN_URL\n"
            "        if settings.QUICKSCALE_DEMO_CDN_URL is not None\n"
            "        else '/demo/'\n"
            "    )\n"
        ),
    )
    assert any(
        "writes a code default for option 'cdn_url'" in violation
        for violation in _violations(checker.rule_3_settings_reads, settings_read_fallback)
    )
    reassigned_reader = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def label() -> str:\n"
            "    value = settings.QUICKSCALE_DEMO_BACKEND\n"
            "    if value == 'remote':\n"
            "        value = settings.QUICKSCALE_DEMO_CDN_URL\n"
            "    return value\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, reassigned_reader) == []
    reassigned_non_setting = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def checked(payload):\n"
            "    value = settings.QUICKSCALE_DEMO_ENABLED\n"
            "    value = payload.get('value')\n"
            "    return isinstance(value, dict)\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, reassigned_non_setting) == []
    loop_binding = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def checked(payloads):\n"
            "    value = settings.QUICKSCALE_DEMO_ENABLED\n"
            "    for value in payloads:\n"
            "        if isinstance(value, dict):\n"
            "            return value\n"
            "    return None\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, loop_binding) == []
    unrelated_settings_name = _with_files(
        module,
        services=(
            "def checked(profile_settings):\n"
            "    return isinstance(profile_settings.QUICKSCALE_DEMO_ENABLED, dict)\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, unrelated_settings_name) == []
    getter_default = _with_files(
        module_with_snapshot,
        services=(
            "from quickscale_modules_demo._settings import get_demo_runtime_settings\n\n"
            "def payload():\n"
            "    runtime_settings = get_demo_runtime_settings()\n"
            "    return (\n"
            "        runtime_settings.cdn_url\n"
            "        if runtime_settings is not None\n"
            "        else '/demo/'\n"
            "    )\n"
        ),
    )
    assert any(
        "writes a code default for option 'cdn_url'" in violation
        for violation in _violations(checker.rule_3_settings_reads, getter_default)
    )
    unrelated_getter = _with_files(
        module,
        services=(
            "def payload(profile_store=None):\n"
            "    profile = profile_store.get_runtime_settings()\n"
            "    return profile.cdn_url if profile is not None else '/demo/'\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, unrelated_getter) == []
    deep_attribute = "x" + ".a" * 1400
    deep_expression = _with_files(
        module,
        services=(
            f"def payload(x=None):\n    return {deep_attribute} if x is not None else '/demo/'\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, deep_expression) == []
    raw_reader = _with_files(
        module,
        services=(
            "from django.conf import settings\n\nBACKEND = settings.QUICKSCALE_DEMO_BACKEND\n"
        ),
    )
    assert _violations(checker.rule_3_settings_reads, raw_reader) == []


def test_scalar_coercion_reader_control() -> None:
    """Rule 3 rejects scalar wrappers over manifest-typed reads."""

    def scalar_violations(candidate: Module) -> list[str]:
        return [
            violation
            for violation in _violations(checker.rule_3_settings_reads, candidate)
            if "coerces" in violation and "isinstance()" not in violation
        ]

    module = _golden_module("blog")
    wrapped = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    return bool(settings.QUICKSCALE_DEMO_ENABLED)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_ENABLED with bool()" in violation
        for violation in scalar_violations(wrapped)
    )
    wrapped_int = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def limit() -> int:\n"
            "    return int(settings.QUICKSCALE_DEMO_API_RATE_LIMIT)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_API_RATE_LIMIT with int()" in violation
        for violation in scalar_violations(wrapped_int)
    )
    aliased = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    value = settings.QUICKSCALE_DEMO_ENABLED\n"
            "    return bool(value)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_ENABLED with bool()" in violation
        for violation in scalar_violations(aliased)
    )
    nested = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    return bool(str(settings.QUICKSCALE_DEMO_ENABLED))\n"
        ),
    )
    nested_violations = scalar_violations(nested)
    assert len(nested_violations) == 1, nested_violations
    assert "with bool()" in nested_violations[0]
    nested_alias = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    value = settings.QUICKSCALE_DEMO_ENABLED\n"
            "    return bool(str(value))\n"
        ),
    )
    nested_alias_violations = scalar_violations(nested_alias)
    assert len(nested_alias_violations) == 1, nested_alias_violations
    assert "with bool()" in nested_alias_violations[0]
    permissive_receiver = _with_files(
        module,
        services=(
            "def enabled(profile_settings) -> bool:\n"
            "    return bool(profile_settings.QUICKSCALE_DEMO_ENABLED)\n"
        ),
    )
    assert scalar_violations(permissive_receiver) == []
    direct = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def enabled() -> bool:\n"
            "    return settings.QUICKSCALE_DEMO_ENABLED\n"
        ),
    )
    assert scalar_violations(direct) == []
    derived = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def cdn() -> str:\n"
            "    return settings.QUICKSCALE_DEMO_CDN_URL.strip()\n"
        ),
    )
    assert scalar_violations(derived) == []
    sequence_copy = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def tags() -> tuple:\n"
            "    return tuple(settings.QUICKSCALE_DEMO_ALLOWED_TAGS)\n"
        ),
    )
    assert scalar_violations(sequence_copy) == []
    django_owned = _with_files(
        module,
        services=(
            "from django.conf import settings\n\n"
            "def backend() -> str:\n"
            "    return str(settings.EMAIL_BACKEND)\n"
        ),
    )
    assert scalar_violations(django_owned) == []
    billing = _with_files(
        _golden_module("billing"),
        checks=(
            "from django.conf import settings\n\n"
            "def check_demo():\n"
            "    if bool(settings.QUICKSCALE_DEMO_ENABLED):\n"
            "        return ['on']\n"
            "    return []\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_ENABLED with bool()" in violation
        for violation in scalar_violations(billing)
    )
    for module_name in ("analytics", "auth"):
        candidate = _with_files(
            _golden_module(module_name),
            services=(
                "from django.conf import settings\n\n"
                "def enabled() -> bool:\n"
                "    return bool(settings.QUICKSCALE_DEMO_ENABLED)\n"
            ),
        )
        assert any(
            "coerces QUICKSCALE_DEMO_ENABLED with bool()" in violation
            for violation in scalar_violations(candidate)
        ), module_name
    credential = _with_option(
        _golden_module("blog"),
        "api_key_env_var",
        {
            "type": "string",
            "default": "QS_DEMO_API_KEY",
            "django_setting": "QUICKSCALE_DEMO_API_KEY_ENV_VAR",
            "description": "Environment variable name holding the demo API key.",
            "validation": {"pattern": "^(?:[A-Z][A-Z0-9_]*)?$"},
        },
    )
    projected = _with_files(
        credential,
        services=(
            "from django.conf import settings\n\n"
            "def key() -> str:\n"
            "    return str(settings.QUICKSCALE_DEMO_API_KEY).strip()\n"
        ),
    )
    assert scalar_violations(projected) == []
    typed_env_var = _with_files(
        credential,
        services=(
            "from django.conf import settings\n\n"
            "def key() -> str:\n"
            "    return str(settings.QUICKSCALE_DEMO_API_KEY_ENV_VAR)\n"
        ),
    )
    assert any(
        "coerces QUICKSCALE_DEMO_API_KEY_ENV_VAR with str()" in violation
        for violation in scalar_violations(typed_env_var)
    )


@pytest.mark.parametrize("wrapper", ["bool", "float", "int", "str"])
def test_rule_3_checks_scalar_reads_in_a_newly_discovered_module(
    tmp_path: Path, wrapper: str
) -> None:
    """A newly discovered module needs no registration in the settings guard."""
    module = tmp_path / "quickscale_modules" / "demo"
    package = module / "src" / "quickscale_modules_demo"
    package.mkdir(parents=True)
    (module / "module.yml").write_text(
        "name: demo\n"
        "config:\n"
        "  mutable:\n"
        "    enabled:\n"
        "      type: boolean\n"
        "      default: true\n"
        "      django_setting: QS_DEMO_ENABLED\n",
        encoding="utf-8",
    )
    reader = package / "services.py"
    source = "from django.conf import settings\n\nENABLED = "
    reader.write_text(f"{source}settings.QS_DEMO_ENABLED\n", encoding="utf-8")
    assert checker.rule_3_settings_reads(checker.load_corpus(tmp_path)) == []

    reader.write_text(f"{source}{wrapper}(settings.QS_DEMO_ENABLED)\n", encoding="utf-8")
    assert checker.rule_3_settings_reads(checker.load_corpus(tmp_path)) == [
        f"rule 3: demo: services.py:3 coerces QS_DEMO_ENABLED with {wrapper}()",
    ]


def test_derived_setting_consumer_control() -> None:
    """Coherence proposal 3: a derived setting is read or it is not accepted."""
    module = _golden_module()
    derived = copy.deepcopy(module.manifest)
    derivation = derived["derivation"]
    derivation["derived_settings"] = [
        {
            "setting_key": "QUICKSCALE_DEMO_ALIAS",
            "derivation_type": "direct",
            "expression": {"option": "backend"},
            "description": "Backend alias.",
        }
    ]
    unread = replace(module, manifest=derived)
    assert any(
        "derived setting QUICKSCALE_DEMO_ALIAS has no live consumer" in violation
        for violation in _violations(checker.rule_12_manifest_options, unread)
    )
    wired = _with_files(
        unread,
        services=("from django.conf import settings\n\nALIAS = settings.QUICKSCALE_DEMO_ALIAS\n"),
    )
    assert _violations(checker.rule_12_manifest_options, wired) == []


def test_env_var_default_vendor_vocabulary_controls() -> None:
    """A credential reference keeps a vendor's name or the module's stem."""
    module = _credential_module()
    assert _violations(checker.rule_1_settings_names, module) == []
    unlisted = _with_option(
        module,
        "api_key_env_var",
        {
            **module.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "UNLISTED_DEMO_KEY",
        },
    )
    assert any(
        "default UNLISTED_DEMO_KEY is not in the controlled vocabulary" in violation
        for violation in _violations(checker.rule_1_settings_names, unlisted)
    )
    non_name = _with_option(
        module,
        "api_key_env_var",
        {
            **module.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "sk_live_1234",
        },
    )
    assert any(
        "default 'sk_live_1234' is not an environment-variable name" in violation
        for violation in _violations(checker.rule_1_settings_names, non_name)
    )
    # A controlled-vocabulary name is approved surface, never a cross-module ban:
    # the vocabulary fixes the vendor name each reference spells, and a module
    # that grows a vendor dependency adds that vendor's name by decision edit.
    listed_vendor = _with_option(
        module,
        "api_key_env_var",
        {
            **module.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "STRIPE_SECRET_KEY",
        },
    )
    assert _violations(checker.rule_1_settings_names, listed_vendor) == []
    # The shipped default carries the target module stem; an operator still
    # supplies their own value at apply time, which this manifest-level clause
    # never bans.
    operator_stem = _with_option(
        module,
        "api_key_env_var",
        {
            **module.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "QS_DEMO_OPERATOR_KEY",
        },
    )
    assert _violations(checker.rule_1_settings_names, operator_stem) == []
    retired_stem = _with_option(
        module,
        "api_key_env_var",
        {
            **module.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "QUICKSCALE_DEMO_OPERATOR_KEY",
        },
    )
    assert any(
        "default QUICKSCALE_DEMO_OPERATOR_KEY uses the retired QUICKSCALE_ prefix; "
        "use QS_DEMO_OPERATOR_KEY" in violation
        for violation in _violations(checker.rule_1_settings_names, retired_stem)
    )


def test_quickscale_credential_default_exception_controls() -> None:
    """A QuickScale-defined credential default is approved per option."""
    module = _with_option(
        _golden_module(),
        "webhook_secret_env_var",
        {
            "type": "string",
            "default": "QS_OTHER_WEBHOOK_SECRET",
            "django_setting": "QUICKSCALE_DEMO_WEBHOOK_SECRET_ENV_VAR",
            "description": "Environment variable name holding the demo webhook secret.",
            "validation": {"pattern": "^(?:[A-Z][A-Z0-9_]*)?$"},
        },
    )
    assert any(
        "lacks the QS_DEMO_ stem" in violation
        for violation in _violations(checker.rule_1_settings_names, module)
    )
    checker.QS_ENV_VAR_DEFAULT_EXCEPTIONS.setdefault("demo", {})["webhook_secret_env_var"] = {
        "default": "QS_OTHER_WEBHOOK_SECRET",
        "why": "control fixture: the demo module's own shared namespace",
    }
    try:
        assert _violations(checker.rule_1_settings_names, module) == []
        drifted = _with_option(
            module,
            "webhook_secret_env_var",
            {
                **module.manifest["config"]["mutable"]["webhook_secret_env_var"],  # type: ignore[index]
                "default": "QS_DRIFTED_WEBHOOK_SECRET",
            },
        )
        assert any(
            "is authorized as QS_OTHER_WEBHOOK_SECRET" in violation
            for violation in _violations(checker.rule_1_settings_names, drifted)
        )
    finally:
        del checker.QS_ENV_VAR_DEFAULT_EXCEPTIONS["demo"]


def test_recorded_credential_exceptions_are_reasoned() -> None:
    """Every recorded QuickScale exception states its reason."""
    for module_name, options in checker.QS_ENV_VAR_DEFAULT_EXCEPTIONS.items():
        for option_key, entry in options.items():
            assert entry["why"].strip(), f"{module_name}.{option_key} needs a reason"
            assert entry["default"].startswith("QS_"), (
                f"{module_name}.{option_key} records a non-QuickScale default"
            )


def test_manifest_schema_control() -> None:
    module = _golden_module()
    manifest = dict(module.manifest)
    config = {
        "mutable": {
            "api_rate_limit": {
                "type": "string",
                "default": "5/hour",
                "django_setting": "QUICKSCALE_DEMO_API_RATE_LIMIT",
                "description": "Throttle rate.",
                "validation": {"regex": "nope"},
            },
        },
        "immutable": {},
    }
    manifest["config"] = config
    assert _violations(checker.rule_12_manifest_options, replace(module, manifest=manifest))


def test_manifest_missing_description_control() -> None:
    module = _golden_module()
    manifest = dict(module.manifest)
    option = dict(manifest["config"]["mutable"]["api_rate_limit"])  # type: ignore[index]
    option.pop("description")
    manifest["config"] = {
        "mutable": {"api_rate_limit": option},
        "immutable": {},
    }
    assert _violations(checker.rule_12_manifest_options, replace(module, manifest=manifest))


def test_immutable_django_setting_control() -> None:
    module = _golden_module()
    manifest = dict(module.manifest)
    manifest["config"] = {
        "mutable": {},
        "immutable": {
            "mode": {
                "type": "string",
                "default": "solo",
                "description": "Mode.",
                "django_setting": "QUICKSCALE_DEMO_MODE",
            }
        },
    }
    assert any(
        "immutable" in violation
        for violation in _violations(
            checker.rule_12_manifest_options, replace(module, manifest=manifest)
        )
    )


def test_adapter_compiled_pattern_control() -> None:
    """Rule 12: adapters evaluate declared validation, never compile patterns."""
    for source in (
        "import re\n\n_PATTERN = re.compile(r'^x$')\n",
        "import re as rx\n\n_PATTERN = rx.compile(r'^x$')\n",
        "from re import compile as pattern\n\n_PATTERN = pattern(r'^x$')\n",
    ):
        module = _with_files(_golden_module(), adapter=source)
        violations = _violations(checker.rule_12_manifest_options, module)
        assert any("adapter.py:3" in violation for violation in violations), source


def test_adapter_default_throttle_rates_control() -> None:
    """Rule 12: adapters declare throttle scopes, never the rate-map literal."""
    source = (
        "settings = {}\n"
        "settings['REST_FRAMEWORK'] = {'DEFAULT_THROTTLE_RATES': {'demo_api': rate}}\n"
    )
    module = _with_files(_golden_module(), adapter=source)
    violations = _violations(checker.rule_12_manifest_options, module)
    assert any(
        "adapter.py:2: writes a DEFAULT_THROTTLE_RATES literal" in violation
        for violation in violations
    ), violations

    # The same wiring shape without the banned literal stays clean: the ban is
    # the exact rate-map key, not adapter settings writes in general.
    clean_source = "settings = {}\nsettings['OTHER_SETTING'] = {'DEFAULT_THROTTLE_': 'RATES'}\n"
    clean = _with_files(_golden_module(), adapter=clean_source)
    assert _violations(checker.rule_12_manifest_options, clean) == []


def test_malformed_nested_config_shape_is_a_violation() -> None:
    module = _golden_module()
    broken = replace(module, manifest={**module.manifest, "config": [1]})
    assert _violations(checker.rule_12_manifest_options, broken)
    # A non-mapping config is skipped, never a traceback.
    assert _violations(checker.rule_38_readme_content, broken) == []


def test_settings_snapshot_location_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_42_settings_snapshots, module) == []

    wrong_location = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["demo_query", "is_enabled"]\n\n\n'
            "class DemoRuntimeSettingsSnapshot:\n"
            "    enabled: bool\n\n"
            "    @classmethod\n"
            "    def from_settings(cls):\n"
            "        return cls(enabled=True)\n\n\n"
            "def is_enabled() -> bool:\n"
            "    return True\n"
        ),
    )
    assert any(
        "defines the settings snapshot DemoRuntimeSettingsSnapshot outside _settings.py"
        in violation
        for violation in _violations(checker.rule_42_settings_snapshots, wrong_location)
    )

    misplaced_getter = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["demo_query", "is_enabled"]\n\n'
            "from django.conf import settings\n\n\n"
            "def demo_runtime_settings():\n"
            "    return DemoRuntimeSettingsSnapshot(enabled=settings.QUICKSCALE_DEMO_ENABLED)\n"
        ),
    )
    assert any(
        "builds a settings snapshot outside _settings.py" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, misplaced_getter)
    )

    exported = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["DemoPolicySnapshot", "is_enabled"]\n\n'
            "from quickscale_modules_demo._settings import DemoPolicySnapshot\n\n\n"
            "def is_enabled() -> bool:\n"
            "    return True\n"
        ),
        **{
            "_settings.py": (
                "from django.conf import settings\n\n\n"
                "class DemoPolicySnapshot:\n"
                "    retention_days: int\n\n\n"
                "def demo_policy_snapshot():\n"
                "    return DemoPolicySnapshot(\n"
                "        retention_days=int(settings.QUICKSCALE_DEMO_RETENTION)\n"
                "    )\n"
            ),
        },
    )
    assert any(
        "exports the settings snapshot DemoPolicySnapshot" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, exported)
    )

    split_class = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["demo_query", "is_enabled"]\n\n\n'
            "class DemoSettingsSnapshot:\n"
            "    enabled: bool\n\n\n"
            "def is_enabled() -> bool:\n"
            "    return True\n"
        ),
        **{
            "_settings.py": (
                "from django.conf import settings\n\n"
                "from quickscale_modules_demo.services import DemoSettingsSnapshot\n\n\n"
                "def demo_settings_snapshot():\n"
                "    return DemoSettingsSnapshot(\n"
                "        enabled=settings.QUICKSCALE_DEMO_ENABLED\n"
                "    )\n"
            ),
        },
    )
    assert any(
        "defines the settings snapshot DemoSettingsSnapshot outside _settings.py" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, split_class)
    )

    split_class_alias = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["demo_query", "is_enabled"]\n\n\n'
            "class DemoSettingsSnapshot:\n"
            "    enabled: bool\n\n\n"
            "def is_enabled() -> bool:\n"
            "    return True\n"
        ),
        **{
            "_settings.py": (
                "from django.conf import settings\n\n"
                "from quickscale_modules_demo.services import (\n"
                "    DemoSettingsSnapshot as Snapshot,\n"
                ")\n\n\n"
                "def demo_settings_snapshot():\n"
                "    return Snapshot(enabled=settings.QUICKSCALE_DEMO_ENABLED)\n"
            ),
        },
    )
    assert any(
        "defines the settings snapshot DemoSettingsSnapshot outside _settings.py" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, split_class_alias)
    )

    alias_exported = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["Snapshot", "is_enabled"]\n\n'
            "from quickscale_modules_demo._settings import (\n"
            "    DemoSettingsSnapshot as Snapshot,\n"
            ")\n\n\n"
            "def is_enabled() -> bool:\n"
            "    return True\n"
        ),
        **{
            "_settings.py": (
                "from dataclasses import dataclass\n\n"
                "from django.conf import settings\n\n\n"
                "@dataclass(frozen=True)\n"
                "class DemoSettingsSnapshot:\n"
                "    enabled: bool\n\n"
                "    @classmethod\n"
                "    def from_settings(cls):\n"
                "        return cls(enabled=bool(settings.QUICKSCALE_DEMO_ENABLED))\n"
            ),
        },
    )
    assert any(
        "exports the settings snapshot DemoSettingsSnapshot" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, alias_exported)
    )

    alias_allowed = _with_files(
        module,
        services=(
            '"""Demo service surface."""\n\n'
            '__all__ = ["demo_query", "verify"]\n\n'
            "from quickscale_modules_demo.checks import check_demo as verify\n\n\n"
            "def demo_query(*, subject: str) -> str:\n"
            "    return subject\n"
        ),
    )
    assert _violations(checker.rule_42_settings_snapshots, alias_allowed) == []


def test_settings_snapshot_wrapped_read_controls() -> None:
    """Rule 42: a snapshot factory reads validated settings directly, with no scalar coercion."""
    module = _golden_module()
    wrapped = _with_files(
        module,
        **{
            "_settings.py": (
                "from dataclasses import dataclass\n\n"
                "from django.conf import settings\n\n\n"
                "@dataclass(frozen=True)\n"
                "class DemoSettingsSnapshot:\n"
                "    enabled: bool\n"
                "    retention_days: int\n"
                "    backend: str\n"
                "    allowed_tags: tuple[str, ...]\n\n"
                "    @classmethod\n"
                "    def from_settings(cls):\n"
                "        return cls(\n"
                "            enabled=bool(settings.QUICKSCALE_DEMO_ENABLED),\n"
                "            retention_days=int(settings.QUICKSCALE_DEMO_API_RATE_LIMIT),\n"
                "            backend=str(settings.QUICKSCALE_DEMO_BACKEND),\n"
                "            allowed_tags=tuple(settings.QUICKSCALE_DEMO_ALLOWED_TAGS),\n"
                "        )\n\n"
                "    def resolve_backend(self) -> str:\n"
                "        return str(settings.QUICKSCALE_DEMO_BACKEND).strip()\n"
            ),
        },
    )
    violations = _violations(checker.rule_42_settings_snapshots, wrapped)
    for builtin in ("bool", "int", "str"):
        assert any(
            f"coerces a settings snapshot value with {builtin}()" in violation
            for violation in violations
        ), violations
    assert not any("tuple()" in violation for violation in violations), violations
    # The projected-secret accessor's strip() is not a snapshot factory read.
    assert len(violations) == 3, violations

    nested = _with_files(
        module,
        **{
            "_settings.py": (
                "from django.conf import settings\n\n\n"
                "class DemoSettingsSnapshot:\n"
                "    enabled: bool\n\n"
                "    @classmethod\n"
                "    def from_settings(cls):\n"
                "        return cls(enabled=bool(str(settings.QUICKSCALE_DEMO_ENABLED)))\n"
            ),
        },
    )
    nested_violations = _violations(checker.rule_42_settings_snapshots, nested)
    assert [
        violation
        for violation in nested_violations
        if "coerces a settings snapshot value" in violation
    ] == [
        violation
        for violation in nested_violations
        if "coerces a settings snapshot value with bool()" in violation
    ]
    assert len(nested_violations) == 1, nested_violations

    function_builder = _with_files(
        module,
        **{
            "_settings.py": (
                "from django.conf import settings\n\n\n"
                "class DemoPolicySnapshot:\n"
                "    retention_days: int\n\n\n"
                "def demo_policy_snapshot():\n"
                "    return DemoPolicySnapshot(\n"
                "        retention_days=int(settings.QUICKSCALE_DEMO_API_RATE_LIMIT)\n"
                "    )\n"
            ),
        },
    )
    assert any(
        "coerces a settings snapshot value with int()" in violation
        for violation in _violations(checker.rule_42_settings_snapshots, function_builder)
    )

    direct = _with_files(
        module,
        **{
            "_settings.py": (
                "from django.conf import settings\n\n\n"
                "class DemoSettingsSnapshot:\n"
                "    enabled: bool\n"
                "    email_backend: str\n"
                "    allowed_tags: tuple[str, ...]\n\n"
                "    @classmethod\n"
                "    def from_settings(cls):\n"
                "        return cls(\n"
                "            enabled=settings.QUICKSCALE_DEMO_ENABLED,\n"
                # EMAIL_BACKEND is Django-owned, not manifest-declared, so it
                # carries no validated-type guarantee and keeps str().
                "            email_backend=str(settings.EMAIL_BACKEND),\n"
                "            allowed_tags=tuple(settings.QUICKSCALE_DEMO_ALLOWED_TAGS),\n"
                "        )\n"
            ),
        },
    )
    assert _violations(checker.rule_42_settings_snapshots, direct) == []


def test_optional_sender_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_43_optional_senders, module) == []

    settings_read = _with_files(
        module,
        views=(
            "from importlib import import_module\n\n\n"
            "def load_sender():\n"
            "    services = import_module('quickscale_modules_notifications.services')\n"
            "    return services.NotificationSettingsSnapshot.from_settings().enabled\n"
        ),
    )
    assert any(
        "reads notifications's settings through NotificationSettingsSnapshot" in violation
        for violation in _violations(checker.rule_43_optional_senders, settings_read)
    )

    catch_all = _with_files(
        module,
        views=(
            "from quickscale_modules_notifications.services import send_notification\n\n\n"
            "def send_now() -> None:\n"
            "    try:\n"
            "        send_notification(template_key='x', recipients=[], context={})\n"
            "    except Exception:\n"
            "        return\n"
        ),
    )
    assert any(
        "catches Exception around notifications's service call" in violation
        for violation in _violations(checker.rule_43_optional_senders, catch_all)
    )

    dotted_catch_all = _with_files(
        module,
        views=(
            "import quickscale_modules_notifications.services\n\n\n"
            "def send_now() -> None:\n"
            "    try:\n"
            "        quickscale_modules_notifications.services.send_notification(\n"
            "            template_key='x', recipients=[], context={}\n"
            "        )\n"
            "    except Exception:\n"
            "        return\n"
        ),
    )
    assert any(
        "catches Exception around notifications's service call" in violation
        for violation in _violations(checker.rule_43_optional_senders, dotted_catch_all)
    )

    dotted_narrowed = _with_files(
        module,
        views=(
            "import quickscale_modules_notifications.services\n\n"
            "from quickscale_modules_notifications.services import NotificationsError\n\n\n"
            "def send_now() -> None:\n"
            "    try:\n"
            "        quickscale_modules_notifications.services.send_notification(\n"
            "            template_key='x', recipients=[], context={}\n"
            "        )\n"
            "    except NotificationsError:\n"
            "        return\n"
        ),
    )
    assert _violations(checker.rule_43_optional_senders, dotted_narrowed) == []

    narrowed = _with_files(
        module,
        views=(
            "from quickscale_modules_notifications.services import (\n"
            "    NotificationsError,\n"
            "    send_notification,\n"
            ")\n\n\n"
            "def send_now() -> None:\n"
            "    try:\n"
            "        send_notification(template_key='x', recipients=[], context={})\n"
            "    except NotificationsError:\n"
            "        return\n"
        ),
    )
    assert _violations(checker.rule_43_optional_senders, narrowed) == []

    best_effort = _with_files(
        module,
        views=(
            "def emit() -> None:\n"
            "    from quickscale_modules_analytics.services import capture_event\n\n"
            "    try:\n"
            "        capture_event(distinct_id='x', event='e')\n"
            "    except Exception:\n"
            "        return\n"
        ),
    )
    assert _violations(checker.rule_43_optional_senders, best_effort) == []


def test_required_module_is_installed_guard_control() -> None:
    module = _golden_module()
    guarded = _with_files(
        module,
        views=(
            "from django.apps import apps\n\n\n"
            "def notify() -> None:\n"
            "    if not apps.is_installed('quickscale_modules_notifications'):\n"
            "        return\n"
        ),
    )
    # Not required: the optional-sender guard is the correct spelling.
    assert _violations(checker.rule_43_optional_senders, guarded) == []

    required_guarded = replace(
        guarded,
        manifest={**guarded.manifest, "required_modules": ["notifications"]},
    )
    assert any(
        "guards required module notifications with apps.is_installed" in violation
        for violation in _violations(checker.rule_43_optional_senders, required_guarded)
    )


def test_service_getattr_with_a_default_control() -> None:
    module = _golden_module()
    resolved = _with_files(
        module,
        views=(
            "from importlib import import_module\n\n\n"
            "def load_sender():\n"
            "    services = import_module('quickscale_modules_notifications.services')\n"
            "    return getattr(services, 'send_notification', None)\n"
        ),
    )
    assert any(
        "reads notifications's service through getattr with a default" in violation
        for violation in _violations(checker.rule_43_optional_senders, resolved)
    )

    direct = _with_files(
        module,
        views=(
            "from quickscale_modules_notifications.services import send_notification\n\n\n"
            "def load_sender():\n"
            "    return send_notification\n"
        ),
    )
    assert _violations(checker.rule_43_optional_senders, direct) == []

    aliased_module = _with_files(
        module,
        views=(
            "import quickscale_modules_notifications.services as notifications_services\n\n\n"
            "def load_sender():\n"
            "    return getattr(notifications_services, 'send_notification', None)\n"
        ),
    )
    assert any(
        "reads notifications's service through getattr with a default" in violation
        for violation in _violations(checker.rule_43_optional_senders, aliased_module)
    )

    from_package = _with_files(
        module,
        views=(
            "from quickscale_modules_notifications import services as notifications_services\n\n\n"
            "def load_sender():\n"
            "    return getattr(notifications_services, 'send_notification', None)\n"
        ),
    )
    assert any(
        "reads notifications's service through getattr with a default" in violation
        for violation in _violations(checker.rule_43_optional_senders, from_package)
    )


def test_malformed_manifest_is_authority_failure(tmp_path: Path) -> None:
    modules_root = tmp_path / "quickscale_modules"
    module_dir = modules_root / "demo"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text("name: [unterminated\n", encoding="utf-8")
    with pytest.raises(checker.AuthorityError):
        checker.load_corpus(tmp_path)


def test_url_option_normalization_controls() -> None:
    """A URL-family option declares its normalizer, never a wrong kind."""
    module = _golden_module()
    assert _violations(checker.rule_12_manifest_options, module) == []

    missing = copy.deepcopy(module.manifest)
    del missing["derivation"]["option_derivations"]["cdn_url"]  # type: ignore[index]
    violations = _violations(checker.rule_12_manifest_options, replace(module, manifest=missing))
    assert any("declares no url-family normalization rule" in violation for violation in violations)

    conflicts = copy.deepcopy(module.manifest)
    conflicts["derivation"]["option_derivations"]["cdn_url"]["normalization_rules"].append(  # type: ignore[index]
        {
            "source_key": "cdn_url",
            "target_key": "cdn_url",
            "rule_type": "url",
            "description": "Conflicting absolute-URL kind.",
        },
    )
    violations = _violations(checker.rule_12_manifest_options, replace(module, manifest=conflicts))
    assert any("conflicting normalization kinds" in violation for violation in violations)

    env_var_named_url = _with_option(
        module,
        "endpoint_url_env_var",
        {
            "type": "string",
            "default": "DEMO_ENDPOINT_URL",
            "django_setting": "QUICKSCALE_DEMO_ENDPOINT_URL_ENV_VAR",
            "description": "Environment variable name holding the demo endpoint URL.",
            "validation": {"pattern": "^(?:[A-Z][A-Z0-9_]*)?$"},
        },
    )
    assert _violations(checker.rule_12_manifest_options, env_var_named_url) == []

    blank_pattern = copy.deepcopy(module.manifest)
    blank_pattern["config"]["mutable"]["cdn_url"]["validation"] = {"pattern": "   "}  # type: ignore[index]
    violations = _violations(
        checker.rule_12_manifest_options, replace(module, manifest=blank_pattern)
    )
    assert any("declares a blank validation pattern" in violation for violation in violations)


def test_media_path_pattern_admits_historical_outputs() -> None:
    """A path_or_absolute_url pattern never constrains media to an absolute host."""
    module = _golden_module()
    media = copy.deepcopy(module.manifest)
    media["config"]["mutable"]["cdn_url"]["validation"] = {  # type: ignore[index]
        "pattern": r"^(?s:.*)$"
    }
    assert _violations(checker.rule_12_manifest_options, replace(module, manifest=media)) == []

    # The rule itself checks the kind and a nonblank pattern; the frozen media
    # matrix is the oracle for admission.  An absolute-host pattern admits none
    # of the historical canonical outputs, which is the regression this control
    # records without executing the normalization engine.
    host_constrained = re.compile(r"^https?://[^\s]+/$")
    historical_outputs = (
        "/media/",
        "//uploads//",
        "uploadish/",
        "httpish/",
        "/HTTP://cdn.example/media/",
        "/media/?v=1#frag",
        "/media/\n",
    )
    assert not any(host_constrained.fullmatch(value) for value in historical_outputs)
    permissive = re.compile(r"^(?s:.*\S.*)$")
    assert all(permissive.fullmatch(value) for value in historical_outputs)


def test_rule_30_core_template_settings_control() -> None:
    """A core template reading a module setting fails rule 30."""
    corpus = _corpus(_golden_module())
    leaked = replace(
        corpus,
        core_files={
            "generator/templates/project_name/settings/base.py.j2": (
                'SECRET = globals().get("QUICKSCALE_DEMO_WEBHOOK_SECRET")\n'
            )
        },
    )
    violations = checker.rule_30_settings_composition(leaked)
    assert any(
        "core/generator/templates/project_name/settings/base.py.j2:1 core template "
        "reads module setting QUICKSCALE_DEMO_WEBHOOK_SECRET (demo)" in violation
        for violation in violations
    )
    # The generic composition is the passing control: it names no module.
    generic = replace(
        corpus,
        core_files={
            "generator/templates/project_name/settings/base.py.j2": (
                "globals().update(MODULE_SETTINGS)\n"
                "REST_FRAMEWORK = compose_rest_framework(globals().get('REST_FRAMEWORK'))\n"
            )
        },
    )
    assert checker.rule_30_settings_composition(generic) == []
    # The theme tree is rule 41's module surface, not core wiring.
    theme = replace(
        corpus,
        core_files={
            "generator/templates/themes/showcase_react/templates/index.html.j2": (
                "QUICKSCALE_DEMO_ENABLED\n"
            )
        },
    )
    assert checker.rule_30_settings_composition(theme) == []
    # A module setting named anywhere outside a generator template is not this
    # rule's surface.
    runtime = replace(
        corpus, core_files={"runtime/settings.py": "QUICKSCALE_DEMO_ENABLED = True\n"}
    )
    assert checker.rule_30_settings_composition(runtime) == []


def test_settings_enabled_type_and_stem_controls() -> None:
    module = _golden_module()
    wrong_type = _with_option(
        module,
        "enabled",
        {
            "type": "string",
            "default": "yes",
            "django_setting": "QUICKSCALE_DEMO_ENABLED",
            "description": "Enable the demo module.",
            "validation": {},
        },
    )
    assert _violations(checker.rule_1_settings_names, wrong_type) == [
        "rule 1: demo: enabled type is 'string', expected boolean",
        "rule 1: demo: option 'enabled' type is 'string', expected boolean",
    ]
    wrong_stem = _with_option(
        module,
        "backend",
        {
            **module.manifest["config"]["mutable"]["backend"],  # type: ignore[index]
            "django_setting": "QUICKSCALE_OTHER_BACKEND",
        },
    )
    assert _violations(checker.rule_1_settings_names, wrong_stem) == [
        "rule 1: demo: option 'backend' setting QUICKSCALE_OTHER_BACKEND lacks the "
        "QUICKSCALE_DEMO_ stem",
    ]
    credential = _credential_module()
    foreign_stem = _with_option(
        credential,
        "api_key_env_var",
        {
            **credential.manifest["config"]["mutable"]["api_key_env_var"],  # type: ignore[index]
            "default": "QS_OTHER_API_KEY",
        },
    )
    assert _violations(checker.rule_1_settings_names, foreign_stem) == [
        "rule 1: demo: option 'api_key_env_var' default QS_OTHER_API_KEY lacks the QS_DEMO_ stem",
    ]


def test_settings_missing_test_settings_controls() -> None:
    module = _golden_module()
    missing = replace(module, tests={**module.tests, "settings.py": "SECRET_KEY = 'test'\n"})
    assert _violations(checker.rule_3_settings_reads, missing) == [
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_ALLOWED_TAGS",
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_API_RATE_LIMIT",
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_BACKEND",
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_CDN_URL",
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_ENABLED",
        "rule 3: demo: tests/settings.py does not define QUICKSCALE_DEMO_MARKETING_HOST",
    ]


def test_settings_manifest_shape_controls() -> None:
    module = _golden_module()
    malformed = replace(module, manifest={**module.manifest, "config": [1]})
    assert _violations(checker.rule_12_manifest_options, malformed) == [
        "rule 12: demo: config must declare mutable and immutable",
    ]
    missing_dependencies = copy.deepcopy(module.manifest)
    del missing_dependencies["dependencies"]
    assert _violations(
        checker.rule_12_manifest_options, replace(module, manifest=missing_dependencies)
    ) == ["rule 12: demo: manifest has no dependencies key"]
    retired_implies = copy.deepcopy(module.manifest)
    retired_implies["implies"] = ["listings"]
    assert _violations(
        checker.rule_12_manifest_options, replace(module, manifest=retired_implies)
    ) == [
        "rule 12: demo: retired implies key present",
    ]
    retired_validation = copy.deepcopy(module.manifest)
    retired_validation["derivation"]["validation_rules"] = []  # type: ignore[index]
    assert _violations(
        checker.rule_12_manifest_options, replace(module, manifest=retired_validation)
    ) == ["rule 12: demo: manifest declares retired validation_rules"]
    frontend_payload = copy.deepcopy(module.manifest)
    frontend_payload["frontend_resources"] = {
        "payload_types": {"DemoForm": {"validation_rules": "string"}}
    }
    assert (
        _violations(checker.rule_12_manifest_options, replace(module, manifest=frontend_payload))
        == []
    )


def test_settings_manifest_option_detail_controls() -> None:
    module = _golden_module()
    bad_key = _with_option(
        module,
        "Bad-Key",
        {
            "type": "string",
            "default": "x",
            "django_setting": "QUICKSCALE_DEMO_BAD_KEY",
            "description": "Bad key.",
            "validation": {},
        },
    )
    assert _violations(checker.rule_12_manifest_options, bad_key) == [
        "rule 12: demo: option 'Bad-Key' is not snake_case",
    ]
    unsupported = _with_option(
        module,
        "backend",
        {
            **module.manifest["config"]["mutable"]["backend"],  # type: ignore[index]
            "validation": {"regex": "nope"},
        },
    )
    assert _violations(checker.rule_12_manifest_options, unsupported) == [
        "rule 12: demo: option 'backend' uses unsupported validation key 'regex'",
    ]
    missing_default = copy.deepcopy(module.manifest)
    del missing_default["config"]["mutable"]["backend"]["default"]  # type: ignore[index]
    assert _violations(
        checker.rule_12_manifest_options, replace(module, manifest=missing_default)
    ) == ["rule 12: demo: option 'backend' has no default"]
    missing_description = copy.deepcopy(module.manifest)
    del missing_description["config"]["mutable"]["api_rate_limit"]["description"]  # type: ignore[index]
    assert _violations(
        checker.rule_12_manifest_options, replace(module, manifest=missing_description)
    ) == ["rule 12: demo: option 'api_rate_limit' has no description"]
    repeated_name = _with_option(
        module,
        "demo_backend",
        {
            "type": "string",
            "default": "local",
            "django_setting": "QUICKSCALE_DEMO_BACKEND",
            "description": "Demo backend selector.",
            "validation": {},
        },
    )
    assert _violations(checker.rule_12_manifest_options, repeated_name) == [
        "rule 12: demo: option 'demo_backend' repeats the module name",
    ]


def test_rule_3_parses_the_adapter_before_test_settings() -> None:
    """A malformed adapter surfaces before a malformed test-settings file."""
    module = _golden_module()
    adapter_only = _with_files(module, adapter="def broken(\n")
    settings_only = replace(module, tests={**module.tests, "settings.py": "SECRET_KEY = 1\nif :\n"})
    both = replace(
        adapter_only,
        tests={**adapter_only.tests, "settings.py": "SECRET_KEY = 1\nif :\n"},
    )
    with pytest.raises(SyntaxError) as adapter_failure:
        _violations(checker.rule_3_settings_reads, adapter_only)
    with pytest.raises(SyntaxError) as settings_failure:
        _violations(checker.rule_3_settings_reads, settings_only)
    with pytest.raises(SyntaxError) as both_failure:
        _violations(checker.rule_3_settings_reads, both)
    assert str(both_failure.value) == str(adapter_failure.value)
    assert str(both_failure.value) != str(settings_failure.value)
