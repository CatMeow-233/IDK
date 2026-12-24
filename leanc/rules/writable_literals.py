from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules import clang_tree
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, SUBSCRIPT, called_function, nodes, type_text,
)
from leanc.rules.clang_tree import CASTS, MEMBER, PARENTHESES, RefusedCode, children, shown_code, source_offset
from leanc.rules.library_models import CPROVER_NAME_PREFIX, FORMAT_ARGUMENT
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, STATEMENTS_THAT_ARE_BLOCKS

__all__ = ["WRITABLE_LITERAL", "refuse_writable_literals"]

STRING_LITERAL = "StringLiteral"
CONDITIONAL = "ConditionalOperator"
OTHER_ARRAYS = frozenset({MEMBER, SUBSCRIPT, COMPOUND_LITERAL, "PredefinedExpr"})
ONLY_THE_LAST, OFFSETS = ",", frozenset({"+", "-"})
READS_NO_MORE_THAN_THE_ADDRESS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
CASTS_THAT_WRITE_NOTHING = frozenset({LOAD, "PointerToBoolean", "PointerToIntegral", "ToVoid"})
WRITABLE_LITERAL = (
    "the string literal `{code}` is used through a pointer without const: writing to it is undefined and stops the compiled program, but CBMC "
    "drops the write and reports nothing; declare the pointer, parameter or member `const char *`, or initialise an array with the string"
)
_CONSTANT_TARGET_RE = re.compile(r"\bconst\b[^*]*\*[^*]*$")


def _flows_on(node: dict) -> list[dict]:
    parts = children(node)
    if node["kind"] in (*CASTS, PARENTHESES, SUBSCRIPT) or node.get("opcode") in (ADDRESS_OF, DEREFERENCE):
        return parts
    if node["kind"] == CONDITIONAL or node.get("opcode") == ONLY_THE_LAST:
        return parts[1:]
    return parts if node["kind"] == BINARY_OPERATOR and node["opcode"] in OFFSETS else []


def _with_what_flows_into(node: dict) -> Iterator[dict]:
    pending = [node]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(_flows_on(node))


def _uses_without_a_write(node: dict) -> list[dict]:
    parts = children(node)
    if node["kind"] in CASTS:
        is_constant = _CONSTANT_TARGET_RE.search(type_text(node)) is not None
        return parts if is_constant or node.get("castKind") in CASTS_THAT_WRITE_NOTHING else []
    if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS or node.get("opcode") in READS_NO_MORE_THAN_THE_ADDRESS:
        return parts
    if node["kind"] == CONDITIONAL or node.get("opcode") == ONLY_THE_LAST:
        return parts[:1]
    if node["kind"] != CALL:
        return []
    called = called_function(node) or ""
    if called in FORMAT_ARGUMENT:
        return parts[2 + FORMAT_ARGUMENT[called] :]
    return parts[1:] if called.startswith(CPROVER_NAME_PREFIX) else []


def _inside_the_array(node: dict) -> list[dict]:
    return [] if node["kind"] in OTHER_ARRAYS or node.get("opcode") == DEREFERENCE else children(node)


def refuse_writable_literals(root: dict, text: str) -> None:
    not_written = {id(part) for node in nodes(root) for use in _uses_without_a_write(node) for part in _with_what_flows_into(use)}
    for node in nodes(root):
        if (node.get("castKind") == ARRAY_DECAY or node.get("opcode") == ADDRESS_OF) and id(node) not in not_written:
            for part in clang_tree.nodes(children(node)[0], _inside_the_array):
                if part["kind"] == STRING_LITERAL:
                    raise RefusedCode(WRITABLE_LITERAL.format(code=shown_code(text, part)), source_offset(part))
