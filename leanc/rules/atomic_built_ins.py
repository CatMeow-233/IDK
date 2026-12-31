from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, PLACE_KEY
from leanc.rules.clang_nodes import CALL, Unit, called_function, nodes, type_text
from leanc.rules.clang_tree import INT_BITS, IntegerType, MisreadCode, RefusedCode, Wrap, children, end_offset, shown_code, source_offset, spelled_type
from leanc.rules.known_forms import ATOMIC_ACCESS, LOCKED_ACCESSES
from leanc.rules.member_arrays import UNKNOWN_KIND, ElementKinds
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.typeof_types import names_of_types

__all__ = ["atomic_accesses", "exact_atomics"]

EXCHANGE, COMPARE_EXCHANGE = "__atomic_exchange", "__atomic_compare_exchange"
KEPT = "__VERIFIER_atomic_"
PLACE, OLD = (f"{KEPT}{name}" for name in ("place", "old"))
ATOMIC_CALLS = frozenset({*LOCKED_ACCESSES, "__atomic_clear", "__atomic_thread_fence", "__atomic_signal_fence", "__sync_synchronize"})
BITS_OF_A_FLOAT = {"float": "unsigned int", "double": "unsigned long"}
_SUM_RE = re.compile(r"__atomic_(?:fetch_(?:add|sub)|(?:add|sub)_fetch)|__sync_(?:fetch_and_(?:add|sub)|(?:add|sub)_and_fetch)_\d+")
_NAME_OF_A_TYPE_RE = re.compile(r"[\w\s*]+")
NAME_IN_USE = f"the text holds a name that starts with {KEPT}, like the names in the code that Lean C writes around an atomic built-in"
UNKNOWN_TYPE = (
    "CBMC compares the values and the build compares the bytes when `{call}` names a float or a double, and Lean C cannot tell whether it does; "
    "give it a pointer that is declared with the name of the type (`float *`)"
)


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _front_of_the_statement(root: dict, call: dict) -> int:
    statements = (statement for node in nodes(root) if node["kind"] == FUNCTION_BODY_KIND for statement in children(node))
    around = (source_offset(statement) for statement in statements if source_offset(statement) <= source_offset(call) < end_offset(statement))
    return max(around)


def _exchange(root: dict, call: dict, slot: dict, value: dict, result: dict, text: str) -> Iterator[Wrap]:
    spelled, at = " ".join(text.encode("utf-8")[source_offset(slot) : end_offset(slot)].decode("utf-8").split()), source_offset(call)
    kind, place, old = type_text(slot), f"{PLACE}{at}", f"{OLD}{at}"
    declared, stored = f"{place}; __typeof__(*{place}) {old}; ", f"__atomic_store({place}, &{old}, 5)"
    if any(node["kind"] == COMPOUND_LITERAL for node in nodes(call)) and _NAME_OF_A_TYPE_RE.fullmatch(kind) is not None:
        front = _front_of_the_statement(root, call)
        yield Wrap(front, front, "", f"{kind} {declared}")
        yield _around(call, "(", f", {stored})")
    else:
        yield _around(call, f"({{ __typeof__(&({spelled})[0]) {declared}", f"; {stored}; }})")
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


def _name(node: dict) -> str:
    called = called_function(node) if node["kind"] == CALL else None
    return node["name"] if node["kind"] == ATOMIC_ACCESS else called if called in ATOMIC_CALLS else ""


def atomic_accesses(unit: Unit) -> list[str]:
    return ["{}:{}: {}()".format(*node[PLACE_KEY], name) for node in unit.nodes() if (name := _name(node))]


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
