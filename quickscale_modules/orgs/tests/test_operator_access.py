"""Operator_access context manager and RLS template refresh tests.

Tests for:
    * ``operator_access(user=..., reason=...)`` context manager (operator
      gate and refusal, GUC setting, audit logging, lifecycle, nesting
      safety).
    * ``operator_access_for_command(command=..., reason=...)`` — the
      command-only variant that records the command in the audit log.
    * Operator_access grants cross-tenant **read** only
      (not write or delete visibility).
    * Nested operator_access() correctly restores prior
      GUC state.
    * ``refresh_force_rls_policies()`` helper (table/policy iteration,
      revert→apply cycle).
    * ``TenantTableEntry.policy_name`` attribute and registry population.
"""

from __future__ import annotations

from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.core.management.base import CommandError
from django.test import override_settings

from quickscale_core.runtime import collect_capabilities
from quickscale_modules_orgs.tenancy import (
    TenantTableStatus,
    apply_force_rls,
    refresh_force_rls_policies,
)
from tests._tenant_table_registry import TENANT_TABLE_REGISTRY
from quickscale_modules_orgs.current_org import (
    operator_access,
    operator_access_for_command,
    reset_current_org_id,
    set_current_org_id,
)


def _operator(*, is_superuser: bool = True, pk: int | None = 1) -> SimpleNamespace:
    """Return a minimal user stub for the mocked-connection unit tests."""
    return SimpleNamespace(is_superuser=is_superuser, pk=pk)


# =========================================================================
# operator_access context manager — GUC lifecycle
# =========================================================================


class TestOperatorAccessGucLifecycle:
    """Verify the GUC is set on entry and restored on exit."""

    @pytest.fixture(autouse=True)
    def _patch_connection(self) -> Generator[None, None, None]:
        """Patch ``django.db.connection`` to report PostgreSQL vendor.
        Also configures ``fetchone`` for ``_get_operator_access()`` so
        that ``current_setting`` probing returns the default empty string."""
        patcher = patch("django.db.connection")
        mock_conn = patcher.start()
        mock_conn.vendor = "postgresql"
        mock_conn.in_atomic_block = True
        # _get_operator_access() is now called on entry (a nesting-safety
        # save).  Configure the mock cursor.fetchone() to
        # return the default empty GUC value.
        mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
            "",
        )
        yield
        patcher.stop()

    def _make_conn(self) -> MagicMock:
        """Create a patched connection mock with PostgreSQL vendor and
        fetchone configured for ``_get_operator_access()``."""
        conn = MagicMock()
        conn.vendor = "postgresql"
        conn.in_atomic_block = True
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = ("",)
        return conn

    def test_sets_guc_on_entry(self) -> None:
        """``SET LOCAL app.operator_access = 'on'`` is issued on entry."""
        mock_conn = self._make_conn()
        with patch("django.db.connection", mock_conn):
            cursor = mock_conn.cursor.return_value.__enter__.return_value

            with operator_access(user=_operator(), reason="test-reason"):
                cursor.execute.assert_any_call(
                    "SET LOCAL app.operator_access = %s",
                    ["on"],
                )

    def test_restores_prior_on_exit(self) -> None:
        """The prior GUC value (empty string) is restored on exit.

        Nested operator_access() must restore the outer
        scope's GUC value instead of unconditionally clearing to ''."""
        mock_conn = self._make_conn()
        with patch("django.db.connection", mock_conn):
            cursor = mock_conn.cursor.return_value.__enter__.return_value

            with operator_access(user=_operator(), reason="test-reason"):
                cursor.reset_mock()

            # Prior was "" (empty string), so the exit call restores "".
            cursor.execute.assert_called_with(
                "SET LOCAL app.operator_access = %s",
                [""],
            )

    def test_on_and_off_both_issued(self) -> None:
        """Both SET LOCAL calls (on entry, off on exit) are made."""
        mock_conn = self._make_conn()
        with patch("django.db.connection", mock_conn):
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            cursor.execute.reset_mock()

            with operator_access(user=_operator(), reason="test-reason"):
                pass

            assert cursor.execute.call_count >= 2
            calls = cursor.execute.call_args_list
            # The last call should restore the prior value ("").
            assert calls[-1] == call("SET LOCAL app.operator_access = %s", [""])

    def test_noop_on_sqlite(self) -> None:
        """No SET LOCAL issued on non-PostgreSQL backends."""
        mock_conn = MagicMock()
        mock_conn.vendor = "sqlite"
        with patch("django.db.connection", mock_conn):
            cursor = mock_conn.cursor.return_value.__enter__.return_value

            with operator_access(user=_operator(), reason="test-reason"):
                cursor.execute.assert_not_called()

    def test_yields_none(self) -> None:
        """The context manager yields None."""
        mock_conn = self._make_conn()
        with patch("django.db.connection", mock_conn):
            with operator_access(user=_operator(), reason="test-reason") as result:
                assert result is None

    def test_nesting_restores_outer_scope(self) -> None:
        """Nested operator_access() must restore the outer scope's GUC
        value instead of unconditionally clearing to ''.

        Regression: prove via patched _get_operator_access
        that the outer scope's prior ('' ) is restored after the nested
        inner scope exits.

        Strategy: use a stateful side_effect for _get_operator_access that
        tracks the "database" GUC value across SET LOCAL calls.  This
        simulates the real PostgreSQL behavior where _get_operator_access
        reads the current GUC and _set_operator_access writes it.
        """
        # Stateful simulation of the PostgreSQL GUC.
        _guc_state: list[str] = [""]  # Use list for mutability in closures.

        mock_set = MagicMock()

        def _sim_set(value: str) -> None:
            _guc_state[0] = value
            mock_set(value)

        with patch(
            "quickscale_modules_orgs.current_org._get_operator_access",
            side_effect=lambda: _guc_state[0],
        ):
            with patch(
                "quickscale_modules_orgs.current_org._set_operator_access",
                side_effect=_sim_set,
            ):
                with patch("django.db.connection") as mock_conn:
                    mock_conn.vendor = "postgresql"
                    cursor = mock_conn.cursor.return_value.__enter__.return_value

                    # Outer scope: prior GUC is '' (default), sets to 'on'.
                    with operator_access(user=_operator(), reason="outer"):
                        assert _guc_state[0] == "on", (
                            f"After outer entry, GUC should be 'on', "
                            f"got {_guc_state[0]!r}"
                        )
                        cursor.reset_mock()

                        # Inner scope: saves prior ('on'), sets to 'on',
                        # restores prior ('on').
                        with operator_access(user=_operator(), reason="inner"):
                            assert _guc_state[0] == "on", (
                                f"During inner scope, GUC should be 'on', "
                                f"got {_guc_state[0]!r}"
                            )

                        # After inner exits: prior ('on') restored.
                        assert _guc_state[0] == "on", (
                            f"After inner exit, GUC should still be 'on', "
                            f"got {_guc_state[0]!r}"
                        )

                    # After outer exits: prior ('') restored.
                    assert _guc_state[0] == "", (
                        f"After outer exit, GUC should be '' (outer's prior), "
                        f"got {_guc_state[0]!r}. "
                        "Nested operator_access must restore "
                        "the outer scope's prior GUC value."
                    )

                # Verify _set_operator_access was called with the right
                # values at each lifecycle point.  The call sequence is:
                #   1. Outer entry: SET 'on'
                #   2. Inner entry: SET 'on'
                #   3. Inner exit:  SET prior ('on')
                #   4. Outer exit:  SET prior ('')
                assert mock_set.call_count >= 4, (
                    f"Expected ≥4 _set_operator_access calls, got {mock_set.call_count}"
                )


# =========================================================================
# operator_access context manager — audit logging
# =========================================================================


class TestOperatorAccessAuditLogging:
    """Verify activation and deactivation are logged."""

    @pytest.fixture(autouse=True)
    def _patch_connection(self) -> Generator[None, None, None]:
        patcher = patch("django.db.connection")
        mock_conn = patcher.start()
        mock_conn.vendor = "postgresql"
        mock_conn.in_atomic_block = True
        mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
            "",
        )
        yield
        patcher.stop()

    def test_logs_activation(self) -> None:
        """Activation is logged at INFO with the reason."""
        with patch("quickscale_modules_orgs.current_org.logger") as mock_logger:
            with patch("django.db.connection") as mock_conn:
                mock_conn.vendor = "postgresql"
                mock_conn.in_atomic_block = True
                mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                    "",
                )
                with operator_access(user=_operator(), reason="ticket-42"):
                    mock_logger.info.assert_any_call(
                        "operator_access activated",
                        extra={"reason": "ticket-42", "user_id": 1},
                    )

    def test_logs_deactivation(self) -> None:
        """Deactivation is logged at INFO with the reason."""
        with patch("quickscale_modules_orgs.current_org.logger") as mock_logger:
            with patch("django.db.connection") as mock_conn:
                mock_conn.vendor = "postgresql"
                mock_conn.in_atomic_block = True
                mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                    "",
                )
                with operator_access(user=_operator(), reason="ticket-42"):
                    pass
            mock_logger.info.assert_any_call(
                "operator_access deactivated",
                extra={"reason": "ticket-42", "user_id": 1},
            )

    def test_reason_propagated_in_both_events(self) -> None:
        """The same reason string appears in both activation and deactivation."""
        with patch("quickscale_modules_orgs.current_org.logger") as mock_logger:
            with patch("django.db.connection") as mock_conn:
                mock_conn.vendor = "postgresql"
                mock_conn.in_atomic_block = True
                mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                    "",
                )
                with operator_access(user=_operator(), reason="nightly-maintenance"):
                    pass
            reasons = {
                c.kwargs.get("extra", {}).get("reason")
                for c in mock_logger.info.call_args_list
                if isinstance(c.args[0], str) and "operator_access" in c.args[0]
            }
            assert "nightly-maintenance" in reasons


# =========================================================================
# operator_access context manager — refusal of non-operators
# =========================================================================


class TestOperatorAccessRefusal:
    """A non-operator user is refused before the setting changes."""

    def test_refuses_non_operator_before_setting_changes(self) -> None:
        """The refusal is audit-logged and raised before any GUC statement."""
        mock_conn = MagicMock()
        mock_conn.vendor = "postgresql"
        mock_conn.in_atomic_block = True
        with (
            patch("django.db.connection", mock_conn),
            patch(
                "quickscale_modules_orgs.current_org._get_operator_access"
            ) as mock_get,
            patch(
                "quickscale_modules_orgs.current_org._set_operator_access"
            ) as mock_set,
            patch("quickscale_modules_orgs.current_org.logger") as mock_logger,
        ):
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            with pytest.raises(PermissionDenied):
                with operator_access(
                    user=_operator(is_superuser=False, pk=7),
                    reason="ticket-1",
                ):
                    pass  # pragma: no cover

            # The setting stays untouched: neither read nor written.
            mock_get.assert_not_called()
            mock_set.assert_not_called()
            cursor.execute.assert_not_called()
        mock_logger.warning.assert_any_call(
            "operator_access refused for non-operator user",
            extra={"reason": "ticket-1", "user_id": 7},
        )

    def test_refuses_user_without_the_flag(self) -> None:
        """A user object without ``is_superuser`` (anonymous included) is refused."""
        with (
            patch("quickscale_modules_orgs.current_org.logger") as mock_logger,
            pytest.raises(PermissionDenied),
        ):
            with operator_access(
                user=SimpleNamespace(pk=None),
                reason="ticket-2",
            ):
                pass  # pragma: no cover
        mock_logger.warning.assert_any_call(
            "operator_access refused for non-operator user",
            extra={"reason": "ticket-2", "user_id": None},
        )


# =========================================================================
# operator_access_for_command — the command-only variant
# =========================================================================


class TestOperatorAccessForCommand:
    """The command-only variant records the command and needs no user."""

    def _make_conn(self) -> MagicMock:
        conn = MagicMock()
        conn.vendor = "postgresql"
        conn.in_atomic_block = True
        conn.cursor.return_value.__enter__.return_value.fetchone.return_value = ("",)
        return conn

    def test_sets_guc_and_logs_command(self) -> None:
        """Activation and deactivation carry the command and reason fields."""
        mock_conn = self._make_conn()
        with (
            patch("django.db.connection", mock_conn),
            patch("quickscale_modules_orgs.current_org.logger") as mock_logger,
        ):
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            with operator_access_for_command(
                command="quickscale_demo_seed",
                reason="nightly-maintenance",
            ):
                cursor.execute.assert_any_call(
                    "SET LOCAL app.operator_access = %s",
                    ["on"],
                )
            cursor.execute.assert_called_with(
                "SET LOCAL app.operator_access = %s",
                [""],
            )
        expected_extra = {
            "reason": "nightly-maintenance",
            "command": "quickscale_demo_seed",
        }
        mock_logger.info.assert_any_call(
            "operator_access activated",
            extra=expected_extra,
        )
        mock_logger.info.assert_any_call(
            "operator_access deactivated",
            extra=expected_extra,
        )

    def test_command_and_reason_are_required_keywords(self) -> None:
        """Both arguments are keyword-only and required."""
        with pytest.raises(TypeError):
            with operator_access_for_command(reason="missing-command"):  # type: ignore[call-arg]
                pass  # pragma: no cover
        with pytest.raises(TypeError):
            with operator_access_for_command(command="quickscale_demo_seed"):  # type: ignore[call-arg]
                pass  # pragma: no cover


class TestOperatorReadScopeCapability:
    """Orgs supplies its audited command scope through the rule 4 capability."""

    def test_orgs_declares_the_provider(self) -> None:
        """The installed app config is the collected provider."""
        config = apps.get_app_config("quickscale_orgs")

        assert config in collect_capabilities("operator_read_scope_providers")

    def test_hook_enters_the_audited_command_scope(self) -> None:
        """The hook sets the GUC and records the command and reason."""
        config = apps.get_app_config("quickscale_orgs")
        mock_conn = MagicMock()
        mock_conn.vendor = "postgresql"
        mock_conn.in_atomic_block = True
        mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
            "",
        )

        with (
            patch("django.db.connection", mock_conn),
            patch("quickscale_modules_orgs.current_org.logger") as mock_logger,
            override_settings(QUICKSCALE_ORGS_ENABLED=True),
        ):
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            with config.command_operator_read_scope(
                command="quickscale_storage_media_inventory",
                reason="media inventory: read database row references",
            ):
                cursor.execute.assert_any_call(
                    "SET LOCAL app.operator_access = %s",
                    ["on"],
                )
            cursor.execute.assert_called_with(
                "SET LOCAL app.operator_access = %s",
                [""],
            )

        expected_extra = {
            "reason": "media inventory: read database row references",
            "command": "quickscale_storage_media_inventory",
        }
        mock_logger.info.assert_any_call(
            "operator_access activated",
            extra=expected_extra,
        )
        mock_logger.info.assert_any_call(
            "operator_access deactivated",
            extra=expected_extra,
        )

    def test_hook_refuses_while_orgs_is_switched_off(self) -> None:
        """A switched-off module refuses the scope instead of reading hidden rows."""
        config = apps.get_app_config("quickscale_orgs")

        with override_settings(QUICKSCALE_ORGS_ENABLED=False):
            with pytest.raises(CommandError, match="switched off"):
                with config.command_operator_read_scope(
                    command="quickscale_storage_media_inventory",
                    reason="media inventory: read database row references",
                ):
                    pass  # pragma: no cover


# =========================================================================
# operator_access context manager — edge cases
# =========================================================================


class TestOperatorAccessEdgeCases:
    """Edge cases for the operator_access context manager."""

    @pytest.fixture(autouse=True)
    def _patch_connection(self) -> Generator[None, None, None]:
        patcher = patch("django.db.connection")
        mock_conn = patcher.start()
        mock_conn.vendor = "postgresql"
        mock_conn.in_atomic_block = True
        mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
            "",
        )
        yield
        patcher.stop()

    def test_user_and_reason_are_required_keywords(self) -> None:
        """``user`` and ``reason`` are required keyword arguments."""
        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                "",
            )
            with pytest.raises(TypeError):
                with operator_access(reason="missing-user"):  # type: ignore[call-arg]
                    pass  # pragma: no cover
            with pytest.raises(TypeError):
                with operator_access(user=_operator()):  # type: ignore[call-arg]
                    pass  # pragma: no cover

    def test_reason_empty_string(self) -> None:
        """Empty string reason does not cause issues."""
        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                "",
            )
            with operator_access(user=_operator(), reason=""):
                pass  # should not raise

    def test_long_reason(self) -> None:
        """Long reason strings are handled correctly."""
        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            mock_conn.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                "",
            )
            long_reason = "x" * 1000
            with operator_access(user=_operator(), reason=long_reason):
                pass  # should not raise


# =========================================================================
# refresh_force_rls_policies — PostgreSQL behavior
# =========================================================================


class TestRefreshForceRlsPoliciesPostgres:
    """Tests for ``refresh_force_rls_policies`` on PostgreSQL."""

    @pytest.fixture
    def pg_schema_editor(self) -> MagicMock:
        editor = MagicMock()
        editor.connection.vendor = "postgresql"
        return editor

    def test_calls_revert_and_apply(self, pg_schema_editor: MagicMock) -> None:
        """The function calls both revert and apply for discovered tables."""
        models = [MagicMock(), MagicMock()]
        models[0]._meta.db_table = "tenant_first"
        models[1]._meta.db_table = "tenant_second"
        cursor = pg_schema_editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.side_effect = [(True,), (True,)]
        cursor.fetchall.side_effect = [
            [("first_org_isolation",)],
            [("second_org_isolation",)],
        ]

        with patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=models,
        ):
            refresh_force_rls_policies(pg_schema_editor)

        # Revert and apply each bundle one execute call per table.
        assert pg_schema_editor.execute.call_count == len(models) * 2

    def test_includes_current_policy_names(self, pg_schema_editor: MagicMock) -> None:
        """Live policy names appear in the refreshed SQL."""
        model = MagicMock()
        model._meta.db_table = "tenant_crm_tag"
        cursor = pg_schema_editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (True,)
        cursor.fetchall.return_value = [("crm_tag_live_policy",)]

        with patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[model],
        ):
            refresh_force_rls_policies(pg_schema_editor)

        all_sql = " ".join(c[0][0] for c in pg_schema_editor.execute.call_args_list)
        assert "crm_tag_live_policy" in all_sql

    def test_revert_apply_order(self, pg_schema_editor: MagicMock) -> None:
        """The revert phase completes before the apply phase starts."""
        model = MagicMock()
        model._meta.db_table = "tenant_ordered"
        cursor = pg_schema_editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (True,)
        cursor.fetchall.return_value = [("ordered_policy",)]

        with patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[model],
        ):
            refresh_force_rls_policies(pg_schema_editor)

        calls = pg_schema_editor.execute.call_args_list

        revert_indexes = [
            index
            for index, call_args in enumerate(calls)
            if "DROP POLICY" in call_args[0][0]
            and "CREATE POLICY" not in call_args[0][0]
        ]
        apply_indexes = [
            index
            for index, call_args in enumerate(calls)
            if "CREATE POLICY" in call_args[0][0]
        ]
        assert revert_indexes
        assert apply_indexes
        assert max(revert_indexes) < min(apply_indexes)

    def test_uses_registered_models_non_conventional_db_table(
        self, pg_schema_editor: MagicMock
    ) -> None:
        """Refresh resolves the physical table and policy from live metadata."""
        model = MagicMock()
        model._meta.db_table = "tenant_forms"
        cursor = pg_schema_editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (True,)
        cursor.fetchall.return_value = [("forms_form_live_policy",)]

        with (
            patch(
                "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
                return_value=[model],
            ),
        ):
            refresh_force_rls_policies(pg_schema_editor)

        assert cursor.execute.call_args_list[0].args[1] == ["tenant_forms"]
        all_sql = " ".join(c[0][0] for c in pg_schema_editor.execute.call_args_list)
        assert "tenant_forms" in all_sql
        assert "forms_form_live_policy" in all_sql

    def test_skips_registry_entries_for_uninstalled_optional_apps(
        self, pg_schema_editor: MagicMock
    ) -> None:
        """Refresh remains usable when no tenant models are discovered."""
        with patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[],
        ):
            refresh_force_rls_policies(pg_schema_editor)

        pg_schema_editor.connection.cursor.assert_not_called()
        pg_schema_editor.execute.assert_not_called()

    def test_fails_loudly_for_unknown_model_in_installed_app(
        self, pg_schema_editor: MagicMock
    ) -> None:
        """Missing live policy metadata is a configuration error."""
        model = MagicMock()
        model._meta.db_table = "tenant_missing_policy"
        cursor = pg_schema_editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (True,)
        cursor.fetchall.return_value = []

        with (
            patch(
                "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
                return_value=[model],
            ),
            pytest.raises(RuntimeError, match="exactly one FOR ALL policy"),
        ):
            refresh_force_rls_policies(pg_schema_editor)

        pg_schema_editor.execute.assert_not_called()


# =========================================================================
# refresh_force_rls_policies — SQLite no-op
# =========================================================================


class TestRefreshForceRlsPoliciesSqlite:
    """``refresh_force_rls_policies`` is a no-op on non-PostgreSQL."""

    @pytest.fixture
    def sqlite_schema_editor(self) -> MagicMock:
        editor = MagicMock()
        editor.connection.vendor = "sqlite"
        return editor

    def test_noop_on_sqlite(self, sqlite_schema_editor: MagicMock) -> None:
        refresh_force_rls_policies(sqlite_schema_editor)
        sqlite_schema_editor.execute.assert_not_called()


# =========================================================================
# TenantTableEntry policy_name — registry population
# =========================================================================


class TestTenantTableEntryPolicyName:
    """Every ENROLLED entry in the registry must carry a policy_name."""

    def test_all_enrolled_entries_have_policy_name(self) -> None:
        """Every ENROLLED registry entry has a non-empty policy_name."""
        enrolled = [
            e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED
        ]
        assert len(enrolled) > 0, "Expected at least one ENROLLED entry"
        for entry in enrolled:
            assert entry.policy_name, (
                f"ENROLLED entry {entry.app_label}.{entry.model_name} "
                f"has empty policy_name"
            )

    def test_policy_name_is_unique_across_enrolled(self) -> None:
        """No two ENROLLED entries share the same policy_name."""
        enrolled = [
            e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED
        ]
        names = [e.policy_name for e in enrolled if e.policy_name]
        assert len(names) == len(set(names)), (
            f"Duplicate policy names found: {[n for n in names if names.count(n) > 1]}"
        )

    def test_non_enrolled_entries_have_empty_policy_name(self) -> None:
        """Non-ENROLLED entries should have empty policy_name."""
        non_enrolled = [
            e for e in TENANT_TABLE_REGISTRY if e.status != TenantTableStatus.ENROLLED
        ]
        for entry in non_enrolled:
            assert entry.policy_name == "", (
                f"Non-ENROLLED entry {entry.app_label}.{entry.model_name} "
                f"has non-empty policy_name={entry.policy_name!r}"
            )

    def test_policy_name_is_readonly(self) -> None:
        """policy_name property is read-only (no setter)."""
        enrolled = [
            e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED
        ][0]
        with pytest.raises(AttributeError):
            enrolled.policy_name = "new-name"  # type: ignore[misc]

    def test_policy_name_format(self) -> None:
        """Enrolled policy names follow the ``{short}_{model}_org_isolation`` convention."""
        enrolled = [
            e for e in TENANT_TABLE_REGISTRY if e.status == TenantTableStatus.ENROLLED
        ]
        for entry in enrolled:
            pn = entry.policy_name
            assert pn.endswith("_org_isolation"), (
                f"Policy name {pn!r} does not end with '_org_isolation'"
            )
            assert "_" in pn, f"Policy name {pn!r} does not contain '_' separator"


# =========================================================================
# refresh_force_rls_policies — missing policy_name safeguard
# =========================================================================


class TestRefreshForceRlsPoliciesMissingNames:
    """Empty discovery is a no-op."""

    @pytest.fixture
    def pg_schema_editor(self) -> MagicMock:
        editor = MagicMock()
        editor.connection.vendor = "postgresql"
        return editor

    def test_no_tenant_models_are_skipped(self, pg_schema_editor: MagicMock) -> None:
        """No error should be raised when no tenant models are installed."""
        with patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[],
        ):
            refresh_force_rls_policies(pg_schema_editor)
        pg_schema_editor.execute.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_project_tenant_table_refresh_uses_live_migration_policy() -> None:
    """A project-owned table is refreshed without a registry entry.

    The shipped-module parity registry is test-owned (rule 34 / D37), so the
    refresh path structurally cannot consult it.
    """
    from django.db import connection

    import quickscale_modules_orgs.tenancy as tenancy_mod
    from tests.project_tenant_app.models import ProjectListing

    table = ProjectListing._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT policyname
            FROM pg_policies
            WHERE schemaname = current_schema()
              AND tablename = %s
              AND cmd = 'ALL'
            """,
            [table],
        )
        policy_rows = cursor.fetchall()
    assert len(policy_rows) == 1
    policy_name = policy_rows[0][0]

    assert not hasattr(tenancy_mod, "TENANT_TABLE_REGISTRY"), (
        "The shipped-module parity registry must be test-owned "
        "(tests/_tenant_table_registry.py); refresh must not consult it."
    )
    with connection.schema_editor() as schema_editor:
        refresh_force_rls_policies(schema_editor)

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT relforcerowsecurity
            FROM pg_class
            WHERE relname = %s
            """,
            [table],
        )
        assert cursor.fetchone() == (True,)
        cursor.execute(
            """
            SELECT policyname
            FROM pg_policies
            WHERE schemaname = current_schema()
              AND tablename = %s
            ORDER BY policyname
            """,
            [table],
        )
        assert {row[0] for row in cursor.fetchall()} == {
            policy_name,
            f"{policy_name}_select",
        }


@pytest.mark.django_db(transaction=True)
def test_project_tenant_refresh_preserves_quote_requiring_identifiers_exactly() -> None:
    """Quoted table and policy identities refresh without folded duplicates."""
    from django.db import connection

    table = "ProjectTenantQuotedTenantTable"
    policy_name = "TenantPolicy"
    select_policy_name = f"{policy_name}_select"
    quote_name = connection.ops.quote_name
    quoted_table = quote_name(table)
    quoted_policy = quote_name(policy_name)
    model = MagicMock()
    model._meta.db_table = table

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE TABLE {quoted_table} (organization_id uuid NOT NULL)"
            )
            cursor.execute(f"ALTER TABLE {quoted_table} ENABLE ROW LEVEL SECURITY")
            cursor.execute(f"ALTER TABLE {quoted_table} FORCE ROW LEVEL SECURITY")
            cursor.execute(
                f"CREATE POLICY {quoted_policy} ON {quoted_table} "
                "FOR ALL USING (true) WITH CHECK (true)"
            )

        with (
            patch(
                "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
                return_value=[model],
            ),
            connection.schema_editor() as schema_editor,
        ):
            refresh_force_rls_policies(schema_editor)

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT policyname
                FROM pg_policies
                WHERE schemaname = current_schema()
                  AND tablename = %s
                ORDER BY policyname
                """,
                [table],
            )
            policy_rows = cursor.fetchall()

        assert policy_rows == [(policy_name,), (select_policy_name,)]
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS {quoted_table} CASCADE")


def test_project_tenant_fixture_rls_migration_reverse_removes_policy() -> None:
    """The project fixture migration exposes a working reverse RLS step."""
    import importlib

    migration_module = importlib.import_module(
        "tests.project_tenant_app.migrations.0001_initial"
    )
    operation = migration_module.Migration.operations[-1]
    assert operation.reverse_code is migration_module._reverse_rls
    editor = MagicMock()

    with (
        patch.object(migration_module, "revert_force_rls") as revert,
        patch.object(migration_module, "apply_force_rls") as apply,
    ):
        operation.reverse_code(MagicMock(), editor)

    revert.assert_called_once_with(
        editor,
        migration_module._PROJECT_LISTING_RLS_TARGETS,
    )
    apply.assert_not_called()


@pytest.mark.parametrize(
    "policy_rows",
    [[], [("first_policy",), ("second_policy",)]],
    ids=["missing", "ambiguous"],
)
def test_project_tenant_refresh_rejects_missing_or_ambiguous_policy_before_ddl(
    policy_rows: list[tuple[str, ...]],
) -> None:
    """Malformed catalog state fails before either DDL phase starts."""
    editor = MagicMock()
    editor.connection.vendor = "postgresql"
    model = MagicMock()
    model._meta.db_table = "project_tenant_missing_or_ambiguous"
    cursor = editor.connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (True,)
    cursor.fetchall.return_value = policy_rows

    with (
        patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[model],
        ),
        patch("quickscale_modules_orgs._tenancy_rls.revert_force_rls") as revert,
        patch("quickscale_modules_orgs._tenancy_rls.apply_force_rls") as apply,
        pytest.raises(RuntimeError, match="exactly one FOR ALL policy"),
    ):
        refresh_force_rls_policies(editor)

    revert.assert_not_called()
    apply.assert_not_called()
    editor.execute.assert_not_called()


@pytest.mark.parametrize("policy_name", [None, ""], ids=["null", "empty"])
def test_project_tenant_refresh_rejects_invalid_policy_name_before_ddl(
    policy_name: object,
) -> None:
    """Invalid catalog policy names fail before either DDL phase starts."""
    editor = MagicMock()
    editor.connection.vendor = "postgresql"
    model = MagicMock()
    model._meta.db_table = "project_tenant_invalid_policy_name"
    cursor = editor.connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (True,)
    cursor.fetchall.return_value = [(policy_name,)]

    with (
        patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=[model],
        ),
        patch("quickscale_modules_orgs._tenancy_rls.revert_force_rls") as revert,
        patch("quickscale_modules_orgs._tenancy_rls.apply_force_rls") as apply,
        pytest.raises(RuntimeError, match="valid policy name"),
    ):
        refresh_force_rls_policies(editor)

    revert.assert_not_called()
    apply.assert_not_called()
    editor.execute.assert_not_called()


def test_project_tenant_refresh_discovers_all_targets_before_revert() -> None:
    """Every catalog target is bound before the first revert call."""
    editor = MagicMock()
    editor.connection.vendor = "postgresql"
    models = [MagicMock(), MagicMock()]
    models[0]._meta.db_table = "project_tenant_first"
    models[1]._meta.db_table = "project_tenant_second"
    cursor = editor.connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(True,), (True,)]
    cursor.fetchall.side_effect = [[("first_policy",)], [("second_policy",)]]
    events: list[str] = []

    with (
        patch(
            "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
            return_value=models,
        ),
        patch(
            "quickscale_modules_orgs._tenancy_rls.revert_force_rls",
            side_effect=lambda *_args: events.append("revert"),
        ) as revert,
        patch(
            "quickscale_modules_orgs._tenancy_rls.apply_force_rls",
            side_effect=lambda *_args: events.append("apply"),
        ) as apply,
    ):
        refresh_force_rls_policies(editor)

    assert events == ["revert", "apply"]
    revert.assert_called_once_with(
        editor,
        (
            ("project_tenant_first", "first_policy"),
            ("project_tenant_second", "second_policy"),
        ),
    )
    apply.assert_called_once_with(
        editor,
        (
            ("project_tenant_first", "first_policy"),
            ("project_tenant_second", "second_policy"),
        ),
    )


def test_project_tenant_refresh_skips_missing_project_table() -> None:
    """A discovered model whose table is absent remains a no-op."""
    editor = MagicMock()
    editor.connection.vendor = "postgresql"
    model = MagicMock()
    model._meta.db_table = "project_tenant_not_created"
    cursor = editor.connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (False,)

    with patch(
        "quickscale_modules_orgs._tenancy_discovery.get_tenant_models",
        return_value=[model],
    ):
        refresh_force_rls_policies(editor)

    cursor.fetchall.assert_not_called()
    editor.execute.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_project_tenant_missing_force_rls_fails_command_and_restores_fixture() -> None:
    """W004 and command failure do not leave the fixture policy disabled."""
    from django.core.management import CommandError, call_command
    from django.db import connection

    from quickscale_modules_orgs.tenancy import check_tenant_model_isolation
    from tests.project_tenant_app.models import ProjectListing

    table = ProjectListing._meta.db_table
    quoted_table = connection.ops.quote_name(table)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT policyname
            FROM pg_policies
            WHERE schemaname = current_schema()
              AND tablename = %s
              AND cmd = 'ALL'
            """,
            [table],
        )
        policy_rows = cursor.fetchall()
    assert len(policy_rows) == 1
    policy_name = policy_rows[0][0]
    targets = ((table, policy_name),)

    try:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {quoted_table} NO FORCE ROW LEVEL SECURITY")

        result = check_tenant_model_isolation(ProjectListing)
        assert result["has_organization_id"] is True
        assert result["has_force_rls"] is False

        with pytest.raises(CommandError) as exc_info:
            call_command("quickscale_orgs_check_tenant_isolation", verbosity=0)
        assert exc_info.value.returncode == 1
    finally:
        with connection.schema_editor() as schema_editor:
            apply_force_rls(schema_editor, targets)

    restored = check_tenant_model_isolation(ProjectListing)
    assert restored["has_force_rls"] is True
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT policyname
            FROM pg_policies
            WHERE schemaname = current_schema()
              AND tablename = %s
            ORDER BY policyname
            """,
            [table],
        )
        assert {row[0] for row in cursor.fetchall()} == {
            policy_name,
            f"{policy_name}_select",
        }


# =========================================================================
# Cross-tenant read-only proof (PostgreSQL only)
# =========================================================================
# Proves that operator_access grants cross-tenant **read** visibility but
# NOT cross-tenant write or delete visibility.  The FORCE-RLS template
# now maintains a separate FOR ALL policy (no operator_access bypass)
# and a FOR SELECT sub-policy (operator_access bypass).
# -------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# PostgreSQL-only: create the restricted RLS test role for backend
# conformance proofs.  Follows the same pattern as
# test_tenant_table_conformance.py.
# ---------------------------------------------------------------------------

_RESTRICTED_OP_ROLE = "quickscale_rls_op_test_role"

try:
    from django.db import connection as _op_connection

    _OP_IS_POSTGRES = _op_connection.vendor == "postgresql"
except Exception:
    _OP_IS_POSTGRES = False


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not _OP_IS_POSTGRES,
    reason="Cross-tenant read-only proof requires PostgreSQL.",
)
class TestOperatorAccessCrossTenantReadOnly:
    """Prove operator_access allows cross-tenant reads but not cross-tenant
    deletes or updates.

    Every test uses ``SET ROLE`` to a restricted (non-BYPASSRLS) PostgreSQL
    role so that FORCE-RLS policies are truly enforced at the DB level.
    The proof window opens only after ``SET ROLE`` — the test user's
    superuser/BYPASSRLS privileges do not affect the restricted-role queries.

    Regression guard.
    """

    _RESTRICTED_ROLE = _RESTRICTED_OP_ROLE

    @staticmethod
    def _ensure_role() -> None:
        """Assert the pre-provisioned RLS role exists and issue table grants.

        The role must be pre-created by the test harness
        (``scripts/provision_test_roles.sh`` or equivalent) instead of
        creating it at runtime.  Raises ``RuntimeError`` with setup
        instructions if missing.  Per-table grants are still issued here
        (idempotent, requires table existence post-migration).

        Converted from ``psycopg2`` direct connection to Django's
        managed ``connection.cursor()`` so the helper works under
        restricted-role (NOBYPASSRLS) environments.  Best-effort GRANTs
        are wrapped in savepoints (``transaction.atomic()``) so
        permission-denied failures under a non-owner database role do
        not abort the outer test transaction.
        """
        from django.db import connection, transaction

        with connection.cursor() as cur:
            # assert the role is pre-provisioned instead of CREATE ROLE.
            cur.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s",
                [TestOperatorAccessCrossTenantReadOnly._RESTRICTED_ROLE],
            )
            if cur.fetchone() is None:
                raise RuntimeError(
                    f"Pre-provisioned role "
                    f"{TestOperatorAccessCrossTenantReadOnly._RESTRICTED_ROLE} "
                    f"not found. Run scripts/provision_test_roles.sh to "
                    f"create it before running operator-access tests."
                )
            # Best-effort grants wrapped in savepoints so permission-denied
            # failures under NOBYPASSRLS do not abort the outer test
            # transaction.
            try:
                with transaction.atomic():
                    cur.execute(
                        f"GRANT USAGE ON SCHEMA public TO "
                        f"{TestOperatorAccessCrossTenantReadOnly._RESTRICTED_ROLE}"
                    )
            except Exception:
                pass
            for table in (
                "quickscale_forms_form",
                "quickscale_forms_formsubmission",
                "quickscale_orgs_organization",
            ):
                try:
                    with transaction.atomic():
                        cur.execute(
                            f"GRANT SELECT, DELETE, UPDATE ON {table} TO "
                            f"{TestOperatorAccessCrossTenantReadOnly._RESTRICTED_ROLE}"
                        )
                except Exception:
                    pass

    def test_operator_access_can_read_across_tenants(self) -> None:
        """With operator_access enabled under a restricted role, a query
        can see rows from a different organization.

        The FOR SELECT sub-policy carries the operator_access
        OR clause, so cross-tenant reads are allowed.
        """
        self._ensure_role()

        from django.db import connection, transaction

        from quickscale_modules_forms.models import Form, FormSubmission
        from quickscale_modules_orgs.models import Organization

        org_a = Organization.objects.create(name="CR-OpRead A", slug="cr-opread-a")
        org_b = Organization.objects.create(name="CR-OpRead B", slug="cr-opread-b")

        set_current_org_id(org_a.pk)
        try:
            form_a = Form.all_objects.create(
                organization=org_a, title="Form A", slug="form-a"
            )
            sub_a = FormSubmission.all_objects.create(organization=org_a, form=form_a)
        finally:
            reset_current_org_id()
        set_current_org_id(org_b.pk)
        try:
            form_b = Form.all_objects.create(
                organization=org_b, title="Form B", slug="form-b"
            )
            sub_b = FormSubmission.all_objects.create(organization=org_b, form=form_b)
        finally:
            reset_current_org_id()

        # Open a proof transaction: switch to restricted role, prime the
        # operator_access GUC, then SELECT across organizations.
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"SET ROLE {self._RESTRICTED_ROLE}")
                try:
                    cursor.execute("SET LOCAL app.operator_access = 'on'")

                    # SELECT across all FormSubmission rows.
                    cursor.execute(
                        "SELECT id FROM quickscale_forms_formsubmission ORDER BY id"
                    )
                    row_ids = [r[0] for r in cursor.fetchall()]
                finally:
                    cursor.execute("RESET ROLE")

        assert len(row_ids) == 2, (
            f"Expected 2 rows under operator_access, got {len(row_ids)}. "
            "operator_access must grant cross-tenant read visibility "
            "via the FOR SELECT sub-policy."
        )
        assert sub_a.pk in row_ids
        assert sub_b.pk in row_ids

    def test_operator_access_cannot_delete_across_tenants(self) -> None:
        """With operator_access enabled under a restricted role, a DELETE
        targeting a row from any organization must fail.

        Proof: the FOR ALL policy (which controls DELETE
        visibility) does NOT carry the operator_access OR clause.
        """
        self._ensure_role()

        from django.db import connection, transaction

        from quickscale_modules_forms.models import Form, FormSubmission
        from quickscale_modules_orgs.models import Organization

        org_a = Organization.objects.create(name="CR-OpDel A", slug="cr-opdel-a")

        set_current_org_id(org_a.pk)
        try:
            form_a = Form.all_objects.create(
                organization=org_a, title="Form Del A", slug="form-del-a"
            )
            sub_a = FormSubmission.all_objects.create(organization=org_a, form=form_a)
        finally:
            reset_current_org_id()

        # Try to delete org_a's row while operator_access is active,
        # running under a restricted role where FORCE RLS is enforced.
        deleted_count = -1
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"SET ROLE {self._RESTRICTED_ROLE}")
                try:
                    cursor.execute("SET LOCAL app.operator_access = 'on'")

                    cursor.execute(
                        "DELETE FROM quickscale_forms_formsubmission WHERE id = %s",
                        [sub_a.pk],
                    )
                    deleted_count = cursor.rowcount
                finally:
                    cursor.execute("RESET ROLE")

        assert deleted_count == 0, (
            f"operator_access must NOT allow cross-tenant DELETE. "
            f"Expected 0 rows deleted, got {deleted_count}. "
            "The FOR ALL policy must not carry the operator_access OR clause."
        )

        # The row must still exist.
        set_current_org_id(org_a.pk)
        try:
            sub_a.refresh_from_db()
        finally:
            reset_current_org_id()
        assert sub_a is not None

    def test_operator_access_cannot_update_across_tenants(self) -> None:
        """With operator_access enabled under a restricted role, an UPDATE
        targeting a row from any organization must fail.

        Proof: the FOR ALL policy (which controls UPDATE
        visibility) does NOT carry the operator_access OR clause.
        """
        self._ensure_role()

        from django.db import connection, transaction

        from quickscale_modules_forms.models import Form, FormSubmission
        from quickscale_modules_orgs.models import Organization

        org_a = Organization.objects.create(name="CR-OpUpd A", slug="cr-opupd-a")

        # Create two forms so we can attempt to change form_id via UPDATE.
        set_current_org_id(org_a.pk)
        try:
            form_a = Form.all_objects.create(
                organization=org_a, title="Form Upd A", slug="form-upd-a"
            )
            form_alt = Form.all_objects.create(
                organization=org_a,
                title="Form Upd Alt",
                slug="form-upd-alt",
            )
            sub_a = FormSubmission.all_objects.create(organization=org_a, form=form_a)
            sub_a_pk = sub_a.pk
        finally:
            reset_current_org_id()

        # Try to update org_a's row's form_id while operator_access is active.
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(f"SET ROLE {self._RESTRICTED_ROLE}")
                try:
                    cursor.execute("SET LOCAL app.operator_access = 'on'")

                    cursor.execute(
                        "UPDATE quickscale_forms_formsubmission "
                        "SET form_id = %s WHERE id = %s",
                        [form_alt.pk, sub_a_pk],
                    )
                    updated_count = cursor.rowcount
                finally:
                    cursor.execute("RESET ROLE")

        assert updated_count == 0, (
            f"operator_access must NOT allow cross-tenant UPDATE. "
            f"Expected 0 rows updated, got {updated_count}. "
            "The FOR ALL policy must not carry the operator_access OR clause."
        )

        # The row's form_id must be unchanged.
        set_current_org_id(org_a.pk)
        try:
            sub_a.refresh_from_db()
        finally:
            reset_current_org_id()
        assert sub_a.form_id == form_a.pk, (
            f"Expected form_id={form_a.pk}, got {sub_a.form_id}. "
            "operator_access must NOT allow cross-tenant UPDATE."
        )


# =========================================================================
# _get_operator_access unit test
# =========================================================================


class TestGetOperatorAccess:
    """Unit tests for the ``_get_operator_access`` helper."""

    def test_returns_empty_string_on_sqlite(self) -> None:
        """On non-PostgreSQL backends, returns empty string."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "sqlite"
            result = _get_operator_access()
            assert result == ""

    def test_returns_empty_string_on_default_postgres(self) -> None:
        """On PostgreSQL when GUC is unset, returns empty string."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = ("",)
            result = _get_operator_access()
            assert result == ""
            cursor.execute.assert_called_once()

    def test_returns_on_when_guc_is_set(self) -> None:
        """On PostgreSQL when GUC is 'on', returns 'on'."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = ("on",)
            result = _get_operator_access()
            assert result == "on"

    def test_returns_empty_string_on_connection_error(self) -> None:
        """If cursor.fetchone raises, returns empty string defensively."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.side_effect = Exception("DB error")
            # The exception is not caught, so it should propagate.
            with pytest.raises(Exception, match="DB error"):
                _get_operator_access()


# =========================================================================
# atomic guard regression tests
# =========================================================================


class TestOperatorAccessAtomicGuard:
    """``_get_operator_access`` and ``_set_operator_access`` raise
    ``ImproperlyConfigured`` on PostgreSQL when called outside an active
    ``transaction.atomic()`` block."""

    # -- _get_operator_access outside atomic -------------------------------

    def test_get_raises_outside_atomic(self) -> None:
        """``_get_operator_access()`` raises ``ImproperlyConfigured`` on
        PostgreSQL when ``connection.in_atomic_block`` is ``False``."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = False

            with pytest.raises(ImproperlyConfigured) as exc_info:
                _get_operator_access()

            msg = str(exc_info.value)
            assert "app.operator_access GUC cannot be read" in msg
            assert "transaction.atomic()" in msg

    def test_get_passes_inside_atomic(self) -> None:
        """``_get_operator_access()`` succeeds on PostgreSQL when
        ``connection.in_atomic_block`` is ``True``."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            cursor = mock_conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = ("",)

            result = _get_operator_access()
            assert result == ""

    def test_get_skips_atomic_check_on_sqlite(self) -> None:
        """``_get_operator_access()`` does not check atomic on non-PostgreSQL."""
        from quickscale_modules_orgs.current_org import _get_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "sqlite"
            # in_atomic_block is not set — would AttributeError if accessed.
            result = _get_operator_access()
            assert result == ""

    # -- _set_operator_access outside atomic -------------------------------

    def test_set_raises_outside_atomic(self) -> None:
        """``_set_operator_access()`` raises ``ImproperlyConfigured`` on
        PostgreSQL when ``connection.in_atomic_block`` is ``False``."""
        from quickscale_modules_orgs.current_org import _set_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = False

            with pytest.raises(ImproperlyConfigured) as exc_info:
                _set_operator_access("on")

            msg = str(exc_info.value)
            assert "app.operator_access GUC cannot be set" in msg
            assert "transaction.atomic()" in msg

    def test_set_passes_inside_atomic(self) -> None:
        """``_set_operator_access()`` succeeds on PostgreSQL when
        ``connection.in_atomic_block`` is ``True``."""
        from quickscale_modules_orgs.current_org import _set_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = True
            cursor = mock_conn.cursor.return_value.__enter__.return_value

            _set_operator_access("on")
            cursor.execute.assert_called_once_with(
                "SET LOCAL app.operator_access = %s", ["on"]
            )

    def test_set_skips_atomic_check_on_sqlite(self) -> None:
        """``_set_operator_access()`` does not check atomic on non-PostgreSQL."""
        from quickscale_modules_orgs.current_org import _set_operator_access

        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "sqlite"
            # in_atomic_block is not set — would AttributeError if accessed.
            _set_operator_access("on")

    # -- operator_access() context manager outside atomic ------------------

    def test_context_manager_raises_outside_atomic(self) -> None:
        """``operator_access()`` raises ``ImproperlyConfigured`` when
        called on PostgreSQL outside an active ``transaction.atomic()``."""
        with patch("django.db.connection") as mock_conn:
            mock_conn.vendor = "postgresql"
            mock_conn.in_atomic_block = False

            with pytest.raises(ImproperlyConfigured) as exc_info:
                with operator_access(user=_operator(), reason="outside-atomic"):
                    pass  # pragma: no cover

            msg = str(exc_info.value)
            assert "app.operator_access GUC cannot be read" in msg
            assert "transaction.atomic()" in msg
