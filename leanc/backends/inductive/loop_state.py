from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Sequence

from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, Symbol, SymbolTable, is_constant_type
from leanc.backends.inductive.problems import BuildProblem, inconclusive
from leanc.backends.inductive.symbols import POINTEE_OBJECT_SUFFIX
from leanc.foundation.models import Location
from leanc.foundation.reasons import Reason
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, VAR_DECL
from leanc.rules.clang_nodes import PARAMETER_DECL, Unit
from leanc.rules.loop_callees import functions_loops_may_run

__all__ = ["LOOP_STATE_DETAIL", "unchecked_loop_state"]

LOOP_STATE_DETAIL = "unchecked_loop_state"
PREFIXES_DFCC_SKIPS = ("nondet", "__VERIFIER")
NAMES_DFCC_SKIPS = frozenset({"_assert", "_wassert"})
SUMMARY = "CBMC does not see every object that an iteration of a contracted loop changes, so its proof of the loop would cover too few states"
STATIC_LOCAL = (
    "{function}(), which a contracted loop calls, keeps the static local variable {variable}: declare it at file scope, and list it "
    "in the assigns clause of every loop that changes it"
)
SKIPPED_FUNCTION = (
    "a contracted loop calls {function}(), and CBMC does not check what a function writes that is named "
    + ", ".join([*(f"{prefix}..." for prefix in PREFIXES_DFCC_SKIPS), *sorted(NAMES_DFCC_SKIPS)])
    + ": rename it"
)
SKIPPED_OBJECT = "CBMC does not check writes to {variable}, because its name ends with " + POINTEE_OBJECT_SUFFIX + ": rename it"

Place = tuple[Location, str]


def _is_changing_static_local(symbol: Symbol) -> bool:
    is_object = symbol.static_lifetime and not symbol.is_type and symbol.type_id != CODE_TYPE_ID
    return is_object and symbol.function is not None and symbol.real_file and not is_constant_type(symbol.type_node)


def _is_skipped_function(symbol: Symbol) -> bool:
    is_defined = symbol.type_id == CODE_TYPE_ID and symbol.has_value and symbol.real_file
    return is_defined and (symbol.base_name.startswith(PREFIXES_DFCC_SKIPS) or symbol.base_name in NAMES_DFCC_SKIPS)


def _callee_problem(symbol: Symbol, run_by_loops: Collection[str]) -> str | None:
    if _is_changing_static_local(symbol) and symbol.function in run_by_loops:
        return STATIC_LOCAL.format(function=symbol.function, variable=symbol.scoped_name)
    if _is_skipped_function(symbol) and symbol.base_name in run_by_loops:
        return SKIPPED_FUNCTION.format(function=symbol.base_name)
    return None


def _in_callees(table: SymbolTable, run_by_loops: Collection[str]) -> Iterator[Place]:
    for symbol in table.values():
        problem = _callee_problem(symbol, run_by_loops)
        if problem is not None:
            yield Location(file=symbol.file, line=int(symbol.line) if symbol.line else None), problem


def _skipped_objects(units: Iterable[Unit]) -> Iterator[Place]:
    for unit in units:
        for node in unit.nodes():
            if node[KIND_KEY] in (VAR_DECL, PARAMETER_DECL) and str(node.get(NAME_KEY)).endswith(POINTEE_OBJECT_SUFFIX):
                file, line = node[PLACE_KEY]
                yield Location(file=file, line=line), SKIPPED_OBJECT.format(variable=node[NAME_KEY])


def unchecked_loop_state(table: SymbolTable, units: Sequence[Unit], with_loops: Collection[str]) -> BuildProblem | None:
    run_by_loops = functions_loops_may_run(units, with_loops)
    found = sorted((*_in_callees(table, run_by_loops), *_skipped_objects(units)), key=lambda item: (item[0].short(), item[1]))
    if not found:
        return None
    details = [f"{location.short()}: {problem}" for location, problem in found]
    return inconclusive(Reason.GATE_INCONCLUSIVE, SUMMARY, details, found[0][0])
