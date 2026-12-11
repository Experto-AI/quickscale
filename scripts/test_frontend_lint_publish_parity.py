#!/usr/bin/env python3
"""
Parity control for the rendered frontend lint on the publish path.

Verify is the full-coverage gate context, so the tag gate must run the same
rendered lint proof as branch CI.  The registered ``frontend-proof`` gate owns
that proof: this control derives the branch-CI lint script from the hand-written
``make lint-frontend`` target and rejects a generated recipe or verify step
that drops it or the generated-project build check.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAKEFILE = ROOT / "Makefile"
MAKE_INCLUDE = ROOT / "scripts" / "gates.mk"
REGISTRY = ROOT / "scripts" / "gate_registry.json"
VERIFY_WORKFLOW = ROOT / ".github" / "workflows" / "verify.yml"


def _branch_ci_lint_script() -> str:
    """Return the script the hand-written ``make lint-frontend`` target invokes."""
    makefile = MAKEFILE.read_text(encoding="utf-8")
    match = re.search(r"^lint-frontend:\n((?:\t.*\n)+)", makefile, re.MULTILINE)
    assert match is not None, "Makefile lint-frontend must keep a rendered lint recipe"
    scripts = sorted(set(re.findall(r"scripts/[\w./-]+\.sh", match.group(1))))
    assert len(scripts) == 1, "lint-frontend must invoke exactly one rendered lint script"
    return scripts[0]


def _frontend_proof_recipe() -> list[str]:
    """Return the generated ``frontend-proof`` recipe lines without the tab."""
    include = MAKE_INCLUDE.read_text(encoding="utf-8")
    match = re.search(r"^frontend-proof:\n((?:\t.*\n)+)", include, re.MULTILINE)
    assert match is not None, "generated gates.mk must define the frontend-proof target"
    return [line.removeprefix("\t") for line in match.group(1).splitlines()]


def _frontend_proof_gate() -> dict:
    """Return the registry gate that owns the published rendered proof."""
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return next(gate for gate in registry["gates"] if gate["id"] == "frontend-proof")


def test_publish_frontend_proof_runs_the_branch_ci_lint_proof() -> None:
    """The tag gate runs rendered lint before the existing build proof."""
    lint_script = _branch_ci_lint_script()
    recipe = _frontend_proof_recipe()

    assert f"@{lint_script}" in recipe, "publish proof must run the branch CI rendered lint"
    assert "@scripts/frontend_proof.sh" in recipe, "the existing build check must remain"
    assert recipe.index(f"@{lint_script}") < recipe.index("@scripts/frontend_proof.sh")


def test_publish_tag_gate_invokes_the_registered_frontend_proof() -> None:
    """The registered publish-only gate still projects its verify step and target."""
    gate = _frontend_proof_gate()
    step_name = gate["publish"]["step_name"]
    make_target = gate["bindings"]["make_target"]
    workflow = VERIFY_WORKFLOW.read_text(encoding="utf-8")

    assert "publish" in gate["required_contexts"]
    assert f"      - name: {step_name}\n" in workflow
    assert f"          make {make_target}\n" in workflow
