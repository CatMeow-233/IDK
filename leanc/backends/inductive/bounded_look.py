from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from leanc.backends.cbmc.argv import SLICE_FORMULA
from leanc.backends.cbmc.library_models import BLOCK_SIZE_CHECK
from leanc.backends.cbmc.listed_blocks import OTHER_SIZE_CHECK
from leanc.backends.cbmc.output import PROPERTY_VIOLATED, interpret_output
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.runs import UNWINDING_ASSERTIONS_FLAG, NO_LIBRARY_FLAG, cbmc_argv
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import Limits
from leanc.rules.inserted_checks import KNOWN_OBJECT
from leanc.rules.library_models import LOST_STORE
from leanc.toolchain.cprover import CproverTool

__all__ = ["LOOK_DETAIL", "LOOK_LABEL", "REFUTED", "BoundedLook", "look_without_contracts", "shown_refutations"]

LOOK_LABEL = "cbmc without the loop contracts"
WITH_EVERY_INPUT = f"{LOOK_LABEL}, with every input"
LOOK_S = 10.0
LOOK_DETAIL, STOPPED = "without_contracts", f"stopped after {LOOK_S:g} s of CPU time"
EXIT_VIOLATED = 10
OF_CBMC_ITSELF = frozenset({KNOWN_OBJECT, LOST_STORE, BLOCK_SIZE_CHECK, OTHER_SIZE_CHECK})
MAX_SHOWN = 2
REFUTED = (
    "CBMC proves every check with the loop contracts, but it refutes this one without them, with each loop cut after {unwind} turns; the program "
    "breaks the inductive harness, and the proof that uses the contracts is wrong: "
)


def _limits(steps: ToolSteps) -> Limits:
    return replace(steps.limits, timeout_s=min(steps.limits.timeout_s, LOOK_S), drops_indentation=True)


def _argv(steps: ToolSteps, linked: Path, unwind: int) -> list[str]:
    left_out = (NO_LIBRARY_FLAG, UNWINDING_ASSERTIONS_FLAG)
    return [argument for argument in cbmc_argv(steps, BuildMode.VERIFY, linked, unwind) if argument not in left_out]


@dataclass(frozen=True)
class BoundedLook:
    refuted: tuple[dict, ...]
    ended: str


def look_without_contracts(steps: ToolSteps, linked: Path, unwind: int) -> BoundedLook:
    argv = _argv(steps, linked, unwind)
    look = _look(steps, LOOK_LABEL, [*argv, SLICE_FORMULA])
    whole = _look(steps, WITH_EVERY_INPUT, argv) if look.refuted else look
    return whole if whole.refuted else look


def _look(steps: ToolSteps, label: str, argv: list[str]) -> BoundedLook:
    proc = steps.run(CproverTool.CBMC.value, label, argv, dump_limits=_limits(steps)).proc
    if proc.exit_code != EXIT_VIOLATED:
        return BoundedLook((), STOPPED if proc.timed_out else f"exit code {proc.exit_code}")
    results = interpret_output(proc.stdout).results or []
    refuted = tuple(result for result in results if str(result.get("status", "")).upper() == PROPERTY_VIOLATED)
    unknown = next((result["description"] for result in refuted if result.get("description") in OF_CBMC_ITSELF), None)
    return BoundedLook(refuted, f"{len(refuted)} refuted") if unknown is None else BoundedLook((), f"no answer: {unknown}")


def shown_refutations(refuted: Sequence[dict], unwind: int) -> str:
    places = ((result, location_from_cbmc(result.get("sourceLocation"))) for result in refuted[:MAX_SHOWN])
    shown = [f"{result.get('description')}" + (f" at {place.short()}" if place is not None and place.file else "") for result, place in places]
    more = f" (+{len(refuted) - MAX_SHOWN} more)" if len(refuted) > MAX_SHOWN else ""
    return REFUTED.format(unwind=unwind) + "; ".join(shown) + more
