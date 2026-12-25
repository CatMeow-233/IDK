from __future__ import annotations

from leanc.backends.cbmc.cut_stores import cut_accesses, heap_is_bytes, shortened_records
from leanc.backends.cbmc.execution import CbmcRun, ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import WRONG_BLOCK_SIZE, LibraryModels, whole_place_model
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import with_exact_stores
from leanc.foundation.status import Outcome

__all__ = ["run_with_exact_stores"]

STORE_RUN = (
    "CBMC loses bytes of a store that starts inside one member and ends behind it, or that writes a shorter record over a longer one "
    "({accesses}); the program was verified again with such stores written another way, and that run gives the verdict"
)


def run_with_exact_stores(gate: CbmcGate, run: CbmcRun) -> tuple[CbmcRun, ToolProblem | None]:
    stored = {store.record for _, read in gate.inputs.read for store in read.inserted.stores}
    if not stored or gate.inputs.unconverted is not None:
        return run, None
    objects = object_sizes(gate.tables)
    models = gate.models or LibraryModels((), "")
    is_bytes = heap_is_bytes(models.functions, objects, has_typed_blocks=models.with_blocks_of_bytes is not None)
    found = cut_accesses(run.output.messages, gate.tables, heap_is_bytes=is_bytes)
    shortened = shortened_records(run.output.messages) & stored
    if not found and not shortened:
        return run, None
    gate.ctx.pool.discard()
    gate.inputs = with_exact_stores(gate.ctx, gate.inputs, whole_place_model(objects), shortened)
    gate.note(STORE_RUN.format(accesses=", ".join([*found, *(f"struct {tag}" for tag in sorted(shortened))])))
    exact, problem = gate.execute_checked("stores")
    results = None if problem else gate.results_that_count(exact)
    if results is None:
        return exact, problem or ToolProblem(Outcome.ERROR, WRONG_BLOCK_SIZE)
    exact.output.results = results
    gate.runs["verify"] = exact
    return exact, None
