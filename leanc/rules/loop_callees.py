from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence

from leanc.lang.clang_ast import FUNCTION_DECL, KIND_KEY, NAME_KEY
from leanc.rules import clang_tree
from leanc.rules.clang_nodes import CALL, REFERENCE, Unit, called_function, inner, nodes

__all__ = ["LOOPS", "functions_loops_may_run", "functions_loops_run", "functions_main_may_run"]

MAIN = "main"
LOOPS = frozenset({"ForStmt", "WhileStmt", "DoStmt"})


def _function_names(found: Iterable[dict]) -> set[str]:
    named = [node["referencedDecl"] for node in found if node[KIND_KEY] == REFERENCE]
    return {declaration[NAME_KEY] for declaration in named if declaration.get(KIND_KEY) == FUNCTION_DECL}


def _parts_but_a_named_callee(node: dict) -> list[dict]:
    parts = inner(node)
    return parts[1:] if node[KIND_KEY] == CALL and called_function(node) is not None else parts


def _called_through_a_pointer(part: dict) -> bool:
    return any(node[KIND_KEY] == CALL and called_function(node) is None for node in nodes(part))


def _functions_passed_on(units: Sequence[Unit]) -> set[str]:
    return _function_names(node for unit in units for part in unit.declarations for node in clang_tree.nodes(part, _parts_but_a_named_callee))


def _functions_run_from(starts: Iterable[dict], units: Sequence[Unit]) -> frozenset[str]:
    bodies: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        for name, definition in unit.functions.items():
            bodies[name].append(definition)
    passed_on, pending = _functions_passed_on(units), list(starts)
    run: set[str] = set()
    while pending:
        part = pending.pop()
        found = _function_names(nodes(part)) | (passed_on if _called_through_a_pointer(part) else set())
        pending += [body for name in found - run for body in bodies.get(name, [])]
        run |= found
    return frozenset(run)


def functions_loops_run(parts: Iterable[dict], units: Sequence[Unit]) -> frozenset[str]:
    return _functions_run_from((node for part in parts for node in nodes(part) if node[KIND_KEY] in LOOPS), units)


def functions_loops_may_run(units: Sequence[Unit], with_loops: Collection[str]) -> frozenset[str]:
    return functions_loops_run((part for unit in units if unit.name in with_loops for part in unit.declarations), units)


def functions_main_may_run(units: Sequence[Unit]) -> frozenset[str]:
    starts = _functions_passed_on(units) | {MAIN}
    return _functions_run_from([unit.functions[name] for unit in units for name in starts & unit.functions.keys()], units) | starts
