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

    def test_shipped_manifests_synthesize_their_release_file_vintage(self) -> None:
        """Each shipped manifest reads its folded release-file entry.

        The four source manifests and their bundled snapshots carry no
        ``contract_vintage`` block; loading either synthesizes the
        manifest-semantics vintage (legacy id, minimum, token-resolved
        steps, no module tag) from the module's ``module_steps`` entry, so
        consumers see exactly what the removed blocks declared.
        """
        repo_root = Path(__file__).resolve().parents[2]
        exposed = {
            vintage.module: vintage
            for vintage in load_project_contract_vintage().module_vintages
        }
        assert set(exposed) == {"backups", "social", "billing", "orgs"}
        for module_name, entry in exposed.items():
            for base in (
                repo_root / "quickscale_modules" / module_name,
                repo_root
                / "quickscale_core"
                / "src"
                / "quickscale_core"
                / "data"
                / "manifests"
                / module_name,
            ):
                vintage = load_manifest_from_path(base / "module.yml").contract_vintage
                assert vintage is not None
                assert (
                    vintage.id,
                    vintage.minimum,
                    vintage.manual_adoption_steps,
                ) == (entry.id, entry.minimum, entry.manual_adoption_steps)
                assert vintage.module is None
                assert vintage.version_key == ""

    def test_embedded_block_takes_precedence_over_synthesis(self) -> None:
        """A manifest carrying its own block parses as authored, unsynthesized."""
        yaml_content = """
name: orgs
version: '0.91.0'
contract_vintage:
  id: sample-embedded-step
  minimum: "0.87.0"
  manual_adoption_steps:
    - "Step one: do this"
"""
        manifest = load_manifest(yaml_content, "orgs")
        assert manifest.contract_vintage is not None
        assert manifest.contract_vintage.id == "sample-embedded-step"
        assert manifest.contract_vintage.minimum == "0.87.0"

    def test_tolerant_read_does_not_synthesize(self) -> None:
        """The embedded-copy opt-out keeps an absent section as None."""
        manifest = load_manifest(
            "name: orgs\nversion: '0.91.0'\n", "orgs", require_vintage_id=False
        )
        assert manifest.contract_vintage is None

    def test_multiple_release_entries_for_one_module_fail_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The synthesis seam refuses an ambiguous module vintage."""
        from quickscale_core.manifest import loader_sections
        from quickscale_core.manifest.loader import ContractVintage

        def entry(step_id: str) -> ContractVintage:
            return ContractVintage(
                minimum="0.89.0",
                manual_adoption_steps=[f"Do {step_id}"],
                id=step_id,
                module="orgs",
                version_key=f"0.89.0/orgs/{step_id}",
            )

        monkeypatch.setattr(
            loader_sections,
            "_RELEASE_MODULE_VINTAGES",
            {"orgs": [entry("first-step"), entry("second-step")]},
        )
        with pytest.raises(ManifestError, match="multiple release-file"):
            load_manifest("name: orgs\nversion: '0.91.0'\n", "orgs")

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
            "backups-catalog-maintenance-runtime": "0.91.0",
            "non-tenant-paths-capability": "0.91.0",
            "runtime-facade-lazy-dispatch": "0.91.0",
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
        """The contract is the one source of the generated IaC settings."""
        declaration = load_project_contract_vintage()

        assert declaration.railway is not None
        assert declaration.railway.start_command == "./start.sh"
        assert declaration.railway.pre_deploy_command == ("./predeploy.sh",)
        assert declaration.railway.healthcheck_path == "/ready/"
        assert declaration.railway.healthcheck_timeout == 100
        assert declaration.railway.restart_policy_type == "ON_FAILURE"
        assert declaration.railway.restart_policy_max_retries == 10
        step_ids = {step.id for step in declaration.steps}
        assert "sa596-railway-service-settings" in step_ids
        assert "railway-python-service-settings" in step_ids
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
        # The shipped module vintages are the four folded entries, exposed
        # sorted by (release, module) with version keys derived from the
        # module entry each shipped manifest synthesizes its vintage from.
        repo_root = Path(__file__).resolve().parents[2]
        expected_module_vintages = []
        for module_name in ("backups", "social", "billing", "orgs"):
            vintage = load_manifest_from_path(
                repo_root / "quickscale_modules" / module_name / "module.yml"
            ).contract_vintage
            assert vintage is not None
            expected_module_vintages.append(
                (
                    module_name,
                    vintage.id,
                    vintage.minimum,
                    f"{vintage.minimum}/{module_name}/{vintage.id}",
                )
            )
        expected_module_vintages.sort(key=lambda entry: (entry[2], entry[0]))
        assert [
            (vintage.module, vintage.id, vintage.minimum, vintage.version_key)
            for vintage in declaration.module_vintages
        ] == expected_module_vintages

    def test_shipped_release_files_carry_the_loaded_order(self) -> None:
        """Each shipped step sits in its minimum's file at its loaded position."""
        declaration = load_project_contract_vintage()
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        raw_steps: list[dict] = []
        for release_file in sorted(releases_dir.glob("*.yml")):
            payload = yaml.safe_load(release_file.read_text(encoding="utf-8"))
            for step in payload.get("steps", []):
                assert step["minimum"] == release_file.stem
            raw_steps.extend(payload.get("steps", []))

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
                yaml.safe_load(release_file.read_text(encoding="utf-8")).get(
                    "steps", []
                )
            )
        raw_steps.sort(key=lambda step: step["order"])
        return raw_steps

    #: (order, evidence digest, prose digest) of every step the
    #: release-file move relocated, keyed by the SHA-256 of its version
    #: key and captured from the pre-move single-file declaration.
    #: Hashing the keys keeps every step id literal out of this test file
    #: (the ticket-ID rule admits ids only in inventoried paths). The
    #: evidence digest excludes the prose fields (``title``,
    #: ``adoption_steps``) and the ``prose_only`` marker itself: a later
    #: prose-only edit carrying the reviewed marker passes, while any
    #: evidence change (class, checks, minimums, supersession) fails.
    #: Steps appended after the move are outside this map by design.
    _PRE_MOVE_STEPS: dict[str, tuple[int, str, str]] = {
        "b1edea0640be6c4f14e0ccb363dd437026e2a5e8576c9309f7b91a96fdb45391": (
            0,
            "6cdaa708dea1e5a226057a317e1b3314811ec9dc8e5af639882618702be963cd",
            "b8d2ea80c673e4f0fddcb86bc7f79d433d07155580120ff03e4168a242f2e945",
        ),
        "70eea7d743dd68c8fb15bb87ae50cfe018c0ac36c9fc1deda97e9f3c62034c06": (
            1,
            "c18d284ba3da9e6f7aed9e2707874a472d57257973871d411d2c5108ba22fbb1",
            "bda67ffed51987fa73f1a553fbceda6c1751427c360b6d18decd1bc363c20b79",
        ),
        "3ba420091eb6fe4cc2c21617d6c7b09a0de8b12782e73350fd5453557fc52385": (
            2,
            "fcef0d776e2c841831ab90e2c33d7090304e0f50dcd4d0f0cba172859c33bf92",
            "2ca9571752742c0015f866c49e0c3e920c7bca56939ffe6b028656521200bfa2",
        ),
        "09c8d95c0f4c8c6d9202d5d1b280266249c720f214225137d16c72f333af683f": (
            3,
            "4b487cc220370961dd8f7e6163a775e9b8cb22aa4ab0702954fb91cc3b6eac11",
            "d3e868bdb324e1c265762818b440f90c6c720e24c32d4f5e2c40815b688bd9ee",
        ),
        "f2e6ae15e2913204743034bbd0fad77c6a4f7aacceb84be9f864c48a4a2f7b90": (
            4,
            "9e3d3b51244c0896e89d474bc1c7f3b5c247da2476d23d92c0e9950198b880d6",
            "6dfcc9d4e9147884ac3dada99608aea54d33e3c8737fcab03f6a91903d733595",
        ),
        "abfbfff92c45923f2e5b56b7f9f97e76cfd2c06af487929d81bc578559b25150": (
            5,
            "4ea1c63d9ddcbe48f5f36282aa91129cf036cd757142290bfb3dc7cd7be3901a",
            "b4e6aba4857819a55036e81af2c6505639c6cf6aa5ae423bf0f4aefb421545b1",
        ),
        "32a870ed4d886be529b883df4f83e30992bc195f81a31226cc7de1c861a01717": (
            6,
            "f8e460a63fc2686a033f8d27cb34527ef6f9ae90d8bbc560be7c595f8fa2f8ed",
            "ca2b1d4f784f7dd34d6bfaacba6fe52108289f9d6aedf2d9d822adbc2fb8f2be",
        ),
        "53a3804a2ad34346102913fa7302cb78221570609771803a671b3d19b3d2fa1b": (
            7,
            "647809186888426afd01121c0e8ef83aa0ba34fe1fb14e945d12bae0ea61f235",
            "af6b38fc6fddbc82e940e99f009a5f849fbd24f8162ffaef6ef5e42eb8aa6d2d",
        ),
        "5957b5cbb29a4320c72529b04bdeeb705c5927416344f559fa521417a2b8d5ef": (
            8,
            "cdf1e734e736dd073855c5bd7d9c72ca25ff7c54488b39c5ad18213ee72eb8d3",
            "f1dd5b2db5b5029a3509c1afee9148f4567ce49446725f119064b402aee3fd8e",
        ),
        "3733de56e0b55834daa3cc35e3593a1bd0cee597c26e9f856139a84fec21b8e0": (
            9,
            "1de675d2776cdd999adce0717469769c621d317b25a3b1636941bd766d02f28d",
            "6ea3b4f7e5e618d00a1ce5c61164234a6a5b31cf3c327754bb4ea5cd9c25238e",
        ),
        "b05ecf4cc1f15409cd523ae7144c5dcf1d768eeed63388c325308b5ecfa3784d": (
            10,
            "e0ea2fb100a54535f8d7a80e3c38cb43bf6ffb5d9859776b4187b0727c83219f",
            "5ab8906ffe728da20943102db7d6ad00783f6c202c8c7e2bc4897058405f77d9",
        ),
        "4a48b13e8259cc64d327f8112f8336b5875cc922588d9267e45615a074dc2409": (
            11,
            "4b3de5bea0fb43f8dae201588f5c405c7fae8419a85bfbd319b8a4045d2a02a5",
            "3ed4116640416eef14c13de910ef8cb0093b0ba170f005ea7be2ca1b8eeb986c",
        ),
        "3c3d8d54a7bc1f81cda1f0d2bfe6d1dfdd0cd230523fb31141e35ee07a660a61": (
            12,
            "379ba88d4d2faeb8d3d8a88b07647b9f451192dcb7743af004b1486aab449a73",
            "5cdbdbce41bc7f035769964296d6b736b366566a5587ea5242c48f85edc81ee6",
        ),
        "845c0bdd588f87d0641a164c98c1543c84507d4d74b359546ac56d19c80ead74": (
            13,
            "0adfc4d82fa8d736deedc91e53fd6a79b65dffcb02c39ff31b317118326e594c",
            "60a7118b85e5b56696b24da51a185c064a4b27aff6f7e9e111fa43bf043a5a65",
        ),
        "7de60179fc87442ab39219deea1b9b64cfe1d44cde3d1a8c3676d99cb0a9e49d": (
            14,
            "aef90b505dd6003d2208bcdf046d24331c160deb4e0c9eaab109493a316b7308",
            "a9da899562a3ef0ef1b5e49482f22301689bc7c321a4f231111e4f1021ed285b",
        ),
        "d092d3eb21ebc158dc69c9f5df0ae2ec35fb5e9bdd4d75c40593ca5605210138": (
            15,
            "fcbb50ca9c1367c82fd03fb9708864fb782176019c97d75f26ca552cf14f3227",
            "3dc1111392c5a8d93cb9c96fd667ee362cf70506e257eddf1e62255e89892c98",
        ),
        "226aa577211ec429a42a5f105cc519600e961e9245140efabe8dba81a23496d1": (
            16,
            "cf27c5ee49c3304f56fe02501d1de3c26800d5090ce1970b1e3a5d51ffaa13ca",
            "4e7397dd09e214d86a90761ad881d140668867f3ec91d1c7000ebfef47c6630d",
        ),
        "ac473528b5ecc522d1656ee8bafa49557f4cb88c32c0b3eed66798a972c2493b": (
            17,
            "40338f0107c760dad46404069663a14f79b5bce183a48cac1ae2e78df40332f1",
            "2060edf2cd48dcf48cc5e7a6d7e126f6c3ae8b3af46c8f8391543c8c677ca669",
        ),
        "c5bc39f0b3c00057b817a64dc64159b19b7374d2eec3e59ee784e66445c1650d": (
            18,
            "f03a3c8668c2fae1b53ad6691072509a95a76696749ce8f61fc4197526a48861",
            "bbe366aa789537c869bfca46dce0673b04c8f5adeb7ad54ad71a6060c3fdbd46",
        ),
        "c87c05719632722a8be14cba235141786a3c61686ac6e86f45de023c07764382": (
            19,
            "0687f2414e50d48bb4f860528feba956e12169c88f64561d09b6e0e8990fb964",
            "42750e21e59fb571a00951fe7124179b4e31bd51ee63501efd4fa540b9862e19",
        ),
        "9612c412cd2ccccb770f69911cbf8ee8ef7a435281e40c7567a998533d2accdb": (
            20,
            "e34ae742207d2f9f96894b460c59484d99d4900782da67a613e366dbb859cb5d",
            "ca22487f362f353631ff9957f2fa363b2ed5a8b4a97c06b922e1c90d973dd68b",
        ),
        "a0eaad4189308eb7c9a12a54ca77bd404e55bc1919de73a299407de6d42553a4": (
            21,
            "d2a9d4e725ab5103d2ae4f00e8a3aa533dcbcbcdffc499b21bf1a3b9bd28031f",
            "bda71d266a5e9b9e656888c5311d608039776106072a6f0acc9023f6b6a5abce",
        ),
        "c7bce834aaff42ad88cc7c27cc0e2e6247211abb7507ae8ec3b93bb665e05465": (
            22,
            "16172afebb929060f5daebc0aeab9c133381cdea19cb7a4c7405174f9a327221",
            "9fba080edbae565fec71e66bcbdf53dd7805a4f1c53b2864835f6b0b2d613a24",
        ),
        "0c3967d5fb922e9d2653033718c35a653b2a47d7cd6f0591cfa1b6c66603acce": (
            23,
            "4941fc066a0758c223cde19e752a1ff450c1ac22ce79dc861ab7f6fa0cd4474a",
            "ed8aaa17c287ba450f10df449c8e827bb143e078b72422bf040bc81195fb92c2",
        ),
        "e7e07f675a6e6f8f3327ff0a6a9d00eef6c68294b325f910275fe66ef92de28d": (
            24,
            "45943974ff40c0cb86f627747d4a2f0b052e467f4fae67f19ac16cd1714c496b",
            "030f524d356ecd4b076e02b73e4e2025d483508830ed87907d55248abfcedecc",
        ),
        "5b30e31fa964022a12f8d43edef138f3e6b81953c2fda9e4a3af6019a2109242": (
            25,
            "d82e53df2df0d01fc6a18021f0059ba87b62700ac2473f2b1f6fded157d663f6",
            "1a4dd27715934fd21138cefe949586986b8f213fc2718f20ad6c17d6a8f32118",
        ),
        "599f57614e7883c9907681b6a5a4a4be5f53ac57633b598f16c9f847f73dfa33": (
            26,
            "df7db02d919a2a23c30f59a983a34ef123af59870785207933c0f7ee49323868",
            "bdc28bbca755318eced164aa96031796e6431dcf1e0f3321c5ebac8fdc684264",
        ),
        "17f8b4f842b29ada9ea1f367e6fd23521e6dbaaf96bc6cfb317d47594d661a94": (
            27,
            "9db4a49e431e0f4de826b1770a4cc431b0a84a840419d0cdaa2d7981e09cb99d",
            "40d7920dae36fbf15819a76e5b82001c0b087777a1916c519286be2a8e802cc9",
        ),
        "018c5a362989c3744157b3cf8e8c56a3953fb73269104beea10312abb88f3778": (
            28,
            "46ba7b43c9956488de62c8a1ae53488a7f5834ea5fb4df3d11e8eac459dbaa33",
            "d87007ce4413830ccb85cec1bbbeadc528aa3d037b7e5afd26d7bf407c4dd2cd",
        ),
        "5952d08663490c6514e75d114945947d133b902ad589a6843746bd43416793cc": (
            29,
            "b39658affeee31757dd2736b63e0fb16ffa25a81bfa42f1b6f62ab768d38b3a9",
            "ff48111ca53f6959e7223735a78c8c87147799e99c2f405d9ac1a1b173101457",
        ),
        "ab357cf59d737125c24f4f49b611edc1505d78e2ad8de655dd80e72b340e1189": (
            30,
            "c9ab87c111cc70cd63225b3ecc6dee490e1b59bac67bc4464f33f8c4c5a9a96f",
            "cd906745d4cf17dfa64f19dc490ae528661c5c844624cba1dd11d640ed0e28e6",
        ),
        "eba3908c997267ed04facb66ec2c834844fffcfce0d5ae2b96c5cc788f691d3e": (
            31,
            "367e5cba3d9762ac46256200957c38aa87cd54fa6225d80dfb32fb6266462f27",
            "17fa9837ba20fce8cdd2a064417214cc0ff87e0f9cb7b20b60a2ff9d0c04e5a7",
        ),
        "53c0328b32f5672707c28f90593672300b6ddb543218a3c63fb5450da33892f6": (
            32,
            "2e593b1dd1ea6ef3404a963972c446d17f5a3801bee3a7e1afc0ca9f7198bc1d",
            "91b9ab627b722848bf94843af142bf1436584a41f9d174d75cf7353a5f98df48",
        ),
        "b92e1d94f8f40632ecc67361c11b5125ebd7f193ff1f9775d2fcfae9d35b925a": (
            33,
            "356426e10a1a2434556a42fb11d483a3d0d309a07bdf2c69df5ace259a64bfbd",
            "1708115b4f1fac2bcf1f1710cb5ed07179b0f04f9438097e19f1bfe806dac8e0",
        ),
        "12677d02cdce4fcdcf520af12815e43114cd22029ff1dde1c1a9c97022f15459": (
            34,
            "5238952c8c3cfbd0a71d055feabe42262fa610dd80744e79f047a08e7f30610b",
            "6870dc38f9d0922f4fe085560172f574523d553b0b2a60ad3c6aae5d1e301673",
        ),
        "71fa683ed811077e3fb3ae9d79bef69b8259471dbb21cdb0697cc6de82e16ff5": (
            35,
            "26655842ece40d3c72cf7778aa962d44e29b311cfdbbe425df6f0f4790da3fa3",
            "5285933e15f4221c604fafba801653072867214529e60c5ac4432e4cb3e34fa1",
        ),
        "59e7755d06975f282aeff531efca921268cc9c0d9db9f7b7c0c2408b7fee3095": (
            36,
            "22b4a7fd99d5558442e688fe709ced3ff3919045bd421dd19fb7d3e08c3686cd",
            "eedc26f01092346aeb0c6426d825ec1a4b389639717a344db461858d2bcd3d54",
        ),
        "5702f53ec6de76858f1f94b73df8f7745c66e01c4f028a62422f785d2edad358": (
            37,
            "344117f4f1ad42072c5ea5553e312a988f60898020d8884fa873d5310fb9b40a",
            "523317c8848be529ee753fae05bb20839faa178a891c1cd01c6533d038d17355",
        ),
        "5240d075086638892515c758d19680dfbbf8422c34e796eb1790409db11679e7": (
            38,
            "2717616d2838cd9c9020e569330b5b9ff69cc180aa77489fb1dccb86278f7c53",
            "20482b51711c31106cc833c5d87d468caf3cf2149dc1dd192985bbfdf54546d4",
        ),
        "94af7620b502b26b62e9645381f5d34a53b0458e15ea7fbd1a43a45bf55dcbdf": (
            39,
            "18e64cd2d97199dc7223758e47b23435616ed3c68c77b982c1695fe512368565",
            "83da508a16795d91e8b842e9d640d866a7d0015adb8bee9f7553590f7f66b5b1",
        ),
        "7d8aa139be44d421c1ea96630bcc6b362fdf5b2461371d4ebaf6c80252819e42": (
            40,
            "f391366f31d8a958961319eedc85c7ce0c032c44358b0470ec778163e89bdc39",
            "f7ab4cf666bd9dfa9f9a05d9bcfd4eabe648db33df4a5caf1cbf16c7157cb915",
        ),
        "d549b72acfdd600b5c469bb9a522ecbbe74cb9aa0e2b94d0ec3ddd86b9e7bf41": (
            41,
            "13fd9e900a9fa0b224823e5b0e7408d2084eaff31943d1ada3526a69a28a666c",
            "7a178a0a3f4f2c4b2ef36b13f63897e4d05107e743a41efd73ee6768fe6806b3",
        ),
        "c691192a9b92650a28de315d171c02d57bb154de3acb12d749466f79902abdd4": (
            42,
            "cc1b0326d8cd199d3cb3419b0e7e965a51c0a56484129d21901b8116c9b157a1",
            "ca4416011aa964624b898e719de547f4b41aab63ffd6456f0fb47b507e1e72f2",
        ),
        "78adf55ac4017a4da131cf34cf0db72f02e2be8f05b59442f18e44d6640297d9": (
            43,
            "45535fc3252ad08ebf2bfdb34f969d849d1883350261b03bd01bef990680bc1c",
            "87edf35882cd6b450ee05191fe049999bf2d4fe91feb69d7291be0accef84406",
        ),
        "7f058db3680270b7bbdced73f712a989aa892dfc037830c4c05add849f054aa0": (
            44,
            "d1039a3e4fb1c2d09b4332343ca3906a912c78921fed9e46787a4dfb2a228456",
            "3e9cebb541d24a1d43203bf58b33b01cb56d25cf85a47ce961a0c8384974c420",
        ),
        "19794e961799eaa3a1f9cce3eb271b59e4c001428c592b2c5e370e5d1225a248": (
            45,
            "d7fe6eb181452091fc2a712a05203bf3b5175daef2822508132b74a347af8746",
            "b29b385750cf64dd0757d782132d75592c207ca8c6df3fdbfc2afcaed73e7de9",
        ),
        "00899ce5fdd5b4524f63bc591badd8371f20f151b39bf3e2da8411e703b86f71": (
            46,
            "f44daf3c8ec75904da202f2ecbbe07f45865b39e8f006e946deab229cb58692b",
            "b889f9ddfa0b509bacc66eeb87a4233fc6a76714761e0ebbb018341a29c4d83d",
        ),
        "7963ecde14c977bf77630b774755bc9e13d0bd3dc9d4718bd7046f245ebce301": (
            47,
            "c97dad7111e8ba4755b3a9b139b8c5e2a8ba000900f8662d650defb6a34a52c3",
            "681c81b57987f0a0392727a5ffc286ab5a2b6432d2b83c95252d28c803d753ce",
        ),
        "29d5f79b25dabdb7b9e2e7267e735d069b2a687751c677b672214183f8af63ea": (
            48,
            "10f882910e905385f15605cd76d208d798359f43bbaaa62d84b116cbc053e6bd",
            "334a09e6a136855914649668570fd9ee60b34bd3b32a27f89cb0bf9f59d1e22d",
        ),
        "a6188fc95f9f253980533619e42e70efc1d53fd9e482a4616d1d5ca0ef0821c4": (
            49,
            "835daf53f4ae68e013fc5e28a0b595602e8abec61b8475e030eb3fca79e5ac3b",
            "96e9975a4baf862c206ae7e45d06ba79d54c87ac07b6de1af7e3713421b2d993",
        ),
        "aa131a028a5c053e8399aa31301ca3cefbe17cda667cdf679e9e23e68db652d5": (
            50,
            "4720e801e8d31709ec0e5043d0a1acf52246e9aabd2d143ee43f78fe0d84dc8f",
            "aa3334f72fad9ecf1c42793bdd00f90afaba69530d6000b7954c1c215663b9a2",
        ),
        "e74e811c4a2ac7d0c59b75f29dd26221039dc9cdf797298e8d5919189af72296": (
            51,
            "46c9e0d99dff7563120f44e3bd3cfc68063f2fda02be41b73c125a3b0785dff5",
            "3d3d74381d17bc118753935289dc4e0a7ff0954fcfcfbf951c184c2ca280f4e9",
        ),
        "68378d16f075a7e425d190d2d66fe84bbe9242be019327ed16da8bd3aef59c99": (
            52,
            "857f6edcfe352d2f9c5955a72eb396bf66b50f2cef2cab01823f844d23a01b2b",
            "462fc787b84f6102894f0445dac0e41cb76de499000fc1b7024f24066f874385",
        ),
        "43b49c0a1365f2172c92ce613ee5931a47691432b30864bd838bcfcc050a33cc": (
            53,
            "27d327cbee216f3d60477e2bdf657c869edfd76436fc6cb450553055d626563d",
            "c08a5f00f6032eef8a371dd073923a8201ba603e86c254d9351be34be535da44",
        ),
        "a7d97ae5c0575ae1d3831ab7592314f4521710e6a904dc841094db4124eed1d9": (
            54,
            "5795bf1e7fd4c0bc97c2cb950434356e54da0f738ba1efcdad97aa33ca21e1c1",
            "8665b2fa86f1f7b6ea3e3f60b2b565de2610ebc8475e4455832e71aa8ed42c6c",
        ),
        "4e024877c312d01a6b6c111f7ee61a3196e0219cdbc5d8b0bf66c85fa9458b7a": (
            55,
            "0574af9bb984da85100603993f0dd0cd447b26b34eecdcba12c46aa07257772d",
            "ef2b46761c45fadf78d9c81dec55e8cbf26b79d1c1d4af84171e155e9e365113",
        ),
        "877092bc7add99c126d94bd9cd0fd92a7e3956b70030806dc41fb076df5ef080": (
            56,
            "8155b669b9ef2c6962c393c173cf38789e1e792849c6931f585516bf6e7fcabe",
            "c0787704b59fe0922271588df93987465ac1e7113f9fd58c3fa3e106810ffae1",
        ),
        "636a6f2c2ae65d933afb0f470df0190b62157b2b81bb9c5067bbb0923ddfca1e": (
            57,
            "ea597f6bae697d1b29d2f81bd9b82646cc9a3085685d3c1b53eee166e5f60fb1",
            "4c2806416f76cf4b1feaec41e6cd308a7c54ce68ee5d1e9badf72fb955eac585",
        ),
        "2062c326f954b2e84c83ebca8decfd7466634ddc4d815a91346747d79b2e73e0": (
            58,
            "b1664108eeb1f604fcd81baee1af864b1e9c824e04ca589540437f25751ad949",
            "8fbf4e867e66c98453802dc84e571abadb00ec47cc933e2e21fdb4648fccb2e1",
        ),
        "5c99d135a9a07520b5ca162cab69b9e5d08d7b9298e4a5ff1726da95f52b640d": (
            59,
            "79a9b2c4f823f0cf0957c3d89096b277662a017ccd10ec93b982034cff4d7d4d",
            "6e3cc90bdf7275df94036fcc3ea487ea19526125b3b3484794b41f5968138322",
        ),
        "628b9db46390299fd781d6d49c6b2c06dc4a6c8136c55a25ce2606dfeb3a751d": (
            60,
            "b93a9048c2325df6d7b1ccbce93d9dbd41701082d96f572d90102ed68c11be2a",
            "bc9a75da1c7d9a2136ae6fd1cc0c2dfbe900349536862d8c2375549f4631c90a",
        ),
        "20cb7147b57172e4ca8c98776a78e9eb6043a4df0fb5b75bdaea0314ee7e9972": (
            61,
            "5176f09b4e07ff27bf75506d0bd04f8831e7730104567eb5ff1e595c10c9cfd6",
            "f279dd396aef4d2c84e9a61bce4e8bc2160470ccb3ce98c0b285f683a551bfc2",
        ),
        "ef843990777239c570600eaf270e44f2c87546cee69eb911797cc1bd3fe05b8a": (
            62,
            "5a1da8a440311ba296defde2b9898de02b32b3bf7be0f3367408cee422092d94",
            "a9bd4675685e380bf84066cb666880b976ef008cc892fd320f1677f0042bc9b7",
        ),
        "00a24b812765b1a68b0d7ce1beaa3d45bae21dbe281c5bd2dd712256f48b4a61": (
            63,
            "d39dbdd529a627a02ec33fa27f177913be1a08a762c0ffb2167d989b90d91549",
            "8df2e6f65a5df5b613c54cae923d5fbc5e85e0a7c293d40e9aeb78f6961beae3",
        ),
        "f349f52fbc7b55d09833dc8e4147a420342ae6daa9ca4e389ee5acaec32e2072": (
            64,
            "a618ae9e9d376b8be1c5fd01a75215effc0591455671b3a13ab5e1b6bc224098",
            "7145d3342d788f385520a65864b1310b5516d492b66ead896cf44993acf758cf",
        ),
        "7d3abe99d3f263ecbe945eeff513cade5a2a6871cb3e9bf41eca5dcdf6d759a7": (
            65,
            "a7a0c5830a08fdc19afa9c8a88f900fe12db20a74a550d701d18751f47e1c153",
            "5f124e84772feb83b956d394964cd7bd9bcf258b07c0d7b5ebf438402361dffc",
        ),
        "3004be2f49912b7ab7993ba241596f4795735181d6bf4b9e46d500ef98b4bd90": (
            66,
            "152c58e6178e5089073fba113eebf79609a9e8459aa9f5dde3ec39714f8004b4",
            "f679ee78d4d718d6a407a22ec2cd17ddd75820c93d2cebc2aa3b44843f79c2db",
        ),
        "b0ebe11696fedcbf9c8e4bfe3a3780e687390a0569d8b80f8d8460ab30166566": (
            67,
            "82148ca34b573d1d79fb2a79b253e6ce41ecfeba12d0c7ba013547bc337770bd",
            "91ff5160dbbc2b94dae1a93d1901c47fdb4e432abff369dd38b5d48fb2c40601",
        ),
        "c3e8854cc156412369a03c76ac1701e9af6f849972c6f94dbcdd0eb63c39a694": (
            68,
            "8196b5060a2dab75d6d8f8e71c068a82965353945c7ce4e8aaa34583fc748d2f",
            "fb13f3a2ff46678d7bb4fa387756b0520bf5a8cdfc53c01e7b4dcc7a4295ecd2",
        ),
        "91bcb73de28f22015f44eb7541f797f26a205358a73c5959ad057fdc52b6dcce": (
            69,
            "f6d6799533bb2189e2f43403c74cc3d76c59ccdf2024e72b2a9b17f43b1c9518",
            "3916bf74040b25906bc77af966c866c1fe0d507880db084d1c75d5056115df3e",
        ),
        "2e5d7d5f61ffcf822cfe52a7579657801353dc779739664cc0d86e4b67b7cc7a": (
            70,
            "398e44d8ac1c822035a2b11d9372b7369e852e4510353c3b556ce467053c7610",
            "9163bd610e4cf49fe6d1fdcd6ba10810ce7447fef9f188bceb19f0b722afa2d9",
        ),
        "b2e2921955483ec68c1266754353a9defd767ebfc81ae62e515d817ca0988de6": (
            71,
            "f640b557ec057c612fb3e6d4f327bbeb9115c658266d46940a8183dc928419b9",
            "f6da85be7dd4d8fef16c4807888b6b88b05a1d1563db203a77b9e7a373ebcd43",
        ),
        "7fdeff216d9401983d9ad08415ea54cc46efae0009149a667badbcac291aced3": (
            72,
            "d1a6c5410382c4085fb63ba60f7532dcfce7611c5200e58c5bc8c30e55e903ba",
            "7133233e6a8aedc4ca43f533bd5ab701098e751baea607e02a65b546a0c6e6eb",
        ),
        "ab057e2fa03e9bc80a6fa1940f5b34f4adf245db73ef822ef895ebc8a8cae0c9": (
            73,
            "17dd1975f7733b1a772028265fbf2c04aec1eb5b5dc88e3a6af4e61c43dcf93c",
            "1f94a445c5f8c9272bb14c5d2e225ede9bbd7a8392bc720c5398a6ea3821c08b",
        ),
        "3b9c32cb5e1ca20f44d8977bbe3655abca79415e8b881a809ea49ef4bff41aa7": (
            74,
            "ab80e412cab7b747c56127d68cffa40d9f517d10e5f5af4bb00bf5060d5704ad",
            "83a40d72075ec95f09dbfc20945a9a88767aed3fc20e9fd6f88df6b225c940a5",
        ),
        "5787f1d4f927dd619491d10613cc3d2be8df49d4ca7d74c91d0501961670909c": (
            75,
            "7ea16ecdac684e5709c70511197fe62a0f26c6cfdf5e7fef20f3e3fdf527dcc3",
            "4f3ed48560aed4f7c99b855c54470a44f049be90c60ea5c6bb48ad8fb108e6c6",
        ),
        "d8f629af7e274cde75f138f0365a03880b9a67ac889c0b43d30756a065794440": (
            76,
            "31c702055e7aba6880947071a8f4cd5144ab6d4fc48622968533f8853b400090",
            "367b8e0998b09f545dce4cd5261b8901d293afe8a736296402a2cbf5caf1eb84",
        ),
        "f93caf6b71215060d433913fd4f8422ba24a1b06516dcd857754a7e4ec4170d9": (
            77,
            "6458e2753ed933178d13dffec0f53b43d7c3610504394b5600be051550a04ff9",
            "4dbf8fbc42ad38c69c7fec8da35887c08c8f11baaaaf775ee9f6693f22114da7",
        ),
        "621349c3fe7fb433cbfa269d40e7f47ab66154649ff825825c9667bf326e6439": (
            78,
            "236c89dbf6adeb7a888a01e73c62f9335bac599ff1d8218ef983cfb97db0ec45",
            "a5bdc6d40417759a02242d2e0ea75411c97c9eab2d55a6c44a22e8e50c012624",
        ),
        "2dc00748ae0841894aa26facda9e0b5dd572964609fa9329ee54e8bfabfd938a": (
            79,
            "644e7b7f47fbc1847044cfbfdad0398f1207048b35f01f40408023d051547b44",
            "9070a9351becd93b594aaba0424eae67d3e649179d0d10cbc916542d564784a1",
        ),
        "851c3afd86d8a9664ad32dcb890a74ea5281f12670254c7256cc96595d5859c0": (
            80,
            "6f318f30b69d376d8de7db25fa0b3aec0fa7a7282c3858f7234918a1ab91ebe4",
            "e65278612b1701a17dfc4242418f056ba6632ed37129ef88d2c83ea7de948289",
        ),
        "ca5bf349eb6e039821a891954111d2c13bb6a5ab6b0ef9311c3aeefbf15803f7": (
            81,
            "ed1a7357294e26b4937317f02a7db3c9e81c8e215ff97d1b239e66a36f4bbe36",
            "cde618df5b4c148470d886d57f4f4e6c2d7ba19d6b749d2c1d74668c66288415",
        ),
        "bdb63308a1056b2f6d38621d59d9ce8b734f582b0ae656cf38f2c8a4fa5c57b2": (
            82,
            "0a7bf9d6fff7c0bf8ad0de070445230b45fe0cb26e5f4f6e9f2d0aa2047c8473",
            "3e38f9f816fefa5f33febcd4ee2369137885151fe791e0de4a2a7ad100a0e5c3",
        ),
        "96f27792973820c7b72bdc8d75df1d282d26bb59d33ad61665fb9c947fdf3d8e": (
            83,
            "fff3df280bddbcf2b549c341a9273b8f113e87f90c3e359bf3f8815a6edc74ee",
            "a6c868590150a4ae4e9730bf8e40193f5ed9356cf7c2fa55374de1c159f68416",
        ),
        "c45ab82196dda86aa4e02900947cd7c79ee068cb91d4e3681c263b1ebc1bea15": (
            84,
            "7fed708ba6614be0dc2625296c24ad263b88182babb8855a0830405c138a2230",
            "6e33346a1665d5436e9f6f15ce5b4ed93206bbeb86e613490810e9dd0b5ec51f",
        ),
        "9fcaeda693637b5cab93655caf0e919eb8f841b5d4b36f355e5b206f2a287225": (
            85,
            "ba4779f5cdac3c4962891072b0532072918e58bfb2e8f77d9ad9405e6b9f991f",
            "db12e5813d8fbee0c2f7df50745b55dc7a8c7fd9615128ce7f34a4b59a73fa72",
        ),
        "61e6b01fc87ebdaf0326bfbc4af69a444c35f9a8d853e3ef17d1e9c1977aa291": (
            86,
            "7bbe79dd3837eb2a50186e1b196e17add6448e3e080c580231685ff8630b9db9",
            "b08773caa9e42e990bc542b92111d589d7c78f360e97e5dc7e29e39e5fa2b862",
        ),
        "8229c756a47027b75dbdcc024fa1a489e04cc83191c76aba3539138dcd9a1297": (
            87,
            "7f8d41d796105219b661ef7e8d741b139968745fa1f98307865f8685e36f2672",
            "de76000f2730e3d1c41ec4ec896df7ffc3b290b6466072d1a4ff6cb20b38e2e9",
        ),
        "dc3bd088b0f1155ad7d7273626e549bfef3d54a25f8039945c86b6705eb59824": (
            88,
            "e76a6e746941cc48f2bcfdfc36a71b70093969af25d2c83edf0fcf263c7c9903",
            "53b14e19b62e3e9bbee1d8b89e595560f0c0938ddd50671710bd75011192fedd",
        ),
        "b6bbe26759732384a893781686741db02f0fc7ed0c1bfd9a876de665d5d306c1": (
            89,
            "fc08c2be41bca51c02926d93855a6beb57e7f038598ce3675913b55c8d1d0f05",
            "42caa1687b13ceb2e28aa1b5181fae975d9af93ca97fbdf953d3ef5402d8f81a",
        ),
        "2c0d0acb8084519d2bd556933349327de79e995b966788f9acfab66ee2c61bf8": (
            90,
            "6937ee3003efcf997ec0de3106782132ccf1e85617abd3db44687285abcd0162",
            "b6dd577524d78058848c7b5dbe72846b7f540dfa787da357d84cc399739879b5",
        ),
        "a968673297adcbebae0837338680a40d60f7d876d4934104ef35ea18371892b3": (
            91,
            "ae5de423c96c47103ca6543bba389264a1a982bfb72fe9538e3484a421701879",
            "71d9d1ddb9808f941db07e08c1069097125c7da2c8c8262cfc2612c332a6e77a",
        ),
        "9886a5ae9a2806df0ba9476028ba9e2d9772ad7b8f4b178860b75ddb92773bb2": (
            92,
            "f3eb78c55d5c3b1881424e8c10fe14d5e97c5bc9d01051cd5135d4034f266b31",
            "62a85e91be93c82848bc5b9bd1e66caddfa61b4704b3d35a90c4993b047404d0",
        ),
        "36973133d70b7b309ca179a9c6ff4005acad3ee5cbb5afeb41ef0d9dad5e9f31": (
            93,
            "45a85f428c57fe040fed1ef6537f599aca941c2dfa85cf6016d94e8fffae7fe5",
            "5df8c1636e4c307bb84074a3847b0600ac9482040173127ceca2cb489e52273e",
        ),
        "e22e05b8f6943ba6cad51c9367870cf03ffd02958ff42518a6f6f6d3426334cb": (
            94,
            "dc7b5edf1ad389379c2d775beb39896940ade5961646d5d1f9c183222f426451",
            "9947c80504ec3ab0a90df74c8f82983a1c9787f7cf2ee0438b1f52122c4cad81",
        ),
        "db4a540d268a558554d8363e5388b8e79907e23c74af8f4bb3051d58bf231966": (
            95,
            "863b7295af37142603a6f3f62e5d6897b02ee6743b5a3295905ce0bd2298dfae",
            "1a902df3d4b6715c972f70431ba7a8ebbf47290631c60ffdd816d88070a8242c",
        ),
        "fea07f2bf6a817172a930552efc66c2b6f04e6095763d448bdd649288558d5b9": (
            96,
            "d3902ab96d04e2c6fc67a5af1500d2576c5bfeae92da2896b33be7f3adeba161",
            "dc7086def0eac2782746cea97b3d8d39a961d3ed3b84899b42db5d478be9d674",
        ),
        "708bbe6569ea97a11c2274a5110b28772532a87c2074d9bdd5d5551d10a29c0d": (
            97,
            "fd5a1ce49dde5d23ace9e829e217f7141f3f6a21b50ce8c5ec3cf698764128c0",
            "7c392642e691c9bff50b72fc8701f28b4cce769fe25668c2e2c99b2323bfdd33",
        ),
        "e2ab6804d43ad4f91bf0f10a77916cace18c09bce170a89236709cb7ee024955": (
            98,
            "9064b846d0bee5fe22af03cced50fb08cda4133cf5110b80261993449a03dadf",
            "498e35d8f2f838c475ab19d54bbfd4e943b4c986e807c6e2bb9b50458263f761",
        ),
        "78492023e1b5a698eb35714c5d4c1a08d507de11eb37db63e8960535a9f15418": (
            99,
            "be5d2d2ef05982743b9ac5779bc786eef56d8d397d72347741c622cd4eaea2a3",
            "775324072f30b69917a799331daa44dba69283ae9d8a760b6f089573bfc439b1",
        ),
        "91feaf5dd3539b87ee523ed619fa231f74ff482da6a89f520a8fc3c0be9dcdc5": (
            100,
            "f2de1e360d66bc83a4aacb86b2b3d052ffb07875a6836af12fb8d142df423c28",
            "7bbacd0380b06437a69d7f862aca93d7009c029e7228fde6e2b8fc8e903565fb",
        ),
        "526a5367a0378d20ae3ae89598dd05e708d5b4de05b194b2c03f2141c0e39229": (
            101,
            "2770275e9488fb7f9f3455645d25316ea48b5a48acc9ff4c43773639d7cf175c",
            "8389357643498a2dc42e07a8fe062052ebddfeaa40db6e2c903370bae5462895",
        ),
        "c8690b8db72f1d099eb35758206b9f3db0c85495d0ed519798132c84407f0bc8": (
            102,
            "81e807a2069f098e65e6e71fdc32195f7c1c97965549825b3994e43f244f6833",
            "96c19b26bc8535a049b34ff75c184eceae466a4f5142eebd95c88e6780e16f56",
        ),
        "d5c50c302b604d2e879aabacd84ee2df445f1d8d7eb4132cbbee7e8bfa620b08": (
            103,
            "4dd4dc14a84392921f68d4cabc7bead9080778b071a0b172791dfd3614614d30",
            "45b5eb1269f124e1da4b4f9f5078e2b5d0ac1e34858d5c581367dd213e172f6c",
        ),
        "ef1258bdb2710c2913640a7947e9b488b8c8701923b695dc131a17cd591f97dd": (
            104,
            "7367604e23fe9cfc274a5b0e0a1a3eed5166bc0cb9a83f581b1c2ef8bc1a8ce3",
            "1859987e36279360ef32acb9d0ac732fb5b43629fc18f3a94758c5b192e337fa",
        ),
        "e85cdeabb74b80e5fa9d75a5fafb41a55413149cb3c788deef00ce5666b511bd": (
            105,
            "6c8c4e247e07a98f25fbb01244577a4caefcde6a6776d98752761c454490a778",
            "deeea202aca5b5411afed09f326b8c06e3026813c525a94dc0363428c8e56d79",
        ),
        "c57c854677304298cab9195fda18810844c7ec49b636ad712b995e0f53dc64e4": (
            106,
            "3f09ce606cdf1c31ad7f8510ac7d947e5d0908105b1b8a8f3ae4067ce4d0d80f",
            "49535a8547940a185de8c90b34e28105108682a9862616f2c51c81a9e47a37b2",
        ),
        "4274a1406c166d131b95885da95097316e96222b7029ebb9ca111ade464c6c97": (
            107,
            "fc790e41ae32d5aab30b421744a4104d4bc1bc8e1aa683f4c881fab5e8b51953",
            "2b92803de86100e3dfa5abba554ae4f976d919550ae6253734e033fbd47324fb",
        ),
        "5dbb350aed9157f02e57097794ce6aef27e8bf7901cff48bf29c452f1d88fa26": (
            108,
            "1fa3ff7699a2d63220b1af6b260de12824a498cb104c5106d157bf44e3508869",
            "a30126a10baf0cbf4a5aca086579479876795c5b2fadf4f0dc005e2c1b15bffb",
        ),
        "696d4b0c1610cb3ff290820706b4bad94c9dc9847d373d4d74cb280dd376c6d1": (
            109,
            "c23316042ffc8328e6768b03d339438e47c6140f51ded97b1cb1e26b35d1edda",
            "82869fa94c0cec66f174ea17bfa224fadecdc2cbb788f6715d49a191fc9177a5",
        ),
        "66e7d6b087615df97d359fce2f78e5a72cdfbd1e077d90ac43169e1537ea4073": (
            110,
            "462ad31d11c0626fcd67309d5c0a053c4b803f66e52f702a6bc30e06991cd9fe",
            "1cbf6ab20415199b785b34f6ef2d32f72212b3d69f13c10896f110605bf0dcdc",
        ),
        "24631aa0a8acb21cf8dd4b95b137d4610db28e64a47a942fdcef1ccf89a21886": (
            111,
            "497eb177c9f58100616ce85cbbec4c5848977487831bcfc78424cd59bd77e842",
            "e604f2782c218f2a8d925778af57ad59645bcc20a8c194b61d01c915151f2e50",
        ),
        "ce5c8072538276acba55bb5f41a885ac23d766c152d23cbc30674166318c5969": (
            112,
            "8197e8c85535cb0c6d205bc001ec45a49a1ba15cef56070ff4ac256dfc0badfe",
            "37d983ef4e8a34d0acd533c75750110fdee26401d84ec94407edbb6814e49685",
        ),
        "595d4ae369e71c1b75ac2fa8a09bea9fc5d14a6c9d424aee23343e9d8465b503": (
            113,
            "c9184cab566d1dfd7835d38866e766a022966f69ed77ab683654358110dd2f91",
            "e63430e9a9a3be5a5f2419d6675907c7d042f3c9d93d4a40884c78dfb9567da8",
        ),
        "e98c2284db6dd5cddbb63c1cf23d17bc7a94345df903522bdf33688c2e393deb": (
            114,
            "e3bd4d0c66764ab5a1f7355cd8f9562024224e36e27b75665da6bc4ed55fa659",
            "ab14d088a1d69de13b35d618d747a4f9f3ce4d6c150730e0f1cd489d3d75b40e",
        ),
        "1fa8653914037cc94dd4bfd45994e2c9a3fdd09b0a648d06c5844a7742ea88f4": (
            115,
            "e4f82128ce28b83aa98cf7b591f5a086216871a34cb3aedd934dca526b181f25",
            "f6c9181c913da3249ae8b28bc7434d8295979c7bcf22451f91044aa36cd42e5b",
        ),
        "094b7eb710f7292337ea4fe2885605a94aa3af270c27aeeba079be77a36e0f05": (
            116,
            "c77733b86d6937b9431a5e33acf7e535590ee1a7fe89a154dd03807ce05ea784",
            "3cdd3b35863ba008e47a4f7a002115dea726144e266800e12492ea306daa2105",
        ),
        "1c482e5db1206c214258eeed0d852472bc170be11de4c35f8b70aaadacb2536f": (
            117,
            "6bbbce6c10c8ae20f2f9a7422c30e4d54cbb7d2de352a004ffccf2ef58f63ca8",
            "23588dac796f80027571182314ee8e462736e3e8a584ba9e2fc6c30ef84015fa",
        ),
        "4a6ca541198a3e0646073401091f55627ea3ac527ed8fedb314c3622d534cdcc": (
            118,
            "90279309a8558c54c22283b28581b4397bbf10712e768056cd420958bc173cab",
            "d9e14bbe105fd7e4d38e2dc296a29a6bf464f8ebb5750229d0da0e21c6cba8a4",
        ),
        "b7d8572f1d083c2103bf851c8453a302c53b2e430142be3d992427fc0994be41": (
            119,
            "583bf80d6e55de4cd25be09d00f97a640240ff3b774e69be14af005305a8bcc2",
            "7ed0c83f560d1c06af258d92fed602f3473102d11a1a9642c8b2e3a166ebb0dc",
        ),
        "9750406187c9f21942ede4aaa2548b4f37e40713024aac7bdc48628e6a28cabc": (
            120,
            "619aed186cbae00bbc087f4aac576ff0248c0a3e94bdfa80057128428da6dd8e",
            "4fa08c1e40ef1877aae14c1de771ead58860fbf15909506786a659ace8da7f15",
        ),
        "63595634ddea42b52e8b9d755f28a4ea1514ba1ff0dd1adc02815c7960eb6175": (
            121,
            "71ea7503b5ebe53c13c1ee08225e62e5864af48e6947c87c98bb0ee3bac40165",
            "aa0c3e0a89dd595457bd04d2c33da2b945372963029364b5db221abd7a601843",
        ),
        "28a7d1ffec9344202f69543241957422c25de3fa5692d83a8eafd889a0aefb6b": (
            122,
            "9ecc5116751ad8e9e88c7256efd0a839c03db9e77ab8b3483cbbff59d0502e2a",
            "ae9bc8bf8e1de23911a3092aef39bcb32d9572f2ea87d3260ce25ba9a8244b0e",
        ),
        "f34460b9fc6939e35ce48cc57d647f5517fcc4779dff64f6754ac74462048f33": (
            123,
            "6e473bc23b2032461c5b6740a930f0eeadfa5185d3819b3a61c809a9ba2555a5",
            "ed41540a4e00db7f493bba9f7ad8fb45e4d04acfe1567225acf5044efd2954b6",
        ),
        "1fba359e93a8da5932da5353bb06848328ca675d7daceb4429ee5427b5ad7ed7": (
            124,
            "844ddedc2590bf46fa9ed76cb82831cfe78f020b135430181cd598d2a33a5201",
            "cb86875c60c2d5dc7ace250c6d0c282ed2341e4c90bb69f48829226a8ae5049f",
        ),
        "f12643389514d438acd4d2b3555d0bb57943c3fa5e74e375a6e3721be193eed8": (
            125,
            "3a08fb0f3942888a3b6a8a78983b0ab55bd1a747bca828d491871bfde5f7b492",
            "c21bf066fcecd89a396910a27c3d4a30318a959ee057ddc4a478ea7af5736258",
        ),
        "4c1d2a4773cc1f7ce370f6f2c3fd613f6894450991b7727ed2387cb1b3efecc7": (
            126,
            "222450a8ec3dc7a3f99dc4c53219d707451f1a1239d6380b3e92958836d53f94",
            "f783584e141ee957039b53b78777c24c5f562f8361db363fb428afa33c8994b5",
        ),
        "b939d9f59eddba4af9cd53765de5873bef00991af9e5e1af2fa4db306f936b60": (
            127,
            "5283b2e61ee511b782d24050c68018dede10eb45528ff87215b9a03612d19bb8",
            "d4117328606a56cfd1e6d7a60ff5a3a584d0b7d48d4ac2db4b47033c43c5cc2d",
        ),
        "1dd53999a3fb22f6e277f770d6a850a7c0656018b09f2fccd7b225afc970aea8": (
            128,
            "221525be985002244f0c7af82e86f6d63137653be8e1ef2d626f363fb4fcedb7",
            "88df4e0d8c33423ed256d393bcaf306a0a3eee7501a9afe8f4ba1449a17def84",
        ),
        "b11221b4dbb59180538a097152c40f219cd54dd9634db6b34228120acb6d694e": (
            129,
            "790d0c1f8e19f8711062e79e75a883c9917e098de70fc097cdd908028b54a3c7",
            "3ffdf69a037a41998d83e74a473256bbe668ff5eb1bbd63c1784fe17733136ac",
        ),
        "21cf2876ac069c1d0e77201a10cd857efa232f56f57de16980b92e2539019c28": (
            130,
            "0e134a59e9fd9e508b05b248a9b90f622f8b2907fd9ed41837e187af1701213d",
            "7c19bf01a465f456a778e524306f4b47fcd7ca41111599bd85c7848378d3abee",
        ),
        "19051675774db217c27701841ca8abf4ce50d76e9debcdd73861573856d2bd21": (
            131,
            "d805fda4e3ff10a4f63e3bd9e6c5ff066a57e1c735f73fd436b7256875ef756e",
            "8243d1f865e11d93f7888c9798eca8f8d034041834244c4ff524a753abe59a82",
        ),
        "c0e42ad64500a34f0b554ec71e243f6c51c1dd60cb57a968f4ed02c83c4f0c2a": (
            132,
            "56fc53883bfa56e680105d444c49e36fb8f26c07f60a4591741a997c584c8d07",
            "a01e8fdd04c8d0417a552a52a90fa08ef83db9ae29dff3a392c72c06d715bc5d",
        ),
        "2a12a3f3ce5dcaed65975fb5dca7951531b6009a17e4680f26861a960cb8053f": (
            133,
            "61ae074176d4e4654534e5196166fa1391d8cd2acc19d65d870e1744c341e69b",
            "881276716c052af04e9f42273141a58eed474c931b1843e5049df07744f4d42e",
        ),
        "48542d93553d2fa55d17de30ba3664274bd4c38e3a335c75769e12ced244fa4c": (
            134,
            "5055db2e795644723d4981015672680bd46e1528d6629c18314475e0e7df5f5c",
            "d16afbac0a47906a36750cba2a62add8efec8c718ef52c4d352e113491c44eb7",
        ),
        "a9b2b58c901af506bad7ed602b458cff88eaeb390973b8b43b6ae48d1861041f": (
            135,
            "95b36d9abd282f79a63ef4886e4d67af503061142efa8bb5587f6babcac2ee0a",
            "e988401692814a33bd1d4475e0c28cbd667fa5f5201614cbf0dbee915e46c67e",
        ),
        "f19e033ab23acd9c65dc79b0722ed9f60edba57cbd51bfdec4b11d3db50f2273": (
            136,
            "94cbc417bf4161ba19c1f679020e2e5461cc4409e1a773880d54c4998fecb606",
            "4ca7dafe5dfcbbab7f9445870be1bd0f1ca48721cd7229a15b45c16e84e89a9a",
        ),
        "dacdbdce9b488ad366ef2c586922eab8d7af7581537b2ef0130433a8b975dda4": (
            137,
            "fe25da8a44f592ccf0f83634869b14d02384b83b2f0a1d9932ca0e1d7f76f904",
            "5b535e1c9dbdb077870a3e13db8a9b2306f9475b957c0e9a7b664ebc3ee7f78e",
        ),
        "8b5212166441b5206be6228f36b61171252f5fbf040524c5247fe3f9a3e1ca4b": (
            138,
            "ddbe0ed2b42c82f28049d81ee73a517f5c10030d3ac38fc4e6150808c95d6304",
            "5600f49abd11c05dc66774800ab31816106898af022cd9d4e1220ac76377d6ef",
        ),
        "c21328f02a48b11e0817a01a792172afd0b50f6c0e73d5bb1433cdd5a309823a": (
            139,
            "0cc745158dfc886df301f3631b8bfe616a7052c8126b87ffb5a08584e4fc64b7",
            "9e563bf53f8f382d8bd7b164e86f2a306517f5a0174af3692d9fddd47862be79",
        ),
        "ee709b087724a8dbfc951f9e1b8e8adc1f54fbb9ccaf62f4ebfd286ec62428a8": (
            140,
            "f3c7e3c01c55e1f0c0cfbaa174a6fc5c2b8367f157426a5e175bb4f52e5c0fe4",
            "b624ea4434d2249479c1836b905e5cd2d4336d57fdaeebc3d98d947d205ad544",
        ),
        "23c8e9231cc2cff59f93ce574acad792909aa8f1c9772618512b233bd22090cb": (
            141,
            "5498d9fea17b39d687afa22f129611d073faef830700ecea0ba392190873c418",
            "ed8585b6a874b1e2e123f399819e49d75079b20e7070560634734b1035b05498",
        ),
        "6803ab8856a423d216982f983e322db72ce56852b8acfaa6245bce637e0dfc48": (
            142,
            "3ee4dc807babfe5424647a84b9b708a66903629177e8803ae6e0f2e430ca8ea2",
            "f9c386e64a3b123ea6d60f6f72aff26db1b05d0af5d63df5180bb66bcbaabee4",
        ),
        "ff32d33a0d0b06456ab3491d15b7510368dbb930796569f5655fd2aaa9f3b242": (
            143,
            "37529eda351ebe60753ca929fecb729648dfe95d995bb935b58328c64a30eef8",
            "b8b783674cf9aff3a4bb5e5042e62405623c356b1fd9d186fe09c8bb37728cea",
        ),
        "bf6be5c7b6e2ed8bcd2bb4e23eb94b9342ad323ff29bbcf937df35f393a8168b": (
            144,
            "0ff800f2ad3f915d29b792901b1394f97476ae11231c46855ffe320d83092d8e",
            "310d7faad73117c5dc8675bc410adc584edf74e0928837898a8c58dfe7b9c24a",
        ),
        "dc86542aa9d127baefa62c76836f441ff5d04fbf85f50f9275ce244da7f368c2": (
            145,
            "eaa3dde1717676645a57f4fc805da47c19ae316ddf15bf9a955cb5dedffa79f6",
            "72b4e3bf2c15061338abe82d24b9cf258dad2a7a6fab9fc052881787cec5ea40",
        ),
        "882b4d69f4f0369294ad9f48b9a95e3efbe4a1169f572f9a61c213b9c346d834": (
            146,
            "ebc096f7283a333f1672a8aa8f3ea2284233a3f5321c328059e59e5ed23c6328",
            "a486cfefcc437c0c1ffd10e55412dacf06343e08cf255c8540f9c1e40d3cb931",
        ),
        "5a8e034fe1af1144de9762913e5c8445e80b167a4fb7cc083c55138eb30b7cce": (
            147,
            "b7c48419b28e6857409813b4432bc7f32455af88a94a733a7d3b7f708e3e8b5c",
            "130f5e8c08f8efab26fba1ca9ab6ee439f2c1865d230cbd626351b9e638ffa75",
        ),
        "a4d44cdf89a0b85d4898e437379d00c65b97c8eeaf733aa6dcc9c36beeb9f666": (
            148,
            "1dd59dfe2861243999518ef0781a6e65dd72f227a77b4389ab8b314fb0c08c64",
            "93bc63bf8b5007fe2871cc18c0c2c63e8e9b972e2e96b626fdb34552305df54d",
        ),
        "b9f3bba873aef6be9d14a60fa5f48575ae625c508b71682794b0526a93df5b84": (
            149,
            "d1d1bf9b0652a4e0b9203b16980a7f479d98613dc1156b435d8eef7f1cdb3827",
            "ac8daeb9ab78ccfa238b747fa6440b0695fc272ae769245554542c5db06d3e07",
        ),
        "d3f8c028155a91620ce8d444591ec466657c30eb19a871352f62821ebea48547": (
            150,
            "b8bc64a862ef1e213114dad0eac14a42e4638e8ee2a706ca3c0f2f86c6f62d09",
            "25386a5bbe0bef2a3b7a6c2a1ac3aa86c09d403f58945f14e89201c291a76182",
        ),
        "402078777cc25a272d929d965e81388c7a41e2a4865ba9559d40f039388e4739": (
            151,
            "0a8a0ca3b0d69bb5ab27c7b1f692a6fc464e77be6d4431c0a0137117e7fc10d3",
            "7b0d97f92018884c905eb1293d3d18c2d11999b01f043f959de746ae66206d25",
        ),
        "15dad0c56e27aecc039e189d6a9fe2a56794dd1fbb4e178ca7a2f113beca19dc": (
            152,
            "8b5fec0c32fe6bc3279fff738daa1ab4d627137e49b4a440aa905227c6f55c9a",
            "d922dbf6a81504ef67f9d47c38a6f22fe6268b12e61f2b7b71c1e52e5b3fc4f5",
        ),
        "99a1113469c9f75933f292884e857fbebd2fa79b0a7a12f94c15ee5fd24ac6bd": (
            153,
            "7ac73360e9fb8d3d48d1133812c1935318f59554ace7fd33bc5726bcf29cbb27",
            "2e257452641863c96eaed08b87192822a8bfac109e4f23fea849264b3603da3c",
        ),
        "8f3fab87ab2211ebfbc3a53ac2a5cd88bcd233a8694719132fb0575b5bb285d8": (
            154,
            "9ff77832ccbf55589ff34ff5ec9a51de6d52b72943d633e0f316a1409bb06580",
            "ef75c4913fab6d4f92fa08c74fe1a509eea79c7c641d0ae03fa92af8865c5799",
        ),
        "b0ad2929f3769a53d604ef61fe8bfcd31da0fcba5c7340ce31114e4f2be98e0d": (
            155,
            "3526120214e79a2efdc4ceca8f270070e72dd6ace3ca2a80d1d85c2ba2ce6fca",
            "910fa58b02500c5b41a444ed7acda2ddb3be356064b6a42d5959ee592346e746",
        ),
        "62ffc7b8698f96d03a8b71309167f5027a96eda60e3765e082684410d6fb0d33": (
            156,
            "e62d430584a8d491e1d0281059217416cf962e381387b7f00d0af29d693208b1",
            "4d86383006ff0928136f8bfbb233c2a8cec066024d8507debd359ca6c709bbcd",
        ),
        "fb971ed106aaccabfe87182c9e42d68d82cb93070da4c1535cc311ae1110a68b": (
            157,
            "0ee1c7e4f91f953735050dd8ce456b33109c1d2e352a1d41f2ee4e662a56825f",
            "c718421458dc1ffd8b6ff33aac4f8f23d94cc80798b0ccbc687634e86252ae37",
        ),
        "102ba8a6c829fe1a40e0637f6719b781b5dd4da1623ce97d86cebc729b50a16e": (
            158,
            "f404804d4fa4ec525d14a98e1b699a09b165699caed34713c4e7ed9fbb7f054c",
            "4b070639e0356c203c86ee42eb3aa597a01e6794ed18356d71299927f0119a9b",
        ),
        "044eae78b7485f1b44da370fba8daedef6e96643e8e716476fca798070973bf6": (
            159,
            "f36c00279466ee2425604822e8dc9206fee0eb0581a60982940b07aac31268c2",
            "45a4f963d7a7c3fc362b7970ac8d3731d41fc728be5a0d00ca139433eb0725ed",
        ),
        "6a060905f67f8bb51010d19e423122d01183de3ab8ec73af0421b6d35af43132": (
            160,
            "598c043cb9b12944db4ba7a1b0d6f4cdac89ce818c806b96a077ee276a5c8e98",
            "06cec49f25dc3482df540e71c91a01881a390b6c73d5ee6fa5a87b3f85470ba8",
        ),
        "52bd4a61fe75ba3116df6e489a4c69219b6023ab47d0005c4c7267ae9e95a8a4": (
            161,
            "cfc06148d2ff0b7a5bfd92e63a8045e5e30e29c16ea1d27defe40e8b3c8f95f5",
            "285a6aaa89cb314558a50af266ca0dce619a3e7469ecb2c02c0f2ce7f7744a11",
        ),
        "9cc7a33b0f4255849cd307d01cf8cb91f88ccbff3532f899b7ed9e0627f4ae08": (
            162,
            "abdf59b04e736cac276a835073070c235e35971974d42e78414dadb3b638fe4e",
            "ee043f6f958699bd1aef1308579477651177098602f0d30a64d239009db40878",
        ),
        "e173cb33fe67e3681f637f34fb1a4a13457681d5003c3caca9a33d3968c957d2": (
            163,
            "71a439742f722b7928002e1b8cffe512c57abfe08dd89b68acdef0afb5385bbe",
            "2d4f44eb5f310eba55154dfedfc7cefdc16ad91533f1aaab72bd14c4bfb808bb",
        ),
        "8c113a9634c8224e20f41c80308b84fe4cd3fb56e0e59c00d866f38e5ccfadcf": (
            164,
            "52bade19356485abd862bf384c95af8a4ececbc441d31bc214a1bb93dd66006c",
            "b371e7ae78349c760b22a66df5dd11ba4dd691d953e44c8bf70bd6a27a5835ec",
        ),
        "ea653d34c4babe3e8bcb866f673fe806055522a610c9222e7380358ff0f48624": (
            165,
            "0b9d3079097ed45e65f3febe7b7883ba527aae96cbe4e943d048633c50524a84",
            "e79462061df2f97b5fca12e32731311e18bad6beffdc8de6bded888491d52c18",
        ),
        "0da545507b2d0b6252d16379f14055e3c93634568d29b427672bbbf65e8154ef": (
            166,
            "11821adc7eca1d5662f7d9dc94b8599e80943c4e96ce63f34cc2b43ef162b25d",
            "bdad7b276a51a1ee5945ddfc8900d49a632f90bd121c6322198e45b7727a5d83",
        ),
        "5f6de4d002602e7eeecdbc0e94aae165a0cfc784be83adc09694d63610807425": (
            167,
            "7faf35e86af7fa5186f1e6b63cb3d99accc426cc2832cac2ce02e8b3812441b9",
            "f8d20399043d77e058baa7877b7a79efeb9593e431cd32f4603e54f78d162d4b",
        ),
        "16d60b7389b718b782ebd6e17853d2b82cb575c7b7232df8dea3cc8b8480d46a": (
            168,
            "0e7492ad0aeae44e5b05d63e8bdc94517af3564ef019ceb9da4bbd6ddc3c2fc4",
            "cfcaac4399131ee9b807e43caedff5d1ae6278a318ac7b599b8f1030969d393c",
        ),
        "c5a586d1e3054a234587c99684583d2999693e337ba4fd64c9efab355fa4dabc": (
            169,
            "df05bb8463c4bdb1fa99f5dfe91e4aacc4eab949c2be4c706db341f842e27971",
            "3df176808bf4923bd18fafec939090171beded9c88c079040b6e6c73e31ad64c",
        ),
        "08fed90a9b41f0d449bec188c253fdfbcab318de750a0ebf3d1da076c659c611": (
            170,
            "02fe103ffcaeef10ce20cf07f1d7a3590326c67f947dcc7c31118dcd8f7d8a22",
            "998632543af4984ce99154a661266160e70de16b8256edaf238c2e43dc00683a",
        ),
        "39df73f6785be1ad1cfcbe3e2cbb96e0b85e5fd78f3840a231e39a7acc6cbe70": (
            171,
            "988867ca8929416b62c22b3be28efd475a30e12f2d16b41e3931e7a74ac6c8e8",
            "c7b96cb5753baa57a2360896f85d5d0b666d0a6f089b7a4e05c00906436dc4d8",
        ),
        "935de8fbfb6a2acc50355a92133858ed4362c1cf0ec78c601f3ce50d9f1211af": (
            172,
            "da1e14623cf2bdd4fad0b30ebd07de2f00d703406bb225a39a7a7f59b12e6922",
            "5935bb39c0d6e2ef7cc2a981b3a735f79d48757b3b07c7b7da1de880b13f8f88",
        ),
        "dcdb1ef9e81ff5b7d8e399399df8a5fc1ebab3f94e3f97db95286ed9431fc341": (
            173,
            "b45a9632acf9fb1b3f59336436dea61fdc24a3227de3ce9db19abf19f7dccd74",
            "36d515eee95ffb1f67714c9ffa60ad4757964ae015d0c4c4563abe5bb2977bac",
        ),
        "44257001299d22f3d28ddc5cf7764d396189f4bce316d7c38f8a650d76dedeea": (
            174,
            "360b3fd6cfa2fc2067b118a5dab09df37c7b01b05e60d8378aea5403bea30530",
            "61fc88ed016a615dd53061eca554f17b738c3921cc3b3e6c2957fd306299a008",
        ),
        "b450da3a02fb531365c429f3c389aa4e2be31bcedf7206d23bd1c3d120c904bf": (
            175,
            "7ae19c13fe04c88ecd5ba8deb39dfea9aac24ebff705294a197c02b1320056ba",
            "c49b3b056d55840a752aa342e541913b5e5d72487d095edac7576a745e84aaac",
        ),
        "562d9454760c11b1b36fe2eb2af5cb6d28ac4b0ca48a564d38de5d4fcfeea725": (
            176,
            "c9171f6928b88e79f6c6ea96baba99a436f3ca7968bc8d9e447ccf9c891dde0c",
            "97365111f9d2c2e1d6fc84be829860e1891ccff744a514ee1c533bfeb0b86c4b",
        ),
        "15a93bb4270a751a7b0415c39f2930cfb9c16c462fa169774c54ca21cfa73bdb": (
            177,
            "f8db392aba2b46f59f5b9e6acf6902251ff08e0bbab31056ba99486d8b29b2ad",
            "567412f17ce0ee05819dc586a9e3f9e9d6e6ef692cb6be9cd1ed2f68d53f09c9",
        ),
        "225ec51a77af952e347b9996fa7fac856659579fa69599746bca78986a24304f": (
            178,
            "d821b00407a6fe0902d8d6443431c7fa268d3a54545f4a06f7bd773b0d5fe564",
            "bf07d1f7c4977f3682e661888b6c8e3ace4bacaf0d1ff45337e0dbd6ac067d66",
        ),
        "15adfe0d63952edb832a25956d7fb3ae0d41b794ae164c510191db848eeede70": (
            179,
            "f285665242c33a12c4d06a3492af0e1df485dd4af4a76c06446d70d5c729084f",
            "8d20a534664bbac7c7616747388727b768afbc09c44e7c619f627a2fd642d341",
        ),
        "ec1e181b4935336cf6127b4b327000f6252ca5225a071dba9d1566272a7ccfd3": (
            180,
            "5825a06706d6059b6b80b8f1d7f4b9fa5cc15c708a646912c0e20811c66a4909",
            "3b964f6e867104a837d5c89ca29c277fb0bafd1f234effcafa81f8933091be47",
        ),
        "f9f254b7442e3b89999b1ebea95027c04d7bb263b4a42d06a221c47dada71483": (
            181,
            "8485d7272e7b1203cfc6198534e7c4375f0d89b46a4338d1352e18b23b46d289",
            "e73bc6a07e668d542f6bb1c6a700f9088231ae961f752004ee6305ac4015b167",
        ),
        "7aa4768d1491a38740f479dd8a482cd5ce15e64d788ebbd5090c54245ac6a5c8": (
            182,
            "2e0863b691b893f0d7c8621c85e7677ed2edfe9287f1c2381b41cf20442ca717",
            "cafe989539e1032653c367e290738c261b32901bb8d148e9f04aa023f5ca390a",
        ),
        "4c748ea9deb3b6fb4e7f69a7d301c235249e5f00954854c9d248a14d2b12386f": (
            183,
            "2e857822fedc07de72eb98ffa193096fa546cd8b11933ba17f0af79406db0e03",
            "b1c102aff7be4d32188fd7e3e5a7a515c8aa93de14ac74dfc5492a4c473629dc",
        ),
        "92800b1f03439a6b843f7188cff0b7f10fdef8ac307fa7dd221e14546b250c1c": (
            184,
            "1bd5e19c2ad76d2fbbbc3fee0c3d58f9532ae9eb70a3570d75c2f3c5d3368fdd",
            "8d43ac127ddde75911f1acbbe933eb10ed49243c69eef4e0583b22e448e77b4b",
        ),
        "adbc40fe21262f9e08f9c2476498974e84f412cbd85725e2c8bd653d0ff3f913": (
            185,
            "0484c2c10de8d30e6cac56732252dbbb22319c040d6640ab501f3facfa089ed4",
            "35f6260cc8be008b7b657abe5eca0191a2bbfa02332e6d78ab09aa7c3da999fe",
        ),
        "69a6330e7d39a749095d1cff5373956e41861ef6536aa21354a12d7144a51084": (
            186,
            "a168d427cf0a9e93683b6f6bae6b19eda846e583075133394cfc52eacf93fee8",
            "795a4a901b9802e799526eca695b94be25c4a3d3bebffe2371ea3db30c395814",
        ),
        "1adb20a81da3385c000c4c390fbdc9630f160bdf414db9adb41d20670907a084": (
            187,
            "c4d3bbdf835d03d8ce41eb4fd1d0507c9866efba6a524cccf6563a3ed8b67cd2",
            "b42f1db3f6854e07f4aa0b2c63689bebff1bb55d9690799ec8e5fa06b1e392fb",
        ),
        "d2e9aa8ed7912ed42d1bda6a09206f9ed46d00ad0a97bc7c1c48b99b54ea5141": (
            188,
            "b6c9d4cab1662ead2b6a32a72eacb929962205e203240aea54ceb6555b70db3d",
            "7c4ca79d816d4c6a4dd241a6a4dac42de928b61f6f191a009715c4d21e931825",
        ),
        "507a6190abe7791cdbcd869073efba6a312dd2412828e48cff95dfa6233dd886": (
            189,
            "71d723b442462932771540d3d1d820b1795f6180155306ef999dbcb3c074c800",
            "98cd72f16e8e0d88faf0c4314a448c2ef7a6c8519916d6b5757f40c301492858",
        ),
        "79a4286ce35e2b6122bc9ac4f6564d179d41ea3f321a47fa9d5188887d07d4af": (
            190,
            "79632dc658d55b6862011148e09eed3c9fe90d8146b9c4d1f3fe636b6b00d4d8",
            "b832d3c01f255cd3c9021c282657be9a5eb476a39c044805679f0a5293907a02",
        ),
        "b18bc184e54e93219ecce9adc23deeb21f511d8b72dbecc672dc45ace60869ae": (
            191,
            "c3dd67fc1e4ac88ce033ea84b337ef2750d0bafb31af4d7f0b196614d22b7e80",
            "ca34c82484578617b9fcbb985c71faff6df9ade13c60d999beccd0e2b30175c7",
        ),
        "d339c8ada71fca889ce3eade16e235d66076b4786c34ccfe217231ac97af5f17": (
            192,
            "aa4662b35d07baabc1dc37d57c40bdefb26736ae9cec50f3ea88241c4ef1a5ab",
            "37f57011259c67b5505e76c7854c688bf7e53cef16c1ec4e531c9ec2c09addf5",
        ),
        "2d4c9616eb41eb58d1e6d1d24fef6cd1efba5b286da37a50333e0089058001df": (
            193,
            "f10eaaf717c9aa037b68e0a7cddec67da7057eee2a2d4008ed23548d46482982",
            "7d2226965ece63d51b5ca522a3a54a99aa2976fa6f8b2f93866b3f50bc08fa74",
        ),
        "ab356ed36d55f602e98ca7cb811dcd88af73922934891dd033a1746f346e39a7": (
            194,
            "f31b2e6aa1f9054e3c4fc08c72c96ca5e169fee094a1d5e9a6e1fec1f6cfedc6",
            "7f9f6b3b4d6623e97dcc0f7cdad3b3ff3c62afde3aba01e9d58d41d3a33e379b",
        ),
        "5a40fd74b1c0a8e2dc8c5c0e34fb1fc761e3e0dba5cea2e67ed3eacdb2e5d31d": (
            195,
            "0da228ec19fa4aaf5e99c980ce2829bbca0526284ce94dac1b5043a072d69669",
            "c5df527ccc4aa82f247e92c4c6c8c1e38dc5d3678cfe57df657a338f341184a3",
        ),
        "cf2afc2af0241a9071f61d188f12c190e984113f91c0cdbe01dbfecbdc5feb89": (
            196,
            "1eca7dbdd72f8e04ec3fdf7db11ea2acda053a17b29344022d808330343233e4",
            "73f90dc4b6d8b19f942b648a44a3e9dd468b59ab2c084555f6bf50201a0b61d7",
        ),
        "de00f626452e609288ab0f622f9c631b65352db2686f6dfce5e1b89710288eaf": (
            197,
            "b09629b79a30a7f3422a4640a3cb2eb3090837eda26dd90fb8c6ed907d5d51fb",
            "b52657a813fb1f29cf0d08200fb37e2f66340dd23ab06874ced02706c85408d2",
        ),
        "3dc2acc9a22a184c8f15a399e6ab963846de9b9a256d84fa9c63e902a2bf5044": (
            198,
            "0cde119ae671bb5d62b8908d3d7abf02114416c1d502e8fecf004c2755618462",
            "90ec9eddc9f41bd5643b5769fbf0b4dd62f187fbfc9d00de5c65cb588448bca3",
        ),
        "2d0e5e129257de08f33a1baa9b707e1cf629dbcc2385109c753ab257db037bdf": (
            199,
            "12a6ee06735f8830ad9ef505b6c7eca9626b702413d4cfe77dba769e9efb1a33",
            "82a82b15ce24a334528e92da5ea218611d94777aaf6248bdc361247c28542954",
        ),
        "e85d2edf513a0d22c8b2553090faa2f58c317ff0e1a1f843f8870ece97f3e383": (
            200,
            "d531ac913f821c343a5726ab6d90c9db5f1d3a09d9111e97a7fdd1870cdb7559",
            "6d576d8da6407e9f874ff769e81c37f0c3617cf7d25257b8bb6b17ba0fd373f6",
        ),
        "a39025b1357f4631f25b6ccbbcc6d1c0097dc7d3592d62984492fc32706ef814": (
            201,
            "d572328fddf2991ca1efde3d636dade316a20f0c1d745b1da96fc37d1ef4b4e9",
            "4c138e21debc404ae688f058dad794eacb8fef565afba9ec249793de17db6768",
        ),
        "2f147fd9ccefbd6b1ad84c19f48caff0f40932cd8c4e93c06c084ec13399c6b7": (
            202,
            "967fdfbdf4166bc1dffebe601c878a69ab8745e8484923ff9e61778ae45d0601",
            "ec58016278e89d866e39e3167877bf004a46a327cb02bbc14f43865a35ecc1de",
        ),
        "b6d80433268758cf3bb925f471d1680086e559a640d963e2f6493bef07d19e2a": (
            203,
            "264ad6572c80e381370d1f6004fec34a656d317f7ecd459eb69d173d88e506e2",
            "bf17a0f5eefc1d7385a2069046cb6d3a03678d23a7f8bc63d147147f0e0df3c4",
        ),
        "6eb4afbd3ff5fc52a90244f34d7e94c565f9fa119b1c2c7712fea7af0f1d9c94": (
            204,
            "42169f50a7586cc03d9a362ff2a477105e967aea3327ebeb4b3bdc70dbdb0376",
            "55764f0c1524efaaee96dcbcf5bec552fd980a928c7773f9a2b8edc8ed209418",
        ),
        "7f088093161e8d1202371eba259bf0be972f43fee7c7b75f1855b92421632d1c": (
            205,
            "b24ee9f5f22af39dd0f6b7979405d36d7852014cbe0856c2043ad32ff350f061",
            "98873bf2413a798fb1d5976bb48febf464b5fc0de76b00fa9ac679ee98cd4136",
        ),
        "c855b11b38d7bcede18ecd81684e948cf8a24da15212ddf84e5659d25e68c52a": (
            206,
            "9d6b1344452eac1a720ce1cbd334adb4de04f9bf90902990963ae5829903cc2a",
            "5aa2f864dc4ed5281d8a71ae1ab4732f7be5b86d4dfb3a2ed0f2a841b76e8076",
        ),
        "64dac2dc41cfedbef07e5b9a0448e4c6f6c3b8984343ebea0f2b0634aae41f49": (
            207,
            "259078ce7c9f9a2113cebc8d3210b89a880db875a01c325370a4ce249afedbda",
            "13edb5878b68e4589eea6af825b41fbf59a5edd854686ea6060800f8c8020b15",
        ),
        "9007edd6190fc39341e9307bc0c232cb643842c6f2609715164476508edc30ae": (
            208,
            "2ce272fe1157a827d5360db7fac825c54bad2e2704554567fc630cd34573f37b",
            "b8b26ca930f46c54e1be3f09529658948c4a66556452d406d06a08b968ec8e0c",
        ),
        "d14fafd388552de6ffc2891455e3e6a7778c9ece259e0b932c04688879f3c77d": (
            209,
            "2257a748ff13f00a77bb65e98c2dff99a0f7f2965d3f866d61d086877a5f9a8c",
            "7b0e53260ffaccccd7be75a38c2bdb6481509096073a112916e585c76413374a",
        ),
        "cac745fe3bb54ff23033af09115eccb38cc12add882a3d0304f8d810886d3c1b": (
            210,
            "beed8f0f78032233d3ca0d7df955466f021f91ab50215f440a94f5fcf826fa34",
            "5a310d55cb7ca97ff4aca03a3499987b5347f73eef12b40760d611b137139661",
        ),
        "c92dcb6cb84055756dd660c2f16c63002a425f3263df053268ec6baed5748fbc": (
            211,
            "121e661ff6b55cf19ffa2d1a88bdebb8441b42273abb43832550ab98cdb6aaea",
            "1a156186ce7e3933d91f20844af0acc6b0f0001feb41f3047df7772ff46be64c",
        ),
        "8d2bdd7a35710dd19c2e1a76203e5df6c8a66e8d7e441014d8b4707815e41664": (
            212,
            "788899d46905775f5f153c936f701c954b7fd81500ef7004dd8c58e8245c371d",
            "34300686f91e631c256b44923797e63b0f75f927293849d3302fa51f2a279d86",
        ),
        "c28592b021b91570fa0549e845d505b98a228bc59a92d37b67e9c28c33c97275": (
            213,
            "2f1810c56c7f4194f489db1fd336a04fb41dfc807a377871cc2f040d3fd740da",
            "dba8bbb280964918e1a5e041aa0998f75de0b0f2edf78de7aa63e0216f348304",
        ),
        "f14ae5c69ad259c767a7783ef6441bf449a92dab183e3e59788d9099d84cd8e1": (
            214,
            "502f40f4a12727030007d6884578639b3846dd6c81e643c029ed875a1ec61854",
            "f3c4e0f8f55b11a0e7566d7993b4198d374ce30746144d7a3bbac709a519575d",
        ),
        "27a8ab10515e387420c0fa2b2898ba9d545ad86a6f8dce5fd7465ca3f91e1b13": (
            215,
            "079c7ae9b99f2ae777a79152dbfb96c7d1e2201315c602129dd2177a05200b7c",
            "72d896214a2e0c92ada7c3e0b87afac79b042637077cc39833e364679ba82a0a",
        ),
        "9080cdbc9da6bc7d810a3a73ffc95843ebfcd20c51d23953b7aaab22da383cf0": (
            216,
            "88df362751f78542be960002b8a3ad4ddd4d0ebcd64999a6b79ed0dd6815dea5",
            "afe7165ce555a924a03dfa1b05682ef56593847d624ed0bd57af79c174fd6612",
        ),
        "ec321fd5835757011f72b3a6501f07530b397b48236d7a533cbb73e46ed1e4b0": (
            217,
            "0251c53d8a5f07c7ed6ac3ccb511f431a05ad76a9856a6f829c356b31a7aeac2",
            "762e2dd2e98aeefc2fe7359272b427a6e1de55fa9a0c463c95024d11db6d6333",
        ),
        "0ef03ca2b7159f0ab106bf6a5e3640d485a3a67f332d6b31be1458660e3e151a": (
            218,
            "5abc100f7e5993a9d1e7df8daf13c59171c20db5736c3fe35e4fc8613f34911b",
            "3f816b93693813d35abae25bb77651bfb3e614c914089f2f970916aae1bc6df4",
        ),
        "5f89754de3fae36a3f5b4f7abaae3cea9d5393750ba9bb7201c78e7fc4069fe6": (
            219,
            "93274897175a1bf9ac7bd4a34bfebc41c9b3620c02efaa2260e289ca451b7694",
            "c9c631fa8386a750611caf4de8384bd0f2549fae86ed7e1fef9b29589ccf0a39",
        ),
        "1762585eeb7bc6b7a4d4fd255ea61f09de0e180543b36e2bf12281f14f451030": (
            220,
            "c7519f0d5ff0c9e17acee9693c407073cf79c24cb900b9f5bc0114dd5c36b238",
            "5c251f3aaaad1fb5ce90cf6d3f31d014b858c6c82333ee201a25d3646edf9a11",
        ),
        "480e8f09a657ad2b472aa5665297e75172bf4cba1f9d1e70f85168c02a51ab27": (
            221,
            "9e909dc18ed8a10593d6f42883e4ec6207dbdcd1a0dbeb6f1d9a51686e080fdf",
            "0c379c65c9c47d43722bd17140765019f4981836e91a9bc4c1f7803ae8cd83ae",
        ),
        "c213f825c0d8dbc876c4eac49d4d8f225a0d030fd082ddf2ee376b79cbd2e9fe": (
            222,
            "df310358898d4a285a436b587936abfa443584dadc905f4229506fa2db9bc737",
            "95e80f217e2222a05c147d19e23f662bda55322e471e643950de7f6e266d5709",
        ),
        "012113b8d39b87bf39d4f3202481ce102311bc38fa364b66cd59d067446ea39d": (
            223,
            "e139d4ea3860887dd403d8013136aae26d883da65389a59cee992835516f67d1",
            "b15f5b1565e84080cc17ea2eda0c40222a8e7d2ab9052a7461f08c8cecef1e33",
        ),
        "edb542608c8c13836d1913a60d2b383052d4e7542d912ca80a291b8577f938f0": (
            224,
            "b7701dec2453a9983cdee6d37c8b20cdb059a38ac06c41f067fff370bade7525",
            "62119bc7e31622fa484c88cac3fe0a8ade06be20965582c02224c77373165f66",
        ),
        "34e3c9688b25694aff4c5ff8ddedad708d6a263abe15626f0906b101aa484872": (
            225,
            "e4b75b0977d4e2621e48b8bd957c578d78aed1a661cf8232f3abdd530879429b",
            "7cbca80fe0a4d9e5ae3f5e762069dd3ea71de7cef773a5a30e0d14c5b0a7a994",
        ),
        "c4de700d7e23f37c79859df1940a479b8c6dbf067f6be0b795a6df57a30fb7f7": (
            226,
            "82d69c2200f251481eda54e734479db8ced19d880d8b57a63b4c5418b5261899",
            "590395f0e5283913e3ec37176885262162f7a6196198c1c4b8e981faf567c82c",
        ),
        "4e77a378f99a417805dbaca3c3601a1254576cc9846e622379ce76cdbe08e6fa": (
            227,
            "8686b31d957ded450e239ffdf35be5ef5de88f2c18465f4ab76a16da6f697d8e",
            "88d915dcce06ce35a1d92a66c1be88ea058181dbd81b9873ffba288dab10cd14",
        ),
        "7f5ef6a28456ce4ac20331e996a558e385927ac19b319116b8e1c7b1682e189c": (
            228,
            "503e07b81adb1f21169f9c9197dae7b87ff9258ce229d381095f29bd01754c37",
            "202adacd0120fdc0e484cd4b0b083ce0b0f271dc443dba9f6d6d9005db1e3b29",
        ),
        "029c8cd5e2b7d72d509928ad8df9b29d693e3787b8652f7cf3655989fba66df1": (
            229,
            "4baaf84da3b56333e51034b5a7070af724467efb0a6158be76e0c4ecece59866",
            "34a36eb59baac341a20db7ea05108be7a0f4ca30dca21e9f102b9d2b31bec246",
        ),
        "c961ce94e0df981ccafc19fbaa7a397156c678d09ce63aa9961ead3169b1f733": (
            230,
            "18bd8cbae8733233b6b00d5853e35a9f60c378a4c916e3717a8e3c02abed33be",
            "009057c55aaeb4726732814fed72b94cecec9302fc4f6e4d49b9add3bed7b4d9",
        ),
        "e02daa03858622946f493eb22f3b7f0097a49293d44e91290f2e4a50524aa6b8": (
            231,
            "1817d446fb262bf0735945b93a5c59f510434deebea81dc1dc94cd219f4a9795",
            "7f3465b84cfc7082abd5753ce5bc2679624d03c813e25cd1d97ab22c1b30fd56",
        ),
        "3d478b90fdfcd5aea22703d4eec1371d6563d9d8e670e91b6f1a7f8f7b9b9a4c": (
            232,
            "ecd7411f16821d0dee9775192ad15c39038a148718b90389946bfdc9bf1584f0",
            "1764679426dba1c98f058b647c4f5aef13ae8e38aea507592b194b0abd64b86c",
        ),
        "9644056ac5adce3b7be79acf1641a267aa2852ea2f0b0512b3ee13f3949340e8": (
            233,
            "ba9bb0bd1bcdfa96478ca1a29f84a1cbb1dddd867cb89969d1400ebb26e21698",
            "90ed79d77d9ddb6b189a5db7cfd0353f589c922e52bf229376e3c18e5b0cd517",
        ),
        "6e60c72c1b41f18a18811a5d3f32693f56223b97c4ddc10ad66c08060ecde01d": (
            234,
            "d8ed2915070fc95d0d1159788e6db6b6a613972336fa635964c88b0c6e19e785",
            "12de804f6a19edeccbee8123f51a26ec571d3d01a46cd9613fc7e5a5a7b4675f",
        ),
        "6c42d511f69a221aceaab7197b871007b46b13a1ded09baae642f027f44a761f": (
            235,
            "88fd6fb457f7e08f31010288d871fdf53b94d8fb93ef6039f1e60de71923c02c",
            "1db7ec1a5ff134507f05c41dd3ad7c14c15ade7a934b72c4274a5d7dad353d98",
        ),
        "6d30f9338d5382499f678c852bea47c66ebc6e5cadda6dbba3a22f5ce2fb7ed6": (
            236,
            "2d820b6bedaef86e1abdc158445157ef4acbd1bc8e1c347a177d1584073ec8fa",
            "51fb4fc6535ce614477cfe20bf554042a68fd767d920c75246468e2f66434a4e",
        ),
        "ef1914bdb98ffe377e2ad7194bf73cb9be6afd0db3ab5dcef0991daccc5f55cc": (
            237,
            "a89665934713c2d6c9aa6eee7b8eb9249f8f1b7de9713fd8eefaecb6b37c449e",
            "6ee282126bb7737a667b9e06111833b3ac0883bfe6b9e0d877329ef3ef6896ea",
        ),
        "3f199f51272edc5e51f5e3185309f36028e6214b614751f25447b7ee6cf39c4c": (
            238,
            "c10b412d8ff2d3fbe8ccb508ace281876b72d7a0394373338f5d38d69f50c534",
            "880eb74aaad0a34a49fbd4376b1c5829b51f358d91817d1614d4a8e35f5e932b",
        ),
        "108d5bbcb560892e603d3937fca37aa80ad56e78d61d3052c0dd3662f386a3c5": (
            239,
            "dc7d7c201d4286fdc768a7638b16a446a2a6a0311226a845a8d15fffce3efa2e",
            "10a6f69c44b1417cc24b89fffc54720c92a9997b0f9406bbc837d1f247630ed4",
        ),
        "3bc5d4b156d4b71c4545f6d212396d5039f1a458a569caead3c9a9fa8e39ae1d": (
            240,
            "683f08d884df1335f8704e4c68333c65972c6f36625bc306ea239090fdc0399b",
            "fdb15a45a483a18c8adfe068e71225eadd7e0931b1ef27c83cdee85286abd19d",
        ),
    }

    @classmethod
    def _pre_move_digest_mismatches(cls, raw_steps: list[dict]) -> list[str]:
        """Return frozen pre-move entries whose order or evidence changed.

        A prose-only difference passes only when the step carries the
        reviewed ``prose_only: true`` marker, mirroring the retained
        vintage gate's identity rule.
        """
        by_key_digest: dict[str, tuple[str, dict]] = {}
        for step in raw_steps:
            version_key = f"{step['minimum']}/{step['id']}"
            key_digest = hashlib.sha256(version_key.encode()).hexdigest()
            by_key_digest[key_digest] = (version_key, step)
        mismatches: list[str] = []
        for key_digest, (order, evidence_digest, prose_digest) in sorted(
            cls._PRE_MOVE_STEPS.items()
        ):
            found = by_key_digest.get(key_digest)
            if found is None:
                mismatches.append(f"{key_digest[:12]}: missing")
                continue
            version_key, step = found
            evidence = {
                field: value
                for field, value in step.items()
                if field not in {"order", "prose_only", "title", "adoption_steps"}
            }
            prose = {field: step.get(field) for field in ("title", "adoption_steps")}
            evidence_actual = hashlib.sha256(
                json.dumps(evidence, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            prose_actual = hashlib.sha256(
                json.dumps(prose, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            if (
                step["order"] != order
                or evidence_actual != evidence_digest
                or (prose_actual != prose_digest and step.get("prose_only") is not True)
            ):
                mismatches.append(f"{version_key}: changed")
        return mismatches

    def test_shipped_steps_match_the_pre_move_digest(self) -> None:
        """The split shipped steps keep their pre-move evidence and order.

        Every entry the move relocated matches its frozen order and
        evidence digest; a prose difference passes only with the reviewed
        marker. Steps appended after the move are allowed and keep their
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
        edited[0]["class"] = (
            "package" if edited[0].get("class") != "package" else "manual"
        )
        assert self._pre_move_digest_mismatches(edited) == [f"{first_key}: changed"]

        clarified = fresh()
        clarified[0]["title"] = "Clarified title"
        clarified[0]["adoption_steps"] = ["Clarified adoption text."]
        clarified[0]["prose_only"] = True
        assert self._pre_move_digest_mismatches(clarified) == []

        unmarked_index = next(
            index
            for index, step in enumerate(shipped)
            if step.get("prose_only") is not True
        )
        unmarked_key = (
            f"{shipped[unmarked_index]['minimum']}/{shipped[unmarked_index]['id']}"
        )
        unmarked = fresh()
        unmarked[unmarked_index]["title"] = "tampered"
        assert self._pre_move_digest_mismatches(unmarked) == [
            f"{unmarked_key}: changed"
        ]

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
        """Index metadata and module vintages are the pre-move baseline too.

        The pin covers the index (floor, ``railway``, the ``*_since``
        boundaries including the structured-evidence introduction and its
        fixed grandfathered set, added after the move) and the four module
        vintage tuples exactly as they stood
        before the release-file move, now read from the release files'
        ``module_steps`` entries the manifests' blocks folded into; an
        index-only mutation changes the digest and fails this control.
        """
        index = yaml.safe_load(
            PROJECT_CONTRACT_DECLARATION_PATH.read_text(encoding="utf-8")
        )
        modules: dict[str, dict] = {}
        releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
        for release_file in sorted(releases_dir.glob("*.yml")):
            payload = yaml.safe_load(release_file.read_text(encoding="utf-8"))
            for entry in payload.get("module_steps", []):
                modules[entry["module"]] = {
                    "id": entry.get("id"),
                    "minimum": entry.get("minimum", release_file.stem),
                    "manual_adoption_steps": entry.get("manual_adoption_steps"),
                }

        def digest(payload: dict) -> str:
            canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            return hashlib.sha256(canonical.encode()).hexdigest()

        pinned = "cc1c51bc397d053f09bd61d42f0b5f23dfc7d32efe7fb2d4830d6c5447594075"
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
        shipped_module_steps: dict[str, list[dict]] = {}
        if "steps" in shipped:
            shipped_steps = shipped["steps"]
        else:
            shipped_steps = []
            releases_dir = PROJECT_CONTRACT_DECLARATION_PATH.parent / "contract_steps"
            for release_file in sorted(releases_dir.glob("*.yml")):
                payload = yaml.safe_load(release_file.read_text(encoding="utf-8"))
                shipped_steps.extend(payload.get("steps", []))
                shipped_module_steps.setdefault(release_file.stem, []).extend(
                    payload.get("module_steps", [])
                )
            shipped_steps.sort(key=lambda step: step["order"])
        index = {key: value for key, value in shipped.items() if key != "steps"}
        payloads: dict[str, dict] = {}
        for position, step in enumerate(shipped_steps):
            order = (
                {85: 86, 86: 85}.get(position, position) if swap_orders else position
            )
            entry = {**step, "order": order}
            if tamper_title and position == 0:
                entry["title"] = f"{entry['title']} tampered"
            payloads.setdefault(str(step["minimum"]), {}).setdefault(
                "steps", []
            ).append(entry)
        for release, entries in shipped_module_steps.items():
            if entries:
                payloads.setdefault(release, {})["module_steps"] = entries
        files = {
            release: yaml.safe_dump(payload, sort_keys=False)
            for release, payload in payloads.items()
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
        assert split.module_vintages == shipped.module_vintages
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
