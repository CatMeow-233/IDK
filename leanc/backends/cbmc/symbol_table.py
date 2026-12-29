from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from leanc.backends.cbmc.output import only_message_value

__all__ = [
    "ARRAY_TYPE_ID",
    "CODE_TYPE_ID",
    "CPROVER_PREFIX",
    "CPROVER_DECLARATION_RULE",
    "LINK_RENAME_RE",
    "SHOW_SYMBOL_TABLE",
    "IDENTIFIER_KEY",
    "SOURCE_LOCATION_KEY",
    "SYMBOL_EXPRESSION_ID",
    "Symbol",
    "SymbolTable",
    "cprover_declarations",
    "is_constant_type",
    "named_sub",
    "node_id",
    "parse_symbol_table",
    "source_place",
    "without_link_suffix",
]

SHOW_SYMBOL_TABLE = ("--show-symbol-table", "--json-ui")
SYMBOL_TABLE_KEY = "symbolTable"
LOCAL_SCOPE_SEPARATOR = "::"
PSEUDO_FILE_PREFIX = "<"
NO_VALUE_IDS = frozenset({"", "nil"})
CODE_TYPE_ID = "code"
SYMBOL_EXPRESSION_ID = "symbol"
IDENTIFIER_KEY = "identifier"
SOURCE_LOCATION_KEY = "#source_location"
CONSTANT_KEY = "#constant"
INCOMPLETE_KEY = "incomplete"
TRUE_ID = "1"
ARRAY_TYPE_ID = "array"
LINK_RENAME_RE = re.compile(r"^(?P<base>.+)\$link\d+$")
CPROVER_PREFIX = "__CPROVER_"
CPROVER_DECLARATION_RULE = (
    f"declares a name with the {CPROVER_PREFIX} prefix (function, parameter, local, global or typedef); it would "
    f"shadow or replace the CBMC built-in that LEANC_REACH, LEANC_ASSUME and the inserted checks call, so "
    "probes, assumptions and checks could run harness code instead"
)


@dataclass(frozen=True)
class Symbol:
    name: str
    base_name: str
    module: str
    file: str | None
    line: str | None
    file_local: bool
    has_value: bool
    static_lifetime: bool
    extern: bool
    is_type: bool
    type_id: str
    return_type_id: str | None
    type_node: Any = field(default=None, compare=False, hash=False, repr=False)
    value_symbols: frozenset[str] = frozenset()
    value_node: Any = field(default=None, compare=False, hash=False, repr=False)
    function: str | None = None

    @property
    def is_global_name(self) -> bool:
        return LOCAL_SCOPE_SEPARATOR not in self.name

    @property
    def has_external_name(self) -> bool:
        return self.is_global_name and not self.file_local and not self.is_type

    @property
    def defines(self) -> bool:
        return self.has_value or (self.static_lifetime and not self.extern and self.type_id != CODE_TYPE_ID)

    @property
    def is_incomplete_type(self) -> bool:
        return self.is_type and named_sub(self.type_node, INCOMPLETE_KEY) is not None

    @property
    def real_file(self) -> bool:
        return bool(self.file) and not str(self.file).startswith(PSEUDO_FILE_PREFIX)

    @property
    def scoped_name(self) -> str:
        return self.name.rsplit(LOCAL_SCOPE_SEPARATOR, 1)[-1]

    def where(self) -> str:
        return f"{self.file}:{self.line}" if self.file else "no location"


SymbolTable = dict[str, Symbol]


def without_link_suffix(name: str) -> str:
    renamed = LINK_RENAME_RE.match(name)
    return renamed["base"] if renamed else name


def named_sub(node: Any, key: str) -> Any:
    named = node.get("namedSub") if isinstance(node, dict) else None
    return named.get(key) if isinstance(named, dict) else None


def node_id(node: Any) -> str | None:
    value = node.get("id") if isinstance(node, dict) else None
    return value if isinstance(value, str) else None


def is_constant_type(node: Any) -> bool:
    while node_id(node) == ARRAY_TYPE_ID and node_id(named_sub(node, CONSTANT_KEY)) != TRUE_ID and node.get("sub"):
        node = node["sub"][0]
    return node_id(named_sub(node, CONSTANT_KEY)) == TRUE_ID


def source_place(location: Any) -> str | None:
    file = node_id(named_sub(location, "file"))
    return f"{file}:{node_id(named_sub(location, 'line'))}" if file else None


def _referenced_symbols(value: Any) -> frozenset[str]:
    found: set[str] = set()
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(node)
            continue
        if not isinstance(node, dict):
            continue
        named = node.get("namedSub")
        if node.get("id") == SYMBOL_EXPRESSION_ID:
            identifier = node_id(named.get(IDENTIFIER_KEY)) if isinstance(named, dict) else None
            if identifier:
                found.add(identifier)
        if isinstance(named, dict):
            pending.extend(child for key, child in named.items() if key != SOURCE_LOCATION_KEY)
        pending.append(node.get("sub"))
    return frozenset(found)


def _symbol(name: str, entry: Any) -> Symbol | None:
    if not isinstance(entry, dict):
        return None
    location = entry.get("location")
    symbol_type = entry.get("type")
    return_type = named_sub(symbol_type, "return_type")
    return Symbol(
        name=name,
        base_name=str(entry.get("baseName", "")),
        module=str(entry.get("module", "")),
        file=node_id(named_sub(location, "file")),
        line=node_id(named_sub(location, "line")),
        file_local=entry.get("isFileLocal") is True,
        has_value=(node_id(entry.get("value")) or "") not in NO_VALUE_IDS,
        static_lifetime=entry.get("isStaticLifetime") is True,
        extern=entry.get("isExtern") is True,
        is_type=entry.get("isType") is True,
        type_id=node_id(symbol_type) or "",
        return_type_id=node_id(return_type) if return_type is not None else None,
        type_node=symbol_type,
        value_symbols=_referenced_symbols(entry.get("value")),
        value_node=entry.get("value"),
        function=node_id(named_sub(location, "function")) or None,
    )


def parse_symbol_table(stdout: str) -> SymbolTable | str:
    listed = only_message_value(stdout, SYMBOL_TABLE_KEY, dict, "the symbol table")
    if isinstance(listed, str):
        return listed
    table: SymbolTable = {}
    for name, entry in listed.items():
        symbol = _symbol(str(name), entry)
        if symbol is None:
            return f"symbol {name!r} is not a JSON object"
        table[symbol.name] = symbol
    return table


def _declares_cprover_name(symbol: Symbol) -> bool:
    return symbol.real_file and (symbol.base_name.startswith(CPROVER_PREFIX) or symbol.scoped_name.startswith(CPROVER_PREFIX))


def cprover_declarations(table: SymbolTable) -> list[str]:
    return sorted(f"{symbol.where()}: {symbol.name}" for symbol in table.values() if _declares_cprover_name(symbol))
