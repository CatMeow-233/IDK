from __future__ import annotations

from collections.abc import Iterator, Sequence

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import REFERENCE, Unit, inner, nodes

__all__ = ["reached_declarations"]

MAIN, RUN_WITHOUT_A_CALL = "main", frozenset({"ConstructorAttr", "DestructorAttr"})
WITH_CODE = frozenset({FUNCTION_DECL, VAR_DECL})

Name = tuple[int | None, str]


def _is_run_without_a_call(declaration: dict) -> bool:
    return declaration[NAME_KEY] == MAIN or any(part["kind"] in RUN_WITHOUT_A_CALL for part in inner(declaration))


class _Declarations:
    def __init__(self, units: Sequence[Unit]) -> None:
        declared = [[node for node in unit.declarations if node["kind"] in WITH_CODE] for unit in units]
        self.own = [{node[NAME_KEY] for node in found if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE} for found in declared]
        self.named: dict[Name, list[tuple[int, dict]]] = {}
        for number, found in enumerate(declared):
            for declaration in found:
                self.named.setdefault(self._name(number, declaration), []).append((number, declaration))

    def _name(self, number: int, declaration: dict) -> Name:
        name = declaration[NAME_KEY]
        return number if name in self.own[number] else None, name

    def first(self) -> list[Name]:
        run = [name for name, found in self.named.items() if any(_is_run_without_a_call(declaration) for _, declaration in found)]
        return run if (None, MAIN) in run else list(self.named)

    def used_by(self, name: Name) -> Iterator[Name]:
        for number, declaration in self.named.get(name, ()):
            used = (node["referencedDecl"] for node in nodes(declaration) if node["kind"] == REFERENCE)
            yield from (self._name(number, node) for node in used if node["kind"] in WITH_CODE)


def reached_declarations(units: Sequence[Unit]) -> set[int]:
    declarations = _Declarations(units)
    pending = declarations.first()
    reached = set(pending)
    while pending:
        new = set(declarations.used_by(pending.pop())) - reached
        reached |= new
        pending += new
    return {id(declaration) for name in reached for _, declaration in declarations.named.get(name, ())}
