from __future__ import annotations

import time
from pathlib import Path

from leanc.backends.lean.second_kernel import LoadedModules
from leanc.backends.lean.steps import LEAN_HEAP_MB, GateAbort, StepRunner, run_relative
from leanc.backends.lean.theorems import TheoremResult

VACUITY_STEP = "hypotheses-evidence"
VACUITY_FILE = "LeancVacuity.lean"
VACUITY_BUDGET_S = 60.0
CONTRADICTORY = "contradictory"
NOT_EXAMINED = "not examined"
SPEC = 0

PROBE = """\

def LeancVacuity.finding (statement : Lean.Name) : Lean.MetaM String := do
  let env ← Lean.getEnv
  let ofSpec := fun name => env.getModuleIdxFor? name == env.getModuleIdxFor? statement
    && !Lean.Meta.isMatcherCore env name
  let expanded ← Lean.Meta.deltaExpand (Lean.mkConst statement) ofSpec
  Lean.Meta.forallTelescope expanded fun _ conclusion => do
    if conclusion.isConstOf ``False then return "not examined: its conclusion is False"
    let goal ← Lean.Meta.mkFreshExprMVar (Lean.mkConst ``False)
    try
      discard <| Lean.Elab.runTactic goal.mvarId! (← `(tactic| grind))
      return "contradictory"
    catch _ => return "no contradiction found"

"""


def vacuity_source(spec_module: str, statements: list[str]) -> str:
    probes = [f'run_meta IO.println s!"{name} {{← LeancVacuity.finding "{name}".toName}}"\n' for name in statements]
    return f"import Lean\nimport {spec_module}\n{PROBE}{''.join(probes)}"


def _findings(runner: StepRunner, work: Path, modules: LoadedModules, statements: list[str]) -> dict[str, str]:
    spec_out = modules.dirs[SPEC]
    work.mkdir()
    (work / VACUITY_FILE).write_text(vacuity_source(modules.names[SPEC], statements), encoding="utf-8")
    runner.deadline = min(runner.deadline, time.monotonic() + VACUITY_BUDGET_S)
    try:
        proc, raw = runner.run(
            VACUITY_STEP,
            [runner.tc.lean, f"--memory={LEAN_HEAP_MB}", VACUITY_FILE],
            cwd=work,
            lean_path=[spec_out],
            ro=[work, spec_out],
            rw=[],
        )
    except GateAbort as abort:
        return dict.fromkeys(statements, f"{NOT_EXAMINED}: {abort.summary}")
    answers = dict(line.partition(" ")[::2] for line in proc.stdout.splitlines())
    unanswered = f"{NOT_EXAMINED}: Lean gave no answer, see {run_relative(runner.ctx, raw)}"
    return {name: answers.get(name, unanswered) for name in statements}


def examine_hypotheses(
    runner: StepRunner, work: Path, modules: LoadedModules, theorems: list[TheoremResult]
) -> None:
    findings = _findings(runner, work, modules, list(dict.fromkeys(theorem.statement for theorem in theorems)))
    for theorem in theorems:
        theorem.hypotheses = findings[theorem.statement]


def contradictory_names(theorems: list[TheoremResult]) -> list[str]:
    return [theorem.name for theorem in theorems if theorem.hypotheses == CONTRADICTORY]


def hypotheses_scope(theorems: list[TheoremResult]) -> str:
    found = ", ".join(contradictory_names(theorems)) or "none found, which is no evidence that the hypotheses can hold"
    unexamined = ", ".join(theorem.name for theorem in theorems if theorem.hypotheses.startswith(NOT_EXAMINED))
    return (
        "theorems whose hypotheses contradict each other, so that a proof says nothing (searched with Lean's grind): "
        f"{found}{f'; {NOT_EXAMINED}: {unexamined}' if unexamined else ''}"
    )
