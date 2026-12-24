from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from leanc.backends.cbmc.library_models import called_library_functions, refused_calls
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.backends.inductive.problems import BuildProblem, inconclusive, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.rules.library_models import HAVOC_SLICE
from leanc.toolchain.cprover import CproverTool

LIBRARY_CALLS_LABEL = "library calls"


def refused_call_problem(steps: ToolSteps, units: Sequence[Path]) -> BuildProblem | None:
    cbmc = steps.ctx.tools.cbmc
    if not cbmc:
        raise ValueError("cbmc is not available (ctx.tools.cbmc is None)")
    run = steps.run(CproverTool.CBMC.value, LIBRARY_CALLS_LABEL, [cbmc, *map(str, units), *SHOW_SYMBOL_TABLE])
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    table = parse_symbol_table(run.proc.stdout)
    if isinstance(table, str):
        return tool_error(f"inductive step '{LIBRARY_CALLS_LABEL}': {table}")
    refused = refused_calls(table, called_library_functions([table])[0], (HAVOC_SLICE,))
    if not refused:
        return None
    problem = inconclusive(
        Reason.UNMODELLED_CALLEE,
        "the program calls library functions in a way CBMC's models do not cover",
        [call.describe() for call in refused],
        refused[0].location,
    )
    return replace(problem, refused_calls=tuple(refused))
