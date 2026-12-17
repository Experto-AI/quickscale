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

    @staticmethod
    def _shipped_raw_steps() -> list[dict]:
        """Return every shipped release-file step in declared order."""
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        raw_steps: list[dict] = []
        for release_file in sorted(releases_dir.glob("*.yml")):
            raw_steps.extend(
                yaml.safe_load(release_file.read_text(encoding="utf-8"))["steps"]
            )
        raw_steps.sort(key=lambda step: step["order"])
        return raw_steps

    #: (order, body digest) of every step the release-file move relocated,
    #: keyed by the SHA-256 of its version key and captured from the
    #: pre-move single-file declaration. Hashing the keys keeps every step
    #: id literal out of this test file (the ticket-ID rule admits ids only
    #: in inventoried paths). Steps appended after the move are outside
    #: this map by design: the append-only declaration grows in its
    #: shipping release file without invalidating the proof that the moved
    #: steps are intact.
    _PRE_MOVE_STEPS: dict[str, tuple[int, str]] = {
        "b1edea0640be6c4f14e0ccb363dd437026e2a5e8576c9309f7b91a96fdb45391": (
            0,
            "1b3df25ce41ca6b8d68d3f75ef780720cb0ae0c52f6b02af66a0097c798a7481",
        ),
        "70eea7d743dd68c8fb15bb87ae50cfe018c0ac36c9fc1deda97e9f3c62034c06": (
            1,
            "b375eb8a3c2b33de380ea2643219924630b5f925461fb0d40176a235bf37196b",
        ),
        "3ba420091eb6fe4cc2c21617d6c7b09a0de8b12782e73350fd5453557fc52385": (
            2,
            "7c33f3b04fd6ed396d8144849cb6c517416be845ed986256d81fa51add7f1f84",
        ),
        "09c8d95c0f4c8c6d9202d5d1b280266249c720f214225137d16c72f333af683f": (
            3,
            "13334bbf069ef209de069430e56fd1e8edb208cba3f1c443d2b909822d0da370",
        ),
        "f2e6ae15e2913204743034bbd0fad77c6a4f7aacceb84be9f864c48a4a2f7b90": (
            4,
            "9dd74a6f7432d6b4c772399a4a20021cb72af95a2fa979cec297515f9d6cb0ef",
        ),
        "abfbfff92c45923f2e5b56b7f9f97e76cfd2c06af487929d81bc578559b25150": (
            5,
            "73f28d120fc647e1e8c1180c0175716ad491784c2b4c2d2a67ead0fce4d3103b",
        ),
        "32a870ed4d886be529b883df4f83e30992bc195f81a31226cc7de1c861a01717": (
            6,
            "4889ba86ebfdae7beba19e289821eb2895b85322754d1c295bb1bd1ab757c977",
        ),
        "53a3804a2ad34346102913fa7302cb78221570609771803a671b3d19b3d2fa1b": (
            7,
            "28cabcd9d5cc229f3fac1aa45d186ff3d9690d27f30f97ee1cb3c8802a9b35a3",
        ),
        "5957b5cbb29a4320c72529b04bdeeb705c5927416344f559fa521417a2b8d5ef": (
            8,
            "c75ff708bc343a3bfb2286654b44445e77ac811337b184a41fc61da0863b2b9e",
        ),
        "3733de56e0b55834daa3cc35e3593a1bd0cee597c26e9f856139a84fec21b8e0": (
            9,
            "baa36c30e24cad703c272b30e6f78f883e9362cf836e687f47b864f981c6b523",
        ),
        "b05ecf4cc1f15409cd523ae7144c5dcf1d768eeed63388c325308b5ecfa3784d": (
            10,
            "d019c777f2097a7b778d9feef8e2e2e4b80190d770f518627146e9bc297b3147",
        ),
        "4a48b13e8259cc64d327f8112f8336b5875cc922588d9267e45615a074dc2409": (
            11,
            "d411978d22553fe435096b71f7a0db997f1a64d0de1bfa8eb64343cbb7c62eef",
        ),
        "3c3d8d54a7bc1f81cda1f0d2bfe6d1dfdd0cd230523fb31141e35ee07a660a61": (
            12,
            "289eced6133818859e5f629e08415b549add576a008e4b9b91905057cd62d21f",
        ),
        "845c0bdd588f87d0641a164c98c1543c84507d4d74b359546ac56d19c80ead74": (
            13,
            "ee031259628758ff600c2fe0e505a6135fa82406babdd61888470cf45f932a06",
        ),
        "7de60179fc87442ab39219deea1b9b64cfe1d44cde3d1a8c3676d99cb0a9e49d": (
            14,
            "3b38516e3513467f0bcfa1b3752195ab31e023d663d15a5b9a66e158e881c084",
        ),
        "d092d3eb21ebc158dc69c9f5df0ae2ec35fb5e9bdd4d75c40593ca5605210138": (
            15,
            "c6974a8f5df189ec5acbaaf91816c0510d6ba1dae5512fe61c09a4e84621d9bd",
        ),
        "226aa577211ec429a42a5f105cc519600e961e9245140efabe8dba81a23496d1": (
            16,
            "fe36525f6533113924827cc76a8e6af525ae79a3f951ecbce6b0d03a613db68b",
        ),
        "ac473528b5ecc522d1656ee8bafa49557f4cb88c32c0b3eed66798a972c2493b": (
            17,
            "60e0a4711388d5f16574f69e578ac9396322e1c5b8c20bf2f82f2bc3ee3c9797",
        ),
        "c5bc39f0b3c00057b817a64dc64159b19b7374d2eec3e59ee784e66445c1650d": (
            18,
            "4bc5628013f073d3cce0161b409b3a2fd4012d6415a5382758bc533efd2d69f3",
        ),
        "c87c05719632722a8be14cba235141786a3c61686ac6e86f45de023c07764382": (
            19,
            "0afe5f045418e65348c8ba738bde8aa563885b6fc7f52c67918fb36e390ca144",
        ),
        "9612c412cd2ccccb770f69911cbf8ee8ef7a435281e40c7567a998533d2accdb": (
            20,
            "a031e60d8692493962d3457501f285fdd0a0c6384c2c0da050101bb5d7d92afd",
        ),
        "a0eaad4189308eb7c9a12a54ca77bd404e55bc1919de73a299407de6d42553a4": (
            21,
            "ae0a4c657cb612a84eedb88841919163810bdb18745a80b69d33727ceff55692",
        ),
        "c7bce834aaff42ad88cc7c27cc0e2e6247211abb7507ae8ec3b93bb665e05465": (
            22,
            "b83619aa2161b43f8d04acd19d802c591d0786c0277a50072a5876d3cd4ad205",
        ),
        "0c3967d5fb922e9d2653033718c35a653b2a47d7cd6f0591cfa1b6c66603acce": (
            23,
            "2fa44d012884f67cc76cbc1efdd3682e16c16db2cf0dad7076a0c4d1161befbd",
        ),
        "e7e07f675a6e6f8f3327ff0a6a9d00eef6c68294b325f910275fe66ef92de28d": (
            24,
            "1d9f15b77a665daefb97d63c88c57ee915210f23d967b72802ff07059a2c6af8",
        ),
        "5b30e31fa964022a12f8d43edef138f3e6b81953c2fda9e4a3af6019a2109242": (
            25,
            "edf77f6cab5364e30249befaa4f60d723214d2c6bd8f4f94c6a55829fd49a169",
        ),
        "599f57614e7883c9907681b6a5a4a4be5f53ac57633b598f16c9f847f73dfa33": (
            26,
            "dd1bc345acea6ee1cb2b3f56ad450dd7a69530523c7945a438bd952c9e5d83bf",
        ),
        "17f8b4f842b29ada9ea1f367e6fd23521e6dbaaf96bc6cfb317d47594d661a94": (
            27,
            "6d91bd14ef4b60717d6241692e956a2f3f4dc10316a657f6079fa587c3956009",
        ),
        "018c5a362989c3744157b3cf8e8c56a3953fb73269104beea10312abb88f3778": (
            28,
            "6b816f2e807c87d04ce54b56e9e79b9662874440a5f3c8eb54dc378b99d721f7",
        ),
        "5952d08663490c6514e75d114945947d133b902ad589a6843746bd43416793cc": (
            29,
            "c4b6ef11f378a1ec55fef75e7a078fc98ac8f7de8a86e8b8d362e65aa5f2fb87",
        ),
        "ab357cf59d737125c24f4f49b611edc1505d78e2ad8de655dd80e72b340e1189": (
            30,
            "b3faa7baefc40bf73fc63e443f89da0e4f06435dc0fbb550c1d7519509b74683",
        ),
        "eba3908c997267ed04facb66ec2c834844fffcfce0d5ae2b96c5cc788f691d3e": (
            31,
            "620598786405f81a24aef1ce08055c200e918fbc237da1c50b54b5a1c31ad92d",
        ),
        "53c0328b32f5672707c28f90593672300b6ddb543218a3c63fb5450da33892f6": (
            32,
            "d7dfbb51ae06096603828efb481d0a55be8dc7710a8c8b3c1d58884e18a28fc9",
        ),
        "b92e1d94f8f40632ecc67361c11b5125ebd7f193ff1f9775d2fcfae9d35b925a": (
            33,
            "6e423af0e90e42b68ab92e5a061310fda1680e5604c00b2f63400c6fdb6a6c3a",
        ),
        "12677d02cdce4fcdcf520af12815e43114cd22029ff1dde1c1a9c97022f15459": (
            34,
            "a40575b9b3874f4eb8c2f35c8e1d335612581c2c371ce1994fee7f48dde69c48",
        ),
        "71fa683ed811077e3fb3ae9d79bef69b8259471dbb21cdb0697cc6de82e16ff5": (
            35,
            "ab2c6220f30355c5a50487dae49ee24391f9088cc29df5891a822c5ff5ff5cc3",
        ),
        "59e7755d06975f282aeff531efca921268cc9c0d9db9f7b7c0c2408b7fee3095": (
            36,
            "e71db0af2ee1a4e81f4a75df1c6f09e02ff5c8048945d37d2fd43cbf41bd7e3e",
        ),
        "5702f53ec6de76858f1f94b73df8f7745c66e01c4f028a62422f785d2edad358": (
            37,
            "c9db8a6663a246a88f18a64226dc935d814570b2618f0f8fa5b58d407f29f791",
        ),
        "5240d075086638892515c758d19680dfbbf8422c34e796eb1790409db11679e7": (
            38,
            "caa4a49215d88a5ce7e9a2a1ae1177fe7b8dc4c88863a9f542ff4b9740f417be",
        ),
        "94af7620b502b26b62e9645381f5d34a53b0458e15ea7fbd1a43a45bf55dcbdf": (
            39,
            "5d979d24db02f4df1528f9538bd27324a43161a2e0d435656204433d34f201f8",
        ),
        "7d8aa139be44d421c1ea96630bcc6b362fdf5b2461371d4ebaf6c80252819e42": (
            40,
            "fd7328bd22737e51e53b3aae794d5c9b708484136ca6983378e034db75583dcf",
        ),
        "d549b72acfdd600b5c469bb9a522ecbbe74cb9aa0e2b94d0ec3ddd86b9e7bf41": (
            41,
            "86e88d8bf093987d5681b4e89e92037e4da2da89a4024867e3cfa18e4ace7132",
        ),
        "c691192a9b92650a28de315d171c02d57bb154de3acb12d749466f79902abdd4": (
            42,
            "f5a6c59fd7876cef577bafc7b8b10a01cec58af56780d40bdb1cd4fe67e1eba9",
        ),
        "78adf55ac4017a4da131cf34cf0db72f02e2be8f05b59442f18e44d6640297d9": (
            43,
            "8851977cd6d0a9814737dab6f43cd38fcbcc864d04ae18ad7edb0491a7e4584c",
        ),
        "7f058db3680270b7bbdced73f712a989aa892dfc037830c4c05add849f054aa0": (
            44,
            "5aaf7914056f4ab3f6bb99f1cf6ec48b9c2df27bf4821b7b43bd079bb3506846",
        ),
        "19794e961799eaa3a1f9cce3eb271b59e4c001428c592b2c5e370e5d1225a248": (
            45,
            "9ac52f0c02a221b730a88c7fa444f30cf2393ebd3fdba0a162b960b1fc43635e",
        ),
        "00899ce5fdd5b4524f63bc591badd8371f20f151b39bf3e2da8411e703b86f71": (
            46,
            "25ea8436f19c458252c86787fb11d1e8dd0619a3135606a4f548d15d78d8d398",
        ),
        "7963ecde14c977bf77630b774755bc9e13d0bd3dc9d4718bd7046f245ebce301": (
            47,
            "03e546e4e1b2a477b47c65da1fa386d9f72679947235d7d9933897ae6265c9c0",
        ),
        "29d5f79b25dabdb7b9e2e7267e735d069b2a687751c677b672214183f8af63ea": (
            48,
            "1dc7b724c56e8a7f4bb3ae97073f89c920668ceb439e7e114f493e36f0259468",
        ),
        "a6188fc95f9f253980533619e42e70efc1d53fd9e482a4616d1d5ca0ef0821c4": (
            49,
            "7d13f042b7cd311452651f9713d0f7375bfd6bf61f9a44dc3044ce9d261b0ae9",
        ),
        "aa131a028a5c053e8399aa31301ca3cefbe17cda667cdf679e9e23e68db652d5": (
            50,
            "5595755289c95046c5f597022ac92eaf1be8d46d3258e83f2b824d8a0964ec87",
        ),
        "e74e811c4a2ac7d0c59b75f29dd26221039dc9cdf797298e8d5919189af72296": (
            51,
            "77873cb0d3870cb3b8f7a47ee11bd1c01df206c8f43c9e043276dde350e46f68",
        ),
        "68378d16f075a7e425d190d2d66fe84bbe9242be019327ed16da8bd3aef59c99": (
            52,
            "dcd8e8eb87032752ec38781bc85c334d4821bd6827daf5a7ec99a4f35ea53ed6",
        ),
        "43b49c0a1365f2172c92ce613ee5931a47691432b30864bd838bcfcc050a33cc": (
            53,
            "5561e76666b4d29dcbc81b2097963d1d264c1d0ffbcf7ae7ff799d4639359025",
        ),
        "a7d97ae5c0575ae1d3831ab7592314f4521710e6a904dc841094db4124eed1d9": (
            54,
            "b69983700b00e0682ffeddad2086782cd184ef2cdd71141730133c5c102db161",
        ),
        "4e024877c312d01a6b6c111f7ee61a3196e0219cdbc5d8b0bf66c85fa9458b7a": (
            55,
            "ff7bdaf8958e268d14e6967d87ae97b8fbef655ab14b4157763e9fe922c2a977",
        ),
        "877092bc7add99c126d94bd9cd0fd92a7e3956b70030806dc41fb076df5ef080": (
            56,
            "21d0ec2dec5018cdd2cc4f400a71681539462126e9b74af12e5be9a12ea831a4",
        ),
        "636a6f2c2ae65d933afb0f470df0190b62157b2b81bb9c5067bbb0923ddfca1e": (
            57,
            "9b502d4ba43a31d6945f06890e7f9de94edf4ce042a907bd4c9495fa6c8b2658",
        ),
        "2062c326f954b2e84c83ebca8decfd7466634ddc4d815a91346747d79b2e73e0": (
            58,
            "33b2aaaf280161643677748081ca8cf82b687ad373475ba0aed29e2ecddad97b",
        ),
        "5c99d135a9a07520b5ca162cab69b9e5d08d7b9298e4a5ff1726da95f52b640d": (
            59,
            "31c2c7943f09f0c20128a94c5093d021dda30c77a5cfcc7082bacdb50ee72883",
        ),
        "628b9db46390299fd781d6d49c6b2c06dc4a6c8136c55a25ce2606dfeb3a751d": (
            60,
            "ee5dacb3dbcd9abdd347c41eda6e2b3495c490ae20b8de0a2f4f3cd16e515315",
        ),
        "20cb7147b57172e4ca8c98776a78e9eb6043a4df0fb5b75bdaea0314ee7e9972": (
            61,
            "083378baa5b9e0da853328ec442a8edf73227fd8f966eb0a6aa638e0ea4e571b",
        ),
        "ef843990777239c570600eaf270e44f2c87546cee69eb911797cc1bd3fe05b8a": (
            62,
            "6b916c1b37cf8ce968483ef95eff34846271e28aea8af86017bc05b2679530db",
        ),
        "00a24b812765b1a68b0d7ce1beaa3d45bae21dbe281c5bd2dd712256f48b4a61": (
            63,
            "d7771118c0fe886a857db24170322ccc5fc137c016c0d4e413285b8ce9822d8b",
        ),
        "f349f52fbc7b55d09833dc8e4147a420342ae6daa9ca4e389ee5acaec32e2072": (
            64,
            "830bb202d96534b799b99bf58b92e791486353ea3273b06447a35aa05e7dae1f",
        ),
        "7d3abe99d3f263ecbe945eeff513cade5a2a6871cb3e9bf41eca5dcdf6d759a7": (
            65,
            "dbbff214284d59a2b61700bbdd3937315e28f5556161a334122c5eca5b6bb203",
        ),
        "3004be2f49912b7ab7993ba241596f4795735181d6bf4b9e46d500ef98b4bd90": (
            66,
            "9d391c55140f48a6dfcfebe4ebd4349343f8a79b89ee982a7d02dc21d711f65c",
        ),
        "b0ebe11696fedcbf9c8e4bfe3a3780e687390a0569d8b80f8d8460ab30166566": (
            67,
            "91c2ab62a6fe49453ba85a1560064505d8166099167abbcbf23c5bcb4ee266a8",
        ),
        "c3e8854cc156412369a03c76ac1701e9af6f849972c6f94dbcdd0eb63c39a694": (
            68,
            "01bb6b30b04b4a1e7512a962a5569a8354b3ee5ff8b83e76f6f71674475b79be",
        ),
        "91bcb73de28f22015f44eb7541f797f26a205358a73c5959ad057fdc52b6dcce": (
            69,
            "6cbc7a2a88d83bd592a78ed0ce128ad5b94c66d7699020ba35401bc82bb4e03b",
        ),
        "2e5d7d5f61ffcf822cfe52a7579657801353dc779739664cc0d86e4b67b7cc7a": (
            70,
            "151243d946131778193f6ace89af63f1125c39a7a2ca0e0138aae0698154cfe5",
        ),
        "b2e2921955483ec68c1266754353a9defd767ebfc81ae62e515d817ca0988de6": (
            71,
            "7a7378df7f7370d74c5febd3b00d4d293928c426d2cfaf7d2b554121124c2564",
        ),
        "7fdeff216d9401983d9ad08415ea54cc46efae0009149a667badbcac291aced3": (
            72,
            "0ab8aac59b34f6ac36f4abe88d2fd34d24c91588369bd75e95925e9f109375f5",
        ),
        "ab057e2fa03e9bc80a6fa1940f5b34f4adf245db73ef822ef895ebc8a8cae0c9": (
            73,
            "62b4ef47abe54eb672d764b01f1c353c096ceb320b04974c17617f37270d2244",
        ),
        "3b9c32cb5e1ca20f44d8977bbe3655abca79415e8b881a809ea49ef4bff41aa7": (
            74,
            "0961adfa6896ec2335a29bfe8966cdbe1eead47b06934a26c5f65b143f6ef991",
        ),
        "5787f1d4f927dd619491d10613cc3d2be8df49d4ca7d74c91d0501961670909c": (
            75,
            "fbb356c87c39c230601af083e0d1468246aadbac53a7c5a70485b16e9190792e",
        ),
        "d8f629af7e274cde75f138f0365a03880b9a67ac889c0b43d30756a065794440": (
            76,
            "26568579f4d82b2dda469ff97cdbb7171311a45e9a0ee867541be969ff04b44a",
        ),
        "f93caf6b71215060d433913fd4f8422ba24a1b06516dcd857754a7e4ec4170d9": (
            77,
            "3761981536b88c67cc67ae993d99a7a2c21c305126cf006c3ed776accee1a256",
        ),
        "621349c3fe7fb433cbfa269d40e7f47ab66154649ff825825c9667bf326e6439": (
            78,
            "6b1d919e60a6b07effeb5dd28b92a7ab31db37c0f3eccb32efafd385a3b642f0",
        ),
        "2dc00748ae0841894aa26facda9e0b5dd572964609fa9329ee54e8bfabfd938a": (
            79,
            "c5942d7e7343bdf1b67f4714b8862271e35d70f3c6fd748d56361e36e06da4de",
        ),
        "851c3afd86d8a9664ad32dcb890a74ea5281f12670254c7256cc96595d5859c0": (
            80,
            "86d03db7b811612463734b1eef0d2d731b5f56631be8d11bea3d1a94537cd98a",
        ),
        "ca5bf349eb6e039821a891954111d2c13bb6a5ab6b0ef9311c3aeefbf15803f7": (
            81,
            "ef6a6ff5c56ccf10b9e6a42dfe5fda82ae96c653a4945fa82c01d50de2fc7352",
        ),
        "bdb63308a1056b2f6d38621d59d9ce8b734f582b0ae656cf38f2c8a4fa5c57b2": (
            82,
            "601eda78dbf46d871185fda4fbd6dd2104418a5edf461be1565e8b3e649e0581",
        ),
        "96f27792973820c7b72bdc8d75df1d282d26bb59d33ad61665fb9c947fdf3d8e": (
            83,
            "675d08da932051da5ed3eb045794f37151c72ec4cd486578304530575203ff22",
        ),
        "c45ab82196dda86aa4e02900947cd7c79ee068cb91d4e3681c263b1ebc1bea15": (
            84,
            "bc4e3ea23df568b2129bfce31039afba05ce68ac8ed2d9bc53478c21e35fc9fd",
        ),
        "9fcaeda693637b5cab93655caf0e919eb8f841b5d4b36f355e5b206f2a287225": (
            85,
            "62515999482e017a3b4e164b9f64344d68a9d5e6f19ddb387b4714830cf24d29",
        ),
        "61e6b01fc87ebdaf0326bfbc4af69a444c35f9a8d853e3ef17d1e9c1977aa291": (
            86,
            "323ba90414bfd8aa38a7f374c6fd56b7ae7b05ab27544bcf7029d4de296a723f",
        ),
        "8229c756a47027b75dbdcc024fa1a489e04cc83191c76aba3539138dcd9a1297": (
            87,
            "1918329e104431dd45ec6a5d24db00190b5f9b64f1c95c8e3c7bcf2b9f7e700f",
        ),
        "dc3bd088b0f1155ad7d7273626e549bfef3d54a25f8039945c86b6705eb59824": (
            88,
            "84f0d5ce7492529db2352be8821a8fed4d780b804348239f5a1335db68c4cf6f",
        ),
        "b6bbe26759732384a893781686741db02f0fc7ed0c1bfd9a876de665d5d306c1": (
            89,
            "7194309bfe05eff4a63a004323125627d8fd86396a7acb57f3e0d19f7285d9bc",
        ),
        "2c0d0acb8084519d2bd556933349327de79e995b966788f9acfab66ee2c61bf8": (
            90,
            "8e6f39b551d379cc25d2712a6b7d82987dc6ca7aa0cf57308774f722d411f7bf",
        ),
        "a968673297adcbebae0837338680a40d60f7d876d4934104ef35ea18371892b3": (
            91,
            "43af01595126b93a513f3939a72e022679a174181a40707941ba9ba8debc7978",
        ),
        "9886a5ae9a2806df0ba9476028ba9e2d9772ad7b8f4b178860b75ddb92773bb2": (
            92,
            "9c9832cac9623eea85fc0bd7ba0da2e65228fcee7b3c4f57416d595d2928223f",
        ),
        "36973133d70b7b309ca179a9c6ff4005acad3ee5cbb5afeb41ef0d9dad5e9f31": (
            93,
            "4121bfffa08840b7ea8b6799222ad0eada7c5b8b7ea83f8479125e2e7af254f4",
        ),
        "e22e05b8f6943ba6cad51c9367870cf03ffd02958ff42518a6f6f6d3426334cb": (
            94,
            "873c54770e12ca4bf659c3cb77babe810a6ff1d9009967b5b1fbcc9fd1d76fe9",
        ),
        "db4a540d268a558554d8363e5388b8e79907e23c74af8f4bb3051d58bf231966": (
            95,
            "841a408f04adffbbc12b988037bd9ae7da414af0e6b45ff0cc2291247b468889",
        ),
        "fea07f2bf6a817172a930552efc66c2b6f04e6095763d448bdd649288558d5b9": (
            96,
            "fcfaea0ed24787f19e2251e833abcdf1b2da5e0424f255ab70082bf7730e0080",
        ),
        "708bbe6569ea97a11c2274a5110b28772532a87c2074d9bdd5d5551d10a29c0d": (
            97,
            "8e06752d33f208d4a5345505e8cf819b220793a2556e4b307ef15a085d8cd1b3",
        ),
        "e2ab6804d43ad4f91bf0f10a77916cace18c09bce170a89236709cb7ee024955": (
            98,
            "e94b21a9f1b1b9a646f2dbf3b9b9a1a91d7198bc7383e6b39b52fb7e7108ca34",
        ),
        "78492023e1b5a698eb35714c5d4c1a08d507de11eb37db63e8960535a9f15418": (
            99,
            "d27656ea7feb179996259897711bf96ec36e74b71af006a518749f651ca7a1c4",
        ),
        "91feaf5dd3539b87ee523ed619fa231f74ff482da6a89f520a8fc3c0be9dcdc5": (
            100,
            "ef201cca811d15ab99042afbc34ef87f94ecb3473972a0198c6e9bb0a2bb07a2",
        ),
        "526a5367a0378d20ae3ae89598dd05e708d5b4de05b194b2c03f2141c0e39229": (
            101,
            "e14af46478f496fb8b96310a2af302f9e09ace86012838b8d92bbf33050b4af2",
        ),
        "c8690b8db72f1d099eb35758206b9f3db0c85495d0ed519798132c84407f0bc8": (
            102,
            "d7dccedf3949e7eb0043b0754693c029e7a4670e9a9c7f7e34983dee63b8f6b4",
        ),
        "d5c50c302b604d2e879aabacd84ee2df445f1d8d7eb4132cbbee7e8bfa620b08": (
            103,
            "ff55c2d991953513e2fa6ca64c7f66f946d1f4ab30d3372123e50cdc39181e3a",
        ),
        "ef1258bdb2710c2913640a7947e9b488b8c8701923b695dc131a17cd591f97dd": (
            104,
            "255d04ce55f148e2f09cdd64cf5907a1924a495bae8a845afb95836ab8d7afbf",
        ),
        "e85cdeabb74b80e5fa9d75a5fafb41a55413149cb3c788deef00ce5666b511bd": (
            105,
            "24d6a7843a16f187bdeb90726383ee7c804e43e82ed46503a93869779a28ebbd",
        ),
        "c57c854677304298cab9195fda18810844c7ec49b636ad712b995e0f53dc64e4": (
            106,
            "d2e146c2ce1407abec0aa1dd6a42b44502fe048cdd6089ab5ec4f5afa142a11c",
        ),
        "4274a1406c166d131b95885da95097316e96222b7029ebb9ca111ade464c6c97": (
            107,
            "23a246cfe4e54f145b44083bb84f4aff9e2fe596b49ca3cc9764f2301cada6e7",
        ),
        "5dbb350aed9157f02e57097794ce6aef27e8bf7901cff48bf29c452f1d88fa26": (
            108,
            "d401589bfcf57f881457cfd8d60a6da99627d307cfdabff6221bf93dd1173aa4",
        ),
        "696d4b0c1610cb3ff290820706b4bad94c9dc9847d373d4d74cb280dd376c6d1": (
            109,
            "1e893251f74e147c1b2e9afb7a5a1a2dba77e3d3e70d1f0e0ed507a0caf7e465",
        ),
        "66e7d6b087615df97d359fce2f78e5a72cdfbd1e077d90ac43169e1537ea4073": (
            110,
            "451df837334323ec91908149d31ec0c06a0967a54b9790a9de20bc76670adeae",
        ),
        "24631aa0a8acb21cf8dd4b95b137d4610db28e64a47a942fdcef1ccf89a21886": (
            111,
            "a4bd2b77eb8a14357b6beaf800ecc0d926306572e1ba9e861b7d2fe3bd58676b",
        ),
        "ce5c8072538276acba55bb5f41a885ac23d766c152d23cbc30674166318c5969": (
            112,
            "da7b27adfde6216071fa6eca2e7d965c3b44a14c7315fe697c5afc579d95c73f",
        ),
        "595d4ae369e71c1b75ac2fa8a09bea9fc5d14a6c9d424aee23343e9d8465b503": (
            113,
            "a041a15ad7652c762d033e714f5cb47b6f2b2e231c663da2f47321b41dd87779",
        ),
        "e98c2284db6dd5cddbb63c1cf23d17bc7a94345df903522bdf33688c2e393deb": (
            114,
            "1c4f36ab91bfb29f7d64ac64041be61cba6f8c2a10c4944debc4f605ba4914ff",
        ),
        "1fa8653914037cc94dd4bfd45994e2c9a3fdd09b0a648d06c5844a7742ea88f4": (
            115,
            "20283bf440da43cb3496836b1c3cd703167e085b080e510d014783278fbb6da7",
        ),
        "094b7eb710f7292337ea4fe2885605a94aa3af270c27aeeba079be77a36e0f05": (
            116,
            "8ba7b4f61e4bdb00fab8eed5184af2b79453de7f16c832db95ad25a9addf2c04",
        ),
        "1c482e5db1206c214258eeed0d852472bc170be11de4c35f8b70aaadacb2536f": (
            117,
            "1dea381c51dd217ec4827b3b0b993a87cdd1ac1f6c993d60ccdef46777275b7f",
        ),
        "4a6ca541198a3e0646073401091f55627ea3ac527ed8fedb314c3622d534cdcc": (
            118,
            "1d5f5affa6bdce4903de7c42e0ebb4cbc610514e6c10b885cc790f733f709985",
        ),
        "b7d8572f1d083c2103bf851c8453a302c53b2e430142be3d992427fc0994be41": (
            119,
            "dc048cd1174ee1065dbf99e5d2472a5401f3377dc1187deeffa9f91b4cd7228f",
        ),
        "9750406187c9f21942ede4aaa2548b4f37e40713024aac7bdc48628e6a28cabc": (
            120,
            "8b69f1f35efa4c95497819c70a229256bb8f47108547ee245877f25bdb676fca",
        ),
        "63595634ddea42b52e8b9d755f28a4ea1514ba1ff0dd1adc02815c7960eb6175": (
            121,
            "0bbd164794db6b10c59dd9e865717c57fba5d9dfdca553527c2433cb313f01d4",
        ),
        "28a7d1ffec9344202f69543241957422c25de3fa5692d83a8eafd889a0aefb6b": (
            122,
            "0a2b63293c1bb2abdb0684669292d8b696ff567771503451d99c276206344bf4",
        ),
        "f34460b9fc6939e35ce48cc57d647f5517fcc4779dff64f6754ac74462048f33": (
            123,
            "4f71f66815f559ac2dad2a6fa976e5be6a27d5c0ef38cea05b54918177b0fc65",
        ),
        "1fba359e93a8da5932da5353bb06848328ca675d7daceb4429ee5427b5ad7ed7": (
            124,
            "a966a027aca64340dea22bcf3636a8c59ec8b85feb293c6b2d5d8a65089ca4ed",
        ),
        "f12643389514d438acd4d2b3555d0bb57943c3fa5e74e375a6e3721be193eed8": (
            125,
            "efc71077c0f7de1e24a055b978c83713161276b473bb53013a161a55abfa656c",
        ),
        "4c1d2a4773cc1f7ce370f6f2c3fd613f6894450991b7727ed2387cb1b3efecc7": (
            126,
            "e53f05236b2fb697ee65a299d029fb1c36453502e39af7be1ce10ca613f8e356",
        ),
        "b939d9f59eddba4af9cd53765de5873bef00991af9e5e1af2fa4db306f936b60": (
            127,
            "0a107ce7c933d64d4ec9c5532a042c2628b2198677c84520ca1ee1f1d43b1ef7",
        ),
        "1dd53999a3fb22f6e277f770d6a850a7c0656018b09f2fccd7b225afc970aea8": (
            128,
            "b80f82ec4c80fc7f03c49e7c9f30cc781ad9b42178ae38edfdfed26c3575c6c9",
        ),
        "b11221b4dbb59180538a097152c40f219cd54dd9634db6b34228120acb6d694e": (
            129,
            "a3a522ca363e0acdd5cb5b078eb412f44bdbc4c90cc036650e56f8280b0ec4da",
        ),
        "21cf2876ac069c1d0e77201a10cd857efa232f56f57de16980b92e2539019c28": (
            130,
            "2b198bc56059e8087d3e8642b06786598f50be7c7ab3fe7438c759b493028e74",
        ),
        "19051675774db217c27701841ca8abf4ce50d76e9debcdd73861573856d2bd21": (
            131,
            "aae04fedc0a4f20a71d6cc4aee6df5720de11e7125d0864201db72e18c79eb03",
        ),
        "c0e42ad64500a34f0b554ec71e243f6c51c1dd60cb57a968f4ed02c83c4f0c2a": (
            132,
            "ca5111998b865af46a0d041c0f7d3c9d677a7d582b119cc481f5555962e5fb26",
        ),
        "2a12a3f3ce5dcaed65975fb5dca7951531b6009a17e4680f26861a960cb8053f": (
            133,
            "1c584f8eb5f031a3fdd864c532153663cf4f6a4801a3d0dac8d935ec059a7323",
        ),
        "48542d93553d2fa55d17de30ba3664274bd4c38e3a335c75769e12ced244fa4c": (
            134,
            "34f2ee134f254f4fad6f8615c2230d911b0ae8178d8cc52427380324db4438f1",
        ),
        "a9b2b58c901af506bad7ed602b458cff88eaeb390973b8b43b6ae48d1861041f": (
            135,
            "64814214f2f9c4087645bcd4120c148537748a19d0fa378f075fedf692957b08",
        ),
        "f19e033ab23acd9c65dc79b0722ed9f60edba57cbd51bfdec4b11d3db50f2273": (
            136,
            "f9e32ce476f31a4036bf9b870d74fef5aeec1d21753583d5a0dfc49ef1f78b58",
        ),
        "dacdbdce9b488ad366ef2c586922eab8d7af7581537b2ef0130433a8b975dda4": (
            137,
            "19d809232b4fefc94721c4db8f068f1c9031a24081e6c9584b6899bb06972ccb",
        ),
        "8b5212166441b5206be6228f36b61171252f5fbf040524c5247fe3f9a3e1ca4b": (
            138,
            "a0598dc8a4861ef8c9b3c95927ffbcc1aa053c8b88526caf4cfd7f498aadfc16",
        ),
        "c21328f02a48b11e0817a01a792172afd0b50f6c0e73d5bb1433cdd5a309823a": (
            139,
            "c605125d8fdd7fd81d9627a89a8de7e892ca9a62c0ce38c009680246d838dea2",
        ),
        "ee709b087724a8dbfc951f9e1b8e8adc1f54fbb9ccaf62f4ebfd286ec62428a8": (
            140,
            "67517d17429482deec2cc010b33f9e27a75a1aeddf83740b76f3ade1a38a818a",
        ),
        "23c8e9231cc2cff59f93ce574acad792909aa8f1c9772618512b233bd22090cb": (
            141,
            "4152c00ce828a1911fcf1f36757168b3e3ab8029b619e63bbdd0226f62a88bbb",
        ),
        "6803ab8856a423d216982f983e322db72ce56852b8acfaa6245bce637e0dfc48": (
            142,
            "6f662134272806f6c8436e72fdf3a0d6237d5ccf65bd7f0301fee31b331a70e9",
        ),
        "ff32d33a0d0b06456ab3491d15b7510368dbb930796569f5655fd2aaa9f3b242": (
            143,
            "53f980aae7a0b8bb1ea488ce7c4e7cc68ea86a666f0c42a1dd65788669508ff1",
        ),
        "bf6be5c7b6e2ed8bcd2bb4e23eb94b9342ad323ff29bbcf937df35f393a8168b": (
            144,
            "6a158cedd93dd8955e8fbc1451600ad869c9f1c0abf241b7ffaaac1aebbe7bc4",
        ),
        "dc86542aa9d127baefa62c76836f441ff5d04fbf85f50f9275ce244da7f368c2": (
            145,
            "e6863c8f911f8600d156233f01edebb1ea8cedf335d041900ea4d052659d73d9",
        ),
        "882b4d69f4f0369294ad9f48b9a95e3efbe4a1169f572f9a61c213b9c346d834": (
            146,
            "44519183a8d045acac48d28fae5a26904b03c05c62abff039dabcf30352ea176",
        ),
        "5a8e034fe1af1144de9762913e5c8445e80b167a4fb7cc083c55138eb30b7cce": (
            147,
            "2a3fcbd420ea89e19eaffc3a98172cdf0d6822feab47ab46f34c3324b9a11464",
        ),
        "a4d44cdf89a0b85d4898e437379d00c65b97c8eeaf733aa6dcc9c36beeb9f666": (
            148,
            "e96b2726276aed3cdbe3edbc7ef46be70e819735bd08715c6cf968bc047b4465",
        ),
        "b9f3bba873aef6be9d14a60fa5f48575ae625c508b71682794b0526a93df5b84": (
            149,
            "c706c78db40baf7e9bc064c0abb59480120fec4a2701c222c1b7f76791d88d6a",
        ),
        "d3f8c028155a91620ce8d444591ec466657c30eb19a871352f62821ebea48547": (
            150,
            "3cdca9a3147279c2a697444def78ef4ef2ec043683b78a393c561633c609429a",
        ),
        "402078777cc25a272d929d965e81388c7a41e2a4865ba9559d40f039388e4739": (
            151,
            "00dcada1ca5ee825f0d795bbd780aa3c94542b5dd9591a0b9acf4d6daf44ab15",
        ),
        "15dad0c56e27aecc039e189d6a9fe2a56794dd1fbb4e178ca7a2f113beca19dc": (
            152,
            "3a3bdb127f2741c7800de13908b121d0fd5397753a4b2eede7e9ad46f23a09ad",
        ),
        "99a1113469c9f75933f292884e857fbebd2fa79b0a7a12f94c15ee5fd24ac6bd": (
            153,
            "c9e6c2423db4f4466300c51688102b177274833e84b840918e72e53e085cccdd",
        ),
        "8f3fab87ab2211ebfbc3a53ac2a5cd88bcd233a8694719132fb0575b5bb285d8": (
            154,
            "5c2818e0a841c4bfee7db1a7a55cac07eb0197beab54ebf72ca4801a6bb28fb0",
        ),
        "b0ad2929f3769a53d604ef61fe8bfcd31da0fcba5c7340ce31114e4f2be98e0d": (
            155,
            "1622e9ab365d090fc9d48a6da07b412bf19eb4ccefaa8f93e7ae8b2aecda6236",
        ),
        "62ffc7b8698f96d03a8b71309167f5027a96eda60e3765e082684410d6fb0d33": (
            156,
            "e06a155ee017a39149efb646a28ba5647027488c46f0b32302584e8ee5ca1728",
        ),
        "fb971ed106aaccabfe87182c9e42d68d82cb93070da4c1535cc311ae1110a68b": (
            157,
            "5c502c77fb6f81f64ace307ed651bc6efadd6f4bd08c20062c315dd37b203485",
        ),
        "102ba8a6c829fe1a40e0637f6719b781b5dd4da1623ce97d86cebc729b50a16e": (
            158,
            "04a645d8da0b0747d90f3052d8f29449429ff574741430920f6f1c33142f0da6",
        ),
        "044eae78b7485f1b44da370fba8daedef6e96643e8e716476fca798070973bf6": (
            159,
            "bfc71629a44e6f79ea36946eee7b0d3c245e00dc1805effa3439ff0deabcf939",
        ),
        "6a060905f67f8bb51010d19e423122d01183de3ab8ec73af0421b6d35af43132": (
            160,
            "f62ec59cd8096cf31d70a3d761e362cea9021964ca1f240eb3ffb66a875eb67b",
        ),
        "52bd4a61fe75ba3116df6e489a4c69219b6023ab47d0005c4c7267ae9e95a8a4": (
            161,
            "dd69792a26315b1de15c107f976e73d9f8319e9c6c81cef71bf3e4820274bad4",
        ),
        "9cc7a33b0f4255849cd307d01cf8cb91f88ccbff3532f899b7ed9e0627f4ae08": (
            162,
            "60adb964669d8dc053cdbf26de3816f2c5473124da3b9309cd856d206788c1fb",
        ),
        "e173cb33fe67e3681f637f34fb1a4a13457681d5003c3caca9a33d3968c957d2": (
            163,
            "b8d40894d4b333f9acdaf645abffc55cf93d375327034488c0b39bc545b3702e",
        ),
        "8c113a9634c8224e20f41c80308b84fe4cd3fb56e0e59c00d866f38e5ccfadcf": (
            164,
            "78223933c911729259de0efb03b987ef3b828f0700e515bd63e35d30c0cbb2a8",
        ),
        "ea653d34c4babe3e8bcb866f673fe806055522a610c9222e7380358ff0f48624": (
            165,
            "a4792066f5e045f53b17585a977d5356199d1fc876086f1eac395367c7e5e027",
        ),
        "0da545507b2d0b6252d16379f14055e3c93634568d29b427672bbbf65e8154ef": (
            166,
            "32b7a056f4890b3f7d6b3ef6dc0eda8af1a8902816950e08ec02e6cbd1c876d9",
        ),
        "5f6de4d002602e7eeecdbc0e94aae165a0cfc784be83adc09694d63610807425": (
            167,
            "cc4251659cce7c0524b470937e6de97b28d11ddc42cac210715dec224976737b",
        ),
        "16d60b7389b718b782ebd6e17853d2b82cb575c7b7232df8dea3cc8b8480d46a": (
            168,
            "c448297d91c5bbbaafaa50493e7e8879811b53e088db0d75e13d3330b22b980f",
        ),
        "c5a586d1e3054a234587c99684583d2999693e337ba4fd64c9efab355fa4dabc": (
            169,
            "b898fe5d6856a88984930c0a0efea4b3e84ab523595a5f4b42505150294f8980",
        ),
        "08fed90a9b41f0d449bec188c253fdfbcab318de750a0ebf3d1da076c659c611": (
            170,
            "e133a2870579444484025aa0c352987098c4250506ec61819a35da61f2f7eb61",
        ),
        "39df73f6785be1ad1cfcbe3e2cbb96e0b85e5fd78f3840a231e39a7acc6cbe70": (
            171,
            "34c1293dd25639862c82bb08984d56f6285fa3421621e8354e928ae36f9a6f7a",
        ),
        "935de8fbfb6a2acc50355a92133858ed4362c1cf0ec78c601f3ce50d9f1211af": (
            172,
            "706af9f619706799441b81c9331fac5b3feb09f6e4c6319dce0fb7c7a4f321e9",
        ),
        "dcdb1ef9e81ff5b7d8e399399df8a5fc1ebab3f94e3f97db95286ed9431fc341": (
            173,
            "2db5a2e57623a3dff1c0c3bc527d375a833803d6be96969195ecac6561b56f7d",
        ),
        "44257001299d22f3d28ddc5cf7764d396189f4bce316d7c38f8a650d76dedeea": (
            174,
            "49b9e07251f5a9dc1ea1a49a46e5b179c89cbb16b5988669e01d102818de667d",
        ),
        "b450da3a02fb531365c429f3c389aa4e2be31bcedf7206d23bd1c3d120c904bf": (
            175,
            "42f433383d0fe5795c54c08c41892c11cba3939da828297492779c0fa9d519c7",
        ),
        "562d9454760c11b1b36fe2eb2af5cb6d28ac4b0ca48a564d38de5d4fcfeea725": (
            176,
            "cd52ceb88463f8657a20930de903806fc8c9f494689349ae05ca21a8f007590a",
        ),
        "15a93bb4270a751a7b0415c39f2930cfb9c16c462fa169774c54ca21cfa73bdb": (
            177,
            "3feec32c84b99d7b1a618cca1f5c677a53dabe73e220480381151700722bc3c7",
        ),
        "225ec51a77af952e347b9996fa7fac856659579fa69599746bca78986a24304f": (
            178,
            "0637fa3fe6bc65e50fe936ae8a439a1bef9853f6dcafef2cae118d417850488d",
        ),
        "15adfe0d63952edb832a25956d7fb3ae0d41b794ae164c510191db848eeede70": (
            179,
            "8521527d566bfc8a3c2fd93442eae3ddc95a88827b817ba83abb6f536fc4ff46",
        ),
        "ec1e181b4935336cf6127b4b327000f6252ca5225a071dba9d1566272a7ccfd3": (
            180,
            "320769dd2484da340ba5c81e2fbeffda5648194d0b5a1fe6bcf6e25d7b9dfca0",
        ),
        "f9f254b7442e3b89999b1ebea95027c04d7bb263b4a42d06a221c47dada71483": (
            181,
            "31369a3906f2b7d2d2a13e048cb9c0bf48c98a9f01515d3b490380d4106f3975",
        ),
        "7aa4768d1491a38740f479dd8a482cd5ce15e64d788ebbd5090c54245ac6a5c8": (
            182,
            "a1663f0210c41be2f943911a7a055d6fd6d2aea440bf2b3132627556f51e00f9",
        ),
        "4c748ea9deb3b6fb4e7f69a7d301c235249e5f00954854c9d248a14d2b12386f": (
            183,
            "ec2ab9848ed254e8285be5e92b4310d52ec9f40d9b0b462912801a1cb26a4f8c",
        ),
        "92800b1f03439a6b843f7188cff0b7f10fdef8ac307fa7dd221e14546b250c1c": (
            184,
            "c7e2793d0777e77ad733555dbd84fcdeddd0445b0724fb3b736f47e26eef75f6",
        ),
        "adbc40fe21262f9e08f9c2476498974e84f412cbd85725e2c8bd653d0ff3f913": (
            185,
            "202cc42412f4ab35aa93b951307fc3054522a2a1f0b2cc992f314af18e9e4d26",
        ),
        "69a6330e7d39a749095d1cff5373956e41861ef6536aa21354a12d7144a51084": (
            186,
            "fdddd24d7f7e19c5392035975f039e0158e3a381d2e732eff65a7161714a7dfd",
        ),
        "1adb20a81da3385c000c4c390fbdc9630f160bdf414db9adb41d20670907a084": (
            187,
            "c28a5d339dd22fb289719b94838e1c7bf4518aea0d0ac3732ea5df91286be873",
        ),
        "d2e9aa8ed7912ed42d1bda6a09206f9ed46d00ad0a97bc7c1c48b99b54ea5141": (
            188,
            "834c99458e7c63dd3297457d9835b8003c1a995ecef92d9dc480147a770d000c",
        ),
        "507a6190abe7791cdbcd869073efba6a312dd2412828e48cff95dfa6233dd886": (
            189,
            "cf623f9cab940026b1fa91c93b725c3ea3960c3a4bbde99861e41900d296ff92",
        ),
        "79a4286ce35e2b6122bc9ac4f6564d179d41ea3f321a47fa9d5188887d07d4af": (
            190,
            "6ec44c3bb6a560d248dfdcfbb9ccd4495fc4c846625f184142f108031bf9356c",
        ),
        "b18bc184e54e93219ecce9adc23deeb21f511d8b72dbecc672dc45ace60869ae": (
            191,
            "b9aaddcd849ca5e86a5fbbb0a6e2c6bcbb36b2c46eab7de91dd5ea11d9c7de6b",
        ),
        "d339c8ada71fca889ce3eade16e235d66076b4786c34ccfe217231ac97af5f17": (
            192,
            "c2a6a0e389059c309d6bb2e758e78c04c2b00f481830665ff1b99f4dc9fca00f",
        ),
        "2d4c9616eb41eb58d1e6d1d24fef6cd1efba5b286da37a50333e0089058001df": (
            193,
            "f79732c754145da14045c834de9fee5544e9a3d768750db43c5604e9d430e6b6",
        ),
        "ab356ed36d55f602e98ca7cb811dcd88af73922934891dd033a1746f346e39a7": (
            194,
            "3d2ee3d35cbf993911f870740c1535b660f15bba4a07484555b289d7d68a9e8f",
        ),
        "5a40fd74b1c0a8e2dc8c5c0e34fb1fc761e3e0dba5cea2e67ed3eacdb2e5d31d": (
            195,
            "6a176207c60ac06c51e0cdc8e9dc1b665c28ad7b11400489b9c150f41b237bd1",
        ),
        "cf2afc2af0241a9071f61d188f12c190e984113f91c0cdbe01dbfecbdc5feb89": (
            196,
            "9edaeff06b85ebf7b41768f66b564f88930376fd4d27dbbfe2f731041e8358b0",
        ),
        "de00f626452e609288ab0f622f9c631b65352db2686f6dfce5e1b89710288eaf": (
            197,
            "41b207981c5a717d58a9c82c9d61798db97bc85611df5fb35a2e93b983f9f8d6",
        ),
        "3dc2acc9a22a184c8f15a399e6ab963846de9b9a256d84fa9c63e902a2bf5044": (
            198,
            "302c86233819e2f0bf0187dd486b33c62f76447e5c4deb6ece76c1b515932214",
        ),
        "2d0e5e129257de08f33a1baa9b707e1cf629dbcc2385109c753ab257db037bdf": (
            199,
            "3a0947f179981cd453fe894163e49a0feb341534d437c4d5867afe0093e7ac1e",
        ),
        "e85d2edf513a0d22c8b2553090faa2f58c317ff0e1a1f843f8870ece97f3e383": (
            200,
            "b855cf0f73d4de5a3239e29a2572fec9543fbacd42f8864fb9481a470862e0a3",
        ),
        "a39025b1357f4631f25b6ccbbcc6d1c0097dc7d3592d62984492fc32706ef814": (
            201,
            "92efddc5fe0a116176fdd7ba9016da768222289c4bf6f2cc27453f77b7d9455b",
        ),
        "2f147fd9ccefbd6b1ad84c19f48caff0f40932cd8c4e93c06c084ec13399c6b7": (
            202,
            "c743e2bec9107bdc2e3c939e1b0dae541770d87815e9a06ba4e5775e8128addb",
        ),
        "b6d80433268758cf3bb925f471d1680086e559a640d963e2f6493bef07d19e2a": (
            203,
            "e990c5638497585a2d43bb3b85e36d29eadae2172a1b307995ca10c8ef1f9e9b",
        ),
        "6eb4afbd3ff5fc52a90244f34d7e94c565f9fa119b1c2c7712fea7af0f1d9c94": (
            204,
            "6d95afdefc1695bc60bd63444c05439ff1a5ff6ef396407ad280c6f7de9411ca",
        ),
        "7f088093161e8d1202371eba259bf0be972f43fee7c7b75f1855b92421632d1c": (
            205,
            "e1ec6d6e8430d14d628b59aff0f708148235fe2bc41aa8b4780a425feb0a9b10",
        ),
        "c855b11b38d7bcede18ecd81684e948cf8a24da15212ddf84e5659d25e68c52a": (
            206,
            "dd7eec9385371ea7d62f98bd619b77013ec5f8e1ec676428044a56f73ccb9692",
        ),
        "64dac2dc41cfedbef07e5b9a0448e4c6f6c3b8984343ebea0f2b0634aae41f49": (
            207,
            "225c22a615767a4486d4da4790545fc32ff935d15cf6c125c3a8d48382f6e1d4",
        ),
        "9007edd6190fc39341e9307bc0c232cb643842c6f2609715164476508edc30ae": (
            208,
            "40fcdbd7b6aad175c0ca19d7f051ff3a680f663e8ae0f2c84f8978412347acf4",
        ),
        "d14fafd388552de6ffc2891455e3e6a7778c9ece259e0b932c04688879f3c77d": (
            209,
            "24c89d1025d1865ebea93c19d7a560075c2aad288012a8e5c9592f71d7a6fb93",
        ),
        "cac745fe3bb54ff23033af09115eccb38cc12add882a3d0304f8d810886d3c1b": (
            210,
            "6a988053ba5d60aee2ef2028f3ab61012e7d45f576101cf8585e38e02adc6152",
        ),
        "c92dcb6cb84055756dd660c2f16c63002a425f3263df053268ec6baed5748fbc": (
            211,
            "0435f6607a99b70cd80e8793399345670c966fad93d49eb0179060716a7b210b",
        ),
        "8d2bdd7a35710dd19c2e1a76203e5df6c8a66e8d7e441014d8b4707815e41664": (
            212,
            "adc9a99693f53866c06cfaef4fb3ed2f1c0247c36dfe2957b58c5b7b318ce966",
        ),
        "c28592b021b91570fa0549e845d505b98a228bc59a92d37b67e9c28c33c97275": (
            213,
            "2768dcd4f865e8e6bfde5df6ba7062d010a0c4efa1419ddd83fb4662a0698f0f",
        ),
        "f14ae5c69ad259c767a7783ef6441bf449a92dab183e3e59788d9099d84cd8e1": (
            214,
            "5771c1e7b4c7487f6c8bda64d5a7787962aa004879726f7d06ca3755e16f25aa",
        ),
        "27a8ab10515e387420c0fa2b2898ba9d545ad86a6f8dce5fd7465ca3f91e1b13": (
            215,
            "c0f77d9cb982dd18e1d14579f54ae3df9dc3d4b5e511cd789670ef2bd5147f81",
        ),
        "9080cdbc9da6bc7d810a3a73ffc95843ebfcd20c51d23953b7aaab22da383cf0": (
            216,
            "5a097ec427f1b06cf09d1742b6759f2810bf202f1be883880403f511399046f4",
        ),
        "ec321fd5835757011f72b3a6501f07530b397b48236d7a533cbb73e46ed1e4b0": (
            217,
            "623d2bd6bd3f1cb8dada7070db7e3e4f3d597f980fd2db2f287a85d8b1cd509f",
        ),
        "0ef03ca2b7159f0ab106bf6a5e3640d485a3a67f332d6b31be1458660e3e151a": (
            218,
            "615b94b4feae399d21437044aeaa52abc2e03c39e98af2c2612dcde4217abc41",
        ),
        "5f89754de3fae36a3f5b4f7abaae3cea9d5393750ba9bb7201c78e7fc4069fe6": (
            219,
            "513bff80d2d6f1f76c6952bc690ba5d3116880f30053fd39b26c965049aba83f",
        ),
        "1762585eeb7bc6b7a4d4fd255ea61f09de0e180543b36e2bf12281f14f451030": (
            220,
            "70716ba8a57ad7e941b233cd80095476d5e17a50388fedc5eca6105d33021a0c",
        ),
        "480e8f09a657ad2b472aa5665297e75172bf4cba1f9d1e70f85168c02a51ab27": (
            221,
            "a634b6aceef00f05f96707adce3beca263260c63039843c6ce1bd10ff43a3ad0",
        ),
        "c213f825c0d8dbc876c4eac49d4d8f225a0d030fd082ddf2ee376b79cbd2e9fe": (
            222,
            "a7e359c81bdcad77387500b0294ae62fdd7b33df5cfc8169ed28d99488209566",
        ),
        "012113b8d39b87bf39d4f3202481ce102311bc38fa364b66cd59d067446ea39d": (
            223,
            "f1e1dd5d5ebc7890bdaada26bc32b31c2b2592960d687107b852b2893f49098d",
        ),
        "edb542608c8c13836d1913a60d2b383052d4e7542d912ca80a291b8577f938f0": (
            224,
            "6ad61c499da14ad88632e943e7ebf7cb8fd633f6e7a855fb7edc888f001b5c16",
        ),
        "34e3c9688b25694aff4c5ff8ddedad708d6a263abe15626f0906b101aa484872": (
            225,
            "8f8b1cc60676dd0f9e7407541be5e8ccd2e2747fb6ce476fe7a70d57f985b366",
        ),
        "c4de700d7e23f37c79859df1940a479b8c6dbf067f6be0b795a6df57a30fb7f7": (
            226,
            "4b754ba591c9ba062a28b6aee51eeb27d38d0c138e65a57e2a45da3cee0a7fdc",
        ),
        "4e77a378f99a417805dbaca3c3601a1254576cc9846e622379ce76cdbe08e6fa": (
            227,
            "b0aacbdd8f2d10c4915e9531a133249b7bda700cc72e0d8766e7e7a8cede0a40",
        ),
        "7f5ef6a28456ce4ac20331e996a558e385927ac19b319116b8e1c7b1682e189c": (
            228,
            "0896b12a3c3552c1a75959859deb6ec2d0d2b33530edbaf1c11fd8c8f1bf8ec2",
        ),
        "029c8cd5e2b7d72d509928ad8df9b29d693e3787b8652f7cf3655989fba66df1": (
            229,
            "bb4f3c28f69f63fa6e9c1c44b41b1d872baea76e4a572559dd1d24e18090be47",
        ),
        "c961ce94e0df981ccafc19fbaa7a397156c678d09ce63aa9961ead3169b1f733": (
            230,
            "1928126607c1b8251920c38cca5924c61cbe6a60da7e789043eb09afcf8dbb53",
        ),
        "e02daa03858622946f493eb22f3b7f0097a49293d44e91290f2e4a50524aa6b8": (
            231,
            "0b3439307a1c1aef1f440c5f0872b4ecee132ea812bb24209e523e493f805d46",
        ),
        "3d478b90fdfcd5aea22703d4eec1371d6563d9d8e670e91b6f1a7f8f7b9b9a4c": (
            232,
            "b91e927bfc3169c3ed3b160e490cef03c3202a840cfa3679eeaf4af9cdddc166",
        ),
        "9644056ac5adce3b7be79acf1641a267aa2852ea2f0b0512b3ee13f3949340e8": (
            233,
            "e7b2d7b8fa9c70508b265d1a5ae6bcb7e09d2b275d6e9d3183f7df9825aba8a4",
        ),
        "6e60c72c1b41f18a18811a5d3f32693f56223b97c4ddc10ad66c08060ecde01d": (
            234,
            "98707f5d9a5614183cfd990be295884f6bb7eebba43025d32eb38207f15720a6",
        ),
        "6c42d511f69a221aceaab7197b871007b46b13a1ded09baae642f027f44a761f": (
            235,
            "2d8aea7b03ad890fbd672895ec9b42c0761eb760558ec2186a21f479b620be1b",
        ),
        "6d30f9338d5382499f678c852bea47c66ebc6e5cadda6dbba3a22f5ce2fb7ed6": (
            236,
            "a1683aded58f07c98df45483323cfe13e5350795068e9a9fba4e379f8ad5064c",
        ),
        "ef1914bdb98ffe377e2ad7194bf73cb9be6afd0db3ab5dcef0991daccc5f55cc": (
            237,
            "77e057acbdcba9a31f91f149546607bc02d7f48062c7e2aab098c63f9a7e7e66",
        ),
        "3f199f51272edc5e51f5e3185309f36028e6214b614751f25447b7ee6cf39c4c": (
            238,
            "b13c67c92ebfa2d4be0b2852a60ba1071cf843fa92da80c464d7d8e6c440c0fc",
        ),
        "108d5bbcb560892e603d3937fca37aa80ad56e78d61d3052c0dd3662f386a3c5": (
            239,
            "58ae63bd178d9e5ef363035e675bed054846c4728425f1e42dcc803c0f109aaa",
        ),
        "3bc5d4b156d4b71c4545f6d212396d5039f1a458a569caead3c9a9fa8e39ae1d": (
            240,
            "d1bb06f63917fe6e2b140916b1c3ba0107b3c7bddad3da90c6d7edabe424d846",
        ),
    }

    @classmethod
    def _pre_move_digest_mismatches(cls, raw_steps: list[dict]) -> list[str]:
        """Return frozen pre-move entries whose order or body changed."""
        by_key_digest: dict[str, tuple[str, dict]] = {}
        for step in raw_steps:
            version_key = f"{step['minimum']}/{step['id']}"
            key_digest = hashlib.sha256(version_key.encode()).hexdigest()
            by_key_digest[key_digest] = (version_key, step)
        mismatches: list[str] = []
        for key_digest, (order, digest) in sorted(cls._PRE_MOVE_STEPS.items()):
            found = by_key_digest.get(key_digest)
            if found is None:
                mismatches.append(f"{key_digest[:12]}: missing")
                continue
            version_key, step = found
            body = {field: value for field, value in step.items() if field != "order"}
            actual = hashlib.sha256(
                json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            if step["order"] != order or actual != digest:
                mismatches.append(f"{version_key}: changed")
        return mismatches

    def test_shipped_steps_match_the_pre_move_digest(self) -> None:
        """The split shipped steps keep their pre-move bodies and order.

        Every entry the move relocated matches its frozen order and body
        digest; steps appended after the move are allowed and keep their
        own contiguity proof in the release-file order control above.
        """
        raw_steps = self._shipped_raw_steps()

        assert self._pre_move_digest_mismatches(raw_steps) == []

    def test_pre_move_digest_allows_append_and_detects_changes(self) -> None:
        """An append passes; editing, omitting, or reordering a moved step fails."""
        shipped = self._shipped_raw_steps()

        def fresh() -> list[dict]:
            return json.loads(json.dumps(shipped))

        first_key = f"{shipped[0]['minimum']}/{shipped[0]['id']}"
        second_key = f"{shipped[1]['minimum']}/{shipped[1]['id']}"

        appended = fresh()
        appended.append(
            {
                "id": "appended-after-move",
                "minimum": "0.91.0",
                "order": len(shipped),
                "class": "manual",
                "title": "Appended after the move",
                "adoption_steps": ["Adopt."],
            }
        )
        assert self._pre_move_digest_mismatches(appended) == []

        edited = fresh()
        edited[0]["title"] = "tampered"
        assert self._pre_move_digest_mismatches(edited) == [f"{first_key}: changed"]

        omitted = fresh()[1:]
        missing = hashlib.sha256(first_key.encode()).hexdigest()[:12]
        assert self._pre_move_digest_mismatches(omitted) == [f"{missing}: missing"]

        reordered = fresh()
        reordered[0]["order"], reordered[1]["order"] = (
            reordered[1]["order"],
            reordered[0]["order"],
        )
        assert set(self._pre_move_digest_mismatches(reordered)) == {
            f"{first_key}: changed",
            f"{second_key}: changed",
        }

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
