from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from itertools import chain

from leanc.lang.clang_ast import (
    ASM_LABEL_KIND,
    EXTERN_STORAGE,
    FUNCTION_BODY_KIND,
    FUNCTION_DECL,
    INLINE_KEY,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    VAR_DECL,
)
from leanc.rules.clang_nodes import REFERENCE, Unit, inner, is_automatic, is_in_the_project
from leanc.rules.clang_tree import shortened

__all__ = [
    "FILE_SCOPE_ASSEMBLY",
    "NAMES_OF_THE_LINKER",
    "OTHER_SYMBOL",
    "SECOND_NAMES_IN_GLIBC",
    "TWO_SECTIONS",
    "WEAK_WITHOUT_A_DEFINITION",
    "extern_inline_bodies",
    "is_renamed_by_the_project",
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
NAMES_OF_THE_LINKER = frozenset(
    {
        "_DYNAMIC", "_GLOBAL_OFFSET_TABLE_", "_IO_stdin_used", "__TMC_END__", "__bss_start", "__data_start", "__dso_handle", "__ehdr_start",
        "__etext", "__executable_start", "__fini_array_end", "__fini_array_start", "__init_array_end", "__init_array_start",
        "__preinit_array_end", "__preinit_array_start", "__rela_iplt_end", "__rela_iplt_start", "__tdata_start", "_edata", "_end", "_etext",
        "data_start", "edata", "end", "etext",
    }
)
ENDS_OF_A_SECTION = ("__start_", "__stop_")
OTHER_SYMBOL = (
    "the compiled program binds this name to another symbol (asm label, attribute alias, weakref, ifunc or internal_linkage, #pragma "
    "redefine_extname or weak, a second name in glibc such as __environ, or a name that the linker defines such as __bss_start or "
    "__start_<section>), so the verifier may keep two names of one object or function apart; give each one a single name"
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


def _written_attributes(node: dict, kinds: Collection[str]) -> list[dict]:
    return [child for child in inner(node) if child[KIND_KEY] in kinds and is_in_the_project(child)]


def is_renamed_by_the_project(declaration: dict) -> bool:
    return bool(_written_attributes(declaration, {ASM_LABEL_KIND, WEAK}))


def _named(unit: Unit) -> Iterator[dict]:
    return (node for node in unit.nodes() if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS)


def _is_only_declared(node: dict) -> bool:
    return node.get(STORAGE_CLASS_KEY) in ({EXTERN_STORAGE} if node[KIND_KEY] == VAR_DECL else {None, EXTERN_STORAGE})


def _has_a_body(function: dict) -> bool:
    return any(child[KIND_KEY] == FUNCTION_BODY_KIND for child in inner(function))


def _defines_its_symbol(node: dict) -> bool:
    if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE or node.get(INLINE_KEY):
        return False
    if node[KIND_KEY] == VAR_DECL:
        return node.get(STORAGE_CLASS_KEY) != EXTERN_STORAGE
    return _has_a_body(node)


def extern_inline_bodies(units: Sequence[Unit]) -> Places:
    functions = (node for unit in units for node in unit.declarations if node[KIND_KEY] == FUNCTION_DECL and node.get(INLINE_KEY))
    return {node[PLACE_KEY]: node[NAME_KEY] for node in functions if node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE and _has_a_body(node)}


def _without_a_definition(units: Sequence[Unit]) -> list[dict]:
    at_file_scope = (node for unit in units for node in unit.declarations if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS)
    defined = {node[NAME_KEY] for node in at_file_scope if _defines_its_symbol(node)}
    names: list[dict] = []
    for unit in units:
        here = defined.union(unit.functions)
        names += [node for node in _named(unit) if node[NAME_KEY] not in here and _is_only_declared(node)]
    return names


def _is_given_by_the_linker(node: dict) -> bool:
    return node[NAME_KEY] in NAMES_OF_THE_LINKER or node[NAME_KEY].startswith(ENDS_OF_A_SECTION)


def _bindings_to_another_symbol(node: dict) -> list[dict]:
    if node[NAME_KEY] in SECOND_NAMES_IN_GLIBC:
        return [node]
    has_a_symbol = SYMBOL_KEY in node or not is_automatic(node)
    renamed = has_a_symbol and node.get(SYMBOL_KEY) != node[NAME_KEY]
    return _written_attributes(node, OTHER_BINDINGS | {ASM_LABEL_KIND} if renamed else OTHER_BINDINGS)


def _names_of_other_symbols(units: Sequence[Unit], undefined: Sequence[dict]) -> Places:
    uses = ((node["referencedDecl"].get(NAME_KEY), node) for unit in units for node in unit.nodes() if node[KIND_KEY] == REFERENCE)
    of_glibc = {node[PLACE_KEY]: name for name, node in uses if name in SECOND_NAMES_IN_GLIBC}
    of_the_linker = {node[PLACE_KEY]: node[NAME_KEY] for node in undefined if _is_given_by_the_linker(node)}
    bound = {binding[PLACE_KEY]: node[NAME_KEY] for unit in units for node in _named(unit) for binding in _bindings_to_another_symbol(node)}
    return of_glibc | of_the_linker | bound


def _weak_names_without_a_definition(undefined: Sequence[dict]) -> Places:
    names = (node for node in undefined if not _is_given_by_the_linker(node) and not _bindings_to_another_symbol(node))
    return {attribute[PLACE_KEY]: node[NAME_KEY] for node in names for attribute in _written_attributes(node, {WEAK})}


def _assembly_outside_functions(units: Sequence[Unit]) -> Places:
    found = (node for unit in units for node in unit.declarations if node[KIND_KEY] == ASSEMBLY_OUTSIDE_FUNCTIONS)
    texts = {node[PLACE_KEY]: inner(node)[0]["value"] for node in found}
    return {place: shortened(text) for place, text in texts.items() if text != NO_ASSEMBLY}


def _names_in_two_sections(units: Sequence[Unit]) -> Places:
    places: dict[tuple[str | None, str], dict[str | None, tuple[str, int]]] = {}
    for unit in units:
        of_this_file = {node[NAME_KEY] for node in unit.declarations if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
        blocks = (node for node in unit.nodes() if node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE)
        for node in chain(unit.declarations, blocks):
            if node[KIND_KEY] in OBJECTS_AND_FUNCTIONS:
                section = next((child["section_name"] for child in inner(node) if child[KIND_KEY] == SECTION), None)
                owner = unit.name if node[NAME_KEY] in of_this_file else None
                places.setdefault((owner, node[NAME_KEY]), {}).setdefault(section, node[PLACE_KEY])
    return {place: name for (_, name), found in places.items() if len(found) > 1 for place in found.values()}


def names_every_verifier_may_misread(units: Sequence[Unit]) -> dict[str, Places]:
    undefined = _without_a_definition(units)
    return {
        OTHER_SYMBOL: _names_of_other_symbols(units, undefined),
        FILE_SCOPE_ASSEMBLY: _assembly_outside_functions(units),
        WEAK_WITHOUT_A_DEFINITION: _weak_names_without_a_definition(undefined),
    }


def names_cbmc_may_misread(units: Sequence[Unit]) -> dict[str, Places]:
    return {**names_every_verifier_may_misread(units), TWO_SECTIONS: _names_in_two_sections(units)}
