from __future__ import annotations

import os
import re
from collections.abc import Iterator
from itertools import chain

from leanc.lang.clang_ast import (
    FUNCTION_BODY_KIND,
    FUNCTION_DECL,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    VAR_DECL,
)
from leanc.rules import clang_tree
from leanc.rules.clang_tree import CASTS, COMPOUND_ASSIGNMENT, CONSTANT_EXPR, MEMBER, PARENTHESES

__all__ = [
    "ADDRESS_OF",
    "ARRAY_DECAY",
    "BINARY_OPERATOR",
    "CALL",
    "CASTS",
    "COMPOUND_ASSIGNMENT",
    "CONSTANT",
    "DEREFERENCE",
    "LOAD",
    "MEMBER",
    "PARAMETER_DECL",
    "PARENTHESES",
    "REFERENCE",
    "STEPS",
    "SUBSCRIPT",
    "UNARY_OPERATOR",
    "UNEVALUATED",
    "VARIABLE_ARGUMENT",
    "FunctionKey",
    "Unit",
    "called_function",
    "callee_name",
    "evaluated_nodes",
    "follows_a_pointer",
    "functions_of_several_units",
    "inner",
    "is_automatic",
    "is_in_the_project",
    "is_scalar",
    "nodes",
    "own_qualifiers",
    "parts_of_the_object",
    "taken_addresses",
    "type_text",
    "variables",
    "without_parentheses",
]

PARAMETER_DECL = "ParmVarDecl"
STATIC_ASSERTION = "StaticAssertDecl"
CALL = "CallExpr"
SUBSCRIPT = "ArraySubscriptExpr"
BINARY_OPERATOR = "BinaryOperator"
UNARY_OPERATOR = "UnaryOperator"
STEPS = frozenset({"++", "--"})
REFERENCE = "DeclRefExpr"
UNEVALUATED = "UnaryExprOrTypeTraitExpr"
VARIABLE_ARGUMENT = "VAArgExpr"
LOAD = "LValueToRValue"
ARRAY_DECAY = "ArrayToPointerDecay"
ADDRESS_OF = "&"
DEREFERENCE = "*"
SCALAR_TYPE_RE = re.compile(
    r"\*[^*]*$|^(?:(?:const|volatile|signed|unsigned|char|short|int|long|float|double|_Bool|__int128|enum \w+)(?: |$))+$"
)
POINTER_DECLARATOR_RE = re.compile(r"\((\*[^()]*)\)")
CONSTANT = "const"
AUTOMATIC_STORAGE = frozenset({None, "auto", "register"})

FunctionKey = tuple[str | None, str | None]


def inner(node: dict) -> list[dict]:
    return [] if node[KIND_KEY] == UNEVALUATED else clang_tree.children(node)


def type_text(node: dict) -> str:
    spelled = node.get("type", {})
    return spelled.get("desugaredQualType") or spelled.get("qualType", "")


def own_qualifiers(spelled: str) -> tuple[int, int]:
    declarator = POINTER_DECLARATOR_RE.search(spelled)
    begin, end = (0, len(spelled)) if declarator is None else declarator.span(1)
    return max(begin, spelled.rfind(DEREFERENCE, begin, end) + 1), end


def is_scalar(node: dict) -> bool:
    return SCALAR_TYPE_RE.search(type_text(node)) is not None


def without_parentheses(node: dict) -> dict:
    while node[KIND_KEY] == PARENTHESES:
        node = inner(node)[0]
    return node


def nodes(root: dict) -> Iterator[dict]:
    return clang_tree.nodes(root, inner)


def evaluated_nodes(root: dict) -> Iterator[tuple[dict, bool]]:
    pending = [(root, True)]
    while pending:
        node, is_constant = pending.pop()
        if node[KIND_KEY] == UNEVALUATED:
            continue
        if node[KIND_KEY] == FUNCTION_DECL:
            is_constant = False
        elif node[KIND_KEY] in (CONSTANT_EXPR, STATIC_ASSERTION) or (node[KIND_KEY] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE):
            is_constant = True
        yield node, is_constant
        pending.extend((child, is_constant) for child in reversed(clang_tree.children(node)))


def _parts_inside(node: dict) -> list[dict]:
    if node[KIND_KEY] == SUBSCRIPT:
        return [operand for operand in inner(node) if operand.get("castKind") == ARRAY_DECAY]
    return [] if node.get("isArrow") or node.get("opcode") == DEREFERENCE else inner(node)


def follows_a_pointer(node: dict) -> bool:
    return bool(inner(node)) and not _parts_inside(node)


def parts_of_the_object(lvalue: dict) -> Iterator[dict]:
    stack = [lvalue]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(_parts_inside(node))


def variables(lvalue: dict) -> list[dict]:
    named = [node["referencedDecl"] for node in parts_of_the_object(lvalue) if node[KIND_KEY] == REFERENCE]
    return [declaration for declaration in named if declaration.get(KIND_KEY) in (VAR_DECL, PARAMETER_DECL)]


def is_in_the_project(node: dict) -> bool:
    return not os.path.isabs(node[PLACE_KEY][0])


def is_automatic(node: dict) -> bool:
    kind = node[KIND_KEY]
    return kind == PARAMETER_DECL or (kind == VAR_DECL and node.get(STORAGE_CLASS_KEY) in AUTOMATIC_STORAGE)


def taken_addresses(root: dict) -> list[dict]:
    subscripted: set[int] = set()
    taken: list[dict] = []
    for node in nodes(root):
        if node[KIND_KEY] == SUBSCRIPT:
            subscripted |= {id(operand) for operand in inner(node)}
        elif node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF:
            taken.append(node)
        elif node.get("castKind") == ARRAY_DECAY and id(node) not in subscripted:
            taken.append(node)
    return taken


def _callee(call: dict) -> dict:
    return clang_tree.without_casts(inner(call)[0]).get("referencedDecl", {})


def callee_name(call: dict) -> str | None:
    return _callee(call).get(NAME_KEY)


def called_function(call: dict) -> str | None:
    return callee_name(call) if _callee(call).get(KIND_KEY) == FUNCTION_DECL else None


def functions_of_several_units(root: dict) -> list[dict]:
    functions = [node for node in inner(root) if node[KIND_KEY] == FUNCTION_DECL]
    helpers = [node for node in functions if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE]
    found = [node for node in functions if node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE and node.get("inline")]
    names: set[str] = set()
    for function in found:
        used = {node["referencedDecl"].get(NAME_KEY) for node in nodes(function) if node[KIND_KEY] == REFERENCE} - names
        names |= used
        found += [helper for helper in helpers if helper[NAME_KEY] in used]
    return found


class Unit:
    def __init__(self, name: str, declarations: list[dict]):
        self.name = name
        self.declarations = declarations
        declared = [node for node in declarations if node[KIND_KEY] == FUNCTION_DECL]
        self.functions = {
            node[NAME_KEY]: node for node in declared if any(child[KIND_KEY] == FUNCTION_BODY_KIND for child in inner(node))
        }
        self.static_functions = {node[NAME_KEY] for node in declared if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}

    def nodes(self) -> Iterator[dict]:
        return chain.from_iterable(nodes(declaration) for declaration in self.declarations)

    def key(self, function: str | None) -> FunctionKey:
        return (self.name if function in self.static_functions else None, function)
