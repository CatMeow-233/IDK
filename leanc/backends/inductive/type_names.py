from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from leanc.backends.cbmc.symbol_table import IDENTIFIER_KEY, SymbolTable, named_sub, node_id
from leanc.backends.inductive.annotation import EditableUnit
from leanc.backends.inductive.problems import BuildProblem, tool_error
from leanc.backends.inductive.program import BuildMode, compile_editable, editable_stem, editable_tables, write_unit
from leanc.backends.inductive.steps import StepRun, ToolSteps
from leanc.foundation.reasons import Reason
from leanc.rules.loop_names import LoopNames

__all__ = ["CompiledUnits", "compile_with_own_types", "types_of_two_meanings"]

COMMENT, INCOMPLETE, NAMED, TYPE_NAME = "#", "incomplete", "namedSub", "#typedef"
USES_OF_TAGS = frozenset({"struct_tag", "union_tag", "c_enum_tag"})

Types = Mapping[str, Any]


class CompiledUnits(NamedTuple):
    paths: list[Path]
    tables: list[SymbolTable]
    with_written_types: list[SymbolTable] | None


def _types(table: SymbolTable) -> Types:
    return {name: symbol.type_node for name, symbol in table.items() if symbol.is_type and symbol.is_global_name}


def _without_comments(node: Any) -> Any:
    if isinstance(node, list):
        return [_without_comments(part) for part in node]
    if not isinstance(node, dict):
        return node
    return {key: _without_comments(part) for key, part in node.items() if not key.startswith(COMMENT)}


def _are_different(one: Any, other: Any) -> bool:
    if one == other or any(named_sub(node, INCOMPLETE) is not None for node in (one, other)):
        return False
    return _without_comments(one) != _without_comments(other)


def _used_types(node: Any) -> Iterator[str]:
    pending = [node]
    while pending:
        part = pending.pop()
        if isinstance(part, list):
            pending += part
        elif isinstance(part, dict):
            yield node_id(named_sub(part, TYPE_NAME)) or ""
            if node_id(part) in USES_OF_TAGS:
                yield node_id(named_sub(part, IDENTIFIER_KEY)) or ""
            pending += [part.get("sub"), *(sub for key, sub in (part.get(NAMED) or {}).items() if not key.startswith(COMMENT))]


def types_of_two_meanings(table: SymbolTable, others: Sequence[SymbolTable]) -> frozenset[str]:
    own = _types(table)
    found = {name for other in map(_types, others) for name in own.keys() & other.keys() if _are_different(own[name], other[name])}
    uses = {name: frozenset(_used_types(node)) for name, node in own.items()} if found else {}
    while more := {name for name, used in uses.items() if name not in found and not used.isdisjoint(found)}:
        found |= more
    return frozenset(found)


def compile_with_own_types(
    steps: ToolSteps, mode: BuildMode, directory: Path, units: Sequence[tuple[EditableUnit, str]], names: LoopNames, harness: SymbolTable,
    with_loops: Collection[str], compiles: list[StepRun],
) -> CompiledUnits | BuildProblem:
    editable = [write_unit(directory, editable_stem(unit.index), names.with_own_types(unit.rel, text)) for unit, text in units]
    problem = compile_editable(steps, mode, editable, bool(with_loops), compiles)
    if problem is not None:
        if mode is BuildMode.VACUITY and problem.reason is Reason.CONTRACT_REJECTED:
            return tool_error(f"the vacuity build failed after the verify build succeeded: {problem.summary}")
        return problem
    tables = editable_tables(steps, mode, editable, compiles)
    if isinstance(tables, BuildProblem):
        return tables
    if names.types:
        return CompiledUnits(editable, tables, None)
    for (unit, _), table in zip(units, tables):
        names.give_own_types(unit.rel, types_of_two_meanings(table, [harness, *tables]) if unit.rel in with_loops else ())
    if not names.types:
        return CompiledUnits(editable, tables, tables)
    renamed = compile_with_own_types(steps, mode, directory, units, names, harness, with_loops, compiles)
    return renamed if isinstance(renamed, BuildProblem) else renamed._replace(with_written_types=tables)
