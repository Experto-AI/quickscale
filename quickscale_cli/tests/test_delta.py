"""Tests for delta detection"""

from quickscale_core.schema.config_schema import (
    DockerConfig,
    ModuleConfig,
    ProjectConfig,
    QuickScaleConfig,
)
from quickscale_core.schema.delta import (
    ConfigDelta,
    ModuleConfigDelta,
    compute_delta,
    format_delta,
)
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
)


class TestComputeDelta:
    """Tests for compute_delta function"""

    def test_delta_no_state_new_project(self):
        """Test delta computation for a new project with no existing state"""
        # Desired config
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
                "blog": ModuleConfig(name="blog", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # No existing state
        delta = compute_delta(config, None)

        assert delta.has_changes is True
        assert set(delta.modules_to_add) == {"auth", "blog"}
        assert delta.modules_to_remove == []
        assert delta.modules_unchanged == []
        assert delta.theme_changed is False
        assert delta.new_theme == "showcase_react"

    def test_delta_no_changes(self):
        """Test delta computation when config matches state"""
        # Desired config
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # Existing state matches config
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is False
        assert delta.modules_to_add == []
        assert delta.modules_to_remove == []
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is False

    def test_delta_add_modules(self):
        """Test delta computation when adding new modules"""
        # Desired config with new module
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
                "blog": ModuleConfig(name="blog", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # Existing state without blog module
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is True
        assert set(delta.modules_to_add) == {"blog"}
        assert delta.modules_to_remove == []
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is False

    def test_delta_remove_modules(self):
        """Test delta computation when removing modules"""
        # Desired config without blog module
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # Existing state with blog module
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
                "blog": ModuleState(name="blog", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is True
        assert delta.modules_to_add == []
        assert set(delta.modules_to_remove) == {"blog"}
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is False

    def test_delta_theme_change(self):
        """Test delta computation when theme changes"""
        # Desired config with different theme
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # Existing state with different theme (showcase_html is the old/retired theme)
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_html"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is True
        assert delta.modules_to_add == []
        assert delta.modules_to_remove == []
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is True
        assert delta.old_theme == "showcase_html"
        assert delta.new_theme == "showcase_react"

    def test_delta_package_only_change(self):
        """A package-only edit is a change, never a match"""
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp",
                package="renamedapp",
                theme="showcase_react",
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is True
        assert delta.modules_to_add == []
        assert delta.modules_to_remove == []
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is False
        assert delta.package_changed is True
        assert delta.old_package == "myapp"
        assert delta.new_package == "renamedapp"

    def test_config_delta_positional_config_deltas_binding_preserved(self):
        """The eighth positional argument stays the config-deltas map"""
        module_delta = ModuleConfigDelta(module_name="auth")
        delta = ConfigDelta(
            True, ["blog"], [], [], False, None, None, {"auth": module_delta}
        )

        assert delta.config_deltas == {"auth": module_delta}
        assert delta.package_changed is False

    def test_delta_multiple_changes(self):
        """Test delta computation with multiple changes"""
        # Desired config
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
                "listings": ModuleConfig(name="listings", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )

        # Existing state
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
                "blog": ModuleState(name="blog", options={}),
            },
        )

        delta = compute_delta(config, state)

        assert delta.has_changes is True
        assert set(delta.modules_to_add) == {"listings"}
        assert set(delta.modules_to_remove) == {"blog"}
        assert set(delta.modules_unchanged) == {"auth"}
        assert delta.theme_changed is False


class TestFormatDelta:
    """Tests for format_delta function"""

    def test_format_no_changes(self):
        """Test formatting delta with no changes"""
        # Create delta with no changes
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )
        delta = compute_delta(config, state)

        formatted = format_delta(delta)

        assert "No changes detected" in formatted
        assert "Configuration matches applied state" in formatted

    def test_format_add_modules(self):
        """Test formatting delta with modules to add"""
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
                "blog": ModuleConfig(name="blog", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
            },
        )
        delta = compute_delta(config, state)

        formatted = format_delta(delta)

        assert "Changes to apply:" in formatted
        assert "Modules to add" in formatted
        assert "+ blog" in formatted
        assert "Modules unchanged" in formatted
        assert "auth" in formatted

    def test_format_remove_modules(self):
        """Test formatting delta with modules to remove"""
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp", package="myapp", theme="showcase_react"
            ),
            modules={
                "auth": ModuleConfig(name="auth", options={}),
            },
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", options={}),
                "blog": ModuleState(name="blog", options={}),
            },
        )
        delta = compute_delta(config, state)

        formatted = format_delta(delta)

        assert "Changes to apply:" in formatted
        assert "Modules to remove" in formatted
        assert "- blog" in formatted

    def test_format_theme_change(self):
        """Test formatting delta with theme change"""
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={},
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_html"),
            modules={},
        )
        delta = compute_delta(config, state)

        formatted = format_delta(delta)

        assert "Changes to apply:" in formatted
        assert "Theme:" in formatted
        assert "showcase_html" in formatted
        assert "showcase_react" in formatted
        assert "WARNING" in formatted

    def test_format_package_change(self):
        """Test formatting delta with a package-only change"""
        config = QuickScaleConfig(
            version="1",
            project=ProjectConfig(
                slug="myapp",
                package="renamedapp",
                theme="showcase_react",
            ),
            modules={},
            docker=DockerConfig(start=True, build=True),
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={},
        )
        delta = compute_delta(config, state)

        formatted = format_delta(delta)

        assert "Changes to apply:" in formatted
        assert "Package: myapp → renamedapp" in formatted
        assert "WARNING" in formatted
        assert "No changes detected" not in formatted
