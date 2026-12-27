from __future__ import annotations

from dataclasses import replace
from functools import partial

from leanc.backends.cbmc.argv import JSON_OUTPUT, build_cbmc_argv
from leanc.backends.cbmc.execution import TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.lost_stores import names_a_byte_twice
from leanc.foundation.runner import Limits

__all__ = ["BYTE_OPERATIONS", "keep_the_zeros", "limits_before_the_first_run", "listed_byte_operations"]

BYTE_OPERATIONS = "byte operations"
LISTING_S = 5.0


def limits_before_the_first_run(gate: CbmcGate) -> Limits:
    return replace(gate.limits, timeout_s=min(gate.limits.timeout_s, LISTING_S))


def listed_byte_operations(gate: CbmcGate, limits: Limits, argv: list[str]) -> str | ToolProblem:
    proc = gate.ctx.run(argv, limits=replace(limits, drops_indentation=argv[-1] == JSON_OUTPUT), cwd=snapshot_cwd(gate.ctx))
    gate.invocations.append(proc.to_invocation(TOOL))
    return auxiliary_run_problem(f"cbmc ({BYTE_OPERATIONS})", proc, limits) or proc.stdout


def keep_the_zeros(gate: CbmcGate) -> None:
    if not gate.clears_blocks_of_any_size:
        return
    zeros_are_hidden = gate.inputs
    gate.inputs = replace(gate.inputs, zeros_are_known=True)
    listing = partial(listed_byte_operations, gate, limits_before_the_first_run(gate))
    if names_a_byte_twice(build_cbmc_argv(gate.ctx, inputs=gate.inputs.for_mode("verify")), gate.tables, listing):
        gate.inputs = zeros_are_hidden
