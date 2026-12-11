#!/usr/bin/env python3
"""
Private sibling: the verify publish-step projection for ``sync_ci_gate_jobs``.

Publish-only gates render as steps in ``verify.yml`` from registry ``publish``
metadata (order, label, optional command prefix, condition, job placement);
hosted publish gates run as hosted jobs.  ``publish.yml`` is allowlist-only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from _sync_ci_gate_catalog import (
    NON_PUBLICATION_MAKE_TARGETS,
    PUBLICATION_ALLOWLIST,
    publish_markers,
)
from _sync_ci_gate_core import (
    DEFAULT_PUBLISH_WORKFLOW,
    DEFAULT_REGISTRY,
    DEFAULT_VERIFY_WORKFLOW,
    GeneratorError,
    _job_steps,
    _line_index,
    _parse_registry,
    _parse_workflow,
    _replace_marked_region,
    _top_level_job_headers,
)


def _publish_job(gate: dict[str, Any]) -> str:
    """Return the workflow job a publish gate's generated step belongs to."""
    job = gate["publish"].get("job", "test")
    if not isinstance(job, str):
        raise GeneratorError(f"publish gate {gate['id']!r} has a non-string publish job")
    return job


def _publish_entries(gates: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """
    Validate and return the publish-context gates in registry-declared order.

    Each entry pairs the gate with its Make target.  A publish-context gate
    without registry-owned ``publish`` metadata, or without a Make target,
    fails closed: the generated workflow cannot silently drift from the
    registry, and generation refuses to project a gate it cannot render.
    """
    publish_gates = [gate for gate in gates if "publish" in gate["required_contexts"]]
    entries: list[tuple[dict[str, Any], str]] = []
    for gate in publish_gates:
        metadata = gate.get("publish")
        if not isinstance(metadata, dict):
            raise GeneratorError(f"publish gate {gate['id']!r} has no publish metadata")
        order = metadata.get("order")
        if not isinstance(order, int) or isinstance(order, bool):
            raise GeneratorError(f"publish gate {gate['id']!r} has no publish metadata order")
        make_target = gate["bindings"].get("make_target")
        if not isinstance(make_target, str):
            raise GeneratorError(f"publish gate {gate['id']!r} has no Make target")
        entries.append((gate, make_target))
    return sorted(entries, key=lambda entry: entry[0]["publish"]["order"])


def _publish_jobs(gates: list[dict[str, Any]]) -> list[str]:
    """Return the publish jobs in the order their first gate appears."""
    return list(dict.fromkeys(_publish_job(gate) for gate, _target in _publish_entries(gates)))


def _publish_entries_for_job(
    gates: list[dict[str, Any]], job: str
) -> list[tuple[dict[str, Any], str]]:
    """Return the publish gates whose generated step belongs to *job*."""
    return [entry for entry in _publish_entries(gates) if _publish_job(entry[0]) == job]


def _verify_entries(gates: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """
    Return publish-context gates that run as steps in ``verify.yml``.

    A publish-context gate that also declares the hosted context already runs
    as a hosted job in the same workflow, so only publish-only gates project
    as steps; rendering both would run the gate twice in one verification.
    """
    return [
        entry for entry in _publish_entries(gates) if "hosted" not in entry[0]["required_contexts"]
    ]


def _verify_jobs(gates: list[dict[str, Any]]) -> list[str]:
    """Return the verify jobs in the order their first publish-only gate appears."""
    return list(dict.fromkeys(_publish_job(gate) for gate, _target in _verify_entries(gates)))


def _verify_entries_for_job(
    gates: list[dict[str, Any]], job: str
) -> list[tuple[dict[str, Any], str]]:
    """Return the publish-only gates whose generated step belongs to *job*."""
    return [entry for entry in _verify_entries(gates) if _publish_job(entry[0]) == job]


def _publish_condition(gate: dict[str, Any]) -> str | None:
    """Return one gate's registry-owned step condition, if it declares one."""
    condition = gate["publish"].get("condition")
    if condition is None:
        return None
    if not isinstance(condition, str) or not condition.strip():
        raise GeneratorError(f"publish gate {gate['id']!r} has an invalid condition")
    return condition


def _publish_step_name(gate: dict[str, Any]) -> str:
    """Return one gate's registry-owned publish step label."""
    name = gate["publish"]["step_name"]
    if not isinstance(name, str):
        raise GeneratorError(f"publish gate {gate['id']!r} has a non-string step name")
    return name


def _publish_run_lines(gate: dict[str, Any], make_target: str) -> tuple[str, ...]:
    """Return the shell lines of one publish gate step."""
    command = f"make {make_target}"
    command_prefix = gate["publish"].get("command_prefix")
    if command_prefix is not None:
        command = f"{command_prefix} {command}"
    return (command,)


def _publish_expected_run(gate: dict[str, Any], make_target: str) -> str:
    """Return the exact YAML-parsed ``run`` value of one publish gate step."""
    return "".join(f"{line}\n" for line in _publish_run_lines(gate, make_target))


def _render_publish_steps(gates: list[dict[str, Any]], job: str) -> list[str]:
    """Render the owned publish-only gate-step lines for *job* in declared order."""
    rendered: list[str] = []
    for index, (gate, make_target) in enumerate(_verify_entries_for_job(gates, job)):
        if index:
            rendered.append("\n")
        rendered.append(f"      - name: {_publish_step_name(gate)}\n")
        condition = _publish_condition(gate)
        if condition is not None:
            rendered.append(f"        if: {condition}\n")
        rendered.append("        run: |\n")
        for line in _publish_run_lines(gate, make_target):
            rendered.append(f"          {line}\n")
    return rendered


def _publish_job_steps_span(
    lines: list[str], job: str, label: str = "verify.yml"
) -> tuple[int, int]:
    """Return the ``steps:`` line index and job end of one top-level job."""
    headers = _top_level_job_headers(lines, label)
    starts = [index for index, job_id in headers if job_id == job]
    if len(starts) != 1:
        raise GeneratorError(f"{label}: expected exactly one top-level {job} job")
    start = starts[0]
    end = next((index for index, _ in headers if index > start), len(lines))
    steps_lines = [
        index for index in range(start + 1, end) if lines[index].rstrip("\n") == "    steps:"
    ]
    if len(steps_lines) != 1:
        raise GeneratorError(f"{label}: {job} job must declare exactly one steps list")
    return steps_lines[0], end


def _publish_step_entries(
    lines: list[str], steps_line: int, span_end: int
) -> list[tuple[int, int]]:
    """Return the ``(start, end)`` line slices of every job step entry."""
    starts = [
        index for index in range(steps_line + 1, span_end) if lines[index].startswith("      - ")
    ]
    entries: list[tuple[int, int]] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else span_end
        entries.append((start, end))
    return entries


def _publish_entry_content_end(lines: list[str], start: int, end: int) -> int:
    """Return the slice end excluding trailing blank lines."""
    content_end = end
    while content_end > start and not lines[content_end - 1].strip():
        content_end -= 1
    return content_end


def _match_publish_entries(
    lines: list[str],
    entries: list[tuple[int, int]],
    publish_entries: list[tuple[dict[str, Any], str]],
    label: str = "verify.yml",
) -> dict[str, tuple[int, int]]:
    """Locate registry-owned step entries by their exact registry step-name line."""
    located: dict[str, tuple[int, int]] = {}
    for gate, _make_target in publish_entries:
        name = _publish_step_name(gate)
        needle = f"      - name: {name}\n"
        matches = [entry for entry in entries if needle in "".join(lines[entry[0] : entry[1]])]
        if len(matches) > 1:
            raise GeneratorError(f"{label}: duplicate gate step named {name!r}")
        if matches:
            located[gate["id"]] = matches[0]
    return located


def _publish_marker_bounds(
    lines: list[str], gates: list[dict[str, Any]], job: str, label: str = "verify.yml"
) -> tuple[int, int, int, int]:
    """Return the validated marker bounds and the enclosing job span."""
    begin_marker, end_marker = publish_markers(job)
    begins = _line_index(lines, begin_marker)
    ends = _line_index(lines, end_marker)
    if len(begins) != 1 or len(ends) != 1:
        if job == "test":
            raise GeneratorError(f"{label}: generated marker pair is incomplete or duplicated")
        raise GeneratorError(
            f"{label}: generated marker pair for job {job!r} is incomplete or duplicated"
        )
    begin, end = begins[0], ends[0]
    if begin >= end:
        raise GeneratorError(f"{label}: generated marker order for job {job!r} is invalid")
    steps_line, span_end = _publish_job_steps_span(lines, job, label)
    if not steps_line < begin < end < span_end:
        raise GeneratorError(
            f"{label}: generated markers for job {job!r} are outside the {job} job's steps"
        )
    return begin, end, steps_line, span_end


def _validate_publish_markers(
    lines: list[str], gates: list[dict[str, Any]], job: str, label: str = "verify.yml"
) -> None:
    """
    Prove one job's marker pair owns exactly its registry-owned gate steps.

    Line matching alone is insufficient: a marker pair moved into another job,
    or stretched over a sibling step, must not authorize rewriting those bytes.
    The pre-edit region may be a subsequence of the registry's publish steps, so
    a registry-only addition projects from its row alone; a step that is not a
    registry gate (a removed gate's leftover step included) still fails closed
    through the exact inside-region comparison.
    """
    begin, end, steps_line, span_end = _publish_marker_bounds(lines, gates, job, label)
    if not lines[begin + 1].startswith("      - "):
        raise GeneratorError(f"{label}: begin marker for job {job!r} is not adjacent to a step")
    publish_entries = _verify_entries_for_job(gates, job)
    if not publish_entries:
        raise GeneratorError(f"{label}: job {job!r} has a generated region but no gates")
    entries = _publish_step_entries(lines, steps_line, span_end)
    located = _match_publish_entries(lines, entries, publish_entries, label)
    located_entries = [entry for entry in publish_entries if entry[0]["id"] in located]
    if not located_entries:
        raise GeneratorError(
            f"{label}: generated region for job {job!r} holds no registry-owned gate step"
        )
    starts = [located[gate["id"]][0] for gate, _make_target in located_entries]
    if begin + 1 != starts[0]:
        raise GeneratorError(
            f"{label}: begin marker for job {job!r} is not adjacent to the first gate step"
        )
    last_start, last_end = located[located_entries[-1][0]["id"]]
    if not last_start < end < last_end:
        raise GeneratorError(
            f"{label}: end marker for job {job!r} is not at the gate-step region boundary"
        )
    inside = [start for start, _ in entries if begin < start < end]
    if inside != starts:
        raise GeneratorError(f"{label}: marker region for job {job!r} contains non-gate steps")
    if any("GENERATED:" in line for line in lines[begin + 1 : end]):
        raise GeneratorError(f"{label}: generated region for job {job!r} contains nested markers")
    # A comment line does not end the last step's YAML mapping: step-level
    # content after the end marker still attaches to the final gate step, so
    # it must fail closed instead of riding along unchecked.
    trailing = lines[end + 1 : last_end]
    if any(
        line.strip() and not line.lstrip().startswith("#") and len(line) - len(line.lstrip(" ")) > 6
        for line in trailing
    ):
        raise GeneratorError(
            f"{label}: content after the end marker belongs to the last gate step in {job!r}"
        )


def _bootstrap_publish_markers(
    lines: list[str], gates: list[dict[str, Any]], job: str, label: str = "verify.yml"
) -> list[str]:
    """Wrap the existing registry-owned gate steps for *job* in a marker pair."""
    publish_entries = _verify_entries_for_job(gates, job)
    if not publish_entries:
        raise GeneratorError(f"{label}: job {job!r} has no registry-owned gate steps")
    steps_line, span_end = _publish_job_steps_span(lines, job, label)
    entries = _publish_step_entries(lines, steps_line, span_end)
    located = _match_publish_entries(lines, entries, publish_entries, label)
    if not located:
        raise GeneratorError(f"{label}: no registry-owned gate steps were found in job {job!r}")
    order = [gate["id"] for gate, _make_target in publish_entries if gate["id"] in located]
    entry_index = {entry: index for index, entry in enumerate(entries)}
    indices = [entry_index[located[gate_id]] for gate_id in order]
    if indices != list(range(indices[0], indices[0] + len(indices))):
        raise GeneratorError(
            f"{label}: registry-owned gate steps in job {job!r} are not one contiguous region"
        )
    region_start = located[order[0]][0]
    region_end = _publish_entry_content_end(lines, *located[order[-1]])
    begin_marker, end_marker = publish_markers(job)
    replacement = [begin_marker + "\n", *_render_publish_steps(gates, job), end_marker + "\n"]
    return lines[:region_start] + replacement + lines[region_end:]


def _collect_publish_occurrences(
    jobs: dict[str, Any], step_names: set[str]
) -> dict[str, list[tuple[str, int]]]:
    """Return every registry-named step occurrence, keyed by step name."""
    occurrences: dict[str, list[tuple[str, int]]] = {name: [] for name in step_names}
    for job_id, job_value in jobs.items():
        if not isinstance(job_value, dict):
            continue
        job_steps = job_value.get("steps", [])
        if not isinstance(job_steps, list):
            continue
        for index, step in enumerate(job_steps):
            if isinstance(step, dict) and step.get("name") in step_names:
                occurrences[step["name"]].append((job_id, index))
    return occurrences


def _validate_publish_steps(
    jobs: dict[str, Any],
    occurrences: dict[str, list[tuple[str, int]]],
    publish_entries: list[tuple[dict[str, Any], str]],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> list[tuple[str, int, str]]:
    """Validate every registry-owned step and return its ``(job, index, gate_id)`` rows."""
    located: list[tuple[str, int, str]] = []
    for gate, make_target in publish_entries:
        step_name = _publish_step_name(gate)
        matches = occurrences[step_name]
        if len(matches) > 1:
            raise GeneratorError(f"{label}: duplicate gate step named {step_name!r}")
        if not matches:
            if strict:
                raise GeneratorError(f"{label}: gate step named {step_name!r} is missing")
            continue
        job_id, index = matches[0]
        expected_job = _publish_job(gate)
        if job_id != expected_job:
            raise GeneratorError(
                f"{label}: gate step {step_name!r} is in job {job_id!r}, expected {expected_job!r}"
            )
        job = jobs.get(job_id)
        if not isinstance(job, dict):
            raise GeneratorError(f"{label}: jobs.{job_id} must be a mapping")
        steps = _job_steps(job, job_id)
        run = steps[index].get("run")
        if not isinstance(run, str):
            raise GeneratorError(f"{label}: gate step {step_name!r} has no run block")
        if strict and run != _publish_expected_run(gate, make_target):
            raise GeneratorError(f"{label}: gate step {step_name!r} run drifted")
        if strict and steps[index].get("if") != _publish_condition(gate):
            raise GeneratorError(f"{label}: gate step {step_name!r} condition drifted")
        located.append((job_id, index, gate["id"]))
    for job in dict.fromkeys(_publish_job(gate) for gate, _target in publish_entries):
        indices = [index for job_id, index, _gate_id in located if job_id == job]
        if indices != sorted(indices):
            raise GeneratorError(f"{label}: registry-owned gate steps in {job!r} are out of order")
    return located


def _starts_comment(result: list[str]) -> bool:
    """Return True when a ``#`` after *result* begins a comment word."""
    if not result:
        return True
    previous = result[-1]
    return previous.isspace() or previous in ";|&()"


def _mask_comment(text: str, index: int, result: list[str]) -> int:
    """Mask a comment through its terminating newline; return the next index."""
    while index < len(text):
        char = text[index]
        if char in "\r\n":
            result.append(char)
            return index + 1
        result.append(" ")
        index += 1
    return index


def _mask_single_quoted(text: str, index: int, result: list[str]) -> int:
    """Mask a single-quoted literal; return the index after its closing quote."""
    while index < len(text):
        char = text[index]
        if char == "'":
            result.append(char)
            return index + 1
        result.append(char if char in "\r\n" else " ")
        index += 1
    return index


def _consume_double_quoted(text: str, index: int, result: list[str]) -> int:
    """Keep double-quoted text and remove its continuations; return past the quote."""
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            following = text[index + 1]
            if following in "\r\n":
                index += 1
                if following == "\r" and index + 1 < len(text) and text[index + 1] == "\n":
                    index += 2
                else:
                    index += 1
                continue
            result.append(char)
            result.append(following)
            index += 2
            continue
        result.append(char)
        index += 1
        if char == '"':
            return index
    return index


def _consume_backslashes(text: str, index: int, result: list[str]) -> int:
    """Consume one backslash run with Bash's continuation and escape rules."""
    count = 1
    while index + count < len(text) and text[index + count] == "\\":
        count += 1
    if index + count < len(text) and text[index + count] in "\r\n":
        if count % 2 == 1:
            if count > 1:
                result.append("\\" * (count - 1))
            index += count
            if index < len(text) and text[index] == "\r":
                index += 1
            if index < len(text) and text[index] == "\n":
                index += 1
            return index
        result.append("\\" * count)
        return index + count
    result.append("\\" * count)
    index += count
    if count % 2 == 1 and index < len(text) and text[index] in "'\"":
        # An odd run leaves the last backslash escaping the quote.
        result.append(text[index])
        index += 1
    elif count % 2 == 1 and index < len(text) and text[index].isspace():
        # An escaped space stays inside the word, so a following '#' cannot
        # begin a comment.  The sentinel keeps that boundary without a space.
        result.append("\x00")
        index += 1
    return index


def _consume_plain(text: str, index: int, result: list[str]) -> int:
    """Consume unquoted text up to the next quote or comment; return that index."""
    while index < len(text):
        char = text[index]
        if char in "\r\n":
            result.append(char)
            index += 1
            continue
        if char == "\\":
            index = _consume_backslashes(text, index, result)
            continue
        if char in "'\"":
            return index
        if char == "#" and _starts_comment(result):
            return index
        result.append(char)
        index += 1
    return index


def _executable_text(text: str) -> str:
    """
    Return *text* normalized to Bash's executable text.

    Comments and single-quoted literals are blanked, active backslash-newline
    pairs are removed where Bash removes them, and double-quoted text is kept
    because it can carry command substitution.  Bash ends a comment at the
    newline even when the comment's last character is a backslash; inside a
    single-quoted string every character is literal.  Here-documents and
    ANSI-C ``$'...'`` quoting are outside this conservative text check.
    """
    result: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "'":
            result.append(" ")
            index = _mask_single_quoted(text, index + 1, result)
        elif char == '"':
            result.append(char)
            index = _consume_double_quoted(text, index + 1, result)
        elif char == "#" and _starts_comment(result):
            index = _mask_comment(text, index, result)
        else:
            index = _consume_plain(text, index, result)
    return "".join(result)


def _invocation_pattern(target: str) -> str:
    """Return a pattern matching a direct Make invocation of *target*."""
    return rf"\bmake\b[^\n;|&]*\b{re.escape(target)}\b"


def _collect_publish_invocations(
    jobs: dict[str, Any], targets: Iterable[str]
) -> dict[str, list[tuple[str, int, str]]]:
    """Return every step that directly invokes one of *targets*."""
    invocations: dict[str, list[tuple[str, int, str]]] = {target: [] for target in targets}
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        steps = job.get("steps", [])
        if not isinstance(steps, list):
            continue
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            run = step.get("run")
            if not isinstance(run, str):
                continue
            normalized = _executable_text(run)
            for target in targets:
                if re.search(_invocation_pattern(target), normalized):
                    invocations[target].append((job_id, index, str(step.get("name"))))
    return invocations


def _validate_verify_invocations(jobs: dict[str, Any], gates: list[dict[str, Any]]) -> None:
    """Require one invocation of each publish-only gate, in its generated step."""
    verify_entries = _verify_entries(gates)
    verify_targets = {target for _gate, target in verify_entries}
    invocations = _collect_publish_invocations(jobs, verify_targets)
    for gate, target in verify_entries:
        expected_job = _publish_job(gate)
        expected_name = _publish_step_name(gate)
        matches = invocations[target]
        if len(matches) != 1:
            raise GeneratorError(
                f"verify.yml: make {target} must run exactly once, found {len(matches)}"
            )
        job_id, _index, name = matches[0]
        if job_id != expected_job or name != expected_name:
            raise GeneratorError(
                f"verify.yml: make {target} runs outside its generated step in {expected_job!r}"
            )


def _validate_verify_gate_invocations(jobs: dict[str, Any], gates: list[dict[str, Any]]) -> None:
    """Require each hosted/publish gate to run exactly once in verify.yml."""
    targets = sorted(
        {
            gate["bindings"]["make_target"]
            for gate in gates
            if isinstance(gate.get("bindings"), dict)
            and isinstance(gate["bindings"].get("make_target"), str)
        }
    )
    invocations = _collect_publish_invocations(jobs, targets)
    for gate in gates:
        bindings = gate.get("bindings")
        if not isinstance(bindings, dict) or not isinstance(bindings.get("make_target"), str):
            continue
        target = bindings["make_target"]
        contexts = gate["required_contexts"]
        expected = 1 if ("hosted" in contexts or "publish" in contexts) else 0
        found = len(invocations.get(target, []))
        if found == expected:
            continue
        if expected == 0:
            raise GeneratorError(
                f"verify.yml: make {target} is not a hosted or publish gate but runs in verify.yml"
            )
        raise GeneratorError(f"verify.yml: make {target} must run exactly once, found {found}")


def _validate_publication_payloads(jobs: dict[str, Any]) -> None:
    """Reject verification entrypoints hidden inside publication step payloads."""
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        steps = job.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict) or not isinstance(step.get("run"), str):
                continue
            matched = re.search(
                r"scripts/(test_integration|test_e2e)\.sh", _executable_text(step["run"])
            )
            if matched:
                raise GeneratorError(
                    f"publish.yml: scripts/{matched.group(1)}.sh in job {job_id!r} "
                    f"step {step.get('name')!r} is not in the publication allowlist; "
                    "verification gates run in verify.yml"
                )


def _validate_publication_workflow(jobs: dict[str, Any], gates: list[dict[str, Any]]) -> None:
    """
    Prove ``publish.yml`` carries publication steps only.

    Exact allowlist sets, a real ``verify.yml`` call, no verification invocation.
    """
    expected_jobs = frozenset(PUBLICATION_ALLOWLIST)
    actual_jobs = frozenset(jobs)
    if actual_jobs != expected_jobs:
        raise GeneratorError(
            "publish.yml: unsupported publication job set: "
            f"expected {sorted(expected_jobs)!r}, got {sorted(actual_jobs)!r}"
        )
    for job_id, expected_steps in PUBLICATION_ALLOWLIST.items():
        job = jobs.get(job_id)
        if not isinstance(job, dict):
            raise GeneratorError(f"publish.yml: jobs.{job_id} must be a mapping")
        if not expected_steps:
            if job.get("uses") != "./.github/workflows/verify.yml":
                raise GeneratorError(
                    f"publish.yml: jobs.{job_id} must call ./.github/workflows/verify.yml"
                )
            if "steps" in job:
                raise GeneratorError(f"publish.yml: jobs.{job_id} steps are not allowlisted")
            continue
        if "uses" in job:
            raise GeneratorError(f"publish.yml: jobs.{job_id} calls a workflow but allows steps")
        steps = _job_steps(job, job_id)
        names = tuple(step.get("name") for step in steps)
        if names != expected_steps:
            raise GeneratorError(
                f"publish.yml: jobs.{job_id} steps are not the publication allowlist: "
                f"expected {list(expected_steps)!r}, got {list(names)!r}"
            )
    targets = sorted(
        {
            gate["bindings"]["make_target"]
            for gate in gates
            if isinstance(gate.get("bindings"), dict)
            and isinstance(gate["bindings"].get("make_target"), str)
        }
        | NON_PUBLICATION_MAKE_TARGETS
    )
    invocations = _collect_publish_invocations(jobs, targets)
    for target, matches in invocations.items():
        if matches:
            job_id, _index, name = matches[0]
            raise GeneratorError(
                f"publish.yml: make {target} in job {job_id!r} step {name!r} is not in "
                "the publication allowlist; verification gates run in verify.yml"
            )
    _validate_publication_payloads(jobs)


def _validate_publish_projection(
    text: str,
    gates: list[dict[str, Any]],
    *,
    strict: bool,
    label: str = "verify.yml",
) -> None:
    """
    Validate the publish-only gate-step projection across every verify job.

    ``strict=True`` (post-generation) requires every registry-owned step, its
    exact job, its exact order within that job, and its exact registry-derived
    run value and condition.  ``strict=False`` (pre-edit) locates the steps by
    their registry-owned names so a stale owned run value can be projected by
    ``--write``, exactly like the hosted region.
    """
    workflow = _parse_workflow(text, label)
    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict):
        raise GeneratorError(f"{label}: jobs must be a mapping")
    verify_entries = _verify_entries(gates)
    step_names = {_publish_step_name(gate) for gate, _make_target in verify_entries}
    occurrences = _collect_publish_occurrences(jobs, step_names)
    _validate_publish_steps(jobs, occurrences, verify_entries, strict=strict, label=label)
    if strict:
        _validate_verify_invocations(jobs, gates)
        _validate_verify_gate_invocations(jobs, gates)


def _orphaned_publish_jobs(lines: list[str], gates: list[dict[str, Any]]) -> list[str]:
    """Return generated publish regions whose job no longer owns a gate."""
    active = set(_verify_jobs(gates))
    orphaned: list[str] = []
    markers = (
        "# BEGIN GENERATED: publish-gate-steps",
        "# END GENERATED: publish-gate-steps",
    )
    prefixes = (
        "# BEGIN GENERATED: publish-gate-steps-",
        "# END GENERATED: publish-gate-steps-",
    )
    for line in lines:
        stripped = line.strip()
        if stripped in markers and "test" not in active and "test" not in orphaned:
            orphaned.append("test")
            continue
        for prefix in prefixes:
            if stripped.startswith(prefix):
                job = stripped.removeprefix(prefix)
                if job not in active and job not in orphaned:
                    orphaned.append(job)
                break
    return orphaned


def expected_publish_workflow_text(text: str, gates: list[dict[str, Any]]) -> str:
    """
    Validate the publication workflow and return its text unchanged.

    ``publish.yml`` has no generated region: the projection is the
    publication allowlist, so a valid file is already current and an invalid
    one fails closed instead of being rewritten.
    """
    workflow = _parse_workflow(text, "publish.yml")
    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict):
        raise GeneratorError("publish.yml: jobs must be a mapping")
    _validate_publication_workflow(jobs, gates)
    return text


def expected_verify_publish_workflow_text(text: str, gates: list[dict[str, Any]]) -> str:
    """Return verify workflow text with every owned gate-step region projected."""
    _validate_publish_projection(text, gates, strict=False)
    lines = text.splitlines(keepends=True)
    for job in _orphaned_publish_jobs(lines, gates):
        raise GeneratorError(f"verify.yml: generated region for job {job!r} has no registry gate")
    for job in _verify_jobs(gates):
        begin_marker, end_marker = publish_markers(job)
        has_begin = bool(_line_index(lines, begin_marker))
        has_end = bool(_line_index(lines, end_marker))
        if has_begin or has_end:
            if not (has_begin and has_end):
                if job == "test":
                    raise GeneratorError(
                        "verify.yml: generated marker pair is incomplete or duplicated"
                    )
                raise GeneratorError(
                    f"verify.yml: generated marker pair for job {job!r} is incomplete"
                )
            _validate_publish_markers(lines, gates, job)
            lines = _replace_marked_region(
                lines,
                begin_marker,
                end_marker,
                _render_publish_steps(gates, job),
                f"publish gate-step region ({job})",
            )
        else:
            lines = _bootstrap_publish_markers(lines, gates, job)
    result = "".join(lines)
    _validate_publish_projection(result, gates, strict=True)
    for job in _verify_jobs(gates):
        _validate_publish_markers(result.splitlines(keepends=True), gates, job)
    return result


def sync_publish_workflow(
    path: Path = DEFAULT_PUBLISH_WORKFLOW, registry_path: Path = DEFAULT_REGISTRY
) -> tuple[bool, str]:
    """Validate the publication workflow and return ``(drift, expected_text)``."""
    try:
        current = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GeneratorError(f"cannot read workflow {path}: {exc}") from None
    gates = _parse_registry(registry_path)
    expected = expected_publish_workflow_text(current, gates)
    return current != expected, expected


def sync_verify_publish_workflow(
    path: Path = DEFAULT_VERIFY_WORKFLOW, registry_path: Path = DEFAULT_REGISTRY
) -> tuple[bool, str]:
    """Compute expected verify publish-step regions and return ``(drift, text)``."""
    try:
        current = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GeneratorError(f"cannot read workflow {path}: {exc}") from None
    gates = _parse_registry(registry_path)
    expected = expected_verify_publish_workflow_text(current, gates)
    return current != expected, expected
