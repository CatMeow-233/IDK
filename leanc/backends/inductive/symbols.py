from __future__ import annotations

import posixpath
from collections.abc import Iterable, Mapping, Sequence

from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, CPROVER_PREFIX, LINK_RENAME_RE, Symbol, SymbolTable
from leanc.backends.inductive.harness_calls import ENTRY_POINT, ReturnKind

__all__ = [
    "CBMC_BUILTIN_DEFINITIONS",
    "CLAIMED_FUNCTION_RULE_ID",
    "RENAME_REMEDY",
    "RESERVED_PREFIX",
    "UNLOCATED_RULE",
    "capture_problems",
    "claimed_problems",
    "redefined_trusted",
    "return_kinds",
    "trusted_definitions",
    "unit_definitions",
    "unlocated_definitions",
]

CLAIMED_FUNCTION_RULE_ID = "claimed-function"
VOID_TYPE_ID = "empty"
POINTEE_OBJECT_SUFFIX = "$object"
RESERVED_PREFIX = "leanc_"
RENAME_REMEDY = (
    "a name the harness translation unit defines, its headers included, must not be defined again by the editable "
    "sources, not even as a static: rename the editable one"
)

CBMC_ARCHITECTURE_FACTS = (
    "NULL_is_zero",
    "alignment",
    "arch",
    "bool_width",
    "char_is_unsigned",
    "char_width",
    "double_width",
    "endianness",
    "int_width",
    "long_double_width",
    "long_int_width",
    "long_long_int_width",
    "memory_operand_size",
    "os",
    "pointer_width",
    "short_int_width",
    "single_width",
    "wchar_t_is_unsigned",
    "wchar_t_width",
    "word_size",
)
CBMC_BUILTIN_DEFINITIONS = frozenset(
    {
        f"{CPROVER_PREFIX}_start",
        f"{CPROVER_PREFIX}initialize",
        f"{CPROVER_PREFIX}constant_infinity_uint",
        f"{CPROVER_PREFIX}dead_object",
        f"{CPROVER_PREFIX}deallocated",
        f"{CPROVER_PREFIX}max_malloc_size",
        f"{CPROVER_PREFIX}memory_leak",
        f"{CPROVER_PREFIX}rounding_mode",
        *(f"{CPROVER_PREFIX}architecture_{fact}" for fact in CBMC_ARCHITECTURE_FACTS),
    }
)
UNLOCATED_RULE = (
    "holds, at a location that names no file (only a line directive puts code there), a definition that is not one "
    "of the objects CBMC 5.95.1 itself defines there, or a parameter or local named like a CBMC built-in; the checks "
    "that bind every name to the unit defining it and that reject declared CBMC built-ins read symbols by file, so "
    "no inductive verdict is possible (remove the line directive)"
)


def _unlocated_definition(symbol: Symbol) -> bool:
    return symbol.is_global_name and not symbol.is_type and symbol.defines and symbol.name not in CBMC_BUILTIN_DEFINITIONS


def _unlocated_builtin_shadow(symbol: Symbol) -> bool:
    named_like_a_builtin = symbol.base_name.startswith(CPROVER_PREFIX) or symbol.scoped_name.startswith(CPROVER_PREFIX)
    return not symbol.is_global_name and named_like_a_builtin and not symbol.name.endswith(POINTEE_OBJECT_SUFFIX)


def unlocated_definitions(table: SymbolTable) -> list[str]:
    return [
        f"{name} is {'defined' if symbol.is_global_name else 'declared'} at {symbol.where()}"
        for name, symbol in sorted(table.items())
        if not symbol.real_file and (_unlocated_definition(symbol) or _unlocated_builtin_shadow(symbol))
    ]


def unit_definitions(table: SymbolTable) -> SymbolTable:
    return {
        name: symbol
        for name, symbol in table.items()
        if symbol.is_global_name and not symbol.is_type and symbol.real_file and symbol.defines
    }


def trusted_definitions(table: SymbolTable, module: str) -> SymbolTable:
    return {name: symbol for name, symbol in unit_definitions(table).items() if symbol.module == module}


def redefined_trusted(editable: SymbolTable, trusted_units: Iterable[SymbolTable]) -> list[str]:
    defined = unit_definitions(editable)
    problems = []
    for trusted in trusted_units:
        for name in sorted(defined.keys() & trusted.keys()):
            problems.append(
                f"{name} is defined by the trusted units at {trusted[name].where()} and by the editable sources at "
                f"{defined[name].where()}"
            )
    return problems


def _binding_problem(trusted: Symbol, linked: Symbol | None) -> str | None:
    if linked is None:
        return f"trusted symbol {trusted.name} ({trusted.where()}) is missing after linking"
    same = (
        linked.file == trusted.file
        and linked.line == trusted.line
        and linked.file_local == trusted.file_local
        and (linked.has_value or not trusted.has_value)
    )
    if same:
        return None
    return (
        f"trusted symbol {trusted.name} defined at {trusted.where()} is bound to a definition at {linked.where()} "
        "after linking"
    )


def _renamed_trusted(linked: SymbolTable, trusted_names: frozenset[str]) -> list[str]:
    problems = []
    for name, symbol in linked.items():
        match = LINK_RENAME_RE.match(name)
        if match and match.group("base") in trusted_names:
            problems.append(
                f"{name} ({symbol.where()}) is a link-time rename of the trusted symbol {match.group('base')}; "
                f"a second definition of that name exists ({RENAME_REMEDY})"
            )
    return problems


def _normalised(path: str | None) -> str | None:
    return posixpath.normpath(path) if path else None


def _reserved_editable(linked: SymbolTable, editable_files: frozenset[str]) -> list[str]:
    return [
        f"{symbol.name} ({symbol.where()}): editable code must not define names starting with {RESERVED_PREFIX}"
        for symbol in linked.values()
        if _normalised(symbol.file) in editable_files and symbol.base_name.lower().startswith(RESERVED_PREFIX)
    ]


def capture_problems(
    linked: SymbolTable, trusted_units: Iterable[SymbolTable], editable_files: Iterable[str]
) -> list[str]:
    problems: list[str] = []
    trusted_names: set[str] = set()
    for definitions in trusted_units:
        for name, trusted in definitions.items():
            trusted_names.add(name)
            problem = _binding_problem(trusted, linked.get(name))
            if problem is not None:
                problems.append(problem)
    problems += _renamed_trusted(linked, frozenset(trusted_names))
    problems += _reserved_editable(linked, frozenset(posixpath.normpath(path) for path in editable_files))
    return problems


def _claimed_problem(linked: SymbolTable, name: str, editable_files: frozenset[str]) -> str | None:
    symbol = linked.get(name)
    if symbol is None or symbol.type_id != CODE_TYPE_ID or not symbol.has_value:
        return f"claimed function {name} has no definition in the linked program"
    if symbol.file_local:
        return f"claimed function {name} is static ({symbol.where()}); the harness cannot call it"
    if _normalised(symbol.file) not in editable_files:
        return f"claimed function {name} is defined at {symbol.where()}, outside the editable sources"
    return None


def claimed_problems(linked: SymbolTable, claimed: Sequence[str], editable_files: Iterable[str], harness: str) -> list[str]:
    files = frozenset(posixpath.normpath(path) for path in editable_files)
    problems = [problem for name in claimed if (problem := _claimed_problem(linked, name, files)) is not None]
    entry = linked.get(ENTRY_POINT)
    if entry is None or not entry.has_value or _normalised(entry.file) != posixpath.normpath(harness):
        where = entry.where() if entry is not None else "nowhere"
        problems.append(f"{ENTRY_POINT}() must be defined by the harness {harness}, found {where}")
    return problems


def return_kinds(linked: SymbolTable, claimed: Sequence[str]) -> Mapping[str, ReturnKind] | str:
    kinds: dict[str, ReturnKind] = {}
    for name in claimed:
        symbol = linked.get(name)
        if symbol is None or symbol.return_type_id is None:
            return f"the return type of claimed function {name} is not readable from the symbol table"
        kinds[name] = ReturnKind.VOID if symbol.return_type_id == VOID_TYPE_ID else ReturnKind.VALUE
    return kinds
