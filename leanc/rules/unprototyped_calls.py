from __future__ import annotations

import re

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, REFERENCE
from leanc.rules.clang_tree import (
    CASTS, PARENTHESES, POINTER_CAST, TYPEDEF_DECL, RefusedCode, as_written, children, nodes, shown_code, source_offset, spelled_type, typedefs_of,
)

__all__ = [
    "CONVERTED_BY_CBMC", "MAYBE_A_FUNCTION", "NARROWED_BY_THE_FUNCTION", "OF_ANOTHER_TYPE", "refuse_function_pointers_of_another_type",
    "refuse_unprototyped_calls",
]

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
OF_ANOTHER_TYPE = (
    "`{code}` makes a pointer to a function of the type {type} from a pointer of another type: a call through it is undefined unless the "
    "function has exactly that type, and the pointer check of CBMC accepts functions of similar types; give the function the type of the "
    "pointer, or call it through a function that has"
)
MAYBE_A_FUNCTION = (
    "Lean C cannot tell whether `{code}` makes a pointer to a function, because its type {type} is written with typeof; write the type itself"
)
NULL = "0"
SUGAR_OF_A_TYPE = frozenset({
    "AttributedType", "ElaboratedType", "MacroQualifiedType", "ParenType", "QualType", "TypeOfExprType", "TypeOfType", "TypedefType",
})
PROTOTYPED_FUNCTION = "FunctionProtoType"
KEPT_WHEN_NARROWED = {"_Bool": frozenset({"_Bool"}), "float": frozenset({"float", "double"})}
_TYPEOF_RE = re.compile(r"\btypeof\b\s*\(")
_POINTER_TO_A_PROTOTYPE_RE = re.compile(r"\(\*\s*\)\((?!\))")
_ABSTRACT_DECLARATOR_RE = re.compile(r"\([*\s]+\)")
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
        if node["kind"] == FUNCTION_DECL and any(part["kind"] == FUNCTION_BODY_KIND for part in children(node))
    }


def _written_type(argument: dict) -> str:
    return spelled_type(as_written(argument).get("type"))


def _narrowed(parameters: list[str], arguments: list[dict]) -> str | None:
    pairs = zip(parameters, arguments)
    return next((kind for kind, argument in pairs if _written_type(argument) not in KEPT_WHEN_NARROWED.get(kind, {_written_type(argument)})), None)


def _named_function(callee: dict) -> dict | None:
    callee = as_written(callee)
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


def _is_null(node: dict) -> bool:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node.get("value") == NULL


def _names_a_function(typedef: dict) -> bool:
    meant = children(typedef)[-1]
    while meant["kind"] in SUGAR_OF_A_TYPE:
        meant = children(meant)[-1]
    return meant["kind"] == PROTOTYPED_FUNCTION


def _points_to_a_function(spelled: str, function_types: set[str]) -> bool:
    declarator = _ABSTRACT_DECLARATOR_RE.search(spelled)
    is_written_out = declarator is not None and _POINTER_TO_A_PROTOTYPE_RE.match(spelled, declarator.start()) is not None
    return is_written_out or spelled.removesuffix(POINTER_MARK).strip() in function_types


def refuse_function_pointers_of_another_type(root: dict, text: str) -> None:
    function_types = {node["name"] for node in nodes(root) if node["kind"] == TYPEDEF_DECL and _names_a_function(node)}
    for node in nodes(root):
        if node.get("castKind") != POINTER_CAST or _is_null(*children(node)):
            continue
        spelled = spelled_type(node["type"])
        why = MAYBE_A_FUNCTION if _TYPEOF_RE.search(spelled) else OF_ANOTHER_TYPE if _points_to_a_function(spelled, function_types) else None
        if why is not None:
            raise RefusedCode(why.format(code=shown_code(text, node), type=node["type"]["qualType"]), source_offset(node))
