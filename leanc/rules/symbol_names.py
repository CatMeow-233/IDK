from __future__ import annotations

from collections.abc import Collection, Sequence
from itertools import chain

from leanc.lang.clang_ast import (
    ASM_LABEL_KIND,
    EXTERN_STORAGE,
    FUNCTION_BODY_KIND,
    FUNCTION_DECL,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    STORAGE_CLASS_KEY,
    VAR_DECL,
)
from leanc.rules.clang_nodes import REFERENCE, Unit, inner, is_automatic
from leanc.rules.clang_tree import shortened

__all__ = [
    "FILE_SCOPE_ASSEMBLY",
    "OTHER_SYMBOL",
    "SECOND_NAMES_IN_GLIBC",
    "TWO_SECTIONS",
    "WEAK_WITHOUT_A_DEFINITION",
    "is_changed_by_a_pragma",
    "names_cbmc_may_misread",
    "names_every_verifier_may_misread",
]

Places = dict[tuple[str, int], str]

SYMBOL_KEY = "mangledName"
SECTION = "SectionAttr"
WEAK = "WeakAttr"
ASSEMBLY_OUTSIDE_FUNCTIONS = "FileScopeAsmDecl"
NO_ASSEMBLY = '""'
OTHER_BINDINGS = frozenset({"AliasAttr", "IFuncAttr", "InternalLinkageAttr"})
OBJECTS_AND_FUNCTIONS = frozenset({FUNCTION_DECL, VAR_DECL})
SECOND_NAMES_IN_GLIBC = frozenset(
    {"__daylight", "__environ", "__progname", "__progname_full", "__signgam", "__timezone", "__tzname", "_environ"}
)
OTHER_SYMBOL = (
    "the compiled program binds this name to another symbol (asm label, attribute alias, weakref, ifunc or internal_linkage, #pragma "
    "redefine_extname or weak, or a second name in glibc such as __environ), so the verifier may keep two names of one object or "
    "function apart; give each one a single name"
)
FILE_SCOPE_ASSEMBLY = (
    "assembly outside the functions can define a name or bind it to another symbol, and no verifier reads it; declare and define the "
    "objects and functions in C"
)
WEAK_WITHOUT_A_DEFINITION = (
    "the address of a weak name that no definition gives a place is 0 in the compiled program, and every verifier takes it to be another "
    "one; declare it without the attribute weak, or define it here"
)
TWO_SECTIONS = (
    "some declarations of this name have a section attribute and others have none or another one; CBMC takes them for different "
    "objects or functions; write the same attribute in every declaration"
)


def _own_attributes(node: dict, kinds: Collection[str]) -> list[dict]:
    return [child for child in inner(node) if child[KIND_KEY] in kinds and not child.get("inherited")]


def is_changed_by_a_pragma(declaration: dict) -> bool:
    return any(attribute.get("implicit") for attribute in _own_attributes(declaration, {ASM_LABEL_KIND, WEAK}))


def _stands_for_another_symbol(node: dict) -> bool:
    if node[NAME_KEY] in SECOND_NAMES_IN_GLIBC or _own_attributes(node, OTHER_BINDINGS):
        return True
    if SYMBOL_KEY not in node and is_automatic(node):
        return False
    return bool(_own_attributes(node, {ASM_LABEL_KIND})) and node.get(SYMBOL_KEY) != node[NAME_KEY]


def _is_a_definition(node: dict) -> bool:
    if node[KIND_KEY] == VAR_DECL:
        return node.get(STORAGE_CLASS_KEY) != EXTERN_STORAGE
    return any(child[KIND_KEY] == FUNCTION_BODY_KIND for child in inner(node))


def _named(units: Sequence[Unit]) -> list[dict]:
    return [node for unit in units for node in unit.nodes() if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS]


def _names_of_other_symbols(units: Sequence[Unit]) -> Places:
    uses = ((node["referencedDecl"].get(NAME_KEY), node) for unit in units for node in unit.nodes() if node[KIND_KEY] == REFERENCE)
    of_glibc = {node[PLACE_KEY]: name for name, node in uses if name in SECOND_NAMES_IN_GLIBC}
    return of_glibc | {node[PLACE_KEY]: node[NAME_KEY] for node in _named(units) if _stands_for_another_symbol(node)}


def _weak_names_without_a_definition(units: Sequence[Unit]) -> Places:
    at_file_scope = (node for unit in units for node in unit.declarations if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS)
    defined = {node[NAME_KEY] for node in at_file_scope if _is_a_definition(node)}
    weak = (node for node in _named(units) if _own_attributes(node, {WEAK}) and not _stands_for_another_symbol(node))
    return {node[PLACE_KEY]: node[NAME_KEY] for node in weak if node[NAME_KEY] not in defined}


def _assembly_outside_functions(units: Sequence[Unit]) -> Places:
    found = (node for unit in units for node in unit.declarations if node[KIND_KEY] == ASSEMBLY_OUTSIDE_FUNCTIONS)
    texts = {node[PLACE_KEY]: inner(node)[0]["value"] for node in found}
    return {place: shortened(text) for place, text in texts.items() if text != NO_ASSEMBLY}


def _names_in_two_sections(units: Sequence[Unit]) -> Places:
    places: dict[str, dict[str | None, tuple[str, int]]] = {}
    for unit in units:
        blocks = (node for node in unit.nodes() if node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE)
        for node in chain(unit.declarations, blocks):
            if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS:
                section = next((child["section_name"] for child in inner(node) if child[KIND_KEY] == SECTION), None)
                places.setdefault(node[NAME_KEY], {}).setdefault(section, node[PLACE_KEY])
    return {place: name for name, found in places.items() if len(found) > 1 for place in found.values()}


def names_every_verifier_may_misread(units: Sequence[Unit]) -> dict[str, Places]:
    return {
        OTHER_SYMBOL: _names_of_other_symbols(units),
        FILE_SCOPE_ASSEMBLY: _assembly_outside_functions(units),
        WEAK_WITHOUT_A_DEFINITION: _weak_names_without_a_definition(units),
    }


def names_cbmc_may_misread(units: Sequence[Unit]) -> dict[str, Places]:
    return {**names_every_verifier_may_misread(units), TWO_SECTIONS: _names_in_two_sections(units)}
