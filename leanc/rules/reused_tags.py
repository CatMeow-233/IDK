from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.c_text import without_certain_literals, without_directives
from leanc.rules.clang_tree import RECORD_DECL, MisreadCode, children, end_of_the_name, end_offset, has_source, source_offset
from leanc.rules.initialisers import without_digraphs

__all__ = ["DECLARED_AGAIN", "DEFINED_BY_A_PARAMETER", "DEFINED_IN_A_STATEMENT", "refuse_reused_tags"]

DO, BLOCKS = "DoStmt", frozenset({FUNCTION_BODY_KIND, "ForStmt"})
BLOCKS_IN_C_ALONE = frozenset({"IfStmt", "WhileStmt", DO, "SwitchStmt"})
DECLARED_AGAIN = (
    "`{tag}` is declared as a new type here, but CBMC takes the type of that name from outside until the new definition; give the inner type a "
    "name of its own"
)
DEFINED_BY_A_PARAMETER = (
    "the type `{tag}` is defined in the parameter list of `{function}`, and CBMC does not know it in the body: it takes another type of that name "
    "there, or stops; define it in front of the function, under a name of its own"
)
DEFINED_IN_A_STATEMENT = (
    "the type `{tag}` is defined in a condition or in a body without braces and ends there, but CBMC keeps it for the rest of the block in "
    "`{function}`; define it in front of the function, under a name of its own"
)
_LETTER, _FOREIGN_LETTER = r"[\w$\\\x80-\xff]", r"[\\\x80-\xff]"
_DEFINED_TAG_RE = re.compile(rf"(?<!{_LETTER})(?!(?:struct|union|enum|else|do)(?!{_LETTER}))({_LETTER}+)\s*\{{")
_IN_FRONT_OF_A_TAG = r"(?:\b(?:struct|union|enum)\s+|[)\]]\s*)"


def _new_tags_in_functions(root: dict) -> Iterator[tuple[dict, bool]]:
    outside: set[str] = set()
    pending = [(root, outside)]
    while pending:
        node, tags = pending.pop()
        if node["kind"] in BLOCKS:
            tags = set(tags)
        elif node["kind"] == RECORD_DECL and "name" in node:
            if tags is not outside and not node.get("completeDefinition") and "previousDecl" not in node:
                yield node, node["name"] in tags
            tags.add(node["name"])
        pending.extend((child, tags) for child in reversed(children(node)))


def _spellings_of(tag: str) -> str:
    return re.escape(tag) if re.search(_FOREIGN_LETTER, tag) is None else f"{_LETTER}*{_FOREIGN_LETTER}{_LETTER}*"


def _part_at(place: int, parent: dict) -> dict | None:
    return next((part for part in children(parent) if has_source(part) and source_offset(part) <= place < end_offset(part)), None)


def _known_to_cbmc_alone(place: int, block: dict) -> tuple[int, int]:
    begin = end = end_offset(block)
    while (part := _part_at(place, block)) is not None:
        if part["kind"] in BLOCKS:
            begin = end = end_offset(part)
        elif block["kind"] in BLOCKS_IN_C_ALONE:
            is_the_condition = part is children(block)[0] and block["kind"] != DO
            begin = end_offset(block if is_the_condition else part)
        block = part
    return begin, end


def _hides_a_type_of_an_expression(root: dict, code: str, tag: dict) -> bool:
    place, end = source_offset(tag), end_of_the_name(tag)
    names, function = re.compile(_spellings_of(code[tag["loc"]["offset"] : end])), _part_at(place, root)

    def is_known_here(definition: int) -> bool:
        around = _part_at(definition, root)
        if around is function:
            return _known_to_cbmc_alone(definition, function)[1] > place
        return around is None or around["kind"] != FUNCTION_DECL

    return any(names.fullmatch(definition[1]) and is_known_here(definition.start()) for definition in _DEFINED_TAG_RE.finditer(code, 0, place))


def _refuse_tags_of_another_scope(function: dict, body: dict, code: str) -> None:
    start, end = source_offset(body), end_offset(body)
    for definition in _DEFINED_TAG_RE.finditer(code, end_of_the_name(function), end):
        place, tag = definition.start(), definition[1]
        why, others = (DEFINED_BY_A_PARAMETER, (start, end)) if place < start else (DEFINED_IN_A_STATEMENT, _known_to_cbmc_alone(place, body))
        if re.compile(rf"{_IN_FRONT_OF_A_TAG}{_spellings_of(tag)}(?!{_LETTER})").search(code, *others):
            raise MisreadCode(why.format(tag=tag.encode("latin-1").decode("utf-8"), function=function["name"]), place)


def refuse_reused_tags(root: dict, text: str) -> None:
    code = without_digraphs(without_directives(text.encode("utf-8").decode("latin-1")))
    bodies = [(node, part) for node in children(root) if node["kind"] == FUNCTION_DECL for part in children(node) if part["kind"] == FUNCTION_BODY_KIND]
    defining = [(function, body) for function, body in bodies if _DEFINED_TAG_RE.search(code, end_of_the_name(function), end_offset(body))]
    declared = list(_new_tags_in_functions(root))
    if declared or defining:
        code = without_certain_literals(code)
    for node, is_known_outside in declared:
        if is_known_outside or _hides_a_type_of_an_expression(root, code, node):
            raise MisreadCode(DECLARED_AGAIN.format(tag=node["name"]), source_offset(node))
    for function, body in defining:
        _refuse_tags_of_another_scope(function, body, code)
