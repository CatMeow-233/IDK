from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.clang_nodes import REFERENCE, nodes, variables
from leanc.rules.clang_tree import RefusedCode, Wrap, children, end_offset, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.writable_literals import POINTER_TO_A_CONSTANT, constant_variables, has_an_unknown_element_type, kept_addresses

__all__ = ["ConstantObjects", "constant_objects", "name_in_the_source", "without_objects_of"]

DECLARATION = "DeclStmt"
KEPT_FROM_START_TO_END = frozenset({STATIC_STORAGE, EXTERN_STORAGE})
END_OF_THE_UNIT = "_0_"
UNKNOWN_ELEMENT_TYPE = (
    "the elements of the array {name} have a type written with __typeof__, and clang's syntax tree does not tell whether it is const, so Lean C "
    "cannot check the writes to it; write the type by its name"
)
_NAME_IN_THE_SOURCE_RE = re.compile(rf"{POINTER_TO_A_CONSTANT}\w+?{END_OF_THE_UNIT}\d+_(\w+)")
_ESCAPED_RE = re.compile(r"[^A-Za-z0-9]")


class ConstantObjects(NamedTuple):
    names: frozenset[str] = frozenset()
    pointers: tuple[Wrap, ...] = ()


class _Of(NamedTuple):
    function: dict
    number: int
    statement: dict


def _names_of(source: str) -> str:
    unit = _ESCAPED_RE.sub(lambda found: "__" if found[0] == "_" else f"_{ord(found[0]):x}_", source)
    return f"{POINTER_TO_A_CONSTANT}{unit}{END_OF_THE_UNIT}"


def without_objects_of(source: str, names: Iterable[str]) -> frozenset[str]:
    return frozenset(name for name in names if not name.startswith(_names_of(source)))


def name_in_the_source(name: str) -> str:
    found = _NAME_IN_THE_SOURCE_RE.fullmatch(name)
    return name if found is None else f"the const object {found[1]}"


def _used_declarations(root: dict) -> list[dict]:
    declared: defaultdict[str | None, list[dict]] = defaultdict(list)
    for node in children(root):
        declared[node.get("name")].append(node)
    used: dict[int, dict] = {}
    pending = [node for node in children(root) if node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE]
    while pending:
        node = pending.pop()
        if id(node) not in used:
            used[id(node)] = node
            pending += [other for part in nodes(node) if part["kind"] == REFERENCE for other in declared[part["referencedDecl"].get("name")]]
    return list(used.values())


def _constants(root: dict) -> Iterator[tuple[dict, _Of | None]]:
    used = _used_declarations(root)
    kept = {declared["id"] for node in used for address in kept_addresses(node) for declared in variables(children(address)[0])}
    constants = constant_variables(root)

    def is_listed(node: dict) -> bool:
        if node.get("id") in kept and has_an_unknown_element_type(node):
            raise RefusedCode(UNKNOWN_ELEMENT_TYPE.format(name=node["name"]), source_offset(node))
        return node.get("id") in kept & constants

    yield from ((node, None) for node in {node["name"]: node for node in filter(is_listed, children(root))}.values())
    for function in (node for node in used if node["kind"] == FUNCTION_DECL):
        declared = [(node, statement) for statement in nodes(function) if statement["kind"] == DECLARATION for node in children(statement)]
        for number, (node, statement) in enumerate(declared):
            if node.get(STORAGE_CLASS_KEY) in KEPT_FROM_START_TO_END and is_listed(node):
                yield node, _Of(function, number, statement)


def constant_objects(root: dict, text: str, source: str) -> ConstantObjects:
    names, pointers, behind_the_unit = [], [], []
    for number, (constant, place) in enumerate(_constants(root)):
        names.append(f"{_names_of(source)}{number}_{constant['name']}")
        kept = INSERTED_PREFIX + (names[-1] if place is None else f"constant_{place.number}_{place.function['name']}")
        declared, address = f"static const void *const {kept}", f" = (const void *)&{constant['name']};"
        if place is None:
            behind_the_unit.append(declared + address)
        else:
            begin, end = source_offset(place.function), end_offset(place.statement)
            pointers += [Wrap(begin, begin, f"{declared}; ", ""), Wrap(end, end, "", f' {declared} __asm__("{kept}"){address}')]
        behind_the_unit.append(f"const void *const *const {names[-1]} = &{kept};")
    if behind_the_unit:
        end = len(text.encode("utf-8"))
        pointers.append(Wrap(end, end, "", "\n".join([*behind_the_unit, ""])))
    return ConstantObjects(frozenset(names), tuple(pointers))
