from __future__ import annotations

import posixpath
from collections.abc import Collection
from dataclasses import replace

from leanc.backends.cbmc.argv import build_cbmc_argv
from leanc.backends.cbmc.execution import TOOL, CbmcRun, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.library_models import WRONG_BLOCK_SIZE
from leanc.backends.cbmc.lost_stores import UnreadableListing, lost_stores, may_lose_bytes, shortened_records
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import ProgramInputs, with_exact_stores
from leanc.foundation.status import Outcome
from leanc.rules.pointer_stores import LostStore

__all__ = ["hold_lost_stores", "run_with_exact_stores"]

BYTE_OPERATIONS = "byte operations"
LOST_STORES = HeldProblemKind(
    detail_key="store_problem",
    consequence="CBMC can lose bytes of a store that starts inside one member and ends behind it, so this gate cannot pass",
)
POINTER_CHECKS = (".pointer_dereference.", ".array_bounds.")
LOST_BYTES = "CBMC loses bytes of a store that starts inside one member and ends behind it, or that writes a shorter record over a longer one ({places})"
STORE_RUN = "{lost}; the program was verified again with these stores written another way, and that run gives the verdict"
NO_STORE_RUN = "{problem}. {lost}, so the first run does not count, and the second one, which writes these stores another way, gave no result"
STILL_LOST = "{lost}, and Lean C cannot write it another way; assign the members one by one, or copy the bytes with memcpy()"


def _described(lost: Collection[LostStore], records: Collection[str] = ()) -> str:
    named = (f"struct {tag}" if tag else "a struct without a tag" for tag in sorted(records))
    return LOST_BYTES.format(places=", ".join([*(store.describe() for store in sorted(lost)), *named]))


def _outside_their_objects(run: CbmcRun) -> set[tuple[str, int]]:
    failed = (result for result in run.output.results if result.get("status") != PROPERTY_HOLDS)
    places = (result.get("sourceLocation", {}) for result in failed if any(check in result.get("property", "") for check in POINTER_CHECKS))
    return {(posixpath.normpath(place["file"]), int(place["line"])) for place in places if "file" in place and "line" in place}


def _lost(gate: CbmcGate) -> frozenset[LostStore] | ToolProblem:
    def listing(argv: list[str]) -> str | ToolProblem:
        proc = gate.ctx.run(argv, limits=gate.limits, cwd=snapshot_cwd(gate.ctx))
        gate.invocations.append(proc.to_invocation(TOOL))
        return auxiliary_run_problem(f"cbmc ({BYTE_OPERATIONS})", proc, gate.limits) or proc.stdout

    try:
        return lost_stores(build_cbmc_argv(gate.ctx, inputs=gate.inputs.for_mode("verify")), gate.tables, listing)
    except UnreadableListing as unreadable:
        return ToolProblem(Outcome.ERROR, f"the {BYTE_OPERATIONS} that CBMC lists cannot be read: {unreadable}")


def _lost_in(gate: CbmcGate, run: CbmcRun) -> frozenset[LostStore] | ToolProblem:
    return _lost(gate) if may_lose_bytes(run.output.messages, gate.tables) else frozenset()


def _still_lost(lost: frozenset[LostStore]) -> ToolProblem:
    return ToolProblem(Outcome.INCONCLUSIVE, STILL_LOST.format(lost=_described(lost)))


def hold_lost_stores(gate: CbmcGate, run: CbmcRun) -> None:
    lost = _lost_in(gate, run)
    if lost:
        gate.hold_problem(LOST_STORES, _still_lost(lost) if isinstance(lost, frozenset) else lost)


def _write_exactly(
    gate: CbmcGate, as_written: ProgramInputs, lost: frozenset[LostStore], records: Collection[str]
) -> frozenset[LostStore] | ToolProblem:
    written = lost
    while True:
        gate.inputs = with_exact_stores(gate.ctx, as_written, written, records)
        lost = _lost(gate)
        if isinstance(lost, ToolProblem):
            return lost
        if lost & written:
            return _still_lost(lost & written)
        if not lost:
            return written
        written |= lost


def run_with_exact_stores(gate: CbmcGate, run: CbmcRun) -> tuple[CbmcRun, ToolProblem | None]:
    as_written = gate.inputs
    if as_written.unconverted is not None:
        return run, None
    is_refuted = any(result.get("status") != PROPERTY_HOLDS for result in run.output.results)
    stored = {store.record for _, read in as_written.read for store in read.inserted.stores}
    records = shortened_records(run.output.messages) & stored if is_refuted else frozenset()
    lost = _lost_in(gate, run)
    if isinstance(lost, frozenset) and not records and {(store.file, store.line) for store in lost} <= _outside_their_objects(run):
        return run, None
    written = lost if isinstance(lost, ToolProblem) else _write_exactly(gate, as_written, lost, records)
    if isinstance(written, ToolProblem):
        gate.inputs = as_written
        gate.hold_problem(LOST_STORES, written)
        return run, None
    gate.ctx.pool.discard()
    described = _described(written, records)
    gate.note(STORE_RUN.format(lost=described))
    exact, problem = gate.execute_checked("stores")
    results = None if problem else gate.results_that_count(exact)
    if results is None:
        problem = problem or ToolProblem(Outcome.ERROR, WRONG_BLOCK_SIZE)
        return exact, replace(problem, summary=NO_STORE_RUN.format(problem=problem.summary, lost=described))
    exact.output.results = results
    gate.runs["verify"] = exact
    return exact, None
