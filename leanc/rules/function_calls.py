from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.clang_nodes import CALL, REFERENCE, called_function, inner, nodes
from leanc.rules.clang_tree import without_casts

__all__ = ["ANY_FUNCTION", "callees", "function_calls", "runs_inside_itself"]

ANY_FUNCTION, CALLS = "", " calls "


def _calls(root: dict) -> Iterator[tuple[str, str]]:
    for declaration in inner(root):
        caller, code = declaration["name"] if declaration["kind"] == FUNCTION_DECL else ANY_FUNCTION, list(nodes(declaration))
        called = {id(without_casts(inner(call)[0])): called_function(call) or ANY_FUNCTION for call in code if call["kind"] == CALL}
        for node in code:
            if id(node) in called:
                yield caller, called[id(node)]
            elif node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL:
                yield from ((user, node["referencedDecl"]["name"]) for user in (caller, ANY_FUNCTION))


def function_calls(root: dict) -> frozenset[str]:
    return frozenset(f"{caller}{CALLS}{function}" for caller, function in _calls(root))


def callees(calls: Iterable[str]) -> defaultdict[str, set[str]]:
    called: defaultdict[str, set[str]] = defaultdict(set)
    for caller, _, function in (call.partition(CALLS) for call in calls):
        called[caller].add(function)
    return called


def runs_inside_itself(function: str, called: defaultdict[str, set[str]]) -> bool:
    reached: set[str] = set()
    pending = [function]
    while pending and function not in reached:
        new = called[pending.pop()] - reached
        reached |= new
        pending += new
    return function in reached
