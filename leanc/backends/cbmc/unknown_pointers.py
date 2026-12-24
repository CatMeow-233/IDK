from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.foundation.models import Diagnostic
from leanc.rules.address_values import POINTER_TO_INTEGER
from leanc.rules.clang_nodes import CALL, Unit, called_function, inner, nodes, type_text
from leanc.rules.harness_assumptions import ASSUME_BUILTINS
from leanc.rules.pointer_checks import compares_objects

__all__ = ["UNKNOWN_POINTERS_DETAIL", "UNKNOWN_POINTER_RULE_ID", "unknown_pointer_diagnostic", "unknown_pointers"]

UNKNOWN_POINTERS_DETAIL = "unknown_pointers"
UNKNOWN_POINTER_RULE_ID = "unknown-pointer"
CPROVER_PREFIX = "__CPROVER_"
TARGETS_KEY, POINTER_KEY = "PointsToSet", "Pointer"
NULL_TARGET = "object_descriptor(NULL-object, "
NULL_AFTER_ANY_CHANGE = f"{NULL_TARGET}unknown)"
UNKNOWN_TARGET_RE = re.compile(r"unknown|object_descriptor\((?:integer_address,.*|[^,]*\$object[!@#\d]*,.*)\)")
RENAMING_RE = re.compile(r"[!@#]\d+")
SCOPE_RE = re.compile(r"\b(\w+)::(?:\$?\w+::)*")
MAX_POINTER_CHARS = 80
UNKNOWN_OBJECT = (
    "CBMC drops a store through a pointer when it does not know the object behind it; the value of the pointer is arbitrary and only a "
    "condition chooses the object; assign the pointer instead, for example `view.cell = nondet_bool() ? first : second;`"
)


def _shown(pointer: str) -> str:
    scope = SCOPE_RE.search(pointer)
    name = SCOPE_RE.sub("", RENAMING_RE.sub("", pointer)).replace("..", ".").replace("[[", "[").replace("]]", "]")
    return name[:MAX_POINTER_CHARS] + (f" in {scope[1]}()" if scope else "")


def _is_unknown(target: str) -> bool:
    return UNKNOWN_TARGET_RE.fullmatch(target) is not None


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


def _object_may_be_missing(targets: Sequence[str], *, chosen: bool, from_arbitrary_states: bool) -> bool:
    if all(_is_null(target) or _is_unknown(target) for target in targets):
        return not targets or any(map(_is_unknown, targets))
    if not any(map(_is_unknown, targets)):
        return False
    return chosen or (from_arbitrary_states and NULL_AFTER_ANY_CHANGE not in targets)


def unknown_pointers(messages: Iterable[dict], units: Sequence[Unit] | None, *, from_arbitrary_states: bool = False) -> list[str]:
    chosen = units is None or _an_assumption_chooses_a_pointer(units)
    reported = [message for message in messages if TARGETS_KEY in message]
    return sorted(
        {
            _shown(message[POINTER_KEY])
            for message in reported
            if _object_may_be_missing(message[TARGETS_KEY], chosen=chosen, from_arbitrary_states=from_arbitrary_states)
        }
    )


def unknown_pointer_diagnostic(pointers: Sequence[str]) -> Diagnostic:
    more = f" (+{len(pointers) - MAX_LISTED_ITEMS} more)" if len(pointers) > MAX_LISTED_ITEMS else ""
    message = f"no known object behind {', '.join(pointers[:MAX_LISTED_ITEMS])}{more}: {UNKNOWN_OBJECT}"
    return Diagnostic(tool=TOOL, rule_id=UNKNOWN_POINTER_RULE_ID, severity="warning", message=message)
