from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from leanc.backends.cbmc.coverage import UNDECIDED_GOAL
from leanc.backends.cbmc.execution import TOOL
from leanc.backends.cbmc.output import PROPERTY_VIOLATED
from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, SymbolTable, without_link_suffix
from leanc.backends.counterexample.explain import explain_counterexample
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.properties import HARNESS_ASSERTION_CLASS, VACUITY_ID_PREFIX, property_class
from leanc.foundation.models import FailureReport, Location
from leanc.rules.preprocessor import origin_lines

__all__ = [
    "AssertionReach",
    "HarnessAssertion",
    "HarnessUnit",
    "judge_assertions",
    "listed_assertions",
    "unreached_failures",
    "unreached_reason",
]

MAX_LISTED_ASSERTIONS = 3
NOT_SHOWN_REACHED = "is on a line that no execution is shown to reach"
UNREACHED_CONSEQUENCE = (
    "such an assertion holds without checking anything, because the harness excludes its branch or the code never takes "
    "it; correct that, delete the branch, or write assert(0) where the line is meant to be unreachable (a harness change "
    "requires re-approval)"
)
_LITERAL = r'"(?:[^"\\\n]|\\.)*"'
_GAP = r"(?:\s|(?<=\n)#[^\n]*\n)*"
_FALSE = r"(?:0|false)"
_CONSTANT_FALSE = rf"(?:{_FALSE}(?:{_GAP}&&{_GAP}{_LITERAL})?|!{_GAP}{_LITERAL})"
_CONSTANT_FALSE_ASSERT_RE = re.compile(rf"assertion {_CONSTANT_FALSE}")
_CONSTANT_FALSE_CALL_RE = re.compile(
    rf"\b__CPROVER_assert{_GAP}\({_GAP}{_CONSTANT_FALSE}{_GAP},{_GAP}(?P<message>{_LITERAL}(?:{_GAP}{_LITERAL})*){_GAP}\)"
)
_LITERAL_RE = re.compile(_LITERAL)
_ESCAPE_RE = re.compile(r"\\(.)")


class HarnessAssertion(NamedTuple):
    file: str
    line: int
    description: str

    @property
    def where(self) -> str:
        return f"{self.file}:{self.line}"

    def describe(self) -> str:
        return f"{self.where} ({self.description})"


@dataclass(frozen=True)
class HarnessUnit:
    path: str
    headers: frozenset[str]
    functions: frozenset[str]
    text: str

    @classmethod
    def build(cls, path: str, headers: Sequence[str], symbols: SymbolTable, text: str) -> HarnessUnit:
        functions = frozenset(symbol.name for symbol in symbols.values() if symbol.type_id == CODE_TYPE_ID and symbol.has_value)
        return cls(posixpath.normpath(path), frozenset(map(posixpath.normpath, headers)), functions, text)

    def owns(self, location: Location) -> bool:
        file = posixpath.normpath(location.file or "")
        return file == self.path or (file in self.headers and without_link_suffix(location.function or "") in self.functions)


@dataclass(frozen=True)
class AssertionReach:
    reached: tuple[HarnessAssertion, ...]
    meant_unreachable: tuple[HarnessAssertion, ...]
    undecided: tuple[HarnessAssertion, ...]
    unreached: tuple[HarnessAssertion, ...]

    def details(self) -> dict:
        return {
            "reached": len(self.reached),
            "meant_unreachable": [item.where for item in self.meant_unreachable],
            "unreached": [item.where for item in self.unreached],
        }


def _located(result: dict) -> tuple[HarnessAssertion, Location] | None:
    location = location_from_cbmc(result.get("sourceLocation"))
    if location is None or not location.file or location.line is None:
        return None
    return HarnessAssertion(posixpath.normpath(location.file), location.line, str(result.get("description"))), location


def _listed(verify_results: Sequence[dict], unit: HarnessUnit) -> Counter[HarnessAssertion]:
    listed: Counter[HarnessAssertion] = Counter()
    for result in verify_results:
        located = _located(result)
        is_assertion = property_class(result.get("property"), result.get("description")) == HARNESS_ASSERTION_CLASS
        if located is not None and is_assertion and unit.owns(located[1]):
            listed[located[0]] += 1
    return listed


def _with_status(cover_results: Sequence[dict], status: str) -> Counter[HarnessAssertion]:
    located = (_located(result) for result in cover_results if result.get("status") == status)
    return Counter(item[0] for item in located if item is not None)


def _message(literals: str) -> str:
    return "".join(_ESCAPE_RE.sub(r"\1", literal[1:-1]) for literal in _LITERAL_RE.findall(literals))


def _constant_false_calls(text: str) -> frozenset[HarnessAssertion]:
    origins = origin_lines(text)
    calls = set()
    for match in _CONSTANT_FALSE_CALL_RE.finditer(text):
        first = text.count("\n", 0, match.start())
        message = _message(match["message"])
        spanned = origins[first : first + match.group().count("\n") + 1]
        calls |= {HarnessAssertion(origin.file, origin.line, message) for origin in spanned if origin is not None}
    return frozenset(calls)


def _constant_false_test(unit: HarnessUnit) -> Callable[[HarnessAssertion], bool]:
    calls = _constant_false_calls(unit.text)
    return lambda item: item in calls or _CONSTANT_FALSE_ASSERT_RE.fullmatch(item.description) is not None


def judge_assertions(verify_results: Sequence[dict], cover_results: Sequence[dict], unit: HarnessUnit) -> AssertionReach:
    reached_count, undecided_count = (_with_status(cover_results, status) for status in (PROPERTY_VIOLATED, UNDECIDED_GOAL))
    is_constant_false = _constant_false_test(unit)
    reached, meant_unreachable, undecided, unreached = [], [], [], []
    for item, copies in sorted(_listed(verify_results, unit).items()):
        if reached_count[item] >= (copies if item.file == unit.path else 1):
            reached.append(item)
        elif is_constant_false(item):
            meant_unreachable.append(item)
        elif undecided_count[item]:
            undecided.append(item)
        else:
            unreached.append(item)
    return AssertionReach(tuple(reached), tuple(meant_unreachable), tuple(undecided), tuple(unreached))


def unreached_failures(unreached: Sequence[HarnessAssertion], raw_ref: str) -> list[FailureReport]:
    failures = []
    for item in unreached:
        failure = FailureReport(
            id=f"{VACUITY_ID_PREFIX}assertion@{item.where} {item.description}",
            kind="vacuity",
            tool=TOOL,
            description=f"harness assertion `{item.description}` {NOT_SHOWN_REACHED}",
            location=Location(file=item.file, line=item.line),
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
