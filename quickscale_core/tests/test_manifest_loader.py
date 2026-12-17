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
    #: keyed by version key and captured from the pre-move single-file
    #: declaration. Steps appended after the move are outside this map by
    #: design: the append-only declaration grows in its shipping release
    #: file without invalidating the proof that the moved steps are intact.
    _PRE_MOVE_STEPS: dict[str, tuple[int, str]] = {
        "0.89.0/sa192-shared-design": (
            0,
            "1b3df25ce41ca6b8d68d3f75ef780720cb0ae0c52f6b02af66a0097c798a7481",
        ),
        "0.89.0/sa200-proxy-trust": (
            1,
            "b375eb8a3c2b33de380ea2643219924630b5f925461fb0d40176a235bf37196b",
        ),
        "0.89.0/sa201-throttling": (
            2,
            "7c33f3b04fd6ed396d8144849cb6c517416be845ed986256d81fa51add7f1f84",
        ),
        "0.89.0/sa206-runtime-settings-facade": (
            3,
            "13334bbf069ef209de069430e56fd1e8edb208cba3f1c443d2b909822d0da370",
        ),
        "0.89.0/compose-frontend-install-retries": (
            4,
            "9dd74a6f7432d6b4c772399a4a20021cb72af95a2fa979cec297515f9d6cb0ef",
        ),
        "0.89.0/sa218-drf-error-shape": (
            5,
            "73f28d120fc647e1e8c1180c0175716ad491784c2b4c2d2a67ead0fce4d3103b",
        ),
        "0.89.0/sa221-identity-stem": (
            6,
            "4889ba86ebfdae7beba19e289821eb2895b85322754d1c295bb1bd1ab757c977",
        ),
        "0.89.0/sa225-vendor-secret-compose-route": (
            7,
            "28cabcd9d5cc229f3fac1aa45d186ff3d9690d27f30f97ee1cb3c8802a9b35a3",
        ),
        "0.89.0/sa225-vendor-secret-build-placeholders": (
            8,
            "c75ff708bc343a3bfb2286654b44445e77ac811337b184a41fc61da0863b2b9e",
        ),
        "0.89.0/sa225-vendor-secret-route-generic": (
            9,
            "baa36c30e24cad703c272b30e6f78f883e9362cf836e687f47b864f981c6b523",
        ),
        "0.89.0/sa225-vendor-secret-skip-guard": (
            10,
            "d019c777f2097a7b778d9feef8e2e2e4b80190d770f518627146e9bc297b3147",
        ),
        "0.89.0/sa225-generated-ci-test-credentials": (
            11,
            "d411978d22553fe435096b71f7a0db997f1a64d0de1bfa8eb64343cbb7c62eef",
        ),
        "0.89.0/sa217-settings-schema": (
            12,
            "289eced6133818859e5f629e08415b549add576a008e4b9b91905057cd62d21f",
        ),
        "0.89.0/sa223-theme-error-shape-v2": (
            13,
            "ee031259628758ff600c2fe0e505a6135fa82406babdd61888470cf45f932a06",
        ),
        "0.89.0/sa223-theme-error-shape-social-v2": (
            14,
            "3b38516e3513467f0bcfa1b3752195ab31e023d663d15a5b9a66e158e881c084",
        ),
        "0.89.0/sa223-theme-error-shape-forms-v2": (
            15,
            "c6974a8f5df189ec5acbaaf91816c0510d6ba1dae5512fe61c09a4e84621d9bd",
        ),
        "0.89.0/sa223-orgs-url-mount-v2": (
            16,
            "fe36525f6533113924827cc76a8e6af525ae79a3f951ecbce6b0d03a613db68b",
        ),
        "0.89.0/sa223-billing-url-mount-v2": (
            17,
            "60e0a4711388d5f16574f69e578ac9396322e1c5b8c20bf2f82f2bc3ee3c9797",
        ),
        "0.89.0/sa223-crm-forms-url-mount-v2": (
            18,
            "4bc5628013f073d3cce0161b409b3a2fd4012d6415a5382758bc533efd2d69f3",
        ),
        "0.89.0/sa219-orgs-mode-setting-v2": (
            19,
            "0afe5f045418e65348c8ba738bde8aa563885b6fc7f52c67918fb36e390ca144",
        ),
        "0.89.0/sa219-module-enabled-flags-v2": (
            20,
            "a031e60d8692493962d3457501f285fdd0a0c6384c2c0da050101bb5d7d92afd",
        ),
        "0.89.0/sa219-foundation-enabled-flags-v2": (
            21,
            "ae0a4c657cb612a84eedb88841919163810bdb18745a80b69d33727ceff55692",
        ),
        "0.89.0/sa217-schema-import-exposure": (
            22,
            "b83619aa2161b43f8d04acd19d802c591d0786c0277a50072a5876d3cd4ad205",
        ),
        "0.89.0/sa219-discovery-seam-producer-v2": (
            23,
            "2fa44d012884f67cc76cbc1efdd3682e16c16db2cf0dad7076a0c4d1161befbd",
        ),
        "0.89.0/sa235-module-shell-routes-v2": (
            24,
            "1d9f15b77a665daefb97d63c88c57ee915210f23d967b72802ff07059a2c6af8",
        ),
        "0.89.0/sa235-context-processor-billing-urls": (
            25,
            "edf77f6cab5364e30249befaa4f60d723214d2c6bd8f4f94c6a55829fd49a169",
        ),
        "0.89.0/sa219-billing-projected-secrets": (
            26,
            "dd1bc345acea6ee1cb2b3f56ad450dd7a69530523c7945a438bd952c9e5d83bf",
        ),
        "0.89.0/sa226-org-role-back-offices-v2": (
            27,
            "6d91bd14ef4b60717d6241692e956a2f3f4dc10316a657f6079fa587c3956009",
        ),
        "0.89.0/sa214-design-layer": (
            28,
            "6b816f2e807c87d04ce54b56e9e79b9662874440a5f3c8eb54dc378b99d721f7",
        ),
        "0.89.0/sa251-billing-async-payment-events": (
            29,
            "c4b6ef11f378a1ec55fef75e7a078fc98ac8f7de8a86e8b8d362e65aa5f2fb87",
        ),
        "0.89.0/sa266-command-flags": (
            30,
            "b3faa7baefc40bf73fc63e443f89da0e4f06435dc0fbb550c1d7519509b74683",
        ),
        "0.89.0/sa258-runtime-seam-tag-v2": (
            31,
            "620598786405f81a24aef1ce08055c200e918fbc237da1c50b54b5a1c31ad92d",
        ),
        "0.89.0/sa258-runtime-drf-composition": (
            32,
            "d7dfbb51ae06096603828efb481d0a55be8dc7710a8c8b3c1d58884e18a28fc9",
        ),
        "0.89.0/sa258-managed-urlconf": (
            33,
            "6e423af0e90e42b68ab92e5a061310fda1680e5604c00b2f63400c6fdb6a6c3a",
        ),
        "0.89.0/sa262-social-resolution-marker": (
            34,
            "a40575b9b3874f4eb8c2f35c8e1d335612581c2c371ce1994fee7f48dde69c48",
        ),
        "0.89.0/sa253-generated-automation": (
            35,
            "ab2c6220f30355c5a50487dae49ee24391f9088cc29df5891a822c5ff5ff5cc3",
        ),
        "0.89.0/sa253-frontend-coverage": (
            36,
            "e71db0af2ee1a4e81f4a75df1c6f09e02ff5c8048945d37d2fd43cbf41bd7e3e",
        ),
        "0.89.0/sa261-seam-module-api-paths-v2": (
            37,
            "c9db8a6663a246a88f18a64226dc935d814570b2618f0f8fa5b58d407f29f791",
        ),
        "0.89.0/sa261-theme-seam-test-fixtures": (
            38,
            "caa4a49215d88a5ce7e9a2a1ae1177fe7b8dc4c88863a9f542ff4b9740f417be",
        ),
        "0.89.0/sa272-generated-ci-notifications-secret": (
            39,
            "5d979d24db02f4df1528f9538bd27324a43161a2e0d435656204433d34f201f8",
        ),
        "0.89.0/sa276-managed-seam-types": (
            40,
            "fd7328bd22737e51e53b3aae794d5c9b708484136ca6983378e034db75583dcf",
        ),
        "0.89.0/sa276-theme-seam-consumers-v2": (
            41,
            "86e88d8bf093987d5681b4e89e92037e4da2da89a4024867e3cfa18e4ace7132",
        ),
        "0.89.0/sa276-seam-manifest-rendering": (
            42,
            "f5a6c59fd7876cef577bafc7b8b10a01cec58af56780d40bdb1cd4fe67e1eba9",
        ),
        "0.89.0/sa274-crm-theme-stats-v2": (
            43,
            "8851977cd6d0a9814737dab6f43cd38fcbcc864d04ae18ad7edb0491a7e4584c",
        ),
        "0.89.0/sa280-operations-stripe-version": (
            44,
            "5aaf7914056f4ab3f6bb99f1cf6ec48b9c2df27bf4821b7b43bd079bb3506846",
        ),
        "0.89.0/sa289-theme-one-error-parser-v2": (
            45,
            "9ac52f0c02a221b730a88c7fa444f30cf2393ebd3fdba0a162b960b1fc43635e",
        ),
        "0.89.0/sa289-theme-request-client-and-seam-paths-v2": (
            46,
            "25ea8436f19c458252c86787fb11d1e8dd0619a3135606a4f548d15d78d8d398",
        ),
        "0.89.0/sa286-managed-ci-environment": (
            47,
            "03e546e4e1b2a477b47c65da1fa386d9f72679947235d7d9933897ae6265c9c0",
        ),
        "0.89.0/sa286-managed-operations-page": (
            48,
            "1dc7b724c56e8a7f4bb3ae97073f89c920668ceb439e7e114f493e36f0259468",
        ),
        "0.89.0/sa291-declared-throttle-scopes": (
            49,
            "7d13f042b7cd311452651f9713d0f7375bfd6bf61f9a44dc3044ce9d261b0ae9",
        ),
        "0.89.0/sa153e3-public-page-prerender-reverted-v2": (
            50,
            "5595755289c95046c5f597022ac92eaf1be8d46d3258e83f2b824d8a0964ec87",
        ),
        "0.89.0/sa299d-generated-test-harness": (
            51,
            "77873cb0d3870cb3b8f7a47ee11bd1c01df206c8f43c9e043276dde350e46f68",
        ),
        "0.89.0/sa300b-generated-home-e2e": (
            52,
            "dcd8e8eb87032752ec38781bc85c334d4821bd6827daf5a7ec99a4f35ea53ed6",
        ),
        "0.89.0/sa308-dependency-runtime-refresh": (
            53,
            "5561e76666b4d29dcbc81b2097963d1d264c1d0ffbcf7ae7ff799d4639359025",
        ),
        "0.89.0/sa308b-tailwind-plugin-dev-only": (
            54,
            "b69983700b00e0682ffeddad2086782cd184ef2cdd71141730133c5c102db161",
        ),
        "0.89.0/sa306-generated-ci-frontend-job": (
            55,
            "ff7bdaf8958e268d14e6967d87ae97b8fbef655ab14b4157763e9fe922c2a977",
        ),
        "0.89.0/sa306-sa308-generated-ci-pins": (
            56,
            "21d0ec2dec5018cdd2cc4f400a71681539462126e9b74af12e5be9a12ea831a4",
        ),
        "0.89.0/sa312-generated-release-safety": (
            57,
            "9b502d4ba43a31d6945f06890e7f9de94edf4ce042a907bd4c9495fa6c8b2658",
        ),
        "0.89.0/sa327-dependency-floors": (
            58,
            "33b2aaaf280161643677748081ca8cf82b687ad373475ba0aed29e2ecddad97b",
        ),
        "0.90.0/sa486-tenant-isolation-lane-v3": (
            59,
            "31c2c7943f09f0c20128a94c5093d021dda30c77a5cfcc7082bacdb50ee72883",
        ),
        "0.89.0/sa320-managed-module-hooks-v2": (
            60,
            "ee5dacb3dbcd9abdd347c41eda6e2b3495c490ae20b8de0a2f4f3cd16e515315",
        ),
        "0.89.0/sa320b-theme-module-contracts-v2": (
            61,
            "083378baa5b9e0da853328ec442a8edf73227fd8f966eb0a6aa638e0ea4e571b",
        ),
        "0.89.0/sa320c-project-blocks": (
            62,
            "6b916c1b37cf8ce968483ef95eff34846271e28aea8af86017bc05b2679530db",
        ),
        "0.90.0/sa596-railway-service-settings": (
            63,
            "d7771118c0fe886a857db24170322ccc5fc137c016c0d4e413285b8ce9822d8b",
        ),
        "0.89.0/release-2026-10-29-action-pins": (
            64,
            "830bb202d96534b799b99bf58b92e791486353ea3273b06447a35aa05e7dae1f",
        ),
        "0.90.0/release-2026-11-30-action-pins": (
            65,
            "dbbff214284d59a2b61700bbdd3937315e28f5556161a334122c5eca5b6bb203",
        ),
        "0.90.0/release-2026-12-09-action-pins": (
            66,
            "9d391c55140f48a6dfcfebe4ebd4349343f8a79b89ee982a7d02dc21d711f65c",
        ),
        "0.90.0/release-2026-11-30-compose-media-ownership-v3": (
            67,
            "91c2ab62a6fe49453ba85a1560064505d8166099167abbcbf23c5bcb4ee266a8",
        ),
        "0.89.0/release-2026-11-01-ci-env-quoting": (
            68,
            "01bb6b30b04b4a1e7512a962a5569a8354b3ee5ff8b83e76f6f71674475b79be",
        ),
        "0.89.0/release-2026-11-01-tenant-isolation-unittest-skip": (
            69,
            "6cbc7a2a88d83bd592a78ed0ce128ad5b94c66d7699020ba35401bc82bb4e03b",
        ),
        "0.89.0/sa333-react-theme-advisories-v2": (
            70,
            "151243d946131778193f6ace89af63f1125c39a7a2ca0e0138aae0698154cfe5",
        ),
        "0.89.0/sa334a-request-only-shell-routes": (
            71,
            "7a7378df7f7370d74c5febd3b00d4d293928c426d2cfaf7d2b554121124c2564",
        ),
        "0.89.0/dr-primitives-defining-module": (
            72,
            "0ab8aac59b34f6ac36f4abe88d2fd34d24c91588369bd75e95925e9f109375f5",
        ),
        "0.89.0/sa334-5-generated-email-fallback": (
            73,
            "62b4ef47abe54eb672d764b01f1c353c096ceb320b04974c17617f37270d2244",
        ),
        "0.89.0/sa334b-read-only-admin-union": (
            74,
            "0961adfa6896ec2335a29bfe8966cdbe1eead47b06934a26c5f65b143f6ef991",
        ),
        "0.89.0/sa339a-operator-read-scope-capability": (
            75,
            "fbb356c87c39c230601af083e0d1468246aadbac53a7c5a70485b16e9190792e",
        ),
        "0.89.0/sa339b2-purge-writer-binding": (
            76,
            "26568579f4d82b2dda469ff97cdbb7171311a45e9a0ee867541be969ff04b44a",
        ),
        "0.89.0/sa339b-durable-purge-record-surface": (
            77,
            "3761981536b88c67cc67ae993d99a7a2c21c305126cf006c3ed776accee1a256",
        ),
        "0.89.0/sa353-blank-optional-form-fields-v2": (
            78,
            "6b1d919e60a6b07effeb5dd28b92a7ab31db37c0f3eccb32efafd385a3b642f0",
        ),
        "0.89.0/sa348c-session-backed-org-selection-v2": (
            79,
            "c5942d7e7343bdf1b67f4714b8862271e35d70f3c6fd748d56361e36e06da4de",
        ),
        "0.89.0/sa349-org-list-pagination-v2": (
            80,
            "86d03db7b811612463734b1eef0d2d731b5f56631be8d11bea3d1a94537cd98a",
        ),
        "0.89.0/sa339b1-purge-authority-port": (
            81,
            "ef6a6ff5c56ccf10b9e6a42dfe5fda82ae96c653a4945fa82c01d50de2fc7352",
        ),
        "0.89.0/sa339c1-restore-purge-preflight": (
            82,
            "601eda78dbf46d871185fda4fbd6dd2104418a5edf461be1565e8b3e649e0581",
        ),
        "0.90.0/sa365-tailwind4-theme": (
            83,
            "675d08da932051da5ed3eb045794f37151c72ec4cd486578304530575203ff22",
        ),
        "0.90.0/sa367-kit-component-classes": (
            84,
            "bc4e3ea23df568b2129bfce31039afba05ce68ac8ed2d9bc53478c21e35fc9fd",
        ),
        "0.90.0/sa486-env-var-rename-v3": (
            85,
            "62515999482e017a3b4e164b9f64344d68a9d5e6f19ddb387b4714830cf24d29",
        ),
        "0.90.0/sa434-retired-env-refusal": (
            86,
            "323ba90414bfd8aa38a7f374c6fd56b7ae7b05ab27544bcf7029d4de296a723f",
        ),
        "0.90.0/sa454-retired-env-guard-v2": (
            87,
            "1918329e104431dd45ec6a5d24db00190b5f9b64f1c95c8e3c7bcf2b9f7e700f",
        ),
        "0.90.0/sa372b-backups-qs-settings": (
            88,
            "84f0d5ce7492529db2352be8821a8fed4d780b804348239f5a1335db68c4cf6f",
        ),
        "0.90.0/sa373-module-qs-settings-v2": (
            89,
            "7194309bfe05eff4a63a004323125627d8fd86396a7acb57f3e0d19f7285d9bc",
        ),
        "0.90.0/sa373c-orgs-mode-setting-v2": (
            90,
            "8e6f39b551d379cc25d2712a6b7d82987dc6ca7aa0cf57308774f722d411f7bf",
        ),
        "0.90.0/sa373c-sa372a-merged-theme-settings-v2": (
            91,
            "43af01595126b93a513f3939a72e022679a174181a40707941ba9ba8debc7978",
        ),
        "0.90.0/sa373b-scheduled-enabled-setting-v2": (
            92,
            "9c9832cac9623eea85fc0bd7ba0da2e65228fcee7b3c4f57416d595d2928223f",
        ),
        "0.90.0/sa373b-scheduled-enabled-setting-analytics-v2": (
            93,
            "4121bfffa08840b7ea8b6799222ad0eada7c5b8b7ea83f8479125e2e7af254f4",
        ),
        "0.90.0/sa373b-scheduled-enabled-setting-crm-v2": (
            94,
            "873c54770e12ca4bf659c3cb77babe810a6ff1d9009967b5b1fbcc9fd1d76fe9",
        ),
        "0.90.0/sa467-forms-post-redirect-get": (
            95,
            "841a408f04adffbbc12b988037bd9ae7da414af0e6b45ff0cc2291247b468889",
        ),
        "0.90.0/sa373b-scheduled-enabled-setting-forms-v2": (
            96,
            "fcfaea0ed24787f19e2251e833abcdf1b2da5e0424f255ab70082bf7730e0080",
        ),
        "0.90.0/sa373b-scheduled-enabled-setting-storage-v2": (
            97,
            "8e06752d33f208d4a5345505e8cf819b220793a2556e4b307ef15a085d8cd1b3",
        ),
        "0.90.0/sa373a-merged-theme-settings": (
            98,
            "e94b21a9f1b1b9a646f2dbf3b9b9a1a91d7198bc7383e6b39b52fb7e7108ca34",
        ),
        "0.90.0/sa486-merged-env-names-v3": (
            99,
            "d27656ea7feb179996259897711bf96ec36e74b71af006a518749f651ca7a1c4",
        ),
        "0.90.0/sa380a-seo-context-builder": (
            100,
            "ef201cca811d15ab99042afbc34ef87f94ecb3473972a0198c6e9bb0a2bb07a2",
        ),
        "0.90.0/sa388-ui-kit-lockstep-v2": (
            101,
            "e14af46478f496fb8b96310a2af302f9e09ace86012838b8d92bbf33050b4af2",
        ),
        "0.90.0/sa380d-spa-public-entry": (
            102,
            "d7dccedf3949e7eb0043b0754693c029e7a4670e9a9c7f7e34983dee63b8f6b4",
        ),
        "0.90.0/sa389-ui-contract-kit-stamp": (
            103,
            "ff55c2d991953513e2fa6ca64c7f66f946d1f4ab30d3372123e50cdc39181e3a",
        ),
        "0.90.0/sa376b-kit-base-shell-form-renderer": (
            104,
            "255d04ce55f148e2f09cdd64cf5907a1924a495bae8a845afb95836ab8d7afbf",
        ),
        "0.90.0/sa384d-social-server-rendered-pages": (
            105,
            "24d6a7843a16f187bdeb90726383ee7c804e43e82ed46503a93869779a28ebbd",
        ),
        "0.90.0/sa380e-base-html-seo-head": (
            106,
            "d2e146c2ce1407abec0aa1dd6a42b44502fe048cdd6089ab5ec4f5afa142a11c",
        ),
        "0.90.0/sa377a-kit-csrf-alpine-csp": (
            107,
            "23a246cfe4e54f145b44083bb84f4aff9e2fe596b49ca3cc9764f2301cada6e7",
        ),
        "0.90.0/sa377b-strict-csp-report-only-v3": (
            108,
            "d401589bfcf57f881457cfd8d60a6da99627d307cfdabff6221bf93dd1173aa4",
        ),
        "0.90.0/sa377c-strict-csp-enforcing": (
            109,
            "1e893251f74e147c1b2e9afb7a5a1a2dba77e3d3e70d1f0e0ed507a0caf7e465",
        ),
        "0.90.0/sa377c1-strict-csp-enforcing-alias": (
            110,
            "451df837334323ec91908149d31ec0c06a0967a54b9790a9de20bc76670adeae",
        ),
        "0.90.0/sa496-media-csp-origin": (
            111,
            "a4bd2b77eb8a14357b6beaf800ecc0d926306572e1ba9e861b7d2fe3bd58676b",
        ),
        "0.90.0/sa496-storage-public-media-url": (
            112,
            "da7b27adfde6216071fa6eca2e7d965c3b44a14c7315fe697c5afc579d95c73f",
        ),
        "0.90.0/sa496b-storage-media-query-fragment": (
            113,
            "a041a15ad7652c762d033e714f5cb47b6f2b2e231c663da2f47321b41dd87779",
        ),
        "0.90.0/sa496c-listings-media-fallback": (
            114,
            "1c4f36ab91bfb29f7d64ac64041be61cba6f8c2a10c4944debc4f605ba4914ff",
        ),
        "0.90.0/sa496-listings-public-media-url": (
            115,
            "20283bf440da43cb3496836b1c3cd703167e085b080e510d014783278fbb6da7",
        ),
        "0.90.0/sa379b-generated-playwright-checks": (
            116,
            "8ba7b4f61e4bdb00fab8eed5184af2b79453de7f16c832db95ad25a9addf2c04",
        ),
        "0.90.0/sa379c-generated-shell-failure-detection-v3": (
            117,
            "1dea381c51dd217ec4827b3b0b993a87cdd1ac1f6c993d60ccdef46777275b7f",
        ),
        "0.90.0/sa381d-blog-public-page-state": (
            118,
            "1d5f5affa6bdce4903de7c42e0ebb4cbc610514e6c10b885cc790f733f709985",
        ),
        "0.90.0/sa384e-kit-error-pages": (
            119,
            "dc048cd1174ee1065dbf99e5d2472a5401f3377dc1187deeffa9f91b4cd7228f",
        ),
        "0.90.0/sa383c-auth-flow-browser-checks": (
            120,
            "8b69f1f35efa4c95497819c70a229256bb8f47108547ee245877f25bdb676fca",
        ),
        "0.90.0/sa378b-htmx-middleware-v2": (
            121,
            "0bbd164794db6b10c59dd9e865717c57fba5d9dfdca553527c2433cb313f01d4",
        ),
        "0.90.0/sa382c-generated-widget-runtime-and-listings-checks-v2": (
            122,
            "0a2b63293c1bb2abdb0684669292d8b696ff567771503451d99c276206344bf4",
        ),
        "0.90.0/sa390-spa-retirement": (
            123,
            "4f71f66815f559ac2dad2a6fa976e5be6a27d5c0ef38cea05b54918177b0fc65",
        ),
        "0.90.0/sa391b-island-convention-v2": (
            124,
            "a966a027aca64340dea22bcf3636a8c59ec8b85feb293c6b2d5d8a65089ca4ed",
        ),
        "0.90.0/sa391b-island-review": (
            125,
            "efc71077c0f7de1e24a055b978c83713161276b473bb53013a161a55abfa656c",
        ),
        "0.90.0/sa390-sa391b-merge-integration-v2": (
            126,
            "e53f05236b2fb697ee65a299d029fb1c36453502e39af7be1ce10ca613f8e356",
        ),
        "0.90.0/sa392b-dark-mode-shell-v2": (
            127,
            "0a107ce7c933d64d4ec9c5532a042c2628b2198677c84520ca1ee1f1d43b1ef7",
        ),
        "0.90.0/sa401a-generated-performance-budgets": (
            128,
            "b80f82ec4c80fc7f03c49e7c9f30cc781ad9b42178ae38edfdfed26c3575c6c9",
        ),
        "0.90.0/sa401b-generated-lighthouse-budgets": (
            129,
            "a3a522ca363e0acdd5cb5b078eb412f44bdbc4c90cc036650e56f8280b0ec4da",
        ),
        "0.89.0/sa404-extension-helper": (
            130,
            "2b198bc56059e8087d3e8642b06786598f50be7c7ab3fe7438c759b493028e74",
        ),
        "0.90.0/sa393c2-kit-button-default-type": (
            131,
            "aae04fedc0a4f20a71d6cc4aee6df5720de11e7125d0864201db72e18c79eb03",
        ),
        "0.90.0/sa402-public-caching-helper": (
            132,
            "ca5111998b865af46a0d041c0f7d3c9d677a7d582b119cc481f5555962e5fb26",
        ),
        "0.90.0/sa394-gate-fixes": (
            133,
            "1c584f8eb5f031a3fdd864c532153663cf4f6a4801a3d0dac8d935ec059a7323",
        ),
        "0.90.0/sa413-log-redaction-v2": (
            134,
            "34f2ee134f254f4fad6f8615c2230d911b0ae8178d8cc52427380324db4438f1",
        ),
        "0.90.0/sa414-generated-vitest-lane": (
            135,
            "64814214f2f9c4087645bcd4120c148537748a19d0fa378f075fedf692957b08",
        ),
        "0.90.0/sa408-lifecycle-lease": (
            136,
            "f9e32ce476f31a4036bf9b870d74fef5aeec1d21753583d5a0dfc49ef1f78b58",
        ),
        "0.90.0/sa444b-purge-journal-retirement": (
            137,
            "19d809232b4fefc94721c4db8f068f1c9031a24081e6c9584b6899bb06972ccb",
        ),
        "0.90.0/sa415-kit-shell-fragments": (
            138,
            "a0598dc8a4861ef8c9b3c95927ffbcc1aa053c8b88526caf4cfd7f498aadfc16",
        ),
        "0.90.0/sa417-view-as-banner": (
            139,
            "c605125d8fdd7fd81d9627a89a8de7e892ca9a62c0ce38c009680246d838dea2",
        ),
        "0.90.0/sa424-retirement-reference-cleanup": (
            140,
            "67517d17429482deec2cc010b33f9e27a75a1aeddf83740b76f3ade1a38a818a",
        ),
        "0.90.0/sa436-purge-history-table": (
            141,
            "4152c00ce828a1911fcf1f36757168b3e3ab8029b619e63bbdd0226f62a88bbb",
        ),
        "0.90.0/sa437-in-place-restore-purge-history": (
            142,
            "6f662134272806f6c8436e72fdf3a0d6237d5ccf65bd7f0301fee31b331a70e9",
        ),
        "0.90.0/sa439-purge-consumer-declaration": (
            143,
            "53f980aae7a0b8bb1ea488ce7c4e7cc68ea86a666f0c42a1dd65788669508ff1",
        ),
        "0.90.0/sa453-restore-lock-release-completion": (
            144,
            "6a158cedd93dd8955e8fbc1451600ad869c9f1c0abf241b7ffaaac1aebbe7bc4",
        ),
        "0.90.0/sa465-stable-collection-ordering": (
            145,
            "e6863c8f911f8600d156233f01edebb1ea8cedf335d041900ea4d052659d73d9",
        ),
        "0.90.0/sa470-restore-replay-marker-reconciliation": (
            146,
            "44519183a8d045acac48d28fae5a26904b03c05c62abff039dabcf30352ea176",
        ),
        "0.90.0/sa470-restore-reconciliation-orgs": (
            147,
            "2a3fcbd420ea89e19eaffc3a98172cdf0d6822feab47ab46f34c3324b9a11464",
        ),
        "0.90.0/sa479-orgs-restore-lease-finalization": (
            148,
            "e96b2726276aed3cdbe3edbc7ef46be70e819735bd08715c6cf968bc047b4465",
        ),
        "0.90.0/sa473-restore-retry-supersede": (
            149,
            "c706c78db40baf7e9bc064c0abb59480120fec4a2701c222c1b7f76791d88d6a",
        ),
        "0.90.0/sa473-orgs-restore-attempt-supersede": (
            150,
            "3cdca9a3147279c2a697444def78ef4ef2ec043683b78a393c561633c609429a",
        ),
        "0.90.0/sa473-orgs-restore-retry-guidance": (
            151,
            "00dcada1ca5ee825f0d795bbd780aa3c94542b5dd9591a0b9acf4d6daf44ab15",
        ),
        "0.90.0/sa473-orgs-restore-diagnostics": (
            152,
            "3a3bdb127f2741c7800de13908b121d0fd5397753a4b2eede7e9ad46f23a09ad",
        ),
        "0.90.0/sa473-orgs-terminal-supersede": (
            153,
            "c9e6c2423db4f4466300c51688102b177274833e84b840918e72e53e085cccdd",
        ),
        "0.90.0/sa473-orgs-restore-chain-preflight": (
            154,
            "5c2818e0a841c4bfee7db1a7a55cac07eb0197beab54ebf72ca4801a6bb28fb0",
        ),
        "0.90.0/sa473-orgs-restore-chain-report": (
            155,
            "1622e9ab365d090fc9d48a6da07b412bf19eb4ccefaa8f93e7ae8b2aecda6236",
        ),
        "0.90.0/sa473-orgs-restore-finalizer-order": (
            156,
            "e06a155ee017a39149efb646a28ba5647027488c46f0b32302584e8ee5ca1728",
        ),
        "0.90.0/sa473-orgs-restore-finalizer-order-v2": (
            157,
            "5c502c77fb6f81f64ace307ed651bc6efadd6f4bd08c20062c315dd37b203485",
        ),
        "0.90.0/sa480-required-generated-lockfile": (
            158,
            "04a645d8da0b0747d90f3052d8f29449429ff574741430920f6f1c33142f0da6",
        ),
        "0.90.0/sa481-orgs-admin-scope-v1": (
            159,
            "bfc71629a44e6f79ea36946eee7b0d3c245e00dc1805effa3439ff0deabcf939",
        ),
        "0.90.0/sa487-manifest-dev-proxy": (
            160,
            "f62ec59cd8096cf31d70a3d761e362cea9021964ca1f240eb3ffb66a875eb67b",
        ),
        "0.90.0/sa494-local-settings-build-exclusions": (
            161,
            "dd69792a26315b1de15c107f976e73d9f8319e9c6c81cef71bf3e4820274bad4",
        ),
        "0.90.0/dockerignore-nested-node-modules": (
            162,
            "60adb964669d8dc053cdbf26de3816f2c5473124da3b9309cd856d206788c1fb",
        ),
        "0.90.0/gunicorn-threaded-default": (
            163,
            "b8d40894d4b333f9acdaf645abffc55cf93d375327034488c0b39bc545b3702e",
        ),
        "0.90.0/sa484-runtime-privilege-owner": (
            164,
            "78223933c911729259de0efb03b987ef3b828f0700e515bd63e35d30c0cbb2a8",
        ),
        "0.90.0/sa484-orgs-privilege-owner": (
            165,
            "a4792066f5e045f53b17585a977d5356199d1fc876086f1eac395367c7e5e027",
        ),
        "0.90.0/sa572-serving-process-boundary": (
            166,
            "32b7a056f4890b3f7d6b3ef6dc0eda8af1a8902816950e08ec02e6cbd1c876d9",
        ),
        "0.90.0/sa572-backups-maintenance-dispatch": (
            167,
            "cc4251659cce7c0524b470937e6de97b28d11ddc42cac210715dec224976737b",
        ),
        "0.90.0/sa485-runtime-role-provisioning": (
            168,
            "c448297d91c5bbbaafaa50493e7e8879811b53e088db0d75e13d3330b22b980f",
        ),
        "0.90.0/sa486-runtime-database-selection-v3": (
            169,
            "b898fe5d6856a88984930c0a0efea4b3e84ab523595a5f4b42505150294f8980",
        ),
        "0.90.0/sa486-launcher-environment-contract": (
            170,
            "e133a2870579444484025aa0c352987098c4250506ec61819a35da61f2f7eb61",
        ),
        "0.90.0/sa486-generated-settings-environment-contract": (
            171,
            "34c1293dd25639862c82bb08984d56f6285fa3421621e8354e928ae36f9a6f7a",
        ),
        "0.90.0/sa526-backups-catalog-identity-guard": (
            172,
            "706af9f619706799441b81c9331fac5b3feb09f6e4c6319dce0fb7c7a4f321e9",
        ),
        "0.90.0/sa493-gunicorn-access-log-policy": (
            173,
            "2db5a2e57623a3dff1c0c3bc527d375a833803d6be96969195ecac6561b56f7d",
        ),
        "0.90.0/sa493-gunicorn-logging-override-guard": (
            174,
            "49b9e07251f5a9dc1ea1a49a46e5b179c89cbb16b5988669e01d102818de667d",
        ),
        "0.90.0/sa493-gunicorn-logging-override-boundary": (
            175,
            "42f433383d0fe5795c54c08c41892c11cba3939da828297492779c0fa9d519c7",
        ),
        "0.90.0/sa495-readiness-cache-bootstrap": (
            176,
            "cd52ceb88463f8657a20930de903806fc8c9f494689349ae05ca21a8f007590a",
        ),
        "0.90.0/sa495-readiness-wording-v3": (
            177,
            "3feec32c84b99d7b1a618cca1f5c677a53dabe73e220480381151700722bc3c7",
        ),
        "0.90.0/core-restore-diagnostic-withholding": (
            178,
            "0637fa3fe6bc65e50fe936ae8a439a1bef9853f6dcafef2cae118d417850488d",
        ),
        "0.90.0/backups-restore-diagnostic-withholding-v2": (
            179,
            "8521527d566bfc8a3c2fd93442eae3ddc95a88827b817ba83abb6f536fc4ff46",
        ),
        "0.90.0/orgs-reconcile-diagnostic-withholding-v2": (
            180,
            "320769dd2484da340ba5c81e2fbeffda5648194d0b5a1fe6bcf6e25d7b9dfca0",
        ),
        "0.90.0/starter-account-links-by-route": (
            181,
            "31369a3906f2b7d2d2a13e048cb9c0bf48c98a9f01515d3b490380d4106f3975",
        ),
        "0.90.0/starter-landing-metadata-classification": (
            182,
            "a1663f0210c41be2f943911a7a055d6fd6d2aea440bf2b3132627556f51e00f9",
        ),
        "0.90.0/sa516-native-migration-privileged-mode": (
            183,
            "ec2ab9848ed254e8285be5e92b4310d52ec9f40d9b0b462912801a1cb26a4f8c",
        ),
        "0.90.0/starter-rendering-readme-guidance": (
            184,
            "c7e2793d0777e77ad733555dbd84fcdeddd0445b0724fb3b736f47e26eef75f6",
        ),
        "0.91.0/readme-railway-and-starter-guidance-merge": (
            185,
            "202cc42412f4ab35aa93b951307fc3054522a2a1f0b2cc992f314af18e9e4d26",
        ),
        "0.91.0/sa566-bodyless-json-input-policy-v2": (
            186,
            "fdddd24d7f7e19c5392035975f039e0158e3a381d2e732eff65a7161714a7dfd",
        ),
        "0.91.0/django-free-log-redaction-policy": (
            187,
            "c28a5d339dd22fb289719b94838e1c7bf4518aea0d0ac3732ea5df91286be873",
        ),
        "0.91.0/sa507-removal-recovery-ignores-v2": (
            188,
            "834c99458e7c63dd3297457d9835b8003c1a995ecef92d9dc480147a770d000c",
        ),
        "0.90.0/sa591-serving-strip-declaration": (
            189,
            "cf623f9cab940026b1fa91c93b725c3ea3960c3a4bbde99861e41900d296ff92",
        ),
        "0.90.0/sa591-restore-gate-command-error": (
            190,
            "6ec44c3bb6a560d248dfdcfbb9ccd4495fc4c846625f184142f108031bf9356c",
        ),
        "0.90.0/quality-refactor-core-runtime": (
            191,
            "b9aaddcd849ca5e86a5fbbb0a6e2c6bcbb36b2c46eab7de91dd5ea11d9c7de6b",
        ),
        "0.90.0/quality-refactor-listings": (
            192,
            "c2a6a0e389059c309d6bb2e758e78c04c2b00f481830665ff1b99f4dc9fca00f",
        ),
        "0.90.0/quality-refactor-orgs": (
            193,
            "f79732c754145da14045c834de9fee5544e9a3d768750db43c5604e9d430e6b6",
        ),
        "0.91.0/runtime-request-redaction-merge": (
            194,
            "3d2ee3d35cbf993911f870740c1535b660f15bba4a07484555b289d7d68a9e8f",
        ),
        "0.91.0/sa482-lease-only-restore": (
            195,
            "6a176207c60ac06c51e0cdc8e9dc1b665c28ad7b11400489b9c150f41b237bd1",
        ),
        "0.91.0/sa482-orgs-lease-registration": (
            196,
            "9edaeff06b85ebf7b41768f66b564f88930376fd4d27dbbfe2f731041e8358b0",
        ),
        "0.90.0/sa599-generated-lint-contract": (
            197,
            "41b207981c5a717d58a9c82c9d61798db97bc85611df5fb35a2e93b983f9f8d6",
        ),
        "0.90.0/deploy-serving-preflight-launcher": (
            198,
            "302c86233819e2f0bf0187dd486b33c62f76447e5c4deb6ece76c1b515932214",
        ),
        "0.90.0/makefile-prod-local-rehearsal": (
            199,
            "3a0947f179981cd453fe894163e49a0feb341534d437c4d5867afe0093e7ac1e",
        ),
        "0.90.0/orgs-admin-render-in-scope-v1": (
            200,
            "b855cf0f73d4de5a3239e29a2572fec9543fbacd42f8864fb9481a470862e0a3",
        ),
        "0.90.0/console-backend-skips-error-mail": (
            201,
            "92efddc5fe0a116176fdd7ba9016da768222289c4bf6f2cc27453f77b7d9455b",
        ),
        "0.90.0/react-lock-advisories-2026-12": (
            202,
            "c743e2bec9107bdc2e3c939e1b0dae541770d87815e9a06ba4e5775e8128addb",
        ),
        "0.91.0/merged-ignore-and-redaction-resolution": (
            203,
            "e990c5638497585a2d43bb3b85e36d29eadae2172a1b307995ca10c8ef1f9e9b",
        ),
        "0.90.0/runtime-logging-redaction-split": (
            204,
            "6d95afdefc1695bc60bd63444c05439ff1a5ff6ef396407ad280c6f7de9411ca",
        ),
        "0.90.0/orgs-admin-scope-split": (
            205,
            "e1ec6d6e8430d14d628b59aff0f708148235fe2bc41aa8b4780a425feb0a9b10",
        ),
        "0.91.0/posthog-frontend-sdk-refresh-2026-12": (
            206,
            "dd7eec9385371ea7d62f98bd619b77013ec5f8e1ec676428044a56f73ccb9692",
        ),
        "0.91.0/analytics-blank-distinct-id-never-captures": (
            207,
            "225c22a615767a4486d4da4790545fc32ff935d15cf6c125c3a8d48382f6e1d4",
        ),
        "0.91.0/org-invitation-locked-transition": (
            208,
            "40fcdbd7b6aad175c0ca19d7f051ff3a680f663e8ae0f2c84f8978412347acf4",
        ),
        "0.91.0/org-slug-promotion-atomic": (
            209,
            "24c89d1025d1865ebea93c19d7a560075c2aad288012a8e5c9592f71d7a6fb93",
        ),
        "0.91.0/forms-scalar-field-contract": (
            210,
            "6a988053ba5d60aee2ef2028f3ab61012e7d45f576101cf8585e38e02adc6152",
        ),
        "0.91.0/forms-field-feedback-contract": (
            211,
            "0435f6607a99b70cd80e8793399345670c966fad93d49eb0179060716a7b210b",
        ),
        "0.91.0/forms-retention-bounded-batches": (
            212,
            "adc9a99693f53866c06cfaef4fb3ed2f1c0247c36dfe2957b58c5b7b318ce966",
        ),
        "0.91.0/forms-analytics-request-policy": (
            213,
            "2768dcd4f865e8e6bfde5df6ba7062d010a0c4efa1419ddd83fb4662a0698f0f",
        ),
        "0.91.0/crm-nested-note-object-validation": (
            214,
            "5771c1e7b4c7487f6c8bda64d5a7787962aa004879726f7d06ca3755e16f25aa",
        ),
        "0.91.0/billing-pricing-public-metadata": (
            215,
            "c0f77d9cb982dd18e1d14579f54ae3df9dc3d4b5e511cd789670ef2bd5147f81",
        ),
        "0.91.0/blog-media-insert-compensation-v4": (
            216,
            "5a097ec427f1b06cf09d1742b6759f2810bf202f1be883880403f511399046f4",
        ),
        "0.91.0/storage-guarded-exact-write-incarnation": (
            217,
            "623d2bd6bd3f1cb8dada7070db7e3e4f3d597f980fd2db2f287a85d8b1cd509f",
        ),
        "0.91.0/orgs-restore-maintenance-guard": (
            218,
            "615b94b4feae399d21437044aeaa52abc2e03c39e98af2c2612dcde4217abc41",
        ),
        "0.91.0/backups-restore-claim-ownership": (
            219,
            "513bff80d2d6f1f76c6952bc690ba5d3116880f30053fd39b26c965049aba83f",
        ),
        "0.91.0/orgs-view-as-kit-controls": (
            220,
            "70716ba8a57ad7e941b233cd80095476d5e17a50388fedc5eca6105d33021a0c",
        ),
        "0.91.0/orgs-restore-finalizer-chain-order": (
            221,
            "a634b6aceef00f05f96707adce3beca263260c63039843c6ce1bd10ff43a3ad0",
        ),
        "0.91.0/ui-kit-lockstep-adoption": (
            222,
            "a7e359c81bdcad77387500b0294ae62fdd7b33df5cfc8169ed28d99488209566",
        ),
        "0.91.0/auth-account-route-ownership": (
            223,
            "f1e1dd5d5ebc7890bdaada26bc32b31c2b2592960d687107b852b2893f49098d",
        ),
        "0.91.0/billing-dashboard-subscription-actions": (
            224,
            "6ad61c499da14ad88632e943e7ebf7cb8fd633f6e7a855fb7edc888f001b5c16",
        ),
        "0.91.0/backups-capture-outcome": (
            225,
            "8f8b1cc60676dd0f9e7407541be5e8ccd2e2747fb6ce476fe7a70d57f985b366",
        ),
        "0.91.0/social-cache-publication-invalidation": (
            226,
            "4b754ba591c9ba062a28b6aee51eeb27d38d0c138e65a57e2a45da3cee0a7fdc",
        ),
        "0.91.0/auth-profile-scoped-save": (
            227,
            "b0aacbdd8f2d10c4915e9531a133249b7bda700cc72e0d8766e7e7a8cede0a40",
        ),
        "0.91.0/billing-webhook-provider-failure-classification": (
            228,
            "0896b12a3c3552c1a75959859deb6ec2d0d2b33530edbaf1c11fd8c8f1bf8ec2",
        ),
        "0.91.0/auth-anonymous-page-metadata": (
            229,
            "bb4f3c28f69f63fa6e9c1c44b41b1d872baea76e4a572559dd1d24e18090be47",
        ),
        "0.91.0/social-public-page-metadata": (
            230,
            "1928126607c1b8251920c38cca5924c61cbe6a60da7e789043eb09afcf8dbb53",
        ),
        "0.91.0/notifications-off-retains-provider-settings": (
            231,
            "0b3439307a1c1aef1f440c5f0872b4ecee132ea812bb24209e523e493f805d46",
        ),
        "0.91.0/analytics-settings-snapshot-direct-reads": (
            232,
            "b91e927bfc3169c3ed3b160e490cef03c3202a840cfa3679eeaf4af9cdddc166",
        ),
        "0.91.0/backups-policy-snapshot-direct-reads": (
            233,
            "e7b2d7b8fa9c70508b265d1a5ae6bcb7e09d2b275d6e9d3183f7df9825aba8a4",
        ),
        "0.91.0/billing-settings-snapshot-direct-reads": (
            234,
            "98707f5d9a5614183cfd990be295884f6bb7eebba43025d32eb38207f15720a6",
        ),
        "0.91.0/notifications-settings-snapshot-direct-reads": (
            235,
            "2d8aea7b03ad890fbd672895ec9b42c0761eb760558ec2186a21f479b620be1b",
        ),
        "0.91.0/notifications-zero-send-is-delivery-failure": (
            236,
            "a1683aded58f07c98df45483323cfe13e5350795068e9a9fba4e379f8ad5064c",
        ),
        "0.91.0/analytics-dashboard-staff-only-access": (
            237,
            "77e057acbdcba9a31f91f149546607bc02d7f48062c7e2aab098c63f9a7e7e66",
        ),
        "0.91.0/orgs-site-wide-paths-skip-tenant-resolution": (
            238,
            "b13c67c92ebfa2d4be0b2852a60ba1071cf843fa92da80c464d7d8e6c440c0fc",
        ),
        "0.91.0/non-tenant-paths-capability": (
            239,
            "58ae63bd178d9e5ef363035e675bed054846c4728425f1e42dcc803c0f109aaa",
        ),
        "0.91.0/frontend-whole-output-copy": (
            240,
            "d1bb06f63917fe6e2b140916b1c3ba0107b3c7bddad3da90c6d7edabe424d846",
        ),
    }

    @classmethod
    def _pre_move_digest_mismatches(cls, raw_steps: list[dict]) -> list[str]:
        """Return frozen pre-move entries whose order or body changed."""
        by_key = {f"{step['minimum']}/{step['id']}": step for step in raw_steps}
        mismatches: list[str] = []
        for key, (order, digest) in sorted(cls._PRE_MOVE_STEPS.items()):
            step = by_key.get(key)
            if step is None:
                mismatches.append(f"{key}: missing")
                continue
            body = {field: value for field, value in step.items() if field != "order"}
            actual = hashlib.sha256(
                json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            if step["order"] != order or actual != digest:
                mismatches.append(f"{key}: changed")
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
        assert self._pre_move_digest_mismatches(omitted) == [f"{first_key}: missing"]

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
