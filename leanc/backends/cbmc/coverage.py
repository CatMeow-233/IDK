from __future__ import annotations

from typing import Any

from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED, CbmcOutput
from leanc.backends.cbmc.symbol_table import without_link_suffix
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location

MAX_LINE_RANGE_SPAN = 100_000
SATISFIED_GOAL = "satisfied"
UNSATISFIED_GOAL = "failed"
UNDECIDED_GOAL = "UNDECIDED"


def _assertion_status(goal: dict, solver_reported_errors: bool) -> str:
    status = goal.get("status")
    if status == SATISFIED_GOAL:
        return PROPERTY_VIOLATED
    return PROPERTY_HOLDS if status == UNSATISFIED_GOAL and not solver_reported_errors else UNDECIDED_GOAL


def assertion_goals_as_results(output: CbmcOutput) -> list[dict]:
    return [
        {**goal, "property": goal.get("goal"), "status": _assertion_status(goal, bool(output.errors))}
        for goal in output.goals or []
    ]


def _parse_line_numbers(line_spec: Any) -> set[int]:
    lines: set[int] = set()
    for raw_part in str(line_spec or "").split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            first, _, last = part.partition("-")
            if first.strip().isdigit() and last.strip().isdigit():
                low, high = int(first), int(last)
                if 0 <= high - low <= MAX_LINE_RANGE_SPAN:
                    lines.update(range(low, high + 1))
        elif part.isdigit():
            lines.add(int(part))
    return lines


def _goal_lines(goal: dict, file: str, location: Location | None) -> set[int]:
    lines: set[int] = set()
    basic_block_lines = goal.get("basicBlockLines")
    if isinstance(basic_block_lines, dict):
        per_file = basic_block_lines.get(file)
        if isinstance(per_file, dict):
            for line_spec in per_file.values():
                lines |= _parse_line_numbers(line_spec)
    if not lines and location is not None and location.line is not None:
        lines.add(location.line)
    return lines


def coverage_by_file(goals: list[dict], files: list[str]) -> dict[str, dict]:
    stats: dict[str, dict] = {file: {"goals": 0, "covered": 0, "uncovered_lines": []} for file in files}
    covered_lines: dict[str, set[int]] = {file: set() for file in files}
    uncovered_lines: dict[str, set[int]] = {file: set() for file in files}
    for goal in goals:
        location = location_from_cbmc(goal.get("sourceLocation"))
        file = location.file if location else None
        if file not in stats:
            continue
        lines = _goal_lines(goal, file, location)
        stats[file]["goals"] += 1
        if str(goal.get("status", "")).lower() == SATISFIED_GOAL:
            stats[file]["covered"] += 1
            covered_lines[file] |= lines
        else:
            uncovered_lines[file] |= lines
    for file in files:
        stats[file]["uncovered_lines"] = sorted(uncovered_lines[file] - covered_lines[file])
    return stats


def _function_of(goal: dict) -> tuple[str, str] | None:
    location = location_from_cbmc(goal.get("sourceLocation"))
    if location is None or not location.file or not location.function:
        return None
    return location.file, without_link_suffix(location.function)


def unreached_code(goals: list[dict], files: list[str]) -> dict[str, dict]:
    functions = {function for goal in goals if (function := _function_of(goal)) is not None}
    entered = {_function_of(goal) for goal in goals if goal.get("status") == SATISFIED_GOAL}
    stats = coverage_by_file([goal for goal in goals if _function_of(goal) in entered], files)
    unreached = {
        file: {
            "functions": sorted(name for source, name in functions - entered if source == file),
            "lines": stats[file]["uncovered_lines"],
        }
        for file in files
    }
    return {file: entry for file, entry in unreached.items() if entry["functions"] or entry["lines"]}
