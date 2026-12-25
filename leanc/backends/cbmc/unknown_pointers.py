from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.backends.cbmc.library_models import MEMORY_HELPER_PREFIX
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.address_values import POINTER_TO_INTEGER
from leanc.rules.clang_nodes import CALL, LOAD, Unit, called_function, inner, nodes, type_text
from leanc.rules.harness_assumptions import ASSUME_BUILTINS
from leanc.rules.pointer_checks import INTEGER_TO_POINTER, compares_objects
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK

__all__ = [
    "UNKNOWN_POINTERS_DETAIL", "UNKNOWN_POINTER_RULE_ID", "pointers_made_from_integers", "unknown_pointer_diagnostic", "unknown_pointers",
]

UNKNOWN_POINTERS_DETAIL = "unknown_pointers"
UNKNOWN_POINTER_RULE_ID = "unknown-pointer"
CPROVER_PREFIX = "__CPROVER_"
TARGETS_KEY, POINTER_KEY = "PointsToSet", "Pointer"
NULL_TARGET = "object_descriptor(NULL-object, "
ANY_OBJECT = "unknown"
UNKNOWN_TARGET_RE = re.compile(r"unknown|object_descriptor\((?:integer_address,.*|[^,]*\$object[!@#\d]*,.*)\)")
CHECKED_POINTER_RE = re.compile(
    rf"(?:cast\()*(?:{KNOWN_OBJECT_CHECK}|(?P<function>\w+))::(?(function)\$tmp::tmp_statement_expression(?:\$\d+)?|1::(?:first|second))"
    r"!\d+@\d+(?:, [^()]*\))*(?: \+ .*)?"
)
PLACE_IN_AN_OBJECT_RE = re.compile(r"object_descriptor\(.*, -?[1-9]\d*\)")
RENAMING_RE = re.compile(r"[!@#]\d+")
SCOPE_RE = re.compile(r"\b(\w+)::(?:\$?\w+::)*")
MAX_POINTER_CHARS = 80
GIVEN_TO_A_MEMORY_FUNCTION = "a pointer that a memory function such as memcpy() gets"
MADE_FROM_AN_INTEGER = "a pointer made from an integer in {function}()"
UNKNOWN_OBJECT = (
    "CBMC drops a store through a pointer when it does not know every object the pointer may have; assign the pointer instead of choosing "
    "its object by a condition, for example `view.cell = nondet_bool() ? first : second;`, and give it a value where it is declared, for "
    "example 0"
)


def _shown(pointer: str) -> str:
    if _is_a_memory_helper(pointer):
        return GIVEN_TO_A_MEMORY_FUNCTION
    scope = SCOPE_RE.search(pointer)
    name = SCOPE_RE.sub("", RENAMING_RE.sub("", pointer)).replace("$object..", "->").replace("..", ".").replace("[[", "[").replace("]]", "]")
    return name[:MAX_POINTER_CHARS] + (f" in {scope[1]}()" if scope else "")


def _is_a_memory_helper(pointer: str) -> bool:
    scope = SCOPE_RE.search(pointer)
    return scope is not None and scope[1].startswith(MEMORY_HELPER_PREFIX)


def _is_unknown(target: str) -> bool:
    return UNKNOWN_TARGET_RE.fullmatch(target) is not None


def _has_a_check(pointer: str, targets: Sequence[str], functions: Collection[str]) -> bool:
    checked = CHECKED_POINTER_RE.fullmatch(pointer)
    if checked is None or not any(target == ANY_OBJECT or _is_null(target) for target in targets):
        return False
    return checked["function"] in functions if checked["function"] else not any(map(PLACE_IN_AN_OBJECT_RE.fullmatch, targets))


def _is_null(target: str) -> bool:
    return target.startswith(NULL_TARGET)


def _looks_at_an_address(node: dict) -> bool:
    if node["kind"] == CALL:
        name = called_function(node)
        return name is None or (name.startswith(CPROVER_PREFIX) and any("*" in type_text(argument) for argument in inner(node)[1:]))
    return compares_objects(node) or node.get("castKind") == POINTER_TO_INTEGER


def _an_assumption_chooses_a_pointer(units: Sequence[Unit]) -> bool:
    bodies: dict[str, list[dict]] = {}
    for unit in units:
        for name, body in unit.functions.items():
            bodies.setdefault(name, []).append(body)
    pending = [
        argument
        for unit in units
        for node in unit.nodes()
        if node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS
        for argument in inner(node)[1:]
    ]
    while pending:
        for node in nodes(pending.pop()):
            if _looks_at_an_address(node):
                return True
            if node["kind"] == CALL:
                pending += bodies.pop(called_function(node), [])
    return False


def _object_may_be_missing(pointer: str, targets: Sequence[str], *, chosen: bool) -> bool:
    if any(map(_is_unknown, targets)):
        return chosen or all(_is_null(target) or _is_unknown(target) for target in targets)
    return not targets and not _is_a_memory_helper(pointer)


def pointers_made_from_integers(units: Iterable[Unit]) -> Iterator[str]:
    for unit in units:
        for function, body in unit.functions.items():
            for node in nodes(body):
                if node.get("castKind") == INTEGER_TO_POINTER and any(part["kind"] == CALL or part.get("castKind") == LOAD for part in nodes(node)):
                    yield MADE_FROM_AN_INTEGER.format(function=function)


def unknown_pointers(messages: Iterable[dict], units: Sequence[Unit] | None, *, has_checks: bool = False) -> list[str]:
    chosen = has_checks or units is None or _an_assumption_chooses_a_pointer(units)
    checked = {name for unit in units for name in unit.functions} if has_checks and units else frozenset()
    accesses = [(message[POINTER_KEY], message[TARGETS_KEY]) for message in messages if TARGETS_KEY in message]
    dereferenced = {
        _shown(pointer)
        for pointer, targets in accesses
        if _object_may_be_missing(pointer, targets, chosen=chosen) and not (has_checks and _has_a_check(pointer, targets, checked))
    }
    return sorted(dereferenced.union(pointers_made_from_integers(units or ()) if chosen else ()))


def _listed(items: Sequence[str]) -> str:
    more = f" (+{len(items) - MAX_LISTED_ITEMS} more)" if len(items) > MAX_LISTED_ITEMS else ""
    return ", ".join(items[:MAX_LISTED_ITEMS]) + more


def unknown_pointer_diagnostic(pointers: Sequence[str], places: Sequence[Location] = ()) -> Diagnostic:
    lines = list(dict.fromkeys(place.short() for place in places))
    used = f", used at {_listed(lines)}" if lines else ""
    message = f"no known object behind {_listed(pointers)}{used}: {UNKNOWN_OBJECT}"
    return Diagnostic(
        tool=TOOL, rule_id=UNKNOWN_POINTER_RULE_ID, severity="warning", message=message, location=places[0] if places else None
    )
