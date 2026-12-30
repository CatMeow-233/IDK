from __future__ import annotations

from collections.abc import Collection, Mapping

from leanc.backends.cbmc.execution import TOOL
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.foundation.models import Diagnostic, Location
from leanc.lang.clang_ast import PLACE_KEY
from leanc.rules.loop_callees import functions_main_may_run

__all__ = ["TARGET_ENTERED_DETAIL", "TARGET_NEVER_ENTERED_RULE_ID", "read_the_calls", "record_the_target"]

ENTRY_POINT = "main"
TARGET_ENTERED_DETAIL = "target_entered"
TARGET_NEVER_ENTERED_RULE_ID = "target-never-entered"
NEVER_ENTERED = (
    "no execution of the harness {harness} enters {target}(), the function under verification, so nothing was verified about it (of the editable "
    "functions, the harness reaches {reached}); {remedy}call {target}() in the harness with inputs that its assumptions allow, or name the "
    "function that it calls as target.function"
)
REPAIR_THE_CODE_IN_FRONT = "correct {reached} if a wrong result or a missing call there keeps {target}() from being entered; else "


def _refuse(gate: CbmcGate, reached: Collection[str]) -> None:
    harness, target = gate.ctx.spec.verification.harness, gate.ctx.spec.target.function
    names = ", ".join(sorted(reached)) or "none"
    remedy = REPAIR_THE_CODE_IN_FRONT.format(reached=names, target=target) if reached else ""
    reason = NEVER_ENTERED.format(harness=harness, target=target, reached=names, remedy=remedy)
    gate.details[TARGET_ENTERED_DETAIL] = False
    gate.gap_reasons.append(reason)
    if not reached:
        gate.record_unit_problem(harness, reason)
    location = Location(file=harness, function=ENTRY_POINT)
    gate.diagnostics.append(Diagnostic(tool=TOOL, rule_id=TARGET_NEVER_ENTERED_RULE_ID, severity="error", message=reason, location=location))


def read_the_calls(gate: CbmcGate) -> None:
    if gate.inputs is None or gate.inputs.trees is None:
        return
    *editable, harness = gate.inputs.trees
    may_run = functions_main_may_run(gate.inputs.trees)
    if ENTRY_POINT in harness.functions and gate.ctx.spec.target.function not in may_run:
        _refuse(gate, {f"{name}()" for name in may_run.intersection(name for unit in editable for name in unit.functions)})


def _files_of_the_target(gate: CbmcGate) -> set[str]:
    target, units = gate.ctx.spec.target.function, () if gate.inputs is None else gate.inputs.trees or ()
    with_a_body = [unit for unit in units if target in unit.functions]
    shared = [unit for unit in with_a_body if target not in unit.static_functions]
    return {unit.functions[target][PLACE_KEY][0] for unit in shared or with_a_body}


def record_the_target(gate: CbmcGate, entered: Mapping[tuple[str, str], bool]) -> None:
    target, files = gate.ctx.spec.target.function, _files_of_the_target(gate)
    is_reached = [reached for (file, name), reached in entered.items() if name == target and file in files]
    if is_reached and not any(is_reached):
        _refuse(gate, {f"{name}()" + f" of {file}" * (name == target) for (file, name), reached in entered.items() if reached})
    else:
        gate.details[TARGET_ENTERED_DETAIL] = any(is_reached) or None
