from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass

from leanc.foundation.models import Location
from leanc.rules.harness_assumptions import ASSUME_SPELLINGS, spelled
from leanc.rules.unit_view import UnitView

__all__ = [
    "ASSIGNED_CONDITION_RULE_ID",
    "AssignedCondition",
    "assigned_condition_sites",
    "assigned_conditions_text",
    "refused_conditions",
]

ASSIGNED_CONDITION_RULE_ID = "harness-condition-assigns"
CHECK_BUILTINS = ("__CPROVER_assert", "__CPROVER_precondition", "__CPROVER_postcondition", "__CPROVER_cover")
CONDITION_SPELLINGS = {**ASSUME_SPELLINGS, **{name: name for name in CHECK_BUILTINS}}
GROUP_OPEN = "("
EXTENSION_PREFIX = "__extension__"
MAX_LISTED_CONDITIONS = 3
ASSIGNED_CONDITION_CONSEQUENCE = (
    "such an assignment changes the object and compares nothing; write == if a comparison is meant, otherwise assign in "
    "a statement of its own or compare the assigned value explicitly, as in (x = f()) != 0"
)
_FIRST_LOW_PRECEDENCE_OPERATOR_RE = re.compile(r"[?,]|(?P<assignment>(?:<<|>>|[-+*/%&|^])=(?!=)|(?<![=!<>])=(?!=))")


@dataclass(frozen=True)
class AssignedCondition:
    location: Location | None
    text: str

    def detail(self) -> dict[str, object]:
        return {"location": self.location.model_dump(mode="json") if self.location else None, "text": self.text}

    def describe(self) -> str:
        return f"{self.location.short() if self.location else 'unlocated'}: {self.text}"


def _outside_groups(view: UnitView, start: int, end: int) -> str:
    pieces: list[str] = []
    position = start
    while position < end:
        close = view.pairs.get(position)
        pieces.append(view.code[position] if close is None else " " * (close + 1 - position))
        position = position + 1 if close is None else close + 1
    return "".join(pieces)


def _without_parentheses(view: UnitView, start: int, end: int) -> tuple[int, int]:
    while True:
        text = view.code[start:end]
        first = start + len(text) - len(text.lstrip())
        if view.code.startswith(EXTENSION_PREFIX, first):
            start = first + len(EXTENSION_PREFIX)
            continue
        last = start + len(text.rstrip()) - 1
        if view.code[first : first + 1] != GROUP_OPEN or view.pairs.get(first) != last:
            return start, end
        start, end = first + 1, last


def _is_assignment(view: UnitView, start: int, end: int) -> bool:
    outermost = _FIRST_LOW_PRECEDENCE_OPERATOR_RE.search(_outside_groups(view, *_without_parentheses(view, start, end)))
    return outermost is not None and outermost["assignment"] is not None


def assigned_condition_sites(pp: str, view: UnitView) -> list[AssignedCondition]:
    found = []
    for reference in view.references(tuple(CONDITION_SPELLINGS)):
        opening = view.call_open(reference.end)
        close = None if opening is None else view.pairs.get(opening)
        if opening is None or close is None:
            continue
        start = opening + 1
        end = start + len(_outside_groups(view, start, close).partition(",")[0])
        if _is_assignment(view, start, end):
            origin = view.origin(reference.start)
            location = Location(file=origin.file, line=origin.line) if origin else None
            found.append(AssignedCondition(location, f"{CONDITION_SPELLINGS[reference.name]}({spelled(pp, start, end)})"))
    return found


def refused_conditions(found: Iterable[AssignedCondition], editable: Iterable[str]) -> list[AssignedCondition]:
    files = frozenset(posixpath.normpath(rel) for rel in editable)
    refused: dict[tuple[str | None, int | None], AssignedCondition] = {}
    for item in found:
        file = item.location.file if item.location else None
        if file is not None and posixpath.normpath(file) in files:
            continue
        refused.setdefault((file, item.location.line if item.location else None), item)
    return list(refused.values())


def assigned_conditions_text(conditions: list[AssignedCondition]) -> str:
    shown = "; ".join(item.describe() for item in conditions[:MAX_LISTED_CONDITIONS])
    more = f" (+{len(conditions) - MAX_LISTED_CONDITIONS} more)" if len(conditions) > MAX_LISTED_CONDITIONS else ""
    return (
        f"{len(conditions)} assignment(s) used as a condition or converted to _Bool outside the editable files "
        f"({shown}{more}): {ASSIGNED_CONDITION_CONSEQUENCE}"
    )
