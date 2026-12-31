from __future__ import annotations

from typing import Any

from leanc.backends.cbmc.symbol_table import without_link_suffix
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location

MAX_LINE_RANGE_SPAN = 100_000
SATISFIED_GOAL = "satisfied"
GOAL_OF_A_CONDITION = "condition '"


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


def goals_of_blocks(goals: list[dict]) -> list[dict]:
    return [goal for goal in goals if not str(goal.get("description")).startswith(GOAL_OF_A_CONDITION)]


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


def _goal_number(goal: dict) -> int:
    number = str(goal.get("goal")).rpartition(".")[2]
    return int(number) if number.isdecimal() else 0


def _unreached_lines(goals_of_function: list[dict], file: str) -> set[int]:
    reached: set[int] = set()
    unreached: set[int] = set()
    lines: set[int] = set()
    for goal in sorted(goals_of_function, key=_goal_number):
        lines = _goal_lines(goal, file, location_from_cbmc(goal.get("sourceLocation")))
        if goal.get("status") == SATISFIED_GOAL:
            reached |= lines
        else:
            unreached |= lines - reached
    closing_brace = max(lines, default=0)
    return unreached - ({closing_brace} & reached)


def entered_functions(goals: list[dict], files: list[str]) -> dict[tuple[str, str], bool]:
    entered: dict[tuple[str, str], bool] = {}
    for goal in goals:
        function = _function_of(goal)
        if function is not None and function[0] in files:
            entered[function] = entered.get(function, False) or goal.get("status") == SATISFIED_GOAL
    return entered


def unreached_code(goals: list[dict], files: list[str]) -> dict[str, dict]:
    unreached = {file: {"functions": [], "lines": set()} for file in files}
    goals_of: dict[tuple[str, str], list[dict]] = {}
    for goal in goals:
        function = _function_of(goal)
        if function is not None and function[0] in unreached:
            goals_of.setdefault(function, []).append(goal)
    for (file, name), goals_of_function in sorted(goals_of.items()):
        if any(goal.get("status") == SATISFIED_GOAL for goal in goals_of_function):
            unreached[file]["lines"] |= _unreached_lines(goals_of_function, file)
        else:
            unreached[file]["functions"].append(name)
    return {
        file: {"functions": entry["functions"], "lines": sorted(entry["lines"])}
        for file, entry in unreached.items()
        if entry["functions"] or entry["lines"]
    }
