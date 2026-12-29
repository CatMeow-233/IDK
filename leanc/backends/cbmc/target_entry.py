from __future__ import annotations

from collections.abc import Iterable, Mapping

from leanc.backends.cbmc.execution import TOOL
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.loop_callees import functions_main_may_run

__all__ = ["TARGET_ENTERED_DETAIL", "TARGET_NEVER_ENTERED_RULE_ID", "read_the_calls", "record_the_target"]

ENTRY_POINT = "main"
TARGET_ENTERED_DETAIL = "target_entered"
TARGET_NEVER_ENTERED_RULE_ID = "target-never-entered"
NEVER_ENTERED = (
    "no execution of the harness {harness} enters {target}(), the function under verification, so nothing was verified about it (of the editable "
    "functions, the harness reaches {reached}); call {target}() in the harness with inputs that its assumptions allow, or name the function "
    "that it calls as target.function"
)


def _refuse(gate: CbmcGate, reached: Iterable[str]) -> None:
    harness, target = gate.ctx.spec.verification.harness, gate.ctx.spec.target.function
    names = ", ".join(f"{name}()" for name in sorted(reached)) or "none"
    reason = NEVER_ENTERED.format(harness=harness, target=target, reached=names)
    gate.details[TARGET_ENTERED_DETAIL] = False
    gate.gap_reasons.append(reason)
    gate.record_unit_problem(harness, reason)
    location = Location(file=harness, function=ENTRY_POINT)
    gate.diagnostics.append(Diagnostic(tool=TOOL, rule_id=TARGET_NEVER_ENTERED_RULE_ID, severity="error", message=reason, location=location))


def read_the_calls(gate: CbmcGate) -> None:
    if gate.inputs is None or gate.inputs.trees is None:
        return
    *editable, harness = gate.inputs.trees
    may_run = functions_main_may_run(gate.inputs.trees)
    if ENTRY_POINT in harness.functions and gate.ctx.spec.target.function not in may_run:
        _refuse(gate, may_run.intersection(name for unit in editable for name in unit.functions))


def record_the_target(gate: CbmcGate, entered: Mapping[str, bool]) -> None:
    is_entered = entered.get(gate.ctx.spec.target.function)
    if is_entered is False:
        _refuse(gate, (name for name, is_reached in entered.items() if is_reached))
    else:
        gate.details[TARGET_ENTERED_DETAIL] = is_entered
