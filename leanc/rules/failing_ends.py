from __future__ import annotations

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import CALL, REFERENCE, called_function, inner, nodes
from leanc.rules.clang_tree import MisreadCode, Wrap, source_offset, without_casts
from leanc.rules.inserted_checks import CHECKED_VALUE, REPORTED_FAILURE, UNREACHABLE_CODE, asserted_before, checked_value
from leanc.rules.library_models import ENDS_WITH_A_FAILURE, ENDS_WITH_A_STATUS

__all__ = ["CALLED_THROUGH_A_POINTER", "failing_ends"]

ENTRY_POINT, RETURN, NUMBER, SUCCESS = "main", "ReturnStmt", "IntegerLiteral", "0"
STATUS, IS_A_SUCCESS = "int", f"{CHECKED_VALUE} == 0"
UNREACHABLE = "__builtin_unreachable"
CALLED_THROUGH_A_POINTER = (
    "`{name}` is used as a value: where the program calls it through a pointer, CBMC ends the path and reports nothing; use the address of a "
    "function of your own that calls {name}()"
)


def _is_a_success(status: dict) -> bool:
    value = without_casts(status)
    return value["kind"] == NUMBER and value["value"] == SUCCESS


def _refuse_ends_as_values(root: dict, ends: frozenset[str]) -> None:
    called = {id(without_casts(inner(node)[0])) for node in nodes(root) if node["kind"] == CALL}
    for node in nodes(root):
        if node["kind"] == REFERENCE and node["referencedDecl"].get("name") in ends and node["referencedDecl"]["kind"] == FUNCTION_DECL:
            if id(node) not in called:
                raise MisreadCode(CALLED_THROUGH_A_POINTER.format(name=node["referencedDecl"]["name"]), source_offset(node))


def _checked_status(statuses: list[dict]) -> list[Wrap]:
    return [checked_value(status, STATUS, IS_A_SUCCESS, REPORTED_FAILURE) for status in statuses if not _is_a_success(status)]


def _checked_end(node: dict, ends: frozenset[str], *, ends_the_program: bool) -> list[Wrap]:
    if node["kind"] == RETURN and ends_the_program:
        return _checked_status(inner(node))
    function = called_function(node) if node["kind"] == CALL else None
    if function == UNREACHABLE:
        return [asserted_before(node, "0", UNREACHABLE_CODE)]
    if function in ends & ENDS_WITH_A_FAILURE:
        return [asserted_before(node, "0", REPORTED_FAILURE)]
    return _checked_status(inner(node)[1:2]) if function in ends & ENDS_WITH_A_STATUS else []


def failing_ends(root: dict) -> tuple[Wrap, ...]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
    own = {node["name"] for node in functions if any(part["kind"] == FUNCTION_BODY_KIND for part in inner(node))}
    ends = (ENDS_WITH_A_FAILURE | ENDS_WITH_A_STATUS) - own
    _refuse_ends_as_values(root, ends)
    parts = ((node, function["name"] == ENTRY_POINT) for function in functions for node in nodes(function))
    return tuple(wrap for node, is_in_main in parts for wrap in _checked_end(node, ends, ends_the_program=is_in_main))
