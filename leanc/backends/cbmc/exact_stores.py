from __future__ import annotations

import posixpath
from collections.abc import Callable, Collection
from dataclasses import replace

from leanc.backends.cbmc.argv import build_cbmc_argv
from leanc.backends.cbmc.execution import CbmcRun, ToolProblem, refusal
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.known_zeros import (
    BYTE_OPERATIONS, keep_the_zeros, limits_before_the_first_run, limits_of_a_first_list, listed_byte_operations,
)
from leanc.backends.cbmc.lost_stores import LOST_STORE_RULE_ID, UnreadableListing, hold_shifted_bit_fields, lost_stores, may_lose_bytes, shortened_records
from leanc.backends.cbmc.object_sizes import BlocksOfAnySize, blocks_of_any_size
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import with_exact_stores
from leanc.backends.cbmc.verdict_runs import run_for_the_verdict
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.rules.pointer_stores import LostStore

__all__ = ["hold_lost_stores", "run_with_exact_stores", "use_blocks_that_hold_every_store"]

LOST_STORES = HeldProblemKind(
    detail_key="store_problem",
    consequence="CBMC can lose bytes of a store that starts inside one member and ends behind it or covers a part of a bit-field, so this gate cannot pass",
)
POINTER_CHECKS = (".pointer_dereference.", ".array_bounds.")
STORES_OF_THIS_KIND = (
    "bytes of a store that starts inside one member and ends behind it, covers a part of a bit-field, or writes a shorter record over a longer "
    "one ({places})"
)
BLOCKS_THAT_HOLD_THEM = "{lost}; the heap blocks of this run are blocks of bytes, which hold every store into them"
LOST_BYTES = f"CBMC loses {STORES_OF_THIS_KIND}"
MAY_LOSE_BYTES = f"CBMC may lose {STORES_OF_THIS_KIND}; its list of changed bytes, which would tell, cannot be read ({{doubt}})"
STORE_RUN = "{lost}; the program was verified again with these stores written another way, and only runs with them count"
NO_STORE_RUN = "{problem}. {lost}, so the first run does not count, and the second one, which writes these stores another way, gave no result"
STILL_LOST = "{lost}, and no run of this gate computes it exactly; assign the members one by one, or copy the bytes with memcpy()"


def _described(lost: Collection[LostStore], records: Collection[str] = ()) -> str:
    doubt = next((store.doubt for store in sorted(lost) if store.doubt), "")
    named = (f"struct {tag}" if tag else "a struct without a tag" for tag in sorted(records))
    return (MAY_LOSE_BYTES if doubt else LOST_BYTES).format(doubt=doubt, places=", ".join([*(store.describe() for store in sorted(lost)), *named]))


def _outside_their_objects(run: CbmcRun) -> set[tuple[str, int]]:
    failed = (result for result in run.output.results if result.get("status") != PROPERTY_HOLDS)
    places = (result.get("sourceLocation", {}) for result in failed if any(check in result.get("property", "") for check in POINTER_CHECKS))
    return {(posixpath.normpath(place["file"]), int(place["line"])) for place in places if "file" in place and "line" in place}


def _lost(gate: CbmcGate, limits_of: Callable[[list[str]], Limits] | None = None) -> frozenset[LostStore] | ToolProblem:
    def listed(argv: list[str]) -> str | ToolProblem:
        return listed_byte_operations(gate, limits_of(argv) if limits_of else gate.limits, argv)

    argv = build_cbmc_argv(gate.ctx, inputs=gate.inputs.for_mode("verify"), smaller=gate.smaller_bounds)
    try:
        return lost_stores(argv, gate.tables, listed)
    except UnreadableListing as unreadable:
        return ToolProblem(Outcome.ERROR, f"the {BYTE_OPERATIONS} that CBMC lists cannot be read: {unreadable}")


def _lost_in(
    gate: CbmcGate, run: CbmcRun, limits_of: Callable[[list[str]], Limits] | None = None
) -> frozenset[LostStore] | ToolProblem:
    return _lost(gate, limits_of) if may_lose_bytes(run.output.messages, gate.tables) else frozenset()


def use_blocks_that_hold_every_store(gate: CbmcGate) -> None:
    if gate.models is None or gate.models.with_blocks_of_bytes is None or not hold_shifted_bit_fields(gate.tables):
        return
    if blocks_of_any_size(gate.tables) is BlocksOfAnySize.NONE:
        return
    lost = _lost(gate, lambda _: limits_before_the_first_run(gate))
    if lost and isinstance(lost, frozenset):
        gate.use_blocks_of_bytes(BLOCKS_THAT_HOLD_THEM.format(lost=_described(lost)))


def _hold(gate: CbmcGate, lost: frozenset[LostStore] | ToolProblem) -> None:
    still_lost = isinstance(lost, frozenset)
    gate.hold_problem(
        LOST_STORES, refusal(LOST_STORE_RULE_ID, STILL_LOST.format(lost=_described(lost)), Outcome.INCONCLUSIVE) if still_lost else lost
    )


def hold_lost_stores(gate: CbmcGate, run: CbmcRun) -> None:
    lost = _lost_in(gate, run)
    if lost:
        _hold(gate, lost)


def run_with_exact_stores(gate: CbmcGate, run: CbmcRun) -> tuple[CbmcRun, ToolProblem | None]:
    as_written, models = gate.inputs, gate.models
    if as_written.unconverted is not None:
        return run, None
    is_refuted = any(result.get("status") != PROPERTY_HOLDS for result in run.output.results)
    stored = {store.record for _, read in as_written.read for store in read.inserted.stores}
    records = shortened_records(run.output.messages) & stored if is_refuted else frozenset()
    lost = _lost_in(gate, run, lambda argv: limits_of_a_first_list(gate.limits, argv, run.proc.cpu_s))
    if isinstance(lost, frozenset) and not records and {(store.file, store.line) for store in lost} <= _outside_their_objects(run):
        return run, None
    left, listed_at = lost, gate.smaller_bounds
    if isinstance(lost, frozenset):
        gate.inputs = with_exact_stores(gate.ctx, as_written, lost, records)
        keep_the_zeros(gate)
        left = _lost(gate)
    if left:
        gate.inputs = as_written
        _hold(gate, left)
        return run, None
    gate.ctx.pool.discard()
    described = _described(lost, records)
    gate.note(STORE_RUN.format(lost=described))
    exact, problem = run_for_the_verdict(gate, "stores")
    if problem is not None:
        return exact, replace(problem, summary=NO_STORE_RUN.format(problem=problem.summary, lost=described))
    gate.runs["verify"] = exact
    if gate.models is not models or exact.smaller != listed_at:
        hold_lost_stores(gate, exact)
    return exact, None
