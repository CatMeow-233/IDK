from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, TYPEDEF_DECL, VAR_DECL, is_constant_object
from leanc.rules import clang_tree
from leanc.rules.clang_nodes import ARRAY_DECAY, DEREFERENCE, LOAD, SUBSCRIPT, inner, nodes, parts_of_the_object, type_text
from leanc.rules.clang_tree import COMPOUND_ASSIGNMENT, MEMBER, PARENTHESES, SELECTIONS, MisreadCode, RefusedCode, shown_code, source_offset
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.writable_literals import ASSIGNMENTS, PART_OF_A_NUMBER

__all__ = ["FOLDED_LITERAL", "STORED_IN_A_LITERAL", "folded_literals", "refuse_folded_literals", "refuse_stores_in_literals"]

PARTS_OF_A_PLACE, OPERATORS_OF_A_PLACE = SELECTIONS | {PARENTHESES, MEMBER, SUBSCRIPT}, PART_OF_A_NUMBER | {DEREFERENCE}
_CONSTANT_RE, _UNNAMED_RE = re.compile(r"\bconst\b[^*]*$"), re.compile(r"\((?:unnamed|anonymous) [^()]*\)")
_ARRAY_RE = re.compile(r"[^(]*\]$")
FOLDED_LITERAL = (
    "clang takes a compound literal behind a constant object for a constant: it reads the first value also after the program wrote to the "
    "literal; give the object a name (`static struct point start = {1, 2};`, then `&start`), or make the literal const"
)
STORED_IN_A_LITERAL = (
    "`{code}` changes a compound literal, which nothing can read afterwards; CBMC changes the variable that its list names instead; delete the change, "
    "or give the object a name"
)


def _type_of(node: dict) -> str:
    return _UNNAMED_RE.sub("", type_text(node))


def _is_constant(spelled: str, typedefs: Mapping[str, str]) -> bool:
    seen: set[str] = set()
    while _CONSTANT_RE.search(spelled) is None:
        name = spelled.partition("[")[0].strip()
        if name in seen or name not in typedefs:
            return False
        seen.add(name)
        spelled = typedefs[name]
    return True


def _outermost_literal(lvalue: dict) -> dict | None:
    return next((part for part in parts_of_the_object(lvalue) if part[KIND_KEY] == COMPOUND_LITERAL), None)


def _literals_with_an_address(constant: dict) -> Iterator[dict]:
    copied = {id(_outermost_literal(inner(node)[0])) for node in nodes(constant) if node.get("castKind") == LOAD}
    return (node for node in nodes(constant) if node[KIND_KEY] == COMPOUND_LITERAL and id(node) not in copied)


def folded_literals(declarations: Iterable[dict]) -> Iterator[dict]:
    declared = list(declarations)
    typedefs = {node[NAME_KEY]: _type_of(node) for node in declared if node[KIND_KEY] == TYPEDEF_DECL}
    constants = (node for node in declared if node[KIND_KEY] == VAR_DECL and _is_constant(_type_of(node), typedefs))
    literals = (literal for constant in constants for literal in _literals_with_an_address(constant))
    return (literal for literal in literals if not is_constant_object(literal) and not _ARRAY_RE.match(_type_of(literal)))


def refuse_folded_literals(root: dict, text: str) -> None:
    literal = next(folded_literals(inner(root)), None)
    if literal is not None:
        raise RefusedCode(f"`{shown_code(text, literal)}`: {FOLDED_LITERAL}", source_offset(literal))


def _parts_of_the_place(node: dict) -> list[dict]:
    is_a_part = node[KIND_KEY] in PARTS_OF_A_PLACE or node.get("opcode") in OPERATORS_OF_A_PLACE or node.get("castKind") == ARRAY_DECAY
    return inner(node) if is_a_part else []


def refuse_stores_in_literals(root: dict, text: str) -> None:
    for node in nodes(root):
        if node[KIND_KEY] == COMPOUND_ASSIGNMENT or node.get("opcode") in ASSIGNMENTS:
            if any(part[KIND_KEY] == COMPOUND_LITERAL for part in clang_tree.nodes(inner(node)[0], _parts_of_the_place)):
                raise MisreadCode(STORED_IN_A_LITERAL.format(code=shown_code(text, node)), source_offset(node))
