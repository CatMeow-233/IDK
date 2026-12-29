from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from leanc.rules.clang_nodes import CALL, COMPOUND_ASSIGNMENT, LOAD, STEPS, inner, is_scalar, nodes, parts_of_the_object, type_text
from leanc.rules.clang_tree import BIT_FIELD_MARK, MEMBER, Wrap, end_offset, source_offset, spelled_type
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.declared_types import POINTER, is_a_definition, members
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = ["QUESTIONS", "READS_AN_ADDRESS", "AddressRead", "address_reads"]

READS_AN_ADDRESS, PLACE = "leanc_reads_an_address", f"{INSERTED_PREFIX}read_place"
QUESTIONS = {
    f"{READS_AN_ADDRESS}_of_an_object": "!__CPROVER_r_ok({pointer}, 1) || __CPROVER_POINTER_OFFSET({pointer}) != 0",
    READS_AN_ADDRESS: "!__CPROVER_r_ok({pointer}, 1)",
}
UNION, HAVE_EFFECTS, ASSIGNMENT = "union", (CALL, COMPOUND_ASSIGNMENT, "StmtExpr"), "="


class AddressRead(NamedTuple):
    wrap: Wrap
    member: str
    pointer: str


def _is_a_pointer_to_data(member: dict) -> bool:
    return "name" in member and spelled_type(member["type"]).endswith(POINTER)


def _pointers_beside_numbers(root: dict) -> dict[str, str]:
    beside = {}
    for union in (node for node in nodes(root) if is_a_definition(node) and node["tagUsed"] == UNION):
        pointer = next(filter(_is_a_pointer_to_data, members(union)), None)
        others = (member for member in members(union) if pointer is not None and member is not pointer and BIT_FIELD_MARK not in member)
        beside |= {member["id"]: pointer["name"] for member in others}
    return beside


def _reads_a_number(node: dict) -> bool:
    is_a_read = node.get("castKind") == LOAD or node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in STEPS
    return is_a_read and is_scalar(node) and POINTER not in type_text(node)


def _has_effects(place: dict) -> bool:
    return any(part["kind"] in HAVE_EFFECTS or part.get("opcode") in (ASSIGNMENT, *STEPS) for part in nodes(place))


def _asked(pointer: str) -> str:
    return " ".join(f'__CPROVER_assert({condition.format(pointer=pointer)}, "{asked}");' for asked, condition in QUESTIONS.items())


def _read_at(part: dict, pointer: str, code: bytes) -> Wrap:
    begin, name = source_offset(part), source_offset(part, "end")
    if _has_effects(part):
        opening = f"(*({{ __auto_type {PLACE} = &("
        return Wrap(begin, end_offset(part), opening, f"); {_asked(f'*(const void *const *)(const void *){PLACE}')} {PLACE}; }}))")
    holder = code[begin:name].decode("utf-8")
    return Wrap(begin, end_offset(part), f"(*({{ {_asked(holder + pointer)} &(", "); }))")


def address_reads(code: EvaluatedCode) -> Iterator[AddressRead]:
    beside, text = _pointers_beside_numbers(code.root), code.text.encode("utf-8")
    for read in filter(_reads_a_number, code.executed if beside else ()):
        for part in parts_of_the_object(inner(read)[0]):
            if part["kind"] == MEMBER and part.get("referencedMemberDecl") in beside:
                pointer = beside[part["referencedMemberDecl"]]
                yield AddressRead(_read_at(part, pointer, text), part.get("name", ""), pointer)
                break
