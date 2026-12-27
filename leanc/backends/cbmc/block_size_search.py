from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from leanc.backends.cbmc.argv import block_sizes_argv, build_cbmc_argv
from leanc.backends.cbmc.cost import seconds_on_the_arrays
from leanc.backends.cbmc.execution import STAGE, TOOL, CbmcRun, ToolProblem, ran_out_of_memory, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import LibraryModels
from leanc.backends.cbmc.listed_blocks import NOTED_SIZE_PROPERTIES, FoundSizes, sizes_that_occur
from leanc.backends.cbmc.program_inputs import texts_that_note_sizes
from leanc.foundation.runner import Limits

__all__ = ["TriedRun", "cpu_s_of_the_first_try", "limits_of_the_first_try", "ran_out", "run_by_block_sizes", "run_with_records_that_are_read"]

TriedRun = tuple[CbmcRun, ToolProblem | None]

FIRST_TRY_S, COSTLY_ARRAYS_S, SEARCH_S, LISTED_TRY_S = 5.0, 1.0, 10.0, 40.0
MOST_BLOCKS_AT_ONCE = 80
SEARCH_LOG = "sizes of the heap blocks"
LISTED_SIZES = (
    "heap blocks whose size is no constant took CBMC too long or too much memory, so each of them became one block for every size that "
    "occurs ({sizes}); a check of the same run shows that no other size occurs, and only runs with these blocks count"
)
RECORDS_OF_A_BYTE = (
    "CBMC cannot read a record of one byte with bit-fields in a heap block whose size is no constant, so each such block became one block for "
    "every size that occurs ({sizes}); a check of the same run shows that no other size occurs, and only runs with these blocks count"
)


def _for_at_most(limits: Limits, timeout_s: float) -> Limits:
    return replace(limits, timeout_s=min(limits.timeout_s, timeout_s))


def limits_of_the_first_try(gate: CbmcGate) -> Limits:
    if gate.models is None or gate.models.with_blocks_by_size is None or gate.models.typed_blocks_first:
        return gate.limits
    return _for_at_most(gate.limits, FIRST_TRY_S)


def cpu_s_of_the_first_try(gate: CbmcGate) -> float:
    return FIRST_TRY_S if gate.models is not None and gate.models.sizes_are_listed else 0.0


def ran_out(tried: TriedRun) -> bool:
    run, problem = tried
    return problem is not None and (run.proc.timed_out or ran_out_of_memory(run))


def _arrays_are_the_cost(run: CbmcRun) -> bool:
    seconds = seconds_on_the_arrays(run.output)
    return seconds is None or seconds >= COSTLY_ARRAYS_S


def _found_sizes(gate: CbmcGate, models: LibraryModels) -> FoundSizes | None:
    ctx, limits = gate.ctx, _for_at_most(gate.limits, SEARCH_S)
    texts = texts_that_note_sizes(ctx, gate.inputs, models.with_blocks_by_size(None))
    argv = block_sizes_argv(build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=NOTED_SIZE_PROPERTIES))
    proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
    gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, SEARCH_LOG)))
    return sizes_that_occur(proc.stdout)


def _by_size(models: LibraryModels, found: FoundSizes, of_any_size: LibraryModels) -> LibraryModels:
    text = models.with_blocks_by_size(found.sizes)
    return replace(of_any_size, text=text, with_blocks_of_bytes=None, of_any_size=of_any_size)


def run_by_block_sizes(gate: CbmcGate, tried: TriedRun, run_again: Callable[[Limits], TriedRun]) -> TriedRun:
    models = gate.models
    if models is None or models.with_blocks_by_size is None:
        return tried
    of_any_size = replace(models, with_blocks_by_size=None)
    had_the_full_limit = not tried[0].proc.timed_out or limits_of_the_first_try(gate) == gate.limits

    def by_size(sizes: FoundSizes, limits: Limits) -> TriedRun:
        gate.replace_models(_by_size(models, sizes, of_any_size), LISTED_SIZES.format(sizes=sizes.describe()))
        listed = run_again(limits)
        if listed[1] is not None:
            gate.use_blocks_of_any_size()
        return listed

    gate.models = of_any_size
    gate.ctx.pool.discard()
    if not had_the_full_limit and not _arrays_are_the_cost(tried[0]):
        tried, had_the_full_limit = run_again(gate.limits), True
        if not ran_out(tried):
            return tried
        gate.ctx.pool.discard()
    found = _found_sizes(gate, models)
    if not had_the_full_limit:
        if found is not None and found.most_blocks <= MOST_BLOCKS_AT_ONCE:
            listed = by_size(found, _for_at_most(gate.limits, LISTED_TRY_S))
            if listed[1] is None:
                return listed
            if not listed[0].proc.timed_out or gate.limits.timeout_s <= LISTED_TRY_S:
                found = None
        tried = run_again(gate.limits)
    if found is None or not ran_out(tried):
        return tried
    listed = by_size(found, gate.limits)
    return listed if listed[1] is None else tried


def run_with_records_that_are_read(gate: CbmcGate, tried: TriedRun, run_again: Callable[[Limits], TriedRun]) -> TriedRun:
    models = gate.models
    found = _found_sizes(gate, models) if models is not None and models.with_blocks_by_size is not None else None
    if found is None:
        return tried
    of_any_size = replace(models, with_blocks_by_size=None)
    gate.replace_models(_by_size(models, found, of_any_size), RECORDS_OF_A_BYTE.format(sizes=found.describe()))
    listed = run_again(gate.limits)
    if listed[1] is None:
        return listed
    gate.use_blocks_of_any_size()
    return tried
