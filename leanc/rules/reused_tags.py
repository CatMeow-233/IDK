from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.c_text import without_certain_literals, without_directives
from leanc.rules.clang_nodes import REFERENCE
from leanc.rules.clang_tree import ENUM_DECL, RECORD_DECL, MisreadCode, children, end_of_the_name, end_offset, nodes, source_offset
from leanc.rules.initialisers import without_digraphs

__all__ = ["DECLARED_AGAIN", "DEFINED_IN_PASSING", "refuse_reused_tags"]

DECLARED_AGAIN = (
    "`{tag}` is declared as a new type here, but CBMC takes the type of that name from outside until the new definition; give the inner type a "
    "name of its own"
)
DEFINED_IN_PASSING = (
    "the type `{tag}` is defined in a parameter list, a condition or another expression of `{function}`, and CBMC can take another type of that name "
    "where the function names it again, or stop there; define it in front of the function, under a name of its own"
)
_LETTER, _FOREIGN_LETTER = r"[\w$\\\x80-\xff]", r"[\\\x80-\xff]"
_DEFINED_TAG_RE = re.compile(rf"(?<!{_LETTER})(?!(?:struct|union|enum|else|do)(?!{_LETTER}))({_LETTER}+)\s*\{{")
_IN_FRONT_OF_A_TAG = r"(?:\b(?:struct|union|enum)\s+|[)\]]\s*)"


def _tags_declared_again(root: dict) -> Iterator[dict]:
    pending: list[tuple[dict, set[str]]] = [(root, set())]
    while pending:
        node, tags = pending.pop()
        if node["kind"] == FUNCTION_BODY_KIND:
            tags = set(tags)
        elif node["kind"] == RECORD_DECL and "name" in node:
            if node["name"] in tags and not node.get("completeDefinition") and "previousDecl" not in node:
                yield node
            tags.add(node["name"])
        pending.extend((child, tags) for child in reversed(children(node)))


def _spellings_of(tag: str) -> str:
    return re.escape(tag) if re.search(_FOREIGN_LETTER, tag) is None else f"{_LETTER}*{_FOREIGN_LETTER}{_LETTER}*"


def _refuse_tags_defined_in_passing(function: dict, body: dict, code: str) -> None:
    shown = {node["loc"].get("offset") for node in nodes(body) if node["kind"] in (ENUM_DECL, RECORD_DECL)}
    variables = {source_offset(node) if node["kind"] == REFERENCE else node["loc"].get("offset") for node in nodes(body) if node["kind"] in (REFERENCE, VAR_DECL)}
    for definition in _DEFINED_TAG_RE.finditer(code, end_of_the_name(function), end_offset(body)):
        place, tag = definition.start(), definition[1]
        named_again = re.compile(rf"{_IN_FRONT_OF_A_TAG}({_spellings_of(tag)})(?!{_LETTER})")
        behind = max(code.find("}", definition.end()), source_offset(body))
        if place not in shown and any(use.start(1) not in variables for use in named_again.finditer(code, behind, end_offset(body))):
            raise MisreadCode(DEFINED_IN_PASSING.format(tag=tag.encode("latin-1").decode("utf-8"), function=function["name"]), place)


def refuse_reused_tags(root: dict, text: str) -> None:
    code = without_digraphs(without_directives(text.encode("utf-8").decode("latin-1")))
    bodies = [(node, part) for node in children(root) if node["kind"] == FUNCTION_DECL for part in children(node) if part["kind"] == FUNCTION_BODY_KIND]
    defining = [(function, body) for function, body in bodies if _DEFINED_TAG_RE.search(code, end_of_the_name(function), end_offset(body))]
    if defining:
        code = without_certain_literals(code)
    for function, body in defining:
        _refuse_tags_defined_in_passing(function, body, code)
    for node in _tags_declared_again(root):
        raise MisreadCode(DECLARED_AGAIN.format(tag=node["name"]), source_offset(node))
