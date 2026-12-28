from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from pathlib import Path

from leanc.backends.cbmc.library_models import allocators_with_a_size_check, called_library_functions, refused_calls
from leanc.backends.cbmc.output import only_message_value
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.backends.inductive.loops import goto_instrument_path
from leanc.backends.inductive.problems import BuildProblem, inconclusive, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.toolchain.cprover import CproverTool

LIBRARY_CALLS_LABEL = "library calls"
FUNCTIONS_LABEL = "verify functions"
LIST_FUNCTIONS = ("--list-goto-functions", "--json-ui")
FUNCTIONS_KEY = "functions"


def refused_call_problem(steps: ToolSteps, units: Sequence[Path], inserted: Collection[str] = ()) -> BuildProblem | None:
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
    refused = refused_calls(table, called_library_functions([table])[0].difference(inserted), under_dfcc=True)
    if not refused:
        return None
    problem = inconclusive(
        Reason.UNMODELLED_CALLEE,
        "the program calls library functions in a way CBMC's models do not cover",
        [call.describe() for call in refused],
        refused[0].location,
    )
    return replace(problem, refused_calls=tuple(refused))


def _functions_with_a_body(listing: str) -> frozenset[str] | str:
    listed = only_message_value(listing, FUNCTIONS_KEY, list, "the function list")
    if isinstance(listed, str):
        return listed
    try:
        return frozenset(entry["name"] for entry in listed if entry["isBodyAvailable"])
    except (KeyError, TypeError) as unreadable:
        return f"a function entry cannot be read ({type(unreadable).__name__}: {unreadable})"


def allocators_left(
    steps: ToolSteps, program: Path, library: Collection[str], results: Iterable[dict]
) -> frozenset[str] | BuildProblem:
    own = OWN_ALLOCATORS.intersection(library)
    if own.issubset(allocators_with_a_size_check(results)):
        return own
    argv = [goto_instrument_path(steps.ctx), *LIST_FUNCTIONS, str(program)]
    run = steps.run(CproverTool.GOTO_INSTRUMENT.value, FUNCTIONS_LABEL, argv)
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    functions = _functions_with_a_body(run.proc.stdout)
    if isinstance(functions, str):
        return tool_error(f"inductive step '{FUNCTIONS_LABEL}': {functions}")
    return own & functions
