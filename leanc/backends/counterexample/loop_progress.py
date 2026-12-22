from __future__ import annotations

import json
import re
from itertools import pairwise
from typing import Any

from leanc.backends.counterexample.json_fields import as_dict
from leanc.backends.counterexample.trace import failure_index, function_id, steps_of

CALL_STEP = "function-call"
RETURN_STEP = "function-return"
LOOP_HEAD_STEP = "loop-head"
LOCATION_STEP = "location-only"
UNKNOWN_VALUE = "unknown"

_RETURN_TEMPORARY_RE = re.compile(r"^return_value_(?P<function>\w+)")

_Writes = list[tuple[str, str]]


def _place(owner: dict) -> tuple:
    location = as_dict(owner.get("sourceLocation"))
    return location.get("file"), location.get("function"), location.get("line")


def _own_frame(steps: list[dict]) -> list[tuple[int, dict]]:
    frame = []
    depth = 0
    for index in range(len(steps) - 1, -1, -1):
        kind = steps[index].get("stepType")
        if kind == RETURN_STEP:
            depth += 1
        elif kind == CALL_STEP:
            if depth == 0:
                break
            depth -= 1
        elif depth == 0:
            frame.append((index, steps[index]))
    return frame[::-1]


def _iteration_bounds(steps: list[dict], loop: tuple) -> list[int]:
    marks: dict[str, list[int]] = {LOOP_HEAD_STEP: [], LOCATION_STEP: []}
    for index, step in _own_frame(steps):
        kind = str(step.get("stepType"))
        if kind in marks and _place(step) == loop:
            marks[kind].append(index)
    heads = marks[LOOP_HEAD_STEP]
    return [*heads, len(steps)] if heads else marks[LOCATION_STEP]


def _writes(steps: list[dict]) -> _Writes | None:
    called = {function_id(step) for step in steps if step.get("stepType") == CALL_STEP}
    writes = []
    for step in steps:
        if step.get("stepType") != "assignment":
            continue
        target = str(step.get("lhs"))
        value = json.dumps(step.get("value"), sort_keys=True)
        returned = _RETURN_TEMPORARY_RE.match(target)
        if f'"{UNKNOWN_VALUE}"' in value or (returned and returned.group("function") not in called):
            return None
        writes.append((target, value))
    return writes


def repeated_iterations(unwinding_result: Any) -> int:
    result = as_dict(unwinding_result)
    trace = steps_of(result.get("trace"))
    steps = trace[: failure_index(trace, result.get("property"))]
    bounds = _iteration_bounds(steps, _place(result))
    iterations = [_writes(steps[start:end]) for start, end in pairwise(bounds)]
    repeated = 0
    for iteration, before_it in pairwise(reversed(iterations)):
        if iteration is None or iteration != before_it:
            break
        repeated += 1
    return repeated
