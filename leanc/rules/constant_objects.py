from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.clang_nodes import nodes, variables
from leanc.rules.clang_tree import Wrap, children, end_offset, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.writable_literals import POINTER_TO_A_CONSTANT, constant_variables, kept_addresses

__all__ = ["ConstantObjects", "constant_objects"]

DECLARATION = "DeclStmt"
KEPT_FROM_START_TO_END = frozenset({STATIC_STORAGE, EXTERN_STORAGE})
_NO_NAME_RE = re.compile(r"\W")


class ConstantObjects(NamedTuple):
    names: frozenset[str] = frozenset()
    pointers: tuple[Wrap, ...] = ()


class _Of(NamedTuple):
    function: dict
    number: int
    statement: dict

    @property
    def place(self) -> str:
        return f"{self.function['name']}_{self.number}_"


def _constants(root: dict) -> Iterator[tuple[str, _Of | None]]:
    kept = {declared["id"] for address in kept_addresses(root) for declared in variables(children(address)[0])} & constant_variables(root)
    yield from ((name, None) for name in dict.fromkeys(node["name"] for node in children(root) if node.get("id") in kept))
    for function in (node for node in children(root) if node["kind"] == FUNCTION_DECL):
        statements = [node for node in nodes(function) if node["kind"] == DECLARATION]
        found = [(node, statement) for statement in statements for node in children(statement) if node["id"] in kept]
        for number, (node, statement) in enumerate(found):
            if node.get(STORAGE_CLASS_KEY) in KEPT_FROM_START_TO_END:
                yield node["name"], _Of(function, number, statement)


def constant_objects(root: dict, text: str, source: str) -> ConstantObjects:
    unit, names, pointers, behind_the_unit = _NO_NAME_RE.sub("_", source), [], [], []
    for constant, function in _constants(root):
        place = "" if function is None else function.place
        kept, address = f"{INSERTED_PREFIX}constant_{place or f'{unit}_'}{constant}", f" = (const void *)&{constant};"
        declared = f"static const void *const {kept}"
        names.append(f"{POINTER_TO_A_CONSTANT}{unit}_{place}{constant}")
        if function is None:
            behind_the_unit.append(declared + address)
        else:
            begin, end = source_offset(function.function), end_offset(function.statement)
            pointers += [Wrap(begin, begin, f"{declared}; ", ""), Wrap(end, end, "", f' {declared} __asm__("{kept}"){address}')]
        behind_the_unit.append(f"const void *const *const {names[-1]} = &{kept};")
    if behind_the_unit:
        end = len(text.encode("utf-8"))
        pointers.append(Wrap(end, end, "", "\n".join([*behind_the_unit, ""])))
    return ConstantObjects(frozenset(names), tuple(pointers))
