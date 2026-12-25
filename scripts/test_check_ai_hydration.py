"""
Pin what the Adaptive MCP hydrates for each agent role.

Agents get ``adaptive.rules.md`` through ``get_hydrated_context``; the host cuts a tool
result at 50,000 characters, so an oversized hydration silently loses its tail. These
tests keep every role, and the root agent's single-role request, inside that limit and keep
each role's must-have facts present. The include-graph tests need only repository files;
the measured tests need the ``adaptive`` binary (``ADAPTIVE_BIN`` or ``PATH``) and skip
without it, so hosted CI (no binary) skips them.

When one fails, run ``python scripts/check_ai_hydration.py`` and follow the fix steps in
that script's docstring: demote the largest include to a ``Read on demand`` bullet in
``adaptive.rules.md``, then update the table in ``docs/technical/ai_hydration_topology.md``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import check_ai_hydration as hydration

BINARY = hydration.adaptive_binary()
needs_binary = pytest.mark.skipif(BINARY is None, reason="adaptive binary not installed")


def _guidance(role: str, text: str, budget: int) -> str:
    """Return the failure message that tells an editor what to change."""
    return (
        f"{role} hydrates {len(text):,} chars (budget {budget:,}; host cuts at "
        f"{hydration.HOST_RESULT_LIMIT:,}). Run `python scripts/check_ai_hydration.py`, "
        "demote the largest include to a 'Read on demand' bullet in adaptive.rules.md, "
        "and update docs/technical/ai_hydration_topology.md. If the root agent request "
        "is the only failure, the installed adaptive binary may predate cross-section "
        "include dedup: rebuild it from the adaptive repository."
    )


def test_every_include_target_exists() -> None:
    """A renamed or deleted document must not leave a dead include."""
    assert hydration.missing_include_targets() == []


def test_read_on_demand_pointers_name_existing_files() -> None:
    """A demoted include keeps a pointer, so the pointer must still resolve."""
    assert hydration.missing_on_demand_targets() == []


def test_large_includes_have_a_recorded_reason() -> None:
    """Whole-file includes over 20 KB need a reason (ai_hydration_topology rule)."""
    assert hydration.unjustified_large_includes() == []


def test_every_role_section_exists_in_the_rules_file() -> None:
    """Each role the agents hydrate has a section in the root rules file."""
    sections = hydration.parse_sections(hydration.RULES.read_text(encoding="utf-8"))
    assert [role for role in hydration.ROLES if role not in sections] == []


def test_include_expansion_follows_anchors_and_reports_sizes(tmp_path: Path) -> None:
    """The include-graph reader expands anchors, skips fenced headings, flags missing files."""
    (tmp_path / "base.md").write_text("12345", encoding="utf-8")
    rules = tmp_path / "adaptive.rules.md"
    rules.write_text(
        "---\ndomain: root\n---\n\n# Shared\n[include](base.md)\n```\n# Not a section\n```\n\n"
        "# Adaptive\n[include](#shared)\n[include](gone.md)\n"
        "- **Read on demand**: [nope.md](nope.md) and [other.md](other.md#section)\n",
        encoding="utf-8",
    )
    uses = hydration.role_includes(rules)["adaptive"]
    assert [(use.target, use.size) for use in uses] == [("base.md", 5), ("gone.md", -1)]
    assert hydration.missing_include_targets(rules) == ["gone.md"]
    assert hydration.missing_on_demand_targets(rules) == ["nope.md", "other.md"]
    assert "not-a-section" not in hydration.parse_sections(rules.read_text(encoding="utf-8"))


@needs_binary
@pytest.mark.parametrize("role", hydration.ROLES)
@pytest.mark.parametrize(
    "dirs", [(".",), hydration.CROSS_DOMAIN_DIRS], ids=["root", "cross-domain"]
)
def test_role_hydration_fits_the_host_limit_and_keeps_its_facts(
    role: str, dirs: tuple[str, ...]
) -> None:
    """One role's hydration stays under budget and still carries its must-have facts."""
    text = hydration.hydrate([role], str(BINARY), dirs)
    assert len(text) <= hydration.ROLE_BUDGET, _guidance(role, text, hydration.ROLE_BUDGET)
    missing = [marker for marker in hydration.ROLE_MARKERS[role] if marker not in text]
    assert not missing, f"{role} lost must-have facts {missing}: restore them in its block"
    assert "WARN: sections not found" not in text, f"{role} has no section in adaptive.rules.md"


@needs_binary
def test_root_agent_request_fits_the_host_limit() -> None:
    """The root agent's single-role call is not truncated by the host."""
    text = hydration.hydrate(hydration.ROOT_AGENT_SECTIONS, str(BINARY))
    assert len(text) <= hydration.ROOT_AGENT_BUDGET, _guidance(
        "root agent request", text, hydration.ROOT_AGENT_BUDGET
    )
