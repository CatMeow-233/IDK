from __future__ import annotations

from collections.abc import Iterator
from itertools import chain

from leanc.lang.clang_ast import (
    FUNCTION_DECL,
    INNER_KEY,
    KIND_KEY,
    NAME_KEY,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    VAR_DECL,
)

__all__ = [
    "ARRAY_DECAY",
    "BINARY_OPERATOR",
    "CALL",
    "CASTS",
    "COMPOUND_ASSIGNMENT",
    "DEREFERENCE",
    "LOAD",
    "MEMBER",
    "PARAMETER_DECL",
    "PARENTHESES",
    "REFERENCE",
    "STEPS",
    "SUBSCRIPT",
    "UNARY_OPERATOR",
    "FunctionKey",
    "Unit",
    "called_function",
    "inner",
    "is_automatic",
    "nodes",
    "parts_of_the_object",
    "taken_addresses",
    "unwrapped",
    "variables",
]

PARAMETER_DECL = "ParmVarDecl"
FILLED_ARRAY_KEY = "array_filler"
FUNCTION_BODY = "CompoundStmt"
CALL = "CallExpr"
SUBSCRIPT = "ArraySubscriptExpr"
BINARY_OPERATOR = "BinaryOperator"
COMPOUND_ASSIGNMENT = "CompoundAssignOperator"
UNARY_OPERATOR = "UnaryOperator"
STEPS = frozenset({"++", "--"})
MEMBER = "MemberExpr"
REFERENCE = "DeclRefExpr"
PARENTHESES = "ParenExpr"
UNEVALUATED = "UnaryExprOrTypeTraitExpr"
CASTS = frozenset({"CStyleCastExpr", "ImplicitCastExpr"})
LOAD = "LValueToRValue"
ARRAY_DECAY = "ArrayToPointerDecay"
ADDRESS_OF = "&"
DEREFERENCE = "*"
AUTOMATIC_STORAGE = frozenset({None, "auto", "register"})

FunctionKey = tuple[str | None, str]


def _children(node: dict) -> Iterator[dict]:
    for child in chain(node.get(INNER_KEY, []), node.get(FILLED_ARRAY_KEY, [])):
        if KIND_KEY in child:
            yield child
        else:
            yield from _children(child)


def inner(node: dict) -> list[dict]:
    return [] if node[KIND_KEY] == UNEVALUATED else list(_children(node))


def nodes(root: dict) -> Iterator[dict]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(inner(node)))


def unwrapped(node: dict) -> dict:
    while node[KIND_KEY] == PARENTHESES:
        node = inner(node)[0]
    return node


def _parts_inside(node: dict) -> list[dict]:
    if node.get("isArrow") or node.get("opcode") == DEREFERENCE:
        return []
    if node[KIND_KEY] == SUBSCRIPT:
        return [operand for operand in inner(node) if unwrapped(operand).get("castKind") == ARRAY_DECAY]
    return inner(node)


def parts_of_the_object(lvalue: dict) -> Iterator[dict]:
    stack = [lvalue]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(_parts_inside(node))


def variables(lvalue: dict) -> list[dict]:
    named = [node["referencedDecl"] for node in parts_of_the_object(lvalue) if node[KIND_KEY] == REFERENCE]
    return [declaration for declaration in named if declaration.get(KIND_KEY) in (VAR_DECL, PARAMETER_DECL)]


def is_automatic(node: dict) -> bool:
    kind = node[KIND_KEY]
    return kind == PARAMETER_DECL or (kind == VAR_DECL and node.get(STORAGE_CLASS_KEY) in AUTOMATIC_STORAGE)


def taken_addresses(root: dict) -> list[dict]:
    subscripted: set[int] = set()
    taken: list[dict] = []
    for node in nodes(root):
        if node[KIND_KEY] == SUBSCRIPT:
            subscripted |= {id(unwrapped(operand)) for operand in inner(node)}
        elif node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF:
            taken.append(node)
        elif node.get("castKind") == ARRAY_DECAY and id(node) not in subscripted:
            taken.append(node)
    return taken


def called_function(call: dict) -> str | None:
    callee = unwrapped(inner(call)[0])
    while callee[KIND_KEY] in CASTS:
        callee = unwrapped(inner(callee)[0])
    target = callee.get("referencedDecl", {})
    return target[NAME_KEY] if target.get(KIND_KEY) == FUNCTION_DECL else None


class Unit:
    def __init__(self, name: str, declarations: list[dict]):
        self.name = name
        self.declarations = declarations
        self.functions = {
            node[NAME_KEY]: node
            for node in declarations
            if node[KIND_KEY] == FUNCTION_DECL and any(child[KIND_KEY] == FUNCTION_BODY for child in inner(node))
        }

    def nodes(self) -> Iterator[dict]:
        return chain.from_iterable(nodes(declaration) for declaration in self.declarations)

    def key(self, function: str) -> FunctionKey:
        static = self.functions.get(function, {}).get(STORAGE_CLASS_KEY) == STATIC_STORAGE
        return (self.name if static else None, function)
