from __future__ import annotations

from leanc.backends.cbmc.execution import CbmcRun
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import beside_the_block_sizes
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import with_pointer_checks
from leanc.backends.cbmc.unknown_pointers import unknown_pointers
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL

__all__ = ["run_with_known_objects"]


def _checked_run(gate: CbmcGate) -> CbmcRun | list[Location]:
    as_written, checked = gate.inputs, with_pointer_checks(gate.ctx, gate.inputs)
    if checked is None:
        return []
    gate.inputs = checked
    run, problem = gate.execute_checked("pointers")
    results = None if problem else beside_the_block_sizes(run.output.results, gate.details["library_models"]["own"])
    failed = [item for item in results or [] if item.get("description") in (NOT_NULL, KNOWN_OBJECT) and item.get("status") != PROPERTY_HOLDS]
    if results is not None and not failed and not unknown_pointers(run.output.messages, checked.trees, has_checks=True):
        run.output.results = results
        gate.runs["verify"] = run
        return run
    gate.inputs = as_written
    places = [location_from_cbmc(item.get("sourceLocation")) for item in failed]
    return [place for place in places if place is not None]


def run_with_known_objects(gate: CbmcGate, run: CbmcRun) -> CbmcRun:
    holds = all(result.get("status") == PROPERTY_HOLDS for result in run.output.results)
    checked = _checked_run(gate) if holds and unknown_pointers(run.output.messages, gate.inputs.trees) else []
    if isinstance(checked, CbmcRun):
        return checked
    gate.refuse_unknown_pointers(run, checked)
    return run
