from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.clang_nodes import is_in_the_project
from leanc.rules.clang_tree import KEPT_CHILDREN, children, end_offset, nodes, source_offset

__all__ = ["without_unused_library_functions"]

RUN_WITHOUT_A_NAME = frozenset({"ConstructorAttr", "DestructorAttr", "UsedAttr", "RetainAttr", "SectionAttr"})
NAMED_IN_A_STRING = frozenset({"AliasAttr", "IFuncAttr"})
FILE_SCOPE = ""
SYMBOL = "mangledName"
END_OF_A_DECLARATION = PARAMETERS_DECLARED_BEHIND_THE_LIST = b";"
_WORD_RE = re.compile(rb"[A-Za-z_$][\w$]*")


class _Definition(NamedTuple):
    begin: int
    body: int
    end: int
    node: dict

    @property
    def name(self) -> str:
        return self.node["name"]


def _labels(root: dict) -> set[str]:
    functions = (node for node in nodes(root) if node["kind"] == FUNCTION_DECL)
    return {node[SYMBOL] for node in functions if node.get(SYMBOL, node["name"]) != node["name"]}


def _may_be_unused(node: dict, labels: set[str]) -> bool:
    has_only_its_name = node["name"].isascii() and node.get(SYMBOL) not in labels
    return has_only_its_name and not any(part["kind"] in RUN_WITHOUT_A_NAME for part in children(node))


def _is_a_static_function_of_a_library(node: dict) -> bool:
    return node["kind"] == FUNCTION_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE and not is_in_the_project(node)


def _definitions(root: dict, code: bytes) -> list[_Definition]:
    static = filter(_is_a_static_function_of_a_library, children(root))
    bodies = [(node, part) for node in static for part in children(node) if part["kind"] == FUNCTION_BODY_KIND]
    if not bodies or any(node["kind"] in NAMED_IN_A_STRING for node in nodes(root)):
        return []
    labels = _labels(root)
    definitions = [_Definition(source_offset(node), source_offset(body), end_offset(body), node) for node, body in bodies if _may_be_unused(node, labels)]
    return [found for found in definitions if not code[found.begin : found.body].rstrip().endswith(PARAMETERS_DECLARED_BEHIND_THE_LIST)]


def _functions_named_in(root: dict, code: bytes, definitions: list[_Definition]) -> defaultdict[str, set[str]]:
    names = {definition.name for definition in definitions}
    declared = {node["loc"].get("offset") for node in children(root) if node["kind"] == FUNCTION_DECL and node["name"] in names}
    begins = [definition.begin for definition in definitions]
    named: defaultdict[str, set[str]] = defaultdict(set)
    for word in _WORD_RE.finditer(code):
        name = word.group().decode("ascii")
        if name in names and word.start() not in declared:
            before = definitions[max(bisect_right(begins, word.start()) - 1, 0)]
            named[before.name if before.begin <= word.start() < before.end else FILE_SCOPE].add(name)
    return named


def _unused_functions(root: dict, code: bytes) -> list[_Definition]:
    definitions = _definitions(root, code)
    named = _functions_named_in(root, code, definitions) if definitions else {}
    used, pending = {FILE_SCOPE}, [FILE_SCOPE]
    while pending:
        new = named.get(pending.pop(), set()) - used
        used |= new
        pending += new
    return [definition for definition in definitions if definition.name not in used]


def _blank(body: bytes) -> bytes:
    lines = (line if line.lstrip().startswith(b"#") else b" " * len(line) for line in body.split(b"\n"))
    return END_OF_A_DECLARATION + b"\n".join(lines)[1:]


def _without_body(node: dict) -> dict:
    return {**node, KEPT_CHILDREN: [part for part in children(node) if part["kind"] != FUNCTION_BODY_KIND]}


def without_unused_library_functions(root: dict, view: str, text: str) -> tuple[dict, str]:
    unused = _unused_functions(root, view.encode("utf-8"))
    data = bytearray(text.encode("utf-8"))
    for definition in unused:
        data[definition.body : definition.end] = _blank(bytes(data[definition.body : definition.end]))
    dropped = {id(definition.node) for definition in unused}
    declarations = [_without_body(node) if id(node) in dropped else node for node in children(root)]
    return {**root, KEPT_CHILDREN: declarations}, data.decode("utf-8")
