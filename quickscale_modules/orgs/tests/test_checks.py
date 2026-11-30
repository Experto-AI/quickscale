"""Tests for the tenant-isolation system checks (checks.py).

Covers every code path in ``check_tenant_isolation()``:

* W001 — exception during tenant-model discovery
* W002 — no tenant models discovered
* W003 — model missing ``organization_id`` field
* W004 — model without the exact FORCE-RLS policy contract
* Happy path — all checks pass, no warnings
* Multi-model — both W003 and W004 emitted for separate models

Covers every code path in ``check_model_classification()``:

* W005 — exception during classification discovery
* W005 — unclassified concrete model found
* Happy path — all models classified, no warnings

Covers every code path in ``check_personal_data_declarations()``:

* W006 — exception during declaration discovery
* W006 — one message per undeclared candidate
* W006 — a declared non-keep-link treatment whose app declares no handler
* Control — a project-app ``EmailField`` on a user-referencing model fails the
  real walk, and a collected declaration silences it

Covers every code path in ``check_tenant_reference_equality()``:

* W007 — exception during tenant-reference discovery
* W007 — one message per uncovered tenant-to-tenant reference
* Control — a missing composite FK warns, a recorded exemption silences it,
  an unreadable or stale exemption is reported, and the installed walk passes

Covers the ``check_tenant_manager_inheritance()`` paths:

* E003 — a model carrying a ``TenantManager`` without ``TenantModel``
* Happy path — an inheriting model and the installed walk pass

Covers the ``check_provider_id_conformance()`` paths:

* E001 — exception during tenant-model discovery
* E001 — undeclared ``*_id`` field, declared field, and the real installed walk

Covers the ``check_removal_obligation_discharge()`` paths:

* E002 — exception during obligation discovery
* E002 — a declared action its boundary has no coordinator route for
* E002 — a boundary implementation that bypasses the coordinator
* E002 — provider reconciliation at account deletion without a boundary guard
* Happy path — every shipped declaration is routed, no errors

Covers the ``check_purge_history_reconciled()`` paths:

* E005 — a durable replay-pending marker is present
* E006 — a live organization has a completed purge-history row
* Happy path — a clean database, and a marker cleared by a retry

Covers the ``check_saas_staff_implies_superuser()`` paths:

* E007 — a SaaS-mode non-superuser account carries ``is_staff``
* W010 — the auth user table cannot be inspected
* Happy path — a superuser staff account, a non-SaaS mode, and a missing table
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.db import models
from pytest import MonkeyPatch

from quickscale_modules_orgs.checks import check_tenant_isolation

#: Throwaway models for the tenant-reference discovery regressions.  The app
#: label is deliberately not installed: the probes never reach the database,
#: the app registry walk, or the conformance registries.
_PROBE_APP_LABEL = "tenant_reference_probe"


class ReferenceProbeParent(models.Model):
    """Concrete probe parent with a natural key for ``to_field`` relations."""

    code = models.CharField(max_length=20, unique=True)

    class Meta:
        app_label = _PROBE_APP_LABEL


class ReferenceProbeParentProxy(ReferenceProbeParent):
    """A proxy of the probe parent, mirroring a project specialization."""

    class Meta:
        proxy = True
        app_label = _PROBE_APP_LABEL


class ReferenceProbeChild(models.Model):
    """Probe child whose foreign keys target the proxy and a natural key."""

    parent = models.ForeignKey(
        ReferenceProbeParentProxy,
        on_delete=models.CASCADE,
        related_name="+",
    )
    parent_by_code = models.ForeignKey(
        ReferenceProbeParent,
        to_field="code",
        on_delete=models.CASCADE,
        related_name="+",
    )

    class Meta:
        app_label = _PROBE_APP_LABEL


def _make_mock_model(
    name: str = "TestModel",
    app_label: str = "test_app",
    db_table: str | None = None,
) -> MagicMock:
    """Create a minimal mock Django model class.

    Provides just enough ``_meta`` surface for the system check to
    read ``app_label``, ``model_name`` (via ``__name__``), and
    ``db_table``.
    """
    model = MagicMock(spec=[])
    model.__name__ = name
    model._meta = MagicMock()
    model._meta.app_label = app_label
    model._meta.db_table = db_table or f"test_{name.lower()}"
    return model


class TestCheckTenantIsolationW001:
    """``get_tenant_models()`` raises an exception → W001."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    def test_returns_w001_on_exception(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = RuntimeError("Simulated discovery failure")

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W001"
        assert "Failed to discover tenant models" in messages[0].msg


class TestCheckTenantIsolationW002:
    """No tenant models discovered → W002."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    def test_returns_w002_when_no_models(self, mock_get: MagicMock) -> None:
        mock_get.return_value = []

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W002"
        assert "No tenant models discovered" in messages[0].msg


class TestCheckTenantIsolationW003:
    """Model missing ``organization_id`` → W003."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    @patch("quickscale_modules_orgs.checks.check_tenant_model_isolation")
    def test_model_missing_org_id(
        self,
        mock_check: MagicMock,
        mock_get: MagicMock,
    ) -> None:
        model = _make_mock_model("NoOrgModel", "test_app")
        mock_get.return_value = [model]
        mock_check.return_value = {
            "model": model,
            "app_label": "test_app",
            "model_name": "NoOrgModel",
            "db_table": "test_noorgmodel",
            "has_organization_id": False,
            "has_force_rls": None,
            "passed": False,
        }

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W003"
        assert "missing an 'organization_id' field" in messages[0].msg


class TestCheckTenantIsolationW004:
    """Model without the FORCE-RLS policy contract → W004."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    @patch("quickscale_modules_orgs.checks.check_tenant_model_isolation")
    def test_model_without_force_rls(
        self,
        mock_check: MagicMock,
        mock_get: MagicMock,
    ) -> None:
        model = _make_mock_model("NoRlsModel", "test_app")
        mock_get.return_value = [model]
        mock_check.return_value = {
            "model": model,
            "app_label": "test_app",
            "model_name": "NoRlsModel",
            "db_table": "test_norlsmodel",
            "has_organization_id": True,
            "has_force_rls": False,
            "passed": False,
        }

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W004"
        assert "does not match the FORCE RLS policy contract" in messages[0].msg
        assert "Remove any extra or misnamed policies" in messages[0].hint


class TestCheckTenantIsolationHappy:
    """All checks pass → no messages."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    @patch("quickscale_modules_orgs.checks.check_tenant_model_isolation")
    def test_all_pass_returns_empty(
        self,
        mock_check: MagicMock,
        mock_get: MagicMock,
    ) -> None:
        model = _make_mock_model("GoodModel", "test_app")
        mock_get.return_value = [model]
        mock_check.return_value = {
            "model": model,
            "app_label": "test_app",
            "model_name": "GoodModel",
            "db_table": "test_goodmodel",
            "has_organization_id": True,
            "has_force_rls": True,
            "passed": True,
        }

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 0


class TestCheckTenantIsolationMultiModel:
    """Multiple models each produce their own warnings."""

    @patch("quickscale_modules_orgs.checks.get_tenant_models")
    @patch("quickscale_modules_orgs.checks.check_tenant_model_isolation")
    def test_both_w003_and_w004_emitted(
        self,
        mock_check: MagicMock,
        mock_get: MagicMock,
    ) -> None:
        model_a = _make_mock_model("ModelA", "test_app")
        model_b = _make_mock_model("ModelB", "test_app")

        mock_get.return_value = [model_a, model_b]

        def isolation_side_effect(model: object) -> dict:
            if getattr(model, "__name__", "") == "ModelA":
                return {
                    "model": model,
                    "app_label": "test_app",
                    "model_name": "ModelA",
                    "db_table": "test_modela",
                    "has_organization_id": False,
                    "has_force_rls": None,
                    "passed": False,
                }
            return {
                "model": model,
                "app_label": "test_app",
                "model_name": "ModelB",
                "db_table": "test_modelb",
                "has_organization_id": True,
                "has_force_rls": False,
                "passed": False,
            }

        mock_check.side_effect = isolation_side_effect

        messages = check_tenant_isolation(app_configs=None)

        assert len(messages) == 2
        message_ids = {m.id for m in messages}
        assert "quickscale_orgs.W003" in message_ids
        assert "quickscale_orgs.W004" in message_ids


# ---------------------------------------------------------------------------
# Default-deny classification check (W005) tests
# ---------------------------------------------------------------------------


class TestCheckModelClassificationW005Exception:
    """``get_unclassified_concrete_models()`` raises an exception → W005."""

    @patch(
        "quickscale_modules_orgs._checks_declarations.get_unclassified_concrete_models"
    )
    def test_returns_w005_on_exception(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_model_classification

        mock_get.side_effect = RuntimeError("Simulated classification failure")

        messages = check_model_classification(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W005"
        assert "Failed to discover concrete project models" in messages[0].msg


class TestCheckModelClassificationW005Unclassified:
    """Unclassified model found → W005."""

    @patch(
        "quickscale_modules_orgs._checks_declarations.get_unclassified_concrete_models"
    )
    def test_returns_w005_for_unclassified(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_model_classification

        model = _make_mock_model("UnclassifiedModel", "quickscale_modules_test")
        mock_get.return_value = [model]

        messages = check_model_classification(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W005"
        assert "UnclassifiedModel" in messages[0].msg
        assert "not classified" in messages[0].msg


class TestCheckModelClassificationHappy:
    """All models classified → no messages."""

    @patch(
        "quickscale_modules_orgs._checks_declarations.get_unclassified_concrete_models"
    )
    def test_all_classified_returns_empty(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_model_classification

        mock_get.return_value = []

        messages = check_model_classification(app_configs=None)

        assert len(messages) == 0


# ---------------------------------------------------------------------------
# Personal-data declaration coverage check (W006) tests
# ---------------------------------------------------------------------------


class TestCheckPersonalDataDeclarationsW006:
    """An undeclared candidate field on a project model is reported."""

    @patch("quickscale_modules_orgs._personal_data.personal_data_coverage_gaps")
    def test_returns_w006_on_discovery_exception(self, mock_gaps: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_personal_data_declarations

        mock_gaps.side_effect = ValueError("Simulated declaration failure")

        messages = check_personal_data_declarations(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W006"
        assert "Failed to read the declared personal-data treatments" in messages[0].msg

    @patch("quickscale_modules_orgs._personal_data.personal_data_coverage_gaps")
    def test_returns_w006_for_each_gap(self, mock_gaps: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_personal_data_declarations

        mock_gaps.return_value = [
            "acme_app.propertylisting.contact_email [email]",
        ]

        messages = check_personal_data_declarations(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W006"
        assert "acme_app.propertylisting.contact_email" in messages[0].msg
        assert "personal_data_declarations" in messages[0].hint

    @patch("quickscale_modules_orgs._personal_data.personal_data_coverage_gaps")
    def test_declared_candidates_return_no_messages(self, mock_gaps: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_personal_data_declarations

        mock_gaps.return_value = []

        assert check_personal_data_declarations(app_configs=None) == []

    @patch("quickscale_modules_orgs._personal_data.collect_capabilities")
    def test_declared_treatment_without_a_handler_is_reported(
        self, mock_collect: MagicMock
    ) -> None:
        """A declared non-keep-link treatment needs its app's own handler."""
        from quickscale_core.runtime import PersonalDataField, PersonalDataTreatment

        from quickscale_modules_orgs.checks import check_personal_data_declarations

        declaration = PersonalDataField(
            app_label="quickscale_billing",
            model_name="WebhookEvent",
            field_name="payload",
            treatment=PersonalDataTreatment.SCRUB,
            note="Control: declared treatment with no handler.",
        )

        def collect(capability: str) -> tuple:
            if capability == "personal_data_declarations":
                return (declaration,)
            return ()

        mock_collect.side_effect = collect

        messages = check_personal_data_declarations(app_configs=None)

        named = " ".join(message.msg for message in messages)
        assert "quickscale_billing.WebhookEvent.payload" in named
        assert "anonymize_handlers" in named
        assert all(message.id == "quickscale_orgs.W006" for message in messages)

    def test_project_email_field_fails_the_real_walk(self) -> None:
        """A project-app ``EmailField`` on a user-referencing model is reported."""
        from quickscale_modules_orgs.checks import check_personal_data_declarations

        messages = check_personal_data_declarations(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W006"
        assert "project_tenant_app.ProjectListing.contact_email" in messages[0].msg

    def test_declaring_the_field_silences_the_real_walk(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        """A declaration collected by the capability suppresses the warning."""
        from quickscale_core.runtime import PersonalDataField, PersonalDataTreatment

        from quickscale_modules_orgs.checks import check_personal_data_declarations
        from tests.project_tenant_app.apps import ProjectTenantAppConfig

        declaration = PersonalDataField(
            app_label="project_tenant_app",
            model_name="ProjectListing",
            field_name="contact_email",
            treatment=PersonalDataTreatment.KEEP_LINK,
            note="Control: declared treatment.",
        )
        monkeypatch.setattr(
            ProjectTenantAppConfig,
            "personal_data_declarations",
            lambda self: (declaration,),
            raising=False,
        )

        messages = check_personal_data_declarations(app_configs=None)

        assert messages, "the other fixture fields stay undeclared"
        named = " ".join(message.msg for message in messages)
        assert "project_tenant_app.ProjectListing.contact_email" not in named


# ---------------------------------------------------------------------------
# Tenant-reference equality check (W007) tests
# ---------------------------------------------------------------------------


def _patch_missing_composite_constraints(monkeypatch: MonkeyPatch) -> None:
    """Make every look-up report no composite constraint (no database read)."""
    from quickscale_modules_orgs import _tenancy_references

    monkeypatch.setattr(
        _tenancy_references,
        "find_composite_reference_constraint",
        lambda reference: None,
    )


class TestCheckTenantReferenceEqualityW007:
    """A tenant-to-tenant FK without composite equality is reported."""

    @patch("quickscale_modules_orgs._tenancy_references.tenant_reference_equality_gaps")
    def test_returns_w007_on_discovery_exception(
        self, mock_gaps: MagicMock, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs.checks import check_tenant_reference_equality

        monkeypatch.setattr(
            "quickscale_modules_orgs.checks._models_awaiting_schema",
            lambda models: frozenset(),
        )
        mock_gaps.side_effect = ValueError("Simulated reference failure")

        messages = check_tenant_reference_equality(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W007"
        assert "Failed to read the tenant-reference equality state" in messages[0].msg

    @patch("quickscale_modules_orgs._tenancy_references.tenant_reference_equality_gaps")
    def test_returns_w007_for_each_gap(
        self, mock_gaps: MagicMock, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs.checks import check_tenant_reference_equality

        monkeypatch.setattr(
            "quickscale_modules_orgs.checks._models_awaiting_schema",
            lambda models: frozenset(),
        )
        mock_gaps.return_value = (
            "acme_app.propertylisting.agent references acme_app.agent without a "
            "composite (fk, organization_id) constraint",
        )

        messages = check_tenant_reference_equality(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W007"
        assert "acme_app.propertylisting.agent" in messages[0].msg
        assert "add_composite_child_fk" in messages[0].hint
        assert "tenant_reference_exemptions" in messages[0].hint

    @patch("quickscale_modules_orgs._tenancy_references.tenant_reference_equality_gaps")
    def test_no_gaps_returns_no_messages(
        self, mock_gaps: MagicMock, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs.checks import check_tenant_reference_equality

        monkeypatch.setattr(
            "quickscale_modules_orgs.checks._models_awaiting_schema",
            lambda models: frozenset(),
        )
        mock_gaps.return_value = ()

        assert check_tenant_reference_equality(app_configs=None) == []


def test_missing_composite_reference_warns(
    monkeypatch: MonkeyPatch,
) -> None:
    """A real derived reference without a catalog constraint is reported."""
    from quickscale_modules_orgs import _tenancy_references

    _patch_missing_composite_constraints(monkeypatch)

    gaps = _tenancy_references.tenant_reference_equality_gaps()

    named = "\n".join(gaps)
    assert "quickscale_crm.contact.company references quickscale_crm.company" in named
    assert "quickscale_blog.post.category references quickscale_blog.category" in named
    assert "quickscale_crm.deal.stage references quickscale_crm.stage" in named


def test_reference_discovery_resolves_proxy_and_natural_key_targets() -> None:
    """Proxy targets resolve to their concrete model; to_field sets the column."""
    from quickscale_modules_orgs._tenancy_references import get_tenant_references

    references = get_tenant_references([ReferenceProbeParent, ReferenceProbeChild])
    by_field = {reference.field_name: reference for reference in references}

    assert set(by_field) == {"parent", "parent_by_code"}
    assert by_field["parent"].parent_label == (
        "tenant_reference_probe.referenceprobeparent"
    )
    assert by_field["parent"].parent_table == ReferenceProbeParent._meta.db_table
    assert by_field["parent"].parent_target_column == "id"
    assert by_field["parent_by_code"].parent_target_column == "code"


def test_proxy_targeted_reference_without_composite_warns(
    monkeypatch: MonkeyPatch,
) -> None:
    """A reference to a proxy of a tenant model is walked and can gap."""
    from quickscale_modules_orgs import _tenancy_references

    _patch_missing_composite_constraints(monkeypatch)

    gaps = _tenancy_references.tenant_reference_equality_gaps(
        [ReferenceProbeParent, ReferenceProbeChild]
    )
    named = "\n".join(gaps)
    assert (
        "tenant_reference_probe.referenceprobechild.parent references "
        "tenant_reference_probe.referenceprobeparent" in named
    )
    assert (
        "tenant_reference_probe.referenceprobechild.parent_by_code references "
        "tenant_reference_probe.referenceprobeparent" in named
    )


class _FakeCatalogCursor:
    """Cursor stub returning pre-seeded ``pg_constraint`` rows."""

    def __init__(self, rows: list[tuple]) -> None:
        self._rows = rows

    def execute(self, sql: str, params: list) -> None:
        del sql, params

    def fetchall(self) -> list[tuple]:
        return list(self._rows)

    def __enter__(self) -> "_FakeCatalogCursor":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def _patch_catalog_rows(monkeypatch: MonkeyPatch, rows: list[tuple]) -> None:
    """Make the composite-constraint lookup read *rows* instead of PostgreSQL."""

    class _FakeConnection:
        vendor = "postgresql"

        def cursor(self) -> _FakeCatalogCursor:
            return _FakeCatalogCursor(rows)

    from quickscale_modules_orgs import _tenancy_references

    monkeypatch.setattr(_tenancy_references, "connection", _FakeConnection())


def test_catalog_matcher_requires_exactly_two_pairs(
    monkeypatch: MonkeyPatch,
) -> None:
    """Only the exact two-column equality pairing backs a reference."""
    from quickscale_modules_orgs import _tenancy_references

    reference = _tenancy_references.TenantReference(
        model_label="probe.child",
        field_name="parent",
        child_table="probe_child",
        fk_column="parent_id",
        parent_label="probe.parent",
        parent_table="probe_parent",
        parent_target_column="id",
        exempt_reason=None,
    )

    _patch_catalog_rows(
        monkeypatch,
        [
            (
                "exact_fk",
                ["parent_id", "organization_id"],
                ["id", "organization_id"],
                False,
            )
        ],
    )
    constraint = _tenancy_references.find_composite_reference_constraint(reference)
    assert constraint is not None
    assert constraint.constraint_name == "exact_fk"

    # A wider composite whose extra key column is nullable cannot guarantee
    # the equality under MATCH SIMPLE and must not be accepted.
    _patch_catalog_rows(
        monkeypatch,
        [
            (
                "wider_nullable_fk",
                ["parent_id", "organization_id", "locale"],
                ["id", "organization_id", "locale"],
                False,
            )
        ],
    )
    assert _tenancy_references.find_composite_reference_constraint(reference) is None


def test_recorded_exemption_suppresses_the_gap(
    monkeypatch: MonkeyPatch,
) -> None:
    """A reasoned tenant_reference_exemptions entry replaces the constraint."""
    from quickscale_modules_crm.models import ContactNote
    from quickscale_modules_orgs import _tenancy_references

    _patch_missing_composite_constraints(monkeypatch)
    reason = "Fixture note rows are reviewed and retained."
    monkeypatch.setattr(
        ContactNote,
        "tenant_reference_exemptions",
        {"contact": reason},
        raising=False,
    )

    references = _tenancy_references.get_tenant_references()
    exempted = next(
        reference
        for reference in references
        if reference.model_label == "quickscale_crm.contactnote"
        and reference.field_name == "contact"
    )
    assert exempted.exempt_reason == reason

    gaps = _tenancy_references.tenant_reference_equality_gaps()
    assert "quickscale_crm.contactnote.contact" not in "\n".join(gaps)


def test_unreadable_exemption_is_reported(monkeypatch: MonkeyPatch) -> None:
    """A non-mapping declaration fails closed with a named gap."""
    from quickscale_modules_crm.models import ContactNote
    from quickscale_modules_orgs import _tenancy_references

    monkeypatch.setattr(
        ContactNote,
        "tenant_reference_exemptions",
        ["contact"],
        raising=False,
    )

    gaps = _tenancy_references.tenant_reference_equality_gaps()

    assert len(gaps) == 1
    assert "non-mapping" in gaps[0]
    assert "quickscale_crm.contactnote" in gaps[0]


def test_stale_exemption_is_reported(monkeypatch: MonkeyPatch) -> None:
    """An exemption naming no tenant-to-tenant FK is reported."""
    from quickscale_modules_crm.models import ContactNote
    from quickscale_modules_orgs import _tenancy_references

    _patch_missing_composite_constraints(monkeypatch)
    monkeypatch.setattr(
        ContactNote,
        "tenant_reference_exemptions",
        {"not_a_reference": "Reason."},
        raising=False,
    )

    gaps = _tenancy_references.tenant_reference_equality_gaps()

    assert any("not_a_reference" in gap for gap in gaps)


@pytest.mark.django_db
def test_tenant_reference_equality_passes_for_installed_models() -> None:
    """Every installed tenant reference (modules and fixtures) is backed."""
    from quickscale_modules_orgs.checks import check_tenant_reference_equality

    assert check_tenant_reference_equality(app_configs=None) == []


# ---------------------------------------------------------------------------
# Implicit M2M through model detection
# ---------------------------------------------------------------------------


class TestIsImplicitM2MThrough:
    """Verify auto-created M2M through model detection."""

    def _make_model(
        self,
        *,
        auto_created: bool = False,
        abstract: bool = False,
        proxy: bool = False,
    ) -> MagicMock:
        model = MagicMock(spec=[])
        model._meta = MagicMock()
        model._meta.auto_created = auto_created
        model._meta.abstract = abstract
        model._meta.proxy = proxy
        return model

    def test_rejects_regular_model(self) -> None:
        """A normal (non-auto-created) model must not be detected as M2M through."""
        from quickscale_modules_orgs.tenancy import _is_implicit_m2m_through

        model = self._make_model(auto_created=False)
        assert _is_implicit_m2m_through(model) is False

    def test_rejects_abstract_auto_created(self) -> None:
        """An abstract auto-created model must not be detected."""
        from quickscale_modules_orgs.tenancy import _is_implicit_m2m_through

        model = self._make_model(auto_created=True, abstract=True)
        assert _is_implicit_m2m_through(model) is False

    def test_rejects_proxy_auto_created(self) -> None:
        """A proxy auto-created model must not be detected."""
        from quickscale_modules_orgs.tenancy import _is_implicit_m2m_through

        model = self._make_model(auto_created=True, proxy=True)
        assert _is_implicit_m2m_through(model) is False

    def test_accepts_implicit_m2m_through(self) -> None:
        """A concrete, non-proxy, auto-created model must be detected."""
        from quickscale_modules_orgs.tenancy import _is_implicit_m2m_through

        model = self._make_model(auto_created=True)
        assert _is_implicit_m2m_through(model) is True


# ---------------------------------------------------------------------------
# tenant_excluded marker test
# ---------------------------------------------------------------------------


class TestHasTenantExcludedMarker:
    """Verify ``has_tenant_excluded_marker()`` behavior."""

    def _make_model_with_attr(self, **attrs: object) -> MagicMock:
        model = MagicMock(spec=[])
        for key, value in attrs.items():
            setattr(model, key, value)
        return model

    def test_no_marker_returns_false(self) -> None:
        """A model without the attribute must return False."""
        from quickscale_modules_orgs.tenancy import has_tenant_excluded_marker

        model = self._make_model_with_attr()
        assert has_tenant_excluded_marker(model) is False

    def test_falsy_marker_returns_false(self) -> None:
        """A falsy tenant_excluded (empty string) must return False."""
        from quickscale_modules_orgs.tenancy import has_tenant_excluded_marker

        model = self._make_model_with_attr(tenant_excluded="")
        assert has_tenant_excluded_marker(model) is False

    def test_truthy_marker_returns_true(self) -> None:
        """A truthy tenant_excluded with a reason string must return True."""
        from quickscale_modules_orgs.tenancy import has_tenant_excluded_marker

        model = self._make_model_with_attr(
            tenant_excluded="Not tenant-scoped because it is a lookup table."
        )
        assert has_tenant_excluded_marker(model) is True

    def test_boolean_marker_returns_true(self) -> None:
        """A truthy boolean tenant_excluded must also return True."""
        from quickscale_modules_orgs.tenancy import has_tenant_excluded_marker

        model = self._make_model_with_attr(tenant_excluded=True)
        assert has_tenant_excluded_marker(model) is True


# ---------------------------------------------------------------------------
# W005 hint includes marker-based and M2M inference guidance
# ---------------------------------------------------------------------------


class TestW005HintIncludesRemediationGuidance:
    """W005 hint must mention all available remediation options."""

    @patch(
        "quickscale_modules_orgs._checks_declarations.get_unclassified_concrete_models"
    )
    def test_hint_mentions_marker_for_regular_model(self, mock_get: MagicMock) -> None:
        """For a non-auto-created model, the hint must mention tenant_excluded."""
        from quickscale_modules_orgs.checks import check_model_classification

        model = MagicMock(spec=[])
        model.__name__ = "MyModel"
        model._meta = MagicMock()
        model._meta.app_label = "myapp"
        model._meta.auto_created = False
        model._meta.db_table = "myapp_mymodel"

        mock_get.return_value = [model]
        messages = check_model_classification(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.W005"
        msg = messages[0].msg
        hint = messages[0].hint
        assert "MyModel" in msg
        assert "not classified" in msg
        # Must reject literal-registry edits as the enrollment path.
        assert "TENANT_TABLE_REGISTRY" not in hint
        # Must name the inheritance contract and the exclusion marker
        assert "TenantModel" in hint
        assert "tenant_excluded" in hint

    @patch(
        "quickscale_modules_orgs._checks_declarations.get_unclassified_concrete_models"
    )
    def test_hint_mentions_m2m_inference_for_through_model(
        self, mock_get: MagicMock
    ) -> None:
        """For an auto-created M2M through model, the hint must mention relation inference."""
        from quickscale_modules_orgs.checks import check_model_classification

        model = MagicMock(spec=[])
        model.__name__ = "MyModel_tags"
        model._meta = MagicMock()
        model._meta.app_label = "myapp"
        model._meta.auto_created = True
        model._meta.abstract = False
        model._meta.proxy = False
        model._meta.db_table = "myapp_mymodel_tags"

        mock_get.return_value = [model]
        messages = check_model_classification(app_configs=None)

        assert len(messages) == 1
        hint = messages[0].hint
        # Must mention relation inference for through models
        assert "ManyToMany through" in hint
        assert "relation inference" in hint


# ---------------------------------------------------------------------------
# is_classified_in_registry includes implicit M2M path
# ---------------------------------------------------------------------------


class TestIsClassifiedInRegistryWithImplicitM2M:
    """``is_classified_in_registry()`` must return True for implicit M2M
    through models whose related models are classified."""

    @patch(
        "quickscale_modules_orgs.tenancy._get_m2m_through_classification_marker_only"
    )
    def test_implicit_m2m_through_is_classified(self, mock_m2m: MagicMock) -> None:
        """When marker-only M2M classification returns True, the model
        must be considered classified."""
        from quickscale_modules_orgs.tenancy import is_classified_in_registry

        mock_m2m.return_value = True

        model = MagicMock(spec=[])
        model.__name__ = "ImplicitThroughModel"
        model._meta = MagicMock()
        model._meta.app_label = "myapp"

        # No tenant markers are present.
        assert is_classified_in_registry(model) is True

    @patch(
        "quickscale_modules_orgs.tenancy._get_m2m_through_classification_marker_only"
    )
    def test_unrelated_m2m_through_not_classified(self, mock_m2m: MagicMock) -> None:
        """When marker-only M2M classification returns False, the model
        must NOT be considered classified via this path."""
        from quickscale_modules_orgs.tenancy import is_classified_in_registry

        mock_m2m.return_value = False

        model = MagicMock(spec=[])
        model.__name__ = "UnrelatedThroughModel"
        model._meta = MagicMock()
        model._meta.app_label = "myapp"

        # No tenant markers are present.
        assert is_classified_in_registry(model) is False


def test_project_tenant_listing_is_marker_classified_without_registry() -> None:
    """A project-owned ``AbstractListing`` subclass needs no registry entry.

    The shipped-module registry oracle is test-owned (rule 34 / D37), so the
    runtime classification path structurally cannot consult it.
    """
    import quickscale_modules_orgs.tenancy as tenancy_mod

    from tests.project_tenant_app.models import ProjectListing
    from quickscale_modules_orgs.tenancy import (
        get_unclassified_concrete_models,
        is_classified_in_registry,
        is_tenant_model,
    )

    assert not hasattr(tenancy_mod, "TENANT_TABLE_REGISTRY")
    assert not hasattr(tenancy_mod, "REGISTRY_LOOKUP")

    assert is_tenant_model(ProjectListing) is True
    assert is_classified_in_registry(ProjectListing) is True
    assert ProjectListing not in get_unclassified_concrete_models()


def test_project_tenant_excluded_wins_over_tenant_manager(
    monkeypatch: MonkeyPatch,
) -> None:
    """An explicit exclusion overrides the project's positive tenant marker."""
    from tests.project_tenant_app.models import ProjectListing
    from quickscale_modules_orgs.tenancy import (
        get_tenant_models,
        is_classified_in_registry,
        is_tenant_model,
    )

    monkeypatch.setattr(
        ProjectListing,
        "tenant_excluded",
        "Regression fixture explicitly excluded from tenant membership.",
        raising=False,
    )

    assert is_tenant_model(ProjectListing) is False
    assert is_classified_in_registry(ProjectListing) is True
    assert ProjectListing not in get_tenant_models()


# ---------------------------------------------------------------------------
# Stray tenant-manager check (E003)
# ---------------------------------------------------------------------------


class TestCheckTenantManagerInheritance:
    """A ``TenantManager`` without ``TenantModel`` fails startup."""

    def test_stray_manager_is_reported(self) -> None:
        """The manager-only form is reported as an error."""
        from quickscale_modules_orgs.checks import check_tenant_manager_inheritance
        from quickscale_modules_orgs.managers import TenantManager

        class StrayControl:
            _meta = SimpleNamespace(
                abstract=False,
                proxy=False,
                app_label="stray_control",
                managers=[TenantManager()],
            )

        with patch(
            "quickscale_modules_orgs.checks.apps.get_models",
            return_value=[StrayControl],
        ):
            messages = check_tenant_manager_inheritance(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E003"
        assert "StrayControl" in messages[0].msg
        assert "does not inherit TenantModel" in messages[0].msg

    def test_inheriting_model_is_not_reported(self) -> None:
        """A real ``TenantModel`` subclass passes without a message."""
        from quickscale_modules_crm.models import Tag
        from quickscale_modules_orgs.checks import check_tenant_manager_inheritance

        with patch(
            "quickscale_modules_orgs.checks.apps.get_models",
            return_value=[Tag],
        ):
            assert check_tenant_manager_inheritance(app_configs=None) == []

    def test_stray_manager_fails_eager_startup(self) -> None:
        """The shared checks helper turns E003 into a startup refusal."""
        from django.core.exceptions import ImproperlyConfigured

        from quickscale_core.runtime import register_module_checks

        from quickscale_modules_orgs.checks import check_tenant_manager_inheritance
        from quickscale_modules_orgs.managers import TenantManager

        class StrayControl:
            _meta = SimpleNamespace(
                abstract=False,
                proxy=False,
                app_label="stray_control",
                managers=[TenantManager()],
            )

        app_config = SimpleNamespace(label="stray_control")
        with patch(
            "quickscale_modules_orgs.checks.apps.get_models",
            return_value=[StrayControl],
        ):
            with pytest.raises(ImproperlyConfigured) as excinfo:
                register_module_checks(app_config, [check_tenant_manager_inheritance])

        message = str(excinfo.value)
        assert "StrayControl" in message
        assert "quickscale_orgs.E003" in message

    def test_installed_models_pass_the_real_walk(self) -> None:
        """Every shipped tenant model inherits ``TenantModel``."""
        from django.core.checks import registry as check_registry

        from quickscale_modules_orgs.checks import check_tenant_manager_inheritance

        assert check_tenant_manager_inheritance(app_configs=None) == []
        # The eager run registered the same callable for ``manage.py check``.
        assert (
            check_tenant_manager_inheritance
            in check_registry.registry.registered_checks
        )


# ---------------------------------------------------------------------------
# Provider-ID removal-conformance check (E001)
# ---------------------------------------------------------------------------


def _provider_model(
    classification: dict[str, str] | None = None,
) -> SimpleNamespace:
    """Build a model-like object with one non-relational ``*_id`` field."""
    model = SimpleNamespace(
        _meta=SimpleNamespace(
            label_lower="provider_id_checks_app.tenantrecord",
            get_fields=lambda: [
                SimpleNamespace(name="acme_customer_id", is_relation=False)
            ],
        )
    )
    if classification is not None:
        model.provider_id_classification = classification
    return model


class TestCheckProviderIdConformanceE001:
    """An undeclared ``*_id`` field fails; classifying it passes."""

    @patch("quickscale_modules_orgs._checks_removal.get_tenant_models")
    def test_returns_e001_on_discovery_exception(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_provider_id_conformance

        mock_get.side_effect = RuntimeError("Simulated discovery failure")

        messages = check_provider_id_conformance(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E001"
        assert "Failed to discover tenant models" in messages[0].msg

    @patch("quickscale_modules_orgs._checks_removal.get_tenant_models")
    def test_undeclared_provider_id_fails(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_provider_id_conformance

        mock_get.return_value = [_provider_model()]

        messages = check_provider_id_conformance(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E001"
        assert "provider_id_checks_app.tenantrecord.acme_customer_id" in messages[0].msg
        assert "provider_id_classification" in messages[0].hint

    @patch("quickscale_modules_orgs._checks_removal.get_tenant_models")
    def test_declared_provider_backed_field_passes(self, mock_get: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_provider_id_conformance
        from quickscale_modules_orgs.removal import PROVIDER_BACKED

        mock_get.return_value = [_provider_model({"acme_customer_id": PROVIDER_BACKED})]

        assert check_provider_id_conformance(app_configs=None) == []

    @patch("quickscale_modules_orgs._checks_removal.get_tenant_models")
    def test_declared_not_provider_backed_field_passes(
        self, mock_get: MagicMock
    ) -> None:
        from quickscale_modules_orgs.checks import check_provider_id_conformance
        from quickscale_modules_orgs.removal import NOT_PROVIDER_BACKED

        mock_get.return_value = [
            _provider_model({"acme_customer_id": NOT_PROVIDER_BACKED})
        ]

        assert check_provider_id_conformance(app_configs=None) == []


def test_provider_id_conformance_passes_for_installed_models() -> None:
    """Shipped modules and the classified fixture app pass the real walk."""
    from quickscale_modules_orgs.checks import check_provider_id_conformance

    assert check_provider_id_conformance(app_configs=None) == []


def test_undeclared_project_field_fails_the_real_walk(
    monkeypatch: MonkeyPatch,
) -> None:
    """Removing a project model's declaration fails the check, naming fields."""
    from quickscale_modules_orgs.checks import check_provider_id_conformance
    from tests.provider_id_app.models import ProjectProviderRecord

    monkeypatch.delattr(ProjectProviderRecord, "provider_id_classification")

    messages = check_provider_id_conformance(app_configs=None)

    assert messages
    assert all(message.id == "quickscale_orgs.E001" for message in messages)
    named = " ".join(message.msg for message in messages)
    assert "provider_id_app.projectproviderrecord.mls_id" in named
    assert "provider_id_app.projectproviderrecord.local_ref_id" in named


def test_provider_id_declaration_failure_returns_e001(
    monkeypatch: MonkeyPatch,
) -> None:
    """A failing defining-module declaration lookup returns E001."""
    from quickscale_modules_orgs import _removal_declarations
    from quickscale_modules_orgs.checks import check_provider_id_conformance

    def _raise() -> tuple:
        raise ValueError("Simulated declaration failure")

    monkeypatch.setattr(
        _removal_declarations,
        "organization_removal_obligations",
        _raise,
    )

    messages = check_provider_id_conformance(app_configs=None)

    assert len(messages) == 1
    assert messages[0].id == "quickscale_orgs.E001"
    assert (
        "Failed to read the declared organization-removal obligations"
        in messages[0].msg
    )


# ---------------------------------------------------------------------------
# Removal-obligation discharge check (E002)
# ---------------------------------------------------------------------------


class TestCheckRemovalObligationDischargeE002:
    """A declared action its boundary cannot route fails the check."""

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_returns_e002_on_discovery_exception(
        self, mock_discover: MagicMock
    ) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge

        mock_discover.side_effect = ValueError("Simulated declaration failure")

        messages = check_removal_obligation_discharge(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E002"
        assert "Failed to discover organization-removal obligations" in messages[0].msg

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_unrouted_boundary_action_fails(self, mock_discover: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge
        from quickscale_modules_orgs.removal import (
            OrganizationRemovalObligation,
            RemovalAction,
        )

        mock_discover.return_value = (
            OrganizationRemovalObligation(
                name="acme-registry-state",
                purge_action=RemovalAction.RECONCILE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason="Account deletion retains the rows.",
            ),
        )

        messages = check_removal_obligation_discharge(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E002"
        assert "acme-registry-state" in messages[0].msg
        assert "'purge'" in messages[0].msg
        assert "'reconcile'" in messages[0].msg

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_routed_boundary_action_passes(self, mock_discover: MagicMock) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge
        from quickscale_modules_orgs.removal import (
            OrganizationRemovalObligation,
            RemovalAction,
        )

        mock_discover.return_value = (
            OrganizationRemovalObligation(
                name="acme-provider-state",
                purge_action=RemovalAction.REFUSE,
                anonymize_action=RemovalAction.RECONCILE,
            ),
        )

        assert check_removal_obligation_discharge(app_configs=None) == []


def test_removal_obligation_discharge_passes_for_installed_apps() -> None:
    """Every shipped declaration has a coordinator route at both boundaries."""
    from quickscale_modules_orgs.checks import check_removal_obligation_discharge

    assert check_removal_obligation_discharge(app_configs=None) == []


# ---------------------------------------------------------------------------
# Boundary wiring and account-deletion reconciliation (E002)
# ---------------------------------------------------------------------------


class TestCheckRemovalObligationDischargeWiringE002:
    """A boundary implementation that bypasses the coordinator fails the check."""

    def test_bypassed_boundary_stage_and_finish_are_reported(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.PURGE: (
                    "quickscale_modules_orgs",
                    "tests._bypassed_boundary",
                    "BypassingPurgeBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "does not route these stages through the shared coordinator" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    def test_dead_branch_bypass_is_reported(self, monkeypatch: MonkeyPatch) -> None:
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.PURGE: (
                    "quickscale_modules_orgs",
                    "tests._bypassed_boundary",
                    "DeadBranchPurgeBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "does not route these stages through the shared coordinator" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    def test_folded_false_branch_bypass_is_reported(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.PURGE: (
                    "quickscale_modules_orgs",
                    "tests._bypassed_boundary",
                    "ConstantExpressionPurgeBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "does not route these stages through the shared coordinator" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    def test_operand_valued_false_branch_bypass_is_reported(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.PURGE: (
                    "quickscale_modules_orgs",
                    "tests._bypassed_boundary",
                    "OperandValuedPurgeBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "does not route these stages through the shared coordinator" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    def test_short_circuit_false_branch_bypass_is_reported(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.PURGE: (
                    "quickscale_modules_orgs",
                    "tests._bypassed_boundary",
                    "ShortCircuitPurgeBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "does not route these stages through the shared coordinator" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    def test_unreadable_boundary_declaration_fails_the_check(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        from quickscale_modules_orgs import _checks_removal, checks

        def _unreadable() -> dict:
            raise ValueError("Simulated declaration failure")

        monkeypatch.setattr(_checks_removal, "_boundary_implementations", _unreadable)

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E002"
        assert (
            "Failed to read the declared removal-boundary implementations"
            in messages[0].msg
        )

    def test_account_delete_boundary_wiring_is_checked(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        """The anonymize boundary is followed like the purge one."""
        from quickscale_modules_orgs import _checks_removal, checks
        from quickscale_modules_orgs.removal import RemovalBoundary

        monkeypatch.setattr(
            _checks_removal,
            "_boundary_implementations",
            lambda: {
                RemovalBoundary.ANONYMIZE: (
                    "quickscale_modules_auth",
                    "tests._bypassed_boundary",
                    "BypassingAccountDeleteBoundary.handle",
                )
            },
        )

        messages = checks.check_removal_obligation_discharge(app_configs=None)

        assert messages
        assert all(message.id == "quickscale_orgs.E002" for message in messages)
        joined = " ".join(message.msg for message in messages)
        assert "reconcile" in joined
        assert "never calls RemovalCoordinator.finish" in joined

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_refusal_field_on_an_unscoped_model_fails(
        self, mock_discover: MagicMock
    ) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge
        from quickscale_modules_orgs.removal import (
            ExternalProviderField,
            OrganizationRemovalObligation,
            RemovalAction,
        )

        mock_discover.return_value = (
            OrganizationRemovalObligation(
                name="acme-provider-state",
                purge_action=RemovalAction.REFUSE,
                anonymize_action=RemovalAction.SKIP,
                anonymize_skip_reason="Account deletion retains the rows.",
                external_provider_fields=(
                    ExternalProviderField(
                        "quickscale_billing.plan",
                        "stripe_price_id",
                    ),
                ),
            ),
        )

        messages = check_removal_obligation_discharge(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E002"
        assert "not organization-scoped" in messages[0].msg

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_reconcile_without_a_boundary_guard_fails(
        self, mock_discover: MagicMock
    ) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge
        from quickscale_modules_orgs.removal import (
            ExternalProviderField,
            OrganizationRemovalObligation,
            RemovalAction,
        )

        mock_discover.return_value = (
            OrganizationRemovalObligation(
                name="acme-provider-state",
                purge_action=RemovalAction.REFUSE,
                anonymize_action=RemovalAction.RECONCILE,
                external_provider_fields=(
                    ExternalProviderField("acme_app.asset", "vendor_customer_id"),
                ),
            ),
        )

        messages = check_removal_obligation_discharge(app_configs=None)

        assert len(messages) == 1
        assert messages[0].id == "quickscale_orgs.E002"
        assert "'anonymize'" in messages[0].msg
        assert "no boundary guard reconciles" in messages[0].msg

    @patch("quickscale_modules_orgs._checks_removal.organization_removal_obligations")
    def test_reconcile_with_boundary_guarded_fields_passes(
        self, mock_discover: MagicMock
    ) -> None:
        from quickscale_modules_orgs.checks import check_removal_obligation_discharge
        from quickscale_modules_orgs.removal import (
            ExternalProviderField,
            OrganizationRemovalObligation,
            RemovalAction,
        )

        mock_discover.return_value = (
            OrganizationRemovalObligation(
                name="acme-provider-state",
                purge_action=RemovalAction.REFUSE,
                anonymize_action=RemovalAction.RECONCILE,
                external_provider_fields=(
                    ExternalProviderField(
                        "acme_app.asset",
                        "vendor_customer_id",
                        boundary_guarded=True,
                    ),
                ),
            ),
        )

        assert check_removal_obligation_discharge(app_configs=None) == []


@pytest.mark.django_db
class TestPurgeHistoryReconciled:
    """E005/E006 — a restore's purge re-application must not be pending."""

    def test_clean_database_passes(self) -> None:
        from quickscale_modules_orgs.checks import check_purge_history_reconciled

        assert check_purge_history_reconciled(app_configs=None) == []

    def test_pending_replay_marker_fails(self) -> None:
        import uuid

        from django.utils import timezone

        from quickscale_core.purge_authority import PurgeHistoryRecord
        from quickscale_modules_orgs._purge_history import (
            mark_organization_purge_replay_pending,
        )
        from quickscale_modules_orgs.checks import check_purge_history_reconciled
        from quickscale_modules_orgs.models import OrganizationPurgeHistory

        record = PurgeHistoryRecord(
            table_name=OrganizationPurgeHistory._meta.db_table,
            organization_id=uuid.uuid4(),
            purge_id=uuid.uuid4(),
            completed_at=timezone.now(),
        )
        mark_organization_purge_replay_pending((record,))

        messages = check_purge_history_reconciled(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.E005"]
        assert str(record.organization_id) in messages[0].msg
        assert "Retry the restore" in messages[0].msg

    def test_live_organization_with_completed_history_fails(self) -> None:
        import uuid

        from django.utils import timezone

        from quickscale_modules_orgs.checks import check_purge_history_reconciled
        from quickscale_modules_orgs.models import (
            Organization,
            OrganizationPurgeHistory,
        )

        organization = Organization.objects.create(
            name="Restored Live Org",
            slug="restored-live-org",
        )
        OrganizationPurgeHistory.objects.create(
            purge_id=uuid.uuid4(),
            organization_id=organization.pk,
            completed_at=timezone.now(),
        )

        messages = check_purge_history_reconciled(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.E006"]
        assert str(organization.pk) in messages[0].msg

    def test_restore_level_marker_without_known_history_fails(self) -> None:
        from quickscale_modules_orgs._purge_history import (
            clear_organization_purge_replay_pending,
            mark_organization_purge_replay_pending,
        )
        from quickscale_modules_orgs.checks import check_purge_history_reconciled

        mark_organization_purge_replay_pending(())

        messages = check_purge_history_reconciled(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.E005"]

        clear_organization_purge_replay_pending()

        assert check_purge_history_reconciled(app_configs=None) == []

    def test_cleared_marker_passes(self) -> None:
        import uuid

        from django.utils import timezone

        from quickscale_core.purge_authority import PurgeHistoryRecord
        from quickscale_modules_orgs._purge_history import (
            clear_organization_purge_replay_pending,
            mark_organization_purge_replay_pending,
        )
        from quickscale_modules_orgs.checks import check_purge_history_reconciled
        from quickscale_modules_orgs.models import OrganizationPurgeHistory

        record = PurgeHistoryRecord(
            table_name=OrganizationPurgeHistory._meta.db_table,
            organization_id=uuid.uuid4(),
            purge_id=uuid.uuid4(),
            completed_at=timezone.now(),
        )
        mark_organization_purge_replay_pending((record,))
        clear_organization_purge_replay_pending()

        assert check_purge_history_reconciled(app_configs=None) == []


# ---------------------------------------------------------------------------
# SaaS owner-only staff check (E007)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestSaasStaffImpliesSuperuserE007:
    """E007 — SaaS mode refuses a non-superuser account with ``is_staff``."""

    def test_non_superuser_staff_fails_in_saas_mode(self, settings) -> None:
        """A tenant or delegated staff account fails the owner-only policy."""
        from django.contrib.auth import get_user_model

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        staff = get_user_model().objects.create_user(
            username="saas-tenant-staff",
            email="saas-tenant-staff@example.com",
            password="secret123",
            is_staff=True,
        )

        messages = check_saas_staff_implies_superuser(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.E007"]
        assert str(staff.pk) in messages[0].msg
        assert "is_staff" in messages[0].hint
        assert "is_superuser" in messages[0].hint

    def test_superuser_staff_passes_in_saas_mode(self, settings) -> None:
        """The platform owner carries both flags and passes."""
        from django.contrib.auth import get_user_model

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        get_user_model().objects.create_superuser(
            username="saas-platform-owner",
            email="saas-platform-owner@example.com",
            password="secret123",
        )

        assert check_saas_staff_implies_superuser(app_configs=None) == []

    def test_non_superuser_staff_passes_outside_saas_mode(self, settings) -> None:
        """Outside SaaS the owner-only staff rule does not apply."""
        from django.contrib.auth import get_user_model

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "solo"
        get_user_model().objects.create_user(
            username="solo-staff",
            email="solo-staff@example.com",
            password="secret123",
            is_staff=True,
        )

        assert check_saas_staff_implies_superuser(app_configs=None) == []

    def test_unreadable_table_warns(self, settings) -> None:
        """A database that cannot be inspected warns instead of blocking."""
        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        with patch("quickscale_modules_orgs.checks.connection") as mock_connection:
            mock_connection.introspection.table_names.side_effect = RuntimeError(
                "database unavailable"
            )
            messages = check_saas_staff_implies_superuser(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.W010"]
        assert "run the documented read-only database checks" in messages[0].msg
        assert "database unavailable" not in messages[0].msg

    def test_missing_table_passes_before_migrations(self, settings) -> None:
        """A database without the auth user table has no staff accounts."""
        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        with patch("quickscale_modules_orgs.checks.connection") as mock_connection:
            mock_connection.introspection.table_names.return_value = []

            assert check_saas_staff_implies_superuser(app_configs=None) == []

    def test_more_than_ten_staff_are_summarized(self, settings) -> None:
        """The message bounds the listed accounts and states the remainder."""
        from django.contrib.auth import get_user_model

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        for index in range(12):
            get_user_model().objects.create_user(
                username=f"saas-staff-{index}",
                email=f"saas-staff-{index}@example.com",
                password="secret123",
                is_staff=True,
            )

        messages = check_saas_staff_implies_superuser(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.E007"]
        assert "12 non-superuser staff" in messages[0].msg
        assert "and 2 more" in messages[0].msg

    def test_user_model_without_staff_fields_passes(self, settings) -> None:
        """A user model without the two flags cannot violate the policy."""
        from unittest.mock import MagicMock

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        user_model = MagicMock()
        user_model._meta.fields = []
        with patch("django.contrib.auth.get_user_model", return_value=user_model):
            assert check_saas_staff_implies_superuser(app_configs=None) == []

    def test_unreadable_rows_warn(self, settings) -> None:
        """A migrated auth table that cannot be read warns instead of blocking."""
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        settings.QS_ORGS_MODE = "saas"
        user_model = MagicMock()
        user_model._meta.fields = [
            SimpleNamespace(name="is_staff"),
            SimpleNamespace(name="is_superuser"),
        ]
        user_model._meta.db_table = "auth_user"
        user_model.objects.filter.return_value.count.side_effect = RuntimeError(
            "database unavailable"
        )
        with (
            patch("django.contrib.auth.get_user_model", return_value=user_model),
            patch("quickscale_modules_orgs.checks.connection") as mock_connection,
        ):
            mock_connection.introspection.table_names.return_value = ["auth_user"]
            messages = check_saas_staff_implies_superuser(app_configs=None)

        assert [message.id for message in messages] == ["quickscale_orgs.W010"]
        assert "run the documented read-only database checks" in messages[0].msg
        assert "database unavailable" not in messages[0].msg

    def test_e007_fails_manage_check(self, settings) -> None:
        """The registered check fails ``manage.py check`` at error level."""
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.core.management.base import SystemCheckError

        settings.QS_ORGS_MODE = "saas"
        get_user_model().objects.create_user(
            username="check-tenant-staff",
            email="check-tenant-staff@example.com",
            password="secret123",
            is_staff=True,
        )

        with pytest.raises(SystemCheckError, match="quickscale_orgs.E007"):
            call_command("check")

    def test_check_is_registered_for_manage_check(self) -> None:
        """``manage.py check`` runs the same callable."""
        from django.core.checks import registry as check_registry

        from quickscale_modules_orgs.checks import check_saas_staff_implies_superuser

        assert (
            check_saas_staff_implies_superuser
            in check_registry.registry.registered_checks
        )
