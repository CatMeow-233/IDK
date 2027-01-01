from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.library_models import RefusedCall
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.assigned_conditions import AssignedCondition, assigned_conditions_text, refused_conditions
from leanc.rules.atomic_built_ins import FENCES, atomic_accesses
from leanc.rules.clang_nodes import Unit
from leanc.rules.pointer_stores import LostStore
from leanc.specs.model import Spec

STAGE = "inductive"
MAX_LISTED_DETAILS = 5
DETAIL_SEPARATOR = "; "
_OTHER_GATE = "or take the gate `inductive` out of the spec: the gate `cbmc` reads atomic built-ins"
ATOMIC_BUILT_IN = (
    "goto-cc writes a function of its own for each atomic access, which this gate cannot tell from code of the project, so a program that holds one "
    f"has no inductive verdict; write the access without it (`count = count + 1;`), {_OTHER_GATE}"
)
REACHED_FENCE = (
    "goto-instrument stops at a fence and at __atomic_clear in code that the harness reaches, so this program has no inductive verdict; "
    f"move it to a function that the harness does not reach, {_OTHER_GATE}"
)
FENCES_IN_CBMC = ("'__CPROVER_fence'", "'__CPROVER_atomic_begin'")


@dataclass(frozen=True)
class BuildProblem:
    outcome: Outcome
    reason: Reason
    summary: str
    details: tuple[str, ...] = ()
    location: Location | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    refused_calls: tuple[RefusedCall, ...] = ()
    lost_stores: frozenset[LostStore] = frozenset()
    in_the_harness: tuple[str, ...] = ()

    def describe(self) -> str:
        if not self.details:
            return self.summary
        shown = DETAIL_SEPARATOR.join(self.details[:MAX_LISTED_DETAILS])
        more = len(self.details) - MAX_LISTED_DETAILS
        return f"{self.summary}: {shown}" + (f" (+{more} more)" if more > 0 else "")


def tool_error(summary: str, details: Iterable[str] = (), location: Location | None = None) -> BuildProblem:
    return BuildProblem(Outcome.ERROR, Reason.TOOL_ERROR, summary, tuple(details), location)


def timed_out(summary: str) -> BuildProblem:
    return BuildProblem(Outcome.TIMEOUT, Reason.GATE_TIMEOUT, summary)


def inconclusive(reason: Reason, summary: str, details: Iterable[str] = (), location: Location | None = None) -> BuildProblem:
    return BuildProblem(Outcome.INCONCLUSIVE, reason, summary, tuple(details), location)


def of_the_tool(problem: ToolProblem) -> BuildProblem:
    if problem.outcome is Outcome.INCONCLUSIVE:
        return inconclusive(Reason.GATE_INCONCLUSIVE, problem.summary)
    return timed_out(problem.summary) if problem.outcome is Outcome.TIMEOUT else tool_error(problem.summary)


def atomic_access_problem(unit: Unit) -> BuildProblem | None:
    found = atomic_accesses(unit)
    return inconclusive(Reason.GATE_INCONCLUSIVE, ATOMIC_BUILT_IN, found) if found else None


def with_the_fence_named(problem: BuildProblem, units: Sequence[Unit]) -> BuildProblem:
    found = [place for unit in units for place in atomic_accesses(unit, FENCES)] if any(name in problem.summary for name in FENCES_IN_CBMC) else []
    return inconclusive(Reason.GATE_INCONCLUSIVE, REACHED_FENCE, found) if found else problem


def assigned_conditions_problem(spec: Spec, found: Iterable[AssignedCondition]) -> BuildProblem | None:
    refused = refused_conditions(found, spec.sources.editable)
    if not refused:
        return None
    summary = f"the inductive harness {spec.inductive.harness} breaks the harness rules: {assigned_conditions_text(refused)}"
    return BuildProblem(Outcome.ERROR, Reason.HARNESS_CONDITION_ASSIGNS, summary, location=refused[0].location)


def contract_rejected(summary: str, details: Iterable[str] = ()) -> BuildProblem:
    return inconclusive(Reason.CONTRACT_REJECTED, summary, details)
