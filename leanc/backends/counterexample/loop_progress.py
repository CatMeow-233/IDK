from __future__ import annotations

import json
from collections.abc import Collection
from itertools import pairwise
from typing import Any

from leanc.backends.counterexample.json_fields import as_dict
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.backends.counterexample.trace import failure_index, steps_of

CALL_STEP = "function-call"
RETURN_STEP = "function-return"
LOOP_HEAD_STEP = "loop-head"
LOCATION_STEP = "location-only"
UNKNOWN_VALUE = '"unknown"'

_Writes = list[tuple[str, str]]


def _place(owner: dict) -> tuple:
    location = as_dict(owner.get("sourceLocation"))
    return location.get("file"), location.get("function"), location.get("line")


def _failing_frame(steps: list[dict]) -> list[tuple[int, dict]]:
    frames: list[list[tuple[int, dict]]] = [[]]
    for index, step in enumerate(steps):
        kind = step.get("stepType")
        if kind == CALL_STEP:
            frames.append([])
        elif kind == RETURN_STEP:
            frames = frames[:-1] or [[]]
        else:
            frames[-1].append((index, step))
    return frames[-1]


def _iteration_bounds(steps: list[dict], loop: tuple) -> list[int]:
    marks: dict[str, list[int]] = {LOOP_HEAD_STEP: [], LOCATION_STEP: []}
    for index, step in _failing_frame(steps):
        kind = str(step.get("stepType"))
        if kind in marks and _place(step) == loop:
            marks[kind].append(index)
    heads = marks[LOOP_HEAD_STEP]
    return [*heads, len(steps)] if heads else marks[LOCATION_STEP]


def _writes(steps: list[dict], editable: Collection[str]) -> _Writes | None:
    writes = []
    for step in steps:
        location = location_from_cbmc(step.get("sourceLocation"))
        outside = location is not None and location.file not in editable
        value = json.dumps(step.get("value"), sort_keys=True)
        if outside or UNKNOWN_VALUE in value:
            return None
        if step.get("stepType") == "assignment":
            writes.append((str(step.get("lhs")), value))
    return writes


def repeated_iterations(unwinding_result: Any, editable: Collection[str]) -> int:
    result = as_dict(unwinding_result)
    trace = steps_of(result.get("trace"))
    steps = trace[: failure_index(trace, result.get("property"))]
    bounds = _iteration_bounds(steps, _place(result))
    last_first = reversed(list(pairwise(bounds)))
    iterations = (_writes(steps[start:end], editable) for start, end in last_first)
    repeated = 0
    for iteration, before_it in pairwise(iterations):
        if iteration is None or iteration != before_it:
            break
        repeated += 1
    return repeated
