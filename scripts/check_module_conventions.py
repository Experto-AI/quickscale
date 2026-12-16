#!/usr/bin/env python3
"""
Module Conventions conformance check: rule 40's enforcement harness.

Rule 40 requires one conformance test over every ``module.yml``, every
module's source, and core's and the CLI's option handling that fails on each
of the Module Conventions rules the harness covers.  This check runs the
detectors for the rules the shipped tree already meets.  Each detector has a
control case in ``scripts/tests_module_conventions/`` proving it rejects
a violation.  Rule 5's layer table is checked over the whole repository: a
module missing from ``MODULE_LAYERS``, an entry naming no shipped module, or
a table that disagrees with module_conventions.md fails the check.  Rules not yet
enforced here are recorded in ``OPEN_RULES`` with
the ticket or mechanism that closes them; rules whose clauses ride other rules
or an external gate are listed in ``DELEGATED_RULES``.  The test suite keeps
covered, open, and delegated a partition of the rule headings module_conventions.md
declares, so no rule can be silently omitted.

Each covered rule is enforced over its statically checkable clauses; the
remaining rules are recorded as open.

The check also runs the ENV-naming guard: every environment read in
shipped ``src/`` and in repo tooling follows the decided ``QS_`` product /
``_QS_`` tooling split, retired ``QUICKSCALE_``, ``RUNTIME_*`` and
``_DATABASE_`` names are refused outside refusal declarations, and
``DATABASE_URL`` stays the only platform-provided exception.  The guard is
repository-population code, not a Module Conventions rule number, so it runs
beside the numbered rules and carries its own control cases in
``scripts/tests_module_conventions/test_env_names.py``.

The check also runs the retired-reference guard: each ``rule N`` citation in an
authoritative document resolves to a heading in ``module_conventions.md`` (a
retired rule is refused unless the line marks it retired), and the retired
seam/client-hook identifiers are refused unless their paragraph marks them
retired or compatibility-only.  The population is the **A**-marked documents
``docs/index.md`` lists plus the index itself; historical contract text and
release notes stay outside it.  Its control cases live in
``scripts/tests_module_conventions/test_docs_references.py``.

Exit codes:
    0: every covered rule's detector found no violation.
    1: one or more violations were found.
    2: the repository tree could not be trusted.
"""

# Direct execution (`python scripts/check_module_conventions.py`) needs the
# repository root on sys.path before the package imports below.
# ruff: noqa: E402

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.module_conventions._env_names import (
    env_name_violations,
)
from scripts.module_conventions.core import (
    CREDENTIAL_REFERENCE_NAMES,
    MODULE_LAYERS,
    QS_ENV_VAR_DEFAULT_EXCEPTIONS,
    AuthorityError,
    Corpus,
    Module,
    load_corpus,
)
from scripts.module_conventions.registry import (
    CONVENTIONS_DOC_RELATIVE_PATH,
    DELEGATED_RULES,
    OPEN_RULES,
    RULES,
    check_conventions,
    conventions_rule_numbers,
    partition_violations,
    rule_numbers_in_conventions,
)
from scripts.module_conventions.rule_44 import (
    rule_44_role_checks,
)
from scripts.module_conventions.rules_analytics import (
    rule_22_analytics_events,
)
from scripts.module_conventions.rules_dependencies import (
    conventions_layer_table,
    layer_table_findings,
    rule_5_dependency_direction,
    rule_35_secrets,
    rule_36_typecheck_config,
    rule_39_module_dependencies,
)
from scripts.module_conventions.rules_docs import (
    DOCS_INDEX_RELATIVE_PATH,
    RETIRED_IDENTIFIERS,
    docs_reference_violations,
    rule_38_readme_content,
)
from scripts.module_conventions.rules_extensions import (
    rule_52_extension_surfaces,
)
from scripts.module_conventions.rules_identity import (
    rule_2_identity_names,
    rule_24_small_conventions,
    rule_28_file_names,
    rule_29_test_names,
    rule_33_shared_stems,
    rule_34_name_references,
    rule_37_module_lists,
)
from scripts.module_conventions.rules_misc import (
    rule_10_checks_errors,
    rule_20_email,
    rule_45_stub_exemptions,
    rule_50_notification_links,
)
from scripts.module_conventions.rules_models import (
    rule_13_tenant_models,
    rule_14_model_basics,
    rule_25_constraint_names,
)
from scripts.module_conventions.rules_package import (
    CORE_CONVENTIONS_RELATIVE_PATH,
    core_capabilities,
    rule_4_public_surface,
    rule_6_no_legacy_names,
    rule_11_package_files,
    rule_15_package_root,
    rule_16_signals,
    rule_17_management_commands,
    rule_18_package_tooling,
    rule_23_service_surface,
)
from scripts.module_conventions.rules_redaction import (
    rule_47_redaction,
    rule_48_replacement_values,
)
from scripts.module_conventions.rules_routes import (
    rule_7_urls,
    rule_8_templates,
    rule_9_http_apis,
    rule_19_authorization,
    rule_32_throttles,
    rule_53_post_redirect,
)
from scripts.module_conventions.rules_settings import (
    rule_1_settings_names,
    rule_3_settings_reads,
    rule_12_manifest_options,
    rule_30_settings_composition,
    rule_42_settings_snapshots,
    rule_43_optional_senders,
)
from scripts.module_conventions.rules_ui import (
    rule_51_module_ui,
)
from scripts.module_conventions.rules_webhooks import (
    rule_26_webhooks,
)

__all__ = [
    "AuthorityError",
    "CORE_CONVENTIONS_RELATIVE_PATH",
    "CREDENTIAL_REFERENCE_NAMES",
    "Corpus",
    "CONVENTIONS_DOC_RELATIVE_PATH",
    "DELEGATED_RULES",
    "DOCS_INDEX_RELATIVE_PATH",
    "MODULE_LAYERS",
    "Module",
    "OPEN_RULES",
    "QS_ENV_VAR_DEFAULT_EXCEPTIONS",
    "RETIRED_IDENTIFIERS",
    "RULES",
    "check_conventions",
    "core_capabilities",
    "conventions_layer_table",
    "conventions_rule_numbers",
    "docs_reference_violations",
    "env_name_violations",
    "layer_table_findings",
    "load_corpus",
    "main",
    "partition_violations",
    "rule_10_checks_errors",
    "rule_11_package_files",
    "rule_12_manifest_options",
    "rule_13_tenant_models",
    "rule_14_model_basics",
    "rule_15_package_root",
    "rule_16_signals",
    "rule_17_management_commands",
    "rule_18_package_tooling",
    "rule_19_authorization",
    "rule_1_settings_names",
    "rule_20_email",
    "rule_22_analytics_events",
    "rule_23_service_surface",
    "rule_24_small_conventions",
    "rule_25_constraint_names",
    "rule_26_webhooks",
    "rule_28_file_names",
    "rule_29_test_names",
    "rule_2_identity_names",
    "rule_32_throttles",
    "rule_33_shared_stems",
    "rule_34_name_references",
    "rule_35_secrets",
    "rule_36_typecheck_config",
    "rule_37_module_lists",
    "rule_38_readme_content",
    "rule_39_module_dependencies",
    "rule_3_settings_reads",
    "rule_42_settings_snapshots",
    "rule_43_optional_senders",
    "rule_30_settings_composition",
    "rule_44_role_checks",
    "rule_45_stub_exemptions",
    "rule_47_redaction",
    "rule_48_replacement_values",
    "rule_4_public_surface",
    "rule_50_notification_links",
    "rule_51_module_ui",
    "rule_52_extension_surfaces",
    "rule_53_post_redirect",
    "rule_5_dependency_direction",
    "rule_6_no_legacy_names",
    "rule_7_urls",
    "rule_8_templates",
    "rule_9_http_apis",
    "rule_numbers_in_conventions",
]


def main(argv: list[str] | None = None) -> int:
    """Run the rule 40 conformance check."""
    args = sys.argv[1:] if argv is None else argv
    repo_root = Path(args[0]).resolve() if args else Path.cwd().resolve()
    try:
        violations = check_conventions(repo_root)
    except AuthorityError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for violation in violations:
        print(f"VIOLATION: {violation}")
    if violations:
        print(f"Found {len(violations)} module convention violation(s).")
        return 1
    covered = ", ".join(str(rule.number) for rule in RULES)
    delegated = "; ".join(f"{number} ({carrier})" for number, carrier in DELEGATED_RULES)
    print(
        f"All {len(RULES)} covered module conventions pass (rules {covered}); "
        f"delegated: {delegated}; the ENV-naming guard passes; the "
        "retired-reference guard passes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
