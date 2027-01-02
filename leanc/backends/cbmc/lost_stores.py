from __future__ import annotations

import posixpath
import re
import sys
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import replace
from functools import partial
from itertools import pairwise
from typing import Any, TypeVar

from leanc.backends.cbmc.argv import JSON_OUTPUT, byte_operations_argv
from leanc.backends.cbmc.library_models import MEMORY_HELPER_PREFIX
from leanc.backends.cbmc.output import CBMC_JSON
from leanc.backends.cbmc.symbol_records import CONSTANT_ID, HEXADECIMAL_BASE, SEQUENCE_TYPES, TypeSizes, UnreadableType
from leanc.backends.cbmc.symbol_table import ARRAY_TYPE_ID, PSEUDO_FILE_PREFIX, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id
from leanc.foundation.errors import JSON_LOAD_ERRORS
from leanc.rules.pointer_stores import UNNAMED_RECORD, LostStore
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK, PLACE_CHECK
from leanc.rules.record_layout import BITS_PER_BYTE

__all__ = [
    "LOST_STORE_RULE_ID", "UnreadableListing", "exact_lost_stores", "hold_shifted_bit_fields", "lost_stores", "may_lose_bytes", "names_a_byte_twice",
    "shortened_records", "stores_into_parts",
]

Problem = TypeVar("Problem")

LOST_STORE_RULE_ID = "lost-store"
VALUE_KEY, POINTER_KEY = "Value", "Pointer"
ACCESS_RE = re.compile(r'\bbyte_extract_\w+\((?!")')
ONE_BYTE_RE = re.compile(r"(?:(?:un)?signedbv|c_bool)\[8\]")
RENAMING_RE = re.compile(r"![\d@#]+|\$link\d+")
SCOPE_RE = re.compile(r"\b(\w+)::")
SHORTENED_RE = re.compile(r"\bcast\([^\s()]+, struct (?:[\w$]+::)*tag-(?:(?P<tag>\w+)(?:\$link\d+)?|#anon\S*\])\)")
SIGN_RE = re.compile(r"""\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[(\[{)\]},]""", re.DOTALL)
OPENING, CLOSING = frozenset("([{"), frozenset(")]}")
UPDATES_HEADING = "\nByte Updates:\n"
UPDATES_COUNT_RE = re.compile(r"^Number of byte updates: (\d+)$", re.MULTILINE)
UPDATE_RE = re.compile(r"\bbyte_update_\w+\(")
PLACE_RE = re.compile(r"^// \d+(?: file (?P<file>.+?))?(?: line (?P<line>\d+))?(?: function (?P<function>\S+))?(?: no location)? ?$", re.MULTILINE)
WHOLE_VARIABLE_RE = re.compile(r"[\w$:]+(?:!\d+(?:@\d+)?)?#\d+")
KNOWN_PLACE_RE, PLACE_BEHIND_THE_START_RE = re.compile(r"-?\d+u?l*"), re.compile(r"-?0*[1-9]\d*u?l*")
TYPES_OF_ONE_BYTE = frozenset({"char", "signed char", "unsigned char", "_Bool", "int8_t", "uint8_t"})
QUALIFIER_RE = re.compile(r"\b(?:const|volatile|_Atomic) ")
TYPE_OF_A_SYSTEM_HEADER_RE = re.compile(
    r"_\w*|\w+_t|(?:atomic|fd|u)_\w+|u(?:int|long|short)|FILE|va_list|(?:sig)?jmp_buf|memory_order|once_flag|v8hi_u"
)
FUNCTIONS_THAT_PROBE_ONE_BYTE = frozenset({KNOWN_OBJECT_CHECK, PLACE_CHECK})
UPDATES_RE = re.compile(r'(?<!\\)"byteUpdateStats":\s*\{\s*"byteUpdateList":\s*\[')
BETWEEN_STEPS_RE, LAST_STEP_RE = re.compile(r"[\s,]*"), re.compile(r'\s*\]\s*,\s*"numOfUpdates":\s*(\d+)')
STEP_KEY, LOCATION_KEY = "ssaExpr", "sourceLocation"
UPDATE_PREFIX, WRITTEN_AS_KEY, INSIDE = "byte_update_", "expression", frozenset({"member", "index"})
ANYWHERE = (-sys.maxsize, sys.maxsize)
UNREADABLE = -1


class UnreadableListing(ValueError):
    pass


def _is_an_added_helper(function: str, tables: Iterable[SymbolTable]) -> bool:
    is_added = function.startswith(MEMORY_HELPER_PREFIX) or function in FUNCTIONS_THAT_PROBE_ONE_BYTE
    return is_added and not any(function in table and table[function].has_value for table in tables)


def _arguments(text: str, begin: int) -> list[str]:
    depth, found = 0, []
    for sign in SIGN_RE.finditer(text, begin):
        depth += (sign[0] in OPENING) - (sign[0] in CLOSING)
        if depth < 0 or depth == 0 and sign[0] == ",":
            found.append(text[begin : sign.start()].strip())
            begin = sign.end()
        if depth < 0:
            return found
    return []


def _is_an_array_of_bytes(types: TypeSizes, node: Any) -> bool:
    node = types.resolved(node)
    return node_id(node) in SEQUENCE_TYPES and types.width(node["sub"][0]) <= BITS_PER_BYTE


def _is_a_buffer(name: str, tables: Iterable[SymbolTable]) -> bool:
    held = [(TypeSizes(table), table[name].type_node) for table in tables if name in table]
    try:
        return bool(held) and all(_is_an_array_of_bytes(types, node) for types, node in held)
    except UnreadableType:
        return False


def _holds_a_shifted_bit_field(types: TypeSizes, node: Any) -> bool:
    try:
        return bool(types.shifted_bit_fields(node))
    except UnreadableType:
        return True


def hold_shifted_bit_fields(tables: Iterable[SymbolTable]) -> bool:
    return any(symbol.is_type and _holds_a_shifted_bit_field(TypeSizes(table), symbol.type_node) for table in tables for symbol in table.values())


def may_lose_bytes(messages: Iterable[dict], tables: Collection[SymbolTable]) -> bool:
    judged = (message for message in messages if ACCESS_RE.search(message.get(VALUE_KEY, "")))
    values = {
        RENAMING_RE.sub("", message[VALUE_KEY])
        for message in judged
        if (scope := SCOPE_RE.search(message[POINTER_KEY])) is None or not _is_an_added_helper(scope[1], tables)
    }
    accesses = (_arguments(value, access.end()) for value in values for access in ACCESS_RE.finditer(value))
    one_byte_counts = hold_shifted_bit_fields(tables)
    objects = {access[0] if access else "" for access in accesses if not access or one_byte_counts or ONE_BYTE_RE.fullmatch(access[-1]) is None}
    return not all(_is_a_buffer(name, tables) for name in objects)


def _store(place: dict) -> LostStore:
    file = posixpath.normpath(place.get("file") or PSEUDO_FILE_PREFIX)
    return LostStore(file, int(place.get("line") or 0), place.get("function") or "", file.startswith(PSEUDO_FILE_PREFIX))


def _of_the_project(stores: Iterable[LostStore], tables: Collection[SymbolTable]) -> frozenset[LostStore]:
    return frozenset(store for store in stores if not (store.is_in_the_library and _is_an_added_helper(store.function, tables)))


def _width(types: TypeSizes, node: Any) -> int:
    try:
        return types.width(node)
    except UnreadableType:
        return UNREADABLE


def _types_of_one_byte(tables: Iterable[SymbolTable]) -> frozenset[str]:
    named = [(symbol.base_name, _width(TypeSizes(table), symbol.type_node)) for table in tables for symbol in table.values() if symbol.is_type]
    wide = {name for name, width in named if not 0 <= width <= BITS_PER_BYTE}
    return (TYPES_OF_ONE_BYTE | {name for name, _ in named if name and not TYPE_OF_A_SYSTEM_HEADER_RE.fullmatch(name)}) - wide


def _may_miss_its_part(update: list[str], of_one_byte: Collection[str], *, may_cut_a_bit_field: bool) -> bool:
    if len(update) != 4:
        return True
    changed, place, _, stored = update
    if may_cut_a_bit_field:
        return KNOWN_PLACE_RE.fullmatch(place) is not None
    is_known = PLACE_BEHIND_THE_START_RE.fullmatch(place) is not None
    return is_known and QUALIFIER_RE.sub("", stored) not in of_one_byte and WHOLE_VARIABLE_RE.fullmatch(changed) is None


def _steps_listed(listing: str) -> Iterator[tuple[dict, list[Callable[[], list[str]]]]]:
    _, heading, listed = listing.rpartition(UPDATES_HEADING)
    counted = UPDATES_COUNT_RE.findall(listed)
    found = len(UPDATE_RE.findall(listed))
    if not heading or [str(found)] != counted:
        raise UnreadableListing(f"{found} byte updates found, CBMC counts {', '.join(counted) or 'none'}")
    places = [*PLACE_RE.finditer(listed)]
    for place, end in zip(places, [*(place.start() for place in places[1:]), len(listed)]):
        yield place.groupdict(), [partial(_arguments, listed, update.end()) for update in UPDATE_RE.finditer(listed, place.end(), end)]


def stores_into_parts(listing: str, tables: Collection[SymbolTable]) -> frozenset[LostStore]:
    may_miss = partial(_may_miss_its_part, of_one_byte=_types_of_one_byte(tables), may_cut_a_bit_field=hold_shifted_bit_fields(tables))
    lost = {_store(place) for place, updates in _steps_listed(listing) if any(may_miss(arguments()) for arguments in updates)}
    return _of_the_project(lost, tables)


def _widths(value: Any, tables: Iterable[SymbolTable]) -> set[int]:
    return {_width(TypeSizes(table), named_sub(value, "type")) for table in tables} - {UNREADABLE}


def _type_of_the_object(step: dict) -> Any:
    written = step["sub"][0] if step["id"] == "=" else {}
    node = named_sub(written, WRITTEN_AS_KEY) if node_id(written) == SYMBOL_EXPRESSION_ID else None
    while node_id(node) in INSIDE:
        node = node["sub"][0]
    return named_sub(node, "type")


def _is_a_whole_block_of_bytes(node: Any) -> bool:
    is_a_whole_block = node_id(node) == ARRAY_TYPE_ID and node_id(named_sub(node, "size")) == SYMBOL_EXPRESSION_ID
    return is_a_whole_block and 0 <= _width(TypeSizes({}), node["sub"][0]) <= BITS_PER_BYTE


def _begin(place: dict) -> int:
    return int(node_id(named_sub(place, "value")), HEXADECIMAL_BASE) * BITS_PER_BYTE


def _is_cut(field: tuple[int, int], begin: int, end: int) -> bool:
    return begin < field[1] and end > field[0] and not (begin <= field[0] and end >= field[1])


def _cuts_a_bit_field(array: Any, begin: int, widths: set[int], tables: Iterable[SymbolTable]) -> bool:
    if node_id(array) not in SEQUENCE_TYPES or node_id(named_sub(array, "size")) == CONSTANT_ID:
        return False
    element = array["sub"][0]
    layouts = [(types.width(element), types.shifted_bit_fields(element)) for types in map(TypeSizes, tables) if _width(types, element) != UNREADABLE]
    for size, fields in layouts:
        for end in (begin + width for width in widths) if fields else ():
            touched = {place // size * size for place in (begin, end - 1)}
            if any(_is_cut(field, begin - start, end - start) for start in touched for field in fields):
                return True
    return not layouts or (not widths and any(fields for _, fields in layouts))


def _loses_bytes(update: dict, of_the_object: Any, tables: Collection[SymbolTable]) -> bool:
    changed, place, stored = update["sub"]
    if node_id(place) != CONSTANT_ID:
        return False
    here, there, written = _widths(changed, tables), _widths(stored, tables), named_sub(changed, "type")
    if written == of_the_object or _is_a_whole_block_of_bytes(written):
        return _cuts_a_bit_field(written, _begin(place), there, tables)
    if not here or not there:
        return True
    return _begin(place) + max(there) > min(here)


def _updates(step: dict) -> Iterator[dict]:
    pending = [step]
    while pending:
        node = pending.pop()
        if node["id"].startswith(UPDATE_PREFIX):
            yield node
        pending += node.get("sub", ())


def _steps(listing: str) -> Iterator[tuple[dict, list[dict]]]:
    begin = UPDATES_RE.search(listing)
    if begin is None:
        raise UnreadableListing("no list of byte updates")
    place, found = begin.end(), 0
    while (last := LAST_STEP_RE.match(listing, place)) is None:
        step, place = CBMC_JSON.raw_decode(listing, BETWEEN_STEPS_RE.match(listing, place).end())
        updates = [*_updates(step[STEP_KEY])]
        found += len(updates)
        yield step, updates
    if found != int(last[1]):
        raise UnreadableListing("not every byte update was found")


def _places_where(listing: str, holds: Callable[[dict, list[dict]], bool]) -> list[dict]:
    try:
        return [step[LOCATION_KEY] for step, updates in _steps(listing) if holds(step[STEP_KEY], updates)]
    except (*JSON_LOAD_ERRORS, KeyError, TypeError, AttributeError) as unreadable:
        raise UnreadableListing(f"{type(unreadable).__name__}: {unreadable}") from unreadable


def exact_lost_stores(listing: str, tables: Collection[SymbolTable]) -> frozenset[LostStore]:
    def loses_bytes(step: dict, updates: list[dict]) -> bool:
        return any(_loses_bytes(update, _type_of_the_object(step), tables) for update in updates)

    return _of_the_project(map(_store, _places_where(listing, loses_bytes)), tables)


def _covers_a_byte_again(update: dict, tables: Collection[SymbolTable]) -> bool:
    if _widths(update, tables):
        return False
    ranges: list[tuple[int, int]] = []
    while update["id"].startswith(UPDATE_PREFIX):
        update, place, stored = update["sub"]
        widths = _widths(stored, tables)
        is_known = node_id(place) == CONSTANT_ID and widths
        ranges.append((_begin(place), _begin(place) + max(widths)) if is_known else ANYWHERE)
    return any(end > begin for (_, end), (begin, _) in pairwise(sorted(ranges)))


def names_a_byte_twice(argv: list[str], tables: Collection[SymbolTable], listing: Callable[[list[str]], str | Problem]) -> bool:
    def covers_a_byte_again(_: dict, updates: list[dict]) -> bool:
        inner = {id(update["sub"][0]) for update in updates}
        return any(_covers_a_byte_again(update, tables) for update in updates if id(update) not in inner)

    shown = byte_operations_argv(argv)
    text = listing(shown)
    try:
        if not isinstance(text, str) or all(len(updates) < 2 for _, updates in _steps_listed(text)):
            return not isinstance(text, str)
        typed = listing([*shown, JSON_OUTPUT])
        return not isinstance(typed, str) or bool(_places_where(typed, covers_a_byte_again))
    except UnreadableListing:
        return True


def lost_stores(
    argv: list[str], tables: Collection[SymbolTable], listing: Callable[[list[str]], str | Problem]
) -> frozenset[LostStore] | Problem:
    shown = byte_operations_argv(argv)
    text = listing(shown)
    found = stores_into_parts(text, tables) if isinstance(text, str) else text
    if not isinstance(found, frozenset) or not found:
        return found
    typed = listing([*shown, JSON_OUTPUT])
    try:
        if isinstance(typed, str):
            return exact_lost_stores(typed, tables)
        doubt = typed.summary
    except UnreadableListing as unreadable:
        doubt = str(unreadable)
    return frozenset(replace(store, doubt=doubt) for store in found)


def shortened_records(messages: Iterable[dict]) -> frozenset[str]:
    values = (message[VALUE_KEY] for message in messages if VALUE_KEY in message)
    return frozenset(found["tag"] or UNNAMED_RECORD for value in values for found in SHORTENED_RE.finditer(value))
