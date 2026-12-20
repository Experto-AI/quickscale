#!/usr/bin/env python3
"""
Private sibling: the gate-roster docs table projection for ``sync_ci_gate_jobs``.

The owned region in ``docs/technical/validation_policy.md`` is rendered from
the registry; the facade re-exports this module's names.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from _sync_ci_gate_catalog import DOCS_TABLE_BEGIN, DOCS_TABLE_END
from _sync_ci_gate_core import (
    DEFAULT_DOCS,
    DEFAULT_REGISTRY,
    GeneratorError,
    _line_index,
    _parse_registry,
    _replace_marked_region,
)


def _validate_docs_markers(lines: list[str]) -> None:
    """Prove the docs region owns exactly one ordered, unnested marker pair."""
    begins = _line_index(lines, DOCS_TABLE_BEGIN)
    ends = _line_index(lines, DOCS_TABLE_END)
    if len(begins) != 1 or len(ends) != 1:
        raise GeneratorError("docs table: generated marker pair is incomplete or duplicated")
    begin, end = begins[0], ends[0]
    if begin >= end:
        raise GeneratorError("docs table: generated marker order is invalid")
    if any("GENERATED:" in line for line in lines[begin + 1 : end]):
        raise GeneratorError("docs table: generated region contains nested markers")


def _render_docs_table(gates: list[dict[str, Any]]) -> list[str]:
    """Render the gate-roster table from the registry, in declaration order."""
    rendered = [
        "| Gate | Make target | Contexts | Local stage | Hosted job |\n",
        "|---|---|---|---|---|\n",
    ]
    for gate in gates:
        bindings = gate.get("bindings", {})
        target = bindings.get("make_target")
        stage = bindings.get("local_ci_stage")
        ci_job = bindings.get("ci_job")
        target_cell = f"`make {target}`" if isinstance(target, str) else "—"
        job_cell = f"`{ci_job}`" if isinstance(ci_job, str) else "—"
        stage_cell = str(stage) if isinstance(stage, int) and not isinstance(stage, bool) else "—"
        contexts = ", ".join(gate["required_contexts"])
        rendered.append(
            f"| `{gate['id']}` | {target_cell} | {contexts} | {stage_cell} | {job_cell} |\n"
        )
    return rendered


def expected_docs_text(text: str, gates: list[dict[str, Any]]) -> str:
    """Return docs text with only the owned gate-roster region projected."""
    lines = text.splitlines(keepends=True)
    _validate_docs_markers(lines)
    return "".join(
        _replace_marked_region(
            lines,
            DOCS_TABLE_BEGIN,
            DOCS_TABLE_END,
            _render_docs_table(gates),
            "gate-roster docs table",
        )
    )


# Guide-prose controls.  The marked table above is generated; the prose
# around it is hand-owned, so these patterns reject the specific stale
# claims the registry can disprove today: a stated hosted/verify/local
# job or gate total, a hosted (or CI-checked) claim for a gate whose
# registry contexts carry no ``hosted``, and a whole-directory
# ``pytest scripts/`` expansion presented without the worker and
# loadfile distribution arguments the owning Make target passes.
# Membership itself is never restated here: the generated roster and
# the registry own it, and the guides link to them.  Known limit: a
# clause mixing an explicitly local CI claim with an unqualified CI
# claim for the same gate passes, because the local exemption covers
# the whole clause.
_COUNT_WORDS = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    "thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    "twenty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "thirty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "forty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "fifty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "sixty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "seventy(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "eighty(?:-(?:one|two|three|four|five|six|seven|eight|nine))?|"
    "ninety(?:-(?:one|two|three|four|five|six|seven|eight|nine))?"
)
_COUNT_JOB_RE = re.compile(
    rf"\b(?:\d+|{_COUNT_WORDS})\b"
    r"(?:\s+(?:hosted|registry-bound|verify|hand-owned|unowned|registered|"
    r"justified|separately|e2e))*"
    r"\s+(?:jobs?|bindings?)\b"
)
_COUNT_GATE_RE = re.compile(
    rf"\b(?:\d+|{_COUNT_WORDS})\b(?:\s+registered\s+gates?|\s+gates?\s+run\s+locally)\b"
)
_COUNT_RES = (_COUNT_JOB_RE, _COUNT_GATE_RE)
_COUNT_CONTEXT = (
    "hosted",
    "verify",
    "registry",
    "total",
    "binds",
    "bound",
    "joined",
    "locally",
    "hand-owned",
    "unowned",
)
_NEGATED_HOSTED_RE = re.compile(
    r"local-only[^.;]{0,40}vintage|vintage[^.;]{0,40}local-only|"
    r"not hosted|no hosted|never hosted|non-hosted|without[^.;]{0,24}hosted"
)
_CI_CHECKS_RE = re.compile(r"\bci\b[^.;]{0,30}\bchecks?\b")
_LOCAL_CI_RE = re.compile(r"\blocal\w*\s+ci\b[^.;]{0,30}\bchecks?\b")
_SERIAL_EXPANSION_RE = re.compile(r"pytest\s+scripts/(?=$|[\s`])[^`\n]*")


def _prose_outside_generated_region(text: str) -> str:
    """Return guide text with the generated gate-roster region removed."""
    lines = text.splitlines(keepends=True)
    begins = _line_index(lines, DOCS_TABLE_BEGIN)
    ends = _line_index(lines, DOCS_TABLE_END)
    if len(begins) != 1 or len(ends) != 1 or begins[0] >= ends[0]:
        return text
    return "".join([*lines[: begins[0]], *lines[ends[0] + 1 :]])


def _segments(prose_lower: str) -> list[str]:
    """Return clause-sized segments of normalized lowercase prose."""
    return re.split(r"[.;]", prose_lower)


def _gate_tokens(gate: dict[str, Any]) -> list[str]:
    """Return the identity spellings a guide can use for one gate."""
    tokens = [str(gate.get("id", ""))]
    bindings = gate.get("bindings")
    target = bindings.get("make_target") if isinstance(bindings, dict) else None
    if isinstance(target, str):
        tokens.append(target)
    return [token for token in tokens if token]


def _serial_expansion_violations(prose: str) -> list[str]:
    """Reject whole-directory pytest expansions lacking workers/loadfile."""
    violations = []
    for match in _SERIAL_EXPANSION_RE.finditer(prose):
        invocation = match.group(0).strip()
        has_workers = re.search(r"(?:^|\s)-n\s*(?:auto|[1-9]\d*)\b", invocation)
        if not has_workers or "--dist loadfile" not in invocation:
            violations.append(
                f"serial scripts-suite expansion without workers/loadfile: {invocation!r}"
            )
    return violations


def _prose_total_violations(segments: list[str]) -> list[str]:
    """Reject stated hosted/verify/local job or gate totals in prose."""
    violations = []
    for segment in segments:
        if not any(context in segment for context in _COUNT_CONTEXT):
            continue
        for count_re in _COUNT_RES:
            for match in count_re.finditer(segment):
                violations.append(f"prose job/gate total: {match.group(0)!r}")
    return violations


def _vintage_claims(segment: str, following: str, tokens: list[str]) -> list[str]:
    """Reject hosted or unqualified-CI-run claims for a gate with no hosted context."""
    has_vintage = any(token in segment for token in tokens)
    if not has_vintage or _NEGATED_HOSTED_RE.search(segment):
        return []
    violations = []
    if "hosted" in segment:
        violations.append(f"hosted vintage claim: {segment.strip()[:160]!r}")
    if _CI_CHECKS_RE.search(segment) and not _LOCAL_CI_RE.search(segment):
        violations.append(f"hosted vintage claim: {segment.strip()[:160]!r}")
    if _CI_CHECKS_RE.search(following) and not _LOCAL_CI_RE.search(following):
        violations.append(f"hosted vintage claim: {(segment + ';' + following).strip()[:160]!r}")
    return violations


def _backticked_claims(segment: str, non_hosted: list[dict[str, Any]]) -> list[str]:
    """Reject hosted claims naming a backticked non-hosted gate."""
    if "hosted" not in segment or _NEGATED_HOSTED_RE.search(segment):
        return []
    for gate in non_hosted:
        for token in _gate_tokens(gate):
            if f"`{token}`" in segment:
                return [f"hosted claim for non-hosted gate {token!r}"]
    return []


def _hosted_claim_violations(segments: list[str], gates: list[dict[str, Any]]) -> list[str]:
    """Reject hosted claims for gates whose registry contexts omit hosted."""
    non_hosted = [gate for gate in gates if "hosted" not in gate.get("required_contexts", [])]
    vintage_tokens = [
        token
        for gate in non_hosted
        if "vintage" in str(gate.get("id", "")).split("-")
        for token in [*_gate_tokens(gate), "vintage"]
    ]
    violations = []
    for index, segment in enumerate(segments):
        following = segments[index + 1] if index + 1 < len(segments) else ""
        violations += _vintage_claims(segment, following, vintage_tokens)
        violations += _backticked_claims(segment, non_hosted)
    return violations


def _guide_prose_violations(text: str, gates: list[dict[str, Any]]) -> list[str]:
    """
    Return registry-disprovable claims in hand-owned guide prose.

    The generated roster region is excluded: its rows are projected
    from the registry by ``expected_docs_text`` and already agree with
    membership by construction.
    """
    prose = _prose_outside_generated_region(text)
    segments = _segments(" ".join(prose.split()).lower())
    return [
        *_serial_expansion_violations(prose),
        *_prose_total_violations(segments),
        *_hosted_claim_violations(segments, gates),
    ]


def sync_docs_table(
    path: Path = DEFAULT_DOCS, registry_path: Path = DEFAULT_REGISTRY
) -> tuple[bool, str]:
    """Compute the generated docs table and return ``(drift, expected_text)``."""
    try:
        current = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise GeneratorError(f"cannot read docs table file {path}") from None
    except OSError as exc:
        raise GeneratorError(f"cannot read docs table file {path}: {exc}") from None
    gates = _parse_registry(registry_path)
    expected = expected_docs_text(current, gates)
    return current != expected, expected
