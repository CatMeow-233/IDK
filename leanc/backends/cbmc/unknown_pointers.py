from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from enum import Enum

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.backends.cbmc.library_models import MEMORY_HELPER_PREFIX
from leanc.backends.counterexample.names import HIDDEN_EXPRESSION, without_inserted_names
from leanc.backends.counterexample.trace import library_call_at_failure
from leanc.foundation.models import Diagnostic, Location
from leanc.lang.clang_ast import PLACE_KEY
from leanc.rules.address_values import POINTER_TO_INTEGER
from leanc.rules.clang_nodes import CALL, Unit, called_function, inner, nodes, type_text
from leanc.rules.clang_tree import POINTER_CAST, TRANSLATION_UNIT, typedefs_of
from leanc.rules.known_forms import Doubt
from leanc.rules.library_models import (
    FORMAT_ARGUMENT, MEMORY_READERS, MEMORY_WRITERS, READERS_OF_PRINTED_TEXTS, READERS_OF_THEIR_ARGUMENTS, TEXT_READERS,
)
from leanc.rules.named_arrays import ARRAY_CHECK_FUNCTIONS
from leanc.rules.open_pointers import pointers_only_an_assumption_chooses
from leanc.rules.pointer_checks import code_run_by_assumptions, compares_objects, is_a_computed_address, may_hold_a_pointer
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK

__all__ = [
    "CUT_LINKS_DETAIL", "FROM_A_CLEARED_BLOCK", "Proof", "TWO_NAMES", "TWO_NAMES_RULE_ID", "UNKNOWN_POINTERS_DETAIL", "UNKNOWN_POINTER_RULE_ID", "has_a_check", "listed", "lost_store", "pointers_made_from_integers",
    "pointers_the_harness_leaves_open", "pointers_with_two_names", "unknown_pointer_diagnostic", "unknown_pointers",
    "unproved_pointers",
]

UNKNOWN_POINTERS_DETAIL, CUT_LINKS_DETAIL = "unknown_pointers", "links_may_be_cut"
UNKNOWN_POINTER_RULE_ID = "unknown-pointer"
CPROVER_PREFIX, CPROVER_ASSERT = "__CPROVER_", "__CPROVER_assert"
TARGETS_KEY, POINTER_KEY = "PointsToSet", "Pointer"
NULL_TARGET, NUMBER_TARGET = "object_descriptor(NULL-object, ", "object_descriptor(integer_address,"
ANY_OBJECT, LIST_OF_VALUES = "unknown", "{"
UNKNOWN_TARGET_RE = re.compile(r"unknown|object_descriptor\((?:integer_address,.*|[^,]*\$object[!@#\d]*,.*)\)")
NAMED_TARGET_RE, NOT_AT_THE_START_RE = re.compile(r"object_descriptor\((.+), ([^,]+)\)"), re.compile(r"-?[1-9]\d*")
PART_OF_AN_OBJECT_RE = re.compile(r"[.\[]")
CHECKED_POINTER_RE = re.compile(
    rf"(?:cast\()*(?:{KNOWN_OBJECT_CHECK}(?:_place)?|(?P<function>\w+))::(?(function)\$tmp::tmp_statement_expression(?:\$\d+)?|(?:1::)?\w+)"
    r"!\d+@\d+(?:, [^()]*\))*(?: \+ .*)?"
)
THROUGH_NO_OBJECT_RE = re.compile(
    r"(?:symex::invalid_object(?:\$\d+)?|[\w:$]+\$object)[!@#\d]*(?:\.\.\w+|\[\[\d+\]\])*(?: \+ [^,]*)?"
)
RENAMING_RE = re.compile(r"[!@#]\d+|\$object\b")
RENAMED_FUNCTION_RE = re.compile(r"\b(?!leanc_)(\w+)\$link\d+(?=::)")
SCOPE_RE = re.compile(r"\b(\w+)::(?:\$?\w+::)*")
READ_THROUGH_RE = re.compile(r"byte_extract_\w+\(.*, pointer_offset\((\w+::[^()]*)\), .*")
READ_FROM_BYTES_RE = re.compile(r"byte_extract_\w+\(([^(),]+), \d+, [^(),]*\*\)")
READ_AS_A_BYTE_RE = re.compile(r"cast\((.*), unsignedbv\[8\]\*\)")
MAX_POINTER_CHARS = 80
HEAP_SCOPE, NO_OBJECT_SCOPE = "symex_dynamic", "symex"
STORING, LOADING = f"{MEMORY_HELPER_PREFIX}store", f"{MEMORY_HELPER_PREFIX}load"
JUDGED_HELPERS = {STORING: MEMORY_WRITERS | {"bzero"}, LOADING: MEMORY_READERS}
TEXT_HELPER_PREFIX, READERS_OF_A_TEXT = "leanc_", FORMAT_ARGUMENT.keys() | TEXT_READERS
CHECKED_CALLS = JUDGED_HELPERS.keys() | READERS_OF_THEIR_ARGUMENTS
COMPUTED = "a computed pointer (to an array element or a _Bool)"
THROUGH_NO_OBJECT = "a pointer that is read through a pointer without a known object"
MADE_FROM_AN_INTEGER = "a pointer made from an integer in {function}()"
UNKNOWN_OBJECT = (
    "CBMC drops a store through a pointer when it does not know every object the pointer may have; assign the pointer instead of choosing "
    "its object by a condition, for example `view.cell = nondet_bool() ? first : second;`, give it a value where it is declared, for "
    "example 0, or store the index of an array element instead of a pointer to it; if it is a link beside bytes that the program writes, set "
    "the link after them, or copy a constant number of bytes"
)
FROM_A_CLEARED_BLOCK = (
    ". A pointer that the program reads from a block of calloc() before it stores one there may have no known object either, if the size of "
    "the block is not known before the run; call calloc() with a constant size in the harness"
)
CUT_LINKS = (
    "behind the last record of a list there is no object, and Lean C accepts that only in a program that never writes a part of a link. It cannot "
    "show that here because of {place}. Write that in another way, or give every pointer a known object; records are linked best by pointers to "
    "the record itself (`struct job *next;`), without a step from a member to the struct around it. "
)
COPIED_POINTER = (
    "Lean C could not prove that CBMC uses the object and the element that the pointer names after the program handled it as something else; "
    "copy a pointer as a whole (`to = from;` or `memcpy(&to, &from, sizeof to);`) or give it a value where it is declared, for example 0, "
    "and do not put it together from numbers or parts; keep a text behind a record as its last member (`char text[];`) or in a block of its own"
)
TWO_NAMES_RULE_ID = "pointer-of-two-names"
TWO_NAMES = (
    "CBMC knows an array by two names behind {pointers}, once as a whole and once by its first element, and can use another element of it than the "
    "program does; declare the array as a variable (`struct rec list[2] = {{ ... }};`) and write `&list`, not the address of a literal "
    "(`&(struct rec[2]){{ ... }}`) or of a selection (`&_Generic(...)`)"
)


class Proof(Enum):
    OF_EVERY_POINTER = "the check at each access"
    OF_WHOLE_NUMBERS = "the check at each access, where the set still names an object"
    BESIDE_A_CUT_POINTER = "the check at each access of project code, where the set may name any object and names none"

    @property
    def checked_calls(self) -> Collection[str]:
        if self is Proof.BESIDE_A_CUT_POINTER:
            return ()
        return CHECKED_CALLS | READERS_OF_PRINTED_TEXTS if self is Proof.OF_EVERY_POINTER else CHECKED_CALLS

    def accepts(self, targets: Sequence[str]) -> bool:
        if self is Proof.BESIDE_A_CUT_POINTER:
            return any(target == ANY_OBJECT or _is_null(target) for target in targets) and not any(map(_is_an_object, targets))
        may_be_a_number = self is Proof.OF_EVERY_POINTER
        return any(target == ANY_OBJECT or not _is_unknown(target) or (may_be_a_number and _is_a_number(target)) for target in targets)


def _scope(pointer: str) -> str:
    scope = SCOPE_RE.search(pointer)
    return scope[1] if scope else ""


def _calls_shown(functions: Collection[str], units: Iterable[Unit]) -> str:
    calls = [node for unit in units for node in unit.nodes() if node["kind"] == CALL and PLACE_KEY in node]
    shown = sorted({f"{name}() in {'{}:{}'.format(*node[PLACE_KEY])}" for node in calls if (name := called_function(node)) in functions})
    more = f" (+{len(shown) - MAX_LISTED_ITEMS} more)" if len(shown) > MAX_LISTED_ITEMS else ""
    return f": {' or '.join(shown[:MAX_LISTED_ITEMS])}{more}" if shown else ""


def _shown(pointer: str, units: Iterable[Unit]) -> str:
    through = READ_THROUGH_RE.fullmatch(pointer)
    if through is not None:
        return f"a pointer that is read through {_shown(through[1], units)}"
    scope = _scope(pointer)
    if scope in JUDGED_HELPERS:
        return f"a pointer that a memory function gets{_calls_shown(JUDGED_HELPERS[scope], units)}"
    if scope in READERS_OF_A_TEXT or scope.startswith(TEXT_HELPER_PREFIX):
        return f"a text that a library function reads{_calls_shown({scope} & READERS_OF_A_TEXT or READERS_OF_A_TEXT, units)}"
    if scope == NO_OBJECT_SCOPE:
        return THROUGH_NO_OBJECT
    name = SCOPE_RE.sub("", RENAMING_RE.sub("", READ_AS_A_BYTE_RE.sub(r"\1", pointer)))
    name = without_inserted_names(name.replace("..", ".").replace("[[", "[").replace("]]", "]"))
    name = READ_FROM_BYTES_RE.sub(r"a pointer in \1", name)
    shown = COMPUTED if name.startswith((HIDDEN_EXPRESSION, LIST_OF_VALUES)) else name[:MAX_POINTER_CHARS]
    if scope == HEAP_SCOPE:
        return f"a pointer in a block of the heap ({shown})"
    return shown + (f" in {scope}()" if scope else "")


def _is_judged(pointer: str, targets: Sequence[str]) -> bool:
    scope = _scope(pointer)
    if scope == STORING:
        return bool(targets) and ANY_OBJECT not in targets
    return scope == LOADING or not (scope in ARRAY_CHECK_FUNCTIONS or scope.startswith(MEMORY_HELPER_PREFIX))


def _is_unknown(target: str) -> bool:
    return UNKNOWN_TARGET_RE.fullmatch(target) is not None


def _is_null(target: str) -> bool:
    return target.startswith(NULL_TARGET)


def _is_an_object(target: str) -> bool:
    return not (_is_unknown(target) or _is_null(target))


def _is_a_number(target: str) -> bool:
    return target.startswith(NUMBER_TARGET)


def has_a_check(pointer: str, targets: Sequence[str], functions: Collection[str], proof: Proof = Proof.OF_WHOLE_NUMBERS) -> bool:
    checked = CHECKED_POINTER_RE.fullmatch(pointer)
    if checked is None or (checked["function"] is not None and checked["function"] not in functions):
        return _scope(pointer) in proof.checked_calls and proof.accepts(targets)
    return proof.accepts(targets)


def _asks_about_an_address(node: dict) -> bool:
    if node["kind"] == CALL:
        name = called_function(node) or ""
        has_a_pointer = any("*" in type_text(argument) for argument in inner(node)[1:])
        return has_a_pointer and name.startswith(CPROVER_PREFIX) and name != CPROVER_ASSERT
    return compares_objects(node)


def _looks_at_an_address(node: dict, typedefs: dict[str, set[str]]) -> bool:
    if node.get("castKind") == POINTER_CAST:
        return may_hold_a_pointer(type_text(inner(node)[0]).rpartition("*")[0], typedefs)
    if node["kind"] == CALL and called_function(node) is None:
        return True
    return _asks_about_an_address(node) or node.get("castKind") == POINTER_TO_INTEGER


def _an_assumption_chooses_a_pointer(units: Sequence[Unit]) -> bool:
    code = list(code_run_by_assumptions(units))
    declared = [declaration for unit in units for declaration in unit.declarations] if code else []
    typedefs = typedefs_of({"kind": TRANSLATION_UNIT, "inner": declared})
    return any(_looks_at_an_address(node, typedefs) for node in code)


def _a_condition_chooses_a_pointer(units: Sequence[Unit]) -> bool:
    return any(_asks_about_an_address(node) for unit in units for node in unit.nodes()) or _an_assumption_chooses_a_pointer(units)


def pointers_the_harness_leaves_open(harness: Unit) -> list[str]:
    if not _an_assumption_chooses_a_pointer([harness]):
        return []
    chosen = (f"{pointer} in {function}()" for pointer, function in pointers_only_an_assumption_chooses(harness))
    return sorted({*chosen, *pointers_made_from_integers([harness])})


def _object_may_be_missing(targets: Sequence[str], *, chosen: bool) -> bool:
    if any(map(_is_unknown, targets)):
        return chosen or all(_is_null(target) or _is_unknown(target) for target in targets)
    return not targets


def lost_store(violated: dict) -> str:
    call = library_call_at_failure(violated.get("trace"), violated.get("property"))
    return f"the pointer that {call[0]}() gets in {call[1].short()}" if call else "the pointer that a memory function gets"


def pointers_made_from_integers(units: Iterable[Unit]) -> Iterator[str]:
    for unit in units:
        for function, body in unit.functions.items():
            for node in nodes(body):
                if is_a_computed_address(node):
                    yield MADE_FROM_AN_INTEGER.format(function=function)


def _judged_accesses(messages: Iterable[dict]) -> Iterator[tuple[str, Sequence[str]]]:
    accesses = ((RENAMED_FUNCTION_RE.sub(r"\1", message[POINTER_KEY]), message[TARGETS_KEY]) for message in messages if TARGETS_KEY in message)
    return (access for access in accesses if _is_judged(*access))


def unknown_pointers(
    messages: Iterable[dict], units: Sequence[Unit] | None, *, branches_choose: bool = True, through_no_object: bool = True
) -> list[str]:
    chooses = _a_condition_chooses_a_pointer if branches_choose else _an_assumption_chooses_a_pointer
    chosen = units is None or chooses(units)
    found = {
        _shown(pointer, units or ())
        for pointer, targets in _judged_accesses(messages)
        if _object_may_be_missing(targets, chosen=chosen)
        and (chosen or through_no_object or THROUGH_NO_OBJECT_RE.fullmatch(pointer) is None)
    }
    return sorted(found.union(pointers_made_from_integers(units or ()) if chosen else ()))


def unproved_pointers(messages: Iterable[dict], units: Sequence[Unit], proof: Proof) -> list[str]:
    functions = {name for unit in units for name in unit.functions}
    found = {
        _shown(pointer, units)
        for pointer, targets in _judged_accesses(messages)
        if _object_may_be_missing(targets, chosen=True) and not has_a_check(pointer, targets, functions, proof)
    }
    return sorted(found.union(pointers_made_from_integers(units)) if proof is Proof.BESIDE_A_CUT_POINTER else found)


def _has_two_names(targets: Iterable[str]) -> bool:
    offsets = dict(target.groups() for target in map(NAMED_TARGET_RE.fullmatch, targets) if target is not None)
    names = ((name, name[: part.start()]) for name in offsets for part in PART_OF_AN_OBJECT_RE.finditer(name))
    return any(whole in offsets and any(map(NOT_AT_THE_START_RE.fullmatch, (offsets[name], offsets[whole]))) for name, whole in names)


def pointers_with_two_names(messages: Iterable[dict], units: Sequence[Unit]) -> list[str]:
    return sorted({_shown(message[POINTER_KEY], units) for message in messages if _has_two_names(message.get(TARGETS_KEY, ()))})


def listed(items: Sequence[str]) -> str:
    more = f" (+{len(items) - MAX_LISTED_ITEMS} more)" if len(items) > MAX_LISTED_ITEMS else ""
    return ", ".join(items[:MAX_LISTED_ITEMS]) + more


def unknown_pointer_diagnostic(
    pointers: Sequence[str], places: Sequence[Location] = (), *, are_copied: bool = False, may_be_cleared: bool = False, cut_by: Sequence[Doubt] = ()
) -> Diagnostic:
    lines = list(dict.fromkeys(place.short() for place in places))
    used = f", used at {listed(lines)}" if lines else ""
    cut = "".join(CUT_LINKS.format(place=doubt.shown()) for doubt in cut_by[:1])
    cut_at = [Location(file=file, line=line) for file, line in (doubt.place for doubt in cut_by[:1] if doubt.place is not None)]
    message = f"no known object behind {listed(pointers)}{used}: {cut}{COPIED_POINTER if are_copied else UNKNOWN_OBJECT}{FROM_A_CLEARED_BLOCK * may_be_cleared}"
    return Diagnostic(
        tool=TOOL, rule_id=UNKNOWN_POINTER_RULE_ID, severity="warning", message=message, location=next(iter([*places, *cut_at]), None)
    )
