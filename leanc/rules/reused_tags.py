from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.c_text import without_certain_literals
from leanc.rules.clang_tree import RECORD_DECL, MisreadCode, children, end_of_the_name, end_offset, hidden_definitions, source_offset

__all__ = ["DECLARED_AGAIN", "DEFINED_BY_A_PARAMETER", "refuse_reused_tags"]

SCOPES = frozenset({FUNCTION_DECL, FUNCTION_BODY_KIND})
DECLARED_AGAIN = (
    "`{tag}` is declared as a new type here, but CBMC takes the type of that name from outside until the new definition; give the inner type a "
    "name of its own"
)
DEFINED_BY_A_PARAMETER = (
    "the type `{tag}` is defined in the parameter list of `{function}`, and CBMC does not know it in the body: it takes another type of that name "
    "there, or stops; define it in front of the function, under a name of its own"
)
_DEFINED_TAG_RE = re.compile(r"\b(?:struct|union)\b[^{}<;]*?([^\W\d][\w$]*)\s*(?:\{|<%)")
_WORD_RE, _END_RE = re.compile(r"[\w$]+"), re.compile(r"\s*;")


def _new_tags_in_functions(root: dict) -> Iterator[tuple[dict, bool]]:
    outside: set[str] = set()
    pending = [(root, outside)]
    while pending:
        node, tags = pending.pop()
        if node["kind"] in SCOPES:
            tags = set(tags)
        elif node["kind"] == RECORD_DECL and "name" in node:
            if tags is not outside and not node.get("completeDefinition") and "previousDecl" not in node:
                yield node, node["name"] in tags
            tags.add(node["name"])
        pending.extend((child, tags) for child in reversed(children(node)))


def _hides_a_type_of_an_expression(root: dict, text: str, tag: dict) -> bool:
    code = text.encode("utf-8").decode("latin-1")
    if _END_RE.match(code, end_offset(tag)) is None:
        return False
    above = (definition for begin, definition in hidden_definitions(root, without_certain_literals(code)) if begin < source_offset(tag))
    return any(tag["name"] in _DEFINED_TAG_RE.findall(definition.encode("latin-1").decode("utf-8")) for definition in above)


def _refuse_tags_of_parameters(root: dict, text: str) -> None:
    data = text.encode("utf-8")
    bodies = [(node, part) for node in children(root) if node["kind"] == FUNCTION_DECL for part in children(node) if part["kind"] == FUNCTION_BODY_KIND]
    for function, body in bodies:
        begin = end_of_the_name(function)
        defined = _DEFINED_TAG_RE.findall(data[begin : source_offset(body)].decode("utf-8"))
        used = _WORD_RE.findall(data[source_offset(body) : end_offset(body)].decode("utf-8")) if defined else []
        for tag in defined:
            if tag in used:
                raise MisreadCode(DEFINED_BY_A_PARAMETER.format(tag=tag, function=function["name"]), begin)


def refuse_reused_tags(root: dict, text: str) -> None:
    for node, is_known_outside in _new_tags_in_functions(root):
        if is_known_outside or _hides_a_type_of_an_expression(root, text, node):
            raise MisreadCode(DECLARED_AGAIN.format(tag=node["name"]), source_offset(node))
    _refuse_tags_of_parameters(root, text)
