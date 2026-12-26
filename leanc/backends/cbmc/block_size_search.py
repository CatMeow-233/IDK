from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from leanc.backends.cbmc.argv import block_sizes_argv, build_cbmc_argv
from leanc.backends.cbmc.execution import STAGE, TOOL, CbmcRun, ToolProblem, ran_out_of_memory, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import LibraryModels
from leanc.backends.cbmc.listed_blocks import NOTED_SIZE_PROPERTIES, FoundSizes, sizes_that_occur
from leanc.backends.cbmc.program_inputs import texts_that_note_sizes
from leanc.foundation.runner import Limits

__all__ = ["TriedRun", "cpu_s_of_the_first_try", "limits_of_the_first_try", "ran_out", "run_by_block_sizes"]

TriedRun = tuple[CbmcRun, ToolProblem | None]

FIRST_TRY_S, SEARCH_S = 5.0, 10.0
MOST_BLOCKS_AT_ONCE = 80
SEARCH_LOG = "sizes of the heap blocks"
LISTED_SIZES = (
    "heap blocks whose size is no constant took CBMC too long or too much memory, so each of them became one block for every size that "
    "occurs ({sizes}); a check of the same run shows that no other size occurs, and only runs with these blocks count"
)
NO_LISTED_SIZES = "the run with one heap block for every size gave no result; blocks of any size were used again"


def limits_of_the_first_try(gate: CbmcGate) -> Limits:
    if gate.models is None or gate.models.with_blocks_by_size is None:
        return gate.limits
    return replace(gate.limits, timeout_s=min(gate.limits.timeout_s, FIRST_TRY_S))


def cpu_s_of_the_first_try(gate: CbmcGate) -> float:
    return FIRST_TRY_S if gate.models is not None and gate.models.sizes_are_listed else 0.0


def ran_out(tried: TriedRun) -> bool:
    run, problem = tried
    return problem is not None and (run.proc.timed_out or ran_out_of_memory(run))


def _found_sizes(gate: CbmcGate, models: LibraryModels) -> FoundSizes | None:
    ctx, limits = gate.ctx, replace(gate.limits, timeout_s=min(gate.limits.timeout_s, SEARCH_S))
    texts = texts_that_note_sizes(ctx, gate.inputs, models.with_blocks_by_size(None))
    argv = block_sizes_argv(build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=NOTED_SIZE_PROPERTIES))
    proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
    gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, SEARCH_LOG)))
    return sizes_that_occur(proc.stdout)


def _by_size(models: LibraryModels, found: FoundSizes) -> LibraryModels:
    text = models.with_blocks_by_size(found.sizes)
    return replace(models, text=text, with_blocks_by_size=None, with_blocks_of_bytes=None, sizes_are_listed=True)


def run_by_block_sizes(gate: CbmcGate, tried: TriedRun, run_again: Callable[[], TriedRun]) -> TriedRun:
    models = gate.models
    if models is None or models.with_blocks_by_size is None:
        return tried
    gate.ctx.pool.discard()
    had_the_full_limit = not tried[0].proc.timed_out or gate.limits.timeout_s <= FIRST_TRY_S
    found = _found_sizes(gate, models)
    gate.models = replace(models, with_blocks_by_size=None)
    if not had_the_full_limit and (found is None or found.most_blocks > MOST_BLOCKS_AT_ONCE):
        tried, had_the_full_limit = run_again(), True
    if found is None or not ran_out(tried):
        return tried
    gate.replace_models(_by_size(models, found), LISTED_SIZES.format(sizes=found.describe()))
    by_size = run_again()
    if by_size[1] is None:
        return by_size
    gate.replace_models(replace(models, with_blocks_by_size=None), NO_LISTED_SIZES)
    return tried if had_the_full_limit else run_again()
