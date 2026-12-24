from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from typing import Any

from leanc.backends.cbmc.symbol_records import RECORD_TAG_TYPES
from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID, IDENTIFIER_KEY, SOURCE_LOCATION_KEY, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id,
)
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.library_models import (
    ERRNO_FUNCTION, FORMAT_ARGUMENT, STRING_CONVERSION, consumed_arguments, own_models, refused_models,
)
from leanc.toolchain.context import leanc_runtime_dir

__all__ = [
    "ARGUMENT_RULES",
    "LIBRARY_MODEL_RULE_ID",
    "LibraryModels",
    "RefusedCall",
    "called_library_functions",
    "library_models",
    "model_sections",
    "refused_calls",
]

LIBRARY_MODELS_FILE = "library_models.c"
LIBRARY_MODEL_RULE_ID = "library-model"
SECTION_RE = re.compile(r'^#line 1 "<builtin-library-(?P<name>\w+)>"$', re.M)
ERRNO_CHANGED = "leanc_errno_changed"
ERRNO_UNREAD = "leanc_errno_unread"
ALLOCATION_MAY_FAIL = "leanc_allocation_may_fail"
ALLOCATION_NEVER_FAILS = "leanc_allocation_never_fails"
ERRNO_HELPER = "leanc_library_errno"
ALLOCATION_HELPER = "leanc_library_allocation_fails"
MEMORY_COMPARISON = "memcmp"
ARGUMENT_RULES = frozenset({*FORMAT_ARGUMENT, MEMORY_COMPARISON})
FUNCTION_CALL_STATEMENT = "function_call"
MODEL_NOT_MEASURED = (
    "CBMC's model of it is not known to allow every result and effect of the C library, so CBMC could miss behaviour "
    "of the build; compute the value without it, or give it a body in the harness that allows them all"
)
FORMAT_REMEDY = "pass a literal format whose %s arguments are string literals, and print other strings with fputs()"
PADDING_COMPARED = (
    "compares a record with padding bytes, which CBMC sets to zero in an initialiser and copies in an assignment "
    "while the build leaves them unspecified; compare the members instead"
)
ARGUMENTS_NOT_VISIBLE = (
    "is used through a pointer, so it is not visible whether a record with padding bytes is compared; call it by its name"
)


@dataclass(frozen=True)
class RefusedCall:
    function: str
    reason: str
    location: Location | None

    def describe(self) -> str:
        where = f"{self.location.short()}: " if self.location else ""
        return f"{where}{self.function}() {self.reason}"

    def diagnostic(self, tool: str) -> Diagnostic:
        return Diagnostic(
            tool=tool, rule_id=LIBRARY_MODEL_RULE_ID, severity="warning", message=self.describe(), location=self.location
        )

    def detail(self) -> dict[str, Any]:
        location = self.location.model_dump(mode="json") if self.location else None
        return {"function": self.function, "reason": self.reason, "location": location}


@dataclass(frozen=True)
class LibraryModels:
    functions: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class _Reference:
    function: str
    location: Location | None
    arguments: tuple[Any, ...] | None


@cache
def model_sections() -> dict[str, str]:
    text = (leanc_runtime_dir() / LIBRARY_MODELS_FILE).read_text(encoding="utf-8")
    starts = list(SECTION_RE.finditer(text))
    ends = [match.start() for match in starts[1:]] + [len(text)]
    return {match["name"]: text[match.start() : end] for match, end in zip(starts, ends)}


def called_library_functions(tables: Iterable[SymbolTable]) -> tuple[frozenset[str], frozenset[str]]:
    functions = [symbol for table in tables for symbol in table.values() if symbol.type_id == CODE_TYPE_ID and symbol.is_global_name]
    defined = frozenset(symbol.name for symbol in functions if symbol.has_value and symbol.has_external_name)
    return frozenset(symbol.name for symbol in functions if not symbol.has_value) - defined, defined


def library_models(
    called: Collection[str], defined: Collection[str], *, malloc_may_fail: bool, own_allocators: bool
) -> LibraryModels | None:
    functions = tuple(sorted(own_models(called, defined, own_allocators=own_allocators)))
    if not functions:
        return None
    sections = model_sections()
    texts = [sections[name] for name in functions]
    if any(ERRNO_HELPER in text for text in texts):
        texts.append(sections[ERRNO_CHANGED if ERRNO_FUNCTION in called else ERRNO_UNREAD])
    if any(ALLOCATION_HELPER in text for text in texts):
        texts.append(sections[ALLOCATION_MAY_FAIL if malloc_may_fail else ALLOCATION_NEVER_FAILS])
    return LibraryModels(functions, "".join(texts))


def _location(node: Any) -> Location | None:
    place = named_sub(node, SOURCE_LOCATION_KEY)
    file, line = node_id(named_sub(place, "file")), node_id(named_sub(place, "line"))
    function = node_id(named_sub(place, "function"))
    return Location(file=file, line=int(line) if line and line.isdecimal() else None, function=function or None) if file else None


def _parts(node: Any) -> list[Any]:
    sub = node.get("sub") if isinstance(node, dict) else None
    return sub if isinstance(sub, list) else []


def _references(value: Any, names: Collection[str]) -> Iterator[_Reference]:
    pending = [(value, None)]
    while pending:
        node, arguments = pending.pop()
        if not isinstance(node, dict):
            continue
        name = node_id(named_sub(node, IDENTIFIER_KEY))
        if node_id(node) == SYMBOL_EXPRESSION_ID and name in names:
            yield _Reference(name, _location(node), arguments)
        parts = _parts(node)
        is_call = node_id(named_sub(node, "statement")) == FUNCTION_CALL_STATEMENT and len(parts) > 1
        callee_arguments = tuple(_parts(parts[1])) if is_call else None
        pending.extend((part, callee_arguments if position == 0 else None) for position, part in enumerate(parts))
        named = node.get("namedSub")
        if isinstance(named, dict):
            pending.extend((part, None) for key, part in named.items() if key != SOURCE_LOCATION_KEY)


def _without_casts(node: Any) -> Iterator[Any]:
    while True:
        yield node
        parts = _parts(node)
        if node_id(node) != "typecast" or len(parts) != 1:
            return
        node = parts[0]


def _literal(node: Any) -> str | None:
    *_, inner = _without_casts(node)
    element = _parts(inner)[0] if node_id(inner) == "address_of" and _parts(inner) else None
    parts = _parts(element)
    if node_id(element) != "index" or len(parts) != 2 or node_id(parts[0]) != "string_constant":
        return None
    return node_id(named_sub(parts[0], "value")) if node_id(named_sub(parts[1], "value")) == "0" else None


def _is_literal(node: Any) -> bool:
    *_, inner = _without_casts(node)
    if node_id(inner) == "if":
        return all(_is_literal(part) for part in _parts(inner)[1:])
    return _literal(inner) is not None


def _format_problem(reference: _Reference) -> str | None:
    given = (reference.arguments or ())[FORMAT_ARGUMENT[reference.function] :]
    text = _literal(given[0]) if given else None
    if text is None:
        return "is used without a literal format"
    consumed = consumed_arguments(text)
    if consumed is None:
        return f"has a conversion in {text!r} that writes memory or that Lean C does not read"
    if len(consumed) > len(given) - 1:
        return f"has fewer arguments than {text!r} reads"
    if any(conversion == STRING_CONVERSION and not _is_literal(argument) for conversion, argument in zip(consumed, given[1:])):
        return f"reads a string for {text!r} that CBMC's model does not read"
    return None


def _holds_padding(table: SymbolTable, node: Any, seen: frozenset[str] = frozenset()) -> bool:
    if node_id(node) in RECORD_TAG_TYPES:
        tag = node_id(named_sub(node, IDENTIFIER_KEY)) or ""
        symbol = table.get(tag)
        return symbol is not None and tag not in seen and _holds_padding(table, symbol.type_node, seen | {tag})
    if node_id(node) == "array":
        return any(_holds_padding(table, part, seen) for part in _parts(node))
    return any(
        named_sub(component, "#is_padding") is not None or _holds_padding(table, named_sub(component, "type"), seen)
        for component in _parts(named_sub(node, "components"))
    )


def _compares_padding(table: SymbolTable, arguments: Iterable[Any]) -> bool:
    pointers = [layer for argument in arguments for layer in _without_casts(argument)]
    pointees = [part for layer in pointers if node_id(named_sub(layer, "type")) == "pointer" for part in _parts(named_sub(layer, "type"))]
    return any(_holds_padding(table, pointee) for pointee in pointees)


def _refusal(table: SymbolTable, reference: _Reference) -> str | None:
    if reference.function in FORMAT_ARGUMENT:
        problem = _format_problem(reference)
        return f"{problem}; {FORMAT_REMEDY}" if problem else None
    if reference.function == MEMORY_COMPARISON:
        if reference.arguments is None:
            return ARGUMENTS_NOT_VISIBLE
        return PADDING_COMPARED if _compares_padding(table, reference.arguments) else None
    return f"is called; {MODEL_NOT_MEASURED}"


def refused_calls(table: SymbolTable, called: frozenset[str]) -> list[RefusedCall]:
    names = {name for name in refused_models(called) | (ARGUMENT_RULES & called) if name in table and not table[name].has_value}
    references = [
        reference
        for symbol in table.values()
        if not symbol.is_type and not names.isdisjoint(symbol.value_symbols)
        for reference in _references(symbol.value_node, names)
    ]
    references += [_Reference(name, None, None) for name in names - {reference.function for reference in references}]
    found = [RefusedCall(item.function, reason, item.location) for item in references if (reason := _refusal(table, item)) is not None]
    return sorted({call.describe(): call for call in found}.values(), key=RefusedCall.describe)
