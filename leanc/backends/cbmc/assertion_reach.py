from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.coverage import UNDECIDED_GOAL
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.output import PROPERTY_VIOLATED, parse_cbmc_json
from leanc.backends.counterexample.explain import explain_counterexample
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.properties import VACUITY_ID_PREFIX
from leanc.foundation.models import FailureReport, Location, ToolInvocation
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = [
    "LIST_OWN_PROPERTIES",
    "AssertionReach",
    "HarnessAssertion",
    "harness_assertions",
    "judge_assertions",
    "listed_assertions",
    "unreached_failures",
    "unreached_reason",
]

LIST_OWN_PROPERTIES = ("--no-library", "--show-properties", "--json-ui")
LISTING = "cbmc --show-properties of the harness"
MAX_LISTED_ASSERTIONS = 3
NOT_SHOWN_REACHED = "is on a line that no execution is shown to reach"
UNREACHED_CONSEQUENCE = (
    "such an assertion holds without checking anything, because the harness excludes its branch or the code never takes "
    "it; correct that, delete the branch, or write assert(0) where the line is meant to be unreachable (a harness change "
    "requires re-approval)"
)
_TEXT = r'\(__CPROVER_bool\)"(?:[^"\\]|\\.)*"'
_FALSE = rf"(?:FALSE|0 != 0|\(_Bool\)0 != FALSE|!\(1 != 0\)|!\({_TEXT}\))"
_CONSTANT_FALSE_RE = re.compile(rf"{_FALSE}(?: && {_TEXT})*|{_TEXT} && {_FALSE}")


class HarnessAssertion(NamedTuple):
    file: str
    line: int
    description: str

    @property
    def location(self) -> Location:
        return Location(file=self.file or None, line=self.line or None)

    @property
    def where(self) -> str:
        return self.location.short()

    def describe(self) -> str:
        return f"{self.where} ({self.description})"


@dataclass(frozen=True)
class AssertionReach:
    reached: int
    constant_false: tuple[HarnessAssertion, ...]
    undecided: tuple[HarnessAssertion, ...]
    unreached: tuple[HarnessAssertion, ...]

    def details(self) -> dict:
        return {
            "reached": self.reached,
            "constant_false": [item.where for item in self.constant_false],
            "unreached": [item.where for item in self.unreached],
        }


def harness_assertions(
    ctx: BackendContext, limits: Limits, harness_unit: str, invocations: list[ToolInvocation]
) -> list[dict] | ToolProblem:
    cbmc = ctx.tools.cbmc
    if not cbmc:
        raise ValueError("cbmc is not available (ctx.tools.cbmc is None)")
    argv = [cbmc, harness_unit, *compile_translation(ctx.spec).semantic_args, *LIST_OWN_PROPERTIES]
    proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
    invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, "harness assertions")))
    problem = auxiliary_run_problem(LISTING, proc, limits)
    if problem is not None:
        return problem
    messages, unparsable = parse_cbmc_json(proc.stdout)
    listed = next((message["properties"] for message in messages if "properties" in message), None)
    if unparsable or not isinstance(listed, list) or not all(isinstance(entry, dict) for entry in listed):
        return ToolProblem(Outcome.ERROR, f"{LISTING} printed no readable list of properties; no verdict is possible")
    return listed


def _assertion(entry: dict) -> HarnessAssertion:
    location = location_from_cbmc(entry.get("sourceLocation")) or Location()
    return HarnessAssertion(location.file or "", location.line or 0, str(entry.get("description")))


def _is_constant_false(entry: dict) -> bool:
    return _CONSTANT_FALSE_RE.fullmatch(str(entry.get("expression"))) is not None


def judge_assertions(assertions: Sequence[dict], cover_results: Sequence[dict]) -> AssertionReach:
    copies = Counter(map(_assertion, assertions))
    false_copies = Counter(_assertion(entry) for entry in assertions if _is_constant_false(entry))
    reached, undecided = (
        Counter(_assertion(result) for result in cover_results if result.get("status") == status)
        for status in (PROPERTY_VIOLATED, UNDECIDED_GOAL)
    )
    missing = copies - reached
    constant_false = Counter({item: count for item, count in missing.items() if count <= false_copies[item]})
    without_check = sorted((missing - constant_false).keys())
    return AssertionReach(
        reached=(copies - missing).total(),
        constant_false=tuple(sorted(constant_false.elements())),
        undecided=tuple(item for item in without_check if undecided[item]),
        unreached=tuple(item for item in without_check if not undecided[item]),
    )


def unreached_failures(unreached: Sequence[HarnessAssertion], raw_ref: str) -> list[FailureReport]:
    failures = []
    for item in unreached:
        failure = FailureReport(
            id=f"{VACUITY_ID_PREFIX}assertion@{item.where} {item.description}",
            kind="vacuity",
            tool=TOOL,
            description=f"harness assertion `{item.description}` {NOT_SHOWN_REACHED}",
            location=item.location,
            raw_ref=raw_ref,
        )
        failure.explanation = explain_counterexample(failure)
        failures.append(failure)
    return failures


def listed_assertions(items: Sequence[HarnessAssertion]) -> str:
    more = f" (+{len(items) - MAX_LISTED_ASSERTIONS} more)" if len(items) > MAX_LISTED_ASSERTIONS else ""
    return ", ".join(item.describe() for item in items[:MAX_LISTED_ASSERTIONS]) + more


def unreached_reason(unreached: Sequence[HarnessAssertion]) -> str:
    return (
        f"vacuous harness: {len(unreached)} harness assertion(s) on lines that no execution is shown to reach: "
        f"{listed_assertions(unreached)}; {UNREACHED_CONSEQUENCE}"
    )
