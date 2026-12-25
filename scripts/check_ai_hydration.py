#!/usr/bin/env python3
"""
Measure and check what the Adaptive MCP hydrates for each agent role.

Agents receive ``adaptive.rules.md`` through the ``get_hydrated_context`` MCP tool. The
host (OpenCode 2) cuts a tool result at 50,000 characters, so a hydration larger than
that reaches the agent as a truncated head and its tail is never read. This script
reports the size of each role's hydration, which include is responsible, and fails when a
role or the root agent's request no longer fits.

Run ``python scripts/check_ai_hydration.py`` for the report; run it once per release
(docs/technical/ai_hydration_topology.md, Release check). The ``adaptive`` binary
(``ADAPTIVE_BIN`` overrides ``PATH``) is required for measured sizes; the include-graph
checks need only the repository files.

HOW TO FIX A FAILURE (written for an LLM editing the configuration):
1. Read the report's include table: the largest inlined file is almost always the cause.
2. In ``adaptive.rules.md`` replace that ``[include](file)`` line with a one-line
   ``**Read on demand**`` bullet (``- **Read on demand**: [path](path) - what it holds``;
   the topology calls this a pointer) naming the file and the section to open, or point
   the role at a narrower file. Never widen ``# Shared`` to fix one role.
3. Keep every must-have fact of the role (``ROLE_MARKERS`` below and the table in
   docs/technical/ai_hydration_topology.md); move the fact into the compact baseline
   ``docs/technical/ai_context.md`` only if the role cannot work without it.
4. Update the topology table, re-run this script, and state the new sizes in the change.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "adaptive.rules.md"

#: The host truncates one tool result at this many characters.
HOST_RESULT_LIMIT = 50_000
#: One role must leave room for the metrics header and the cascaded layers.
ROLE_BUDGET = 48_000
#: Each agent hydrates its own section, including the root agent.
ROOT_AGENT_SECTIONS = ("adaptive",)
ROOT_AGENT_BUDGET = 48_000
#: A whole-file include above this size needs a written reason in LARGE_INCLUDE_REASONS.
LARGE_INCLUDE_BYTES = 20 * 1024

#: Sections requested by the three Adaptive agents. Shared and Gates are include-only.
ROLES = ("adaptive", "scout", "review")

#: Whole-file includes over LARGE_INCLUDE_BYTES that were accepted, with the reason.
LARGE_INCLUDE_REASONS: dict[str, str] = {}

CROSS_DOMAIN_DIRS = (
    ".",
    "quickscale_core",
    "quickscale_cli",
    "quickscale_modules",
    "scripts",
    "docs",
)

#: Facts each role must still receive after any trimming (substring of the hydration).
ROLE_MARKERS = {
    "adaptive": (
        "Authority Order",
        "make check-change",
        "make check-task",
        "make check-release",
        "Generated Project Structure",
        "Repository Layout",
        "quickscale_managed",
        "decisions-upgrades.md",
        "generated_file_ownership.md",
        "plan-apply-system.md",
        "sealed delivery",
        "review convergence",
    ),
    "scout": (
        "Generated Project Structure",
        "Repository Layout",
        "quickscale_managed",
        "sealed delivery",
    ),
    "review": (
        "Authority Order",
        "make check-change",
        "make check-task",
        "make check-release",
        "acceptance criteria",
        "Operating Scale",
        "reproducible failure evidence",
    ),
}

_INCLUDE = re.compile(r"^\s*\[include\]\(([^)]+)\)\s*$")
_HEADING = re.compile(r"^#\s+(.+?)\s*$")


@dataclass(frozen=True)
class IncludeUse:
    """One inlined file for one role."""

    role: str
    target: str
    size: int


def kebab(title: str) -> str:
    """Return the section key the MCP server uses for a heading."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def parse_sections(text: str) -> dict[str, list[str]]:
    """Map each ``# Section`` of the rules file to its lines."""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_front_matter = text.startswith("---")
    fence = ""
    for line in text.splitlines():
        marker = line.strip()[:3]
        if marker in ("```", "~~~"):
            fence = "" if fence == marker else (fence or marker)
        if fence:
            if current is not None:
                current.append(line)
            continue
        if in_front_matter:
            if line.strip() == "---" and current is not None:
                in_front_matter = False
            current = current if current is not None else []
            continue
        match = _HEADING.match(line)
        if match:
            current = sections.setdefault(kebab(match.group(1)), [])
        elif current is not None:
            current.append(line)
    return sections


def role_includes(rules_path: Path = RULES) -> dict[str, list[IncludeUse]]:
    """Return the files each role inlines, expanding ``[include](#anchor)`` lines."""
    sections = parse_sections(rules_path.read_text(encoding="utf-8"))
    base = rules_path.parent

    def expand(role: str, lines: list[str], seen: frozenset[str]) -> list[IncludeUse]:
        uses: list[IncludeUse] = []
        for line in lines:
            match = _INCLUDE.match(line)
            if not match:
                continue
            target = match.group(1).strip()
            if target.startswith("#"):
                key = target[1:]
                if key not in seen:
                    uses += expand(role, sections.get(key, []), seen | {key})
                continue
            path = (base / target).resolve()
            size = path.stat().st_size if path.is_file() else -1
            uses.append(IncludeUse(role, target, size))
        return uses

    return {role: expand(role, sections.get(role, []), frozenset({role})) for role in ROLES}


def missing_include_targets(rules_path: Path = RULES) -> list[str]:
    """Return include targets of the root rules file that do not exist."""
    return sorted(
        {use.target for uses in role_includes(rules_path).values() for use in uses if use.size < 0}
    )


_ON_DEMAND_LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")


def missing_on_demand_targets(rules_path: Path = RULES) -> list[str]:
    """Return ``Read on demand`` pointer targets that do not exist."""
    paths = [rules_path]
    if rules_path == RULES:
        paths.append(ROOT / "docs/technical/ai_context.md")
    missing = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "**Read on demand**" not in line:
                continue
            missing.extend(
                target
                for target in _ON_DEMAND_LINK.findall(line)
                if not (path.parent / target).is_file()
            )
    return sorted(missing)


def unjustified_large_includes(rules_path: Path = RULES) -> list[str]:
    """Return whole-file includes over the size rule that have no recorded reason."""
    return sorted(
        {
            use.target
            for uses in role_includes(rules_path).values()
            for use in uses
            if use.size > LARGE_INCLUDE_BYTES and use.target not in LARGE_INCLUDE_REASONS
        }
    )


def adaptive_binary() -> str | None:
    """Return the ``adaptive`` executable, or None when it is not installed."""
    return os.environ.get("ADAPTIVE_BIN") or shutil.which("adaptive")


def hydrate(
    sections: tuple[str, ...] | list[str], binary: str, dirs: tuple[str, ...] = (".",)
) -> str:
    """Return the hydration text for these sections, as the MCP tool returns it."""
    proc = subprocess.run(  # noqa: S603 - fixed argv, repository-local call
        [binary, "context", "-d", ",".join(dirs), "-s", ",".join(sections)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"adaptive context failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout


def report(binary: str | None = None) -> str:
    """Return a human- and LLM-readable hydration report."""
    binary = binary or adaptive_binary()
    uses = role_includes()
    lines = [
        f"Host tool-result limit: {HOST_RESULT_LIMIT:,} chars; role budget {ROLE_BUDGET:,}; "
        f"root agent request budget {ROOT_AGENT_BUDGET:,}.",
        "",
        f"{'role':<20}{'hydrated chars':>16}  inlined files (bytes)",
    ]
    for role in ROLES:
        size = f"{len(hydrate([role], binary)):,}" if binary else "n/a"
        files = ", ".join(
            f"{use.target} ({use.size:,})" for use in sorted(uses[role], key=lambda use: -use.size)
        )
        lines.append(f"{role:<20}{size:>16}  {files}")
    if binary:
        for role in ROLES:
            cross_domain = hydrate([role], binary, CROSS_DOMAIN_DIRS)
            lines.append(
                f"cross-domain {role}: {len(cross_domain):,} chars / "
                f"{len(cross_domain.splitlines()):,} lines"
            )
        combined = len(hydrate(ROOT_AGENT_SECTIONS, binary))
        lines += ["", f"root agent request {'+'.join(ROOT_AGENT_SECTIONS)}: {combined:,} chars"]
    else:
        lines += ["", "adaptive binary not found: sizes unavailable (set ADAPTIVE_BIN)."]
    return "\n".join(lines)


def main() -> int:
    """Print the report and fail when a budget, marker or include rule is broken."""
    print(report())
    problems = [f"missing include target: {t}" for t in missing_include_targets()]
    problems += [f"missing read-on-demand target: {t}" for t in missing_on_demand_targets()]
    problems += [f"large include without reason: {t}" for t in unjustified_large_includes()]
    binary = adaptive_binary()
    if binary:
        for role in ROLES:
            text = hydrate([role], binary)
            if len(text) > ROLE_BUDGET:
                problems.append(f"{role}: {len(text):,} chars exceeds {ROLE_BUDGET:,}")
            problems += [
                f"{role}: marker {m!r} missing" for m in ROLE_MARKERS[role] if m not in text
            ]
        for role in ROLES:
            text = hydrate([role], binary, CROSS_DOMAIN_DIRS)
            if len(text) > ROLE_BUDGET:
                problems.append(f"cross-domain {role}: {len(text):,} chars exceeds {ROLE_BUDGET:,}")
            problems += [
                f"cross-domain {role}: marker {m!r} missing"
                for m in ROLE_MARKERS[role]
                if m not in text
            ]
        combined = len(hydrate(ROOT_AGENT_SECTIONS, binary))
        if combined > ROOT_AGENT_BUDGET:
            problems.append(f"root agent request: {combined:,} chars exceeds {ROOT_AGENT_BUDGET:,}")
    for problem in problems:
        print(f"FAIL {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
