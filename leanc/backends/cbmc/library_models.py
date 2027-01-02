from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cache, partial
from typing import Any

from leanc.backends.cbmc.format_calls import Formats, format_problem, formats_in_use
from leanc.backends.cbmc.function_references import FunctionReference, function_references, operands, without_casts
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.listed_blocks import BlockSizes, beside_the_listed_sizes, realloc_by_size, with_blocks_by_size
from leanc.backends.cbmc.object_sizes import ObjectSizes
from leanc.backends.cbmc.properties import tally_properties
from leanc.backends.cbmc.symbol_records import COMPLEX_TYPE, RECORD_TAG_TYPES, components
from leanc.backends.cbmc.symbol_table import ARRAY_TYPE_ID, CODE_TYPE_ID, IDENTIFIER_KEY, SymbolTable, named_sub, node_id
from leanc.backends.cbmc.text_models import CHECKS_ON_AGAIN, with_formats_read, with_formats_written
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.array_check_functions import NOTES_FOR_THE_CHECKS
from leanc.rules.library_models import (
    BYTE_ARRAY_BUILT_INS, CHARACTER_TABLE, ERRNO_FUNCTION, EXACT_QUOTIENTS, FLOATING_FUNCTIONS, FORMAT_ARGUMENT, HAVOC_SLICE, HIDDEN_PLACE, LOCALE_CHANGERS,
    MEASURED_MODELS, MEMORY_WRITERS, MODEL_CALLED_BY, MODELS_OF_THE_C_LOCALE, MOVING_ALLOCATOR, OWN_ALLOCATORS, OWN_MODELS, SAME_MODEL, TEXT_WRITERS, own_models,
    refused_models,
)
from leanc.rules.named_arrays import COMPARED_BYTES
from leanc.rules.stored_arrays import APPENDING
from leanc.rules.writable_literals import POINTER_TO_A_CONSTANT
from leanc.toolchain.context import leanc_runtime_dir

__all__ = [
    "ARGUMENT_RULES",
    "ASSIGNED_RANGE_HOOK",
    "BLOCKS_OF_BYTES_NOTE",
    "BLOCK_SIZE_CHECK",
    "MEMORY_HELPER_PREFIX",
    "CHECKS_ON_AGAIN",
    "DECLARED_WITH_ANOTHER_KIND_OF_TYPE",
    "LOCALE_CHANGED",
    "MEMORY_HELPERS",
    "NOT_A_READ_OF_THE_TABLE",
    "NO_LISTED_SIZES",
    "SHARED_HELPERS",
    "LIBRARY_MODEL_RULE_ID",
    "LibraryModels",
    "RefusedCall",
    "WRONG_BLOCK_SIZE",
    "allocators_with_a_size_check",
    "array_check_model",
    "beside_the_block_sizes",
    "called_library_functions",
    "for_the_probes",
    "formats_in_use",
    "hidden_place_model",
    "inductive_library",
    "known_object_model",
    "library_models",
    "memory_text",
    "model_sections",
    "pointer_parts_model",
    "refused_calls",
    "with_noted_stores",
]

LIBRARY_MODELS_FILE, KNOWN_OBJECT_FILE, ARRAY_CHECKS_FILE, POINTER_PARTS_FILE = "library_models.c", "known_object.c", "array_checks.c", "pointer_parts.c"
LIBRARY_MODEL_RULE_ID = "library-model"
SECTION_RE = re.compile(r'^#line 1 "<builtin-library-(?P<name>\w+)>"$', re.M)
ERRNO_CHANGED = "leanc_errno_changed"
ERRNO_UNREAD = "leanc_errno_unread"
ALLOCATION_MAY_FAIL = "leanc_allocation_may_fail"
ALLOCATION_NEVER_FAILS = "leanc_allocation_never_fails"
BLOCKS_OF_ELEMENTS = "leanc_blocks_of_elements"
BLOCKS_OF_BYTES = "leanc_blocks_of_bytes"
ERRNO_HELPER = "leanc_library_errno"
RANGE_ERROR_NOTED = "leanc_range_error_noted"
RANGE_ERROR_UNREAD = "leanc_range_error_unread"
RANGE_ERROR_HELPER = "leanc_library_range_error"
SHARED_HELPERS = ("leanc_character_class", "leanc_string_to_number")
BYTES_APART, TEXT_COPIED = "leanc_bytes_apart", "leanc_text_copied"
EVERY_TEXT_IS_SEEN, A_TEXT_IS_UNSEEN = "leanc_every_text_is_seen", "leanc_a_text_is_unseen"
ALLOCATION_HELPER = "leanc_library_allocation_fails"
MEMORY_HELPER_PREFIX = "__VERIFIER_leanc_"
MEMORY_HELPERS = (
    "__VERIFIER_leanc_load", "__VERIFIER_leanc_store", "__VERIFIER_leanc_make_arbitrary", "__VERIFIER_leanc_after_havoc",
    "__VERIFIER_leanc_zero_symex_does_not_know", "__VERIFIER_leanc_way_of_a_havoc", "__VERIFIER_leanc_kept_bytes",
    "__VERIFIER_leanc_before_store",
)
LAST_CHARACTER, WITH_IT_NOTED = "    return dst;\n", f"    {COMPARED_BYTES}(1, last - dst);\n    return dst;\n"
DIFFERENCE_FOUND, NOTHING_LEFT_TO_COMPARE_RE = "return ch1 < ch2", re.compile(r"^( +)(return 0;)$", re.M)
STATIC_HELPER_RE = re.compile(rf"^static (?=\w+ (?:{'|'.join(MEMORY_HELPERS)})\()", re.M)
MEMORY_SECTION = "leanc_memory"
KNOWN_OBJECT_SECTION = "leanc_known_object"
MOST_CHARACTERS_COMPARED = 256
KNOWN_OBJECT_FACTS = "enum {{ leanc_null_is_kept = {:d}, leanc_offsets_are_dropped = {:d}, leanc_longest_literal = {:d} }};\n"
TEXT_SECTION, TEXT_HELPER_PREFIX = "leanc_text", "leanc_text_"
CHECK_RE = re.compile(r"^(_Bool __VERIFIER_\w+\([^)]*\)\n\{\n).*?^\}$", re.M | re.S)
A_CHECK_THAT_HOLDS = r"\1__CPROVER_HIDE:;\n    return 1;\n}"
NOTE_RE = re.compile(rf"^(void (?:{'|'.join(NOTES_FOR_THE_CHECKS)})\([^)]*\)\n\{{\n).*?^\}}$", re.M | re.S)
A_NOTE_NOBODY_READS = r"\1__CPROVER_HIDE:;\n}"
NO_FORMATS: Mapping[str, Formats] = {}
STORED, COPIED = "__VERIFIER_bytes_stored", "__VERIFIER_bytes_copied"
NOTES = f"void {STORED}(const void *, __CPROVER_size_t); void {COPIED}(const void *, __CPROVER_size_t, const void *);\n"
NOTED_STORES = (
    (re.compile(r"(?<=^        )__VERIFIER_leanc_store\(dst, bytes, n\);$", re.M), f"{COPIED}(dst, n, src);"),
    (re.compile(r"(?<=^        )__VERIFIER_leanc_store\(s, \(const char \*\)bytes, n\);$", re.M), f"{STORED}(s, n);"),
    (re.compile(r"(?<=^    )__VERIFIER_leanc_store\(dst, leanc_any_bytes, n\);$", re.M), f"{STORED}(dst, n);"),
    (re.compile(r"(?<=^        )__VERIFIER_leanc_keep_bytes\((\w+), (\w+)\);$", re.M), rf"{COPIED}(\1, __CPROVER_OBJECT_SIZE(\2), \2);"),
    (re.compile(r"(?<=^        )(dst|end)\[([ij])\] = ch;$", re.M), rf"{STORED}(\1 + \2, 1);"),
    (re.compile(r"(?<=^        )\*last = '\\0';$", re.M), f"{STORED}(last, 1);"),
    (re.compile(r"\*\(\{ &s\[([^]]+)\]; \}\)(?= = )"), rf"{STORED}(s + (\1), 1);"),
)
NO_TYPED_BLOCKS = "leanc_no_typed_blocks"
NOTED_TYPED_BLOCKS = "leanc_noted_typed_blocks"
UNKNOWN_TYPED_BLOCKS = "leanc_unknown_typed_blocks"
ASSIGNED_RANGE_HOOK = "__CPROVER_contracts_write_set_havoc_slice"
OBJECTS_LINE = '#line 1 "<builtin-library-leanc_objects>"\n'
WRITE_ENDS_LINE = '#line 1 "<builtin-library-leanc_write_ends>"\n'
CUTS_A_MEMBER = """#line 1 "<builtin-library-leanc_cuts_a_member>"
static __CPROVER_bool __VERIFIER_leanc_cuts_a_member(__CPROVER_size_t size, __CPROVER_size_t at, __CPROVER_size_t n)
{{
__CPROVER_HIDE:;
{records}    return (at & 1) == 2;
}}
"""
WITHOUT_ELEMENTS = """#line 1 "<builtin-library-leanc_without_elements>"
static __CPROVER_bool __VERIFIER_leanc_without_elements(const char *dst)
{{
__CPROVER_HIDE:;
    __CPROVER_size_t size = __CPROVER_OBJECT_SIZE(dst);
    return __CPROVER_DYNAMIC_OBJECT(dst) ? {blocks:d} : {named};
}}

static __CPROVER_bool __VERIFIER_leanc_loses_bytes_at(__CPROVER_size_t size, __CPROVER_size_t at)
{{
__CPROVER_HIDE:;
{records}    return 0;
}}
"""
MEMORY_COMPARISON = "memcmp"
FLOATING_REGISTERS, COMPILER_BUILT_IN_PREFIX = frozenset({"floatbv", "vector", COMPLEX_TYPE}), "__builtin_"
READ_OF_A_CHARACTER_CLASS = ("side_effect", "dereference", "+", "dereference", "typecast")
ARGUMENT_RULES = frozenset({*FORMAT_ARGUMENT, MEMORY_COMPARISON, CHARACTER_TABLE})
BLOCK_SIZE_CHECK = "leanc_model: the block has the size the program asks for"
WRONG_BLOCK_SIZE = "CBMC does not give every block of the heap the size the program asks for, so nothing this run reports counts"
BLOCKS_OF_BYTES_NOTE = (
    "where CBMC took the type of the elements of a heap block from a sizeof in its size, it gave a block another size than the program "
    "asks for, failed, could not decide the size, or could not make a range of a block arbitrary; nothing of that run counts, and the "
    "runs were repeated with blocks of bytes, which have the size asked for"
)
NO_LISTED_SIZES = "the run with one heap block for every size gave no result; blocks of any size were used again"
MODEL_NOT_MEASURED = (
    "CBMC's model of it is not known to allow every result and effect of the C library, so CBMC could miss behaviour "
    "of the build; compute the value without it, or give it a body in the harness that allows them all"
)
BYTES_LOST = (
    "CBMC can lose bytes of what it writes when the size or the offset is no constant; use memcpy(), memset(), a loop, or "
    "__CPROVER_havoc_object() for a whole object"
)
NOT_A_READ_OF_THE_TABLE = (
    "is used otherwise than the macros of <ctype.h> use it, and CBMC reports no write to a constant table; "
    "call isalpha(), isdigit() or another function of <ctype.h> instead"
)
LOCALE_CHANGED = (
    "changes the locale, but Lean C's models of isalpha(), strtol(), strcasecmp() and the like hold for the C locale only; "
    "remove the call, or compare characters with constants instead of calling those functions"
)
DECLARED_WITH_ANOTHER_KIND_OF_TYPE = (
    "is declared with a floating-point type where the library function has an integer or a pointer, or the reverse: the build "
    "passes such a value in another register, CBMC converts it; include the header that declares the function"
)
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
    with_blocks_of_bytes: Callable[[], str] | None = None
    with_blocks_by_size: Callable[..., str] | None = None
    typed_blocks_first: bool = False
    sizes_are_settled: bool = False
    of_any_size: LibraryModels | None = None

    @property
    def sizes_are_listed(self) -> bool:
        return self.of_any_size is not None


@cache
def array_check_model() -> str:
    return (leanc_runtime_dir() / ARRAY_CHECKS_FILE).read_text(encoding="utf-8")


@cache
def pointer_parts_model() -> str:
    return (leanc_runtime_dir() / POINTER_PARTS_FILE).read_text(encoding="utf-8")


def with_noted_stores(models: str) -> str:
    for store, note in NOTED_STORES:
        models = store.sub(rf"{note} \g<0>", models)
    return f"{NOTES}{models}"


@cache
def known_object_model(checks: PointerChecks, literals: frozenset[str]) -> str:
    text = (leanc_runtime_dir() / KNOWN_OBJECT_FILE).read_text(encoding="utf-8")
    texts = (literal for literal in literals if checks.include_comparisons and not literal.startswith(POINTER_TO_A_CONSTANT))
    longest = min(max((len(literal.encode()) for literal in texts), default=0), MOST_CHARACTERS_COMPARED)
    return KNOWN_OBJECT_FACTS.format(checks.keep_null, checks is PointerChecks.WITHOUT_OFFSETS, longest) + text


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


def _ends_text(ends: list[int]) -> str:
    parameters = "char *dst, const char *bytes, __CPROVER_size_t n"
    return f"{WRITE_ENDS_LINE}static void __VERIFIER_leanc_write_ends({parameters})\n{{\n__CPROVER_HIDE:;\n{_written_ends(ends)}}}\n"


def _cuts_text(objects: ObjectSizes) -> str:
    records = [f"    if ({size}) {{ if ({cuts}) {{ return 1; }} }}\n" for size, cuts in sorted(objects.cut_records)]
    return CUTS_A_MEMBER.format(records="".join(records))


def _without_elements_text(objects: ObjectSizes) -> str:
    named = " || ".join(f"size == {size}" for size in sorted(objects.without_elements)) or "0"
    records = [f"    if (size == {size} && ({places})) {{ return 1; }}\n" for size, places in sorted(objects.lossy_places)]
    return WITHOUT_ELEMENTS.format(blocks=objects.longest_block_element <= 1, named=f"({named})", records="".join(records))


def _objects_text(objects: ObjectSizes, ends: list[int], *, blocks_are_bytes: bool, blocks_apart: bool) -> str:
    constants = {
        "leanc_only_bytes": objects.longest_element <= 1,
        "leanc_every_object_fits": objects.every_object_fits,
        "leanc_every_named_object_fits": objects.every_named_object_fits,
        "leanc_blocks_are_bytes": blocks_are_bytes,
        "leanc_blocks_apart": blocks_apart,
    }
    types = "".join(f"{_chunk(length)} {{ char byte[{length}]; }};\n" for length in sorted({objects.window, *ends}))
    names = f"typedef {_chunk(objects.window)} leanc_window;\ntypedef {_chunk(ends[0])} leanc_end;\n"
    return f"{OBJECTS_LINE}enum {{ {', '.join(f'{name} = {int(value)}' for name, value in constants.items())} }};\n{types}{names}"


def _typed_blocks(objects: ObjectSizes, blocks_are_bytes: bool) -> str:
    if objects.longest_block_element <= 1:
        return NO_TYPED_BLOCKS
    return NOTED_TYPED_BLOCKS if blocks_are_bytes else UNKNOWN_TYPED_BLOCKS


def memory_text(objects: ObjectSizes, *, blocks_are_bytes: bool, blocks_apart: bool) -> str:
    sections = model_sections()
    known_object = sections[KNOWN_OBJECT_SECTION] if blocks_apart else ""
    longest = 1 << (2 * max(objects.longest_element, 1) - 1).bit_length()
    ends = [longest >> halvings for halvings in range(longest.bit_length())]
    blocks_apart = blocks_apart and objects.longest_element > 1
    typed_blocks = _typed_blocks(objects, blocks_are_bytes) if blocks_apart else UNKNOWN_TYPED_BLOCKS
    known = _objects_text(objects, ends, blocks_are_bytes=blocks_are_bytes, blocks_apart=blocks_apart)
    by_type = [_without_elements_text(objects), _cuts_text(objects), _ends_text(ends), sections[typed_blocks], known_object]
    return "".join([known, sections[MEMORY_SECTION], *by_type, CHECKS_ON_AGAIN])


def for_the_probes(models: str) -> str:
    return NOTE_RE.sub(A_NOTE_NOBODY_READS, CHECK_RE.sub(A_CHECK_THAT_HOLDS, models))


def hidden_place_model() -> str:
    return model_sections()[HIDDEN_PLACE]


def called_library_functions(tables: Iterable[SymbolTable]) -> tuple[frozenset[str], frozenset[str]]:
    functions = [symbol for table in tables for symbol in table.values() if symbol.type_id == CODE_TYPE_ID and symbol.is_global_name]
    defined = frozenset(symbol.name for symbol in functions if symbol.has_value and symbol.has_external_name)
    return frozenset(symbol.name for symbol in functions if not symbol.has_value) - defined, defined


def _with_compared_bytes(section: str) -> str:
    noted = NOTHING_LEFT_TO_COMPARE_RE.sub(rf"\1{COMPARED_BYTES}(1, i);\n\1\2", section)
    noted = noted.replace(DIFFERENCE_FOUND, f"{COMPARED_BYTES}(1, i + 1);\n            {DIFFERENCE_FOUND}").replace(LAST_CHARACTER, WITH_IT_NOTED)
    return noted.replace("\n", f"\n__CPROVER_size_t {COMPARED_BYTES}(_Bool, __CPROVER_size_t);\n", 1)


def _section(sections: Mapping[str, str], function: str, formats: Formats | None, *, notes_compared_bytes: bool) -> str:
    model = SAME_MODEL.get(function, function)
    text = sections[model].replace(model, function)
    if notes_compared_bytes and (DIFFERENCE_FOUND in text or function in APPENDING):
        return _with_compared_bytes(text)
    if formats is None:
        return text
    reading = with_formats_written if function in TEXT_WRITERS else with_formats_read
    return reading(text, formats.texts, are_complete=formats.are_complete)


def _model_text(
    functions: Collection[str],
    called: Collection[str],
    formats: Mapping[str, Formats] = NO_FORMATS,
    *,
    malloc_may_fail: bool,
    every_text_is_seen: bool,
    blocks_of_bytes: bool,
    blocks_by_size: bool = False,
) -> str:
    sections = dict(model_sections())
    if blocks_by_size:
        sections[MOVING_ALLOCATOR] = realloc_by_size(sections)
    texts = [_section(sections, name, formats.get(name), notes_compared_bytes=COMPARED_BYTES in called) for name in functions]
    if any(TEXT_COPIED in text for text in texts):
        texts.append(sections[EVERY_TEXT_IS_SEEN if every_text_is_seen else A_TEXT_IS_UNSEEN])
    texts += [sections[helper] for helper in (*SHARED_HELPERS, BYTES_APART) if any(helper in text for text in texts)]
    if any(RANGE_ERROR_HELPER in text for text in texts):
        texts.append(sections[RANGE_ERROR_NOTED if ERRNO_FUNCTION in called else RANGE_ERROR_UNREAD])
    if any(TEXT_HELPER_PREFIX in text for text in texts):
        texts.append(sections[TEXT_SECTION])
    if any(ERRNO_HELPER in text for text in texts):
        texts.append(sections[ERRNO_CHANGED if ERRNO_FUNCTION in called else ERRNO_UNREAD])
    if any(ALLOCATION_HELPER in text for text in texts):
        texts.append(sections[ALLOCATION_MAY_FAIL if malloc_may_fail else ALLOCATION_NEVER_FAILS])
        texts.append(sections[BLOCKS_OF_BYTES if blocks_of_bytes else BLOCKS_OF_ELEMENTS])
    return "".join(texts)


def _memory_of(objects: ObjectSizes, *, blocks_of_bytes: bool, blocks_apart: bool) -> str:
    return memory_text(objects, blocks_are_bytes=blocks_of_bytes and not objects.other_objects, blocks_apart=blocks_apart)


def _copies_blocks_as_bytes(supplied: Collection[str], objects: Callable[[], ObjectSizes]) -> bool:
    return not MEMORY_WRITERS.isdisjoint(supplied) or (MOVING_ALLOCATOR in supplied and not objects().long_elements_stay)


def _for_the_blocks(
    functions: Iterable[str], supplied: Collection[str], objects: Callable[[], ObjectSizes], text: Callable[[bool], str]
) -> LibraryModels:
    in_order = tuple(sorted(functions))
    if OWN_ALLOCATORS.isdisjoint(in_order) or _copies_blocks_as_bytes(supplied, objects):
        return LibraryModels(in_order, text(True))
    return LibraryModels(in_order, text(False), partial(text, True))


def library_models(
    called: Collection[str],
    defined: Collection[str],
    formats: Mapping[str, Formats] = NO_FORMATS,
    *,
    malloc_may_fail: bool,
    objects: Callable[[], ObjectSizes],
    every_text_is_seen: bool = False,
) -> LibraryModels | None:
    functions, objects = own_models(called, defined), cache(objects)

    def text(blocks_of_bytes: bool, blocks_by_size: bool = False) -> str:
        models = _model_text(
            sorted(functions), called, formats, malloc_may_fail=malloc_may_fail, every_text_is_seen=every_text_is_seen,
            blocks_of_bytes=blocks_of_bytes, blocks_by_size=blocks_by_size,
        )
        if MEMORY_HELPER_PREFIX not in models:
            return models
        return models + _memory_of(objects(), blocks_of_bytes=blocks_of_bytes, blocks_apart=True)

    def by_size(sizes: BlockSizes | None, *, hold_pointers: bool = False) -> str:
        return with_blocks_by_size(text(True, blocks_by_size=True), model_sections(), sizes, hold_pointers=hold_pointers)

    if not functions:
        return None
    models = _for_the_blocks(functions, functions, objects, text)
    chooses = MOVING_ALLOCATOR not in functions or MODEL_CALLED_BY[MOVING_ALLOCATOR] in functions
    return replace(models, with_blocks_by_size=by_size) if chooses and not functions.isdisjoint(OWN_ALLOCATORS) else models


def inductive_library(
    called: Collection[str],
    defined: Collection[str],
    copy_models: Collection[str],
    objects: ObjectSizes,
    *,
    assigns_ranges: bool,
) -> LibraryModels:
    supplied = own_models(called, defined)
    functions = supplied.difference(copy_models)
    ranges = model_sections()[ASSIGNED_RANGE_HOOK] if assigns_ranges else ""

    def text(blocks_of_bytes: bool) -> str:
        models = _model_text(sorted(functions), called, malloc_may_fail=False, every_text_is_seen=False, blocks_of_bytes=blocks_of_bytes)
        memory = _memory_of(objects, blocks_of_bytes=blocks_of_bytes, blocks_apart=False)
        return STATIC_HELPER_RE.sub("", ranges + models + memory)

    return _for_the_blocks(functions, supplied, lambda: objects, text)


def _size_checks(results: Iterable[dict]) -> list[dict]:
    return [result for result in results if result.get("description") == BLOCK_SIZE_CHECK]


def allocators_with_a_size_check(results: Iterable[dict]) -> list[str]:
    return sorted(str(check.get("property")).partition(".")[0] for check in _size_checks(results))


def beside_the_block_sizes(
    results: list[dict], allocators: Collection[str], *, blocks_are_bytes: bool, sizes_are_listed: bool = False
) -> list[dict] | None:
    if sizes_are_listed:
        beside = beside_the_listed_sizes(results)
        return None if beside is None else beside_the_block_sizes(beside, allocators, blocks_are_bytes=blocks_are_bytes)
    sizes = tally_properties(_size_checks(results))
    if sizes.violated or (sizes.undecided and not blocks_are_bytes) or allocators_with_a_size_check(results) != sorted(allocators):
        return None
    return [result for result in results if result.get("description") != BLOCK_SIZE_CHECK] + sizes.undecided


def _held(table: SymbolTable, node: Any, seen: frozenset[str] = frozenset()) -> Iterator[Any]:
    yield node
    if node_id(node) in RECORD_TAG_TYPES:
        tag = node_id(named_sub(node, IDENTIFIER_KEY)) or ""
        if tag in table and tag not in seen:
            yield from _held(table, table[tag].type_node, seen | {tag})
    elif node_id(node) == ARRAY_TYPE_ID:
        for part in operands(node):
            yield from _held(table, part, seen)
    for component in components(node):
        yield component
        yield from _held(table, named_sub(component, "type"), seen)


def _holds_padding(table: SymbolTable, node: Any) -> bool:
    return any(named_sub(part, "#is_padding") is not None for part in _held(table, node))


def _compares_padding(table: SymbolTable, arguments: Iterable[Any]) -> bool:
    pointers = [layer for argument in arguments for layer in without_casts(argument)]
    pointees = [part for layer in pointers if node_id(named_sub(layer, "type")) == "pointer" for part in operands(named_sub(layer, "type"))]
    return any(_holds_padding(table, pointee) for pointee in pointees)


def _agrees_on_the_registers(table: SymbolTable, name: str) -> bool:
    declared = table[name].type_node
    parameters = [named_sub(part, "type") for part in operands(named_sub(declared, "parameters"))]
    floating = [any(node_id(part) in FLOATING_REGISTERS for part in _held(table, one)) for one in [named_sub(declared, "return_type"), *parameters]]
    return floating == [name in FLOATING_FUNCTIONS.union(EXACT_QUOTIENTS)] * len(floating)


def _declared_otherwise(table: SymbolTable, called: Collection[str]) -> list[RefusedCall]:
    modelled = (OWN_MODELS | MEASURED_MODELS).intersection(called, table)
    declared = [table[name] for name in modelled if not (table[name].has_value or name.startswith(COMPILER_BUILT_IN_PREFIX))]
    return [
        RefusedCall(symbol.name, DECLARED_WITH_ANOTHER_KIND_OF_TYPE, Location(file=symbol.file, line=int(symbol.line)) if symbol.line else None)
        for symbol in declared
        if not _agrees_on_the_registers(table, symbol.name)
    ]


def _refusal(table: SymbolTable, reference: FunctionReference, changes_the_locale: Collection[str], *, under_dfcc: bool) -> str | None:
    if reference.function in changes_the_locale:
        return LOCALE_CHANGED
    if reference.function in FORMAT_ARGUMENT:
        return format_problem(reference, arguments_arrive=not under_dfcc)
    if reference.function == MEMORY_COMPARISON:
        if reference.arguments is None:
            return ARGUMENTS_NOT_VISIBLE
        return PADDING_COMPARED if _compares_padding(table, reference.arguments) else None
    if reference.function == CHARACTER_TABLE:
        return None if tuple(map(node_id, reference.enclosing)) == READ_OF_A_CHARACTER_CLASS else NOT_A_READ_OF_THE_TABLE
    if reference.function in BYTE_ARRAY_BUILT_INS | {HAVOC_SLICE}:
        return f"is called; {BYTES_LOST}"
    return f"is called; {MODEL_NOT_MEASURED}"


def _locale_changers(table: SymbolTable, called: Collection[str]) -> frozenset[str]:
    if MODELS_OF_THE_C_LOCALE.isdisjoint(called):
        return frozenset()
    return frozenset(name for name in LOCALE_CHANGERS.intersection(table) if table[name].has_external_name)


def refused_calls(table: SymbolTable, called: frozenset[str], *, under_dfcc: bool = False) -> list[RefusedCall]:
    checked = refused_models(called) | (called & (ARGUMENT_RULES | {HAVOC_SLICE} if under_dfcc else ARGUMENT_RULES))
    changers = _locale_changers(table, called)
    undefined = {name for name in checked | changers if name in table and not table[name].has_value}
    names = undefined | changers
    references = [
        reference
        for symbol in table.values()
        if not symbol.is_type and not names.isdisjoint(symbol.value_symbols)
        for reference in function_references(symbol.value_node, names)
    ]
    references += [FunctionReference(name, None, None) for name in undefined - {reference.function for reference in references}]
    reasons = [(item, _refusal(table, item, changers, under_dfcc=under_dfcc)) for item in references]
    found = [RefusedCall(item.function, reason, item.location) for item, reason in reasons if reason is not None]
    found += _declared_otherwise(table, called)
    return sorted({call.describe(): call for call in found}.values(), key=RefusedCall.describe)
