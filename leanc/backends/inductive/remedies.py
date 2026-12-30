from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Any

from leanc.backends.cbmc.findings import WAYS_OUT
from leanc.backends.counterexample.names import HIDDEN_EXPRESSION
from leanc.backends.inductive.build_result import InductiveBuild
from leanc.backends.inductive.findings import Finding
from leanc.backends.inductive.scope import LIBRARY_LOOP_MODELS
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import WAY_OUT, Reason
from leanc.lang.c_expr import Name
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, VAR_DECL
from leanc.rules.clang_nodes import PARAMETER_DECL, inner, nodes, type_text
from leanc.rules.loop_callees import LOOPS, functions_loops_run
from leanc.rules.loop_names import LoopNames
from leanc.rules.loop_sites import MatchedLoop

__all__ = ["in_the_words_of_the_code", "with_remedies"]

BOOL, CAST_OF_AN_INDEX = "_Bool", "(signed long int)"
NOT_COVERED = (
    "the assigns clause of this loop lists {entry}, and the assigns clause of the loop around it, or of a loop that calls {function}(), does not: "
    "that loop would keep the old value in its proof; add the entry there"
)
NO_ALLOCATION = (
    "a contracted loop may neither allocate nor free memory, also not in a function that it calls; allocate one block in front of the loop and "
    "free it behind the loop"
)
CHANGED_ON_THE_WAY_OUT = (
    "{variable} is declared in the body of a contracted loop and changed after the test that leaves the loop; declare it in front of that loop "
    "and list it in the assigns clause, or keep the new value in a second variable"
)
NOT_LISTED_AS_A_WHOLE = (
    "the assigns clause does not cover all that is written at this place; a bit-field can lie in two bytes, so the clause must list its whole "
    "struct (*c)"
)
RUNS_ITSELF = (
    "{function}() may call itself from this loop, and CBMC keeps one value of the decreases clause for all of its calls, so it cannot show the "
    "end of the loop when the depth is a constant; let the harness choose the depth, for example `int depth = nondet_int(); "
    "LEANC_ASSUME(depth >= 0 && depth <= 3);`"
)
LOOPS_IN_THE_LIBRARY = (
    "the loop in {function}() has no contract, so the writes in it always fail this check; write that loop in the project's own code and give "
    "it a contract"
)
ANY_BYTE = (
    "after the loop at {place} CBMC gives the _Bool {variable} any value from 0 to 255; if the claim or an invariant needs a truth value, add "
    "`{variable} == 0 || {variable} == 1` to the invariant"
)
_COMPARED_RE = re.compile(r"Check that \*\(\(struct \*\)(?P<address>&)?(?P<entry>.+)\) is assignable")
_COMPARED_MEMORY_RE = re.compile(
    r"Check that (?:array_replace|havoc_object)\(\((?:const )?void \*\)(?:\(char \*\)&?)?(?P<entry>.+?)(?:, \.\.\.)?\) is allowed by the assigns clause"
)
WRITTEN_AS_A_WHOLE = f"Check that *{HIDDEN_EXPRESSION} is assignable"
LISTS_OF_THE_TOOLS = frozenset({"argv", "raw"})
_ASSIGNABLE_RE = re.compile(r"Check that (?P<variable>[A-Za-z_]\w*) is assignable")
_VARIANT_RE = re.compile(r"Check variant decreases after step for loop \S+")
ALLOCATION_CHECKS = ("Check that ptr is freeable", "dynamic allocation is allowed")
NEEDS_A_TRUTH_VALUE = frozenset({Reason.PROPERTY_UNPROVED, Reason.INDUCTIVE_STEP_FAILED})


@dataclass(frozen=True)
class _Remedies:
    build: InductiveBuild

    def _function(self, name: str | None) -> dict | None:
        written = self.build.names.as_written(name or "")
        return next((unit.functions[written] for unit in self.build.trees if written in unit.functions), None)

    def _is_declared_in_a_loop(self, function: str | None, variable: str) -> bool:
        node = self._function(function)
        loops = [] if node is None else [loop for loop in nodes(node) if loop[KIND_KEY] in LOOPS]
        inside = (part for loop in loops for body in inner(loop)[-1:] for part in nodes(body))
        return any(part[KIND_KEY] == VAR_DECL and part.get(NAME_KEY) == variable for part in inside)

    def _runs_itself(self, function: str) -> bool:
        node, written = self._function(function), self.build.names.as_written(function)
        return node is not None and written in functions_loops_run([node], self.build.trees)

    def of(self, finding: Finding) -> str | None:
        failure = finding.failure
        if failure is None:
            return None
        function = failure.location.function if failure.location else None
        if failure.description in WAYS_OUT:
            return WAYS_OUT[failure.description]
        if failure.description.startswith(ALLOCATION_CHECKS):
            return NO_ALLOCATION
        compared = _compared_entry(failure.description)
        if compared is not None:
            return NOT_COVERED.format(entry=compared, function=function)
        if failure.description == WRITTEN_AS_A_WHOLE:
            return NOT_LISTED_AS_A_WHOLE
        assigned = _ASSIGNABLE_RE.fullmatch(failure.description)
        if assigned is not None and function in LIBRARY_LOOP_MODELS and self._function(function) is None:
            return LOOPS_IN_THE_LIBRARY.format(function=function)
        if assigned is not None and self._is_declared_in_a_loop(function, assigned["variable"]):
            return CHANGED_ON_THE_WAY_OUT.format(variable=assigned["variable"])
        if _VARIANT_RE.fullmatch(failure.description) and function and self._runs_itself(function):
            return RUNS_ITSELF.format(function=function)
        return None

    def _truth_values(self, item: MatchedLoop) -> Iterator[str]:
        declared = {
            node.get(NAME_KEY): type_text(node)
            for unit in self.build.trees
            if unit.name == item.site.file
            for node in unit.nodes()
            if node[KIND_KEY] in (VAR_DECL, PARAMETER_DECL)
        }
        clauses = [clause.render() for clause in item.contract.invariant]
        for entry in item.contract.assigns:
            written = self.build.names.as_written(entry.render())
            if isinstance(entry, Name) and declared.get(written) == BOOL and not _is_bounded(entry.identifier, clauses):
                yield ANY_BYTE.format(place=item.contract.location, variable=entry.identifier)

    def of_the_program(self) -> list[str]:
        truth_values = [text for item in self.build.contracts for text in self._truth_values(item)]
        return [*self.build.names.remedies, *self.build.names.types_in_conflict, *truth_values]


def _is_bounded(variable: str, clauses: Iterable[str]) -> bool:
    return any(f"({variable} {test})" in clause for clause in clauses for test in ("== 1", "<= 1", "< 2"))


def _compared_entry(description: str) -> str | None:
    place, memory = _COMPARED_RE.fullmatch(description), _COMPARED_MEMORY_RE.fullmatch(description)
    if place is not None:
        return _as_written(place["entry"] if place["address"] else f"*{place['entry']}")
    return None if memory is None else _as_written(memory["entry"])


def _as_written(entry: str) -> str:
    entry = entry.replace(CAST_OF_AN_INDEX, "")
    return entry[1:-1] if entry.startswith("(*") and entry.endswith(")") else entry


def with_remedies(findings: Sequence[Finding], build: InductiveBuild) -> list[Finding]:
    remedies, told, helped = _Remedies(build), set[str](), []
    for finding in findings:
        text = remedies.of(finding)
        if text is None and finding.reason in NEEDS_A_TRUTH_VALUE:
            text = "; ".join(remedies.of_the_program())
        if text and text not in told:
            told.add(text)
            helped.append(replace(finding, detail=f"{finding.detail} ({WAY_OUT}{text})"))
        else:
            helped.append(finding)
    return helped


def _told(value: Any, names: LoopNames) -> Any:
    if isinstance(value, str):
        return type(value)(names.as_written(value))
    if isinstance(value, dict):
        return {_told(key, names): part if key in LISTS_OF_THE_TOOLS else _told(part, names) for key, part in value.items()}
    return type(value)(_told(part, names) for part in value) if type(value) in (list, tuple) else value


def in_the_words_of_the_code(result: StageResult, names: LoopNames) -> StageResult:
    if not names.written:
        return result
    told = {part: _told(getattr(result, part), names) for part in ("summary", "details")}
    for part in ("diagnostics", "failures"):
        told[part] = [type(item).model_validate(_told(item.model_dump(), names)) for item in getattr(result, part)]
    return result.model_copy(update=told)
