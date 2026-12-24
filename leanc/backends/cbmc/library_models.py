from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import cache
from typing import Any

from leanc.backends.cbmc.function_references import FunctionReference, function_references, operands, without_casts
from leanc.backends.cbmc.object_sizes import ObjectSizes
from leanc.backends.cbmc.symbol_records import RECORD_TAG_TYPES
from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, IDENTIFIER_KEY, SymbolTable, named_sub, node_id
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.library_models import (
    BYTE_ARRAY_BUILT_INS, ERRNO_FUNCTION, FORMAT_ARGUMENT, HAVOC_SLICE, STRING_CONVERSION, consumed_arguments, own_models,
    refused_models,
)
from leanc.toolchain.context import leanc_runtime_dir

__all__ = [
    "ARGUMENT_RULES",
    "CHECKS_ON_AGAIN",
    "HAVOC_ASSIGNS_HOOK",
    "MEMORY_HELPERS",
    "LIBRARY_MODEL_RULE_ID",
    "LibraryModels",
    "RefusedCall",
    "called_library_functions",
    "inductive_library",
    "library_models",
    "model_sections",
    "refused_calls",
    "stores_of_unknown_size",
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
KEPT_BYTES = "__VERIFIER_leanc_kept_bytes"
BEFORE_STORE = "__VERIFIER_leanc_before_store"
AFTER_STORE = "__VERIFIER_leanc_after_store"
CBMC_STORE = "    __CPROVER_array_replace(dst, bytes);\n"
MEMORY_HELPERS = (
    "__VERIFIER_leanc_load", "__VERIFIER_leanc_store", "__VERIFIER_leanc_make_arbitrary", "__VERIFIER_leanc_after_havoc",
    "__VERIFIER_leanc_zero_symex_does_not_know", KEPT_BYTES, BEFORE_STORE,
)
STATIC_HELPER_RE = re.compile(rf"^static (?=\w+ (?:{'|'.join(MEMORY_HELPERS)})\()", re.M)
MEMORY_SECTION = "leanc_memory"
HAVOC_ASSIGNS_HOOK = "__CPROVER_contracts_write_set_havoc_slice"
STORES_LINE = '#line 1 "<builtin-library-leanc_stores_of_unknown_size>"\n'
CHECKS_ON_AGAIN = "#pragma CPROVER check pop\n"
MEMORY_COMPARISON = "memcmp"
ARGUMENT_RULES = frozenset({*FORMAT_ARGUMENT, MEMORY_COMPARISON})
MODEL_NOT_MEASURED = (
    "CBMC's model of it is not known to allow every result and effect of the C library, so CBMC could miss behaviour "
    "of the build; compute the value without it, or give it a body in the harness that allows them all"
)
BYTES_LOST = (
    "CBMC can lose bytes of what it writes when the size or the offset is no constant; use memcpy(), memset(), a loop, or "
    "__CPROVER_havoc_object() for a whole object"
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
class _Repair:
    before: str
    after: str


@cache
def model_sections() -> dict[str, str]:
    text = (leanc_runtime_dir() / LIBRARY_MODELS_FILE).read_text(encoding="utf-8")
    starts = list(SECTION_RE.finditer(text))
    ends = [match.start() for match in starts[1:]] + [len(text)]
    return {match["name"]: text[match.start() : end] for match, end in zip(starts, ends)}


def _chunk(length: int) -> str:
    return f"struct leanc_bytes_{length}"


def _copied(length: int, position: str) -> str:
    return f"*({_chunk(length)} *)(dst{position}) = *(const {_chunk(length)} *)(bytes{position});"


def _end(length: int, longest: bool) -> str:
    start = "" if longest else f"{_copied(length, '')} "
    return f"if (n >= {length}) {{ {start}{_copied(length, f' + n - {length}')} }}"


def _written_ends(lengths: list[int]) -> str:
    return "    " + "\n    else ".join(_end(length, length == lengths[0]) for length in lengths) + "\n"


def _chunks_of(largest_element: int) -> list[int]:
    longest = 1 << (2 * largest_element - 1).bit_length()
    return [longest >> halvings for halvings in range(longest.bit_length())]


def _kept(length: int, position: str, change: str) -> _Repair:
    chunk = f"*({_chunk(length)} *)"
    return _Repair(f"    {chunk}kept = {chunk}(dst{position});\n", f"{change}    {chunk}(dst{position}) = {chunk}kept;\n")


def _function(name: str, parameters: str, body: str) -> str:
    return f"static void {name}({parameters})\n{{\n__CPROVER_HIDE:;\n{body}}}\n"


def stores_of_unknown_size(objects: ObjectSizes) -> str:
    lengths, repair, store = [], _Repair("", ""), CBMC_STORE
    if objects.largest_element > 1 and objects.largest_object is None:
        lengths = _chunks_of(objects.largest_element)
        repair = _kept(lengths[0], " + n", _written_ends(lengths))
    elif objects.largest_element > 1:
        lengths = [objects.largest_object]
        repair, store = _kept(objects.largest_object, "", "    __CPROVER_array_replace(kept, bytes);\n"), ""
    types = "".join(f"{_chunk(length)} {{ char byte[{length}]; }};\n" for length in lengths)
    kept = lengths[0] if lengths else 1
    anywhere = f"    char kept[{kept}];\n    {BEFORE_STORE}(kept, dst, n);\n{store}    {AFTER_STORE}(kept, dst, bytes, n);\n"
    return "".join(
        [
            STORES_LINE, types,
            f"static __CPROVER_size_t {KEPT_BYTES}(void)\n{{\n__CPROVER_HIDE:;\n    return {kept};\n}}\n",
            _function(BEFORE_STORE, "char *kept, char *dst, __CPROVER_size_t n", repair.before),
            _function(AFTER_STORE, "char *kept, char *dst, const char *bytes, __CPROVER_size_t n", repair.after),
            _function("__VERIFIER_leanc_store_anywhere", "char *dst, const char *bytes, __CPROVER_size_t n", anywhere),
        ]
    )


def called_library_functions(tables: Iterable[SymbolTable]) -> tuple[frozenset[str], frozenset[str]]:
    functions = [symbol for table in tables for symbol in table.values() if symbol.type_id == CODE_TYPE_ID and symbol.is_global_name]
    defined = frozenset(symbol.name for symbol in functions if symbol.has_value and symbol.has_external_name)
    return frozenset(symbol.name for symbol in functions if not symbol.has_value) - defined, defined


def _model_text(functions: Iterable[str], called: Collection[str], malloc_may_fail: bool, objects: ObjectSizes) -> str:
    sections = model_sections()
    texts = [sections[name] for name in functions]
    if any(ERRNO_HELPER in text for text in texts):
        texts.append(sections[ERRNO_CHANGED if ERRNO_FUNCTION in called else ERRNO_UNREAD])
    if any(ALLOCATION_HELPER in text for text in texts):
        texts.append(sections[ALLOCATION_MAY_FAIL if malloc_may_fail else ALLOCATION_NEVER_FAILS])
    if any(helper in text for text in texts for helper in MEMORY_HELPERS):
        texts += [sections[MEMORY_SECTION], stores_of_unknown_size(objects), CHECKS_ON_AGAIN]
    return "".join(texts)


def library_models(
    called: Collection[str], defined: Collection[str], *, malloc_may_fail: bool, objects: ObjectSizes
) -> LibraryModels | None:
    functions = tuple(sorted(own_models(called, defined)))
    return LibraryModels(functions, _model_text(functions, called, malloc_may_fail, objects)) if functions else None


def inductive_library(called: Collection[str], defined: Collection[str], objects: ObjectSizes) -> LibraryModels:
    functions = tuple(sorted(own_models(called, defined)))
    text = _model_text((*functions, HAVOC_ASSIGNS_HOOK), called, False, objects)
    return LibraryModels(functions, STATIC_HELPER_RE.sub("", text))


def _literal(node: Any) -> str | None:
    *_, inner = without_casts(node)
    element = operands(inner)[0] if node_id(inner) == "address_of" and operands(inner) else None
    parts = operands(element)
    if node_id(element) != "index" or len(parts) != 2 or node_id(parts[0]) != "string_constant":
        return None
    return node_id(named_sub(parts[0], "value")) if node_id(named_sub(parts[1], "value")) == "0" else None


def _is_literal(node: Any) -> bool:
    *_, inner = without_casts(node)
    if node_id(inner) == "if":
        return all(_is_literal(part) for part in operands(inner)[1:])
    return _literal(inner) is not None


def _format_problem(reference: FunctionReference) -> str | None:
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
        return any(_holds_padding(table, part, seen) for part in operands(node))
    return any(
        named_sub(component, "#is_padding") is not None or _holds_padding(table, named_sub(component, "type"), seen)
        for component in operands(named_sub(node, "components"))
    )


def _compares_padding(table: SymbolTable, arguments: Iterable[Any]) -> bool:
    pointers = [layer for argument in arguments for layer in without_casts(argument)]
    pointees = [part for layer in pointers if node_id(named_sub(layer, "type")) == "pointer" for part in operands(named_sub(layer, "type"))]
    return any(_holds_padding(table, pointee) for pointee in pointees)


def _refusal(table: SymbolTable, reference: FunctionReference) -> str | None:
    if reference.function in FORMAT_ARGUMENT:
        problem = _format_problem(reference)
        return f"{problem}; {FORMAT_REMEDY}" if problem else None
    if reference.function == MEMORY_COMPARISON:
        if reference.arguments is None:
            return ARGUMENTS_NOT_VISIBLE
        return PADDING_COMPARED if _compares_padding(table, reference.arguments) else None
    if reference.function in BYTE_ARRAY_BUILT_INS | {HAVOC_SLICE}:
        return f"is called; {BYTES_LOST}"
    return f"is called; {MODEL_NOT_MEASURED}"


def refused_calls(table: SymbolTable, called: frozenset[str], unanswered: Collection[str] = ()) -> list[RefusedCall]:
    checked = refused_models(called) | (called & ARGUMENT_RULES.union(unanswered))
    names = {name for name in checked if name in table and not table[name].has_value}
    references = [
        reference
        for symbol in table.values()
        if not symbol.is_type and not names.isdisjoint(symbol.value_symbols)
        for reference in function_references(symbol.value_node, names)
    ]
    references += [FunctionReference(name, None, None) for name in names - {reference.function for reference in references}]
    found = [RefusedCall(item.function, reason, item.location) for item in references if (reason := _refusal(table, item)) is not None]
    return sorted({call.describe(): call for call in found}.values(), key=RefusedCall.describe)
