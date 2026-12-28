from __future__ import annotations

from collections.abc import Mapping

from leanc.rules.clang_tree import BOOL, COMPOUND_ASSIGNMENT, IntegerType, Wrap, children, end_offset, source_offset, spelled_type
from leanc.rules.constant_values import DOUBLE, FLOAT, FLOATING_TYPES, EvaluatedCode
from leanc.rules.float_conversions import range_test
from leanc.rules.float_quotients import may_be_read_again, quotient_in_place, read_again
from leanc.rules.inserted_checks import CHECKED_VALUE, OUT_OF_RANGE, taken_out

__all__ = ["IN_PLACE", "float_updates"]

IN_PLACE = "`{code}` converts a floating-point value in place, which Lean C cannot check here; write `x = x + y` instead of `x += y`"


def _converts_in_place(node: dict) -> bool:
    return (
        node["kind"] == COMPOUND_ASSIGNMENT
        and spelled_type(node.get("computeResultType")) in FLOATING_TYPES
        and spelled_type(node.get("type")) not in FLOATING_TYPES
    )


def _computed(opcode: str, kind: str, place: str) -> tuple[str, str]:
    return quotient_in_place(kind, place) if opcode == "/=" else (f"{place} {opcode[0]} (", ")")


def _assigned(operator: Wrap, amount: dict, computed: tuple[str, str], target: IntegerType, limits: IntegerType) -> tuple[Wrap, Wrap]:
    before, behind = computed
    opening = f"(({target.name})({{ {DOUBLE} {CHECKED_VALUE} = {before}"
    closing = f'{behind}; __CPROVER_assert({range_test(CHECKED_VALUE, limits)}, "{OUT_OF_RANGE}"); {CHECKED_VALUE}; }}))'
    return operator, Wrap(source_offset(amount), end_offset(amount), opening, closing)


def float_updates(code: EvaluatedCode, inserted: tuple[Wrap, ...], bit_fields: Mapping[int, IntegerType]) -> tuple[Wrap, ...]:
    text, wraps = code.text.encode("utf-8"), []
    for node in filter(_converts_in_place, code.executed):
        place, amount = children(node)
        target, kind = code.integers.get(spelled_type(node.get("type"))), spelled_type(node.get("computeResultType"))
        operator = taken_out(text, end_offset(place), source_offset(amount), node["opcode"])
        if target in (None, BOOL) or kind not in (FLOAT, DOUBLE) or operator is None or not may_be_read_again(place):
            raise code.refusal(IN_PLACE, node)
        computed = _computed(node["opcode"], kind, read_again(code.text, place, inserted))
        wraps += _assigned(operator, amount, computed, target, bit_fields.get(id(node), target))
    return tuple(wraps)
