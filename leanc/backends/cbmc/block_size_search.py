from __future__ import annotations

from dataclasses import replace

from leanc.backends.cbmc.argv import block_sizes_argv, build_cbmc_argv
from leanc.backends.cbmc.bounded_runs import TriedRun
from leanc.backends.cbmc.cost import seconds_on_the_arrays
from leanc.backends.cbmc.execution import STAGE, TOOL, CbmcRun, ran_out_of_memory, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import LibraryModels
from leanc.backends.cbmc.listed_blocks import NOTED_SIZE_PROPERTIES, FoundSizes, sizes_that_occur
from leanc.backends.cbmc.program_inputs import texts_that_note_sizes
from leanc.foundation.runner import Limits

__all__ = [
    "FIRST_TRY_S",
    "LISTED_SIZES",
    "LISTED_TRY_S",
    "RECORDS_OF_A_BYTE",
    "SEARCH_S",
    "are_few",
    "arrays_are_the_cost",
    "cpu_s_of_the_first_try",
    "for_at_most",
    "found_sizes",
    "limits_of_the_first_try",
    "may_list_sizes",
    "ran_out",
    "seconds_of_a_listed_try",
    "use_blocks_by_size",
]

FIRST_TRY_S, COSTLY_ARRAYS_S, QUICK_SEARCH_S, SEARCH_S, LISTED_TRY_S = 5.0, 1.0, 2.0, 10.0, 40.0
MOST_BLOCKS_AT_ONCE = 80
SEARCH_LOG, EXIT_CODES_WITH_RESULTS = "sizes of the heap blocks", (0, 10)
ONE_BLOCK_FOR_EVERY_SIZE = (
    "became one block for every size that occurs ({sizes}); a check of the same run shows that no other size occurs, and only runs with these blocks "
    "count"
)
LISTED_SIZES = f"heap blocks whose size is no constant took CBMC too long or too much memory, so each of them {ONE_BLOCK_FOR_EVERY_SIZE}"
RECORDS_OF_A_BYTE = (
    "CBMC cannot read a record of one byte with bit-fields in a heap block whose size is no constant, so each such block "
    f"{ONE_BLOCK_FOR_EVERY_SIZE}"
)


def for_at_most(limits: Limits, timeout_s: float) -> Limits:
    return replace(limits, timeout_s=min(limits.timeout_s, timeout_s))


def may_list_sizes(models: LibraryModels | None) -> bool:
    return models is not None and models.with_blocks_by_size is not None


def limits_of_the_first_try(gate: CbmcGate) -> Limits:
    if may_list_sizes(gate.models) and not (gate.models.typed_blocks_first or gate.models.sizes_are_settled):
        return for_at_most(gate.limits, FIRST_TRY_S)
    return gate.limits


def seconds_of_a_listed_try(gate: CbmcGate) -> float:
    return min(gate.limits.timeout_s, LISTED_TRY_S)


def cpu_s_of_the_first_try(gate: CbmcGate) -> float:
    return FIRST_TRY_S if gate.models is not None and gate.models.sizes_are_listed else 0.0


def are_few(found: FoundSizes | None) -> bool:
    return found is not None and found.most_blocks <= MOST_BLOCKS_AT_ONCE


def ran_out(tried: TriedRun) -> bool:
    run, problem = tried
    return problem is not None and (run.proc.timed_out or ran_out_of_memory(run))


def arrays_are_the_cost(run: CbmcRun) -> bool:
    seconds = seconds_on_the_arrays(run.output)
    return seconds is None or seconds >= COSTLY_ARRAYS_S


def found_sizes(gate: CbmcGate, models: LibraryModels, *, quickly: bool = False) -> FoundSizes | None:
    ctx, limits = gate.ctx, for_at_most(gate.limits, QUICK_SEARCH_S if quickly else SEARCH_S)
    texts = texts_that_note_sizes(ctx, gate.inputs, models.with_blocks_by_size(None))
    usual = {} if quickly or gate.search is None or gate.smaller_bounds else gate.search.with_usual_rounds
    for bounds in [gate.smaller_bounds, *([usual] if usual else [])]:
        argv = block_sizes_argv(build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=NOTED_SIZE_PROPERTIES, smaller=bounds))
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
        gate.used_s += proc.cpu_s
        gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, SEARCH_LOG)))
        if proc.exit_code in EXIT_CODES_WITH_RESULTS:
            return sizes_that_occur(proc.stdout)
    return None


def use_blocks_by_size(gate: CbmcGate, models: LibraryModels, found: FoundSizes, note: str) -> None:
    text, of_any_size = models.with_blocks_by_size(found.sizes), replace(models, sizes_are_settled=True)
    listed = replace(of_any_size, text=text, with_blocks_of_bytes=None, of_any_size=of_any_size)
    gate.replace_models(listed, note.format(sizes=found.describe()))
