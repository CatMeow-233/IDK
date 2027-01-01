from __future__ import annotations

import re
from collections.abc import Container, Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, PLACE_KEY, VAR_DECL
from leanc.rules.clang_nodes import CALL, REFERENCE, Unit, called_function, nodes
from leanc.rules.clang_tree import INT_BITS, IntegerType, MisreadCode, RefusedCode, Wrap, children, end_offset, shown_code, source_offset, spelled_type
from leanc.rules.known_forms import ATOMIC_ACCESS, LOCKED_ACCESSES
from leanc.rules.member_arrays import UNKNOWN_KIND, ElementKinds
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.skipped_declarations import CASES, LABEL
from leanc.rules.typeof_types import names_of_types

__all__ = ["FENCES", "atomic_accesses", "exact_atomics"]

EXCHANGE, COMPARE_EXCHANGE = "__atomic_exchange", "__atomic_compare_exchange"
KEPT = "__VERIFIER_atomic_"
PLACE, OLD = (f"{KEPT}{name}" for name in ("place", "old"))
LABELS = {LABEL, *CASES}
FENCES = ("__atomic_clear", "__atomic_thread_fence", "__atomic_signal_fence", "__sync_synchronize")
BITS_OF_A_FLOAT = {"float": "unsigned int", "double": "unsigned long"}
_SUM_RE = re.compile(r"__atomic_(?:fetch_(?:add|sub)|(?:add|sub)_fetch)|__sync_(?:fetch_and_(?:add|sub)|(?:add|sub)_and_fetch)_\d+")
NAME_IN_USE = f"the text holds a name that starts with {KEPT}, like the names in the code that Lean C writes around an atomic built-in"
UNKNOWN_TYPE = (
    "CBMC compares the values and the build compares the bytes when `{call}` names a float or a double, and Lean C cannot tell whether it does; "
    "give it a pointer that is declared with the name of the type (`float *`)"
)


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _holds(node: dict, call: dict) -> bool:
    return source_offset(node) <= source_offset(call) < end_offset(node)


def _front_of_the_statement(root: dict, call: dict, slot: dict) -> int | None:
    blocks = (node for node in nodes(root) if node["kind"] == FUNCTION_BODY_KIND)
    statement = max((found for block in blocks for found in children(block) if _holds(found, call)), key=source_offset, default=call)
    while statement["kind"] in LABELS:
        statement = children(statement)[-1]
    parts, named = list(nodes(statement)), {node["referencedDecl"]["id"] for node in nodes(slot) if node["kind"] == REFERENCE}
    may_be_skipped = any(node["kind"] in LABELS and _holds(node, call) for node in parts)
    names_its_own = any(node["kind"] == VAR_DECL and node["id"] in named for node in parts)
    return None if may_be_skipped or names_its_own else source_offset(statement)


def _exchange(root: dict, call: dict, slot: dict, value: dict, result: dict, text: str) -> Iterator[Wrap]:
    spelled, at = " ".join(text.encode("utf-8")[source_offset(slot) : end_offset(slot)].decode("utf-8").split()), source_offset(call)
    place, old = f"{PLACE}{at}", f"{OLD}{at}"
    declared, stored = f"__typeof__(&({spelled})[0]) {place}; __typeof__(*{place}) {old}; ", f"__atomic_store({place}, &{old}, 5)"
    holds_a_literal = any(node["kind"] == COMPOUND_LITERAL for node in nodes(call))
    front = _front_of_the_statement(root, call, slot) if holds_a_literal else None
    if front is None:
        yield _around(call, f"({{ {declared}", f"; {stored}; }})")
    else:
        yield Wrap(front, front, "", f"; {declared}")
        yield _around(call, "(", f", {stored})")
    yield _around(value, "(&*(", "))")
    yield _around(result, f"({place} = (", f"), &{old})")


def _wrapping_sum(call: dict, pointer: dict, operand: dict, signed: str) -> tuple[Wrap, ...]:
    return (
        _around(call, f"(({signed})", ")"), _around(pointer, f"((unsigned {signed} *)(", "))"), _around(operand, f"((unsigned {signed})({signed})(", "))"),
    )


def _compared_bytes(call: dict, pointers: list[dict], text: str, kinds: frozenset[str]) -> Iterator[Wrap]:
    if UNKNOWN_KIND in kinds or (len(kinds) > 1 and not kinds.isdisjoint(BITS_OF_A_FLOAT)):
        raise MisreadCode(UNKNOWN_TYPE.format(call=shown_code(text, call)), source_offset(call))
    for bits in filter(None, map(BITS_OF_A_FLOAT.get, kinds)):
        yield from (_around(pointer, f"(({bits} *)(", "))") for pointer in pointers)


def _overflows(integer: IntegerType) -> bool:
    return integer.signed and integer.bits >= INT_BITS


def _name(node: dict, calls: Container[str | None] = LOCKED_ACCESSES) -> str:
    called = called_function(node) if node["kind"] == CALL else None
    return node["name"] if node["kind"] == ATOMIC_ACCESS else called if called in calls else ""


def atomic_accesses(unit: Unit, calls: Container[str | None] = LOCKED_ACCESSES) -> list[str]:
    return ["{}:{}: {}()".format(*node[PLACE_KEY], name) for node in unit.nodes() if (name := _name(node, calls))]


def _written_out(root: dict, text: str, integers: dict[str, IntegerType], *, sums_may_wrap: bool) -> Iterator[Wrap]:
    for node, name in ((node, name) for node in nodes(root) if (name := _name(node))):
        arguments = children(node)[1:] if node["kind"] == CALL else sorted(children(node), key=source_offset)
        if name == EXCHANGE:
            yield from _exchange(root, node, *arguments[:3], text)
        elif name == COMPARE_EXCHANGE:
            compared = spelled_type(arguments[0]["type"]).removesuffix("*").strip()
            yield from _compared_bytes(node, arguments[:3], text, ElementKinds(names_of_types(root), integers).of(compared))
        elif sums_may_wrap and _SUM_RE.fullmatch(name) and (integer := integers.get(spelled_type(node["type"]))) is not None and _overflows(integer):
            yield from _wrapping_sum(node, *arguments[:2], integer.name)


def exact_atomics(root: dict, text: str, integers: dict[str, IntegerType], *, sums_may_wrap: bool) -> tuple[Wrap, ...]:
    found = tuple(_written_out(root, text, integers, sums_may_wrap=sums_may_wrap))
    if KEPT in text and any(KEPT in wrap.opening for wrap in found):
        raise RefusedCode(NAME_IN_USE)
    return found
