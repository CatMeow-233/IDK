from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.library_models import RefusedCall
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.assigned_conditions import ASSIGNED_CONDITION_RULE_ID, AssignedCondition, assigned_conditions_text, refused_conditions
from leanc.specs.model import Spec

STAGE = "inductive"
TOOL = "cbmc"
HARNESS_RULE_ID = "harness-rule"
MAX_LISTED_DETAILS = 5
DETAIL_SEPARATOR = "; "


@dataclass(frozen=True)
class BuildProblem:
    outcome: Outcome
    reason: Reason
    summary: str
    details: tuple[str, ...] = ()
    location: Location | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    refused_calls: tuple[RefusedCall, ...] = ()

    def describe(self) -> str:
        if not self.details:
            return self.summary
        shown = DETAIL_SEPARATOR.join(self.details[:MAX_LISTED_DETAILS])
        more = len(self.details) - MAX_LISTED_DETAILS
        return f"{self.summary}: {shown}" + (f" (+{more} more)" if more > 0 else "")

    def under(self, rule_id: str | None) -> BuildProblem:
        if rule_id is None:
            return self
        found = Diagnostic(tool=TOOL, rule_id=rule_id, severity="error", message=self.describe(), location=self.location)
        return replace(self, diagnostics=(found,))


def tool_error(
    summary: str, details: Iterable[str] = (), location: Location | None = None, *, rule_id: str | None = None
) -> BuildProblem:
    return BuildProblem(Outcome.ERROR, Reason.TOOL_ERROR, summary, tuple(details), location).under(rule_id)


def timed_out(summary: str) -> BuildProblem:
    return BuildProblem(Outcome.TIMEOUT, Reason.GATE_TIMEOUT, summary)


def of_the_tool(problem: ToolProblem) -> BuildProblem:
    if problem.outcome is Outcome.TIMEOUT:
        return timed_out(problem.summary)
    return replace(tool_error(problem.summary), diagnostics=tuple(problem.diagnostics))


def inconclusive(
    reason: Reason, summary: str, details: Iterable[str] = (), location: Location | None = None, *, rule_id: str | None = None
) -> BuildProblem:
    return BuildProblem(Outcome.INCONCLUSIVE, reason, summary, tuple(details), location).under(rule_id)


def assigned_conditions_problem(spec: Spec, found: Iterable[AssignedCondition]) -> BuildProblem | None:
    refused = refused_conditions(found, spec.sources.editable)
    if not refused:
        return None
    summary = f"the inductive harness {spec.inductive.harness} breaks the harness rules: {assigned_conditions_text(refused)}"
    problem = BuildProblem(Outcome.ERROR, Reason.HARNESS_CONDITION_ASSIGNS, summary, location=refused[0].location)
    return problem.under(ASSIGNED_CONDITION_RULE_ID)


def contract_rejected(summary: str, details: Iterable[str] = ()) -> BuildProblem:
    return inconclusive(Reason.CONTRACT_REJECTED, summary, details)
