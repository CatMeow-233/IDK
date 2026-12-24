from __future__ import annotations

import re

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.clang_tree import CASTS, PARENTHESES, RefusedCode, children, nodes, shown_code, source_offset, spelled_type, typedefs_of

__all__ = ["CONVERTED_BY_CBMC", "NARROWED_BY_THE_FUNCTION", "refuse_unprototyped_calls"]

CALL = "CallExpr"
REFERENCE = "DeclRefExpr"
PARAMETER_DECL = "ParmVarDecl"
BODY = "CompoundStmt"
POINTER_MARK = "*"
TOOL_FUNCTION_PREFIXES = ("__builtin_", "__CPROVER_")
EMPTY_LIST = "empty"
CONVERTED_BY_CBMC = (
    "`{code}` calls a function whose parameters are not declared there: the build passes the arguments as they are, CBMC converts them to "
    "the types of the parameters; declare the function or the pointer with its parameter types"
)
NARROWED_BY_THE_FUNCTION = (
    "`{code}` calls a function in the old style with a parameter of type {type}: the build passes the argument as int or double and the "
    "function narrows it (300 becomes 0 as a _Bool), CBMC converts it at once; define the function with a prototype"
)
KEPT_WHEN_NARROWED = {"_Bool": frozenset({"_Bool"}), "float": frozenset({"float", "double"})}
IMPLICIT_CAST = "ImplicitCastExpr"
_LIST = rf"\((?P<{EMPTY_LIST}>\))?"
_LIST_OF_A_POINTER_RE = re.compile(rf"[\w$\s*]*+(?:\(\*\s*)+\){_LIST}")
_LIST_OF_A_FUNCTION_RE = re.compile(rf"(?!.*(?:typeof|_Atomic|__attribute__|\((?:unnamed|anonymous)))[\w$\s*]*+(?:\(\*\s*)*{_LIST}")


def _shows_parameters(spelled: str, parameter_list: re.Pattern[str] = _LIST_OF_A_FUNCTION_RE) -> bool:
    shown = parameter_list.match(spelled)
    return shown is not None and shown[EMPTY_LIST] is None


def _is_prototyped(callee_type: str, typedefs: dict[str, set[str]]) -> bool:
    named = typedefs.get(callee_type.removesuffix(POINTER_MARK).strip())
    if named is None:
        return _shows_parameters(callee_type, _LIST_OF_A_POINTER_RE)
    return all(map(_shows_parameters, named))


def _parameters_of_definitions(root: dict) -> dict[str, list[str]]:
    return {
        node["name"]: [spelled_type(part.get("type")) for part in children(node) if part["kind"] == PARAMETER_DECL]
        for node in nodes(root)
        if node["kind"] == FUNCTION_DECL and any(part["kind"] == BODY for part in children(node))
    }


def _written_type(argument: dict) -> str:
    while argument["kind"] == IMPLICIT_CAST or argument["kind"] == PARENTHESES:
        [argument] = children(argument)
    return spelled_type(argument.get("type"))


def _narrowed(parameters: list[str], arguments: list[dict]) -> str | None:
    pairs = zip(parameters, arguments)
    return next((kind for kind, argument in pairs if _written_type(argument) not in KEPT_WHEN_NARROWED.get(kind, {_written_type(argument)})), None)


def _named_function(callee: dict) -> dict | None:
    while callee["kind"] in CASTS or callee["kind"] == PARENTHESES:
        [callee] = children(callee)
    declared = callee.get("referencedDecl") if callee["kind"] == REFERENCE else None
    return declared if declared is not None and declared["kind"] == FUNCTION_DECL else None


def refuse_unprototyped_calls(root: dict, text: str) -> None:
    typedefs = typedefs_of(root)
    parameters = _parameters_of_definitions(root)
    for node in nodes(root):
        if node["kind"] != CALL:
            continue
        callee, *arguments = children(node)
        if not arguments or _is_prototyped(spelled_type(callee.get("type")), typedefs):
            continue
        function = _named_function(callee)
        name = "" if function is None else function["name"]
        is_converted = function is not None and _shows_parameters(spelled_type(function["type"]))
        passed = [spelled_type(argument.get("type")) for argument in arguments]
        narrowed = _narrowed(parameters.get(name, []), arguments)
        if is_converted and narrowed is not None:
            raise RefusedCode(NARROWED_BY_THE_FUNCTION.format(code=shown_code(text, node), type=narrowed), source_offset(node))
        if not (is_converted or name.startswith(TOOL_FUNCTION_PREFIXES) or parameters.get(name) == passed):
            raise RefusedCode(CONVERTED_BY_CBMC.format(code=shown_code(text, node)), source_offset(node))
