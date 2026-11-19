"""Contract check binding post-commit notification senders to the recorded policy.

Coherence gap 53 (``post-commit-send-failure-status``) recorded that nothing
bound a post-commit sender to the Notifications Contract in ``decisions.md``.
That contract states the post-commit sender failure policy — the sender keeps
its committed write, catches only ``NotificationsError``, logs without
recipient PII, and surfaces a delivery status — and records the public forms
exception: forms keep best-effort sends and the existing ``notification_status``
values, with a failure left to operator logs.

The authoritative sender seam is Module Conventions rule 4's
``notification_templates`` capability: every sender declares its template key,
and notifications refuses an unregistered key.  This check reads that
declaration from each shipped module's ``apps.py`` and requires a recorded
policy per declared ``(module, template key)`` workflow with behavioural tests
that assert its outcome.  A second workflow in an existing module is a new
declared key and fails until its policy is recorded, and an injected sender
(orgs' ``InvitationNotification.dispatch`` calls the sender it was given) is
covered because its workflow is declared.  The notifications module itself owns
the sender seam and its generic fallback template is transport infrastructure,
not a consumer workflow, so it is excluded.  The rejecting control is a
synthetic second key in the forms app; the accepting control is the shipped
tree.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from quickscale_core.contracts.module_discovery import (
    authoritative_module_names,
    discover_shipped_module_paths,
)

ROOT = Path(__file__).parents[2]
DECISIONS = ROOT / "docs/technical/decisions.md"

#: The notifications module owns the sender seam; its generic fallback
#: template is transport infrastructure, not a consumer send workflow.
SENDER_INFRASTRUCTURE_MODULE = "notifications"


@dataclass(frozen=True)
class SenderPolicy:
    """One declared notification workflow's recorded policy and evidence."""

    module: str
    decision_phrase: str
    evidence: tuple[tuple[str, tuple[str, ...]], ...]


#: Declared notification workflow -> its recorded policy.  Both current senders
#: are listed: orgs surfaces a failed delivery status, and forms is the
#: recorded exception.
SENDER_POLICIES: dict[str, SenderPolicy] = {
    "quickscale_forms.submission": SenderPolicy(
        module="forms",
        decision_phrase="Public forms exception",
        evidence=(
            (
                "quickscale_modules/forms/tests/test_notifications.py",
                (
                    "test_delivery_exception_does_not_propagate",
                    "test_status_read_failure_is_logged_without_raising",
                    "test_notification_copy_names_purpose_and_recipient_role_without_addresses",
                ),
            ),
            (
                "quickscale_modules/forms/tests/test_views.py",
                (
                    "test_send_failure_keeps_the_submission_and_reports_queued",
                    "test_provider_failure_is_persisted_logged_and_reports_queued",
                ),
            ),
        ),
    ),
    "quickscale_orgs.invitation": SenderPolicy(
        module="orgs",
        decision_phrase="Orgs' invitation flow is the first adopter",
        evidence=(
            (
                "quickscale_modules/orgs/tests/test_invite_hardening.py",
                (
                    "test_html_invitation_send_failure_is_logged_and_surfaced",
                    "test_api_invitation_send_failure_reports_a_delivery_status",
                    "test_api_invitation_provider_failure_reports_failed_status",
                ),
            ),
        ),
    ),
}


def _module_sources() -> dict[str, dict[str, str]]:
    """Return each shipped module's source package, keyed by relative path."""
    module_paths = discover_shipped_module_paths()
    sources: dict[str, dict[str, str]] = {}
    for module_name in authoritative_module_names():
        module_path = module_paths.get(module_name)
        if module_path is None:
            continue
        package = module_path / "src" / f"quickscale_modules_{module_name}"
        sources[module_name] = {
            path.relative_to(package).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(package.rglob("*.py"))
            if "migrations" not in path.relative_to(package).parts
        }
    return sources


def _literal_return_keys(function: ast.FunctionDef) -> set[str]:
    """Return the string keys of the dict literals *function* returns."""
    keys: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            keys.update(
                key.value
                for key in node.value.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            )
    return keys


def _declared_workflows(
    sources: dict[str, dict[str, str]],
) -> set[tuple[str, str]]:
    """Return every ``(module, template key)`` the capability declares."""
    workflows: set[tuple[str, str]] = set()
    for module_name, module_sources in sources.items():
        if module_name == SENDER_INFRASTRUCTURE_MODULE:
            continue
        for source_path, source in module_sources.items():
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if not (
                    isinstance(node, ast.FunctionDef)
                    and node.name == "notification_templates"
                ):
                    continue
                keys = _literal_return_keys(node)
                assert keys, (
                    f"{module_name}/{source_path}: notification_templates declares "
                    "no literal template keys"
                )
                workflows.update((module_name, key) for key in keys)
    return workflows


def _declared_policy_workflows() -> set[tuple[str, str]]:
    """Return the workflows the recorded policies declare."""
    return {
        (policy.module, template_key)
        for template_key, policy in SENDER_POLICIES.items()
    }


def _undeclared_workflows(discovered: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """Return the discovered workflows without a recorded policy."""
    return discovered - _declared_policy_workflows()


def _recorded_contract() -> str:
    """Return the Notifications Contract section of ``decisions.md``."""
    text = DECISIONS.read_text(encoding="utf-8")
    assert "### Notifications Contract" in text
    contract = text.split("### Notifications Contract", 1)[1]
    return contract.split("\n### ", 1)[0]


def _assert_test_pins(path: str, test_name: str) -> None:
    """Require *test_name* to exist in *path* and contain an assertion."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == test_name:
            assert any(isinstance(child, ast.Assert) for child in ast.walk(node)), (
                f"{path}::{test_name} has no assertion"
            )
            return
    raise AssertionError(f"{path} no longer defines {test_name}")


def test_every_declared_workflow_has_a_policy() -> None:
    """A declared notification workflow fails until its policy is recorded."""
    discovered = _declared_workflows(_module_sources())

    assert _undeclared_workflows(discovered) == set(), (
        "notification workflow without a recorded policy: "
        f"{sorted(_undeclared_workflows(discovered))}"
    )
    assert discovered == _declared_policy_workflows(), (
        "stale sender policy entry: "
        f"{sorted(_declared_policy_workflows() - discovered)}"
    )


def test_each_policy_names_its_behavioural_evidence() -> None:
    """Every declared workflow stays bound to tests that assert its outcome."""
    for policy in SENDER_POLICIES.values():
        for evidence_path, test_names in policy.evidence:
            for test_name in test_names:
                _assert_test_pins(evidence_path, test_name)


def test_the_recorded_contract_names_every_policy() -> None:
    """The decision keeps the policy and the forms exception it binds to."""
    contract = " ".join(_recorded_contract().split())

    assert "Post-commit sender failure policy" in contract
    assert "logs the failure without recipient PII" in contract
    assert "surfaces it" in contract
    assert "notification_status" in contract
    assert "avoid promising delivery or a reply" in contract
    for policy in SENDER_POLICIES.values():
        assert policy.decision_phrase in contract, (
            f"decisions.md no longer records {policy.decision_phrase}"
        )


def test_discovery_reports_an_unbound_same_module_workflow() -> None:
    """A second workflow in a declared module fails through the shipped path."""
    synthetic = {
        "forms": {
            "apps.py": (
                "class QuickscaleFormsConfig:\n"
                "    def notification_templates(self):\n"
                "        return {\n"
                '            "quickscale_forms.submission": object(),\n'
                '            "quickscale_forms.digest": object(),\n'
                "        }\n"
            )
        }
    }

    discovered = _declared_workflows(synthetic)

    assert discovered == {
        ("forms", "quickscale_forms.submission"),
        ("forms", "quickscale_forms.digest"),
    }
    assert _undeclared_workflows(discovered) == {("forms", "quickscale_forms.digest")}
    assert _undeclared_workflows(_declared_workflows(_module_sources())) == set()


def test_dynamic_notification_template_declarations_fail_closed() -> None:
    """A declaration with no literal key is refused, not silently skipped."""
    synthetic = {
        "forms": {
            "apps.py": (
                "class QuickscaleFormsConfig:\n"
                "    def notification_templates(self):\n"
                "        return dict(_declared())\n"
            )
        }
    }

    try:
        _declared_workflows(synthetic)
    except AssertionError as error:
        assert "declares no literal template" in str(error)
    else:  # pragma: no cover - the branch is the property under test
        raise AssertionError("a dynamic declaration was accepted")
