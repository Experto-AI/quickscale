import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from quickscale_core.contracts.module_options import STRIPE_API_VERSION
from quickscale_core.manifest.loader import (
    PROJECT_CONTRACT_DECLARATION_PATH,
    ManifestError,
    load_manifest,
    load_manifest_from_path,
    get_manifest_for_module,
    load_project_contract_vintage,
)


class TestLoadManifest:
    """Tests for load_manifest function"""

    def test_load_basic_manifest(self) -> None:
        """Test loading a basic manifest"""
        yaml_content = """
name: auth
version: "0.71.0"
description: Authentication module

config:
  mutable:
    registration_enabled:
      type: boolean
      default: true
      django_setting: ACCOUNT_ALLOW_REGISTRATION
      description: Allow new user signups
      validation: {}

  immutable:
    authentication_method:
      type: string
      default: email_username
      description: How users authenticate
      validation: {}
"""
        manifest = load_manifest(yaml_content, "auth")

        assert manifest.name == "auth"
        assert manifest.version == "0.71.0"
        assert len(manifest.mutable_options) == 1
        assert len(manifest.immutable_options) == 1

        mutable = manifest.mutable_options["registration_enabled"]
        assert mutable.name == "registration_enabled"
        assert mutable.option_type == "boolean"
        assert mutable.default is True
        assert mutable.django_setting == "ACCOUNT_ALLOW_REGISTRATION"
        assert mutable.is_mutable is True

        immutable = manifest.immutable_options["authentication_method"]
        assert immutable.name == "authentication_method"
        assert immutable.option_type == "string"
        assert immutable.default == "email_username"
        assert immutable.is_mutable is False

    def test_load_manifest_no_options(self) -> None:
        """Test loading manifest with no options"""
        yaml_content = """
name: minimal
version: "1.0.0"
description: Minimal module
"""
        manifest = load_manifest(yaml_content, "minimal")

        assert manifest.name == "minimal"
        assert manifest.mutable_options == {}
        assert manifest.immutable_options == {}

    def test_load_manifest_mutable_without_django_setting(self) -> None:
        """Test that mutable options without django_setting raise error"""
        yaml_content = """
name: invalid
version: "1.0.0"

config:
  mutable:
    some_option:
      type: boolean
      default: true
      description: An option missing its django_setting
      validation: {}
      # Missing django_setting - should error
"""
        with pytest.raises(ManifestError) as exc_info:
            load_manifest(yaml_content, "invalid")

        assert "django_setting" in str(exc_info.value).lower()

    def test_load_manifest_invalid_yaml(self) -> None:
        """Test loading invalid YAML raises error"""
        yaml_content = """
name: test
version: [invalid yaml
"""
        with pytest.raises(ManifestError):
            load_manifest(yaml_content, "test")

    def test_load_manifest_missing_name(self) -> None:
        """Test loading manifest without name raises error"""
        yaml_content = """
version: "1.0.0"
description: Module without name
"""
        with pytest.raises(ManifestError) as exc_info:
            load_manifest(yaml_content, "fallback_name")
        assert "name" in str(exc_info.value).lower()

    def test_load_manifest_non_dict_yaml_raises(self) -> None:
        """YAML that is not a mapping raises ManifestError."""
        with pytest.raises(ManifestError, match="YAML mapping"):
            load_manifest("just a string", "testmod")

    def test_load_manifest_yaml_list_raises(self) -> None:
        """YAML list payloads should also fail manifest parsing."""
        with pytest.raises(ManifestError, match="YAML mapping"):
            load_manifest("- item1\n- item2", "testmod")

    def test_load_manifest_missing_version_raises(self) -> None:
        """Manifest without a version field raises ManifestError."""
        yaml_content = "name: mymod\ndescription: no version"
        with pytest.raises(ManifestError, match="version"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_empty_version_raises(self) -> None:
        """Manifest with an empty version string raises ManifestError."""
        yaml_content = "name: mymod\nversion: ''"
        with pytest.raises(ManifestError, match="version"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_non_string_version_raises(self) -> None:
        """Manifest with a non-string version raises ManifestError."""
        yaml_content = "name: mymod\nversion: 123"
        with pytest.raises(ManifestError):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_config_not_dict_raises(self) -> None:
        """Top-level config that is not a mapping raises ManifestError."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nconfig: not_a_dict"
        with pytest.raises(ManifestError, match="config"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_mutable_section_not_dict_raises(self) -> None:
        """config.mutable must be a mapping."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\nconfig:\n  mutable: not_a_mapping\n"
        )
        with pytest.raises(ManifestError, match="mutable"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_immutable_section_not_dict_raises(self) -> None:
        """config.immutable must be a mapping."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\nconfig:\n  immutable:\n    - item\n"
        )
        with pytest.raises(ManifestError, match="immutable"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_data_not_dict_raises(self) -> None:
        """Each option payload must be a mapping when present."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option: not_a_mapping\n"
        )
        with pytest.raises(ManifestError):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_error_includes_module_name(self) -> None:
        """ManifestError message includes the module name when provided."""
        with pytest.raises(ManifestError) as exc_info:
            load_manifest("just a string", "my_module")
        assert "my_module" in str(exc_info.value)

    def test_load_manifest_error_without_module_name(self) -> None:
        """ManifestError without module name formats cleanly."""
        with pytest.raises(ManifestError) as exc_info:
            load_manifest("just a string")
        assert "YAML mapping" in str(exc_info.value)

    def test_load_manifest_dependencies_not_list_raises(self) -> None:
        """dependencies field that is not a list raises ManifestError."""
        yaml_content = "name: mymod\nversion: '1.0.0'\ndependencies: not_a_list\n"
        with pytest.raises(ManifestError, match="dependencies"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_required_modules_not_list_raises(self) -> None:
        """required_modules field that is not a list raises ManifestError."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nrequired_modules: not_a_list\n"
        with pytest.raises(ManifestError, match="required_modules"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_required_modules_round_trip(self) -> None:
        """required_modules should be preserved on the loaded manifest."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nrequired_modules:\n  - orgs\n"

        manifest = load_manifest(yaml_content, "mymod")

        assert manifest.required_modules == ["orgs"]

    def test_load_manifest_option_null_payload_raises(self) -> None:
        """A config option with a null payload cannot declare its required fields."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\nconfig:\n  immutable:\n    my_option:\n"
        )
        with pytest.raises(ManifestError, match="'type'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_missing_type_raises(self) -> None:
        """An option without a declared type fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="non-empty 'type'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_unknown_type_raises(self) -> None:
        """An option with an unsupported type fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: decimal\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="unsupported type"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_missing_description_raises(self) -> None:
        """An option without a description fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="non-empty 'description'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_missing_validation_raises(self) -> None:
        """An option without a validation mapping fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
        )
        with pytest.raises(ManifestError, match="'validation' mapping"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_missing_default_raises(self) -> None:
        """An option without a default fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="must declare a 'default'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_null_default_raises(self) -> None:
        """A null default fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default:\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="'default' must not be null"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_default_type_mismatch_raises(self) -> None:
        """A default that does not match the declared type fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: integer\n"
            "      default: not-a-number\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        with pytest.raises(ManifestError, match="must match its declared type"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_unknown_validation_key_raises(self) -> None:
        """A validation block with an unrecognised key fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required: true\n"
        )
        with pytest.raises(ManifestError, match="unknown key 'required'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_invalid_bound_raises(self) -> None:
        """A non-numeric min bound fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: integer\n"
            "      default: 1\n"
            "      description: A description\n"
            "      validation:\n        min: low\n"
        )
        with pytest.raises(ManifestError, match="validation.min must be a number"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_invalid_pattern_raises(self) -> None:
        """An uncompilable pattern fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        pattern: '[unclosed'\n"
        )
        with pytest.raises(ManifestError, match="not a valid"):
            load_manifest(yaml_content, "mymod")

    @pytest.mark.parametrize(
        ("option_type", "default", "validation", "key"),
        [
            ("integer", "1", "pattern: '^1$'", "pattern"),
            ("string", "''", "min: 1", "min"),
            ("boolean", "true", "not_empty: true", "not_empty"),
            ("string", "''", "subset_of: other", "subset_of"),
            ("string", "''", "intersects: {values: [local]}", "intersects"),
            ("list", "[]", "excludes: {values: [local]}", "excludes"),
        ],
    )
    def test_load_manifest_option_validation_key_type_mismatch_raises(
        self, option_type: str, default: str, validation: str, key: str
    ) -> None:
        """A validation key the option's type cannot check fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    other:\n"
            "      type: list\n"
            "      default: []\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            f"      type: {option_type}\n"
            f"      default: {default}\n"
            "      description: A description\n"
            f"      validation:\n        {validation}\n"
        )
        with pytest.raises(
            ManifestError,
            match=rf"validation\.{key} cannot be used with a '{option_type}'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_validation_key_type_match_loads(self) -> None:
        """Every key loads on a type it can check (the mismatch control)."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    enabled:\n"
            "      type: boolean\n"
            "      default: true\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    label:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n"
            "        pattern: '^[a-z]*$'\n"
            "        not_empty: true\n"
            "        excludes: {values: [retired]}\n"
            "        required_when:\n          enabled: true\n"
            "    count:\n"
            "      type: integer\n"
            "      default: 1\n"
            "      description: A description\n"
            "      validation:\n"
            "        min: 0\n        max: 10\n        choices: [1, 2]\n"
            "    tags:\n"
            "      type: list\n"
            "      default: [local]\n"
            "      description: A description\n"
            "      validation:\n"
            "        not_empty: true\n"
            "        subset_of: other\n"
            "        intersects: {values: [local]}\n"
            "        any_of: [label]\n"
            "    other:\n"
            "      type: list\n"
            "      default: [local]\n"
            "      description: A description\n"
            "      validation: {}\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.get_option("tags") is not None

    def test_load_manifest_option_required_when_accepts_multiple_entries(self) -> None:
        """required_when entries all hold, and {not_empty: true} is a value."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    first:\n"
            "      type: boolean\n"
            "      default: true\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    second:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          first: true\n          second: {not_empty: true}\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.get_option("my_option") is not None

    def test_load_manifest_option_required_when_rejects_other_mappings(self) -> None:
        """A condition value may only be a literal, a list, or {not_empty: true}."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    other:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          other: {nested: true}\n"
        )
        with pytest.raises(ManifestError, match="must be a literal"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_condition_list_of_literals_is_accepted(self) -> None:
        """A list entry is accepted when every element is a literal."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n"
            "      type: string\n"
            "      default: local\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          mode: [local, remote]\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.get_option("my_option") is not None

    def test_load_manifest_condition_list_elements_must_be_literals(self) -> None:
        """A nested condition or container is not a literal list element."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n"
            "      type: string\n"
            "      default: local\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          mode: [{not_empty: true}]\n"
        )
        with pytest.raises(ManifestError, match="list of literals"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_condition_nonliteral_scalar_is_rejected(self) -> None:
        """A YAML set is not a condition literal."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n"
            "      type: string\n"
            "      default: local\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          mode: !!set {local: null}\n"
        )
        with pytest.raises(ManifestError, match="must be a literal"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_not_empty_must_be_true(self) -> None:
        """validation.not_empty only takes the literal true."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        not_empty: false\n"
        )
        with pytest.raises(ManifestError, match="not_empty must be true"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_subset_of_references_an_option(self) -> None:
        """subset_of must name a declared option."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: list\n"
            "      default: []\n"
            "      description: A description\n"
            "      validation:\n        subset_of: missing_option\n"
        )
        with pytest.raises(ManifestError, match="unknown option 'missing_option'"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_excludes_requires_values(self) -> None:
        """excludes and intersects require a non-empty values list."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    other:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        excludes:\n"
            "          values: []\n"
        )
        with pytest.raises(ManifestError, match="values must be a non-empty list"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_excludes_null_when_rejected(self) -> None:
        """An explicitly null condition is malformed, not absent."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    other:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        excludes:\n"
            "          values: [noreply@example.com]\n"
            "          when: null\n"
        )
        with pytest.raises(ManifestError, match="when must be a condition mapping"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_excludes_when_must_be_a_mapping(self) -> None:
        """A condition block is a mapping, never a literal."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    other:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation: {}\n"
            "    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        excludes:\n"
            "          values: [noreply@example.com]\n"
            "          when: true\n"
        )
        with pytest.raises(ManifestError, match="when must be a condition mapping"):
            load_manifest(yaml_content, "mymod")

    def test_load_manifest_option_reference_must_exist(self) -> None:
        """required_when and any_of may only reference declared options."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n    my_option:\n"
            "      type: string\n"
            "      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          missing_option: true\n"
        )
        with pytest.raises(ManifestError, match="unknown option 'missing_option'"):
            load_manifest(yaml_content, "mymod")


class TestLoadManifestFromPath:
    """Tests for load_manifest_from_path function"""

    def test_load_from_file(self, tmp_path: Path) -> None:
        """Test loading manifest from file path"""
        yaml_content = """
name: test
version: "1.0.0"
config:
  mutable:
    enabled:
      type: boolean
      default: true
      django_setting: TEST_ENABLED
      description: Whether the test switch is on
      validation: {}
"""
        manifest_path = tmp_path / "module.yml"
        manifest_path.write_text(yaml_content)

        manifest = load_manifest_from_path(manifest_path)
        assert manifest.name == "test"
        assert manifest.version == "1.0.0"
        assert len(manifest.mutable_options) == 1

    def test_load_from_nonexistent_file(self, tmp_path: Path) -> None:
        """Test loading from non-existent file raises error"""
        fake_path = tmp_path / "nonexistent.yml"

        with pytest.raises(ManifestError) as exc_info:
            load_manifest_from_path(fake_path)

        assert "not found" in str(exc_info.value).lower()

    def test_load_from_path_read_error_raises(self, tmp_path: Path) -> None:
        """OSError while reading the file raises ManifestError."""
        manifest_path = tmp_path / "auth" / "module.yml"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text("name: auth\nversion: '1.0.0'\n")

        with patch("pathlib.Path.read_text", side_effect=OSError("disk error")):
            with pytest.raises(ManifestError, match="Failed to read manifest"):
                load_manifest_from_path(manifest_path)

    def test_load_from_path_uses_parent_name_as_module_name(
        self, tmp_path: Path
    ) -> None:
        """Module name in errors is taken from the parent directory name."""
        module_dir = tmp_path / "my_module"
        module_dir.mkdir()
        manifest_path = module_dir / "module.yml"
        manifest_path.write_text("just a string")

        with pytest.raises(ManifestError) as exc_info:
            load_manifest_from_path(manifest_path)
        assert "my_module" in str(exc_info.value)


class TestGetManifestForModule:
    """Tests for get_manifest_for_module function"""

    def test_get_manifest_from_modules_dir(self, tmp_path: Path) -> None:
        """Test getting manifest from modules/<name>/module.yml"""
        # Create project structure
        project_path = tmp_path / "myproject"
        project_path.mkdir()
        modules_dir = project_path / "modules" / "auth"
        modules_dir.mkdir(parents=True)

        yaml_content = """
name: auth
version: "0.71.0"
config:
  mutable:
    test_option:
      type: string
      default: "test"
      django_setting: TEST_SETTING
      description: A test setting
      validation: {}
"""
        manifest_path = modules_dir / "module.yml"
        manifest_path.write_text(yaml_content)

        manifest = get_manifest_for_module(project_path, "auth")
        assert manifest is not None
        assert manifest.name == "auth"

    def test_get_manifest_not_found(self, tmp_path: Path) -> None:
        """Test getting manifest for module without manifest file"""
        project_path = tmp_path / "myproject"
        project_path.mkdir()

        manifest = get_manifest_for_module(project_path, "nonexistent")
        assert manifest is None

    def test_get_manifest_not_found_strict_raises(self, tmp_path: Path) -> None:
        """Strict mode should fail when module.yml is missing."""
        project_path = tmp_path / "myproject"
        project_path.mkdir()

        with pytest.raises(ManifestError, match="Manifest file not found"):
            get_manifest_for_module(project_path, "nonexistent", strict=True)

    def test_get_manifest_invalid_strict_raises(self, tmp_path: Path) -> None:
        """Strict mode should surface invalid embedded manifests."""
        project_path = tmp_path / "myproject"
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text("- invalid\n- list\n")

        with pytest.raises(ManifestError, match="auth"):
            get_manifest_for_module(project_path, "auth", strict=True)

    def test_get_manifest_from_nested_src(self, tmp_path: Path) -> None:
        """Test getting manifest from src/module/module.yml pattern"""
        # Create project structure with src layout
        project_path = tmp_path / "myproject"
        project_path.mkdir()
        src_dir = project_path / "modules" / "auth" / "src" / "quickscale_modules_auth"
        src_dir.mkdir(parents=True)

        yaml_content = """
name: auth
version: "0.71.0"
"""
        # Manifest in module root
        manifest_path = project_path / "modules" / "auth" / "module.yml"
        manifest_path.write_text(yaml_content)

        manifest = get_manifest_for_module(project_path, "auth")
        assert manifest is not None
        assert manifest.name == "auth"

    @pytest.mark.parametrize("strict", [False, True])
    def test_get_manifest_raises_on_manifest_error(
        self, tmp_path: Path, strict: bool
    ) -> None:
        """A present but malformed manifest is never treated as absence."""
        project_path = tmp_path / "project"
        module_dir = project_path / "modules" / "broken"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text("- invalid\n- list\n")

        with pytest.raises(ManifestError, match="broken"):
            get_manifest_for_module(project_path, "broken", strict=strict)

    @pytest.mark.parametrize("strict", [False, True])
    def test_get_manifest_incomplete_module_raises(
        self, tmp_path: Path, strict: bool
    ) -> None:
        """A module directory without module.yml is an incomplete install."""
        project_path = tmp_path / "project"
        (project_path / "modules" / "incomplete").mkdir(parents=True)

        with pytest.raises(ManifestError, match="module.yml"):
            get_manifest_for_module(project_path, "incomplete", strict=strict)


# ---------------------------------------------------------------------------
# ModuleVersionMismatchError and assert_manifest_version_matches_core
# ---------------------------------------------------------------------------


class TestModuleVersionMismatch:
    """Tests for ModuleVersionMismatchError and assert_manifest_version_matches_core."""

    def test_mismatch_error_is_runtime_error_not_manifest_error(self) -> None:
        """ModuleVersionMismatchError must be a RuntimeError, not ManifestError."""
        from quickscale_core.manifest.loader import ModuleVersionMismatchError

        with pytest.raises(RuntimeError) as exc_info:
            raise ModuleVersionMismatchError("test error")
        assert not issubclass(ModuleVersionMismatchError, ManifestError)
        assert str(exc_info.value) == "test error"

    def test_pass_when_manifest_matches_core(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """assert_manifest_version_matches_core passes when versions match."""
        from quickscale_core.manifest.loader import (
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        # Same version — must not raise.
        assert_manifest_version_matches_core("0.87.0", "auth")

    def test_reject_when_manifest_newer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A manifest newer than the core version must be rejected (strict equality)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.86.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.0", "auth")

    def test_raise_on_mismatch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A manifest older than the core version must raise."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.86.0", "auth")

    def test_mismatch_message_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Error message matches the stable format."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0.86.0", "auth")

        msg = str(exc_info.value)
        assert "Module 'auth' version mismatch:" in msg
        assert "found 0.86.0" in msg
        assert "expected core version 0.87.0" in msg

    def test_empty_version_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Empty manifest version must be rejected (strict equality)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("", "auth")

    def test_whitespace_version_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Whitespace-only manifest version must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("  ", "auth")

    def test_unparseable_version_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Unparseable manifest version (e.g. 'abc') must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("abc", "auth")

    def test_single_component_version_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A single-component version like '0' must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0", "auth")

    def test_prerelease_version_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Pre-release suffixes like '0.87.0-alpha' must be rejected
        (literal string equality — alpha does not equal the core version)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.0-alpha", "auth")

    # ------------------------------------------------------------------
    # lockstep canonical version parser — private parser tests
    # ------------------------------------------------------------------

    def test_leading_zero_component_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Leading-zero components like '0.87.00' must be rejected (not
        canonical: canonical form would be 0.87.0)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.00", "auth")

    def test_whitespace_padded_version_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Whitespace-padded manifest version ' 0.87.0 ' must be rejected.
        The lockstep parser does not strip before canonical comparison."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core(" 0.87.0 ", "auth")

    def test_two_component_version_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A two-component version like '0.87' must be rejected (needs
        exactly 3 dot-separated components)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87", "auth")

    def test_four_component_version_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A four-component version like '0.87.0.1' must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.0.1", "auth")

    def test_non_decimal_component_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A component that is not pure decimal like '0.87.0a' must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.0a", "auth")

    def test_canonical_manifest_with_different_minor_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A canonical but different version (0.88.0) must be rejected,
        proving triple comparison is semantic, not string-equality-only."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.88.0", "auth")

    # ------------------------------------------------------------------
    # ASCII-only-digit invariant, no-strip, complete
    # expected strings including malformed core
    # ------------------------------------------------------------------

    def test_noncanonical_version_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Non-canonical (leading-zero) version produces the exact
        complete message with raw manifest and core spellings."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0.87.00", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found 0.87.00; expected core version 0.87.0."
        )

    def test_mismatch_complete_message(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Canonical-but-mismatched version produces the exact complete
        message with raw manifest and core spellings."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0.86.0", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found 0.86.0; expected core version 0.87.0."
        )

    def test_malformed_core_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the core version itself is non-canonical, the complete
        message preserves the raw core spelling exactly as-is."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.00",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0.87.0", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found 0.87.0; expected core version 0.87.00."
        )

    def test_signed_positive_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A signed positive version '+1.2.3' must be rejected (ASCII
        digit check before int() would strip '+' sign)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("+1.2.3", "auth")

    def test_signed_negative_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A signed negative version '-1.2.3' must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("-1.2.3", "auth")

    def test_unicode_digit_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A version containing Unicode digits (Arabic-Indic ١) must be
        rejected by the ASCII-only check before int()."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("١.2.3", "auth")

    def test_empty_component_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A version with an empty component '0..1' must be rejected."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0..1", "auth")

    def test_whitespace_component_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A version with whitespace in a component '0.87.0 ' must be
        rejected (trailing space after last component)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError):
            assert_manifest_version_matches_core("0.87.0 ", "auth")

    def test_whitespace_only_version_uses_repr_in_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A whitespace-only version ('   ') produces repr in the
        error message (the !r format for empty/invalid inputs)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("   ", "auth")

        msg = str(exc_info.value)
        # Whitespace-only uses repr: found '   '
        assert "found " in msg
        assert "expected core version 0.87.0" in msg

    # ------------------------------------------------------------------
    # exact complete-string message assertions for
    # signed/Unicode/empty manifest versions and monkeypatched core.
    # ------------------------------------------------------------------

    def test_signed_positive_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Signed positive version '+1.2.3' produces the exact complete
        message with the raw manifest spelling preserved as-is (no repr)."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("+1.2.3", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found +1.2.3; expected core version 0.87.0."
        )

    def test_signed_negative_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Signed negative version '-1.2.3' produces the exact complete
        message with the raw manifest spelling preserved as-is."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("-1.2.3", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found -1.2.3; expected core version 0.87.0."
        )

    def test_unicode_digit_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Unicode-digit version '١.2.3' produces the exact complete
        message with the raw Unicode manifest spelling preserved."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("١.2.3", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found \u0661.2.3; expected core version 0.87.0."
        )

    def test_empty_component_complete_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Version with empty component '0..1' produces the exact complete
        message with the raw manifest spelling preserved."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "0.87.0",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0..1", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: found 0..1; expected core version 0.87.0."
        )

    def test_signed_positive_core_preserves_raw_spelling(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the core version is monkeypatched to a signed value
        ('+1.2.3'), the complete message preserves the raw core spelling
        as-is — proving the ValueError path does not repr-escape the core
        version."""
        from quickscale_core.manifest.loader import (
            ModuleVersionMismatchError,
            assert_manifest_version_matches_core,
        )

        monkeypatch.setattr(
            "quickscale_core.manifest.loader._core_version",
            "+1.2.3",
        )

        with pytest.raises(ModuleVersionMismatchError) as exc_info:
            assert_manifest_version_matches_core("0.87.0", "auth")

        assert str(exc_info.value) == (
            "Module 'auth' version mismatch: "
            "found 0.87.0; expected core version +1.2.3."
        )


# ---------------------------------------------------------------------------
# Managed files parsing
# ---------------------------------------------------------------------------


class TestLoadManifestManagedFiles:
    """Tests for the managed_files section in load_manifest."""

    def test_no_managed_files_section(self) -> None:
        """Manifests without managed_files produce an empty dict."""
        yaml_content = "name: mymod\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.managed_files == {}

    def test_empty_managed_files_section(self) -> None:
        """An empty managed_files section is accepted."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nmanaged_files: {}\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.managed_files == {}

    def test_valid_managed_files(self) -> None:
        """Valid managed_files entries are parsed correctly."""
        yaml_content = """
name: social
version: "0.79.0"
managed_files:
  social_link_tree:
    renderer: social/link_tree.html
    output_path: quickscale_managed/social/link_tree.html
  social_embeds:
    renderer: social/embeds.html
    output_path: quickscale_managed/social/embeds.html
"""
        manifest = load_manifest(yaml_content, "social")
        assert len(manifest.managed_files) == 2
        assert "social_link_tree" in manifest.managed_files
        decl = manifest.managed_files["social_link_tree"]
        assert decl.key == "social_link_tree"
        assert decl.renderer == "social/link_tree.html"
        assert decl.output_path == "quickscale_managed/social/link_tree.html"

    def test_managed_files_not_mapping_raises(self) -> None:
        """managed_files that is not a mapping raises ManifestError."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nmanaged_files: not_a_mapping\n"
        with pytest.raises(ManifestError, match="managed_files"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_entry_not_mapping_raises(self) -> None:
        """A managed_files entry that is not a mapping raises ManifestError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\nmanaged_files:\n  my_file: not_a_mapping\n"
        )
        with pytest.raises(ManifestError, match="managed_files.my_file"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_missing_renderer_raises(self) -> None:
        """A managed_files entry without renderer raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
    output_path: quickscale_managed/f.html
"""
        with pytest.raises(ManifestError, match="renderer"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_empty_renderer_raises(self) -> None:
        """A managed_files entry with empty renderer raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
    renderer: ""
    output_path: quickscale_managed/f.html
"""
        with pytest.raises(ManifestError, match="renderer"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_missing_output_path_raises(self) -> None:
        """A managed_files entry without output_path raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
    renderer: some_renderer
"""
        with pytest.raises(ManifestError, match="output_path"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_path_outside_managed_root_raises(self) -> None:
        """A managed_files entry with path outside quickscale_managed/ raises."""
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
    renderer: some_renderer
    output_path: templates/escaped.html
"""
        with pytest.raises(ManifestError, match="quickscale_managed/"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_path_traversal_raises(self) -> None:
        """Path traversal attempts outside quickscale_managed/ are rejected."""
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
    renderer: some_renderer
    output_path: quickscale_managed/../etc/passwd
"""
        with pytest.raises(ManifestError, match="quickscale_managed/"):
            load_manifest(yaml_content, "mymod")

    def test_managed_files_entry_with_none_value_accepted(self) -> None:
        """A managed_files entry with null value is treated as empty mapping.

        This matches managed-file entry handling only: every config option
        must declare its own ``type``, ``description``, ``validation``, and
        ``default``, so a null config-option payload is rejected.
        """
        yaml_content = """
name: mymod
version: '1.0.0'
managed_files:
  my_file:
"""
        # Should raise because renderer is required
        with pytest.raises(ManifestError, match="renderer"):
            load_manifest(yaml_content, "mymod")


# ---------------------------------------------------------------------------
# CI environment declarations
# ---------------------------------------------------------------------------


class TestLoadManifestCiEnvironment:
    """Tests for the ci_env section in load_manifest."""

    def test_no_ci_env_section(self) -> None:
        """Manifests without ci_env produce an empty dict."""
        manifest = load_manifest("name: mymod\nversion: '1.0.0'\n", "mymod")
        assert manifest.ci_env == {}

    def test_empty_ci_env_section(self) -> None:
        """An empty ci_env section is accepted."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nci_env: {}\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.ci_env == {}

    def test_valid_ci_env_entries(self) -> None:
        """A declared string option maps to its non-live placeholder."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    secret_env_var:
      type: string
      default: MY_SECRET
      django_setting: MY_SECRET_ENV_VAR
      description: "Environment variable holding the secret."
      validation: {}
  immutable: {}
ci_env:
  secret_env_var: test-value
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.ci_env == {"secret_env_var": "test-value"}

    def test_ci_env_not_mapping_raises(self) -> None:
        """ci_env that is not a mapping is refused."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nci_env: not_a_mapping\n"
        with pytest.raises(ManifestError, match="'ci_env' must be a mapping"):
            load_manifest(yaml_content, "mymod")

    def test_ci_env_unknown_option_raises(self) -> None:
        """A key that names no declared option is refused, not ignored."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    secret_env_var:
      type: string
      default: MY_SECRET
      django_setting: MY_SECRET_ENV_VAR
      description: "Environment variable holding the secret."
      validation: {}
  immutable: {}
ci_env:
  missing_env_var: test-value
"""
        with pytest.raises(ManifestError, match="does not name a declared option"):
            load_manifest(yaml_content, "mymod")

    def test_ci_env_non_string_option_raises(self) -> None:
        """A key naming a non-string option is refused."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    retries:
      type: integer
      default: 3
      django_setting: MY_RETRIES
      description: "Retry count."
      validation: {}
  immutable: {}
ci_env:
  retries: test-value
"""
        with pytest.raises(ManifestError, match="must name a string option"):
            load_manifest(yaml_content, "mymod")

    @pytest.mark.parametrize("placeholder", ["''", "null", "5"])
    def test_ci_env_empty_value_raises(self, placeholder: str) -> None:
        """A placeholder must be a non-empty string."""
        yaml_content = f"""
name: mymod
version: '1.0.0'
config:
  mutable:
    secret_env_var:
      type: string
      default: MY_SECRET
      django_setting: MY_SECRET_ENV_VAR
      description: "Environment variable holding the secret."
      validation: {{}}
  immutable: {{}}
ci_env:
  secret_env_var: {placeholder}
"""
        with pytest.raises(ManifestError, match="must be a non-empty string"):
            load_manifest(yaml_content, "mymod")

    def test_ci_env_multiline_value_raises(self) -> None:
        """A placeholder must fit one GitHub Actions environment-file line."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    secret_env_var:
      type: string
      default: MY_SECRET
      django_setting: MY_SECRET_ENV_VAR
      description: "Environment variable holding the secret."
      validation: {}
  immutable: {}
ci_env:
  secret_env_var: "line-one\\nline-two"
"""
        with pytest.raises(ManifestError, match="must not contain a newline"):
            load_manifest(yaml_content, "mymod")

    def test_shipped_credential_manifests_declare_their_placeholders(self) -> None:
        """The three credential-bearing modules own their CI values.

        The generated managed ``.github/quickscale-ci-env`` renders these
        declarations, so they are the single home of the non-live CI values
        the workflow used to carry inline.
        """
        repo_root = Path(__file__).resolve().parent.parent.parent
        modules_dir = repo_root / "quickscale_modules"
        expected = {
            "analytics": {"posthog_api_key_env_var": "ph_test_ci"},
            "billing": {
                "publishable_key_env_var": "pk_test_ci",
                "secret_key_env_var": "sk_test_ci",
                "webhook_secret_env_var": "whsec_test_ci",
            },
            "notifications": {
                "resend_api_key_env_var": "re_test_ci",
                "webhook_secret_env_var": "whsec_YWFhYWFhYWFhYWFhYWFhYQ==",
            },
        }
        for module_name, expected_ci_env in expected.items():
            manifest = load_manifest_from_path(modules_dir / module_name / "module.yml")
            assert manifest.ci_env == expected_ci_env


# ---------------------------------------------------------------------------
# Declared DRF throttle scopes
# ---------------------------------------------------------------------------


class TestLoadManifestThrottleScopes:
    """Tests for the throttle_scopes section in load_manifest."""

    _OPTIONS = """
config:
  mutable:
    api_rate_limit:
      type: string
      default: "5/hour"
      django_setting: QUICKSCALE_MYMOD_API_RATE_LIMIT
      description: "Throttle rate for the module API."
      validation:
        pattern: ^\\d+/(second|minute|hour|day)$
    retries:
      type: integer
      default: 3
      django_setting: QUICKSCALE_MYMOD_RETRIES
      description: "Retry count."
      validation: {}
  immutable: {}
"""

    def test_no_throttle_scopes_section(self) -> None:
        """Manifests without throttle_scopes produce an empty dict."""
        manifest = load_manifest("name: mymod\nversion: '1.0.0'\n", "mymod")
        assert manifest.throttle_scopes == {}

    def test_valid_throttle_scopes_entries(self) -> None:
        """A stemmed scope maps to its declared string option."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_mymod_api: api_rate_limit\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.throttle_scopes == {"quickscale_mymod_api": "api_rate_limit"}

    def test_throttle_scopes_not_mapping_raises(self) -> None:
        """throttle_scopes that is not a mapping is refused."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nthrottle_scopes: nope\n"
        with pytest.raises(ManifestError, match="'throttle_scopes' must be a mapping"):
            load_manifest(yaml_content, "mymod")

    def test_throttle_scope_without_module_stem_raises(self) -> None:
        """A scope that does not carry the module stem is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  anon: api_rate_limit\n"
        )
        with pytest.raises(ManifestError, match="must carry the module stem"):
            load_manifest(yaml_content, "mymod")

    def test_throttle_scope_with_empty_purpose_raises(self) -> None:
        """A scope that is only the stem (no purpose) is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_mymod_: api_rate_limit\n"
        )
        with pytest.raises(ManifestError, match="must carry the module stem"):
            load_manifest(yaml_content, "mymod")

    def test_stem_is_checked_without_a_diagnostic_module_name(self) -> None:
        """A manifest read without a module_name still validates scope ownership."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  anon: api_rate_limit\n"
        )
        with pytest.raises(ManifestError, match="must carry the module stem"):
            load_manifest(yaml_content)

    def test_stem_uses_the_declared_name_not_the_diagnostic_label(self) -> None:
        """Scope ownership follows the manifest's own name, never the label."""
        refused = (
            "name: blog\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_billing_checkout: api_rate_limit\n"
        )
        with pytest.raises(ManifestError, match="must carry the module stem"):
            load_manifest(refused, "billing")

        accepted = (
            "name: blog\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_blog_api: api_rate_limit\n"
        )
        manifest = load_manifest(accepted, "billing")
        assert manifest.throttle_scopes == {"quickscale_blog_api": "api_rate_limit"}

    def test_throttle_scope_unknown_option_raises(self) -> None:
        """A scope naming no declared option is refused, not ignored."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_mymod_api: missing\n"
        )
        with pytest.raises(ManifestError, match="does not name a declared option"):
            load_manifest(yaml_content, "mymod")

    def test_throttle_scope_non_string_option_raises(self) -> None:
        """A scope naming a non-string option is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_mymod_api: retries\n"
        )
        with pytest.raises(ManifestError, match="must name a string option"):
            load_manifest(yaml_content, "mymod")

    def test_throttle_scope_empty_value_raises(self) -> None:
        """A blank option reference is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            + self._OPTIONS
            + "throttle_scopes:\n  quickscale_mymod_api: ''\n"
        )
        with pytest.raises(ManifestError, match="must name the option"):
            load_manifest(yaml_content, "mymod")

    def test_shipped_throttled_manifests_declare_their_scopes(self) -> None:
        """The five throttled modules own their scope rates."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        modules_dir = repo_root / "quickscale_modules"
        expected = {
            "billing": {
                "quickscale_billing_checkout": "api_rate_limit",
                "quickscale_billing_portal": "api_rate_limit",
            },
            "blog": {"quickscale_blog_api": "api_rate_limit"},
            "forms": {"quickscale_forms_submit": "rate_limit"},
            "listings": {"quickscale_listings_api": "api_rate_limit"},
            "orgs": {
                "quickscale_orgs_invite": "invite_rate_limit",
                "quickscale_orgs_invite_organization": "invite_rate_limit",
            },
        }
        for module_name, expected_scopes in expected.items():
            manifest = load_manifest_from_path(modules_dir / module_name / "module.yml")
            assert manifest.throttle_scopes == expected_scopes


# ---------------------------------------------------------------------------
# Operations declarations
# ---------------------------------------------------------------------------


class TestLoadManifestOperations:
    """Tests for the operations section in load_manifest."""

    def test_no_operations_section(self) -> None:
        """Manifests without operations produce None."""
        manifest = load_manifest("name: mymod\nversion: '1.0.0'\n", "mymod")
        assert manifest.operations is None

    def test_valid_operations_section(self) -> None:
        """Title, text, and declared values parse (a list value stays a tuple)."""
        yaml_content = """
name: mymod
version: '1.0.0'
operations:
  title: "Vendor Billing"
  values:
    endpoint: /vendor/webhooks/
    events:
      - one.done
      - two.failed
  text: |
    Talk to the vendor at {endpoint}; subscribe to {events}.
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.operations is not None
        assert manifest.operations.title == "Vendor Billing"
        assert manifest.operations.values == {
            "endpoint": "/vendor/webhooks/",
            "events": ("one.done", "two.failed"),
        }
        assert "{endpoint}" in manifest.operations.text

    def test_operations_section_requires_title_and_text(self) -> None:
        """A missing or empty title or text fails the load."""
        with pytest.raises(ManifestError, match="operations.title"):
            load_manifest(
                "name: mymod\nversion: '1.0.0'\noperations:\n  text: Body\n",
                "mymod",
            )
        with pytest.raises(ManifestError, match="operations.text"):
            load_manifest(
                "name: mymod\nversion: '1.0.0'\noperations:\n  title: Title\n",
                "mymod",
            )

    def test_operations_not_mapping_raises(self) -> None:
        """operations that is not a mapping is refused."""
        yaml_content = "name: mymod\nversion: '1.0.0'\noperations: not_a_mapping\n"
        with pytest.raises(ManifestError, match="'operations' must be a mapping"):
            load_manifest(yaml_content, "mymod")

    def test_operations_unknown_key_raises(self) -> None:
        """A misspelled key cannot load and contribute nothing."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "operations:\n  title: Title\n  text: Body\n  valuez: {}\n"
        )
        with pytest.raises(ManifestError, match="unknown key 'valuez'"):
            load_manifest(yaml_content, "mymod")

    def test_operations_mixed_type_unknown_key_is_refused(self) -> None:
        """Heterogeneous unknown keys fail closed, never a bare TypeError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "operations:\n  title: Title\n  text: Body\n  1: x\n  extra: y\n"
        )
        with pytest.raises(ManifestError, match="unknown key"):
            load_manifest(yaml_content, "mymod")

    @pytest.mark.parametrize("value", ["''", "null", "5", "[]", "[ok, '']"])
    def test_operations_invalid_value_raises(self, value: str) -> None:
        """A declared value must be a non-empty string or list of them."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "operations:\n  title: Title\n  text: Body\n"
            f"  values:\n    endpoint: {value}\n"
        )
        with pytest.raises(ManifestError, match="operations.values.endpoint"):
            load_manifest(yaml_content, "mymod")

    def test_operations_value_name_must_be_a_token(self) -> None:
        """A value name that cannot form one {name} token is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "operations:\n  title: Title\n  text: Body\n"
            "  values:\n    'bad name': x\n"
        )
        with pytest.raises(ManifestError, match="token names"):
            load_manifest(yaml_content, "mymod")

    def test_operations_value_cannot_shadow_an_option(self) -> None:
        """A declared value name may not shadow a declared option."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    secret_env_var:
      type: string
      default: MY_SECRET
      django_setting: MY_SECRET_ENV_VAR
      description: "Environment variable holding the secret."
      validation: {}
  immutable: {}
operations:
  title: Title
  text: "Secret lives in {secret_env_var}."
  values:
    secret_env_var: shadowed
"""
        with pytest.raises(ManifestError, match="would shadow"):
            load_manifest(yaml_content, "mymod")

    def test_operations_value_cannot_shadow_a_core_token(self) -> None:
        """A declared value name may not shadow a core contract token."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "operations:\n  title: Title\n  text: Body\n"
            "  values:\n    stripe_api_version: copied\n"
        )
        with pytest.raises(ManifestError, match="would shadow"):
            load_manifest(yaml_content, "mymod")

    def test_shipped_billing_manifest_declares_its_operations_text(self) -> None:
        """The billing module owns the operations text the guide links."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        manifest = load_manifest_from_path(
            repo_root / "quickscale_modules" / "billing" / "module.yml"
        )
        assert manifest.operations is not None
        assert manifest.operations.title == "Stripe Billing"
        assert manifest.operations.values["webhook_endpoint"] == (
            "/billing/webhooks/stripe/"
        )
        assert "invoice.paid" in manifest.operations.values["webhook_events"]
        assert "{stripe_api_version}" in manifest.operations.text


# ---------------------------------------------------------------------------
# Retired implies key and required_modules parsing
# ---------------------------------------------------------------------------


class TestLoadManifestRetiredImplies:
    """The retired ``implies`` key is refused, whatever its payload."""

    @pytest.mark.parametrize(
        "payload",
        [
            "implies:\n  - name: orgs\n",
            "implies: []\n",
            "implies: not_a_list\n",
            "implies:\n  - not_a_mapping\n",
        ],
    )
    def test_implies_key_is_refused(self, payload: str) -> None:
        """Any implies key fails the load, naming the retired key."""
        yaml_content = f"name: mymod\nversion: '1.0.0'\n{payload}"
        with pytest.raises(ManifestError, match="'implies' is retired"):
            load_manifest(yaml_content, "mymod")

    def test_implies_refusal_names_required_modules_and_rule(self) -> None:
        """The refusal names the replacement key and the governing rule."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nimplies:\n  - name: orgs\n"
        with pytest.raises(ManifestError) as exc_info:
            load_manifest(yaml_content, "mymod")
        message = str(exc_info.value)
        assert "required_modules" in message
        assert "rule 39" in message


class TestLoadManifestRequiredModules:
    """Bare-name required_modules parsing (Module Conventions rule 39)."""

    def test_bare_names_are_preserved(self) -> None:
        """Bare module names load in declaration order."""
        yaml_content = (
            "name: orgs\nversion: '1.0.0'\n"
            "required_modules:\n  - auth\n  - notifications\n"
        )
        manifest = load_manifest(yaml_content, "orgs")
        assert manifest.required_modules == ["auth", "notifications"]

    def test_version_specifier_is_refused(self) -> None:
        """A version floor is retired and refused by name."""
        yaml_content = (
            "name: billing\nversion: '1.0.0'\nrequired_modules:\n  - orgs>=0.86.0\n"
        )
        with pytest.raises(ManifestError, match="version specifiers are retired"):
            load_manifest(yaml_content, "billing")

    def test_empty_entry_is_refused(self) -> None:
        """An empty entry is refused."""
        yaml_content = "name: billing\nversion: '1.0.0'\nrequired_modules:\n  - ''\n"
        with pytest.raises(ManifestError, match="must not be empty"):
            load_manifest(yaml_content, "billing")

    def test_non_string_entry_is_refused(self) -> None:
        """A non-string entry is refused."""
        yaml_content = "name: billing\nversion: '1.0.0'\nrequired_modules:\n  - 5\n"
        with pytest.raises(ManifestError, match="Expected a bare module name"):
            load_manifest(yaml_content, "billing")

    def test_orgs_requires_auth_and_notifications(self) -> None:
        """The shipped orgs manifest requires auth and notifications."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        orgs_manifest = load_manifest_from_path(
            repo_root / "quickscale_modules" / "orgs" / "module.yml"
        )
        assert orgs_manifest.required_modules == ["auth", "notifications"]


# ---------------------------------------------------------------------------
# Closed-world top-level keys and bare dependency names
# ---------------------------------------------------------------------------


class TestLoadManifestTopLevelKeys:
    """Top-level keys outside the parsed set are refused."""

    def test_unknown_top_level_key_is_refused(self) -> None:
        """An inert stray key like orgs' old middleware: fails the load."""
        yaml_content = "name: orgs\nversion: '1.0.0'\nmiddleware:\n  - x.mw\n"
        with pytest.raises(ManifestError, match="unknown top-level key 'middleware'"):
            load_manifest(yaml_content, "orgs")

    def test_refusal_lists_the_allowed_keys(self) -> None:
        """The refusal names the closed set so a typo is fixable."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nsettings:\n  A: 1\n"
        with pytest.raises(ManifestError) as exc_info:
            load_manifest(yaml_content, "mymod")
        message = str(exc_info.value)
        assert "allowed:" in message
        assert "derivation" in message
        assert "dependencies" in message

    def test_known_keys_load(self) -> None:
        """Every key in the closed set still loads."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\ndescription: ok\n"
            "dependencies: []\nrequired_modules: []\n"
            "config:\n  mutable: {}\n  immutable: {}\n"
            "derivation:\n  wiring_projections: []\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.name == "mymod"

    def test_implies_keeps_its_dedicated_refusal(self) -> None:
        """The retired implies key keeps its named message, not unknown-key."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nimplies: []\n"
        with pytest.raises(ManifestError, match="'implies' is retired"):
            load_manifest(yaml_content, "mymod")


class TestLoadManifestDependencyNames:
    """dependencies lists bare names; specs live in pyproject.toml."""

    def test_bare_names_are_preserved(self) -> None:
        """Bare package names load in declaration order."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "dependencies:\n  - djangorestframework\n  - quickscale-core\n"
        )
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.dependencies == ["djangorestframework", "quickscale-core"]

    def test_empty_list_loads(self) -> None:
        """A module with no extra runtime packages declares an empty list."""
        yaml_content = "name: social\nversion: '1.0.0'\ndependencies: []\n"
        manifest = load_manifest(yaml_content, "social")
        assert manifest.dependencies == []

    @pytest.mark.parametrize(
        "entry",
        [
            "djangorestframework>=3.17.2",
            "stripe^15.3.1",
            "pkg==1.0",
            "quickscale-core[cloud]",
        ],
    )
    def test_version_specifier_is_refused(self, entry: str) -> None:
        """Specs are refused by name; pyproject.toml carries them."""
        yaml_content = f"name: mymod\nversion: '1.0.0'\ndependencies:\n  - '{entry}'\n"
        with pytest.raises(ManifestError, match="bare package names"):
            load_manifest(yaml_content, "mymod")

    def test_non_string_entry_is_refused(self) -> None:
        """A non-string entry is refused."""
        yaml_content = "name: mymod\nversion: '1.0.0'\ndependencies:\n  - 5\n"
        with pytest.raises(ManifestError, match="bare package names"):
            load_manifest(yaml_content, "mymod")

    def test_shipped_manifests_list_bare_names(self) -> None:
        """Every shipped module manifest declares only bare dependency names."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        manifest_paths = sorted((repo_root / "quickscale_modules").glob("*/module.yml"))
        assert manifest_paths, "no shipped module manifests found"
        for manifest_path in manifest_paths:
            manifest = load_manifest_from_path(manifest_path)
            for name in manifest.dependencies:
                assert " " not in name
                assert ">" not in name
                assert "=" not in name


# ---------------------------------------------------------------------------
# Derivation section parsing (T2.3+)
# ---------------------------------------------------------------------------


class TestLoadManifestDerivation:
    """Tests for the optional derivation section in load_manifest."""

    def test_no_derivation_section(self) -> None:
        """Manifests without a derivation section produce empty lists."""
        yaml_content = "name: mymod\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.derivation_rules == []
        assert manifest.validation_rules == []
        assert manifest.legacy_aliases == []
        assert manifest.derived_settings == []
        assert manifest.wiring_projections == []

    def test_empty_derivation_section(self) -> None:
        """An empty derivation section produces empty lists."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nderivation: {}\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.derivation_rules == []
        assert manifest.validation_rules == []
        assert manifest.legacy_aliases == []
        assert manifest.derived_settings == []
        assert manifest.wiring_projections == []

    def test_derivation_normalization_rules_is_refused(self) -> None:
        """A top-level normalization rule nothing executes fails the load."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  normalization_rules:
    - source_key: provider
      target_key: provider
      rule_type: lowercase
    - source_key: mode
      target_key: mode
      rule_type: choice_map
      mapping:
        basic: simple
        full: detailed
"""
        with pytest.raises(
            ManifestError, match="derivation.normalization_rules is no longer"
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_validation_rules_is_refused(self) -> None:
        """A top-level validation rule nothing executes fails the load."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  validation_rules:
    - option_key: provider
      rule_type: choices
      allowed_values:
        - posthog
        - segment
    - option_key: enabled
      rule_type: required
"""
        with pytest.raises(
            ManifestError, match="derivation.validation_rules is no longer"
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_normalization_rule_shapes_are_validated(self) -> None:
        """A malformed slug/list rule parameter fails the load, never silently."""
        bad_max_length = """
name: mymod
version: '1.0.0'
config:
  mutable:
    tags:
      type: list
      default: []
      django_setting: TAGS
      description: Tags
      validation: {}
derivation:
  option_derivations:
    tags:
      normalization_rules:
        - rule_type: slug
          max_length: five
"""
        with pytest.raises(ManifestError, match="max_length.*positive integer"):
            load_manifest(bad_max_length, "mymod")

        bad_item_rules = """
name: mymod
version: '1.0.0'
config:
  mutable:
    tags:
      type: list
      default: []
      django_setting: TAGS
      description: Tags
      validation: {}
derivation:
  option_derivations:
    tags:
      normalization_rules:
        - rule_type: list
          item_rules: not-a-list
"""
        with pytest.raises(ManifestError, match="item_rules.*must be a list"):
            load_manifest(bad_item_rules, "mymod")

        bad_replace = """
name: mymod
version: '1.0.0'
config:
  mutable:
    slug:
      type: string
      default: ''
      django_setting: SLUG
      description: Slug
      validation: {}
derivation:
  option_derivations:
    slug:
      normalization_rules:
        - rule_type: slug
          replace: [not, a, mapping]
"""
        with pytest.raises(ManifestError, match="replace.*mapping of strings"):
            load_manifest(bad_replace, "mymod")

    def test_derivation_normalization_rule_unknown_kind_rejected(self) -> None:
        """A rule kind outside rule 12's complete vocabulary fails the load."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    name:
      type: string
      default: ''
      django_setting: NAME
      description: Name
      validation: {}
derivation:
  option_derivations:
    name:
      normalization_rules:
        - rule_type: slgu
"""
        with pytest.raises(ManifestError, match="rule_type.*must be one of"):
            load_manifest(yaml_content, "mymod")

    def test_derivation_normalization_rule_null_parameters_rejected(self) -> None:
        """An explicitly null rule parameter the builder cannot consume fails."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    name:
      type: string
      default: ''
      django_setting: NAME
      description: Name
      validation: {}
derivation:
  option_derivations:
    name:
      normalization_rules:
        - rule_type: slug
          replace: null
"""
        with pytest.raises(ManifestError, match="replace.*mapping of strings"):
            load_manifest(yaml_content, "mymod")

        nested_null = yaml_content.replace(
            "        - rule_type: slug\n          replace: null\n",
            "        - rule_type: list\n          item_rules: null\n",
        )
        with pytest.raises(ManifestError, match="item_rules.*must be a list"):
            load_manifest(nested_null, "mymod")

    def test_derivation_normalization_rule_unknown_parameter_rejected(self) -> None:
        """A misspelled rule parameter fails the load instead of being ignored."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    tags:
      type: list
      default: []
      django_setting: TAGS
      description: Tags
      validation: {}
derivation:
  option_derivations:
    tags:
      normalization_rules:
        - rule_type: list
          item_rules:
            - rule_type: slug
              max_lenght: 50
"""
        with pytest.raises(
            ManifestError, match="max_lenght.*not a supported parameter"
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_legacy_aliases_is_refused(self) -> None:
        """A top-level alias nothing executes fails the load."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  legacy_aliases:
    - legacy_key: old_api_key
      current_key: api_key
      transform: identity
    - legacy_key: old_provider
      current_key: provider
      transform: rename_value
      transform_params:
        basic: posthog
"""
        with pytest.raises(
            ManifestError, match="derivation.legacy_aliases is no longer"
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_derived_settings(self) -> None:
        """Derived settings in the derivation section are parsed."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  immutable:
    enabled:
      type: boolean
      default: true
      description: A description
      validation: {}
derivation:
  derived_settings:
    - setting_key: MY_APP_ENABLED
      derivation_type: direct
      expression:
        option: enabled
    - setting_key: MY_APP_MODE
      derivation_type: static
      expression:
        value: production
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert len(manifest.derived_settings) == 2
        assert manifest.derived_settings[0]["setting_key"] == "MY_APP_ENABLED"
        assert manifest.derived_settings[1]["setting_key"] == "MY_APP_MODE"

    def test_derivation_wiring_projections(self) -> None:
        """Wiring projections in the derivation section are parsed."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  wiring_projections:
    - wiring_field: apps
      derivation_type: static
      expression:
        value:
          - my_app
    - wiring_field: url_includes
      derivation_type: static
      expression:
        value:
          - ["", "my_app.urls"]
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert len(manifest.wiring_projections) == 2
        assert manifest.wiring_projections[0]["wiring_field"] == "apps"
        assert manifest.wiring_projections[1]["wiring_field"] == "url_includes"

    def test_derivation_not_list_raises(self) -> None:
        """A derivation sub-section that is not a list raises ManifestError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections: not_a_list\n"
        )
        with pytest.raises(ManifestError, match="wiring_projections"):
            load_manifest(yaml_content, "mymod")

    def test_derivation_not_mapping_raises(self) -> None:
        """derivation that is not a mapping raises ManifestError."""
        yaml_content = "name: mymod\nversion: '1.0.0'\nderivation: not_a_mapping\n"
        with pytest.raises(ManifestError, match="derivation"):
            load_manifest(yaml_content, "mymod")

    def test_derivation_coexists_with_required_modules(self) -> None:
        """derivation and required_modules parse independently."""
        yaml_content = """
name: billing
version: '1.0.0'
config:
  immutable:
    provider:
      type: string
      default: ''
      description: A description
      validation: {}
required_modules:
  - orgs
derivation:
  option_derivations:
    provider:
      normalization_rules:
        - source_key: provider
          target_key: provider
          rule_type: lowercase
"""
        manifest = load_manifest(yaml_content, "billing")
        assert manifest.required_modules == ["orgs"]
        assert (
            manifest.option_derivations["provider"]["normalization_rules"][0][
                "rule_type"
            ]
            == "lowercase"
        )

    def test_derivation_does_not_break_backward_compat(self) -> None:
        """A manifest without derivation loads cleanly with empty derivation fields."""
        yaml_content = "name: auth\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "auth")
        assert manifest.derivation_rules == []
        assert manifest.validation_rules == []
        assert manifest.legacy_aliases == []
        assert manifest.derived_settings == []
        assert manifest.wiring_projections == []
        assert manifest.option_derivations == {}
        assert manifest.name == "auth"

    def test_option_derivations_parsed(self) -> None:
        """option_derivations are parsed from the derivation section."""
        yaml_content = """
name: analytics
version: '1.0.0'
config:
  immutable:
    enabled:
      type: boolean
      default: true
      description: A description
      validation: {}
    provider:
      type: string
      default: ''
      description: A description
      validation: {}
derivation:
  wiring_projections:
    - wiring_field: apps
      derivation_type: static
      expression:
        value: [quickscale_modules_analytics]
  option_derivations:
    enabled:
      derived_settings:
        - setting_key: QS_ANALYTICS_ENABLED
          derivation_type: direct
          expression:
            option: enabled
    provider:
      derived_settings:
        - setting_key: QS_ANALYTICS_PROVIDER
          derivation_type: direct
          expression:
            option: provider
      normalization_rules:
        - source_key: provider
          target_key: provider
          rule_type: lowercase
"""
        manifest = load_manifest(yaml_content, "analytics")
        assert "enabled" in manifest.option_derivations
        assert "provider" in manifest.option_derivations
        assert len(manifest.option_derivations["enabled"]["derived_settings"]) == 1
        assert (
            manifest.option_derivations["enabled"]["derived_settings"][0]["setting_key"]
            == "QS_ANALYTICS_ENABLED"
        )
        assert len(manifest.option_derivations["provider"]["normalization_rules"]) == 1
        assert len(manifest.wiring_projections) == 1

    def test_derivation_option_validation_rules_is_refused(self) -> None:
        """A per-option derivation check nothing executes fails the load."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  option_derivations:
    mode:
      validation_rules:
        - option_key: mode
          rule_type: choices
          allowed_values: [simple]
"""
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.validation_rules is no longer",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_legacy_aliases_is_refused(self) -> None:
        """Rule 6: a renamed option is refused by name, never aliased."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  option_derivations:
    mode:
      legacy_aliases:
        - legacy_key: old_mode
          current_key: mode
          transform: identity
"""
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.legacy_aliases is no longer",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_alias_null_is_refused(self) -> None:
        """An explicitly present alias key is refused even when null."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  option_derivations:
    mode:
      legacy_aliases: null
"""
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.legacy_aliases is no longer",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_subsection_must_be_a_list(self) -> None:
        """A null wireable sub-section is refused, not crashed on later."""
        yaml_content = """
name: mymod
version: '1.0.0'
derivation:
  option_derivations:
    mode:
      derived_settings: null
"""
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.derived_settings must be a list",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_settings_entry_must_be_a_mapping(self) -> None:
        """A null entry in a wired list section fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  derived_settings:\n    - null\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derivation\.derived_settings\[0\] must be a mapping",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_settings_entry_must_be_a_mapping(self) -> None:
        """A malformed per-option wiring entry fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations:\n    mode:\n"
            "      wiring_projections: [null]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.wiring_projections\[0\] must be a mapping",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_settings_expression_must_be_a_mapping(self) -> None:
        """A null expression would crash the builder, so it fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  derived_settings:\n    - setting_key: X\n"
            "      derivation_type: direct\n      expression: null\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derivation\.derived_settings\[0\]\.expression must be a mapping",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_wiring_default_must_be_a_list(self) -> None:
        """A null wiring default would crash the builder, so it fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n    - wiring_field: apps\n"
            "      derivation_type: static\n      expression:\n        value: [x]\n"
            "      default: null\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derivation\.wiring_projections\[0\]\.default must be a list",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_unknown_key_is_refused(self) -> None:
        """A misspelled per-option key cannot load and be silently ignored."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations:\n    tags:\n"
            "      normalisation_rules:\n        - rule_type: list\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.tags declares unknown key 'normalisation_rules'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_non_string_key_is_refused(self) -> None:
        """A non-string key is refused, never sorted against strings."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations:\n    tags:\n"
            "      1: []\n"
        )
        with pytest.raises(ManifestError, match="declares unknown key '1'"):
            load_manifest(yaml_content, "mymod")

    def test_derivation_conditional_branches_must_be_a_mapping(self) -> None:
        """A null branches mapping would crash resolution, so it fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n"
            "      type: string\n"
            "      default: go\n"
            "      description: A description\n"
            "      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n"
            "      source_options: [mode]\n"
            "      derivation_type: conditional\n"
            "      expression:\n        branches: null\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derived_settings\[0\]\.expression\.branches must be a mapping",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_conditional_cannot_select_a_list_option(self) -> None:
        """A list selector cannot crash branch membership, so it fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    tags:\n"
            "      type: list\n"
            "      default: []\n"
            "      description: A description\n"
            "      validation: {}\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n"
            "      source_options: [tags]\n"
            "      derivation_type: conditional\n"
            "      expression:\n        branches: {a: [x]}\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"wiring_projections\[0\]\.source_options cannot select list option 'tags'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_unknown_top_level_key_is_refused(self) -> None:
        """A dropped top-level declaration cannot load silently."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\nderivation:\n  validations_rules: []\n"
        )
        with pytest.raises(
            ManifestError,
            match="derivation declares unknown key 'validations_rules'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_option_undeclared_name_is_refused(self) -> None:
        """A misspelled option name cannot load and never normalize."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations:\n    tagz:\n"
            "      normalization_rules:\n        - source_key: tagz\n"
            "          target_key: tagz\n          rule_type: lowercase\n"
        )
        with pytest.raises(
            ManifestError,
            match="option_derivations.tagz names an undeclared option",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_unknown_wiring_field_is_refused(self) -> None:
        """A misspelled projection field cannot contribute nothing silently."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: appz\n      derivation_type: static\n"
            "      expression:\n        value: [x]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"wiring_projections\[0\]\.wiring_field must be one of",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_retired_wiring_field_is_refused_by_name(self) -> None:
        """A retired projection field is refused with its replacement named."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: spa_routes\n      derivation_type: static\n"
            "      expression:\n        value:\n"
            '          - ["^blog/?$", blog-shell]\n'
        )
        with pytest.raises(ManifestError) as exc_info:
            load_manifest(yaml_content, "mymod")

        message = str(exc_info.value)
        assert "wiring_projections[0].wiring_field" in message
        assert "spa_routes" in message
        assert "retired" in message
        assert "url_includes" in message
        assert "pre_home_url_includes" in message

    def test_derivation_unknown_derivation_type_is_refused(self) -> None:
        """A misspelled derivation type cannot skip resolution silently."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: statci\n"
            "      expression:\n        value: [x]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"wiring_projections\[0\]\.derivation_type must be one of",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_wiring_field_must_be_a_string(self) -> None:
        """An unhashable field is refused, never a bare TypeError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: [apps]\n      derivation_type: static\n"
            "      expression:\n        value: [x]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"wiring_projections\[0\]\.wiring_field must be one of",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_template_conversion_is_restricted(self) -> None:
        """An unsupported conversion cannot load and then render nothing."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: basic\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: computed\n"
            '      expression:\n        values: ["{mode!z}"]\n'
        )
        with pytest.raises(
            ManifestError,
            match="conversion '!z' is not supported",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_selector_null_rule_list_is_refused(self) -> None:
        """A malformed selector rule list is refused, never a TypeError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  option_derivations:\n    mode:\n"
            "      normalization_rules: null\n"
            "  wiring_projections:\n"
            "    - wiring_field: apps\n      source_options: [mode]\n"
            "      derivation_type: conditional\n"
            "      expression:\n        branches: {x: [y]}\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"option_derivations\.mode\.normalization_rules' must be a list",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_direct_option_must_be_declared(self) -> None:
        """A direct projection cannot reference an undeclared option."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      derivation_type: direct\n"
            "      expression:\n        option: ghost\n"
        )
        with pytest.raises(
            ManifestError,
            match="expression.option references unknown option 'ghost'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_static_contribution_must_be_a_list(self) -> None:
        """A scalar static contribution cannot be silently discarded."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: static\n"
            "      expression:\n        value: my_app\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.value must be a list of contributions for 'apps'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_url_branch_items_must_be_pairs(self) -> None:
        """A URL branch item that is not a pair cannot be silently dropped."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: url_includes\n      derivation_type: conditional\n"
            "      source_options: [mode]\n"
            "      expression:\n        branches:\n          go: [not-a-pair]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"branches\.go\[0\] must be a \[route, include\] pair",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_template_format_spec_must_format_a_string(self) -> None:
        """A numeric format spec cannot silently degrade a string template."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      derivation_type: computed\n"
            '      expression:\n        template: "{mode:+d}"\n'
        )
        with pytest.raises(
            ManifestError,
            match=r"format spec '\+d' cannot format a string",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_rule_keys_must_match_the_owning_option(self) -> None:
        """A rule naming another key is not executed, so it is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  option_derivations:\n    mode:\n"
            "      normalization_rules:\n"
            "        - source_key: ghost\n          target_key: new_mode\n"
            "          rule_type: lowercase\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"normalization_rules\[0\] must declare source_key and target_key as 'mode'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_excludes_unknown_key_is_refused(self) -> None:
        """A misspelled gate key cannot enforce a conditional rule always."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    enabled:\n      type: boolean\n      default: true\n"
            "      description: A description\n      validation: {}\n"
            "    sender:\n      type: string\n      default: ''\n"
            "      description: A description\n"
            "      validation:\n"
            "        excludes:\n          values: [blocked]\n"
            "          wen: {enabled: true}\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"validation\.excludes declares unknown key 'wen'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_not_empty_marker_must_be_boolean_true(self) -> None:
        """`{not_empty: 1}` cannot pass and then never match at runtime."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    context:\n      type: string\n      default: ''\n"
            "      description: A description\n      validation: {}\n"
            "    token:\n      type: string\n      default: ''\n"
            "      description: A description\n"
            "      validation:\n        required_when:\n"
            "          context: {not_empty: 1}\n"
        )
        with pytest.raises(
            ManifestError,
            match="must be a literal, a non-empty list, or {not_empty: true}",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_direct_requires_an_expression(self) -> None:
        """A direct projection with no option cannot project None silently."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n"
            "      derivation_type: direct\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derived_settings\[0\]\.expression must be a mapping",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_setting_key_must_be_declared(self) -> None:
        """A derived setting cannot enter the settings map as an empty key."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - derivation_type: direct\n"
            "      expression:\n        option: mode\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"derived_settings\[0\]\.setting_key must be a non-empty string",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_static_contribution_item_must_be_a_string(self) -> None:
        """An item the resolver drops or stringifies cannot load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: static\n"
            "      expression:\n        value: [null]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.value\[0\] must be an app or middleware label",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_nested_rule_keys_must_match_the_owning_option(self) -> None:
        """A nested item rule naming another key is not executed, so it is refused."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    tags:\n      type: list\n      default: []\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  option_derivations:\n    tags:\n"
            "      normalization_rules:\n"
            "        - source_key: tags\n          target_key: tags\n"
            "          rule_type: list\n"
            "          item_rules:\n"
            "            - source_key: ghost\n              rule_type: lowercase\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"item_rules\[0\] must declare source_key as 'tags'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_nested_rule_declared_null_key_is_refused(self) -> None:
        """A declared nested key is checked even when its value is null."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    tags:\n      type: list\n      default: []\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  option_derivations:\n    tags:\n"
            "      normalization_rules:\n"
            "        - source_key: tags\n          target_key: tags\n"
            "          rule_type: list\n"
            "          item_rules:\n"
            "            - source_key: null\n              rule_type: lowercase\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"item_rules\[0\] must declare source_key as 'tags'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_static_requires_a_value(self) -> None:
        """A static projection with no value cannot load inert."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: static\n"
            "      expression: {}\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.value is required for a static projection",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_requires_a_template(self) -> None:
        """A computed derived setting with no template cannot project None."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      derivation_type: computed\n"
            "      expression: {}\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.template is required for a computed projection",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_conditional_requires_a_selector(self) -> None:
        """A conditional projection with no selector cannot load inert."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: conditional\n"
            "      expression:\n        branches: {x: [y]}\n"
        )
        with pytest.raises(
            ManifestError,
            match="source_options must list the selector option",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_contribution_items_must_be_strings(self) -> None:
        """A mapping item cannot be stringified into an app label."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: static\n"
            "      expression:\n        value: [{plugin: on}]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.value\[0\] must be an app or middleware label",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_url_pair_must_be_exactly_two_strings(self) -> None:
        """A malformed pair cannot be silently truncated."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: url_includes\n      derivation_type: static\n"
            "      expression:\n        value: [[a, b, c]]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.value\[0\] must be a \[route, include\] pair of strings",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_direct_url_default_must_be_pairs(self) -> None:
        """A known default that cannot be a URL pair fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    routes:\n      type: list\n      default: [users/]\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: url_includes\n      derivation_type: direct\n"
            "      expression:\n        option: routes\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.option default\[0\] must be a \[route, include\] pair of strings",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_values_items_must_be_strings(self) -> None:
        """A null computed value cannot become the app label 'None'."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: computed\n"
            "      expression:\n        values: [null]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.values\[0\] must be a string",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_template_must_not_be_empty(self) -> None:
        """An empty template cannot silently project the default."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      derivation_type: computed\n"
            '      expression:\n        template: ""\n'
        )
        with pytest.raises(
            ManifestError,
            match="must be a non-empty template",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_expression_unknown_key_is_refused(self) -> None:
        """An unconsumed expression key cannot be ignored."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: conditional\n"
            "      source_options: [mode]\n"
            "      expression:\n"
            "        branches: {x: [y]}\n        default: [fallback_app]\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression declares unknown key 'default'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_values_must_not_be_empty(self) -> None:
        """A computed projection with no template cannot load inert."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  wiring_projections:\n"
            "    - wiring_field: apps\n      derivation_type: computed\n"
            "      expression:\n        values: []\n"
        )
        with pytest.raises(
            ManifestError,
            match=r"expression\.values must be a non-empty list",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_source_options_are_conditional_only(self) -> None:
        """Source metadata a projection does not execute cannot load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      source_options: [mode]\n"
            "      derivation_type: direct\n"
            "      expression:\n        option: mode\n"
        )
        with pytest.raises(
            ManifestError,
            match="source_options is only valid for a conditional projection",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_computed_template_placeholder_is_restricted(self) -> None:
        """Attribute access in a template would crash, so it fails the load."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    tags:\n      type: string\n      default: ''\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  derived_settings:\n"
            "    - setting_key: X\n      derivation_type: computed\n"
            '      expression:\n        template: "{tags.not_a_property}"\n'
        )
        with pytest.raises(
            ManifestError,
            match="placeholder 'tags.not_a_property' must be a plain option name",
        ):
            load_manifest(yaml_content, "mymod")

    def test_derivation_selector_with_list_normalization_is_refused(self) -> None:
        """A selector whose rule can yield a list cannot key a branch."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "config:\n  immutable:\n"
            "    mode:\n      type: string\n      default: go\n"
            "      description: A description\n      validation: {}\n"
            "derivation:\n  option_derivations:\n    mode:\n"
            "      normalization_rules:\n"
            "        - source_key: mode\n          target_key: mode\n"
            "          rule_type: choice_map\n          mapping:\n"
            "            go: [oops]\n"
            "  wiring_projections:\n"
            "    - wiring_field: apps\n      source_options: [mode]\n"
            "      derivation_type: conditional\n"
            "      expression:\n        branches: {x: [y]}\n"
        )
        with pytest.raises(
            ManifestError,
            match="cannot select 'mode'",
        ):
            load_manifest(yaml_content, "mymod")

    def test_option_derivations_empty_when_absent(self) -> None:
        """option_derivations defaults to empty dict when the derivation section
        does not contain it."""
        yaml_content = """
name: auth
version: '1.0.0'
derivation:
  wiring_projections:
    - wiring_field: apps
      derivation_type: static
      expression:
        value: [my_app]
"""
        manifest = load_manifest(yaml_content, "auth")
        assert manifest.option_derivations == {}

    def test_option_derivations_not_mapping_raises(self) -> None:
        """option_derivations that is not a mapping raises ManifestError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations: not_a_mapping\n"
        )
        with pytest.raises(ManifestError, match="option_derivations"):
            load_manifest(yaml_content, "mymod")

    def test_option_derivation_entry_not_mapping_raises(self) -> None:
        """An individual option_derivation entry that is not a mapping raises."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\n"
            "derivation:\n  option_derivations:\n    enabled: not_a_mapping\n"
        )
        with pytest.raises(ManifestError, match="option_derivations.enabled"):
            load_manifest(yaml_content, "mymod")


# ---------------------------------------------------------------------------
# Contract-vintage section parsing
# ---------------------------------------------------------------------------


class TestLoadManifestContractVintage:
    """Tests for the contract_vintage section in load_manifest.

    The section itself is optional; a declared section must carry a
    non-empty ``id``, so the refusal control here is a manifest that
    declares a vintage without one.
    """

    def test_no_contract_vintage_section(self) -> None:
        """Manifests without a contract_vintage section produce None."""
        yaml_content = "name: mymod\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is None

    def test_contract_vintage_with_minimum_only(self) -> None:
        """A contract_vintage section with an id and just minimum is parsed."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.87.0"
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.id == "sample-step"
        assert manifest.contract_vintage.minimum == "0.87.0"
        assert manifest.contract_vintage.manual_adoption_steps == []

    def test_contract_vintage_with_steps(self) -> None:
        """A contract_vintage section with manual_adoption_steps is parsed."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.87.0"
  manual_adoption_steps:
    - "Step one: do this"
    - "Step two: do that"
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.minimum == "0.87.0"
        assert len(manifest.contract_vintage.manual_adoption_steps) == 2
        assert manifest.contract_vintage.manual_adoption_steps[0] == "Step one: do this"
        assert manifest.contract_vintage.manual_adoption_steps[1] == "Step two: do that"

    def test_contract_vintage_step_resolves_core_tokens(self) -> None:
        """A declared adoption token reads the one core constant at load.

        The manifest references the value instead of holding a copy, so the
        loaded steps — and every consumer that displays them — carry the
        authored constant without a parity check between copies.
        """
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.89.0"
  manual_adoption_steps:
    - "Recreate the endpoint at API version {stripe_api_version}."
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.manual_adoption_steps == [
            f"Recreate the endpoint at API version {STRIPE_API_VERSION}."
        ]

    def test_contract_vintage_step_keeps_unrelated_braces(self) -> None:
        """Only declared tokens are substituted; other braces pass through."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.89.0"
  manual_adoption_steps:
    - 'Answer {"error": {"code": "x"}} with {unknown_token} unchanged.'
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.manual_adoption_steps == [
            'Answer {"error": {"code": "x"}} with {unknown_token} unchanged.'
        ]

    def test_contract_vintage_with_id(self) -> None:
        """The step id is parsed for exact adoption tracking."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.89.0"
  manual_adoption_steps:
    - "Step one"
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.id == "sample-step"

    def test_contract_vintage_without_id_raises(self) -> None:
        """A declared vintage without an id fails closed (control manifest).

        The id is the step's identity in the one adopted-step namespace, so
        an id-less vintage would leave the step untrackable; the loader
        refuses it instead of silently loading an adoption-less step.
        """
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "0.87.0"
  manual_adoption_steps:
    - "Step one: do this"
"""
        with pytest.raises(ManifestError, match="contract_vintage.id"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_tolerant_mode_loads_a_pre_id_copy(self) -> None:
        """The embedded-copy opt-out loads a vintage that predates the id."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "0.87.0"
  manual_adoption_steps:
    - "Step one: do this"
"""
        manifest = load_manifest(yaml_content, "mymod", require_vintage_id=False)
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.id is None
        assert manifest.contract_vintage.minimum == "0.87.0"

    def test_contract_vintage_tolerant_mode_still_refuses_an_empty_id(self) -> None:
        """A present-but-empty id is malformed even for a historical copy."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: ""
  minimum: "0.87.0"
"""
        with pytest.raises(ManifestError, match="contract_vintage.id"):
            load_manifest(yaml_content, "mymod", require_vintage_id=False)

    def test_contract_vintage_tolerant_mode_still_refuses_a_null_id(self) -> None:
        """A present-but-null id is malformed even for a historical copy.

        Only an absent ``id`` key can be a pre-id copy; an ``id:`` key the
        author left null is a malformed declaration, so the tolerant read
        refuses it exactly as the strict one does.
        """
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id:
  minimum: "0.87.0"
"""
        with pytest.raises(ManifestError, match="contract_vintage.id"):
            load_manifest(yaml_content, "mymod", require_vintage_id=False)

    def test_get_manifest_for_module_tolerates_a_pre_id_embedded_vintage(
        self, tmp_path: Path
    ) -> None:
        """An embedded historical copy without an id still loads.

        A project installed before the id requirement must stay readable
        for status and upgrade, so the embedded reader opts out of the
        authored-manifest id requirement.
        """
        module_dir = tmp_path / "modules" / "backups"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            "name: backups\n"
            "version: '0.88.0'\n"
            "contract_vintage:\n"
            "  minimum: '0.87.0'\n"
            "  manual_adoption_steps:\n"
            "    - 'Update the Dockerfile and CI tooling'\n"
        )

        manifest = get_manifest_for_module(tmp_path, "backups", strict=True)

        assert manifest is not None
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.id is None
        assert manifest.contract_vintage.minimum == "0.87.0"

    def test_contract_vintage_empty_id_raises(self) -> None:
        """An empty step id fails closed instead of tracking nothing."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: ""
  minimum: "0.89.0"
"""
        with pytest.raises(ManifestError, match="contract_vintage.id"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_not_mapping_raises(self) -> None:
        """contract_vintage that is not a mapping raises ManifestError."""
        yaml_content = (
            "name: mymod\nversion: '1.0.0'\ncontract_vintage: not_a_mapping\n"
        )
        with pytest.raises(ManifestError, match="contract_vintage"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_missing_minimum_raises(self) -> None:
        """contract_vintage without minimum raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  manual_adoption_steps: []
"""
        with pytest.raises(ManifestError, match="minimum"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_empty_minimum_raises(self) -> None:
        """contract_vintage with empty minimum raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: ""
"""
        with pytest.raises(ManifestError, match="minimum"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_steps_not_list_raises(self) -> None:
        """contract_vintage with non-list manual_adoption_steps raises."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "0.87.0"
  manual_adoption_steps: not_a_list
"""
        with pytest.raises(ManifestError, match="manual_adoption_steps"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_step_not_string_raises(self) -> None:
        """A manual_adoption_step that is not a string raises."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "0.87.0"
  manual_adoption_steps:
    - 123
"""
        with pytest.raises(ManifestError, match="manual_adoption_steps"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_does_not_break_backward_compat(self) -> None:
        """A manifest without contract_vintage loads cleanly."""
        yaml_content = "name: auth\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "auth")
        assert manifest.contract_vintage is None
        assert manifest.name == "auth"
        assert manifest.version == "1.0.0"

    def test_contract_vintage_malformed_minimum_raises(self) -> None:
        """contract_vintage with unparseable minimum raises ManifestError
        (fail closed instead of silently producing (0,))."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "abc"
"""
        with pytest.raises(ManifestError, match="dotted-numeric"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_malformed_minimum_partial_raises(self) -> None:
        """Partially numeric minimum like '1.2.three' raises ManifestError."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  minimum: "1.2.three"
"""
        with pytest.raises(ManifestError, match="dotted-numeric"):
            load_manifest(yaml_content, "mymod")

    def test_contract_vintage_minimum_with_prerelease(self) -> None:
        """Pre-release suffix on minimum is valid (stripped before parse)."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0.87.0-alpha"
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.minimum == "0.87.0-alpha"

    def test_contract_vintage_minimum_single_component(self) -> None:
        """A single-component minimum like '0' is accepted (valid version)."""
        yaml_content = """
name: mymod
version: '1.0.0'
contract_vintage:
  id: sample-step
  minimum: "0"
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.minimum == "0"


class TestLoadManifestRetiredOptions:
    """Tests for the optional retired_options section in load_manifest."""

    def test_no_retired_options_section(self) -> None:
        """Manifests without a retired_options section produce an empty mapping."""
        yaml_content = "name: mymod\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.retired_options == {}

    def test_retired_options_are_parsed_with_their_messages(self) -> None:
        """Each retired key maps to the removal message that must refuse it."""
        yaml_content = """
name: mymod
version: '1.0.0'
retired_options:
  default_pipeline_stages: >-
    Legacy config key 'default_pipeline_stages' is no longer supported.
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.retired_options == {
            "default_pipeline_stages": (
                "Legacy config key 'default_pipeline_stages' is no longer supported."
            )
        }

    def test_retired_options_must_be_a_mapping(self) -> None:
        yaml_content = """
name: mymod
version: '1.0.0'
retired_options:
  - default_pipeline_stages
"""
        with pytest.raises(ManifestError, match="must be a mapping"):
            load_manifest(yaml_content, "mymod")

    def test_retired_option_message_must_be_non_empty(self) -> None:
        yaml_content = """
name: mymod
version: '1.0.0'
retired_options:
  default_pipeline_stages: ""
"""
        with pytest.raises(ManifestError, match="non-empty removal message"):
            load_manifest(yaml_content, "mymod")

    def test_retired_option_cannot_also_be_declared(self) -> None:
        """A key is either live or retired, never both."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    deals_per_page:
      type: integer
      default: 25
      django_setting: DEALS_PER_PAGE
      description: Deals per page
      validation: {}
  immutable: {}
retired_options:
  deals_per_page: Legacy key
"""
        with pytest.raises(ManifestError, match="also a declared option"):
            load_manifest(yaml_content, "mymod")


class TestLoadManifestRetiredSettings:
    """Tests for the optional retired_settings section in load_manifest."""

    def test_no_retired_settings_section(self) -> None:
        """Manifests without a retired_settings section produce an empty mapping."""
        yaml_content = "name: mymod\nversion: '1.0.0'\n"
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.retired_settings == {}

    def test_retired_settings_are_parsed_with_their_messages(self) -> None:
        """Each retired name maps to the replacement message that must refuse it."""
        yaml_content = """
name: mymod
version: '1.0.0'
retired_settings:
  DEALS_PER_PAGE: >-
    Legacy setting 'DEALS_PER_PAGE' is no longer supported. Use
    'QUICKSCALE_MOD_DEALS_PER_PAGE' instead.
"""
        manifest = load_manifest(yaml_content, "mymod")
        assert manifest.retired_settings == {
            "DEALS_PER_PAGE": (
                "Legacy setting 'DEALS_PER_PAGE' is no longer supported. Use "
                "'QUICKSCALE_MOD_DEALS_PER_PAGE' instead."
            )
        }

    def test_retired_settings_must_be_a_mapping(self) -> None:
        yaml_content = """
name: mymod
version: '1.0.0'
retired_settings:
  - DEALS_PER_PAGE
"""
        with pytest.raises(ManifestError, match="must be a mapping"):
            load_manifest(yaml_content, "mymod")

    def test_retired_setting_name_must_be_non_empty(self) -> None:
        yaml_content = """
name: mymod
version: '1.0.0'
retired_settings:
  "": Legacy setting
"""
        with pytest.raises(ManifestError, match="non-empty setting names"):
            load_manifest(yaml_content, "mymod")

    def test_retired_setting_message_must_be_non_empty(self) -> None:
        yaml_content = """
name: mymod
version: '1.0.0'
retired_settings:
  DEALS_PER_PAGE: ""
"""
        with pytest.raises(ManifestError, match="non-empty replacement message"):
            load_manifest(yaml_content, "mymod")

    def test_retired_setting_cannot_also_be_live(self) -> None:
        """A name is either a live setting or retired, never both."""
        yaml_content = """
name: mymod
version: '1.0.0'
config:
  mutable:
    deals_per_page:
      type: integer
      default: 25
      django_setting: DEALS_PER_PAGE
      description: Deals per page
      validation: {}
  immutable: {}
retired_settings:
  DEALS_PER_PAGE: Legacy setting
"""
        with pytest.raises(ManifestError, match="also a declared Django setting"):
            load_manifest(yaml_content, "mymod")


class TestLoadProjectContractVintage:
    """Tests for the packaged generated-project contract declaration."""

    def test_packaged_declaration_loads(self) -> None:
        """The shipped declaration parses with its template contract steps."""
        declaration = load_project_contract_vintage()
        step_ids = [step.id for step in declaration.steps]

        assert step_ids[:4] == [
            "sa192-shared-design",
            "sa200-proxy-trust",
            "sa201-throttling",
            "sa206-runtime-settings-facade",
        ]
        assert all(
            step.minimum in {"0.89.0", "0.90.0", "0.91.0"} for step in declaration.steps
        )
        assert {step.id: step for step in declaration.steps}[
            "sa365-tailwind4-theme"
        ].minimum == "0.90.0"
        assert all(step.title for step in declaration.steps)
        assert all(step.manual_adoption_steps for step in declaration.steps)
        assert all(
            step.step_class
            in {"managed", "region", "manual", "package", "informational"}
            for step in declaration.steps
        )
        by_id = {step.id: step.step_class for step in declaration.steps}
        assert by_id["sa192-shared-design"] == "manual"
        assert by_id["sa276-managed-seam-types"] == "managed"
        assert by_id["release-2026-10-29-action-pins"] == "informational"
        assert by_id["sa334a-request-only-shell-routes"] == "package"
        assert by_id["sa334b-read-only-admin-union"] == "package"
        assert by_id["sa339a-operator-read-scope-capability"] == "package"
        assert by_id["sa339b2-purge-writer-binding"] == "package"
        assert by_id["sa339b-durable-purge-record-surface"] == "package"
        assert by_id["sa339b1-purge-authority-port"] == "package"
        assert by_id["sa339c1-restore-purge-preflight"] == "package"
        assert by_id["sa436-purge-history-table"] == "package"
        assert by_id["sa437-in-place-restore-purge-history"] == "package"
        package_minimums = {
            step.id: step.package_minimum
            for step in declaration.steps
            if step.step_class == "package"
        }
        assert package_minimums == {
            "sa334a-request-only-shell-routes": "0.90.0",
            "sa334b-read-only-admin-union": "0.90.0",
            "sa339a-operator-read-scope-capability": "0.90.0",
            "sa339b2-purge-writer-binding": "0.90.0",
            "sa339b-durable-purge-record-surface": "0.90.0",
            "sa339b1-purge-authority-port": "0.90.0",
            "sa339c1-restore-purge-preflight": "0.90.0",
            "sa373b-scheduled-enabled-setting-v2": "0.90.0",
            "sa380a-seo-context-builder": "0.90.0",
            "sa404-extension-helper": "0.90.0",
            "sa408-lifecycle-lease": "0.90.0",
            "sa436-purge-history-table": "0.90.0",
            "sa437-in-place-restore-purge-history": "0.90.0",
            "sa439-purge-consumer-declaration": "0.90.0",
            "sa453-restore-lock-release-completion": "0.90.0",
            "sa454-retired-env-guard-v2": "0.90.0",
            "sa465-stable-collection-ordering": "0.90.0",
            "sa470-restore-replay-marker-reconciliation": "0.90.0",
            "sa473-restore-retry-supersede": "0.90.0",
            "sa484-runtime-privilege-owner": "0.90.0",
            "django-free-log-redaction-policy": "0.90.0",
            "core-restore-diagnostic-withholding": "0.90.0",
            "dr-primitives-defining-module": "0.90.0",
            "quality-refactor-core-runtime": "0.90.0",
            "runtime-request-redaction-merge": "0.90.0",
            "sa482-lease-only-restore": "0.91.0",
            "console-backend-skips-error-mail": "0.90.0",
            "runtime-logging-redaction-split": "0.90.0",
            "non-tenant-paths-capability": "0.91.0",
        }

    def test_packaged_declaration_reissues_only_live_step_ids(self) -> None:
        """A fresh project records the reissued ids, never the superseded ones."""
        reissued = {
            "sa153e3-public-page-prerender-reverted",
            "sa219-discovery-seam-producer",
            "sa219-foundation-enabled-flags",
            "sa219-module-enabled-flags",
            "sa219-orgs-mode-setting",
            "sa223-billing-url-mount",
            "sa223-crm-forms-url-mount",
            "sa223-orgs-url-mount",
            "sa223-theme-error-shape",
            "sa223-theme-error-shape-forms",
            "sa223-theme-error-shape-social",
            "sa226-org-role-back-offices",
            "sa235-module-shell-routes",
            "sa258-runtime-seam-tag",
            "sa261-seam-module-api-paths",
            "sa274-crm-theme-stats",
            "sa276-theme-seam-consumers",
            "sa289-theme-one-error-parser",
            "sa289-theme-request-client-and-seam-paths",
            "sa320-managed-module-hooks",
            "sa320b-theme-module-contracts",
            "sa333-react-theme-advisories",
            "sa348c-session-backed-org-selection",
            "sa349-org-list-pagination",
            "sa353-blank-optional-form-fields",
            "sa373-module-qs-settings",
            "sa373c-orgs-mode-setting",
            "sa373c-sa372a-merged-theme-settings",
            "sa378b-htmx-middleware",
            "sa382c-generated-widget-runtime-and-listings-checks",
            "sa388-ui-kit-lockstep",
            "sa390-sa391b-merge-integration",
            "sa391b-island-convention",
            "sa392b-dark-mode-shell",
        }
        reissued_under_new_ids = {
            "sa318-generated-tenant-isolation-lane": "sa486-tenant-isolation-lane-v3",
            "sa372a-env-var-rename": "sa486-env-var-rename-v3",
            "sa372a-sa373-merged-env-names": "sa486-merged-env-names-v3",
            "sa485-runtime-database-selection": "sa486-runtime-database-selection-v3",
        }
        retired_ids = {"sa486-runtime-database-selection-v2"}
        reissued_again = {
            "sa377b-strict-csp-report-only",
            "sa377b-strict-csp-report-only-v2",
            "sa379c-generated-shell-failure-detection",
            "sa379c-generated-shell-failure-detection-v2",
        }
        step_ids = {step.id for step in load_project_contract_vintage().steps}

        assert reissued.isdisjoint(step_ids)
        assert {f"{step_id}-v2" for step_id in reissued} <= step_ids
        for superseded, current in reissued_under_new_ids.items():
            assert superseded not in step_ids
            assert current in step_ids
        assert retired_ids.isdisjoint(step_ids)
        assert reissued_again.isdisjoint(step_ids)
        assert {
            "sa377b-strict-csp-report-only-v3",
            "sa379c-generated-shell-failure-detection-v3",
        } <= step_ids

    def test_packaged_declaration_carries_the_railway_service_settings(self) -> None:
        """The contract is the deploy's one source of the Railway settings."""
        declaration = load_project_contract_vintage()

        assert declaration.railway is not None
        assert declaration.railway.api_input() == {
            "startCommand": "./start.sh",
            "preDeployCommand": ["./predeploy.sh"],
            "healthcheckPath": "/ready/",
            "healthcheckTimeout": 100,
            "restartPolicyType": "ON_FAILURE",
            "restartPolicyMaxRetries": 10,
        }
        step_ids = {step.id for step in declaration.steps}
        assert "sa596-railway-service-settings" in step_ids
        assert "sa321-production-deploy-contract" not in step_ids

    def _railway_declaration(self, railway_body: str) -> str:
        return (
            "steps:\n"
            "  - id: sample-step\n"
            "    class: informational\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            f"{railway_body}"
        )

    @pytest.mark.parametrize(
        ("railway_body", "match"),
        [
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: 10\n",
                None,
            ),
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: 10\n"
                "  unexpected: true\n",
                "unknown key",
            ),
            (
                "railway:\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: 10\n",
                "missing required key",
            ),
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: []\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: 10\n",
                "non-empty list",
            ),
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 0\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: 10\n",
                "positive integer",
            ),
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: SOMETIMES\n"
                "  restartPolicyMaxRetries: 10\n",
                "must be one of",
            ),
            (
                "railway:\n"
                "  startCommand: ./start.sh\n"
                "  preDeployCommand: [./predeploy.sh]\n"
                "  healthcheckPath: /ready/\n"
                "  healthcheckTimeout: 100\n"
                "  restartPolicyType: ON_FAILURE\n"
                "  restartPolicyMaxRetries: -1\n",
                "non-negative integer",
            ),
        ],
    )
    def test_railway_service_settings_are_typed(
        self, tmp_path: Path, railway_body: str, match: str | None
    ) -> None:
        """A valid block parses; a malformed one fails closed."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            self._railway_declaration(railway_body), encoding="utf-8"
        )

        if match is None:
            declaration = load_project_contract_vintage(declaration_path)
            assert declaration.railway is not None
            assert declaration.railway.pre_deploy_command == ("./predeploy.sh",)
            return
        with pytest.raises(ManifestError, match=match):
            load_project_contract_vintage(declaration_path)

    def test_missing_declaration_raises(self, tmp_path: Path) -> None:
        """A missing declaration file fails hard."""
        with pytest.raises(ManifestError, match="Unable to read"):
            load_project_contract_vintage(tmp_path / "missing.yml")

    @pytest.mark.parametrize(
        ("body", "match"),
        [
            ("steps: []\n", "non-empty list"),
            ("steps: not_a_list\n", "non-empty list"),
            ("steps:\n  - id: sample-step\n    minimum: '0.89.0'\n", "title"),
            (
                "steps:\n  - id: sample-step\n    minimum: '0.89.0'\n    title: t\n",
                "adoption_steps",
            ),
            (
                "steps:\n  - id: sample-step\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: []\n",
                "adoption_steps",
            ),
            (
                "steps:\n  - id: ''\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "id",
            ),
            (
                "steps:\n  - id: sample-step\n    minimum: abc\n"
                "    title: t\n    adoption_steps: [s]\n",
                "dotted-numeric",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n"
                "  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n",
                "duplicates",
            ),
            (
                "steps:\n  - id: sample-step\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [1]\n",
                "must be a non-empty string",
            ),
            (
                "steps:\n  - id: sample-step\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "class",
            ),
            (
                "steps:\n  - id: sample-step\n    class: bogus\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "class",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check: text\n",
                "content_check",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      contains: x\n",
                "content_check.path",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n      sha256: z\n",
                "exactly one",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n",
                "exactly one",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      sha256: not-a-digest\n",
                "64-character",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "content_check.*required for a manual step",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n"
                "      requires_modules: orgs\n",
                "requires_modules",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n"
                "      logging_handlers_require_filter: ''\n",
                "non-empty string",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets: []\n",
                "non-empty list",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n"
                "      targets:\n        - path: z\n          contains: w\n",
                "not both",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets:\n        - contains: y\n",
                r"targets\[0\]\.path",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets:\n"
                "        - path: x\n          contains: y\n          optional: 'yes'\n",
                "optional",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets:\n"
                "        - path: x\n          contains: y\n          sha256: z\n",
                "exactly one",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      yaml_path: a.b\n",
                "together",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets:\n"
                "        - path: x\n          contains: y\n"
                "          yaml_path: a.b\n          yaml_equals: c\n",
                "exactly one",
            ),
            (
                "steps:\n  - id: sample-step\n    class: manual\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      targets:\n"
                "        - path: x\n          yaml_path: a..b\n"
                "          yaml_equals: c\n",
                "dot-separated",
            ),
            (
                "steps:\n  - id: sample-step\n    class: package\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "package_minimum",
            ),
            (
                "steps:\n  - id: sample-step\n    class: package\n"
                "    package_minimum: not-a-version\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "dotted-numeric",
            ),
            (
                "steps:\n  - id: sample-step\n    class: package\n    package_minimum: '0.90.0'\n"
                "    minimum: '0.89.0'\n    title: t\n    adoption_steps: [s]\n"
                "    content_check:\n      path: x\n      contains: y\n",
                "not valid for a package step",
            ),
            (
                "steps:\n  - id: sample-step\n    class: informational\n"
                "    package_minimum: '0.90.0'\n    minimum: '0.89.0'\n"
                "    title: t\n    adoption_steps: [s]\n",
                "only valid for a package step",
            ),
        ],
    )
    def test_malformed_declaration_fails_closed(
        self, tmp_path: Path, body: str, match: str
    ) -> None:
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(body, encoding="utf-8")

        with pytest.raises(ManifestError, match=match):
            load_project_contract_vintage(declaration_path)

    def test_manual_step_content_check_parses(self, tmp_path: Path) -> None:
        """A manual step's content/hash check round-trips from the declaration."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      path: '<package>/settings/base.py'\n"
            "      contains: REST_FRAMEWORK\n"
            "      requires_modules: [orgs]\n",
            encoding="utf-8",
        )

        declaration = load_project_contract_vintage(declaration_path)

        step = declaration.steps[0]
        assert step.step_class == "manual"
        assert step.content_check is not None
        assert len(step.content_check.targets) == 1
        target = step.content_check.targets[0]
        assert target.path == "<package>/settings/base.py"
        assert target.contains == "REST_FRAMEWORK"
        assert target.sha256 is None
        assert target.logging_handlers_require_filter is None
        assert step.content_check.requires_modules == ("orgs",)

    def test_contains_any_content_check_parses(self, tmp_path: Path) -> None:
        """Alternatives round-trip as one target's accepted forms."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      path: 'Dockerfile'\n"
            "      contains_any: ['whole-output copy', 'hand-added copy']\n",
            encoding="utf-8",
        )

        step = load_project_contract_vintage(declaration_path).steps[0]

        assert step.content_check is not None
        target = step.content_check.targets[0]
        assert target.contains is None
        assert target.contains_any == ("whole-output copy", "hand-added copy")

    def test_contains_any_rejects_an_empty_alternative_list(
        self, tmp_path: Path
    ) -> None:
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      path: 'Dockerfile'\n"
            "      contains_any: []\n",
            encoding="utf-8",
        )

        with pytest.raises(ManifestError, match=r"content_check\.contains_any"):
            load_project_contract_vintage(declaration_path)

    def test_contains_any_rejects_a_second_mode(self, tmp_path: Path) -> None:
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      path: 'Dockerfile'\n"
            "      contains: whole-output copy\n"
            "      contains_any: ['hand-added copy']\n",
            encoding="utf-8",
        )

        with pytest.raises(ManifestError, match="exactly one of"):
            load_project_contract_vintage(declaration_path)

    def test_logging_handler_content_check_parses(self, tmp_path: Path) -> None:
        """A target may require one filter on every LOGGING handler."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      targets:\n"
            "        - path: '{package}/settings/production.py'\n"
            "          logging_handlers_require_filter: redaction\n",
            encoding="utf-8",
        )

        check = load_project_contract_vintage(declaration_path).steps[0].content_check
        assert check is not None
        target = check.targets[0]

        assert target.path == "{package}/settings/production.py"
        assert target.contains is None
        assert target.sha256 is None
        assert target.logging_handlers_require_filter == "redaction"

    def test_yaml_value_content_check_parses(self, tmp_path: Path) -> None:
        """A target may assert one string value at a YAML mapping path."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      targets:\n"
            "        - path: docker-compose.yml\n"
            "          yaml_path: services.backend.user\n"
            "          yaml_equals: '${DOCKER_UID:-1000}:${DOCKER_GID:-1000}'\n",
            encoding="utf-8",
        )

        check = load_project_contract_vintage(declaration_path).steps[0].content_check
        assert check is not None
        target = check.targets[0]

        assert target.yaml_path == "services.backend.user"
        assert target.yaml_equals == "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"
        assert target.contains is None
        assert target.sha256 is None

    def test_package_step_parses_its_core_release(self, tmp_path: Path) -> None:
        """A package-only step declares the core release that carries it."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: package\n"
            "    package_minimum: '0.90.0'\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n",
            encoding="utf-8",
        )

        step = load_project_contract_vintage(declaration_path).steps[0]

        assert step.step_class == "package"
        assert step.package_minimum == "0.90.0"
        assert step.content_check is None

    def test_multi_target_content_check_parses(self, tmp_path: Path) -> None:
        """A check may declare one target per file a lane spans."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    class: manual\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "    content_check:\n"
            "      requires_modules: [orgs]\n"
            "      targets:\n"
            "        - path: tests/conftest.py\n"
            "          contains: TENANT_ISOLATION\n"
            "        - path: '{package}/settings/production.py'\n"
            "          contains: allow_bypass_rls\n",
            encoding="utf-8",
        )

        declaration = load_project_contract_vintage(declaration_path)

        check = declaration.steps[0].content_check
        assert check is not None
        assert [target.path for target in check.targets] == [
            "tests/conftest.py",
            "{package}/settings/production.py",
        ]
        assert [target.contains for target in check.targets] == [
            "TENANT_ISOLATION",
            "allow_bypass_rls",
        ]
        assert check.requires_modules == ("orgs",)


def test_project_contract_new_behavior_modes_parse(tmp_path: Path) -> None:
    """Python AST, TOML dependency and manifest dependency targets parse."""
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        "steps:\n"
        "  - id: sample-behavior\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    title: t\n"
        "    adoption_steps: [s]\n"
        "    content_check:\n"
        "      targets:\n"
        "        - path: '{package}/settings/base.py'\n"
        "          python_ast_contains: |\n"
        "            INSTALLED_APPS = [*KIT_APPS]\n"
        "        - path: pyproject.toml\n"
        "          toml_dependency: quickscale-ui\n"
        "        - path: modules/auth/module.yml\n"
        "          manifest_dependency: quickscale-ui\n"
        "        - path: pyproject.toml\n"
        "          toml_lockstep_dependency: quickscale-ui\n",
        encoding="utf-8",
    )

    check = load_project_contract_vintage(declaration_path).steps[0].content_check
    assert check is not None
    assert check.targets[0].python_ast_contains == "INSTALLED_APPS = [*KIT_APPS]\n"
    assert check.targets[1].toml_dependency == "quickscale-ui"
    assert check.targets[2].manifest_dependency == "quickscale-ui"
    assert check.targets[3].toml_lockstep_dependency == "quickscale-ui"


@pytest.mark.parametrize(
    ("mode_line", "match"),
    [
        ("python_ast_contains: 'def broken('", "valid Python"),
        ("python_ast_contains: ''", "non-empty"),
        ("toml_dependency: ''", "non-empty"),
        ("toml_lockstep_dependency: ''", "non-empty"),
        ("manifest_dependency: ''", "non-empty"),
    ],
)
def test_project_contract_new_behavior_mode_malformed_fails_closed(
    tmp_path: Path, mode_line: str, match: str
) -> None:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        "steps:\n"
        "  - id: sample-behavior\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    title: t\n"
        "    adoption_steps: [s]\n"
        "    content_check:\n"
        "      path: pyproject.toml\n"
        f"      {mode_line}\n",
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match=match):
        load_project_contract_vintage(declaration_path)


def test_project_contract_new_behavior_mode_cannot_mix_with_contains(
    tmp_path: Path,
) -> None:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        "steps:\n"
        "  - id: sample-behavior\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    title: t\n"
        "    adoption_steps: [s]\n"
        "    content_check:\n"
        "      path: pyproject.toml\n"
        "      contains: quickscale-ui\n"
        "      toml_dependency: quickscale-ui\n",
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="exactly one"):
        load_project_contract_vintage(declaration_path)


def test_project_contract_supersedes_parses(tmp_path: Path) -> None:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        "steps:\n"
        "  - id: old-step\n"
        "    class: manual\n"
        "    minimum: '0.90.0'\n"
        "    title: old\n"
        "    adoption_steps: [old]\n"
        "    content_check: {path: Makefile, contains: old}\n"
        "  - id: new-step\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    supersedes: [old-step]\n"
        "    title: new\n"
        "    adoption_steps: [new]\n"
        "    content_check: {path: Makefile, contains: new}\n",
        encoding="utf-8",
    )

    declaration = load_project_contract_vintage(declaration_path)
    by_id = {step.id: step for step in declaration.steps}
    assert by_id["old-step"].supersedes == ()
    assert by_id["new-step"].supersedes == ("old-step",)


def test_project_contract_rejects_supersession_cycles(tmp_path: Path) -> None:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(
        "steps:\n"
        "  - id: step-a\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    supersedes: [step-b]\n"
        "    title: a\n"
        "    adoption_steps: [a]\n"
        "    content_check: {path: Makefile, contains: a}\n"
        "  - id: step-b\n"
        "    class: manual\n"
        "    minimum: '0.91.0'\n"
        "    supersedes: [step-a]\n"
        "    title: b\n"
        "    adoption_steps: [b]\n"
        "    content_check: {path: Makefile, contains: b}\n",
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="supersession cycle"):
        load_project_contract_vintage(declaration_path)


@pytest.mark.parametrize(
    ("declaration_body", "match"),
    [
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n"
            "  - id: new-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    supersedes: [missing-step]\n"
            "    title: new\n"
            "    adoption_steps: [new]\n"
            "    content_check: {path: Makefile, contains: new}\n",
            "unknown step",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    supersedes: [old-step]\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n",
            "cannot supersede itself",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n"
            "  - id: new-a\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    supersedes: [old-step]\n"
            "    title: a\n"
            "    adoption_steps: [a]\n"
            "    content_check: {path: Makefile, contains: a}\n"
            "  - id: new-b\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    supersedes: [old-step]\n"
            "    title: b\n"
            "    adoption_steps: [b]\n"
            "    content_check: {path: Makefile, contains: b}\n",
            "superseded by both",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n"
            "  - id: new-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    supersedes: [old-step]\n"
            "    title: new\n"
            "    adoption_steps: [new]\n"
            "    content_check: {path: Makefile, contains: new}\n",
            "before its minimum",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    supersedes:\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n",
            "non-empty list",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    supersedes: []\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n",
            "non-empty list",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    supersedes: ['']\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n",
            "non-empty string",
        ),
        (
            "  - id: old-step\n"
            "    class: manual\n"
            "    minimum: '0.90.0'\n"
            "    title: old\n"
            "    adoption_steps: [old]\n"
            "    content_check: {path: Makefile, contains: old}\n"
            "  - id: new-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    supersedes: [old-step, old-step]\n"
            "    title: new\n"
            "    adoption_steps: [new]\n"
            "    content_check: {path: Makefile, contains: new}\n",
            "repeats",
        ),
    ],
)
def test_project_contract_malformed_supersession_fails_closed(
    tmp_path: Path, declaration_body: str, match: str
) -> None:
    declaration_path = tmp_path / "project_contract.yml"
    declaration_path.write_text(f"steps:\n{declaration_body}", encoding="utf-8")

    with pytest.raises(ManifestError, match=match):
        load_project_contract_vintage(declaration_path)


class TestLoadProjectContractVintageSplitLayout:
    """Dual-path controls: split release files load as today's steps.

    The shipped declaration loads through the split path (index plus
    ``contract_steps/<release>.yml`` files); a synthetic split layout
    regrouped from it must produce the identical ordered step list, and
    an inline twin must load identically too, with module entries exposed
    additively after the project steps.
    """

    def _write_split(
        self,
        tmp_path: Path,
        files: dict[str, str],
        *,
        index_body: str = "direct_upgrade_floor: '0.90.0'\n",
    ) -> Path:
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(index_body, encoding="utf-8")
        steps_dir = tmp_path / "contract_steps"
        steps_dir.mkdir()
        for release, body in files.items():
            (steps_dir / f"{release}.yml").write_text(body, encoding="utf-8")
        return declaration_path

    def _informational_step(
        self, step_id: str, *, order: int, minimum: str, extra: str = ""
    ) -> str:
        return (
            f"  - id: {step_id}\n"
            f"    order: {order}\n"
            "    class: informational\n"
            f"    minimum: '{minimum}'\n"
            f"    title: {step_id}\n"
            f"    adoption_steps: [{step_id}]\n"
            f"{extra}"
        )

    def test_shipped_declaration_carries_order_and_version_keys(self) -> None:
        """The shipped split declaration carries order and derives version keys."""
        declaration = load_project_contract_vintage()

        assert [step.order for step in declaration.steps] == list(
            range(len(declaration.steps))
        )
        assert all(
            step.version_key == f"{step.minimum}/{step.id}"
            for step in declaration.steps
        )
        by_id = {step.id: step for step in declaration.steps}
        chain = next(step for step in declaration.steps if len(step.supersedes) == 2)
        assert chain.supersedes_version_keys == tuple(
            f"{by_id[ref].minimum}/{ref}" for ref in chain.supersedes
        )
        assert declaration.module_vintages == ()

    def test_shipped_release_files_carry_the_loaded_order(self) -> None:
        """Each shipped step sits in its minimum's file at its loaded position."""
        declaration = load_project_contract_vintage()
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        raw_steps: list[dict] = []
        for release_file in sorted(releases_dir.glob("*.yml")):
            payload = yaml.safe_load(release_file.read_text(encoding="utf-8"))
            for step in payload["steps"]:
                assert step["minimum"] == release_file.stem
            raw_steps.extend(payload["steps"])

        raw_steps.sort(key=lambda step: step["order"])
        assert [step["order"] for step in raw_steps] == list(range(len(raw_steps)))
        assert [step["id"] for step in raw_steps] == [
            step.id for step in declaration.steps
        ]

    def test_shipped_steps_match_the_pre_move_digest(self) -> None:
        """The split shipped steps are the pre-move inline steps, in order.

        The digest was captured from the single-file declaration before the
        release-file move (ordered step bodies, ``order`` excluded); any
        body edit, addition, removal, or reorder of a shipped step breaks
        it and must be a deliberate, recorded change.
        """
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        raw_steps: list[dict] = []
        for release_file in sorted(releases_dir.glob("*.yml")):
            raw_steps.extend(
                yaml.safe_load(release_file.read_text(encoding="utf-8"))["steps"]
            )
        raw_steps.sort(key=lambda step: step["order"])
        for step in raw_steps:
            del step["order"]

        canonical = json.dumps(raw_steps, sort_keys=True, ensure_ascii=False)
        assert hashlib.sha256(canonical.encode()).hexdigest() == (
            "ff23cf895fa805c4506cf65972a7ccca150ab9e8f41106312df9553c5aa1a143"
        )

    def test_shipped_index_and_module_vintages_match_the_pre_move_digest(self) -> None:
        """Index metadata and manifest vintages are the pre-move baseline too.

        The pin covers the index (floor, ``railway``, the four ``*_since``
        boundaries) and the four module ``contract_vintage`` tuples exactly
        as they stood before the release-file move; an index-only mutation
        changes the digest and fails this control.
        """
        repo_root = Path(__file__).resolve().parents[2]
        index = yaml.safe_load(
            PROJECT_CONTRACT_DECLARATION_PATH.read_text(encoding="utf-8")
        )
        modules: dict[str, dict] = {}
        for name in ("backups", "social", "billing", "orgs"):
            vintage = yaml.safe_load(
                (repo_root / "quickscale_modules" / name / "module.yml").read_text(
                    encoding="utf-8"
                )
            )["contract_vintage"]
            modules[name] = {
                "id": vintage.get("id"),
                "minimum": vintage.get("minimum"),
                "manual_adoption_steps": vintage.get("manual_adoption_steps"),
            }

        def digest(payload: dict) -> str:
            canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            return hashlib.sha256(canonical.encode()).hexdigest()

        pinned = "8e8ac460b0cf6fa4c537f2289cf208bd2808d4ff5be1bee7e49872f8dc4dd92e"
        assert digest({"index": index, "modules": modules}) == pinned
        mutated = yaml.safe_load(yaml.safe_dump(index))
        mutated["direct_upgrade_floor"] = "0.91.0"
        assert digest({"index": mutated, "modules": modules}) != pinned

    def _write_shipped_split(
        self, tmp_path: Path, *, tamper_title: bool = False, swap_orders: bool = False
    ) -> Path:
        """Regroup the shipped declaration into synthetic release files."""
        shipped = yaml.safe_load(
            PROJECT_CONTRACT_DECLARATION_PATH.read_text(encoding="utf-8")
        )
        if "steps" in shipped:
            shipped_steps = shipped["steps"]
        else:
            shipped_steps = []
            releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
            for release_file in sorted(releases_dir.glob("*.yml")):
                shipped_steps.extend(
                    yaml.safe_load(release_file.read_text(encoding="utf-8"))["steps"]
                )
            shipped_steps.sort(key=lambda step: step["order"])
        index = {key: value for key, value in shipped.items() if key != "steps"}
        by_release: dict[str, list[dict]] = {}
        for position, step in enumerate(shipped_steps):
            order = (
                {85: 86, 86: 85}.get(position, position) if swap_orders else position
            )
            entry = {**step, "order": order}
            if tamper_title and position == 0:
                entry["title"] = f"{entry['title']} tampered"
            by_release.setdefault(str(step["minimum"]), []).append(entry)
        files = {
            release: yaml.safe_dump({"steps": entries}, sort_keys=False)
            for release, entries in by_release.items()
        }
        return self._write_split(
            tmp_path,
            files,
            index_body=yaml.safe_dump(index, sort_keys=False),
        )

    def test_split_layout_matches_the_shipped_declaration(self, tmp_path: Path) -> None:
        """Shipped steps regrouped by release load identically, index included."""
        shipped = load_project_contract_vintage()
        split = load_project_contract_vintage(self._write_shipped_split(tmp_path))

        assert split.steps == shipped.steps
        assert split.direct_upgrade_floor == shipped.direct_upgrade_floor
        assert split.railway == shipped.railway

    def test_split_layout_detects_a_tampered_shipped_step(self, tmp_path: Path) -> None:
        """A changed step body breaks shipped parity (the digest control)."""
        shipped = load_project_contract_vintage()
        split = load_project_contract_vintage(
            self._write_shipped_split(tmp_path, tamper_title=True)
        )

        assert split.steps != shipped.steps
        assert [step.id for step in split.steps] == [step.id for step in shipped.steps]

    def test_split_layout_detects_swapped_shipped_orders(self, tmp_path: Path) -> None:
        """Swapping two order values reorders the loaded list (the reorder control)."""
        shipped = load_project_contract_vintage()
        split = load_project_contract_vintage(
            self._write_shipped_split(tmp_path, swap_orders=True)
        )

        assert split.steps != shipped.steps
        assert [step.id for step in split.steps[85:87]] == [
            shipped.steps[86].id,
            shipped.steps[85].id,
        ]

    def test_split_layout_matches_its_inline_twin(self, tmp_path: Path) -> None:
        """Release-grouped storage loads in the inline layout's exact order."""
        gamma = (
            "    class: manual\n"
            "    supersedes: [alpha-step]\n"
            "    content_check: {path: Makefile, contains: g}\n"
        )
        split_path = self._write_split(
            tmp_path,
            {
                "0.87.0": (
                    "module_steps:\n"
                    "  - module: backups\n"
                    "    id: backups-vintage-step\n"
                    "    manual_adoption_steps: [do backups thing]\n"
                ),
                "0.89.0": (
                    "steps:\n"
                    + self._informational_step("alpha-step", order=0, minimum="0.89.0")
                ),
                "0.90.0": (
                    "steps:\n"
                    + self._informational_step("beta-step", order=2, minimum="0.90.0")
                    + "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: orgs-vintage-step\n"
                    "    minimum: '0.90.0'\n"
                    "    manual_adoption_steps: [do orgs thing]\n"
                ),
                "0.91.0": (
                    "steps:\n"
                    "  - id: gamma-step\n"
                    "    order: 1\n" + gamma + "    minimum: '0.91.0'\n"
                    "    title: gamma-step\n"
                    "    adoption_steps: [gamma-step]\n"
                ),
            },
        )
        inline_path = tmp_path / "inline" / "project_contract.yml"
        inline_path.parent.mkdir()
        inline_path.write_text(
            "direct_upgrade_floor: '0.90.0'\n"
            "steps:\n"
            + self._informational_step("alpha-step", order=0, minimum="0.89.0")
            + "  - id: gamma-step\n"
            "    class: manual\n"
            "    minimum: '0.91.0'\n"
            "    supersedes: [alpha-step]\n"
            "    title: gamma-step\n"
            "    adoption_steps: [gamma-step]\n"
            "    content_check: {path: Makefile, contains: g}\n"
            + self._informational_step("beta-step", order=2, minimum="0.90.0"),
            encoding="utf-8",
        )

        split = load_project_contract_vintage(split_path)
        inline = load_project_contract_vintage(inline_path)

        assert split.steps == inline.steps
        assert [step.id for step in split.steps] == [
            "alpha-step",
            "gamma-step",
            "beta-step",
        ]
        assert split.direct_upgrade_floor == inline.direct_upgrade_floor == "0.90.0"
        assert [
            (vintage.module, vintage.id, vintage.minimum, vintage.version_key)
            for vintage in split.module_vintages
        ] == [
            (
                "backups",
                "backups-vintage-step",
                "0.87.0",
                "0.87.0/backups/backups-vintage-step",
            ),
            (
                "orgs",
                "orgs-vintage-step",
                "0.90.0",
                "0.90.0/orgs/orgs-vintage-step",
            ),
        ]
        assert inline.module_vintages == ()

    def test_split_supersedes_resolves_version_key_and_alias(
        self, tmp_path: Path
    ) -> None:
        """Authored spellings stay; resolved keys follow the alias rules."""
        declaration_path = self._write_split(
            tmp_path,
            {
                "0.89.0": "steps:\n"
                + self._informational_step("alpha-step", order=0, minimum="0.89.0"),
                "0.90.0": "steps:\n"
                + self._informational_step("beta-step", order=1, minimum="0.90.0"),
                "0.91.0": "steps:\n"
                + self._informational_step(
                    "gamma-step",
                    order=2,
                    minimum="0.91.0",
                    extra="    supersedes: [alpha-step, '0.90.0/beta-step']\n",
                ),
            },
        )

        declaration = load_project_contract_vintage(declaration_path)

        gamma = {step.id: step for step in declaration.steps}["gamma-step"]
        assert gamma.supersedes == ("alpha-step", "0.90.0/beta-step")
        assert gamma.supersedes_version_keys == (
            "0.89.0/alpha-step",
            "0.90.0/beta-step",
        )

    @pytest.mark.parametrize(
        ("files", "match"),
        [
            (
                {
                    "0.90.0": "steps:\n"
                    "  - id: no-order-step\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                },
                "order.*required",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: true\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                },
                "non-negative integer",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                    "0.90.0": "steps:\n" + "  - id: beta-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                },
                "duplicates 0",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: same-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                    "0.90.0": "steps:\n" + "  - id: same-step\n"
                    "    order: 1\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                },
                "duplicates 'same-step'",
            ),
            (
                {
                    "0.90.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                },
                "must equal its release file release",
            ),
            (
                {
                    "0.90": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.90'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                },
                "canonical",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                    "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: orgs-vintage-step\n"
                    "    manual_adoption_steps: [x]\n",
                    "0.90.0": "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: orgs-vintage-step\n"
                    "    manual_adoption_steps: [y]\n",
                },
                "duplicates module vintage",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 1\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                    "0.91.0": "steps:\n" + "  - id: gamma-step\n"
                    "    order: 2\n"
                    "    class: informational\n"
                    "    minimum: '0.91.0'\n"
                    "    supersedes: [alpha-step, '0.89.0/alpha-step']\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                },
                "repeats",
            ),
            (
                {
                    "0.90.0": "steps:\n" + "  - id: orgs/boundary\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                    "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: boundary\n"
                    "    manual_adoption_steps: [x]\n"
                },
                "duplicate version key",
            ),
            (
                {
                    "0.90.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                    "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: sub/boundary\n"
                    "    manual_adoption_steps: [x]\n"
                    "  - module: orgs/sub\n"
                    "    id: boundary\n"
                    "    manual_adoption_steps: [y]\n"
                },
                "duplicate version key",
            ),
            (
                {
                    "0.89.0": "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: shared\n"
                    "    manual_adoption_steps: [x]\n",
                    "0.90.0": "steps:\n" + "  - id: shared\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.90.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n",
                },
                "duplicate legacy id",
            ),
            (
                {
                    "0.89.0": "steps:\n" + "  - id: alpha-step\n"
                    "    order: 0\n"
                    "    class: informational\n"
                    "    minimum: '0.89.0'\n"
                    "    title: t\n"
                    "    adoption_steps: [s]\n"
                    "module_steps:\n"
                    "  - module: orgs\n"
                    "    id: shared\n"
                    "    manual_adoption_steps: [x]\n",
                    "0.90.0": "module_steps:\n"
                    "  - module: billing\n"
                    "    id: shared\n"
                    "    manual_adoption_steps: [y]\n",
                },
                "duplicate legacy id",
            ),
        ],
    )
    def test_malformed_split_layout_fails_closed(
        self, tmp_path: Path, files: dict[str, str], match: str
    ) -> None:
        declaration_path = self._write_split(tmp_path, files)

        with pytest.raises(ManifestError, match=match):
            load_project_contract_vintage(declaration_path)

    def test_split_index_without_release_files_fails_closed(
        self, tmp_path: Path
    ) -> None:
        """An index with neither inline steps nor release files refuses."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "direct_upgrade_floor: '0.90.0'\n", encoding="utf-8"
        )

        with pytest.raises(ManifestError, match="contract_steps"):
            load_project_contract_vintage(declaration_path)

    def test_inline_layout_synthesizes_order_from_position(
        self, tmp_path: Path
    ) -> None:
        """Legacy parsing is unchanged: a stray authored order is inert."""
        declaration_path = tmp_path / "project_contract.yml"
        declaration_path.write_text(
            "steps:\n"
            "  - id: sample-step\n"
            "    order: 5\n"
            "    class: informational\n"
            "    minimum: '0.89.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n"
            "  - id: second-step\n"
            "    class: informational\n"
            "    minimum: '0.90.0'\n"
            "    title: t\n"
            "    adoption_steps: [s]\n",
            encoding="utf-8",
        )

        declaration = load_project_contract_vintage(declaration_path)

        assert [(step.id, step.order) for step in declaration.steps] == [
            ("sample-step", 0),
            ("second-step", 1),
        ]
        assert declaration.steps[0].version_key == "0.89.0/sample-step"
