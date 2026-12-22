"""Tests for the canonical apply-intent value and its ledger retention."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

from quickscale_core.apply import (
    APPLY_STEPS,
    INTENT_FORMAT_VERSION,
    ApplyExecutor,
    ApplyIntent,
    ApplyIntentError,
    ApplyIntentRecord,
    IntentMatch,
    LedgerManager,
    RecoveryLedger,
    build_apply_intent,
    classify_intent,
)
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ModuleConfig,
    ProjectConfig,
    QuickScaleConfig,
)

_PINNED_CANONICAL_JSON = (
    '{"desired":{"config_version":"1","docker":{"build":true,"start":true},'
    '"modules":{},"project":{"package":"demo","slug":"demo",'
    '"theme":"showcase_react"}},"execution":{"deploy_requested":false,'
    '"docker_enabled":true,"modules_enabled":true,"split_refs":{}},"format":1}'
)
_PINNED_DIGEST = "81ed155f7bcf9ce50a0c4e75b84c4bc16e2a34ad9f753c2caab39d56d93941d1"


def _config(
    *,
    slug: str = "demo",
    package: str = "demo",
    theme: str = "showcase_react",
    modules: dict[str, ModuleConfig] | None = None,
    docker_start: bool = True,
    docker_build: bool = True,
) -> QuickScaleConfig:
    return QuickScaleConfig(
        version="1",
        project=ProjectConfig(slug=slug, package=package, theme=theme),
        modules=modules or {},
        docker=DockerConfig(start=docker_start, build=docker_build),
    )


def _modules(**modules: dict[str, Any]) -> dict[str, ModuleConfig]:
    return {
        name: ModuleConfig(name=name, options=options)
        for name, options in modules.items()
    }


def _analytics_modules() -> dict[str, ModuleConfig]:
    return _modules(
        analytics={
            "enabled": True,
            "provider": "posthog",
            "posthog_api_key_env_var": "POSTHOG_API_KEY",
        }
    )


class TestApplyIntentCanonicalization:
    """Equivalent desired inputs produce one digest."""

    def test_pinned_payload_and_digest(self) -> None:
        intent = build_apply_intent(_config())

        assert intent.canonical_json == _PINNED_CANONICAL_JSON
        assert intent.digest == _PINNED_DIGEST
        assert intent.format_version == INTENT_FORMAT_VERSION

    def test_list_option_values_are_canonicalised(self) -> None:
        intent = build_apply_intent(
            _config(
                modules=_modules(blog={"api_allowed_image_formats": ["png", "webp"]})
            )
        )

        modules = intent.to_payload()["desired"]["modules"]
        assert modules["blog"]["options"]["api_allowed_image_formats"] == [
            "png",
            "webp",
        ]

    def test_key_order_does_not_change_digest(self) -> None:
        first = _config(
            modules=_modules(
                analytics={"enabled": True, "provider": "posthog"},
                blog={"posts_per_page": 10},
            )
        )
        reordered = _config(
            modules={
                "blog": ModuleConfig(name="blog", options={"posts_per_page": 10}),
                "analytics": ModuleConfig(
                    name="analytics",
                    options={"provider": "posthog", "enabled": True},
                ),
            }
        )

        assert build_apply_intent(first).digest == build_apply_intent(reordered).digest

    def test_split_ref_order_does_not_change_digest(self) -> None:
        first = build_apply_intent(
            _config(),
            split_refs={"blog": "splits/blog-module", "analytics": "splits/analytics"},
        )
        reordered = build_apply_intent(
            _config(),
            split_refs={"analytics": "splits/analytics", "blog": "splits/blog-module"},
        )

        assert first.digest == reordered.digest

    def test_omitted_and_explicit_default_options_compare_equal(self) -> None:
        omitted = build_apply_intent(_config(modules=_modules(analytics={})))
        explicit = build_apply_intent(
            _config(modules=_modules(analytics={"enabled": True}))
        )

        assert omitted.digest == explicit.digest
        modules = omitted.to_payload()["desired"]["modules"]
        assert modules["analytics"]["options"]["enabled"] is True
        assert modules["analytics"]["manifest_version"]

    def test_manifest_version_binds_the_option_contract(self) -> None:
        manifest = load_module_manifest_with_fallback("analytics")
        other_contract = replace(manifest, version="99.0.0")
        base = build_apply_intent(_config(modules=_modules(analytics={})))
        changed = build_apply_intent(
            _config(modules=_modules(analytics={})),
            manifests={"analytics": other_contract},
        )

        assert changed.digest != base.digest

    def test_digest_is_lowercase_sha256(self) -> None:
        digest = build_apply_intent(_config()).digest

        assert len(digest) == 64
        assert digest == digest.lower()
        assert set(digest) <= set("0123456789abcdef")


class TestApplyIntentChanges:
    """A changed desired input or execution choice changes the identity."""

    @pytest.mark.parametrize(
        "changed",
        [
            pytest.param(lambda: _config(slug="other"), id="slug"),
            pytest.param(lambda: _config(package="other_package"), id="package"),
            pytest.param(lambda: _config(theme="another_theme"), id="theme"),
            pytest.param(lambda: _config(docker_start=False), id="docker-start"),
            pytest.param(lambda: _config(docker_build=False), id="docker-build"),
            pytest.param(
                lambda: _config(
                    modules=_modules(
                        analytics={"enabled": False, "provider": "posthog"}
                    )
                ),
                id="module-option",
            ),
            pytest.param(
                lambda: _config(
                    modules={
                        **_analytics_modules(),
                        "blog": ModuleConfig(name="blog", options={}),
                    }
                ),
                id="module-added",
            ),
            pytest.param(
                lambda: _config(
                    modules=_modules(
                        analytics={
                            "enabled": True,
                            "provider": "posthog",
                            "exclude_staff": True,
                        }
                    )
                ),
                id="mutable-option-added",
            ),
        ],
    )
    def test_desired_input_change_changes_digest(self, changed: Any) -> None:
        base = build_apply_intent(_config(modules=_analytics_modules()))

        assert build_apply_intent(changed()).digest != base.digest

    @pytest.mark.parametrize(
        "execution",
        [
            pytest.param({"modules_enabled": False}, id="no-modules"),
            pytest.param({"docker_enabled": False}, id="no-docker"),
            pytest.param(
                {"split_refs": {"analytics": "splits/analytics-module"}},
                id="split-ref",
            ),
            pytest.param({"deploy_requested": True}, id="deploy-requested"),
            pytest.param(
                {
                    "deploy_requested": True,
                    "deploy_target": ("project-1", "production", "service-1"),
                },
                id="deploy-target",
            ),
        ],
    )
    def test_execution_choice_change_changes_digest(
        self, execution: dict[str, Any]
    ) -> None:
        base = build_apply_intent(_config(modules=_analytics_modules()))

        changed = build_apply_intent(_config(modules=_analytics_modules()), **execution)

        assert changed.digest != base.digest


class TestApplyIntentNonsecret:
    """The payload is allowlisted and never reads the environment."""

    def test_environment_values_are_not_included(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("QS_TEST_ONLY_SECRET", "sk_live_do_not_persist")
        intent = build_apply_intent(_config(modules=_analytics_modules()))

        assert "sk_live_do_not_persist" not in intent.canonical_json
        assert "QS_TEST_ONLY_SECRET" not in intent.canonical_json

    def test_environment_variable_names_are_included(self) -> None:
        intent = build_apply_intent(_config(modules=_analytics_modules()))

        assert "posthog_api_key_env_var" in intent.canonical_json
        assert "POSTHOG_API_KEY" in intent.canonical_json

    def test_payload_has_only_allowlisted_sections(self) -> None:
        payload = build_apply_intent(_config(modules=_analytics_modules())).to_payload()

        assert set(payload) == {"format", "desired", "execution"}
        assert set(payload["desired"]) == {
            "config_version",
            "project",
            "modules",
            "docker",
        }
        assert set(payload["execution"]) == {
            "modules_enabled",
            "docker_enabled",
            "split_refs",
            "deploy_requested",
        }

    def test_deploy_target_keys_appear_only_when_proved(self) -> None:
        base = build_apply_intent(_config()).to_payload()
        proved = build_apply_intent(
            _config(),
            deploy_requested=True,
            deploy_target=("project-1", "production", "service-1"),
        ).to_payload()

        assert "deploy_project_id" not in base["execution"]
        assert proved["execution"]["deploy_project_id"] == "project-1"
        assert proved["execution"]["deploy_environment_id"] == "production"
        assert proved["execution"]["deploy_service_id"] == "service-1"

    def test_applied_state_fields_are_absent(self) -> None:
        intent = build_apply_intent(_config(modules=_analytics_modules()))

        for field in (
            "managed_files",
            "managed_regions",
            "created_at",
            "last_applied",
            "commit_sha",
            "embedded_at",
            "project_contract",
        ):
            assert field not in intent.canonical_json


class TestBuildApplyIntentValidation:
    """The builder refuses values the canonical payload cannot represent."""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"modules_enabled": 1},
            {"docker_enabled": "yes"},
            {"deploy_requested": None},
            {"deploy_target": ("project-1", "production")},
            {"deploy_target": ("project-1", "", "service-1")},
            {"deploy_target": "project-1-production-service-1"},
            {"split_refs": {"analytics": 3}},
            {"split_refs": {"": "splits/x"}},
        ],
    )
    def test_invalid_arguments_raise(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ApplyIntentError):
            build_apply_intent(_config(), **kwargs)

    def test_unsupported_value_type_raises(self) -> None:
        with pytest.raises(ApplyIntentError, match="unsupported value type"):
            ApplyIntent(
                desired_inputs={"value": {1, 2}},
                execution_choices={},
            )

    def test_non_string_mapping_key_raises(self) -> None:
        with pytest.raises(ApplyIntentError, match="non-string key"):
            ApplyIntent(desired_inputs={1: "value"}, execution_choices={})

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"desired_inputs": ["not-a-mapping"], "execution_choices": {}},
            {"desired_inputs": {}, "execution_choices": ["not-a-mapping"]},
        ],
    )
    def test_non_mapping_top_level_sections_raise(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ApplyIntentError, match="must be a mapping"):
            ApplyIntent(**kwargs)

    def test_manifest_name_mismatch_raises(self) -> None:
        wrong = SimpleNamespace(name="other", version="1")

        with pytest.raises(ApplyIntentError, match="identifies itself as"):
            build_apply_intent(
                _config(modules=_modules(analytics={})),
                manifests={"analytics": wrong},  # type: ignore[dict-item]
            )


class TestApplyIntentRecord:
    """The ledger record validates and round-trips its own fields."""

    def test_round_trip(self) -> None:
        record = ApplyIntentRecord(digest="a" * 64)

        assert record.to_dict() == {"format": 1, "digest": "a" * 64}
        assert ApplyIntentRecord.from_dict(record.to_dict()) == record

    @pytest.mark.parametrize(
        ("data", "match"),
        [
            ("not-a-mapping", "must be a mapping"),
            ({}, "missing required field 'format'"),
            ({"format": 1}, "missing required field 'digest'"),
            ({"format": 1, "digest": "a" * 64, "extra": True}, "unknown field"),
        ],
    )
    def test_malformed_record_raises(self, data: Any, match: str) -> None:
        with pytest.raises(ApplyIntentError, match=match):
            ApplyIntentRecord.from_dict(data)

    @pytest.mark.parametrize(
        "digest",
        ["", "A" * 64, "a" * 63, "g" * 64, 1],
    )
    def test_invalid_digest_raises(self, digest: Any) -> None:
        with pytest.raises(ApplyIntentError, match="digest"):
            ApplyIntentRecord(digest=digest)

    def test_newer_format_is_refused(self) -> None:
        with pytest.raises(ApplyIntentError, match="newer QuickScale"):
            ApplyIntentRecord.from_dict({"format": 2, "digest": "a" * 64})

    @pytest.mark.parametrize("fmt", [0, -1])
    def test_unsupported_older_format_is_refused(self, fmt: int) -> None:
        with pytest.raises(ApplyIntentError, match="unsupported apply intent format"):
            ApplyIntentRecord.from_dict({"format": fmt, "digest": "a" * 64})

    def test_non_integer_format_is_refused(self) -> None:
        with pytest.raises(ApplyIntentError, match="must be an integer"):
            ApplyIntentRecord.from_dict({"format": "1", "digest": "a" * 64})

    def test_boolean_format_is_refused(self) -> None:
        with pytest.raises(ApplyIntentError, match="must be an integer"):
            ApplyIntentRecord.from_dict({"format": True, "digest": "a" * 64})


class TestIntentClassification:
    """Recorded versus current intent is classified explicitly."""

    def test_absent_record_is_legacy(self) -> None:
        current = build_apply_intent(_config())

        assert classify_intent(None, current) is IntentMatch.LEGACY

    def test_same_digest_is_same(self) -> None:
        current = build_apply_intent(_config())

        assert classify_intent(current.to_record(), current) is IntentMatch.SAME

    def test_different_digest_is_mismatched(self) -> None:
        current = build_apply_intent(_config())
        recorded = build_apply_intent(_config(slug="other")).to_record()

        assert classify_intent(recorded, current) is IntentMatch.MISMATCHED


class TestIntentLedgerRetention:
    """Intent survives checkpoints and disappears with the ledger."""

    def test_checkpoint_step_preserves_intent(self, tmp_path: Path) -> None:
        intent = build_apply_intent(_config(modules=_analytics_modules()))
        manager = LedgerManager(tmp_path)
        manager.save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                intent=intent.to_record(),
            )
        )

        ApplyExecutor(tmp_path).checkpoint_step(APPLY_STEPS[0])

        loaded = manager.load()
        assert loaded is not None
        assert loaded.intent == intent.to_record()
        assert loaded.resume_checkpoint is not None
        assert loaded.resume_checkpoint.resume_step_id == APPLY_STEPS[1].step_id

    @pytest.mark.parametrize("step", APPLY_STEPS, ids=lambda item: item.step_id)
    def test_every_checkpoint_boundary_preserves_intent(
        self, tmp_path: Path, step: Any
    ) -> None:
        intent = build_apply_intent(_config(modules=_analytics_modules()))
        manager = LedgerManager(tmp_path)
        manager.save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                intent=intent.to_record(),
            )
        )

        ApplyExecutor(tmp_path).checkpoint_step(step)

        loaded = manager.load()
        assert loaded is not None
        assert loaded.intent == intent.to_record()
        assert loaded.resume_checkpoint is not None

    def test_completion_removes_intent_with_the_ledger(self, tmp_path: Path) -> None:
        intent = build_apply_intent(_config())
        manager = LedgerManager(tmp_path)
        manager.save(
            RecoveryLedger(
                git_index_checkpoint="abc123",
                intent=intent.to_record(),
            )
        )

        manager.ledger_file.unlink()

        assert manager.load() is None
        assert list((tmp_path / ".quickscale").iterdir()) == []


class TestIntentPackageSurface:
    """The apply package exports the intent contract."""

    def test_intent_symbols_are_importable_from_apply(self) -> None:
        from quickscale_core.apply import ApplyIntent as ImportedIntent
        from quickscale_core.apply import ApplyIntentError as ImportedError
        from quickscale_core.apply import ApplyIntentRecord as ImportedRecord
        from quickscale_core.apply import IntentMatch as ImportedMatch
        from quickscale_core.apply import build_apply_intent as imported_builder
        from quickscale_core.apply import classify_intent as imported_classifier

        assert ImportedIntent is ApplyIntent
        assert ImportedError is ApplyIntentError
        assert ImportedRecord is ApplyIntentRecord
        assert ImportedMatch is IntentMatch
        assert imported_builder is build_apply_intent
        assert imported_classifier is classify_intent
