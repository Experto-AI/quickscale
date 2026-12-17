"""Tests for the shared runtime convention helpers.

Covers Module Conventions rules 4 (``AppConfig`` capabilities), 9 (the one
DRF error shape), and 10 (startup checks run from ``ready()`` and registered
as system checks), including a control per helper proving failure is loud.
"""

from __future__ import annotations

import re

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import CommandError

from quickscale_core.runtime import _scheduled_off, conventions

SNAKE_CASE = re.compile(r"^[a-z][a-z0-9_]*$")


class _FakeAppConfig:
    """A stand-in for ``django.apps.AppConfig`` with only the read surface used."""

    def __init__(self, label: str, **attributes: object) -> None:
        self.label = label
        for name, value in attributes.items():
            setattr(self, name, value)


class _FakeAppRegistry:
    def __init__(self, app_configs: list[_FakeAppConfig]) -> None:
        self._app_configs = tuple(app_configs)

    def get_app_configs(self) -> list[_FakeAppConfig]:
        return list(self._app_configs)


# ===================================================================
# collect_capabilities — rule 4
# ===================================================================


class TestCollectCapabilities:
    def test_collects_tuple_declarations_in_app_label_order(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [
                    _FakeAppConfig("z_provider", anonymize_handlers=("z1",)),
                    _FakeAppConfig("a_provider", anonymize_handlers=("a1", "a2")),
                    _FakeAppConfig("no_declaration"),
                ]
            ),
        )

        assert conventions.collect_capabilities("anonymize_handlers") == (
            "a1",
            "a2",
            "z1",
        )

    def test_collects_declaration_method(self, monkeypatch: pytest.MonkeyPatch) -> None:
        class Provider(_FakeAppConfig):
            def anonymize_handlers(self) -> tuple[str, ...]:
                return ("from_method",)

        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([Provider("method_provider")]),
        )

        assert conventions.collect_capabilities("anonymize_handlers") == (
            "from_method",
        )

    def test_collects_declaration_method_returning_empty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class SwitchedOffProvider(_FakeAppConfig):
            def anonymize_handlers(self) -> tuple[str, ...]:
                return ()

        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([SwitchedOffProvider("off_provider")]),
        )

        assert conventions.collect_capabilities("anonymize_handlers") == ()

    def test_no_declarations_returns_empty_tuple(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions, "apps", _FakeAppRegistry([_FakeAppConfig("quiet")])
        )

        assert conventions.collect_capabilities("anonymize_handlers") == ()

    def test_collects_mapping_declarations_as_key_value_pairs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [
                    _FakeAppConfig(
                        "z_provider", removal_boundary_implementations={"z": "Z"}
                    ),
                    _FakeAppConfig(
                        "a_provider", removal_boundary_implementations={"a": "A"}
                    ),
                ]
            ),
        )

        assert conventions.collect_capabilities("removal_boundary_implementations") == (
            ("a", "A"),
            ("z", "Z"),
        )

    def test_control_mapping_key_declared_by_two_apps_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [
                    _FakeAppConfig(
                        "first", removal_boundary_implementations={"shared": "A"}
                    ),
                    _FakeAppConfig(
                        "second", removal_boundary_implementations={"shared": "B"}
                    ),
                ]
            ),
        )

        with pytest.raises(ValueError, match="'shared' in both 'first' and 'second'"):
            conventions.collect_capabilities("removal_boundary_implementations")

    def test_collects_string_declarations_per_app(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [
                    _FakeAppConfig("z_provider", removal_label_prefix="Z"),
                    _FakeAppConfig("quiet"),
                    _FakeAppConfig("a_provider", removal_label_prefix="A"),
                ]
            ),
        )

        assert conventions.collect_capabilities("removal_label_prefix") == ("A", "Z")

    def test_control_empty_string_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([_FakeAppConfig("stringy", removal_label_prefix="")]),
        )

        with pytest.raises(ValueError, match="stringy.*expected a non-empty string"):
            conventions.collect_capabilities("removal_label_prefix")

    def test_control_mapping_declaration_shape_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [
                    _FakeAppConfig(
                        "not_mapping",
                        removal_boundary_implementations=("not", "a", "mapping"),
                    )
                ]
            ),
        )

        with pytest.raises(ValueError, match="not_mapping.*expected a mapping"):
            conventions.collect_capabilities("removal_boundary_implementations")

    def test_on_declared_observes_each_declaration_with_its_app(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        z_provider = _FakeAppConfig("z_provider", anonymize_handlers=("z1",))
        a_provider = _FakeAppConfig("a_provider", anonymize_handlers=("a1",))
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([z_provider, _FakeAppConfig("quiet"), a_provider]),
        )
        observed: list[tuple[object, tuple[object, ...]]] = []

        result = conventions.collect_capabilities(
            "anonymize_handlers",
            on_declared=lambda app_config, entries: observed.append(
                (app_config, entries)
            ),
        )

        assert result == ("a1", "z1")
        assert observed == [(a_provider, ("a1",)), (z_provider, ("z1",))]

    def test_control_on_declared_exception_fails_the_collection(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([_FakeAppConfig("provider", anonymize_handlers=("a1",))]),
        )

        def reject(app_config: object, entries: tuple[object, ...]) -> None:
            raise ValueError(f"refused {app_config!r}")

        with pytest.raises(ValueError, match="refused"):
            conventions.collect_capabilities("anonymize_handlers", on_declared=reject)

    def test_control_string_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [_FakeAppConfig("stringy", anonymize_handlers="one_handler")]
            ),
        )

        with pytest.raises(ValueError, match="stringy.*as a string"):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_none_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [_FakeAppConfig("empty_provider", anonymize_handlers=None)]
            ),
        )

        with pytest.raises(ValueError, match="empty_provider.*as None"):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_mapping_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry(
                [_FakeAppConfig("mapped", anonymize_handlers={"key": "handler"})]
            ),
        )

        with pytest.raises(ValueError, match="mapped.*as a mapping"):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_one_shot_iterator_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class IteratorProvider(_FakeAppConfig):
            def anonymize_handlers(self):
                return (handler for handler in ("first", "second"))

        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([IteratorProvider("one_shot")]),
        )

        with pytest.raises(ValueError, match="one_shot.*as a one-shot iterator"):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_broken_declaration_property_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class BrokenProvider(_FakeAppConfig):
            @property
            def anonymize_handlers(self) -> tuple[str, ...]:
                raise AttributeError("misconfigured handler")

        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([BrokenProvider("broken")]),
        )

        with pytest.raises(
            ValueError, match="broken.*reading it raised AttributeError"
        ):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_non_iterable_declaration_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([_FakeAppConfig("opaque", anonymize_handlers=object())]),
        )

        with pytest.raises(ValueError, match="opaque.*non-iterable"):
            conventions.collect_capabilities("anonymize_handlers")

    def test_control_unknown_capability_name_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            conventions,
            "apps",
            _FakeAppRegistry([_FakeAppConfig("provider", handlers=("typo",))]),
        )

        with pytest.raises(ValueError, match="Unknown capability 'handlers'"):
            conventions.collect_capabilities("handlers")

    def test_registry_lists_every_shipped_capability_name(self) -> None:
        """The closed vocabulary names every declaration the modules ship."""
        assert {
            "account_deletion_handlers",
            "anonymize_handlers",
            "notification_templates",
            "non_tenant_paths",
            "operator_read_scope_providers",
            "organization_cache_invalidation_hooks",
            "organization_cache_keys",
            "organization_pricing_url_hooks",
            "personal_data_declarations",
            "post_login_redirect_hooks",
            "post_signup_redirect_hooks",
            "public_config_blocks",
            "removal_boundary_implementations",
            "removal_label_prefix",
            "removal_obligations",
        } == set(conventions.CAPABILITIES)

    @pytest.mark.parametrize("capability", ["", 7, None])
    def test_control_invalid_capability_name_fails_loudly(
        self, capability: object
    ) -> None:
        with pytest.raises(ValueError, match="non-empty capability name"):
            conventions.collect_capabilities(capability)  # type: ignore[arg-type]


# ===================================================================
# Personal-data declaration records — rule 49
# ===================================================================


class TestPersonalDataRecords:
    def test_field_records_carry_their_key_and_treatment(self) -> None:
        field = conventions.PersonalDataField(
            app_label="quickscale_demo",
            model_name="Widget",
            field_name="owner",
            treatment=conventions.PersonalDataTreatment.KEEP_LINK,
            note="Row stays attributed to the disabled account.",
        )

        assert field.key == ("quickscale_demo", "Widget", "owner")
        assert field.treatment is conventions.PersonalDataTreatment.KEEP_LINK

    def test_exclusion_records_carry_their_key_and_reason(self) -> None:
        exclusion = conventions.PersonalDataExclusion(
            app_label="quickscale_demo",
            model_name="Widget",
            field_name="notes",
            reason="Organization content, not personal data about the user.",
        )

        assert exclusion.key == ("quickscale_demo", "Widget", "notes")
        assert exclusion.reason

    def test_treatment_values_are_stable(self) -> None:
        assert {treatment.value for treatment in conventions.PersonalDataTreatment} == {
            "scrub",
            "delete",
            "delete-file",
            "keep-link",
        }


# ===================================================================
# register_module_checks — rule 10
# ===================================================================


@pytest.fixture
def system_check_registry():
    """Snapshot Django's system-check registry and restore it afterwards."""
    from django.core.checks.registry import registry

    before = set(registry.registered_checks)
    yield registry
    registry.registered_checks.clear()
    registry.registered_checks.update(before)


class TestRegisterModuleChecks:
    def test_passing_checks_register_with_the_app_label(
        self, system_check_registry
    ) -> None:
        app_config = _FakeAppConfig("quickscale_test_module")

        def check(app_configs: object = None, **kwargs: object) -> list:
            return []

        conventions.register_module_checks(app_config, [check])

        assert check in system_check_registry.registered_checks
        assert check.tags == ("quickscale_test_module",)

    def test_control_error_message_fails_startup_and_lists_every_failure(
        self, system_check_registry
    ) -> None:
        from django.core.checks import Error, Warning

        app_config = _FakeAppConfig("quickscale_test_module")

        def broken_check(app_configs: object = None, **kwargs: object) -> list:
            return [
                Error(
                    "BLOG_API_TOKENS is malformed.",
                    id="quickscale_test_module.E001",
                ),
                Warning("advisory only", id="quickscale_test_module.W001"),
            ]

        def raising_check(app_configs: object = None, **kwargs: object) -> list:
            raise ValueError("malformed declaration")

        with pytest.raises(ImproperlyConfigured) as excinfo:
            conventions.register_module_checks(
                app_config, [broken_check, raising_check]
            )

        message = str(excinfo.value)
        assert "quickscale_test_module" in message
        assert "quickscale_test_module.E001: BLOG_API_TOKENS is malformed." in message
        assert "advisory only" not in message
        assert "ValueError: malformed declaration" in message
        assert broken_check not in system_check_registry.registered_checks

    def test_collector_records_every_failing_module_instead_of_raising(
        self, system_check_registry
    ) -> None:
        from django.core.checks import Error

        def failing(label: str):
            def check(app_configs: object = None, **kwargs: object) -> list:
                return [Error(f"{label} key is empty.", id=f"{label}.E003")]

            return check

        with conventions.collect_startup_failures() as collected:
            conventions.register_module_checks(
                _FakeAppConfig("quickscale_first"), [failing("quickscale_first")]
            )
            conventions.register_module_checks(
                _FakeAppConfig("quickscale_second"), [failing("quickscale_second")]
            )

        assert collected == [
            (
                "quickscale_first",
                ("quickscale_first.E003: quickscale_first key is empty.",),
            ),
            (
                "quickscale_second",
                ("quickscale_second.E003: quickscale_second key is empty.",),
            ),
        ]

    def test_collector_is_scoped_to_its_context(self, system_check_registry) -> None:
        from django.core.checks import Error

        def failing(app_configs: object = None, **kwargs: object) -> list:
            return [Error("still refused", id="quickscale_test_module.E001")]

        with conventions.collect_startup_failures():
            pass

        with pytest.raises(ImproperlyConfigured, match="still refused"):
            conventions.register_module_checks(
                _FakeAppConfig("quickscale_test_module"), [failing]
            )

    def test_warning_alone_does_not_fail_startup(self, system_check_registry) -> None:
        from django.core.checks import Warning

        app_config = _FakeAppConfig("quickscale_test_module")

        def warning_check(app_configs: object = None, **kwargs: object) -> list:
            return [Warning("advisory only", id="quickscale_test_module.W001")]

        conventions.register_module_checks(app_config, [warning_check])

        assert warning_check in system_check_registry.registered_checks
        assert warning_check.tags == ("quickscale_test_module",)

    def test_control_none_returning_check_fails_loudly(
        self, system_check_registry
    ) -> None:
        app_config = _FakeAppConfig("quickscale_test_module")

        def none_check(app_configs: object = None, **kwargs: object) -> None:
            return None

        with pytest.raises(ValueError, match="must return a sequence"):
            conventions.register_module_checks(app_config, [none_check])

    def test_control_non_iterable_check_return_fails_loudly(
        self, system_check_registry
    ) -> None:
        app_config = _FakeAppConfig("quickscale_test_module")

        def int_check(app_configs: object = None, **kwargs: object) -> int:
            return 7

        with pytest.raises(ValueError, match="must return a sequence"):
            conventions.register_module_checks(app_config, [int_check])

    def test_control_non_callable_check_fails_loudly(
        self, system_check_registry
    ) -> None:
        app_config = _FakeAppConfig("quickscale_test_module")

        with pytest.raises(ValueError, match="expected a check callable"):
            conventions.register_module_checks(app_config, ["not_a_check"])

    def test_control_invalid_message_fails_loudly(self, system_check_registry) -> None:
        app_config = _FakeAppConfig("quickscale_test_module")

        def bad_check(app_configs: object = None, **kwargs: object) -> list:
            return ["not a CheckMessage"]

        with pytest.raises(ValueError, match="instead of CheckMessage"):
            conventions.register_module_checks(app_config, [bad_check])

    def test_skip_env_var_skips_the_eager_run_but_registers(
        self, system_check_registry, monkeypatch
    ) -> None:
        """``all`` skips the eager refusal and still registers the checks."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv("QS_SKIP_MODULE_CHECKS", "all")
        monkeypatch.setattr(
            conventions.sys, "argv", ["manage.py", "collectstatic", "--noinput"]
        )

        conventions.register_module_checks(app_config, [failing_check])

        assert failing_check in system_check_registry.registered_checks

    def test_skip_env_var_accepts_a_comma_list(
        self, system_check_registry, monkeypatch
    ):
        """A label list skips only the named module."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv(
            "QS_SKIP_MODULE_CHECKS",
            "quickscale_other_module, quickscale_test_module",
        )
        monkeypatch.setattr(
            conventions.sys, "argv", ["manage.py", "collectstatic", "--noinput"]
        )

        conventions.register_module_checks(app_config, [failing_check])

        assert failing_check in system_check_registry.registered_checks

    def test_skip_env_var_for_another_module_still_fails_startup(
        self, system_check_registry, monkeypatch
    ) -> None:
        """A skip that does not name this label leaves the eager run in force."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv("QS_SKIP_MODULE_CHECKS", "quickscale_other_module")
        monkeypatch.setattr(
            conventions.sys, "argv", ["manage.py", "collectstatic", "--noinput"]
        )

        with pytest.raises(ImproperlyConfigured):
            conventions.register_module_checks(app_config, [failing_check])

    def test_skip_env_var_is_ineffective_on_a_serving_path(
        self, system_check_registry, monkeypatch
    ) -> None:
        """A skip value in a serving process never disables the eager checks."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv("QS_SKIP_MODULE_CHECKS", "all")
        monkeypatch.setattr(
            conventions.sys, "argv", ["gunicorn", "myproject.wsgi:application"]
        )

        with pytest.raises(ImproperlyConfigured):
            conventions.register_module_checks(app_config, [failing_check])

    def test_skip_env_var_is_ineffective_when_collectstatic_is_only_an_argument(
        self, system_check_registry, monkeypatch
    ) -> None:
        """A serving argv carrying collectstatic as a value still runs checks."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv("QS_SKIP_MODULE_CHECKS", "all")
        for argv in (
            ["gunicorn", "--name", "collectstatic", "myproject.wsgi:application"],
            ["/usr/local/bin/gunicorn", "collectstatic"],
        ):
            monkeypatch.setattr(conventions.sys, "argv", argv)
            with pytest.raises(ImproperlyConfigured):
                conventions.register_module_checks(app_config, [failing_check])

    def test_skip_env_var_applies_to_django_admin_collectstatic(
        self, system_check_registry, monkeypatch
    ) -> None:
        """The django-admin entry point is a genuine management invocation."""
        from django.core.checks import Error

        app_config = _FakeAppConfig("quickscale_test_module")

        def failing_check(app_configs: object = None, **kwargs: object) -> list:
            return [Error("boom", id="quickscale_test_module.E001")]

        monkeypatch.setenv("QS_SKIP_MODULE_CHECKS", "all")
        monkeypatch.setattr(conventions.sys, "argv", ["django-admin", "collectstatic"])

        conventions.register_module_checks(app_config, [failing_check])

        assert failing_check in system_check_registry.registered_checks


# ===================================================================
# register_module_settings_check — rule 3
# ===================================================================

_LISTINGS_SCHEMA = {
    "listings": {
        "per_page": {
            "setting": "QS_LISTINGS_PER_PAGE",
            "type": "integer",
            "validation": {"min": 1},
        }
    }
}


def _registered_settings_checks(registry, label: str) -> list:
    return [
        check
        for check in registry.registered_checks
        if label in getattr(check, "tags", ())
    ]


@pytest.mark.usefixtures("configured_django")
class TestRegisterModuleSettingsCheck:
    """The generic settings check validates the project's schema at startup."""

    label = "quickscale_test_listings"

    def _app_config(self) -> _FakeAppConfig:
        return _FakeAppConfig(self.label)

    def test_valid_settings_register_the_check(self, system_check_registry) -> None:
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
        ):
            conventions.register_module_settings_check(self._app_config(), "listings")

        assert _registered_settings_checks(system_check_registry, self.label)

    def test_wrong_type_fails_startup_naming_the_setting(
        self, system_check_registry
    ) -> None:
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE="12",
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "QS_LISTINGS_PER_PAGE" in message
        assert "must be an integer" in message
        assert "quickscale apply" in message

    def test_violated_rule_fails_startup_naming_the_rule(
        self, system_check_registry
    ) -> None:
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=0,
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "QS_LISTINGS_PER_PAGE" in message
        assert "must be >= 1" in message
        assert "quickscale apply" in message

    def test_missing_setting_fails_startup_naming_the_setting(
        self, system_check_registry
    ) -> None:
        from django.test import override_settings

        with override_settings(MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "QS_LISTINGS_PER_PAGE is not set" in message
        assert "quickscale apply" in message

    def test_missing_schema_fails_startup(self, system_check_registry) -> None:
        from django.test import override_settings

        with override_settings(MODULE_SETTINGS_SCHEMA=None):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "MODULE_SETTINGS_SCHEMA is missing" in message
        assert "quickscale apply" in message

    def test_schema_without_the_module_fails_startup(
        self, system_check_registry
    ) -> None:
        from django.test import override_settings

        with override_settings(MODULE_SETTINGS_SCHEMA={"other": {}}):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "No settings schema for module 'listings'" in message
        assert "quickscale apply" in message

    def test_required_when_violation_fails_startup(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from django.test import override_settings

        # The synthetic module has no shipped manifest; its projection is
        # declared empty so the schema control is the one under test.
        monkeypatch.setattr(conventions, "projected_setting_names", lambda _name: ())
        schema = {
            "demo": {
                "backend": {
                    "setting": "BACKEND",
                    "type": "string",
                    "validation": {"choices": ["local", "s3"]},
                },
                "credentials": {
                    "setting": "CREDENTIALS",
                    "type": "string",
                    "validation": {"required_when": {"backend": ["s3"]}},
                },
            }
        }
        with override_settings(
            MODULE_SETTINGS_SCHEMA=schema,
            BACKEND="s3",
            CREDENTIALS="",
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    _FakeAppConfig("quickscale_test_demo"),
                    "demo",
                    retired_settings={},
                )

        message = str(excinfo.value)
        assert "CREDENTIALS" in message
        assert "required when" in message
        assert "BACKEND" in message
        assert "quickscale apply" in message

    def test_managed_wiring_supplies_a_declared_setting(
        self, system_check_registry
    ) -> None:
        """A declared setting present in MODULE_SETTINGS satisfies the check."""
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={"QS_LISTINGS_PER_PAGE": 12},
            QS_LISTINGS_PER_PAGE=12,
        ):
            conventions.register_module_settings_check(self._app_config(), "listings")

        assert _registered_settings_checks(system_check_registry, self.label)

    def test_managed_wiring_absence_is_reported_even_with_a_base_default(
        self, system_check_registry
    ) -> None:
        """A base or library default must not stand in for the managed value."""
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={},
            QS_LISTINGS_PER_PAGE=12,
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        assert "QS_LISTINGS_PER_PAGE is not set" in str(excinfo.value)

    def test_library_default_does_not_satisfy_a_declared_setting(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A declared setting only a library default supplies is still missing."""
        from django.test import override_settings

        # The synthetic module has no shipped manifest; its projection is
        # declared empty so the library-default control is the one under test.
        monkeypatch.setattr(conventions, "projected_setting_names", lambda _name: ())
        schema = {
            "docs": {
                "media_url": {
                    "setting": "MEDIA_URL",
                    "type": "string",
                    "validation": {},
                }
            }
        }
        with override_settings(MODULE_SETTINGS_SCHEMA=schema):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    _FakeAppConfig("quickscale_test_docs"),
                    "docs",
                    retired_settings={},
                )

        assert "MEDIA_URL is not set" in str(excinfo.value)

    def test_explicitly_configured_library_named_setting_passes(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An explicitly configured library-named setting satisfies the check."""
        from django.test import override_settings

        # The synthetic module has no shipped manifest; its projection is
        # declared empty so the configured-library-name control is the one
        # under test.
        monkeypatch.setattr(conventions, "projected_setting_names", lambda _name: ())
        schema = {
            "docs": {
                "media_url": {
                    "setting": "MEDIA_URL",
                    "type": "string",
                    "validation": {},
                }
            }
        }
        with override_settings(MODULE_SETTINGS_SCHEMA=schema, MEDIA_URL="/media/"):
            conventions.register_module_settings_check(
                _FakeAppConfig("quickscale_test_docs"),
                "docs",
                retired_settings={},
            )

        assert _registered_settings_checks(
            system_check_registry, "quickscale_test_docs"
        )

    def test_control_non_string_module_name_fails_loudly(
        self, system_check_registry
    ) -> None:
        with pytest.raises(ValueError, match="non-empty module name"):
            conventions.register_module_settings_check(self._app_config(), "")

    def test_module_settings_are_supplied_reads_the_schema(self) -> None:
        """The schema-driven guard never carries a hand-maintained list."""
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
        ):
            assert conventions.module_settings_are_supplied("listings") is True
        with override_settings(MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA):
            assert conventions.module_settings_are_supplied("listings") is False
        with override_settings(MODULE_SETTINGS_SCHEMA=None):
            assert conventions.module_settings_are_supplied("listings") is False
        with override_settings(MODULE_SETTINGS_SCHEMA={"other": {}}):
            assert conventions.module_settings_are_supplied("listings") is False

    def test_managed_projection_is_required_with_managed_wiring(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Rule 10: the generic check names a missing projected setting."""
        from django.test import override_settings

        monkeypatch.setattr(
            conventions,
            "projected_setting_names",
            lambda _name: ("QS_LISTINGS_PROJECTED",),
        )
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={"QS_LISTINGS_PER_PAGE": 12},
            QS_LISTINGS_PER_PAGE=12,
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "QS_LISTINGS_PROJECTED is not set" in message
        assert "quickscale apply" in message

    def test_managed_projection_present_registers_the_check(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A projected setting the managed wiring carries satisfies the check."""
        from django.test import override_settings

        monkeypatch.setattr(
            conventions,
            "projected_setting_names",
            lambda _name: ("QS_LISTINGS_PROJECTED",),
        )
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={
                "QS_LISTINGS_PER_PAGE": 12,
                "QS_LISTINGS_PROJECTED": "value",
            },
            QS_LISTINGS_PER_PAGE=12,
            QS_LISTINGS_PROJECTED="value",
        ):
            conventions.register_module_settings_check(self._app_config(), "listings")

        assert _registered_settings_checks(system_check_registry, self.label)

    def test_projection_outside_managed_wiring_is_not_required(
        self, system_check_registry, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without MODULE_SETTINGS the projection is not a managed contract."""
        from django.test import override_settings

        monkeypatch.setattr(
            conventions,
            "projected_setting_names",
            lambda _name: ("QS_LISTINGS_PROJECTED",),
        )
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
        ):
            conventions.register_module_settings_check(self._app_config(), "listings")

        assert _registered_settings_checks(system_check_registry, self.label)

    def test_module_settings_are_supplied_covers_managed_projection(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The module check's guard returns False while the generic check owns it."""
        from django.test import override_settings

        from quickscale_core.runtime import _settings_supplied

        monkeypatch.setattr(
            _settings_supplied,
            "projected_setting_names",
            lambda _name: ("QS_LISTINGS_PROJECTED",),
        )
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={"QS_LISTINGS_PER_PAGE": 12},
            QS_LISTINGS_PER_PAGE=12,
        ):
            assert conventions.module_settings_are_supplied("listings") is False
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            MODULE_SETTINGS={
                "QS_LISTINGS_PER_PAGE": 12,
                "QS_LISTINGS_PROJECTED": "value",
            },
            QS_LISTINGS_PER_PAGE=12,
            QS_LISTINGS_PROJECTED="value",
        ):
            assert conventions.module_settings_are_supplied("listings") is True
        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
        ):
            assert conventions.module_settings_are_supplied("listings") is True

    def test_control_module_settings_helper_requires_a_name(self) -> None:
        with pytest.raises(ValueError, match="non-empty module name"):
            conventions.module_settings_are_supplied("")

    def test_retired_setting_fails_startup_naming_the_replacement(
        self, system_check_registry
    ) -> None:
        """Rule 6: the manifest's retired names are read and refused."""
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
            LISTINGS_PER_PAGE=12,
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(), "listings"
                )

        message = str(excinfo.value)
        assert "Legacy setting 'LISTINGS_PER_PAGE' is no longer supported" in message
        assert "QS_LISTINGS_PER_PAGE" in message

    def test_control_unreadable_manifest_fails_hard(
        self, system_check_registry
    ) -> None:
        """A module name without a manifest fails loudly, never silently."""
        from quickscale_core.manifest.loader_errors import ManifestError

        with pytest.raises(ManifestError, match="Manifest file not found"):
            conventions.register_module_settings_check(
                _FakeAppConfig("quickscale_test_missing"), "missing"
            )

    def test_absent_retired_setting_registers_the_check(
        self, system_check_registry
    ) -> None:
        """A retired setting the project does not define is silent."""
        from django.test import override_settings

        with override_settings(
            MODULE_SETTINGS_SCHEMA=_LISTINGS_SCHEMA,
            QS_LISTINGS_PER_PAGE=12,
        ):
            conventions.register_module_settings_check(
                self._app_config(),
                "listings",
                retired_settings={"LISTINGS_PER_PAGE": "retired"},
            )

        assert _registered_settings_checks(system_check_registry, self.label)

    def test_retired_setting_fails_startup_without_a_schema(
        self, system_check_registry
    ) -> None:
        """The refusal does not depend on the managed schema being present."""
        from django.test import override_settings

        retired = {
            "LISTINGS_PER_PAGE": (
                "Legacy setting 'LISTINGS_PER_PAGE' is no longer supported. "
                "Use 'QS_LISTINGS_PER_PAGE' instead."
            )
        }
        with override_settings(MODULE_SETTINGS_SCHEMA=None, LISTINGS_PER_PAGE=12):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                conventions.register_module_settings_check(
                    self._app_config(),
                    "listings",
                    retired_settings=retired,
                )

        message = str(excinfo.value)
        assert "'LISTINGS_PER_PAGE' is no longer supported" in message
        assert "MODULE_SETTINGS_SCHEMA is missing" in message

    def test_control_malformed_retired_settings_fails_loudly(
        self, system_check_registry
    ) -> None:
        with pytest.raises(ValueError, match="mapping of retired setting names"):
            conventions.register_module_settings_check(
                self._app_config(),
                "listings",
                retired_settings=["LISTINGS_PER_PAGE"],  # type: ignore[arg-type]
            )
        with pytest.raises(ValueError, match="non-empty retired setting names"):
            conventions.register_module_settings_check(
                self._app_config(), "listings", retired_settings={"": "retired"}
            )
        with pytest.raises(ValueError, match="replacement message"):
            conventions.register_module_settings_check(
                self._app_config(),
                "listings",
                retired_settings={"LISTINGS_PER_PAGE": ""},
            )


# ===================================================================
# require_scheduled_module_enabled — rule 17
# ===================================================================


class _FakeSettings:
    """A settings stand-in carrying only the attributes a test supplies."""


class TestRequireScheduledModuleEnabled:
    def _fake_settings(self, monkeypatch: pytest.MonkeyPatch, **values: object) -> None:
        fake = _FakeSettings()
        for name, value in values.items():
            setattr(fake, name, value)
        monkeypatch.setattr(_scheduled_off, "settings", fake)

    def test_scheduled_run_refuses_while_the_module_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fake_settings(monkeypatch, QS_FORMS_ENABLED=False)

        with pytest.raises(CommandError) as excinfo:
            conventions.require_scheduled_module_enabled(
                "scheduled", module_name="forms"
            )

        message = str(excinfo.value)
        assert "QS_FORMS_ENABLED" in message
        assert "scheduled runs do not run" in message

    def test_scheduled_run_passes_while_the_module_is_on(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fake_settings(monkeypatch, QS_FORMS_ENABLED=True)

        conventions.require_scheduled_module_enabled("scheduled", module_name="forms")

    def test_manual_run_passes_while_the_module_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fake_settings(monkeypatch, QS_FORMS_ENABLED=False)

        conventions.require_scheduled_module_enabled("manual", module_name="forms")

    def test_admin_run_passes_while_the_module_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fake_settings(monkeypatch, QS_FORMS_ENABLED=False)

        conventions.require_scheduled_module_enabled("admin", module_name="forms")

    def test_control_missing_enabled_setting_refuses_a_scheduled_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A setting the module never supplied fails closed, never open."""
        self._fake_settings(monkeypatch)

        with pytest.raises(CommandError, match="QS_FORMS_ENABLED is False"):
            conventions.require_scheduled_module_enabled(
                "scheduled", module_name="forms"
            )

    def test_control_empty_module_name_fails_loudly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._fake_settings(monkeypatch, QS_FORMS_ENABLED=True)

        with pytest.raises(ValueError, match="non-empty module name"):
            conventions.require_scheduled_module_enabled("scheduled", module_name="")


# ===================================================================
# exception_handler — rule 9
# ===================================================================


@pytest.fixture(scope="class")
def configured_django():
    """Configure Django and DRF's import-time settings for the handler tests."""
    import django
    from django.conf import settings

    if not settings.configured:
        settings.configure(
            DEBUG=False,
            DATABASES={},
            INSTALLED_APPS=[],
            LANGUAGE_CODE="en-us",
            REST_FRAMEWORK={},
            USE_I18N=True,
            USE_TZ=True,
        )
    django.setup()


@pytest.mark.usefixtures("configured_django")
class TestExceptionHandler:
    def _handler(self):
        from quickscale_core.runtime.conventions import exception_handler

        return exception_handler

    def test_validation_error_takes_the_one_shape(self) -> None:
        from rest_framework.exceptions import ValidationError

        handler = self._handler()
        response = handler(ValidationError({"title": ["This field is required."]}), {})

        assert response is not None
        assert response.status_code == 400
        assert response.data == {
            "error": {
                "code": "validation_error",
                "message": "Invalid input.",
                "fields": {"title": ["This field is required."]},
            }
        }

    def test_non_field_validation_error_takes_the_one_shape(self) -> None:
        from rest_framework.exceptions import ValidationError

        handler = self._handler()
        response = handler(ValidationError(["bad input"]), {})

        assert response is not None
        assert response.status_code == 400
        assert response.data["error"]["fields"] == {"non_field_errors": ["bad input"]}

    def test_nested_validation_error_flattens_field_paths(self) -> None:
        from rest_framework.exceptions import ValidationError

        handler = self._handler()
        response = handler(
            ValidationError({"address": {"city": ["This field is required."]}}), {}
        )

        assert response is not None
        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "address.city": ["This field is required."]
        }

    def test_nested_list_validation_error_keeps_item_positions(self) -> None:
        from rest_framework.exceptions import ValidationError

        handler = self._handler()
        response = handler(
            ValidationError({"addresses": [{}, {"city": ["This field is required."]}]}),
            {},
        )

        assert response is not None
        assert response.status_code == 400
        assert response.data["error"]["fields"] == {
            "addresses[1].city": ["This field is required."]
        }

    def test_nested_many_serializer_errors_keep_item_positions(self) -> None:
        from rest_framework import serializers
        from rest_framework.exceptions import ValidationError

        class AddressSerializer(serializers.Serializer):
            city = serializers.CharField(allow_blank=False)

        class PersonSerializer(serializers.Serializer):
            addresses = AddressSerializer(many=True)

        serializer = PersonSerializer(
            data={"addresses": [{"city": "London"}, {"city": ""}]}
        )
        assert not serializer.is_valid()

        handler = self._handler()
        response = handler(ValidationError(serializer.errors), {})

        assert response is not None
        fields = response.data["error"]["fields"]
        assert list(fields) == ["addresses[1].city"]
        assert "blank" in fields["addresses[1].city"][0]

    @pytest.mark.parametrize(
        ("exception_factory", "status_code", "code"),
        [
            ("NotFound", 404, "not_found"),
            ("PermissionDenied", 403, "permission_denied"),
            ("Throttled", 429, "throttled"),
            ("AuthenticationFailed", 401, "authentication_failed"),
        ],
    )
    def test_api_exception_codes_and_statuses(
        self, exception_factory: str, status_code: int, code: str
    ) -> None:
        import rest_framework.exceptions as drf_exceptions

        handler = self._handler()
        exc = getattr(drf_exceptions, exception_factory)()
        response = handler(exc, {})

        assert response is not None
        assert response.status_code == status_code
        assert response.data["error"]["code"] == code
        assert isinstance(response.data["error"]["message"], str)
        assert response.data["error"]["message"]
        assert "fields" not in response.data["error"]

    def test_django_http_exceptions_are_mapped(self) -> None:
        from django.core.exceptions import PermissionDenied
        from django.http import Http404

        handler = self._handler()

        not_found = handler(Http404(), {})
        denied = handler(PermissionDenied(), {})

        assert not_found is not None
        assert not_found.status_code == 404
        assert not_found.data["error"]["code"] == "not_found"
        assert denied is not None
        assert denied.status_code == 403
        assert denied.data["error"]["code"] == "permission_denied"

    def test_response_headers_are_preserved(self) -> None:
        from rest_framework.exceptions import AuthenticationFailed

        handler = self._handler()
        exc = AuthenticationFailed()
        exc.auth_header = 'Token realm="api"'  # type: ignore[attr-defined]
        response = handler(exc, {})

        assert response is not None
        assert response["WWW-Authenticate"] == 'Token realm="api"'

    def test_control_unhandled_exception_is_not_swallowed(self) -> None:
        handler = self._handler()

        assert handler(ValueError("unexpected server error"), {}) is None

    def test_declared_non_drf_error_takes_the_one_shape(self) -> None:
        """Rule 10: a declared status/code renders without inheriting DRF."""
        handler = self._handler()

        class DeclaredError(Exception):
            status_code = 409
            default_code = "widget_conflict"

        response = handler(DeclaredError("A widget already exists."), {})

        assert response is not None
        assert response.status_code == 409
        assert response.data == {
            "error": {
                "code": "widget_conflict",
                "message": "A widget already exists.",
            }
        }

    def test_bare_declared_error_uses_its_default_detail(self) -> None:
        handler = self._handler()

        class DeclaredError(Exception):
            status_code = 403
            default_code = "widget_forbidden"
            default_detail = "Widget access is not allowed."

        response = handler(DeclaredError(), {})

        assert response is not None
        assert response.status_code == 403
        assert response.data["error"]["message"] == "Widget access is not allowed."

    def test_control_malformed_declaration_is_not_rendered(self) -> None:
        """A broken status/code declaration must not crash the handler."""
        handler = self._handler()

        class StatusLessError(Exception):
            default_code = "widget_error"

        class BooleanStatusError(Exception):
            status_code = True
            default_code = "widget_error"

        class RangeStatusError(Exception):
            status_code = 900
            default_code = "widget_error"

        class EmptyCodeError(Exception):
            status_code = 400
            default_code = ""

        for exc in (
            StatusLessError("no status"),
            BooleanStatusError("boolean status"),
            RangeStatusError("out of range"),
            EmptyCodeError("empty code"),
        ):
            assert handler(exc, {}) is None, type(exc).__name__

    def test_declared_error_marks_the_transaction_for_rollback(
        self, monkeypatch
    ) -> None:
        """A declared module error keeps DRF's ATOMIC_REQUESTS rollback."""
        from rest_framework import views as drf_views

        calls: list[bool] = []
        monkeypatch.setattr(drf_views, "set_rollback", lambda: calls.append(True))
        handler = self._handler()

        class DeclaredError(Exception):
            status_code = 402
            default_code = "insufficient_credits"

        assert handler(DeclaredError("no credits"), {}) is not None
        assert calls == [True]

        calls.clear()
        assert handler(ValueError("unhandled"), {}) is None
        assert calls == []

    def test_every_handled_error_has_exactly_the_one_shape(self) -> None:
        import rest_framework.exceptions as drf_exceptions
        from django.core.exceptions import PermissionDenied
        from django.http import Http404

        handler = self._handler()
        exceptions = [
            drf_exceptions.ValidationError({"title": ["required"]}),
            drf_exceptions.ValidationError(["required"]),
            drf_exceptions.NotFound(),
            drf_exceptions.PermissionDenied(),
            drf_exceptions.Throttled(),
            drf_exceptions.AuthenticationFailed(),
            drf_exceptions.MethodNotAllowed("POST"),
            Http404(),
            PermissionDenied(),
        ]

        for exc in exceptions:
            response = handler(exc, {})
            assert response is not None
            assert set(response.data) == {"error"}, type(exc)
            error = response.data["error"]
            assert set(error) <= {"code", "message", "fields"}, type(exc)
            assert SNAKE_CASE.match(error["code"]), type(exc)
            assert isinstance(error["message"], str) and error["message"]
            if "fields" in error:
                assert isinstance(exc, drf_exceptions.ValidationError), type(exc)
                assert isinstance(error["fields"], dict)
